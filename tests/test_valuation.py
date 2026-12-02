"""Public float history (10-K cover, dei:EntityPublicFloat): date and scale checks, 12-month multiples.
The wrong-date and wrong-scale cases copy real errors in SEC data (AMD FY2025 10-K date; CELH 2022 10-K/A scale)."""
from scripts.valuation import float_history, live_inputs


def _ttm(rev, ni, fcf):
    return {"revenue": {"v": rev, "c": "Calculated"}, "netIncome": {"v": ni, "c": "Calculated"}, "fcf": {"v": fcf, "c": "Calculated"}}


FIN = {
    "annual": [{"end": "2023-12-30"}, {"end": "2024-12-28"}, {"end": "2025-12-27"}],
    "quarterly": [{"q": 2, "end": "2023-07-01", "label": "Q2 FY2023", "ttm": _ttm(100.0, -5.0, 10.0)},
                  {"q": 2, "end": "2024-06-29", "label": "Q2 FY2024", "ttm": _ttm(200.0, 20.0, 30.0)},
                  {"q": 2, "end": "2025-06-28", "label": "Q2 FY2025", "ttm": _ttm(400.0, 50.0, 40.0)}],
    "coverShares": [{"date": "2026-01-30", "v": 1000.0, "p": "a-cover"}],
}


def _facts(rows):
    return {"facts": {"dei": {"EntityPublicFloat": {"units": {"USD": rows}}}}}


def _subs(pairs):
    return {"filings": {"recent": {"accessionNumber": [a for a, _ in pairs], "reportDate": [d for _, d in pairs]}}}


ROWS = [
    {"end": "2023-06-30", "val": 1000, "form": "10-K", "accn": "k23", "filed": "2024-02-01"},
    {"end": "2024-06-28", "val": 2000, "form": "10-K", "accn": "k24", "filed": "2025-02-01"},
    # last year's date left on this year's figure (copy error): corrected to the Q2 end, with a note
    {"end": "2024-06-28", "val": 3000, "form": "10-K", "accn": "k25", "filed": "2026-02-01"},
]
SUBS = _subs([("k23", "2023-12-30"), ("k24", "2024-12-28"), ("k25", "2025-12-27")])


def test_copy_error_date_corrected_and_multiples():
    h, notes = float_history(_facts(ROWS), FIN, SUBS)
    assert [(x["date"], x["v"]) for x in h] == [("2023-06-30", 1000), ("2024-06-28", 2000), ("2025-06-27", 3000)]  # Saturday quarter end -> last weekday
    assert h[2]["dateNote"] and "2024-06-28" in h[2]["dateNote"] and not h[1]["dateNote"]
    assert h[2]["ps"] == 3000 / 400 and h[2]["pe"] == 3000 / 50 and h[2]["fcfYield"] == 40 / 3000
    assert h[0]["pe"] is None and h[0]["loss"] is True          # a loss year has no earnings multiple
    assert notes == []


def test_scale_error_excluded():
    rows = [dict(ROWS[0]), {**ROWS[1], "val": 2000 * 1000}, dict(ROWS[2])]   # one year 1000x too big
    h, notes = float_history(_facts(rows), FIN, SUBS)
    assert [x["date"] for x in h] == ["2023-06-30", "2025-06-27"] and len(notes) == 1 and "not shown" in notes[0]


def test_date_not_fitting_and_not_a_copy_error_is_dropped():
    rows = [{"end": "2025-12-27", "val": 5, "form": "10-K", "accn": "k25", "filed": "2026-02-01"}]  # e.g. a pre-listing shell
    h, notes = float_history(_facts(rows), FIN, SUBS)
    assert h == [] and "does not fit" in notes[0]


def test_amendment_with_same_fiscal_year_keeps_latest():
    rows = ROWS[:2] + [{**ROWS[1], "val": 2100, "form": "10-K/A", "accn": "k24a", "filed": "2025-03-01"}]
    h, _ = float_history(_facts(rows), FIN, _subs([("k23", "2023-12-30"), ("k24", "2024-12-28"), ("k24a", "2024-12-28")]))
    assert [x["v"] for x in h] == [1000, 2100]


def test_live_inputs_from_filings_only():
    li = live_inputs(FIN)
    assert li["shares"] == 1000 and li["sharesAccn"] == "a-cover" and li["revenue"]["v"] == 400 and li["quarter"] == "Q2 FY2025"


def test_amendment_with_scale_error_falls_back_to_original():
    rows = ROWS[:2] + [{**ROWS[1], "val": 2000 * 1000, "form": "10-K/A", "accn": "k24a", "filed": "2025-03-01"}, ROWS[2]]
    subs = _subs([("k23", "2023-12-30"), ("k24", "2024-12-28"), ("k24a", "2024-12-28"), ("k25", "2025-12-27")])
    h, notes = float_history(_facts(rows), FIN, subs)
    assert [x["v"] for x in h] == [1000, 2000, 3000] and h[1]["p"] == "k24" and "instead" in notes[0]


def test_live_hidden_for_old_or_one_class_share_count():
    old = {**FIN, "coverShares": [{"date": "2011-02-01", "v": 1000.0, "p": "x"}]}
    assert "too old" in live_inputs(old)["unavailable"]
    q = [dict(r) for r in FIN["quarterly"]]
    q[-1]["values"] = {"dilutedShares": {"v": 1_000_000.0}}
    one_class = {**FIN, "quarterly": q, "coverShares": [{"date": "2025-07-30", "v": 1000.0, "p": "x"}]}
    assert "share classes" in live_inputs(one_class)["unavailable"]
