"""Automation for www.temu.com (see pregled.py for the shared library).

temu.com blocks this automation at the doorstep: the homepage redirects to
an anti-bot verification page (bgn_verification.html) that requires
interactive solving, which we must not bypass. The flow therefore aborts
with UIChangedError - no reliable result is possible.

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
    UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
          "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

    def run(self, run):
        page = run.page
        page.goto(self.BASE_URL, wait_until="domcontentloaded")
        page.wait_for_timeout(10000)
        if "verification" in page.url or "login.html" in page.url or \
                "verify" in page.inner_text("body")[:2000].lower():
            raise UIChangedError(
                "temu.com одбија аутоматизовани приступ (преусмерење на "
                "верификацију/пријаву) - скор карта се не може поуздано "
                "попунити")
        raise UIChangedError(
            f"неочекиван ток на почетној страни: {page.url}")


if __name__ == "__main__":
    pregled.main([Temu()])
