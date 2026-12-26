"""Automation for www.lcwaikiki.rs (see pregled.py for the shared library).

Guest checkout behind Cloudflare (persistent real-Chrome profile +
user/import/ session) with email OTP verification for guests. Cart ->
"Završi kupovinu" -> "Nastavi kao gost" -> email + terms -> LC Waikiki emails
a 5-digit code (valid 3 minutes, rate-limited to one per 3 minutes) ->
poll user/secrets/email.json mailbox via mailwatch.py for a NEW code ->
/naplata#adres (delivery type) -> address step -> Latin control -> Cyrillic
test. Stops before payment / placing the order.

Run:  DISPLAY=:0 .venv/bin/python src/lcwaikiki.py
"""

import re
import time
from datetime import datetime, timedelta

import pregled
import mailwatch
from pregled import (CITY, NAME, NAME_LATIN, PHONE_LOCAL, STREET,
                     STREET_LATIN, STREET_NO, ZIP, UIChangedError)


def latest_otp():
    cfg = mailwatch.load_config()
    cfg["from_contains"] = "lcw"
    try:
        msg = mailwatch.poll_once(cfg, datetime.now() - timedelta(minutes=10))
    except Exception:
        return None
    if not msg:
        return None
    m = re.search(r"verifikaciju je:\s*(\d{5,6})", msg["body"])
    return m.group(1) if m else None


