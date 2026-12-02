"""Tests for the plain-English story, the 10-K description extractor and glossary coverage."""
import json
import re
from datetime import date
from pathlib import Path

import pytest

from scripts.describe import extract_business, html_to_paragraphs
from scripts.financials import extract
from scripts.metrics import enrich
from scripts.story import build_story

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "tests" / "fixtures"
TODAY = date(2026, 12, 1)
# opinion / advice / prediction words that must never appear in fact sentences
BANNED = re.compile(r"\b(buy now|sell now|you should|strong|weak|good|bad|great|poor|will|expect|undervalued|overvalued|cheap|expensive|risky|healthy|not a useful)\b", re.I)


@pytest.fixture(scope="module")
def stories():
    out = {}
    for t in ("AMD", "SOFI", "HNST", "CRM"):
        fin = enrich(extract(json.loads((FIX / f"{t}_facts.json").read_text(encoding="utf-8"))))
        kind = "bank" if t == "SOFI" else "standard"
        out[t] = build_story(fin, kind, [], TODAY)
    return out


def text(parts):
    return "".join(p if isinstance(p, str) else p.get("text", str(p.get("n"))) for p in parts)


def all_sentences(story):
    for sec in story["sections"]:
        for s in sec.get("sentences", []):
            yield sec, s


def test_every_number_links_to_a_filing(stories):
    for t, st in stories.items():
        for sec, s in all_sentences(st):
            for p in s:
                assert p is not None, f"{t} {sec['id']}: missing part"
                if isinstance(p, dict) and "n" in p:
                    assert re.match(r"\d{10}-\d{2}-\d{6}$", p["p"]), f"{t} {sec['id']}: number without filing link"


def test_neutral_wording(stories):
    for t, st in stories.items():
        for sec, s in all_sentences(st):
            assert not BANNED.search(text(s)), f"{t}: {text(s)}"
        for sec in st["sections"]:
            for s in sec.get("notes", []):
                assert not BANNED.search(text(s)), f"{t}: {text(s)}"


def test_sections_by_company_type(stories):
    assert [s["id"] for s in stories["SOFI"]["sections"]] == ["growing", "profitable", "lending", "owes", "shares", "recent"]
    assert [s["id"] for s in stories["AMD"]["sections"]] == ["growing", "profitable", "cash", "owes", "shares", "recent"]


def test_hnst_story_facts(stories):
    st = stories["HNST"]
    prof = next(s for s in st["sections"] if s["id"] == "profitable")
    notes = " ".join(text(s) for s in prof["notes"])
    assert "income tax benefit" in notes and "valuation allowance" in notes and "not cash received" in notes
    owes = next(s for s in st["sections"] if s["id"] == "owes")
    assert any("shows no debt" in text(s) for s in owes["sentences"])
    grow = next(s for s in st["sections"] if s["id"] == "growing")
    assert "down 8.6% from" in text(grow["sentences"][0])


def test_glossary_has_every_term(stories):
    js = (ROOT / "docs" / "glossary.js").read_text(encoding="utf-8")
    keys = set(re.findall(r"^\s{2}(\w+): \{ t:", js, re.M))
    used = set()
    for st in stories.values():
        for sec in st["sections"]:
            used.update(sec.get("terms", []))
            for s in sec.get("sentences", []):
                used.update(p["term"] for p in s if isinstance(p, dict) and "term" in p)
    assert used <= keys, used - keys


SAMPLE_10K = """<html><body>
<p>Table of Contents</p><p>Item 1. Business</p><p>Item 1A. Risk Factors</p>
<p>Cautionary Statement</p>
<p>Item 1. Business</p>
<p>This report contains forward-looking statements within the meaning of the securities laws and you should not rely on them.</p>
<p>Overview</p>
<p>Example Corp makes widgets for hospitals and laboratories in more than forty countries around the world.</p>
<p>We sell our widgets directly and through distributors, and we also provide maintenance services to customers.</p>
<p>Item 1A. Risk Factors</p></body></html>"""


def test_crm_investment_gain_named(stories):
    prof = next(s for s in stories["CRM"]["sections"] if s["id"] == "profitable")
    assert any("gain on investments" in text(s) for s in prof["notes"])


