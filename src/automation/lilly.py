"""Automation for www.lilly.rs (see pregled.py for the shared library).

Account checkout - lilly.rs (Magento 2 + Hyvä/Alpine Livewire) disables guest
checkout at the cart, so the flow signs in at the checkout authentication
popup (#auth-email/#auth-pass) with the account from user/secrets/accounts.json
(pregled.account_for). The popup carries a reCAPTCHA v2 checkbox when the
risk score demands it: the script clicks the checkbox itself and only falls
back to a manual prompt (headed window) if that fails. After the redirect to
/checkout/ the address form opens from the collapsed "Adresa isporuke"
section via "Dodajte novu adresu". Fields: firstname, lastname, telephone,
email, street[0] (Adresa), street[1] (Broj ulice), city, postcode,
country_id. The city is a readonly Alpine search-select over the Latin
postal-places list (picking an entry fills the postcode too), so the
Cyrillic query provably yields no suggestions (list problem) and the persona
city is then picked from the Latin list to make the form submittable.
Verdicts come from the inline validation after "Sačuvaj". Stops before
payment - the order is never placed.


Run:  DISPLAY=:0 .venv/bin/python src/lilly.py
"""

import time

import pregled
from pregled import (CITY, CITY_LATIN, EMAIL, FIRST_NAME, LAST_NAME,
                     NAME_LATIN, PHONE_INTL, STREET, STREET_LATIN, STREET_NO,
                     UIChangedError, ZIP)


