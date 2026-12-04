"""The "why" items — taken from the company's own filings, never guessed. Works for any company.

1 explanations  — management's own explanations of changes, quoted from the latest 10-Q/10-K (MD&A)
2 debt_use      — what borrowed money is for: "net proceeds" sentences in the latest report, and the
                  "Use of proceeds" paragraph of the latest debt prospectus (424B2/424B5)
3 restructuring — 8-K Item 2.05 quotes (last 2 years) + workforce-reduction sentences in the latest report
4 headcount     — employees stated in the latest and previous 10-K
5 properties    — 10-K Item 2 (Properties): latest wording, plus sentences added / removed vs the previous 10-K
6 segments      — revenue by business segment or product line, from the latest 10-Q's inline XBRL
+ potential_shares — sentences about warrants etc. that could add a large number of new shares
Each quote keeps the filing it came from. Documents are cached in data/raw/docs/.
"""
from __future__ import annotations

import itertools
import json
import re
from datetime import date, timedelta

from scripts.describe import html_to_paragraphs
from scripts.filing_text import item_quotes, split_sentences
from scripts.sec import ROOT

DOCS = ROOT / "data" / "raw" / "docs"
# An explanation names a cause: "due to", "driven by", … (not just "primarily consists of").
CAUSE = re.compile(r"\b(due to|driven by|attributable to|as a result of|resulting from|partially offset by|reflect(s|ed|ing)?)\b", re.I)
SPECULATIVE = re.compile(r"\b(could|may|might|would|expect|anticipate|believe)\b", re.I)  # risk / outlook language
CHANGE = re.compile(r"\b(increase[sd]?|decrease[sd]?|grew|growth|declined?|higher|lower|rose|fell|improve[sd]?|change[sd]?|gains?|loss(es)?|benefit|up|down)\b", re.I)
NON_GAAP = re.compile(r"\badjusted\b|\bnon-GAAP\b|\bEBITDA\b", re.I)  # company-defined measures, not the official figures
FOOTNOTE = re.compile(r"^\(\d+\)\s*")
TOPICS = [  # (key, plain heading, keywords) — order matters: each sentence is used once
    ("revenue", "Revenue", r"\b(net revenue|revenues?|net sales|sales)\b(?! and marketing)"),
    ("margin", "Gross margin and cost of sales", r"\b(gross margin|gross profit|cost of (revenue|sales|goods))\b"),
    ("opincome", "Operating income", r"\b(operating income|income from operations|operating loss)\b"),
    ("opex", "Operating expenses", r"\b(operating expenses|research and development|selling, general|sales and marketing|marketing expenses|general and administrative|restructuring)\b"),
    ("nii", "Net interest income", r"\bnet interest income\b"),
    ("credit", "Credit losses", r"\bprovision for credit losses\b"),
    ("other", "Other income and expenses", r"\b(other income|other expense|interest expense|(?<!net )interest income|fair value|gains? on|loss(es)? on)\b"),
    ("tax", "Income taxes", r"\b(income tax|tax benefit|tax expense|provision for income taxes|effective tax rate)\b"),
]
REDUCTION = re.compile(r"\b(reduc\w*|eliminat\w*|cut|lay-?offs?|separat\w*)\b[^.]{0,120}\b(workforce|employees|positions|headcount|roles)\b", re.I)
EMPLOYEES = re.compile(r"\b(?:approximately |about |a total of |over |more than )?([\d,]{2,})\s+(?:full-time\s+)?(?:employees|team members|associates|people)\b", re.I)
WARRANT = re.compile(r"\bwarrants?\b", re.I)
SHARE_COUNT = re.compile(r"\b([\d,.]+)\s*(million|billion)?\s+shares\b", re.I)
REV_TAGS = ("RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "RevenuesNetOfInterestExpense",
            "RevenueFromContractWithCustomerIncludingAssessedTax", "SalesRevenueNet")
SEG_AXES = ("us-gaap:StatementBusinessSegmentsAxis", "srt:ProductOrServiceAxis", "srt:StatementBusinessSegmentsAxis")


# ---- documents ------------------------------------------------------------------------------
def doc_url(cik, f):
    return f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{f['accn'].replace('-', '')}/{f['doc']}"


