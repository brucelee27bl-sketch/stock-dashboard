"""Summary cards at the top of a company page: facts only, the right figures, flags on the right card."""
from scripts.summary import summary_cards


def _q(fy, q, rev, ni, cash=100.0, debt=50.0, fcf=10.0, calc=False):
    f = lambda v: {"v": v, "p": f"a{fy}{q}", "s": [f"a{fy}{q}"], **({"c": "Calculated"} if calc else {})}
    return {"fy": fy, "q": q, "label": f"Q{q} FY{fy}", "start": f"{fy}-01-01", "end": f"{fy}-0{q*3}-28",
            "values": {"revenue": f(rev), "netIncome": f(ni), "cash": f(cash), "totalDebt": f(debt),
                       "netMargin": {"v": ni / rev, "p": "m"}},
            "ttm": {"fcf": f(fcf * 4), "netIncome": f(ni * 4)}, "growth": {}}


def _fin(rows):
    return {"quarterly": rows, "annual": []}


def test_cards_figures_pattern_and_flags():
    rows = [_q(2023, 4, 90, 10)] + [_q(2024, q, 100 + q, 10) for q in (1, 2, 3, 4)] + [_q(2025, q, 130 + q, 12 if q != 2 else -5, debt=50 + 60 * (q == 3)) for q in (1, 2, 3)]
    story = {"sections": [{"id": "growing"}, {"id": "owes"}],
             "closer": [{"id": "total-debt-up", "section": "owes", "parts": ["Total debt rose."]},
                        {"id": "insiders", "section": "insiders", "parts": ["Insiders sold."]}]}
    sm = summary_cards(_fin(rows), "standard", story, None)
    cards = {c["id"]: c for c in sm["cards"]}
    assert cards["growing"]["fig"]["n"] == 133 and cards["growing"]["chg"]["dir"] == "up"
    assert cards["growing"]["pattern"] == ["Revenue was higher than a year earlier in each of the last 4 quarters."]
    assert "A profit in 7 of the last 8 quarters" in cards["profitable"]["pattern"][0]
    assert [f["id"] for f in cards["owes"]["flags"]] == ["total-debt-up"]
    assert [f["id"] for f in sm["otherFlags"]] == ["insiders"] and sm["flagCount"] == 2
    assert cards["owes"]["pattern"][0] == "Total debt (" and cards["owes"]["fig2"][0] == "Total debt "
    for c in sm["cards"]:  # every card has a general explanation with a source key, and no verdict words
        assert c["why"]["src"] in ("fin", "own")
        words = " ".join(p for p in (c.get("pattern") or []) if isinstance(p, str)).lower()
        assert not any(w in words for w in ("good", "bad", "buy", "sell", "cheap", "expensive", "strong", "weak"))


def test_loss_a_year_earlier_shows_the_earlier_figure_not_a_percent():
    rows = [_q(2024, 3, 100, -20), _q(2025, 1, 110, 5), _q(2025, 2, 115, 6), _q(2025, 3, 120, 8)]
    c = {c["id"]: c for c in summary_cards(_fin(rows), "standard", {"sections": []}, None)["cards"]}["profitable"]
    assert c["chg"] is None and c["prev"]["n"] == 20 and c["prevWord"] == "a loss of "


def test_bank_has_no_owes_card_and_a_lending_card():
    rows = [_q(2025, q, 100, 10) for q in (1, 2, 3)]
    for r in rows:
        r["values"]["deposits"] = {"v": 1000, "p": "d"}
    ids = [c["id"] for c in summary_cards(_fin(rows), "bank", {"sections": []}, None)["cards"]]
    assert "owes" not in ids and "cash" in ids


def test_valuation_words_including_in_line_with_and_outside_the_range():
    from scripts.summary import valuation
    def val(v, label):
        return {"ratioDefs": [["pe", "P/E", "x", ""]], "ratios": {"pe": {"latest": {"v": v, "date": "2025-06-27", "p": "a"},
                "own5": {"n": 5, "avg": 20.0, "min": 10.0, "max": 30.0, "from": "2020", "to": "2024", "label": label}}}}
    c = valuation(val(21.0, "in line with"), "standard")
    assert " — close to its average of " in c["pattern"] and c["label"].startswith("P/E as of 2025-06-27")
    c = valuation(val(35.0, "above"), "standard")
    assert c["pattern"][-1].endswith("That is higher than in any of those years.")


def test_outlook_card_counts_and_negative_fcf():
    from scripts.summary import outlook, cash
    story = {"sections": [{"id": "guidance", "track": [{"period": "Q3 FY2026", "result": "above"}, {"period": "Q2 FY2026", "result": "within"},
                                                       {"period": "Q4 FY2026", "result": None}]}]}
    c = outlook(story)
    assert c["counts"] == {"above": 1, "within": 1, "below": 0, "n": 2} and c["word"] == "Above its range"
    rows = [_q(2024, 3, 100, 10, fcf=5), _q(2025, 1, 100, 10), _q(2025, 2, 100, 10), _q(2025, 3, 100, 10, fcf=-3)]
    c = cash(_fin(rows), "standard")
    assert c["fig"]["n"] == -12 and c["label"] == "Free cash flow, last 12 months"
