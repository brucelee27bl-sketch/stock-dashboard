"""Industry (sector) figures: ratio rules, median / middle half, broader-group fallback."""
import pytest

from scripts import sectors


def f(v):
    return {"v": v, "accn": "a", "start": "2025-01-01", "end": "2025-12-31"}


def test_ratios_rules():
    r = sectors.ratios({"revenue": f(100), "grossProfit": f(40), "operatingIncome": f(-10), "netIncome": f(700)},
                       {"revenue": f(80)})
    assert r["grossMargin"]["v"] == pytest.approx(0.4)
    assert r["operatingMargin"]["v"] == pytest.approx(-0.1)
    assert "netMargin" not in r                     # 700% of revenue: definitions don't match, left out
    assert r["revGrowth"]["v"] == pytest.approx(0.25)
    assert sectors.ratios({"revenue": f(0), "netIncome": f(5)}, None) == {}   # no revenue -> no ratios
    assert "revGrowth" not in sectors.ratios({"revenue": f(100)}, {"revenue": f(-5)})  # growth from a negative base


def test_summarise_median_and_middle_half():
    s = sectors.summarise([float(x) for x in range(1, 12)])      # 1..11
    assert s["n"] == 11 and s["median"] == 6 and s["p25"] == 3.5 and s["p75"] == 8.5
    assert sectors.summarise([1.0, 2.0, 3.0]) == {"n": 3, "tooFew": True}


def test_groups_for_broadens():
    titles = {"2080": "BEVERAGES", "2082": "MALT BEVERAGES", "2086": "BOTTLED & CANNED SOFT DRINKS",
              "2000": "FOOD AND KINDRED PRODUCTS", "2011": "MEAT PACKING PLANTS"}
    g = sectors.groups_for("2086", titles)
    assert [x["level"] for x in g] == ["industry", "group", "major group"]
    assert g[1]["codes"] == ["2080", "2082", "2086"] and g[1]["label"] == "Beverages"
    assert g[2]["range"] == "2000–2086"


def test_build_uses_most_specific_level_with_enough_companies():
    figs = {2024: {}, 2025: {}}
    for cik in range(1, 31):
        figs[2024][cik] = {"revenue": f(100)}
        figs[2025][cik] = {"revenue": f(100 + cik), "netIncome": f(cik)}
    tracked = {"AAA": {"cik": 1, "sic": "1111", "sicDescription": "Test"}}
    levels = {"1111": [{"level": "industry", "label": "Test", "range": "1111", "codes": ["1111"], "ciks": {1, 2, 3}},
                       {"level": "group", "label": "Test group", "range": "1110–1119", "codes": [], "ciks": set(range(1, 31))}]}
    out = sectors.build(tracked, levels, figs)
    lv = out["sectors"]["1111"]["levels"]
    assert lv[0]["metrics"]["netMargin"]["2025"]["tooFew"] is True
    assert lv[1]["metrics"]["netMargin"]["2025"]["n"] == 30
    assert out["companies"]["AAA"]["values"]["revGrowth"]["2025"]["v"] == pytest.approx(0.01)


# ---- Real saved SEC data (tests/fixtures/sector_3674.json, made by tests/make_sector_fixture.py) ----------
import json
from pathlib import Path

FIX = Path(__file__).resolve().parent / "fixtures" / "sector_3674.json"


@pytest.fixture(scope="module")
def semis():
    raw = json.loads(FIX.read_text(encoding="utf-8"))
    figs = {int(y): {int(c): d for c, d in per.items()} for y, per in raw["figs"].items()}
    tracked = {"NVDA": {"cik": 1045810, "sic": "3674", "sicDescription": "Semiconductors"}}
    levels = {"3674": [{"level": "industry", "label": "Semiconductors", "range": "3674", "codes": ["3674"],
                        "ciks": set(raw["members"])}]}
    return sectors.build(tracked, levels, figs)


def test_semiconductor_median_matches_independent_check(semis):
    st = semis["sectors"]["3674"]["levels"][0]["metrics"]["netMargin"]["2025"]
    assert st["n"] == 86                                  # recomputed independently by the reviewer from SEC data
    assert abs(st["median"]) < 0.01                       # about 0.0%
    assert st["p25"] < st["median"] < st["p75"]


def test_nvda_net_margin_matches_10k(semis):
    # NVDA fiscal year to 2026-01-25: net income $120.067B / revenue $215.938B (10-K) = 55.6%
    assert semis["companies"]["NVDA"]["values"]["netMargin"]["2025"]["v"] == pytest.approx(0.5560, abs=0.0005)


def test_largest_revenue_tag_and_same_tag_growth():
    cur = {"revenueTags": {"Revenues": f(2), "RevenueFromContractWithCustomerExcludingAssessedTax": f(40)}}
    tag, best = max(cur["revenueTags"].items(), key=lambda kv: kv[1]["v"])
    cur["revenue"] = {**best, "tag": tag}
    prev = {"revenueTags": {"Revenues": f(30), "RevenueFromContractWithCustomerExcludingAssessedTax": f(32)}}
    r = sectors.ratios(cur, prev)
    assert r["revGrowth"]["v"] == pytest.approx(40 / 32 - 1)   # same tag in both years, not 40/30


def test_safety_check_blocks_a_sudden_drop():
    def data(n):
        return {"incompleteYears": [], "sectors": {"1": {"levels": [{"range": "1", "metrics": {"revGrowth": {"2024": {"n": n}}}}]}}}
    assert sectors.safe_to_publish(data(100), data(100)) == []
    assert sectors.safe_to_publish(data(60), data(100))           # 40% fewer companies: not published
    assert sectors.safe_to_publish(data(60), None) == []          # first run: nothing to compare with


def test_blocked_industry_kept_but_new_ones_added():
    old = {"sectors": {"1": {"name": "old"}}, "companies": {"A": {"sic": "1", "v": "old"}}}
    new = {"sectors": {"1": {"name": "new"}, "2": {"name": "brand new"}},
           "companies": {"A": {"sic": "1", "v": "new"}, "B": {"sic": "2", "v": "new"}}}
    out = sectors.merge_blocked(new, old, {"1"}, "2026-12-06")
    assert out["sectors"]["1"]["name"] == "old" and out["sectors"]["2"]["name"] == "brand new"
    assert out["companies"]["A"]["v"] == "old" and out["companies"]["B"]["v"] == "new"
    assert out["blockedSince"] == "2026-12-06"


def test_bank_net_revenue_and_common_tag_growth():
    cur = {"revenueTags": {"Revenues": f(50), "RevenueFromContractWithCustomerExcludingAssessedTax": f(45)},
           "revenue": {**f(50), "tag": "Revenues"}}
    prev = {"revenueTags": {"RevenueFromContractWithCustomerExcludingAssessedTax": f(40)}}
    assert sectors.ratios(cur, prev)["revGrowth"]["v"] == pytest.approx(45 / 40 - 1)  # tag present in both years
