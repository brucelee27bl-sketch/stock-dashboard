"""'Newer results are out' note: an earnings 8-K (Item 2.02) or a 10-Q/10-K newer than the figures shown."""
from scripts.story import newer_results


def _8k(filed, code="2.02", accn="e1"):
    return {"form": "8-K", "filed": filed, "reportDate": filed, "accn": accn, "url": "u", "items": [{"code": code}]}


def _rep(filed, period, form="10-Q"):
    return {"form": form, "filed": filed, "reportDate": period, "accn": "r" + filed, "url": "u"}


BASE = [_rep("2026-08-27", "2026-07-31"), _8k("2026-08-26", accn="old")]


def test_release_before_the_10q_is_noted_and_quoted():
    n = newer_results("2026-07-31", BASE + [_8k("2026-12-02")], {"e1": {"items": {"2.02": "It issued a release."}}},
                      {"guidance": {"accn": "e1", "url": "press"}})
    assert n["release"]["filed"] == "2026-12-02" and n["release"]["quote"] == "It issued a release."
    assert n["release"]["pressUrl"] == "press" and "report" not in n


def test_nothing_when_the_figures_are_current_or_the_8k_is_about_something_else():
    assert newer_results("2026-07-31", BASE) is None
    assert newer_results("2026-07-31", BASE + [_8k("2026-12-02", code="5.02")]) is None
    assert newer_results("2026-07-31", BASE + [_8k("2026-09-10")]) is None      # follow-up about the same quarter


def test_late_annual_report_is_not_mistaken_for_newer_results():
    # year-end results announced 84 days after the year end, the 10-K a week later: same period
    assert newer_results("2025-12-31", [_8k("2026-03-25"), _rep("2026-03-31", "2025-12-31", "10-K")]) is None


def test_report_filed_but_figures_not_in_the_data_yet():
    n = newer_results("2026-07-31", BASE + [_rep("2026-12-03", "2026-10-31")])
    assert n["report"]["period"] == "2026-10-31" and "release" not in n


def test_press_release_link_only_for_the_same_filing():
    n = newer_results("2026-07-31", BASE + [_8k("2026-12-02")], None, {"guidance": {"accn": "old", "url": "press"}})
    assert n["release"]["pressUrl"] is None and n["release"]["quote"] is None


def _q(text):
    return {"e1": {"items": {"2.02": text}}}


def test_8k_about_the_old_period_is_skipped():
    late = BASE + [_8k("2026-11-20")]
    assert newer_results("2026-07-31", late, _q("Corrected results for the quarter ended July 31, 2026.")) is None
    n = newer_results("2026-07-31", late, _q("Results for the quarter ended October 31, 2026. A copy is attached."))
    assert n["release"]["quote"] == "Results for the quarter ended October 31, 2026."   # first sentence only


def test_amended_8k_without_a_period_is_skipped():
    assert newer_results("2026-07-31", BASE + [{**_8k("2026-11-20"), "form": "8-K/A"}]) is None


def test_filing_that_names_a_newer_period_is_preferred_over_a_later_one_that_names_none():
    fs = BASE + [_8k("2026-12-02"), _8k("2026-12-10", accn="e2")]
    assert newer_results("2026-07-31", fs, _q("Results for the quarter ended October 31, 2026."))["release"]["filed"] == "2026-12-02"


def test_report_date_a_few_days_off_still_counts_as_the_same_period():
    assert newer_results("2025-12-31", [_8k("2026-03-25"), _rep("2026-03-31", "2025-12-28", "10-K")]) is None


def test_transition_reports_count():
    assert newer_results("2025-12-31", [_rep("2026-05-20", "2026-03-31", "10-KT")])["report"]["form"] == "10-KT"


def test_names_and_lettered_labels():
    from scripts.filing_text import _sentences, split_sentences
    assert len(split_sentences("Commentary by J.P. Morgan is attached. It is furnished.")) == 2
    assert len(split_sentences("Holders approved Plan B. The plan starts now.")) == 2
    assert _sentences("First sentence here. Second sentence here.", 25) == "First sentence here. …"


