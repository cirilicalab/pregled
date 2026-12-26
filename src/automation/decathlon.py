"""Automation for www.decathlon.rs (see pregled.py for the shared library).

Account checkout - decathlon.rs has no guest option: cart -> "Potvrdi moju
korpu" -> Decathlon SSO (login.decathlon.net). Two SSO states are handled:
full login (email -> DALJE -> password -> POTVRDITE) when the session lapsed,
or straight to device OTP when the SSO session is remembered. The device
verification code (6 digits, ~15 min valid) arrives by email and is polled
via mailwatch.py with a "Ponovo pošalji kod" resend fallback. After the
redirect to /checkout: "Dodajte novu adresu" -> Latin control save -> new
address with Cyrillic test data -> verdicts from the inline validation
messages. Credentials come from user/secrets/accounts.json (pregled.account_for);
the account itself was registered manually. Stops before payment.

Run:  DISPLAY=:0 .venv/bin/python src/decathlon.py
"""

import re
import time
from datetime import datetime, timedelta

import pregled
import mailwatch
from pregled import (CITY, EMAIL, NAME, NAME_LATIN, STREET_LATIN,
                     STREET_NO, UIChangedError, ZIP)


def latest_otp():
    cfg = mailwatch.load_config()
    cfg["from_contains"] = "decathlon"
    try:
        msg = mailwatch.poll_once(cfg, datetime.now() - timedelta(minutes=30))
    except Exception:
        return None
    if not msg:
        return None
    m = re.search(r"\b(\d{6})\b",
                  msg.get("subject", "") + " " + msg.get("body", ""))
    return m.group(1) if m else None


