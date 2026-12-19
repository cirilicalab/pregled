"""Automation for www.tehnomanija.rs (see pregled.py for the shared library).

Single-page Magento 2 checkout behind Cloudflare (persistent real-Chrome
profile + user/import/ session). Category -> product -> "DODAJ U KORPU" ->
/checkout/#shipping shows address, delivery, payment and the final "NARUČI"
button on one page. Runs a Latin control and Cyrillic test with inline blur
validation and NEVER clicks "NARUČI" - no order is ever placed.

Run:  DISPLAY=:0 .venv/bin/python src/tehnomanija.py
"""

import pregled
from pregled import (ADDRESS, ADDRESS_LATIN, CITY, CITY_LATIN, EMAIL,
                      FIRST_NAME, FIRST_NAME_LATIN, LAST_NAME, LAST_NAME_LATIN,
                      PHONE_DIGITS, ZIP, UIChangedError)


class Tehnomanija(pregled.ChromeSessionFlow):
    SITE = {"name": "Tehnomanija", "category": "shopping",
            "url": "tehnomanija.rs"}
    STORE_NAME = "tehnomanija"
    BASE_URL = "https://www.tehnomanija.rs"
    CATEGORIES = ["/bela-tehnika/ves-masine/masine-za-susenje-vesa",
                  "/bela-tehnika", "/it-i-gaming"]

    def add_to_cart(self, page):
        for path in self.CATEGORIES:
            page.goto(self.BASE_URL + path, wait_until="domcontentloaded")
            page.wait_for_timeout(4000)
            pregled.accept_cookies(page)
            href = page.evaluate("""() => {
              const a = Array.from(document.querySelectorAll(
                'a.product-item-link, a.product-item-photo'))
                .find(a => a.offsetParent && a.href.includes('tehnomanija.rs'));
              return a ? a.href : null;
            }""")
            if not href:
                continue
            page.goto(href, wait_until="domcontentloaded")
            page.wait_for_timeout(4000)
            page.evaluate("""() => document.querySelectorAll(
              '.modals-overlay, .ui-dialog').forEach(e => e.remove())""")
            add = page.locator("#product-addtocart-button:visible").first
            if not add.count():
                continue
            try:
                with page.expect_response(
                        lambda r: "/checkout/cart/add/" in r.url,
                        timeout=15000):
                    add.click()
                page.wait_for_timeout(4000)
                return href
            except Exception:
                continue
        raise UIChangedError("no product could be added to cart")

    def open_shipping(self, page):
        try:
            page.goto(f"{self.BASE_URL}/checkout/#shipping",
                      wait_until="domcontentloaded")
        except Exception as e:
            if "ERR_ABORTED" not in str(e):
                raise
        page.wait_for_selector("input[name='firstname']:visible", timeout=20000)
        page.wait_for_timeout(3000)
        pregled.accept_cookies(page)

    @staticmethod
    def fill_fields(page, first, last, street, city):
        for name, val in [("username", EMAIL), ("firstname", first),
                          ("lastname", last), ("street[0]", street),
                          ("city", city), ("postcode", ZIP),
                          ("broj_telefona", PHONE_DIGITS)]:
            loc = page.locator(f"input[name='{name}']:visible").first
            if not loc.count():
                raise UIChangedError(f"checkout field '{name}' not found")
            loc.fill(val)
            loc.press("Tab")
            page.wait_for_timeout(350)
        ship = page.locator("#s_method_shippingpercategory_shippingpercategory")
        if ship.count() and not ship.is_checked():
            ship.check()
            page.wait_for_timeout(800)

    @staticmethod
    def field_errors(page):
        return page.evaluate("""() => {
          const out = [];
          for (const el of document.querySelectorAll(
              '.checkout-container input[aria-invalid="true"]')) {
            if (!el.offsetParent) continue;
            const field = el.closest('.field');
            const err = field ? field.querySelector('.field-error') : null;
            out.push([el.name || el.id || '',
                      err ? err.innerText.trim() : 'aria-invalid']);
          }
          return out;
        }""")

    def run(self, run):
        page = run.page
        product_url = self.add_to_cart(page)
        run.notes.append(f"коришћен производ: {product_url}")
        self.open_shipping(page)

        # 1. Latin control.
        self.fill_fields(page, FIRST_NAME_LATIN, LAST_NAME_LATIN,
                         ADDRESS_LATIN, CITY_LATIN)
        latin_errors = self.field_errors(page)
        if latin_errors:
            raise UIChangedError(f"control check failed: Latin data rejected "
                                 f"({latin_errors!r})")
        run.notes.append("контролна провера: латинични подаци прихваћени без "
                         "грешака валидације")

        # 2. Cyrillic test (single-page checkout: never click 'NARUČI').
        self.fill_fields(page, FIRST_NAME, LAST_NAME, ADDRESS, CITY)
        values = {n: page.locator(f"input[name='{n}']:visible").first.input_value()
                  for n in ("firstname", "lastname", "street[0]", "city")}
        errors = self.field_errors(page)
        bad = " | ".join(f"{h} {m}" for h, m in errors).lower()
        run.notes.append("поруке валидације поља: "
                         + (repr(errors) if errors else "(нема)"))

        checks = {
            "name": values["firstname"] == FIRST_NAME
                    and values["lastname"] == LAST_NAME
                    and not any(k in bad for k in ("firstname", "lastname")),
            "address": values["street[0]"] == ADDRESS
                       and not any(k in bad for k in ("street", "adres", "ulic")),
            "city name": values["city"] == CITY
                         and not any(k in bad for k in ("city", "grad")),
        }
        pregled.shot_field(run, "cyrillic_name",
                           [page.locator("input[name='firstname']:visible"),
                            page.locator("input[name='lastname']:visible")],
                           checks["name"],
                           problem=None if checks["name"] else
                           pregled.validation_problem("name"))
        pregled.shot_field(run, "cyrillic_address",
                           page.locator("input[name='street[0]']:visible"),
                           checks["address"],
                           problem=None if checks["address"] else
                           pregled.validation_problem("address"))
        checks["city name"] = pregled.shot_city_country(
            run, page.locator("input[name='city']:visible"),
            checks["city name"],
            city_reason=None if checks["city name"] else "validation")
        for key, ok in checks.items():
            run.notes.append(
                f"поље '{key}': " + ("прихваћено" if ok else "ОДБИЈЕНО"))
        run.shot("checkout_ready",
                 scroll_to=page.locator("button:has-text('NARUČI')").last)
        run.notes.append("једностранична наплата: заустављено пре дугмета "
                         "'NARUČI' - наруџба НИЈЕ послата")
        return checks


if __name__ == "__main__":
    pregled.main([Tehnomanija()])
