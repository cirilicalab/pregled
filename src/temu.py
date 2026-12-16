"""Automation for www.temu.com (see pregled.py for the shared library).

temu.com loads its homepage in real Chrome, but opening any product redirects
to login.html ("Prijava") - an account is required before a guest cart or
checkout form can be reached. The flow verifies the homepage and the product
redirect, then aborts with UIChangedError - no reliable result is possible
without an account.

Run:  .venv/bin/python src/temu.py
"""

import pregled
from pregled import UIChangedError


class Temu:
    SITE = {"name": "Temu", "category": "shopping", "url": "temu.com"}
    STORE_NAME = "temu"
    BASE_URL = "https://www.temu.com"
    HEADED = True
    LOCALE = "sr-Latn"

    def run(self, run):
        page = run.page
        page.wait_for_timeout(5000)
        if "verification" in page.url or "bgn_verification" in page.url:
            raise UIChangedError(
                "temu.com одбија аутоматизовани приступ (bgn_verification)")
        href = page.evaluate("""() => {
          const a = Array.from(document.querySelectorAll(
            'a[href*="-g-"], a[href*="goods_id"], a[href*="/g-"]'))
            .find(a => a.offsetParent);
          return a ? a.href : null;
        }""")
        if not href:
            raise UIChangedError("no product links found on temu.com homepage")
        page.goto(href, wait_until="domcontentloaded")
        page.wait_for_timeout(5000)
        if "login.html" in page.url or "Prijava" in page.title():
            raise UIChangedError(
                "temu.com захтева налог - отварање производа преусмерава на "
                "Prijava (login.html); гост наруџба није доступна")
        raise UIChangedError(
            f"неочекиван ток на страници производа: {page.url}")


if __name__ == "__main__":
    pregled.main([Temu()])
