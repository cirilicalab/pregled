"""Project Pregled: common library for Cyrillic-support score cards.

Shared by the per-site automation scripts in this directory (bigbang.py,
ananas.py). Provides: browser handling, site-script detection, evidence
screenshots with the required header (url, date/time, evidence name), and
score-card writers (json / md / pdf with a screenshot evidence section).

Each site script defines a flow class with:
  SITE        - {"name", "category", "url"} for the score card
  STORE_NAME  - output directory name under out/
  BASE_URL    - homepage url used for script detection
  run(run)    - walks the guest checkout with the Cyrillic test data,
                returns {"name": bool|"yes"|"partial"|"no", "address": ...,
                         "city name": ...}
Flows must raise UIChangedError when the UI no longer matches expectations
(so we exit instead of reporting unreliable results) and must NEVER place an
order - follow the checkout only until payment is required.

Outputs per store land in ../out/<store-name>/ as scorecard.json, report.md,
report.pdf and annotated screenshots.

Requires Playwright Chromium (PLAYWRIGHT_BROWSERS_PATH is honored).
"""

import json
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import mailwatch

from PIL import Image, ImageDraw, ImageFilter, ImageFont
from fpdf import FPDF
from fpdf.enums import XPos, YPos
from playwright.sync_api import sync_playwright

try:
    from playwright_stealth import Stealth
except ImportError:  # optional dependency, only needed by STEALTH flows
    Stealth = None

OUT_ROOT = Path(__file__).resolve().parent.parent / "out"
USER_DIR = Path(__file__).resolve().parent.parent / "user"
SECRETS_DIR = USER_DIR / "secrets"
PROFILE_ROOT = USER_DIR / "profiles"
IMPORT_DIR = USER_DIR / "import"
CONTACT_PATH = SECRETS_DIR / "contact.json"


def installed_chrome_major():
    try:
        out = subprocess.check_output(["google-chrome", "--version"],
                                      text=True, timeout=5)
        m = re.search(r"(\d+)\.", out)
        return int(m.group(1)) if m else None
    except Exception:
        return None


def matching_saved_ua(ua_path):
    """Saved User-Agent if its Chrome major matches installed Chrome, else None."""
    ua_path = Path(ua_path)
    if not ua_path.exists():
        return None
    saved = ua_path.read_text(encoding="utf-8").strip().strip("'\"")
    m = re.search(r"Chrome/(\d+)", saved)
    chrome_major = installed_chrome_major()
    if saved and m and chrome_major and int(m.group(1)) == chrome_major:
        return saved
    return None


def import_cookies(context, path, skip_clearance=False):
    """Import Netscape-format cookies from path into a browser context."""
    path = Path(path)
    if not path.exists():
        return 0
    cookies = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) != 7:
            continue
        domain, _flag, cpath, secure, expires, name, value = parts
        if skip_clearance and name == "cf_clearance":
            continue
        cookie = {"name": name, "value": value, "domain": domain,
                  "path": cpath, "secure": secure.upper() == "TRUE"}
        if expires.isdigit() and int(expires) > 0:
            cookie["expires"] = int(expires)
        cookies.append(cookie)
    if cookies:
        context.add_cookies(cookies)
    return len(cookies)


def export_cookies(context, page, domain_suffix, cookie_path, ua_path):
    """Save cookies for domain_suffix (Netscape format) and the browser UA."""
    cookie_path = Path(cookie_path)
    ua_path = Path(ua_path)
    cookie_path.parent.mkdir(parents=True, exist_ok=True)
    cookies = [c for c in context.cookies()
               if c["domain"].lstrip(".").endswith(domain_suffix)]
    lines = ["# Netscape HTTP Cookie File"]
    for c in cookies:
        domain = c["domain"]
        flag = "TRUE" if domain.startswith(".") else "FALSE"
        secure = "TRUE" if c.get("secure") else "FALSE"
        exp = int(c.get("expires", 0))
        expires = str(exp) if exp > 0 else "0"
        lines.append("\t".join([domain, flag, c.get("path", "/"),
                                secure, expires, c["name"], c["value"]]))
    cookie_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    ua = page.evaluate("() => navigator.userAgent")
    ua_path.write_text(ua + "\n", encoding="utf-8")
    return len(cookies)


def profile_dir(store_name):
    """Persistent browser profile directory for PERSISTENT flows.

    Chromium's ProcessSingleton creates a SingletonLock symlink in the
    profile directory. VirtualBox shared folders (vboxsf) forbid symlink
    creation, so fall back to the user's home directory there.
    """
    probe = PROFILE_ROOT / ".symlink_probe"
    try:
        PROFILE_ROOT.mkdir(parents=True, exist_ok=True)
        probe.symlink_to("probe")
        probe.unlink()
        return PROFILE_ROOT / store_name
    except OSError:
        fallback = Path.home() / ".local" / "share" / "pregled" / "profiles"
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback / store_name

DEJAVU_DIR = Path("/usr/share/fonts/truetype/dejavu")


class UIChangedError(Exception):
    """Raised when a store UI no longer matches what the script expects."""


ACCOUNTS_PATH = SECRETS_DIR / "accounts.json"


def load_accounts():
    """Site credentials from user/secrets/accounts.json (git-crypt)."""
    if not ACCOUNTS_PATH.is_file():
        return {}
    return json.loads(ACCOUNTS_PATH.read_text(encoding="utf-8"))


def account_for(url):
    """Return {username, password} for the account key matching url."""
    key = url.split("://", 1)[-1].split("/")[0].removeprefix("www.")
    accounts = load_accounts()
    for k, v in accounts.items():
        if k == key or k.removeprefix("www.") == key:
            return v
    raise UIChangedError(f"no account in user/secrets/accounts.json for {key}")


def load_contact():
    """Customer test data from user/secrets/contact.json (single source of truth)."""
    return json.loads(CONTACT_PATH.read_text(encoding="utf-8"))


# Test customer data from user/secrets/contact.json (Cyrillic on purpose).
CONTACT = load_contact()
_LATIN = CONTACT.get("latin", {})

FIRST_NAME = CONTACT["first_name"]            # Ime
LAST_NAME = CONTACT["last_name"]              # Prezime
NAME = f"{FIRST_NAME} {LAST_NAME}"            # Ime i prezime
STREET = CONTACT["street"]                    # Ulica
STREET_NO = CONTACT["street_no"]              # Broj
ADDRESS = f"{STREET} {STREET_NO}"             # Ulica i broj (single-field sites)
CITY = CONTACT["city"]                        # Grad / Mesto
COUNTRY = CONTACT.get("country", "Србија")    # Država
ZIP = CONTACT["zip"]                          # Poštanski broj
PHONE = CONTACT["phone"]                      # Broj telefona
PHONE_DIGITS = re.sub(r"\D", "", PHONE)       # digits only, with leading 0
PHONE_LOCAL = PHONE_DIGITS.lstrip("0")        # national number (sites with +381 prefix)
PHONE_INTL = f"+381{PHONE_LOCAL}"             # international format
EMAIL = CONTACT.get("email") or mailwatch.load_config().get("username", "")

