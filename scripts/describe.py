"""'What it does': the opening of Item 1 (Business) of the latest 10-K, quoted word for word.

Only re-downloads the 10-K when a new one is filed (the result is cached in data/raw/).
If the text can't be found reliably, returns None and the site says "Not available —
see the 10-K" with a link (never a made-up summary).
"""
from __future__ import annotations

import json
import re
from html.parser import HTMLParser

from scripts.sec import ROOT, user_agent

RAW = ROOT / "data" / "raw"
BLOCK = {"p", "div", "br", "tr", "li", "h1", "h2", "h3", "h4", "h5", "h6", "table"}


class _Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts, self.skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style") or (tag.startswith("ix:header")):
            self.skip += 1
        if tag in BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style") or tag.startswith("ix:header"):
            self.skip = max(0, self.skip - 1)
        if tag in BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def html_to_paragraphs(html: str) -> list[str]:
    p = _Text()
    p.feed(html)
    text = "".join(p.parts).replace("\xa0", " ")
    paras = [re.sub(r"\s+", " ", x).strip() for x in re.split(r"\n\s*\n|\n", text)]
    return [x for x in paras if x]


# "Item 1. Business", "ITEM 1 – BUSINESS", "Items 1 and 2. Business and Properties"
HEAD = re.compile(r"^items?\s*1(\s*(and|&)\s*2)?\.?\s*[-–—:]?\s*business(\s*(and|&)\s*properties)?[.:]?$", re.I)
NEXT_ITEM = re.compile(r"^item\s*1a\b", re.I)


def extract_business(paras: list[str], max_chars: int = 700) -> str | None:
    """Find the 'Item 1. Business' heading that starts the real section (not the table of
    contents) and return its first substantive paragraph(s), cut at a sentence end."""
    heads = [i for i, x in enumerate(paras) if HEAD.match(x)]
    for i in heads:
        out = []
        for x in paras[i + 1:i + 40]:
            if NEXT_ITEM.match(x):
                break
            # skip short sub-headings like "Overview", "General", "Company Overview"
            if len(x) < 80 or not re.search(r"[.!?]$", x):
                if out:
                    break
                continue
            if re.search(r"forward-looking|cautionary|safe harbor|voluntary disclosures|^references in this|^table of contents|"
                         r"fiscal year|52/53|53-week|52-week|^when used in this|unless otherwise (indicated|stated|noted)|^as used in this", x, re.I):  # boilerplate or calendar notes, not the business
                continue  # legal boilerplate, not a description of the business
            if len(x) < 260 and re.search(r"\b(was|were) (incorporated|organized|formed)\b|\bunder the (ticker )?symbol\b", x, re.I):
                continue  # a short note on where it was incorporated / listed says nothing about what it does
            out.append(x)
            if sum(len(o) for o in out) >= 300:
                break
        if out:
            text = " ".join(out)
            if len(text) > max_chars:
                cut = text[:max_chars]
                end = max(cut.rfind(". "), cut.rfind("? "), cut.rfind("! "))
                text = cut[:end + 1] if end > 150 else cut.rstrip() + "…"
            return text
    return None


def latest_10k(subs: dict) -> dict | None:
    r = subs["filings"]["recent"]
    for i, form in enumerate(r["form"]):
        if form == "10-K":
            return {"accn": r["accessionNumber"][i], "doc": r["primaryDocument"][i],
                    "filed": r["filingDate"][i], "period": r["reportDate"][i]}
    return None


def get_description(ticker: str, cik: int, subs: dict, fetch) -> dict | None:
    """fetch(url) -> text. Cached per 10-K accession in data/raw/<T>_business.json."""
    k = latest_10k(subs)
    if not k:
        return None
    cache = RAW / f"{ticker}_business.json"
    if cache.exists():
        c = json.loads(cache.read_text(encoding="utf-8"))
        if c.get("accn") == k["accn"]:
            return c
    url = f"https://www.sec.gov/Archives/edgar/data/{cik}/{k['accn'].replace('-', '')}/{k['doc']}"
    if fetch is None:  # offline build: use only what is cached
        return {**k, "url": url, "text": None}
    try:
        text = extract_business(html_to_paragraphs(fetch(url)))
    except Exception as e:  # network or parsing problem: show "not available", never guess
        print(f"!! {ticker}: could not read 10-K business section ({e})")
        text = None
    out = {**k, "url": url, "text": text}
    cache.write_text(json.dumps(out), encoding="utf-8")
    return out


def fetch_text(url: str) -> str:
    import gzip
    import time
    import urllib.request
    time.sleep(0.2)
    req = urllib.request.Request(url, headers={"User-Agent": user_agent(), "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        body = resp.read()
        if resp.headers.get("Content-Encoding") == "gzip":
            body = gzip.decompress(body)
    try:
        return body.decode("utf-8")
    except UnicodeDecodeError:
        return body.decode("cp1252", errors="replace")
