"""Automation for www.malasrpskaprodavnica.com (see pregled.py for the shared library).

JSP guest checkout (ESIR). Note: the TLS certificate covers only the 'www'
host, so BASE_URL uses https://www.malasrpskaprodavnica.com. Product
(item.jsp) -> "Dodaj u korpu" -> /shoppingCart -> "Idem na kasu" ->
/checkout?shopId=4. Country must be set before the city: #zipcode is readonly
and only a #cityDropdown pick fills it. The city keyup handler searches both
Latin 'name' and Cyrillic 'name2', but renders Latin labels and isValidCity()
on blur accepts only Latin 'name' (wiping unselected Cyrillic input). Playwright's
press_sequentially() inserts Cyrillic via IME 'input' without 'keyup', so we
dispatch 'keyup' explicitly to exercise the site's physical-keyboard handler.
Stops before "Naručujem" (reCAPTCHA v3 + order submit).

Run:  .venv/bin/python src/malasrpskaprodavnica.py
"""

import pregled
from pregled import (CITY, CITY_CONTROL, CITY_LATIN, EMAIL, FIRST_NAME,
                      FIRST_NAME_LATIN, LAST_NAME, LAST_NAME_LATIN,
                      PHONE_DIGITS, STREET, STREET_LATIN, STREET_NO, ZIP,
                      UIChangedError)


