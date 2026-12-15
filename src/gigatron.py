"""Automation for gigatron.rs (see pregled.py for the shared library).

Guest checkout behind Cloudflare Turnstile. Runs in a persistent browser
profile (PERSISTENT) so returning-visitor cookies accumulate across runs,
and warms the session up by browsing catalogue pages before touching the
cart - Cloudflare scores risk, and a shopper with history scores lower
than a beeline-to-checkout session. Passes on a real desktop display
(DISPLAY=:0); under Xvfb Cloudflare silently rejects the token.

Clears the persistent cart, then: product -> cart -> "Nastavi" -> Latin
control check on the address step -> Cyrillic test data (manual address
entry when the street autocomplete finds no Cyrillic match) -> payment
step. Stops before placing the order. If Cloudflare demands an interactive
puzzle, the flow aborts with UIChangedError.

Run (needs a display, HEADED):
  DISPLAY=:0 python3 src/gigatron.py            # host desktop
  DISPLAY=:99 .venv/bin/python src/gigatron.py  # Xvfb
"""

import random
from pathlib import Path

import pregled
from pregled import (CITY, CITY_LATIN, EMAIL, FIRST_NAME, FIRST_NAME_LATIN,
                      LAST_NAME, LAST_NAME_LATIN, PHONE_DIGITS, STREET,
                      STREET_LATIN, STREET_NO, UIChangedError, ZIP)

IMPORT_DIR = Path(__file__).resolve().parent.parent / "user" / "import"
# An operator-exported cookie jar (Netscape cookies.txt format) and the
# matching browser User-Agent can be dropped into user/import/. cf_clearance
# is bound to the IP + UA of the exporting browser, so both must match.
_UA_FILE = IMPORT_DIR / "gigatron_ua.txt"


