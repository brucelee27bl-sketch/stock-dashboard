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
