"""Word-for-word quotes from recent event filings, so "What happened recently?" says what
actually happened (e.g. an acquisition), not just an item code.

- 8-K: for each item (except 9.01 exhibits), the first sentence(s) of that item's text.
- S-1 / S-3 / S-3ASR: the first sentence describing who may sell (the company or existing holders).
Cached per filing in data/raw/text/<accession>.json. If text can't be found, no quote is
shown (never a made-up summary).
"""
from __future__ import annotations

import json
import re

from scripts.describe import html_to_paragraphs
from scripts.sec import ROOT

CACHE = ROOT / "data" / "raw" / "text"
ITEM_HEAD = re.compile(r"^item\s*(\d\.\d\d)\b[\s.:\-–—]*", re.I)
REG_KEY = re.compile(r"\b(selling (stock|share|security)holders?|we may (offer|sell|issue)|may offer and sell|"
                     r"may from time to time offer|offered by the selling)\b", re.I)
# Sentence boundary: . ! ? then space then a capital letter / quote / bracket — not after "Inc." etc.
ABBREV = ("Inc.", "Co.", "No.", "Corp.", "Ltd.", "U.S.", "S.A.", "N.V.", "L.P.", "Mr.", "Ms.", "Dr.")


# "Plan B. The …", "Class A. Holders …": here the single letter really ends the sentence
LETTER_LABELS = {"plan", "series", "class", "appendix", "exhibit", "schedule", "part", "note", "annex", "tier", "level",
                 "item", "option", "tranche", "group", "section", "phase", "table", "rule", "attachment"}


def _ends_with_initial(chunk: str) -> bool:
    """Does the text stop inside a name: 'Jane M.' (Doe) or 'J.P.' (Morgan)?"""
    if re.search(r"(^|\s)([A-Z]\.){2,}$", chunk):
        return True
    m = re.search(r"(?:^|(\S+)\s)[A-Z]\.$", chunk)
    return bool(m) and (m.group(1) or "").strip("“”\"'(),").lower() not in LETTER_LABELS


def split_sentences(text: str) -> list[str]:
    out, start = [], 0
    # a sentence can also end with a closing quotation mark or bracket: '… results.” The' / '… (Exhibit 99.1.) The'
    for m in re.finditer(r"[.!?][”\"’')]*\s+(?=[A-Z“\"(])", text):
        chunk = text[start:m.end()].strip()
        core = chunk.rstrip("”\"’')")  # 'Inc.”' or 'U.S.)' is still an abbreviation, not a sentence end
        if core.endswith(ABBREV + ("etc.",)) or _ends_with_initial(core):
            continue
        out.append(chunk)
        start = m.end()
    if text[start:].strip():
        out.append(text[start:].strip())
    return out


BACKGROUND = re.compile(r"^as (previously )?(reported|disclosed|announced)\b", re.I)
CROSS_REF = re.compile(r"\bincorporated (herein |into this item [\d.]+ )?by reference\b", re.I)


def _sentences(text: str, max_chars: int = 380) -> str:
    """Whole sentences up to max_chars (abbreviations like 'Inc.' are not treated as sentence ends).
    A sentence longer than max_chars is cut at a word and marked '…'; a quote never ends on ':'.
    When later sentences are left out, the quote also ends with '…'."""
    sents = split_sentences(re.sub(r"\s+", " ", text).strip())
    out = []
    for s in sents:
        if out and len(" ".join(out + [s])) > max_chars:
            break
        out.append(s)
    if out and out[-1].endswith(":") and len(out) > 1:
        out.pop()  # a list introduction ("Among other things, the amendments:") without its list
    left_out = len(out) < len(sents)
    q = " ".join(out)
    if len(q) > max_chars:
        q = q[:max_chars]
        q = q[:q.rfind(" ")].rstrip(",;: ") + " …"
    if q.endswith(":"):
        q = q[:-1].rstrip() + " …"
    if left_out and not q.endswith("…"):
        q += " …"
    return q


def item_quotes(paras: list[str]) -> dict[str, str]:
    """{'2.02': 'On November 3, 2026, the Company issued a press release …', …}
    Uses the item's own text; skips background ('As previously reported, …') when the item goes on to
    say something new, and skips items that only point to another item ('incorporated by reference')."""
    out: dict[str, str] = {}
    for i, p in enumerate(paras):
        m = ITEM_HEAD.match(p)
        if not m or m.group(1) == "9.01" or m.group(1) in out:
            continue
        rest = p[m.end():]
        # heading and text in one paragraph: drop the item title (up to its first period)
        parts = [rest.split(".", 1)[1].strip()] if len(rest) > 160 and "." in rest[:140] else []
        for q in paras[i + 1:i + 12]:
            if ITEM_HEAD.match(q) or q.lower().startswith("signature"):
                break
            if len(q) < 100 and not re.search(r"[.!?:;]$", q) and not parts:
                continue  # the item's title on its own line (e.g. "Unregistered Sales of Equity Securities")
            if len(q) >= 25:
                parts.append(q)
        body = " ".join(x for x in parts if x)
        sents = [s for s in split_sentences(body) if len(s) > 25]
        if not sents:
            continue
        new = [s for s in sents if not BACKGROUND.match(s)]
        if new and len(new) < len(sents):
            sents = new
        if CROSS_REF.search(sents[0]) and len(sents[0]) < 260:
            continue  # "The information in Item 2.02 is incorporated by reference" adds nothing
        out[m.group(1)] = _sentences(" ".join(sents))
    return out


def registration_quote(paras: list[str]) -> str | None:
    # Prospectus cover text is often broken into one element per printed line: join it first.
    text = " ".join(paras[:400])
    sents = split_sentences(text)
    for sent in sents:  # prefer the standard opening "This prospectus relates to …"
        i = sent.find("This prospectus")
        if i >= 0 and REG_KEY.search(sent[i:]):
            return _sentences(sent[i:], 420)
    for sent in sents:
        if REG_KEY.search(sent) and len(sent) > 60:
            return _sentences(sent, 420)
    return None


RULES = 4  # raise when the quoting rules change: filings saved under older rules are then read again once


def quotes_for(filing: dict, fetch) -> dict | None:
    """fetch(url)->html, or None for offline (cache only)."""
    form = filing["form"]
    if not filing.get("url") or not (form.startswith("8-K") or form in ("S-1", "S-3", "S-3ASR", "S-1/A", "S-3/A")):
        return None
    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE / f"{filing['accn']}.json"
    try:
        saved = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
        saved = saved if isinstance(saved, dict) else None
    except ValueError:  # a damaged saved copy counts as missing
        saved = None
    if fetch is None or (saved and saved.get("rules") == RULES):
        return saved
    try:
        paras = html_to_paragraphs(fetch(filing["url"]))
    except Exception as e:
        print(f"!! could not read {filing['accn']} ({e})")
        return saved  # an older copy is better than no quote; tried again next run
    out = {"items": item_quotes(paras)} if form.startswith("8-K") else {"registration": registration_quote(paras)}
    if saved and (saved.get("items") or saved.get("registration")) and not (out.get("items") or out.get("registration")):
        # an odd (empty) page must not replace a good quote; the good copy is kept and marked as checked with these
        # rules, so the filing is not downloaded again on every run
        saved["rules"] = RULES
        path.write_text(json.dumps(saved), encoding="utf-8")
        return saved
    out["rules"] = RULES
    path.write_text(json.dumps(out), encoding="utf-8")
    return out
