"""Automation for www.dm.rs (see pregled.py for the shared library).

Guest checkout: product -> cart -> "Poručite kao gost" -> address form with
Cyrillic test data, stop before the final submit - no order is placed.

Run:  .venv/bin/python src/dm.py
"""

import pregled
from pregled import (ADDRESS, ADDRESS_LATIN, CITY, CITY_LATIN, EMAIL,
                      FIRST_NAME, FIRST_NAME_LATIN, LAST_NAME, LAST_NAME_LATIN,
                      PHONE_LOCAL, UIChangedError, ZIP)


class Dm:
    SITE = {"name": "dm drogerie", "category": "shopping", "url": "dm.rs"}
    STORE_NAME = "dm"
    BASE_URL = "https://www.dm.rs"
    HEADED = True
    LOCALE = "sr-Latn"

    def find_product_url(self, page):
        page.goto(f"{self.BASE_URL}/search?query=mi%C5%A1",
                  wait_until="domcontentloaded")
        page.wait_for_timeout(5000)
        link = page.locator("a[href*='/p/d/']").first
        if link.count():
            href = link.get_attribute("href")
            return href if href.startswith("http") else self.BASE_URL + href
        raise UIChangedError("no product links found on search results")

    def accept_cookies(self, page):
        pregled.js_click(page,
                          "odbijte saglasnost|odobrite|prihvatite sve|saglasnost")
        page.wait_for_timeout(1000)

    def add_to_cart(self, page, product_url):
        page.goto(product_url, wait_until="domcontentloaded")
        page.wait_for_timeout(4000)
        self.accept_cookies(page)
        if not pregled.js_click(page, "^u korpu$|dodaj u korpu"):
            raise UIChangedError("'U korpu' button not found")
        page.wait_for_timeout(3000)

    def open_checkout(self, page):
        page.goto(f"{self.BASE_URL}/cart", wait_until="domcontentloaded")
        page.wait_for_timeout(5000)
        self.accept_cookies(page)
        if not pregled.js_click(page, "poručite kao gost"):
            raise UIChangedError("'Poručite kao gost' not found")
        page.wait_for_timeout(6000)
        if "guest" not in page.url:
            raise UIChangedError(f"guest checkout did not open: {page.url}")

    def fill(self, page, selector, value):
        loc = page.locator(selector).first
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

        self.fill(page, "#firstName-input", FIRST_NAME)
        self.fill(page, "#lastName-input", LAST_NAME)
        for selector, value in [("#birthday-date-input-day", "1"),
                                ("#birthday-date-input-month", "1"),
                                ("#birthday-date-input-year", "1990"),
                                ("#email-input", EMAIL),
                                ("#number-input", PHONE_LOCAL),
                                ("#street-input", ADDRESS),
                                ("#zipCode-input", ZIP)]:
            self.fill(page, selector, value)
        self.fill(page, "#town-input", CITY)

        # salutation (Anrede) - required by the form, not part of the score
        # card; dm renders it as a radio button group
        salutation = page.locator("[id*=salutation-radio]")
        if salutation.count():
            salutation.first.check(force=True)
            page.wait_for_timeout(400)

        # phone prefix select: pick the Serbian (+381) option
        prefix = page.locator("#prefix-dropdown")
        if prefix.count():
            prefix.select_option(label="+381")
            page.wait_for_timeout(500)

        page.wait_for_timeout(1000)

        # Advance: dm validates per field and shows inline errors; reaching
        # the payment step means every Cyrillic value was accepted.
        pregled.js_click(page, "dalje|nastavi|poruči|naplata")
        page.wait_for_timeout(6000)
        errors = pregled.field_errors(page)
        run.notes.append("поруке валидације после наставка: "
                         + (repr(errors) if errors else "(нема)"))
        bad = dict(errors)

        def rejected(*keys):
            return any(k in hint.lower() for hint in bad for k in keys)

        checks = {"name": not rejected("firstname", "lastname"),
                  "address": not rejected("street"),
                  "city name": not rejected("town")}
        pregled.shot_field(
            run, "cyrillic_name",
            [page.locator("#firstName-input"), page.locator("#lastName-input")],
            checks["name"],
            problem=None if checks["name"] else
            pregled.validation_problem("name"))
        pregled.shot_field(
            run, "cyrillic_address", page.locator("#street-input"),
            checks["address"],
            problem=None if checks["address"] else
            pregled.validation_problem("address"))
        checks["city name"] = pregled.shot_city_country(
            run, page.locator("#town-input"), checks["city name"],
            city_reason=None if checks["city name"] == "yes" else "validation")

        # Latin control: refill ALL scorecard fields with Latin values; if
        # any of them is still rejected, the site validates something else
        # and no reliable verdict can be produced. field_errors hints are
        # element ids, so they work directly as selectors.
        control = {"firstName-input": FIRST_NAME_LATIN,
                   "lastName-input": LAST_NAME_LATIN,
                   "street-input": ADDRESS_LATIN,
                   "town-input": CITY_LATIN}
        score_hints = tuple(control)
        for hint, value in control.items():
            loc = page.locator(f"#{hint}").first
            if not loc.count():
                raise UIChangedError(f"checkout field '#{hint}' not found")
            loc.fill(value)
        pregled.js_click(page, "dalje|nastavi|poruči|naplata")
        page.wait_for_timeout(6000)
        control_errors = pregled.field_errors(page)
        run.notes.append("контрола (латиница): "
                         + (repr(control_errors)
                            if control_errors else "(нема грешака)"))
        control_bad = [hint for hint, _ in control_errors]
        if any(s in hint.lower() for hint in control_bad
               for s in score_hints):
            raise UIChangedError(
                "control check failed: Latin value rejected - "
                "the site validates something other than the script")

        checks = {"name": not rejected("firstname", "lastname"),
                  "address": not rejected("street"),
                  "city name": not rejected("town")}
        run.shot("checkout_ready")
        run.notes.append("заустављено пре слања наруџбе - наруџба НИЈЕ послата")
        return checks


if __name__ == "__main__":
    pregled.main([Dm()])
