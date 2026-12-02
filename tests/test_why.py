"""Tests for the 'why' items, the add/favourite command and per-company resilience. Works for any company:
the tests use small made-up filing snippets plus the saved real data."""
import json
from pathlib import Path

import pytest

from scripts import manage
from scripts.filing_text import item_quotes, _sentences
from scripts.why import (explanations, headcount, matches_figures, potential_shares, proceeds_sentences,
                         properties, segments, subject, use_of_proceeds)

MDNA = ["Item 2. Management's Discussion and Analysis of Financial Condition and Results of Operations",
        "Revenue was $84.6 million for the three months ended September 30, 2026, as compared to $92.6 million for "
        "the three months ended September 30, 2025. The decrease of $8.0 million, or 8.6%, was primarily due to the "
        "exit of a product line.",
        "Research and development expenses as a percentage of total revenues increased due to higher employee costs.",
        "Our business is subject to tax risks that could increase as a result of changes in tax rules.",
        "Adjusted revenue increased primarily due to lower discounts.",
        "Item 3. Quantitative and Qualitative Disclosures About Market Risk"]


def test_explanations_pick_the_right_sentences():
    out = {e["topic"]: e["quote"] for e in explanations(MDNA, {"revenue": [84.6e6, 92.6e6, -8.0e6]})}
    assert out["revenue"].startswith("Revenue was $84.6 million") and "primarily due to the exit" in out["revenue"]
    assert "opex" not in out and "Research" not in out["revenue"]  # one cost line never stands in for all expenses
    assert "tax" not in out                                        # risk language ("could") is never quoted
    assert all("Adjusted" not in q for q in out.values())          # company-defined (non-GAAP) measures are skipped


def test_subject_is_the_first_topic_named():
    assert subject("Research and development expenses as a percentage of total revenues rose") == "opex"
    assert subject("Net revenue for the quarter was $13.4 billion") == "revenue"


def test_rounded_figures_match():
    assert matches_figures("Net revenue was $13.4 billion", [13_377_000_000])
    assert not matches_figures("Segment revenue was $2.9 billion", [13_377_000_000, 9_246_000_000])


def test_proceeds_and_use_of_proceeds():
    paras = ["We used the net proceeds from the March 2026 Notes to fund an accelerated share repurchase program."]
    assert proceeds_sentences(paras) == paras
    pro = ["USE OF PROCEEDS", "We estimate that the net proceeds will be approximately $4.7 billion. We intend to use the",
           "net proceeds for general corporate purposes, which may include the repayment of debt.", "UNDERWRITING"]
    assert use_of_proceeds(pro).endswith("repayment of debt.")


def test_headcount_ignores_share_plan_sentences():
    paras = ["Employees purchased 47,582 shares under the ESPP.", "As of December 31, 2025, we had a total of 174 employees."]
    assert headcount(paras)["n"] == 174


def test_properties_keep_sentences_only():
    paras = ["Item 2. Properties", "We lease our headquarters in Los Angeles, California.",
             "California (San Francisco HQ)102,000L, TP", "Item 3. Legal Proceedings"]
    assert properties(paras) == ["We lease our headquarters in Los Angeles, California."]


def test_potential_shares_threshold():
    s = ["The Company issued warrants to two customers, each entitling the holder to purchase up to 160 million shares."]
    assert potential_shares(s, 1_640_000_000)            # 160M ≥ 5% of 1.64B
    assert not potential_shares(s, 10_000_000_000)        # < 5%: not shown


