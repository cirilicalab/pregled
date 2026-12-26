"""IMAP polling helper for flows that must read a confirmation email.

Credentials and poll settings live in user/secrets/email.json (git-crypt).
Stdlib only (imaplib/email): every poll opens a fresh connection, searches
messages that arrived SINCE the wait began (server-side internal date), and
reads the message WITHOUT marking it seen (BODY.PEEK). Spam folders are
checked after INBOX in case the provider files the confirmation as junk.
wait_for_message() blocks until a matching message arrives or the timeout
expires.
"""

import imaplib
import json
import re
import time
import email
import email.header
from datetime import datetime, timedelta
from html import unescape
from pathlib import Path

CFG_PATH = Path(__file__).resolve().parent.parent / "user" / "secrets" / "email.json"

DEFAULTS = {
    "imap_port": 993,
    "use_ssl": True,
    "poll_interval_seconds": 15,
    "timeout_seconds": 1200,
    "from_contains": "",
    "subject_contains": "",
}

_TAG_RE = re.compile(r"<[^>]+>")
_HREF_RE = re.compile(r"href=[\"'](https?://[^\"']+)[\"']", re.I)
_URL_RE = re.compile(r"https?://[^\s<>'\")]+")
_TRACK = ("unsubscribe", "list-manage", "open.", "click.",
          "fonts.gstatic", "w3.org")

# folders polled in order; spam variants in case the provider files the
# confirmation mail as junk
FOLDERS = ("INBOX", "INBOX.Spam", "INBOX.Junk", "Junk", "Spam")


def load_config():
    cfg = dict(DEFAULTS)
    cfg.update(json.loads(CFG_PATH.read_text(encoding="utf-8")))
    return cfg


def _decode(value):
    parts = email.header.decode_header(value or "")
    return "".join(
        p.decode(enc or "utf-8", "replace") if isinstance(p, bytes) else p
        for p, enc in parts)


def _text_and_links(msg):
    plain, html = [], []
    for part in msg.walk():
        if part.get_content_disposition() == "attachment":
            continue
        ctype = part.get_content_type()
        if ctype not in ("text/plain", "text/html"):
            continue
        payload = part.get_payload(decode=True) or b""
        charset = part.get_content_charset() or "utf-8"
        text = payload.decode(charset, "replace")
        (plain if ctype == "text/plain" else html).append(text)
    body = "\n".join(plain) or _TAG_RE.sub(" ", "\n".join(html))
    body = unescape(re.sub(r"[ \t]+", " ", body))
    raw = "\n".join(plain + html)
    links = [u.rstrip(".,;)>") for u in
             _HREF_RE.findall(raw) + _URL_RE.findall(raw)]
    useful = [u for u in links if not any(t in u.lower() for t in _TRACK)]
    return body.strip(), (useful or links)


def poll_once(cfg, since_date):
    cls = imaplib.IMAP4_SSL if cfg.get("use_ssl", True) else imaplib.IMAP4
    conn = cls(cfg["imap_host"], int(cfg.get("imap_port", 993)))
    try:
        conn.login(cfg["username"], cfg["password"])
        # IMAP SINCE has day granularity in the server's timezone, which can
        # lag local time across midnight; use a 1-day buffer.
        since = (since_date - timedelta(days=1)).strftime("%d-%b-%Y")
        for folder in FOLDERS:
            try:
                typ, _ = conn.select(folder, readonly=True)
            except imaplib.IMAP4.error:
                continue  # folder does not exist on this server
            if typ != "OK":
                continue  # Python 3.12 select(readonly=True) returns NO
            typ, data = conn.search(None, "SINCE", since)
            if typ != "OK" or not data or not data[0]:
                continue
            for num in reversed(data[0].split()):  # newest first
                typ, fetched = conn.fetch(num, "(BODY.PEEK[])")
                if typ != "OK" or not fetched or not isinstance(fetched[0],
                                                                tuple):
                    continue
                msg = email.message_from_bytes(fetched[0][1])
                sender = _decode(msg.get("From", ""))
                subject = _decode(msg.get("Subject", ""))
                if cfg.get("from_contains", "").lower() not in \
                        sender.lower():
                    continue
                if cfg.get("subject_contains", "").lower() not in \
                        subject.lower():
                    continue
                body, links = _text_and_links(msg)
                return {"from": sender, "subject": subject, "body": body,
                        "links": links, "folder": folder,
                        "date": _decode(msg.get("Date", ""))}
        return None
    finally:
        try:
            conn.logout()
        except Exception:
            pass


def wait_for_message(timeout=None, label="", from_contains=None,
                     subject_contains=None):
    """Poll the mailbox until a matching message arrives; returns a dict
    with from/subject/body/links. Raises RuntimeError on timeout or
    persistent login errors."""
    cfg = load_config()
    if from_contains is not None:
        cfg["from_contains"] = from_contains
    if subject_contains is not None:
        cfg["subject_contains"] = subject_contains
    effective_timeout = timeout or int(cfg["timeout_seconds"])
    deadline = time.time() + effective_timeout
    interval = max(3, int(cfg.get("poll_interval_seconds", 15)))
    # small margin so a mail that arrived just before waiting began is
    # not missed (SINCE matches the server-side arrival time)
    since = datetime.now() - timedelta(minutes=2)
    last_err = None
    while time.time() < deadline:
        try:
            msg = poll_once(cfg, since)
            last_err = None
        except imaplib.IMAP4.error as exc:
            last_err = exc
            msg = None
        if msg:
            return msg
        time.sleep(interval if last_err is None
                   else min(interval, 30))
    if last_err is not None:
        raise RuntimeError(f"IMAP error while waiting for {label} mail: "
                           f"{last_err}")
    raise RuntimeError(f"no {label} mail arrived within "
                       f"{effective_timeout} s")
