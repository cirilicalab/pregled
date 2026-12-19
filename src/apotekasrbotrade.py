"""Automation for apotekasrbotrade.rs (see pregled.py for the shared library).

Guest checkout behind Cloudflare (persistent real-Chrome profile +
user/import/ session). Product (/srpski/proizvod/...) -> "Dodaj u korpu" ->
/korpa -> "Nastavi kupovinu" -> /prijava-registracija?cart=true (guest form)
-> Latin control -> Cyrillic test -> step 3 ("Dostava i plaćanje"). Stops
before step 4 ("Potvrda") - no order is ever placed.

Run:  DISPLAY=:0 .venv/bin/python src/apotekasrbotrade.py
"""

import pregled
from pregled import (ADDRESS, ADDRESS_LATIN, CITY, CITY_LATIN, EMAIL,
                      FIRST_NAME, FIRST_NAME_LATIN, LAST_NAME, LAST_NAME_LATIN,
                      PHONE_DIGITS, PHONE_LOCAL, ZIP, UIChangedError)


class ApotekaSrbotrade(pregled.ChromeSessionFlow):
    SITE = {"name": "Apoteka Srbotrade", "category": "shopping",
            "url": "apotekasrbotrade.rs"}
    STORE_NAME = "apotekasrbotrade"
    BASE_URL = "https://apotekasrbotrade.rs"

    def add_to_cart(self, page):
        page.goto(self.BASE_URL, wait_until="domcontentloaded")
        page.wait_for_timeout(4000)
        pregled.accept_cookies(page)
        href = page.evaluate("""() => {
          const a = Array.from(document.querySelectorAll('a[href*="/proizvod/"]'))
            .find(a => a.offsetParent);
          return a ? a.href : null;
        }""")
        if not href:
            raise UIChangedError("no product links found on homepage")
        page.goto(href, wait_until="domcontentloaded")
        page.wait_for_timeout(4000)
        pregled.accept_cookies(page)
        btn = page.locator("a.button:has-text('Dodaj u korpu')").first
        if not btn.count():
            raise UIChangedError("'Dodaj u korpu' button not found")
        btn.click()
        page.wait_for_timeout(4000)
        page.goto(f"{self.BASE_URL}/korpa", wait_until="domcontentloaded")
        page.wait_for_timeout(4000)
        co = page.locator("a:has-text('Nastavi kupovinu')").first
        if not co.count():
            raise UIChangedError("cart is empty or 'Nastavi kupovinu' not found")
        return href

    @staticmethod
    def fill_guest_form(page, first, last, street, city):
        prefix = PHONE_DIGITS[:3]
        rest = PHONE_LOCAL[2:]
        for sel, val in [("#name", first), ("#lastname", last),
                         ("#phone", rest), ("#city", city),
                         ("#address", street), ("#zip", ZIP)]:
            loc = page.locator(sel).first
            if not loc.count():
                raise UIChangedError(f"guest field '{sel}' not found")
            loc.fill(val)
            loc.press("Tab")
            page.wait_for_timeout(300)
        page.locator("#email").first.fill(EMAIL)
        page.locator("#prefix").select_option(label=prefix)
        page.wait_for_timeout(400)

    @staticmethod
    def submit(page):
        btn = page.get_by_text("NASTAVI SA KUPOVINOM", exact=False).first
        if not btn.count():
            raise UIChangedError("'NASTAVI SA KUPOVINOM' button not found")
        btn.click()
        page.wait_for_timeout(6000)
        return "KORAK 3" in page.inner_text("body").upper()

    def run(self, run):
        page = run.page
        product_url = self.add_to_cart(page)
        run.notes.append(f"коришћен производ: {product_url}")
        page.locator("a:has-text('Nastavi kupovinu')").first.click()
        page.wait_for_selector("#name", state="visible", timeout=10000)
        page.wait_for_timeout(1500)

        # 1. Latin control.
        self.fill_guest_form(page, FIRST_NAME_LATIN, LAST_NAME_LATIN,
                             ADDRESS_LATIN, CITY_LATIN)
        if not self.submit(page):
            errors = pregled.field_errors(page)
            raise UIChangedError(f"control check failed: Latin data rejected "
                                 f"({errors!r})")
        run.notes.append("контролна провера: латинични подаци прихваћени; "
                         "отворен корак 'Dostava i plaćanje'")
        page.goto(f"{self.BASE_URL}/prijava-registracija?cart=true",
                  wait_until="domcontentloaded")
        page.wait_for_selector("#name", state="visible", timeout=10000)
        page.wait_for_timeout(1500)

        # 2. Cyrillic test.
        self.fill_guest_form(page, FIRST_NAME, LAST_NAME, ADDRESS, CITY)
        pregled.shot_field(run, "cyrillic_name",
                           [page.locator("#name"), page.locator("#lastname")], True)
        pregled.shot_field(run, "cyrillic_address",
                           page.locator("#address"), True)
        checks_city = pregled.shot_city_country(
            run, page.locator("#city"), True)

        advanced = self.submit(page)
        errors = pregled.field_errors(page)
        run.notes.append("поруке валидације после наставка: "
                         + (repr(errors) if errors else "(нема)"))
        bad = " | ".join(f"{h} {m}" for h, m in errors).lower()

        def rejected(*keys):
            return (not advanced) or any(k in bad for k in keys)

        checks = {
            "name": advanced and not (
                rejected("name", "ime") or rejected("lastname", "prezime")),
            "address": advanced and not rejected("address", "adres", "ulic"),
            "city name": pregled.combine_verdicts(
                checks_city, advanced and not rejected("city", "grad")),
        }
        for key, ok in checks.items():
            run.notes.append(
                f"поље '{key}': " + ("прихваћено" if ok else "ОДБИЈЕНО"))
        run.shot("checkout_ready")
        run.notes.append("заустављено пре корака 'Potvrda' - наруџба НИЈЕ послата")
        return checks


if __name__ == "__main__":
    pregled.main([ApotekaSrbotrade()])