# Latin control values (prove a rejection is specific to the script).
FIRST_NAME_LATIN = _LATIN["first_name"]
LAST_NAME_LATIN = _LATIN["last_name"]
NAME_LATIN = f"{FIRST_NAME_LATIN} {LAST_NAME_LATIN}"
STREET_LATIN = _LATIN["street"]
ADDRESS_LATIN = f"{STREET_LATIN} {STREET_NO}"
CITY_LATIN = _LATIN["city"]
COUNTRY_LATIN = _LATIN.get("country", "Srbija")
CITY_CONTROL = _LATIN.get("city_control", CITY_LATIN)
STREET_QUERY_LATIN = STREET_LATIN.split()[-1]

# Generic search terms; the first one that returns products is used, so the
# flows survive normal inventory changes.
SEARCH_TERMS = ["miš", "tastatura", "USB"]


CONSENT_SELECTORS = [
    "#onetrust-accept-btn-handler",
    "#CybotCookiebotDialogBodyLevelButtonLevelOptinAllowAll",
    "#CybotCookiebotDialogBodyButtonAccept",
    "#eu-cookie-ok",
    ".cky-btn-accept",
    ".cookie-banner-btn-allow",
    "dialog.cookie-banner button:has-text('Prihvati sve')",
    ":is(button, a, [role=button]):has-text('Prihvati sve')",
    ":is(button, a, [role=button]):has-text('DOZVOLI KOLAČIĆE')",
    ":is(button, a, [role=button]):has-text('Prihvatam sve')",
    ":is(button, a, [role=button]):has-text('Prihvati kolačiće')",
    ":is(button, a, [role=button]):has-text('Prihvatam')",
    ":is(button, a, [role=button]):has-text('Prihvati')",
    ":is(button, a, [role=button]):has-text('Slažem se')",
    ":is(button, a, [role=button]):has-text('Samo neophodni kolačići')",
    ":is(button, a, [role=button]):has-text('Samo neophodni')",
    ":is(button, a, [role=button]):has-text('Samo neophodno')",
    ":is(button, a, [role=button]):has-text('Razumem')",
    "[class*=cookie i] :is(button, a):has-text('OK')",
    "[id*=cookie i] :is(button, a):has-text('OK')",
    "[class*=consent i] :is(button, a):has-text('OK')",
    ":is(button, a):has-text('Accept all')",
]


def accept_cookies(page):
    """Click a visible cookie-consent accept button if one is shown."""
    for sel in CONSENT_SELECTORS:
        try:
            loc = page.locator(sel).first
            if loc.count() and loc.is_visible():
                loc.click(timeout=2000)
                page.wait_for_timeout(800)
                return sel
        except Exception:
            continue
    return None


CHECKOUT_FIELD_HINT = (
    "input[name*=first i], input[name*=last i], input[name*=street i], "
    "input[name*=address i], input[name*=city i], input[name*=email i], "
    "#firstName, #cart_onepage_firstname, #billing_name, #cartForm, "
    "input[placeholder='Puno ime'], #checkout_form_submit, "
    "input[placeholder='Pretražite adresu...'], #street"
)


def dismiss_popups(page):
    """Accept cookie banners and close non-checkout popups before screenshots.

    Never reloads the page (filled checkout values must survive) and never
    closes a dialog that contains the checkout form itself (e.g. LC Waikiki).
    """
    accept_cookies(page)
    try:
        page.evaluate("""(checkoutSel) => {
          const vis = el => {
            const r = el.getBoundingClientRect();
            const cs = getComputedStyle(el);
            return r.width > 0 && r.height > 0 && cs.display !== 'none' &&
                   cs.visibility !== 'hidden' && Number(cs.opacity) > 0;
          };
          try {
            if (window.Mautic && window.Mautic.closeFocusModal)
              window.Mautic.closeFocusModal('modal');
          } catch (e) {}
          document.querySelectorAll(
            '.mf-modal-overlay, .mf-modal-iframe, .datepicker-dropdown, ' +
            '.modals-overlay, .modal-backdrop').forEach(e => e.remove());
          document.querySelectorAll('.MauticFocusModal, .modal-open')
            .forEach(e => { e.classList.remove('MauticFocusModal', 'modal-open'); });

          const popupSel = '[role=dialog], .modal, .popup, .newsletter-popup, ' +
            '.ui-dialog, [class*=newsletter-modal i], [class*=promo-modal i], ' +
            '[class*=upsell i], [class*=modalpopup i]';
          for (const el of document.querySelectorAll(popupSel)) {
            if (!vis(el) || el.querySelector(checkoutSel)) continue;
            let close = el.querySelector(
              '[aria-label*=close i], [data-dismiss=modal], [data-bs-dismiss=modal], ' +
              '.modal-close, .popup-close, .nb-btn-close, .close, ' +
              'button[aria-label*=zatvori i]');
            if (!close || !vis(close)) {
              close = Array.from(el.querySelectorAll('button, a, span, [role=button]'))
                .find(b => vis(b) && /^(x|×|✕)$/i.test((b.innerText || '').trim()));
            }
            if (close && vis(close)) close.click();
            else el.style.setProperty('display', 'none', 'important');
          }

          const chatSel = [
            '[id*=chat-widget i]', '[class*=chat-widget i]', '[class*=chatWidget]',
            '[class*=livechat i]', '[id*=tawk i]', '[class*=tawk i]',
            '[id*=intercom i]', 'iframe[src*=tawk]', 'iframe[src*=livechat]',
            'iframe[title*=chat i]', '[class*=chat-bubble i]',
            '[class*=agent-chat i]', '[class*=ai-chat i]',
            '#ctslv_bbl', '[id^=ctslv]', '#chatwoot_live_chat_widget',
            '#crisp-chatbox', '[class*=chatwoot i]', '[id*=chatwoot i]',
            '#chat-widget-container', '[id^=chat-widget]'
          ].join(',');
          for (const el of document.querySelectorAll(chatSel)) {
            if (!el.querySelector(checkoutSel)) el.style.setProperty('display', 'none', 'important');
          }

          // Fixed/sticky floating bubbles or side promo tabs near viewport edges
          // (chat launchers, back-to-top, sticky "-60%" tabs) that cover the form.
          for (const el of document.querySelectorAll('body *')) {
            if (el.matches('header, nav') || el.querySelector(checkoutSel) ||
                el.querySelector('nav, header')) continue;
            const cs = getComputedStyle(el);
            if (cs.position !== 'fixed' || !vis(el)) continue;
            const z = parseInt(cs.zIndex || '0', 10);
            if (z < 5) continue;
            const r = el.getBoundingClientRect();
            if (r.width > window.innerWidth * 0.6 || r.height > window.innerHeight * 0.8)
              continue;
            if (el.tagName === 'IFRAME' &&
                /recaptcha|turnstile|hcaptcha/i.test(el.src + ' ' + el.title))
              continue;
            const t = (el.innerText || '').trim();
            const edge = r.right > window.innerWidth - 90 ||
                         r.left < 90 || r.bottom > window.innerHeight - 60;
            if (edge && (r.width < 420 && r.height < 260) &&
                !/kolačić|cookie|прихват|prihvat|nastavi|поручи|poruč|naruč|plaćanje|sledeći|sačuv|сачув|dodaj|potvrdi|kupovin/i.test(t)) {
              if (el.tagName === 'IFRAME' || !el.querySelector('input, select, textarea'))
                el.style.setProperty('display', 'none', 'important');
            }
          }
          let st = document.getElementById('pregled-popup-style');
          if (!st) {
            st = document.createElement('style');
            st.id = 'pregled-popup-style';
            st.textContent = [
              '#ctslv_bbl', '[id^=ctslv]', '#chat-widget-container',
              '[id^=chat-widget]', '.item.item-main.bottom-left', '.open-promo',
              'button.positive-logo', '.mf-modal-overlay', '.mf-modal-iframe',
              'iframe[src*=tawk]', 'iframe[src*=livechat]'
            ].join(',') + '{display:none !important;}';
            document.head.appendChild(st);
          }
          if (!document.querySelector('[role=dialog] form, .modal.show form'))
            document.body.style.overflow = '';
        }""", CHECKOUT_FIELD_HINT)
    except Exception:
        pass


