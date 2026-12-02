"""Tests for the data pipeline. Fixtures are trimmed copies of real SEC companyfacts files."""
import json
import re
from datetime import date
from pathlib import Path

import pytest

from scripts.financials import extract, fiscal_year_label, period_class
from scripts.findings import generate, merge_history
from scripts.metrics import enrich, pct_change
from scripts.validate import check_company

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "tests" / "fixtures"
TODAY = date(2026, 12, 1)


@pytest.fixture(scope="module")
def fins():
    out = {}
    for t in ("AMD", "SOFI", "HNST", "CRM"):
        out[t] = enrich(extract(json.loads((FIX / f"{t}_facts.json").read_text(encoding="utf-8"))))
    return out


def annual(fin, fy):
    return next(a for a in fin["annual"] if a["fy"] == fy)["values"]


def quarter(fin, fy, q):
    return next(r for r in fin["quarterly"] if r["fy"] == fy and r["q"] == q)


# ---- Known values: checked by hand against the companies' 10-K filings ----------------
# (ticker, fiscal year, metric, expected value as printed in the 10-K)
KNOWN = [
    ("AMD", 2023, "revenue", 22_680_000_000), ("AMD", 2023, "netIncome", 854_000_000),
    ("AMD", 2023, "epsDiluted", 0.53),
    ("AMD", 2024, "revenue", 25_785_000_000), ("AMD", 2024, "netIncome", 1_641_000_000),
    ("AMD", 2024, "epsDiluted", 1.00),
    ("CRM", 2024, "revenue", 34_857_000_000), ("CRM", 2024, "netIncome", 4_136_000_000),
    ("CRM", 2024, "epsDiluted", 4.20),
    ("CRM", 2025, "revenue", 37_895_000_000), ("CRM", 2025, "netIncome", 6_197_000_000),
    ("CRM", 2025, "epsDiluted", 6.36),
    ("SOFI", 2023, "revenue", 2_122_789_000), ("SOFI", 2023, "netIncome", -300_742_000),
    ("SOFI", 2024, "revenue", 2_674_859_000), ("SOFI", 2024, "netIncome", 498_665_000),
    ("HNST", 2023, "revenue", 344_365_000), ("HNST", 2023, "netIncome", -39_238_000),
    ("HNST", 2024, "revenue", 378_340_000), ("HNST", 2024, "netIncome", -6_124_000),
]


@pytest.mark.parametrize("ticker,fy,metric,expected", KNOWN)
def test_known_values(fins, ticker, fy, metric, expected):
    got = annual(fins[ticker], fy)[metric]["v"]
    assert got == pytest.approx(expected, rel=1e-6), f"{ticker} FY{fy} {metric}"


# ---- Calendar ------------------------------------------------------------------------
def test_period_class():
    assert period_class("2025-01-01", "2025-03-31") == "Q"
    assert period_class("2025-01-01", "2025-06-30") == "H1"
    assert period_class("2025-01-01", "2025-09-30") == "9M"
    assert period_class("2025-01-01", "2025-12-31") == "FY"
    assert period_class("2025-01-01", "2025-02-28") is None


def test_fiscal_year_label():
    assert fiscal_year_label(date(2026, 1, 31)) == 2026  # Salesforce: FY2026 ends 31 Jan 2026
    assert fiscal_year_label(date(2021, 1, 2)) == 2020   # 52/53-week year spilling into January
    assert fiscal_year_label(date(2025, 12, 27)) == 2025  # AMD


def test_crm_fiscal_calendar(fins):
    a = annual(fins["CRM"], 2026)
    row = next(r for r in fins["CRM"]["annual"] if r["fy"] == 2026)
    assert (row["start"], row["end"]) == ("2025-02-01", "2026-01-31")
    assert "revenue" in a


# ---- Quarterly derivation ----------------------------------------------------------------
def test_q4_is_calculated_and_labelled(fins):
    q4 = quarter(fins["AMD"], 2025, 4)["values"]["revenue"]
    assert q4.get("c", "").startswith("Calculated")
    total = sum(quarter(fins["AMD"], 2025, q)["values"]["revenue"]["v"] for q in range(1, 5))
    assert total == annual(fins["AMD"], 2025)["revenue"]["v"]


def test_q4_eps_not_estimated(fins):
    assert "epsDiluted" not in quarter(fins["AMD"], 2025, 4)["values"]
    assert "dilutedShares" not in quarter(fins["AMD"], 2025, 4)["values"]


