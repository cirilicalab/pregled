"""Build www-resources/ulice-srbija.json from Serbian sources:
1. Serbian Wikipedia street lists ("Списак улица …") and street categories
   ("Категорија:Улице …").
2. Pošta Srbije PAK autocomplete (posta.rs) for major cities without a
   Wikipedia street list, queried with common Serbian street-name stems.

Each record links to a settlement from www-resources/gradovi-srbija.json
via city_id and stores both Cyrillic (naziv) and Latin (name) names.

Run:  PYTHONPATH=src .venv/bin/python src/build_streets.py
"""

import json
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path

from build_cities import to_latin

ROOT = Path(__file__).resolve().parent.parent
CITIES_PATH = ROOT / "www-resources" / "gradovi-srbija.json"
OUT_PATH = ROOT / "www-resources" / "ulice-srbija.json"
USER_AGENT = "PregledBot/1.0 (https://pregled.cirilicalab.org)"
POSTA_URL = "https://www.posta.rs/alati/adresa-autocomplete-user-control-data.aspx"
POSTA_REFERER = "https://www.posta.rs/cir/alati/pronadjite-pak.aspx"

# Wikipedia bullet-list articles -> (city naziv, city opstina)
WIKI_BULLET_LISTS = {
    "Списак улица Новог Сада": ("Нови Сад", "Нови Сад"),
    "Списак улица Сомбора": ("Сомбор", "Сомбор"),
    "Списак улица Суботице": ("Суботица", "Суботица"),
    "Списак улица Пожаревца": ("Пожаревац", "Пожаревац"),
    "Списак улица у Сремчици": ("Сремчица", "Чукарица"),
    "Списак улица Савског венца": ("Београд", "Београд"),
    "Списак улица Звездаре": ("Звездара", "Београд"),
    "Списак улица Вождовца": ("Вождовац", "Београд"),
}

# Belgrade municipality label in "Списак улица Београда" -> city in gradovi-srbija.json
BELGRADE_MUNI_CITY = {
    "Стари град": ("Београд", "Београд"),
    "Савски венац": ("Београд", "Београд"),
    "Палилула": ("Београд", "Београд"),
    "Врачар": ("Београд", "Београд"),
    "Гроцка": ("Београд", "Београд"),
    "Нови Београд": ("Нови Београд", "Београд"),
    "Земун": ("Земун", "Београд"),
    "Вождовац": ("Вождовац", "Београд"),
    "Чукарица": ("Чукарица", "Београд"),
    "Звездара": ("Звездара", "Београд"),
    "Раковица": ("Раковица", "Београд"),
    "Барајево": ("Барајево", "Барајево"),
    "Лазаревац": ("Лазаревац", "Лазаревац"),
    "Младеновац": ("Младеновац", "Младеновац"),
    "Обреновац": ("Обреновац", "Обреновац"),
    "Сопот": ("Сопот", "Сопот"),
}

WIKI_TABLE_LISTS = {
    "Списак улица у Панчеву": ("Панчево", "Панчево"),
}

WIKI_CATEGORIES = {
    "Категорија:Улице Сомбора": ("Сомбор", "Сомбор"),
    "Категорија:Улице Врања": ("Врање", "Врање"),
    "Категорија:Улице Приштине": ("Приштина", "Приштина"),
    "Категорија:Улице Новог Пазара": ("Нови Пазар", "Нови Пазар"),
    "Категорија:Улице у Ужицу": ("Ужице", "Ужице"),
    "Категорија:Улице у Шапцу": ("Шабац", "Шабац"),
    "Категорија:Улице у Ваљеву": ("Ваљево", "Ваљево"),
    "Категорија:Улице Смедерева": ("Смедерево", "Смедерево"),
    "Категорија:Улице у Сјеници": ("Сјеница", "Сјеница"),
    "Категорија:Улице у Обреновцу": ("Обреновац", "Обреновац"),
    "Категорија:Улице Младеновца": ("Младеновац", "Младеновац"),
    "Категорија:Улице на Чукарици": ("Чукарица", "Београд"),
    "Категорија:Улице Врачара": ("Београд", "Београд"),
    "Категорија:Улице Гроцке": ("Београд", "Београд"),
    "Категорија:Улице Оџака": ("Нови Сад", "Нови Сад"),
}

