"""Build the static report site in www/ from scan outputs and Markdown sources.

Reads out/<store>/scorecard.json and screenshots for store cards, and
plan/common_problems/*.md for the common-errors solution pages. Static assets
come from www-resources/. www/ is regenerated from scratch on every run.

Run:  .venv/bin/python src/build_www.py
"""

import hashlib
import json
import re
import shutil

from build_solution_page import (
    COMMON_PROBLEMS_DIR,
    build_solution_page,
    default_output_path,
    parse_solution_md,
)
from site_common import (
    DICTIONARY_PATH,
    OUT_ROOT,
    RES_DIR,
    SITELIST_PATH,
    SITE_ORIGIN,
    SITE_NAME,
    WWW_DIR,
    esc,
    fmt_date,
    iso_date,
    load_analytics_id,
    page_start,
)
from solution_demos import load_ulice

CATEGORY_LABEL = {"shopping": "куповина"}


def cyrillic_ui_verdict(card):
    """'default' (lands on Cyrillic) | 'optional' (language switcher) | 'none'."""
    if "cyrillic_ui_default" in card or "cyrillic_ui_available" in card:
        if card.get("cyrillic_ui_default") == "yes":
            return "default"
        if card.get("cyrillic_ui_available") == "yes":
            return "optional"
        return "none"
    return {"cyrillic": "default", "both": "optional",
            "latin": "none"}[card["site_script"]]


UI_VERDICT = {"default": "yes", "optional": "yes", "none": "no"}


UI_PENALTY = 40


DETAIL_PENALTY = {"yes": 0, "partial": 10, "no": 20}


GROUPS = [(70, None, "Висока подршка (оцена 70-100+)"),
          (40, 70, "Умерена подршка (оцена 40-69)"),
          (0, 40, "Ниска подршка (оцена испод 40)")]


PILL_MAIN = {"yes": "● Да", "no": "◯ Не", "partial": "◐ Делимично"}


LEGEND = ("<b>Ћирилични интерфејс</b> - „Да“ ({cyr_sites}): сајт има српску ћириличну "
          "верзију ({cyr_default} се подразумевано отвара на ћирилици, {cyr_optional} "
          "нуди избор језика/писма). Сајт без ћириличног интерфејса губи 40 бодова. "
          "<b>Наручивање ћирилицом</b> - артикал се може наручити са уносом података на "
          "ћирилици; за свако поље (име и презиме, адреса, град и држава) које не прихвата ћирилицу одузима "
          "се 20 бодова (10 за делимично). <b>Оцена подршке ћирилици</b> - креће се од "
          "100 надоле (0–100); савршен резултат са подразумеваном ћирилицом добија 100+.")


def site_href(url):
    return url if url.startswith(("http://", "https://")) else f"https://{url}"


def score(card):
    total = 100
    if cyrillic_ui_verdict(card) == "none":
        total -= UI_PENALTY
    total -= sum(DETAIL_PENALTY[v]
                 for v in card["cyrillic_input_detail"].values())
    return max(0, min(100, total))


def score_label(card, sc):
    if sc == 100 and cyrillic_ui_verdict(card) == "default":
        return "100+"
    return str(sc)


def sort_score(card, sc):
    return sc + (1 if score_label(card, sc) == "100+" else 0)


def tone(value):
    if value >= 70:
        return "high"
    if value >= 40:
        return "mid"
    return "low"


def store_description(name, card, sc):
    ui = cyrillic_ui_verdict(card)
    ui_text = {"default": "сајт има подразумевани ћирилични интерфејс",
               "optional": "ћирилични интерфејс је доступан кроз избор језика",
               "none": "сајт нема ћирилични интерфејс"}[ui]
    inp_text = {"yes": "да", "partial": "делимично",
                "no": "не"}[card["allows_cyrillic_input"]]
    return (f"Оцена подршке ћирилици за {name} ({card['site']['url']}): "
            f"{score_label(card, sc)}. {ui_text.capitalize()}; "
            f"наручивање ћирилицом: {inp_text}.")


def pill(verdict, labels):
    return f'<span class="pill {verdict}">{esc(labels[verdict])}</span>'


def load_cards():
    cards = []
    for d in sorted(OUT_ROOT.iterdir()):
        f = d / "scorecard.json"
        if d.is_dir() and f.exists():
            cards.append((d.name, json.loads(f.read_text(encoding="utf-8"))))
    return cards


def normalize_host(url):
    host = url.strip().lower()
    for prefix in ("https://", "http://"):
        if host.startswith(prefix):
            host = host[len(prefix):]
    return host.split("/", 1)[0].removeprefix("www.")


def load_dictionary(path=DICTIONARY_PATH):
    if not path.exists():
        return {}
    names = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        cols = [c.strip() for c in line.split("\t")]
        if len(cols) >= 3 and cols[0] and cols[1] and cols[2].lower() == "true":
            names[cols[0]] = cols[1]
    return names


