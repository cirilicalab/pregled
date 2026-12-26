"""Automation for www.gamecentar.rs (see pregled.py for the shared library).

Single-page Magento 2 checkout behind Cloudflare (persistent real-Chrome
profile + user/import/ session). Category (/akcije-i-popusti) -> product ->
"#product-addtocart-button" -> /checkout/ shows customer data, delivery,
payment and the final "Poruči" button on one page. Runs a Latin control and
Cyrillic test with inline blur validation and NEVER clicks "Poruči" - no
order is ever placed.

Run:  DISPLAY=:0 .venv/bin/python src/gamecentar.py
"""

import pregled
from pregled import (CITY, CITY_LATIN, EMAIL, FIRST_NAME, FIRST_NAME_LATIN,
                      LAST_NAME, LAST_NAME_LATIN, PHONE_DIGITS, STREET,
                      STREET_LATIN, STREET_NO, ZIP, UIChangedError)


class Gamecentar(pregled.ChromeSessionFlow):
    SITE = {"name": "Game Centar", "category": "shopping",
            "url": "gamecentar.rs"}
    STORE_NAME = "gamecentar"
    BASE_URL = "https://www.gamecentar.rs"
    CATEGORIES = ["/akcije-i-popusti", "/drustvene-igre.html",
                  "/igre/ps5-igre.html"]

    def open_checkout(self, page):
        for path in self.CATEGORIES:
            page.goto(self.BASE_URL + path, wait_until="domcontentloaded")
            page.wait_for_timeout(4000)
            pregled.accept_cookies(page)
            href = page.evaluate("""() => {
              const a = Array.from(document.querySelectorAll(
                'a.product-item-link, .product-item-name a, a.product-item-photo'))
                .find(a => a.offsetParent && a.href.includes('gamecentar.rs'));
              return a ? a.href : null;
            }""")
            if not href:
                continue
            page.goto(href, wait_until="domcontentloaded")
            page.wait_for_timeout(4000)
            add = page.locator("#product-addtocart-button:visible").first
            if not add.count():
                continue
            try:
                with page.expect_response(
                        lambda r: "/checkout/cart/add/" in r.url,
                        timeout=15000):
                    add.click()
                page.wait_for_timeout(4000)
                page.goto(f"{self.BASE_URL}/checkout/",
                          wait_until="domcontentloaded")
                page.wait_for_selector("input[name='firstname']:visible",
                                       timeout=20000)
                page.wait_for_timeout(3000)
                pregled.accept_cookies(page)
                return href
            except Exception:
                continue
        raise UIChangedError("could not reach Gamecentar checkout")

    @staticmethod
    def fill_fields(page, first, last, street):
        for name, val in [("username", EMAIL), ("firstname", first),
                          ("lastname", last), ("street[0]", street),
                          ("street[1]", STREET_NO),
                          ("telephone", PHONE_DIGITS)]:
            loc = page.locator(f"input[name='{name}']:visible").first
            if not loc.count():
                raise UIChangedError(f"checkout field '{name}' not found")
            loc.fill(val)
            loc.press("Tab")
            page.wait_for_timeout(350)
        ship = page.locator("#s_method_tablerate_bestway")
        if ship.count() and not ship.is_checked():
            ship.check()
            page.wait_for_timeout(600)
        pay = page.locator("#checkmo")
        if pay.count() and not pay.is_checked():
            pay.check()
            page.wait_for_timeout(600)
        terms = page.locator("#agreement_braintree_paypal_1")
        if terms.count() and not terms.is_checked():
            terms.check()
            page.wait_for_timeout(400)

    @staticmethod
    def pick_city(page, query, prefer=None):
        from urllib.parse import quote
        loc = page.locator("input[name='city']:visible").first
        loc.click()
        loc.fill("")
        results = []
        try:
            with page.expect_response(
                    lambda r: "placeservice" in r.url and
                    ("searchKey=" + quote(query) + "&") in r.url,
                    timeout=8000) as resp:
                loc.press_sequentially(query, delay=70)
            results = resp.value.json()
        except Exception:
            loc.press_sequentially(query[-1:], delay=70)
            page.wait_for_timeout(1500)
        page.wait_for_timeout(1000)
        labels = [f"{o.get('name', '')}, {o.get('municipality', '')}, "
                  f"{o.get('postcode', '')}" for o in results]
        if prefer:
            match = page.locator("#bac-place-container li:visible",
                                 has_text=prefer).first
            if not match.count() or not results:
                page.keyboard.press("Escape")
                return labels
            match.click()
            page.wait_for_timeout(1000)
            return labels
        page.keyboard.press("Escape")
        return labels

    @staticmethod
    def field_errors(page):
        return page.evaluate("""() => {
          const out = [];
          for (const el of document.querySelectorAll(
              'input[aria-invalid="true"], .field-error')) {
            if (!el.offsetParent) continue;
            const t = (el.innerText || '').trim();
            const id = el.name || el.id || '';
            if (t && t.length < 160) out.push([id, t]);
            else if (el.getAttribute('aria-invalid') === 'true')
              out.push([id, 'aria-invalid']);
          }
          return out;
        }""")

    def run(self, run):
        page = run.page
        product_url = self.open_checkout(page)
        run.notes.append(f"коришћен производ: {product_url}")

        # 1. Latin control.
        self.fill_fields(page, FIRST_NAME_LATIN, LAST_NAME_LATIN, STREET_LATIN)
        latin_city = self.pick_city(page, CITY_LATIN, prefer=ZIP)
        if not latin_city or page.locator("input[name='postcode']:visible").first.input_value() != ZIP:
            raise UIChangedError("control check failed: Latin city not found")
        latin_errors = self.field_errors(page)
        if latin_errors:
            raise UIChangedError(f"control check failed: Latin data rejected "
                                 f"({latin_errors!r})")
        run.notes.append("контролна провера: латинични подаци прихваћени "
                         "(град изабран из bac-place-autocomplete)")

        # 2. Cyrillic test (single-page checkout: never click 'Poruči').
        self.fill_fields(page, FIRST_NAME, LAST_NAME, STREET)
        cyr_city = self.pick_city(page, CITY)
        run.notes.append(f"препознавање града {CITY!r}: "
                         + (f"{cyr_city!r}" if cyr_city else
                            "нема предлога (празна листа - само латинични називи)"))
        self.pick_city(page, CITY_LATIN, prefer=ZIP)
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
            "address": values["street[0]"] == STREET
                       and not any(k in bad for k in ("street", "adres", "ulic")),
            "city name": bool(cyr_city) and not any(k in bad for k in ("city", "grad")),
        }
        pregled.shot_field(run, "cyrillic_name",
                           [page.locator("input[name='firstname']:visible"),
                            page.locator("input[name='lastname']:visible")],
                           checks["name"],
                           problem=None if checks["name"] else
                           pregled.validation_problem("name"))
        pregled.shot_field(run, "cyrillic_address",
                           [page.locator("input[name='street[0]']:visible"),
                            page.locator("input[name='street[1]']:visible")],
                           checks["address"],
                           problem=None if checks["address"] else
                           pregled.validation_problem("address"))
        checks["city name"] = pregled.shot_city_country(
            run, page.locator("input[name='city']:visible").first,
            checks["city name"],
            city_reason=None if checks["city name"] else "list")
        for key, ok in checks.items():
            run.notes.append(
                f"поље '{key}': " + ("прихваћено" if ok else "ОДБИЈЕНО"))
        run.shot("checkout_ready",
                 scroll_to=page.locator("button:has-text('Poruči')").last)
        run.notes.append("једностранична наплата: заустављено пре дугмета "
                         "'Poruči' - наруџба НИЈЕ послата")
        return checks


if __name__ == "__main__":
    pregled.main([Gamecentar()])
