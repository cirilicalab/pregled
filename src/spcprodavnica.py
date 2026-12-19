"""Automation for www.spcprodavnica.rs (see pregled.py for the shared library).

Custom PHP guest checkout with a Cyrillic user interface (etikdigital.com).
Product (/proizvod/...) -> "ДОДАЈ У КОРПУ" -> /registracija/1 ("Наставите
куповину са или без регистрације" -> "НАСТАВИТЕ БЕЗ РЕГИСТРАЦИЈЕ") -> step 3
form (Latin control -> Cyrillic test). Advancing from step 3 to step 4
("ПОТВРДА") requires a reCAPTCHA v2 checkbox ("Нисам робот"), which the
automation never solves. Pass --manual on a desktop (DISPLAY=:0) to pause at
the reCAPTCHA so the operator can tick it by hand and verify step 4.

Run:  .venv/bin/python src/spcprodavnica.py
      DISPLAY=:0 .venv/bin/python src/spcprodavnica.py --manual
"""

import sys
import time

import pregled
from pregled import (CITY, CITY_LATIN, EMAIL, FIRST_NAME, FIRST_NAME_LATIN,
                      LAST_NAME, LAST_NAME_LATIN, PHONE_DIGITS, STREET,
                      STREET_LATIN, STREET_NO, ZIP, UIChangedError)

MANUAL = "--manual" in sys.argv


