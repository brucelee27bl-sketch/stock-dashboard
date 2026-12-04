"""Revenue outlook (company's own earnings releases) vs revenue reported."""
from scripts.guidance import parse_outlook, track


def test_reads_plain_revenue_ranges_with_their_period():
    o = parse_outlook("For the fourth quarter of 2026, AMD expects revenue to be approximately $17 billion, plus or minus 3%.")
    assert o[0]["period"] == {"kind": "Q", "q": 4, "fy": 2026} and round(o[0]["low"] / 1e9, 2) == 16.49 and round(o[0]["high"] / 1e9, 2) == 17.51
    o = parse_outlook("NVIDIA’s outlook for the third quarter of fiscal 2027 is as follows: •Revenue is expected to be $108.0 billion, plus or minus 2%.")
    assert o[0]["period"] == {"kind": "Q", "q": 3, "fy": 2027} and round(o[0]["low"] / 1e9, 2) == 105.84
    o = parse_outlook("•Initiates fourth quarter FY27 revenue guidance of $12.14 billion to $12.29 billion, up 8% - 10% Y/Y")
    assert o[0]["period"] == {"kind": "Q", "q": 4, "fy": 2027} and o[0]["low"] == 12.14e9 and o[0]["high"] == 12.29e9
    o = parse_outlook("The Company is raising its full year 2026 financial outlook. UpdatedPrior Revenue $322 million to $325 million $319 million to $325 million")
    assert o == [{"period": {"kind": "FY", "fy": 2026}, "low": 322e6, "high": 325e6, "quote": o[0]["quote"]}]


def test_adjusted_growth_constant_currency_and_no_period_are_not_read():
    assert parse_outlook("For the full year, management now expects to deliver adjusted net revenue of approximately $5.04 billion.") == []
    assert parse_outlook("The company expects full-year constant currency revenue growth in the range of four-to-five percent.") == []
    assert parse_outlook("•Revenue is expected to be $78.0 billion, plus or minus 2%.") == []          # no period named
    assert parse_outlook("Initiates fourth quarter FY27 subscription and support revenue of $11 billion to $12 billion") == []


def test_track_compares_with_the_reported_quarter_and_skips_after_the_fact():
    fin = {"quarterly": [{"fy": 2026, "q": 3, "end": "2026-09-30", "values": {"revenue": {"v": 13.38e9, "p": "q3"}}},
                         {"fy": 2026, "q": 4, "end": "2026-12-31", "values": {}}], "annual": []}
    hist = [{"filed": "2026-11-03", "accn": "r2", "url": "u2", "text": "For the fourth quarter of 2026, AMD expects revenue to be approximately $17 billion, plus or minus 3%."},
            {"filed": "2026-08-04", "accn": "r1", "url": "u1", "text": "For the third quarter of 2026, AMD expects revenue to be approximately $13 billion, plus or minus $300 million."},
            {"filed": "2026-10-20", "accn": "r0", "url": "u0", "text": "For the third quarter of 2026 revenue was $13.4 billion to $13.5 billion."}]
    rows = track(hist, fin)
    assert [(r["period"], r["result"]) for r in rows] == [("Q4 FY2026", None), ("Q3 FY2026", "above")]   # r0: after the quarter ended


def test_quarter_of_fiscal_year_is_a_quarter_and_segments_are_not_total():
    o = parse_outlook("For the fourth quarter of fiscal year 2027, revenue is expected to be $3.0 billion to $3.2 billion.")
    assert o[0]["period"] == {"kind": "Q", "q": 4, "fy": 2027}
    assert parse_outlook("For fiscal 2027, fourth quarter revenue is expected to be $3.0 billion to $3.2 billion.") == []
    assert parse_outlook("Data Center revenue is expected to be $3.0 billion to $3.2 billion in the fourth quarter of fiscal 2027.") == []
    assert parse_outlook("For the fourth quarter of fiscal 2027, revenue, excluding the divested business, of $3.0 billion to $3.2 billion.") == []
    assert parse_outlook("Third quarter fiscal 2027 revenue was $3.1 billion. Outlook for the fourth quarter. Revenue is expected to be $3.3 billion, plus or minus 2%.") == []


def test_table_heading_glued_words_are_read():
    o = parse_outlook("The Company is raising its full year 2026 financial outlook. UpdatedPrior Revenue $322 million to $325 million $319 million to $325 million")
    assert o and o[0]["low"] == 322e6 and o[0]["quote"].endswith("$325 million")
