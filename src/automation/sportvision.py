"""Automation for www.sportvision.rs (see pregled.py for the shared library).

Guest checkout: category -> product (pick an available size) -> /kupovina
single-page checkout with the address form. Runs a Latin control (city and
street must be picked from the typeahead dropdown), then the Cyrillic test:
name is plain text, while city and street use a Latin-only typeahead (Cyrillic
queries return "Prazna lista" and are cleared on blur). Stops before placing
the order.

Run:  .venv/bin/python src/sportvision.py
"""

import re

import pregled
from pregled import (CITY, CITY_CONTROL, EMAIL, FIRST_NAME, FIRST_NAME_LATIN,
                      LAST_NAME, LAST_NAME_LATIN, PHONE_INTL, STREET,
                      STREET_NO, STREET_QUERY_LATIN, UIChangedError)


class Sportvision:
    SITE = {"name": "Sport Vision", "category": "shopping", "url": "sportvision.rs"}
    STORE_NAME = "sportvision"
    BASE_URL = "https://www.sportvision.rs"
    LIST_URL = "https://www.sportvision.rs/patike/novo-u-ponudi-muskarci"
    PRODUCT_RE = re.compile(r"/patike/\d+-")

    def dismiss_overlays(self, page):
        page.keyboard.press("Escape")
        page.evaluate("""() => {
          const m = document.querySelector('#onload_modal');
          if (m) { m.classList.remove('show'); m.style.display = 'none'; }
          document.querySelector('.modal-backdrop')?.remove();
          document.body.style.overflow = '';
        }""")
        page.wait_for_timeout(400)
        try:
            uc = page.locator("#usercentrics-cmp-ui").get_by_text(
                "Prihvati sve", exact=False).first
            if uc.count() and uc.is_visible():
                uc.click(timeout=2000)
                page.wait_for_timeout(800)
        except Exception:
            pass

    def find_product_url(self, page):
        page.goto(self.LIST_URL, wait_until="domcontentloaded")
        page.wait_for_timeout(4500)
        self.dismiss_overlays(page)
        href = page.evaluate("""(pat) => {
          const re = new RegExp(pat);
          const a = [...document.querySelectorAll('a[href]')]
            .find(a => a.offsetParent && re.test(a.href));
          return a ? a.href : null;
        }""", self.PRODUCT_RE.pattern)
        if not href:
            raise UIChangedError("no product links found on category page")
        return href

    def add_to_cart(self, page, product_url):
        page.goto(product_url, wait_until="domcontentloaded")
        page.wait_for_timeout(4500)
        self.dismiss_overlays(page)
        page.evaluate("""() => {
          const s = [...document.querySelectorAll('div.nb-size-value')]
            .find(e => e.offsetParent &&
              !/disabled|out-of-stock|inactive/i.test(
                e.className + ' ' + (e.parentElement ? e.parentElement.className : '')));
          if (s) s.click();
        }""")
        page.wait_for_timeout(800)
        btn = page.locator("button.nb-add-to-cart").first
        try:
            btn.wait_for(state="visible", timeout=5000)
        except Exception:
            raise UIChangedError("'Dodaj u korpu' button not found")
        if "disabled" in (btn.get_attribute("class") or ""):
            raise UIChangedError("no available size; add-to-cart stayed disabled")
        btn.evaluate("e => e.click()")
        page.wait_for_timeout(3000)

    def open_address_form(self, page):
        # Single-page checkout: cart, delivery and the address form are all
        # on /kupovina; "Dostava na adresu" is preselected.
        page.goto(f"{self.BASE_URL}/kupovina", wait_until="domcontentloaded")
        page.wait_for_timeout(3500)
        self.dismiss_overlays(page)
        if "korpa je prazna" in page.inner_text("body").lower():
            raise UIChangedError("cart is empty after adding a product")
        if not page.locator("#cart_onepage_firstname").count():
            raise UIChangedError("shipping address form did not appear")

    @staticmethod
    def fill_common(page, first, last):
        for field, value in [("cart_onepage_firstname", first),
                             ("cart_onepage_lastname", last),
                             ("cart_onepage_email", EMAIL),
                             ("cart_onepage_phone", PHONE_INTL),
                             ("cart_onepage_street_no", STREET_NO)]:
            loc = page.locator(f"#{field}")
            if not loc.count():
                raise UIChangedError(f"checkout field '{field}' not found")
            loc.fill(value)
            loc.press("Tab")
            page.wait_for_timeout(300)

    @staticmethod
    def pick_typeahead(page, field, query, prefer=None):
        """Type into a .tt-input typeahead and pick a matching suggestion."""
        loc = page.locator(f"#{field}")
        loc.click()
        loc.fill("")
        loc.press_sequentially(query, delay=60)
        try:
            page.wait_for_selector(".tt-suggestion", state="visible",
                                   timeout=5000)
        except Exception:
            loc.press("Tab")
            return False
        page.wait_for_timeout(500)
        sug = page.locator(".tt-suggestion:visible")
        pick = page.locator(f".tt-suggestion:visible:has-text('{prefer}')") \
            if prefer else sug
        (pick.first if pick.count() else sug.first).click()
        page.wait_for_timeout(1000)
        return True

    def trigger_validation(self, page):
        """Tab through the form so inline (Parsley) validation fires."""
        for field in ("cart_onepage_firstname", "cart_onepage_lastname",
                      "cart_onepage_email", "cart_onepage_phone",
                      "cart_onepage_city", "cart_onepage_postcode",
                      "cart_onepage_street", "cart_onepage_street_no"):
            loc = page.locator(f"#{field}")
            if loc.count():
                loc.press("Tab")
                page.wait_for_timeout(200)
        page.wait_for_timeout(800)
        return pregled.field_errors(page)

    def run(self, run):
        page = run.page
        product_url = self.find_product_url(page)
        self.add_to_cart(page, product_url)
        run.notes.append(f"коришћен производ: {product_url}")
        self.open_address_form(page)

        # 1. Latin control: pick city + street from the typeahead dropdowns.
        self.fill_common(page, FIRST_NAME_LATIN, LAST_NAME_LATIN)
        if not self.pick_typeahead(page, "cart_onepage_city", CITY_CONTROL,
                                   prefer=CITY_CONTROL) or \
                not self.pick_typeahead(page, "cart_onepage_street", STREET_QUERY_LATIN,
                                        prefer=STREET_QUERY_LATIN):
            raise UIChangedError("control check failed: Latin city/street "
                                 "not found in typeahead")
        # The street typeahead re-renders the form, wiping the house number.
        page.fill("#cart_onepage_street_no", STREET_NO)
        page.wait_for_timeout(300)
        errors = self.trigger_validation(page)
        bad_control = " | ".join(f"{h} {m}" for h, m in errors).lower()
        if any(k in bad_control for k in
               ("city", "grad", "ulic", "ime", "prezime")) or \
                "street_no" in bad_control:
            raise UIChangedError(f"control check failed: Latin data "
                                 f"rejected ({errors!r})")
        run.notes.append("контролна провера: латинични град и улица изабрани "
                         "из падајуће листе, без порука о грешци")

        # 2. Cyrillic test.
        self.fill_common(page, FIRST_NAME, LAST_NAME)
        cyr_city_found = self.pick_typeahead(page, "cart_onepage_city", CITY)
        cyr_street_found = self.pick_typeahead(
            page, "cart_onepage_street", STREET)
        page.fill("#cart_onepage_street_no", STREET_NO)
        page.wait_for_timeout(300)
        run.notes.append(
            f"препознавање града {CITY!r}: "
            + ("предлог пронађен" if cyr_city_found else
               "нема предлога ('Prazna lista' - листа је само на латиници)"))
        run.notes.append(
            f"препознавање улице {STREET!r}: "
            + ("предлог пронађен" if cyr_street_found else
               "нема предлога ('Prazna lista' - листа је само на латиници)"))
        run.notes.append(
            f"вредности након бљура: град={page.input_value('#cart_onepage_city')!r}, "
            f"улица={page.input_value('#cart_onepage_street')!r}")

        errors = self.trigger_validation(page)
        run.notes.append("поруке валидације после таба кроз форму: "
                         + (repr(errors) if errors else "(нема)"))
        bad = " | ".join(f"{h} {m}" for h, m in errors).lower()
        name_rejected = any(k in bad for k in ("firstname", "lastname")) or \
            any("ime" in m.lower() or "prezime" in m.lower() for _, m in errors)
        city_rejected = not cyr_city_found or "city" in bad or "grad" in bad
        street_rejected = not cyr_street_found or \
            any(k in bad for k in ("street", "ulic"))
        checks = {
            "name": not name_rejected,
            "address": not street_rejected,
            "city name": not city_rejected,
        }
        pregled.shot_field(run, "cyrillic_name",
                           [page.locator("#cart_onepage_firstname"),
                            page.locator("#cart_onepage_lastname")],
                           checks["name"],
                           problem=None if checks["name"] else
                           pregled.validation_problem("name"))
        pregled.shot_field(run, "cyrillic_address",
                           [page.locator("#cart_onepage_street"),
                            page.locator("#cart_onepage_street_no")],
                           checks["address"],
                           problem=None if checks["address"] else
                           pregled.list_problem("address"))
        checks["city name"] = pregled.shot_city_country(
            run, page.locator("#cart_onepage_city"), checks["city name"],
            city_reason=None if checks["city name"] else "list")
        for key, ok in checks.items():
            run.notes.append(
                f"поље '{key}': " + ("прихваћено" if ok else "ОДБИЈЕНО"))
        run.shot("checkout_ready")
        run.notes.append("заустављено пре дугмета за слање наруџбе - наруџба "
                         "НИЈЕ послата")
        return checks


if __name__ == "__main__":
    pregled.main([Sportvision()])
