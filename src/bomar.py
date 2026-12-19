"""Automation for bomar.rs (Magento, see pregled.py for the library).

Guest checkout: search -> product -> cart -> shipping form with Cyrillic
test data, stop before placing the order.

Run:  .venv/bin/python src/bomar.py
"""


import pregled
from pregled import (ADDRESS, CITY, EMAIL, FIRST_NAME, LAST_NAME,
                      PHONE_DIGITS, UIChangedError, ZIP)


class Bomar:
    SITE = {"name": "Bomar", "category": "shopping", "url": "bomar.rs"}
    STORE_NAME = "bomar"
    BASE_URL = "https://bomar.rs"
    HEADED = True
    LOCALE = "sr-Latn"

    def find_product_url(self, page):
        page.goto(f"{self.BASE_URL}/catalogsearch/result/?q=sat",
                  wait_until="domcontentloaded")
        page.wait_for_timeout(4000)
        pregled.js_click(page, "odobri|odbij|prihvati|saglasan|slazem")
        page.wait_for_timeout(600)
        link = page.locator("li.product-item a.product-item-link, "
                            ".product-item-info a[href]").first
        if link.count():
            return link.get_attribute("href")
        raise UIChangedError("no product links found on search results")

    def add_to_cart(self, page, product_url):
        for _ in range(2):
            page.goto(product_url, wait_until="domcontentloaded")
            page.wait_for_timeout(4000)
            pregled.js_click(page, "odobri|odbij|prihvati|saglasan|slazem")
            page.wait_for_timeout(800)
            btn = page.locator("#product-addtocart-button:visible").first
            if btn.count():
                btn.click()
                try:
                    page.wait_for_function(
                        "() => { const b = document.querySelector("
                        "'#product-addtocart-button'); return b && !b.disabled "
                        "&& /DODAJ U KORPU/i.test(b.innerText); }",
                        timeout=25000)
                except Exception:
                    pass
            elif not pregled.js_click(page, "dodaj(te)? u korpu"):
                raise UIChangedError("add-to-cart button not found")
            page.wait_for_timeout(4000)
            page.goto(f"{self.BASE_URL}/checkout/cart/",
                      wait_until="domcontentloaded")
            page.wait_for_timeout(4000)
            if page.locator("input[id*=qty], .cart.item").count():
                return
        raise UIChangedError("cart page shows no items")

    def open_checkout(self, page):
        page.goto(f"{self.BASE_URL}/checkout/", wait_until="domcontentloaded")
        try:
            page.wait_for_selector("#customer-email:visible",
                                   state="visible", timeout=15000)
        except Exception:
            raise UIChangedError("guest checkout email field not found")

    def field_state(self, page, name):
        """Magento marks invalid fields with .mage-error + div.mage-error.
        Skip the <input class="mage-error"> itself when reading the message."""
        return page.evaluate(
            """(name) => {
              const el = document.querySelector(`[name="${name}"]:not([type=hidden])`) ||
                         document.querySelector(`[name="${name}"]`);
              if (!el) return {missing: true};
              const field = el.closest('.field') || el.parentElement;
              const descId = el.getAttribute('aria-describedby');
              const err = Array.from(field.querySelectorAll(
                '.mage-error:not(input):not(select):not(textarea), [id^="error-"], [role="alert"]'))
                .find(e => e.offsetParent && (e.innerText || '').trim()) ||
                (descId ? document.getElementById(descId) : null);
              const invalid = el.getAttribute('aria-invalid') === 'true' ||
                              el.classList.contains('mage-error') ||
                              field.classList.contains('_error');
              return {
                missing: false,
                error: err && err.offsetParent ? (err.innerText || '').trim()
                       : (invalid ? 'invalid' : '')
              };
            }""", name)

    def fill(self, page, name, value):
        loc = page.locator(f"[name='{name}']:visible").first
        if not loc.count():
            raise UIChangedError(f"checkout field '{name}' not found")
        loc.fill(value)
        loc.press("Tab")
        page.wait_for_timeout(400)

    @staticmethod
    def shoot_fields(run, checks):
        page = run.page
        pregled.shot_field(
            run, "cyrillic_name",
            [page.locator("[name='firstname']:visible"),
             page.locator("[name='lastname']:visible")],
            checks["name"],
            problem=None if checks["name"] else pregled.validation_problem("name"))
        pregled.shot_field(
            run, "cyrillic_address", page.locator("[name='street[0]']:visible"),
            checks["address"],
            problem=None if checks["address"] else pregled.validation_problem("address"))
        checks["city name"] = pregled.shot_city_country(
            run, page.locator("[name='city']:visible").first, checks["city name"],
            city_reason=None if checks["city name"] else "validation")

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

        for name, value in [("postcode", ZIP),
                            ("telephone", PHONE_DIGITS)]:
            loc = page.locator(f"[name='{name}']:visible").first
            if not loc.count():
                raise UIChangedError(f"checkout field '{name}' not found")
            loc.fill(value)

        page.wait_for_timeout(1000)
        pre = {}
        for key, name, _ in fields:
            pre[key] = pre.get(key, True) and not self.field_state(page, name)["error"]
        self.shoot_fields(run, pre)

        # Try to advance: validation errors appear per field, or we reach
        # the payment step (which means every value was accepted).
        pregled.js_click(page, "nastavi|dalje")
        page.wait_for_timeout(6000)
        on_payment = page.locator("[name='city']:visible").count() == 0 and \
            page.locator("#payment:visible, [id*=payment-method]:visible").count() > 0
        if on_payment:
            for key in checks:
                checks[key] = pre.get(key, True)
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
            self.shoot_fields(run, checks)
        run.shot("checkout_ready")
        run.notes.append("заустављено пре слања наруџбе - наруџба НИЈЕ послата")
        return checks


if __name__ == "__main__":
    pregled.main([Bomar()])
