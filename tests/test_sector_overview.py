"""Sectors page data: medians and shares per sector, calendar periods, the company list inside the SEC data sets."""
import io
import zipfile
from datetime import date

from scripts import sector_overview as so


def _f(v, tag="Revenues"):
    return {"v": v, "accn": "a", "tag": tag}


def _co(rev, ni=None, oi=None, tag="Revenues"):
    d = {"revenueTags": {tag: _f(rev, tag)}, "revenue": _f(rev, tag)}
    if ni is not None:
        d["netIncome"] = _f(ni)
    if oi is not None:
        d["operatingIncome"] = _f(oi)
    return d


def test_measures_same_revenue_line_and_no_revenue_left_out():
    m = so.measures(_co(120, ni=-6, oi=12), _co(100))
    assert m == {"revenue": 120, "netMargin": -0.05, "operatingMargin": 0.1, "profit": False, "revGrowth": 0.19999999999999996}
    assert so.measures(_co(0, ni=-5), _co(10)) is None                         # no revenue: not counted at all
    assert "revGrowth" not in so.measures(_co(120, tag="Revenues"), _co(100, tag="SalesRevenueNet"))  # label changed


def test_shares_and_medians_need_enough_companies():
    assert so.share([True] * 9) == {"n": 9, "tooFew": True}
    s = so.share([True] * 7 + [False] * 3)
    assert s["share"] == 0.7 and s["count"] == 7 and s["n"] == 10
    st = so.summary(list(range(11)))
    assert st["median"] == 5 and st["n"] == 11


def test_aggregate_by_sector_size_and_all_sectors():
    periods = [{"id": "CY2025", "compare": "CY2024", "kind": "year"}]
    cur = {i: _co(2e9 if i < 3 else 5e6, ni=1 if i % 2 else -1) for i in range(12)}
    prev = {i: _co(1e9 if i < 3 else 5e6) for i in range(12)}
    sics = {i: "3674" for i in range(10)} | {10: "2834"}          # 11 has no industry code: left out
    out = so.aggregate({"CY2025": cur, "CY2024": prev}, periods, sics)
    tech = out["all"]["Technology"]["CY2025"]
    assert tech["companies"] == 10 and tech["grew"]["count"] == 3 and tech["profitable"]["count"] == 5
    assert out["all"]["All sectors"]["CY2025"]["companies"] == 11
    assert out["big"]["Technology"]["CY2025"]["companies"] == 3 and out["big"]["Technology"]["CY2025"]["revGrowth"]["tooFew"]
    assert out["all"]["Health care"]["CY2025"]["companies"] == 1


def test_periods_skip_october_december_and_incomplete_years():
    p = so.choose_periods(date(2026, 12, 3))
    assert [x["id"] for x in p] == ["CY2026Q3", "CY2025", "CY2024", "CY2023", "CY2022", "CY2021"]
    assert p[0]["compare"] == "CY2025Q3" and p[0]["label"] == "Jul–Sep 2026"
    assert so.choose_periods(date(2027, 2, 10))[0]["id"] == "CY2026Q3"      # Oct–Dec 2026 is never used
    assert so.choose_periods(date(2027, 3, 1))[1]["id"] == "CY2025"         # 2026 is not complete until April
    assert so.choose_periods(date(2027, 5, 25))[0]["id"] == "CY2027Q1" and so.choose_periods(date(2027, 5, 25))[1]["id"] == "CY2026"


def test_company_list_read_from_inside_the_zip_with_range_requests():
    sub = "adsh\tcik\tname\tsic\tform\tfiled\n1\t5\tA\t3674\t10-Q\t20260801\n2\t5\tA\t7372\t10-K\t20260901\n3\t6\tB\t2834\t8-K\t20260901\n4\t7\tC\t\t10-Q\t20260901\n"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("num.txt", bytes(range(256)) * 1200, compress_type=zipfile.ZIP_STORED)
        z.writestr("sub.txt", sub)
    blob, calls = buf.getvalue(), []

    def fetch(url, rng):
        calls.append(rng)
        return (blob[rng[0]:rng[1] + 1] if rng else b""), len(blob)

    with zipfile.ZipFile(so.RangeFile("u", fetch, block=4096)) as z:
        rows = so.parse_sub(z.read("sub.txt").decode())
    assert rows == {5: ("20260901", "7372")}               # latest report wins; 8-K and missing codes ignored
    assert sum((r[1] - r[0] + 1) for r in calls if r) < len(blob) / 4   # most of the file is never downloaded


