#!/usr/bin/env python3
"""Chhattisgarh Daily: builds a fresh newspaper edition (Hindi + English) every run.

Uses only the Python standard library. News comes from Google News RSS
(headlines + links to the original publishers). Output goes to ./docs,
which GitHub Pages serves.
"""
import html
import re
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

# ----------------------------------------------------------------- settings
SITE_NAME = {"hi": "छत्तीसगढ़ डेली", "en": "Chhattisgarh Daily"}
OUT = Path("docs")
MAX_PER_SECTION = 8
IST = timezone(timedelta(hours=5, minutes=30))

# (id, Hindi label, English label, Hindi search, English search)
# Edit this list to add, remove or rename sections.
SECTIONS = [
    ("top", "मुख्य खबरें", "Top stories", "छत्तीसगढ़", "Chhattisgarh"),
    ("raipur", "रायपुर", "Raipur", "रायपुर", "Raipur"),
    ("durg", "दुर्ग-भिलाई", "Durg-Bhilai", "दुर्ग भिलाई", "Durg Bhilai"),
    ("bilaspur", "बिलासपुर", "Bilaspur", "बिलासपुर", "Bilaspur Chhattisgarh"),
    ("politics", "राजनीति", "Politics", "छत्तीसगढ़ राजनीति", "Chhattisgarh politics"),
    ("crime", "अपराध", "Crime", "छत्तीसगढ़ पुलिस अपराध", "Chhattisgarh police crime"),
    ("sports", "खेल", "Sports", "छत्तीसगढ़ खेल", "Chhattisgarh sports"),
    ("jobs", "रोजगार", "Jobs", "छत्तीसगढ़ भर्ती नौकरी", "Chhattisgarh recruitment jobs"),
    ("weather", "मौसम", "Weather", "छत्तीसगढ़ मौसम", "Chhattisgarh weather"),
]

UI = {
    "hi": dict(
        tag="छत्तीसगढ़ की आज की ख़बरें",
        archive="पुराने अंक",
        other="English",
        updated="अपडेट",
        empty="आज इस खंड में कोई ख़बर नहीं मिली।",
        foot="सभी शीर्षक मूल प्रकाशकों से लिए गए हैं और उन्हीं की ख़बर से जुड़ते हैं। यह अंक हर सुबह अपने-आप बनता है।",
        more="आज की अन्य ख़बरें",
        hl="hi", ceid="IN:hi",
        months=["जनवरी", "फ़रवरी", "मार्च", "अप्रैल", "मई", "जून", "जुलाई",
                "अगस्त", "सितंबर", "अक्टूबर", "नवंबर", "दिसंबर"],
        days=["सोमवार", "मंगलवार", "बुधवार", "गुरुवार", "शुक्रवार", "शनिवार", "रविवार"],
    ),
    "en": dict(
        tag="Today's news from Chhattisgarh",
        archive="Past editions",
        other="हिन्दी",
        updated="Updated",
        empty="No stories found in this section today.",
        foot="All headlines come from their original publishers and link to their reports. This edition is compiled automatically every morning.",
        more="More from today",
        hl="en", ceid="IN:en",
        months=["January", "February", "March", "April", "May", "June", "July",
                "August", "September", "October", "November", "December"],
        days=["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
    ),
}


# ------------------------------------------------------------------ fetching
def fetch(query, lang):
    u = UI[lang]
    params = {"q": f"{query} when:1d", "hl": u["hl"], "gl": "IN", "ceid": u["ceid"]}
    url = "https://news.google.com/rss/search?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 ChhattisgarhDaily/1.0"})
    with urllib.request.urlopen(req, timeout=25) as r:
        root = ET.fromstring(r.read())
    items = []
    for it in root.iter("item"):
        title = (it.findtext("title") or "").strip()
        link = (it.findtext("link") or "").strip()
        src_el = it.find("source")
        source = (src_el.text or "").strip() if src_el is not None else ""
        if source and title.endswith(" - " + source):
            title = title[: -len(source) - 3].strip()
        elif " - " in title and not source:
            title, source = title.rsplit(" - ", 1)
        try:
            when = parsedate_to_datetime(it.findtext("pubDate")).astimezone(IST)
        except Exception:
            when = None
        if title and link:
            items.append({"title": title, "link": link, "source": source, "when": when})
    items.sort(key=lambda x: x["when"] or datetime.min.replace(tzinfo=IST), reverse=True)
    return items


