"""Automation for benu.rs (see pregled.py for the shared library).

Guest checkout behind Cloudflare (persistent real-Chrome profile +
user/import/ session). Category (/vitamini) -> product (a.product-box__link)
-> "Kupi" -> "Nastavite" (/korpa) -> "City Express" (#delivery-option-2) +
"Plaćanje pouzećem" (#payment-option-1) -> "Nastavite" -> close upsell modal
-> step 2 "Lični podaci". Runs a Latin control (city picked from the
Headless UI #billingCity combobox) and Cyrillic test with inline blur
validation, stopping BEFORE "Završite rezervaciju/porudžbinu" so no order
is ever placed.

Run:  DISPLAY=:0 .venv/bin/python src/benu.py
"""

import pregled
from pregled import (ADDRESS, ADDRESS_LATIN, CITY, EMAIL, FIRST_NAME,
                      FIRST_NAME_LATIN, LAST_NAME, LAST_NAME_LATIN,
                      PHONE_LOCAL, ZIP, UIChangedError)


class Benu(pregled.ChromeSessionFlow):
    SITE = {"name": "BENU", "category": "shopping", "url": "benu.rs"}
    STORE_NAME = "benu"
    BASE_URL = "https://benu.rs"
    CATEGORIES = ["/vitamini", "/dermokozmetika", "/zdravlje"]

    def open_personal_data(self, page):
        for path in self.CATEGORIES:
            page.goto(self.BASE_URL + path, wait_until="domcontentloaded")
            page.wait_for_timeout(4000)
            pregled.accept_cookies(page)
            href = page.evaluate("""() => {
              const a = document.querySelector('a.product-box__link[href]');
              return a ? a.href : null;
            }""")
            if not href:
                continue
            page.goto(href, wait_until="domcontentloaded")
            page.wait_for_timeout(4000)
            pregled.accept_cookies(page)
            buy = page.locator("button:has-text('Kupi'):visible").first
            if not buy.count():
                continue
            buy.click()
            page.wait_for_selector("[data-test-id='to-order-button']:visible",
                                   timeout=10000)
            page.locator("[data-test-id='to-order-button']").first.click()
            page.wait_for_selector("#delivery-option-2", timeout=10000)
            page.wait_for_timeout(1500)
            page.locator("#delivery-option-2").check()
            page.wait_for_timeout(1500)
            bag = page.get_by_text("Ne, hvala.", exact=True).first
            if bag.count() and bag.is_visible():
                bag.click()
                page.wait_for_timeout(1000)
            page.locator("#payment-option-1").check()
            page.wait_for_timeout(800)
            page.locator("button:has-text('Nastavite'):visible").last.click()
            page.wait_for_selector("#firstName:visible", timeout=10000)
            page.wait_for_timeout(2000)
            dismiss = page.get_by_text(
                "Nisam zainteresovan ni za jedan od ovih proizvoda",
                exact=False).first
            if dismiss.count() and dismiss.is_visible():
                dismiss.click()
                page.wait_for_timeout(1500)
            return href
        raise UIChangedError("could not reach BENU personal data step")

    @staticmethod
    def pick_city(page, query, prefer=None):
        btn = page.locator("button#billingCity:visible")
        if btn.count():
            btn.click()
            page.wait_for_timeout(1200)
        srch = page.locator("input#billingCity:visible, "
                            "[role='listbox']:visible input").first
        if not srch.count():
            page.keyboard.press("Escape")
            return []
        srch.click()
        srch.fill("")
        srch.press_sequentially(query, delay=60)
        page.wait_for_timeout(2000)
        opts = page.locator("[role='option']:visible")
        labels = [opts.nth(i).inner_text().strip()
                  for i in range(opts.count())]
        if prefer:
            match = page.locator("[role='option']:visible", has_text=prefer).first
            if not match.count():
                page.keyboard.press("Escape")
                return labels
            match.click()
            page.wait_for_timeout(800)
            return labels
        page.keyboard.press("Escape")
        return labels

    @staticmethod
    def fill_fields(page, first, last, street):
        for sel, val in [("#firstName", first), ("#lastName", last),
                         ("#email", EMAIL), ("#phone", PHONE_LOCAL),
                         ("#billingStreet", street), ("#billingZip", ZIP)]:
            loc = page.locator(sel)
            if not loc.count():
                raise UIChangedError(f"checkout field '{sel}' not found")
            loc.fill(val)
            loc.press("Tab")
            page.wait_for_timeout(400)
        terms = page.locator("#consent-orderTerms")
        if not terms.is_checked():
            terms.check()
            page.wait_for_timeout(300)

    @staticmethod
    def field_errors(page):
        return page.evaluate("""() => {
          const out = [];
          for (const el of document.querySelectorAll(
              'input[aria-invalid="true"], [data-cy="personal-data"] [class*="text-red"], ' +
              '[data-cy="personal-data"] [class*="error"]')) {
            if (!el.offsetParent) continue;
            const t = (el.innerText || '').trim();
            const id = el.id || el.getAttribute('name') || '';
            if (t && t.length < 160) out.push([id, t]);
            else if (el.getAttribute('aria-invalid') === 'true')
              out.push([id, 'aria-invalid']);
          }
          return out;
        }""")

    def run(self, run):
        page = run.page
        product_url = self.open_personal_data(page)
        run.notes.append(f"коришћен производ: {product_url}")

        # 1. Latin control.
        self.fill_fields(page, FIRST_NAME_LATIN, LAST_NAME_LATIN, ADDRESS_LATIN)
        latin_city = self.pick_city(page, "NOVI BEOGRAD", prefer="NOVI BEOGRAD")
        if not latin_city or page.locator("#billingZip").input_value() != ZIP:
            raise UIChangedError("control check failed: Latin city selection")
        latin_errors = self.field_errors(page)
        if latin_errors:
            raise UIChangedError(f"control check failed: Latin data rejected "
                                 f"({latin_errors!r})")
        run.notes.append("контролна провера: латинични подаци прихваћени "
                         "(град изабран из Headless UI листе)")

        # 2. Cyrillic test (never click 'Završite rezervaciju/porudžbinu').
        self.fill_fields(page, FIRST_NAME, LAST_NAME, ADDRESS)
        cyr_city = self.pick_city(page, CITY)
        run.notes.append(f"препознавање града {CITY!r}: "
                         + (f"{cyr_city!r}" if cyr_city else
                            "нема предлога (листа градова је на латиници)"))
        self.pick_city(page, "NOVI BEOGRAD", prefer="NOVI BEOGRAD")
        values = {sel: page.locator(sel).input_value()
                  for sel in ("#firstName", "#lastName", "#billingStreet")}
        errors = self.field_errors(page)
        bad = " | ".join(f"{h} {m}" for h, m in errors).lower()
        run.notes.append("поруке валидације поља: "
                         + (repr(errors) if errors else "(нема)"))

        checks = {
            "name": values["#firstName"] == FIRST_NAME
                    and values["#lastName"] == LAST_NAME
                    and not any(k in bad for k in ("firstname", "lastname", "ime")),
            "address": values["#billingStreet"] == ADDRESS
                       and not any(k in bad for k in ("street", "adres", "ulic")),
            "city name": bool(cyr_city) and not any(k in bad for k in ("city", "grad")),
        }
        pregled.shot_field(run, "cyrillic_name",
                           [page.locator("#firstName"), page.locator("#lastName")],
                           checks["name"],
                           problem=None if checks["name"] else
                           pregled.validation_problem("name"))
        pregled.shot_field(run, "cyrillic_address",
                           page.locator("#billingStreet"), checks["address"],
                           problem=None if checks["address"] else
                           pregled.validation_problem("address"))
        checks["city name"] = pregled.shot_city_country(
            run, page.locator("#billingCity"), checks["city name"],
            city_reason=None if checks["city name"] else "list")
        for key, ok in checks.items():
            run.notes.append(
                f"поље '{key}': " + ("прихваћено" if ok else "ОДБИЈЕНО"))
        run.shot("checkout_ready",
                 scroll_to=page.get_by_text("Završite rezervaciju/porudžbinu",
                                            exact=False).last)
        run.notes.append("заустављено пре 'Završite rezervaciju/porudžbinu' - "
                         "наруџба НИЈЕ послата")
        return checks


if __name__ == "__main__":
    pregled.main([Benu()])
