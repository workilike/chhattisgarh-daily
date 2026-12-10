#!/usr/bin/env python3
"""Chhattisgarh Daily: builds a fresh newspaper edition (Hindi + English) every run.

Uses only the Python standard library. News comes from Google News RSS
(headlines + links to the original publishers). Output goes to ./docs,
which GitHub Pages serves.
"""
import hashlib
import html
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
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


# Local newspapers whose headlines we list in their own block (headlines link to the paper).
# (name, website). Delete a line to drop a newspaper.
NEWSPAPERS = {
    "hi": [("दैनिक भास्कर", "bhaskar.com"), ("हरिभूमि", "haribhoomi.com"), ("नईदुनिया", "naidunia.jagran.com"),
           ("देशबंधु", "deshbandhu.co.in"), ("अमर उजाला", "amarujala.com"), ("ईटीवी भारत", "etvbharat.com"),
           ("IBC24", "ibc24.in"), ("लल्लूराम", "lalluram.com"), ("प्रभात खबर", "prabhatkhabar.com"),
           ("नवभारत टाइम्स", "navbharattimes.indiatimes.com")],
    "en": [("The Times of India", "timesofindia.indiatimes.com"), ("The Hitavada", "thehitavada.com"),
           ("The Hindu", "thehindu.com"), ("Hindustan Times", "hindustantimes.com"),
           ("ETV Bharat", "etvbharat.com"), ("Dainik Bhaskar", "bhaskar.com")],
}
MAX_PER_NEWSPAPER = 6

