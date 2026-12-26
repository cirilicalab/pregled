"""Automation for www.kliklak.rs (see pregled.py for the shared library).

Guest checkout: search -> product (SPA card click) -> cart -> address
form with Cyrillic test data, stop before placing the order.

Run:  .venv/bin/python src/kliklak.py
"""

import pregled
from pregled import (ADDRESS, CITY, EMAIL, FIRST_NAME, LAST_NAME, PHONE,
                      UIChangedError, ZIP)


class Kliklak:
    SITE = {"name": "Kliklak", "category": "shopping", "url": "kliklak.rs"}
    STORE_NAME = "kliklak"
    BASE_URL = "https://www.kliklak.rs"
    HEADED = True
    LOCALE = "sr-Latn"

    def find_product_url(self, page):
        page.goto(f"{self.BASE_URL}/catalog/q/mi%C5%A1",
                  wait_until="domcontentloaded")
        page.wait_for_timeout(6000)
        pregled.js_click(page, "prihvati neophodne|prihvati sve")
        page.wait_for_timeout(1000)
        card = page.locator(".product--grid").first
        if not card.count():
            raise UIChangedError("no product card found on search results")
        card.scroll_into_view_if_needed()
        page.wait_for_timeout(600)
        box = card.bounding_box()
        # SPA card - only a real mouse click navigates to the product page
        page.mouse.click(box["x"] + box["width"] / 2,
                         box["y"] + box["height"] / 2 - 60)
        page.wait_for_timeout(4000)
        if "/catalog/q/" in page.url:
            raise UIChangedError(
                "clicking a product card did not open a product page")
        return page.url

    def add_to_cart(self, page, product_url):
        # find_product_url already landed on the product page (SPA route,
        # so a fresh goto may not work)
        if "Kako kupiti" in page.title():
            raise UIChangedError(
                "product page redirected to the help page")
        page.wait_for_timeout(2000)
        btn = page.locator(".product__add-to-cart, "
                           "[class*=add-to-cart]").first
        if btn.count():
            btn.click()
        elif not pregled.js_click(page,
                                   "dodaj u korpu|ubaci u korpu|kupi|poruči"):
            raise UIChangedError("add-to-cart button not found")
        page.wait_for_timeout(3000)

    def open_checkout(self, page):
        page.goto(f"{self.BASE_URL}/cart", wait_until="domcontentloaded")
        page.wait_for_timeout(5000)
        body = page.inner_text("body").lower()
        if "ukupno" not in body and "poruči" not in body:
            raise UIChangedError("cart page shows no items")

    @staticmethod
    def fill_by_label(page, label, value):
        """Fill the input whose label starts with `label` (kliklak checkout
        inputs carry no id/name/placeholder, only labels). Returns the kept
        value or None when the field is missing."""
        return page.evaluate(
            """([label, value]) => {
              const lab = el => {
                if (el.labels && el.labels.length) return el.labels[0];
                let p = el.previousElementSibling;
                while (p && p.tagName !== 'LABEL') p = p.previousElementSibling;
                return p || null;
              };
              for (const inp of document.querySelectorAll(
                  'input, textarea')) {
                if (!inp.offsetParent ||
                    ['hidden','checkbox','radio','search'].includes(inp.type))
                  continue;
                const l = lab(inp);
                const t = ((l && l.innerText) || inp.placeholder ||
                           '').trim().toLowerCase();
                if (t.startsWith(label.toLowerCase())) {
                  const setter = Object.getOwnPropertyDescriptor(
                    window.HTMLInputElement.prototype, 'value').set;
                  setter.call(inp, value);
                  inp.dispatchEvent(new Event('input', {bubbles: true}));
                  inp.dispatchEvent(new Event('change', {bubbles: true}));
                  inp.blur();
                  return inp.value;
                }
              }
              return null;
            }""", [label, value])

    def scroll_to_label(self, page, label):
        page.evaluate(
            """(label) => {
              const lab = el => {
                if (el.labels && el.labels.length) return el.labels[0];
                let p = el.previousElementSibling;
                while (p && p.tagName !== 'LABEL') p = p.previousElementSibling;
                return p || null;
              };
              for (const inp of document.querySelectorAll('input, textarea')) {
                if (!inp.offsetParent) continue;
                const l = lab(inp);
                const t = ((l && l.innerText) || '').trim().toLowerCase();
                if (t.startsWith(label.toLowerCase())) {
                  inp.scrollIntoView({block: 'center'});
                  return;
                }
              }
            }""", label)
        page.wait_for_timeout(500)

    def run(self, run):
        page = run.page
        product_url = self.find_product_url(page)
        run.notes.append(f"коришћен производ: {product_url}")
        self.add_to_cart(page, product_url)
        self.open_checkout(page)

        pregled.js_click(page, "poruči|naruči|naplata|nastavi")
        page.wait_for_timeout(6000)
        run.notes.append(f"ток после 'poruči': {page.url}")

        # guest form (label texts): Email, Ime i prezime (single field),
        # Telefon, Grad - Mesto, Adresa (Ulica i broj), Poštanski broj
        fields = [("email", EMAIL), ("ime i prezime",
                                     f"{FIRST_NAME} {LAST_NAME}"),
                  ("telefon", PHONE), ("grad - mesto", CITY),
                  ("adresa", ADDRESS), ("poštanski broj", ZIP)]
        kept = {}
        for label, value in fields:
            result = self.fill_by_label(page, label, value)
            if result is None:
                raise UIChangedError(
                    f"checkout field with label '{label}' not found")
            kept[label] = result
            page.wait_for_timeout(500)
        changed = {k: v for k, v in kept.items() if v != dict(fields)[k]}
        if changed:
            run.notes.append(f"сајт је изменио унесене вредности: {changed}")
        page.wait_for_timeout(1500)

        # client-side validation shows up without submitting; the final
        # order button is NOT clicked (pouzeće would place the order)
        errors = pregled.field_errors(page)
        run.notes.append("поруке валидације (пре слања): "
                         + (repr(errors) if errors else "(нема)"))
        bad = " | ".join(msg for _, msg in errors).lower()
        checks = {"name": not any(k in bad for k in ("ime", "prezime")),
                  "address": not any(k in bad for k in ("adres", "ulic")),
                  "city name": not any(k in bad for k in ("grad", "mesto"))}
        for key, ok in checks.items():
            run.notes.append(
                f"поље '{key}': " + ("прихваћено" if ok else "ОДБИЈЕНО"))

        pregled.shot_field(run, "cyrillic_name",
                           pregled.by_label(page, "ime i prezime"),
                           checks["name"],
                           problem=None if checks["name"] else
                           pregled.validation_problem("name"))
        pregled.shot_field(run, "cyrillic_address",
                           pregled.by_label(page, "adresa"),
                           checks["address"],
                           problem=None if checks["address"] else
                           pregled.validation_problem("address"))
        checks["city name"] = pregled.shot_city_country(
            run, pregled.by_label(page, "grad - mesto"), checks["city name"],
            city_reason=None if checks["city name"] else "validation")
        run.shot("checkout_ready")
        run.notes.append("заустављено пре дугмета за наруџбу - наруџба НИЈЕ "
                         "послата (плаћање поузећем би је одмах послало)")
        return checks


if __name__ == "__main__":
    pregled.main([Kliklak()])
