"""Automation for www.spcprodavnica.rs (see pregled.py for the shared library).

Custom PHP guest checkout with a Cyrillic user interface (etikdigital.com).
Product (/proizvod/...) -> "ДОДАЈ У КОРПУ" -> /registracija/1 ("Наставите
куповину са или без регистрације" -> "НАСТАВИТЕ БЕЗ РЕГИСТРАЦИЈЕ") -> step 3
form (Latin control -> Cyrillic test). Advancing from step 3 to step 4
("ПОТВРДА") requires a reCAPTCHA v2 checkbox ("Нисам робот"), which the
automation never solves. Pass --manual on a desktop (DISPLAY=:0) to pause at
the reCAPTCHA so the operator can tick it by hand and verify step 4.

The checkout form was reworked: the free-text "#city" input is gone (hidden
and disabled) and the city is picked from the "#city_id" settlement select
(PostExpress-style list, several thousand entries, exclusively Cyrillic
labels like "Београд (11000)"). The country select is Cyrillic too ("Србија").
Picking a settlement auto-fills "#postal_number" and enables "#address";
"input[name='street_number']" is a separate house-number field.

Run:  .venv/bin/python src/spcprodavnica.py
      DISPLAY=:0 .venv/bin/python src/spcprodavnica.py --manual
"""

import sys
import time

import pregled
from pregled import (CITY, EMAIL, FIRST_NAME, FIRST_NAME_LATIN, LAST_NAME,
                      LAST_NAME_LATIN, PHONE_DIGITS, STREET, STREET_LATIN,
                      STREET_NO, UIChangedError, ZIP)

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
    def fill_personal(page, first, last):
        for sel, val in [("#name", first), ("#last_name", last),
                         ("#email", EMAIL), ("#phone", PHONE_DIGITS)]:
            loc = page.locator(sel).first
            if not loc.count():
                raise UIChangedError(f"guest field '{sel}' not found")
            loc.fill(val)
            loc.press("Tab")
            page.wait_for_timeout(300)

    @staticmethod
    def pick_country_city(page, city_label):
        """Pick Србија and a settlement from the '#city_id' select.

        Returns (city locator, picked option label or None). The settlement
        list is exclusively Cyrillic, so 'city_label' must be Cyrillic.
        """
        country = page.locator("#country")
        if country.count() and country.input_value() != "193":
            country.select_option(value="193")
            page.wait_for_timeout(800)
        city_sel = page.locator("#city_id").first
        if not city_sel.count():
            raise UIChangedError("city select '#city_id' not found")
        opts = city_sel.evaluate(
            "e => Array.from(e.options).map(o => o.textContent.trim())")
        match = next((t for t in opts if t.startswith(city_label + " (")), None)
        if match:
            city_sel.select_option(label=match)
            page.wait_for_timeout(800)
        return city_sel, match

    @staticmethod
    def fill_address(page, street):
        addr = page.locator("#address").first
        if not addr.count():
            raise UIChangedError("guest field '#address' not found")
        if not addr.is_enabled():
            raise UIChangedError("'#address' still disabled after city pick")
        addr.fill(street)
        addr.press("Tab")
        page.wait_for_timeout(300)
        num = page.locator("input[name='street_number']").first
        if num.count() and num.is_enabled():
            num.fill(STREET_NO)
            num.press("Tab")
            page.wait_for_timeout(300)
        postal = page.locator("#postal_number").first
        if postal.count():
            value = postal.input_value().strip()
            if not value:
                postal.fill(ZIP)
                postal.press("Tab")
                page.wait_for_timeout(300)
            return value
        return ""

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
        n_settlements = page.locator("#city_id option").count()
        run.notes.append(f"листа насеља (#city_id): {n_settlements} ставки, "
                          "искључиво ћирилични називи (нпр. 'Београд (11000)'); "
                          "латинично име града у листи не постоји")

        # Country check up front: check_country() itself selects the Cyrillic
        # option, which fires the site's dependent-dropdown JS and resets the
        # city/address fields - so it must run BEFORE any filling, and the
        # result is passed to shot_city_country() to keep it from re-selecting.
        country = pregled.check_country(page)

        # 1. Latin control (the settlement list has no Latin labels, so the
        #    control city is the same Cyrillic option in both runs).
        self.fill_personal(page, FIRST_NAME_LATIN, LAST_NAME_LATIN)
        city_loc, latin_city = self.pick_country_city(page, CITY)
        if not latin_city:
            raise UIChangedError("control city not found in the settlement list")
        postal_value = self.fill_address(page, STREET_LATIN)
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
        self.fill_personal(page, FIRST_NAME, LAST_NAME)
        city_loc, cyr_city = self.pick_country_city(page, CITY)
        if not cyr_city:
            raise UIChangedError("Cyrillic city not found in the settlement list")
        postal_value = self.fill_address(page, STREET)
        if postal_value:
            run.notes.append(f"поштански број се попуњава аутоматски после "
                            f"избора насеља: {postal_value!r}")
        values = {sel: page.locator(sel).input_value()
                  for sel in ("#name", "#last_name", "#address")}
        errors = self.field_errors(page)
        bad = " | ".join(f"{h} {m}" for h, m in errors).lower()
        run.notes.append("поруке валидације поља: "
                         + (repr(errors) if errors else "(нема)"))

        # open_step3() reloaded the page, which wiped the data-pregled-country
        # marker that check_country() had set - re-locate the control for the
        # highlight box without re-selecting (re-selecting would reset the
        # dependent city/address fields).
        country = (country[0], pregled.find_country_field(page), country[2])

        pregled.shot_field(run, "cyrillic_name",
                           [page.locator("#name"), page.locator("#last_name")], True)
        pregled.shot_field(run, "cyrillic_address",
                           page.locator("#address"), True)
        checks_city = pregled.shot_city_country(
            run, city_loc, True, city_reason=None, country=country)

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
            "address": values["#address"] == STREET
                       and not any(k in bad_all for k in ("address", "adres", "ulic")),
            "city name": pregled.combine_verdicts(
                checks_city, cyr_city.startswith(CITY)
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
