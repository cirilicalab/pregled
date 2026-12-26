"""Automation for www.limundo.com (see pregled.py for the shared library).

Account-based auction marketplace (LimundoGr): bidding/buying has no guest
checkout form, so the delivery address lives in the account - the Cyrillic
test therefore walks "Moj nalog -> Licni podaci" and edits the fields there.

Login: the "Ulaz" modal on /Prijava (#username/#password -> "UĐI"). The
reCAPTCHA checkbox appears only under risk: the script ticks it itself, like
lilly.rs, and falls back to a manual prompt. A fresh browser then lands on
/2fa ("Verifikacija putem telefona"), which asks for the last SMS code sent
within 90 days; the registration code is stored next to the account in
user/secrets/accounts.json as "sms-code". The session persists in the on-disk Chrome
profile, so the 2FA is a one-time step; if the stored code is rejected, the
script waits for the operator to finish /2fa manually in the open window.

Editing a section ("Osnovni podaci", "Adresa") re-asks for the account
password (#password -> "NASTAVI"). Findings (25.12.2026): the registration
form rejected Cyrillic, but the account options accept and persist it - the
name fields (PUT change_name_surname) and the street tbUlica (PUT update)
return 200 and survive a reload. Opština/Mesto/Država are dropdowns over
Latin-only lists (184 / 1 / 7 entries, zero Cyrillic), so a Cyrillic city or
country can never be selected. Nothing is bought - no bid is placed.

Run:  DISPLAY=:0 .venv/bin/python src/limundo.py
"""

import time

import pregled
from pregled import (ADDRESS_LATIN, CITY, FIRST_NAME, LAST_NAME, NAME_LATIN,
                     STREET, STREET_NO, UIChangedError)


