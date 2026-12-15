"""Automation for jasmin.rs (Magento, see pregled.py for the library).

Guest checkout: search -> product -> cart -> shipping form with Cyrillic
test data, stop before placing the order.

Run:  .venv/bin/python src/jasmin.py
"""

import re

import pregled
from pregled import (ADDRESS, CITY, EMAIL, FIRST_NAME, LAST_NAME, PHONE_DIGITS,
                      UIChangedError)


class Jasmin:
    SITE = {"name": "Jasmin", "category": "shopping", "url": "jasmin.rs"}
    STORE_NAME = "jasmin"
    BASE_URL = "https://www.jasmin.rs"
    HEADED = True
    LOCALE = "sr-Latn"
    UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
          "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

    def find_product_url(self, page):
        page.goto("https://www.jasmin.rs/parfemi.html", wait_until="domcontentloaded")
        page.wait_for_timeout(4000)
        pregled.js_click(page, "odobri|odbij|prihvati|saglasan|slazem")
        page.wait_for_timeout(600)
        pattern = re.compile(r"jasmin\.rs/[a-z0-9-]+\.html$")
        for el in page.locator("main a[href], li.product-item a[href], .product-item a[href]").all():
            href = el.get_attribute("href") or ""
            if not href.startswith("http"):
                href = self.BASE_URL + "/" + href.lstrip("/")
            if pattern.search(href) and not any(x in href for x in ("poklon-kartica", "kako-da-porucim", "novosti", "blog")):
                return href
        raise UIChangedError("no product links found")

    def add_to_cart(self, page, product_url):
        page.goto(product_url, wait_until="domcontentloaded")
        page.wait_for_timeout(3000)
        pregled.js_click(page, "odobri|odbij|prihvati|saglasan|slazem")
        page.wait_for_timeout(800)
        if not pregled.js_click(page, "dodaj(te)? u korpu"):
            raise UIChangedError("add-to-cart button not found")
        page.wait_for_timeout(3000)
        page.goto(f"{self.BASE_URL}/checkout/cart/",
                  wait_until="domcontentloaded")
        page.wait_for_timeout(4000)
        if not page.locator("input[id*=qty], .cart.item").count():
            raise UIChangedError("cart page shows no items")

    def open_checkout(self, page):
        page.goto(f"{self.BASE_URL}/checkout/", wait_until="domcontentloaded")
        try:
            page.wait_for_selector("#customer-email:visible",
                                   state="visible", timeout=15000)
        except Exception:
            raise UIChangedError("guest checkout email field not found")

    def field_state(self, page, name):
        """Magento marks invalid fields with .mage-error + div.mage-error."""
        return page.evaluate(
            """(name) => {
              const el = document.querySelector(`[name="${name}"]`);
              if (!el) return {missing: true};
              const field = el.closest('.field') || el.parentElement;
              const err = field.querySelector('.mage-error');
              return {
                missing: false,
                error: err && err.offsetParent ? err.innerText.trim() : ''
              };
            }""", name)

    def fill(self, page, name, value):
        loc = page.locator(f"[name='{name}']:visible").first
        if not loc.count():
            raise UIChangedError(f"checkout field '{name}' not found")
        loc.fill(value)
        loc.press("Tab")
        page.wait_for_timeout(400)

    def run(self, run):
        page = run.page
        product_url = self.find_product_url(page)
        run.notes.append(f"коришћен производ: {product_url}")
        self.add_to_cart(page, product_url)
        self.open_checkout(page)

        # Email gates the Magento guest form; fill it first.
        email = page.locator("#customer-email:visible")
        email.fill(EMAIL)
        page.wait_for_timeout(3000)

        checks = {}
        # (score card key, field, Cyrillic value)
        fields = [("name", "firstname", FIRST_NAME),
                  ("name", "lastname", LAST_NAME),
                  ("address", "street[0]", ADDRESS),
                  ("city name", "city", CITY)]
        for key, name, value in fields:
            self.fill(page, name, value)
            checks[key] = checks.get(key, True)

        city_loc = page.locator("[name='city']:visible").first
        city_loc.press("Tab")
        page.wait_for_timeout(2000)
        sug = page.locator("[role=option]:visible, .autocomplete-suggestion:visible, [class*=suggestion]:visible").first
        city_detail = "nema padajuće liste"
        if sug.count():
            city_detail = f"изабран предлог: {sug.inner_text().strip()!r}"
            sug.click()
            page.wait_for_timeout(1000)
        run.notes.append(f"поље 'city': {city_detail}")
        tel = page.locator("[name='telephone']:visible").first
        if not tel.count():
            raise UIChangedError("checkout field 'telephone' not found")
        tel.fill(PHONE_DIGITS)

        page.wait_for_timeout(1000)
        run.shot("cyrillic_name",
                 scroll_to=page.locator("[name='firstname']:visible"))
        run.shot("cyrillic_address",
                 scroll_to=page.locator("[name='street[0]']:visible"))
        run.shot("cyrillic_city", scroll_to=page.locator("[name='city']:visible"))

        # Try to advance: validation errors appear per field, or we reach
        # the payment step (which means every value was accepted).
        pregled.js_click(page, "nastavi|dalje")
        page.wait_for_timeout(6000)
        on_payment = page.locator("#payment, [id*=payment-method]").count() > 0
        if on_payment:
            for key in checks:
                checks[key] = True
            run.notes.append("форма прихватила све ћириличне вредности; "
                             "стигло се до корака плаћања")
        else:
            for key, name, _ in fields:
                state = self.field_state(page, name)
                if state["missing"]:
                    raise UIChangedError(f"field '{name}' vanished")
                if state["error"]:
                    checks[key] = False
                    run.notes.append(
                        f"поље '{name}': одбијено валидацијом сајта: "
                        f"{state['error']!r}")
        run.shot("checkout_ready")
        run.notes.append("заустављено пре слања наруџбе - наруџба НИЈЕ послата")
        return checks


if __name__ == "__main__":
    pregled.main([Jasmin()])
