"""Automation for planetasport.rs (see pregled.py for the shared library).

Magento 2 guest checkout behind Cloudflare (persistent real-Chrome profile +
user/import/ session). Category -> product -> pick size swatch -> "DODAJ U
KORPU" -> /checkout/#shipping -> Latin control -> Cyrillic test. Stops on
step 2 ("Pregled i plaćanje" / #payment) before placing the order.

Run:  DISPLAY=:0 .venv/bin/python src/planetasport.py
"""

import pregled
from pregled import (ADDRESS, ADDRESS_LATIN, CITY, CITY_LATIN, EMAIL,
                      FIRST_NAME, FIRST_NAME_LATIN, LAST_NAME, LAST_NAME_LATIN,
                      PHONE_DIGITS, ZIP, UIChangedError)


class PlanetaSport(pregled.ChromeSessionFlow):
    SITE = {"name": "Planeta Sport", "category": "shopping",
            "url": "planetasport.rs"}
    STORE_NAME = "planetasport"
    BASE_URL = "https://planetasport.rs"
    CATEGORIES = ["/aktuelno/patike.html", "/muskarci/obuca.html",
                  "/muskarci.html"]

    def add_to_cart(self, page):
        for path in self.CATEGORIES:
            page.goto(self.BASE_URL + path, wait_until="domcontentloaded")
            page.wait_for_timeout(4000)
            pregled.accept_cookies(page)
            href = page.evaluate("""() => {
              const a = Array.from(document.querySelectorAll('a[href]'))
                .find(a => a.offsetParent && /\\.html$/.test(a.href) &&
                           a.querySelector('img') &&
                           !/aktuelno|muskarci|zenske|deca|brendovi/.test(a.href));
              return a ? a.href : null;
            }""")
            if not href:
                continue
            page.goto(href, wait_until="domcontentloaded")
            page.wait_for_timeout(4000)
            pregled.accept_cookies(page)
            add = page.locator("#product-addtocart-button:visible").first
            if not add.count():
                continue
            swatch = page.locator(".swatch-option.text[aria-label]:visible").first
            if swatch.count():
                swatch.click()
                page.wait_for_timeout(800)
            add.scroll_into_view_if_needed()
            add.click()
            try:
                page.wait_for_selector(
                    ".message.success:visible, a.action.showcart .counter-number",
                    timeout=10000)
                page.wait_for_timeout(3000)
                return href
            except Exception:
                continue
        raise UIChangedError("no product with available size could be added")

    def open_shipping(self, page):
        page.goto(f"{self.BASE_URL}/checkout/", wait_until="domcontentloaded")
        page.wait_for_timeout(8000)
        pregled.accept_cookies(page)
        if not page.locator("input[name='firstname']:visible").count():
            raise UIChangedError("guest shipping form did not appear")

    @staticmethod
    def fill_fields(page, first, last, street, city):
        for name, val in [("username", EMAIL), ("firstname", first),
                          ("lastname", last), ("street[0]", street),
                          ("city", city), ("postcode", ZIP),
                          ("telephone", PHONE_DIGITS)]:
            loc = page.locator(f"input[name='{name}']:visible").first
            if not loc.count():
                raise UIChangedError(f"checkout field '{name}' not found")
            loc.fill(val)
            loc.press("Tab")
            page.wait_for_timeout(250)
        radio = page.locator("input[name='ko_unique_1']:visible").first
        if radio.count() and not radio.is_checked():
            radio.check()
            page.wait_for_timeout(500)

    @staticmethod
    def submit(page):
        btn = page.locator("button:has-text('SLEDEĆE'):visible, "
                           "button:has-text('Sledeće'):visible").first
        if not btn.count():
            raise UIChangedError("'SLEDEĆE' button not found")
        btn.scroll_into_view_if_needed()
        btn.click()
        page.wait_for_timeout(8000)
        return "#payment" in page.url

    def run(self, run):
        page = run.page
        product_url = self.add_to_cart(page)
        run.notes.append(f"коришћен производ: {product_url}")
        self.open_shipping(page)

        # 1. Latin control.
        self.fill_fields(page, FIRST_NAME_LATIN, LAST_NAME_LATIN,
                         ADDRESS_LATIN, CITY_LATIN)
        if not self.submit(page):
            errors = pregled.field_errors(page)
            raise UIChangedError(f"control check failed: Latin data rejected "
                                 f"({errors!r})")
        run.notes.append("контролна провера: латинични подаци прихваћени; "
                         "отворен корак 'Pregled i plaćanje'")
        self.open_shipping(page)

        # 2. Cyrillic test.
        self.fill_fields(page, FIRST_NAME, LAST_NAME, ADDRESS, CITY)
        pregled.shot_field(run, "cyrillic_name",
                           [page.locator("input[name='firstname']:visible"),
                            page.locator("input[name='lastname']:visible")], True)
        pregled.shot_field(run, "cyrillic_address",
                           page.locator("input[name='street[0]']:visible"), True)
        checks_city = pregled.shot_city_country(
            run, page.locator("input[name='city']:visible"), True)

        advanced = self.submit(page)
        errors = pregled.field_errors(page)
        run.notes.append("поруке валидације после наставка: "
                         + (repr(errors) if errors else "(нема)"))
        bad = " | ".join(f"{h} {m}" for h, m in errors).lower()

        def rejected(*keys):
            return (not advanced) or any(k in bad for k in keys)

        checks = {
            "name": advanced and not (
                rejected("firstname", "ime") or rejected("lastname", "prezime")),
            "address": advanced and not rejected("street", "adres", "ulic"),
            "city name": pregled.combine_verdicts(
                checks_city, advanced and not rejected("city", "grad")),
        }
        for key, ok in checks.items():
            run.notes.append(
                f"поље '{key}': " + ("прихваћено" if ok else "ОДБИЈЕНО"))
        run.shot("checkout_ready")
        run.notes.append("заустављено пре слања наруџбе на кораку плаћања - "
                         "наруџба НИЈЕ послата")
        return checks


if __name__ == "__main__":
    pregled.main([PlanetaSport()])
