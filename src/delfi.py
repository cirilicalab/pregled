"""Automation for delfi.rs (see pregled.py for the shared library).

Guest checkout: book page -> "Dodaj u korpu" -> /kupovina -> "NASTAVI" ->
"LIČNI PODACI" guest form. Runs a Latin control (city picked from the
react-select dropdown), then the Cyrillic test: name and street are plain
inputs, while the city dropdown only lists Latin names. Stops before the
payment/order confirmation.

Run:  .venv/bin/python src/delfi.py
"""

import pregled
from pregled import (CITY, CITY_CONTROL, EMAIL, FIRST_NAME, LAST_NAME,
                      NAME_LATIN, PHONE_LOCAL, STREET, STREET_LATIN,
                      STREET_NO, UIChangedError, ZIP)


class Delfi:
    SITE = {"name": "Delfi", "category": "shopping", "url": "delfi.rs"}
    STORE_NAME = "delfi"
    BASE_URL = "https://delfi.rs"

    def find_product_url(self, page):
        page.goto(self.BASE_URL, wait_until="domcontentloaded")
        page.wait_for_timeout(3500)
        pregled.js_click(page, "prihvati samo neophodne|prihvati kolačiće")
        href = page.evaluate("""() => {
          const a = [...document.querySelectorAll('main a[href*="/knjige/"]')]
            .find(a => a.offsetParent && /\\/knjige\\/\\d+-[^/]+\\.html/.test(a.href));
          return a ? a.href : null;
        }""")
        if not href:
            raise UIChangedError("no book links found on homepage")
        return href

    def open_personal_data(self, page):
        page.goto(self.find_product_url(page), wait_until="domcontentloaded")
        page.wait_for_timeout(3000)
        pregled.js_click(page, "prihvati samo neophodne|prihvati kolačiće")
        if not pregled.js_click(page, "^dodaj u korpu$"):
            raise UIChangedError("'Dodaj u korpu' button not found")
        page.wait_for_timeout(2500)
        page.goto(f"{self.BASE_URL}/kupovina", wait_until="domcontentloaded")
        page.wait_for_timeout(3500)
        if not pregled.js_click(page, "^nastavi$"):
            raise UIChangedError("'NASTAVI' on cart step not found")
        try:
            page.wait_for_selector("#drzava_fizicko_lice",
                                   state="visible", timeout=10000)
        except Exception:
            raise UIChangedError("personal data form did not appear")
        page.wait_for_timeout(800)

    @staticmethod
    def select_react(page, selector, query, prefer=None):
        loc = page.locator(selector)
        loc.click()
        loc.fill("")
        loc.press_sequentially(query, delay=60)
        page.wait_for_timeout(2000)
        opts = page.locator('[id*=react-select][id*=option]:visible, '
                            '[role=option]:visible')
        if not opts.count():
            loc.press("Tab")
            return False
        pick = page.locator(
            f'[id*=react-select][id*=option]:visible:has-text("{prefer}")'
        ) if prefer else opts
        (pick.first if pick.count() else opts.first).click()
        page.wait_for_timeout(1200)
        return True

    @staticmethod
    def fill_text(page, name, value):
        loc = page.locator(f"[name='{name}']:visible").first
        if not loc.count():
            raise UIChangedError(f"checkout field '{name}' not found")
        loc.fill(value)
        loc.press("Tab")
        page.wait_for_timeout(400)

    def advance(self, page):
        if not pregled.js_click(page, "^nastavi$"):
            raise UIChangedError("'NASTAVI' button not found")
        page.wait_for_timeout(4500)

    def run(self, run):
        page = run.page
        product_url = self.find_product_url(page)
        run.notes.append(f"коришћен производ: {product_url}")
        self.open_personal_data(page)

        # 1. Latin control: pick city from dropdown and advance to payment.
        if not self.select_react(page, "#drzava_fizicko_lice", "Srbija",
                                 prefer="Srbija"):
            raise UIChangedError("country 'Srbija' not found")
        self.fill_text(page, "naturalName", NAME_LATIN)
        self.fill_text(page, "naturalStreet", STREET_LATIN)
        self.fill_text(page, "naturalStreetNumber", STREET_NO)
        if not self.select_react(page, "#grad_fizicko_lice", ZIP,
                                 prefer=CITY_CONTROL):
            raise UIChangedError("control check failed: Latin city not found")
        self.fill_text(page, "naturalPhone", PHONE_LOCAL)
        self.fill_text(page, "naturalEmail", EMAIL)
        self.advance(page)
        if page.locator("[name='naturalName']:visible").count():
            errors = pregled.field_errors(page)
            raise UIChangedError(f"control check failed: Latin data "
                                 f"rejected ({errors!r})")
        run.notes.append("контролна провера: латинични подаци прихваћени; "
                         "отворен корак 'NAČIN PLAĆANJA'")
        pregled.js_click(page, "nazad|prethodni|lični podaci")
        page.wait_for_timeout(3500)
        if not page.locator("[name='naturalName']:visible").count():
            page.goto(f"{self.BASE_URL}/kupovina", wait_until="domcontentloaded")
            page.wait_for_timeout(3000)
            pregled.js_click(page, "^nastavi$")
            page.wait_for_timeout(3500)
            if not self.select_react(page, "#drzava_fizicko_lice", "Srbija",
                                     prefer="Srbija"):
                raise UIChangedError("country 'Srbija' not found on return")

        # 2. Cyrillic test.
        self.fill_text(page, "naturalName", f"{FIRST_NAME} {LAST_NAME}")
        self.fill_text(page, "naturalStreet", STREET)
        self.fill_text(page, "naturalStreetNumber", STREET_NO)
        self.fill_text(page, "naturalPhone", PHONE_LOCAL)
        self.fill_text(page, "naturalEmail", EMAIL)
        country = pregled.check_country(page)
        city_found = self.select_react(page, "#grad_fizicko_lice", CITY)
        run.notes.append(
            f"поље 'city': ћирилични унос {CITY!r} -> "
            + ("предлог пронађен" if city_found else
               "нема предлога у падајућој листи (само латинични називи)"))

        pregled.shot_field(run, "cyrillic_name",
                           page.locator("[name='naturalName']"), True)
        pregled.shot_field(run, "cyrillic_address",
                           [page.locator("[name='naturalStreet']"),
                            page.locator("[name='naturalStreetNumber']")], True)
        checks_city = pregled.shot_city_country(
            run, page.locator("#grad_fizicko_lice"), city_found,
            city_reason=None if city_found else "list", country=country)

        self.advance(page)
        errors = pregled.field_errors(page)
        run.notes.append("поруке валидације после наставка: "
                         + (repr(errors) if errors else "(нема)"))
        body = page.inner_text("body").lower()
        name_ok = not any(k in body for k in ("ime i prezime je obavezno",))
        street_ok = not any(k in body for k in ("ulica je obavezno",))
        city_ok = pregled.combine_verdicts(
            checks_city,
            city_found and "поштански" not in body and
            "mesto je obavezno" not in body and "grad je obavezan" not in body)
        checks = {"name": name_ok, "address": street_ok, "city name": city_ok}
        for key, ok in checks.items():
            run.notes.append(
                f"поље '{key}': " + ("прихваћено" if ok else "ОДБИЈЕНО"))
        run.shot("checkout_ready")
        run.notes.append("заустављено пре корака плаћања - наруџба НИЈЕ послата")
        return checks


if __name__ == "__main__":
    pregled.main([Delfi()])