def get_doc(cik, f, fetch) -> str | None:
    DOCS.mkdir(parents=True, exist_ok=True)
    path = DOCS / f"{f['accn']}.html"
    if path.exists():
        return path.read_text(encoding="utf-8")
    if fetch is None:
        return None
    try:
        html = fetch(doc_url(cik, f))
    except Exception as e:
        print(f"!! could not read {f['accn']} ({e})")
        return None
    path.write_text(html, encoding="utf-8")
    return html


def filings_of(subs: dict) -> list[dict]:
    r = subs["filings"]["recent"]
    return [{"form": r["form"][i], "filed": r["filingDate"][i], "accn": r["accessionNumber"][i],
             "doc": r["primaryDocument"][i], "items": r["items"][i] or "", "period": r["reportDate"][i]}
            for i in range(len(r["form"]))]


def src(f, cik):
    return {"accn": f["accn"], "form": f["form"], "filed": f["filed"], "url": doc_url(cik, f)}


def _key(text: str) -> str:
    """Normalised form used to spot near-duplicate sentences ("The Company used…" vs "We used…")."""
    t = re.sub(r"[^a-z0-9 ]", "", text.lower())
    t = re.sub(r"^(the company|we|our company)\s+", "", t)
    return re.sub(r"\s+", " ", t)[:140]


def _trim(text: str, max_chars: int = 480) -> str:
    """Whole sentences up to max_chars; if one sentence is longer, cut at a word and add '…'."""
    text = FOOTNOTE.sub("", text.strip())
    out = ""
    for s in split_sentences(re.sub(r"\s+", " ", text).strip()):
        if len(out) + len(s) + 1 > max_chars:
            break
        out = (out + " " + s).strip()
    if not out:
        cut = text[:max_chars]
        out = cut[:cut.rfind(" ")].rstrip(",;: ") + " …"
    if out.endswith(":"):
        out = out[:-1] + " …"
    return out


def section(paras: list[str], start: str, stop: str) -> list[str]:
    """Paragraphs of the LAST heading matching `start` (skips the table of contents), until `stop`."""
    heads = [i for i, p in enumerate(paras) if re.match(start, p, re.I) and len(p) < 160]
    if not heads:
        return []
    out = []
    for p in paras[heads[-1] + 1:]:
        if re.match(stop, p, re.I) and len(p) < 160:
            break
        out.append(p)
    return out


# ---- 1. explanations -------------------------------------------------------------------------
MONEY = re.compile(r"\$\s?\(?([\d,]+(?:\.\d+)?)\)?\s*(million|billion|thousand)?", re.I)


def amounts(text: str) -> list[float]:
    out = []
    for m in MONEY.finditer(text):
        try:
            v = float(m.group(1).replace(",", ""))
        except ValueError:
            continue
        out.append(v * {"million": 1e6, "billion": 1e9, "thousand": 1e3}.get((m.group(2) or "").lower(), 1))
    return out


def matches_figures(text: str, refs: list[float]) -> bool:
    """Does the text quote one of the company-wide figures for this line (value, prior value or change)?
    Rounded amounts like '$13.4 billion' count when within rounding of the exact figure."""
    for a in amounts(text):
        for r in refs:
            if r and abs(a - abs(r)) <= max(0.006 * abs(r), 0.5 * 10 ** (len(str(int(abs(r)))) - 3)):
                return True
    return False


def subject(text: str) -> str | None:
    """The topic a sentence is about = the topic whose words appear first in it (within 90 characters)."""
    first = None
    for key, _, kw in TOPICS:
        m = re.search(kw, text[:90], re.I)
        if m and (first is None or m.start() < first[0] or (m.start() == first[0] and len(m.group(0)) > first[2])):
            first = (m.start(), key, len(m.group(0)))
    return first[1] if first else None


BANK_TOPICS = {"revenue", "nii", "credit", "opex", "tax"}
# The whole line (not a sub-line), named near the start of the sentence
FULL_LINE = {
    "revenue": r"^(the )?(\$[\d.,]+ (million|billion) )?(increase|decrease|growth|change)? ?(in )?(our )?(total |consolidated )?(net )?(revenues?|sales)\b",
    "opex": r"^(the )?(\$[\d.,]+ (million|billion) )?(increase|decrease|change)? ?(in )?(total )?(operating expenses|noninterest expense|costs and expenses)\b",
    "other": r"^(the )?(\$[\d.,]+ (million|billion) )?(increase|decrease|change)? ?(in )?(total )?other (income|expense)[^.]{0,30}\bnet\b",
}
STRICT = set(FULL_LINE)  # these topics are only quoted for the whole line, or when the company-wide figure is quoted


