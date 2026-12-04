"""Return on invested capital and stock-based pay (Calculated, with their formulas)."""
from datetime import date

from scripts.closer import closer_look
from scripts.metrics import add_annual_roic, add_derived


def F(v):
    return {"v": v, "s": ["a"], "p": "a", "filed": "2026-01-01"}


def _y(fy, **vals):
    return {"fy": fy, "label": f"FY{fy}", "values": {k: F(v) for k, v in vals.items()}}


def test_roic_uses_own_tax_rate_and_average_invested_capital():
    ys = [_y(2024, equity=800.0, totalDebt=300.0, cash=100.0),
          _y(2025, operatingIncome=200.0, incomeTax=40.0, pretaxIncome=200.0, equity=1000.0, totalDebt=300.0, cash=100.0)]
    add_annual_roic(ys)
    r = ys[1]["values"]["roic"]
    assert abs(r["v"] - 200 * 0.8 / 1100) < 1e-9 and "tax rate 20%" in r["c"] and r["u"] == "ratio"


def test_roic_not_calculated_without_tax_figures_or_with_negative_capital():
    ys = [_y(2024, equity=100.0, totalDebt=0.0, cash=500.0),
          _y(2025, operatingIncome=50.0, incomeTax=10.0, pretaxIncome=50.0, equity=100.0, totalDebt=0.0, cash=500.0)]
    add_annual_roic(ys)
    assert "roic" not in ys[1]["values"]                           # invested capital below zero
    ys = [_y(2024, equity=100.0, cash=10.0), _y(2025, operatingIncome=50.0, equity=100.0, cash=10.0)]
    add_annual_roic(ys)
    assert "roic" not in ys[1]["values"]                           # no tax figures: not reported


def test_loss_year_uses_no_tax_and_no_debt_line_counts_as_none():
    ys = [_y(2024, equity=400.0, cash=100.0),
          _y(2025, operatingIncome=-30.0, incomeTax=5.0, pretaxIncome=-40.0, equity=400.0, cash=100.0)]
    add_annual_roic(ys)
    assert abs(ys[1]["values"]["roic"]["v"] - (-30 / 300)) < 1e-9


def test_sbc_share_and_closer_rule():
    row = {"values": {"revenue": F(1000.0), "sbc": F(120.0)}}
    add_derived(row)
    assert abs(row["values"]["sbcShare"]["v"] - 0.12) < 1e-9
    q = lambda fy, s, r: {"fy": fy, "q": 3, "label": f"Q3 FY{fy}", "values": {}, "growth": {},
                          "ttm": {"sbc": {"v": s, "p": "x"}, "revenue": {"v": r, "p": "x"}}}
    out = closer_look({"quarterly": [q(2025, 20.0, 1000.0), q(2026, 60.0, 1000.0)]}, "standard", None, None, {}, date(2026, 12, 4))
    assert [o["id"] for o in out] == ["sbc-up"]                    # 2% -> 6%: up 4 percentage points
    out = closer_look({"quarterly": [q(2025, 110.0, 1000.0), q(2026, 120.0, 1000.0)]}, "standard", None, None, {}, date(2026, 12, 4))
    assert [o["id"] for o in out] == ["sbc-high"]


def test_negative_capital_at_one_end_is_not_averaged():
    ys = [_y(2024, equity=400.0, totalDebt=0.0, cash=890.0),                       # -490 at the start
          _y(2025, operatingIncome=141.0, incomeTax=19.0, pretaxIncome=140.0, equity=1180.0, totalDebt=677.0, cash=399.0)]
    add_annual_roic(ys)
    assert "roic" not in ys[1]["values"]


def test_tax_benefit_is_named_in_the_label():
    ys = [_y(2024, equity=800.0, totalDebt=100.0, cash=100.0),
          _y(2025, operatingIncome=200.0, incomeTax=-10.0, pretaxIncome=190.0, equity=900.0, totalDebt=100.0, cash=100.0)]
    add_annual_roic(ys)
    assert "tax benefit" in ys[1]["values"]["roic"]["c"]
