"""Build www-resources/gradovi-srbija.json from Serbian sources:
1. Serbian Wikipedia "Списак поштанских бројева у Србији" (active Pošta Srbije
   post offices, including the 38xxx offices in Kosovo and Metohija).
2. Serbian Wikipedia articles for all 29 municipalities in Kosovo and Metohija
   (Косово и Метохија -> Административна подела) and their settlement lists,
   using each settlement's поштански_код infobox value or its municipal seat's
   code (blank seat infoboxes filled from Wikidata P281).
3. Main urban delivery codes used by online checkouts (Belgrade, Novi Sad).

Run:  .venv/bin/python src/build_cities.py
"""

import json
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT_PATH = ROOT / "www-resources" / "gradovi-srbija.json"
WIKI_TITLE = "Списак_поштанских_бројева_у_Србији"
USER_AGENT = "PregledBot/1.0 (https://pregled.cirilicalab.org)"

# Main urban delivery codes used by online stores alongside main post offices
# (Wikipedia municipality infoboxes and scanned checkout forms).
URBAN_CODES = [
    ("Нови Београд", "11070", "Београд"),
    ("Земун", "11080", "Београд"),
    ("Вождовац", "11010", "Београд"),
    ("Чукарица", "11030", "Београд"),
    ("Звездара", "11050", "Београд"),
    ("Палилула", "11060", "Београд"),
    ("Раковица", "11090", "Београд"),
    ("Стари град", "11000", "Београд"),
    ("Савски венац", "11000", "Београд"),
    ("Нови Сад", "21000", "Нови Сад"),
]

NAME_FIXES = {
    "Јасикoвица": "Јасиковица",
    "Келебија гран. прелаз": "Келебија гранични прелаз",
}

# Standard city delivery codes used by couriers and online stores instead of
# the central post-office code (x101 / x210) listed on Wikipedia.
CITY_ZIP_OVERRIDES = {
    "Сомбор": "25000",
    "Зрењанин": "23000",
    "Чачак": "32000",
    "Ниш": "18000",
    "Врање": "17500",
    "Бор": "19200",
    "Нови Сад": "21000",
}

# (sr.wikipedia article, municipality, municipal seat postal code)
KIM_MUNICIPALITIES = [
    ("Град Приштина", "Приштина", "10000"),
    ("Општина Подујево", "Подујево", "11000"),
    ("Општина Обилић", "Обилић", "15000"),
    ("Општина Косово Поље", "Косово Поље", "12000"),
    ("Општина Глоговац", "Глоговац", "13000"),
    ("Општина Штимље", "Штимље", "72000"),
    ("Општина Штрпце", "Штрпце", "38236"),
    ("Општина Урошевац", "Урошевац", "70000"),
    ("Општина Качаник", "Качаник", "71000"),
    ("Општина Липљан", "Липљан", "14000"),
    ("Општина Исток", "Исток", "31000"),
    ("Општина Пећ", "Пећ", "30000"),
    ("Општина Клина", "Клина", "32000"),
    ("Општина Дечани", "Дечани", "51000"),
    ("Општина Ђаковица", "Ђаковица", "50000"),
    ("Општина Сува Река", "Сува Река", "23000"),
    ("Општина Ораховац", "Ораховац", "21000"),
    ("Општина Призрен", "Призрен", "20000"),
    ("Општина Гора", "Гора", "22000"),
    ("Општина Вучитрн", "Вучитрн", "42000"),
    ("Општина Звечан", "Звечан", "38227"),
    ("Општина Зубин Поток", "Зубин Поток", "38228"),
    ("Општина Косовска Митровица", "Косовска Митровица", "38220"),
    ("Општина Лепосавић", "Лепосавић", "38218"),
    ("Општина Србица", "Србица", "41000"),
    ("Општина Витина", "Витина", "61000"),
    ("Општина Гњилане", "Гњилане", "60000"),
    ("Општина Косовска Каменица", "Косовска Каменица", "62000"),
    ("Општина Ново Брдо", "Ново Брдо", "16000"),
]

VALID_KIM_PREFIXES = (
    "10", "11", "12", "13", "14", "15", "16", "20", "21", "22", "23", "24",
    "25", "30", "31", "32", "38", "39", "40", "41", "42", "43", "50", "51",
    "60", "61", "62", "70", "71", "72", "73",
)

NON_SETTLEMENT_LINKS = {"Историја Србије", "Србија", "Косово и Метохија", "Гавриловић"}

CYR_TO_LAT = {
    "А": "A", "Б": "B", "В": "V", "Г": "G", "Д": "D", "Ђ": "Đ", "Е": "E",
    "Ж": "Ž", "З": "Z", "И": "I", "Ј": "J", "К": "K", "Л": "L", "Љ": "Lj",
    "М": "M", "Н": "N", "Њ": "Nj", "О": "O", "П": "P", "Р": "R", "С": "S",
    "Т": "T", "Ћ": "Ć", "У": "U", "Ф": "F", "Х": "H", "Ц": "C", "Ч": "Č",
    "Џ": "Dž", "Ш": "Š",
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "ђ": "đ", "е": "e",
    "ж": "ž", "з": "z", "и": "i", "ј": "j", "к": "k", "л": "l", "љ": "lj",
    "м": "m", "н": "n", "њ": "nj", "о": "o", "п": "p", "р": "r", "с": "s",
    "т": "t", "ћ": "ć", "у": "u", "ф": "f", "х": "h", "ц": "c", "ч": "č",
    "џ": "dž", "ш": "š",
}


def to_latin(text):
    return "".join(CYR_TO_LAT.get(ch, ch) for ch in text)


