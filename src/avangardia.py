"""Automation for www.avangardia.rs (see pregled.py for the library).

One-page guest checkout (/rs/kupovina): name and street are plain inputs,
while city is a .tt-input typeahead backed by a Latin-only address list
(Cyrillic queries return "Prazna lista" and the field is cleared on blur).
The final "ZAVRSI KUPOVINU" button (#submit_order_one_page) submits the order
and is NEVER clicked; the verdict is read from the typeahead and Parsley state.

Run:  .venv/bin/python src/avangardia.py
"""

import re

import pregled
from pregled import (CITY, CITY_CONTROL, EMAIL, FIRST_NAME, FIRST_NAME_LATIN,
                      LAST_NAME, LAST_NAME_LATIN, PHONE_DIGITS, STREET,
                      STREET_LATIN, STREET_NO, UIChangedError)


class Avangardia:
    SITE = {"name": "Avangardia", "category": "shopping", "url": "avangardia.rs"}
    STORE_NAME = "avangardia"
    BASE_URL = "https://www.avangardia.rs/rs"
    LIST_URL = "https://www.avangardia.rs/rs/proizvodi/z/Poslednji_komad"
    PRODUCT_RE = re.compile(r"avangardia\.rs/rs/proizvodi/\d+-[a-z0-9-]+")

    @staticmethod
    def pick_typeahead(page, field, query, prefer=None):
        loc = page.locator(f"#{field}")
        page.keyboard.press("Escape")
        page.evaluate("() => document.querySelectorAll('.datepicker-dropdown').forEach(e => e.style.display = 'none')")
        page.wait_for_timeout(300)
        loc.click()
        loc.fill("")
        loc.press_sequentially(query, delay=60)
        menu = page.locator(".tt-dropdown-menu:visible")
        try:
            menu.locator(".tt-suggestion").first.wait_for(
                state="visible", timeout=4000)
        except Exception:
            loc.press("Tab")
            page.wait_for_timeout(600)
            return False
        page.wait_for_timeout(400)
        sug = menu.locator(".tt-suggestion")
        pick = menu.locator(f".tt-suggestion:has-text('{prefer}')") \
            if prefer else sug
        (pick.first if pick.count() else sug.first).click()
        page.wait_for_timeout(900)
        return True

    def open_checkout(self, page):
        page.goto(self.LIST_URL, wait_until="domcontentloaded")
        page.wait_for_timeout(4000)
        pregled.js_click(page, "prihvati|saglasan|slazem|odobri")
        page.wait_for_timeout(600)
        href = page.evaluate("""(pat) => {
          const re = new RegExp(pat);
          const a = [...document.querySelectorAll('a[href]')]
            .find(a => a.offsetParent && re.test(a.href));
          return a ? a.href : null;
        }""", self.PRODUCT_RE.pattern)
        if not href:
            raise UIChangedError("no product links found on listing page")
        page.goto(href, wait_until="domcontentloaded")
        page.wait_for_timeout(3500)
        pregled.js_click(page, "prihvati|saglasan|slazem|odobri")
        if not page.locator("#nb_addToCartButton").count():
            raise UIChangedError("'Dodaj u korpu' button not found")
        page.locator("#nb_addToCartButton").first.evaluate("e => e.click()")
        page.wait_for_timeout(3000)
        page.wait_for_timeout(3000)
        page.wait_for_timeout(3000)
        page.goto(f"{self.BASE_URL}/kupovina", wait_until="domcontentloaded")
        page.wait_for_timeout(4000)
        pregled.js_click(page, "prihvati|saglasan|slazem|odobri")
        page.wait_for_timeout(600)
        if not page.locator("#cart_onepage_firstname:visible").count():
            raise UIChangedError("checkout form did not appear")
        return href

    @staticmethod
    def field_invalid(page, field):
        return page.locator(f"#{field}").evaluate(
            "e => e.classList.contains('parsley-error') || "
            "e.getAttribute('aria-invalid') === 'true'")

    def run(self, run):
        page = run.page
        product_url = self.open_checkout(page)
        run.notes.append(f"коришћен производ: {product_url}")

        # Latin control: city from typeahead, street as plain text.
        if not self.pick_typeahead(page, "cart_onepage_city", CITY_CONTROL,
                                   prefer=CITY_CONTROL):
            raise UIChangedError("control check failed: Latin city not found")
        page.fill("#cart_onepage_street", STREET_LATIN)
        page.locator("#cart_onepage_firstname").click()
        page.wait_for_timeout(500)
        page.fill("#cart_onepage_firstname", FIRST_NAME_LATIN)
        page.fill("#cart_onepage_lastname", LAST_NAME_LATIN)
        run.notes.append("контролна провера: латинични град (падајућа листа) "
                         "и улица (слободан текст) прихваћени")

        # Cyrillic test (never click #submit_order_one_page / "Potvrdi").
        for field, value in [("cart_onepage_firstname", FIRST_NAME),
                             ("cart_onepage_lastname", LAST_NAME),
                             ("cart_onepage_street", STREET),
                             ("cart_onepage_street_no", STREET_NO),
                             ("cart_onepage_email", EMAIL),
                             ("cart_onepage_phone", PHONE_DIGITS)]:
            loc = page.locator(f"#{field}")
            loc.fill(value)
            loc.press("Tab")
            page.wait_for_timeout(400)

        city_found = self.pick_typeahead(page, "cart_onepage_city", CITY)
        page.wait_for_timeout(800)
        city_kept = page.input_value("#cart_onepage_city")
        street_kept = page.input_value("#cart_onepage_street")
        street_ok = (street_kept == STREET
                     and not self.field_invalid(page, "cart_onepage_street"))
        run.notes.append(f"поље 'address': улица након уноса {street_kept!r} -> "
                         + ("прихваћено" if street_ok else "одбијено валидацијом"))
        run.notes.append(
            f"поље 'city': ћирилични унос {CITY!r} -> "
            + (f"прихваћено ({city_kept!r})" if city_found and city_kept else
               f"одбијено: нема предлога ('Prazna lista'), поље након бљура "
               f"{city_kept!r}"))
        name_ok = (page.input_value("#cart_onepage_firstname") == FIRST_NAME
                   and page.input_value("#cart_onepage_lastname") == LAST_NAME
                   and not self.field_invalid(page, "cart_onepage_firstname")
                   and not self.field_invalid(page, "cart_onepage_lastname"))

        checks = {
            "name": name_ok,
            "address": street_ok,
            "city name": bool(city_found and city_kept),
        }

        pregled.shot_field(run, "cyrillic_name",
                           [page.locator("#cart_onepage_firstname"),
                            page.locator("#cart_onepage_lastname")],
                           checks["name"],
                           problem=None if checks["name"] else
                           pregled.validation_problem("name"))
        pregled.shot_field(run, "cyrillic_address",
                           [page.locator("#cart_onepage_street"),
                            page.locator("#cart_onepage_street_no")],
                           checks["address"],
                           problem=None if checks["address"] else
                           pregled.validation_problem("address"))
        checks["city name"] = pregled.shot_city_country(
            run, page.locator("#cart_onepage_city"), checks["city name"],
            city_reason=None if checks["city name"] else "list")
        for key, ok in checks.items():
            run.notes.append(
                f"поље '{key}': " + ("прихваћено" if ok else "ОДБИЈЕНО"))
        run.shot("checkout_ready",
                 scroll_to=page.locator("#submit_order_one_page"))
        run.notes.append("заустављено пре дугмета 'POTVRDI' "
                         "(#submit_order_one_page) - наруџба НИЈЕ послата")
        return checks


if __name__ == "__main__":
    pregled.main([Avangardia()])
