"""Automation for laguna.rs (see pregled.py for the shared library).

Guest checkout: book page -> "Dodaj u korpu" -> /korpa/ -> /checkout/ ->
"Lični podaci i adresa" form with Cyrillic test data -> "DODAJ I NASTAVI"
(adds the address and unlocks delivery options, not the order). The final
"PORUČI" button is never clicked.

Run:  .venv/bin/python src/laguna.py
"""

import pregled
from pregled import (ADDRESS, CITY, EMAIL, FIRST_NAME, LAST_NAME,
                      PHONE_LOCAL, UIChangedError, ZIP)


class Laguna:
    SITE = {"name": "Laguna", "category": "shopping", "url": "laguna.rs"}
    STORE_NAME = "laguna"
    BASE_URL = "https://laguna.rs"
    PRODUCT_URL = ("https://laguna.rs/proizvodi/knjige/"
                   "covek-koji-je-hodao-dnom-mora/")

    @staticmethod
    def fill_by_label(page, label, value):
        return page.evaluate(
            """([label, value]) => {
              const clean = s => (s || '').replace(/\\*$/, '').trim().toLowerCase();
              for (const inp of document.querySelectorAll('input, textarea')) {
                if (!inp.offsetParent ||
                    ['hidden','checkbox','radio','submit','button'].includes(inp.type))
                  continue;
                const l = inp.labels && inp.labels[0] ? clean(inp.labels[0].innerText)
                          : clean(inp.placeholder);
                if (l === clean(label)) {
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

    def open_checkout(self, page):
        page.goto(self.BASE_URL, wait_until="domcontentloaded")
        page.wait_for_timeout(3500)
        pregled.js_click(page, "prihvati|saglasan|slazem")
        href = page.evaluate("""() => {
          const a = [...document.querySelectorAll('main a[href*="/proizvodi/knjige/"]')]
            .find(a => a.offsetParent && a.innerText.trim().length > 3);
          return a ? a.href : null;
        }""")
        if not href:
            href = self.PRODUCT_URL
        page.goto(href, wait_until="domcontentloaded")
        page.wait_for_timeout(3000)
        if not pregled.js_click(page, "^dodaj u korpu$"):
            raise UIChangedError("'Dodaj u korpu' button not found")
        page.wait_for_timeout(2500)
        page.goto(f"{self.BASE_URL}/korpa/", wait_until="domcontentloaded")
        page.wait_for_timeout(3000)
        page.goto(f"{self.BASE_URL}/checkout/", wait_until="domcontentloaded")
        page.wait_for_timeout(3500)
        if not page.get_by_text("Ime i prezime", exact=False).count():
            raise UIChangedError("guest checkout form did not appear")
        return href

    def run(self, run):
        page = run.page
        product_url = self.open_checkout(page)
        run.notes.append(f"коришћен производ: {product_url}")

        # Country combobox auto-fills the "+381" phone prefix once selected.
        country = page.locator("input[placeholder='Država']").first
        if not country.count():
            raise UIChangedError("country combobox not found")
        country.click()
        country.press_sequentially("Srbija", delay=60)
        page.wait_for_timeout(1500)
        opt = page.get_by_text("Srbija", exact=True).last
        if not opt.count():
            raise UIChangedError("country option 'Srbija' not found")
        opt.click()
        page.wait_for_timeout(800)
        country = pregled.check_country(page)

        fields = [
            ("E-mail adresa", EMAIL),
            ("Ime i prezime", f"{FIRST_NAME} {LAST_NAME}"),
            ("Broj telefona", PHONE_LOCAL),
            ("Adresa", ADDRESS),
            ("Mesto", CITY),
            ("Poštanski broj", ZIP),
        ]
        for label, value in fields:
            kept = self.fill_by_label(page, label, value)
            if kept is None:
                raise UIChangedError(f"checkout field '{label}' not found")
            if kept != value:
                run.notes.append(f"поље '{label}': сајт је изменио "
                                 f"{value!r} у {kept!r}")
            page.wait_for_timeout(400)
        page.wait_for_timeout(1000)

        pregled.shot_field(run, "cyrillic_name",
                           pregled.by_label(page, "Ime i prezime"), True)
        pregled.shot_field(run, "cyrillic_address",
                           pregled.by_label(page, "Adresa"), True)
        mesto = pregled.by_label(page, "Mesto")
        mesto_kept = mesto.input_value()
        checks_city = pregled.shot_city_country(
            run, mesto, "partial" if mesto_kept == CITY else False,
            city_reason="list_free", country=country)

        if not pregled.js_click(page, "^dodaj i nastavi$"):
            raise UIChangedError("'DODAJ I NASTAVI' button not found")
        page.wait_for_timeout(4500)
        errors = pregled.field_errors(page)
        run.notes.append("поруке валидације после наставка: "
                         + (repr(errors) if errors else "(нема)"))
        bad = " | ".join(f"{h} {m}" for h, m in errors).lower()
        body = page.inner_text("body").lower()
        address_saved = "unos adrese" not in bad and (
            "нашли смо" in body or "sačuvane adrese" in body or
            "izmeni" in body or "izaberi adresu" in body or
            "стандардна" in body or "standardna" in body or
            "ekspres" in body or "dostava" in body)
        checks = {
            "name": not any(k in bad for k in ("ime", "prezime")),
            "address": not any(k in bad for k in ("adres", "kuće", "stana")),
            "city name": pregled.combine_verdicts(
                checks_city,
                not any(k in bad for k in ("mesto", "grad", "poštanski"))),
        }
        if not errors:
            run.notes.append("адреса сачувана без грешака валидације; "
                             "отворене опције доставе и плаћања")
        for key, ok in checks.items():
            run.notes.append(
                f"поље '{key}': " + ("прихваћено" if ok else "ОДБИЈЕНО"))
        run.shot("checkout_ready")
        run.notes.append("заустављено пре дугмета 'PORUČI' - наруџба НИЈЕ послата")
        return checks


if __name__ == "__main__":
    pregled.main([Laguna()])