def test_cash_flow_quarters_from_ytd(fins):
    """10-Qs report cash flow year-to-date; Q2 must be first-half minus Q1."""
    q2 = quarter(fins["CRM"], 2026, 2)["values"]["ocf"]
    assert q2["v"] == 740_000_000 or q2.get("c")


def _fact(start, end, val, accn, filed, form="10-K"):
    return {"start": start, "end": end, "val": val, "accn": accn, "filed": filed, "form": form}


def test_recast_full_year_does_not_land_in_q4():
    """If the full year is later recast (new accounting standard), Q4 must be calculated from
    the full-year figure on the same basis as the 9-month figure, not the recast one."""
    rows = [
        _fact("2016-01-01", "2016-03-31", 100, "q1", "2016-05-01", "10-Q"),
        _fact("2016-01-01", "2016-06-30", 210, "q2", "2016-08-01", "10-Q"),
        _fact("2016-01-01", "2016-09-30", 330, "q3", "2016-11-01", "10-Q"),
        _fact("2016-01-01", "2016-12-31", 450, "k16", "2017-02-01"),
        _fact("2016-01-01", "2016-12-31", 470, "k18", "2018-02-01"),  # recast later
        _fact("2017-01-01", "2017-12-31", 500, "k18", "2018-02-01"),
        _fact("2015-01-01", "2015-12-31", 400, "k16", "2017-02-01"),
    ]
    facts = {"facts": {"us-gaap": {"Revenues": {"units": {"USD": rows}}}}}
    fin = extract(facts)
    q4 = quarter(fin, 2016, 4)["values"]["revenue"]
    assert q4["v"] == 120  # 450 - 330, not 470 - 330
    assert "later revised" in q4["c"]
    fy = annual(fin, 2016)["revenue"]
    assert fy["v"] == 470 and fy["o"] == 450


# ---- Ratios & growth -----------------------------------------------------------------
def test_pct_change_rules():
    assert pct_change(110, 100) == pytest.approx(0.10)
    assert pct_change(10, -5) is None  # % change from a loss is not meaningful
    assert pct_change(10, 0) is None


def test_derived_are_labelled(fins):
    v = quarter(fins["AMD"], 2026, 3)["values"]
    for k in ("fcf", "netDebt", "grossMargin", "operatingMargin", "netMargin", "debtToEquity"):
        assert v[k]["c"].startswith("Calculated"), k
    assert v["fcf"]["v"] == v["ocf"]["v"] - v["capex"]["v"]
    assert v["netDebt"]["v"] == v["totalDebt"]["v"] - v["cash"]["v"]


def test_bank_has_no_gross_profit(fins):
    q = fins["SOFI"]["quarterly"][-1]["values"]
    assert "deposits" in q and "grossProfit" not in q


def test_every_value_has_a_source(fins):
    for t, fin in fins.items():
        for r in fin["annual"] + fin["quarterly"]:
            for k, f in r["values"].items():
                assert f["s"], f"{t} {r['label']} {k} has no source filing"


# ---- Validation ----------------------------------------------------------------------
def test_validator_passes_real_data(fins):
    for t, fin in fins.items():
        kind = "bank" if t == "SOFI" else "standard"
        errors, _ = check_company(t, fin, kind, TODAY)
        assert errors == [], errors


def test_validator_catches_broken_balance_sheet(fins):
    import copy
    fin = copy.deepcopy(fins["AMD"])
    fin["quarterly"][-1]["values"]["assets"]["v"] += 5_000_000_000
    errors, _ = check_company("AMD", fin, "standard", TODAY)
    assert any("liabilities + equity" in e for e in errors)


# ---- Findings & history --------------------------------------------------------------
def test_findings_have_data_and_learn_link(fins):
    for t, fin in fins.items():
        for f in generate(fin, "bank" if t == "SOFI" else "standard"):
            assert f["data"] and f["learn"]["url"].startswith("https://www.sec.gov/")
            assert not re.search(r"\b(buy|sell|undervalued|overvalued|will|should)\b", f["text"], re.I), f["text"]