class ChromeSessionFlow:
    """Base for persistent real-Chrome flows using user/import/ sessions."""

    HEADED = True
    PERSISTENT = True
    CHANNEL = "chrome"
    LOCALE = "sr-Latn"

    def __init__(self):
        self.UA = matching_saved_ua(IMPORT_DIR / f"{self.STORE_NAME}_ua.txt")

    def load_session(self, context):
        return import_cookies(
            context, IMPORT_DIR / f"{self.STORE_NAME}_cookies.txt")


CYRILLIC_UI_THRESHOLD = 0.80


def classify_script(text):
    """Classify visible page text as latin / cyrillic / both (>80% cyrillic)."""
    cyr = len(re.findall(r"[Ѐ-ӿ]", text))
    lat = len(re.findall(r"[A-Za-zÀ-ž]", text))
    if cyr + lat == 0:
        raise UIChangedError("no readable text on homepage")
    share = cyr / (cyr + lat)
    if share < 0.05:
        return "latin", cyr, lat
    if share > CYRILLIC_UI_THRESHOLD:
        return "cyrillic", cyr, lat
    return "both", cyr, lat


CYRILLIC_SWITCHER_SELECTORS = [
    ".languages a[href*='lang=sr']:not([href*='Latn'])",
    ".language-li#sr a",
    "a:has-text('Ћирилица')",
    "button:has-text('Ћирилица')",
    "[data-script='cyrillic']",
    "a[href*='script=cyrillic' i]",
]


def detect_cyrillic_ui(page, script, cyr, lat):
    """Return (by_default, available, note) for the site's Cyrillic UI.

    by_default is True when a fresh visitor lands on a page with >80% Cyrillic
    letters (allowing Latin brand names / currency codes). When the landing
    page is Latin, check whether a Serbian Cyrillic switcher is offered.
    """
    if script == "cyrillic":
        return True, "yes", (
            f"почетна страница се подразумевано отвара на ћирилици "
            f"({cyr} ћириличних / {lat} латиничних слова)")
    for sel in CYRILLIC_SWITCHER_SELECTORS:
        loc = page.locator(sel).first
        try:
            if loc.count() and loc.is_visible():
                label = (loc.inner_text() or "").strip()
                href = loc.get_attribute("href") or ""
                detail = label or sel
                if href:
                    detail += f" ({href})"
                return False, "yes", (
                    "подразумевано латиница; српска ћирилица је доступна "
                    f"кроз избор језика/писма: {detail}")
        except Exception:
            continue
    return False, "no", "подразумевано латиница; ћирилична верзија није понудђена"


def enable_cyrillic_ui(page, run):
    """Switch a bilingual site to Cyrillic before the checkout walk.

    Captures cyrillic_ui_option on the actual Cyrillic page rather than the
    Latin landing page with a switcher.
    """
    selectors = CYRILLIC_SWITCHER_SELECTORS + ["button.lang-switch"]
    for sel in selectors:
        loc = page.locator(sel).first
        try:
            if not loc.count() or not loc.is_visible():
                continue
            label = (loc.inner_text() or "").strip()
            href = loc.get_attribute("href") or ""
            if href:
                loc.click()
                page.wait_for_load_state("domcontentloaded")
                page.wait_for_timeout(4000)
            elif label.lower() not in ("latinica", "латиница"):
                loc.click()
                page.wait_for_timeout(2000)
            dismiss_popups(page)
            _, cyr, lat = classify_script(page.inner_text("body"))
            run.notes.append(
                f"пре наручбенице изабрана ћирилица ({label or sel}): "
                f"{cyr} ћириличних / {lat} латиничних слова")
            run.shot("cyrillic_ui_option")
            return True
        except Exception as e:
            run.notes.append(f"избор ћирилице није успео ({sel}): {e}")
    return False


def cyrillic_ui_verdict(card):
    """'default' (lands on Cyrillic) | 'optional' (switcher) | 'none'."""
    if "cyrillic_ui_default" in card or "cyrillic_ui_available" in card:
        if card.get("cyrillic_ui_default") == "yes":
            return "default"
        if card.get("cyrillic_ui_available") == "yes":
            return "optional"
        return "none"
    return {"cyrillic": "default", "both": "optional",
            "latin": "none"}[card["site_script"]]


def _load_font(size):
    try:
        return ImageFont.truetype(str(DEJAVU_DIR / "DejaVuSans.ttf"), size)
    except OSError:
        return ImageFont.load_default()


EVIDENCE_LABELS = {
    "site_script": "Писмо и интерфејс сајта",
    "cyrillic_ui_option": "Ћирилични интерфејс",
    "cyrillic_name": "Име и презиме",
    "cyrillic_address": "Адреса",
    "cyrillic_city": "Град и држава",
    "checkout_ready": "Наручбеница",
    "payment_step": "Корак плаћања",
    "error_state": "Грешка у току",
}

FIELD_NAMES = {"name": "име и презиме", "address": "адреса", "city name": "град и држава"}
VALIDATION_NAMES = {"name": "име и презиме", "address": "адресу", "city name": "град и држава"}

# Checkout inputs that hold the customer's email / phone; blurred on evidence
# screenshots so the published images reveal no personal data.
SENSITIVE_SELECTOR = (
    "input[type=email], input[name*=email i], input[id*=email i], "
    "input[type=tel], input[name*=phone i], input[id*=phone i], "
    "input[name*=tel i], input[id*=tel i], input[name*=mobile i]"
)


