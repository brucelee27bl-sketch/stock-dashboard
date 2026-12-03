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
def fetch_page(url: str, retries: int = 4) -> str:
    """GET an SEC web page politely, retrying on rate limits / server errors (other errors stop the run)."""
    import urllib.error
    for attempt in range(retries + 1):
        time.sleep(0.25)
        try:
            req = urllib.request.Request(url, headers={"User-Agent": user_agent(), "Accept-Encoding": "gzip"})
            with urllib.request.urlopen(req, timeout=60) as resp:
                body = resp.read()
                if resp.headers.get("Content-Encoding") == "gzip":
                    body = gzip.decompress(body)
                return body.decode("utf-8", "replace")
        except OSError as e:  # HTTPError, URLError, timeouts and dropped connections are all OSErrors
            code = getattr(e, "code", None)
            if attempt < retries and (code is None or code in (429, 500, 502, 503, 504)):
                time.sleep(2 ** attempt)
                continue
            raise
    raise RuntimeError("unreachable")


def sic_members(sic: str, max_pages: int = 30) -> set[int]:
    """CIKs of companies the SEC lists under an industry code (companies that have filed a 10-K)."""
    ciks: set[int] = set()
    for page in range(max_pages):
        body = fetch_page(f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&SIC={sic}&type=10-K&dateb="
                          f"&owner=include&count=100&start={page * 100}&output=atom")
        found = {int(c) for c in re.findall(r"<cik>(\d+)</cik>", body)}
        if not found - ciks:
            break
        ciks |= found
        if len(found) < 100:
            break
    return ciks


def frame(tag: str, year: int, reports: set | None = None, only: set | None = None) -> dict[int, dict]:
    """{cik: {"v", "accn", "start", "end"}} for one tag and calendar year (SEC-aligned annual figures).
    Only "not found" (no company used the tag that year) is treated as empty; any other error stops the run,
    so a temporary SEC problem can never quietly remove data and change the medians.
    With `reports`, figures the SEC copied from another document (e.g. a proxy statement) are replaced by the
    company's own 10-K/10-Q figure, as on the Sectors page (scripts/sector_overview.frame)."""
    import urllib.error
    if reports is not None:
        from scripts import sector_overview
        return sector_overview.frame(tag, f"CY{year}", reports, only=only)
    try:
        data = get_json(f"https://data.sec.gov/api/xbrl/frames/us-gaap/{tag}/USD/CY{year}.json")
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return {}
        raise
    return {int(r["cik"]): {"v": r["val"], "accn": r["accn"], "start": r.get("start"), "end": r.get("end")}
            for r in data.get("data", [])}


def company_figures(years: list[int], reports: set | None = None, only: set | None = None) -> dict[int, dict[int, dict]]:
    """{year: {cik: {"revenueTags": {tag: fact}, "revenue": fact, "grossProfit": fact, …}}}.
    A company's revenue is its LARGEST figure among the revenue tags (some companies use one tag for only
    part of their revenue)."""
    out: dict[int, dict[int, dict]] = {}
    for y in years:
        per: dict[int, dict] = {}
        for tag in REV_TAGS:
            for cik, f in frame(tag, y, reports, only).items():
                per.setdefault(cik, {}).setdefault("revenueTags", {})[tag] = f
        for d in per.values():
            if "RevenuesNetOfInterestExpense" in d["revenueTags"]:  # lenders: net revenue, as on the company pages
                tag = "RevenuesNetOfInterestExpense"
                f = d["revenueTags"][tag]
            else:
                tag, f = max(d["revenueTags"].items(), key=lambda kv: kv[1]["v"])
            d["revenue"] = {**f, "tag": tag}
        for key, tag in OTHER.items():
            for cik, f in frame(tag, y, reports, only).items():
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
        # growth: the same revenue tag in both years (a change of tag would not be a real change)
        tags = (prev or {}).get("revenueTags", {})
        cur_tags = cur.get("revenueTags", {})
        if rev.get("tag") and rev["tag"] in tags:
            pr = tags[rev["tag"]]
        elif rev.get("tag"):
            common = [t for t in cur_tags if t in tags]
            if common:
                t = max(common, key=lambda t: cur_tags[t]["v"])
                rev = {**cur_tags[t], "tag": t}
                pr = tags[t]
            else:
                pr = None
        else:
            pr = (prev or {}).get("revenue")
        if pr and pr["v"] > 0 and abs(rev["v"] / pr["v"] - 1) <= 5:
            out["revGrowth"] = {"v": rev["v"] / pr["v"] - 1, "accn": rev["accn"], "start": rev["start"], "end": rev["end"]}
    return out


