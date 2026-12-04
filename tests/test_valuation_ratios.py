"""Valuation ratios: own history (5 / 10 years before the latest), peer ratios and the checks list."""
from datetime import date

from scripts import sectors
from scripts.valuation import checks, compare, own_history


def test_compare_is_a_plain_comparison_with_15_percent_band():
    assert compare(11.4, 10) == "in line with" and compare(8.6, 10) == "in line with"
    assert compare(8.4, 10) == "below" and compare(11.6, 10) == "above"
    assert compare(None, 10) is None and compare(5, -3) is None and compare(5, None) is None


def test_own_history_uses_the_years_before_the_latest():
    hist = [{"date": f"{2014 + i}-06-30", "p": f"a{i}", "pe": float(10 + i), "pb": None} for i in range(12)]
    r = own_history(hist, "standard")["pe"]
    assert r["latest"]["v"] == 21.0 and r["latest"]["p"] == "a11"
    assert r["own5"]["n"] == 5 and r["own5"]["avg"] == 18.0 and r["own5"]["min"] == 16 and r["own5"]["label"] == "above"
    assert r["own5"]["of"] == 5 and r["own5"]["outside"] == "above"                 # 21 is above every earlier year
    assert r["own10"]["n"] == 10 and r["own10"]["from"] == "2015" and r["own10"]["to"] == "2024"
    assert "own5" not in own_history(hist, "standard")["pb"]                  # no meaningful years
    assert set(own_history(hist, "bank")) == {"pe", "pb"}                      # banks: P/E and P/B only


def test_peer_ratios_on_the_same_basis():
    F = lambda v, end="2025-12-31": {"v": v, "accn": "x", "end": end}
    data = {("EntityPublicFloat", "CY2025Q2I"): {1: F(1000, "2025-06-30"), 2: F(500, "2025-06-30")},
            ("EntityPublicFloat", "CY2025Q4I"): {2: F(800, "2025-12-31")},
            ("NetIncomeLoss", "CY2025"): {1: F(50), 2: F(-10)},
            ("NetCashProvidedByUsedInOperatingActivities", "CY2025"): {1: F(120)},
            ("PaymentsToAcquireProductiveAssets", "CY2025"): {1: F(20)},
            ("OperatingIncomeLoss", "CY2025"): {1: F(70), 2: F(5)}, ("DepreciationDepletionAndAmortization", "CY2025"): {1: F(12), 2: F(1)},
            ("DepreciationAndAmortization", "CY2025"): {1: F(30)}, ("CashAndCashEquivalentsAtCarryingValue", "CY2025Q4I"): {1: F(100), 2: F(9)},
            ("StockholdersEquity", "CY2025Q4I"): {1: F(400)},
            ("LongTermDebtNoncurrent", "CY2025Q4I"): {1: F(150)}, ("DebtCurrent", "CY2025Q4I"): {1: F(50)}}
    out = sectors.valuation_values(2025, None, None, fr=lambda t, p: data.get((t, p), {}))
    a = out[1]
    assert a["pe"] == 20 and a["pfcf"] == 10 and a["fcfYield"] == 0.1 and a["pb"] == 2.5
    assert a["evEbitda"] == (1000 + 200 - 100) / 100
    assert out[2]["evEbitda"] is None                                               # no debt line: unknown, no EV
    assert out[2]["float"] == 800 and out[2]["pe"] is None                    # latest cover in the year; a loss: no P/E


def _q(fy, q, values=None, growth=None, ttm=None):
    return {"fy": fy, "q": q, "label": f"Q{q} FY{fy}", "values": values or {}, "growth": growth or {}, "ttm": ttm or {}}


