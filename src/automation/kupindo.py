"""Automation for www.kupindo.com (see pregled.py for the shared library).

Kupindo is the fixed-price sibling of Limundo (both are Limundograda sites)
running a variant of the same platform, with a shared "Limundo racun"
account: the delivery block shown at checkout is pulled from the same
profile database that is edited via limundo.com (see src/limundo.py).
Kupindo itself has no editable personal-data forms - "Moj Kupindo > Moji
podaci" is read-only - so the Cyrillic test checks what the purchase flow
actually renders: the "Kupi odmah" (/Kupi) page shows the shared-account
delivery block (.kupac_holder) and offers only a free-text seller note; no
name/address/city inputs exist on Kupindo.

Login differs from Limundo: a classic form on /Prijava (#txtUsername /
#txtPassword / #btnPrijava) instead of the modal. The reCAPTCHA checkbox is
ticked automatically when rendered. A fresh browser then lands on /2FA.php
(#txtSMSKod -> "Nastavi »"), which asks for the last SMS code sent within 90
days; the registration code is stored next to the account in
user/secrets/accounts.json as "sms-code". The session persists in the on-disk Chrome
profile, so the 2FA is a one-time step; if the stored code is rejected, the
script waits for the operator to finish /2FA.php manually in the open
window.

Run:  DISPLAY=:0 .venv/bin/python src/kupindo.py
"""

import pregled
from limundo import Limundo
from pregled import (CITY_CONTROL, COUNTRY_LATIN, FIRST_NAME, LAST_NAME,
                     STREET, STREET_NO, UIChangedError)


class Kupindo(Limundo):
    SITE = {"name": "Kupindo", "category": "shopping", "url": "kupindo.com"}
    STORE_NAME = "kupindo"
    BASE_URL = "https://www.kupindo.com"
    LOGIN_URL = f"{BASE_URL}/Prijava"
    ACCOUNT_URL = f"{BASE_URL}/MojKupindo/MojiPodaci"
    ACCOUNT_KEY = "kupindo.com"
    # a cheap fixed-price item used to reach the checkout preview; the
    # purchase is never confirmed (fallback: first listed item)
    ITEM_URL = f"{BASE_URL}/Horor/85520063_Stephen-King-Institut"

    # ---------------------------------------------------------------- login
    def login(self, page, run, acc):
        """Classic login form on /Prijava (Kupindo has no entry modal)."""
        page.goto(self.ACCOUNT_URL, wait_until="domcontentloaded")
        page.wait_for_timeout(5000)
        if "MojKupindo" in page.url:
            run.notes.append("сесија је већ пријављена (прескочена пријава)")
            pregled.accept_cookies(page)
            return
        page.goto(self.LOGIN_URL, wait_until="domcontentloaded")
        page.wait_for_timeout(5000)
        page.locator("#txtUsername").fill(acc["username"])
        page.locator("#txtPassword").fill(acc["password"])
        self._solve_captcha(page, run)
        page.locator("#btnPrijava").click()
        page.wait_for_timeout(8000)
        self._pass_2fa(page, run, acc)
        if "/Prijava" in page.url:
            raise UIChangedError("login failed - still on /Prijava")
        run.notes.append("пријава налогом успешна")
        page.goto(self.ACCOUNT_URL, wait_until="domcontentloaded")
        page.wait_for_timeout(5000)
        pregled.accept_cookies(page)
        if "MojKupindo" not in page.url:
            raise UIChangedError("account page did not load")

    # ------------------------------------------------------- checkout reach
    def _open_checkout(self, page):
        """Reach the /Kupi preview for some fixed item; never confirm."""
        page.goto(self.BASE_URL, wait_until="domcontentloaded")
        page.wait_for_timeout(4000)
        urls = [self.ITEM_URL]
        urls += [
            self.BASE_URL + h for h in page.evaluate(
                """() => Array.from(document.querySelectorAll('a'))
                  .map(a => a.getAttribute('href') || '')
                  .filter(h => /^\\/[A-Za-z0-9\\-]+\\/\\d+_/.test(h))""")
        ][:5]
        for url in urls:
            page.goto(url, wait_until="domcontentloaded")
            page.wait_for_timeout(4000)
            if not page.locator("button:has-text('Kupi odmah')").count():
                continue
            page.locator("button:has-text('Kupi odmah')").first.click()
            page.wait_for_timeout(6000)
            if "/Kupi/" in page.url:
                return
        raise UIChangedError("could not reach the /Kupi checkout preview")

    # ------------------------------------------------------------------ run
    def run(self, run):
        page = run.page
        acc = pregled.account_for(self.ACCOUNT_KEY)
        self.login(page, run, acc)

        self._open_checkout(page)
        run.notes.append("страна за куповину /Kupi: једино слободно поље је "
                          "„Napomena za prodavca“ - име/адреса/град се на "
                          "Kupindo-у не уносе, него се читају из заједничког "
                          "Limundo налога (Moji podaci је само за читање)")

        block = page.locator(".kupac_holder").first
        if not block.count():
            raise UIChangedError("delivery address block .kupac_holder "
                                 "missing on /Kupi")
        lines = [ln.strip() for ln in block.inner_text().splitlines()
                 if ln.strip()]
        run.notes.append("блок адресе за испоруку приказује: "
                          + " / ".join(lines[:4]))

        name_ok = FIRST_NAME in lines[0] and LAST_NAME in lines[0]
        street_cyr = f"{STREET} {STREET_NO}"
        addr_ok = any(street_cyr in ln for ln in lines)
        city_latin = any(CITY_CONTROL in ln and COUNTRY_LATIN in ln
                         for ln in lines)

        pregled.shot_field(run, "cyrillic_name",
                           block.locator(f"text={FIRST_NAME}"), name_ok)
        pregled.shot_field(run, "cyrillic_address",
                           block.locator(f"text={street_cyr}"), addr_ok)
        city_loc = block.locator(f"text={CITY_CONTROL}")
        country_loc = block.locator(f"text={COUNTRY_LATIN}")
        run.notes.append("град и држава се приказују латиницом из "
                          "заједничког налога; измена адресе иде преко "
                          "limundo.com где су листе општина/места/државе "
                          "латиничне (184/1/7 ставки - види src/limundo.py)")
        problem = pregled.list_problem("city name")
        pregled.shot_field(run, "cyrillic_city", [city_loc, country_loc],
                           "no", problem=problem)
        run.shot("checkout_note_field",
                 scroll_to=page.locator("#napomena"),
                 highlight=page.locator("#napomena"),
                 problem=None, tone="yes")

        run.notes.append("заустављено без куповине - „Potvrdi kupovinu“ није "
                          "кликнуто")
        checks = {"name": name_ok, "address": addr_ok, "city name": "no"}
        for key, ok in checks.items():
            verdict = ok if isinstance(ok, str) else ("yes" if ok else "no")
            run.notes.append(f"поље '{key}': "
                             + ("прихваћено" if verdict == "yes" else "ОДБИЈЕНО"))
        return checks


if __name__ == "__main__":
    pregled.main([Kupindo()])