def test_quarter_files_and_safety_check():
    page = '<a href="/files/dera/data/financial-statement-data-sets/2019q4.zip"></a><a href="/files/dera/data/financial-statement-data-sets/2020q1.zip">'
    assert so.quarter_files(page, 2020) == ["https://www.sec.gov/files/dera/data/financial-statement-data-sets/2020q1.zip"]
    old = {"data": {"all": {"All sectors": {"CY2025": {"companies": 4000}}}}}
    new = {"periods": [{"id": "CY2025", "kind": "year", "label": "2025"}], "data": {"all": {"All sectors": {"CY2025": {"companies": 3000}}}}}
    assert so.problems(new, old) == ["2025 (all, companies): 4000 → 3000"]
    new["data"]["all"]["All sectors"]["CY2025"]["companies"] = 3900
    assert so.problems(new, old) == [] and so.problems(new, None) == []
    old["data"]["all"]["All sectors"]["CY2025"]["netMargin"] = {"n": 3500}       # a figure disappearing is caught too
    new["data"]["all"]["All sectors"]["CY2025"]["netMargin"] = {"n": 10}
    new["data"]["big"] = {"All sectors": {"CY2025": {"companies": 5}}}
    assert so.problems(new, old) == ["2025 (all, netMargin): 3500 → 10"]


def test_file_changing_during_download_stops_instead_of_hanging():
    import pytest
    sizes = iter([12000])
    def fetch(url, rng):
        return (b"" if not rng else b"x" * 100), (next(sizes) if not rng else 10000)
    f = so.RangeFile("u", fetch, block=4096)
    with pytest.raises(RuntimeError):
        f.read(10)


def test_finder_rows_years_up_and_free_cash_flow():
    periods = so.choose_periods(date(2026, 12, 3))
    ids = {p["id"] for p in periods} | {p["compare"] for p in periods}
    revs = {"CY2020": 50, "CY2021": 60, "CY2022": 55, "CY2023": 70, "CY2024": 80, "CY2025": 100,
            "CY2025Q3": 20, "CY2026Q3": 25}
    figs = {pid: {1: _co(revs[pid], ni=10), 2: _co(revs[pid], ni=-1)} for pid in ids}
    figs["CY2025"][3] = _co(0)                                           # no revenue: not listed
    sics = {1: "7372", 2: "6022", 3: "7372"}
    tickers = {1: ("BBB", "Bee"), 2: ("AAA", "Aye"), 3: ("CCC", "Cee"), 4: ("DDD", "No code")}
    cash = {"ocf": {1: {"v": 30, "accn": "o"}, 2: {"v": 30, "accn": "o"}}, "capex": {1: {"v": 5, "accn": "c"}, 2: {"v": 5, "accn": "c"}}}
    rows = [dict(zip(so.FINDER_COLS, r)) for r in so.finder_rows(figs, periods, sics, tickers, cash)]
    assert [r["ticker"] for r in rows] == ["AAA", "BBB"]                 # A–Z; no revenue / no industry code left out
    b = rows[1]
    assert b["yearsUp"] == 3 and b["yearsUpAtLeast"] is False and b["revGrowth"] == 0.25 and b["qRevGrowth"] == 0.25 and b["fcf"] == 25 and b["profit"] is True
    assert rows[0]["fcf"] is None and rows[0]["profit"] is False         # finance companies: no free cash flow
    assert so.years_up({"A": {}, "B": {}}, [{"id": "A", "compare": "B"}], 1) == (None, False)


