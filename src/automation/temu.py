"""Automation for www.temu.com (see pregled.py for the shared library).

Account flow - temu.com (Whaleo Inc.) has no guest checkout; the flow signs
in at login.html with the account from user/secrets/accounts.json. A fresh profile
hits an image CAPTCHA ("click on all uppercase letters...") after the email
step: the script waits for the operator to solve it in the headed window
(same pattern as src/manual_challenge.py) and only then continues. A new
device may trigger an email code - it is read automatically via mailwatch.
The cleared session is exported to user/import/ so later runs skip login.

Address form (rs-en/address.html -> "Add a new address"): free-text First/Last
name, Street name, House number, Postal code; Country/Region and City are
react-select dropdowns. The City list holds dual-script entries
("БЕОГРАД/BEOGRAD 11070") and the search matches Cyrillic queries, so a
Cyrillic city CAN be picked. The Country/Region search returns "No options"
for "Србија" (English-only list). Verdicts come from the saved address card
plus the inline validation after Save. The Latin control save must succeed
first (UIChangedError otherwise). The order is never placed - no cart/checkout
step is exercised beyond the address book.

Run:  DISPLAY=:0 .venv/bin/python src/temu.py
"""

import re
import time

import mailwatch
import pregled
from pregled import (FIRST_NAME, LAST_NAME, NAME_LATIN, PHONE_LOCAL,
                     STREET, STREET_LATIN, STREET_NO, UIChangedError, ZIP,
                     CITY_CONTROL)


CAPTCHA_TEXT = ("security verification", "verify you are human",
                "drag to complete", "click on all")


def captcha_visible(page):
    try:
        body = (page.inner_text("body", timeout=3000) or "").lower()
    except Exception:
        return False
    return any(t in body for t in CAPTCHA_TEXT)


def wait_clear(page, what, timeout_s=900):
    """Poll until the verification UI is gone; the operator solves by hand."""
    deadline = time.time() + timeout_s
    announced = 0.0
    while time.time() < deadline:
        if captcha_visible(page):
            if time.time() - announced > 30:
                print(f">>> {what}: реши верификацију у отвореном прозору "
                      f"(преостало {int(deadline - time.time()) // 60} мин)",
                      flush=True)
                announced = time.time()
            time.sleep(5)
            continue
        time.sleep(3)
        if not captcha_visible(page):
            return True
    return False


