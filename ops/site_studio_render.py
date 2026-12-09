"""Build a self-contained offline page from validated text and trusted controls."""
import base64
from hashlib import sha256
from html import escape
import os
from pathlib import Path
import tempfile

from site_studio_project import validate
from site_studio_design import display_colors

ASSETS = Path(__file__).with_name("site_studio_assets")


def section_markup(section, index):
    kind = section["kind"]
    parts = []
    for item in section["items"]:
        title, body = escape(item["title"]), escape(item["body"])
        if kind == "faq":
            parts.append(f"<details><summary>{title}</summary><p>{body}</p></details>")
        elif kind == "checklist":
            parts.append(f'<label class="check"><input type="checkbox"> <strong>{title}</strong><span>{body}</span></label>')
        else:
            parts.append(f"<article><h3>{title}</h3><p>{body}</p></article>")
    return (f'<section id="s{index}" class="content section-body"><h2>{escape(section["title"])}</h2>'
            f'<div>{"".join(parts)}</div></section>')


def catalog_markup(rows, budget):
    if not rows:
        return ""
    options = ['<option value="">All categories</option>']
    options.extend(f"<option>{escape(cat)}</option>" for cat in dict.fromkeys(r["category"] for r in rows))
    cards = []
    for row in rows:
        category, name, description = (escape(row[key]) for key in ("category", "name", "description"))
        cents = row["cents"]
        cards.append(f'<label class="gear" data-category="{category}" data-cents="{cents}">'
                     f'<input type="checkbox"><span><b>{name}</b><small>{description}</small>'
                     f'<em>{category} · \u0024{cents/100:,.2f}</em></span></label>')
    limit = f'<strong>Budget · \u0024{budget:,}</strong>' if budget else ""
    return (f'<section id="catalog" class="content" data-budget="{budget}">'
            f'<div class="catalog-head"><h2>Build your shortlist</h2>{limit}</div>'
            f'<div class="tools"><label>Search items<input type="search"></label>'
            f'<label>Category<select>{"".join(options)}</select></label></div>'
            f'<div class="grid">{"".join(cards)}</div><p id="empty" hidden>No matching items.</p>'
            '<div class="tally"><output aria-live="polite"></output>'
            '<button id="download" disabled>Download selection</button></div></section>')


def render(doc, rows, cover):
    validate(doc)
    css = (ASSETS / "site.css").read_text("utf8")
    design = doc.get("design", {"layout": "Editorial", "palette": None})
    layout = design["layout"].lower()
    credit = ""
    palette = design["palette"]
    if palette:
        variables = ";".join("--" + name + ":" + value for name, value in display_colors(palette).items())
        css += f"\n:root[data-layout][data-theme]{{color-scheme:{palette['mode']};{variables}}}"
        source = palette["source"]
        name = escape(source.split("/")[-1].replace("-", " ").title())
        credit = f'<a rel="noreferrer" href="{escape(source)}">{name} palette · 21st.dev</a>'
    script = (ASSETS / "site.js").read_text("utf8")
    digest = base64.b64encode(sha256(script.encode()).digest()).decode()
    policy = f"default-src 'none'; img-src data:; style-src 'unsafe-inline'; script-src 'sha256-{digest}'; base-uri 'none'; form-action 'none'"
    title, intro = escape(doc["title"]), escape(doc["intro"])
    img = ""
    if cover:
        img = '<img alt="" src="data:image/jpeg;base64,' + base64.b64encode(cover).decode() + '">'
    sections = "".join(section_markup(s, i) for i, s in enumerate(doc["sections"]))
    target, label = ("catalog", "Choose items") if rows else ("s0", "Open the guide")
    nav = '<a href="#catalog">Shortlist</a>' if rows else ""
    contents = ""
    if layout == "index":
        links = "".join(f'<a href="#s{i}">{escape(s["title"])} ↘</a>' for i,s in enumerate(doc["sections"]))
        contents = f'<nav class="contents" aria-label="Contents">{links}</nav>'
    return f"""<!doctype html>
<html lang="en" data-theme="{doc['theme']}" data-layout="{layout}"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="{policy}"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title><style>{css}</style></head><body>
<header id="top"><strong>{title}</strong><nav>{nav}<a href="#s0">Field guide</a></nav></header>
<main><div class="hero {'' if cover else 'plain'}"><div><h1>{title}</h1><p>{intro}</p>
<a class="cta" href="#{target}">{label} ↓</a></div>{img}</div>
{contents}{catalog_markup(rows, doc['budget'])}{sections}</main>
<footer><span>Made with VANCE</span>{credit}<a href="#top">Back to top ↑</a></footer>
<script>{script}</script></body></html>"""


def export(path, doc, rows, cover):
    target = Path(path)
    with tempfile.NamedTemporaryFile(dir=target.parent, suffix=".tmp", delete=False) as handle:
        staging = Path(handle.name)
        try:
            handle.write(render(doc, rows, cover).encode("utf8"))
        except BaseException:
            handle.close()
            staging.unlink(missing_ok=True)
            raise
    try:
        os.replace(staging, target)
    finally:
        staging.unlink(missing_ok=True)