class Lilly(pregled.ChromeSessionFlow):
    SITE = {"name": "Lilly", "category": "shopping", "url": "lilly.rs"}
    STORE_NAME = "lilly"
    BASE_URL = "https://www.lilly.rs"

    def _cart_ready(self, page):
        """True when /checkout/cart/ shows a non-empty cart (checkout btn)."""
        page.goto(f"{self.BASE_URL}/checkout/cart/",
                  wait_until="domcontentloaded")
        page.wait_for_timeout(4000)
        pregled.accept_cookies(page)
        return bool(page.locator("#checkout-link-button:visible").count())

    def ensure_product(self, page):
        if self._cart_ready(page):
            return
        listing = (f"{self.BASE_URL}/zdravlje/sportska-ishrana/"
                   "proteinski-barovi")
        for i in range(5):
            page.goto(listing, wait_until="domcontentloaded")
            page.wait_for_timeout(5000)
            pregled.accept_cookies(page)
            pregled.dismiss_popups(page)
            adds = page.get_by_text("Dodaj u korpu", exact=True)
            if i >= adds.count():
                break
            adds.nth(i).scroll_into_view_if_needed()
            adds.nth(i).click()
            page.wait_for_timeout(5000)
            pregled.dismiss_popups(page)
            # Verify server-side on the cart page: the category listing
            # header text ("18 proizvoda") must not count as success.
            if self._cart_ready(page):
                return
        raise UIChangedError("adding a product to the cart failed "
                             "(tried 5 products)")

    def login(self, page, run):
        co = page.locator("#checkout-link-button:visible").first
        if not co.count():
            raise UIChangedError("checkout button '#checkout-link-button' "
                                 "not found")
        co.click()
        page.wait_for_timeout(5000)
        if not page.locator("#auth-email:visible").count():
            # session still authenticated from a previous run
            run.notes.append("сесија је већ пријављена (прескочена пријава)")
            return
        page.wait_for_timeout(1500)
        acc = pregled.account_for("lilly.rs")
        page.locator("#auth-email").click()
        page.locator("#auth-email").press_sequentially(
            acc["username"], delay=50)
        page.locator("#auth-pass").click()
        page.locator("#auth-pass").press_sequentially(
            acc["password"], delay=50)
        # reCAPTCHA only when the checkbox iframe is actually rendered;
        # the hidden #g-recaptcha-response textarea exists in the DOM even
        # without the widget
        captcha = page.locator("iframe[title*='reCAPTCHA']:visible")
        token = ""
        if captcha.count():
            # try the checkbox ourselves; low-risk sessions pass with one
            # click, otherwise the user solves it in the open window
            try:
                page.frame_locator(
                    "iframe[title*='reCAPTCHA']:visible").locator(
                    "#recaptcha-anchor").first.click(timeout=8000)
                for _ in range(10):
                    page.wait_for_timeout(1000)
                    token = page.evaluate(
                        "() => document.querySelector('#g-recaptcha-response')"
                        "?.value || ''")
                    if token:
                        break
            except Exception:
                pass
            if token:
                run.notes.append("reCAPTCHA кутијица кликнута аутоматски")
        if captcha.count() and not token:
            print(">>> реши reCAPTCHA („Нисам робот\") у отвореном прозору "
                  "<<<", flush=True)
            deadline = time.monotonic() + 1200
            while time.monotonic() < deadline:
                token = page.evaluate(
                    "() => document.querySelector('#g-recaptcha-response')"
                    "?.value || ''")
                if token:
                    break
                time.sleep(3)
            if token:
                run.notes.append("reCAPTCHA решен ручно")
        btn = page.locator("button:has-text('Prijavi se'):visible")
        if not btn.count():
            raise UIChangedError("'Prijavi se' button not found in popup")
        btn.first.click()
        page.wait_for_timeout(10000)
        body = page.inner_text("body")
        if "#auth-email:visible" and page.locator(
                "#auth-email:visible").count():
            raise UIChangedError("login failed - popup still shows credentials")
        run.notes.append("пријава налогом успешна")

    @staticmethod
    def _painted_button(page, text):
        """Bounding box of a rendered <button>, or None.

        Playwright's :visible misjudges the Alpine.js-rendered checkout
        buttons, so paint state is checked via getBoundingClientRect.
        """
        return page.evaluate("""(text) => {
          for (const e of document.querySelectorAll('button')) {
            if ((e.innerText || '').trim() !== text) continue;
            const r = e.getBoundingClientRect();
            const cs = getComputedStyle(e);
            if (r.width > 0 && r.height > 0 &&
                cs.display !== 'none' && cs.visibility !== 'hidden' &&
                r.bottom > 0 && r.top < window.innerHeight) {
              return [r.x, r.y, r.width, r.height];
            }
          }
          return null;
        }""", text)

    def open_shipping_form(self, page):
        # the "Adresa isporuke" section starts collapsed; a saved address
        # card is shown instead of the form
        hdr = page.get_by_text("Adresa isporuke", exact=True)
        hdr.wait_for(state="visible", timeout=60000)
        page.wait_for_timeout(2000)
        for _ in range(3):
            if page.locator("input[name=firstname]:visible").count():
                return
            pregled.dismiss_popups(page)
            box = self._painted_button(page, "Dodajte novu adresu")
            if box is None:
                hdr.first.click()
                page.wait_for_timeout(2500)
                box = self._painted_button(page, "Dodajte novu adresu")
            if box is None:
                break
            page.mouse.click(box[0] + box[2] / 2, box[1] + box[3] / 2)
            page.wait_for_timeout(4000)
        if not page.locator("input[name=firstname]:visible").count():
            raise UIChangedError("shipping address form did not open")

    def fill_personal(self, page, first, last, street):
        values = [("firstname", first), ("lastname", last),
                  ("telephone", PHONE_INTL), ("email", EMAIL),
                  ("street[0]", street), ("street[1]", STREET_NO)]
        for name, value in values:
            f = page.locator(f"input[name='{name}']:visible").first
            f.click()
            f.fill("")
            f.press_sequentially(value, delay=40)

    def open_city_panel(self, page):
        page.locator("input[name=city]:visible").first.click()
        page.wait_for_timeout(2000)

    def search_city(self, page, text):
        """Type into the panel's search input; return suggestion texts."""
        page.keyboard.press("Control+a")
        page.keyboard.type(text, delay=120)
        page.wait_for_timeout(4500)
        items = page.locator(".search-suggest-item:visible")
        return [items.nth(i).inner_text().strip()
                for i in range(items.count())]

    def pick_city(self, page, match=None):
        items = page.locator(".search-suggest-item:visible")
        if not items.count():
            return False
        choice = items.first
        if match:
            for i in range(items.count()):
                if match.lower() in items.nth(i).inner_text().lower():
                    choice = items.nth(i)
                    break
        choice.click()
        page.wait_for_timeout(1500)
        return True

    def fill_shipping(self, page, first, last, street, city, city_pick=None):
        self.fill_personal(page, first, last, street)
        # city: readonly search-select over the Latin postal-places list;
        # picking an entry fills the postcode automatically
        self.open_city_panel(page)
        found = self.search_city(page, city)
        if not self.pick_city(page, city_pick):
            page.keyboard.press("Escape")
            raise UIChangedError(f"city {city!r} not in the suggestion "
                                 f"list: {found!r}")

    def next_step(self, page):
        # the address form saves with "Sačuvaj"; "Poruči" places the real
        # order and must never be clicked
        for text in ("Sačuvaj", "Sledeće", "Dalje"):
            box = self._painted_button(page, text)
            if box is not None:
                page.mouse.click(box[0] + box[2] / 2, box[1] + box[3] / 2)
                page.wait_for_timeout(6000)
                return
        btn = page.locator("button[data-role=opc-continue]:visible").first
        btn.click()
        page.wait_for_timeout(6000)

    def run(self, run):
        page = run.page
        page.wait_for_timeout(4000)
        self.ensure_product(page)
        self.login(page, run)
        if "/checkout" not in page.url:
            page.goto(f"{self.BASE_URL}/checkout/",
                      wait_until="domcontentloaded")
        page.wait_for_timeout(8000)
        run.notes.append(f"наручбеница отворена: {page.url}")

        self.open_shipping_form(page)
        # 1. Latin control (rejection must be Cyrillic-specific). The
        # persona ZIP is 11070, so the control city is the matching list
        # entry "Beograd (Novi Beograd)".
        self.fill_shipping(page, *NAME_LATIN.split(" ", 1), STREET_LATIN,
                           CITY_LATIN, city_pick="Novi Beograd")
        self.next_step(page)
        if page.locator("input[name=firstname]:visible").count():
            errors = pregled.field_errors(page)
            raise UIChangedError(f"control check failed: Latin data rejected "
                                 f"({errors!r})")
        run.notes.append("контролна провера: латинични подаци прихваћени")

        # 2. Cyrillic test.
        self.open_shipping_form(page)
        self.fill_personal(page, FIRST_NAME, LAST_NAME, STREET)
        pregled.shot_field(
            run, "cyrillic_name",
            [page.locator("input[name=firstname]:visible").first,
             page.locator("input[name=lastname]:visible").first], True)
        pregled.shot_field(
            run, "cyrillic_address",
            [page.locator("input[name='street[0]']:visible").first,
             page.locator("input[name='street[1]']:visible").first], True)
        # city: the readonly search-select only searches the Latin
        # postal-places list, so the Cyrillic query must come up empty
        self.open_city_panel(page)
        found = self.search_city(page, CITY)
        run.notes.append(f"претрага града {CITY!r} у листи: "
                         + (repr(found) if found
                            else "нема резултата (латинична листа)"))
        checks_city = pregled.shot_city_country(
            run, page.locator("input[name=city]:visible").first,
            bool(found), city_reason=None if found else "list")
        if not found:
            # pick the persona city from the Latin list (this also sets the
            # postcode) so the form can be saved and name/address validated
            self.search_city(page, CITY_LATIN)
            if not self.pick_city(page, "Novi Beograd"):
                raise UIChangedError("city pick from the Latin list failed")
            run.notes.append("град изабран из латиничне листе, поштански број "
                             "се поставља аутоматски")
        else:
            self.pick_city(page, CITY)
        self.next_step(page)
        still_form = page.locator("input[name=firstname]:visible").count()
        errors = pregled.field_errors(page)
        run.notes.append("поруке валидације после 'Sačuvaj': "
                         + (repr(errors) if errors else "(нема)"))
        bad = " | ".join(f"{h} {m}" for h, m in errors).lower()

        def rejected(*keys):
            return bool(still_form) and any(k in bad for k in keys)

        checks = {
            "name": not rejected("ime", "prezime", "name"),
            "address": not rejected("ulic", "adres", "street", "broj"),
            "city name": pregled.combine_verdicts(
                checks_city,
                not rejected("grad", "city", "poštansk")),
        }
        if still_form:
            page.keyboard.press("Escape")
        if not all(v == "yes" or v is True for v in checks.values()):
            # re-shoot only the fields that actually failed (the form is
            # closed after a successful save, so a passed field keeps its
            # pre-save evidence shot with the filled Cyrillic values)
            if checks["name"] is False:
                pregled.shot_field(
                    run, "cyrillic_name",
                    [page.locator("input[name=firstname]:visible").first,
                     page.locator("input[name=lastname]:visible").first],
                    checks["name"], problem=pregled.validation_problem("name"))
            if checks["address"] is False:
                pregled.shot_field(
                    run, "cyrillic_address",
                    [page.locator("input[name='street[0]']:visible").first,
                     page.locator("input[name='street[1]']:visible").first],
                    checks["address"],
                    problem=pregled.validation_problem("address"))
        for key, ok in checks.items():
            verdict = ok if isinstance(ok, str) else ("yes" if ok else "no")
            run.notes.append(f"поље '{key}': "
                             + ("прихваћено" if verdict == "yes" else "ОДБИЈЕНО"))
        if not still_form:
            page.goto(f"{self.BASE_URL}/checkout/",
                      wait_until="domcontentloaded")
            page.wait_for_timeout(8000)
        run.shot("checkout_ready")
        run.notes.append("заустављено пре плаћања - наруџба НИЈЕ послата")
        return checks


if __name__ == "__main__":
    pregled.main([Lilly()])