def explanations(paras: list[str], refs: dict | None = None, kind: str = "standard") -> list[dict]:
    """For each topic: the sentence in MD&A that names a cause for that line (plus the sentence just
    before it when that one states the figures), quoted word for word. The topic word must be the
    subject (near the start); sentences quoting the company-wide figure for that line win."""
    refs = refs or {}
    mdna = section(paras, r"^item\s*[27]\.?\s*[-–—:]?\s*management.s discussion", r"^item\s*[37]a?\.?\s")
    picked, used = [], set()
    for key, heading, kw in TOPICS:
        allowed = BANK_TOPICS if kind == "bank" else {k for k, _, _ in TOPICS} - {"nii", "credit"}
        if key not in allowed:
            continue  # banks: revenue, interest income, credit losses, expenses, tax; others: no bank-only lines
        best = None
        for p in mdna:
            sents = split_sentences(p)
            if sents and re.search(r"\bsegments?\b", sents[0][:120], re.I) and not re.search(r"\b(total|consolidated)\b", sents[0][:40], re.I):
                continue  # a paragraph about one segment is not the company-wide explanation
            for i, s in enumerate(sents):
                if s in used or not CAUSE.search(s) or not CHANGE.search(s) or SPECULATIVE.search(s) or NON_GAAP.search(s):
                    continue
                prev = sents[i - 1] if (i > 0 and re.search(kw, sents[i - 1][:90], re.I) and sents[i - 1] not in used
                                        and not NON_GAAP.search(sents[i - 1]) and not SPECULATIVE.search(sents[i - 1])) else ""
                if not (re.search(kw, s, re.I) or prev):
                    continue  # "The decrease … was due to …" counts when the sentence before names the line
                both = f"{prev} {s}".strip()
                if subject(both) != key:
                    continue  # the topic must be what the sentence is about, not a passing mention
                full = bool(FULL_LINE.get(key) and re.search(FULL_LINE[key], both[:70], re.I))
                figs = matches_figures(both, refs.get(key, []))
                if key in STRICT and not (full or figs):
                    continue  # a sub-line (e.g. one fee type) must not stand in for the whole line
                score = (not full and not figs, not figs,
                         not re.search(r"\$\s?[\d.,]+|\d+(\.\d+)?%", both),
                         bool(re.search(r"\b(six|nine) months\b", both, re.I)) and not re.search(r"\bthree months\b", both, re.I),
                         not re.search(r"\b(three months|quarter)\b", both, re.I))
                # an explanation covering "both periods" refers to the quarter AND year-to-date sentences
                prev2 = (sents[i - 2] if prev and i >= 2 and re.search(r"\bboth periods\b|\brespectively\b|\beach period\b", s, re.I)
                         and re.search(kw, sents[i - 2][:90], re.I) and sents[i - 2] not in used else "")
                if best is None or score < best[0]:
                    best = (score, prev, s, prev2)
        if not best:
            continue  # nothing in the filing explains this line: show nothing rather than a weaker sentence
        _, prev, s, prev2 = best
        used.update({prev, s, prev2})
        full = f"{prev2} {prev} {s}".strip()
        quote = (_trim(full, 900) if len(full) < 900 else
                 _trim(f"{prev} {s}".strip(), 650) if len(prev) + len(s) < 650 else _trim(s, 650))
        picked.append({"topic": key, "heading": heading, "quote": quote})
    return picked


# ---- 2. debt use -------------------------------------------------------------------------------
def proceeds_sentences(paras: list[str], limit: int = 2) -> list[str]:
    out = []
    for p in paras:
        if "net proceeds" not in p.lower():
            continue
        for s in split_sentences(p):
            if re.search(r"\bnet proceeds\b", s, re.I) and re.search(r"\b(used|use|to fund|intend)\b", s, re.I) and len(s) < 600:
                q = _trim(s)
                if _key(q) not in {_key(x) for x in out} and not any(_key(q)[20:90] in _key(x) for x in out):
                    out.append(q)
            if len(out) >= limit:
                return out
    return out