class MalaSrpskaProdavnica:
    SITE = {"name": "Mala Srpska Prodavnica", "category": "shopping",
            "url": "malasrpskaprodavnica.com"}
    STORE_NAME = "malasrpskaprodavnica"
    BASE_URL = "https://www.malasrpskaprodavnica.com"

    def open_checkout(self, page, run):
        pregled.accept_cookies(page)
        langs = page.locator(".languages li.language-li")
        if langs.count():
            options = [langs.nth(i).inner_text().strip()
                       for i in range(langs.count())]
            run.notes.append(
                "избор језика у заглављу: " + ", ".join(options)
                + " (подразумевано 'Srb' = sr-Latn; 'Срп' = ?lang=sr)")
        href = page.evaluate(r"""() => {
          const links = Array.from(document.querySelectorAll(
            'a[href*="item.jsp"], a[href*="/item"]'));
          const a = links.find(a => a.offsetParent && /item(\.jsp)?(\?.*)?$/.test(a.href));
          return a ? a.href : null;
        }""")
        if not href:
            raise UIChangedError("no item product links found")
        page.goto(href, wait_until="domcontentloaded")
        page.wait_for_timeout(4000)
        add = page.locator("button.btn-buy:visible").first
        if not add.count():
            raise UIChangedError("add-to-cart button not found")
        add.click()
        page.wait_for_timeout(4000)
        page.goto(f"{self.BASE_URL}/shoppingCart", wait_until="domcontentloaded")
        page.wait_for_timeout(4000)
        kasa = page.locator("button.btn-buy:visible").first
        if not kasa.count():
            raise UIChangedError("cart is empty or checkout button not found")
        kasa.click()
        page.wait_for_selector("#name:visible", timeout=15000)
        page.wait_for_function(
            "() => typeof allCities !== 'undefined' && allCities.length > 0",
            timeout=15000)
        return href

    @staticmethod
    def select_city(page, query, prefer=None):
        """Type a city query into #city and fire keyup (Cyrillic IME input
        does not emit keyup). With `prefer`, click that exact dropdown label."""
        loc = page.locator("#city")
        loc.click()
        loc.fill(query)
        loc.dispatch_event("keyup")
        page.wait_for_timeout(1000)
        items = page.locator("#cityDropdown li.city-item:visible")
        if not items.count():
            loc.press("Tab")
            page.wait_for_timeout(500)
            return False
        if prefer is None:
            return True
        pick = items.filter(has_text=prefer)
        exact = [i for i in range(pick.count())
                 if pick.nth(i).inner_text().strip() == prefer]
        if not exact:
            loc.press("Tab")
            page.wait_for_timeout(500)
            return False
        pick.nth(exact[0]).click()
        page.wait_for_timeout(600)
        return True

    @staticmethod
    def fill_fields(page, first, last, street):
        country = page.locator("#countryId")
        if country.count() and country.input_value() != "406":
            country.select_option(value="406")
            country.dispatch_event("change")
            page.wait_for_function(
                "() => typeof allCities !== 'undefined' && allCities.length > 0",
                timeout=15000)
        person = page.locator("#company_1")
        if person.count() and not person.is_checked():
            person.check()
            page.wait_for_timeout(400)
        ship = page.locator(
            "input[name='shipmentId'][data-delivery-type='HOME']:not([disabled]):visible"
        ).first
        if not ship.count():
            ship = page.locator(
                "input[name='shipmentId']:not([disabled]):visible").first
        if ship.count() and not ship.is_checked():
            ship.check()
            page.wait_for_timeout(400)
        for sel, val in [("#email", EMAIL), ("#name", first),
                         ("#surname", last),
                         ("#address", f"{street} {STREET_NO}"),
                         ("#mobile", PHONE_DIGITS), ("#phone", PHONE_DIGITS)]:
            loc = page.locator(sel).first
            if not loc.count():
                raise UIChangedError(f"checkout field '{sel}' not found")
            loc.fill(val)
            loc.press("Tab")
            page.wait_for_timeout(300)
        terms = page.locator("input[type='checkbox']:visible:not(#newsletter)").first
        if terms.count() and not terms.is_checked():
            terms.check()
            page.wait_for_timeout(300)

    @staticmethod
    def field_errors(page):
        return page.evaluate("""() => {
          const out = [];
          for (const el of document.querySelectorAll(
              '.has-error .help-block, .has-error span, span.has-error, ' +
              '[role="alert"], #captchaError')) {
            if (!el.offsetParent) continue;
            const t = (el.innerText || '').trim();
            if (t && t.length < 160) out.push([el.id || '', t]);
          }
          return out;
        }""")

    def run(self, run):
        page = run.page
        product_url = self.open_checkout(page, run)
        run.notes.append(f"коришћен производ: {product_url}")

        # 1. Latin control (CITY_CONTROL matches ZIP in the dropdown).
        self.fill_fields(page, FIRST_NAME_LATIN, LAST_NAME_LATIN, STREET_LATIN)
        if not self.select_city(page, CITY_CONTROL, prefer=CITY_CONTROL):
            raise UIChangedError("control check failed: Latin city not found")
        if page.input_value("#zipcode") != ZIP:
            raise UIChangedError("control check failed: postal code not filled")
        latin_errors = self.field_errors(page)
        if latin_errors:
            raise UIChangedError(f"control check failed: Latin data rejected "
                                 f"({latin_errors!r})")
        run.notes.append("контролна провера: латинични подаци прихваћени "
                         f"(град '{CITY_CONTROL}' из падајуће листе, "
                         f"поштански број {ZIP} попуњен)")

        # 2. Cyrillic test (never click 'Naručujem').
        self.fill_fields(page, FIRST_NAME, LAST_NAME, STREET)
        country = pregled.check_country(page)
        prefer = f"{CITY_LATIN} - {CITY_CONTROL}"
        cyr_listed = self.select_city(page, CITY)
        if not cyr_listed:
            raise UIChangedError("UI changed: Cyrillic city query returned no "
                                 "suggestions while Latin control passed")
        city_field = page.locator("#city")
        page.evaluate("() => { const d = document.querySelector('#cityDropdown');"
                      " if (d) d.style.display = 'none'; }")
        page.wait_for_timeout(300)
        checks_city = pregled.shot_city_country(
            run, city_field, cyr_listed,
            city_reason=None if cyr_listed else "list", country=country)

        # Selecting a suggestion writes the Latin label into #city.
        picked = self.select_city(page, CITY, prefer=prefer)
        city_kept = page.input_value("#city")
        city_id = page.input_value("#cityId")
        zip_kept = page.input_value("#zipcode")
        run.notes.append(
            f"претрага града {CITY!r} проналази латинични предлог '{city_kept}' "
            f"(подударање по ћириличном 'name2' у /cities); "
            f"избор попуњава cityId={city_id!r} и поштански број {zip_kept!r}")

        # Blurring with unselected Cyrillic text wipes the field.
        page.locator("#city").fill(CITY)
        page.locator("#city").press("Tab")
        page.wait_for_timeout(600)
        wiped = page.input_value("#city") == ""
        if wiped:
            run.notes.append(
                "напомена: ако се ћирилични назив града само укуца и поље "
                "напусти (Tab) без клика на предлог, isValidCity() брише унос "
                "јер проверава само латинично 'name'")
            self.select_city(page, CITY, prefer=prefer)

        values = {sel: page.locator(sel).input_value()
                  for sel in ("#name", "#surname", "#address")}
        errors = self.field_errors(page)
        bad = " | ".join(f"{h} {m}" for h, m in errors).lower()
        run.notes.append("поруке валидације поља: "
                         + (repr(errors) if errors else "(нема)"))

        checks = {
            "name": values["#name"] == FIRST_NAME
                    and values["#surname"] == LAST_NAME
                    and not any(k in bad for k in ("name", "surname", "ime",
                                                   "prezime", "име", "презиме")),
            "address": values["#address"] == f"{STREET} {STREET_NO}"
                       and not any(k in bad for k in ("address", "adres", "ulic",
                                                      "адрес", "улиц")),
            "city name": pregled.combine_verdicts(
                checks_city, bool(picked and city_id) and zip_kept == ZIP
                and not any(k in bad for k in ("city", "grad", "град"))),
        }
        pregled.shot_field(
            run, "cyrillic_name",
            [page.locator("#name"), page.locator("#surname")], checks["name"],
            problem=None if checks["name"] else
            pregled.validation_problem("name"))
        pregled.shot_field(
            run, "cyrillic_address", page.locator("#address"), checks["address"],
            problem=None if checks["address"] else
            pregled.validation_problem("address"))
        for key, ok in checks.items():
            run.notes.append(
                f"поље '{key}': " + ("прихваћено" if ok else "ОДБИЈЕНО"))
        run.shot("checkout_ready",
                 scroll_to=page.locator("button.g-recaptcha:visible").first)
        run.notes.append("дугме 'Naručujem' штити reCAPTCHA v3; заустављено пре "
                         "слања - наруџба НИЈЕ послата")
        return checks


if __name__ == "__main__":
    pregled.main([MalaSrpskaProdavnica()])
