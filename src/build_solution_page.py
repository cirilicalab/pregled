"""Generate a common-errors HTML page from its Markdown file.

Reads a Markdown file with YAML frontmatter from plan/common_problems/,
renders its sections and injects the interactive demo and copy-paste code
from the sample file referenced by the page's `demo` field (a path relative
to the .md file, see solution_demos.py). HTML comments
(<!-- ... -->) outside fenced code blocks are omitted from the output.

Usage:
  .venv/bin/python src/build_solution_page.py plan/common_problems/grad-provera.md
  .venv/bin/python src/build_solution_page.py plan/common_problems/grad-provera.md -o /tmp/page.html
"""

import argparse
import html
import json
import re
from pathlib import Path

import yaml

from site_common import OUT_ROOT, SITE_NAME, SITE_ORIGIN, WWW_DIR, esc, fmt_date, load_analytics_id, page_start
from solution_demos import load_demo

COMMON_PROBLEMS_DIR = Path(__file__).resolve().parent.parent / "plan" / "common_problems"
REQUIRED_META = {"slug", "template", "title", "description", "canonical", "breadcrumb"}
INLINE_RE = re.compile(r"(`[^`]+`|\*\*[^*]+\*\*|\[[^\]]+\]\([^)]+\)|\{[a-z_]+\})")
LINK_ONLY_RE = re.compile(r"^\[[^\]]+\]\([^)]+\)$")


def _fill(text, ctx):
    return re.sub(r"\{([a-z_]+)\}",
                  lambda m: str(ctx.get(m.group(1), m.group(0))), text)


def render_inline(text, ctx=None):
    out = []
    for tok in INLINE_RE.split(text):
        if not tok:
            continue
        if tok.startswith("`") and tok.endswith("`"):
            out.append(f"<code>{esc(tok[1:-1])}</code>")
        elif tok.startswith("**") and tok.endswith("**"):
            out.append(f"<b>{render_inline(tok[2:-2], ctx)}</b>")
        elif tok.startswith("["):
            m = re.fullmatch(r"\[([^\]]+)\]\(([^)]+)\)", tok)
            href = m.group(2)
            if ctx is not None:
                href = _fill(href, ctx)
            external = (ctx is not None
                        and href.startswith(("http://", "https://")))
            target = (' target="_blank" rel="noopener noreferrer"'
                      if external else "")
            out.append(f'<a href="{esc(href)}"{target}>'
                       f'{render_inline(m.group(1), ctx)}</a>')
        elif tok.startswith("{") and tok.endswith("}"):
            name = tok[1:-1]
            if ctx is None:
                out.append(html.escape(tok, quote=False))
            elif name in ctx:
                out.append(str(ctx[name]))
            else:
                raise ValueError(f"непознат placeholder {{{name}}}")
        else:
            out.append(html.escape(tok, quote=False))
    return "".join(out)


def parse_solution_md(path):
    text = Path(path).read_text(encoding="utf-8")
    if not text.startswith("---\n"):
        raise ValueError(f"{path}: missing YAML frontmatter (---)")
    end = text.find("\n---\n", 4)
    if end == -1:
        raise ValueError(f"{path}: unclosed YAML frontmatter")
    meta = yaml.safe_load(text[4:end])
    if not isinstance(meta, dict):
        raise ValueError(f"{path}: frontmatter must be a mapping")
    missing = REQUIRED_META - set(meta)
    if missing:
        raise ValueError(f"{path}: missing frontmatter keys: {', '.join(sorted(missing))}")
    return meta, strip_comments(text[end + 5:].strip(), str(path))


def strip_comments(body, source=""):
    out = [""]
    in_fence = False
    in_comment = False
    for line in body.splitlines():
        if not in_comment and line.lstrip().startswith("```"):
            in_fence = not in_fence
            out[-1] += line
            out.append("")
            continue
        if in_fence:
            out[-1] += line
            out.append("")
            continue
        while line:
            if in_comment:
                end = line.find("-->")
                if end == -1:
                    line = ""
                else:
                    in_comment = False
                    line = line[end + 3:]
            else:
                start = line.find("<!--")
                if start == -1:
                    out[-1] += line
                    line = ""
                else:
                    out[-1] += line[:start]
                    line = line[start + 4:]
                    in_comment = True
        out.append("")
    if in_comment:
        raise ValueError(f"{source}: unclosed HTML comment (<!-- without -->)")
    return "\n".join(out[:-1])


