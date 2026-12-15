"""Automation for www.shoppster.rs (see pregled.py for the shared library).

Walks: product -> cart -> "Naruči" -> the site forces login
(/login?forced=true) and offers no reachable web registration form, so the
flow aborts with UIChangedError - no reliable Cyrillic verdict is possible
without an account.

Run:  .venv/bin/python src/shoppster.py
"""

import pregled
from pregled import UIChangedError


class Shoppster:
    SITE = {"name": "Shoppster", "category": "shopping", "url": "shoppster.rs"}
    STORE_NAME = "shoppster"
    BASE_URL = "https://www.shoppster.rs"
    HEADED = True
    LOCALE = "sr-Latn"
    UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
          "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

    def find_product_url(self, page):
        page.goto(self.BASE_URL, wait_until="domcontentloaded")
        page.wait_for_timeout(5000)
        pregled.js_click(page, r"^prihvati$")
        page.wait_for_timeout(800)
        href = page.evaluate(
            """() => { const a = Array.from(document.querySelectorAll(
                 'a[href^="/p/"]')).find(a => a.offsetParent);
               return a ? a.getAttribute('href') : null; }""")
        if not href:
            raise UIChangedError("no product links found on homepage")
        return self.BASE_URL + href

    def run(self, run):
        page = run.page
        product_url = self.find_product_url(page)
        run.notes.append(f"коришћен производ: {product_url}")
        page.goto(product_url, wait_until="domcontentloaded")
        page.wait_for_timeout(5000)
        pregled.js_click(page, r"^prihvati$")
        page.wait_for_timeout(600)
        if not pregled.js_click(page, "dodaj u korpu"):
            raise UIChangedError("'Dodaj u korpu' button not found")
        page.wait_for_timeout(3000)
        pregled.js_click(page, r"^×$")  # giveaway / option modal
        page.wait_for_timeout(600)
        page.goto(f"{self.BASE_URL}/cart", wait_until="domcontentloaded")
        page.wait_for_timeout(5000)
        body = page.inner_text("body").lower()
        if "naruči" not in body:
            raise UIChangedError("cart page shows no order button")
        run.notes.append("корпа попуњена; покушан прелаз на наруџбу")
        pregled.js_click(page, "^naruči$")
        page.wait_for_timeout(6000)
        if "forced=true" in page.url or "/login" in page.url:
            raise UIChangedError(
                "наручивање захтева налог (преусмерење на пријаву); веб "
                "регистрација није доступна без Shoppster Smart апликације - "
                "скор карта се не може поуздано попунити")
        raise UIChangedError(
            f"неочекиван ток после 'Naruči': {page.url}")


if __name__ == "__main__":
    pregled.main([Shoppster()])
