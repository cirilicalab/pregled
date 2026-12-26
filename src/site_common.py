"""Shared constants and HTML page shell for the static report site."""

import html
import json
import re
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent

OUT_ROOT = ROOT / "out"

WWW_DIR = ROOT / "www"

RES_DIR = ROOT / "www-resources"

SITELIST_PATH = ROOT / "sitelist" / "sitelist.txt"

DICTIONARY_PATH = ROOT / "sitelist" / "dictionary.tsv"

ANALYTICS_PATH = ROOT / "user" / "secrets" / "analytics.json"

SITE_ORIGIN = "https://pregled.cirilicalab.org"

SITE_NAME = "Ћирилица и интернет продавнице"

MONTHS = ["јануар", "фебруар", "март", "април", "мај", "јун",
          "јул", "август", "септембар", "октобар", "новембар", "децембар"]

def esc(value):
    return html.escape(str(value), quote=True)

def fmt_date(value):
    dt = datetime.fromisoformat(value)
    return f"{dt.day}. {MONTHS[dt.month - 1]} {dt.year}."

def iso_date(value):
    return datetime.fromisoformat(value).strftime("%Y-%m-%d")

def load_analytics_id(path=ANALYTICS_PATH):
    if not path.exists():
        return None
    ga_id = str(json.loads(path.read_text(encoding="utf-8"))
                .get("ga_measurement_id", "")).strip()
    return ga_id if re.fullmatch(r"G-[A-Z0-9]+", ga_id) else None

def json_ld_script(data):
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    return f'<script type="application/ld+json">{payload}</script>'

def page_start(title, description, canonical, css_href, analysis_date,
               ga_id=None, json_ld=None):
    ga = ""
    if ga_id:
        ga = f"""<script async src="https://www.googletagmanager.com/gtag/js?id={esc(ga_id)}"></script>
<script>
window.dataLayer = window.dataLayer || [];
function gtag(){{dataLayer.push(arguments);}}
gtag('js', new Date());
gtag('config', '{esc(ga_id)}');
</script>
"""
    ld = json_ld_script(json_ld) if json_ld else ""
    return f"""<!doctype html>
<html lang="sr-Cyrl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<meta name="theme-color" media="(prefers-color-scheme: light)" content="#f3f4f8">
<meta name="theme-color" media="(prefers-color-scheme: dark)" content="#0f111a">
<title>{esc(title)}</title>
<meta name="description" content="{esc(description)}">
<link rel="canonical" href="{esc(canonical)}">
<meta property="og:type" content="website">
<meta property="og:locale" content="sr_RS">
<meta property="og:site_name" content="{esc(SITE_NAME)}">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(description)}">
<meta property="og:url" content="{esc(canonical)}">
<meta property="og:image" content="{SITE_ORIGIN}/og-image.png">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta name="twitter:card" content="summary_large_image">
{ga}{ld}<link rel="stylesheet" href="{css_href}">
</head>
<body>
<header class="top"><div class="wrap top-row">
<div class="brand"><span class="logo"></span><div class="brand-text"><span class="brand-name">Ћирилица и интернет продавнице</span><a class="brand-org" href="https://cirilicalab.org" target="_blank" rel="noopener noreferrer">Ћирилица Лаб</a></div></div>
<div class="date">Последња анализа: {esc(analysis_date)}</div>
</div></header>
"""