class LcWaikiki(pregled.ChromeSessionFlow):
    SITE = {"name": "LC Waikiki", "category": "shopping", "url": "lcwaikiki.rs"}
    STORE_NAME = "lcwaikiki"
    BASE_URL = "https://www.lcwaikiki.rs"

    def verify_guest_email(self, page, run):
        page.get_by_text("Nastavi kao gost", exact=False).first.click()
        page.wait_for_timeout(3000)
        old_code = latest_otp()
        page.locator("#form-input-email").fill(pregled.EMAIL)
        boxes = page.locator("button[role='checkbox']:visible, "
                             "[role='checkbox']:visible")
        for i in range(boxes.count()):
            cb = boxes.nth(i)
            if cb.get_attribute("aria-checked") != "true" and \
                    cb.get_attribute("data-state") != "checked":
                cb.click()
                page.wait_for_timeout(400)
        page.locator("button[data-testid='guest-submit-button']:visible").click()
        page.wait_for_selector("#reset-password-otp-verification:visible",
                               timeout=15000)
        run.notes.append("гост наруџба: тражен 5-цифрени OTP код преко имејла")
        print("[lcwaikiki] чекам нови LC Waikiki OTP код на имаилу...", flush=True)
        code = None
        deadline = time.monotonic() + 240
        while time.monotonic() < deadline:
            current = latest_otp()
            if current and current != old_code:
                code = current
                break
            resend = page.get_by_text(
                "Pošalji ponovo|Пошаљи поново|Ponovo pošalji", exact=False)
            if resend.count() and resend.first.is_visible():
                resend.first.click()
                page.wait_for_timeout(3000)
            time.sleep(8)
        if not code:
            raise UIChangedError("no fresh LC Waikiki OTP email arrived in time")
        page.locator("#reset-password-otp-verification:visible").fill(code)
        page.keyboard.press("Enter")
        page.wait_for_timeout(8000)
        if "/naplata" not in page.url:
            raise UIChangedError("OTP verification did not open /naplata")
        run.notes.append("OTP код прихваћен; отворен корак 'Vrsta isporuke'")

    def ensure_cart(self, page, run):
        hrefs = []
        for path in ("/zenska-odeca", "/home/women-rs"):
            page.goto(self.BASE_URL + path, wait_until="domcontentloaded")
            page.wait_for_timeout(5000)
            pregled.accept_cookies(page)
            hrefs = page.evaluate("""() => Array.from(document.querySelectorAll('a[href*="-o-"]'))
              .filter(a => a.offsetParent && /-o-\\d+/.test(a.getAttribute('href')))
              .map(a => a.href).slice(0, 8)""")
            if hrefs:
                break
        for href in dict.fromkeys(hrefs):
            page.goto(href, wait_until="domcontentloaded")
            page.wait_for_timeout(4000)
            pregled.accept_cookies(page)
            size = page.locator("button.option-size-box:not([disabled]):visible").first
            add = page.locator("button.add-to-card:visible").first
            if not size.count() or not add.count():
                continue
            size.click()
            page.wait_for_timeout(600)
            add.click()
            try:
                page.wait_for_function(
                    "() => /[1-9]/.test(document.querySelector("
                    "'a[href*=\"/korpa\"]')?.innerText || '')", timeout=10000)
                run.notes.append(f"додат производ у корпу: {href}")
                return
            except Exception:
                continue
        raise UIChangedError("no product with available size could be added to cart")

    def run(self, run):
        page = run.page
        page.wait_for_timeout(4000)
        page.goto(f"{self.BASE_URL}/korpa", wait_until="domcontentloaded")
        page.wait_for_timeout(5000)
        pregled.accept_cookies(page)
        if not page.locator("button:has-text('Završi kupovinu'):visible").count():
            self.ensure_cart(page, run)
            page.goto(f"{self.BASE_URL}/korpa", wait_until="domcontentloaded")
            page.wait_for_timeout(5000)
            pregled.accept_cookies(page)
        co = page.locator("button:has-text('Završi kupovinu'):visible").first
        if not co.count():
            raise UIChangedError("cart is empty or 'Završi kupovinu' not found")
        co.click()
        page.wait_for_timeout(6000)
        if "/prijava" not in page.url:
            raise UIChangedError(f"unexpected checkout redirect: {page.url}")
        self.verify_guest_email(page, run)

        card = page.locator("div.btnDeliveryType:has-text('Dostava na kućnu adresu')").first
        card.click()
        page.wait_for_timeout(1200)
        page.get_by_text("Izaberi način dostave", exact=False).last.evaluate(
            "e => (e.closest('button, a, [role=button]') || e.parentElement.parentElement).click()")
        page.wait_for_timeout(7000)
        if "#adresa" not in page.url:
            raise UIChangedError("delivery type step did not advance to #adresa")
        page.locator("div.addButtonName:visible, "
                     "button:has-text('Dodajte novu adresu'):visible"
                     ).first.click()
        page.wait_for_selector("input[placeholder='Puno ime']:visible",
                               timeout=10000)
        page.wait_for_timeout(1000)

        # 1. Latin control.
        self.fill_address(page, NAME_LATIN, STREET_LATIN)
        if not self.save_address(page):
            errors = pregled.field_errors(page)
            raise UIChangedError(f"control check failed: Latin data rejected "
                                 f"({errors!r})")
        run.notes.append("контролна провера: латинични подаци прихваћени")
        page.locator("div.addButtonName:visible, "
                     "button:has-text('Dodajte novu adresu'):visible"
                     ).first.click()
        page.wait_for_selector("input[placeholder='Puno ime']:visible",
                               timeout=10000)
        page.wait_for_timeout(1000)

        # 2. Cyrillic test.
        self.fill_address(page, NAME, STREET)
        pregled.shot_field(
            run, "cyrillic_name",
            page.locator("input[placeholder='Puno ime']:visible"), True)
        pregled.shot_field(
            run, "cyrillic_address",
            [page.locator("input[placeholder='Unesite broj ulice']:visible"),
             page.locator("input[placeholder='Unesite broj kuće']:visible")], True)
        postal_box = page.get_by_text(ZIP, exact=False).filter(
            has_text="BEOGRAD").last
        if not postal_box.count():
            postal_box = page.locator("input[placeholder='Odaberite']:visible")
        checks_city = pregled.shot_city_country(run, postal_box, True)
        saved = self.save_address(page)
        errors = pregled.field_errors(page)
        run.notes.append("поруке валидације после чувања: "
                         + (repr(errors) if errors else "(нема)"))
        bad = " | ".join(f"{h} {m}" for h, m in errors).lower()

        def rejected(*keys):
            return (not saved) or any(k in bad for k in keys)

        checks = {
            "name": saved and not rejected("ime", "puno", "name"),
            "address": saved and not rejected("ulic", "kuć", "adres", "street"),
            "city name": pregled.combine_verdicts(
                checks_city,
                saved and not rejected("poštansk", "grad", "city", "zip")),
        }
        for key, ok in checks.items():
            run.notes.append(
                f"поље '{key}': " + ("прихваћено" if ok else "ОДБИЈЕНО"))
        run.shot("checkout_ready")
        run.notes.append("заустављено пре плаћања - наруџба НИЈЕ послата")
        return checks

    @staticmethod
    def fill_address(page, full_name, street):
        page.locator("input[placeholder='Puno ime']:visible").fill(full_name)
        tel = page.locator("input[type='tel']:visible").first
        tel.click()
        tel.press_sequentially(PHONE_LOCAL, delay=50)
        page.locator("input[placeholder='Odaberite']:visible").click()
        page.wait_for_timeout(1000)
        page.locator("input[placeholder='Odaberite']:visible").press_sequentially(
            ZIP, delay=60)
        page.wait_for_timeout(2500)
        opt = page.locator("[role='option']:visible, [class*=option]:visible, "
                           "[class*=item]:visible", has_text=ZIP).first
        if not opt.count():
            raise UIChangedError(f"postcode '{ZIP}' not found in dropdown")
        opt.click()
        page.wait_for_timeout(800)
        page.locator("input[placeholder='Unesite broj ulice']:visible").fill(street)
        page.locator("input[placeholder='Unesite broj kuće']:visible").fill(STREET_NO)
        page.locator("textarea:visible").first.fill(f"{CITY} - {street[:20]}")
        page.locator("input[placeholder*='npr., Moj dom']:visible").fill("Dom")
        page.wait_for_timeout(500)

    @staticmethod
    def save_address(page):
        btn = page.locator("button:has-text('Sačuvati'):visible, "
                           "[role='button']:has-text('Sačuvati'):visible").last
        if not btn.count():
            btn = page.get_by_text("Sačuvati", exact=True).last
        btn.click()
        page.wait_for_timeout(5000)
        return not page.locator("input[placeholder='Puno ime']:visible").count()


if __name__ == "__main__":
    pregled.main([LcWaikiki()])
