"""Generate the main page and store score-card pages from Markdown sources.

plan/main/index.md defines all visible text of the main page and holds
placeholders that are replaced with the analysis results:
  [text](#summary-cards)  -> summary stat cards
  [text](#results-table)  -> results table with links to store cards

plan/main/scoring-card.md defines the layout and strings of a store card:
  [text](#criteria-table) -> criteria table for one store
  [text](#bonus-note)     -> 100+ note (only for a perfect score)
  [text](#score-formula)  -> score formula
Sections named "Називи ..." / "Колоне табеле" / "Остали називи" are consumed
as string tables and are not rendered into the page.

The generator also resolves links between generated pages: the results table
links to <store>/index.html and the main page links to common-errors/index.html
and to every store card.

Usage:
  .venv/bin/python src/build_main_page.py index
  .venv/bin/python src/build_main_page.py scoring-card <store> [-o out.html]
"""

import argparse
import hashlib
import html
import json
import re
from pathlib import Path

import yaml

from site_common import (
    DICTIONARY_PATH,
    OUT_ROOT,
    SITELIST_PATH,
    SITE_NAME,
    SITE_ORIGIN,
    WWW_DIR,
    esc,
    fmt_date,
    iso_date,
    load_analytics_id,
    page_start,
)
from build_solution_page import render_inline, split_sections, strip_comments


MAIN_DIR = Path(__file__).resolve().parent.parent / "plan" / "main"

CATEGORY_LABEL = {"shopping": "куповина"}

UI_PENALTY = 40

DETAIL_PENALTY = {"yes": 0, "partial": 10, "no": 20}

GROUPS = [(70, None, "high"), (40, 70, "mid"), (0, 40, "low")]

UI_VERDICT = {"default": "yes", "optional": "yes", "none": "no"}

SCORE_GROUPS = [(70, None), (40, 70), (0, 40)]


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


def parse_main_md(path):
    text = Path(path).read_text(encoding="utf-8")
    if not text.startswith("---\n"):
        raise ValueError(f"{path}: missing YAML frontmatter (---)")
    end = text.find("\n---\n", 4)
    if end == -1:
        raise ValueError(f"{path}: unclosed YAML frontmatter")
    meta = yaml.safe_load(text[4:end])
    if not isinstance(meta, dict) or "template" not in meta:
        raise ValueError(f"{path}: frontmatter must be a mapping with 'template'")
    return meta, strip_comments(text[end + 5:].strip(), str(path))


def parse_kv(md, source):
    """Parse a '- key: value' list section into a dict of rendered strings."""
    kv = {}
    for line in md.splitlines():
        line = line.strip()
        if not line:
            continue
        if not line.startswith("- ") or ":" not in line[2:]:
            raise ValueError(f"{source}: expected '- key: value', got: {line!r}")
        key, _, value = line[2:].partition(":")
        key, value = key.strip(), value.strip()
        if not key or not value:
            raise ValueError(f"{source}: bad '- key: value' line: {line!r}")
        kv[key] = render_inline(value)
    return kv


def take_section(sections, name, source):
    if name not in sections:
        raise ValueError(f"{source}: missing section {name!r}")
    return sections.pop(name)


OPEN_RE = re.compile(r"^::: *((?:[a-z0-9-]+(?:\.[a-z0-9-]+)?|\.[a-z0-9-]+)) *$")
CLOSE_NAMED_RE = r"::: */ *([a-z0-9-]+) *"


def _tag_cls(token):
    tag, _, cls = token.partition(".")
    if not cls:
        tag, cls = "div", tag
    return tag or "div", cls