# Major cities without a Wikipedia street list -> Pošta Srbije settlement name
POSTA_STREET_CITIES = [
    ("Крагујевац", "Крагујевац"),
    ("Зрењанин", "Зрењанин"),
    ("Чачак", "Чачак"),
    ("Краљево", "Краљево"),
    ("Крушевац", "Крушевац"),
    ("Аранђеловац", "Аранђеловац"),
    ("Лозница", "Лозница"),
    ("Златибор", "Чајетина"),
    ("Кикинда", "Кикинда"),
    ("Сремска Митровица", "Сремска Митровица"),
]

POSTA_QUERY_STEMS = [
    "ул", "ск", "трг", "бул", "пут", "дру", "кеј", "вен", "про", "не", "на",
    "ра", "ре", "ов", "ев", "ин", "ић", "ови", "еви", "ске", "ска", "цар",
    "кне", "вој", "бра", "све", "јов", "мил", "пет", "ник", "але", "сте",
    "вла", "дра", "мир", "рад", "жив", "сто", "душ", "вук", "кар", "лаз",
    "сим", "том", "дан", "ива", "ана", "јел", "зор", "сло", "гаг", "жел",
    "пар", "рев", "омл", "пио", "шко", "црк", "бол", "пош", "жит", "вин",
    "цве", "јуж", "сев", "ист", "зап", "цен", "нов", "ста", "гор", "доњ",
    "сре", "вел", "мал", "дун", "сав", "мор", "дри", "лим", "иба", "тим",
    "бан", "фру", "тем", "бач", "шум", "пла", "јад", "рум", "срп", "југ",
]

ROMAN_NUMERALS = {
    "i", "ii", "iii", "iv", "v", "vi", "vii", "viii", "ix", "x", "xi", "xii",
    "xiii", "xiv", "xv", "xvi", "xvii", "xviii", "xix", "xx",
}
LOWERCASE_WORDS = {
    "и", "у", "на", "за", "од", "до", "под", "над", "код", "без", "према",
    "кроз", "са", "с", "из", "о", "по", "при", "д", "бр", "к", "а",
    "краља", "цара", "деспота", "републике", "ударне", "бригаде", "дивизије",
    "одреда", "слободе", "ослобођења", "победе", "мира", "српске", "српски",
    "југословенске", "народне", "народни", "нови", "нова", "ново", "стари",
    "стара", "старо", "велики", "велика", "велико", "мали", "мала", "мало",
    "горњи", "горња", "доњи", "доња", "средњи", "средња", "јужни", "јужна",
    "северни", "северна", "источни", "источна", "западни", "западна",
    "централни", "централна",
}

POSTA_CACHE_PATH = ROOT / "out" / "_cache" / "posta_streets.json"

CYR_SORT_ALPHABET = "АБВГДЂЕЖЗИЈКЛЉМНЊОПРСТЋУФХЦЧЏШабвгдђежзијклљмнњопрстћуфхцчџш0123456789"
CYR_SORT_MAP = {ch: idx for idx, ch in enumerate(CYR_SORT_ALPHABET)}


def cyr_sort_key(text):
    return [CYR_SORT_MAP.get(ch, 1000 + ord(ch)) for ch in text]


def fetch_wikitext(title):
    url = ("https://sr.wikipedia.org/w/index.php?title="
           + urllib.parse.quote(title.replace(" ", "_")) + "&action=raw")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read().decode("utf-8")


def wiki_api(params):
    url = "https://sr.wikipedia.org/w/api.php?" + urllib.parse.urlencode(
        {**params, "format": "json"})
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def strip_wiki(text):
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    text = re.sub(r"<gallery.*?</gallery>", "", text, flags=re.S)
    text = re.sub(r"\{\{[^{}]*\}\}", "", text)
    text = re.sub(r"\[\[([^\]|]+)\|([^\]]+)\]\]", r"\2", text)
    text = re.sub(r"\[\[([^\]]+)\]\]", r"\1", text)
    text = re.sub(r"<[^>]+>", "", text)
    text = re.sub(r"https?://\S+", "", text)
    return text.replace("'''", "").replace("''", "").strip()


