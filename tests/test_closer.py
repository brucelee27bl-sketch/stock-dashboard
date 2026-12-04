"""'Worth a closer look': rule-based fact sentences, in either direction, no verdict words."""
from datetime import date

from scripts.closer import closer_look

f = lambda v, p="a": {"v": v, "p": p}


def _q(fy, q, values=None, growth=None, ttm=None):
    return {"fy": fy, "q": q, "label": f"Q{q} FY{fy}", "values": values or {}, "growth": growth or {}, "ttm": ttm or {}}


def _text(item):
    return "".join(p if isinstance(p, str) else str(p.get("text") or p.get("n")) for p in item["parts"])


def test_flags_in_either_direction_and_none_for_a_quiet_company():
    qs = [_q(2025, 3, {"netDebt": f(-50.0)}, ttm={"netIncome": f(10.0), "fcf": f(5.0), "ocf": f(12.0)}),
          _q(2026, 1, growth={"revenue": {"yoy": -0.02}}), _q(2026, 2, growth={"revenue": {"yoy": -0.05}}),
          _q(2026, 3, {"netDebt": f(80.0), "equity": f(500.0), "dilutedShares": f(110.0), "revenue": f(90.0)},
             {"revenue": {"yoy": -0.1}, "dilutedShares": {"yoy": 0.1}},
             {"netIncome": f(-20.0), "fcf": f(-3.0), "ocf": f(-1.0)})]
    subs = {"filings": {"recent": {"form": ["8-K"], "filingDate": ["2026-10-01"], "items": ["4.01"], "accessionNumber": ["k"]}}}
    ins = {"totals": {"12": {"buys": {"count": 2, "value": 1e6}}}}
    val = {"ratios": {"pe": {"latest": {"v": 40.0, "date": "2026-06-30", "p": "k"},
                             "own5": {"n": 5, "outside": "above", "from": "2020", "to": "2024"}}}}
    out = closer_look({"quarterly": qs}, "standard", ins, val, subs, date(2026, 12, 4))
    secs = [o["section"] for o in out]
    assert secs == ["growing", "profitable", "cash", "owes", "shares", "recent", "insiders", "valuation"]
    text = " ".join(_text(o) for o in out).lower()
    for w in ("good", "bad", "strong", "weak", "cheap", "expensive", "warning", "risk", "buy ", "sell "):
        assert w not in text, w
    quiet = [_q(2025, 3, {"netDebt": f(10.0)}, ttm={"netIncome": f(10.0), "fcf": f(5.0), "ocf": f(12.0)}),
             _q(2026, 3, {"netDebt": f(11.0)}, {"revenue": {"yoy": 0.03}, "dilutedShares": {"yoy": 0.01}},
                {"netIncome": f(11.0), "fcf": f(6.0), "ocf": f(13.0)})]
    assert closer_look({"quarterly": quiet}, "standard", None, None, {"filings": {"recent": {}}}, date(2026, 12, 4)) == []


def test_banks_skip_cash_and_debt_rules():
    qs = [_q(2025, 3, {"netDebt": f(-5.0)}, ttm={"fcf": f(5.0)}), _q(2026, 3, {"netDebt": f(80.0)}, ttm={"fcf": f(-5.0)})]
    assert closer_look({"quarterly": qs}, "bank", None, None, {}, date(2026, 12, 4)) == []


def test_other_branches_and_odd_inputs():
    qs = [_q(2025, 3, {"netDebt": f(100.0)}),
          _q(2026, 3, {"netDebt": f(400.0), "equity": f(1000.0)}, ttm={"netIncome": f(30.0), "ocf": f(10.0)})]
    subs = {"filings": {"recent": {"form": ["8-K", "8-K"], "filingDate": ["2026-10-01", "2026-11-01"],
                                   "items": [None, "2.05"], "accessionNumber": ["a", "b"]}}}
    ins = {"totals": {"12": {"buys": {"count": 0}, "sales": {"count": 12, "people": 3}}}}       # value missing: no crash
    out = closer_look({"quarterly": qs}, "standard", ins, None, subs, date(2026, 12, 4))
    text = [_text(o) for o in out]
    assert [o["section"] for o in out] == ["cash", "owes", "recent", "insiders"]
    assert "more than 1.5 times" in text[0] and "rose from" in text[1] and "Item 2.05" in text[2]
    assert "12 open-market sales" in text[3] and "by 3 people" in text[3]


def test_revenue_runs_both_ways_count_the_whole_run():
    up = [_q(2026, i, growth={"revenue": {"yoy": 0.3}}) for i in range(1, 5)]
    out = closer_look({"quarterly": up}, "standard", None, None, {}, date(2026, 12, 4))
    assert "at least 20% higher than a year earlier in each of the last 4 quarters" in _text(out[0])