def render_main(md, ctx, source):
    """Render main-page Markdown: paragraphs, ::: class blocks, # heading."""
    out = []
    lines = md.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        m = OPEN_RE.match(line)
        if m:
            tag, cls = _tag_cls(m.group(1))
            inner = []
            depth, i = 0, i + 1
            while i < len(lines):
                if OPEN_RE.fullmatch(lines[i]):
                    depth += 1
                elif re.fullmatch(r"::: *", lines[i]):
                    if depth == 0:
                        break
                    depth -= 1
                else:
                    named = re.fullmatch(CLOSE_NAMED_RE, lines[i])
                    if named and depth == 0:
                        if named.group(1) != cls:
                            raise ValueError(f"{source}: ::: /{named.group(1)} "
                                             f"closes ::: {cls!r}")
                        break
                    if named:
                        depth -= 1
                inner.append(lines[i])
                i += 1
            if i == len(lines):
                raise ValueError(f"{source}: unclosed ::: block {cls!r}")
            i += 1
            out.append(f'<{tag} class="{cls}">\n'
                       f'{render_main(chr(10).join(inner), ctx, source)}\n'
                       f'</{tag}>')
        elif line.startswith("# "):
            text = line[2:].strip()
            hm = re.match(r"^(.*?)\s*\{\.([a-z0-9-]+)\}\s*$", text)
            attr = f' class="{hm.group(2)}"' if hm else ""
            if hm:
                text = hm.group(1).strip()
            out.append(f"<h1{attr}>{render_inline(text, ctx)}</h1>")
            i += 1
        elif line.strip():
            para = [line]
            i += 1
            while (i < len(lines) and lines[i].strip()
                   and not lines[i].startswith(":::")):
                para.append(lines[i])
                i += 1
            text = " ".join(p.strip() for p in para)
            out.append(f"<p>{render_inline(text, ctx)}</p>")
        else:
            i += 1
    return "\n".join(out)


def replace_blocks(html_text, blocks):
    for anchor, block_html in blocks.items():
        if f'<a href="{anchor}">' not in html_text:
            raise ValueError(f"placeholder link not found: {anchor}")
        pattern = rf'<p><a href="{re.escape(anchor)}">[^<]*</a></p>\n?'
        if re.search(pattern, html_text):
            html_text = re.sub(pattern, lambda _: block_html + "\n",
                               html_text)
        else:
            html_text = re.sub(rf'<a href="{re.escape(anchor)}">[^<]*</a>',
                               lambda _: block_html, html_text)
            html_text = re.sub(r"<p>\s*</p>\n?", "", html_text)
    if 'href="#' in html_text:
        raise ValueError("unresolved placeholder link remains in page body")
    return html_text


def finalize(html_text):
    """Normalize single-paragraph class wrappers to match page markup."""
    html_text = re.sub(r'<div class="crumbs">\s*<p>(.*?)</p>\s*</div>',
                       r'<nav class="crumbs">\1</nav>', html_text, flags=re.S)
    html_text = re.sub(
        r'<div class="(detail-eyebrow|detail-url)">\s*<p>(.*?)</p>\s*</div>',
        r'<div class="\1">\2</div>', html_text, flags=re.S)
    html_text = re.sub(r'<p>(<div class="detail-score[^"]*">.*?</div>)</p>',
                       r"\1", html_text, flags=re.S)
    for cls in ("beta-note", "subtitle", "legend", "bonus-note"):
        html_text = re.sub(rf'<div class="{cls}">\s*<p>(.*?)</p>\s*</div>',
                           rf'<p class="{cls}">\1</p>', html_text, flags=re.S)
    return html_text


def pill(verdict, labels):
    return f'<span class="pill {verdict}">{labels[verdict]}</span>'


def site_row(rank, store, card, sc, name, labels):
    site = card["site"]
    return f"""<tr class="site">
<td class="rank">{rank}</td>
<td class="site-cell"><a class="site-name" href="{esc(store)}/index.html">{esc(name)}</a><div class="url"><a href="{esc(site_href(site["url"]))}" target="_blank" rel="noopener noreferrer">{esc(site["url"])}</a></div></td>
<td data-label="{esc(labels["ui"])}" data-short="{esc(labels["ui_short"])}">{pill(UI_VERDICT[cyrillic_ui_verdict(card)], labels)}</td>
<td data-label="{esc(labels["input"])}" data-short="{esc(labels["input_short"])}">{pill(card["allows_cyrillic_input"], labels)}</td>
<td class="score" data-label="{esc(labels["score"])}" data-short="{esc(labels["score_short"])}"><span class="score-num {tone(sc)}">{esc(score_label(card, sc))}</span><span class="bar"><span class="fill {tone(sc)}" style="width:{sc}%"></span></span></td>
</tr>"""