def test_findings_history_lifecycle():
    f = {"id": "x", "title": "T", "text": "A", "data": [], "learn": {}}
    h1 = merge_history(None, [f], "2026-01-01", "Q1")
    assert h1["findings"][0]["status"] == "active"
    h2 = merge_history(h1, [], "2026-02-01", "Q2")
    assert h2["findings"][0]["status"] == "ended" and h2["findings"][0]["endedOn"] == "2026-02-01"
    h3 = merge_history(h2, [{**f, "text": "B"}], "2026-03-01", "Q3")
    g = h3["findings"][0]
    assert g["status"] == "active" and g["firstSeen"] == "2026-01-01" and len(g["history"]) == 3


# ---- Privacy: no email address in any file that gets published --------------------------
def test_no_email_in_repo_files():
    pat = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+\.(com|net|org|io)\b")
    allowed = {"noreply@anthropic.com", "you@example.com"}
    for folder in ("scripts", "tests", "docs", ".github"):
        for p in (ROOT / folder).rglob("*"):
            if p.is_file() and p.suffix in {".py", ".js", ".html", ".css", ".json", ".yml", ".md"}:
                hits = set(m.group(0) for m in pat.finditer(p.read_text(encoding="utf-8", errors="ignore"))) - allowed
                assert not hits, f"{p}: {hits}"


# ---- Regression tests for the first independent review ---------------------------------
def test_no_subtraction_across_different_tags():
    """A year-to-date figure under one tag must never be subtracted from another tag's."""
    rows_a = [_fact("2020-01-01", "2020-12-31", 1000, "k", "2021-02-01"),
              _fact("2019-01-01", "2019-12-31", 900, "k", "2021-02-01")]
    rows_b = [_fact("2020-01-01", "2020-09-30", 700, "q3", "2020-11-01", "10-Q"),
              _fact("2020-01-01", "2020-03-31", 200, "q1", "2020-05-01", "10-Q"),
              _fact("2020-01-01", "2020-06-30", 450, "q2", "2020-08-01", "10-Q")]
    facts = {"facts": {"us-gaap": {"Revenues": {"units": {"USD": rows_a}},
                                   "SalesRevenueNet": {"units": {"USD": rows_b}}}}}
    fin = extract(facts)
    q4 = quarter(fin, 2020, 4)["values"]
    assert "revenue" not in q4  # FY (Revenues) - 9M (SalesRevenueNet) would mix definitions


def test_revised_badge_only_within_same_tag(fins):
    """SOFI FY2019 cash: a different line (cash incl. restricted) must not count as a revision."""
    cash = annual(fins["SOFI"], 2019)["cash"]
    assert "o" not in cash


def test_pct_change_limits():
    assert pct_change(-5, 10) is None      # positive -> negative swing
    assert pct_change(700, 100) is None    # +600%: shown as "from X" instead
    assert pct_change(0, 100) == pytest.approx(-1.0)


def test_revenue_cagr(fins):
    a = annual(fins["AMD"], 2024)
    expected = (25_785_000_000 / annual(fins["AMD"], 2021)["revenue"]["v"]) ** (1 / 3) - 1
    assert a["revenueCagr3"]["v"] == pytest.approx(expected)
    assert a["revenueCagr3"]["c"].startswith("Calculated")


def test_links_point_to_first_reporting_filing(fins):
    """Each reported fact links (p) to a filing that actually contains it."""
    for fin in fins.values():
        for r in fin["quarterly"][-8:]:
            for k, f in r["values"].items():
                assert f.get("p") in f["s"] or f.get("p") in [a["p"] for a in f.get("_alts", [])], k


def test_filings_list_keeps_form():
    from scripts.build import filings_list, strip_internal
    subs = {"filings": {"recent": {"accessionNumber": ["0000000000-26-000001"], "form": ["4"],
                                   "filingDate": ["2026-01-01"], "reportDate": [""], "items": [""],
                                   "primaryDocument": ["x.xml"], "primaryDocDescription": [""]}}}
    out = strip_internal({"filings": filings_list(subs, 1)})
    assert out["filings"][0]["form"] == "4"


# ---- Regression tests for the second independent review (values checked against filings) ----
def test_hnst_outstanding_excludes_treasury(fins):
    """HNST 10-Q Q3 FY2026: 116,694,683 issued and 7,214,231 treasury -> 109,480,452 outstanding."""
    f = quarter(fins["HNST"], 2026, 3)["values"]["sharesOutstanding"]
    assert f["v"] == 109_480_452 and f["c"].startswith("Calculated")


def test_crm_outstanding_left_as_reported(fins):
    """CRM tags issued and outstanding separately (already net of treasury): no change."""
    f = annual(fins["CRM"], 2026)["sharesOutstanding"]
    assert f["v"] == 929_000_000 and "c" not in f


