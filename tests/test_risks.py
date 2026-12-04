"""Risk factors: 10-K Item 1A headings, this year vs the year before (quoted, matched by words)."""
from datetime import date

from scripts.closer import closer_look
from scripts.story import risks
from scripts.why import risk_changes, risk_section, same_risk

LONG = "This is the longer explanation of the risk, which goes on for a good while and gives details. " * 3


def test_headings_read_from_bold_or_italic_text():
    long = "<p>" + LONG + "</p>"
    html = ("<p>Item 1A. Risk Factors</p>"                      # contents page entry
            "<p>Item 1A. Risk Factors</p>"
            "<p><i>The risks and uncertainties described below are not the only ones we face.</i></p>"
            "<p><b>Risks Related to Our Business</b></p>"          # group title: no sentence
            "<p><b>Our business depends on a small number of customers.</b></p>" + long +
            "<p>22</p><p>Table of Contents</p>"                    # page break
            "<p>• <b>A bullet in a summary list is not a heading.</b></p>" + long +
            "<p><span style='font-weight:700'>Cyber Attacks Could Disrupt the Company’s Business</span>: " + LONG + "</p>"
            "<p>In addition, this plain sentence continues the explanation and is not bold.</p>" + long +
            "<p><b>In March 2025, a dated sentence in bold is not a heading.</b></p>" + long +
            "<p>Item 1B. Unresolved Staff Comments</p><p><b>We have no unresolved comments at all today.</b></p>")
    heads, text = risk_section(html)
    assert heads == ["Our business depends on a small number of customers.", "Cyber Attacks Could Disrupt the Company’s Business"]
    assert "continues the explanation" in text and "Unresolved" not in text


def test_small_rewording_is_the_same_risk():
    assert same_risk("We depend on a small number of customers for most of our revenue.",
                     "We depend on a small number of customers for a large part of our revenue.")
    assert not same_risk("We depend on a few customers.", "Cyber attacks could disrupt our systems.")
    ch = risk_changes(["A cyber attack could disrupt our systems and harm us.", "We depend on a few large customers."],
                      ["We depend on a few large customers.", "Our debt covenants could limit our flexibility."])
    assert ch == {"added": ["A cyber attack could disrupt our systems and harm us."],
                  "removed": ["Our debt covenants could limit our flexibility."]}
    assert same_risk("Alani Nu may have liabilities that are not known to us.",
                     "Alani Nu, Rockstar or other acquired businesses may have liabilities that are not known to us.")
    # a heading still found in the other year's text (not printed as a heading there) is not a change
    assert risk_changes(["Our debt covenants could limit our flexibility."], [], "", "Text: our debt covenants could limit our flexibility. More.")["added"] == []


def test_section_and_closer_rule():
    src = {"form": "10-K", "filed": "2026-02-01", "url": "u", "accn": "k1"}
    why = {"risks": {"source": src, "period": "2025-12-31", "count": 40, "addedCount": 4, "removedCount": 1,
                     "added": ["A.", "B.", "C.", "D."], "removed": ["E."],
                     "previous": {"source": {**src, "accn": "k0"}, "period": "2024-12-31", "count": 37}}}
    sec = risks(why)
    assert sec["id"] == "risks" and sec["riskChanges"]["addedCount"] == 4
    out = closer_look({"quarterly": []}, "standard", None, None, {}, date(2026, 12, 4), why)
    assert [o["id"] for o in out] == ["risks-k1"]
    assert risks({"risks": {"source": src, "period": "2025-12-31", "unavailable": True, "reason": "only one annual report (10-K) is available so far"}})["sentences"][0][0].endswith("so far.")
    assert risks({}) is None


def test_long_headings_br_and_normal_weight_inside_bold():
    long = "<p>" + LONG + LONG + LONG + LONG + "</p>"
    big = "We rely on suppliers " + "and other vendors " * 25 + "which could disrupt deliveries."
    html = ("<p>Item 1A. Risk Factors</p><p><b>" + big + "</b></p>" + long +
            "<p><b>Our debt could limit<br>our flexibility in the future.</b></p>" + long +
            "<p><b><span style='font-weight:normal'>This explicitly normal sentence sits inside a bold tag.</span></b></p>" + long +
            "<p>Item 2. Properties</p>")
    heads, _ = risk_section(html)
    assert heads == [big, "Our debt could limit our flexibility in the future."]


def test_generic_words_do_not_make_different_risks_the_same():
    assert not same_risk("A disruption in our operations could have an adverse effect on our business.",
                         "Our new joint venture in India may not succeed, which could have an adverse effect on our business, "
                         "financial condition and results of operations.")
    assert not same_risk("Tariffs could have an adverse effect on our business.",
                         "Damage to our brand could have an adverse effect on our business and results of operations.")


def test_short_and_long_rewordings_match():
    assert same_risk("Climate change may have an impact on our business.", "Climate change may have a long-term impact on our business.")
    assert same_risk("Our inability to continue to attract and retain key employees may hinder our business.",
                     "Our inability to continue to attract and retain qualified personnel may hinder our business.")
