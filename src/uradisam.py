"""Automation for uradi-sam.rs (nopCommerce, see pregled.py for the library).

Guest checkout: product -> "Kupi" -> /cart -> "Isporuka na adresu" ->
"Potvrdi kupovinu" -> /checkout/billingaddress guest form with Cyrillic test
data. Stops before the payment/order confirmation step.

Run:  .venv/bin/python src/uradisam.py
"""

import pregled
from pregled import (CITY, EMAIL, FIRST_NAME, LAST_NAME, PHONE_DIGITS, STREET,
                      STREET_NO, UIChangedError)


class Uradisam:
    SITE = {"name": "Uradi Sam", "category": "shopping", "url": "uradi-sam.rs"}
    STORE_NAME = "uradisam"
    BASE_URL = "https://uradi-sam.rs"

    def open_billing_form(self, page):
        page.goto(f"{self.BASE_URL}/search?q=girlanda", wait_until="domcontentloaded")
        page.wait_for_timeout(3500)
        if page.locator("#eu-cookie-ok").count():
            page.locator("#eu-cookie-ok").first.evaluate("e => e.click()")
        else:
            pregled.js_click(page, "prihvati|saglasan|slazem|odobri")
        href = page.evaluate("""() => {
          const a = [...document.querySelectorAll('a[href]')]
            .find(a => a.offsetParent &&
                       /uradi-sam\\.rs\\/[a-z0-9-]+-[a-z0-9-]+/i.test(a.href) &&
                       !/search|cart|login|register|kategorije|katalozi|kontakt|novo-u-ponudi/i.test(a.href));
          return a ? a.href : null;
        }""")
        if not href:
            raise UIChangedError("no product links found on search page")
        page.goto(href, wait_until="domcontentloaded")
        page.wait_for_timeout(3500)
        add_btn = page.locator("button[id^='add-to-cart-button-']:visible").first
        if not add_btn.count():
            raise UIChangedError("not a product page (no add-to-cart button): "
                                 + page.url)
        add_btn.evaluate("e => e.click()")
        page.wait_for_timeout(2500)
        page.wait_for_timeout(2500)
        page.goto(f"{self.BASE_URL}/cart", wait_until="domcontentloaded")
        page.wait_for_timeout(3000)
        pregled.js_click(page, "isporuka na adresu")
        page.wait_for_timeout(800)
        if not pregled.js_click(page, "potvrdi kupovinu"):
            raise UIChangedError("'Potvrdi kupovinu' button not found")
        try:
            page.wait_for_selector("#BillingNewAddress_FirstName",
                                   state="visible", timeout=10000)
        except Exception:
            raise UIChangedError("guest billing address form did not appear")
        page.wait_for_timeout(800)
        return href

    def run(self, run):
        page = run.page
        product_url = self.open_billing_form(page)
        run.notes.append(f"коришћен производ: {product_url}")

        fields = [("name", "#BillingNewAddress_FirstName", FIRST_NAME),
                  ("name", "#BillingNewAddress_LastName", LAST_NAME),
                  ("address", "#address1-base", STREET),
                  ("address", "#street-number", STREET_NO),
                  ("city name", "#BillingNewAddress_City", CITY)]
        for _, sel, value in fields:
            loc = page.locator(sel)
            if not loc.count():
                raise UIChangedError(f"checkout field '{sel}' not found")
            loc.fill(value)
            loc.press("Tab")
            page.wait_for_timeout(400)
        # ZipPostalCode is readonly and auto-filled from the city autocomplete.
        page.wait_for_timeout(1800)
        sug = page.locator("[role=option]:visible, .ui-autocomplete li:visible, [class*=autocomplete] li:visible").first
        if sug.count():
            run.notes.append(f"предлог за град: {sug.inner_text().strip()!r}")
            sug.click()
            page.wait_for_timeout(800)
        page.fill("#BillingNewAddress_Email", EMAIL)
        page.fill("#BillingNewAddress_PhoneNumber", PHONE_DIGITS)
        page.wait_for_timeout(1000)

        def shoot(checks):
            checks = {k: pregled.as_verdict(v) for k, v in checks.items()}
            errs = " | ".join(f"{h} {m}" for h, m in pregled.field_errors(page)).lower()
            def prob(key):
                if checks[key] == "yes":
                    return None
                if "izaberite" in errs or "liste" in errs:
                    return pregled.list_problem(key)
                return pregled.validation_problem(key)
            pregled.shot_field(
                run, "cyrillic_name",
                [page.locator("#BillingNewAddress_FirstName"),
                 page.locator("#BillingNewAddress_LastName")],
                checks["name"], problem=prob("name"))
            pregled.shot_field(
                run, "cyrillic_address",
                [page.locator("#address1-base"), page.locator("#street-number")],
                checks["address"], problem=prob("address"))
            return pregled.shot_city_country(
                run, page.locator("#BillingNewAddress_City"), checks["city name"],
                city_reason=None if checks["city name"] == "yes" else "auto")

        kept_checks = {key: True for key in ("name", "address", "city name")}
        for key, sel, value in fields:
            kept_checks[key] = kept_checks[key] and \
                page.locator(sel).input_value() == value
        pre = {k: pregled.as_verdict(v) for k, v in kept_checks.items()}
        pre["city name"] = shoot(pre)

        # Confirm the address step to advance to delivery/payment (not order).
        if not page.locator("#billingaddress-next-button").count():
            raise UIChangedError("advance button on billing step not found")
        page.locator("#billingaddress-next-button").evaluate("e => e.click()")
        page.wait_for_timeout(5000)
        errors = pregled.field_errors(page)
        run.notes.append("поруке валидације после наставка: "
                         + (repr(errors) if errors else "(нема)"))
        bad = " | ".join(f"{h} {m}" for h, m in errors).lower()
        checks = {
            "name": kept_checks["name"] and not any(k in bad for k in ("firstname", "lastname", "ime", "prezime")),
            "address": kept_checks["address"] and not any(k in bad for k in ("address1", "streetnumber", "adres", "ulic")),
            "city name": pregled.combine_verdicts(
                pre["city name"],
                kept_checks["city name"] and not any(k in bad for k in ("city", "zip", "grad", "поштанск"))),
        }
        checks = {k: pregled.as_verdict(v) for k, v in checks.items()}
        if checks != pre:
            shoot(checks)
        for key, verdict in checks.items():
            run.notes.append(
                f"поље '{key}': " + pregled.VERDICT_NAMES[verdict])
        run.shot("checkout_ready")
        run.notes.append("заустављено пре слања наруџбе - наруџба НИЈЕ послата")
        return checks


if __name__ == "__main__":
    pregled.main([Uradisam()])
