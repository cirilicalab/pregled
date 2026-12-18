"""Automation for www.dexy.co.rs (see pregled.py for the shared library).

Guest checkout on the same Nubia/Typeahead platform as sportvision.rs:
category -> one-size product ("Dodaj u korpu" directly on the listing) ->
/kupovina -> "Sledeći korak" -> guest address form ("Adresa za dostavu").
A Mautic promo iframe (.mf-modal-iframe) opens on scroll; closing it via its
own Mautic.closeFocusModal handler sets mautic_focus_18, so one reload keeps
it suppressed for the session. Runs a Latin control (city and street picked
from the typeahead dropdowns), then the Cyrillic test. Stops before step 4
("Pregled korpe" / order submit) - no order is ever placed.

Run:  .venv/bin/python src/dexy.py
"""

import pregled
from pregled import (CITY, CITY_CONTROL, EMAIL, FIRST_NAME, FIRST_NAME_LATIN,
                      LAST_NAME, LAST_NAME_LATIN, PHONE_LOCAL, STREET,
                      STREET_NO, STREET_QUERY_LATIN, UIChangedError)

PHONE_381 = f"381{PHONE_LOCAL}"


class Dexy:
    SITE = {"name": "Dexy Co Kids", "category": "shopping", "url": "dexy.co.rs"}
    STORE_NAME = "dexy"
    BASE_URL = "https://www.dexy.co.rs"
    CATEGORIES = ["/plisane-igracke", "/edukativne-i-interaktivne-igracke",
                  "/igracke"]
    ADD_BTN = ("button[aria-label='Dodaj u korpu']:not([data-product-comb-id='-1']):visible")

    def dismiss_overlays(self, page):
        for frame in page.frames:
            if frame == page.main_frame:
                continue
            try:
                if frame.locator(".mf-modal-close").count():
                    frame.evaluate(
                        "() => { if (window.Mautic) "
                        "window.Mautic.closeFocusModal('modal'); }")
                    page.wait_for_timeout(1500)
                    page.reload(wait_until="domcontentloaded")
                    page.wait_for_timeout(3500)
                    break
            except Exception:
                pass
        page.evaluate("""() => {
          document.querySelectorAll('.mf-modal-overlay, .mf-modal-iframe')
            .forEach(e => e.remove());
          document.body.classList.remove('MauticFocusModal');
        }""")

    def add_to_cart(self, page):
        for path in self.CATEGORIES:
            page.goto(self.BASE_URL + path, wait_until="domcontentloaded")
            page.wait_for_timeout(4000)
            self.dismiss_overlays(page)
            btns = page.locator(self.ADD_BTN)
            for i in range(btns.count()):
                btn = btns.nth(i)
                if not btn.is_enabled():
                    continue
                pid = btn.get_attribute("data-product-id") or "?"
                btn.scroll_into_view_if_needed()
                btn.click()
                try:
                    page.wait_for_function(
                        "() => parseInt(document.querySelector("
                        "'.nbf-cart-total')?.innerText || '0', 10) > 0",
                        timeout=8000)
                    return f"{self.BASE_URL + path} (product_id={pid})"
                except Exception:
                    self.dismiss_overlays(page)
        raise UIChangedError("no one-size product could be added to cart")

    def next_step(self, page):
        btn = page.locator("button:has-text('Sledeći korak'):visible, "
                           "a:has-text('Sledeći korak'):visible").first
        if not btn.count():
            raise UIChangedError("'Sledeći korak' button not found")
        btn.scroll_into_view_if_needed()
        btn.click()
        page.wait_for_timeout(5000)

    def open_address_form(self, page):
        page.goto(f"{self.BASE_URL}/kupovina", wait_until="domcontentloaded")
        page.wait_for_timeout(4000)
        if "korpa je prazna" in page.inner_text("body").lower():
            raise UIChangedError("cart is empty after adding a product")
        self.next_step(page)
        self.dismiss_overlays(page)
        if not page.locator("#cart_onepage_firstname:visible").count():
            self.next_step(page)
        if not page.locator("#cart_onepage_firstname:visible").count():
            raise UIChangedError("guest address form did not appear")

    @staticmethod
    def fill_common(page, first, last):
        for field, value in [("cart_onepage_firstname", first),
                             ("cart_onepage_lastname", last),
                             ("cart_onepage_email", EMAIL),
                             ("cart_onepage_phone", PHONE_381)]:
            loc = page.locator(f"#{field}")
            if not loc.count():
                raise UIChangedError(f"checkout field '{field}' not found")
            loc.fill(value)
            loc.press("Tab")
            page.wait_for_timeout(300)

    @staticmethod
    def fill_street_no(page):
        # Selecting a street suggestion resets the street number field.
        loc = page.locator("#cart_onepage_street_no")
        loc.fill(STREET_NO)
        loc.press("Tab")
        page.wait_for_timeout(500)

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
            page.wait_for_timeout(800)
            return False
        page.wait_for_timeout(500)
        sug = page.locator(".tt-suggestion:visible")
        pick = page.locator(f".tt-suggestion:visible:has-text('{prefer}')") \
            if prefer else sug
        (pick.first if pick.count() else sug.first).click()
        page.wait_for_timeout(1200)
        return True

    def run(self, run):
        page = run.page
        product = self.add_to_cart(page)
        run.notes.append(f"коришћен производ: {product}")
        self.open_address_form(page)

        # 1. Latin control: city + street must be picked from the dropdowns.
        self.fill_common(page, FIRST_NAME_LATIN, LAST_NAME_LATIN)
        if not self.pick_typeahead(page, "cart_onepage_city", CITY_CONTROL,
                                   prefer=CITY_CONTROL) or \
                not self.pick_typeahead(page, "cart_onepage_street",
                                        STREET_QUERY_LATIN,
                                        prefer=STREET_QUERY_LATIN):
            raise UIChangedError("control check failed: Latin city/street "
                                 "not found in typeahead")
        self.fill_street_no(page)
        self.next_step(page)
        if page.locator("#cart_onepage_firstname:visible").count():
            errors = pregled.field_errors(page)
            raise UIChangedError(f"control check failed: Latin data "
                                 f"rejected ({errors!r})")
        run.notes.append("контролна провера: латинични подаци прихваћени; "
                         "отворен корак 'Isporuka i plaćanje'")
        page.locator("button:has-text('Prethodni korak'):visible, "
                     "a:has-text('Prethodni korak'):visible").first.click()
        page.wait_for_selector("#cart_onepage_firstname", state="visible",
                               timeout=10000)
        page.wait_for_timeout(1500)

        # 2. Cyrillic test.
        self.fill_common(page, FIRST_NAME, LAST_NAME)
        cyr_city_found = self.pick_typeahead(page, "cart_onepage_city", CITY)
        cyr_street_found = self.pick_typeahead(page, "cart_onepage_street",
                                               STREET)
        self.fill_street_no(page)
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

        run.shot("cyrillic_name",
                 scroll_to=page.locator("#cart_onepage_lastname"))
        city_loc = page.locator("#cart_onepage_city")
        street_loc = page.locator("#cart_onepage_street")
        run.shot("cyrillic_city", scroll_to=city_loc,
                 highlight=None if cyr_city_found else city_loc,
                 problem=None if cyr_city_found else
                 pregled.list_problem("city name"))
        run.shot("cyrillic_address", scroll_to=street_loc,
                 highlight=None if cyr_street_found else street_loc,
                 problem=None if cyr_street_found else
                 pregled.list_problem("address"))

        self.next_step(page)
        errors = pregled.field_errors(page)
        run.notes.append("поруке валидације после наставка: "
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
        for key, ok in checks.items():
            run.notes.append(
                f"поље '{key}': " + ("прихваћено" if ok else "ОДБИЈЕНО"))
        run.shot("checkout_ready")
        run.notes.append("заустављено пре корака 'Pregled korpe' - наруџба "
                         "НИЈЕ послата")
        return checks


if __name__ == "__main__":
    pregled.main([Dexy()])
