"""Build www-resources/drzave.json from Serbian Wikipedia:
- "Списак суверених држава" (193 UN members + 2 UN observers: Ватикан, Палестина)
- "ISO 3166-1" (alpha-2 country codes)
Kosovo (XK) and Taiwan (TW) are excluded. Regional countries come first.

Run:  .venv/bin/python src/build_countries.py
"""

import json
import re
import urllib.parse
import urllib.request
from pathlib import Path

from build_cities import to_latin

ROOT = Path(__file__).resolve().parent.parent
OUT_PATH = ROOT / "www-resources" / "drzave.json"
USER_AGENT = "PregledBot/1.0 (https://pregled.cirilicalab.org)"

EXCLUDED_CODES = {"XK", "TW"}

# Regional countries prioritized at the top of the checkout dropdown.
REGION_CODES = ["RS", "BA", "ME", "MK", "HR", "SI", "AL", "HU", "RO", "BG"]

# Spelling differences between "Списак суверених држава" and "ISO 3166-1".
COUNTRY_NAME_ALIASES = {
    "bahame": "bahami",
    "gvajana": "gijana",
    "severna makedonija": "makedonija",
    "portugalija": "portugal",
    "sao tome i prinsipe": "sao tome i principe",
    "solomonska ostrva": "solomonova ostrva",
    "sent kits i nevis": "sveti kits i nevis",
    "esvatini": "svazilend",
    "republika kongo": "kongo",
}


def fetch_wikitext(title):
    url = ("https://sr.wikipedia.org/w/index.php?title="
           + urllib.parse.quote(title.replace(" ", "_")) + "&action=raw")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read().decode("utf-8")


def parse_iso_map(raw):
    lat_to_code = {}
    for chunk in raw.split("\n|-"):
        code_match = re.search(r"ISO 3166-2:([A-Z]{2})", chunk)
        if not code_match:
            continue
        line = next((l for l in chunk.splitlines() if "ISO 3166-2:" in l), "")
        left = line.split("||-{")[0].lstrip("|").strip()
        name_match = re.search(r"\[\[([^\]|]+)(?:\|([^\]]+))?\]\]", left)
        if not name_match:
            continue
        latin = (name_match.group(2) or name_match.group(1)).strip()
        latin = re.sub(r"\s*\([^)]*\)$", "", latin).strip()
        lat_to_code[latin.lower()] = code_match.group(1)
    return lat_to_code


def parse_sovereign_names(raw):
    un_table = (raw.split("=== Чланице Уједињених нација ===")[1]
                .split("{|")[1].split("\n|}")[0])
    names = []
    for chunk in un_table.split("\n|-"):
        if '!scope="row"' not in chunk:
            continue
        line = next((l for l in chunk.splitlines()
                     if re.search(r"\{\{(?:застава|беззаставе|зас)\|", l)), "")
        match = re.search(r"\{\{(?:застава|беззаставе|зас)\|([^}|]+)(?:\|[^}]*)?\}\}", line)
        if match:
            names.append(match.group(1).strip())
    obs_section = (raw.split("=== Посматрачи у Уједињеним нацијама ===")[1]
                   .split("=== Делимично")[0])
    names.extend(m.group(1).strip() for m in re.finditer(
        r"\{\{(?:застава|беззаставе|зас)\|([^}|]+)(?:\|[^}]*)?\}\}", obs_section))
    return names


def main():
    lat_to_code = parse_iso_map(fetch_wikitext("ISO 3166-1"))
    cyr_names = parse_sovereign_names(fetch_wikitext("Списак суверених држава"))

    countries = {}
    unmatched = []
    for cyr in cyr_names:
        key = to_latin(cyr).lower()
        code = lat_to_code.get(key) or lat_to_code.get(COUNTRY_NAME_ALIASES.get(key, ""))
        if not code:
            unmatched.append(cyr)
            continue
        if code in EXCLUDED_CODES:
            continue
        countries[code] = {"code": code, "naziv": cyr, "name": to_latin(cyr)}
    if unmatched or len(countries) != 195:
        raise RuntimeError(f"Country mapping incomplete: {len(countries)} mapped, "
                           f"unmatched={unmatched}")

    ordered = []
    for code in REGION_CODES:
        if code not in countries:
            raise RuntimeError(f"Missing regional country {code}")
        ordered.append({**countries.pop(code), "region": True})
    for code in sorted(countries, key=lambda c: countries[c]["naziv"]):
        ordered.append({**countries[code], "region": False})

    OUT_PATH.write_text(
        json.dumps(ordered, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"countries written: {OUT_PATH} ({len(ordered)} countries, "
          f"{len(REGION_CODES)} regional)")


if __name__ == "__main__":
    main()