def load_sitelist_order(path=SITELIST_PATH):
    if not path.exists():
        return {}
    order = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            order.setdefault(normalize_host(line), len(order))
    return order


def display_name(card, dictionary):
    name = card["site"]["name"]
    return dictionary.get(name, name)


def site_row(rank, store, card, sc, name):
    site = card["site"]
    return f"""<tr class="site">
<td class="rank">{rank}</td>
<td class="site-cell"><a class="site-name" href="{esc(store)}/index.html">{esc(name)}</a><div class="url"><a href="{esc(site_href(site["url"]))}" target="_blank" rel="noopener noreferrer">{esc(site["url"])}</a></div></td>
<td data-label="Ћирилични интерфејс" data-short="Интерфејс">{pill(UI_VERDICT[cyrillic_ui_verdict(card)], PILL_MAIN)}</td>
<td data-label="Наручивање ћирилицом" data-short="Наручивање">{pill(card["allows_cyrillic_input"], PILL_MAIN)}</td>
<td class="score" data-label="Оцена подршке ћирилици" data-short="Оцена"><span class="score-num {tone(sc)}">{esc(score_label(card, sc))}</span><span class="bar"><span class="fill {tone(sc)}" style="width:{sc}%"></span></span></td>
</tr>"""


def build_index(scored, analysis_date, dictionary, latest_iso, ga_id):
    n = len(scored)
    cyr_default = sum(1 for _, c, _ in scored
                      if cyrillic_ui_verdict(c) == "default")
    cyr_optional = sum(1 for _, c, _ in scored
                       if cyrillic_ui_verdict(c) == "optional")
    cyr_sites = cyr_default + cyr_optional
    legend = LEGEND.format(cyr_sites=cyr_sites, cyr_default=cyr_default,
                           cyr_optional=cyr_optional)
    allow_sites = sum(1 for _, c, _ in scored
                      if c["allows_cyrillic_input"] == "yes")
    avg = round(sum(s for _, _, s in scored) / n) if n else "—"

    rows = []
    rank = 0
    for low, high, label in GROUPS:
        members = [(st, c, s) for st, c, s in scored
                   if s >= low and (high is None or s < high)]
        if not members:
            continue
        rows.append(f'<tr class="group"><td colspan="5">{esc(label)}</td></tr>')
        for store, card, sc in members:
            rank += 1
            rows.append(site_row(rank, store, card, sc,
                                 display_name(card, dictionary)))
    if not rows:
        rows.append('<tr><td class="empty" colspan="5">Нема резултата анализе.</td></tr>')

    description = (f"Аутоматизована анализа подршке српској ћирилици на {n} "
                   "интернет продавница: ћирилични интерфејс, наручивање "
                   "ћирилицом и оцена подршке.")
    json_ld = [
        {"@context": "https://schema.org", "@type": "WebSite",
         "name": SITE_NAME, "url": SITE_ORIGIN + "/", "inLanguage": "sr-Cyrl"},
        {"@context": "https://schema.org", "@type": "Dataset",
         "name": "Подршка за ћирилицу на српским сајтовима за куповину",
         "description": description, "url": SITE_ORIGIN + "/",
         "inLanguage": "sr-Cyrl", "dateModified": latest_iso,
         "isAccessibleForFree": True,
         "creator": {"@type": "Organization", "name": SITE_NAME,
                     "url": SITE_ORIGIN + "/"}},
    ]
    return page_start(SITE_NAME, description, SITE_ORIGIN + "/", "style.css",
                      analysis_date, ga_id, json_ld) + f"""
<main class="wrap">
<p class="beta-note">Овај веб сајт је у бета тестирању и могуће је да садржи грешке!</p>
<h1>Подршка за ћирилицу на српским сајтовима за куповину</h1>
<p class="subtitle">Резултати аутоматизоване анализе процеса наручивања</p>
<div class="solutions-intro">
<p>Уочене неправилности се лако исправљају и примере решења можете пронаћи на страници: <a href="common-errors/index.html">решења за подршку ћирилици на веб сајтовима</a>.</p>
</div>
<section class="stats">
<div class="stat"><div class="stat-num">{n}</div><div class="stat-label">укупно продавница</div></div>
<div class="stat"><div class="stat-num">{cyr_sites}</div><div class="stat-label" data-short="интерфејс"><span>ћирилични интерфејс</span></div></div>
<div class="stat"><div class="stat-num">{allow_sites}</div><div class="stat-label" data-short="наручивање"><span>наручивање ћирилицом</span></div></div>
<div class="stat"><div class="stat-num">{avg}</div><div class="stat-label">просечна оцена</div></div>
</section>
<table class="board">
<thead><tr><th>#</th><th>Продавница</th><th>Ћирилични интерфејс</th><th>Наручивање ћирилицом</th><th>Оцена подршке ћирилици</th></tr></thead>
<tbody>
{chr(10).join(rows)}
</tbody>
</table>
<p class="legend">{legend}</p>
</main>
</body>
</html>
"""


