"""Loads interactive demo pieces for common-errors pages from sample files.

A solution page's frontmatter `demo` field holds a path (relative to the
page's .md file) to a sample file under plan/common_problems/samples/.
A sample file is plain HTML split into named sections by marker lines of
the form `<!-- @name -->`. Recognized sections:

  chips          quick-test buttons shown next to the demo hint (optional)
  form           demo markup injected under "Испробајте пример"
  actions        download/copy buttons shown above the code block
  code           raw standalone snippet; HTML-escaped on embed
  demo_js        script driving the demo page
  extra_scripts  additional script tags loaded before demo_js (optional)

Placeholders are substituted at load time:
  __CITIES_JSON__      compact JSON of www-resources/gradovi-srbija.json
  __COUNTRIES_JSON__   compact JSON of www-resources/drzave.json
  __NAME_PATTERN__, __ADDRESS_PATTERN__   from samples/patterns.json
"""

import html
import json
import re
from pathlib import Path

from site_common import RES_DIR

SAMPLES_DIR = Path(__file__).resolve().parent.parent / "plan" / "common_problems" / "samples"

GRADOVI_PATH = RES_DIR / "gradovi-srbija.json"
DRZAVE_PATH = RES_DIR / "drzave.json"
ULICE_PATH = RES_DIR / "ulice-srbija.json"

DATA_PLACEHOLDERS = {
    "__CITIES_JSON__": GRADOVI_PATH,
    "__COUNTRIES_JSON__": DRZAVE_PATH,
}

PATTERNS_PATH = SAMPLES_DIR / "patterns.json"

SECTION_RE = re.compile(r"^<!-- @([a-z_]+) -->$", re.M)


def load_gradovi():
    return json.loads(GRADOVI_PATH.read_text(encoding="utf-8"))


def load_drzave():
    return json.loads(DRZAVE_PATH.read_text(encoding="utf-8"))


def load_ulice():
    return json.loads(ULICE_PATH.read_text(encoding="utf-8"))


def _placeholder_values():
    values = {token: json.dumps(json.loads(path.read_text(encoding="utf-8")),
                                ensure_ascii=False, separators=(",", ":"))
              for token, path in DATA_PLACEHOLDERS.items()}
    values.update(json.loads(PATTERNS_PATH.read_text(encoding="utf-8")))
    return values


def load_demo(path):
    """Read a sample file and return the dict render_solution_detail embeds."""
    path = Path(path)
    if not path.is_file():
        raise ValueError(f"sample file not found: {path}")
    parts = SECTION_RE.split(path.read_text(encoding="utf-8"))
    if len(parts) < 3:
        raise ValueError(f"{path}: no <!-- @name --> sections found")
    sections = {name: content for name, content in zip(parts[1::2], parts[2::2])}

    def section(name):
        if name not in sections:
            raise ValueError(f"{path}: missing section <!-- @{name} -->")
        return sections[name].strip("\n")

    values = _placeholder_values()

    def subst(text):
        for token, value in values.items():
            text = text.replace(token, value)
        return text

    demo = {
        "chips": sections.get("chips", "").strip("\n"),
        "form": subst(section("form")),
        "actions": subst(section("actions")),
        "code": html.escape(subst(section("code")), quote=False),
        "demo_js": "\n" + subst(section("demo_js")) + "\n",
        "extra_scripts": sections.get("extra_scripts", "").strip("\n"),
    }
    if demo["extra_scripts"]:
        demo["extra_scripts"] += "\n"
    return demo