def test_segments_pick_lines_that_add_up():
    ctx = lambda cid, mem: (f'<xbrli:context id="{cid}"><xbrli:segment><xbrldi:explicitMember dimension="srt:ProductOrServiceAxis">'
                            f'{mem}</xbrldi:explicitMember></xbrli:segment><xbrli:period><xbrli:startDate>2026-05-01</xbrli:startDate>'
                            f'<xbrli:endDate>2026-07-31</xbrli:endDate></xbrli:period></xbrli:context>')
    fact = lambda cid, v: (f'<ix:nonFraction name="us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax" '
                           f'contextRef="{cid}" scale="6">{v}</ix:nonFraction>')
    html = "".join([ctx("a", "x:SubscriptionMember"), ctx("b", "x:AppsMember"), ctx("c", "x:PlatformMember"),
                    ctx("d", "x:ServicesMember"), fact("a", "10,000"), fact("b", "7,000"), fact("c", "3,000"), fact("d", "500")])
    seg = segments(html, "2026-05-01", "2026-07-31", 10_500e6)
    labels = {x["label"] for x in seg["lines"]}
    assert seg["addsUp"] and labels == {"Apps", "Platform", "Services"}   # the 'Subscription' total is not double counted


def test_8k_quotes_skip_background_and_cross_references():
    paras = ["Item 3.02 Unregistered Sales of Equity Securities", "Unregistered Sales of Equity Securities",
             "As previously reported, on September 26, 2026, the Company agreed to acquire Example Holdings.",
             "The closing of the Acquisition occurred on November 13, 2026, and the Company issued 14,978,322 shares.",
             "Item 7.01 Regulation FD Disclosure",
             "The information set forth under Item 3.02 is incorporated into this Item 7.01 by reference."]
    q = item_quotes(paras)
    assert q["3.02"].startswith("The closing of the Acquisition")
    assert "7.01" not in q


def test_quotes_never_cut_at_inc_or_end_on_colon():
    assert _sentences("On September 26, 2026, Example Inc. (the Company) agreed to buy World Labs Technologies, Inc. "
                      "for $8.2 billion.", 400).endswith("$8.2 billion.")
    assert not _sentences("The Board approved amendments to the bylaws. Among other things, the amendments:", 400).endswith(":")


def test_manage_commands(monkeypatch):
    import tempfile
    tmp_path = Path(tempfile.mkdtemp())
    cfg = tmp_path / "config.json"
    cfg.write_text(json.dumps({"tickers": ["AMD"], "favourites": []}))
    monkeypatch.setattr(manage, "ROOT", tmp_path)
    known = {"AMD": {"cik_str": 2488, "title": "AMD"}, "NVDA": {"cik_str": 1045810, "title": "NVIDIA"},
             "SPY": {"cik_str": 884394, "title": "SPDR S&P 500 ETF"}}
    check = lambda cik: cik != 884394                               # pretend SPY (an ETF) files no financial statements
    assert manage.apply("add NVDA", known, check)[0]
    assert manage.apply("favourite NVDA", known, check)[0]
    assert not manage.apply("add FAKEXX", known, check)[0]
    ok, msg = manage.apply("add SPY", known, check)
    assert not ok and "fund, ETF" in msg                            # non-companies are refused with a clear reason
    assert not manage.apply("add NVDA; rm -rf /", known, check)[0]  # only "<action> <ticker>" is accepted
    data = json.loads(cfg.read_text())
    assert data["tickers"] == ["AMD", "NVDA"] and data["favourites"] == ["NVDA"]
    assert manage.apply("remove NVDA", known, check)[0]
    assert json.loads(cfg.read_text()) == {"tickers": ["AMD"], "favourites": []}


# ---- Regression tests for the third review ------------------------------------------------------
def test_segment_paragraph_is_not_company_wide():
    paras = ["Item 2. Management's Discussion and Analysis",
             "Within our Services segment, total net revenue of $525.1 million increased 25%, primarily driven by fees.",
             "Item 3. Quantitative and Qualitative Disclosures"]
    assert "revenue" not in {e["topic"] for e in explanations(paras, {"revenue": [1_385_100_000]})}


def test_sub_line_never_stands_in_for_whole_line():
    paras = ["Item 2. Management's Discussion and Analysis",
             "Interchange fee revenue increased 77% year-over-year, driven by increased card spending.",
             "Item 3. Quantitative and Qualitative Disclosures"]
    assert explanations(paras, {"revenue": [1_385_100_000]}) == []