def normalize_street_name(name):
    name = strip_wiki(name)
    name = re.sub(r"\s+", " ", name).strip(" \t\r\n.,;:-")
    name = re.sub(r"^[Уу]лица\s+", "", name)
    name = re.sub(r"\s*\((?i:улица)[^)]*\)\s*$", "", name)
    name = re.sub(r"\s*\((?:Београд|Нови Сад|Ниш|Сомбор|Суботица|Панчево)[^)]*\)\s*$", "", name)
    name = re.sub(r"\s*\([^)]*(?:\d{4}|део|прилаз|назив|од 20|пре 19)[^)]*\)\s*$", "", name)
    if len(name) < 2 or len(name) > 60:
        return None
    if not re.match(r"^[0-9А-Яа-яЂђЈјЉљЊњЋћЏџ\"„(]", name):
        return None
    if " је " in name or any(bad in name for bad in (":", ";", "Ово ", "Свака ", "Погледај", "Напомена")):
        return None
    return name


def to_title_sr(name):
    words = name.lower().split(" ")
    out = []
    for i, word in enumerate(words):
        if word in ROMAN_NUMERALS:
            out.append(word.upper())
        elif i > 0 and word in LOWERCASE_WORDS:
            out.append(word)
        else:
            out.append(word[:1].upper() + word[1:])
    result = " ".join(out)
    result = re.sub(r"([„\"(])([а-яђјљњћџ])", lambda m: m.group(1) + m.group(2).upper(), result)
    result = re.sub(r"\b([0-9]+)\.\s+([а-яђјљњћџ])", lambda m: m.group(1) + ". " + m.group(2).upper(), result)
    return result


def parse_beograd_list(raw):
    raw = re.split(r"\n==\s*(?:Литература|Спољашње везе|Види још|Референце|Напомене)", raw)[0]
    items = []
    for line in raw.splitlines():
        if not re.match(r"^\*\s+", line) or line.startswith("**"):
            continue
        body = line.lstrip("*").strip()
        if " - " not in body:
            continue
        left, right = body.split(" - ", 1)
        muni_match = re.match(r"\s*([А-Яа-яЂђЈјЉљЊњЋћЏџ ]+?)(?:,|$)", right)
        if not muni_match:
            continue
        city_key = BELGRADE_MUNI_CITY.get(muni_match.group(1).strip())
        if not city_key:
            continue
        street = normalize_street_name(left)
        if street:
            items.append((city_key, street))
    return items


def parse_bullet_list(raw):
    raw = re.split(r"\n==\s*(?:Литература|Спољашње везе|Види још|Референце|Напомене)", raw)[0]
    items = []
    for line in raw.splitlines():
        if not re.match(r"^\*\s+", line) or line.startswith("**"):
            continue
        street = normalize_street_name(line.lstrip("*").strip())
        if street:
            items.append(street)
    return items


def parse_table_list(raw, pancevo=False):
    raw = re.split(r"\n==\s*(?:Литература|Спољашње везе|Види још|Референце|Напомене)", raw)[0]
    items = []
    for chunk in raw.split("\n|-"):
        lines = [l for l in chunk.splitlines()
                 if l.startswith("|") and not l.startswith(("|-", "|}", "|+"))]
        if len(lines) < 2:
            continue
        target = next((l for l in lines if "#C80000" in l), None) if pancevo else lines[0]
        if target is None or "colspan" in target or target.strip() in ("||", "|"):
            continue
        cell = target.split("||")[-1] if "||" in target else target.split("|")[-1]
        street = normalize_street_name(cell)
        if street and not re.fullmatch(r"[А-ЯA-Z]", street):
            items.append(street)
    return items


def category_streets(cat):
    titles, cont = [], {}
    while True:
        data = wiki_api({"action": "query", "list": "categorymembers",
                         "cmtitle": cat, "cmlimit": "500", **cont})
        titles.extend(m["title"] for m in data["query"]["categorymembers"] if m["ns"] == 0)
        if "continue" not in data:
            break
        cont = data["continue"]
    items = []
    for title in titles:
        street = normalize_street_name(title)
        if street:
            items.append(street)
    return items


