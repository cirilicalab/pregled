"""Automation for jysk.rs (see pregled.py for the shared library).

Guest checkout: category -> product -> "Dodaj u korpu" -> /basket ->
/basket/address. The OneTrust consent banner must be answered first, otherwise
it blocks the add-to-cart click and the anonymous cart cookie (WSS_ORDER_UUID)
is never set. The address form uses Drupal inline validation
(validate="inline"): rejected fields get aria-invalid="true" and a
.form-item-*.not-validated wrapper. Runs a Latin control (city_control must
match the postcode) and stops on step 2 ("Dostava"), before payment/order.

Run:  .venv/bin/python src/jysk.py
"""

import pregled
from pregled import (CITY, CITY_CONTROL, EMAIL, FIRST_NAME, FIRST_NAME_LATIN,
                      LAST_NAME, LAST_NAME_LATIN, PHONE_LOCAL, STREET,
                      STREET_LATIN, STREET_NO, ZIP, UIChangedError)

PHONE_381 = f"381{PHONE_LOCAL}"
SUBMIT_SEL = "#edit-submit, [data-test='toCarriers']:visible"


class Jysk:
    SITE = {"name": "JYSK", "category": "shopping", "url": "jysk.rs"}
    STORE_NAME = "jysk"
    BASE_URL = "https://jysk.rs"
    CATEGORIES = ["/spavaca-soba/jastuci", "/spavaca-soba/jorgani",
                  "/kupatilo"]

    @staticmethod
    def accept_cookies(page):
        btn = page.locator("#onetrust-accept-btn-handler:visible, "
                           "#onetrust-reject-all-handler:visible").first
        if btn.count():
            btn.click()
            page.wait_for_timeout(1500)

    def find_product_url(self, page):
        for path in self.CATEGORIES:
            page.goto(self.BASE_URL + path, wait_until="domcontentloaded")
            page.wait_for_timeout(3500)
            self.accept_cookies(page)
            href = page.evaluate("""() => {
              const a = document.querySelector(
                'a[class*="product-teaser"][href]');
              return a ? a.href : null;
            }""")
            if href:
                return href
        raise UIChangedError("no product links found on category pages")

    def add_to_cart(self, page, product_url):
        page.goto(product_url, wait_until="domcontentloaded")
        page.wait_for_timeout(3500)
        self.accept_cookies(page)
        btn = page.locator("button[data-test='addToTheBasketButton']:visible").first
        if not btn.count():
            raise UIChangedError("'Dodaj u korpu' button not found")
        btn.scroll_into_view_if_needed()
        btn.click()
        page.wait_for_timeout(5000)
        page.goto(f"{self.BASE_URL}/basket", wait_until="domcontentloaded")
        page.wait_for_timeout(4000)
        if "korpa je prazna" in page.inner_text("body").lower():
            raise UIChangedError("cart is empty after adding a product")

    def open_address_form(self, page):
        page.goto(f"{self.BASE_URL}/basket/address",
                  wait_until="domcontentloaded")
        page.wait_for_timeout(4000)
        self.accept_cookies(page)
        if not page.locator("#edit-firstname:visible").count():
            raise UIChangedError("guest address form did not appear")

    @staticmethod
    def fill_fields(page, first, last, street, city):
        for sel, value in [("#edit-firstname", first),
                           ("#edit-lastname", last),
                           ("#edit-street", street),
                           ("#edit-number", STREET_NO),
                           ("#edit-zipcode", ZIP),
                           ("#edit-city", city),
                           ("#edit-email", EMAIL),
                           ("#edit-mobile", PHONE_381)]:
            loc = page.locator(sel)
            if not loc.count():
                raise UIChangedError(f"checkout field '{sel}' not found")
            loc.fill(value)
            loc.press("Tab")
            page.wait_for_timeout(300)
        terms = page.locator("#edit-termsaccepted")
        if not terms.is_checked():
            terms.check()
            page.wait_for_timeout(300)

    @staticmethod
    def submit(page):
        btn = page.locator(SUBMIT_SEL).first
        if not btn.count():
            raise UIChangedError("address submit button not found")
        btn.scroll_into_view_if_needed()
        btn.click()
        page.wait_for_timeout(6000)
        return "/basket/delivery" in page.url

    @staticmethod
    def invalid_fields(page):
        return page.evaluate("""() => {
          const out = {};
          for (const f of ['firstname', 'lastname', 'street', 'city']) {
            const el = document.querySelector('#edit-' + f);
            const wrap = el ? el.closest('.form-item') : null;
            out[f] = !!(el && (el.getAttribute('aria-invalid') === 'true' ||
                       (wrap && wrap.classList.contains('not-validated'))));
          }
          return out;
        }""")

    def run(self, run):
        page = run.page
        product_url = self.find_product_url(page)
        self.add_to_cart(page, product_url)
        run.notes.append(f"коришћен производ: {product_url}")
        self.open_address_form(page)

        # 1. Latin control: all fields valid, city_control matches ZIP.
        self.fill_fields(page, FIRST_NAME_LATIN, LAST_NAME_LATIN,
                         STREET_LATIN, CITY_CONTROL)
        if not self.submit(page):
            errors = pregled.field_errors(page)
            raise UIChangedError(f"control check failed: Latin data "
                                 f"rejected ({errors!r})")
        run.notes.append("контролна провера: латинични подаци прихваћени; "
                         "отворен корак 'Dostava'")
        self.open_address_form(page)

        # 2. Cyrillic test.
        self.fill_fields(page, FIRST_NAME, LAST_NAME, STREET, CITY)
        advanced = self.submit(page)
        errors = pregled.field_errors(page)
        invalid = self.invalid_fields(page)
        run.notes.append("поруке валидације после наставка: "
                         + (repr(errors) if errors else "(нема)"))
        run.notes.append("поља означена као неважећа (aria-invalid): "
                         + repr([k for k, v in invalid.items() if v]))
        bad = " | ".join(f"{h} {m}" for h, m in errors).lower()
        city_ok = advanced or not (
            invalid["city"] or any(k in bad for k in ("city", "grad", "mestu")))
        name_ok = advanced or not (
            invalid["firstname"] or invalid["lastname"] or
            any(k in bad for k in ("firstname", "lastname", "ime", "prezime")))
        addr_ok = advanced or not (
            invalid["street"] or any(k in bad for k in ("street", "ulic")))
        # Client-side inline validation stops the POST when Cyrillic name or
        # street is present, masking server-side city/postcode validation.
        if not advanced and not invalid["city"]:
            self.fill_fields(page, FIRST_NAME_LATIN, LAST_NAME_LATIN,
                             STREET_LATIN, CITY)
            city_adv = self.submit(page)
            city_errors = pregled.field_errors(page)
            city_bad = " | ".join(f"{h} {m}" for h, m in city_errors).lower()
            city_ok = city_adv or not (
                self.invalid_fields(page)["city"] or
                any(k in city_bad for k in ("city", "grad", "mestu")))
            run.notes.append(
                "провера града без клијентске блокаде (латинично име и улица): "
                + ("град прихваћен" if city_ok else
                   f"град одбијен ({city_errors!r})"))
            self.open_address_form(page)
            self.fill_fields(page, FIRST_NAME, LAST_NAME, STREET, CITY)

        pregled.shot_field(
            run, "cyrillic_name",
            [page.locator("#edit-firstname"), page.locator("#edit-lastname")],
            name_ok, problem=None if name_ok else pregled.validation_problem("name"))
        pregled.shot_field(
            run, "cyrillic_address", page.locator("#edit-street"), addr_ok,
            problem=None if addr_ok else pregled.validation_problem("address"))
        city_ok = pregled.shot_city_country(
            run, page.locator("#edit-city"), city_ok,
            city_reason=None if city_ok else "validation")

        checks = {"name": name_ok, "address": addr_ok, "city name": city_ok}
        for key, ok in checks.items():
            run.notes.append(
                f"поље '{key}': " + ("прихваћено" if ok else "ОДБИЈЕНО"))
        run.shot("checkout_ready", scroll_to=page.locator(SUBMIT_SEL).first)
        run.notes.append("заустављено пре корака 'Plaćanje' / 'Potvrda' - "
                         "наруџба НИЈЕ послата")
        return checks


if __name__ == "__main__":
    pregled.main([Jysk()])