def store_criteria(card):
    detail = card["cyrillic_input_detail"]
    ui = cyrillic_ui_verdict(card)
    return [
        ("Ћирилични интерфејс",
         card.get("cyrillic_ui_available", "yes" if ui != "none" else "no"),
         UI_PENALTY,
         card["evidence"].get("cyrillic_ui_option") or
         card["evidence"].get("site_script")),
        ("Подразумевана ћирилица",
         card.get("cyrillic_ui_default", "yes" if ui == "default" else "no"),
         0, card["evidence"].get("site_script")),
        ("Име и презиме", detail["name"], 20, card["evidence"].get("cyrillic_name")),
        ("Адреса", detail["address"], 20, card["evidence"].get("cyrillic_address")),
        ("Град и држава", detail["city name"], 20, card["evidence"].get("cyrillic_city")),
    ]


def deduction(verdict, full_penalty):
    return DETAIL_PENALTY[verdict] * full_penalty // 20


def build_store(store, card, sc, analysis_date, dictionary, ga_id):
    site = card["site"]
    name = display_name(card, dictionary)
    category = CATEGORY_LABEL.get(site["category"], site["category"])
    rows = []
    penalties = []
    for label, verdict, full_penalty, rel in store_criteria(card):
        pts = deduction(verdict, full_penalty)
        if pts:
            penalties.append(pts)
        pts_text = f"-{pts}" if pts else "0"
        pts_cls = "neg" if pts else "zero"
        link = ""
        if rel:
            href = rel
            img_file = WWW_DIR / store / rel
            if img_file.is_file():
                digest = hashlib.sha256(img_file.read_bytes()).hexdigest()[:10]
                href = f"{rel}?v={digest}"
            link = (f'<a class="evidence" href="{esc(href)}" target="_blank">'
                    f'Снимак екрана ↗</a>')
        rows.append(f"""<tr>
<td class="crit-cell" data-label="Критеријум"><span class="crit-name">{esc(label)}</span></td>
<td data-label="Резултат">{pill(verdict, PILL_MAIN)}</td>
<td data-label="Одбијени поени"><span class="penalty {pts_cls}">{pts_text}</span></td>
<td data-label="Снимак екрана">{link}</td>
</tr>""")
    total_deduction = sum(penalties)
    total_text = f"-{total_deduction}" if total_deduction else "0"
    total_cls = "neg" if total_deduction else "zero"
    rows.append(f"""<tr class="total-row">
<td data-label="Критеријум">Укупни одбитак</td>
<td class="empty-cell"></td>
<td data-label="Одбијени поени"><span class="penalty {total_cls}">{total_text}</span></td>
<td class="empty-cell"></td>
</tr>""")

    label = score_label(card, sc)
    bonus = ""
    if label == "100+":
        bonus = ('<p class="bonus-note"><b>Зашто 100+?</b> Сајт има савршен резултат '
                 '(100) и подразумевано се отвара на српској ћирилици те добија '
                 'ознаку 100+.</p>')
    formula_terms = " - ".join(str(p) for p in penalties) if penalties else "0"
    formula = f"Оцена = 100 - {formula_terms} = {esc(label)}"

    title = f"{name} — {SITE_NAME}"
    canonical = f"{SITE_ORIGIN}/{store}/"
    description = store_description(name, card, sc)
    json_ld = [
        {"@context": "https://schema.org", "@type": "BreadcrumbList",
         "itemListElement": [
             {"@type": "ListItem", "position": 1, "name": "Главни приказ",
              "item": SITE_ORIGIN + "/"},
             {"@type": "ListItem", "position": 2, "name": name,
              "item": canonical}]},
        {"@context": "https://schema.org", "@type": "WebPage",
         "name": title, "description": description, "url": canonical,
         "inLanguage": "sr-Cyrl", "dateModified": iso_date(card["generated_at"]),
         "isPartOf": {"@type": "WebSite", "name": SITE_NAME,
                      "url": SITE_ORIGIN + "/"}},
    ]
    return page_start(title, description, canonical, "../style.css",
                      analysis_date, ga_id, json_ld) + f"""
<main class="wrap">
<nav class="crumbs"><a href="../index.html">← Главни приказ</a><span class="sep">/</span><span class="here">{esc(name)}</span></nav>
<section class="card">
<div class="detail-head">
<div class="detail-heading">
<div class="detail-eyebrow">Процена нивоа подршке за ћирилицу</div>
<h1 class="detail-title">{esc(name)} <span class="badge">{esc(category)}</span></h1>
<div class="detail-url"><a href="{esc(site_href(site["url"]))}" target="_blank" rel="noopener noreferrer">{esc(site["url"])}</a></div>
</div>
<div class="detail-score {tone(sc)}">{esc(label)}</div>
</div>
<table class="criteria">
<thead><tr><th>Критеријум</th><th>Резултат</th><th>Одбијени поени</th><th>Снимак екрана</th></tr></thead>
<tbody>
{chr(10).join(rows)}
</tbody>
</table>
{bonus}
<div class="formula">{formula}</div>
</section>
</main>
</body>
</html>
"""


