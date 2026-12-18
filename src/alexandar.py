"""Automation for www.alexandar-cosmetics.com (see pregled.py for the lib).

Guest checkout: product -> "DODAJ U KORPU" -> /korpa -> "Nastavi na plaćanje"
-> "NASTAVITE KAO GOST" -> /checkout address form. Runs a Latin control that
picks the city from li.autocomplete-result, then tests Cyrillic data (city
autocomplete only matches Latin names). Stops before placing an order.

Run:  .venv/bin/python src/alexandar.py
"""

import pregled
from pregled import (ADDRESS, ADDRESS_LATIN, CITY, CITY_CONTROL, CITY_LATIN,
                      EMAIL, FIRST_NAME, FIRST_NAME_LATIN, LAST_NAME,
                      LAST_NAME_LATIN, PHONE_LOCAL, UIChangedError, ZIP)


class Alexandar:
    SITE = {"name": "Alexandar Cosmetics", "category": "shopping",
            "url": "alexandar-cosmetics.com"}
    STORE_NAME = "alexandar"
    BASE_URL = "https://www.alexandar-cosmetics.com"

    def open_guest_checkout(self, page):
        page.goto(self.BASE_URL, wait_until="domcontentloaded")
        page.wait_for_timeout(3500)
        pregled.js_click(page, "prihvati|saglasan|slazem|odobri")
        href = page.evaluate("""() => {
          const a = [...document.querySelectorAll('a[href*="/proizvod/"]')]
            .find(a => a.offsetParent && /\\/proizvod\\/[a-z0-9-]+/i.test(a.href));
          return a ? a.href : null;
        }""")
        if not href:
            raise UIChangedError("no product links found on homepage")
        page.goto(href, wait_until="domcontentloaded")
        page.wait_for_timeout(3500)
        if not pregled.js_click(page, "^dodaj u korpu$"):
            raise UIChangedError("'DODAJ U KORPU' button not found")
        page.wait_for_timeout(2500)
        page.goto(f"{self.BASE_URL}/korpa", wait_until="domcontentloaded")
        page.wait_for_timeout(3000)
        if not pregled.js_click(page, "nastavi na plaćanje"):
            raise UIChangedError("'Nastavi na plaćanje' button not found")
        page.wait_for_timeout(2000)
        if not pregled.js_click(page, "nastavite kao gost"):
            raise UIChangedError("'NASTAVITE KAO GOST' option not found")
        try:
            page.wait_for_selector("#name", state="visible", timeout=10000)
        except Exception:
            raise UIChangedError("guest checkout form did not appear")
        page.wait_for_timeout(800)
        return href

    @staticmethod
    def fill_base(page, first, last, street):
        for sel, value in [("#name", first), ("#surname", last),
                           ("#address", street), ("#postal", ZIP),
                           ("#telRs", PHONE_LOCAL), ("#email", EMAIL)]:
            loc = page.locator(sel)
            if not loc.count():
                raise UIChangedError(f"checkout field '{sel}' not found")
            loc.fill(value)
            loc.press("Tab")
            page.wait_for_timeout(300)

    def pick_city(self, page, query, prefer=None):
        loc = page.locator("#town")
        loc.click()
        loc.fill("")
        loc.press_sequentially(query, delay=70)
        page.wait_for_timeout(2000)
        items = page.locator("li.autocomplete-result:visible")
        if prefer is None:
            return items.count() > 0
        pick = items.filter(has_text=prefer).first
        if not pick.count():
            loc.press("Tab")
            return False
        pick.click()
        page.wait_for_timeout(600)
        return True

    def run(self, run):
        page = run.page
        product_url = self.open_guest_checkout(page)
        run.notes.append(f"коришћен производ: {product_url}")

        # 1. Latin control: city must be chosen from the autocomplete list.
        self.fill_base(page, FIRST_NAME_LATIN, LAST_NAME_LATIN, ADDRESS_LATIN)
        prefer = f"{ZIP} - {CITY_CONTROL}"
        if not self.pick_city(page, CITY_LATIN, prefer=prefer):
            raise UIChangedError("control check failed: Latin city not in list")
        if not pregled.js_click(page, "^nastavi$"):
            raise UIChangedError("'Nastavi' button not found")
        page.wait_for_timeout(4000)
        latin_errors = pregled.field_errors(page)
        if latin_errors:
            raise UIChangedError(f"control check failed: Latin data rejected "
                                 f"({latin_errors!r})")
        run.notes.append("контролна провера: латинични подаци и град са листе "
                         f"('{prefer}') прихваћени")

        # 2. Cyrillic test.
        page.goto(f"{self.BASE_URL}/checkout", wait_until="domcontentloaded")
        page.wait_for_selector("#name:visible", timeout=15000)
        page.wait_for_timeout(800)
        self.fill_base(page, FIRST_NAME, LAST_NAME, ADDRESS)
        listed = self.pick_city(page, CITY)
        town = page.locator("#town")
        run.shot("cyrillic_city", scroll_to=town, highlight=town,
                 problem=None if listed else
                 f"Град није могуће унети на ћирилици: претрага за „{CITY}“ не "
                 "нуди предлоге, а унос мора бити изабран са латиничне листе.")
        if listed:
            self.pick_city(page, CITY, prefer=prefer)
        else:
            town.press("Tab")
            page.wait_for_timeout(400)

        name_field = page.locator("#surname")
        addr_field = page.locator("#address")
        run.shot("cyrillic_name", scroll_to=name_field)
        run.shot("cyrillic_address", scroll_to=addr_field)

        if not pregled.js_click(page, "^nastavi$"):
            raise UIChangedError("'Nastavi' button not found")
        page.wait_for_timeout(4000)
        errors = pregled.field_errors(page)
        run.notes.append("поруке валидације после наставка: "
                         + (repr(errors) if errors else "(нема)"))
        bad = " | ".join(f"{h} {m}" for h, m in errors).lower()
        checks = {
            "name": not any(k in bad for k in ("name", "surname", "ime",
                                               "prezime", "име", "презиме")),
            "address": not any(k in bad for k in ("address", "adres", "ulic",
                                                  "адрес", "улиц")),
            "city name": listed and not any(
                k in bad for k in ("town", "grad", "postal", "поштанск", "град")),
        }
        for key, ok in checks.items():
            run.notes.append(
                f"поље '{key}': " + ("прихваћено" if ok else "ОДБИЈЕНО"))
        run.shot("checkout_ready", scroll_to=town,
                 highlight=None if checks["city name"] else town,
                 problem=None if checks["city name"] else
                 "Сајт одбија град унет на ћирилици: „Grad ili poštanski broj "
                 "mora biti izabran sa liste ponuđenih“ (листа је само на латиници).")
        run.notes.append("заустављено пре корака плаћања - наруџба НИЈЕ послата")
        return checks


if __name__ == "__main__":
    pregled.main([Alexandar()])