def clean_muni(muni):
    muni = re.sub(r"^(Град|Општина)\s+", "", muni).strip()
    return re.sub(r"\s*\([^)]*\)$", "", muni).strip()


def fetch_wikitext(title=WIKI_TITLE):
    url = ("https://sr.wikipedia.org/w/index.php?title="
           + urllib.parse.quote(title.replace(" ", "_")) + "&action=raw")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read().decode("utf-8")


def parse_postal_table(raw):
    raw_entries = {}
    for table in re.findall(r"\{\|.*?\|\}", raw, re.S):
        for chunk in table.split("|-")[1:]:
            lines = [l for l in chunk.strip().splitlines()
                     if l.startswith("|") and not l.startswith("|}")]
            cells = []
            for line in lines:
                cells.extend(p.strip() for p in re.split(r"\|\|", line[1:]))
            if len(cells) < 2:
                continue
            zip_match = re.search(r"\b(\d{5})\b", cells[1])
            if not zip_match:
                continue
            link = re.search(r"\[\[([^\]|]+)(?:\|([^\]]+))?\]\]", cells[0])
            name = ((link.group(2) or link.group(1)).strip() if link
                    else re.sub(r"<[^>]+>", "", cells[0]).strip())
            mlink = re.search(r"\[\[([^\]|]+)(?:\|([^\]]+))?\]\]", cells[3]) \
                if len(cells) > 3 else None
            muni = ((mlink.group(2) or mlink.group(1)).strip() if mlink
                    else (cells[3] if len(cells) > 3 else ""))
            entries_key = (NAME_FIXES.get(name, name), zip_match.group(1))
            raw_entries[entries_key] = clean_muni(muni)

    entries = {k: v for k, v in raw_entries.items()
               if k[0] not in CITY_ZIP_OVERRIDES}
    for name, zip_code in CITY_ZIP_OVERRIDES.items():
        muni = next((m for (n, _), m in raw_entries.items() if n == name), name)
        entries[(name, zip_code)] = muni
    for name, zip_code, muni in URBAN_CODES:
        entries[(name, zip_code)] = muni
    return entries


def parse_links(text):
    links = []
    for match in re.finditer(r"\[\[([^\]|]+)(?:\|([^\]]+))?\]\]", text):
        target = match.group(1).strip()
        label = (match.group(2) or match.group(1)).strip()
        if target.startswith(("Датотека:", "Слика:", "File:", "Категорија:")):
            continue
        if target.lower().startswith("општина") or "управни округ" in target.lower():
            continue
        if target in NON_SETTLEMENT_LINKS:
            continue
        links.append((target, NAME_FIXES.get(label, label)))
    return links


def fetch_infobox_zips(titles):
    zips = {}
    for i in range(0, len(titles), 40):
        batch = titles[i:i + 40]
        params = {
            "action": "query", "prop": "revisions", "rvprop": "content",
            "rvslots": "main", "redirects": "1", "format": "json",
            "formatversion": "2", "titles": "|".join(batch),
        }
        url = "https://sr.wikipedia.org/w/api.php?" + urllib.parse.urlencode(params)
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        for page in data["query"]["pages"]:
            txt = page.get("revisions", [{}])[0].get("slots", {}).get("main", {}).get("content", "")
            if not txt:
                continue
            m = re.search(r"поштански[_ ](?:код|број)\s*=\s*([^\n|]*)", txt, re.I)
            if not m:
                continue
            found = [z for z in re.findall(r"\b\d{5}\b", m.group(1))
                     if z.startswith(VALID_KIM_PREFIXES)]
            if found:
                zips[page["title"]] = found
        time.sleep(0.1)
    return zips


def fetch_kim_entries():
    municipalities = []
    targets = {}
    for page, muni, fallback_zip in KIM_MUNICIPALITIES:
        raw = fetch_wikitext(page)
        section = re.search(r"^==\s*Насељ[ае][^=\n]*==(.*?)(?=^==[^=]|\Z)",
                            raw, re.S | re.M)
        links = parse_links(section.group(1)) if section else []
        if len(links) < 3:
            for tmpl in re.findall(r"\{\{(Општина [^}|]+)\}\}", raw):
                if "клица" in tmpl.lower():
                    continue
                tlinks = parse_links(fetch_wikitext("Шаблон:" + tmpl))
                if len(tlinks) > len(links):
                    links = tlinks
        if not links:
            raise RuntimeError(f"No KiM settlements parsed for {page}")
        for target, label in links:
            targets[target] = label
        municipalities.append((muni, fallback_zip, links))

    infobox_zips = fetch_infobox_zips(list(targets.keys()))
    entries = {}
    for muni, fallback_zip, links in municipalities:
        for target, label in links:
            codes = (infobox_zips.get(target) or infobox_zips.get(label)
                     or [fallback_zip])
            for zip_code in codes:
                entries[(label, zip_code)] = muni
    return entries


def main():
    entries = parse_postal_table(fetch_wikitext())
    serbia_count = len(entries)
    entries.update(fetch_kim_entries())
    rows = []
    for idx, ((name, zip_code), muni) in enumerate(
            sorted(entries.items(), key=lambda kv: (kv[0][0], kv[0][1])), 1):
        rows.append({
            "id": idx,
            "naziv": name,
            "name": to_latin(name),
            "zip": zip_code,
            "opstina": muni,
        })
    OUT_PATH.write_text(
        json.dumps(rows, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    kim_count = len(rows) - serbia_count
    print(f"cities written: {OUT_PATH} ({len(rows)} entries: "
          f"{serbia_count} from postal table + {kim_count} new KiM)")


if __name__ == "__main__":
    main()
