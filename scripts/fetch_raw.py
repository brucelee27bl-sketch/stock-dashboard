"""Download raw SEC data for every ticker in config.json into data/raw/.

Usage:  py -m scripts.fetch_raw
"""
from __future__ import annotations

import json
from pathlib import Path

from scripts.sec import ROOT, cik10, get_json

RAW = ROOT / "data" / "raw"


def load_config() -> dict:
    return json.loads((ROOT / "config.json").read_text(encoding="utf-8"))


def load_tickers() -> list[str]:
    return [t.upper() for t in load_config()["tickers"]]


def ticker_map() -> dict[str, dict]:
    data = get_json("https://www.sec.gov/files/company_tickers.json")
    RAW.mkdir(parents=True, exist_ok=True)
    (RAW / "company_tickers.json").write_text(json.dumps(data), encoding="utf-8")  # also used for the search box
    return {row["ticker"].upper(): row for row in data.values()}


def main() -> None:
    RAW.mkdir(parents=True, exist_ok=True)
    tmap = ticker_map()
    meta = {}
    for ticker in load_tickers():
        row = tmap.get(ticker)
        if not row:
            print(f"!! {ticker}: not found in SEC ticker list, skipped")
            continue
        cik = cik10(row["cik_str"])
        print(f"-> {ticker} (CIK {cik})")
        try:  # one company failing (e.g. no XBRL data yet) must not stop the others
            facts = get_json(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json")
            subs = get_json(f"https://data.sec.gov/submissions/CIK{cik}.json")
        except Exception as e:
            print(f"!! {ticker}: download failed ({e}); it keeps its previous data")
            continue
        (RAW / f"{ticker}_facts.json").write_text(json.dumps(facts), encoding="utf-8")
        (RAW / f"{ticker}_submissions.json").write_text(json.dumps(subs), encoding="utf-8")
        meta[ticker] = {"cik": int(row["cik_str"]), "title": row["title"]}
    (RAW / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print("done")


if __name__ == "__main__":
    main()
