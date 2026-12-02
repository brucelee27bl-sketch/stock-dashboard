"""Industry (sector) figures: for each SEC industry code (SIC) used by a company on the site, the median and
middle half (25th–75th percentile) of key ratios across every company in that industry, per calendar year.

Source: SEC "frames" API (one figure per company per calendar year, as aligned by the SEC) and the SEC's
list of companies per SIC code. Weekly job; `--only-missing` exits quickly unless a company on the site has
an industry that is not in docs/data/sectors.json yet (used after adding a company and in the daily run).

Usage: py -m scripts.sectors [--only-missing]
"""
from __future__ import annotations

import gzip
import json
import re
import statistics
import sys
import time
import urllib.request
from datetime import datetime, timezone

from scripts import fetch_raw
from scripts.sec import ROOT, get_json, user_agent

OUT = ROOT / "docs" / "data" / "sectors.json"
REV_TAGS = ["RevenuesNetOfInterestExpense", "Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax",
            "RevenueFromContractWithCustomerIncludingAssessedTax", "SalesRevenueNet"]
OTHER = {"grossProfit": "GrossProfit", "operatingIncome": "OperatingIncomeLoss", "netIncome": "NetIncomeLoss"}
METRICS = ["revGrowth", "grossMargin", "operatingMargin", "netMargin"]
MIN_COMPANIES = 10   # below this an industry median is not shown ("not enough companies")
YEARS = 5            # complete calendar years shown


# ---- inputs -------------------------------------------------------------------------------------
def sic_members(sic: str, max_pages: int = 30) -> set[int]:
    """CIKs of companies the SEC lists under an industry code (companies that have filed a 10-K)."""
    ciks: set[int] = set()
    for page in range(max_pages):
        url = (f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&SIC={sic}&type=10-K&dateb="
               f"&owner=include&count=100&start={page * 100}&output=atom")
        req = urllib.request.Request(url, headers={"User-Agent": user_agent(), "Accept-Encoding": "gzip"})
        time.sleep(0.2)
        with urllib.request.urlopen(req, timeout=60) as resp:
            body = resp.read()
            if resp.headers.get("Content-Encoding") == "gzip":
                body = gzip.decompress(body)
        found = {int(c) for c in re.findall(r"<cik>(\d+)</cik>", body.decode("utf-8", "replace"))}
        if not found - ciks:
            break
        ciks |= found
        if len(found) < 100:
            break
    return ciks


def frame(tag: str, year: int) -> dict[int, dict]:
    """{cik: {"v", "accn", "start", "end"}} for one tag and calendar year (SEC-aligned annual figures)."""
    try:
        data = get_json(f"https://data.sec.gov/api/xbrl/frames/us-gaap/{tag}/USD/CY{year}.json")
    except Exception:
        return {}
    return {int(r["cik"]): {"v": r["val"], "accn": r["accn"], "start": r.get("start"), "end": r.get("end")}
            for r in data.get("data", [])}


def company_figures(years: list[int]) -> dict[int, dict[int, dict]]:
    """{year: {cik: {"revenue": fact, "grossProfit": fact, …}}} — revenue from the first tag (priority order)."""
    out: dict[int, dict[int, dict]] = {}
    for y in years:
        per: dict[int, dict] = {}
        for tag in REV_TAGS:
            for cik, f in frame(tag, y).items():
                per.setdefault(cik, {}).setdefault("revenue", f)
        for key, tag in OTHER.items():
            for cik, f in frame(tag, y).items():
                per.setdefault(cik, {})[key] = f
        out[y] = per
    return out


def sic_titles() -> dict[str, str]:
    """{"3570": "COMPUTER & OFFICE EQUIPMENT", …} from the SEC's official list of industry codes."""
    from scripts.describe import fetch_text
    html = fetch_text("https://www.sec.gov/search-filings/standard-industrial-classification-sic-code-list")
    rows = re.findall(r"<td[^>]*>\s*(\d{3,4})\s*</td>\s*<td[^>]*>[^<]*</td>\s*<td[^>]*>([^<]+)</td>", html)
    return {code.zfill(4): re.sub(r"\s+", " ", title.replace("&amp;", "&")).strip() for code, title in rows}


def groups_for(sic: str, titles: dict[str, str]) -> list[dict]:
    """The exact industry, then its 3-digit and 2-digit groups (broader), with the codes they contain."""
    out = [{"level": "industry", "codes": [sic], "label": titles.get(sic, sic).title(), "range": sic}]
    for n, level in ((3, "group"), (2, "major group")):
        codes = sorted(c for c in titles if c.startswith(sic[:n]))
        if len(codes) > len(out[-1]["codes"]):
            head = titles.get(sic[:n].ljust(4, "0"), titles.get(codes[0], ""))
            out.append({"level": level, "codes": codes, "label": head.title(), "range": f"{codes[0]}–{codes[-1]}"})
    return out


