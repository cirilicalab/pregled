"""Interactive Cloudflare session bootstrapper for blocked stores.

Opens real Google Chrome (headed, persistent per-store profile) on the
current DISPLAY one store at a time. If a store passes Cloudflare on its
own, or after the operator solves the CAPTCHA in the open window, the
cleared cookies (Netscape format) and User-Agent are saved to user/import/
so deterministic store flows can reuse the session. Close the Chrome window
(or wait for the timeout) to skip a hard-blocked store with no CAPTCHA.

Run:
  DISPLAY=:0 .venv/bin/python src/manual_challenge.py [store ...]
"""

import sys
import time

from playwright.sync_api import sync_playwright

import pregled

TIMEOUT_S = 180

TARGETS = [
    {"store": "planetasport", "url": "https://www.planetasport.rs",
     "domain": "planetasport.rs"},
    {"store": "lilly", "url": "https://lilly.rs",
     "domain": "lilly.rs"},
    {"store": "lcwaikiki", "url": "https://www.lcwaikiki.rs",
     "domain": "lcwaikiki.rs"},
    {"store": "apotekasrbotrade", "url": "https://apotekasrbotrade.rs",
     "domain": "apotekasrbotrade.rs"},
    {"store": "tehnomanija", "url": "https://www.tehnomanija.rs",
     "domain": "tehnomanija.rs"},
    {"store": "benu", "url": "https://benu.rs",
     "domain": "benu.rs"},
    {"store": "vitapur", "url": "https://vitapur.rs",
     "domain": "vitapur.rs"},
    {"store": "gamecentar", "url": "https://gamecentar.rs",
     "domain": "gamecentar.rs"},
    {"store": "drmax", "url": "https://drmax.rs",
     "domain": "drmax.rs"},
    {"store": "decathlon", "url": "https://www.decathlon.rs",
     "domain": "decathlon.rs"},
]

CHALLENGE_TITLE = ("just a moment", "attention required", "sačekajte trenutak",
                   "verifikacija", "verification", "checking your browser",
                   "hajmo da proverimo", "security check")
CHALLENGE_BODY = ("sorry, you have been blocked", "checking your browser",
                  "obavljanje bezbednosne verifikacije",
                  "hajmo da proverimo da li ste čovek",
                  "verify you are human", "sačekajte trenutak",
                  "cf-chl-", "potvrdite da niste robot")


def page_state(page):
    """Return (state, detail): 'cleared', 'hard_block', or 'challenge'."""
    try:
        title = (page.title() or "").strip().lower()
        body = page.inner_text("body", timeout=3000).strip().lower()
    except Exception:
        return "loading", ""
    if any(m in title for m in CHALLENGE_TITLE) or \
            any(m in body for m in CHALLENGE_BODY):
        has_widget = any("challenges.cloudflare.com" in (f.url or "")
                         for f in page.frames)
        if "sorry, you have been blocked" in body and not has_widget:
            return "hard_block", title
        return "challenge", title
    if len(body) > 300:
        return "cleared", title
    return "loading", title


def save_session(context, page, target):
    shots = pregled.OUT_ROOT / target["store"] / "screenshots"
    shots.mkdir(parents=True, exist_ok=True)
    pregled.accept_cookies(page)
    page.wait_for_timeout(1000)
    n = pregled.export_cookies(
        context, page, target["domain"],
        pregled.IMPORT_DIR / f"{target['store']}_cookies.txt",
        pregled.IMPORT_DIR / f"{target['store']}_ua.txt")
    page.screenshot(path=str(shots / "manual_cleared.jpg"), quality=85)
    return n


def run_target(p, target, index, total):
    store = target["store"]
    print(f"\n[{index}/{total}] {store} ({target['url']})", flush=True)
    context = p.chromium.launch_persistent_context(
        str(pregled.profile_dir(store)),
        headless=False,
        channel="chrome",
        viewport={"width": 1400, "height": 900},
        locale="sr-Latn",
        args=["--disable-blink-features=AutomationControlled"])
    try:
        page = context.pages[0] if context.pages else context.new_page()
        try:
            page.goto(target["url"], wait_until="domcontentloaded",
                      timeout=45000)
        except Exception as e:
            print(f"[{store}] navigation warning: {e}", flush=True)
        page.wait_for_timeout(8000)
        state, title = page_state(page)
        if state == "cleared":
            n = save_session(context, page, target)
            print(f"[{store}] PROŠAO BEZ CAPTCHA-e ({n} колачића) -> {page.url}",
                  flush=True)
            return "cleared_auto", n

        print("=" * 72, flush=True)
        print(f"[{store}] РЕШИТЕ CLOUDFLARE ПРОВЕРУ У CHROME ПРОЗОРУ.", flush=True)
        if state == "hard_block":
            print(f"[{store}] Напомена: 'Sorry, you have been blocked' без "
                  f"CAPTCHA форме.", flush=True)
        print(f"[{store}] Чекам до {TIMEOUT_S} сек. Затворите прозор за прескок.",
              flush=True)
        print("=" * 72, flush=True)
        page.bring_to_front()
        deadline = time.monotonic() + TIMEOUT_S
        while time.monotonic() < deadline:
            if page.is_closed():
                print(f"[{store}] прескочено (прозор затворен)", flush=True)
                return "skipped", 0
            state, title = page_state(page)
            if state == "cleared":
                page.wait_for_timeout(1500)
                state, title = page_state(page)
                if state == "cleared":
                    n = save_session(context, page, target)
                    print(f"[{store}] ПОТВРДА ПРИХВАЋЕНА ({n} колачића) -> "
                          f"{page.url}", flush=True)
                    return "cleared_manual", n
            page.wait_for_timeout(2000)
        shots = pregled.OUT_ROOT / store / "screenshots"
        shots.mkdir(parents=True, exist_ok=True)
        try:
            page.screenshot(path=str(shots / "blocked.jpg"), quality=85)
        except Exception:
            pass
        print(f"[{store}] истекло време ({TIMEOUT_S} сек)", flush=True)
        return "timeout", 0
    finally:
        try:
            context.close()
        except Exception:
            pass


def main():
    requested = sys.argv[1:]
    targets = ([t for t in TARGETS if t["store"] in requested]
               if requested else TARGETS)
    results = []
    with sync_playwright() as p:
        for i, target in enumerate(targets, 1):
            status, n = run_target(p, target, i, len(targets))
            results.append((target["store"], status, n))
    print("\n" + "=" * 72, flush=True)
    print("РЕЗИМЕ:", flush=True)
    for store, status, n in results:
        print(f"  {store:20} {status:15} cookies={n}", flush=True)


if __name__ == "__main__":
    main()
