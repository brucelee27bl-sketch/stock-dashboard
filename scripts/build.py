"""Daily build: fetch SEC data -> extract -> derive -> validate -> write docs/data/.

Usage:
  py -m scripts.build             # fetch fresh data from SEC, then build
  py -m scripts.build --offline   # rebuild from the cached files in data/raw/

Each company is checked on its own. A company whose data fails a check keeps its previously
published data (marked "not updated"); the others still update. Exit code 1 if any company failed.
"""
from __future__ import annotations

import json
import sys
from datetime import date, datetime, timedelta, timezone

from scripts import fetch_raw
from scripts.financials import LABELS, extract
from scripts.findings import generate, merge_history
from scripts.describe import fetch_text, get_description
from scripts.metrics import annual_summary, enrich, summary
from scripts.filing_text import quotes_for
from scripts.story import REPORT_FORMS, build_story, results_candidates
from scripts.why import collect as collect_why
from scripts.insiders import collect as collect_insiders
from scripts.valuation import section as valuation_section
from scripts.summary import summary_cards
from scripts.closer import closer_look, merge_history as merge_closer
from scripts.alerts import build as build_alerts
from scripts.sec import ROOT
from scripts.sector_map import SECTORS, sector_of
from scripts.validate import check_company

DOCS = ROOT / "docs" / "data"
RAW = ROOT / "data" / "raw"

ITEMS_8K = {
    "1.01": "Entry into a material agreement", "1.02": "Termination of a material agreement",
    "1.05": "Cybersecurity incident", "2.01": "Completion of acquisition or sale of assets",
    "2.02": "Results of operations (earnings)", "2.03": "New debt or obligation",
    "2.05": "Exit or restructuring costs", "2.06": "Material impairments",
    "3.01": "Delisting notice", "3.02": "Unregistered sale of shares",
    "4.01": "Change of auditor", "4.02": "Prior financial statements should no longer be relied upon",
    "5.01": "Change in control", "5.02": "Director or officer change / compensation",
    "5.03": "Bylaws or fiscal year change", "5.07": "Shareholder vote results",
    "7.01": "Regulation FD disclosure", "8.01": "Other events", "9.01": "Financial statements and exhibits",
}
FORM_LABELS = {
    "10-K": "Annual report", "10-Q": "Quarterly report", "8-K": "Current report (event)",
    "10-K/A": "Annual report (amended)", "10-Q/A": "Quarterly report (amended)",
    "4": "Insider trade", "144": "Proposed insider sale", "DEF 14A": "Proxy statement",
    "SC 13G": "5%+ holder (passive)", "SC 13G/A": "5%+ holder (passive, amended)",
    "SC 13D": "5%+ holder (active)", "SC 13D/A": "5%+ holder (active, amended)",
    "SCHEDULE 13G": "5%+ holder (passive)", "SCHEDULE 13G/A": "5%+ holder (passive, amended)",
    "SCHEDULE 13D": "5%+ holder (active)", "SCHEDULE 13D/A": "5%+ holder (active, amended)",
    "S-3ASR": "Securities registration", "S-8": "Employee share plan registration",
    "3": "Initial insider ownership", "5": "Annual insider ownership",
}


def filings_list(subs: dict, cik: int, limit: int = 120) -> list[dict]:
    r = subs["filings"]["recent"]
    out = []
    for i in range(min(limit, len(r["form"]))):
        accn = r["accessionNumber"][i]
        items = [x.strip() for x in (r["items"][i] or "").split(",") if x.strip()]
        out.append({
            "form": r["form"][i], "formLabel": FORM_LABELS.get(r["form"][i], ""),
            "filed": r["filingDate"][i], "reportDate": r["reportDate"][i], "accn": accn,
            "url": (f"https://www.sec.gov/Archives/edgar/data/{cik}/{accn.replace('-', '')}/"
                    f"{r['primaryDocument'][i]}") if r["primaryDocument"][i] else None,
            "items": [{"code": c, "label": ITEMS_8K.get(c, "")} for c in items],
            "description": r["primaryDocDescription"][i],
        })
    return out


def company_kind(fin: dict) -> str:
    q = fin["quarterly"]
    return "bank" if q and "deposits" in q[-1]["values"] else "standard"


def strip_internal(obj):
    """Drop helper fields that the site doesn't need (keeps files smaller)."""
    if isinstance(obj, dict):
        return {k: strip_internal(v) for k, v in obj.items() if k != "qmatch" and not k.startswith("_")}
    if isinstance(obj, list):
        return [strip_internal(x) for x in obj]
    return obj