def split_blocks(md):
    return [b.strip("\n") for b in re.split(r"\n\s*\n", md.strip()) if b.strip()]


def render_blocks(md, paragraph_class=None):
    out = []
    for block in split_blocks(md):
        if block.startswith("```"):
            lines = block.splitlines()
            lang = lines[0][3:].strip()
            code = "\n".join(lines[1:-1])
            cls = ' class="regex-box"' if lang == "regex" else ""
            out.append(f"<pre{cls}><code>{esc(code)}</code></pre>")
        elif all(line.startswith("- ") for line in block.splitlines()):
            items = "".join(f"<li>{render_inline(line[2:].strip())}</li>"
                            for line in block.splitlines())
            out.append(f"<ul>{items}</ul>")
        else:
            cls = f' class="{paragraph_class}"' if paragraph_class else ""
            text = " ".join(line.strip() for line in block.splitlines())
            out.append(f"<p{cls}>{render_inline(text)}</p>")
    return "\n".join(out)


def split_sections(body):
    intro, sections, current = [], [], None
    for line in body.splitlines():
        if line.startswith("## "):
            current = [line[3:].strip(), []]
            sections.append(current)
        elif current is None:
            intro.append(line)
        else:
            current[1].append(line)
    return "\n".join(intro).strip(), {h: "\n".join(ls).strip() for h, ls in sections}


def prose_blocks(md):
    return [b for b in split_blocks(md)
            if not LINK_ONLY_RE.match(b.strip())
            and not all(line.startswith("- ") and LINK_ONLY_RE.match(line[2:].strip())
                        for line in b.splitlines())]


def base_json_ld(meta):
    return [
        {"@context": "https://schema.org", "@type": "BreadcrumbList",
         "itemListElement": [
             {"@type": "ListItem", "position": 1, "name": "Главни приказ",
              "item": SITE_ORIGIN + "/"},
             {"@type": "ListItem", "position": 2,
              "name": "Решења за подршку ћирилици",
              "item": SITE_ORIGIN + "/common-errors/"},
             {"@type": "ListItem", "position": 3, "name": meta["title"],
              "item": meta["canonical"]}]},
        {"@context": "https://schema.org", "@type": "TechArticle",
         "headline": meta["title"], "description": meta["description"],
         "url": meta["canonical"], "inLanguage": "sr-Cyrl",
         "isPartOf": {"@type": "WebSite", "name": SITE_NAME,
                      "url": SITE_ORIGIN + "/"}},
    ]


def render_solutions_index(meta, body, analysis_date, ga_id):
    intro, sections = split_sections(body)
    json_ld = [
        {"@context": "https://schema.org", "@type": "BreadcrumbList",
         "itemListElement": [
             {"@type": "ListItem", "position": 1, "name": "Главни приказ",
              "item": SITE_ORIGIN + "/"},
             {"@type": "ListItem", "position": 2,
              "name": "Решења за подршку ћирилици", "item": meta["canonical"]}]},
        {"@context": "https://schema.org", "@type": "WebPage",
         "name": f"{meta['title']} — {SITE_NAME}", "description": meta["description"],
         "url": meta["canonical"], "inLanguage": "sr-Cyrl",
         "isPartOf": {"@type": "WebSite", "name": SITE_NAME, "url": SITE_ORIGIN + "/"}},
    ]
    groups = []
    for heading, content in sections.items():
        links = []
        for line in content.splitlines():
            line = line.strip()
            if not line.startswith("- "):
                continue
            m = re.fullmatch(r"- \[([^\]]+)\]\(([^)]+)\)", line)
            if not m:
                raise ValueError(f"{meta['slug']}: invalid solution link: {line}")
            links.append(f'<li><a class="solution-link" href="{esc(m.group(2))}">'
                         f'<span>{esc(m.group(1))}</span><span class="arrow">→</span></a></li>')
        groups.append('<div class="solution-group">\n'
                      f'<h2>{esc(heading)}</h2>\n'
                      '<ul class="solution-list">\n'
                      + "\n".join(links) + "\n</ul>\n</div>")
    title = f"{meta['title']} — {SITE_NAME}"
    return page_start(title, meta["description"], meta["canonical"], "../style.css",
                      analysis_date, ga_id, json_ld) + f"""
<main class="wrap">
<nav class="crumbs"><a href="../index.html">← Главни приказ</a><span class="sep">/</span><span class="here">{esc(meta["breadcrumb"])}</span></nav>
<h1>{esc(meta["title"])}</h1>
<p class="subtitle">{esc(meta["subtitle"])}</p>
<div class="prose">
{render_blocks(intro)}
</div>
<section class="solutions">
<div class="solutions-head">{esc(meta["solutions_head"])}</div>
{chr(10).join(groups)}
</section>
</main>
</body>
</html>
"""


