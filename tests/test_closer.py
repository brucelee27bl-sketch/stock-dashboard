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


def test_total_debt_rule_both_ways_and_not_twice():
    up = [_q(2025, 3, {"totalDebt": f(100.0), "netDebt": f(-500.0)}),
          _q(2026, 3, {"totalDebt": f(300.0), "netDebt": f(-300.0), "assets": f(5000.0)})]
    out = closer_look({"quarterly": up}, "standard", None, None, {}, date(2026, 12, 4))
    assert [o["id"] for o in out] == ["total-debt-up"] and "rose from" in _text(out[0])
    down = [_q(2025, 3, {"totalDebt": f(400.0), "netDebt": f(300.0)}), _q(2026, 3, {"totalDebt": f(100.0), "netDebt": f(-50.0)})]
    ids = [o["id"] for o in closer_look({"quarterly": down}, "standard", None, None, {}, date(2026, 12, 4))]
    assert ids == ["debt-vs-cash"]                                  # the net-debt rule already covers this year


def test_history_keeps_every_item_and_marks_ended_ones():
    from scripts.closer import merge_history
    a, b = {"id": "a", "section": "x", "parts": ["A1"]}, {"id": "b", "section": "y", "parts": ["B"]}
    h = merge_history(None, [a, b], "2026-12-01")
    h = merge_history(h, [{**a, "parts": ["A2"]}], "2026-12-02")
    items = {x["id"]: x for x in h["items"]}
    assert items["a"]["status"] == "active" and items["a"]["firstSeen"] == "2026-12-01" and items["a"]["parts"] == ["A2"]
    assert items["b"]["status"] == "ended" and items["b"]["endedOn"] == "2026-12-02"
    h = merge_history(h, [a, b], "2026-12-05")                       # back again: active, earlier spell remembered
    items = {x["id"]: x for x in h["items"]}
    assert items["b"]["status"] == "active" and items["b"]["firstSeen"] == "2026-12-05" and items["b"]["earlier"][0]["endedOn"] == "2026-12-02"
    assert len(h["items"]) == 2                                      # nothing is ever deleted


def test_unchecked_groups_and_q4_gap_do_not_end_items():
    from scripts.closer import merge_history
    h = merge_history(None, [{"id": "insiders", "parts": ["x"]}, {"id": "ratio-pe-below", "parts": ["y"]}], "2026-12-01")
    h = merge_history(h, [], "2026-12-02", unchecked=("insiders", "ratio-"))
    assert all(x["status"] == "active" and x["firstSeen"] == "2026-12-01" for x in h["items"])
    assert merge_history({"items": None}, [], "2026-12-02") == {"items": []}           # old or partial file: no crash
    qs = [_q(2025, 3, {"dilutedShares": f(100.0)}, {"dilutedShares": {"yoy": 0.1}}), _q(2025, 4)]   # Q4: no share figure
    out = closer_look({"quarterly": qs}, "standard", None, None, {}, date(2026, 2, 20))
    assert [o["id"] for o in out] == ["shares-up"]                                        # the latest quarter with a figure
