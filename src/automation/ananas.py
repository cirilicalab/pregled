"""Automation for ananas.rs (see pregled.py for the shared library).

Walks the guest checkout with Cyrillic test data and stops at the payment
step - the final "Poruči" submit is never clicked, no order is ever placed.

Run:  .venv/bin/python src/ananas.py
"""

import re

import pregled
from pregled import (CITY, EMAIL, FIRST_NAME, LAST_NAME, PHONE, PHONE_LOCAL,
                      SEARCH_TERMS, STREET, STREET_NO, UIChangedError, ZIP)

PRODUCT_RE = re.compile(r"^/proizvod/[^/]+/\d+$")


class Ananas:
    SITE = {"name": "Ananas", "category": "shopping", "url": "ananas.rs"}
    STORE_NAME = "ananas"
    BASE_URL = "https://ananas.rs"

    def find_product_url(self, page):
        for term in SEARCH_TERMS:
            page.goto(f"{self.BASE_URL}/search?query={term}",
                      wait_until="domcontentloaded")
            page.wait_for_timeout(5000)
            for el in page.locator("a[href*='/proizvod/']").all():
                href = el.get_attribute("href") or ""
                if PRODUCT_RE.match(href):
                    return self.BASE_URL + href
        raise UIChangedError(
            f"no products found for any of the search terms {SEARCH_TERMS}")

    def add_to_cart(self, page, product_url):
        page.goto(product_url, wait_until="domcontentloaded")
        page.wait_for_timeout(5000)
        btn = page.locator("[data-testid='product-buy-action']")
        if not btn.count():
            raise UIChangedError("buy button not found on product page")
        try:
            btn.click(timeout=6000)
        except Exception:
            # a modal backdrop can cover the button; a DOM click still works
            btn.evaluate("e => e.click()")
        page.wait_for_timeout(4000)
        page.goto(f"{self.BASE_URL}/korpa", wait_until="domcontentloaded")
        page.wait_for_timeout(5000)
        if not page.locator("button:has-text('Ukloni proizvod')").count():
            raise UIChangedError("cart page does not show the added product")

    def open_checkout(self, page):
        btn = page.locator("button:has-text('Izaberi način dostave')")
        if not btn.count():
            raise UIChangedError("'Izaberi način dostave' button not found")
        btn.first.click()
        page.wait_for_timeout(4000)
        guest = page.locator("button:has-text('Nastavi bez naloga')")
        if not guest.count():
            raise UIChangedError("guest checkout ('Nastavi bez naloga') "
                                 "not available")
        guest.first.click()
        page.wait_for_timeout(5000)
        home = page.locator("button:has-text('Dostava na adresu')")
        if not home.count():
            raise UIChangedError("delivery step did not appear")
        home.first.click()
        try:
            page.wait_for_selector("#firstName", state="visible", timeout=10000)
        except Exception:
            raise UIChangedError("address form did not appear")
        page.wait_for_timeout(1000)

    def field_errors(self, loc):
        """Visible error texts near a field (ananas marks invalid fields with
        an 'error'-classed label and a message under the input)."""
        return loc.evaluate("""e => {
            let node = e;
            for (let i = 0; i < 4 && node.parentElement; i++) {
                node = node.parentElement;
                const errs = [...node.querySelectorAll('[class*=error], [class*=Error]')]
                    .filter(x => x.offsetParent && x.innerText.trim()
                                 && x !== e && !x.contains(e));
                if (errs.length)
                    return errs.map(x => x.innerText.trim().slice(0, 100));
            }
            return [];
        }""")

    def fill_and_check(self, page, selector, value):
        loc = page.locator(selector)
        if not loc.count():
            raise UIChangedError(f"checkout field '{selector}' not found")
        loc.fill(value)
        loc.press("Tab")
        page.wait_for_timeout(600)
        kept = loc.input_value()
        errs = self.field_errors(loc)
        if kept != value:
            return False, f"сајт је изменио вредност у {kept!r}"
        if errs:
            return False, f"одбијено валидацијом сајта: {errs}"
        return True, "вредност прихваћена и задржана"

    def pick_autocomplete(self, page, selector, typed, prefer):
        """Type into an autocomplete and pick a suggestion. Returns
        (accepted, detail, picked_value)."""
        loc = page.locator(selector)
        if not loc.count():
            raise UIChangedError(f"autocomplete '{selector}' not found")
        loc.click()
        loc.press_sequentially(typed, delay=60)
        page.wait_for_timeout(2500)
        options = page.locator("[role=option]")
        if not options.count():
            loc.press("Tab")
            return False, f"нема предлога за {typed!r}", ""
        pick = page.locator(f"[role=option]:has-text('{prefer}')")
        (pick.first if pick.count() else options.first).click()
        page.wait_for_timeout(1500)
        kept = loc.input_value()
        errs = self.field_errors(loc)
        if not kept:
            return False, "предлог није могуће изабрати", ""
        if errs:
            return False, f"одбијено валидацијом сајта: {errs}", kept
        return True, f"изабран предлог {kept!r}", kept

    def run(self, run):
        page = run.page
        product_url = self.find_product_url(page)
        self.add_to_cart(page, product_url)
        run.notes.append(f"коришћен производ: {product_url}")
        self.open_checkout(page)

        checks = {}
        # name (plain text fields)
        name_ok = True
        for sel, value in [("#firstName", FIRST_NAME),
                           ("#lastName", LAST_NAME)]:
            ok, detail = self.fill_and_check(page, sel, value)
            name_ok = name_ok and ok
            run.notes.append(f"поље '{sel}' <- {value!r}: {detail}")
        checks["name"] = name_ok

        # address (street autocomplete + separate street number)
        ok, detail, _ = self.pick_autocomplete(
            page, "#autocomplete-street-input", STREET, "БЕОГРАД")
        run.notes.append(f"поље 'streetName' <- {STREET!r}: {detail}")
        number_ok, number_detail = self.fill_and_check(
            page, "#streetNumber", STREET_NO)
        run.notes.append(f"поље 'streetNumber' <- {STREET_NO!r}: "
                         f"{number_detail}")
        checks["address"] = ok and number_ok

        # city (zip+city autocomplete; usually auto-filled by the street pick)
        zc = page.locator("#autocomplete-zip-and-city")
        if zc.input_value():
            city_ok, city_detail = True, \
                f"аутоматски попуњено избором улице: {zc.input_value()!r}"
        else:
            city_ok, city_detail, _ = self.pick_autocomplete(
                page, "#autocomplete-zip-and-city", CITY, ZIP)
        run.notes.append(f"поље 'zipAndCity' <- {CITY!r}: {city_detail}")
        checks["city name"] = city_ok

        pregled.shot_field(run, "cyrillic_name",
                           [page.locator("#firstName"), page.locator("#lastName")],
                           checks["name"],
                           problem=None if checks["name"] else
                           pregled.validation_problem("name"))
        pregled.shot_field(run, "cyrillic_address",
                           [page.locator("#autocomplete-street-input"),
                            page.locator("#streetNumber")],
                           checks["address"],
                           problem=None if checks["address"] else
                           pregled.validation_problem("address"))
        checks["city name"] = pregled.shot_city_country(
            run, page.locator("#autocomplete-zip-and-city"), checks["city name"])

        # remaining required fields (not part of the score card)
        self.fill_and_check(page, "#email", EMAIL)
        phone_ok, phone_detail = self.fill_and_check(
            page, "#phone", PHONE_LOCAL)
        run.notes.append(f"поље 'phone' <- {PHONE_LOCAL!r} (телефон из "
                         f"user/secrets/contact.json {PHONE} у локалном формату који сајт захтева): "
                         f"{phone_detail}")

        # proceed to the review step (still no payment, no order)
        review = page.locator("button:has-text('Pregled porudžbine')").first
        page.wait_for_timeout(1000)
        if not review.count():
            raise UIChangedError("'Pregled porudžbine' button not found")
        if not review.is_enabled():
            raise UIChangedError("'Pregled porudžbine' stayed disabled after "
                                 "filling the form - cannot verify results")
        review.click()
        page.wait_for_timeout(6000)
        if "/placanje/pregled" not in page.url:
            raise UIChangedError(f"expected review step, got {page.url}")
        body = page.inner_text("body")
        if FIRST_NAME in body and STREET.split()[0].upper() in body.upper():
            run.notes.append("корак прегледа приказује ћириличне податке "
                             f"неизмењене ({FIRST_NAME!r}, {STREET!r})")
        else:
            run.notes.append("УПОЗОРЕЊЕ: ћирилични подаци нису пронађени на "
                             "кораку прегледа")
        run.shot("checkout_ready")

        # proceed to the payment step and stop there
        pay = page.locator("button:has-text('Način plaćanja')").first
        if pay.count():
            pay.click()
            page.wait_for_timeout(6000)
            run.shot("payment_step")
            finals = []
            for b in page.locator("button:visible").all():
                try:
                    t = (b.inner_text() or "").strip().replace("\n", " ")
                except Exception:
                    continue
                if re.search(r"poruč|potvrdi|naruč|plati|kupi", t, re.I) \
                        and len(t) < 60:
                    finals.append(t)
            run.notes.append(f"заустављено на кораку плаћања ({page.url}); "
                             f"финално дугме за слање НИЈЕ кликнуто: {finals} - "
                             f"наруџба НИЈЕ послата")
        else:
            run.notes.append("заустављено на кораку прегледа - наруџба НИЈЕ "
                             "послата")
        return checks


if __name__ == "__main__":
    pregled.main([Ananas()])