def use_of_proceeds(paras: list[str]) -> str | None:
    heads = [i for i, p in enumerate(paras) if re.match(r"^use of proceeds\.?$", p, re.I)]
    found = []
    for i in heads:  # every candidate section; the one stating a dollar figure for the net proceeds wins
        # prospectus text is often split into one element per printed line: join until the next heading
        body = []
        for p in paras[i + 1:i + 25]:
            if len(p) < 60 and not p.endswith((".", ",", ";")) and body:
                break  # next heading
            body.append(p)
        text = " ".join(s for s in split_sentences(" ".join(body)) if not re.match(r"^see\b", s, re.I))
        if len(text) >= 80 and re.search(r"\bproceeds\b", text, re.I):
            found.append(text)
    if not found:
        return None
    best = next((t for t in found if re.search(r"net proceeds[^.]{0,120}\$\s?[\d.,]+", t, re.I)), found[0])
    return _trim(best, 700)


# ---- 3. restructuring --------------------------------------------------------------------------
def reduction_sentences(paras: list[str], limit: int = 2) -> list[str]:
    out = []
    for p in paras:
        if not REDUCTION.search(p) or FOOTNOTE.match(p):
            continue  # footnotes (e.g. to a non-GAAP reconciliation table) are left out
        for s in split_sentences(p):
            if (REDUCTION.search(s) and len(s) < 600 and _trim(s) not in out and not NON_GAAP.search(s)
                    and not re.search(r"core (operating )?performance|not indicative", s, re.I)):
                out.append(_trim(s))
            if len(out) >= limit:
                return out
    return out


# ---- 4. headcount ------------------------------------------------------------------------------
def headcount(paras: list[str]) -> dict | None:
    for p in paras:
        if "employ" not in p.lower() and "team members" not in p.lower():
            continue
        for s in split_sentences(p):
            m = EMPLOYEES.search(s)
            if m and re.search(r"\b(as of|at)\b", s, re.I) and not re.search(r"\b(purchased|shares|plan|ESPP)\b", s):
                n = int(m.group(1).replace(",", ""))
                if n >= 10:
                    return {"n": n, "quote": _trim(s, 400)}
    return None


# ---- 5. properties -----------------------------------------------------------------------------
def properties(paras: list[str]) -> list[str]:
    body = section(paras, r"^item\s*2\.?\s*[-–—:]?\s*properties\.?$", r"^item\s*3\.?")
    # whole sentences only (table rows and fragments are left out)
    return [s for p in body for s in split_sentences(p)
            if len(s.split()) >= 6 and s.endswith(".") and s[0].isupper()
            and not re.search(r"\b(believe|expect|anticipate|intend|plan)s?\b|\bwill be\b|\badequate\b|\bsuitable\b", s, re.I)]


# ---- risk factors: headings of Item 1A, this 10-K vs the previous one --------------------------------
# Each risk in a 10-K starts with a heading printed in bold or italics (sometimes run in at the start of the
# paragraph and ending with ":"). The headings are read from that styling in the filing's HTML.
from html.parser import HTMLParser

CP1252 = str.maketrans({"\x91": "‘", "\x92": "’", "\x93": "“", "\x94": "”", "\x96": "–", "\x97": "—", "\x95": "•", "\x85": "…"})
_BLOCK = {"p", "div", "tr", "li", "h1", "h2", "h3", "h4", "h5", "h6", "table", "td"}   # <br> is a space, not a new block
_VOID = {"br", "img", "hr", "meta", "input", "link", "col", "wbr"}
RISK_START = re.compile(r"^item\s*1a\.?\s*[-–—:]?\s*risk\s*factors[.:]?$", re.I)
RISK_STOP = re.compile(r"^item\s*(1b|1c|2)\b", re.I)
INTRO = re.compile(r"risks and uncertainties described|following risk factors|should carefully consider|not the only (risks|ones)|"
                   r"in addition to the other information|before (deciding|making) (to invest|an investment)", re.I)
DATED = re.compile(r"^in (january|february|march|april|may|june|july|august|september|october|november|december|\d{4})\b|"
                   r"^in the event\b", re.I)