def render_solution_detail(meta, body, analysis_date, ga_id, md_path):
    if not meta.get("demo"):
        raise ValueError(f"{meta['slug']}: missing demo field")
    demo = load_demo(md_path.parent / meta["demo"])
    _, sections = split_sections(body)
    for required in ("Проблем", "Решење", "Испробајте пример",
                     "Самосталан код за копирање"):
        if required not in sections:
            raise ValueError(f"{meta['slug']}: missing section {required!r}")

    hint_blocks = prose_blocks(sections["Испробајте пример"])
    hint_html = render_inline(" ".join(line.strip() for line in hint_blocks[0].splitlines()))
    extra_hints = "\n".join(render_blocks("\n\n".join(hint_blocks[1:])).splitlines())
    chips = demo["chips"] + "\n" if demo["chips"] else ""
    demo_section = (f'<p class="demo-hint">{hint_html}{chips}</p>\n'
                    + demo["form"]
                    + (("\n" + extra_hints) if extra_hints else ""))

    note_text = " ".join(line.strip()
                         for b in prose_blocks(sections["Самосталан код за копирање"])
                         for line in b.splitlines())
    title = f"{meta['title']} — {SITE_NAME}"
    return page_start(title, meta["description"], meta["canonical"], "../../style.css",
                      analysis_date, ga_id, base_json_ld(meta)) + f"""
<main class="wrap">
<nav class="crumbs"><a href="../../index.html">← Главни приказ</a><span class="sep">/</span><a href="../index.html">Решења</a><span class="sep">/</span><span class="here">{esc(meta["breadcrumb"])}</span></nav>
<article class="card solution-detail">
<div class="solution-detail-head">
<div class="detail-eyebrow">{esc(meta["eyebrow"])}</div>
<h1 class="solution-title">{esc(meta["title"])}</h1>
</div>
<div class="solution-body">
<h2>Проблем</h2>
{render_blocks(sections["Проблем"])}

<h2>Решење</h2>
{render_blocks(sections["Решење"])}

<h2>Испробајте пример</h2>
{demo_section}

<div class="snippet-head">
<h2>Самосталан код за копирање</h2>
<div class="snippet-actions">
{demo["actions"]}
</div>
</div>
<p class="snippet-note">{render_inline(note_text)}</p>
<pre class="code-block"><code id="solution-code">{demo["code"]}</code></pre>
</div>
</article>
</main>
{demo["extra_scripts"]}<script>{demo["demo_js"]}</script>
</body>
</html>
"""


def build_solution_page(md_path, analysis_date, ga_id=None):
    meta, body = parse_solution_md(md_path)
    if meta["template"] == "solutions_index":
        return render_solutions_index(meta, body, analysis_date, ga_id)
    if meta["template"] == "solution_detail":
        return render_solution_detail(meta, body, analysis_date, ga_id, md_path)
    raise ValueError(f"{md_path}: unknown template {meta['template']!r}")


def default_output_path(meta):
    sub = "" if meta["slug"] == "index" else meta["slug"]
    return WWW_DIR / "common-errors" / sub / "index.html"


def detect_analysis_date():
    dates = []
    for f in OUT_ROOT.glob("*/scorecard.json"):
        dates.append(json.loads(f.read_text(encoding="utf-8"))["generated_at"])
    return fmt_date(max(dates)) if dates else "нема података"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("md", nargs="+", type=Path,
                        help="Markdown file(s) from plan/common_problems/")
    parser.add_argument("-o", "--output", type=Path,
                        help="Output HTML path (only with a single input file)")
    args = parser.parse_args()
    if args.output and len(args.md) != 1:
        parser.error("-o/--output requires a single input file")

    analysis_date = detect_analysis_date()
    ga_id = load_analytics_id()
    for md_path in args.md:
        meta, _ = parse_solution_md(md_path)
        out = args.output or default_output_path(meta)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(build_solution_page(md_path, analysis_date, ga_id),
                       encoding="utf-8")
        print(f"generated: {out}")


if __name__ == "__main__":
    main()