def posta_streets(settlement, cache):
    if settlement in cache:
        return sorted({to_title_sr(n) for n in cache[settlement]}, key=cyr_sort_key)
    found = set()
    for stem in POSTA_QUERY_STEMS:
        payload = urllib.parse.urlencode({
            "tip": "ulica", "lokstranice": "cir",
            "naziv": stem, "naseljeNaziv": settlement.upper(),
        }).encode("utf-8")
        req = urllib.request.Request(POSTA_URL, data=payload, headers={
            "User-Agent": "Mozilla/5.0", "X-Requested-With": "XMLHttpRequest",
            "Referer": POSTA_REFERER,
        })
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
            if raw.startswith("["):
                for row in json.loads(raw):
                    name = row.get("Naziv", "").strip()
                    if name:
                        found.add(to_title_sr(name))
        except Exception as exc:
            print(f"  posta.rs warning ({settlement}, {stem}): {exc}", flush=True)
        time.sleep(0.08)
    cache[settlement] = sorted(found)
    POSTA_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    POSTA_CACHE_PATH.write_text(
        json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")
    return sorted(found, key=cyr_sort_key)


def main():
    cities = json.loads(CITIES_PATH.read_text(encoding="utf-8"))
    city_map = {}
    city_by_name = {}
    for c in cities:
        key = (c["naziv"], c["opstina"])
        if key not in city_map or (city_map[key]["zip"].startswith("38") and not c["zip"].startswith("38")):
            city_map[key] = c
        prev = city_by_name.get(c["naziv"])
        score = (c["opstina"] == c["naziv"], not c["zip"].startswith("38"))
        if prev is None or score > (prev["opstina"] == prev["naziv"], not prev["zip"].startswith("38")):
            city_by_name[c["naziv"]] = c

    collected = {}

    def add(city_key, street):
        city = city_map.get(city_key) or city_by_name.get(city_key[0])
        if not city:
            raise RuntimeError(f"City not found in gradovi-srbija.json: {city_key}")
        clean = normalize_street_name(street)
        if clean:
            collected[(city["id"], clean)] = (city, clean)

    bg_raw = fetch_wikitext("Списак улица Београда")
    for key, street in parse_beograd_list(bg_raw):
        add(key, street)

    for page, key in WIKI_BULLET_LISTS.items():
        for street in parse_bullet_list(fetch_wikitext(page)):
            add(key, street)

    for page, key in WIKI_TABLE_LISTS.items():
        for street in parse_table_list(fetch_wikitext(page), pancevo=(page == "Списак улица у Панчеву")):
            add(key, street)

    for cat, key in WIKI_CATEGORIES.items():
        for street in category_streets(cat):
            add(key, street)

    wiki_count = len(collected)
    print(f"Wikipedia streets collected: {wiki_count}")

    posta_cache = (json.loads(POSTA_CACHE_PATH.read_text(encoding="utf-8"))
                   if POSTA_CACHE_PATH.exists() else {})
    for naziv, opstina in POSTA_STREET_CITIES:
        streets = posta_streets(naziv, posta_cache)
        for street in streets:
            add((naziv, opstina), street)
        print(f"  posta.rs {naziv}: {len(streets)} streets", flush=True)

    rows = []
    ordered = sorted(collected.values(),
                     key=lambda item: (item[0]["naziv"], cyr_sort_key(item[1])))
    for idx, (city, street) in enumerate(ordered, 1):
        rows.append({
            "id": idx,
            "city_id": city["id"],
            "city_naziv": city["naziv"],
            "city_opstina": city["opstina"],
            "naziv": street,
            "name": to_latin(street),
            "zip": city["zip"],
        })
    OUT_PATH.write_text(
        json.dumps(rows, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    city_count = len({r["city_id"] for r in rows})
    print(f"streets written: {OUT_PATH} ({len(rows)} streets across {city_count} cities)")


if __name__ == "__main__":
    main()
