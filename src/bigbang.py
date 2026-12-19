"""Automation for www.bigbang.rs (see pregled.py for the shared library).

Walks the guest checkout with Cyrillic test data and stops before the final
"Naruči i plati" submit - no order is ever placed.

Run:  .venv/bin/python src/bigbang.py
"""

import re

import pregled
from pregled import (ADDRESS, ADDRESS_LATIN, CITY, CITY_LATIN, EMAIL,
                      FIRST_NAME, FIRST_NAME_LATIN, LAST_NAME, LAST_NAME_LATIN,
                      PHONE, SEARCH_TERMS, UIChangedError, ZIP)

PRODUCT_RE = re.compile(r"^https://www\.bigbang\.rs/[^/]+/[^/]+-\d+$")


class Bigbang:
    SITE = {"name": "Big Bang", "category": "shopping", "url": "bigbang.rs"}
    STORE_NAME = "bigbang"
    BASE_URL = "https://www.bigbang.rs"

    def find_product_url(self, page):
        for term in SEARCH_TERMS:
            page.goto(f"{self.BASE_URL}/search?q={term}",
                      wait_until="domcontentloaded")
            page.wait_for_timeout(4000)
            if PRODUCT_RE.match(page.url):
                return page.url
            for el in page.locator("a[href]").all():
                href = el.get_attribute("href") or ""
                if PRODUCT_RE.match(href):
                    return href
        raise UIChangedError(
            f"no products found for any of the search terms {SEARCH_TERMS}")

    def add_to_cart(self, page, product_url):
        page.goto(product_url, wait_until="domcontentloaded")
        page.wait_for_timeout(2500)
        btn = page.locator("button:has-text('Dodaj u korpu')").first
        if not btn.count():
            raise UIChangedError("'Dodaj u korpu' button not found")
        btn.click()
        try:
            page.wait_for_url("**/korpa**", timeout=10000)
        except Exception:
            page.goto(f"{self.BASE_URL}/korpa", wait_until="domcontentloaded")
        page.wait_for_timeout(2000)
        if not page.locator(".productCart__title").count():
            raise UIChangedError("cart page does not show the added product")

    def open_checkout(self, page):
        btn = page.locator("#make-order")
        if not btn.count():
            raise UIChangedError("'#make-order' (Poruči) button not found")
        btn.click()
        try:
            page.wait_for_selector("#cartForm input[name='name']",
                                   state="visible", timeout=10000)
        except Exception:
            raise UIChangedError("checkout form did not appear after Poruči")
        page.wait_for_timeout(1000)

    def choose(self, page, label_text, radio_selector):
        """Select a payment/delivery option; warn (not fail) if UI changed."""
        try:
            page.locator(f"label:has-text('{label_text}')").first.click()
            page.wait_for_timeout(800)
            return page.locator(radio_selector).first.is_checked()
        except Exception:
            return False

    def fill_and_check(self, page, field_name, value):
        """Fill a checkout field, blur it, and report whether the site accepted
        the value. The site's JS validator marks rejected fields with an
        'is-invalid' class and a sibling <div class="error"> message."""
        loc = page.locator(f"#cartForm [name='{field_name}']")
        if not loc.count():
            raise UIChangedError(f"checkout field '{field_name}' not found")
        loc.fill(value)
        loc.press("Tab")  # blur, to trigger the site's JS validation
        page.wait_for_timeout(600)
        state = loc.evaluate("""e => {
            const ff = e.closest('.form-floating') || e.parentElement;
            const err = ff.querySelector('.error');
            return {
                invalid: e.classList.contains('is-invalid'),
                error: err && err.offsetParent ? err.innerText.trim() : ''
            };
        }""")
        kept = loc.input_value()
        if kept != value:
            return False, f"сајт је изменио вредност у {kept!r}"
        if state["invalid"] or state["error"]:
            return False, f"одбијено валидацијом сајта: {state['error']!r}"
        return True, "вредност прихваћена и задржана"

    def run(self, run):
        page = run.page
        product_url = self.find_product_url(page)
        self.add_to_cart(page, product_url)
        run.notes.append(f"коришћен производ: {product_url}")
        self.open_checkout(page)

        # Reach the payment step (select options, never submit).
        if self.choose(page, "Plaćanje u gotovini",
                       "input[name='payment_method'][value='g']"):
            run.notes.append("изабран начин плаћања: Plaćanje u gotovini (готовина)")
        else:
            run.notes.append("УПОЗОРЕЊЕ: начин плаћања није изабран (интерфејс се "
                             "променио?) - на оцену не утиче")
        if self.choose(page, "Dostava na adresu",
                       "input[name='delivery'][value='2']"):
            run.notes.append("изабрана достава: Dostava na adresu")
        else:
            run.notes.append("УПОЗОРЕЊЕ: начин доставе није изабран (интерфејс се "
                             "променио?) - на оцену не утиче")

        # (score card key, form field, Cyrillic value, Latin control value)
        fields = [("name", "name", FIRST_NAME, FIRST_NAME_LATIN),
                  ("name", "lname", LAST_NAME, LAST_NAME_LATIN),
                  ("address", "adr", ADDRESS, ADDRESS_LATIN),
                  ("city name", "city", CITY, CITY_LATIN)]

        # Control first: the fields must accept Latin values, otherwise the
        # test method is broken and no reliable verdict is possible.
        for _, field, _, latin in fields:
            ok, detail = self.fill_and_check(page, field, latin)
            if not ok:
                raise UIChangedError(
                    f"control check failed: Latin value {latin!r} rejected "
                    f"in field '{field}' ({detail})")
        run.notes.append("контролна провера: сва тестирана поља прихватају "
                         "латиничне вредности, па су одбијања испод "
                         "специфична за писмо")

        checks = {}
        for key, field, cyrillic, _ in fields:
            ok, detail = self.fill_and_check(page, field, cyrillic)
            checks[key] = checks.get(key, True) and ok
            run.notes.append(f"поље '{field}' <- {cyrillic!r}: {detail}")

        # remaining required fields (not part of the score card)
        for field, value in [("zip", ZIP), ("email", EMAIL),
                             ("phone", PHONE)]:
            loc = page.locator(f"#cartForm [name='{field}']")
            if not loc.count():
                raise UIChangedError(f"checkout field '{field}' not found")
            loc.fill(value)
        page.wait_for_timeout(800)
        phone_kept = page.locator("#cartForm [name='phone']").input_value()
        if phone_kept != PHONE:
            run.notes.append(f"напомена: поље за телефон нормализовало "
                             f"{PHONE!r} у {phone_kept!r} (маска за унос на сајту)")

        form = page.locator("#cartForm")
        pregled.shot_field(
            run, "cyrillic_name", page.locator("#cartForm [name='lname']"),
            checks["name"],
            problem=None if checks["name"] else
            "Сајт одбија ћириличне знакове у пољима за име и презиме.")
        pregled.shot_field(
            run, "cyrillic_address", page.locator("#cartForm [name='adr']"),
            checks["address"],
            problem=None if checks["address"] else
            "Валидација адресе на сајту одбија ћирилични унос.")
        pregled.shot_field(
            run, "cyrillic_city", page.locator("#cartForm [name='city']"),
            checks["city name"],
            problem=None if checks["city name"] else
            "Сајт одбија ћириличне знакове у пољу за град.")
        run.shot("checkout_ready", scroll_to=form)
        run.notes.append("заустављено пре 'Naruči i plati' - наруџба НИЈЕ послата")
        return checks


if __name__ == "__main__":
    pregled.main([Bigbang()])
