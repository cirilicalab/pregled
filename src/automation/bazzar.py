"""Automation for bazzar.rs (see pregled.py for the shared library).

bazzar uses passwordless email login: after the cart the site asks for an
email and sends either a 6-digit login code or a confirmation link. The flow
reads the mailbox from user/secrets/email.json over IMAP (mailwatch.py), enters the
code / opens the link, then continues to the address form with Cyrillic test
data and stops before placing the order.

Run:  .venv/bin/python src/bazzar.py
"""

import re
import time
from datetime import datetime, timedelta

import mailwatch
import pregled
from pregled import (CITY, EMAIL, FIRST_NAME, LAST_NAME, PHONE_DIGITS,
                      STREET, STREET_NO, UIChangedError)

WAIT_MINUTES = 20
OTP_SEL = ("input[autocomplete='one-time-code']:visible, "
           "input[name*='code' i]:visible, input[id*='code' i]:visible, "
           "input[name*='otp' i]:visible, input[id*='otp' i]:visible")


def latest_login_code():
    cfg = mailwatch.load_config()
    cfg["from_contains"] = "bazzar"
    try:
        msg = mailwatch.poll_once(cfg, datetime.now() - timedelta(minutes=15))
    except Exception:
        return None
    if not msg:
        return None
    m = re.search(r"\b(\d{6})\b", msg["subject"] + "\n" + msg["body"])
    return m.group(1) if m else None


