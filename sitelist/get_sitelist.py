"""Fetch the top N sites from a Ranglista.rs category into sitelist.txt.

Uses only the Python standard library. Stops reading ranking blocks at the
first <h2> ("Najveće promene u poslednjih 30 dana") so the monthly movers
lists are not mixed into the main ranking, and fails with an error if the
page layout no longer yields a contiguous 1..N ranking.

Run:  python3 sitelist/get_sitelist.py [--limit 50]
"""

import argparse
import re
import sys
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

DEFAULT_URL = "https://ranglista.rs/kategorije/e-commerce"
DEFAULT_OUT = Path(__file__).resolve().parent / "sitelist.txt"
USER_AGENT = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")


class RankingParser(HTMLParser):
    """Extract (position, domain) pairs from the main ranking <ul>s."""

    def __init__(self):
        super().__init__()
        self.items = []
        self.done = False
        self.in_list = False
        self.field = None
        self.num = []
        self.domain = []
        self.rank = []

    @staticmethod
    def _cls(attrs):
        return dict(attrs).get("class", "").split()

    def handle_starttag(self, tag, attrs):
        if self.done:
            return
        classes = self._cls(attrs)
        if tag == "h2" and self.items:
            self.done = True
        elif tag == "ul" and "site-list" in classes:
            self.in_list = True
        elif self.in_list and tag == "li" and "site-item" in classes:
            self.num, self.domain, self.rank = [], [], []
            self.field = "item"
        elif self.field is not None and tag == "span":
            if "site-num" in classes:
                self.field = "num"
            elif "site-domain" in classes:
                self.field = "domain"
            elif "site-rank" in classes:
                self.field = "rank"

    def handle_endtag(self, tag):
        if self.done:
            return
        if tag == "ul" and self.in_list:
            self.in_list = False
            self.field = None
        elif tag == "li" and self.field is not None:
            num = "".join(self.num).strip()
            domain = "".join(self.domain).strip()
            rank = "".join(self.rank).strip()
            if num.isdigit() and domain and re.fullmatch(r"[\d.]+", rank):
                self.items.append((int(num), domain))
            self.field = None
        elif tag == "span" and self.field in ("num", "domain", "rank"):
            self.field = "item"

    def handle_data(self, data):
        if self.done or self.field in (None, "item"):
            return
        {"num": self.num, "domain": self.domain,
         "rank": self.rank}[self.field].append(data)


def fetch_ranking(url, limit):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as resp:
        html = resp.read().decode("utf-8", "replace")
    parser = RankingParser()
    parser.feed(html)
    by_pos = {}
    for pos, domain in parser.items:
        by_pos.setdefault(pos, domain)
    positions = sorted(by_pos)
    if len(positions) < limit or positions[:limit] != list(range(1, limit + 1)):
        raise RuntimeError(
            f"expected top {limit} ranked sites on {url}, got positions "
            f"{positions[:5]}... ({len(positions)} total); page layout changed?")
    return [by_pos[i] for i in range(1, limit + 1)]


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--url", default=DEFAULT_URL)
    ap.add_argument("--limit", type=int, default=50)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = ap.parse_args()

    try:
        sites = fetch_ranking(args.url, args.limit)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("\n".join(sites) + "\n", encoding="utf-8")
    print(f"Wrote {len(sites)} sites to {args.out} "
          f"(1: {sites[0]}, {len(sites)}: {sites[-1]})")


if __name__ == "__main__":
    main()