def regression_errors(ticker: str, fin: dict, prev: dict | None) -> list[str]:
    """Guard against a partial or stale SEC response replacing good published data.
    A newly added company (no previous page) has nothing to compare with."""
    if not prev:
        return []
    errors = []
    pq = prev.get("quarterly", [])
    if pq and fin["quarterly"]:
        if len(fin["quarterly"]) < len(pq):
            errors.append(f"{ticker}: fewer quarters than the published data ({len(fin['quarterly'])} vs {len(pq)})")
        if fin["quarterly"][-1]["end"] < pq[-1]["end"]:
            errors.append(f"{ticker}: latest quarter is older than the published one")
    return errors


def build_company(ticker, meta, today, now, offline, new_since):
    """Build one company's files. Returns (files, watch_entry, errors, warnings)."""
    cik = meta[ticker]["cik"]
    facts = json.loads((RAW / f"{ticker}_facts.json").read_text(encoding="utf-8"))
    subs = json.loads((RAW / f"{ticker}_submissions.json").read_text(encoding="utf-8"))
    fin = enrich(extract(facts))
    kind = company_kind(fin)
    errors, warnings = check_company(ticker, fin, kind, today)

    filings = filings_list(subs, cik)
    prev_path = DOCS / f"{ticker}.json"
    prev = json.loads(prev_path.read_text(encoding="utf-8")) if prev_path.exists() else None
    fresh = []
    if prev:  # a company that already has a published page
        known = {f["accn"] for f in prev.get("filings", [])}
        fresh = [{"ticker": ticker, "seen": today.isoformat(), **f} for f in filings if f["accn"] not in known]
    errors += regression_errors(ticker, fin, prev)
    if errors:
        return {}, None, errors, warnings

    as_of = fin["quarterly"][-1]["label"] if fin["quarterly"] else ""
    fpath = DOCS / "findings" / f"{ticker}.json"
    old_find = json.loads(fpath.read_text(encoding="utf-8")) if fpath.exists() else None
    findings = merge_history(old_find, generate(fin, kind), today.isoformat(), as_of)
    findings["ticker"] = ticker

    fetch = None if offline else fetch_text
    about = get_description(ticker, cik, subs, fetch)
    cutoff = (today - timedelta(days=90)).isoformat()
    quotes = {f["accn"]: q for f in filings if f["filed"] >= cutoff and (q := quotes_for(f, fetch))}
    cs = fin.get("coverShares") or []
    why = collect_why(cik, subs, fin, today, fetch, cs[-1]["v"] if cs else None, kind)
    try:
        ins = collect_insiders(ticker, cik, subs, today, fetch, subs.get("name") or meta[ticker]["title"])
    except Exception as e:  # insider data is extra: a problem here must not block the company's page
        print(f"!! {ticker}: insider/holder data skipped ({type(e).__name__}: {e})")
        ins = None
    try:
        val = valuation_section(facts, fin, subs, kind, ins, today)
    except Exception as e:  # extra section: never blocks the company's page
        print(f"!! {ticker}: valuation section skipped ({type(e).__name__}: {e})")
        val = None
    # Results filings from the whole recent list: some companies file so much that 120 entries cover only days.
    results = [f for f in filings_list(subs, cik, len(subs["filings"]["recent"]["form"]))
               if f["form"] in (*REPORT_FORMS, "8-K", "8-K/A")]
    try:
        for f in results_candidates(fin["quarterly"][-1]["end"], results)[:5] if fin["quarterly"] else []:
            if f["accn"] not in quotes and (q := quotes_for(f, fetch)):
                quotes[f["accn"]] = q
    except Exception as e:  # only for the optional "newer filing" note
        print(f"!! {ticker}: quotes for newer results skipped ({type(e).__name__}: {e})")
    story = build_story(fin, kind, filings, today, quotes, why, ins, val, results)
    closer_hist = None
    try:
        g_rows = next((s.get("track") for s in story["sections"] if s["id"] == "guidance"), None)
        story["closer"] = closer_look(fin, kind, ins, val, subs, today, why, g_rows)
        cpath = DOCS / "closer" / f"{ticker}.json"
        old_c = json.loads(cpath.read_text(encoding="utf-8")) if cpath.exists() else None
        risks_read = bool((why or {}).get("risks")) and not why["risks"].get("downloadFailed")  # only a failed download is "not checked"
        unchecked = tuple(p for p, ok in (("insiders", ins is not None), ("ratio-", val is not None), ("risks-", risks_read)) if not ok)
        closer_hist = merge_closer(old_c, story["closer"], today.isoformat(), unchecked)
        closer_hist["ticker"] = ticker
        since = {h["id"]: h["firstSeen"] for h in closer_hist["items"] if h["status"] == "active"}
        for c in story["closer"]:
            c["since"] = since.get(c["id"])
        story["closerEnded"] = sorted((h for h in closer_hist["items"] if h["status"] == "ended"),
                                      key=lambda h: h["endedOn"], reverse=True)[:15]
    except Exception as e:  # an optional list: never blocks the company's page, but is reported in the run's warnings
        print(f"!! {ticker}: 'worth a closer look' skipped ({type(e).__name__}: {e})")
        warnings.append(f"{ticker}: 'worth a closer look' could not be made ({type(e).__name__})")
    try:
        story["summary"] = summary_cards(fin, kind, story, val)
    except Exception as e:  # the summary cards are optional: the sections below still show everything
        print(f"!! {ticker}: summary cards skipped ({type(e).__name__}: {e})")
        warnings.append(f"{ticker}: summary cards could not be made ({type(e).__name__})")

    doc = {
        "ticker": ticker, "name": subs.get("name") or meta[ticker]["title"], "cik": cik,
        "kind": kind, "sic": subs.get("sic"), "sicDescription": subs.get("sicDescription"),
        "sector": sector_of(subs.get("sic")), "fiscalYearEnd": subs.get("fiscalYearEnd"), "weeks5253": fin["weeks5253"], "updated": now,
        "labels": LABELS, "annual": fin["annual"], "quarterly": fin["quarterly"],
        "coverShares": fin["coverShares"], "filings": filings, "about": about, "story": story,
    }
    files = {f"{ticker}.json": strip_internal(doc), f"findings/{ticker}.json": findings}
    if closer_hist:
        files[f"closer/{ticker}.json"] = closer_hist  # kept forever, like the findings history
    if prev:
        new_since.extend(fresh)  # only once the whole page has been built without errors
    entry = {"ticker": ticker, "name": doc["name"], "kind": kind,
             "sicDescription": doc["sicDescription"], "sector": doc["sector"], "fiscalYearEnd": doc["fiscalYearEnd"],
             "weeks5253": fin["weeks5253"], "summary": strip_internal(summary(fin)),
             "annualSummary": strip_internal(annual_summary(fin)), "about": about,
             "activeFindings": sum(1 for f in findings["findings"] if f["status"] == "active"),
             "latest": story.get("latest"), "newer": bool(story.get("newer")), "bigChanges": story.get("bigChanges", []),
             "note": next((s.get("notes") or [None] for s in story["sections"] if s["id"] == "profitable"), [None])[0],
             "recent": [i for s in story["sections"] if s["id"] == "recent" for i in s["items"]
                        if i["date"] >= (today - timedelta(days=30)).isoformat()]}
    return files, entry, [], warnings


