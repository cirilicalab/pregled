"""Fetch the top N sites from a Ranglista.rs category into sitelist.txt.

Uses only the Python standard library. Stops reading ranking blocks at the
first <h2> ("Najveće promene u poslednjih 30 dana") so the monthly movers
lists are not mixed into the main ranking, and fails with an error if the
page layout no longer yields a contiguous 1..N ranking.

Always-include and always-exclude files (one domain per line, '#' comments
allowed) are applied after scraping: included domains missing from the
ranking are appended, and excluded domains are always removed.

Run:  python3 sitelist/get_sitelist.py [--limit 50]
"""

import argparse
import re
import sys
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

DEFAULT_URL = "https://ranglista.rs/kategorije/e-commerce"
DEFAULT_OUT = Path(__file__).resolve().parent / "sitelist.txt"
DEFAULT_INCLUDE = Path(__file__).resolve().parent / "always_include.txt"
DEFAULT_EXCLUDE = Path(__file__).resolve().parent / "always_exclude.txt"
USER_AGENT = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36")


class RankingParser(HTMLParser):
    """Extract (position, domain) pairs from the main ranking <ul>s."""

    def __init__(self):
        super().__init__()
        self.items = []
        self.done = False
        self.in_list = False
        self.field = None
        self.num = []
        self.domain = []
        self.rank = []

    @staticmethod
    def _cls(attrs):
        return dict(attrs).get("class", "").split()

    def handle_starttag(self, tag, attrs):
        if self.done:
            return
        classes = self._cls(attrs)
        if tag == "h2" and self.items:
            self.done = True
        elif tag == "ul" and "site-list" in classes:
            self.in_list = True
        elif self.in_list and tag == "li" and "site-item" in classes:
            self.num, self.domain, self.rank = [], [], []
            self.field = "item"
        elif self.field is not None and tag == "span":
            if "site-num" in classes:
                self.field = "num"
            elif "site-domain" in classes:
                self.field = "domain"
            elif "site-rank" in classes:
                self.field = "rank"

    def handle_endtag(self, tag):
        if self.done:
            return
        if tag == "ul" and self.in_list:
            self.in_list = False
            self.field = None
        elif tag == "li" and self.field is not None:
            num = "".join(self.num).strip()
            domain = "".join(self.domain).strip()
            rank = "".join(self.rank).strip()
            if num.isdigit() and domain and re.fullmatch(r"[\d.]+", rank):
                self.items.append((int(num), domain))
            self.field = None
        elif tag == "span" and self.field in ("num", "domain", "rank"):
            self.field = "item"

    def handle_data(self, data):
        if self.done or self.field in (None, "item"):
            return
        {"num": self.num, "domain": self.domain,
         "rank": self.rank}[self.field].append(data)


def fetch_ranking(url, limit):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as resp:
        html = resp.read().decode("utf-8", "replace")
    parser = RankingParser()
    parser.feed(html)
    by_pos = {}
    for pos, domain in parser.items:
        by_pos.setdefault(pos, domain)
    positions = sorted(by_pos)
    if len(positions) < limit or positions[:limit] != list(range(1, limit + 1)):
        raise RuntimeError(
            f"expected top {limit} ranked sites on {url}, got positions "
            f"{positions[:5]}... ({len(positions)} total); page layout changed?")
    return [normalize_domain(by_pos[i]) for i in range(1, limit + 1)]


def normalize_domain(value):
    """Normalize a domain ('https://www.Example.rs/path' -> 'example.rs')."""
    d = value.strip().lower()
    d = re.sub(r"^[a-z][a-z0-9+.-]*://", "", d)
    d = d.split("/", 1)[0].split("?", 1)[0].strip(".")
    return d[4:] if d.startswith("www.") else d


def load_domain_list(path):
    """Read domains from a text file (one per line, '#' comments allowed)."""
    path = Path(path)
    if not path.exists():
        return []
    domains = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        dom = normalize_domain(line)
        if dom and dom not in domains:
            domains.append(dom)
    return domains


def apply_overrides(sites, include, exclude):
    """Apply always-include and always-exclude lists to the scraped ranking.

    Scraped sites keep their ranking order; excluded domains are always
    removed (exclusion wins over inclusion); included domains not already
    present are appended in the order they appear in the include file.
    Returns (final_sites, newly_added).
    """
    excluded = {normalize_domain(d) for d in exclude if normalize_domain(d)}
    result = []
    for site in sites:
        dom = normalize_domain(site)
        if dom and dom not in excluded and dom not in result:
            result.append(dom)
    added = []
    for site in include:
        dom = normalize_domain(site)
        if dom and dom not in excluded and dom not in result:
            result.append(dom)
            added.append(dom)
    return result, added


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--url", default=DEFAULT_URL)
    ap.add_argument("--limit", type=int, default=50)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--include", type=Path, default=DEFAULT_INCLUDE,
                    help="domains to always add if missing (default: %(default)s)")
    ap.add_argument("--exclude", type=Path, default=DEFAULT_EXCLUDE,
                    help="domains to always remove (default: %(default)s)")
    args = ap.parse_args()

    try:
        scraped = fetch_ranking(args.url, args.limit)
        include = load_domain_list(args.include)
        exclude = load_domain_list(args.exclude)
        sites, added = apply_overrides(scraped, include, exclude)
        if not sites:
            raise RuntimeError("site list is empty after applying exclusions")
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)

    removed = len(scraped) - len(sites) + len(added)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("\n".join(sites) + "\n", encoding="utf-8")
    print(f"Wrote {len(sites)} sites to {args.out} "
          f"(scraped {len(scraped)}, included +{len(added)}, "
          f"excluded -{removed})")
    if added:
        print("Always included: " + ", ".join(added))


if __name__ == "__main__":
    main()
