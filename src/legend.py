"""Automation for www.legend.rs (see pregled.py for the shared library).

Guest checkout: category -> product -> pick size -> "DODAJ U KORPU" ->
/cart/checkout -> "Bez registracije" -> "NASTAVI" -> "Isporuka na adresu" ->
"NASTAVI" -> "3. PODACI O KUPCU" form with Cyrillic test data -> "NASTAVI"
to "4. PLAĆANJE". Stops before payment/order confirmation (step 5).

Run:  .venv/bin/python src/legend.py
"""

import re

import pregled
from pregled import (CITY, EMAIL, FIRST_NAME, LAST_NAME, PHONE_DIGITS, STREET,
                      UIChangedError, ZIP)


class Legend:
    SITE = {"name": "Legend", "category": "shopping", "url": "legend.rs"}
    STORE_NAME = "legend"
    BASE_URL = "https://www.legend.rs"
    LIST_URL = "https://www.legend.rs/zenska-odeca-dzemperi"
    PRODUCT_RE = re.compile(r"legend\.rs/model-[a-z0-9-]+/\d+")

    def open_buyer_form(self, page):
        page.goto(self.LIST_URL, wait_until="domcontentloaded")
        page.wait_for_timeout(4000)
        pregled.js_click(page, "prihvati|saglasan|slazem|odobri")
        href = page.evaluate("""(pat) => {
          const re = new RegExp(pat);
          const a = [...document.querySelectorAll('a[href]')]
            .find(a => a.offsetParent && re.test(a.href));
          return a ? a.href : null;
        }""", self.PRODUCT_RE.pattern)
        if not href:
            raise UIChangedError("no product links found on category page")
        page.goto(href, wait_until="domcontentloaded")
        page.wait_for_timeout(4000)
        page.evaluate("""() => {
          const s = [...document.querySelectorAll('button, a, li, span')]
            .find(e => e.offsetParent &&
                       /^(XS|S|M|L|XL)$/i.test((e.innerText || '').trim()) &&
                       !/disabled|out/i.test(e.className));
          if (s) s.click();
        }""")
        page.wait_for_timeout(1000)
        if not pregled.js_click(page, "dodaj u korpu"):
            raise UIChangedError("'DODAJ U KORPU' button not found")
        page.wait_for_timeout(3000)
        page.goto(f"{self.BASE_URL}/cart/checkout", wait_until="domcontentloaded")
        page.wait_for_timeout(4000)
        # "Bez registracije" (guest) is preselected by default.
        if not page.get_by_text("Bez registracije", exact=False).count():
            raise UIChangedError("guest checkout option not found")
        page.wait_for_timeout(800)
        if not pregled.js_click(page, "^nastavi$"):
            raise UIChangedError("'NASTAVI' on verification step not found")
        page.wait_for_timeout(3500)
        pregled.js_click(page, "isporuka na adresu")
        page.wait_for_timeout(800)
        if not pregled.js_click(page, "^nastavi$"):
            raise UIChangedError("'NASTAVI' on delivery step not found")
        try:
            page.wait_for_selector("#delivery_first_name",
                                   state="visible", timeout=10000)
        except Exception:
            raise UIChangedError("guest buyer form did not appear")
        page.wait_for_timeout(800)
        return href

    def run(self, run):
        page = run.page
        product_url = self.open_buyer_form(page)
        run.notes.append(f"коришћен производ: {product_url}")

        fields = [("name", "#delivery_first_name", FIRST_NAME),
                  ("name", "#delivery_last_name", LAST_NAME),
                  ("address", "#delivery_address", STREET),
                  ("city name", "#delivery_city", CITY)]
        for _, sel, value in fields:
            loc = page.locator(sel)
            if not loc.count():
                raise UIChangedError(f"checkout field '{sel}' not found")
            loc.fill(value)
            loc.press("Tab")
            page.wait_for_timeout(400)
        for sel, value in [("#delivery_municipality", CITY),
                           ("#delivery_pnum", ZIP),
                           ("#delivery_phone", PHONE_DIGITS),
                           ("#delivery_email", EMAIL)]:
            page.fill(sel, value)
        page.wait_for_timeout(1000)

        pregled.shot_field(run, "cyrillic_name",
                           [page.locator("#delivery_first_name"),
                            page.locator("#delivery_last_name")], True)
        pregled.shot_field(run, "cyrillic_address",
                           page.locator("#delivery_address"), True)
        checks_city = pregled.shot_city_country(
            run, [page.locator("#delivery_city"),
                  page.locator("#delivery_municipality")], True)

        if not pregled.js_click(page, "^nastavi$"):
            raise UIChangedError("'NASTAVI' on buyer step not found")
        page.wait_for_timeout(5000)
        errors = pregled.field_errors(page)
        run.notes.append("поруке валидације после наставка: "
                         + (repr(errors) if errors else "(нема)"))
        bad = " | ".join(f"{h} {m}" for h, m in errors).lower()
        checks = {
            "name": not any(k in bad for k in ("first_name", "last_name", "ime", "prezime")),
            "address": not any(k in bad for k in ("address", "adres", "ulic")),
            "city name": pregled.combine_verdicts(
                checks_city,
                not any(k in bad for k in ("city", "municipality", "pnum", "grad", "поштанск"))),
        }
        if not page.locator("#delivery_first_name:visible").count():
            run.notes.append("подаци прихваћени; отворен корак '4. PLAĆANJE'")
        for key, ok in checks.items():
            run.notes.append(
                f"поље '{key}': " + ("прихваћено" if ok else "ОДБИЈЕНО"))
        run.shot("checkout_ready")
        run.notes.append("заустављено на кораку плаћања - наруџба НИЈЕ послата")
        return checks


if __name__ == "__main__":
    pregled.main([Legend()])
