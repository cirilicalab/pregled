"""Automation for www.decathlon.rs (see pregled.py for the shared library).

Decathlon passes Cloudflare in a persistent real-Chrome session
(user/import/) and allows adding products to the cart (pick size from
select[name='size-selector'] -> 'Dodajte u korpu'), but "Potvrdi moju korpu"
redirects to Decathlon SSO (login.decathlon.net/#/sign-in) with no guest
checkout option ("Nemate Decathlon nalog? Kreirajte nalog"). The flow
verifies this account wall and aborts with UIChangedError.

Run:  DISPLAY=:0 .venv/bin/python src/decathlon.py
"""

import pregled
from pregled import UIChangedError


class Decathlon(pregled.ChromeSessionFlow):
    SITE = {"name": "Decathlon", "category": "shopping", "url": "decathlon.rs"}
    STORE_NAME = "decathlon"
    BASE_URL = "https://www.decathlon.rs"

    def run(self, run):
        page = run.page
        page.wait_for_timeout(4000)
        page.goto(f"{self.BASE_URL}/p/312360-25993-muski-flis-za-planinarenje-mh100.html",
                  wait_until="domcontentloaded")
        page.wait_for_timeout(5000)
        pregled.accept_cookies(page)
        size = page.locator("select[name='size-selector']")
        if not size.count():
            raise UIChangedError("size selector not found on Decathlon product")
        size.select_option(index=1)
        page.wait_for_timeout(1200)
        add = page.locator("button.js-add-to-cart-btn:visible").first
        add.click()
        page.wait_for_timeout(5000)
        page.goto(f"{self.BASE_URL}/cart", wait_until="domcontentloaded")
        page.wait_for_timeout(5000)
        btn = page.get_by_text("Potvrdi moju korpu", exact=False).first
        if not btn.count():
            raise UIChangedError("cart is empty or 'Potvrdi moju korpu' not found")
        btn.click()
        page.wait_for_timeout(8000)
        body = page.inner_text("body")
        if "login.decathlon" in page.url or "Nemate Decathlon nalog" in body:
            raise UIChangedError(
                "decathlon.rs захтева налог - након корпе следи Decathlon SSO "
                "пријава (login.decathlon.net) без опције гост наруџбе; скор "
                "карта се не може попунити без налога")
        raise UIChangedError(f"unexpected Decathlon checkout redirect: {page.url}")


if __name__ == "__main__":
    pregled.main([Decathlon()])
