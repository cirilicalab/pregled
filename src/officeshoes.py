"""Automation for www.officeshoes.rs (see pregled.py for the shared library).

Guest checkout: product -> pick size -> "Dodaj u korpu ›" -> /cart ->
"Poruči iz korpe ›" -> /cart/checkout ("Završni korak - Unesite Vaše podatke").
The final "ZAVRŠI - POTVRDI PORUDŽBINU" button (#checkout_form_submit) places
the order and is NEVER clicked; Cyrillic acceptance is read from the plain
text inputs and HTML5/Parsley validation state on blur.

Run:  .venv/bin/python src/officeshoes.py
"""

import re

import pregled
from pregled import (CITY, EMAIL, FIRST_NAME, LAST_NAME, PHONE, STREET,
                      STREET_NO, UIChangedError, ZIP)


class Officeshoes:
    SITE = {"name": "Office Shoes", "category": "shopping", "url": "officeshoes.rs"}
    STORE_NAME = "officeshoes"
    BASE_URL = "https://www.officeshoes.rs"
    PRODUCT_RE = re.compile(r"officeshoes\.rs/[a-z0-9-]+/\d+/?$")

    def open_checkout(self, page):
        page.goto(self.BASE_URL, wait_until="domcontentloaded")
        page.wait_for_timeout(4000)
        pregled.js_click(page, "prihvati|saglasan|slazem|odobri")
        hrefs = page.evaluate(r"""(pat) => {
          const re = new RegExp(pat);
          return [...new Set([...document.querySelectorAll('a[href]')]
            .filter(a => a.offsetParent && re.test(a.href) && a.querySelector('img') &&
                         !/sadrzaj-|\/obuca-|users\//i.test(a.href))
            .map(a => a.href))].slice(0, 8);
        }""", self.PRODUCT_RE.pattern)
        if not hrefs:
            raise UIChangedError("no product links found on homepage")
        href = None
        for candidate in hrefs:
            page.goto(candidate, wait_until="domcontentloaded")
            page.wait_for_timeout(3500)
            size = page.locator("button.product-size-button:not(.disabled):not([tabindex='-1'])").first
            if size.count():
                href = candidate
                size.click(force=True)
                break
        if not href:
            raise UIChangedError("no in-stock product with a size button found")
        page.wait_for_timeout(800)
        page.wait_for_timeout(1000)
        # Selecting a size adds the item and redirects to /cart.
        page.wait_for_timeout(3000)
        if "/cart" not in page.url and not pregled.js_click(page, "dodaj u korpu"):
            raise UIChangedError("size selection did not add the item to cart")
        page.wait_for_timeout(2000)
        page.goto(f"{self.BASE_URL}/cart", wait_until="domcontentloaded")
        page.wait_for_timeout(3500)
        page.goto(f"{self.BASE_URL}/cart/checkout", wait_until="domcontentloaded")
        page.wait_for_timeout(4000)
        if not page.locator("#billing_name:visible").count():
            raise UIChangedError("guest checkout form did not appear")
        return href

    def run(self, run):
        page = run.page
        product_url = self.open_checkout(page)
        run.notes.append(f"коришћен производ: {product_url}")

        fields = [("name", "#billing_name", FIRST_NAME),
                  ("name", "#billing_surname", LAST_NAME),
                  ("address", "#billing_address", STREET),
                  ("address", "#billing_address_number", STREET_NO),
                  ("city name", "#billing_city", CITY)]
        for _, sel, value in fields:
            loc = page.locator(sel)
            if not loc.count():
                raise UIChangedError(f"checkout field '{sel}' not found")
            loc.fill(value)
            loc.press("Tab")
            page.wait_for_timeout(400)
        for sel, value in [("#billing_pnum", ZIP), ("#billing_phone", PHONE),
                           ("#billing_email", EMAIL)]:
            page.fill(sel, value)
        page.locator("#billing_country").click()
        page.wait_for_timeout(800)

        checks = {}
        for key, sel, value in fields:
            state = page.locator(sel).evaluate(
                """e => ({kept: e.value, valid: e.checkValidity(),
                          cls: e.className,
                          err: e.closest('.form-group') ? e.closest('.form-group').innerText : ''})""")
            ok = state["kept"] == value and state["valid"] and \
                "error" not in state["cls"].lower()
            checks[key] = checks.get(key, True) and ok
            run.notes.append(
                f"поље '{sel}' <- {value!r}: задржано={state['kept']!r}, "
                f"HTML5 валидно={state['valid']}")

        pregled.shot_field(run, "cyrillic_name",
                           [page.locator("#billing_name"),
                            page.locator("#billing_surname")], checks["name"],
                           problem=None if checks["name"] else
                           pregled.validation_problem("name"))
        pregled.shot_field(run, "cyrillic_address",
                           [page.locator("#billing_address"),
                            page.locator("#billing_address_number")],
                           checks["address"],
                           problem=None if checks["address"] else
                           pregled.validation_problem("address"))
        checks["city name"] = pregled.shot_city_country(
            run, page.locator("#billing_city"), checks["city name"],
            city_reason=None if checks["city name"] else "validation")
        run.notes.append("дозвољено је само клијентско тестирање поља; "
                         "дугме за слање наруџбе није кликнуто")
        for key, ok in checks.items():
            run.notes.append(
                f"поље '{key}': " + ("прихваћено" if ok else "ОДБИЈЕНО"))
        run.shot("checkout_ready",
                 scroll_to=page.locator("#checkout_form_submit"))
        run.notes.append("заустављено пре дугмета 'ZAVRŠI - POTVRDI PORUDŽBINU' "
                         "(#checkout_form_submit) - наруџба НИЈЕ послата")
        return checks


if __name__ == "__main__":
    pregled.main([Officeshoes()])