def test_damaged_or_empty_saved_quotes(monkeypatch):
    import json
    import pathlib
    import tempfile
    from scripts import filing_text as ft
    with tempfile.TemporaryDirectory() as d:
        monkeypatch.setattr(ft, "CACHE", pathlib.Path(d))
        f = {"form": "8-K", "accn": "x1", "url": "u"}
        saved = pathlib.Path(d) / "x1.json"
        saved.write_text("{broken", encoding="utf-8")
        assert ft.quotes_for(f, None) is None                                  # damaged: counts as missing
        saved.write_text(json.dumps({"items": {"2.02": "good"}}), encoding="utf-8")
        assert ft.quotes_for(f, lambda u: "<p>Busy</p>")["items"]["2.02"] == "good"  # empty page: old quote kept


def test_middle_initial_does_not_end_a_sentence():
    from scripts.filing_text import split_sentences
    assert split_sentences("Commentary by Jane M. Doe is attached. It is furnished.") == \
        ["Commentary by Jane M. Doe is attached.", "It is furnished."]


def test_saved_quotes_are_read_again_once_when_the_rules_change(monkeypatch):
    import json
    import pathlib
    import tempfile
    from scripts import filing_text as ft
    tmp = tempfile.TemporaryDirectory()
    tmp_path = pathlib.Path(tmp.name)
    monkeypatch.setattr(ft, "CACHE", tmp_path)
    f = {"form": "8-K", "accn": "x1", "url": "u"}
    (tmp_path / "x1.json").write_text(json.dumps({"items": {"2.02": "old"}}), encoding="utf-8")
    calls = []

    def fetch(url):
        calls.append(url)
        return "<p>Item 2.02 Results of Operations</p><p>The company issued a press release about its results.</p>"

    def broken(url):
        raise OSError("down")
    assert ft.quotes_for(f, broken)["items"]["2.02"] == "old"       # SEC unreachable: the older copy is kept
    assert ft.quotes_for(f, fetch)["rules"] == ft.RULES
    ft.quotes_for(f, fetch)
    assert len(calls) == 1
    tmp.cleanup()


def test_date_styles_and_forecast_dates():
    from scripts.story import _periods_named
    for text in ("quarter ended Sept. 30, 2026", "QUARTER ENDED SEPTEMBER 30, 2026", "quarter ended 30 September 2026"):
        assert _periods_named(text, "2026-11-01") == ["2026-09-30"], text
    assert _periods_named("quarter ended June 30, 2026 and outlook for the quarter ending December 31, 2026",
                          "2026-10-01") == ["2026-06-30"]
    assert _periods_named("the offer ended early 12, 2026", "2026-12-01") == []


def test_sentence_ending_with_a_quotation_mark_or_bracket():
    from scripts.filing_text import split_sentences
    s = split_sentences('The company said it "expects growth." The board approved it. See Exhibit 99.1 (the "Release.") It is attached.')
    assert len(s) == 4 and s[0].endswith('growth."') and s[2].endswith('"Release.")')


def test_empty_reread_is_not_downloaded_again(monkeypatch):
    import json
    import pathlib
    import tempfile
    from scripts import filing_text as ft
    with tempfile.TemporaryDirectory() as d:
        monkeypatch.setattr(ft, "CACHE", pathlib.Path(d))
        f = {"form": "8-K", "url": "u", "accn": "a1"}
        (pathlib.Path(d) / "a1.json").write_text(json.dumps({"items": {"2.02": "Good quote."}, "rules": ft.RULES - 1}), encoding="utf-8")
        calls = []
        empty = lambda url: calls.append(url) or "<html><body></body></html>"
        assert ft.quotes_for(f, empty)["items"] == {"2.02": "Good quote."}       # the good copy is kept
        assert ft.quotes_for(f, empty)["items"] == {"2.02": "Good quote."} and len(calls) == 1   # not fetched again


def test_abbreviation_before_a_closing_quote_or_bracket_is_not_a_sentence_end():
    from scripts.filing_text import split_sentences
    for text in ['Acme Holdings, Inc. (“Acme Inc.”) Under the agreement it pays.', 'Sales in the U.S. (the “U.S.”) Revenue rose.',
                 'Costs (salaries, rent, etc.) The company expects more.', 'Signed by Jane M.) Doe today.']:
        assert len(split_sentences(text)) == 1, text