class Limundo(pregled.ChromeSessionFlow):
    SITE = {"name": "Limundo", "category": "shopping", "url": "limundo.com"}
    STORE_NAME = "limundo"
    BASE_URL = "https://www.limundo.com"
    LOGIN_URL = f"{BASE_URL}/Prijava"
    ACCOUNT_URL = f"{BASE_URL}/MojLimundo/MojNalog"
    ACCOUNT_KEY = "limundo.com"

    # ---------------------------------------------------------------- login
    def _solve_captcha(self, page, run):
        """Tick the reCAPTCHA checkbox if the widget is rendered."""
        if not page.locator("iframe[title*='reCAPTCHA']:visible").count():
            return
        token = ""
        try:
            page.frame_locator(
                "iframe[title*='reCAPTCHA']:visible").locator(
                "#recaptcha-anchor").first.click(timeout=8000)
            for _ in range(15):
                page.wait_for_timeout(1000)
                token = page.evaluate(
                    "() => document.querySelector('#g-recaptcha-response')"
                    "?.value || ''")
                if token:
                    break
        except Exception:
            pass
        if token:
            run.notes.append("reCAPTCHA кутијица кликнута аутоматски")
            return
        print(">>> реши reCAPTCHA („Нисам робот“) у отвореном прозору <<<",
              flush=True)
        deadline = time.monotonic() + 900
        while time.monotonic() < deadline:
            token = page.evaluate(
                "() => document.querySelector('#g-recaptcha-response')"
                "?.value || ''")
            if token:
                run.notes.append("reCAPTCHA решен ручно")
                return
            time.sleep(3)
        raise UIChangedError("reCAPTCHA not solved in time")

    def _pass_2fa(self, page, run, acc):
        """/2fa (or /2FA.php on Kupindo) asks for the last SMS code."""
        if "/2fa" not in page.url.lower():
            return
        run.notes.append("2FA верификација телефоном: тражи се последњи "
                          "СМС код послат у последњих 90 дана")
        code = acc.get("sms-code", "")
        if code:
            box = page.locator("#txtSMSKod:visible")
            if box.count():
                box.first.fill(code)
            else:
                page.locator("input:visible").first.fill(code)
            clicked = False
            for sel in ("button:has-text('POTVRDI'):visible",
                        "#btnPrijava:visible"):
                try:
                    page.locator(sel).first.click(timeout=4000)
                    clicked = True
                    break
                except Exception:
                    continue
            if not clicked:
                page.keyboard.press("Enter")
            page.wait_for_timeout(8000)
        if "/2fa" not in page.url:
            run.notes.append("2FA пронађен СМС код из accounts.json прихваћен")
            return
        print(">>> /2fa: унесите НОВИ СМС код на страни и кликните ПОТВРДИ <<<",
              flush=True)
        deadline = time.monotonic() + 1200
        while time.monotonic() < deadline:
            if "/2fa" not in page.url:
                run.notes.append("2FA решен ручно")
                return
            time.sleep(3)
        raise UIChangedError("SMS 2FA not completed in time")

    def login(self, page, run, acc):
        # an active persistent-profile session opens the account page
        # directly; only an expired session bounces to the login modal
        page.goto(self.ACCOUNT_URL, wait_until="domcontentloaded")
        page.wait_for_timeout(5000)
        if page.locator("#tbChangeName").count():
            run.notes.append("сесија је већ пријављена (прескочена пријава)")
            pregled.accept_cookies(page)
            return
        page.goto(self.LOGIN_URL, wait_until="domcontentloaded")
        page.wait_for_timeout(5000)
        if not page.locator("#ulazRegistracijaModal #username:visible").count():
            page.locator("button[title='Ulaz']").first.click()
            page.wait_for_selector("#ulazRegistracijaModal #username:visible",
                                   timeout=15000)
        page.locator("#ulazRegistracijaModal #username").fill(acc["username"])
        page.locator("#ulazRegistracijaModal #password").fill(acc["password"])
        self._solve_captcha(page, run)
        page.locator("#ulazRegistracijaModal "
                     "button[type=submit]:has-text('UĐI')").click()
        page.wait_for_timeout(8000)
        self._pass_2fa(page, run, acc)
        if "/Prijava" in page.url or page.locator(
                "#ulazRegistracijaModal #username:visible").count():
            raise UIChangedError("login failed - credentials still requested")
        run.notes.append("пријава налогом успешна")
        page.goto(self.ACCOUNT_URL, wait_until="domcontentloaded")
        page.wait_for_timeout(5000)
        pregled.accept_cookies(page)
        if not page.locator("#tbChangeName").count():
            raise UIChangedError("account page did not load (#tbChangeName "
                                 "missing)")

    # ------------------------------------------------------- account edits
    def _confirm_password(self, page, acc):
        """Section edits re-ask for the account password."""
        box = page.locator("#password:visible")
        if not box.count():
            return
        box.first.fill(acc["password"])
        page.locator("button:has-text('NASTAVI'):visible").first.click()
        page.wait_for_timeout(4000)

    def _saved_name(self, page):
        return page.evaluate("""() => ({
          name: (document.getElementById('nameContent')||{}).innerText || '',
          surname: (document.getElementById('surnameContent')||{}).innerText
                   || ''})""")

    def change_name(self, page, first, last, acc):
        """Open the name edit, fill values, save; return saved (name, surname)."""
        page.locator("button[name='btnIzmenaImePrezime']").first.click()
        page.wait_for_timeout(2500)
        self._confirm_password(page, acc)
        page.wait_for_selector("#tbChangeName:visible", timeout=15000)
        page.locator("#tbChangeName").fill("")
        page.locator("#tbChangeName").press_sequentially(first, delay=40)
        page.locator("#tbChangeSurname").fill("")
        page.locator("#tbChangeSurname").press_sequentially(last, delay=40)
        page.wait_for_timeout(600)
        page.locator("#btnSacuvajImeIPrezime").click()
        page.wait_for_timeout(5000)
        return self._saved_name(page)

    def open_address_edit(self, page, acc):
        page.locator("button[name='btnIzmenaAdrese']").first.click()
        page.wait_for_timeout(2500)
        self._confirm_password(page, acc)
        page.wait_for_selector("[name='tbUlica']:visible", timeout=15000)
        page.wait_for_timeout(600)

    def change_street(self, page, street, save=True):
        ulica = page.locator("[name='tbUlica']:visible").first
        ulica.fill("")
        ulica.press_sequentially(street, delay=40)
        page.wait_for_timeout(600)
        if save:
            page.locator("button[name='btnSacuvajIzmenuAdrese']").click()
            page.wait_for_timeout(5000)

    def saved_street(self, page):
        page.goto(self.ACCOUNT_URL, wait_until="domcontentloaded")
        page.wait_for_timeout(5000)
        return page.evaluate(
            "() => (document.querySelector('[name=tbUlica]')||{}).value || ''")

    # ------------------------------------------------------------ city test
    def test_city(self, page, run):
        """Opština/Mesto/Država are dropdowns over Latin-only lists."""
        lists = page.evaluate("""() => {
          const grab = (id) => {
            const el = document.getElementById(id);
            if (!el) return [];
            return Array.from(el.querySelectorAll('a'))
              .map(a => (a.innerText || '').replace(/\\s+/g, ' ').trim())
              .filter(Boolean);
          };
          const cyr = (arr) => arr.filter(t => /[Ѐ-ӿ]/.test(t)).length;
          const opstina = grab('ddlOpstinaSadrzaj');
          const mesto = grab('ddlMestoSadrzaj');
          const drzava = grab('ddlDrzavaSadrzaj');
          return {opstina_n: opstina.length, opstina_cyr: cyr(opstina),
                  mesto_n: mesto.length, mesto_cyr: cyr(mesto),
                  mesto_sample: mesto.slice(0, 3),
                  drzava_n: drzava.length, drzava_cyr: cyr(drzava),
                  drzava_items: drzava};
        }""")
        run.notes.append(
            f"листе адресе: општина {lists['opstina_n']} ставки "
            f"({lists['opstina_cyr']} ћириличних), место {lists['mesto_n']} "
            f"({lists['mesto_sample']!r}), држава {lists['drzava_n']} "
            f"({lists['drzava_items']!r}) - све латиничне")
        # open the Mesto dropdown and search the Cyrillic city: no matches
        mesto_toggle = page.locator("#getMestoForm .dropdown-toggle").first
        mesto_toggle.click()
        page.wait_for_timeout(900)
        search = page.locator("#tbMestoPretraga")
        search.fill("")
        search.press_sequentially(CITY, delay=90)
        page.wait_for_timeout(2500)
        visible = page.evaluate("""() => {
          const el = document.getElementById('ddlMestoSadrzaj');
          return Array.from(el.querySelectorAll('a'))
            .filter(a => a.offsetParent !== null)
            .map(a => (a.innerText || '').trim()).filter(Boolean);
        }""")
        run.notes.append(f"претрага места ћирилицом {CITY!r}: филтер не "
                          "филтрира ћирилични упит - приказује се комплетна "
                          f"латинична листа {visible!r}" if visible else
                          f"претрага места ћирилицом {CITY!r}: нема резултата")
        drzava_toggle = page.locator("#getDrzavaForm .dropdown-toggle").first
        checks_city = pregled.shot_city_country(
            run, mesto_toggle, False, city_reason="list",
            country=("no", drzava_toggle, "list"))
        search.fill("")
        page.keyboard.press("Escape")
        page.wait_for_timeout(600)
        return checks_city

    # ------------------------------------------------------------------ run
    def run(self, run):
        page = run.page
        acc = pregled.account_for(self.ACCOUNT_KEY)
        self.login(page, run, acc)

        # 1. Name: Latin control, then Cyrillic (shot before the save).
        first_lat, last_lat = NAME_LATIN.split(" ", 1)
        saved = self.change_name(page, first_lat, last_lat, acc)
        if saved["name"].strip() != first_lat or \
                saved["surname"].strip() != last_lat:
            raise UIChangedError(f"control check failed: Latin name not "
                                 f"saved ({saved!r})")
        run.notes.append("контролна провера: латинично име/презиме прихваћено "
                          "и сачувано")
        page.locator("button[name='btnIzmenaImePrezime']").first.click()
        page.wait_for_timeout(2500)
        self._confirm_password(page, acc)
        page.wait_for_selector("#tbChangeName:visible", timeout=15000)
        page.locator("#tbChangeName").fill("")
        page.locator("#tbChangeName").press_sequentially(FIRST_NAME, delay=40)
        page.locator("#tbChangeSurname").fill("")
        page.locator("#tbChangeSurname").press_sequentially(LAST_NAME, delay=40)
        page.wait_for_timeout(600)
        pregled.shot_field(run, "cyrillic_name",
                           [page.locator("#tbChangeName"),
                            page.locator("#tbChangeSurname")], True)
        page.locator("#btnSacuvajImeIPrezime").click()
        page.wait_for_timeout(5000)
        saved_name = self._saved_name(page)
        name_ok = saved_name["name"].strip() == FIRST_NAME and \
            saved_name["surname"].strip() == LAST_NAME
        run.notes.append(f"име/презиме на ћирилици после чувања: "
                          f"{saved_name['name'].strip()!r} / "
                          f"{saved_name['surname'].strip()!r}")

        # 2. Street: Latin control, then Cyrillic + city dropdowns.
        self.open_address_edit(page, acc)
        self.change_street(page, ADDRESS_LATIN)
        latin_saved = self.saved_street(page)
        if latin_saved.strip() != ADDRESS_LATIN:
            raise UIChangedError(f"control check failed: Latin street not "
                                 f"saved ({latin_saved!r})")
        run.notes.append("контролна провера: латинична улица прихваћена и "
                          "сачувана")
        self.open_address_edit(page, acc)
        cyr_street = f"{STREET} {STREET_NO}"
        self.change_street(page, cyr_street, save=False)
        pregled.shot_field(run, "cyrillic_address",
                           page.locator("[name='tbUlica']:visible").first,
                           True)
        checks_city = self.test_city(page, run)
        page.locator("button[name='btnSacuvajIzmenuAdrese']").click()
        page.wait_for_timeout(5000)
        cyr_saved = self.saved_street(page)
        address_ok = cyr_saved.strip() == cyr_street
        run.notes.append(f"улица на ћирилици после освежавања: "
                          f"{cyr_saved.strip()!r}")

        run.shot("account_saved")
        run.notes.append("заустављено без куповине - лицитација/куповина није "
                          "извршена")
        checks = {"name": name_ok, "address": address_ok,
                  "city name": checks_city}
        for key, ok in checks.items():
            verdict = ok if isinstance(ok, str) else ("yes" if ok else "no")
            run.notes.append(f"поље '{key}': "
                             + ("прихваћено" if verdict == "yes" else "ОДБИЈЕНО"))
        return checks


if __name__ == "__main__":
    pregled.main([Limundo()])