def stale_entry(entry: dict) -> dict:
    """A company whose update failed: its previous summary, marked as not updated. Its sector comes from the
    industry code in its previously published page, so it is never left out of its sector on the home page."""
    path = DOCS / f"{entry['ticker']}.json"
    sic = json.loads(path.read_text(encoding="utf-8")).get("sic") if path.exists() else None
    return {**entry, "sector": sector_of(sic) if sic else entry.get("sector") or sector_of(None), "stale": True}


def remove_dropped(tickers: list[str], docs=None) -> list[str]:
    """Delete the page data of companies no longer on the site (removed by the user), so an old page is never shown
    as if it were current. Their findings history (docs/data/findings/) is kept, as findings are never deleted.
    Only files that are a company page for exactly that ticker are touched."""
    docs = docs or DOCS
    keep = {t.upper() for t in tickers}
    gone = []
    for p in sorted(docs.glob("*.json")):
        if p.stem.upper() in keep or p.stem != p.stem.upper():
            continue
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except ValueError:
            continue
        if isinstance(d, dict) and d.get("ticker") == p.stem and "story" in d:
            fp = docs / "findings" / p.name
            if fp.exists():  # keep who it was, so the findings log can still show its history
                try:
                    hist = json.loads(fp.read_text(encoding="utf-8"))
                    hist.update({"name": d.get("name"), "cik": d.get("cik"), "removedOn": date.today().isoformat()})
                    fp.write_text(json.dumps(hist, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
                except ValueError:
                    pass
            cp = docs / "closer" / p.name
            if cp.exists():  # checking stops: its current items end on the removal date (the history itself is kept)
                try:
                    ch = json.loads(cp.read_text(encoding="utf-8"))
                    for it in ch.get("items") or []:
                        if it.get("status") == "active":
                            it.update({"status": "ended", "endedOn": date.today().isoformat(), "note": "company removed from the site"})
                    cp.write_text(json.dumps(ch, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
                except ValueError:
                    pass
            p.unlink()
            (docs / "insiders" / p.name).unlink(missing_ok=True)
            gone.append(p.stem)
    return gone


def former_companies(tickers: list[str], docs=None) -> list[dict]:
    """Companies removed from the site whose findings history is kept (for the findings log)."""
    docs = docs or DOCS
    keep, out = {t.upper() for t in tickers}, []
    for fp in sorted((docs / "findings").glob("*.json")):
        try:
            h = json.loads(fp.read_text(encoding="utf-8"))
        except ValueError:
            continue
        t = h.get("ticker") or fp.stem
        if h.get("removedOn") and t not in keep:
            out.append({"ticker": t, "name": h.get("name"), "cik": h.get("cik"), "removedOn": h["removedOn"]})
    return out


def main(argv: list[str]) -> int:
    offline = "--offline" in argv
    if not offline:
        fetch_raw.main()
    meta = json.loads((RAW / "meta.json").read_text())
    cfg = fetch_raw.load_config()
    today = datetime.now(timezone.utc).date()
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    old_watch_path = DOCS / "watchlist.json"
    old_watch = json.loads(old_watch_path.read_text(encoding="utf-8")) if old_watch_path.exists() else {}
    old_entries = {c["ticker"]: c for c in old_watch.get("companies", [])}

    out_files: dict = {}
    watch, all_errors, all_warnings, new_since = [], [], [], []
    for ticker in fetch_raw.load_tickers():
        if ticker not in meta:
            all_errors.append(f"{ticker}: not found in the SEC company list, or its data could not be downloaded")
            if ticker in old_entries:  # keep showing the previous data, marked as not updated
                watch.append(stale_entry(old_entries[ticker]))
            continue
        try:
            files, entry, errors, warnings = build_company(ticker, meta, today, now, offline, new_since)
        except Exception as e:  # unexpected data shape: keep the previous data for this company
            files, entry, errors, warnings = {}, None, [f"{ticker}: could not be processed ({type(e).__name__}: {e})"], []
        all_errors += errors
        all_warnings += warnings
        if errors:
            if ticker in old_entries:
                watch.append(stale_entry(old_entries[ticker]))
            continue
        out_files.update(files)
        watch.append(entry)

    report = {"updated": now, "errors": all_errors, "warnings": all_warnings}
    print(json.dumps(report, indent=2, ensure_ascii=False))

    # "New since last update" keeps a rolling 30 days, so occasional visitors still see it.
    if old_watch:
        cutoff = (today - timedelta(days=30)).isoformat()
        have = {f["accn"] for f in new_since}
        for f in old_watch.get("newSinceLastUpdate", []):
            if f.get("seen", "") >= cutoff and f["accn"] not in have:
                new_since.append(f)
    new_since.sort(key=lambda f: (f.get("seen", ""), f["filed"]), reverse=True)
    removed = remove_dropped(fetch_raw.load_tickers())
    if removed:
        print("Removed from the site (page data deleted, findings history kept): " + ", ".join(removed))
    favs = [t for t in cfg.get("favourites", []) if any(c["ticker"] == t for c in watch)]
    out_files["watchlist.json"] = {"updated": now, "companies": watch, "favourites": favs, "sectors": SECTORS,
                                   "repo": cfg.get("repo", ""), "newSinceLastUpdate": new_since,
                                   "firstBuild": not old_watch, "warnings": all_warnings,
                                   "notUpdated": all_errors, "former": former_companies(fetch_raw.load_tickers())}
    tickers_file = RAW / "company_tickers.json"
    if tickers_file.exists():  # the search list: every SEC-listed company
        rows = json.loads(tickers_file.read_text(encoding="utf-8")).values()
        out_files["tickers.json"] = [list(x) for x in sorted({(r["ticker"].upper(), r["title"]) for r in rows})]
    written = 0
    for name, data in out_files.items():
        path = DOCS / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            old = json.loads(path.read_text(encoding="utf-8"))
            same = ({**old, "updated": None} == {**data, "updated": None}) if isinstance(old, dict) else old == data
            if same:
                continue  # nothing changed: keep the file (and its date) as is
        path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        written += 1
    print(f"Wrote {written} changed file(s) to docs/data/")
    try:  # the owner's private email digest reads this (after the company files are written, so it also covers
        #   companies that kept their previous data this run)
        al = build_alerts(DOCS, fetch_raw.load_tickers(), today)
        ap = DOCS / "alerts.json"
        if not ap.exists() or json.loads(ap.read_text(encoding="utf-8")) != al:
            ap.write_text(json.dumps(al, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    except Exception as e:
        print(f"!! alert list not updated ({type(e).__name__}: {e})")
    if all_errors:
        print("Some companies failed the checks: they keep their previous data (marked as not updated).")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