def test_proxy_figure_replaced_by_the_report_figure():
    so._concepts.clear()
    frames = {"data": [{"cik": 7, "val": 9, "accn": "proxy-1", "start": "2025-01-01", "end": "2025-12-31"},
                       {"cik": 8, "val": 5, "accn": "rep-2", "start": "2025-01-01", "end": "2025-12-31"},
                       {"cik": 9, "val": 4, "accn": "proxy-3", "start": "2025-01-01", "end": "2025-12-31"}]}
    concept = {"units": {"USD": [{"start": "2025-01-01", "end": "2025-12-31", "val": -9000, "accn": "rep-1", "form": "10-K", "filed": "2026-02-01"},
                                 {"start": "2025-01-01", "end": "2025-12-31", "val": 9, "accn": "proxy-1", "form": "DEF 14A", "filed": "2026-04-01"}]}}
    get = lambda url: frames if "frames" in url else concept if "CIK0000000007" in url else {"units": {}}
    out = so.frame("NetIncomeLoss", "CY2025", {"rep-2"}, get)
    assert out[7]["v"] == -9000 and out[7]["accn"] == "rep-1"      # the 10-K's figure, linked to the 10-K
    assert out[8]["v"] == 5 and 9 not in out                        # no report states it: left out


def test_form_index_and_preferred_tickers(monkeypatch):
    idx = "Form Type   Company Name   CIK   Date Filed  File Name\n" + \
        "10-K             SOME CO                                                       123         2026-02-01  edgar/data/123/0000123-26-000001.txt\n".replace("0000123-26", "0000000123-26") + \
        "DEF 14A          SOME CO                                                       123         2026-04-01  edgar/data/123/0000000123-26-000002.txt\n"
    assert so.parse_form_index(idx) == {"0000000123-26-000001"}
    assert so.parse_form_index("20-F             FOREIGN CO   9   2026-04-01  edgar/data/9/0000000009-26-000003.txt") == {"0000000009-26-000003"}
    monkeypatch.setattr(so, "get_json", lambda url: {"0": {"cik_str": 5, "ticker": "abc-pa", "title": "X"},
                                                     "1": {"cik_str": 5, "ticker": "abc", "title": "X"}})
    assert so.listed_companies() == {5: ("ABC", "X")}


def test_balance_sheet_figure_from_a_proxy_is_replaced_too():
    so._concepts.clear()
    frames = {"data": [{"cik": 7, "val": 9, "accn": "proxy-1", "end": "2025-12-31"}]}
    concept = {"units": {"USD": [{"end": "2025-12-31", "val": 9000, "accn": "rep-1", "form": "10-K", "filed": "2026-02-01"}]}}
    get = lambda url: frames if "frames" in url else concept
    assert so.frame("StockholdersEquity", "CY2025Q4I", set(), get)[7] == {"v": 9000, "accn": "rep-1", "start": None, "end": "2025-12-31"}


def test_annual_figure_links_to_the_annual_report(monkeypatch):
    so._concepts.clear()
    monkeypatch.setattr(so, "QUARTERLY_ACCNS", {"q-3"})
    frames = {"data": [{"cik": 5, "val": 100, "accn": "q-3", "start": "2025-01-01", "end": "2025-12-31"}]}
    concept = {"units": {"USD": [
        {"start": "2025-01-01", "end": "2025-12-31", "val": 100, "accn": "k-1", "form": "10-K", "filed": "2026-02-01"},
        {"start": "2025-01-01", "end": "2025-12-31", "val": 100, "accn": "q-3", "form": "10-Q", "filed": "2026-05-01"}]}}
    get = lambda url: frames if "frames" in url else concept
    assert so.frame("Revenues", "CY2025", {"q-3", "k-1"}, get)[5]["accn"] == "k-1"      # the 10-K, not the later 10-Q
    assert so.parse_form_index("10-Q             X   1   2026-05-01  edgar/data/1/0000000001-26-000009.txt") == {"0000000001-26-000009"}
    assert "0000000001-26-000009" in so.QUARTERLY_ACCNS
    so._concepts.clear()