def collect(lang):
    seen, result = set(), []
    for sid, hi_l, en_l, hi_q, en_q in SECTIONS:
        label = hi_l if lang == "hi" else en_l
        query = hi_q if lang == "hi" else en_q
        try:
            items = fetch(query, lang)
        except Exception as e:  # one failing feed must not break the edition
            print(f"[warn] {lang}/{sid}: {e}", file=sys.stderr)
            items = []
        keep = []
        for it in items:
            key = re.sub(r"\W+", "", it["title"].lower())[:60]
            if key in seen:
                continue
            seen.add(key)
            keep.append(it)
            if len(keep) >= MAX_PER_SECTION + (4 if sid == "top" else 0):
                break
        result.append((sid, label, keep))
    return result


# ----------------------------------------------------------------- rendering
CSS = """
:root{--paper:#f4f6f0;--ink:#1c211b;--mute:#5d665a;--rule:#cfd6c8;--red:#a3341f;--green:#2e5a38;--card:#fbfcf8}
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--paper);color:var(--ink);font:17px/1.6 'Hind','Source Sans 3',system-ui,sans-serif}
a{color:inherit;text-decoration:none}
a:hover h2,a:hover h3,a:hover .t{text-decoration:underline;text-decoration-color:var(--red);text-underline-offset:3px}
a:focus-visible{outline:3px solid var(--red);outline-offset:2px}
.wrap{max-width:1120px;margin:0 auto;padding:0 20px}
header.mast{border-bottom:6px solid var(--green);background:var(--card)}
.bar{display:flex;justify-content:space-between;align-items:center;gap:12px;padding:10px 0;font-size:15px;color:var(--mute);flex-wrap:wrap}
.bar nav{display:flex;gap:18px}
.bar nav a{color:var(--green);font-weight:600}
h1.name{margin:6px 0 2px;text-align:center;font:700 clamp(38px,8vw,76px)/1.15 'Noto Serif Devanagari','Source Serif 4',Georgia,serif;color:var(--red);letter-spacing:-.01em}
.tag{text-align:center;margin:0 0 16px;color:var(--mute);font-size:16px}
.dateline{display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap;border-top:1px solid var(--rule);padding:8px 0 10px;font-size:15px;font-weight:600}
.front{display:grid;grid-template-columns:minmax(0,1.6fr) minmax(0,1fr);gap:36px;padding:28px 0 8px}
.lead h2{font:700 clamp(28px,4.6vw,42px)/1.3 'Noto Serif Devanagari','Source Serif 4',Georgia,serif;margin:0 0 10px}
.meta{font-size:14px;color:var(--mute)}
.meta b{color:var(--green);font-weight:600}
.side{border-left:1px solid var(--rule);padding-left:28px}
.side h3.sh{margin:0 0 6px}
ul.list{list-style:none;margin:0;padding:0}
ul.list li{padding:11px 0;border-bottom:1px solid var(--rule)}
ul.list li:last-child{border-bottom:0}
.t{font:600 18px/1.45 'Noto Serif Devanagari','Source Serif 4',Georgia,serif;display:block}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(310px,1fr));gap:30px 36px;padding:24px 0 40px}
section.sec h3.sh{margin:0 0 4px;padding-bottom:6px;border-bottom:3px solid var(--green);font:700 22px/1.3 'Noto Serif Devanagari','Source Serif 4',Georgia,serif;color:var(--green)}
.empty{color:var(--mute);font-size:15px;padding:10px 0}
footer{border-top:1px solid var(--rule);padding:20px 0 40px;color:var(--mute);font-size:14px}
@media(max-width:780px){.front{grid-template-columns:1fr;gap:10px}.side{border-left:0;padding-left:0;border-top:1px solid var(--rule);padding-top:14px}}
"""

FONTS = ("https://fonts.googleapis.com/css2?family=Hind:wght@400;600"
         "&family=Noto+Serif+Devanagari:wght@600;700&family=Source+Serif+4:wght@600;700&display=swap")


def esc(s):
    return html.escape(s, quote=True)


def hhmm(w):
    return w.strftime("%H:%M") if w else ""


def meta(it):
    parts = []
    if it["source"]:
        parts.append(f"<b>{esc(it['source'])}</b>")
    if it["when"]:
        parts.append(hhmm(it["when"]))
    return f"<div class='meta'>{' &nbsp;|&nbsp; '.join(parts)}</div>" if parts else ""


def li(it):
    return (f"<li><a href='{esc(it['link'])}' target='_blank' rel='noopener noreferrer'>"
            f"<span class='t'>{esc(it['title'])}</span>{meta(it)}</a></li>")


def nice_date(d, lang):
    u = UI[lang]
    return f"{u['days'][d.weekday()]}, {d.day} {u['months'][d.month - 1]} {d.year}"


