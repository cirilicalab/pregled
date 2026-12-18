"""Automation for www.vitapur.rs (see pregled.py for the shared library).

Magento one-page guest checkout behind Cloudflare (persistent real-Chrome
profile + user/import/ session). Category -> direct "Dodaj u korpu" ->
/checkout/cart/ -> "NASTAVITE NA UPIS PODATAKA ZA DOSTAVU" ->
/checkout/onepage/. The category cookie dialog appears on scroll and is
accepted via .cookie-banner-btn-allow. City/postcode is a SlimSelect
(#billing-post-code) listing Latin city names. Runs a
Latin control and stops on step 4 ("Način plaćanja") before
"ZAVRŠITE KUPOVINU" - no order is ever placed.

Run:  DISPLAY=:0 .venv/bin/python src/vitapur.py
"""

import pregled
from pregled import (ADDRESS, ADDRESS_LATIN, CITY, CITY_CONTROL, EMAIL,
                      FIRST_NAME, FIRST_NAME_LATIN, LAST_NAME, LAST_NAME_LATIN,
                      PHONE_DIGITS, ZIP, UIChangedError)


class Vitapur(pregled.ChromeSessionFlow):
    SITE = {"name": "Vitapur", "category": "shopping", "url": "vitapur.rs"}
    STORE_NAME = "vitapur"
    BASE_URL = "https://www.vitapur.rs"
    CATEGORIES = ["/kuhinja/kuvanje-i-pecenje", "/spavaca-soba", "/dom"]

    def add_to_cart(self, page):
        for path in self.CATEGORIES:
            page.goto(self.BASE_URL + path, wait_until="domcontentloaded")
            page.wait_for_timeout(4000)
            pregled.accept_cookies(page)
            btn = page.locator("button.btn-cart:visible").first
            if not btn.count():
                continue
            btn.scroll_into_view_if_needed()
            page.wait_for_timeout(1500)
            pregled.accept_cookies(page)
            pid = btn.get_attribute("data-product") or "?"
            btn.click()
            try:
                page.wait_for_function(
                    "() => /[1-9]/.test(document.querySelector("
                    "'#top-basket-link')?.innerText || '')", timeout=10000)
                return f"{self.BASE_URL + path} (product_id={pid})"
            except Exception:
                pregled.accept_cookies(page)
        raise UIChangedError("no product could be added to cart")

    def open_checkout(self, page):
        page.goto(f"{self.BASE_URL}/checkout/cart/",
                  wait_until="domcontentloaded")
        page.wait_for_timeout(4000)
        btn = page.locator("a.btn-proceed-checkout:visible").first
        if not btn.count():
            raise UIChangedError("cart is empty or proceed button not found")
        btn.click()
        page.wait_for_selector("#billing\\:firstname", state="visible",
                               timeout=15000)
        page.wait_for_timeout(1500)

    @staticmethod
    def fill_fields(page, first, last, street):
        for sel, val in [("#billing\\:firstname", first),
                         ("#billing\\:lastname", last),
                         ("#billing\\:street1", street),
                         ("#billing\\:email", EMAIL),
                         ("#billing\\:telephone", PHONE_DIGITS)]:
            loc = page.locator(sel)
            if not loc.count():
                raise UIChangedError(f"checkout field '{sel}' not found")
            loc.fill(val)
            loc.press("Tab")
            page.wait_for_timeout(300)
        page.wait_for_timeout(400)

    @staticmethod
    def confirm_options(page):
        # Selecting a postcode reloads the shipping block and clears radios.
        page.locator("#billing\\:use_for_shipping_yes").check()
        page.wait_for_timeout(500)
        ship = page.locator("#s_method_vitapur_shipping_aks")
        if ship.count() and not ship.is_checked():
            ship.check()
            page.wait_for_timeout(500)
        terms = page.locator("#billing\\:terms")
        if not terms.is_checked():
            terms.check()
            page.wait_for_timeout(300)

    @staticmethod
    def pick_city(page, query, pick_zip=None):
        """Search the SlimSelect city/postcode widget; return matching labels."""
        page.locator(".select-autocomplete-container .ss-main").first.click()
        page.wait_for_timeout(1200)
        srch = page.locator(".ss-search input:visible, "
                            ".ss-content input[type='search']:visible").first
        srch.fill("")
        try:
            with page.expect_response(
                    lambda r: "shippingPosts" in r.url, timeout=8000) as resp:
                srch.press_sequentially(query, delay=60)
            results = resp.value.json()
        except Exception:
            results = []
        page.wait_for_timeout(1000)
        labels = [o.get("text", "") for o in results if o.get("text")]
        if pick_zip:
            match = page.locator(".ss-content .ss-option:visible",
                                 has_text=pick_zip).first
            if not match.count():
                page.keyboard.press("Escape")
                return labels, False
            match.click()
            page.wait_for_timeout(1000)
            return labels, True
        return labels, bool(labels)

    @staticmethod
    def submit(page):
        btn = page.get_by_text("DALJE NA IZBOR PLAĆANJA", exact=False).or_(
            page.get_by_text("ДАЉЕ НА ИЗБОР ПЛАЋАЊА", exact=False)).first
        if not btn.count():
            raise UIChangedError("'DALJE NA IZBOR PLAĆANJA' button not found")
        btn.scroll_into_view_if_needed()
        btn.click()
        page.wait_for_timeout(1000)
        try:
            page.wait_for_function(
                "() => { const b = document.querySelector('.loading-bar'); "
                "return !b || b.offsetParent === null || "
                "getComputedStyle(b).display === 'none'; }", timeout=20000)
        except Exception:
            pass
        page.wait_for_timeout(2000)
        body = page.inner_text("body")
        return "4. Način plaćanja" in body or "4. Начин плаћања" in body

    def run(self, run):
        page = run.page
        product = self.add_to_cart(page)
        run.notes.append(f"коришћен производ: {product}")
        self.open_checkout(page)

        # 1. Latin control.
        self.fill_fields(page, FIRST_NAME_LATIN, LAST_NAME_LATIN, ADDRESS_LATIN)
        _, picked = self.pick_city(page, ZIP, pick_zip=ZIP)
        if not picked:
            raise UIChangedError("control check failed: Latin postcode not found")
        self.confirm_options(page)
        if not self.submit(page):
            errors = pregled.field_errors(page)
            raise UIChangedError(f"control check failed: Latin data rejected "
                                 f"({errors!r})")
        run.notes.append("контролна провера: латинични подаци прихваћени; "
                         "отворен корак 'Način plaćanja'")
        self.open_checkout(page)

        # 2. Cyrillic test. Note: /checkout/onepage/ does not load cyrillic.js,
        # so Vitapur renders the checkout form in Latin even with Cyrillic on.
        run.notes.append("страница /checkout/onepage/ не учитава cyrillic.js "
                         "и приказује форму на латиници")
        self.fill_fields(page, FIRST_NAME, LAST_NAME, ADDRESS)
        city_field = page.locator(".select-autocomplete-container").first
        cyr_labels, _ = self.pick_city(page, CITY)
        run.notes.append(
            f"препознавање града {CITY!r} (shippingPosts): "
            + (f"пронађено {cyr_labels!r}" if cyr_labels else
               "нема резултата (празна листа - само латинични називи градова)"))
        run.shot("cyrillic_city", scroll_to=city_field, highlight=city_field,
                 problem=None if cyr_labels else
                 f"Град није могуће изабрати на ћирилици: претрага за „{CITY}“ "
                 "не враћа резултате, па се град мора изабрати на латиници.")
        page.keyboard.press("Escape")
        page.wait_for_timeout(400)
        _, picked = self.pick_city(page, ZIP, pick_zip=ZIP)
        if not picked:
            raise UIChangedError("postcode selection failed in Cyrillic test")
        self.confirm_options(page)
        run.notes.append(
            f"град/поштански број изабран из латиничне листе ({ZIP} / {CITY_CONTROL})")

        name_field = page.locator("#billing\\:lastname")
        addr_field = page.locator("#billing\\:street1")
        pre_errors = pregled.field_errors(page)
        pre_bad = " | ".join(f"{h} {m}" for h, m in pre_errors).lower()
        name_bad = any(k in pre_bad for k in ("firstname", "lastname", "ime",
                                              "prezime", "име", "презиме"))
        addr_bad = any(k in pre_bad for k in ("street", "ulic", "adres",
                                              "улиц", "адрес"))
        run.shot("cyrillic_name", scroll_to=name_field,
                 highlight=name_field if name_bad else None,
                 problem="Име и презиме на ћирилици нису прихваћени." if name_bad else None)
        run.shot("cyrillic_address", scroll_to=addr_field,
                 highlight=addr_field if addr_bad else None,
                 problem="Адреса на ћирилици није прихваћена." if addr_bad else None)

        advanced = self.submit(page)
        errors = pregled.field_errors(page)
        run.notes.append("поруке валидације после наставка: "
                         + (repr(errors) if errors else "(нема)"))
        bad = " | ".join(f"{h} {m}" for h, m in errors).lower()

        def rejected(*keys):
            return any(k in bad for k in keys)

        checks = {
            "name": advanced and not name_bad and not rejected(
                "firstname", "lastname", "ime", "prezime", "име", "презиме"),
            "address": advanced and not addr_bad and not rejected(
                "street", "ulic", "adres", "улиц", "адрес"),
            # City must be chosen from a Latin-only dropdown (Cyrillic city
            # search returns no Cyrillic city names).
            "city name": False,
        }
        for key, ok in checks.items():
            run.notes.append(
                f"поље '{key}': " + ("прихваћено" if ok else "ОДБИЈЕНО"))
        run.shot("checkout_ready",
                 scroll_to=page.get_by_text("ZAVRŠITE KUPOVINU", exact=False).or_(
                     page.get_by_text("ЗАВРШИТЕ КУПОВИНУ", exact=False)).last)
        run.notes.append("заустављено пре 'ZAVRŠITE KUPOVINU' - наруџба НИЈЕ послата")
        return checks


if __name__ == "__main__":
    pregled.main([Vitapur()])
