"""Automation for www.lilly.rs (see pregled.py for the shared library).

Lilly passes Cloudflare in a persistent real-Chrome session (user/import/)
and allows adding products to the cart, but guest checkout is disabled:
the checkout button dispatches 'toggle-authentication' on the Alpine
component 'initAuthenticationAndCustomerLogin' (forceAuthentication=true),
whose modal states "Da biste izvršili kupovinu, potrebno je kreirati
korisnički nalog". The flow verifies this account wall and aborts with
UIChangedError - no reliable Cyrillic score card is possible without an
account.

Run:  DISPLAY=:0 .venv/bin/python src/lilly.py
"""

import pregled
from pregled import UIChangedError


class Lilly(pregled.ChromeSessionFlow):
    SITE = {"name": "Lilly", "category": "shopping", "url": "lilly.rs"}
    STORE_NAME = "lilly"
    BASE_URL = "https://www.lilly.rs"

    def run(self, run):
        page = run.page
        page.wait_for_timeout(4000)
        page.goto(f"{self.BASE_URL}/zdravlje/sportska-ishrana/proteinski-barovi",
                  wait_until="domcontentloaded")
        page.wait_for_timeout(5000)
        pregled.accept_cookies(page)
        add = page.get_by_text("Dodaj u korpu", exact=True).first
        if not add.count():
            raise UIChangedError("no 'Dodaj u korpu' button found on category")
        add.scroll_into_view_if_needed()
        add.click()
        page.wait_for_timeout(4000)
        page.goto(f"{self.BASE_URL}/checkout/cart/", wait_until="domcontentloaded")
        page.wait_for_timeout(5000)
        co = page.locator("#checkout-link-button:visible").first
        if not co.count():
            raise UIChangedError("checkout button '#checkout-link-button' not found")
        page.evaluate("""() => {
          const el = document.querySelector(
            '[x-data="initAuthenticationAndCustomerLogin"]');
          if (el && el._x_dataStack) el._x_dataStack[0].open = true;
        }""")
        page.wait_for_timeout(1500)
        body = page.inner_text("body")
        if "potrebno je kreirati korisnički nalog" in body or \
                "forceAuthentication" in co.get_attribute("@click.prevent.stop"):
            raise UIChangedError(
                "lilly.rs захтева налог - гост наруџба није дозвољена "
                "('Da biste izvršili kupovinu, potrebno je kreirati korisnički "
                "nalog'); скор карта се не може попунити без налога")
        raise UIChangedError("unexpected Lilly checkout behavior")


if __name__ == "__main__":
    pregled.main([Lilly()])
