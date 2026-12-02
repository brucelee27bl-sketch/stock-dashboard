"""'At a glance' lines: short facts from the same figures as each section, never a verdict."""
from scripts.story import glance_line


def _f(v, p="a1", c=False):
    return {"v": v, "s": [p], "p": p, "c": c}


FIN = {
    "annual": [{"fy": 2025, "values": {"fcf": _f(50.0)}}],
    "quarterly": [
        {"fy": 2024, "q": 3, "label": "Q3 FY2024", "values": {"revenue": _f(100.0), "netIncome": _f(-5.0), "cash": _f(9.0)},
         "ttm": {"fcf": _f(-20.0, c="Calculated")}},
        {"fy": 2025, "q": 3, "label": "Q3 FY2025", "values": {"revenue": _f(150.0), "netIncome": _f(12.0), "cash": _f(10.0)},
         "ttm": {"fcf": _f(30.0, c="Calculated"), "restructuring": _f(4.0, c="Calculated")}},
    ],
    "coverShares": [{"date": "2024-10-30", "v": 1000.0, "p": "c1"}, {"date": "2025-10-30", "v": 950.0, "p": "c2"}],
}
INS = {"totals": {"3": {"buys": {"count": 0, "value": 0}, "sales": {"count": 2, "value": 7.5, "people": 1}}}}


def _text(parts):
    return "".join(p if isinstance(p, str) else p.get("text") or "N" for p in parts)


def test_growth_line_has_direction_and_linked_figure():
    g = glance_line({"id": "growing"}, FIN, None)
    assert _text(g) == "Revenue in Q3 FY2025: N, up 50.0% vs a year earlier"
    assert g[1]["p"] == "a1"


def test_loss_a_year_earlier_and_negative_fcf_have_no_percentage():
    assert _text(glance_line({"id": "profitable"}, FIN, None)) == "Net income in Q3 FY2025: N (a year earlier a loss of N)"
    g = glance_line({"id": "cash"}, FIN, None)
    assert _text(g) == "Free cash flow over the last 12 months: N (a year earlier N)" and g[1]["c"] == "Calculated"


def test_no_debt_line_and_shares_and_insiders():
    assert _text(glance_line({"id": "owes"}, FIN, None)) == "At the end of Q3 FY2025: cash N, no debt shown"
    assert "down 5.0% from about a year earlier" in _text(glance_line({"id": "shares"}, FIN, None))
    assert _text(glance_line({"id": "insiders"}, FIN, INS)) == "Last 3 months: 0 open-market purchases, 2 open-market sales (N)"


def test_people_falls_back_to_restructuring_and_unknown_section_is_none():
    assert _text(glance_line({"id": "people", "sentences": [["Restructuring charges ..."]]}, FIN, None)) == \
        "Restructuring charges over the last 12 months: N"
    assert glance_line({"id": "something-new"}, FIN, None) is None


def test_no_verdict_words():
    banned = ("good", "bad", "strong", "weak", "cheap", "expensive", "buy ", "sell ")
    for sid in ("growing", "profitable", "cash", "owes", "shares", "insiders"):
        t = _text(glance_line({"id": sid}, FIN, INS)).lower()
        assert not any(w in t for w in banned), (sid, t)


def test_sells_people_valuation_lines():
    acc = {"n": 8.0, "k": "money", "p": "q1", "c": False}
    share = {"n": 0.6, "k": "pct", "p": "q1", "c": "Calculated"}
    sec = {"id": "sells", "period": "Q3 FY2025", "chart": {"points": [{"x": "Chips", "y": 8.0}, {"x": "Games", "y": 2.0}]},
           "sentences": [["Chips: ", acc, " (", share, " of the total shown)", "."], ["Games: ", acc, " (", share, ")"]]}
    assert _text(glance_line(sec, FIN, None)) == "Biggest revenue line in Q3 FY2025: Chips, N (N of the total shown)"
    hc = {"n": 31000, "k": "shares", "p": "k1", "c": False}
    people = {"id": "people", "sentences": [["Employees: ", hc, " at the end of its fiscal year (2025-12-27)", ", compared with ",
                                             hc, " a year earlier (", {"dir": "up", "text": "up 10.7%"},
                                             {"n": 0.107, "k": "pct", "p": "k1", "hide": True, "c": "Calculated"}, ")"]]}
    g = glance_line(people, FIN, None)
    assert _text(g) == "Employees: N at the end of its fiscal year (2025-12-27), up 10.7%N vs a year earlier"
    assert g[-2]["hide"] and g[-2]["p"] == "k1"   # the hidden Calculated % keeps the 10-K link
    v = glance_line({"id": "valuation", "floatHistory": [{"date": "2025-06-30", "v": 5.0, "p": "k9"}]}, FIN, None)
    assert v[0] == {"term": "public_float", "text": "Public float"} and v[2]["p"] == "k9"
    assert "needs your own price key" in _text(glance_line({"id": "valuation", "floatHistory": []}, FIN, None))


def test_rounded_share_count_is_marked_approximate():
    fin = {**FIN, "coverShares": [{"date": "2024-08-20", "v": 950_000_000.0, "p": "c1"},
                                  {"date": "2025-08-20", "v": 823_000_000.0, "p": "c2"}]}
    g = glance_line({"id": "shares"}, fin, None)
    assert g[1]["k"] == "sharesM" and "approximate" in _text(g)


def test_vs_unchanged_and_huge_change():
    from scripts.story import _vs
    assert _vs(_f(10.0), _f(10.0)) == [", unchanged vs a year earlier"]
    assert _text(_vs(_f(700.0), _f(10.0))) == " (a year earlier N)"   # above 500%: no percentage


def test_every_glance_number_is_in_its_section():
    """Generated pages: each number in a glance line is the same figure, with the same filing link and Calculated
    label, as a number in that section's own sentences ("a loss of $X" shows the size of a negative figure)."""
    import json
    import pathlib
    data = pathlib.Path(__file__).resolve().parents[1] / "docs" / "data"
    checked = 0
    for f in sorted(data.glob("*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        for sec in ((d.get("story") or {}) if isinstance(d, dict) else {}).get("sections", []):
            nums = [p for s in sec.get("sentences") or [] for p in s if isinstance(p, dict) and "n" in p]
            for p in sec.get("glance") or []:
                if isinstance(p, dict) and "n" in p:
                    assert any(abs(abs(q["n"]) - abs(p["n"])) < 1e-6 * max(1, abs(p["n"])) and q.get("p") == p.get("p")
                               and bool(q.get("c")) == bool(p.get("c")) for q in nums), (f.name, sec["id"], p)
                    checked += 1
    assert checked or not list(data.glob("*.json"))
