"""Automation for www.coolshop.rs (see pregled.py for the shared library).

Guest checkout: search -> product -> cart -> "Nastavi dalje" -> address
form with Cyrillic test data, stop before placing the order.

Run:  .venv/bin/python src/coolshop.py
"""

import pregled
from pregled import (ADDRESS, CITY, EMAIL, FIRST_NAME, LAST_NAME, PHONE,
                      UIChangedError, ZIP)


class Coolshop:
    SITE = {"name": "Cool Shop", "category": "shopping", "url": "coolshop.rs"}
    STORE_NAME = "coolshop"
    BASE_URL = "https://www.coolshop.rs"
    HEADED = True
    LOCALE = "sr-Latn"

    def find_product_url(self, page):
        # coolshop is a white-goods shop; "miš" finds nothing useful
        page.goto(f"{self.BASE_URL}/pretraga?q=frizider",
                  wait_until="domcontentloaded")
        page.wait_for_timeout(6000)
        # product cards are image links; the mega-menu links are not
        href = page.evaluate("""() => {
          const skip = ['bela-tehnika', 'ves-masine', 'frizideri', 'sporeti',
            'zamrzivaci', 'masine-za', 'klima', 'mali-kucni', 'tv-i-audio',
            'laptopovi', 'telefoni', 'prijava', 'registracija', 'korpa',
            'pretraga', 'novo', 'brendovi', 'akcija', 'uporedi',
            'lista-zelja', 'politika-privatnosti', 'kontakt'];
          for (const a of document.querySelectorAll('a[href] img')) {
            const link = a.closest('a');
            const h = link.getAttribute('href') || '';
            if (link.offsetParent && !h.includes('/') && h.length > 8 &&
                !skip.some(k => h.startsWith(k))) return h;
          }
          return null; }""")
        if href:
            return f"{self.BASE_URL}/{href}"
        raise UIChangedError("no product links found on search results")

    def add_to_cart(self, page, product_url):
        page.goto(product_url, wait_until="domcontentloaded")
        page.wait_for_timeout(5000)
        pregled.js_click(page, "prihvatam|prihvati")
        page.wait_for_timeout(800)
        if not pregled.js_click(page, "ubaci u korpu"):
            raise UIChangedError("'UBACI U KORPU' button not found")
        page.wait_for_timeout(3500)

    def open_checkout(self, page):
        page.goto(f"{self.BASE_URL}/korpa", wait_until="domcontentloaded")
        page.wait_for_timeout(5000)
        if not pregled.js_click(page, "nastavi dalje"):
            raise UIChangedError("'Nastavi dalje' not found")
        page.wait_for_timeout(6000)
        if not page.locator("#name").count():
            raise UIChangedError("checkout address form not found")

    def fill(self, page, selector, value):
        loc = page.locator(selector)
        if not loc.count():
            raise UIChangedError(f"checkout field '{selector}' not found")
        loc.fill(value)
        loc.press("Tab")
        page.wait_for_timeout(400)

    def run(self, run):
        page = run.page
        product_url = self.find_product_url(page)
        run.notes.append(f"коришћен производ: {product_url}")
        self.add_to_cart(page, product_url)
        self.open_checkout(page)

        self.fill(page, "#name", FIRST_NAME)
        self.fill(page, "#surname", LAST_NAME)
        self.fill(page, "#address", ADDRESS)
        self.fill(page, "#city", CITY)
        self.fill(page, "#zip", ZIP)
        self.fill(page, "#phone", PHONE)
        self.fill(page, "#email", EMAIL)
        page.wait_for_timeout(800)

        pregled.shot_field(run, "cyrillic_name",
                           [page.locator("#name"), page.locator("#surname")], True)
        pregled.shot_field(run, "cyrillic_address",
                           page.locator("#address"), True)
        checks_city = pregled.shot_city_country(
            run, page.locator("#city"), True)

        # Try to advance; inline validation errors appear per field, or the
        # next checkout step loads (which means the values were accepted).
        pregled.js_click(page, "nastavi|dalje|poruči|naruči")
        page.wait_for_timeout(6000)
        errors = pregled.field_errors(page)
        run.notes.append(f"url после наставка: {page.url}")
        run.notes.append("поруке валидације после наставка: "
                         + (repr(errors) if errors else "(нема)"))
        on_next = "korak-3" in page.url or "uspesno" in page.url
        form_gone = not page.locator("#address").count()
        if not errors and not on_next and not form_gone:
            raise UIChangedError(
                "neither validation errors nor the next step appeared - "
                "cannot verify the verdict")
        checks = {"name": True, "address": True,
                  "city name": pregled.combine_verdicts(
                      checks_city, "grad" not in " | ".join(
                          m for _, m in errors).lower() and
                      "mesto" not in " | ".join(m for _, m in errors).lower())}
        if errors and not on_next:
            low = " | ".join(msg for _, msg in errors).lower()
            checks["name"] = "ime" not in low and "prezime" not in low
            checks["address"] = "adres" not in low
            if page.locator("#address").count():
                pregled.shot_field(
                    run, "cyrillic_name",
                    [page.locator("#name"), page.locator("#surname")],
                    checks["name"],
                    problem=None if checks["name"] else pregled.validation_problem("name"))
                pregled.shot_field(
                    run, "cyrillic_address", page.locator("#address"),
                    checks["address"],
                    problem=None if checks["address"] else pregled.validation_problem("address"))
                checks["city name"] = pregled.shot_city_country(
                    run, page.locator("#city"), checks["city name"],
                    city_reason=None if checks["city name"] else "validation")
        run.shot("checkout_ready")
        run.notes.append("заустављено пре слања наруџбе - наруџба НИЈЕ послата")
        return checks


if __name__ == "__main__":
    pregled.main([Coolshop()])