def render(lang, data, now, base=""):
    u = UI[lang]
    other = "en.html" if lang == "hi" else "index.html"
    top = next((items for sid, _, items in data if sid == "top"), [])
    lead = top[0] if top else None
    side = top[1:6]
    more = top[6:]

    front = ""
    if lead:
        front = (f"<div class='front'><article class='lead'>"
                 f"<a href='{esc(lead['link'])}' target='_blank' rel='noopener noreferrer'>"
                 f"<h2>{esc(lead['title'])}</h2>{meta(lead)}</a></article>"
                 f"<aside class='side'><ul class='list'>{''.join(li(i) for i in side)}</ul></aside></div>")

    blocks = []
    if more:
        blocks.append(f"<section class='sec'><h3 class='sh'>{esc(u['more'])}</h3>"
                      f"<ul class='list'>{''.join(li(i) for i in more)}</ul></section>")
    for sid, label, items in data:
        if sid == "top":
            continue
        body = (f"<ul class='list'>{''.join(li(i) for i in items)}</ul>" if items
                else f"<p class='empty'>{esc(u['empty'])}</p>")
        blocks.append(f"<section class='sec' id='{sid}'><h3 class='sh'>{esc(label)}</h3>{body}</section>")

    return f"""<!doctype html>
<html lang="{lang}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(SITE_NAME[lang])} | {esc(nice_date(now, lang))}</title>
<meta name="description" content="{esc(u['tag'])}">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="{FONTS}">
<style>{CSS}</style></head><body>
<header class="mast"><div class="wrap">
<div class="bar"><span>{esc(SITE_NAME[lang])}</span>
<nav><a href="{base}{other}">{esc(u['other'])}</a><a href="{base}archive.html">{esc(u['archive'])}</a></nav></div>
<h1 class="name">{esc(SITE_NAME[lang])}</h1>
<p class="tag">{esc(u['tag'])}</p>
<div class="dateline"><span>{esc(nice_date(now, lang))}</span><span>{esc(u['updated'])}: {now.strftime('%H:%M')} IST</span></div>
</div></header>
<main class="wrap">{front}<div class="grid">{''.join(blocks)}</div></main>
<footer><div class="wrap">{esc(u['foot'])}</div></footer>
</body></html>"""


def render_archive(now):
    rows = {"hi": [], "en": []}
    for p in sorted((OUT / "archive").glob("*-*.html"), reverse=True):
        m = re.match(r"(\d{4}-\d{2}-\d{2})-(hi|en)\.html", p.name)
        if m:
            rows[m.group(2)].append(m.group(1))
    dates = sorted(set(rows["hi"]) | set(rows["en"]), reverse=True)
    items = []
    for d in dates:
        links = []
        if d in rows["hi"]:
            links.append(f"<a href='archive/{d}-hi.html'>हिन्दी</a>")
        if d in rows["en"]:
            links.append(f"<a href='archive/{d}-en.html'>English</a>")
        items.append(f"<li><span class='t'>{d}</span><div class='meta'>{' &nbsp;|&nbsp; '.join(links)}</div></li>")
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Past editions | Chhattisgarh Daily</title>
<link rel="stylesheet" href="{FONTS}"><style>{CSS}</style></head><body>
<header class="mast"><div class="wrap"><div class="bar"><span>Chhattisgarh Daily</span>
<nav><a href="index.html">हिन्दी</a><a href="en.html">English</a></nav></div>
<h1 class="name">Past editions</h1></div></header>
<main class="wrap"><ul class="list" style="padding:24px 0 40px">{''.join(items)}</ul></main></body></html>"""


# ---------------------------------------------------------------------- main
def main():
    now = datetime.now(IST)
    stamp = now.strftime("%Y-%m-%d")
    (OUT / "archive").mkdir(parents=True, exist_ok=True)
    built = 0
    for lang, latest in (("hi", "index.html"), ("en", "en.html")):
        data = collect(lang)
        total = sum(len(items) for _, _, items in data)
        if total == 0:
            print(f"[error] no stories for {lang}; keeping the previous edition", file=sys.stderr)
            continue
        (OUT / latest).write_text(render(lang, data, now), encoding="utf-8")
        (OUT / "archive" / f"{stamp}-{lang}.html").write_text(render(lang, data, now, base="../"), encoding="utf-8")
        print(f"{lang}: {total} stories")
        built += 1
    (OUT / "archive.html").write_text(render_archive(now), encoding="utf-8")
    (OUT / ".nojekyll").write_text("")
    if built == 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
