"""Automation for www.aliexpress.com (see pregled.py for the shared lib).

Walks: product page -> "Add to cart" -> cart. AliExpress keeps a guest
cart only ephemerally: by the time the cart/checkout loads, the item is
gone ("Your cart is empty") and the checkout asks to sign in. Without an
account no order flow is reachable, so the flow aborts with UIChangedError.

Run:  .venv/bin/python src/aliexpress.py
"""

import pregled
from pregled import UIChangedError


class Aliexpress:
    SITE = {"name": "AliExpress", "category": "shopping",
            "url": "aliexpress.com"}
    STORE_NAME = "aliexpress"
    BASE_URL = "https://www.aliexpress.com"
    HEADED = True
    LOCALE = "sr-Latn"
    UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
          "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

    def run(self, run):
        page = run.page
        page.goto(f"{self.BASE_URL}/af/mi%C5%A1.html",
                  wait_until="domcontentloaded")
        page.wait_for_timeout(9000)
        href = page.evaluate(
            """() => { const a = document.querySelector(
                 'a[href*="/item/"]');
               return a ? a.getAttribute('href').split('?')[0] : null; }""")
        if not href:
            raise UIChangedError("no product links found on search results")
        if href.startswith("//"):
            href = "https:" + href
        run.notes.append(f"коришћен производ: {href}")
        page.goto(href, wait_until="domcontentloaded")
        page.wait_for_timeout(9000)
        if not pregled.js_click(page, "add to cart"):
            raise UIChangedError("'Add to cart' button not found")
        page.wait_for_timeout(5000)
        run.notes.append("производ додат у корпу; отварање корпе")
        page.goto(f"{self.BASE_URL}/p/shoppingcart/index.html",
                  wait_until="domcontentloaded")
        page.wait_for_timeout(9000)
        body = page.inner_text("body").lower()
        if "your cart is empty" in body or "cart (1)" not in body:
            raise UIChangedError(
                "корпа госта се не чува (Your cart is empty) - наруџба на "
                "AliExpress-у захтева пријаву; без налога скор карта се не "
                "може поуздано попунити")
        pregled.js_click(page, "^select all items$")
        page.wait_for_timeout(1500)
        pregled.js_click(page, "^checkout$")
        page.wait_for_timeout(10000)
        if "login" in page.url or "sign in" in page.inner_text("body")[:500].lower():
            raise UIChangedError(
                "checkout захтева пријаву (Sign in) - скор карта се не може "
                "поуздано попунити без налога")
        raise UIChangedError(
            f"неочекиван ток после checkout: {page.url}")


if __name__ == "__main__":
    pregled.main([Aliexpress()])