def _problem_lines(draw, problem, width):
    font = _load_font(18)
    words = problem.split()
    lines, cur = [], ""
    for word in words:
        trial = f"{cur} {word}".strip()
        if cur and draw.textlength(trial, font=font) > width - 32:
            lines.append(cur)
            cur = word
        else:
            cur = trial
    if cur:
        lines.append(cur)
    return lines, font


PROBLEM_TONES = {
    "yes": ("#22a447", "#d7f5e4", "#0a7d43"),
    "no": ("#e03131", "#fde2e2", "#b91c1c"),
    "partial": ("#e07b12", "#fdf0d0", "#b45309"),
}

_VERDICT_RANK = {"yes": 0, "partial": 1, "no": 2}


def as_verdict(value):
    if value in ("yes", "partial", "no"):
        return value
    return "yes" if value else "no"


def combine_verdicts(*values):
    """Worst of the given verdicts; None means the sub-field is absent."""
    present = [as_verdict(v) for v in values if v is not None]
    if not present:
        return "no"
    return max(present, key=_VERDICT_RANK.get)


def list_problem(field, partial=False):
    """Standard explanation for a Latin-only dropdown/autocomplete list."""
    name = FIELD_NAMES.get(field, field).capitalize()
    if partial:
        return (f"{name} дозвољава одабир из предефинисане листе вредности "
                "која нема ћириличне називе, сајт дозвољава унос произвољних "
                "вредности (ван предефинисане листе) па је могуће унети и "
                "произвољни назив ћирилицом.")
    return (f"{name} дозвољава одабир из предефинисане листе вредности "
            "која нема ћириличне називе.")


def validation_problem(field):
    """Standard explanation when site validation rejects Cyrillic characters."""
    name = VALIDATION_NAMES.get(field, FIELD_NAMES.get(field, field))
    return f"Сајт одбија ћириличне знакове у пољима за {name}."


def draw_problem(img, boxes=(), problem=None, header=70, tone="no"):
    """Insert a Cyrillic problem callout under the header and field boxes.

    boxes are viewport-relative (x, y, width, height) tuples below `header`.
    tone is 'no' (red) or 'partial' (orange, matching the main view pills).
    """
    box_color, bg_color, ink_color = PROBLEM_TONES.get(tone, PROBLEM_TONES["no"])
    img = img.convert("RGB")
    lines, font = (_problem_lines(ImageDraw.Draw(img), problem, img.width)
                   if problem else ([], None))
    extra = len(lines) * 24 + 16 if lines else 0
    if not extra and not boxes:
        return img
    out = Image.new("RGB", (img.width, img.height + extra), "white")
    out.paste(img.crop((0, 0, img.width, header)), (0, 0))
    out.paste(img.crop((0, header, img.width, img.height)), (0, header + extra))
    draw = ImageDraw.Draw(out)
    if lines:
        draw.rectangle((0, header, out.width, header + extra), fill=bg_color)
        y = header + 8
        for line in lines:
            draw.text((16, y), line, fill=ink_color, font=font)
            y += 24
    for x, y, w, h in boxes:
        draw.rectangle((max(0, x - 3), header + extra + y - 3,
                        min(out.width - 1, x + w + 3),
                        min(out.height - 1, header + extra + y + h + 3)),
                       outline=box_color, width=4)
    return out


def measure_visible_boxes(page, selector):
    """Viewport (x, y, w, h) boxes of visible elements matching a selector."""
    try:
        rects = page.evaluate(
            """sel => {
              const out = [], seen = new Set();
              for (const el of document.querySelectorAll(sel)) {
                const r = el.getBoundingClientRect();
                const cs = getComputedStyle(el);
                if (cs.display === 'none' || cs.visibility === 'hidden') continue;
                if (r.width < 4 || r.height < 4) continue;
                if (r.bottom < 10 || r.top > window.innerHeight - 10 ||
                    r.right < 10 || r.left > window.innerWidth - 10) continue;
                const x = Math.max(0, r.x), y = Math.max(0, r.y);
                const w = Math.min(window.innerWidth, r.right) - x;
                const h = Math.min(window.innerHeight, r.bottom) - y;
                const key = [Math.round(x), Math.round(y),
                             Math.round(w), Math.round(h)].join(',');
                if (!seen.has(key)) { seen.add(key); out.push([Math.round(x),
                  Math.round(y), Math.round(w), Math.round(h)]); }
              }
              return out;
            }""", selector)
    except Exception:
        return []
    return [tuple(b) for b in rects]


def annotate(raw_path, final_path, evidence_name, url, boxes=(), problem=None,
             tone="no", blur_boxes=()):
    """Add the required header (url, date/time, evidence name) above a
    screenshot; blur regions holding personal data (email/phone inputs)."""
    img = Image.open(raw_path).convert("RGB")
    band = 70
    out = Image.new("RGB", (img.width, img.height + band), "white")
    out.paste(img, (0, band))
    for x, y, w, h in blur_boxes:
        x, y, w, h = int(x), int(y), int(w), int(h)
        region = out.crop((x, band + y, x + w, band + y + h))
        out.paste(region.filter(ImageFilter.GaussianBlur(12)), (x, band + y))
    draw = ImageDraw.Draw(out)
    font = _load_font(20)
    stamp = datetime.now().astimezone().isoformat(sep=" ", timespec="seconds")
    label = EVIDENCE_LABELS.get(evidence_name, evidence_name)
    draw.text((12, 8), f"Доказ: {label}", fill="black", font=font)
    draw.text((12, 38), f"{url}  |  {stamp}", fill="black", font=font)
    draw_problem(out, boxes=boxes, problem=problem, header=band,
                 tone=tone).save(final_path, quality=85)