NOT_REQUIRED = re.compile(r"smaller reporting compan|not required to (provide|include)", re.I)
RISK_WORDS_STOP = {"the", "a", "an", "of", "and", "or", "to", "in", "our", "we", "may", "could", "be", "for", "on", "with", "by",
                   "its", "is", "are", "that", "which", "as", "from", "have", "has", "us", "can", "if", "not", "will", "would",
                   # words almost every risk heading uses: they say nothing about which risk it is
                   "adverse", "adversely", "effect", "effects", "affect", "affects", "business", "operations", "results",
                   "financial", "condition", "harm", "harmed", "materially", "material", "impact", "risk", "risks",
                   "negatively", "significant", "significantly", "company", "companys", "operating", "future"}


class _Styled(HTMLParser):
    """Text blocks of an HTML page, each with the part at its start that is in bold or italics."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack, self.blocks, self.cur = [], [], []

    def _flush(self):
        if self.cur and "".join(t for t, _ in self.cur).strip():
            self.blocks.append(self.cur)
        self.cur = []

    def handle_starttag(self, tag, attrs):
        if tag in _BLOCK:
            self._flush()
        if tag == "br":  # a line break inside a heading keeps the heading together
            self.cur.append((" ", bool(self.cur and self.cur[-1][1])))
        if tag in _VOID:
            return
        st = (dict(attrs).get("style") or "").lower().replace(" ", "")
        if tag in ("b", "strong", "i", "em") or re.search(r"font-weight:(bold|bolder|[6-9]00)|font-style:italic", st):
            on = True
        elif re.search(r"font-weight:(normal|lighter|[1-4]00)", st) and "italic" not in st:
            on = False   # explicitly normal text inside a bold block
        else:
            on = None    # no change
        self.stack.append((tag, on))

    def handle_endtag(self, tag):
        if tag in _BLOCK:
            self._flush()
        for k in range(len(self.stack) - 1, -1, -1):
            if self.stack[k][0] == tag:
                del self.stack[k:]
                break

    def handle_data(self, d):
        on = next((o for _, o in reversed(self.stack) if o is not None), False)   # the innermost setting wins
        self.cur.append((d.replace("\xa0", " ").translate(CP1252), on))



def _styled_blocks(html: str) -> list[tuple[str, str]]:
    p = _Styled()
    p.feed(html)
    p._flush()
    out = []
    for b in p.blocks:
        text = re.sub(r"\s+", " ", "".join(t for t, _ in b)).strip()
        pre = ""
        for t, on in b:
            if on or not t.strip():
                pre += t
            else:
                break
        out.append((text, re.sub(r"\s+", " ", pre).strip()))
    return out


def risk_section(html: str) -> tuple[list[str], str]:
    """(headings, plain text of the whole Item 1A) — the last 'Item 1A. Risk Factors' heading, so not the contents page."""
    bl = _styled_blocks(html)
    starts = [k for k, (t, _) in enumerate(bl) if RISK_START.match(t) and len(t) < 160]
    if not starts:
        return [], ""
    body = []
    for t, pre in bl[starts[-1] + 1:]:
        if RISK_STOP.match(t) and len(t) < 160:
            break
        if re.fullmatch(r"\d{1,3}|table of contents", t, re.I):
            continue  # page numbers and running headers between pages
        body.append((t, pre))
    heads, seen = [], set()
    for t, pre in body:
        if t.lstrip()[:1] in "•◦·▪●■":
            continue  # a bulleted summary or list, not a heading
        h = re.sub(r"^[•◦·▪●■\-–—\s]+", "", pre).strip()
        run_in = len(t) > len(pre) + 20
        h = h.rstrip(":").strip()
        if not (30 <= len(h) <= 1000 and h[0].isupper()) or INTRO.search(h) or DATED.match(h):
            continue
        if not h.endswith(".") and not run_in:
            continue  # a group title on its own line ("Risks Related to Our Business"), not a risk
        k = _rk(h)
        if k not in seen:
            seen.add(k)
            heads.append(h)
    return heads, " ".join(t for t, _ in body)


def _rk(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", s.lower())).strip()


def _words(s: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", s.lower())) - RISK_WORDS_STOP


def same_risk(a: str, b: str) -> bool:
    """The same risk when most words match: overlap of all words, or the shorter heading mostly inside the longer one
    (a heading that only gained a few words is not a change)."""
    A, B = _words(a), _words(b)
    if not A or not B:
        return False
    common = len(A & B)
    shorter = min(len(A), len(B))
    return (common / len(A | B) >= 0.6 or (common >= min(3, shorter) and common / shorter >= 0.7)
            or common >= 12)   # a long heading rewritten in other words still shares many specific words


def risk_changes(cur: list[str], old: list[str], cur_text: str = "", old_text: str = "") -> dict:
    """Headings found in one year only. A heading whose words still appear in the other year's Item 1A text (e.g. it
    was not printed as a heading there) is not counted as a change."""
    ot, ct = _rk(old_text), _rk(cur_text)
    added = [h for h in cur if not any(same_risk(h, o) for o in old) and _rk(h) not in ot]
    removed = [o for o in old if not any(same_risk(o, h) for h in cur) and _rk(o) not in ct]
    return {"added": added, "removed": removed}


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.lower()).strip()


# ---- 6. segments -------------------------------------------------------------------------------
def _num(text: str, attrs: dict) -> float | None:
    t = text.replace(",", "").strip()
    if not re.match(r"^\d+(\.\d+)?$", t):
        return None
    v = float(t) * 10 ** int(attrs.get("scale", "0") or 0)
    return -v if attrs.get("sign") == "-" else v


def member_label(m: str) -> str:
    name = m.split(":")[-1]
    name = re.sub(r"(Segment)?Member$", "", name)
    name = re.sub(r"(?<=[a-z])(and|of|or)(?=[A-Z])", r" \1 ", name)  # "ServicesandOther" -> "Services and Other"
    name = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", name)
    name = re.sub(r"\s+", " ", name).strip()
    return re.sub(r"\b(And|Of|The|For|To|In)\b", lambda m: m.group(1).lower(), name[:1] + name[1:]) if name else name


def segments(html: str, q_start: str, q_end: str, total: float | None) -> dict | None:
    """Revenue by segment/product for the quarter (and the same quarter a year earlier) from inline XBRL."""
    ctx = {}
    for m in re.finditer(r'<xbrli:context id="([^"]+)">(.*?)</xbrli:context>', html, re.S):
        dims = tuple(re.findall(r'dimension="([^"]+)">\s*([^<\s]+)\s*<', m.group(2)))
        st = re.search(r"<xbrli:startDate>([^<]+)", m.group(2))
        en = re.search(r"<xbrli:endDate>([^<]+)", m.group(2))
        if st and en:
            ctx[m.group(1)] = (dims, st.group(1), en.group(1))
    by_axis: dict = {}
    for m in re.finditer(r"<ix:nonFraction([^>]*)>(.*?)</ix:nonFraction>", html, re.S):
        attrs = dict(re.findall(r'(\w+)="([^"]*)"', m.group(1)))
        if attrs.get("name", "").split(":")[-1] not in REV_TAGS:
            continue
        c = ctx.get(attrs.get("contextRef"))
        if not c:
            continue
        dims = [d for d in c[0] if not (d[0] == "srt:ConsolidationItemsAxis" and d[1].endswith("OperatingSegmentsMember"))]
        if len(dims) != 1 or dims[0][0] not in SEG_AXES:
            continue
        v = _num(re.sub(r"<[^>]+>", "", m.group(2)), attrs)
        if v is None:
            continue
        by_axis.setdefault(dims[0][0], {}).setdefault((c[1], c[2]), {})[dims[0][1]] = v
    days = lambda s, e: (date.fromisoformat(e) - date.fromisoformat(s)).days
    for axis in SEG_AXES:
        periods = by_axis.get(axis, {})
        cur = periods.get((q_start, q_end)) or next((v for (s, e), v in periods.items() if e == q_end and 80 <= days(s, e) <= 100), None)
        if not cur or len(cur) < 2:
            continue
        prev = next((v for (s, e), v in periods.items()
                     if 80 <= days(s, e) <= 100 and abs((date.fromisoformat(q_end) - date.fromisoformat(e)).days - 365) < 15), {})
        members = list(cur)
        best = members
        if total:  # some filings list a total AND its parts: pick the lines that add up to total revenue
            fits = [c for r in range(len(members), 1, -1) for c in itertools.combinations(members, r)
                    if abs(sum(cur[m] for m in c) - total) <= 0.005 * total] if len(members) <= 14 else []
            best = list(fits[0]) if fits else members
        lines = sorted(({"label": member_label(m), "member": m, "v": cur[m], "prior": prev.get(m)} for m in best),
                       key=lambda x: -x["v"])
        adds_up = bool(total) and abs(sum(x["v"] for x in lines) - total) <= 0.005 * total
        return {"axis": "segment" if "Segment" in axis else "product", "lines": lines, "addsUp": adds_up}
    return None


# ---- potential new shares ------------------------------------------------------------------
def potential_shares(paras: list[str], shares_out: float | None, limit: int = 2) -> list[str]:
    """Sentences about warrants that could create a number of shares ≥ 5% of shares outstanding."""
    if not shares_out:
        return []
    out = []
    for p in paras:
        if not WARRANT.search(p):
            continue
        for s in split_sentences(p):
            if not WARRANT.search(s) or len(s) > 700:
                continue
            for m in SHARE_COUNT.finditer(s):
                try:
                    n = float(m.group(1).replace(",", ""))
                except ValueError:
                    continue
                n *= {"million": 1e6, "billion": 1e9}.get((m.group(2) or "").lower(), 1)
                if n >= 0.05 * shares_out and _trim(s, 520) not in out:
                    sents = split_sentences(p)
                    i = sents.index(s) if s in sents else -1
                    nxt = sents[i + 1] if 0 <= i < len(sents) - 1 else ""
                    cond = re.search(r"\b(vest|milestone|condition|exercisable|only if|subject to)\w*", nxt, re.I)
                    out.append(_trim(f"{s} {nxt}" if cond else s, 800))
                    break
            if len(out) >= limit:
                return out
    return out


def figure_refs(fin: dict) -> dict:
    """Company-wide figures for the latest quarter (value, year-earlier value, change) per topic."""
    qs = fin.get("quarterly") or []
    if not qs:
        return {}
    last = qs[-1]
    ya = next((q for q in qs if q["fy"] == last["fy"] - 1 and q["q"] == last["q"]), {"values": {}})

    def trio(get):
        a, b = get(last["values"]), get(ya["values"])
        return [x for x in (a, b, (a - b) if a is not None and b is not None else None) if x is not None]

    v = lambda k: (lambda vals: vals[k]["v"] if k in vals else None)
    other = lambda vals: (vals["pretaxIncome"]["v"] - vals["operatingIncome"]["v"]
                          if "pretaxIncome" in vals and "operatingIncome" in vals else None)
    return {"revenue": trio(v("revenue")), "margin": trio(v("grossProfit")), "opincome": trio(v("operatingIncome")),
            "nii": trio(v("netInterestIncome")), "tax": trio(v("incomeTax")), "other": trio(other)}


# ---- entry -------------------------------------------------------------------------------------
def collect(cik: int, subs: dict, fin: dict, today: date, fetch, shares_out: float | None,
            kind: str = "standard") -> dict:
    fl = filings_of(subs)
    out: dict = {}
    q = next((f for f in fl if f["form"] in ("10-Q", "10-K")), None)  # the latest periodic report
    ks = [f for f in fl if f["form"] == "10-K"][:2]

    if q and (html := get_doc(cik, q, fetch)):
        paras = html_to_paragraphs(html)
        s = src(q, cik)
        out["explanations"] = {"source": s, "items": explanations(paras, figure_refs(fin), kind)}
        out["proceeds"] = {"source": s, "quotes": proceeds_sentences(paras)}
        out["reductions"] = {"source": s, "quotes": reduction_sentences(paras)}
        out["potentialShares"] = {"source": s, "quotes": potential_shares(paras, shares_out)}
        last = fin["quarterly"][-1] if fin["quarterly"] else None
        if last and last["end"] == q["period"]:
            total = last["values"].get("revenue", {}).get("v")
            seg = segments(html, last["start"], last["end"], total)
            if seg:
                out["segments"] = {"source": s, "period": last["label"], **seg}

    # prospectus "Use of proceeds" (debt or share offerings) in the last 2 years
    cutoff2 = (today - timedelta(days=730)).isoformat()
    pro = next((f for f in fl if f["form"] in ("424B2", "424B5") and f["filed"] >= cutoff2), None)
    if pro and (html := get_doc(cik, pro, fetch)):
        u = use_of_proceeds(html_to_paragraphs(html))
        if u:
            out["useOfProceeds"] = {"source": src(pro, cik), "quote": u}

    # 8-K Item 2.05 (exit or restructuring costs) in the last 2 years
    r205 = []
    for f in fl:
        if f["filed"] >= cutoff2 and f["form"].startswith("8-K") and "2.05" in f["items"]:
            if html := get_doc(cik, f, fetch):
                qt = item_quotes(html_to_paragraphs(html)).get("2.05")
                if qt:
                    r205.append({"source": src(f, cik), "quote": qt})
    out["restructuring8k"] = r205[:3]

    # 10-K: headcount and properties, latest vs previous
    years = []
    for k in ks:
        if html := get_doc(cik, k, fetch):
            paras = html_to_paragraphs(html)
            rh, rt = risk_section(html)
            years.append({"source": src(k, cik), "period": k["period"], "headcount": headcount(paras),
                          "properties": properties(paras), "risks": rh, "riskText": rt})
    if years:
        cur = years[0]
        out["headcount"] = [{"source": y["source"], "period": y["period"], **y["headcount"]} for y in years if y["headcount"]]
        props = {"source": cur["source"], "period": cur["period"], "current": cur["properties"][:6]}
        if len(years) > 1 and cur["properties"] and years[1]["properties"]:
            old = {norm(s) for s in years[1]["properties"]}
            new = {norm(s) for s in cur["properties"]}
            props["previous"] = {"source": years[1]["source"], "period": years[1]["period"]}
            props["added"] = [s for s in cur["properties"] if norm(s) not in old][:6]
            props["removed"] = [s for s in years[1]["properties"] if norm(s) not in new][:6]
        out["properties"] = props
        # risk factors: only when both years' headings could be read (enough of them to be reliable)
        if len(years) > 1 and len(cur["risks"]) >= 10 and len(years[1]["risks"]) >= 10:
            ch = risk_changes(cur["risks"], years[1]["risks"], cur["riskText"], years[1]["riskText"])
            out["risks"] = {"source": cur["source"], "period": cur["period"], "count": len(cur["risks"]),
                            "previous": {"source": years[1]["source"], "period": years[1]["period"], "count": len(years[1]["risks"])},
                            "addedCount": len(ch["added"]), "removedCount": len(ch["removed"]),
                            "added": ch["added"][:30], "removed": ch["removed"][:30]}
        else:
            reason = ("only one annual report (10-K) is available so far" if len(ks) < 2
                      else "the earlier annual report (10-K) could not be downloaded this time" if len(years) < 2
                      else "the company says it is not required to list risk factors (smaller companies may leave them out)"
                      if NOT_REQUIRED.search(cur["riskText"][:3000]) and len(cur["risks"]) < 10
                      else "the risk headings could not be read reliably from the "
                      + ("latest 10-K" if len(cur["risks"]) < 10 else "10-K before it"))
            out["risks"] = {"source": cur["source"], "period": cur["period"], "unavailable": True, "reason": reason,
                            "downloadFailed": len(ks) >= 2 and len(years) < 2}
    return out


if __name__ == "__main__":  # quick manual check: py -m scripts.why <TICKER>
    import sys
    from scripts.describe import fetch_text
    from scripts.financials import extract
    from scripts.metrics import enrich
    t = sys.argv[1]
    raw = ROOT / "data" / "raw"
    meta = json.loads((raw / "meta.json").read_text())
    fin = enrich(extract(json.loads((raw / f"{t}_facts.json").read_text(encoding="utf-8"))))
    subs = json.loads((raw / f"{t}_submissions.json").read_text(encoding="utf-8"))
    cs = fin.get("coverShares") or []
    print(json.dumps(collect(meta[t]["cik"], subs, fin, date.today(), fetch_text, cs[-1]["v"] if cs else None),
                     indent=1, ensure_ascii=True)[:6000])
