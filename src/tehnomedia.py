"""Automation for www.tehnomedia.rs (see pregled.py for the shared library).

Guest checkout ("Kupujem kao fizičko lice"): product -> cart -> buyer and
delivery data with Cyrillic test data, stop before "Poruči proizvode" (that
button would place the order). The city is a fixed dropdown list, so the
flow additionally proves that a Cyrillic city cannot be entered.

Run:  .venv/bin/python src/tehnomedia.py
"""

import pregled
from pregled import (ADDRESS, CITY, EMAIL, FIRST_NAME, LAST_NAME, PHONE,
                      UIChangedError)


class Tehnomedia:
    SITE = {"name": "Tehnomedia", "category": "shopping",
            "url": "tehnomedia.rs"}
    STORE_NAME = "tehnomedia"
    BASE_URL = "https://www.tehnomedia.rs"
    HEADED = True
    LOCALE = "sr-Latn"

    def find_product_url(self, page):
        page.goto(self.BASE_URL, wait_until="domcontentloaded")
        page.wait_for_timeout(5000)
        pregled.js_click(page, "prihvati samo neophodne|prihvati sve")
        page.wait_for_timeout(1000)
        link = page.evaluate(
            """() => { const a = Array.from(document.querySelectorAll(
                 'a[href]')).find(a =>
                 a.getAttribute('href').includes('/proizvod/') &&
                 a.offsetParent);
               return a ? a.href : null; }""")
        if not link:
            raise UIChangedError("no product links found on homepage")
        return link

    def add_to_cart(self, page, product_url):
        page.goto(product_url, wait_until="domcontentloaded")
        page.wait_for_timeout(4000)
        if not pregled.js_click(page, "dodaj u korpu"):
            raise UIChangedError("'Dodaj u korpu' button not found")
        page.wait_for_timeout(3000)

    def open_checkout(self, page):
        page.goto(f"{self.BASE_URL}/view/korpa.html",
                  wait_until="domcontentloaded")
        page.wait_for_timeout(4000)
        if not pregled.js_click(page, "nastavi dalje na plaćanje"):
            raise UIChangedError("'Nastavi dalje na plaćanje' not found")
        page.wait_for_timeout(5000)
        if not pregled.js_click(page, "^kupujem kao fizičko lice$"):
            raise UIChangedError("guest option 'Kupujem kao fizičko lice' "
                                 "not found")
        page.wait_for_timeout(6000)
        if not page.locator("#ime").count():
            raise UIChangedError("buyer form (field #ime) not found")

    def fill(self, page, selector, value):
        loc = page.locator(selector)
        if not loc.count():
            raise UIChangedError(f"checkout field '{selector}' not found")
        loc.fill(value)
        loc.press("Tab")
        page.wait_for_timeout(500)

    def run(self, run):
        page = run.page
        product_url = self.find_product_url(page)
        run.notes.append(f"коришћен производ: {product_url}")
        self.add_to_cart(page, product_url)
        self.open_checkout(page)

        # delivery to the customer's address reveals the city dropdown
        page.evaluate("() => { const r = document.querySelector("
                      "'#radio_button_10'); if (r) r.click(); }")
        page.wait_for_timeout(4000)

        self.fill(page, "#ime", FIRST_NAME)
        self.fill(page, "#prezime", LAST_NAME)
        self.fill(page, "#email", EMAIL)
        self.fill(page, "#telefon", PHONE)
        self.fill(page, "#adresa", ADDRESS)

        # city: "Grad i poštanski broj" is a fixed dropdown - try entering
        # the Cyrillic city; a select with Latin-only options cannot take it
        city_ok = False
        city_detail = "није пронађено поље за град"
        select = page.locator(
            "select:visible, [class*=select] select, select").first
        if select.count():
            try:
                select.select_option(label=CITY, timeout=3000)
                city_ok = True
                city_detail = " select прихвата ћириличну опцију"
            except Exception:
                city_detail = ("град се бира искључиво из фиксне листе "
                               "(латинични називи); ћирилица није могућа")
        run.notes.append(f"поље 'city name': {city_detail}")

        pregled.shot_field(run, "cyrillic_name",
                           page.locator("#prezime"), True)
        pregled.shot_field(run, "cyrillic_address",
                           page.locator("#adresa"), True)
        pregled.shot_field(run, "cyrillic_city", select, city_ok,
                           problem=None if city_ok else
                           pregled.list_problem("city name"))

        # client-side validation only; the order button is NOT clicked
        errors = pregled.field_errors(page)
        run.notes.append("поруке валидације (пре слања): "
                         + (repr(errors) if errors else "(нема)"))
        bad = " | ".join(msg for _, msg in errors).lower()
        checks = {"name": not any(k in bad for k in ("ime", "prezime")),
                  "address": not any(k in bad for k in ("adres", "ulic")),
                  "city name": city_ok}
        for key, ok in checks.items():
            run.notes.append(
                f"поље '{key}': " + ("прихваћено" if ok else "ОДБИЈЕНО"))

        run.shot("checkout_ready")
        run.notes.append("заустављено пре 'Poruči proizvode' - наруџба НИЈЕ "
                         "послата (то дугме слаље наруџбу)")
        return checks


if __name__ == "__main__":
    pregled.main([Tehnomedia()])