class SiteRun:
    """Per-store run context handed to flow.run()."""

    def __init__(self, page, store_name):
        self.page = page
        self.out_dir = OUT_ROOT / store_name
        self.shots_dir = self.out_dir / "screenshots"
        self.shots_dir.mkdir(parents=True, exist_ok=True)
        self.evidence = {}
        self.notes = []
        for old in self.shots_dir.iterdir():
            if old.suffix.lower() in (".png", ".jpg", ".jpeg"):
                old.unlink()

    def shot(self, evidence_name, scroll_to=None, highlight=None, problem=None,
             tone="no"):
        """Viewport screenshot with header band; registers it as evidence.

        `highlight` may be a single Locator or a list/tuple of Locators (e.g.
        both Ime and Prezime, or Grad and Država); each gets its own box.
        """
        dismiss_popups(self.page)
        highlights = []
        if highlight is not None:
            if isinstance(highlight, (list, tuple)):
                highlights = [h for h in highlight if h is not None]
            else:
                highlights = [highlight]
        anchor = scroll_to
        if anchor is None and highlights:
            anchor = highlights[0]
        if anchor is not None:
            self._scroll_anchor_clear(anchor, timeout=3000)
        vh = self.page.viewport_size["height"]
        for loc in highlights:
            try:
                if not loc.count():
                    continue
                loc.first.evaluate(
                    """el => {
                      const cs = getComputedStyle(el);
                      const r0 = el.getBoundingClientRect();
                      const hidden = cs.display === 'none' ||
                        cs.visibility === 'hidden' || Number(cs.opacity) === 0 ||
                        el.offsetParent === null || r0.width < 40 || r0.height < 15;
                      let target = el;
                      if (hidden) {
                        let cur = el.parentElement, fallback = null;
                        while (cur && cur !== document.body) {
                          const r = cur.getBoundingClientRect();
                          const c = getComputedStyle(cur);
                          const ok = r.width >= 80 && r.height >= 20 &&
                            r.height <= 120 && r.left >= -20 &&
                            r.left < window.innerWidth &&
                            c.display !== 'none' && c.visibility !== 'hidden';
                          if (ok) {
                            if (/control|select|combobox|input|field|trigger/i
                                .test(cur.className + ' ' + cur.getAttribute('role'))) {
                              target = cur;
                              break;
                            }
                            if (!fallback) fallback = cur;
                          }
                          cur = cur.parentElement;
                        }
                        if (target === el && fallback) target = fallback;
                      }
                      target.setAttribute('data-pregled-box', '1');
                    }""")
            except Exception:
                pass
        # Keep the anchor in view (scroll back if a secondary field moved us).
        if anchor is not None:
            self._scroll_anchor_clear(anchor, timeout=2000)
        measured = self.page.evaluate("""() => {
          const out = [], seen = new Set();
          document.querySelectorAll('[data-pregled-hl]')
            .forEach(e => e.removeAttribute('data-pregled-hl'));
          for (const el of document.querySelectorAll('[data-pregled-box]')) {
            el.removeAttribute('data-pregled-box');
            const r = el.getBoundingClientRect();
            const cs = getComputedStyle(el);
            if (cs.display === 'none' || cs.visibility === 'hidden') continue;
            if (r.width < 4 || r.height < 4) continue;
            if (r.bottom < 10 || r.top > window.innerHeight - 10 ||
                r.right < 10 || r.left > window.innerWidth - 10) continue;
            const x = Math.max(0, r.x), y = Math.max(0, r.y);
            const w = Math.min(window.innerWidth, r.right) - x;
            const h = Math.min(window.innerHeight, r.bottom) - y;
            const key = [Math.round(x), Math.round(y), Math.round(w), Math.round(h)].join(',');
            if (!seen.has(key)) { seen.add(key); out.push([x, y, w, h]); }
          }
          return out;
        }""")
        boxes = [tuple(b) for b in measured]
        blur_boxes = measure_visible_boxes(self.page, SENSITIVE_SELECTOR)
        raw = self.shots_dir / f".raw_{evidence_name}.png"
        final = self.shots_dir / f"{evidence_name}.jpg"
        self.page.screenshot(path=str(raw))
        annotate(raw, final, evidence_name, self.page.url,
                 boxes=boxes, problem=problem, tone=tone, blur_boxes=blur_boxes)
        raw.unlink()
        rel = f"screenshots/{evidence_name}.jpg"
        self.evidence[evidence_name] = rel
        return rel

    def _scroll_anchor_clear(self, anchor, timeout=3000):
        """Scroll the anchor into view; if a sticky header or viewport edge
        covers it, center it vertically so the field and box stay visible."""
        try:
            anchor.first.scroll_into_view_if_needed(timeout=timeout)
            self.page.wait_for_timeout(300)
            anchor.first.evaluate("""el => {
              const r = el.getBoundingClientRect();
              if (r.width < 2 || r.height < 2) return;
              const cx = Math.max(1, Math.min(window.innerWidth - 2, r.x + r.width / 2));
              const cy = Math.max(1, Math.min(window.innerHeight - 2, r.y + r.height / 2));
              const top = document.elementFromPoint(cx, cy);
              const lbl = el.closest('label');
              const covered = top && top !== el && !el.contains(top) &&
                              !top.contains(el) && !(lbl && lbl.contains(top));
              if (covered || r.top < 4 || r.bottom > window.innerHeight - 4) {
                el.scrollIntoView({block: 'center', inline: 'nearest',
                                   behavior: 'instant'});
              }
            }""")
            self.page.wait_for_timeout(250)
        except Exception:
            pass


def by_label(page, label):
    """Locate a visible input/textarea/select by its label or placeholder.
    Each call uses a distinct marker so several by_label locators can be
    highlighted together in one shot(); shot() clears the markers."""
    by_label._seq = getattr(by_label, "_seq", 0) + 1
    token = str(by_label._seq)
    page.evaluate(
        """([label, token]) => {
          const clean = s => (s || '').replace(/\\*$/, '').trim().toLowerCase();
          for (const inp of document.querySelectorAll('input, textarea, select')) {
            if (!inp.offsetParent ||
                ['hidden','checkbox','radio','submit','button'].includes(inp.type))
              continue;
            let l = inp.labels && inp.labels[0] ? clean(inp.labels[0].innerText)
                    : clean(inp.placeholder);
            if (!l && inp.parentElement) {
              const prev = inp.parentElement.previousElementSibling ||
                           inp.previousElementSibling;
              if (prev && prev.tagName === 'LABEL') l = clean(prev.innerText);
            }
            if (l === clean(label) || l.startsWith(clean(label))) {
              inp.setAttribute('data-pregled-hl', token);
              return;
            }
          }
        }""", [label, token])
    return page.locator(f"[data-pregled-hl='{token}']")


def fill_verified(loc, value, retries=2, wait_ms=400):
    """Fill an input, verify the value stuck after blur, and retry if a late
    page/AJAX update wiped or truncated it. Returns the kept value."""
    kept = ""
    for _ in range(retries + 1):
        loc.fill(value)
        loc.press("Tab")
        loc.page.wait_for_timeout(wait_ms)
        kept = loc.input_value()
        if kept == value:
            return kept
    return kept


def shot_field(run, evidence_name, loc, verdict, problem=None):
    """Screenshot checked checkout field(s) with verdict-colored rectangles."""
    tone = as_verdict(verdict)
    first = loc[0] if isinstance(loc, (list, tuple)) and loc else loc
    run.shot(evidence_name, scroll_to=first, highlight=loc,
             problem=problem, tone=tone)


_NOT_PHONE = (
    ":not([name*='phone' i]):not([id*='phone' i]):not([name*='tel' i])"
    ":not([id*='tel' i]):not([name*='prefix' i]):not([id*='prefix' i])"
)
COUNTRY_CONTROL_SEL = ", ".join(sel + _NOT_PHONE for sel in (
    "select[name*='country' i]:visible:not([disabled])",
    "select[id*='country' i]:visible:not([disabled])",
    "select[id*='drzava' i]:visible:not([disabled])",
    "select[name*='drzava' i]:visible:not([disabled])",
    "input[name*='country' i]:visible:not([type=hidden]):not([disabled]):not([readonly])",
    "input[id*='country' i]:visible:not([type=hidden]):not([disabled]):not([readonly])",
    "input[name*='drzava' i]:visible:not([type=hidden]):not([disabled]):not([readonly])",
    "input[id*='drzava' i]:visible:not([type=hidden]):not([disabled]):not([readonly])",
    "input[name*='zemlja' i]:visible:not([type=hidden]):not([disabled]):not([readonly])",
    "input[id*='zemlja' i]:visible:not([type=hidden]):not([disabled]):not([readonly])",
    "input[placeholder*='država' i]:visible:not([disabled]):not([readonly])",
    "input[placeholder*='држава' i]:visible:not([disabled]):not([readonly])",
    "input[aria-label*='država' i]:visible:not([disabled]):not([readonly])",
    "button[id*='country' i]:visible:not([disabled])",
    "[role=combobox][id*='country' i]:visible:not([disabled])",
    "[role=combobox][id*='drzava' i]:visible:not([disabled])",
    "[role=combobox][aria-label*='država' i]:visible:not([disabled])",
))