class Temu(pregled.ChromeSessionFlow):
    SITE = {"name": "Temu", "category": "shopping", "url": "temu.com"}
    STORE_NAME = "temu"
    BASE_URL = "https://www.temu.com"
    # the address form lazy-mounts below the fold; a tall viewport mounts
    # every field at once (same trick as the full_page screenshots)
    VIEWPORT = {"width": 1400, "height": 1900}

    # -- helpers ----------------------------------------------------------
    def field(self, page, prefix):
        return page.locator(
            f"input[aria-label^='{prefix}']:visible").first

    def wait_field(self, page, prefix, timeout_s=30):
        """The React form lazy-mounts its fields; wait for the first one."""
        t0 = time.time()
        loc = self.field(page, prefix)
        while not loc.count() and time.time() - t0 < timeout_s:
            page.wait_for_timeout(1000)
            loc = self.field(page, prefix)
        if not loc.count():
            raise UIChangedError(f"temu field {prefix!r} not found")
        loc.scroll_into_view_if_needed(timeout=8000)
        page.wait_for_timeout(600)
        return loc

    def jsfill(self, page, prefix, value):
        """Fill via the native value setter (the phone field sits under a
        react-select overlay that blocks Playwright's actionability checks)."""
        ok = page.evaluate(
            """([prefix, value]) => {
              const inp = Array.from(document.querySelectorAll('input'))
                .find(i => (i.getAttribute('aria-label') || '')
                           .startsWith(prefix) && i.offsetParent);
              if (!inp) return false;
              const setter = Object.getOwnPropertyDescriptor(
                window.HTMLInputElement.prototype, 'value').set;
              setter.call(inp, value);
              inp.dispatchEvent(new Event('input', {bubbles: true}));
              inp.dispatchEvent(new Event('change', {bubbles: true}));
              inp.blur();
              return true;
            }""", [prefix, value])
        page.wait_for_timeout(700)
        return ok

    def open_city_dropdown(self, page):
        page.evaluate("""() => {
          const labels = Array.from(document.querySelectorAll('*'))
            .filter(e => e.children.length === 0 && e.innerText === 'Select');
          if (!labels.length) return;
          const el = labels[labels.length - 1];
          el.dispatchEvent(new MouseEvent('mousedown', {bubbles: true}));
          el.click();
        }""")
        page.wait_for_timeout(2500)

    def pick_city(self, page, query):
        """Search the city list and click the entry with the persona ZIP."""
        self.open_city_dropdown(page)
        search = page.locator("input[placeholder='Search']").first
        search.fill(query)
        page.wait_for_timeout(3000)
        opt = page.locator(f"text={ZIP}").last
        if not opt.count():
            return False
        opt.click()
        page.wait_for_timeout(2000)
        return True

    def country_verdict(self, page):
        """Open Country/Region, search Cyrillic 'Србија'; 'No options' means
        the list is English-only."""
        page.evaluate("""() => {
          const inp = document.querySelector('input.countryRegion__input');
          if (inp) {
            inp.dispatchEvent(new MouseEvent('mousedown', {bubbles: true}));
            inp.click();
          }
        }""")
        page.wait_for_timeout(3000)
        si = page.evaluate(
            "() => { const pop = document.querySelector('[class*=menu] input');"
            " return pop ? pop.id : null; }")
        if not si:
            return None
        page.locator(f"#{si}").fill("Србија")
        page.wait_for_timeout(3000)
        no_options = page.get_by_text("No options").count() > 0
        page.keyboard.press("Escape")
        page.wait_for_timeout(1500)
        if no_options:
            return ("no", "листа земаља је само на енглеском (претрага "
                    "'Србија' враћа 'No options')")
        return "yes"

    def real_errors(self, page):
        """Field-level validation errors, ignoring transient site toasts."""
        return [e for e in pregled.field_errors(page)
                if e[0] != "searchInput"]

    def delete_saved_addresses(self, page, run):
        page.goto(f"{self.BASE_URL}/rs-en/address.html",
                  wait_until="domcontentloaded")
        page.wait_for_timeout(8000)
        for _ in range(5):
            delete = page.get_by_text("Delete", exact=True).first
            if not delete.count():
                break
            delete.click()
            page.wait_for_timeout(2500)
            # the confirm dialog's Delete button is the last in the DOM
            # (the first one is the address-card link under the overlay)
            confirm = page.get_by_role(
                "button", name=re.compile("^delete$", re.I)).last
            if confirm.count():
                confirm.click(timeout=8000)
                page.wait_for_timeout(3000)
            run.notes.append("обрисана адреса са претходног покретања")

    # -- login -------------------------------------------------------------
    def login(self, page, run):
        page.goto(f"{self.BASE_URL}/rs-en/address.html",
                  wait_until="domcontentloaded")
        page.wait_for_timeout(8000)
        if page.get_by_role("button", name="Add a new address").count():
            run.notes.append("сесија је већ пријављена (профил/колачићи)")
            return
        page.goto(f"{self.BASE_URL}/rs-en/login.html",
                  wait_until="domcontentloaded")
        page.wait_for_timeout(7000)
        acc = pregled.account_for("temu.com")
        # returning-user page remembers the account and asks only for the
        # password; a cold profile asks for the email first
        email_inp = page.locator(
            "input[type='email']:visible,"
            " input[placeholder*='mail' i]:visible").first
        if email_inp.count():
            pregled.fill_verified(email_inp, acc["username"])
            page.get_by_role("button", name=re.compile(
                "continue|nastavi", re.I)).first.click()
            page.wait_for_timeout(6000)
            if captcha_visible(page):
                run.notes.append("појавио се кепч после имејла - решава се "
                                 "ручно у отвореном прозору")
                wait_clear(page, "кепч после имејла")
        pw = page.locator("input[type='password']:visible").first
        t0 = time.time()
        while not pw.count() and time.time() - t0 < 60:
            page.wait_for_timeout(2000)
            pw = page.locator("input[type='password']:visible").first
        pw.fill("")
        pw.fill(acc["password"])
        page.wait_for_timeout(500)
        page.get_by_role("button", name=re.compile(
            "sign in|prijav", re.I)).first.click()
        page.wait_for_timeout(8000)
        if captcha_visible(page):
            run.notes.append("појавио се кепч после лозинке - решава се ручно")
            wait_clear(page, "кепч после лозинке")
        body = (page.inner_text("body", timeout=3000) or "").lower()
        code_inp = page.locator(
            "input[inputmode='numeric']:visible,"
            " input[placeholder*='code' i]:visible").first
        if code_inp.count() or "verification code" in body:
            run.notes.append("тражи се мејл-код за нови уређај")
            msg = mailwatch.wait_for_message(timeout=300, label="temu",
                                             from_contains="temu")
            m = re.search(r"\b(\d{6})\b", msg["body"])
            if not m:
                raise UIChangedError("temu email code not found in mail")
            code_inp.fill(m.group(1))
            page.get_by_role(
                "button", name=re.compile("submit|verify|potvrd", re.I)) \
                .first.click()
            page.wait_for_timeout(8000)
            run.notes.append("мејл-код унет")
        # persist the cleared session for later runs
        page.goto(f"{self.BASE_URL}/rs-en/address.html",
                  wait_until="domcontentloaded")
        page.wait_for_timeout(6000)
        context = page.context
        n = pregled.export_cookies(
            context, page, "temu.com",
            pregled.IMPORT_DIR / "temu_cookies.txt",
            pregled.IMPORT_DIR / "temu_ua.txt")
        run.notes.append(f"извезено {n} колачића у user/import/")

    # -- main flow ---------------------------------------------------------
    def run(self, run):
        page = run.page
        page.wait_for_timeout(3000)
        self.login(page, run)
        self.delete_saved_addresses(page, run)

        # --- Latin control -------------------------------------------------
        page.get_by_role("button", name="Add a new address").click()
        # no scrolling here: a wheel event makes the address route drop the
        # half-open form back to the list (the tall viewport mounts all
        # fields at once, so no scrolling is needed anyway)
        first_ctl = self.wait_field(page, "First Name")
        first_lat, last_lat = NAME_LATIN.split(" ", 1)
        pregled.fill_verified(first_ctl, first_lat)
        pregled.fill_verified(self.field(page, "Last Name"), last_lat)
        if not self.jsfill(page, "Phone number Enter", PHONE_LOCAL):
            raise UIChangedError("phone field not found")
        pregled.fill_verified(self.field(page, "Street name"), STREET_LATIN)
        pregled.fill_verified(self.field(page, "House number"), STREET_NO)
        pregled.fill_verified(self.field(page, "Postal code"), ZIP)
        if not self.pick_city(page, CITY_CONTROL):
            raise UIChangedError(f"city {CITY_CONTROL} {ZIP} not in list")
        page.get_by_role("button", name="Save").first.click()
        page.wait_for_timeout(6000)
        errors = self.real_errors(page)
        body = page.evaluate("() => document.body.innerText")
        if errors or NAME_LATIN not in body:
            raise UIChangedError(f"control check failed: Latin address "
                                 f"rejected errors={errors!r}")
        run.notes.append("контролна провера: латинична адреса сачувана")

        # --- Cyrillic test (a second, Cyrillic address) --------------------
        page.get_by_role("button", name="Add a new address").click()
        first_loc = self.wait_field(page, "First Name")
        country = self.country_verdict(page)
        last_loc = self.field(page, "Last Name")
        street_loc = self.field(page, "Street name")
        if not self.jsfill(page, "Phone number Enter", PHONE_LOCAL):
            raise UIChangedError("phone field not found")
        pregled.fill_verified(first_loc, FIRST_NAME)
        pregled.fill_verified(last_loc, LAST_NAME)
        pregled.fill_verified(street_loc, STREET)
        pregled.fill_verified(self.field(page, "House number"), STREET_NO)
        pregled.fill_verified(self.field(page, "Postal code"), ZIP)
        pregled.shot_field(run, "cyrillic_name", [first_loc, last_loc], True)
        pregled.shot_field(run, "cyrillic_address", street_loc, True)
        city_ok = self.pick_city(page, "Београд")
        city_loc = page.locator(
            "input[aria-label^='City Select']").first
        country_loc = page.locator("input.countryRegion__input").first
        if isinstance(country, tuple):
            country = country[0]
        city_verdict = pregled.shot_city_country(
            run, city_loc, "yes" if city_ok else "no",
            city_reason=None if city_ok else "list",
            country=("no", country_loc, "list") if country == "no"
                    else ("yes", country_loc, None))
        run.notes.append(
            "град: листа 'НАЗИВ/LATINICA број', претрага ћирилицом "
            + ("ради" if city_ok else "НЕ ради"))
        page.get_by_role("button", name="Save").first.click()
        page.wait_for_timeout(6000)
        errors = self.real_errors(page)
        body = page.evaluate("() => document.body.innerText")
        name_ok = not errors and FIRST_NAME in body
        address_ok = not errors and STREET in body
        run.notes.append("валидација после чувања: "
                         + (repr(errors) if errors else "(нема грешака)"))
        run.notes.append(f"сачувана адреса приказује ћирилично име: {name_ok}")
        run.notes.append(f"сачувана адреса приказује ћириличну улицу: "
                         f"{address_ok}")
        if not name_ok:
            pregled.shot_field(run, "cyrillic_name", [first_loc, last_loc],
                               False,
                               problem=pregled.validation_problem("name"))
        if not address_ok:
            pregled.shot_field(run, "cyrillic_address", street_loc, False,
                               problem=pregled.validation_problem("address"))

        # keep the account tidy: drop the Latin control address
        page.goto(f"{self.BASE_URL}/rs-en/address.html",
                  wait_until="domcontentloaded")
        page.wait_for_timeout(7000)
        if page.get_by_text("Delete", exact=True).count() > 1 or                 NAME_LATIN in page.evaluate("() => document.body.innerText"):
            while NAME_LATIN in page.evaluate(
                    "() => document.body.innerText"):
                page.get_by_text("Delete", exact=True).first.click()
                page.wait_for_timeout(2500)
                page.get_by_role(
                    "button", name=re.compile("^delete$", re.I)) \
                    .last.click(timeout=8000)
                page.wait_for_timeout(3000)
            run.notes.append("обрисана латинична контролна адреса")

        run.notes.append("заустављено у адресару - наруџба НИЈЕ послата")
        checks = {
            "name": "yes" if name_ok else "no",
            "address": "yes" if address_ok else "no",
            "city name": city_verdict,
        }
        for key, ok in checks.items():
            run.notes.append(f"поље '{key}': "
                             + ("прихваћено" if ok == "yes" else "ОДБИЈЕНО"))
        return checks


if __name__ == "__main__":
    pregled.main([Temu()])