# ---- calculations -------------------------------------------------------------------------------
def ratios(cur: dict, prev: dict | None) -> dict[str, dict]:
    """The four measures for one company-year (only where they are meaningful)."""
    out = {}
    rev = cur.get("revenue")
    if rev and rev["v"] > 0:
        for key, num in (("grossMargin", "grossProfit"), ("operatingMargin", "operatingIncome"), ("netMargin", "netIncome")):
            f = cur.get(num)
            if f and abs(f["v"] / rev["v"]) <= 5:   # beyond ±500% the figures are unlikely to share a definition
                out[key] = {"v": f["v"] / rev["v"], "accn": f["accn"], "start": f["start"], "end": f["end"]}
        pr = (prev or {}).get("revenue")
        if pr and pr["v"] > 0 and abs(rev["v"] / pr["v"] - 1) <= 5:
            out["revGrowth"] = {"v": rev["v"] / pr["v"] - 1, "accn": rev["accn"], "start": rev["start"], "end": rev["end"]}
    return out


def summarise(values: list[float]) -> dict | None:
    """Median and middle half (25th–75th percentile); None when there are too few companies."""
    if len(values) < MIN_COMPANIES:
        return {"n": len(values), "tooFew": True}
    q = statistics.quantiles(sorted(values), n=4, method="inclusive")
    return {"n": len(values), "median": statistics.median(values), "p25": q[0], "p75": q[2]}


def level_metrics(ciks: set[int], figs: dict[int, dict[int, dict]], years: list[int]) -> dict:
    per_metric: dict = {m: {} for m in METRICS}
    for y in years:
        rows = [ratios(figs[y].get(c, {}), figs[y - 1].get(c)) for c in ciks]
        for m in METRICS:
            per_metric[m][str(y)] = summarise([r[m]["v"] for r in rows if m in r])
    return per_metric


def build(tracked: dict[str, dict], levels: dict[str, list[dict]], figs: dict[int, dict[int, dict]]) -> dict:
    """tracked: {ticker: {"cik", "sic", "sicDescription"}}; levels: {sic: [{"label", "range", "level", "ciks"}, …]}
    (exact industry first, then broader groups); figs from company_figures().
    For each measure and year the site shows the most specific level with at least MIN_COMPANIES companies."""
    years = sorted(figs)[1:]  # the first year is only used for growth
    sectors, companies = {}, {}
    for sic, lv in levels.items():
        sectors[sic] = {"name": lv[0]["label"], "levels": [
            {"level": x["level"], "label": x["label"], "range": x["range"], "companiesListed": len(x["ciks"]),
             "metrics": level_metrics(x["ciks"], figs, years)} for x in lv]}
    for t, info in tracked.items():
        vals: dict = {m: {} for m in METRICS}
        for y in years:
            r = ratios(figs[y].get(info["cik"], {}), figs[y - 1].get(info["cik"]))
            for m, f in r.items():
                vals[m][str(y)] = f
        companies[t] = {"sic": info["sic"], "values": vals}
    return {"updated": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "years": [str(y) for y in years],
            "minCompanies": MIN_COMPANIES, "sectors": sectors, "companies": companies}


# ---- entry --------------------------------------------------------------------------------------
def tracked_companies() -> dict[str, dict]:
    out = {}
    for t in fetch_raw.load_tickers():
        p = ROOT / "docs" / "data" / f"{t}.json"
        if p.exists():
            d = json.loads(p.read_text(encoding="utf-8"))
            if d.get("sic"):
                out[t] = {"cik": int(d["cik"]), "sic": str(d["sic"]), "sicDescription": d.get("sicDescription", "")}
    return out


def main(argv: list[str]) -> int:
    tracked = tracked_companies()
    if "--only-missing" in argv and OUT.exists():
        have = json.loads(OUT.read_text(encoding="utf-8"))
        if all(t["sic"] in have.get("sectors", {}) and k in have.get("companies", {}) for k, t in tracked.items()):
            print("Industry data already covers every company on the site.")
            return 0
    sics = sorted({t["sic"] for t in tracked.values()})
    this_year = datetime.now(timezone.utc).year
    years = list(range(this_year - YEARS - 1, this_year))  # one extra earlier year, for growth
    figs = company_figures(years)
    titles = sic_titles()
    cache: dict[str, set[int]] = {}
    levels = {}
    for sic in sics:
        levels[sic] = []
        for g in groups_for(sic, titles):
            ciks: set[int] = set()
            for code in g["codes"]:
                if code not in cache:
                    cache[code] = sic_members(code)
                ciks |= cache[code]
            levels[sic].append({**g, "ciks": ciks})
            last = level_metrics(ciks, figs, years[1:])
            enough = all(not (last[m][str(years[-1])] or {}).get("tooFew") for m in ("revGrowth", "netMargin"))
            print(f"SIC {sic} {g['level']} {g['range']}: {len(ciks)} listed; enough data: {enough}")
            if enough:
                break  # no need for a broader group
    data = build(tracked, levels, figs)
    OUT.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
    print(f"Wrote {OUT.name}: {len(data['sectors'])} industries, years {data['years'][0]}–{data['years'][-1]}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
