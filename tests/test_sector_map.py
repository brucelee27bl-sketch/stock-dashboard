"""Sectors on the home page: every official SEC industry code has a sector, from its description only."""
import json
import pathlib

from scripts import build
from scripts.sector_map import OTHER, RULES, SECTORS, sector_of

TITLES = json.loads((pathlib.Path(__file__).parent / "fixtures" / "sic_titles.json").read_text(encoding="utf-8"))


def test_every_official_code_has_a_sector():
    assert len(TITLES) > 400
    other = {c for c in TITLES if sector_of(c) == OTHER}
    assert other == {"6770", "8880", "8888", "9721", "9995"}   # these do not describe a business
    assert {r[2] for r in RULES} <= set(SECTORS) and {sector_of(c) for c in TITLES} == set(SECTORS)


def test_known_codes():
    for code, name in {"3674": "Technology", "7372": "Technology", "3570": "Technology", "2086": "Consumer products",
                       "5961": "Shops, leisure & consumer services", "6199": "Banks, insurance & finance",
                       "6022": "Banks, insurance & finance", "6324": "Health care", "2834": "Health care",
                       "2821": "Materials", "2911": "Energy", "4911": "Utilities", "6798": "Real estate",
                       "4813": "Communications & media", "4512": "Industry, transport & business services",
                       "7320": "Banks, insurance & finance", "7331": "Communications & media",
                       "3821": "Health care", "5013": "Consumer products", "0100": "Consumer products"}.items():
        assert sector_of(code) == name, code
    assert sector_of(3674) == "Technology"


def test_missing_or_unknown_code_is_other():
    assert [sector_of(x) for x in (None, "", "abc", "0", "9999")] == [OTHER] * 5


def test_company_that_could_not_update_keeps_its_sector(monkeypatch):
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        monkeypatch.setattr(build, "DOCS", pathlib.Path(d))
        (pathlib.Path(d) / "ZZZ.json").write_text('{"sic": "2834"}', encoding="utf-8")
        assert build.stale_entry({"ticker": "ZZZ"}) == {"ticker": "ZZZ", "sector": "Health care", "stale": True}
        assert build.stale_entry({"ticker": "YYY"})["sector"] == OTHER
        assert build.stale_entry({"ticker": "YYY", "sector": "Energy"})["sector"] == "Energy"


def test_removed_company_page_data_is_deleted_but_findings_kept():
    import json
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        root = pathlib.Path(d)
        (root / "insiders").mkdir()
        (root / "findings").mkdir()
        for t in ("AAA", "BBB"):
            (root / f"{t}.json").write_text(json.dumps({"ticker": t, "story": {}, "name": t + " Inc", "cik": 9}), encoding="utf-8")
            (root / "insiders" / f"{t}.json").write_text("{}", encoding="utf-8")
            (root / "findings" / f"{t}.json").write_text("{}", encoding="utf-8")
        for name in ("watchlist", "finder", "sectors"):
            (root / f"{name}.json").write_text("{}", encoding="utf-8")
        (root / "ZZZ.json").write_text(json.dumps({"ticker": "OTHER", "story": {}}), encoding="utf-8")
        assert build.remove_dropped(["AAA"], root) == ["BBB"]
        left = sorted(p.name for p in root.rglob("*.json"))
        assert "BBB.json" in left and (root / "findings" / "BBB.json").exists()      # findings history kept
        assert not (root / "BBB.json").exists() and not (root / "insiders" / "BBB.json").exists()
        assert (root / "AAA.json").exists() and (root / "watchlist.json").exists() and (root / "ZZZ.json").exists()
        hist = json.loads((root / "findings" / "BBB.json").read_text(encoding="utf-8"))
        assert hist["name"] == "BBB Inc" and hist["cik"] == 9 and hist["removedOn"]          # who it was, for the log
        assert [c["ticker"] for c in build.former_companies(["AAA"], root)] == ["BBB"]
        assert build.former_companies(["AAA", "BBB"], root) == []                           # added back: not "former"