def results_table_html(scored, dictionary, labels):
    rows = []
    rank = 0
    for low, high, key in GROUPS:
        members = [(st, c, s) for st, c, s in scored
                   if s >= low and (high is None or s < high)]
        if not members:
            continue
        rows.append(f'<tr class="group"><td colspan="5">{labels[key]}</td></tr>')
        for store, card, sc in members:
            rank += 1
            rows.append(site_row(rank, store, card, sc,
                                 display_name(card, dictionary), labels))
    if not rows:
        rows.append(f'<tr><td class="empty" colspan="5">{labels["empty"]}</td></tr>')
    return ('<table class="board">\n<thead><tr><th>#</th>'
            f'<th>{labels["shop"]}</th><th>{labels["ui"]}</th>'
            f'<th>{labels["input"]}</th><th>{labels["score"]}</th>'
            '</tr></thead>\n<tbody>\n'
            + "\n".join(rows) + "\n</tbody>\n</table>")


def stats_html(counts, labels):
    n, cyr, allow, avg = counts

    def label(key, short=None):
        if short:
            return (f'<div class="stat-label" data-short="{esc(labels[short])}">'
                    f'<span>{labels[key]}</span></div>')
        return f'<div class="stat-label">{labels[key]}</div>'

    return ("<section class=\"stats\">\n"
            f'<div class="stat"><div class="stat-num">{n}</div>{label("total")}</div>\n'
            f'<div class="stat"><div class="stat-num">{cyr}</div>{label("cyr", "cyr_short")}</div>\n'
            f'<div class="stat"><div class="stat-num">{allow}</div>{label("allow", "allow_short")}</div>\n'
            f'<div class="stat"><div class="stat-num">{avg}</div>{label("avg")}</div>\n'
            "</section>")


def build_index_html(scored, analysis_date, dictionary, latest_iso, ga_id):
    source = MAIN_DIR / "index.md"
    meta, body = parse_main_md(source)
    if meta["template"] != "main_page":
        raise ValueError(f"{source}: template must be 'main_page'")
    intro, sections = split_sections(body)
    card_labels = parse_kv(take_section(sections, "Називи картица сажетка", source), source)
    table_labels = parse_kv(take_section(sections, "Називи табеле", source), source)
    if sections:
        raise ValueError(f"{source}: unexpected sections: {sorted(sections)}")

    n = len(scored)
    cyr_default = sum(1 for _, c, _ in scored
                      if cyrillic_ui_verdict(c) == "default")
    cyr_optional = sum(1 for _, c, _ in scored
                       if cyrillic_ui_verdict(c) == "optional")
    cyr_sites = cyr_default + cyr_optional
    allow_sites = sum(1 for _, c, _ in scored
                      if c["allows_cyrillic_input"] == "yes")
    avg = round(sum(s for _, _, s in scored) / n) if n else "—"
    counts = (n, cyr_sites, allow_sites, avg)

    ctx = {"n": n, "cyr_sites": cyr_sites, "cyr_default": cyr_default,
           "cyr_optional": cyr_optional, "allow_sites": allow_sites, "avg": avg}
    main_html = render_main(intro, ctx, str(source))
    main_html = replace_blocks(main_html, {
        "#summary-cards": stats_html(counts, card_labels),
        "#results-table": results_table_html(scored, dictionary, table_labels),
    })
    main_html = finalize(main_html)

    description = meta["description"].format(**ctx)
    h1 = re.search(r"<h1>(.*?)</h1>", main_html)
    dataset_name = html.unescape(h1.group(1)) if h1 else SITE_NAME
    json_ld = [
        {"@context": "https://schema.org", "@type": "WebSite",
         "name": SITE_NAME, "url": SITE_ORIGIN + "/", "inLanguage": "sr-Cyrl"},
        {"@context": "https://schema.org", "@type": "Dataset",
         "name": dataset_name, "description": description,
         "url": SITE_ORIGIN + "/", "inLanguage": "sr-Cyrl",
         "dateModified": latest_iso, "isAccessibleForFree": True,
         "creator": {"@type": "Organization", "name": SITE_NAME,
                     "url": SITE_ORIGIN + "/"}},
    ]
    return page_start(SITE_NAME, description, SITE_ORIGIN + "/", "style.css",
                      analysis_date, ga_id, json_ld) + f"""
<main class="wrap">
{main_html}
</main>
</body>
</html>
"""