def summarise(values: list[float]) -> dict | None:
    """Median and middle half (25th–75th percentile), or {"n", "tooFew": True} when there are too few companies."""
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


def build(tracked: dict[str, dict], levels: dict[str, list[dict]], figs: dict[int, dict[int, dict]],
          val: dict[int, dict] | None = None, val_year: int | None = None) -> dict:
    """tracked: {ticker: {"cik", "sic", "sicDescription"}}; levels: {sic: [{"label", "range", "level", "ciks"}, …]}
    (exact industry first, then broader groups); figs from company_figures().
    For each measure and year the site shows the most specific level with at least MIN_COMPANIES companies."""
    years = sorted(figs)[1:]  # the first year is only used for growth
    sectors, companies = {}, {}
    for sic, lv in levels.items():
        sectors[sic] = {"name": lv[0]["label"], "levels": [
            {"level": x["level"], "label": x["label"], "range": x["range"], "companiesListed": len(x["ciks"]),
             "metrics": level_metrics(x["ciks"], figs, years),
             "valuation": {k: summarise([val[c][k] for c in x["ciks"] if c in val and val[c].get(k) is not None])
                           for k in VAL_KEYS} if val else None} for x in lv]}
    for t, info in tracked.items():
        vals: dict = {m: {} for m in METRICS}
        for y in years:
            r = ratios(figs[y].get(info["cik"], {}), figs[y - 1].get(info["cik"]))
            for m, f in r.items():
                vals[m][str(y)] = f
        companies[t] = {"sic": info["sic"], "values": vals, "valuation": (val or {}).get(info["cik"])}
    now = datetime.now(timezone.utc)
    incomplete = [str(y) for y in years if (now.year, now.month) < (y + 1, 4)]  # most companies file by the end of March
    return {"updated": now.strftime("%Y-%m-%d %H:%M UTC"), "years": [str(y) for y in years], "incompleteYears": incomplete,
            "minCompanies": MIN_COMPANIES, "sectors": sectors, "companies": companies, "valuationYear": val_year}


# ---- valuation ratios of the companies in an industry (peers), from the public float ------------------------------
VAL_KEYS = ["pe", "pfcf", "fcfYield", "evEbitda", "pb"]


def _first(frames: list[dict]) -> dict:
    """{cik: fact} taking, per company, the first tag (in priority order) that has a figure."""
    out: dict = {}
    for fr in reversed(frames):
        out.update(fr)
    return out


