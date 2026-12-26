"""Automation for fashionandfriends.com (see pregled.py for the shared library).

Account checkout - the "NASTAVITE NA PLAĆANJE" button opens a modal that only
offers "Platite koristeći svoj nalog" (guest checkout is not offered), so the
flow logs in with the account from user/secrets/accounts.json (pregled.account_for)
via the standard Magento login page, then walks the Magento/Knockout
checkout /rs/checkout/#shipping: "co-shipping-form" fields firstname,
lastname, street[0]/street[1], country_id, region_id/region, city, postcode,
telephone. The site cross-validates postcode against the city ("Poštanski broj
i naziv grada se ne podudaraju"), so the control uses the Latin control city.
The KO field ids are random per render - all locators are name-based.

Run:  DISPLAY=:0 .venv/bin/python src/fashionandfriends.py
"""

import pregled
from pregled import (CITY, FIRST_NAME, LAST_NAME, NAME_LATIN,
                     PHONE_INTL, STREET, STREET_LATIN, STREET_NO,
                     UIChangedError, ZIP)


class FashionAndFriends(pregled.ChromeSessionFlow):
    SITE = {"name": "Fashion & Friends", "category": "shopping",
            "url": "fashionandfriends.com"}
    STORE_NAME = "fashionandfriends"
    BASE_URL = "https://www.fashionandfriends.com/rs"

    def login(self, page, run):
        page.goto(f"{self.BASE_URL}/customer/account/login/",
                  wait_until="domcontentloaded")
        page.wait_for_timeout(5000)
        pregled.accept_cookies(page)
        if "/customer/account/login" not in page.url:
            run.notes.append("сесија је већ пријављена")
            return  # already signed in (redirected to the account dashboard)
        acc = pregled.account_for("fashionandfriends.com")
        page.locator("#customer-email:visible").first.click()
        page.locator("#customer-email:visible").first.press_sequentially(
            acc["username"], delay=50)
        page.locator("#pass:visible").first.click()
        page.locator("#pass:visible").first.press_sequentially(
            acc["password"], delay=50)
        page.locator("button:has-text('Prijava'):visible").first.click()
        page.wait_for_timeout(8000)
        body = page.inner_text("body")
        if "Радојица" not in body and "Moj nalog" not in body and \
                "Moj profil" not in body:
            raise UIChangedError("login failed - account dashboard not shown")
        run.notes.append("пријава налогом успешна")

    def ensure_product(self, page):
        page.goto(f"{self.BASE_URL}/checkout/cart/",
                  wait_until="domcontentloaded")
        page.wait_for_timeout(5000)
        pregled.accept_cookies(page)
        # keep the evidence clean: drop leftover items from earlier runs
        empty = page.get_by_text("Isprazni korpu za kupovinu", exact=False)
        if empty.count() and empty.first.is_visible():
            empty.first.click()
            page.wait_for_timeout(4000)
        if "NASTAVITE NA PLAĆANJE" in page.inner_text("body"):
            return
        page.goto(f"{self.BASE_URL}/zene/odeca/majice/",
                  wait_until="domcontentloaded")
        page.wait_for_timeout(5000)
        pregled.accept_cookies(page)
        href = page.evaluate("() => document.querySelector("
                             "'a.product.photo').href")
        page.goto(href, wait_until="domcontentloaded")
        page.wait_for_timeout(5000)
        pregled.accept_cookies(page)
        page.locator(".swatch-option:visible, [option-label]:visible"
                     ).first.click()
        page.wait_for_timeout(1500)
        page.locator("#product-addtocart-button").first.click()
        page.wait_for_timeout(6000)

    def open_shipping_form(self, page):
        page.goto(f"{self.BASE_URL}/checkout/", wait_until="domcontentloaded")
        form = page.locator("form#co-shipping-form")
        page.wait_for_selector("form#co-shipping-form input[name=firstname]"
                               ":visible", timeout=60000)
        page.wait_for_timeout(2000)
        # with a saved address the form collapses - force the editor open
        for _ in range(3):
            if page.locator("input[name=firstname]:visible").count():
                break
            for sel in ("button:has-text('Izmeni'):visible",
                        "a:has-text('Izmeni'):visible",
                        "button:has-text('Dodaj'):visible",
                        "button[aria-label*='Izmeni' i]:visible"):
                btn = page.locator(sel)
                if btn.count():
                    btn.first.click()
                    page.wait_for_timeout(2500)
                    break
            else:
                break
        if not page.locator("input[name=firstname]:visible").count():
            raise UIChangedError("shipping address form did not open")
        return form

    def fill_shipping(self, page, first, last, street, city, city_pick=None):
        values = [("firstname", first), ("lastname", last),
                  ("street[0]", street), ("postcode", ZIP),
                  ("telephone", PHONE_INTL)]
        if page.locator("input[name='street[1]']:visible").count():
            values.insert(3, ("street[1]", STREET_NO))
        for name, value in values:
            f = page.locator(f"input[name='{name}']:visible").first
            f.click()
            f.fill("")
            f.press_sequentially(value, delay=40)
        country = page.locator("select[name=country_id]:visible").first
        for label in ("Srbija", "Serbia", "RS"):
            try:
                country.select_option(label=label)
                break
            except Exception:
                continue
        page.wait_for_timeout(1500)
        region_sel = page.locator("select[name=region_id]:visible")
        if region_sel.count():
            opts = region_sel.first.locator("option").all_inner_texts()
            pick = next((o for o in opts if "Beograd" in o or "grad" in o),
                        None)
            if pick:
                try:
                    region_sel.first.select_option(label=pick.strip())
                except Exception:
                    pass
        region_txt = page.locator("input[name=region]:visible")
        if region_txt.count() and not region_txt.first.input_value():
            region_txt.first.fill("Beograd")
        # City: jQuery UI autocomplete over a fixed Latin municipality list
        # ("Beograd", "Beograd-Novi Beograd", ...). The control picks the
        # list entry matching the persona ZIP (11070 -> Beograd-Novi Beograd);
        # the Cyrillic test just types and lets validation reject it.
        c = page.locator("input[name=city]:visible").first
        c.click()
        c.fill("")
        c.press_sequentially(city, delay=100)
        page.wait_for_timeout(2000)
        item = page.locator(".ui-menu-item-wrapper:visible")
        if item.count():
            target = item.locator(f"text={city_pick}") if city_pick else None
            (target.first if target is not None and target.count()
             else item.first).click()
            page.wait_for_timeout(1200)
        else:
            page.keyboard.press("Escape")
            page.locator("input[name=firstname]:visible").first.click()
            page.wait_for_timeout(1200)
        page.wait_for_timeout(800)

    def next_step(self, page):
        page.locator("button:has-text('Sledeće'):visible").first.click()
        page.wait_for_timeout(6000)

    def run(self, run):
        page = run.page
        page.wait_for_timeout(4000)
        self.login(page, run)
        self.ensure_product(page)
        self.open_shipping_form(page)

        # 1. Latin control (rejection must be Cyrillic-specific). The city
        # validator only accepts names from its Latin city list ("Beograd"
        # passes, "Novi Beograd" does not), so the control uses CITY_LATIN.
        self.fill_shipping(page, *NAME_LATIN.split(" ", 1),
                           STREET_LATIN, "Beograd",
                           city_pick="Beograd-Novi Beograd")
        self.next_step(page)
        if page.locator("input[name=firstname]:visible").count():
            errors = pregled.field_errors(page)
            raise UIChangedError(f"control check failed: Latin data rejected "
                                 f"({errors!r})")
        run.notes.append("контролна провера: латинични подаци прихваћени")

        # 2. Cyrillic test (back on the shipping step with a fresh form).
        self.open_shipping_form(page)
        self.fill_shipping(page, FIRST_NAME, LAST_NAME, STREET, CITY)
        pregled.shot_field(
            run, "cyrillic_name",
            [page.locator("input[name=firstname]:visible").first,
             page.locator("input[name=lastname]:visible").first], True)
        pregled.shot_field(run, "cyrillic_address",
                           page.locator("input[name='street[0]']:visible")
                           .first, True)
        checks_city = pregled.shot_city_country(
            run, page.locator("input[name=city]:visible").first, True)
        city_kept = page.locator("input[name=city]:visible").first \
            .input_value()
        run.notes.append(f"град после куцања: {city_kept!r}")
        self.next_step(page)
        still_form = page.locator("input[name=firstname]:visible").count()
        errors = pregled.field_errors(page)
        run.notes.append("поруке валидације после 'Sledeće': "
                         + (repr(errors) if errors else "(нема)"))
        bad = " | ".join(f"{h} {m}" for h, m in errors).lower()

        def rejected(*keys):
            return bool(still_form) and any(k in bad for k in keys)

        city_rejected = (rejected("grad", "city", "poštansk", "podudaraju",
                                  "obavezno")
                         or city_kept != CITY)
        checks = {
            "name": not rejected("ime", "prezime", "name"),
            "address": not rejected("ulic", "adres", "street"),
            "city name": pregled.combine_verdicts(
                checks_city, not city_rejected),
        }
        if city_rejected and city_kept != CITY:
            run.notes.append(f"сајт је изменио/обрисао град {CITY!r}"
                             + (f" у {city_kept!r}" if city_kept else ""))
        for key, ok in checks.items():
            verdict = ok if isinstance(ok, str) else ("yes" if ok else "no")
            run.notes.append(f"поље '{key}': "
                             + ("прихваћено" if verdict == "yes" else "ОДБИЈЕНО"))
        if not still_form:
            # accepted and advanced to review/payment - go back for the shot
            page.goto(f"{self.BASE_URL}/checkout/#shipping",
                      wait_until="domcontentloaded")
            page.wait_for_timeout(8000)
        run.shot("checkout_ready")
        run.notes.append("заустављено пре плаћања - наруџба НИЈЕ послата")
        return checks


if __name__ == "__main__":
    pregled.main([FashionAndFriends()])