def test_checks_list_flags_from_8k_items_and_insider_totals():
    f = lambda v: {"v": v, "p": "a"}
    fin = {"annual": [{"label": f"FY{y}", "values": {"revenue": f(100 + y), "netDebt": f(5)}} for y in (2023, 2024, 2025)],
           "quarterly": [_q(2025, 3, {"totalDebt": f(40), "netDebt": f(6)}, {"revenue": {"yoy": 0.1}, "dilutedShares": {"yoy": -0.02}},
                            {"fcf": f(20), "netIncome": f(10), "ocf": f(25)})]}
    subs = {"filings": {"recent": {"form": ["8-K", "8-K", "10-Q"], "filingDate": ["2026-05-01", "2024-01-01", "2026-06-01"],
                                   "items": ["2.05,9.01", "4.02", ""], "accessionNumber": ["k1", "k2", "q1"]}}}
    ins = {"totals": {"12": {"buys": {"count": 1, "value": 9.0}, "sales": {"count": 0, "value": 0}}}}
    out = checks(fin, subs, ins, "standard", date(2026, 12, 3))
    text = {c["section"]: "".join(p if isinstance(p, str) else str(p.get("text") or p.get("n")) for p in c["parts"]) for c in out}
    assert "Item 2.05" in text["recent"] and "4.02" not in text["recent"].split(":", 1)[1]   # older than 12 months: left out
    assert "1 open-market purchase" in text["insiders"] and "0 open-market sales" in text["insiders"]
    assert "2.0" in text["owes"]                                                          # 40 ÷ 20
    assert "down 2.0%" in text["shares"]
    quiet = checks(fin, {"filings": {"recent": {}}}, None, "bank", date(2026, 12, 3))
    assert "No 8-K report" in "".join(p for p in quiet[-1]["parts"] if isinstance(p, str))
    assert not any(c["section"] in ("owes", "cash") for c in quiet)                         # banks: no FCF / net-debt checks


def test_da_uses_the_largest_figure_that_includes_amortization():
    from scripts.financials import _da_maps
    row = lambda v, accn: {"start": "2025-01-01", "end": "2025-12-31", "val": v, "accn": accn, "fy": 2025, "fp": "FY",
                           "form": "10-K", "filed": "2026-02-01", "frame": "CY2025"}
    facts = {"facts": {"us-gaap": {"DepreciationDepletionAndAmortization": {"units": {"USD": [row(12, "a")]}},
                                   "DepreciationAndAmortization": {"units": {"USD": [row(30, "a")]}},
                                   "Depreciation": {"units": {"USD": [row(50, "a")]}}}}}
    (name, m), = _da_maps(facts)
    assert name == "da" and [f["v"] for f in m.values()] == [30]                    # depreciation-only tag not used


def test_missing_ratio_says_why():
    from scripts.valuation import float_history
    facts = {"facts": {"dei": {"EntityPublicFloat": {"units": {"USD": [
        {"end": "2025-06-30", "val": 100.0, "accn": "k", "form": "10-K", "filed": "2026-02-01"}]}}}}}
    q = lambda fy, n, end, ttm, values=None: {"fy": fy, "q": n, "label": f"Q{n} FY{fy}", "end": end, "ttm": ttm, "values": values or {}}
    fin = {"annual": [{"end": "2025-12-31", "values": {}}],
           "quarterly": [q(2025, 2, "2025-06-30", {"netIncome": {"v": -5.0}}, {"equity": {"v": 50.0, "p": "a"}})]}
    subs = {"filings": {"recent": {"accessionNumber": ["k"], "reportDate": ["2025-12-31"]}}}
    h = float_history(facts, fin, subs)[0][-1]
    assert h["pb"] == 2.0 and h["why"]["pe"] == "notPositive" and h["why"]["pfcf"] == "missing" and h["why"]["evEbitda"] == "missing"


def test_ev_ebitda_says_which_side_is_not_positive():
    from scripts.valuation import float_history
    facts = {"facts": {"dei": {"EntityPublicFloat": {"units": {"USD": [
        {"end": "2025-06-30", "val": 100.0, "accn": "k", "form": "10-K", "filed": "2026-02-01"}]}}}}}
    subs = {"filings": {"recent": {"accessionNumber": ["k"], "reportDate": ["2025-12-31"]}}}
    def run(oi, cash):
        q = {"fy": 2025, "q": 2, "label": "Q2 FY2025", "end": "2025-06-30",
             "ttm": {"operatingIncome": {"v": oi}, "da": {"v": 5.0}},
             "values": {"cash": {"v": cash, "p": "a"}, "totalDebt": {"v": 10.0, "p": "a"}}}
        return float_history(facts, {"annual": [{"end": "2025-12-31", "values": {}}], "quarterly": [q]}, subs)[0][-1]["why"]["evEbitda"]
    assert run(-20.0, 1.0) == "ebitdaNotPositive"
    assert run(20.0, 500.0) == "evNotPositive"