COUNTRY_OPTION_SEL = (
    "[role=option]:visible, [role=listbox]:visible li:visible, "
    "[role=listbox]:visible button:visible, "
    "ul[q='slot=body'] button:visible, ul[q='slot=body'] li:visible, "
    "[data-radix-collection-item]:visible, [cmdk-item]:visible, "
    ".ss-option:visible, .tt-suggestion:visible, "
    "[id*=react-select][id*=option]:visible, [id*=downshift][role=option]:visible"
)


def find_country_field(page, near=None):
    """Return a visible, editable country control in checkout, or None.

    When `near` (the city locator) is given, prefer the country control inside
    the same <form>/checkout section. Readonly/disabled fields and phone
    prefix selectors are not country inputs.
    """
    if near is not None:
        try:
            first = near[0] if isinstance(near, (list, tuple)) else near
            first.first.evaluate(
                "e => e.setAttribute('data-pregled-near', '1')")
        except Exception:
            pass
    found = page.evaluate("""(sel) => {
      document.querySelectorAll('[data-pregled-country]')
        .forEach(e => e.removeAttribute('data-pregled-country'));
      const nearEl = document.querySelector('[data-pregled-near]');
      let scope = document;
      if (nearEl) {
        scope = nearEl.closest('form') || nearEl.closest('main') || document;
        nearEl.removeAttribute('data-pregled-near');
      }
      const bad = el => !el || !el.offsetParent || el.matches(
        'input[type=hidden], [disabled], [readonly], [name*=phone i], [id*=phone i], ' +
        '[name*=tel i], [id*=tel i], [name*=prefix i], [id*=prefix i]') ||
        (el.value || '').trim().startsWith('+');
      const pick = root => {
        if (!root || !root.querySelectorAll) return null;
        for (const el of root.querySelectorAll(sel)) {
          if (!bad(el)) return el;
        }
        return null;
      };
      let ctrl = pick(scope);
      if (!ctrl && scope !== document) ctrl = pick(document);
      if (ctrl) { ctrl.setAttribute('data-pregled-country', '1'); return true; }
      const clean = s => (s || '').replace(/[*:]/g, '').trim().toLowerCase();
      const names = ['država', 'држава', 'zemlja', 'земља', 'country'];
      const ctrlSel = 'select, input:not([type=hidden]), button, [role=combobox]';
      for (const root of (scope === document ? [document] : [scope, document])) {
        for (const lab of root.querySelectorAll('label, legend')) {
          if (lab.children.length > 2 || !names.includes(clean(lab.innerText))) continue;
          let c = lab.htmlFor ? document.getElementById(lab.htmlFor) : null;
          if (!c && lab.nextElementSibling && lab.nextElementSibling.matches(ctrlSel))
            c = lab.nextElementSibling;
          if (!c && lab.parentElement && lab.parentElement.querySelectorAll('label').length <= 1)
            c = lab.parentElement.querySelector(ctrlSel);
          if (bad(c)) continue;
          c.setAttribute('data-pregled-country', '1');
          return true;
        }
      }
      return false;
    }""", COUNTRY_CONTROL_SEL.replace(":visible", ""))
    return page.locator("[data-pregled-country='1']") if found else None


def check_country(page, near=None):
    """Test Cyrillic entry in the checkout country field, if one exists.

    Returns (verdict, loc, reason) where verdict is 'yes' | 'partial' | 'no',
    or (None, None, None) when the site has no visible country input.
    reason is 'list' (Latin-only options), 'list_free' (Latin list + free
    Cyrillic text allowed), 'validation' (rejected/wiped), or None ('yes').
    """
    loc = find_country_field(page, near=near)
    if loc is None:
        return None, None, None
    tag = loc.evaluate("e => e.tagName.toLowerCase()")
    if tag == "select":
        options = loc.evaluate(
            "e => Array.from(e.options).map(o => ({v: o.value, t: o.textContent.trim()}))")
        cyr = next((o for o in options
                    if re.search(r"србија", o["t"], re.I)), None)
        if cyr:
            loc.select_option(value=cyr["v"])
            page.wait_for_timeout(500)
            return "yes", loc, None
        return "no", loc, "list"

    original = loc.input_value()
    has_popup_list = loc.evaluate(
        "e => e.getAttribute('role') === 'combobox' || "
        "!!e.getAttribute('aria-autocomplete') || "
        "!!e.getAttribute('aria-haspopup')")
    if not has_popup_list:
        try:
            loc.click()
            page.wait_for_timeout(400)
            has_popup_list = loc.evaluate(
                "e => { let p = e.parentElement; "
                "for (let i = 0; i < 3 && p; i++, p = p.parentElement) "
                "if (p.querySelector('ul[q=\"slot=body\"], [role=listbox], " +
                "'[class*=dropdown-menu]')) return true; "
                "return false; }")
        except Exception:
            pass

    def type_query(q):
        nonlocal has_popup_list
        loc.click()
        loc.press("Control+A")
        loc.press("Backspace")
        loc.press_sequentially(q, delay=60)
        page.wait_for_timeout(1500)
        opts = page.locator(COUNTRY_OPTION_SEL)
        if opts.count():
            has_popup_list = True
        return opts

    try:
        # Latin control first so we know how the widget behaves.
        latin_opts = type_query(COUNTRY_LATIN)
        if latin_opts.count():
            latin_opts.filter(has_text=COUNTRY_LATIN).first.click()
            page.wait_for_timeout(600)
        cyr_opts = type_query(COUNTRY)
        cyr_pick = cyr_opts.filter(has_text=COUNTRY) if cyr_opts.count() else None
        if cyr_pick is not None and cyr_pick.count():
            cyr_pick.first.click()
            page.wait_for_timeout(600)
            return "yes", loc, None
        page.keyboard.press("Escape")
        loc.press("Tab")
        page.wait_for_timeout(600)
        kept = loc.input_value()
        errs = field_errors(page)
        bad = " | ".join(f"{h} {m}" for h, m in errs).lower()
        rejected = any(k in bad for k in ("country", "država", "drzava",
                                          "држава", "zemlja", "земља"))
        if kept.strip() == COUNTRY and not rejected:
            return ("partial", loc, "list_free") if has_popup_list else ("yes", loc, None)
        return "no", loc, "list" if has_popup_list else "validation"
    except Exception:
        return "no", loc, "validation"
    finally:
        try:
            if original:
                loc.click()
                loc.press("Control+A")
                loc.press("Backspace")
                loc.press_sequentially(original, delay=50)
                page.wait_for_timeout(1000)
                opts = page.locator(COUNTRY_OPTION_SEL)
                if opts.count():
                    opts.filter(has_text=original).first.click()
                else:
                    page.keyboard.press("Escape")
                    loc.press("Tab")
                page.wait_for_timeout(400)
        except Exception:
            pass


