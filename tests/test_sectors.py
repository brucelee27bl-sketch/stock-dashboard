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