def evidence_href(store, rel):
    img_file = WWW_DIR / store / rel
    if img_file.is_file():
        digest = hashlib.sha256(img_file.read_bytes()).hexdigest()[:10]
        return f"{rel}?v={digest}"
    return rel


def store_criteria(card):
    detail = card["cyrillic_input_detail"]
    ui = cyrillic_ui_verdict(card)
    return [
        ("ui",
         card.get("cyrillic_ui_available", "yes" if ui != "none" else "no"),
         UI_PENALTY,
         card["evidence"].get("cyrillic_ui_option") or
         card["evidence"].get("site_script")),
        ("default",
         card.get("cyrillic_ui_default", "yes" if ui == "default" else "no"),
         0, card["evidence"].get("site_script")),
        ("name", detail["name"], 20, card["evidence"].get("cyrillic_name")),
        ("address", detail["address"], 20, card["evidence"].get("cyrillic_address")),
        ("city", detail["city name"], 20, card["evidence"].get("cyrillic_city")),
    ]


def deduction(verdict, full_penalty):
    return DETAIL_PENALTY[verdict] * full_penalty // 20


def criteria_table_html(store, card, cols, crit_labels, pill_labels, misc):
    rows = []
    penalties = []
    for key, verdict, full_penalty, rel in store_criteria(card):
        pts = deduction(verdict, full_penalty)
        if pts:
            penalties.append(pts)
        pts_text = f"-{pts}" if pts else "0"
        pts_cls = "neg" if pts else "zero"
        link = ""
        if rel:
            href = evidence_href(store, rel)
            link = (f'<a class="evidence" href="{esc(href)}" target="_blank">'
                    f'{misc["evidence"]}</a>')
        rows.append(f"""<tr>
<td class="crit-cell" data-label="{esc(cols["crit"])}"><span class="crit-name">{crit_labels[key]}</span></td>
<td data-label="{esc(cols["result"])}">{pill(verdict, pill_labels)}</td>
<td data-label="{esc(cols["penalty"])}"><span class="penalty {pts_cls}">{pts_text}</span></td>
<td data-label="{esc(cols["shot"])}">{link}</td>
</tr>""")
    total_deduction = sum(penalties)
    total_text = f"-{total_deduction}" if total_deduction else "0"
    total_cls = "neg" if total_deduction else "zero"
    rows.append(f"""<tr class="total-row">
<td data-label="{esc(cols["crit"])}">{crit_labels["total"]}</td>
<td class="empty-cell"></td>
<td data-label="{esc(cols["penalty"])}"><span class="penalty {total_cls}">{total_text}</span></td>
<td class="empty-cell"></td>
</tr>""")
    return (f'<table class="criteria">\n<thead><tr><th>{cols["crit"]}</th>'
            f'<th>{cols["result"]}</th><th>{cols["penalty"]}</th>'
            f'<th>{cols["shot"]}</th></tr></thead>\n<tbody>\n'
            + "\n".join(rows) + "\n</tbody>\n</table>")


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