class Bazzar:
    SITE = {"name": "Bazzar", "category": "shopping", "url": "bazzar.rs"}
    STORE_NAME = "bazzar"
    BASE_URL = "https://bazzar.rs"
    HEADED = True
    LOCALE = "sr-Latn"

    # -- page-state helpers -----------------------------------------------

    def on_login_wall(self, page):
        return "/account/login" in page.url and \
            bool(page.locator("#check_email").count())

    def confirmation_pending(self, page):
        body = page.inner_text("body")
        return ("Potvrdi e-mail adresu" in body or
                "Poslali smo ti email" in body or
                "linkom" in body.lower())

    def add_product(self, page):
        page.goto(f"{self.BASE_URL}/p/33VJMV4-silk-n-dual-led-mask-maska-"
                  f"za-lice-i-vrat", wait_until="domcontentloaded")
        page.wait_for_timeout(6000)
        if not pregled.js_click(page, "dodaj u korpu"):
            page.goto(self.BASE_URL, wait_until="domcontentloaded")
            page.wait_for_timeout(5000)
            href = page.evaluate(
                """() => { const a = Array.from(
                     document.querySelectorAll('a[href*="/p/"]'))
                     .find(a => a.offsetParent && a.innerText.trim());
                   return a ? a.href : null; }""")
            if not href:
                raise UIChangedError("no product links found")
            page.goto(href, wait_until="domcontentloaded")
            page.wait_for_timeout(5000)
            if not pregled.js_click(page, "dodaj u korpu"):
                raise UIChangedError("'Dodaj u korpu' button not found")
        page.wait_for_timeout(2500)
        run_note = page.url
        return run_note

    def submit_email(self, page):
        """Enter the email at the login wall (both form variants)."""
        email = page.locator("#check_email, #user_email").first
        email.fill(EMAIL)
        pregled.js_click(page, "^nastavi$")
        page.wait_for_timeout(6000)
        user_email = page.locator("#user_email")
        if user_email.count() and user_email.is_visible():
            user_email.fill(EMAIL)
            page.evaluate("() => { const t = document.querySelector("
                          "'#user_terms_of_service');"
                          " if (t && !t.checked) t.click(); }")
            pregled.js_click(page, "^nastavi$")
            page.wait_for_timeout(6000)

    def try_checkout(self, page):
        """Cart -> Naruči; True when the checkout (not the wall) opens."""
        page.goto(f"{self.BASE_URL}/cart", wait_until="domcontentloaded")
        page.wait_for_timeout(5000)
        pregled.js_click(page, "^naruči$")
        page.wait_for_timeout(6000)
        return not self.on_login_wall(page)

    def set_password_if_asked(self, page, run):
        """The emailed link usually opens a 'set your password' page."""
        boxes = page.locator("input[type='password']:visible")
        if not boxes.count():
            return
        password = mailwatch.load_config().get("account_password")
        if not password:
            raise UIChangedError("bazzar asks to set an account password; "
                                 "set 'account_password' in user/secrets/email.json")
        for i in range(boxes.count()):
            boxes.nth(i).fill(password)
        run.notes.append("форма за лозинку: постављена нова лозинка налога")
        if not (pregled.js_click(page, "sačuvaj") or
                pregled.js_click(page, "potvrdi") or
                pregled.js_click(page, "nastavi")):
            page.keyboard.press("Enter")
        page.wait_for_timeout(6000)

    # -- generic labelled-field fill (checkout form layout is not fixed) --

    @staticmethod
    def fill_by_label(page, label, value):
        return page.evaluate(
            """([label, value]) => {
              const lab = el => {
                if (el.labels && el.labels.length) return el.labels[0];
                let p = el.previousElementSibling;
                while (p && p.tagName !== 'LABEL')
                  p = p.previousElementSibling;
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

    @staticmethod
    def fill_select_by_label(page, label, option_text):
        """Pick a select whose label starts with `label`. Returns 'selected',
        'no-option' (the Cyrillic option does not exist) or None (missing)."""
        return page.evaluate(
            """([label, optionText]) => {
              const lab = el => {
                if (el.labels && el.labels.length) return el.labels[0];
                let p = el.previousElementSibling;
                while (p && p.tagName !== 'LABEL')
                  p = p.previousElementSibling;
                return p || null;
              };
              for (const sel of document.querySelectorAll('select')) {
                if (!sel.offsetParent) continue;
                const l = lab(sel);
                const t = ((l && l.innerText) || '').trim().toLowerCase();
                if (!t.startsWith(label.toLowerCase())) continue;
                for (const o of sel.options) {
                  if (o.text.toLowerCase().includes(optionText.toLowerCase())) {
                    sel.value = o.value;
                    sel.dispatchEvent(new Event('change', {bubbles: true}));
                    return 'selected';
                  }
                }
                return 'no-option';
              }
              return null;
            }""", [label, option_text])

    # -- main flow ---------------------------------------------------------

    def run(self, run):
        page = run.page
        product_url = self.add_product(page)
        run.notes.append(f"производ: {product_url}")

        if self.try_checkout(page):
            run.notes.append("checkout отворен без потврде мејла")
        else:
            run.notes.append("наиђено на пријаву; уношење e-поште")
            old_code = latest_login_code()
            self.submit_email(page)
            otp = page.locator(OTP_SEL).first
            if otp.count():
                run.notes.append("пријава захтева 6-цифрени код послат на e-пошту")
                print(f"\n[bazzar] >>> ЧЕКАМ bazzar OTP код на {EMAIL} ...\n",
                      flush=True)
                code = None
                resent = False
                deadline = time.monotonic() + 150
                while time.monotonic() < deadline:
                    try:
                        msg = mailwatch.wait_for_message(
                            timeout=20, label="bazzar", from_contains="bazzar")
                        m = re.search(r"\b(\d{6})\b",
                                      msg["subject"] + "\n" + msg["body"])
                        if m and m.group(1) != old_code:
                            code = m.group(1)
                            run.notes.append(f"мејл стигао: {msg['subject'][:80]}")
                            break
                    except RuntimeError:
                        pass
                    if not resent and time.monotonic() > deadline - 125:
                        if pregled.js_click(page, "pošalji novi kod"):
                            resent = True
                            run.notes.append(
                                "затражен нови OTP код ('Pošalji novi kod')")
                            page.wait_for_timeout(2000)
                    time.sleep(8)
                if not code and old_code:
                    code = old_code
                    run.notes.append(
                        "сајт није послао нови код; користим најновији код "
                        "из сандучета")
                if not code:
                    raise UIChangedError("bazzar OTP code did not arrive in time")
                boxes = page.locator(OTP_SEL)
                if boxes.count() >= 6:
                    boxes.first.click()
                    boxes.first.press_sequentially(code, delay=80)
                else:
                    otp.fill(code)
                if not pregled.js_click(page, "^prijava$|nastavi|potvrdi|prijavi se"):
                    page.keyboard.press("Enter")
                page.wait_for_timeout(6000)
                if not self.try_checkout(page):
                    body = page.inner_text("body")[:200].replace("\n", " ")
                    raise UIChangedError(
                        f"OTP код прихваћен али checkout и даље затворен ({body})")
                run.notes.append("OTP код прихваћен аутоматски; настављам")
            elif self.try_checkout(page) and \
                    not self.confirmation_pending(page):
                run.notes.append("пријава прихваћена без потврде мејла")
            else:
                run.notes.append("потребна потврда e-поште; читам сандуче "
                                 "преко IMAP")
                print(f"\n[bazzar] >>> ЧЕКАМ bazzar мејл на {EMAIL} "
                      f"(IMAP, до {WAIT_MINUTES} мин)...\n", flush=True)
                try:
                    msg = mailwatch.wait_for_message(
                        timeout=WAIT_MINUTES * 60, label="bazzar",
                        from_contains="bazzar")
                except RuntimeError as exc:
                    raise UIChangedError(str(exc))
                link = next((u for u in msg["links"]
                             if "bazzar.rs" in u),
                            msg["links"][0] if msg["links"] else None)
                if not link:
                    raise UIChangedError(
                        "мејл стигао али без линка за потврду")
                run.notes.append(f"мејл стигао: {msg['subject'][:80]}")
                print("[bazzar] отварам линк из мејла", flush=True)
                page.goto(link, wait_until="domcontentloaded")
                page.wait_for_timeout(6000)
                self.set_password_if_asked(page, run)
                if not self.try_checkout(page) or \
                        self.confirmation_pending(page):
                    raise UIChangedError(
                        "потврда обрађена али checkout и даље затворен "
                        "- налог није активан")
                run.notes.append("e-пошта потврђена аутоматски; настављам")

        run.notes.append(f"checkout url: {page.url}")
        field_list = page.evaluate(
            """() => Array.from(document.querySelectorAll(
              'input, select, textarea')).filter(i => i.offsetParent &&
              !['hidden','submit','button','checkbox','radio','image',
                'search'].includes(i.type)).map(i => {
              let l = ''; const lb = i.labels && i.labels[0];
              if (lb) l = lb.innerText.trim().slice(0, 40);
              if (!l) l = (i.placeholder || '').slice(0, 40);
              return `${i.tagName}|${i.type}|name=${i.name}|label=${l}`; })""")
        run.notes.append(f"поља форме: {field_list}")

        # fill Cyrillic test data; bazzar shipping form: "Ime i prezime"
        # (single field), "Ulica" + "Kućni broj", "Poštanski broj i mesto"
        # (select), "Broj mobilnog"
        filled = {}
        for label, value in [
                ("ime i prezime", f"{FIRST_NAME} {LAST_NAME}"),
                ("ulica", STREET),
                ("kućni broj", STREET_NO),
                ("broj mobilnog", PHONE_DIGITS)]:
            result = self.fill_by_label(page, label, value)
            if result is not None:
                filled[label] = result
            page.wait_for_timeout(400)
        if "ime i prezime" not in filled:
            raise UIChangedError("name field not found on checkout form")
        if "ulica" not in filled:
            raise UIChangedError("address field not found on checkout form")
        expected = {k: v for k, v in [
            ("ime i prezime", f"{FIRST_NAME} {LAST_NAME}"),
            ("ulica", STREET), ("kućni broj", STREET_NO),
            ("broj mobilnog", PHONE_DIGITS)]}
        changed = {k: v for k, v in filled.items() if v != expected[k]}
        if changed:
            run.notes.append(f"сајт је изменио вредности: {changed}")

        # the city is a fixed postal-code dropdown: try the Cyrillic city
        city_result = self.fill_select_by_label(page, "poštanski", CITY)
        if city_result == "selected":
            city_ok = True
            run.notes.append("поље 'city name': ћирилична опција изабрана")
        elif city_result == "no-option":
            city_ok = False
            run.notes.append("поље 'city name': листа садржи само латиничне "
                             "градове/поштанске бројеве - ћирилица није могућа")
        else:
            raise UIChangedError("city (postal) select not found")
        page.wait_for_timeout(1000)

        def shoot(checks):
            checks = {k: pregled.as_verdict(v) for k, v in checks.items()}
            pregled.shot_field(
                run, "cyrillic_name", pregled.by_label(page, "ime i prezime"),
                checks["name"],
                problem=None if checks["name"] == "yes" else
                pregled.validation_problem("name"))
            pregled.shot_field(
                run, "cyrillic_address",
                [pregled.by_label(page, "ulica"),
                 pregled.by_label(page, "kućni broj")],
                checks["address"],
                problem=None if checks["address"] == "yes" else
                pregled.validation_problem("address"))
            return pregled.shot_city_country(
                run, page.locator("select[name='address[zip_city]']:visible").first,
                checks["city name"],
                city_reason=None if checks["city name"] == "yes" else "list")

        kept = {k: filled.get(k) == v for k, v in expected.items()}
        pre = {"name": kept["ime i prezime"],
               "address": kept["ulica"] and kept["kućni broj"],
               "city name": city_ok}
        pre["city name"] = shoot(pre)

        # advance with "Koristi ovu adresu" (next logistics step, not the
        # order); validation errors surface per field
        pregled.js_click(page, "koristi ovu adresu")
        page.wait_for_timeout(6000)
        errors = pregled.field_errors(page)
        run.notes.append("поруке валидације после наставка: "
                         + (repr(errors) if errors else "(нема)"))
        bad = " | ".join(msg for _, msg in errors).lower()
        checks = {
            "name": pre["name"] and "ime" not in bad and "prezime" not in bad,
            "address": pre["address"] and not any(k in bad for k in ("adres", "ulic", "kućni")),
            "city name": pregled.combine_verdicts(
                pre["city name"], "poštanski" not in bad and "mesto" not in bad)}
        checks = {k: pregled.as_verdict(v) for k, v in checks.items()}
        if checks != pre:
            shoot(checks)
        for key, verdict in checks.items():
            run.notes.append(
                f"поље '{key}': " + pregled.VERDICT_NAMES[verdict])

        run.shot("checkout_ready")
        run.notes.append("заустављено пре дугмета за наруџбу - наруџба НИЈЕ "
                         "послата")
        return checks


if __name__ == "__main__":
    pregled.main([Bazzar()])
