"""Automation for inshop.rs (see pregled.py for the shared library).

Guest checkout - inshop.rs is a WordPress/WooCommerce souvenir shop with a
Cyrillic interface by default. Flow: empty the cart (/korpa/), add the first
product from the homepage ("Додај у корпу"), open /placanje/ and fill the
WooCommerce billing form (billing_first_name, billing_last_name,
billing_address_1, billing_city, billing_postcode, billing_email) Latin-first
(control) and then with Cyrillic test data. Every field is required, so the
telephone is deliberately left EMPTY: clicking "НАРУЧИТЕ" can then only run
the WooCommerce validation and can never place a real order. Verdicts come
from the inline validation errors after the click.

Run:  .venv/bin/python src/inshop.py
"""

import pregled
from pregled import (CITY, EMAIL, FIRST_NAME, LAST_NAME, NAME_LATIN,
                     STREET, STREET_LATIN, STREET_NO, UIChangedError, ZIP)


class Inshop:
    SITE = {"name": "InShop", "category": "shopping", "url": "inshop.rs"}
    STORE_NAME = "inshop"
    BASE_URL = "https://inshop.rs"

    def ensure_product(self, page):
        # empty the cart first (idempotent reruns on a persistent profile)
        page.goto(f"{self.BASE_URL}/korpa/", wait_until="domcontentloaded",
                  timeout=60000)
        page.wait_for_timeout(4000)
        for _ in range(10):
            rm = page.locator("a.remove:visible").first
            if not rm.count():
                break
            rm.click()
            page.wait_for_timeout(2000)
        # add the first product from the homepage
        page.goto(self.BASE_URL, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(5000)
        pregled.accept_cookies(page)
        pregled.dismiss_popups(page)
        add = page.get_by_text("Додај у корпу", exact=True).first
        add.scroll_into_view_if_needed()
        add.click()
        page.wait_for_timeout(5000)

    def open_checkout(self, page):
        page.goto(f"{self.BASE_URL}/placanje/", wait_until="domcontentloaded",
                  timeout=60000)
        page.wait_for_timeout(6000)
        pregled.accept_cookies(page)
        pregled.dismiss_popups(page)
        page.wait_for_selector("#billing_first_name:visible", timeout=30000)
        if "/placanje/" not in page.url:
            raise UIChangedError("checkout did not load (cart may be empty)")

    def fill_form(self, page, first, last, street, city):
        values = [("billing_first_name", first),
                  ("billing_last_name", last),
                  ("billing_address_1", f"{street} {STREET_NO}"),
                  ("billing_city", city), ("billing_postcode", ZIP),
                  ("billing_email", EMAIL)]
        for name, value in values:
            f = page.locator(f"#{name}").first
            f.click()
            f.fill("")
            f.press_sequentially(value, delay=40)
        # billing_phone stays EMPTY on purpose: it is a required field, so
        # the "НАРУЧИТЕ" click can only trigger validation, never order
        # placement

    def submit(self, page):
        btn = page.locator("#place_order:visible, "
                           "button:has-text('НАРУЧИТЕ'):visible").first
        if not btn.count():
            raise UIChangedError("'НАРУЧИТЕ' (place order) button not found")
        btn.click()
        page.wait_for_timeout(5000)
        if "/placanje/" not in page.url:
            raise UIChangedError(
                f"checkout left /placanje/ ({page.url}) - an order may have "
                f"been placed; investigate before rerunning")

    FIELDS = ("billing_first_name", "billing_last_name",
              "billing_address_1", "billing_city", "billing_postcode",
              "billing_email")

    @classmethod
    def invalid_rows(cls, page):
        """Per-field WooCommerce validation state (woocommerce-invalid)."""
        out = {}
        for name in cls.FIELDS:
            out[name] = page.locator(f"#{name}").first.evaluate(
                "el => { const r = el.closest('.form-row');"
                " return r ? r.className.includes('woocommerce-invalid')"
                " : false; }")
        return out

    def run(self, run):
        page = run.page
        self.ensure_product(page)
        self.open_checkout(page)
        run.notes.append(f"страница за наруџбину: {page.url}")

        # 1. Latin control (rejection must be Cyrillic-specific). The
        # telephone stays empty so the submit can only validate.
        self.fill_form(page, *NAME_LATIN.split(" ", 1), STREET_LATIN,
                       pregled.CITY_LATIN)
        self.submit(page)
        errors = pregled.field_errors(page)
        run.notes.append("контрола, поруке валидације: "
                         + (repr(errors) if errors else "(нема)"))
        invalid = self.invalid_rows(page)
        if any(invalid.values()):
            raise UIChangedError(f"control check failed: Latin data rejected "
                                 f"({invalid!r})")
        run.notes.append("контролна провера: латинични подаци прихваћени "
                         "(пријављен је само празан телефон)")

        # 2. Cyrillic test.
        self.fill_form(page, FIRST_NAME, LAST_NAME, STREET, CITY)
        pregled.shot_field(
            run, "cyrillic_name",
            [page.locator("#billing_first_name"),
             page.locator("#billing_last_name")], True)
        pregled.shot_field(run, "cyrillic_address",
                           page.locator("#billing_address_1"), True)
        checks_city = pregled.shot_city_country(
            run, page.locator("#billing_city"), True)
        self.submit(page)
        errors = pregled.field_errors(page)
        run.notes.append("ћирилица, поруке валидације: "
                         + (repr(errors) if errors else "(нема)"))
        invalid = self.invalid_rows(page)

        checks = {
            "name": not (invalid["billing_first_name"]
                         or invalid["billing_last_name"]),
            "address": not invalid["billing_address_1"],
            "city name": pregled.combine_verdicts(
                checks_city, not (invalid["billing_city"]
                                  or invalid["billing_postcode"])),
        }
        if not all(v == "yes" or v is True for v in checks.values()):
            # the form is still open with the inline errors - re-shoot only
            # the fields that actually failed
            if checks["name"] is False:
                pregled.shot_field(
                    run, "cyrillic_name",
                    [page.locator("#billing_first_name"),
                     page.locator("#billing_last_name")],
                    checks["name"], problem=pregled.validation_problem("name"))
            if checks["address"] is False:
                pregled.shot_field(
                    run, "cyrillic_address", page.locator("#billing_address_1"),
                    checks["address"],
                    problem=pregled.validation_problem("address"))
        for key, ok in checks.items():
            verdict = ok if isinstance(ok, str) else ("yes" if ok else "no")
            run.notes.append(f"поље '{key}': "
                             + ("прихваћено" if verdict == "yes" else "ОДБИЈЕНО"))
        run.shot("checkout_ready")
        run.notes.append("наруџба НИЈЕ послата: телефон је намерно празан, "
                         "дугме 'НАРУЧИТЕ' покренуло је само валидацију")
        return checks


if __name__ == "__main__":
    pregled.main([Inshop()])