class Decathlon(pregled.ChromeSessionFlow):
    SITE = {"name": "Decathlon", "category": "shopping", "url": "decathlon.rs"}
    STORE_NAME = "decathlon"
    BASE_URL = "https://www.decathlon.rs"

    def ensure_cart(self, page, run):
        page.goto(self.BASE_URL, wait_until="domcontentloaded")
        page.wait_for_timeout(5000)
        pregled.accept_cookies(page)
        hrefs = page.evaluate("""() => Array.from(document.querySelectorAll('a[href*="/p/"]'))
          .map(a => a.href).slice(0, 12)""")
        for href in dict.fromkeys(hrefs):
            page.goto(href, wait_until="domcontentloaded")
            page.wait_for_timeout(4500)
            pregled.accept_cookies(page)
            size = page.locator("select[name='size-selector']")
            add = page.locator("button.js-add-to-cart-btn:visible")
            if not size.count() or not add.count():
                continue
            size.select_option(index=1)
            page.wait_for_timeout(1200)
            add.first.click()
            page.wait_for_timeout(5000)
            run.notes.append(f"додат производ у корпу: {href}")
            return
        raise UIChangedError("no in-stock product with size selector found")

    def sso_login(self, page, run):
        """Pass the Decathlon SSO: full login and/or device OTP."""
        page.wait_for_timeout(5000)
        if "login.decathlon" not in page.url:
            return  # already signed in, straight to checkout
        if page.locator("#input-email:visible").count():
            acc = pregled.account_for("decathlon.rs")
            page.locator("#input-email").click()
            page.locator("#input-email").press_sequentially(EMAIL, delay=60)
            page.wait_for_timeout(500)
            page.get_by_role("button", name="DALJE").first.click()
            page.wait_for_selector("#input-password:visible", timeout=15000)
            page.wait_for_timeout(1000)
            page.locator("#input-password").click()
            page.locator("#input-password").press_sequentially(
                acc["password"], delay=60)
            page.wait_for_timeout(500)
            page.get_by_role("button", name="POTVRDITE").first.click()
            run.notes.append("SSO пријава: имејл и лозинка прихваћени")
            try:
                page.wait_for_selector("#input-0:visible", timeout=20000)
            except Exception:
                if "login.decathlon" not in page.url:
                    return  # trusted device - no OTP this time
                raise
            page.wait_for_timeout(2000)
        if not page.locator("#input-0:visible").count():
            return
        run.notes.append("SSO тражи верификацију уређаја: 6-цифрени код на имејлу")
        old_code = self.old_code
        code = None
        deadline = time.monotonic() + 240
        resent = False
        while time.monotonic() < deadline:
            current = latest_otp()
            if current and current != old_code:
                code = current
                break
            resend = page.get_by_text("Ponovo pošalji kod", exact=False)
            if (not resent) and resend.count() and resend.first.is_visible():
                page.wait_for_timeout(30000)  # let the resend cooldown lapse
                if resend.count() and resend.first.is_visible():
                    resend.first.click()
                    resent = True
                    run.notes.append("кликнуто 'Ponovo pošalji kod'")
                    page.wait_for_timeout(8000)
                    continue
            time.sleep(8)
        if not code:
            raise UIChangedError("no fresh Decathlon OTP email arrived in time")
        page.locator("#input-0").click()
        for digit in code:
            page.keyboard.type(digit)
            page.wait_for_timeout(150)
        page.wait_for_timeout(1000)
        dalje = page.get_by_role("button", name="DALJE")
        if dalje.count():
            dalje.first.click()
        run.notes.append("код за верификацију уређаја прихваћен")
        for _ in range(15):
            page.wait_for_timeout(2000)
            if "login.decathlon" not in page.url:
                break
        if "login.decathlon" in page.url:
            raise UIChangedError("device OTP did not pass the Decathlon SSO")

    def open_address_form(self, page):
        page.get_by_text("Dodajte novu adresu", exact=False).first.click()
        page.wait_for_selector("#firstname:visible", timeout=15000)
        page.wait_for_timeout(1000)

    def fill_address(self, page, first, last, street, city):
        values = {"firstname": first, "lastname": last,
                  "address1": f"{street} {STREET_NO}", "postcode": ZIP,
                  "city": city}
        for fid, value in values.items():
            page.locator(f"#{fid}").fill(value)
        country = page.locator("#id_country")
        for label in ("Serbia", "Srbija", "Србија"):
            try:
                country.select_option(label=label)
                break
            except Exception:
                continue
        page.wait_for_timeout(500)
        # phone LAST: the country-select re-render wipes the iti widget value;
        # Decathlon's server wants the full international number
        PHONE_FULL = "+381601923457"
        phone = page.locator("#phone")
        phone.click()
        phone.press_sequentially(PHONE_FULL, delay=40)
        page.wait_for_timeout(400)
        if not phone.input_value():
            phone.fill(PHONE_FULL)
            page.wait_for_timeout(400)
        # Svelte re-renders can silently wipe a plain field - verify & refill
        for _ in range(3):
            wiped = [fid for fid, value in values.items()
                     if page.locator(f"#{fid}").input_value() != value]
            if not wiped and phone.input_value():
                break
            for fid in wiped:
                page.locator(f"#{fid}").fill(values[fid])
            if not phone.input_value():
                phone.click()
                phone.press_sequentially(PHONE_FULL, delay=40)
                page.wait_for_timeout(400)
            page.wait_for_timeout(600)

    def save_address(self, page, run=None):
        # the button reads "Sačuvajte adresu" on the embedded form and
        # just "Sačuvajte" on the standalone ?newAddress=delivery page
        btn = page.locator(
            "button:has-text('Sačuvajte adresu'), "
            "button:has-text('Sačuvajte')").first
        try:
            btn.scroll_into_view_if_needed(timeout=5000)
        except Exception:
            pass
        page.wait_for_timeout(500)
        try:
            btn.click(timeout=8000)
        except Exception:
            page.evaluate("""() => {
              const b = Array.from(document.querySelectorAll('button'))
                .find(x => (x.innerText || '').trim().startsWith('Sačuvajte'));
              if (b) b.click();
            }""")
        page.wait_for_timeout(5000)
        # saved: the form disappears; rejected: it stays with inline errors
        if page.locator("#firstname:visible").count():
            errors = pregled.field_errors(page)
            if run is not None and any(
                    "phone" in f"{h} {m}".lower() or "telefon" in f"{h} {m}".lower()
                    for h, m in errors):
                # the iti widget sometimes loses the typed digits before
                # the submit; retype the phone and try the save once more
                phone = page.locator("#phone")
                phone.click()
                phone.press_sequentially("+381601923457", delay=60)
                page.wait_for_timeout(600)
                run.notes.append("телефон поново унет после грешке 'invalid phone'")
                try:
                    btn.click(timeout=8000)
                except Exception:
                    page.evaluate("""() => {
                      const b = Array.from(document.querySelectorAll('button'))
                        .find(x => (x.innerText || '').trim()
                          .startsWith('Sačuvajte'));
                      if (b) b.click();
                    }""")
                page.wait_for_timeout(5000)
        if page.locator("#firstname:visible").count():
            if run is not None:
                fields = page.evaluate("""() => Array.from(
                  document.querySelectorAll('input, select'))
                  .filter(e => e.name || e.id)
                  .map(e => `${e.tagName}#${e.id}.${e.name}=${e.value}`)""")
                run.notes.append(f"сачување није прошло; поља: {fields!r}")
                page.screenshot(path=str(run.shots_dir / "save_failed.jpg"),
                                full_page=True, quality=85)
            return False
        page.wait_for_timeout(2000)
        return True

    def run(self, run):
        page = run.page
        page.wait_for_timeout(4000)
        # the OTP code email is triggered by the checkout redirect; snapshot
        # the mailbox BEFORE clicking so the fresh code is recognizable
        self.old_code = latest_otp()
        page.goto(f"{self.BASE_URL}/cart", wait_until="domcontentloaded")
        page.wait_for_timeout(5000)
        pregled.accept_cookies(page)
        if not page.get_by_text("Potvrdi moju korpu", exact=False).count():
            self.ensure_cart(page, run)
            page.goto(f"{self.BASE_URL}/cart", wait_until="domcontentloaded")
            page.wait_for_timeout(5000)
            pregled.accept_cookies(page)
        btn = page.get_by_text("Potvrdi moju korpu", exact=False).first
        if not btn.count():
            raise UIChangedError("cart is empty or 'Potvrdi moju korpu' not found")
        btn.click()
        self.sso_login(page, run)
        if "decathlon.rs/checkout" not in page.url:
            page.goto(f"{self.BASE_URL}/checkout", wait_until="domcontentloaded")
            page.wait_for_timeout(8000)
        run.notes.append(f"наручбеница отворена: {page.url}")

        self.open_address_form(page)
        # 1. Latin control (rejection must be Cyrillic-specific).
        control_city = pregled.CONTACT["latin"]["city_control"]
        self.fill_address(page, *NAME_LATIN.split(" ", 1),
                          STREET_LATIN, control_city)
        if not self.save_address(page, run):
            errors = pregled.field_errors(page)
            values = {sel: (page.locator(f"#{sel}").input_value()
                            if page.locator(f"#{sel}").count() else None)
                      for sel in ("firstname", "lastname", "phone",
                                  "address1", "postcode", "city")}
            raise UIChangedError(f"control check failed: Latin data rejected "
                                 f"({errors!r}) values={values!r}")
        run.notes.append("контролна провера: латинични подаци прихваћени")

        # 2. Cyrillic test.
        self.open_address_form(page)
        self.fill_address(page, *NAME.split(" ", 1), pregled.STREET, CITY)
        pregled.shot_field(
            run, "cyrillic_name",
            [page.locator("#firstname"), page.locator("#lastname")], True)
        pregled.shot_field(run, "cyrillic_address",
                           page.locator("#address1"), True)
        checks_city = pregled.shot_city_country(
            run, page.locator("#city"), True)
        saved = self.save_address(page, run)
        errors = pregled.field_errors(page)
        run.notes.append("поруке валидације после чувања: "
                         + (repr(errors) if errors else "(нема)"))
        bad = " | ".join(f"{h} {m}" for h, m in errors).lower()

        def rejected(*keys):
            return (not saved) or any(k in bad for k in keys)

        checks = {
            "name": saved and not rejected("ime", "prezime", "name"),
            "address": saved and not rejected("ulic", "adres", "street"),
            "city name": pregled.combine_verdicts(
                checks_city,
                saved and not rejected("grad", "city", "poštansk", "zip")),
        }
        if not all(v == "yes" or v is True for v in checks.values()):
            # re-shoot only the fields that actually failed (the form is
            # closed after a successful save, so a passed field keeps its
            # pre-save evidence shot with the filled Cyrillic values)
            if not checks["name"]:
                pregled.shot_field(
                    run, "cyrillic_name",
                    [page.locator("#firstname"), page.locator("#lastname")],
                    checks["name"], problem=pregled.validation_problem("name"))
            if not checks["address"]:
                pregled.shot_field(
                    run, "cyrillic_address", page.locator("#address1"),
                    checks["address"],
                    problem=pregled.validation_problem("address"))
        for key, ok in checks.items():
            verdict = ok if isinstance(ok, str) else ("yes" if ok else "no")
            run.notes.append(f"поље '{key}': "
                             + ("прихваћено" if verdict == "yes" else "ОДБИЈЕНО"))
        run.shot("checkout_ready")
        run.notes.append("заустављено пре плаћања - наруџба НИЈЕ послата")
        return checks


if __name__ == "__main__":
    pregled.main([Decathlon()])
