"""Build the static report site in www/ from scan outputs and Markdown sources.

Reads out/<store>/scorecard.json and screenshots for store cards,
plan/main/*.md for the main page and store card templates, and
plan/common_problems/*.md for the common-errors solution pages. Static assets
come from www-resources/. www/ is regenerated from scratch on every run.

Run:  .venv/bin/python src/build_www.py
"""

import json
import re
import shutil

from build_main_page import (
    analysis_dates,
    build_index_html,
    build_store_html,
    load_cards,
    load_dictionary,
    load_sitelist_order,
    normalize_host,
    display_name,
    score,
    sort_score,
    sort_scored,
)
from build_solution_page import (
    COMMON_PROBLEMS_DIR,
    build_solution_page,
    default_output_path,
    parse_solution_md,
)
from site_common import (
    OUT_ROOT,
    RES_DIR,
    ROOT,
    SITE_ORIGIN,
    WWW_DIR,
    esc,
    iso_date,
    load_analytics_id,
)
from solution_demos import load_ulice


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


def ensure_results():
    """Make sure out/*/scorecard.json exists. A fresh clone has no scan
    outputs (out/ is gitignored), so pull them from the results branch -
    this lets anyone regenerate www/ without rescanning the stores."""
    if list(OUT_ROOT.glob("*/scorecard.json")):
        return
    script = ROOT / "scripts" / "pull_results_from_git.sh"
    if not script.exists() or not (ROOT / ".git").exists():
        print("нема резултата скенирања у out/ ни git репозиторијума; "
              "покрените скенирање (src/run.py) или "
              "./scripts/pull_results_from_git.sh у клону")
        return
    import subprocess
    print("out/ нема резултата - повлачим са results гране (без скенирања)...")
    try:
        subprocess.run(["bash", str(script)], check=True, cwd=ROOT)
    except subprocess.CalledProcessError:
        print("упозорење: повлачење резултата није успело; "
              "настављам са оним што постоји у out/")


def main():
    ensure_results()
    cards = load_cards()
    dictionary = load_dictionary()
    site_order = load_sitelist_order()
    ga_id = load_analytics_id()
    scored = sort_scored(cards, dictionary, site_order)
    latest_iso, analysis_date = analysis_dates(cards)
    solution_pages = load_solution_pages()

    if WWW_DIR.exists():
        shutil.rmtree(WWW_DIR)
    WWW_DIR.mkdir(parents=True)
    for asset in RES_DIR.iterdir():
        if asset.is_file():
            shutil.copy2(asset, WWW_DIR / asset.name)

    (WWW_DIR / "index.html").write_text(
        build_index_html(scored, analysis_date, dictionary, latest_iso, ga_id),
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
            build_store_html(store, card, sc, analysis_date, dictionary, ga_id),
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
