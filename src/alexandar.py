"""Automation for www.alexandar-cosmetics.com (see pregled.py for the lib).

Guest checkout: product -> "DODAJ U KORPU" -> /korpa -> "Nastavi na plaćanje"
-> "NASTAVITE KAO GOST" -> /checkout address form with Cyrillic test data.
Stops before the payment/order step.

Run:  .venv/bin/python src/alexandar.py
"""

import pregled
from pregled import (ADDRESS, CITY, EMAIL, FIRST_NAME, LAST_NAME,
                      PHONE_LOCAL, UIChangedError, ZIP)


class Alexandar:
    SITE = {"name": "Alexandar Cosmetics", "category": "shopping",
            "url": "alexandar-cosmetics.com"}
    STORE_NAME = "alexandar"
    BASE_URL = "https://www.alexandar-cosmetics.com"

    def open_guest_checkout(self, page):
        page.goto(self.BASE_URL, wait_until="domcontentloaded")
        page.wait_for_timeout(3500)
        pregled.js_click(page, "prihvati|saglasan|slazem|odobri")
        href = page.evaluate("""() => {
          const a = [...document.querySelectorAll('a[href*="/proizvod/"]')]
            .find(a => a.offsetParent && /\\/proizvod\\/[a-z0-9-]+/i.test(a.href));
          return a ? a.href : null;
        }""")
        if not href:
            raise UIChangedError("no product links found on homepage")
        page.goto(href, wait_until="domcontentloaded")
        page.wait_for_timeout(3500)
        if not pregled.js_click(page, "^dodaj u korpu$"):
            raise UIChangedError("'DODAJ U KORPU' button not found")
        page.wait_for_timeout(2500)
        page.goto(f"{self.BASE_URL}/korpa", wait_until="domcontentloaded")
        page.wait_for_timeout(3000)
        if not pregled.js_click(page, "nastavi na plaćanje"):
            raise UIChangedError("'Nastavi na plaćanje' button not found")
        page.wait_for_timeout(2000)
        if not pregled.js_click(page, "nastavite kao gost"):
            raise UIChangedError("'NASTAVITE KAO GOST' option not found")
        try:
            page.wait_for_selector("#name", state="visible", timeout=10000)
        except Exception:
            raise UIChangedError("guest checkout form did not appear")
        page.wait_for_timeout(800)
        return href

    def run(self, run):
        page = run.page
        product_url = self.open_guest_checkout(page)
        run.notes.append(f"коришћен производ: {product_url}")

        fields = [("name", "#name", FIRST_NAME),
                  ("name", "#surname", LAST_NAME),
                  ("address", "#address", ADDRESS),
                  ("city name", "#town", CITY)]
        for _, sel, value in fields:
            loc = page.locator(sel)
            if not loc.count():
                raise UIChangedError(f"checkout field '{sel}' not found")
            loc.fill(value)
            loc.press("Tab")
            page.wait_for_timeout(400)
        for sel, value in [("#postal", ZIP), ("#telRs", PHONE_LOCAL),
                           ("#email", EMAIL)]:
            page.fill(sel, value)
        page.wait_for_timeout(1000)

        run.shot("cyrillic_name", scroll_to=page.locator("#surname"))
        run.shot("cyrillic_address", scroll_to=page.locator("#address"))
        run.shot("cyrillic_city", scroll_to=page.locator("#town"))

        if not pregled.js_click(page, "^nastavi$"):
            raise UIChangedError("'Nastavi' button not found")
        page.wait_for_timeout(5000)
        errors = pregled.field_errors(page)
        run.notes.append("поруке валидације после наставка: "
                         + (repr(errors) if errors else "(нема)"))
        bad = " | ".join(f"{h} {m}" for h, m in errors).lower()
        checks = {
            "name": not any(k in bad for k in ("name", "surname", "ime", "prezime")),
            "address": not any(k in bad for k in ("address", "adres", "ulic")),
            "city name": not any(k in bad for k in ("town", "grad", "postal", "поштанск")),
        }
        for key, ok in checks.items():
            run.notes.append(
                f"поље '{key}': " + ("прихваћено" if ok else "ОДБИЈЕНО"))
        run.shot("checkout_ready")
        run.notes.append("заустављено пре корака плаћања - наруџба НИЈЕ послата")
        return checks


if __name__ == "__main__":
    pregled.main([Alexandar()])
