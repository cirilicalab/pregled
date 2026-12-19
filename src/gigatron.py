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
  DISPLAY=:0 .venv/bin/python src/gigatron.py --manual
      # pause at the Cloudflare check so the operator solves it by hand in
      # the open window, then export fresh cookies + UA to user/import/
"""

import random
import sys
import time
from pathlib import Path

import pregled
from pregled import (CITY, CITY_LATIN, EMAIL, FIRST_NAME, FIRST_NAME_LATIN,
                      LAST_NAME, LAST_NAME_LATIN, PHONE_DIGITS, STREET,
                      STREET_LATIN, STREET_NO, UIChangedError, ZIP)

IMPORT_DIR = pregled.IMPORT_DIR
# An operator-exported cookie jar (Netscape cookies.txt format) and the
# matching browser User-Agent can be dropped into user/import/. cf_clearance
# is bound to the IP + UA of the exporting browser, so both must match.
_UA_FILE = IMPORT_DIR / "gigatron_ua.txt"
MANUAL = "--manual" in sys.argv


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
    # only when the saved UA matches the installed Chrome major version
    # (a Chrome 157 UA on Chrome 159 fails Cloudflare's Client-Hints check).
    UA = None if MANUAL else pregled.matching_saved_ua(_UA_FILE)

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

    def import_cookies(self, context, skip_clearance=False):
        return pregled.import_cookies(
            context, IMPORT_DIR / "gigatron_cookies.txt", skip_clearance)

    def export_cookies(self, context, page):
        return pregled.export_cookies(
            context, page, "gigatron.rs",
            IMPORT_DIR / "gigatron_cookies.txt", _UA_FILE)

    def blocked_by_challenge(self, page):
        body = page.inner_text("body").lower()
        return ("niste robot" in body or "turnstile" in body or
                "bezbednosne verifikacije" in body or
                "security verification" in body or
                "verifikacija nije uspela" in body or
                "rešavanje problema" in body)

    def on_address_step(self, page):
        return page.locator(
            "#firstname:visible, input[placeholder='Pretražite adresu...']:visible"
        ).count() > 0

    def gate_open(self, page):
        if self.on_address_step(page):
            return True
        if self.nastavi_enabled(page) is not True:
            return False
        return not self.blocked_by_challenge(page)

    def go_to_address_step(self, page, run, timeout_s=30):
        """Advance step 1 -> step 2, waiting for Turnstile when needed.

        Turnstile can finish right after a disabled 'Nastavi' click, so keep
        clicking the enabled button until step 2 actually renders.
        """
        tried_checkbox = False
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            if self.on_address_step(page):
                return True
            if self.nastavi_enabled(page) is True:
                btn = page.locator("button:has-text('Nastavi'):visible").last
                if btn.count():
                    btn.scroll_into_view_if_needed()
                    btn.click()
                    page.wait_for_timeout(3000)
                    continue
            elif not tried_checkbox and (
                    self.blocked_by_challenge(page)
                    or self.nastavi_enabled(page) is False):
                tried_checkbox = True
                run.notes.append("Turnstile checkbox видљив; клик без решавања "
                                 "слагалице")
                print("[gigatron] покушавам клик на Turnstile checkbox...",
                      flush=True)
                if self.try_checkbox(page):
                    run.notes.append("Cloudflare издао токен после клика")
            page.wait_for_timeout(1500)
        return self.on_address_step(page)

    def wait_for_manual(self, page, run, timeout_s=300):
        """Pause so the operator can solve the Cloudflare check by hand in
        the visible browser window, then export the cleared session."""
        run.shot("manual_challenge")
        print("\n" + "=" * 72, flush=True)
        print("[gigatron] РУЧНА ПОТВРДА ПОТРЕБНА:", flush=True)
        print("[gigatron] У отвореном Chrome прозору на десктопу кликните на", flush=True)
        print("[gigatron] Cloudflare поље 'Potvrdite da niste robot' и решите", flush=True)
        print("[gigatron] евентуалну слагалицу. Аутоматизација наставља сама.", flush=True)
        print(f"[gigatron] Чекам до {timeout_s} секунди...", flush=True)
        print("=" * 72 + "\n", flush=True)
        page.bring_to_front()
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            if self.gate_open(page):
                page.wait_for_timeout(1500)
                if self.gate_open(page):
                    n = self.export_cookies(page.context, page)
                    run.notes.append(
                        f"оператер је ручно потврдио Cloudflare проверу; "
                        f"извезено {n} колачића и User-Agent у user/import/")
                    print(f"[gigatron] потврда прихваћена; извезено {n} "
                          f"колачића у {IMPORT_DIR}", flush=True)
                    return True
            page.wait_for_timeout(2000)
        return False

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
        btn_sel = "button[aria-label='Obriši proizvod']:visible"
        for _ in range(15):
            page.wait_for_timeout(1000)
            if page.locator(btn_sel).count() or \
                    "korpa je prazna" in page.inner_text("body").lower():
                break
        for _ in range(5):
            btn = page.locator(btn_sel).first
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
        n = self.import_cookies(page.context, skip_clearance=MANUAL)
        if n:
            run.notes.append(f"увезено {n} колачића за gigatron.rs")
        if _UA_FILE.exists() and not self.UA:
            run.notes.append(
                "занемарен сачувани User-Agent јер се његова верзија не "
                f"подудара са инсталираним Chrome {pregled.installed_chrome_major()}")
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
        page.mouse.wheel(0, 800)
        page.wait_for_timeout(1500)
        if not self.go_to_address_step(page, run):
            if MANUAL and self.wait_for_manual(page, run):
                if not self.go_to_address_step(page, run, timeout_s=15):
                    raise UIChangedError(
                        "корак 'Adresa i podaci' се није отворио ни после "
                        "ручне Cloudflare потврде")
            else:
                raise UIChangedError(
                    "Cloudflare и даље захтева интерактивну потврду "
                    "('Potvrdite da niste robot'); покрените са --manual "
                    "да бисте је решили ручно у отвореном прозору")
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
        address_partial = False
        if cyr_search:
            run.notes.append("препознавање адресе: ћирилична улица пронађена")
            address_ok = self.search_address(
                page, STREET, pick=f"{STREET} - ") and \
                self.fill(page, "#number", STREET_NO)
            city_ok = self.fill(page, "#city", CITY)
        else:
            run.notes.append("препознавање адресе: ћирилица није пронађена "
                             "('Adresa nije pronađena'); проба ручни унос")
            search_input = page.locator(
                "input[placeholder='Pretražite adresu...']").first
            manual = page.locator(
                "button:has-text('Unesi podatke ručno'):visible, "
                "a:has-text('Unesi podatke ručno'):visible").first
            if manual.count():
                manual.click()
                page.wait_for_timeout(2000)
            elif not page.locator("#street:visible").count():
                raise UIChangedError(
                    "Cyrillic address not found and no manual entry option")
            page.keyboard.press("Escape")
            page.wait_for_timeout(500)
            address_ok = (self.fill(page, "#street", STREET)
                          and self.fill(page, "#number", STREET_NO))
            pregled.shot_field(
                run, "cyrillic_address",
                [search_input, page.locator("#street"),
                 page.locator("#number")], "partial",
                problem=pregled.list_problem("address", partial=True))
            address_partial = bool(address_ok)
            city_ok = self.fill(page, "#city", CITY)
            self.fill(page, "#postcode", ZIP)

        pregled.shot_field(run, "cyrillic_name",
                           [page.locator("#firstname"),
                            page.locator("#lastname")], True)
        if cyr_search:
            addr_locs = ([page.locator("#street"), page.locator("#number")]
                         if page.locator("#street").count()
                         else [page.locator("input[placeholder='Pretražite adresu...']")])
            pregled.shot_field(run, "cyrillic_address", addr_locs, True)
        city_loc = page.locator("#city") if page.locator("#city").count() \
            else page.locator("#postcode")
        checks_city = pregled.shot_city_country(run, city_loc.first, True)

        self.advance_address_step(page)
        errors = pregled.field_errors(page)
        run.notes.append("поруке валидације после наставка: "
                         + (repr(errors) if errors else "(нема)"))
        bad = " | ".join(f"{hint} {msg}" for hint, msg in errors).lower()

        def rejected(*keys):
            return any(k in bad for k in keys)

        address_passed = address_ok and not rejected("street", "number",
                                                     "adres", "ulic")
        checks = {
            "name": name_ok and not rejected("firstname", "lastname", "ime",
                                             "prezime"),
            "address": ("partial" if address_partial else True)
                       if address_passed else False,
            "city name": pregled.combine_verdicts(
                checks_city, city_ok and not rejected("city", "grad")),
        }
        if self.payment_unlocked(page) and not errors:
            checks["name"] = True
            checks["city name"] = checks_city
            checks["address"] = "partial" if address_partial else True
            run.notes.append("форма прихватила све ћириличне вредности; "
                             "стигло се до корака плаћања")
        run.shot("checkout_ready",
                 scroll_to=page.locator("button:has-text('Način plaćanja')").first)
        n = self.export_cookies(page.context, page)
        run.notes.append(f"освежено {n} колачића и User-Agent у user/import/")
        run.notes.append("заустављено пре слања наруџбе - наруџба НИЈЕ послата")
        return checks


if __name__ == "__main__":
    pregled.main([Gigatron()])
