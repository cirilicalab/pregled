"""Automation for www.ekupi.rs (SAP Commerce, see pregled.py for the lib).

Guest checkout: search -> product -> cart -> guest email -> delivery
address form with Cyrillic test data, stop before placing the order.

Run:  .venv/bin/python src/ekupi.py
"""

import pregled
from pregled import (ADDRESS, CITY, EMAIL, FIRST_NAME, LAST_NAME, PHONE,
                      UIChangedError, ZIP)


class Ekupi:
    SITE = {"name": "eKupi", "category": "shopping", "url": "ekupi.rs"}
    STORE_NAME = "ekupi"
    BASE_URL = "https://www.ekupi.rs/rs"
    HEADED = True
    LOCALE = "sr-Latn"

    def find_product_url(self, page):
        page.goto(f"{self.BASE_URL}/search?text=mi%C5%A1",
                  wait_until="domcontentloaded")
        page.wait_for_timeout(5000)
        link = page.locator("a[href*='/p/']").first
        if link.count():
            href = link.get_attribute("href")
            if not href.startswith("http"):
                href = "https://www.ekupi.rs" + href
            return href
        raise UIChangedError("no product links found on search results")

    def accept_cookies(self, page):
        pregled.js_click(page, "prihvati|saglasan|prihvatam")
        page.wait_for_timeout(800)

    def add_to_cart(self, page, product_url):
        page.goto(product_url, wait_until="domcontentloaded")
        page.wait_for_timeout(4000)
        self.accept_cookies(page)
        btn = page.locator("#addToCartButton")
        if not btn.count():
            raise UIChangedError("#addToCartButton not found")
        btn.click()
        page.wait_for_timeout(3500)

    def open_guest_checkout(self, page):
        page.goto(f"{self.BASE_URL}/cart", wait_until="domcontentloaded")
        page.wait_for_timeout(5000)
        if not pregled.js_click(page, "nastavite na izbor dostave"):
            raise UIChangedError("'Nastavite na izbor dostave' not found")
        page.wait_for_timeout(5000)
        if not pregled.js_click(page, "poručite kao gost"):
            raise UIChangedError("'PORUČITE KAO GOST' not found")
        page.wait_for_timeout(3000)
        email = page.locator("#guest_email")
        if not email.count():
            raise UIChangedError("guest email field not found")
        email.fill(EMAIL)
        confirm = page.locator("input[name='guest_confirm_email']")
        if confirm.count():
            confirm.fill(EMAIL)
        # tick the mandatory terms/privacy checkboxes in the guest block
        # (skip the optional newsletter one)
        page.evaluate("""() => {
          let root = document.querySelector('#guest_email');
          for (let i = 0; i < 8 && root; i++) {
            root = root.parentElement;
            if (root && root.querySelectorAll('input[type=checkbox]').length >= 2) break;
          }
          if (!root) return;
          for (const cb of root.querySelectorAll('input[type=checkbox]')) {
            const lab = cb.closest('label') ||
              document.querySelector(`label[for="${cb.id}"]`) ||
              cb.parentElement;
            const t = (lab ? lab.innerText : cb.name || '').toLowerCase();
            if (!/želim|primam|newsletter|obaveštenj|akcij/.test(t) &&
                !cb.checked) cb.click();
          }
        }""")
        page.wait_for_timeout(800)
        if not pregled.js_click(page, "poručite kao gost"):
            raise UIChangedError("'PORUČITE KAO GOST' submit not found")
        page.wait_for_timeout(8000)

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
        self.open_guest_checkout(page)
        run.notes.append(f"ток након гост е-поште: {page.url}")

        # SAP delivery-address form (names: firstName, lastName, line1,
        # townCity, postcode, phone)
        self.fill(page, "[name='firstName']", FIRST_NAME)
        self.fill(page, "[name='lastName']", LAST_NAME)
        self.fill(page, "[name='line1']", ADDRESS)
        self.fill(page, "[name='townCity']", CITY)
        for name, value in [("postcode", ZIP), ("phone", PHONE)]:
            loc = page.locator(f"[name='{name}']").first
            if loc.count():
                loc.fill(value)
        page.wait_for_timeout(1000)

        pregled.shot_field(run, "cyrillic_name",
                           page.locator("[name='firstName']"), True)
        pregled.shot_field(run, "cyrillic_address",
                           page.locator("[name='line1']"), True)
        pregled.js_click(page, "dalje|nastavi")
        page.wait_for_timeout(6000)
        errors = pregled.field_errors(page)
        run.notes.append("поруке валидације после наставка: "
                         + (repr(errors) if errors else "(нема)"))
        bad = dict(errors)

        def rejected(*keys):
            return any(k in hint.lower() for hint in bad for k in keys)

        checks = {"name": not rejected("firstname", "lastname"),
                  "address": not rejected("line1"),
                  "city name": not rejected("towncity")}
        pregled.shot_field(run, "cyrillic_city",
                           page.locator("[name='townCity']").first,
                           checks["city name"],
                           problem=None if checks["city name"] else
                           pregled.list_problem("city name"))
        run.shot("checkout_ready")
        run.notes.append("заустављено пре слања наруџбе - наруџба НИЈЕ послата")
        return checks


if __name__ == "__main__":
    pregled.main([Ekupi()])