def shot_city_country(run, city_loc, city_verdict, city_reason="auto",
                      country=None):
    """Check the country field (if any), combine with city (worst-of), and
    capture cyrillic_city highlighting both fields.

    city_reason: 'list' (Latin-only list, no free text), 'list_free' (Latin
    list + free Cyrillic accepted), 'validation' (validator rejects Cyrillic),
    None (no problem), or 'auto' (list if not accepted, else None).
    country: optional precomputed (verdict, loc, reason) from check_country().
    """
    page = run.page
    if country is None:
        country = check_country(page, near=city_loc)
    c_verdict, c_loc, c_reason = country
    combined = combine_verdicts(city_verdict, c_verdict)
    reasons = []
    if as_verdict(city_verdict) != "yes":
        reasons.append("list" if city_reason == "auto" else city_reason)
    if c_verdict is not None and as_verdict(c_verdict) != "yes":
        reasons.append(c_reason)
    problem = None
    if combined != "yes":
        if "validation" in reasons and "list" not in reasons and "list_free" not in reasons:
            problem = validation_problem("city name")
        elif "list" in reasons:
            problem = list_problem("city name")
        elif "list_free" in reasons:
            problem = list_problem("city name", partial=True)
        else:
            problem = validation_problem("city name")
    if isinstance(city_loc, (list, tuple)):
        locs = [loc for loc in city_loc if loc is not None]
    else:
        locs = [city_loc] if city_loc is not None else []
    if c_loc is not None:
        locs.append(c_loc)
    if c_verdict is not None:
        run.notes.append(
            f"поље 'држава' <- {COUNTRY!r}: " + {
                "yes": "прихваћено",
                "partial": "листа без ћирилице, али произвољан унос ћирилицом прихваћен",
                "no": "ОДБИЈЕНО (листа/валидација без ћирилице)",
            }[as_verdict(c_verdict)])
    shot_field(run, "cyrillic_city", locs, combined, problem=problem)
    return combined


def write_json(run, scorecard):
    (run.out_dir / "scorecard.json").write_text(
        json.dumps(scorecard, ensure_ascii=False, indent=2) + "\n")


SCRIPT_NAMES = {"latin": "латиница", "cyrillic": "ћирилица", "both": "оба"}
VERDICT_NAMES = {"yes": "да", "no": "не", "partial": "делимично"}
UI_NAMES = {"default": "да (подразумевано)", "optional": "делимично (избор језика)",
            "none": "не"}
DETAIL_NAMES = {"name": "име и презиме", "address": "адреса", "city name": "град и држава"}


def write_md(run, scorecard):
    lines = [
        f"# Оцена: {scorecard['site']['name']} ({scorecard['site']['url']})",
        "",
        f"Анализирано: {scorecard['generated_at']}",
        "",
        f"- **писмо сајта:** {SCRIPT_NAMES[scorecard['site_script']]}",
        f"- **ћирилични интерфејс:** "
        f"{UI_NAMES[cyrillic_ui_verdict(scorecard)]}",
        f"- **дозвољава унос ћирилице:** "
        f"{VERDICT_NAMES[scorecard['allows_cyrillic_input']]}",
        "- **детаљи уноса ћирилице:**",
    ]
    for k, v in scorecard["cyrillic_input_detail"].items():
        lines.append(f"  - {DETAIL_NAMES[k]}: {VERDICT_NAMES[v]}")
    lines += ["", "## Докази", ""]
    for name, path in scorecard["evidence"].items():
        lines.append(f"- {name}: [{path}]({path})")
    lines += ["", "## Белешке", ""] + [f"- {n}" for n in scorecard["notes"]] + [""]
    (run.out_dir / "report.md").write_text("\n".join(lines))