def load_solution_pages():
    pages = []
    for md_path in COMMON_PROBLEMS_DIR.glob("*.md"):
        if not md_path.read_text(encoding="utf-8").startswith("---\n"):
            continue
        meta, _ = parse_solution_md(md_path)
        pages.append((md_path, meta))
    index_body = (COMMON_PROBLEMS_DIR / "index.md").read_text(encoding="utf-8")
    order = {slug: i for i, slug in enumerate(
        re.findall(r"\]\(([a-z0-9-]+)/index\.html\)", index_body))}
    return sorted(pages, key=lambda item: (item[1]["slug"] != "index",
                                           order.get(item[1]["slug"], 999)))


def write_sitemap(scored, latest_iso, solution_pages):
    lines = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
             '  <url>',
             f'    <loc>{SITE_ORIGIN}/</loc>',
             f'    <lastmod>{latest_iso}</lastmod>',
             '    <changefreq>weekly</changefreq>',
             '    <priority>1.0</priority>',
             '  </url>']
    for _, meta in solution_pages:
        priority = "0.7" if meta["slug"] == "index" else "0.6"
        lines += ['  <url>',
                  f'    <loc>{esc(meta["canonical"])}</loc>',
                  f'    <lastmod>{latest_iso}</lastmod>',
                  '    <changefreq>monthly</changefreq>',
                  f'    <priority>{priority}</priority>',
                  '  </url>']
    for store, card, _ in scored:
        lines += ['  <url>',
                  f'    <loc>{SITE_ORIGIN}/{esc(store)}/</loc>',
                  f'    <lastmod>{iso_date(card["generated_at"])}</lastmod>',
                  '    <changefreq>weekly</changefreq>',
                  '    <priority>0.8</priority>',
                  '  </url>']
    lines.append('</urlset>')
    (WWW_DIR / "sitemap.xml").write_text("\n".join(lines) + "\n",
                                         encoding="utf-8")


def main():
    cards = load_cards()
    dictionary = load_dictionary()
    site_order = load_sitelist_order()
    ga_id = load_analytics_id()
    scored = sorted(
        ((st, c, score(c)) for st, c in cards),
        key=lambda t: (-sort_score(t[1], t[2]),
                       site_order.get(normalize_host(t[1]["site"]["url"]),
                                      len(site_order)),
                       display_name(t[1], dictionary).lower()))
    latest_iso = (max(iso_date(c["generated_at"]) for _, c in cards)
                  if cards else None)
    analysis_date = (fmt_date(max(c["generated_at"] for _, c in cards))
                     if cards else "нема података")
    solution_pages = load_solution_pages()

    if WWW_DIR.exists():
        shutil.rmtree(WWW_DIR)
    WWW_DIR.mkdir(parents=True)
    for asset in RES_DIR.iterdir():
        if asset.is_file():
            shutil.copy2(asset, WWW_DIR / asset.name)

    (WWW_DIR / "index.html").write_text(
        build_index(scored, analysis_date, dictionary, latest_iso, ga_id),
        encoding="utf-8")
    for store, card, sc in scored:
        store_dir = WWW_DIR / store
        store_dir.mkdir(parents=True, exist_ok=True)
        for rel in card["evidence"].values():
            src = OUT_ROOT / store / rel
            if src.exists():
                dst = store_dir / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
        (store_dir / "index.html").write_text(
            build_store(store, card, sc, analysis_date, dictionary, ga_id),
            encoding="utf-8")

    (WWW_DIR / "ulice-data.js").write_text(
        "window.ULICE_SRBIJA = "
        + json.dumps(load_ulice(), ensure_ascii=False, separators=(",", ":"))
        + ";\n", encoding="utf-8")
    for md_path, meta in solution_pages:
        out = default_output_path(meta)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(build_solution_page(md_path, analysis_date, ga_id),
                       encoding="utf-8")
    if scored:
        write_sitemap(scored, latest_iso, solution_pages)

    print(f"www generated: {WWW_DIR} ({len(scored)} stores, "
          f"{len(solution_pages)} solution pages)")


if __name__ == "__main__":
    main()