def build_store_html(store, card, sc, analysis_date, dictionary, ga_id):
    source = MAIN_DIR / "scoring-card.md"
    meta, body = parse_main_md(source)
    if meta["template"] != "scoring_card":
        raise ValueError(f"{source}: template must be 'scoring_card'")
    intro, sections = split_sections(body)
    cols = parse_kv(take_section(sections, "Колоне табеле", source), source)
    crit_labels = parse_kv(take_section(sections, "Називи критеријума", source), source)
    pill_labels = parse_kv(take_section(sections, "Називи пилула", source), source)
    misc = parse_kv(take_section(sections, "Остали називи", source), source)
    bonus_md = take_section(sections, "Напомена за 100+", source)
    formula_md = take_section(sections, "Формула", source)
    if sections:
        raise ValueError(f"{source}: unexpected sections: {sorted(sections)}")

    site = card["site"]
    name = display_name(card, dictionary)
    category = CATEGORY_LABEL.get(site["category"], site["category"])
    label = score_label(card, sc)
    ctx = {
        "store_name": esc(name),
        "store_name_here": f'<span class="here">{esc(name)}</span>',
        "category_badge": f'<span class="badge">{esc(category)}</span>',
        "store_url": esc(site["url"]),
        "store_url_href": esc(site_href(site["url"])),
        "sep": '<span class="sep">/</span>',
        "score_block": f'<div class="detail-score {tone(sc)}">{esc(label)}</div>',
    }
    main_html = render_main(intro, ctx, str(source))

    blocks = {"#criteria-table": criteria_table_html(
        store, card, cols, crit_labels, pill_labels, misc)}
    if label == "100+":
        blocks["#bonus-note"] = finalize(render_main(bonus_md, {}, str(source)))
    else:
        blocks["#bonus-note"] = ""
    formula_text = " ".join(line.strip() for line in
                            formula_md.splitlines() if line.strip())
    deductions = " - ".join(str(p) for p in
                            [deduction(v, f) for _, v, f, _ in store_criteria(card)
                             if deduction(v, f)]) or "0"
    formula_ctx = {"deductions": deductions, "score": esc(label)}
    blocks["#score-formula"] = (f'<div class="formula">'
                                f'{render_inline(formula_text, formula_ctx)}</div>')
    main_html = finalize(replace_blocks(main_html, blocks))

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
{main_html}
</main>
</body>
</html>
"""


def load_cards():
    cards = []
    for d in sorted(OUT_ROOT.iterdir()):
        f = d / "scorecard.json"
        if d.is_dir() and f.exists():
            cards.append((d.name, json.loads(f.read_text(encoding="utf-8"))))
    return cards


def sort_scored(cards, dictionary, site_order):
    return sorted(
        ((st, c, score(c)) for st, c in cards),
        key=lambda t: (-sort_score(t[1], t[2]),
                       site_order.get(normalize_host(t[1]["site"]["url"]),
                                      len(site_order)),
                       display_name(t[1], dictionary).lower()))


def analysis_dates(cards):
    latest_iso = (max(iso_date(c["generated_at"]) for _, c in cards)
                  if cards else None)
    analysis_date = (fmt_date(max(c["generated_at"] for _, c in cards))
                     if cards else "нема података")
    return latest_iso, analysis_date


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("index", help="print the main page HTML")
    card = sub.add_parser("scoring-card", help="print one store card HTML")
    card.add_argument("store")
    card.add_argument("-o", "--output", type=Path)
    args = parser.parse_args()

    cards = load_cards()
    dictionary = load_dictionary()
    site_order = load_sitelist_order()
    ga_id = load_analytics_id()
    scored = sort_scored(cards, dictionary, site_order)
    latest_iso, analysis_date = analysis_dates(cards)

    if args.command == "index":
        print(build_index_html(scored, analysis_date, dictionary,
                               latest_iso, ga_id))
        return
    html_text = build_store_html(args.store, dict(cards)[args.store],
                                 score(dict(cards)[args.store]),
                                 analysis_date, dictionary, ga_id)
    if args.output:
        args.output.write_text(html_text, encoding="utf-8")
        print(f"generated: {args.output}")
    else:
        print(html_text)


if __name__ == "__main__":
    main()