def write_pdf(run, scorecard):
    font_regular = str(DEJAVU_DIR / "DejaVuSans.ttf")
    font_bold = DEJAVU_DIR / "DejaVuSans-Bold.ttf"
    font_bold = str(font_bold if font_bold.exists() else DEJAVU_DIR / "DejaVuSans.ttf")

    pdf = FPDF(format="A4", unit="mm")
    pdf.set_margins(15, 15, 15)
    pdf.set_auto_page_break(True, margin=15)
    pdf.add_font("dejavu", "", font_regular)
    pdf.add_font("dejavu", "B", font_bold)

    def line(txt, size=11, bold=False, h=6):
        pdf.set_font("dejavu", "B" if bold else "", size)
        pdf.multi_cell(0, h, txt, align="L",
                       new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    site = scorecard["site"]
    pdf.add_page()
    line(f"Score card: {site['name']} ({site['url']})", 16, True, 9)
    line(f"Checked at: {scorecard['generated_at']}", 10)
    pdf.ln(4)
    line(f"site script: {scorecard['site_script']}", 12, True)
    line(f"cyrillic UI: {UI_NAMES[cyrillic_ui_verdict(scorecard)]}", 12, True)
    line(f"allows cyrillic input: {scorecard['allows_cyrillic_input']}", 12, True)
    line("cyrillic input detail:", 12, True)
    for k, v in scorecard["cyrillic_input_detail"].items():
        line(f"  - {k}: {v}")
    pdf.ln(4)
    line("Notes", 12, True)
    for n in scorecard["notes"]:
        line(f"- {n}", 9, h=5)

    pdf.add_page()
    line("Screenshot evidence", 16, True, 9)
    for i, (name, rel) in enumerate(scorecard["evidence"].items()):
        if i:
            pdf.add_page()
        pdf.set_font("dejavu", "B", 11)
        pdf.multi_cell(0, 6, name, align="L",
                       new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.image(str(run.out_dir / rel), x=15, w=180)
    pdf.output(str(run.out_dir / "report.pdf"))


def js_click(page, pattern):
    """Click the first visible button/link whose text matches regex pattern.

    Clicks via JS (closest a/button ancestor), which works for spans inside
    buttons and JS-driven SPAs. Returns the clicked text or None.
    """
    return page.evaluate(
        """(pattern) => {
          const re = new RegExp(pattern, 'i');
          const els = Array.from(document.querySelectorAll(
            'button, a, [role=button], input[type=button], input[type=submit], span'));
          const el = els.find(e => e.offsetParent &&
            re.test((e.innerText || e.value || '').trim()));
          if (el) { (el.closest('a,button') || el).click();
                    return (el.innerText || el.value || '').trim().slice(0, 60); }
          return null; }""", pattern)


def field_errors(page, root_selector="body"):
    """Collect visible validation errors as [field-hint, error-text] pairs.

    field-hint is the id/name/aria-label of the input nearest to the error
    message (empty when the error is not attached to a field).
    """
    return page.evaluate(
        """(root) => {
          const vis = el => el.offsetParent !== null;
          const errs = [];
          const rootEl = document.querySelector(root) || document.body;
          const sel = '[class*=error i], [class*=invalid i], ' +
                      '[class*=not-valid i], [role=alert]';
          for (const el of rootEl.querySelectorAll(sel)) {
            if (el.querySelector(sel)) continue;
            const t = (el.innerText || '').trim();
            if (!t || !vis(el) || t.length > 200) continue;
            let cur = el, input = null;
            for (let i = 0; i < 8 && cur && !input; i++) {
              cur = cur.parentElement;
              if (cur) input = cur.querySelector('input, select, textarea');
            }
            const hint = input ? (input.id || input.name ||
              input.getAttribute('aria-label') || input.placeholder || '') : '';
            if (!errs.some(e => e[0] === hint && e[1] === t)) errs.push([hint, t]);
          }
          return errs; }""", root_selector)


def run_site(flow):
    """Run one store flow end to end and write its score card to out/.

    Returns True on success; on UIChangedError prints the reason, saves a
    debug screenshot and returns False (so callers can exit non-zero).

    Flows may set: HEADED (bool - needs a real display, e.g. Cloudflare
    sites), LOCALE / UA (browser context settings).
    """
    with sync_playwright() as p:
        ctx_kwargs = {}
        if getattr(flow, "LOCALE", None):
            ctx_kwargs["locale"] = flow.LOCALE
        if getattr(flow, "UA", None):
            ctx_kwargs["user_agent"] = flow.UA
        browser = None
        context = None
        if getattr(flow, "PERSISTENT", False):
            # Reuse an on-disk profile across runs: returning-visitor
            # cookies/localStorage lower the Cloudflare risk score.
            context = p.chromium.launch_persistent_context(
                str(profile_dir(flow.STORE_NAME)),
                headless=not getattr(flow, "HEADED", False),
                channel=getattr(flow, "CHANNEL", None),
                viewport=getattr(flow, "VIEWPORT", None)
                or {"width": 1400, "height": 900},
                args=["--disable-blink-features=AutomationControlled"],
                **ctx_kwargs)
            page = context.pages[0] if context.pages else context.new_page()
        else:
            browser = p.chromium.launch(
                headless=not getattr(flow, "HEADED", False),
                channel=getattr(flow, "CHANNEL", None),
                args=["--disable-blink-features=AutomationControlled"])
            if ctx_kwargs:
                context = browser.new_context(
                    viewport={"width": 1400, "height": 900}, **ctx_kwargs)
                page = context.new_page()
            else:
                page = browser.new_page(viewport={"width": 1400,
                                                  "height": 900})
        if getattr(flow, "STEALTH", False):
            if Stealth is None:
                print(f"[{flow.STORE_NAME}] WARNING: flow wants STEALTH but "
                      f"playwright-stealth is not installed", file=sys.stderr)
            else:
                Stealth(
                    navigator_platform_override="Linux x86_64",
                    navigator_languages_override=("sr-Latn", "sr", "en"),
                ).apply_stealth_sync(page)
        run = SiteRun(page, flow.STORE_NAME)
        try:
            if hasattr(flow, "load_session") and context is not None:
                n = flow.load_session(context)
                if n:
                    run.notes.append(f"увезено {n} колачића из user/import/")
            # 1. Site script ----------------------------------------------
            page.goto(flow.BASE_URL, wait_until="domcontentloaded")
            if getattr(flow, "PERSISTENT", False):
                try:
                    page.evaluate("() => localStorage.clear()")
                    page.reload(wait_until="domcontentloaded")
                except Exception:
                    pass
            page.wait_for_timeout(5000)
            consent = accept_cookies(page)
            if consent:
                run.notes.append("прихваћени колачићи на почетној страни")
            dismiss_popups(page)
            script, cyr, lat = classify_script(page.inner_text("body"))
            run.shot("site_script")
            run.notes.append(f"класификација писма на основу текста почетне "
                             f"стране: {cyr} ћириличних / {lat} латиничних слова")
            ui_default, ui_available, ui_note = detect_cyrillic_ui(
                page, script, cyr, lat)
            run.notes.append(f"ћирилични интерфејс: {ui_note}")
            if ui_available == "yes" and not ui_default:
                enable_cyrillic_ui(page, run)

            # 2. Site-specific checkout walk -------------------------------
            checks = flow.run(run)

            detail = {k: as_verdict(v) for k, v in checks.items()}
            if all(v == "yes" for v in detail.values()):
                allows = "yes"
            elif all(v == "no" for v in detail.values()):
                allows = "no"
            else:
                allows = "partial"

            scorecard = {
                "site": flow.SITE,
                "generated_at": datetime.now().astimezone().isoformat(
                    sep=" ", timespec="seconds"),
                "site_script": script,
                "cyrillic_ui_default": "yes" if ui_default else "no",
                "cyrillic_ui_available": ui_available,
                "cyrillic_ui_note": ui_note,
                "allows_cyrillic_input": allows,
                "cyrillic_input_detail": {
                    "name": detail["name"],
                    "address": detail["address"],
                    "city name": detail["city name"],
                },
                "evidence": run.evidence,
                "notes": run.notes,
            }
            write_json(run, scorecard)
            write_md(run, scorecard)
            write_pdf(run, scorecard)
            print(f"[{flow.STORE_NAME}] site script: {script} | "
                  f"allows cyrillic input: {allows} | detail: {detail}")
            print(f"[{flow.STORE_NAME}] score card: {run.out_dir}")
            return True
        except UIChangedError as e:
            try:
                run.shot("error_state")
            except Exception:
                pass
            print(f"[{flow.STORE_NAME}] ERROR: store UI changed, "
                  f"aborting: {e}", file=sys.stderr)
            print(f"[{flow.STORE_NAME}] debug screenshot: "
                  f"{run.shots_dir / 'error_state.jpg'}", file=sys.stderr)
            return False
        except Exception as e:
            # a flow bug or a site quirk must not stop the other stores
            try:
                run.shot("error_state")
            except Exception:
                pass
            print(f"[{flow.STORE_NAME}] ERROR: unexpected {type(e).__name__}: "
                  f"{e}", file=sys.stderr)
            print(f"[{flow.STORE_NAME}] debug screenshot: "
                  f"{run.shots_dir / 'error_state.jpg'}", file=sys.stderr)
            return False
        finally:
            if context is not None:
                context.close()
            if browser is not None:
                browser.close()


def main(flows):
    """Entry point for runners: run all flows, exit 1 if any failed."""
    ok = True
    for flow in flows:
        ok = run_site(flow) and ok
    sys.exit(0 if ok else 1)
