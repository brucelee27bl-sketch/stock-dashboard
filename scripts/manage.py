"""Apply a one-line command to config.json: "add NVDA", "remove NVDA", "favourite NVDA", "unfavourite NVDA".

Used by the GitHub workflow that runs when the repo owner submits the site's pre-filled request.
Usage:
  py -m scripts.manage "add NVDA"            apply it (prints a short message; exit code 1 if rejected)
  py -m scripts.manage --status "add NVDA"   after the build: say whether the company's page is ready
"""
from __future__ import annotations

import json
import re
import sys

from scripts import fetch_raw
from scripts.sec import ROOT, cik10, get_json

CMD = re.compile(r"^\s*(add|remove|favourite|unfavourite)\s+([A-Za-z][A-Za-z0-9.\-]{0,9})\s*$", re.I)
REPORT_FORMS = {"10-K", "10-Q", "10-K/A", "10-Q/A"}


def files_financials(cik: int) -> bool:
    """True if the company files financial statements (10-K/10-Q) with revenue or net income in the SEC data.
    Funds, ETFs, warrants and units do not, and would fail the daily checks forever."""
    try:
        facts = get_json(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik10(cik)}.json")
    except Exception:
        return False
    g = facts.get("facts", {}).get("us-gaap", {})
    for tag in ("Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "RevenuesNetOfInterestExpense",
                "SalesRevenueNet", "NetIncomeLoss"):
        for rows in g.get(tag, {}).get("units", {}).values():
            if any(r.get("form") in REPORT_FORMS for r in rows):
                return True
    return False


def apply(command: str, known: dict, check=files_financials) -> tuple[bool, str]:
    """known: {ticker: {"cik_str": …, "title": …}} from the SEC's list of company tickers."""
    m = CMD.match(command or "")
    if not m:
        return False, f'Not understood: "{command}". Use: add / remove / favourite / unfavourite + ticker.'
    action, ticker = m.group(1).lower(), m.group(2).upper()
    path = ROOT / "config.json"
    cfg = json.loads(path.read_text(encoding="utf-8"))
    tickers, favs = cfg.setdefault("tickers", []), cfg.setdefault("favourites", [])
    if action in ("add", "favourite") and ticker not in tickers:
        if ticker not in known:
            return False, f"{ticker} is not in the SEC's list of company tickers."
        if not check(known[ticker]["cik_str"]):
            return False, (f"{ticker} ({known[ticker]['title']}) does not file company financial statements with the "
                           "SEC (for example it is a fund, ETF, warrant or unit), so it cannot be shown on this site.")
    if action == "add":
        if ticker in tickers:
            return True, f"{ticker} is already on the site."
        tickers.append(ticker)
        msg = f"Added {ticker}."
    elif action == "remove":
        if ticker not in tickers:
            return True, f"{ticker} was not on the site."
        tickers.remove(ticker)
        if ticker in favs:
            favs.remove(ticker)
        msg = f"Removed {ticker}."
    elif action == "favourite":
        if ticker not in tickers:
            tickers.append(ticker)
        if ticker not in favs:
            favs.append(ticker)
        msg = f"{ticker} is now a favourite."
    else:
        if ticker in favs:
            favs.remove(ticker)
        msg = f"{ticker} is no longer a favourite."
    path.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
    return True, msg


def status(command: str) -> str:
    """After the build: is the company's page actually there?"""
    m = CMD.match(command or "")
    if not m or m.group(1).lower() in ("remove", "unfavourite"):
        return "The site updates a minute or two after this."
    ticker = m.group(2).upper()
    watch = json.loads((ROOT / "docs" / "data" / "watchlist.json").read_text(encoding="utf-8"))
    entry = next((c for c in watch.get("companies", []) if c["ticker"] == ticker), None)
    if entry and not entry.get("stale"):
        return f"Its page is ready (it appears on the site a minute or two after this)."
    return (f"However, {ticker}'s data did not pass the site's safety checks, so its page is not shown yet. "
            "It will be tried again in the daily update.")


def main() -> int:
    args = sys.argv[1:]
    if args and args[0] == "--status":
        print(status(" ".join(args[1:])))
        return 0
    ok, msg = apply(" ".join(args), fetch_raw.ticker_map())
    print(msg)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
