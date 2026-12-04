"""Alert list for the owner's email digest: reports, important 8-K items and new closer-look items, last 30 days."""
import json
import pathlib
import tempfile
from datetime import date

from scripts.alerts import build, plain


def test_alert_items_and_plain_text():
    doc = {"name": "Acme Inc", "filings": [
        {"form": "10-Q", "filed": "2026-12-01", "reportDate": "2026-10-31", "accn": "q1", "url": "u1", "items": []},
        {"form": "8-K", "filed": "2026-11-20", "reportDate": "", "accn": "k1", "url": "u2", "items": [{"code": "2.02"}, {"code": "9.01"}]},
        {"form": "8-K", "filed": "2026-11-21", "accn": "k2", "url": "u3", "items": [{"code": "8.01"}]},      # not important
        {"form": "4", "filed": "2026-12-02", "accn": "f4", "url": "u4", "items": []},                          # insider form
        {"form": "10-K", "filed": "2026-09-01", "accn": "old", "url": "u5", "items": []}],                     # older than 30 days
        "story": {"closer": [{"id": "shares-up", "since": "2026-12-03", "parts": ["Shares were ", {"dir": "up", "text": "up 6.0%"},
                                                                                  {"n": 0.06, "k": "pct", "hide": True}, " vs ", {"n": 2.5e9, "k": "money"}, "."]}]}}
    with tempfile.TemporaryDirectory() as d:
        (pathlib.Path(d) / "ACME.json").write_text(json.dumps(doc), encoding="utf-8")
        out = build(pathlib.Path(d), ["ACME", "GONE"], date(2026, 12, 4))
    ids = [i["id"] for i in out["items"]]
    assert ids == ["closer-ACME-shares-up-2026-12-03", "filing-q1", "filing-k1"]
    assert out["items"][1]["text"] == "Quarterly report (10-Q) for the period ending 2026-10-31"
    assert out["items"][2]["text"] == "8-K report: Item 2.02 (results)"
    assert out["items"][0]["text"] == "Worth a closer look: Shares were ↑ up 6.0% vs $2.50B."
    assert plain([{"n": -1.5e6, "k": "money"}, " and ", {"n": 12.3, "k": "x", "c": "Calculated"}]) == "−$1.5M and 12.30×*"
    assert plain([{"n": 412.1e6, "k": "money"}, " ", {"n": -0.052, "k": "pct"}]) == "$412M −5.2%"
