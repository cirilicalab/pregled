"""Automation for eplaneta.rs (Magento, see pregled.py for the library).

Guest checkout: search -> product -> cart -> shipping form with Cyrillic
test data, stop before placing the order.

Run:  .venv/bin/python src/eplaneta.py
"""

import pregled
from pregled import (ADDRESS, CITY, EMAIL, FIRST_NAME, LAST_NAME,
                      PHONE_DIGITS, UIChangedError, ZIP)


class Eplaneta:
    SITE = {"name": "ePlaneta", "category": "shopping", "url": "eplaneta.rs"}
    STORE_NAME = "eplaneta"
    BASE_URL = "https://eplaneta.rs"
    HEADED = True
    LOCALE = "sr-Latn"

    def find_product_url(self, page):
        page.goto(f"{self.BASE_URL}/rezultati-pretrage/?q=mi%C5%A1",
                  wait_until="domcontentloaded")
        page.wait_for_timeout(5000)
        link = page.locator("li.product-item a[href$='.html']").first
        if link.count():
            return link.get_attribute("href")
        raise UIChangedError("no product links found on search results")

    def add_to_cart(self, page, product_url):
        page.goto(product_url, wait_until="domcontentloaded")
        page.wait_for_timeout(3000)
        pregled.accept_cookies(page)
        btn = page.locator("#product-addtocart-button:visible").first
        if not btn.count():
            raise UIChangedError("add-to-cart button not found")
        page.wait_for_function(
            "() => { const b = document.getElementById('product-addtocart-button'); "
            "return b && !b.disabled; }", timeout=20000)
        btn.scroll_into_view_if_needed()
        btn.click()
        try:
            page.wait_for_selector(".message-success:visible", timeout=10000)
        except Exception:
            page.wait_for_timeout(3000)
        page.goto(f"{self.BASE_URL}/checkout/cart/",
                  wait_until="domcontentloaded")
        page.wait_for_timeout(4000)
        if not page.locator("input[id*=qty], .cart.item").count():
            raise UIChangedError("cart page shows no items")

    def open_checkout(self, page):
        btn = page.get_by_text("Nastavi na plaćanje", exact=False).first
        if not btn.count():
            raise UIChangedError("'Nastavi na plaćanje' button not found")
        btn.scroll_into_view_if_needed()
        btn.click()
        try:
            page.wait_for_selector("#customer-email:visible", timeout=25000)
        except Exception:
            page.wait_for_timeout(5000)
        if not page.locator("#customer-email").count():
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
        loc = page.locator(f"[name='{name}']").first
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
        email = page.locator("#customer-email")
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

        for name, value in [("postcode", ZIP),
                            ("telephone", PHONE_DIGITS)]:
            loc = page.locator(f"[name='{name}']").first
            if not loc.count():
                raise UIChangedError(f"checkout field '{name}' not found")
            loc.fill(value)

        page.wait_for_timeout(1000)
        pregled.shot_field(run, "cyrillic_name",
                           page.locator("[name='firstname']"), True)
        pregled.shot_field(run, "cyrillic_address",
                           page.locator("[name='street[0]']"), True)
        pregled.shot_field(run, "cyrillic_city",
                           page.locator("[name='city']"), True)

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
    pregled.main([Eplaneta()])