def test_crm_debt_and_buybacks_sentence(stories):
    owes = next(s for s in stories["CRM"]["sections"] if s["id"] == "owes")
    assert any("Debt rose by" in text(s) and "buying back its own shares" in text(s) for s in owes["sentences"])


def test_rounded_share_count_marked(stories):
    sh = next(s for s in stories["CRM"]["sections"] if s["id"] == "shares")
    first = sh["sentences"][0]
    assert any(isinstance(p, dict) and p.get("k") == "sharesM" for p in first)
    assert "rounded to the nearest million" in text(first)


def test_hnst_ytd_buybacks(stories):
    sh = next(s for s in stories["HNST"]["sections"] if s["id"] == "shares")
    assert any("first 3 quarters of FY2026" in text(s) for s in sh["sentences"])


def test_registration_quote_found():
    from scripts.filing_text import registration_quote
    paras = ["336,934,324 Shares", "Offered by the Selling Stockholders",
             "This prospectus relates to the proposed resale of up to 336,934,324 shares of common stock, par value $0.01 per share, of",
             "Example Corp, Inc. (the common stock) by the selling stockholders identified in this prospectus. We are registering."]
    q = registration_quote(paras)
    assert q.startswith("This prospectus relates") and q.endswith("identified in this prospectus.")


def test_8k_item_quote():
    from scripts.filing_text import item_quotes
    paras = ["Item 2.02 Results of Operations and Financial Condition.",
             "On November 3, 2026, Example Corp announced its financial results for the quarter in a press release.",
             "Item 9.01 Financial Statements and Exhibits.", "(d) Exhibits"]
    assert item_quotes(paras) == {
        "2.02": "On November 3, 2026, Example Corp announced its financial results for the quarter in a press release."}


def test_business_description_skips_toc_and_boilerplate():
    out = extract_business(html_to_paragraphs(SAMPLE_10K))
    assert out.startswith("Example Corp makes widgets")
    assert "forward-looking" not in out


def test_no_debt_spending_pairing_when_small(stories):
    """AMD: debt +$3.86B but only $221M of buybacks -> no side-by-side sentence (would suggest a link)."""
    owes = next(s for s in stories["AMD"]["sections"] if s["id"] == "owes")
    assert not any("Debt rose by" in text(s) for s in owes["sentences"])


# ---- Direction parts and big-change rules (colour stage) -----------------------------------------
def test_direction_part_and_badge_threshold():
    from scripts.story import D
    assert D("up", 0.25) == {"dir": "up", "text": "up 25.0%", "big": True}
    assert D("down", 0.19) ["big"] is False
    assert D("up", 0.19996)["big"] is True          # shown as 20.0% -> badge, so text and badge always agree
    assert D("up", 0.00004) == "unchanged"           # never "up 0.0%"


def test_big_changes_rules():
    from scripts.story import big_changes
    def fin(cur, prev):
        q = lambda fy, v: {"fy": fy, "q": 3, "label": f"Q3 FY{fy}", "end": f"{fy}-09-30", "ttm": {},
                           "values": {"revenue": {"v": v, "s": ["a"], "p": "a", "filed": "x"}}}
        return {"quarterly": [q(2025, prev), q(2026, cur)], "coverShares": []}
    assert [b["label"] for b in big_changes(fin(130, 100))] == ["Revenue"]   # +30%
    assert big_changes(fin(110, 100)) == []                                   # +10%: no badge
    assert big_changes(fin(50, -20)) == []                                    # from a loss: % not meaningful
    assert big_changes(fin(-50, 20)) == []                                    # to a negative figure
    assert big_changes(fin(900, 100)) == []                                   # over +500%: not shown as a %


def test_big_changes_real_data(stories):
    # AMD Q3 FY2026: revenue 13,377 vs 9,246 (+44.7%), total debt 7,079 vs 3,220 (+119.8%)
    big = {b["label"]: round(b["pct"] * 100, 1) for b in stories["AMD"]["bigChanges"]}
    assert big["Revenue"] == 44.7 and big["Total debt"] == 119.8