class SpcProdavnica:
    SITE = {"name": "SPC Prodavnica", "category": "shopping",
            "url": "spcprodavnica.rs"}
    STORE_NAME = "spcprodavnica"
    BASE_URL = "https://www.spcprodavnica.rs"
    HEADED = MANUAL
    NEXT_SEL = "button.btn-finish-re:visible, button:has-text('НАСТАВИ КУПОВИНУ'):visible"

    def open_guest_form(self, page):
        page.goto(self.BASE_URL, wait_until="domcontentloaded")
        page.wait_for_timeout(4000)
        pregled.accept_cookies(page)
        href = page.evaluate("""() => {
          const a = Array.from(document.querySelectorAll('a[href*="/proizvod/"]'))
            .find(a => a.offsetParent);
          return a ? a.href : null;
        }""")
        if not href:
            raise UIChangedError("no product links found on SPC homepage")
        page.goto(href, wait_until="domcontentloaded")
        page.wait_for_timeout(4000)
        add = page.locator("button:has-text('ДОДАЈ У КОРПУ'):visible, "
                           "button:has-text('Додај у корпу'):visible").first
        if not add.count():
            raise UIChangedError("'ДОДАЈ У КОРПУ' button not found")
        add.click()
        page.wait_for_timeout(4000)
        self.open_step3(page)
        return href

    def open_step3(self, page):
        page.goto(f"{self.BASE_URL}/registracija/1", wait_until="domcontentloaded")
        page.wait_for_timeout(4000)
        if not page.locator("#name:visible").count():
            page.get_by_text("НАСТАВИТЕ БЕЗ РЕГИСТРАЦИЈЕ", exact=False).first.click()
            page.wait_for_selector("#name:visible", timeout=10000)
        page.wait_for_timeout(1000)

    @staticmethod
    def fill_fields(page, first, last, street, city):
        person = page.locator("#natural_person")
        if person.count() and not person.is_checked():
            page.locator("label[for='natural_person']").first.click()
            page.wait_for_timeout(400)
        for sel, val in [("#name", first), ("#last_name", last),
                         ("#email", EMAIL), ("#phone", PHONE_DIGITS),
                         ("#city", city),
                         ("#address", f"{street} {STREET_NO}"),
                         ("#postal_number", ZIP)]:
            loc = page.locator(sel).first
            if not loc.count():
                raise UIChangedError(f"guest field '{sel}' not found")
            loc.fill(val)
            loc.press("Tab")
            page.wait_for_timeout(300)
        country = page.locator("#country")
        if country.count() and country.input_value() != "193":
            country.select_option(value="193")
            page.wait_for_timeout(400)
        terms = page.locator("#terms-and-conditions")
        if terms.count() and not terms.is_checked():
            page.locator("label[for='terms-and-conditions']").first.click()
            page.wait_for_timeout(300)

    @staticmethod
    def field_errors(page):
        return page.evaluate("""() => {
          const out = [];
          for (const el of document.querySelectorAll(
              'input[aria-invalid="true"], input.error, .error, [class*="error"]')) {
            if (!el.offsetParent) continue;
            const t = (el.innerText || '').trim();
            const id = el.id || el.name || '';
            if (t && t.length < 160) out.push([id, t]);
            else if (el.getAttribute('aria-invalid') === 'true' ||
                     /error/.test(el.className)) out.push([id, 'invalid']);
          }
          return out;
        }""")

    @staticmethod
    def on_confirm_step(page):
        return page.locator("#name:visible").count() == 0 and \
            "ПОТВРДА" in page.inner_text("body").upper()

    @staticmethod
    def captcha_blocked(page):
        return page.locator("iframe[src*='recaptcha']:visible, "
                            ".g-recaptcha:visible").count() > 0

    def submit_step3(self, page):
        btn = page.locator(self.NEXT_SEL).first
        if not btn.count():
            raise UIChangedError("'НАСТАВИ КУПОВИНУ' button not found")
        btn.click()
        page.wait_for_timeout(6000)
        return self.on_confirm_step(page)

    def wait_for_manual(self, page, run, timeout_s=300):
        """Pause so the operator can tick 'Нисам робот' in the visible window."""
        run.shot("manual_challenge")
        print("\n" + "=" * 72, flush=True)
        print("[spcprodavnica] РУЧНА ПОТВРДА ПОТРЕБНА:", flush=True)
        print("[spcprodavnica] У отвореном Chrome прозору чекирајте 'Нисам робот'", flush=True)
        print("[spcprodavnica] (Спам верификација). Аутоматизација наставља сама.", flush=True)
        print(f"[spcprodavnica] Чекам до {timeout_s} секунди...", flush=True)
        print("=" * 72 + "\n", flush=True)
        page.bring_to_front()
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            token = page.evaluate(
                "() => { const t = document.querySelector("
                "'[name=g-recaptcha-response], #g-recaptcha-response');"
                " return t ? t.value : ''; }")
            if token:
                page.wait_for_timeout(1000)
                if self.submit_step3(page):
                    run.notes.append(
                        "оператер је ручно потврдио reCAPTCHA; "
                        "корак 4 'ПОТВРДА' је отворен")
                    return True
            page.wait_for_timeout(2000)
        return False

    def run(self, run):
        page = run.page
        product_url = self.open_guest_form(page)
        run.notes.append(f"коришћен производ: {product_url}")

        # 1. Latin control.
        self.fill_fields(page, FIRST_NAME_LATIN, LAST_NAME_LATIN,
                         STREET_LATIN, CITY_LATIN)
        latin_errors = self.field_errors(page)
        if latin_errors:
            raise UIChangedError(f"control check failed: Latin data rejected "
                                 f"({latin_errors!r})")
        advanced = self.submit_step3(page)
        if not advanced and self.field_errors(page):
            raise UIChangedError(f"control check failed on submit: "
                                 f"{self.field_errors(page)!r}")
        if not advanced and self.captcha_blocked(page) and MANUAL:
            advanced = self.wait_for_manual(page, run)
        if advanced:
            run.notes.append("контролна провера: латинични подаци прихваћени; "
                             "отворен корак 4 'ПОТВРДА'")
        else:
            run.notes.append("контролна провера: латинични подаци прихваћени без "
                             "грешака валидације поља; прелаз на корак 4 'ПОТВРДА' "
                             "захтева reCAPTCHA ('Нисам робот')")
        self.open_step3(page)

        # 2. Cyrillic test.
        self.fill_fields(page, FIRST_NAME, LAST_NAME, STREET, CITY)
        values = {sel: page.locator(sel).input_value()
                  for sel in ("#name", "#last_name", "#address", "#city")}
        errors = self.field_errors(page)
        bad = " | ".join(f"{h} {m}" for h, m in errors).lower()
        run.notes.append("поруке валидације поља: "
                         + (repr(errors) if errors else "(нема)"))

        pregled.shot_field(run, "cyrillic_name",
                           [page.locator("#name"), page.locator("#last_name")], True)
        pregled.shot_field(run, "cyrillic_address",
                           page.locator("#address"), True)
        checks_city = pregled.shot_city_country(
            run, page.locator("#city"), True)

        cyr_advanced = self.submit_step3(page)
        after_errors = self.field_errors(page)
        run.notes.append("стигло до корака 'ПОТВРДА': "
                         + ("да" if cyr_advanced else "не (блокира reCAPTCHA)"))
        if after_errors:
            run.notes.append(f"грешке после слања: {after_errors!r}")
        bad_all = bad + " | " + " | ".join(f"{h} {m}" for h, m in after_errors).lower()

        checks = {
            "name": values["#name"] == FIRST_NAME
                    and values["#last_name"] == LAST_NAME
                    and not any(k in bad_all for k in ("name", "ime", "prezime")),
            "address": values["#address"] == f"{STREET} {STREET_NO}"
                       and not any(k in bad_all for k in ("address", "adres", "ulic")),
            "city name": pregled.combine_verdicts(
                checks_city, values["#city"] == CITY
                and not any(k in bad_all for k in ("city", "grad"))),
        }
        for key, ok in checks.items():
            run.notes.append(
                f"поље '{key}': " + ("прихваћено" if ok else "ОДБИЈЕНО"))
        run.shot("checkout_ready")
        if cyr_advanced:
            run.notes.append("заустављено на кораку 4 'ПОТВРДА' пре финалног слања - "
                             "наруџба НИЈЕ послата")
        else:
            run.notes.append("заустављено на кораку 3 пре reCAPTCHA потврде и слања - "
                             "наруџба НИЈЕ послата")
        return checks


if __name__ == "__main__":
    pregled.main([SpcProdavnica()])