def valuation_values(year: int, reports: set | None, only: set | None, fr=None, floats: dict | None = None) -> dict[int, dict]:
    """{cik: {"pe", "pfcf", "fcfYield", "evEbitda", "pb", "float", "floatDate"}} for calendar year `year`: the public
    float stated on the company's 10-K cover during that year ÷ its figures for that calendar year (balance sheet at
    the year end). The same basis for every company, so the company and its peers are compared like with like.
    `floats`: {cik: {"v", "end"}} corrected cover figures for the site's own companies (the company page fixes a
    cover date the filing data got wrong), used instead of the SEC's frame for those companies."""
    if fr is None:
        from scripts import sector_overview as so
        fr = lambda tag, period: so.frame(tag, period, reports, only=only)
    flt: dict = {}
    for q in range(1, 5):  # the cover date is the end of the company's second fiscal quarter, any month
        for cik, f in fr("EntityPublicFloat", f"CY{year}Q{q}I").items():
            if cik not in flt or f["end"] > flt[cik]["end"]:
                flt[cik] = f
    for cik, f in (floats or {}).items():
        flt[cik] = f
    y, i = f"CY{year}", f"CY{year}Q4I"
    ni = _first([fr(t, y) for t in ("NetIncomeLoss", "NetIncomeLossAvailableToCommonStockholdersBasic", "ProfitLoss")])
    ocf = fr("NetCashProvidedByUsedInOperatingActivities", y)
    capex = _first([fr(t, y) for t in ("PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets")])
    oi = fr("OperatingIncomeLoss", y)
    da: dict = {}
    for t in ("DepreciationDepletionAndAmortization", "DepreciationAndAmortization", "DepreciationAmortizationAndAccretionNet"):
        for cik, f in fr(t, y).items():  # the largest figure that includes amortization (as on the company pages)
            if cik not in da or f["v"] > da[cik]["v"]:
                da[cik] = f
    eq = _first([fr(t, i) for t in ("StockholdersEquity", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest")])
    cash = _first([fr(t, i) for t in ("CashAndCashEquivalentsAtCarryingValue", "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents")])
    debt_tags = {t: fr(t, i) for t in ("DebtLongtermAndShorttermCombinedAmount", "LongTermDebt", "LongTermDebtNoncurrent",
                                       "LongTermDebtCurrent", "DebtCurrent", "LongTermDebtAndCapitalLeaseObligations",
                                       "LongTermDebtAndCapitalLeaseObligationsCurrent", "ConvertibleNotesPayable",
                                       "ConvertibleNotesPayableCurrent", "ShortTermBorrowings")}
    out = {}
    for cik, f in flt.items():
        v = f["v"]
        if not v or v <= 0:
            continue
        g = lambda m: (m.get(cik) or {}).get("v")
        d = debt_tags  # the same recipe as total debt on the company pages (scripts/financials._debt_map)
        if cik in d["DebtLongtermAndShorttermCombinedAmount"]:
            debt = g(d["DebtLongtermAndShorttermCombinedAmount"])
        else:
            if cik in d["LongTermDebt"]:
                debt = g(d["LongTermDebt"])
            elif cik in d["LongTermDebtNoncurrent"]:
                debt = g(d["LongTermDebtNoncurrent"]) + (g(d["LongTermDebtCurrent"]) or g(d["DebtCurrent"]) or 0)
            elif cik in d["LongTermDebtAndCapitalLeaseObligations"]:
                debt = g(d["LongTermDebtAndCapitalLeaseObligations"]) + (g(d["LongTermDebtAndCapitalLeaseObligationsCurrent"]) or 0)
            elif cik in d["ConvertibleNotesPayable"]:
                debt = g(d["ConvertibleNotesPayable"]) + (g(d["ConvertibleNotesPayableCurrent"]) or 0)
            elif cik in d["DebtCurrent"]:
                debt = g(d["DebtCurrent"])
            else:
                debt = None if cik not in d["ShortTermBorrowings"] else 0.0  # no borrowings line: unknown, no EV
            if debt is not None:
                debt += g(d["ShortTermBorrowings"]) or 0
        n, o, c, e, k = g(ni), g(ocf), g(capex), g(eq), g(cash)
        fcf = o - c if o is not None and c is not None else None
        ebitda = g(oi) + g(da) if g(oi) is not None and g(da) is not None else None
        ev = v + debt - k if k is not None and debt is not None else None
        out[cik] = {"float": v, "floatDate": f["end"],
                    "pe": v / n if n and n > 0 else None, "pfcf": v / fcf if fcf and fcf > 0 else None,
                    "fcfYield": fcf / v if fcf is not None else None, "pb": v / e if e and e > 0 else None,
                    "evEbitda": ev / ebitda if ev and ev > 0 and ebitda and ebitda > 0 else None}
    return out


def own_filing_links(data: dict) -> None:
    """For companies on the site, link their figures to their own annual report (10-K) for the matching
    period, instead of whichever filing last repeated the figure (sometimes a proxy statement)."""
    for t, c in data["companies"].items():
        p = ROOT / "docs" / "data" / f"{t}.json"
        if not p.exists():
            continue
        annual = json.loads(p.read_text(encoding="utf-8")).get("annual", [])
        for m, by_year in c["values"].items():
            for f in by_year.values():
                row = next((a for a in annual if f.get("end") and abs(
                    (datetime.fromisoformat(a["end"]) - datetime.fromisoformat(f["end"])).days) <= 10), None)
                num = {"revGrowth": "revenue", "grossMargin": "grossProfit", "operatingMargin": "operatingIncome",
                       "netMargin": "netIncome"}[m]
                fact = (row or {}).get("values", {}).get(num)
                if fact and fact.get("p"):
                    f["accn"] = fact["p"]


def safe_to_publish(new: dict, old: dict | None, max_drop: float = 0.2) -> list[str]:
    """Problems that mean the new data should NOT replace last week's: an industry level whose company count
    for a complete year fell by more than 20% (a sign of missing SEC data rather than a real change)."""
    if not old:
        return []
    problems = []
    for sic, s in new["sectors"].items():
        olds = {lv["range"]: lv for lv in old.get("sectors", {}).get(sic, {}).get("levels", [])}
        for lv in s["levels"]:
            o = olds.get(lv["range"])
            if not o:
                continue
            for y, st in lv["metrics"]["revGrowth"].items():
                if y in new.get("incompleteYears", []):
                    continue
                before = (o["metrics"]["revGrowth"].get(y) or {}).get("n", 0)
                if before >= 10 and (st or {}).get("n", 0) < before * (1 - max_drop):
                    problems.append((sic, f"SIC {lv['range']} {y}: {before} → {(st or {}).get('n', 0)} companies"))
    return problems


def merge_blocked(new: dict, old: dict, blocked: set[str], today: str) -> dict:
    """Keep last week's figures for the industries whose counts dropped, but add everything else that is new
    (new industries, new companies), and remember when the drop was first seen."""
    out = json.loads(json.dumps(old))
    for sic, sec in new["sectors"].items():
        if sic not in blocked:
            out["sectors"][sic] = sec
    for t, c in new["companies"].items():
        if c["sic"] not in blocked:
            out["companies"][t] = c
    out["blockedSince"] = old.get("blockedSince") or today
    out["blockedIndustries"] = sorted(blocked)
    return out


# ---- entry --------------------------------------------------------------------------------------
def site_floats(tracked: dict, year: int) -> dict[int, dict]:
    """The site's own companies' cover figures for `year`, as checked and corrected on their company pages."""
    out = {}
    for t, info in tracked.items():
        p = ROOT / "docs" / "data" / f"{t}.json"
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            sec = next(s for s in d["story"]["sections"] if s["id"] == "valuation")
        except (OSError, ValueError, KeyError, StopIteration):
            continue
        hits = [h for h in sec.get("floatHistory") or [] if h["date"].startswith(str(year))]
        if hits:
            out[info["cik"]] = {"v": hits[-1]["v"], "accn": hits[-1]["p"], "end": hits[-1]["date"], "start": None}
    return out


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
            # judge "enough companies" on the latest COMPLETE year (early in the year only early filers are in)
            ref = years[-1] if (datetime.now(timezone.utc).year, datetime.now(timezone.utc).month) >= (years[-1] + 1, 4) else years[-2]
            last = level_metrics(ciks, figs, years[1:])
            enough = all(not (last[m][str(ref)] or {}).get("tooFew") for m in ("revGrowth", "netMargin"))
            print(f"SIC {sic} {g['level']} {g['range']}: {len(ciks)} listed; enough data: {enough}")
            if enough:
                break  # no need for a broader group
    # second pass: the same figures, but only those stated in a 10-K/10-Q (the SEC sometimes keeps a proxy
    # statement's copy, with another scale or sign), for the companies actually used above
    from scripts.sector_overview import report_accessions
    used = {c for lv in levels.values() for x in lv for c in x["ciks"]} | {t["cik"] for t in tracked.values()}
    reports = report_accessions(years[0], datetime.now(timezone.utc).date())
    figs = company_figures(years, reports, used)
    val_year = years[-1] if (datetime.now(timezone.utc).year, datetime.now(timezone.utc).month) >= (years[-1] + 1, 4) else years[-2]
    val = valuation_values(val_year, reports, used, floats=site_floats(tracked, val_year))
    data = build(tracked, levels, figs, val, val_year)
    own_filing_links(data)
    old = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else None
    problems = safe_to_publish(data, old)
    today = datetime.now(timezone.utc).date()
    if problems:
        since = (old or {}).get("blockedSince")
        if since and (today - datetime.fromisoformat(since).date()).days >= 6:
            print("Company counts are still lower a week later: treated as a real change and published.")
        else:
            blocked = {sic for sic, _ in problems}
            print("Company counts dropped sharply for some industries (likely missing SEC data): their previous figures "
                  "are kept this time (accepted if still lower next week). New industries and companies are added.")
            for _, x in problems[:20]:
                print("  ", x)
            OUT.write_text(json.dumps(merge_blocked(data, old, blocked, today.isoformat()), separators=(",", ":")),
                           encoding="utf-8")
            return 1
    OUT.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
    print(f"Wrote {OUT.name}: {len(data['sectors'])} industries, years {data['years'][0]}–{data['years'][-1]}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
