"""Automation for www.maxi.rs (see pregled.py for the shared library).

Account flow - maxi.rs (Delhaize Serbia webshop) has no guest checkout and
the delivery address lives in the account address book, so the flow signs in
at the SSO form (#j_username accepts email OR phone; the account registered
with the dedicated phone number, email login is rejected) and then edits the
saved address at /my-account/addressbook ("Izmeniti" -> "Izmeni adresu").

Two-step address form: (1) "Izmenite adresu" details modal with free-text
Ime/Prezime; (2) the "Izmeni adresu" picker with free-text Ulica/Broj and
predefined Latin-only Grad/Opština selects, so a Cyrillic city can never be
entered (list problem). A Cyrillic street is accepted and saved, but since
the geocoder cannot auto-locate it the site asks for a one-time map-pin
confirmation (click in the .gm-style map, then "Nastavi" x2 and "Potvrdi").
Verdicts come from the inline validation after saving. The Latin control
re-saves the persona's Latin name first so a later Cyrillic rejection would
be provably script-specific. Stops before the delivery-slot booking - the
order is never placed.

Run:  DISPLAY=:0 .venv/bin/python src/maxi.py
"""

import pregled
from pregled import FIRST_NAME, LAST_NAME, NAME_LATIN, UIChangedError


class Maxi(pregled.ChromeSessionFlow):
    SITE = {"name": "Maxi", "category": "shopping", "url": "maxi.rs"}
    STORE_NAME = "maxi"
    BASE_URL = "https://www.maxi.rs"

    def login(self, page, run):
        page.goto(f"{self.BASE_URL}/start-sso?redirect_uri=%2F"
                  "&registration_uri=%2Freg%2Faddress&lastViewedPage=%2F",
                  wait_until="domcontentloaded")
        page.wait_for_timeout(7000)
        if not page.locator("#j_username:visible").count():
            run.notes.append("сесија је већ пријављена (прескочена пријава)")
            return
        acc = pregled.account_for("maxi.rs")
        # the field says "Email adresa ili broj telefona"; the account was
        # registered with the dedicated phone number and email login is
        # rejected ("Korisničko ime ili lozinka nisu tačni")
        user = acc.get("phone") or acc["username"]
        pregled.fill_verified(page.locator("#j_username"), user)
        pregled.fill_verified(page.locator("#current-password"),
                              acc["password"])
        page.get_by_role("button", name="Prijavite se").click()
        page.wait_for_timeout(9000)
        if "/login" in page.url or page.get_by_text(
                "nisu tačni", exact=False).count():
            raise UIChangedError("maxi.rs login failed (wrong credentials?)")
        run.notes.append("пријава бројем телефона успешна")

    def open_address_modals(self, page, run):
        page.goto(f"{self.BASE_URL}/my-account/addressbook",
                  wait_until="domcontentloaded")
        page.wait_for_timeout(8000)
        pregled.accept_cookies(page)
        page.wait_for_timeout(1000)
        page.get_by_text("Izmeniti", exact=True).first.click()
        page.wait_for_timeout(4000)

    def open_street_picker(self, page):
        page.get_by_text("Izmeni adresu", exact=True).first.click()
        page.wait_for_timeout(4000)
        if not page.locator("#streetName:visible").count():
            raise UIChangedError("street picker #streetName not opened")

    def save_details(self, page, first, last, run, label):
        page.locator("#firstName").fill("")
        pregled.fill_verified(page.locator("#firstName"), first)
        page.locator("#lastName").fill("")
        pregled.fill_verified(page.locator("#lastName"), last)
        page.get_by_role("button", name="Potvrdi", exact=True).click()
        page.wait_for_timeout(5000)
        errors = pregled.field_errors(page)
        run.notes.append(f"валидација ({label}): "
                         + (repr(errors) if errors else "(нема грешака)"))
        if errors:
            page.keyboard.press("Escape")
            page.wait_for_timeout(1500)
            return False
        # modal closes on success; reopen for the next step
        self.open_address_modals(page, run)
        return True

    def run(self, run):
        page = run.page
        page.wait_for_timeout(3000)
        self.login(page, run)

        # --- Latin control: persona's Latin name must be accepted --------
        self.open_address_modals(page, run)
        first_lat, last_lat = NAME_LATIN.split(" ", 1)
        if not self.save_details(page, first_lat, last_lat, run,
                                 "контрола латиницом"):
            raise UIChangedError("control check failed: Latin name rejected")
        run.notes.append("контролна провера: латинично име прихваћено")

        # --- Cyrillic name ------------------------------------------------
        name_loc = [page.locator("#firstName"), page.locator("#lastName")]
        pregled.fill_verified(page.locator("#firstName"), FIRST_NAME)
        pregled.fill_verified(page.locator("#lastName"), LAST_NAME)
        pregled.shot_field(run, "cyrillic_name", name_loc, True)
        page.get_by_role("button", name="Potvrdi", exact=True).click()
        page.wait_for_timeout(5000)
        errors = pregled.field_errors(page)
        name_ok = not errors
        run.notes.append("ћирилично име: "
                         + ("прихваћено" if name_ok else f"ОДБИЈЕНО {errors!r}"))
        if not name_ok:
            pregled.shot_field(run, "cyrillic_name", name_loc, False,
                               problem=pregled.validation_problem("name"))
            page.keyboard.press("Escape")
            page.wait_for_timeout(1500)

        # --- Cyrillic street (free text) + city (Latin-only lists) --------
        self.open_address_modals(page, run)
        self.open_street_picker(page)
        pregled.fill_verified(page.locator("#streetName"), pregled.STREET)
        page.locator("#houseNumber").fill("")
        pregled.fill_verified(page.locator("#houseNumber"), pregled.STREET_NO)
        pregled.shot_field(run, "cyrillic_address",
                           page.locator("#streetName"), True)
        grad_loc = page.locator("#regionCode")
        opstina_loc = page.locator("#town")
        city_verdict = pregled.shot_city_country(
            run, [grad_loc, opstina_loc], False, city_reason="list")
        page.get_by_role("button", name="Nastavi", exact=True).click()
        page.wait_for_timeout(4000)
        # confirm step ("Adresa uneta sa tvoje strane") shows an INFO banner
        # ("Za garanciju ispravne dostave...") - it is not a validation
        # error; proceed to the map-pin confirmation
        run.notes.append("потврда адресе: ћирилична адреса се не геокодира "
                         "аутоматски, захтева се пин на мапи (једнократно)")
        page.get_by_role("button", name="Nastavi", exact=True).click()
        page.wait_for_timeout(4000)
        map_canvas = page.locator(".gm-style").first
        if map_canvas.count():
            box = map_canvas.bounding_box()
            page.mouse.click(box["x"] + box["width"] / 2,
                             box["y"] + box["height"] / 2)
            page.wait_for_timeout(3000)
        nastavi = page.get_by_role("button", name="Nastavi", exact=True)
        if nastavi.is_enabled():
            nastavi.click()
            page.wait_for_timeout(5000)
        page.get_by_role("button", name="Potvrdi", exact=True).click()
        page.wait_for_timeout(5000)
        errors = pregled.field_errors(page)
        address_ok = not errors
        run.notes.append("валидација после чувања ћириличне адресе: "
                         + (repr(errors) if errors else "(нема грешака)"))
        if address_ok:
            # server-side proof: the saved address card shows the street in
            # Cyrillic
            page.goto(f"{self.BASE_URL}/my-account/addressbook",
                      wait_until="domcontentloaded")
            page.wait_for_timeout(7000)
            body = page.evaluate("() => document.body.innerText")
            address_ok = pregled.STREET in body
            run.notes.append("сачувана адреса приказује ћириличну улицу: "
                             + ("да" if address_ok else "НЕ"))
        if not address_ok:
            pregled.shot_field(run, "cyrillic_address",
                               page.locator("#streetName"), False,
                               problem=pregled.validation_problem("address"))

        # --- checkout note field (Cyrillic text) --------------------------
        page.goto(f"{self.BASE_URL}/checkout", wait_until="domcontentloaded")
        page.wait_for_timeout(9000)
        pregled.accept_cookies(page)
        dodati = page.get_by_text("Dodati", exact=True)
        if dodati.count():
            dodati.first.click()
            page.wait_for_timeout(2000)
            ta = page.locator("textarea:visible").first
            if ta.count():
                ta.fill("Тест напомена на ћирилици")
                page.wait_for_timeout(500)
                run.shot("checkout_note_field", scroll_to=ta, highlight=ta,
                         tone="yes")
                run.notes.append("поље за напомену при наруџби: унос ћирилице "
                                 "могућ (поље за слободан текст)")
            else:
                run.notes.append("поље за напомену: textarea није пронађена")
        else:
            run.notes.append("поље за напомену: дугме 'Dodati' није пронађено")

        run.notes.append("заустављено пре избора термина доставе - "
                         "наруџба НИЈЕ послата")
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
    pregled.main([Maxi()])
