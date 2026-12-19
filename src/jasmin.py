"""Automation for jasmin.rs (Magento, see pregled.py for the library).

Guest checkout: search -> product -> cart -> shipping form with Cyrillic
test data, stop before placing the order.

Run:  .venv/bin/python src/jasmin.py
"""

import re

import pregled
from pregled import (ADDRESS, CITY, CITY_LATIN, EMAIL, FIRST_NAME, LAST_NAME,
                      PHONE_DIGITS, UIChangedError)


class Jasmin:
    SITE = {"name": "Jasmin", "category": "shopping", "url": "jasmin.rs"}
    STORE_NAME = "jasmin"
    BASE_URL = "https://www.jasmin.rs"
    HEADED = True
    LOCALE = "sr-Latn"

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
            city_reason=None if checks["city name"] else
            getattr(run, "city_reason", "validation"))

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
        fields = [("name", "firstname", FIRST_NAME),
                  ("name", "lastname", LAST_NAME),
                  ("address", "street[0]", ADDRESS)]
        for key, name, value in fields:
            self.fill(page, name, value)
            checks[key] = True

        run.city_reason = "validation"
        city_loc = page.locator("[name='city']:visible").first
        city_loc.click()
        city_loc.fill("")
        city_loc.press_sequentially(CITY_LATIN, delay=60)
        page.wait_for_timeout(2500)
        sugg_sel = (".bac-suggestions li:visible, #bac-place-container li:visible, "
                    "[role=option]:visible, .autocomplete-suggestion:visible")
        latin_sugg = page.locator(sugg_sel).count()
        if latin_sugg:
            page.locator(sugg_sel).first.click()
            page.wait_for_timeout(1000)
            run.notes.append("контролна провера града: латинични унос "
                             f"{CITY_LATIN!r} нуди предлоге")
        self.fill(page, "city", CITY)
        city_loc.press("Tab")
        page.wait_for_timeout(2000)
        cyr_sugg = page.locator(sugg_sel).count()
        if cyr_sugg:
            page.locator(sugg_sel).first.click()
            page.wait_for_timeout(1000)
        elif latin_sugg:
            run.city_reason = "list"
            checks["city name"] = False
            run.notes.append(f"поље 'city': ћирилични унос {CITY!r} не нуди "
                             "предлоге са латиничне листе градова")
        checks.setdefault("city name", True)

        tel = page.locator("[name='telephone']:visible").first
        if not tel.count():
            raise UIChangedError("checkout field 'telephone' not found")
        tel.fill(PHONE_DIGITS)

        page.wait_for_timeout(1000)
        for key, name, _ in fields + [("city name", "city", CITY)]:
            state = self.field_state(page, name)
            if state["error"]:
                checks[key] = False
                run.notes.append(
                    f"поље '{name}': одбијено валидацијом сајта: "
                    f"{state['error']!r}")
        self.shoot_fields(run, checks)

        # Amasty one-page checkout has only the final "Poruči" submit; click a
        # non-submit "Nastavi"/"Dalje" button only if the theme provides one.
        advanced = pregled.js_click(
            page, "^(nastavi|dalje)( na plaćanje)?$")
        if advanced:
            page.wait_for_timeout(6000)
        else:
            run.notes.append("једностранична наплата: заустављено пре финалног "
                             "дугмета 'Poruči' - наруџба НИЈЕ послата")
        run.shot("checkout_ready")
        run.notes.append("заустављено пре слања наруџбе - наруџба НИЈЕ послата")
        return checks


if __name__ == "__main__":
    pregled.main([Jasmin()])
