"""Automation for www.etsport.rs (see pregled.py for the shared library).

Single-page Nubia guest checkout (same platform as sportvision.rs / dexy.co.rs):
category -> product (pick .nb-size-value) -> "Dodaj u korpu" -> /kupovina.
Shows products, delivery, payment and "7. Podaci za isporuku" on one page,
protected by an arithmetic anti-spam <select id="antispam"> and a final
"Potvrdi" submit. Runs a Latin control (city + street picked from Typeahead)
and a Cyrillic test with inline blur validation, and NEVER clicks "Potvrdi".

Run:  .venv/bin/python src/etsport.py
"""

import re

import pregled
from pregled import (CITY, CITY_LATIN, EMAIL, FIRST_NAME, FIRST_NAME_LATIN,
                      LAST_NAME, LAST_NAME_LATIN, PHONE_DIGITS, STREET,
                      STREET_LATIN, STREET_NO, UIChangedError)


class EtSport:
    SITE = {"name": "Et Sport", "category": "shopping", "url": "etsport.rs"}
    STORE_NAME = "etsport"
    BASE_URL = "https://www.etsport.rs"
    CATEGORIES = ["/zimska-obuca", "/patike", "/muska-obuca"]

    def open_checkout(self, page):
        for path in self.CATEGORIES:
            page.goto(self.BASE_URL + path, wait_until="domcontentloaded")
            page.wait_for_timeout(4000)
            pregled.accept_cookies(page)
            href = page.evaluate("""() => {
              const a = Array.from(document.querySelectorAll('a[href]'))
                .find(a => a.offsetParent &&
                           a.href.startsWith('https://www.etsport.rs/') &&
                           /\\/\\d+-/.test(new URL(a.href).pathname) &&
                           a.querySelector('img, .nb-link'));
              return a ? a.href : null;
            }""")
            if not href:
                continue
            page.goto(href, wait_until="domcontentloaded")
            page.wait_for_timeout(4000)
            pregled.accept_cookies(page)
            close = page.locator(".nb-btn-close[data-bs-dismiss='modal']:visible").first
            if close.count():
                close.click()
                page.wait_for_timeout(600)
            size = page.locator(".nb-size-value[data-productsize-combid]"
                                ":not(.disabled):visible").first
            if not size.count():
                continue
            size.click()
            try:
                page.wait_for_selector(
                    "button.nb-add-to-cart[data-product-comb-id]:not([data-product-comb-id='-1']):visible",
                    timeout=5000)
            except Exception:
                continue
            page.locator("button.nb-add-to-cart:visible").first.click()
            page.wait_for_timeout(4000)
            page.goto(f"{self.BASE_URL}/kupovina", wait_until="domcontentloaded")
            page.wait_for_timeout(4000)
            if page.locator("#cart_onepage_firstname:visible").count():
                return href
        raise UIChangedError("could not reach Et Sport checkout form")

    @staticmethod
    def pick_typeahead(page, field, query, prefer=None):
        loc = page.locator(f"#{field}")
        loc.click()
        loc.fill("")
        loc.press_sequentially(query, delay=60)
        try:
            page.locator(".tt-suggestion:visible").first.wait_for(
                state="visible", timeout=5000)
        except Exception:
            loc.press("Tab")
            page.wait_for_timeout(800)
            return False
        page.wait_for_timeout(500)
        sug = page.locator(".tt-suggestion:visible")
        pick = page.locator(f".tt-suggestion:visible:has-text('{prefer}')") \
            if prefer else sug
        (pick.first if pick.count() else sug.first).click()
        page.wait_for_timeout(1200)
        return True

    @staticmethod
    def solve_antispam(page):
        sel = page.locator("#antispam:visible").first
        if not sel.count():
            return
        label = sel.evaluate(
            "e => e.closest('.form-group, .field, div')?.innerText || ''")
        m = re.search(r"(\d+)\s*([+\-])\s*(\d+)", label)
        if m:
            a, op, b = int(m.group(1)), m.group(2), int(m.group(3))
            ans = str(a + b if op == "+" else a - b)
            try:
                sel.select_option(label=ans)
                return
            except Exception:
                pass
        options = sel.locator("option").all()
        if len(options) > 1:
            sel.select_option(index=1)

    def fill_fields(self, page, first, last):
        for field, val in [("cart_onepage_firstname", first),
                           ("cart_onepage_lastname", last),
                           ("cart_onepage_email", EMAIL),
                           ("cart_onepage_phone", PHONE_DIGITS)]:
            loc = page.locator(f"#{field}")
            if not loc.count():
                raise UIChangedError(f"checkout field '{field}' not found")
            loc.fill(val)
            loc.press("Tab")
            page.wait_for_timeout(300)
        self.solve_antispam(page)
        terms = page.locator("#cart_onepage_terms_of_use_2terms")
        if terms.count() and not terms.is_checked():
            terms.check()
            page.wait_for_timeout(300)

    @staticmethod
    def field_invalid(page, field):
        return page.locator(f"#{field}").evaluate(
            "e => e.getAttribute('aria-invalid') === 'true' || "
            "/error|invalid/i.test(e.className)")

    def run(self, run):
        page = run.page
        product_url = self.open_checkout(page)
        run.notes.append(f"коришћен производ: {product_url}")

        # 1. Latin control (city is a Typeahead; street is plain text).
        self.fill_fields(page, FIRST_NAME_LATIN, LAST_NAME_LATIN)
        city_ok = self.pick_typeahead(page, "cart_onepage_city", CITY_LATIN,
                                      prefer=CITY_LATIN)
        page.locator("#cart_onepage_street").fill(STREET_LATIN)
        page.locator("#cart_onepage_street").press("Tab")
        page.locator("#cart_onepage_street_no").fill(STREET_NO)
        page.wait_for_timeout(500)
        if not city_ok:
            raise UIChangedError("control check failed: Latin city "
                                 "not found in typeahead")
        if self.field_invalid(page, "cart_onepage_firstname") or \
                self.field_invalid(page, "cart_onepage_street"):
            raise UIChangedError("control check failed: Latin data rejected")
        run.notes.append("контролна провера: латинични подаци прихваћени "
                         "(град изабран из Typeahead листе, улица слободан текст)")

        # 2. Cyrillic test (single-page checkout: never click 'Potvrdi').
        self.fill_fields(page, FIRST_NAME, LAST_NAME)
        cyr_city = self.pick_typeahead(page, "cart_onepage_city", CITY)
        page.locator("#cart_onepage_street").fill(STREET)
        page.locator("#cart_onepage_street").press("Tab")
        page.locator("#cart_onepage_street_no").fill(STREET_NO)
        self.solve_antispam(page)
        page.wait_for_timeout(500)
        name_ok = (page.input_value("#cart_onepage_firstname") == FIRST_NAME
                   and page.input_value("#cart_onepage_lastname") == LAST_NAME
                   and not self.field_invalid(page, "cart_onepage_firstname")
                   and not self.field_invalid(page, "cart_onepage_lastname"))
        street_kept = page.input_value("#cart_onepage_street")
        address_ok = bool(street_kept == STREET and
                          not self.field_invalid(page, "cart_onepage_street"))
        run.notes.append(
            f"препознавање града {CITY!r}: "
            + ("предлог пронађен" if cyr_city else
               "нема предлога ('Prazna lista' - листа је само на латиници)"))
        run.notes.append(f"поље 'address': улица (слободан текст) након бљура "
                         f"{street_kept!r}")

        checks = {
            "name": name_ok,
            "address": address_ok,
            "city name": bool(cyr_city),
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
                 scroll_to=page.get_by_text("Potvrdi", exact=True).last)
        run.notes.append("једностранична наплата: заустављено пре дугмета "
                         "'Potvrdi' - наруџба НИЈЕ послата")
        return checks


if __name__ == "__main__":
    pregled.main([EtSport()])