UI = {
    "hi": dict(
        tag="छत्तीसगढ़ की आज की ख़बरें",
        archive="पुराने अंक",
        other="English",
        updated="अपडेट",
        empty="आज इस खंड में कोई ख़बर नहीं मिली।",
        foot="सभी शीर्षक मूल प्रकाशकों से लिए गए हैं और उन्हीं की ख़बर से जुड़ते हैं। यह अंक हर सुबह अपने-आप बनता है।",
        more="आज की अन्य ख़बरें",
        pics="तस्वीरों में",
        credit="यह खबर {source} से ली गई है। सर्वाधिकार {source} के पास सुरक्षित हैं।",
        orig="मूल खबर यहाँ पढ़ें",
        f_paper="अखबार", all_papers="सभी अखबार", f_city="शहर", all_cities="सभी शहर",
        home="होम पर लौटें",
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
        pics="In pictures",
        credit="This story is from {source}. All rights remain with {source}.",
        orig="Read the original report",
        f_paper="Newspaper", all_papers="All newspapers", f_city="City", all_cities="All cities",
        home="Back to home",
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
    for wait in (0, 8, 25):  # Google returns 429 if asked too fast, so wait and retry
        time.sleep(wait + 1.5)
        try:
            with urllib.request.urlopen(req, timeout=25) as r:
                root = ET.fromstring(r.read())
            break
        except urllib.error.HTTPError as e:
            if e.code != 429 or wait == 25:
                raise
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
        if sid in ("raipur", "bilaspur"):
            for it in keep:
                it["place"] = label
        result.append((sid, label, keep))
    word = "छत्तीसगढ़" if lang == "hi" else "Chhattisgarh"
    for n, (name, domain) in enumerate(NEWSPAPERS[lang]):
        try:
            items = fetch(f"{word} site:{domain}", lang)
        except Exception as e:
            print(f"[warn] {lang}/{name}: {e}", file=sys.stderr)
            continue
        keep, local_seen = [], set()
        for it in items:
            key = re.sub(r"\W+", "", it["title"].lower())[:60]
            if key in local_seen:
                continue
            local_seen.add(key)
            it["source"] = name
            keep.append(it)
            if len(keep) >= MAX_PER_NEWSPAPER:
                break
        if keep:
            result.append((f"np{n}", name, keep))
    return result



# ------------------------------------------------------- publisher photo feeds
# Newspapers that gave permission to show their photos. Put a feed address OR a
# normal news-section page address; the script finds the feed on its own.
# (name, edition language, address, only-Chhattisgarh?, show full story on our page?)
# Set the last value to False for any newspaper whose permission covers only headlines/photos.
# (only-Chhattisgarh: True only if the feed is already 100% Chhattisgarh news.
#  False = keep only stories that mention Chhattisgarh or its cities)
# Patrika publishes a feed for the whole state and one for each Chhattisgarh city/district.
# (feed name, Hindi place name, English place name). Delete a line to drop that city.
PATRIKA_PLACES = [
    ("chhattisgarh-news", None, None),
    ("raipur-news", "रायपुर", "Raipur"),
    ("durg-news", "दुर्ग", "Durg"),
    ("bhilai-news", "भिलाई", "Bhilai"),
    ("bilaspur-news", "बिलासपुर", "Bilaspur"),
    ("korba-news", "कोरबा", "Korba"),
    ("raigarh-news", "रायगढ़", "Raigarh"),
    ("rajnandgaon-news", "राजनांदगांव", "Rajnandgaon"),
    ("jagdalpur-news", "जगदलपुर", "Jagdalpur"),
    ("ambikapur-news", "अंबिकापुर", "Ambikapur"),
    ("dhamtari-news", "धमतरी", "Dhamtari"),
    ("mahasamund-news", "महासमुंद", "Mahasamund"),
    ("janjgir-champa-news", "जांजगीर-चांपा", "Janjgir-Champa"),
    ("mungeli-news", "मुंगेली", "Mungeli"),
    ("kawardha-news", "कवर्धा", "Kawardha"),
    ("balod-news", "बालोद", "Balod"),
    ("bemetara-news", "बेमेतरा", "Bemetara"),
    ("baloda-bazar-news", "बलौदा बाजार", "Baloda Bazar"),
    ("gariaband-news", "गरियाबंद", "Gariaband"),
    ("kanker-news", "कांकेर", "Kanker"),
    ("kondagaon-news", "कोंडागांव", "Kondagaon"),
    ("narayanpur-news", "नारायणपुर", "Narayanpur"),
    ("dantewada-news", "दंतेवाड़ा", "Dantewada"),
    ("sukma-news", "सुकमा", "Sukma"),
    ("bijapur-news", "बीजापुर", "Bijapur"),
    ("surajpur-news", "सूरजपुर", "Surajpur"),
    ("koria-news", "कोरिया", "Koria"),
    ("balrampur-chattisgarh-news", "बलरामपुर", "Balrampur"),
    ("jashpur-nagar-news", "जशपुर", "Jashpur"),
]
# (name, edition language, feed address, only-Chhattisgarh?, show full story on our page?, place)
# Set "show full story" to False for a newspaper whose permission covers only headlines/photos.
PHOTO_SOURCES = [
    ("Patrika", "hi", f"https://cms.patrika.com/googlefeed/blog/location/{slug}", True, True, (hi, en))
    for slug, hi, en in PATRIKA_PLACES
] + [
    ("Loktej", "en", "https://english.loktej.com/tag/310/rss", True, False, None),
    # To add another newspaper: ask them for their RSS feed link and add a line here.
]
CG_WORDS = ["छत्तीसगढ़", "छत्तीसगढ", "रायपुर", "भिलाई", "दुर्ग", "बिलासपुर", "बस्तर", "रायगढ़", "कोरबा",
            "chhattisgarh", "raipur", "bhilai", "durg", "bilaspur", "bastar", "raigarh", "korba"]
IMG_RE = re.compile(r"<img[^>]+src=[\"']([^\"']+)[\"']", re.I)
LINK_TAG_RE = re.compile(r"<link[^>]+>", re.I)
MAX_PHOTOS_PER_SOURCE = 4


def _get(url, timeout=25):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 ChhattisgarhDaily/1.0",
                                               "Accept-Language": "hi,en;q=0.8"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _is_feed(data):
    head = data[:3000]
    return b"<rss" in head or b"<feed" in head or b"<rdf:RDF" in head or b"<urlset" in head


def find_feed(url):
    data = _get(url)
    if _is_feed(data):
        return data
    page = data.decode("utf-8", "ignore")
    for tag in LINK_TAG_RE.findall(page):
        if re.search(r"type=[\"']application/(rss|atom)\+xml", tag, re.I):
            m = re.search(r"href=[\"']([^\"']+)", tag)
            if m:
                return _get(urllib.parse.urljoin(url, html.unescape(m.group(1))))
    raise ValueError("no news feed found on that page")


def _local(tag):
    return tag.rsplit("}", 1)[-1]


def _parse_when(text):
    if not text:
        return None
    try:
        return parsedate_to_datetime(text).astimezone(IST)
    except Exception:
        pass
    try:
        d = datetime.fromisoformat(text.strip().replace("Z", "+00:00"))
        return (d if d.tzinfo else d.replace(tzinfo=IST)).astimezone(IST)
    except Exception:
        return None


def parse_photo_feed(data, source, cg_only):
    root = ET.fromstring(data)
    out = []
    for el in root.iter():
        if _local(el.tag) not in ("item", "entry", "url"):
            continue
        title = link = desc = when_s = img = ""
        for c in el.iter():
            if c is el:
                continue
            n = _local(c.tag)
            text = (c.text or "").strip()
            if n in ("content", "thumbnail", "enclosure", "image") and c.get("url"):
                typ = (c.get("type") or "").lower()
                if not img and (typ.startswith("image") or n in ("thumbnail", "image")
                                or re.search(r"\.(jpe?g|png|webp)(\?|$)", c.get("url"), re.I)):
                    img = c.get("url")
            elif n == "loc":
                if _local(el.tag) == "url" and not link and text:
                    link = text
                elif not img and text and re.search(r"\.(jpe?g|png|webp)(\?|$)", text, re.I):
                    img = text  # image:loc inside a news sitemap
            elif n == "title":
                title = title or text
            elif n == "link":
                link = link or (c.get("href") or text)
            elif n in ("description", "summary", "content", "encoded"):
                desc += c.text or ""
            elif n in ("pubDate", "published", "updated", "date", "publication_date"):
                when_s = when_s or text
        if not img:
            m = IMG_RE.search(html.unescape(desc)) or IMG_RE.search(desc)
            img = m.group(1) if m else ""
        if not (title and link and img):
            continue
        img = urllib.parse.urljoin(link, html.unescape(img)).replace("http://", "https://", 1)
        title = html.unescape(title)
        if not cg_only:
            text = (title + " " + desc).lower()
            if not any(w in text for w in CG_WORDS):
                continue
        when = _parse_when(when_s)
        if when and datetime.now(IST) - when > timedelta(days=3):
            continue
        out.append({"title": title, "link": link, "source": source, "when": when, "image": img})
    out.sort(key=lambda x: x["when"] or datetime.min.replace(tzinfo=IST), reverse=True)
    return out[:MAX_PHOTOS_PER_SOURCE]


def collect_photos(lang):
    lists = []
    for name, l, url, full in PAGE_SOURCES:
        if l != lang:
            continue
        try:
            items = read_listing(url, name, full)
            print(f"[photos] {name} (page): {len(items)} stories with photos")
            lists.append(items)
        except Exception as e:
            print(f"[warn] page {name}: {e}", file=sys.stderr)
    for name, l, url, cg_only, full, place in PHOTO_SOURCES:
        if l != lang:
            continue
        try:
            items = parse_photo_feed(find_feed(url), name, cg_only)
            for it in items:
                it["full"] = full
                it["place"] = ((place[0] if lang == "hi" else place[1]) if place else "") or ""
            print(f"[photos] {name}: {len(items)} stories with photos")
            lists.append(items)
        except Exception as e:  # a broken source must never break the edition
            print(f"[warn] photos {name}: {e}", file=sys.stderr)
    merged, seen, i = [], set(), 0
    while any(i < len(x) for x in lists):  # take turns between newspapers
        for x in lists:
            if i < len(x):
                key = re.sub(r"\W+", "", x[i]["title"].lower())[:60]
                if key not in seen:
                    seen.add(key)
                    merged.append(x[i])
        i += 1
    return merged




# ------------------------------------------- newspapers read from their web pages
# For newspapers without an RSS feed: the script opens their Chhattisgarh news page, follows the
# story links, and reads each story's headline, photo and text. Only use newspapers that gave you
# written permission. (name, edition language, news-section page, show full story on our page?)
# Pages marked "check" were not tested yet: the build log says whether each one worked.
PAGE_SOURCES = [
    ("Haribhoomi", "hi", "https://www.haribhoomi.com/state-local/chhattishgarh/news", True),
    ("Prabhat Khabar", "hi", "https://www.prabhatkhabar.com/chhattisgarh", True),
    ("Dainik Bhaskar", "hi", "https://www.bhaskar.com/local/chhattisgarh/", True),      # check
    ("Naidunia", "hi", "https://naidunia.jagran.com/chhattisgarh", True),                # check
    ("Deshbandhu", "hi", "https://www.deshbandhu.co.in/chhattisgarh", True),             # check
    ("IBC24", "hi", "https://www.ibc24.in/chhattisgarh", True),                          # check
]
MAX_PAGE_STORIES = 5
SKIP_FIRST_SEGMENTS = {"tag", "tags", "topic", "topics", "author", "authors", "video", "videos", "web-stories",
                       "photos", "photo-gallery", "search", "about-us", "privacy-policy", "contact-us", "epaper"}


class _Links(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.cur = None
        self.found = []

    def handle_starttag(self, t, a):
        a = dict(a)
        if t == "a" and a.get("href"):
            self.cur = {"href": a["href"], "text": [], "title": a.get("title", "")}
        elif t == "img" and self.cur is not None:
            self.cur["title"] = self.cur["title"] or a.get("alt", "")

    def handle_endtag(self, t):
        if t == "a" and self.cur is not None:
            self.found.append((self.cur["href"], " ".join("".join(self.cur["text"]).split()), self.cur["title"]))
            self.cur = None

    def handle_data(self, d):
        if self.cur is not None:
            self.cur["text"].append(d)


def candidate_links(page, base_url):
    host = urllib.parse.urlparse(base_url).netloc.replace("www.", "")
    base_path = urllib.parse.urlparse(base_url).path.rstrip("/")
    parser = _Links()
    parser.feed(page)
    seen, out = set(), []
    for href, text, title in parser.found:
        url = urllib.parse.urljoin(base_url, html.unescape(href)).split("#")[0]
        u = urllib.parse.urlparse(url)
        net = u.netloc.replace("www.", "")
        if not (net == host or net.endswith("." + host)):
            continue
        segs = [x for x in u.path.split("/") if x]
        if not segs or segs[0].lower() in SKIP_FIRST_SEGMENTS or u.path.rstrip("/") == base_path:
            continue
        if len(u.path) < 25 and not re.search(r"\d{5,}", u.path):
            continue
        if max(len(text), len(title)) < 20:
            continue
        key = u._replace(query="").geturl()
        if key in seen:
            continue
        seen.add(key)
        out.append(url)
    return out


def _meta(page, *names):
    for n in names:
        for pat in (r"<meta[^>]+(?:property|name)=[\"']%s[\"'][^>]*content=[\"']([^\"']*)",
                    r"<meta[^>]+content=[\"']([^\"']*)[\"'][^>]*(?:property|name)=[\"']%s[\"']"):
            m = re.search(pat % re.escape(n), page, re.I)
            if m and m.group(1).strip():
                return html.unescape(m.group(1).strip())
    return ""


def _clean_title(title, name, host):
    brand = {name.lower(), host.split(".")[0].lower()}
    for sep in (" | ", " - ", " – ", " : "):
        if sep in title:
            head, tail = title.rsplit(sep, 1)
            if len(head) >= 15 and len(tail) <= 30 and (sep == " | " or any(b in tail.lower() for b in brand)):
                title = head
    return title.strip()


def read_listing(url, name, full):
    host = urllib.parse.urlparse(url).netloc.replace("www.", "")
    links = candidate_links(_get(url).decode("utf-8", "ignore"), url)
    out = []
    for link in links[: MAX_PAGE_STORIES * 3]:
        if len(out) >= MAX_PAGE_STORIES:
            break
        try:
            time.sleep(1)
            page = _get(link).decode("utf-8", "ignore")
        except Exception as e:
            print(f"[warn] page {name}: {e}", file=sys.stderr)
            continue
        title = _clean_title(html.unescape(_meta(page, "og:title", "twitter:title")), name, host)
        img = _meta(page, "og:image", "twitter:image")
        if not (title and img and len(title) >= 15):
            continue
        img = urllib.parse.urljoin(link, img).replace("http://", "https://", 1)
        when = _parse_when(_meta(page, "article:published_time", "datePublished", "og:updated_time"))
        if when and datetime.now(IST) - when > timedelta(days=3):
            continue
        out.append({"title": title, "link": link, "source": name, "when": when, "image": img,
                    "full": full, "place": "", "paras": paragraphs_from_html(page) if full else None})
    return out


# ---------------------------------------------------------- full story pages
class _Paras(HTMLParser):
    SKIP = {"script", "style", "nav", "footer", "header", "aside", "form", "noscript", "svg"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.skip = self.art = 0
        self.p = None
        self.in_art, self.all = [], []

    def handle_starttag(self, t, a):
        if t in self.SKIP:
            self.skip += 1
        elif t == "article":
            self.art += 1
        elif t == "p" and not self.skip:
            self.p = []

    def handle_endtag(self, t):
        if t in self.SKIP and self.skip:
            self.skip -= 1
        elif t == "article" and self.art:
            self.art -= 1
        elif t == "p" and self.p is not None:
            txt = " ".join("".join(self.p).split())
            self.p = None
            if len(txt) >= 25:
                self.all.append(txt)
                if self.art:
                    self.in_art.append(txt)

    def handle_data(self, d):
        if self.p is not None and not self.skip:
            self.p.append(d)


def extract_article(url):
    """Return the story as a list of paragraphs, or None if it can't be read cleanly."""
    return paragraphs_from_html(_get(url).decode("utf-8", "ignore"))


def paragraphs_from_html(page):
    paras = []
    for blob in re.findall(r"<script[^>]+application/ld\+json[^>]*>(.*?)</script>", page, re.S | re.I):
        try:
            data = json.loads(blob)
        except Exception:
            continue
        stack = [data]
        while stack and not paras:
            d = stack.pop()
            if isinstance(d, list):
                stack.extend(d)
            elif isinstance(d, dict):
                body = d.get("articleBody")
                if isinstance(body, str) and len(body) > 300:
                    body = html.unescape(re.sub(r"<[^>]+>", "\n", body))
                    paras = [" ".join(x.split()) for x in body.split("\n") if x.strip()]
                else:
                    stack.extend(d.values())
        if paras:
            break
    if not paras:
        p = _Paras()
        p.feed(page)
        paras = p.in_art or p.all
    paras = paras[:80]
    return paras if len(" ".join(paras)) >= 400 else None


def render_story(lang, it, paras):
    u = UI[lang]
    home = "index.html" if lang == "hi" else "en.html"
    body = "".join(f"<p>{esc(x)}</p>" for x in paras)
    img = (f"<img src='{esc(it['image'])}' alt='' referrerpolicy='no-referrer' onerror=\"this.remove()\">"
           if it.get("image") else "")
    when = f"{nice_date(it['when'], lang)}, {hhmm(it['when'])}" if it.get("when") else ""
    credit = esc(u["credit"].format(source=it["source"]))
    return f"""<!doctype html>
<html lang="{lang}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(it['title'])} | {esc(SITE_NAME[lang])}</title>
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="{FONTS}">
<style>{CSS}</style></head><body>
<header class="mast"><div class="wrap"><div class="bar"><a href="../{home}"><b>{esc(SITE_NAME[lang])}</b></a>
<nav><a href="../{home}">{esc(u['home'])}</a></nav></div></div></header>
<main class="wrap"><article class="story">
<h1>{esc(it['title'])}</h1>
<div class="meta"><b>{esc(it['source'])}</b>{' &nbsp;|&nbsp; ' + esc(when) if when else ''}</div>
{img}{body}
<div class="credit"><p>{credit}</p>
<p><a href="{esc(it['link'])}" target="_blank" rel="noopener noreferrer"><b>{esc(u['orig'])}</b></a></p></div>
</article></main></body></html>"""


def build_story_pages(items, lang):
    d = OUT / "story"
    d.mkdir(parents=True, exist_ok=True)
    for it in items:
        if not it.get("full"):
            continue
        sid = hashlib.sha1(it["link"].encode()).hexdigest()[:12]
        f = d / f"{sid}.html"
        if not f.exists():
            try:
                paras = it.get("paras")
                if "paras" not in it:
                    time.sleep(1)
                    paras = extract_article(it["link"])
            except Exception as e:
                print(f"[warn] story {it['source']}: {e}", file=sys.stderr)
                continue
            if not paras:
                print(f"[info] story kept as a link (text not readable): {it['link']}")
                continue
            f.write_text(render_story(lang, it, paras), encoding="utf-8")
            print(f"[story] saved: {it['title'][:50]}")
        it["page"] = f"story/{sid}.html"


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
.lead img,.card img{width:100%;display:block;object-fit:cover;background:#dbe2d2}
.lead img{aspect-ratio:16/9;margin-bottom:12px}
.card{display:block}
.card img{aspect-ratio:16/10;margin-bottom:8px}
.sec.wide{grid-column:1/-1}
.pics{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:22px 26px;padding-top:14px}
.story{max-width:720px;margin:0 auto;padding:30px 0 50px}
.story h1{font:700 clamp(26px,5vw,38px)/1.35 'Noto Serif Devanagari','Source Serif 4',Georgia,serif;margin:0 0 10px}
.story img{width:100%;aspect-ratio:16/9;object-fit:cover;display:block;margin:16px 0 20px;background:#dbe2d2}
.story p{font-size:19px;line-height:1.85;margin:0 0 18px}
.credit{margin-top:34px;padding:14px 18px;border-left:5px solid var(--green);background:var(--card)}
.credit p{font-size:16px;margin:4px 0;color:var(--mute)}
.credit a{color:var(--red)}
.filters{display:flex;gap:10px 22px;flex-wrap:wrap;padding:16px 0 0}
.filters label{font-size:15px;color:var(--mute)}
.filters select{margin-left:8px;font:inherit;padding:6px 10px;border:1px solid var(--rule);background:var(--card);color:var(--ink);border-radius:4px;max-width:62vw}
[hidden]{display:none!important}
.banner{display:block;width:100%;height:clamp(84px,14vw,150px)}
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


BANNER = """<svg class="banner" viewBox="0 0 1200 150" preserveAspectRatio="xMidYMax slice" role="img" aria-label="Illustration of Chhattisgarh: hills, sal forest and paddy fields" xmlns="http://www.w3.org/2000/svg">
<rect width="1200" height="150" fill="#e3ecd8"/>
<circle cx="930" cy="58" r="30" fill="#a3341f"/>
<path d="M0 100 L120 52 L230 92 L360 40 L500 96 L640 56 L780 98 L920 62 L1060 94 L1200 58 L1200 150 L0 150Z" fill="#a9bf9d"/>
<path d="M0 118 L160 80 L300 112 L460 74 L620 114 L790 82 L950 116 L1100 84 L1200 108 L1200 150 L0 150Z" fill="#6f9a73"/>
<defs><g id="t"><rect x="-2" y="0" width="4" height="26"/><ellipse cx="0" cy="-6" rx="13" ry="20"/></g></defs>
<g fill="#2e5a38">
<use href="#t" x="90" y="100"/><use href="#t" x="140" y="106" transform="translate(0 -4)"/>
<use href="#t" x="330" y="104"/><use href="#t" x="372" y="108"/><use href="#t" x="410" y="102"/>
<use href="#t" x="640" y="106"/><use href="#t" x="684" y="102"/>
<use href="#t" x="1010" y="104"/><use href="#t" x="1056" y="108"/><use href="#t" x="1100" y="102"/>
</g>
<rect y="124" width="1200" height="26" fill="#2e5a38"/>
<g stroke="#a9c27a" stroke-width="2" fill="none" opacity=".8">
<path d="M0 132 Q300 126 600 132 T1200 132"/><path d="M0 141 Q300 135 600 141 T1200 141"/>
</g>
</svg>"""

FONTS = ("https://fonts.googleapis.com/css2?family=Hind:wght@400;600"
         "&family=Noto+Serif+Devanagari:wght@600;700&family=Source+Serif+4:wght@600;700&display=swap")


FILTER_JS = """<script>
(function(){var fs=document.getElementById('fs'),fp=document.getElementById('fp');if(!fs||!fp)return;
function run(){var s=fs.value,p=fp.value;
document.querySelectorAll('.fi').forEach(function(e){e.hidden=!((!s||e.dataset.s===s)&&(!p||e.dataset.p===p));});
document.querySelectorAll('section.sec').forEach(function(c){var a=c.querySelectorAll('.fi');if(!a.length)return;
var any=false;a.forEach(function(e){if(!e.hidden)any=true;});c.hidden=!any;});
var f=document.querySelector('.front');if(f){f.hidden=(s||p)&&!f.querySelector('.fi:not([hidden])');}}
fs.onchange=run;fp.onchange=run;})();
</script>"""


def esc(s):
    return html.escape("" if s is None else str(s), quote=True)


def hhmm(w):
    return w.strftime("%H:%M") if w else ""


def meta(it):
    parts = []
    if it["source"]:
        parts.append(f"<b>{esc(it['source'])}</b>")
    if it.get("place"):
        parts.append(esc(it["place"]))
    if it["when"]:
        parts.append(hhmm(it["when"]))
    return f"<div class='meta'>{' &nbsp;|&nbsp; '.join(parts)}</div>" if parts else ""


def fa(it):
    return f" data-s='{esc(it.get('source', ''))}' data-p='{esc(it.get('place', ''))}'"


def li(it):
    return (f"<li class='fi'{fa(it)}><a href='{esc(it['link'])}' target='_blank' rel='noopener noreferrer'>"
            f"<span class='t'>{esc(it['title'])}</span>{meta(it)}</a></li>")


def pic(it):
    if not it.get("image"):
        return ""
    return (f"<img src='{esc(it['image'])}' alt='' loading='lazy' referrerpolicy='no-referrer' "
            f"onerror=\"this.remove()\">")


def href(it, base=""):
    if it.get("page"):
        return base + it["page"], ""
    return it["link"], " target='_blank' rel='noopener noreferrer'"


def card(it, base=""):
    h, t = href(it, base)
    return (f"<a class='card fi'{fa(it)} href='{esc(h)}'{t}>"
            f"{pic(it)}<span class='t'>{esc(it['title'])}</span>{meta(it)}</a>")


def nice_date(d, lang):
    u = UI[lang]
    return f"{u['days'][d.weekday()]}, {d.day} {u['months'][d.month - 1]} {d.year}"


def render(lang, data, now, base="", photos=None):
    u = UI[lang]
    photos = photos or []
    other = "en.html" if lang == "hi" else "index.html"
    top = next((items for sid, _, items in data if sid == "top"), [])
    if photos:
        lead, side, more = photos[0], top[:5], top[5:]
    else:
        lead, side, more = (top[0] if top else None), top[1:6], top[6:]

    front = ""
    if lead:
        lh, lt = href(lead, base)
        front = (f"<div class='front'><article class='lead'>"
                 f"<a href='{esc(lh)}'{lt}>"
                 f"{pic(lead)}<h2>{esc(lead['title'])}</h2>{meta(lead)}</a></article>"
                 f"<aside class='side'><ul class='list'>{''.join(li(i) for i in side)}</ul></aside></div>")


    srcs, places = {}, {}
    for it in list(photos) + [i for _, _, items in data for i in items]:
        if it.get("source"):
            srcs[it["source"]] = srcs.get(it["source"], 0) + 1
        if it.get("place"):
            places[it["place"]] = places.get(it["place"], 0) + 1

    def opts(d):
        return "".join(f"<option value='{esc(k)}'>{esc(k)} ({v})</option>"
                       for k, v in sorted(d.items(), key=lambda kv: (-kv[1], kv[0]))[:60])

    filters = (f"<div class='filters'><label>{esc(u['f_paper'])}<select id='fs'>"
               f"<option value=''>{esc(u['all_papers'])}</option>{opts(srcs)}</select></label>"
               f"<label>{esc(u['f_city'])}<select id='fp'><option value=''>{esc(u['all_cities'])}</option>"
               f"{opts(places)}</select></label></div>")

    blocks = []
    if photos[1:25]:
        cards = ''.join(card(i, base) for i in photos[1:25])
        blocks.append(f"<section class='sec wide'><h3 class='sh'>{esc(u['pics'])}</h3><div class='pics'>{cards}</div></section>")
    if more:
        blocks.append(f"<section class='sec'><h3 class='sh'>{esc(u['more'])}</h3>"
                      f"<ul class='list'>{''.join(li(i) for i in more)}</ul></section>")
    for sid, label, items in data:
        if sid == "top":
            continue
        if not items and sid.startswith("np"):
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
</div>{BANNER}</header>
<main class="wrap">{filters}{front}<div class="grid">{''.join(blocks)}</div></main>
<footer><div class="wrap">{esc(u['foot'])}</div></footer>
{FILTER_JS}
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
        photos = collect_photos(lang)
        build_story_pages(photos[:25], lang)
        total = sum(len(items) for _, _, items in data) + len(photos)
        if total == 0:
            print(f"[error] no stories for {lang}; keeping the previous edition", file=sys.stderr)
            continue
        (OUT / latest).write_text(render(lang, data, now, photos=photos), encoding="utf-8")
        (OUT / "archive" / f"{stamp}-{lang}.html").write_text(render(lang, data, now, base="../", photos=photos), encoding="utf-8")
        print(f"{lang}: {total} stories")
        built += 1
    (OUT / "archive.html").write_text(render_archive(now), encoding="utf-8")
    (OUT / ".nojekyll").write_text("")
    if built == 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