class Gigatron:
    SITE = {"name": "Gigatron", "category": "shopping", "url": "gigatron.rs"}
    STORE_NAME = "gigatron"
    BASE_URL = "https://gigatron.rs"
    HEADED = True
    PERSISTENT = True
    CHANNEL = "chrome"
    # NOTE: STEALTH was tried here (playwright-stealth) - with any stealth
    # applied the Turnstile widget stops rendering entirely and the gate
    # never opens, so it stays off; see the git history / project notes.
    LOCALE = "sr-Latn"
    # With real Chrome the genuine UA is the strongest signal; override it
    # only to match an operator-exported cookie jar (cf_clearance binds to
    # the exact UA string).
    UA = (_UA_FILE.read_text(encoding="utf-8").strip().strip("'\"")
          if _UA_FILE.exists() else None)

    def find_product_url(self, page):
        page.goto(self.BASE_URL, wait_until="domcontentloaded")
        page.wait_for_timeout(8000)
        pregled.js_click(page, "odbij sve|prihvati sve")
        page.wait_for_timeout(1200)
        href = page.evaluate(
            """() => { const a = Array.from(document.querySelectorAll(
                 'a[href*="/proizvod/"]')).find(a => a.offsetParent);
               return a ? a.getAttribute('href') : null; }""")
        if not href:
            raise UIChangedError("no product links found on homepage")
        return href if href.startswith("http") else self.BASE_URL + href

    def pace(self, page, ms):
        """Human-ish pause with +/-30 % jitter."""
        page.wait_for_timeout(int(ms * (0.7 + random.random() * 0.6)))

    def warm_up(self, page):
        """Browse a few catalogue pages before touching the cart: a session
        with shopping history scores lower with Cloudflare than one that
        goes straight to checkout."""
        pregled.js_click(page, "odbij sve|prihvati sve")
        self.pace(page, 1500)
        for _ in range(2):
            href = page.evaluate(
                """() => { const kw = ["kategorij", "akcij", "laptop",
                     "telefon", "tv-", "bela-tehnika", "slusalic"];
                   const a = Array.from(document.querySelectorAll(
                     "a[href]")).find(a => {
                     if (!a.offsetParent || !a.href.startsWith("http"))
                       return false;
                     const h = a.href.toLowerCase();
                     return h.startsWith("https://gigatron.rs") &&
                            kw.some(k => h.includes(k)); });
                   return a ? a.href : null; }""")
            if not href or href == page.url:
                break
            page.goto(href, wait_until="domcontentloaded")
            self.pace(page, 4000)
            page.mouse.wheel(0, 600)
            self.pace(page, 2000)

    def import_cookies(self, context):
        """Import operator-exported gigatron.rs cookies (Netscape format)
        into the persistent context. Returns the number of cookies."""
        path = IMPORT_DIR / "gigatron_cookies.txt"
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
            cookie = {"name": name, "value": value,
                      "domain": domain.lstrip("."), "path": cpath,
                      "secure": secure.upper() == "TRUE"}
            if expires.isdigit() and int(expires) > 0:
                cookie["expires"] = int(expires)
            cookies.append(cookie)
        if cookies:
            context.add_cookies(cookies)
        return len(cookies)

    def blocked_by_challenge(self, page):
        body = page.inner_text("body").lower()
        return ("niste robot" in body or "turnstile" in body or
                "bezbednosne verifikacije" in body or
                "security verification" in body)

    def try_checkbox(self, page):
        """Click the Turnstile checkbox if present. Returns True when
        Cloudflare issued a token (cf-turnstile-response filled) WITHOUT
        serving a visual puzzle. Clicking a checkbox is a normal user
        action, not CAPTCHA solving; if a puzzle appears the flow still
        aborts."""
        try:
            frames = [f for f in page.frames
                      if "challenges.cloudflare.com" in (f.url or "")]
            if not frames:
                return False
            frame = frames[0]
            box = frame.locator("input[type='checkbox']").first
            if box.count():
                box.click(timeout=5000)
            else:
                # Turnstile keeps its checkbox in a closed shadow root; click
                # the checkbox area at the left of the widget instead.
                rect = frame.frame_element().bounding_box()
                if not rect:
                    return False
                page.mouse.click(rect["x"] + 22,
                                 rect["y"] + rect["height"] / 2)
        except Exception:
            return False
        for _ in range(16):  # up to ~8 s for the token
            page.wait_for_timeout(500)
            token = page.evaluate(
                "() => { const t = document.querySelector("
                "'[name=cf-turnstile-response]');"
                " return t ? t.value : null; }")
            if token:
                return True
        return False

    def nastavi_enabled(self, page):
        return page.evaluate(
            """() => {
              const els = Array.from(document.querySelectorAll(
                'button, a, [role=button]')).filter(e => e.offsetParent);
              const el = els.find(e => /^nastavi$/i.test(
                (e.innerText || e.value || '').trim()));
              return el ? !(el.disabled || el.getAttribute('aria-disabled'))
                          : null; }""")

    def fill(self, page, selector, value):
        loc = page.locator(selector).first
        if not loc.count():
            raise UIChangedError(f"checkout field '{selector}' not found")
        loc.fill(value)
        loc.press("Tab")
        page.wait_for_timeout(500)
        return (loc.input_value() == value
                and loc.get_attribute("aria-invalid") != "true")

    def clear_cart(self, page):
        """The persistent profile keeps its cart; start each run from empty."""
        page.goto(f"{self.BASE_URL}/korpa", wait_until="domcontentloaded")
        page.wait_for_timeout(4000)
        for _ in range(5):
            btn = page.locator(
                "button[aria-label='Obriši proizvod']:visible").first
            if not btn.count():
                return
            btn.click()
            page.wait_for_timeout(1000)
            confirm = page.get_by_role(
                "button", name="Obriši", exact=True).last
            if confirm.count() and confirm.is_visible():
                confirm.click()
                page.wait_for_timeout(2500)

    def search_address(self, page, query, pick=None):
        """Type into the 'Ulica' popover search. With `pick`, select that
        suggestion; without it, return True when suggestions were found."""
        addr = page.locator("input[placeholder='Pretražite adresu...']").first
        if not addr.count():
            raise UIChangedError("address search input not found")
        addr.scroll_into_view_if_needed()
        addr.click()
        addr.fill("")
        addr.press_sequentially(query, delay=40)
        page.wait_for_timeout(2500)
        if pick is None:
            return "adresa nije pronađena" not in page.inner_text("body").lower()
        option = page.locator(
            "[data-slot='popover-content']:visible, [role='listbox']:visible, "
            "[role='dialog']:visible"
        ).get_by_text(pick, exact=False).first
        if not option.count():
            return False
        option.click()
        page.wait_for_timeout(1500)
        return True

    def payment_unlocked(self, page):
        """Step 3 ('Način plaćanja') loses cursor-not-allowed once step 2
        ('Adresa i podaci') passes validation."""
        btn = page.locator("button:has-text('Način plaćanja')").first
        if not btn.count():
            return False
        cls = btn.get_attribute("class") or ""
        return "cursor-not-allowed" not in cls and "opacity-50" not in cls

    def advance_address_step(self, page):
        btn = page.locator("button:has-text('Nastavi'):visible").last
        if not btn.count():
            raise UIChangedError("'Nastavi' button on address step not found")
        btn.scroll_into_view_if_needed()
        btn.click()
        page.wait_for_timeout(6000)

    def run(self, run):
        page = run.page
        n = self.import_cookies(page.context)
        if n:
            run.notes.append(f"увезено {n} колачића за gigatron.rs")
        self.clear_cart(page)
        self.warm_up(page)
        product_url = self.find_product_url(page)
        run.notes.append(f"коришћен производ: {product_url}")
        page.goto(product_url, wait_until="domcontentloaded")
        page.wait_for_timeout(6000)
        pregled.js_click(page, "odbij sve|prihvati sve")
        page.wait_for_timeout(1200)
        if not pregled.js_click(page, "dodaj u korpu"):
            raise UIChangedError("'Dodaj u korpu' button not found")
        page.wait_for_timeout(3000)
        page.goto(f"{self.BASE_URL}/korpa", wait_until="domcontentloaded")
        self.pace(page, 6000)
        if "tvoja korpa" not in page.inner_text("body").lower():
            raise UIChangedError("cart page did not load (bot check?)")
        run.notes.append("корпа попуњена; покушан прелаз на 'Adresa i podaci'")
        self.pace(page, 4000)
        pregled.js_click(page, "^nastavi$")
        self.pace(page, 6000)
        page.mouse.wheel(0, 800)
        page.wait_for_timeout(1500)
        if self.blocked_by_challenge(page) or \
                self.nastavi_enabled(page) is False:
            run.notes.append("Turnstile checkbox видљив; клик без решавања "
                             "слагалице")
            print("[gigatron] покушавам клик на Turnstile checkbox...",
                  flush=True)
            if self.try_checkbox(page):
                run.notes.append("Cloudflare издао токен после клика")
                pregled.js_click(page, "^nastavi$")
                self.pace(page, 6000)
        if self.blocked_by_challenge(page) or \
                self.nastavi_enabled(page) is False:
            raise UIChangedError(
                "Cloudflare и даље захтева интерактивну потврду "
                "('Potvrdite da niste robot'); решавање слагалице није "
                "дозвољено - скор карта се не може поуздано попунити")
        run.notes.append("корак 'Adresa i podaci' откључан")

        # Latin control first: same form, autocomplete address, payment step.
        self.fill(page, "#firstname", FIRST_NAME_LATIN)
        self.fill(page, "#lastname", LAST_NAME_LATIN)
        self.fill(page, "#phoneNumber", PHONE_DIGITS)
        self.fill(page, "#email", EMAIL)
        if not self.search_address(page, STREET_LATIN,
                                   pick=f"{STREET_LATIN} - {CITY_LATIN}"):
            raise UIChangedError("control check failed: Latin street not found")
        self.fill(page, "#number", STREET_NO)
        self.advance_address_step(page)
        if not self.payment_unlocked(page):
            errors = pregled.field_errors(page)
            raise UIChangedError(
                f"control check failed: Latin data rejected ({errors!r})")
        run.notes.append("контролна провера: латинични подаци прихваћени; "
                         "корак 'Način plaćanja' откључан")

        # Back to step 2 for the Cyrillic test.
        page.locator("button:has-text('Adresa i podaci')").first.click()
        page.wait_for_timeout(1500)
        name_ok = (self.fill(page, "#firstname", FIRST_NAME)
                   and self.fill(page, "#lastname", LAST_NAME))
        cyr_search = self.search_address(page, STREET)
        if cyr_search:
            run.notes.append("препознавање адресе: ћирилична улица пронађена")
            address_ok = self.search_address(
                page, STREET, pick=f"{STREET} - ") and \
                self.fill(page, "#number", STREET_NO)
            city_ok = self.fill(page, "#city", CITY)
        else:
            run.notes.append("препознавање адресе: ћирилица није пронађена "
                             "('Adresa nije pronađena'); проба ручни унос")
            manual = page.get_by_text("Unesi podatke ručno", exact=False).first
            if not manual.count():
                raise UIChangedError(
                    "Cyrillic address not found and no manual entry option")
            manual.click()
            page.wait_for_timeout(2000)
            page.keyboard.press("Escape")
            page.wait_for_timeout(500)
            address_ok = (self.fill(page, "#street", STREET)
                          and self.fill(page, "#number", STREET_NO))
            city_ok = self.fill(page, "#city", CITY)
            self.fill(page, "#postcode", ZIP)

        run.shot("cyrillic_name", scroll_to=page.locator("#lastname"))
        addr_loc = page.locator("#street") if page.locator("#street").count() \
            else page.locator("input[placeholder='Pretražite adresu...']")
        run.shot("cyrillic_address", scroll_to=addr_loc.first)
        city_loc = page.locator("#city") if page.locator("#city").count() \
            else page.locator("#postcode")
        run.shot("cyrillic_city", scroll_to=city_loc.first)

        self.advance_address_step(page)
        errors = pregled.field_errors(page)
        run.notes.append("поруке валидације после наставка: "
                         + (repr(errors) if errors else "(нема)"))
        bad = " | ".join(f"{hint} {msg}" for hint, msg in errors).lower()

        def rejected(*keys):
            return any(k in bad for k in keys)

        checks = {
            "name": name_ok and not rejected("firstname", "lastname", "ime",
                                             "prezime"),
            "address": address_ok and not rejected("street", "number",
                                                   "adres", "ulic"),
            "city name": city_ok and not rejected("city", "grad"),
        }
        if self.payment_unlocked(page) and not errors:
            checks = {k: True for k in checks}
            run.notes.append("форма прихватила све ћириличне вредности; "
                             "стигло се до корака плаћања")
        run.shot("checkout_ready",
                 scroll_to=page.locator("button:has-text('Način plaćanja')").first)
        run.notes.append("заустављено пре слања наруџбе - наруџба НИЈЕ послата")
        return checks


if __name__ == "__main__":
    pregled.main([Gigatron()])