def test_footnotes_and_non_gaap_skipped_in_job_cut_quotes():
    from scripts.why import reduction_sentences
    paras = ["(6) Restructuring charges included severance associated with a small reduction in headcount, which are "
             "not indicative of our core operating performance.",
             "In March we reduced our workforce by approximately 300 employees."]
    assert reduction_sentences(paras) == ["In March we reduced our workforce by approximately 300 employees."]


def test_warrant_quote_keeps_its_conditions():
    paras = ["The Company issued warrants to a customer to purchase up to 160 million shares of common stock. "
             "The warrants vest in tranches as the customer reaches specified purchase milestones."]
    q = potential_shares(paras, 1_640_000_000)[0]
    assert "vest in tranches" in q


def test_use_of_proceeds_prefers_the_section_with_the_figure():
    paras = ["Use of Proceeds", "We expect to use the net proceeds to repurchase shares. See “Use of Proceeds.”",
             "Risk Factors", "Use of Proceeds",
             "We estimate the net proceeds to us will be approximately $24.885 billion. We expect to use all of the net "
             "proceeds to repurchase shares of our common stock.", "Capitalization"]
    q = use_of_proceeds(paras)
    assert "$24.885 billion" in q and not q.rstrip().endswith("Proceeds.”")


def test_no_company_names_in_code():
    import re as _re
    root = Path(__file__).resolve().parent.parent
    for p in list((root / "scripts").glob("*.py")) + list((root / "docs").glob("*.js")):
        assert not _re.search(r"\b(AMD|Salesforce|SoFi|Honest Company|NVIDIA)\b", p.read_text(encoding="utf-8")), p.name


# ---- Regression tests for the final check ------------------------------------------------------
def test_sec_unreachable_is_not_called_a_fund(monkeypatch):
    import tempfile
    tmp = Path(tempfile.mkdtemp())
    (tmp / "config.json").write_text(json.dumps({"tickers": [], "favourites": []}))
    monkeypatch.setattr(manage, "ROOT", tmp)

    def down(cik):
        raise manage.SecUnavailable("timeout")
    with pytest.raises(manage.SecUnavailable):   # a temporary outage is not a rejection
        manage.apply("add NVDA", {"NVDA": {"cik_str": 1045810, "title": "NVIDIA"}}, down)
    assert json.loads((tmp / "config.json").read_text())["tickers"] == []   # nothing changed
    assert "stays open" in manage.SEC_DOWN


def test_status_for_stale_company(monkeypatch):
    import tempfile
    tmp = Path(tempfile.mkdtemp())
    (tmp / "docs" / "data").mkdir(parents=True)
    (tmp / "docs" / "data" / "watchlist.json").write_text(json.dumps(
        {"companies": [{"ticker": "AAA"}, {"ticker": "BBB", "stale": True}]}))
    monkeypatch.setattr(manage, "ROOT", tmp)
    assert "ready" in manage.status("add AAA")
    assert "previous page is still shown" in manage.status("add BBB")
    assert "not shown yet" in manage.status("add CCC")


def test_both_periods_explanation_keeps_the_quarter_sentence():
    paras = ["Item 2. Management's Discussion and Analysis",
             "Other income (expense), net for the three months ended September 26, 2026 was $(902) million. "
             "Other income (expense), net for the nine months ended September 26, 2026 was $(139) million. "
             "The decrease in both periods was primarily driven by the change in fair value of warrant liability.",
             "Item 3. Quantitative and Qualitative Disclosures"]
    q = explanations(paras, {"other": [-964e6]})[0]["quote"]
    assert "three months" in q and "nine months" in q and "both periods" in q


def test_member_label_splits_lowercase_and():
    from scripts.why import member_label
    assert member_label("x:ProfessionalServicesandOtherMember") == "Professional Services and Other"
    assert member_label("x:ClientAndGamingMember") == "Client and Gaming"
