"""Automation for formaideale.rs (see pregled.py for the shared library).

Guest checkout: product -> "Dodajte u korpu" -> /placanje?step=delivery#delivery
-> pick "Isporuka na kućnu adresu" -> "Nastavi dalje" -> "Fizičko lice" ->
"Unesite adresu ručno". Runs a Latin control (city + postal code picked from
the Downshift comboboxes), then the Cyrillic test. City/mesto only lists Latin
names. Stops before the payment/order step.

Run:  .venv/bin/python src/formaideale.py
"""

import re

import pregled
from pregled import (CITY, CITY_CONTROL, EMAIL, FIRST_NAME, FIRST_NAME_LATIN,
                      LAST_NAME, LAST_NAME_LATIN, PHONE_DIGITS, STREET,
                      STREET_LATIN, STREET_NO, UIChangedError, ZIP)


class Formaideale:
    SITE = {"name": "Forma Ideale", "category": "shopping", "url": "formaideale.rs"}
    STORE_NAME = "formaideale"
    BASE_URL = "https://formaideale.rs"
    LIST_URL = "https://formaideale.rs/proizvodi/dnevna-soba/tapacirani-namestaj/ugaone-garniture"
    PRODUCT_RE = re.compile(r"formaideale\.rs/artikal/[a-z0-9-]+")

    def open_address_form(self, page):
        page.goto(self.LIST_URL, wait_until="domcontentloaded")
        page.wait_for_timeout(4000)
        pregled.js_click(page, "prihvati sve|samo neophodni")
        href = page.evaluate("""(pat) => {
          const re = new RegExp(pat);
          const a = [...document.querySelectorAll('a[href]')]
            .find(a => a.offsetParent && re.test(a.href));
          return a ? a.href : null;
        }""", self.PRODUCT_RE.pattern)
        if not href:
            raise UIChangedError("no product links found on category page")
        page.goto(href, wait_until="domcontentloaded")
        page.wait_for_timeout(3500)
        if not pregled.js_click(page, "^dodajte u korpu$|^dodaj u korpu$"):
            raise UIChangedError("'Dodajte u korpu' button not found")
        page.wait_for_timeout(2500)
        pregled.js_click(page, "prihvati sve|samo neophodni")
        page.goto(f"{self.BASE_URL}/placanje?step=delivery#delivery",
                  wait_until="domcontentloaded")
        page.wait_for_timeout(3500)
        radio = page.locator("[role=radio]").first
        if not radio.count():
            raise UIChangedError("delivery option radio not found")
        radio.click()
        page.wait_for_timeout(600)
        if not pregled.js_click(page, "^nastavi dalje$"):
            raise UIChangedError("'Nastavi dalje' on delivery step not found")
        page.wait_for_timeout(3500)
        pregled.js_click(page, "^fizičko lice$")
        page.wait_for_timeout(600)
        if not pregled.js_click(page, "unesite adresu ručno"):
            raise UIChangedError("'Unesite adresu ručno' option not found")
        page.wait_for_timeout(1000)
        if not page.locator("[name='shipping_first_name']:visible").count():
            raise UIChangedError("manual address form did not appear")
        return href

    @staticmethod
    def pick_combo(page, placeholder, query, prefer=None):
        loc = page.locator(f"input[placeholder='{placeholder}']").first
        loc.click()
        if loc.input_value().strip() == query:
            return True
        loc.press("Control+A")
        loc.press("Backspace")
        loc.press_sequentially(query, delay=60)
        page.wait_for_timeout(2000)
        opts = page.locator("[role=option]:visible")
        if not opts.count():
            loc.press("Tab")
            page.wait_for_timeout(500)
            return False
        pick = page.locator(f"[role=option]:visible:has-text('{prefer}')") \
            if prefer else opts
        (pick.first if pick.count() else opts.first).click()
        page.wait_for_timeout(1000)
        return True

    @staticmethod
    def fill_field(page, name, value):
        loc = page.locator(f"[name='{name}']:visible").first
        if not loc.count():
            raise UIChangedError(f"checkout field '{name}' not found")
        loc.fill(value)
        loc.press("Tab")
        page.wait_for_timeout(400)

    def run(self, run):
        page = run.page
        product_url = self.open_address_form(page)
        run.notes.append(f"коришћен производ: {product_url}")

        # 1. Latin control: pick city + postal code from the Downshift combos.
        self.fill_field(page, "shipping_first_name", FIRST_NAME_LATIN)
        self.fill_field(page, "shipping_last_name", LAST_NAME_LATIN)
        self.fill_field(page, "shipping_address_1", STREET_LATIN)
        self.fill_field(page, "shipping_address_number", STREET_NO)
        if not self.pick_combo(page, "Izaberite grad / mesto", CITY_CONTROL,
                               prefer=CITY_CONTROL):
            raise UIChangedError("control check failed: Latin city not found")
        if not self.pick_combo(page, "Izaberite poštanski broj", ZIP):
            raise UIChangedError("control check failed: Latin postal code not found")
        page.fill("#email", EMAIL)
        self.fill_field(page, "shipping_phone", PHONE_DIGITS)
        run.notes.append("контролна провера: латинични град и поштanski број "
                         "изабрани из падајуће листе")

        # 2. Cyrillic test.
        self.fill_field(page, "shipping_first_name", FIRST_NAME)
        self.fill_field(page, "shipping_last_name", LAST_NAME)
        self.fill_field(page, "shipping_address_1", STREET)
        self.fill_field(page, "shipping_address_number", STREET_NO)
        city_found = self.pick_combo(page, "Izaberite grad / mesto", CITY)
        run.notes.append(
            f"поље 'city': ћирилични унос {CITY!r} -> "
            + ("предлог пронађен" if city_found else
               "нема предлога у падајућој листи (само латинични називи)"))

        pregled.shot_field(run, "cyrillic_name",
                           [page.locator("[name='shipping_first_name']"),
                            page.locator("[name='shipping_last_name']")], True)
        pregled.shot_field(run, "cyrillic_address",
                           [page.locator("[name='shipping_address_1']"),
                            page.locator("[name='shipping_address_number']")], True)
        checks_city = pregled.shot_city_country(
            run, page.locator("input[placeholder='Izaberite grad / mesto']"),
            city_found, city_reason=None if city_found else "list")

        name_ok = (page.input_value("[name='shipping_first_name']") == FIRST_NAME
                   and page.input_value("[name='shipping_last_name']") == LAST_NAME)
        street_ok = (page.input_value("[name='shipping_address_1']") == STREET
                     and page.input_value("[name='shipping_address_number']") == STREET_NO)
        checks = {"name": name_ok, "address": street_ok, "city name": checks_city}
        for key, ok in checks.items():
            run.notes.append(
                f"поље '{key}': " + ("прихваћено" if ok else "ОДБИЈЕНО"))
        run.shot("checkout_ready")
        run.notes.append("заустављено пре корака плаћања - наруџба НИЈЕ послата")
        return checks


if __name__ == "__main__":
    pregled.main([Formaideale()])