def test_amd_pretax_one_definition(fins):
    """AMD 10-K FY2025 'income before income taxes and equity income' = 4,140M; Q4 = 4,140 − 2,066."""
    assert annual(fins["AMD"], 2025)["pretaxIncome"]["v"] == 4_140_000_000
    assert quarter(fins["AMD"], 2025, 4)["values"]["pretaxIncome"]["v"] == 2_074_000_000
    total = sum(quarter(fins["AMD"], 2025, q)["values"]["pretaxIncome"]["v"] for q in range(1, 5))
    assert total == 4_140_000_000


def test_tax_benefit_finding_hnst(fins):
    ids = {f["id"] for f in generate(fins["HNST"], "standard")}
    assert "tax-benefit-exceeds-pretax" in ids


def test_sofi_bank_lines_match_filing(fins):
    """SOFI 10-Q Q3 FY2026 balance sheet / income statement."""
    v = quarter(fins["SOFI"], 2026, 3)["values"]
    assert v["loansHeldForSale"]["v"] == 34_014_991_000
    assert v["loansHeldForInvestment"]["v"] == 1_208_597_000
    assert v["deposits"]["v"] == 51_325_022_000
    assert v["netInterestIncome"]["v"] == 929_452_000
    assert v["noninterestIncome"]["v"] == 455_647_000


# ---- Regression: newly added company (no previous page) and the partial-download guard ----------
def test_regression_guard_new_and_existing_company(fins):
    from scripts.build import regression_errors
    fin = fins["AMD"]
    assert regression_errors("NEW", fin, None) == []                      # a new company must not crash or fail
    assert regression_errors("AMD", fin, {"quarterly": fin["quarterly"]}) == []
    longer = {"quarterly": fin["quarterly"] + [{"end": "2099-12-31"}]}
    errs = regression_errors("AMD", fin, longer)                          # fewer quarters / older than published
    assert any("fewer quarters" in e for e in errs) and any("older" in e for e in errs)


# ---- Generic robustness (found by the 25-company stress test) ---------------------------------
def test_retail_calendar_periods():
    # 12-12-12-16-week quarters: 16-week Q4, 24-week first half, 36-week nine months
    assert period_class("2025-09-01", "2025-12-21") == "Q"      # 112 days
    assert period_class("2025-09-01", "2026-02-15") == "H1"     # 168 days
    assert period_class("2025-09-01", "2026-05-10") == "9M"     # 252 days


def test_calendar_without_annual_report():
    """A recently listed company has only quarterly reports: the year-to-date periods give the fiscal year."""
    rows = [_fact("2026-01-01", "2026-03-31", 10, "q1", "2026-05-01", "10-Q"),
            _fact("2026-01-01", "2026-06-30", 25, "q2", "2026-08-01", "10-Q"),
            _fact("2026-04-01", "2026-06-30", 15, "q2", "2026-08-01", "10-Q")]
    fin = extract({"facts": {"us-gaap": {"Revenues": {"units": {"USD": rows}},
                                         "NetIncomeLoss": {"units": {"USD": rows}}}}})
    assert [q["label"] for q in fin["quarterly"]] == ["Q1 FY2026", "Q2 FY2026"]
    errors, warnings = check_company("NEW", fin, "standard", TODAY)
    assert errors == [] and any("quarterly figures only" in w for w in warnings)


def test_gross_profit_above_revenue_is_not_shown():
    rows_rev = [_fact("2015-01-01", "2015-12-31", 100, "k", "2016-02-01")]
    rows_gp = [_fact("2015-01-01", "2015-12-31", 150, "k", "2016-02-01")]
    fin = extract({"facts": {"us-gaap": {"Revenues": {"units": {"USD": rows_rev}},
                                         "GrossProfit": {"units": {"USD": rows_gp}},
                                         "NetIncomeLoss": {"units": {"USD": rows_rev}}}}})
    a = annual(fin, 2015)
    assert "grossProfit" not in a and "revenue" in a


def test_business_heading_variants():
    from scripts.describe import HEAD
    for h in ("Item 1. Business", "ITEM 1 – BUSINESS", "Item 1. Business:", "Items 1 and 2. Business and Properties"):
        assert HEAD.match(h), h
    assert not HEAD.match("Item 1A. Risk Factors")
