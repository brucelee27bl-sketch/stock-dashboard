"""Sectors page: how whole sectors are doing, across US companies in the SEC's data (not only the companies on the site).

For each of the site's everyday sectors (scripts/sector_map.py) and each period (recent calendar years and the latest
calendar quarter with enough reports), the middle company (median) and the share of companies with revenue up or with
a profit. Every figure is Calculated from the companies' own reported figures, as aligned to calendar periods by the
SEC ("frames" API). A company's sector comes from the SEC industry code on its filings (the SEC's quarterly
"Financial Statement Data Sets"; only the small company list inside each file is downloaded).

Written to docs/data/sector-overview.json by the weekly workflow. Nothing is ranked or rated; sectors keep a fixed order.

Also writes docs/data/finder.json for the "Find companies" page: one row per listed company (it has a ticker in the
SEC's list) with its latest calendar-year and calendar-quarter figures from the same data. The user sets the filters;
the site never picks or scores companies.

Usage: py -m scripts.sector_overview
"""
from __future__ import annotations

import gzip
import http.client
import io
import json
import re
import statistics
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
import urllib.error
import urllib.request
import zipfile
from datetime import date, datetime, timedelta, timezone

from scripts.sec import ROOT, get_json, user_agent
from scripts.sector_map import SECTORS, sector_of
from scripts.sectors import REV_TAGS, fetch_page

OUT = ROOT / "docs" / "data" / "sector-overview.json"
FINDER = ROOT / "docs" / "data" / "finder.json"
TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
OCF_TAG = "NetCashProvidedByUsedInOperatingActivities"
# first found. Company pages may also add software purchases, so their free cash flow can differ slightly.
CAPEX_TAGS = ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets"]
FSDS_PAGE = "https://www.sec.gov/data-research/sec-markets-data/financial-statement-data-sets"
FRAMES = "https://data.sec.gov/api/xbrl/frames/{tax}/{tag}/USD/{period}.json"
# first tag found wins, in the same order as the company pages (scripts/financials.py)
OTHER_TAGS = {"netIncome": ["NetIncomeLoss", "NetIncomeLossAvailableToCommonStockholdersBasic", "ProfitLoss"],
              "operatingIncome": ["OperatingIncomeLoss"]}
YEARS = 5              # complete calendar years shown
MIN_COMPANIES = 10     # fewer companies than this: no median or share is shown
BIG = {"year": 1e9, "quarter": 250e6}   # "larger companies": revenue of $1B+ a year ($250M+ a quarter)
REPORT_FORMS = {"10-K", "10-Q", "10-K/A", "10-Q/A", "10-KT", "10-QT"}
# Forms whose figures are accepted as the company's own reported figures: also the annual reports of foreign
# companies (20-F, 40-F), which the industry comparison counts. Proxy statements, registration statements etc. are not.
FIGURE_FORMS = REPORT_FORMS | {"20-F", "20-F/A", "40-F", "40-F/A"}
ALL = "All sectors"


# ---- which sector each company is in ------------------------------------------------------------
class RangeFile(io.RawIOBase):
    """A read-only, seekable file over HTTP range requests, so zipfile can read one member of a large
    archive without downloading the rest."""

    def __init__(self, url: str, fetch=None, block: int = 1 << 18):
        self.url, self.pos, self.block, self.cache = url, 0, block, {}
        self.fetch = fetch or self._fetch
        self.size = int(self.fetch(url, None)[1])

    @staticmethod
    def _fetch(url: str, rng: tuple[int, int] | None, retries: int = 4):
        """(body, total size). rng None: only the size."""
        for attempt in range(retries + 1):
            time.sleep(0.15)
            headers = {"User-Agent": user_agent()}
            if rng:
                headers["Range"] = f"bytes={rng[0]}-{rng[1]}"
            req = urllib.request.Request(url, headers=headers, method="GET" if rng else "HEAD")
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    if rng and r.status != 206:
                        raise RuntimeError(f"{url}: the server did not return a part of the file")
                    total = r.headers.get("Content-Range", "").rpartition("/")[2] if rng else r.headers.get("Content-Length")
                    return (r.read() if rng else b""), int(total)
            except (OSError, ValueError, http.client.HTTPException) as e:
                code = getattr(e, "code", None)
                # 403 is also how the SEC says "too many requests"
                if attempt < retries and (code is None or code in (403, 429, 500, 502, 503, 504)):
                    time.sleep(2 ** attempt)
                    continue
                raise
        raise RuntimeError("unreachable")

    @staticmethod
    def _fetch_all(url: str, retries: int = 4) -> bytes:
        """A whole (small) file, politely, with retries."""
        for attempt in range(retries + 1):
            time.sleep(0.15)
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": user_agent()}), timeout=120) as r:
                    return r.read()
            except (OSError, ValueError, http.client.HTTPException) as e:
                code = getattr(e, "code", None)
                if attempt < retries and (code is None or code in (403, 429, 500, 502, 503, 504)):
                    time.sleep(2 ** attempt)
                    continue
                raise
        raise RuntimeError("unreachable")

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self.pos

    def seek(self, offset, whence=0):
        self.pos = {0: offset, 1: self.pos + offset, 2: self.size + offset}[whence]
        return self.pos

    def _block(self, i: int) -> bytes:
        if i not in self.cache:
            lo = i * self.block
            hi = min(self.size, lo + self.block) - 1
            body, total = self.fetch(self.url, (lo, hi))
            if total != self.size or len(body) != hi - lo + 1:  # the file changed meanwhile, or a cut-off reply
                raise RuntimeError(f"{self.url}: unexpected reply (file size {total}, expected {self.size})")
            self.cache[i] = body
        return self.cache[i]

    def read(self, n=-1):
        if n is None or n < 0:
            n = self.size - self.pos
        n = max(0, min(n, self.size - self.pos))
        out = bytearray()
        while len(out) < n:
            i, off = divmod(self.pos + len(out), self.block)
            out += self._block(i)[off:off + n - len(out)]
        self.pos += n
        return bytes(out)

    def readinto(self, b):
        data = self.read(len(b))
        b[:len(data)] = data
        return len(data)


def parse_sub(text: str, reports: set | None = None) -> dict[int, tuple[str, str]]:
    """{cik: (filed date, SIC)} from a data set's company list (sub.txt), reports only (10-K / 10-Q).
    The accession numbers of those reports are added to `reports` when given."""
    lines = text.splitlines()
    head = lines[0].split("\t")
    ci, si, fi, fo = (head.index(k) for k in ("cik", "sic", "filed", "form"))
    ai = head.index("adsh") if "adsh" in head else None
    out: dict[int, tuple[str, str]] = {}
    for line in lines[1:]:
        r = line.split("\t")
        if len(r) <= max(ci, si, fi, fo) or r[fo] not in REPORT_FORMS:
            continue
        if reports is not None and ai is not None:
            reports.add(r[ai])
        if not r[si].strip():
            continue
        cik = int(r[ci])
        if cik not in out or r[fi] > out[cik][0]:
            out[cik] = (r[fi], r[si].strip())
    return out


def quarter_files(page: str, first_year: int) -> list[str]:
    """Data set URLs (one per quarter) from first_year on."""
    urls = sorted(set(re.findall(r'href="([^"]*financial-statement-data-sets/(\d{4})q([1-4])\.zip)"', page)))
    return [("https://www.sec.gov" + u if u.startswith("/") else u) for u, y, _ in urls if int(y) >= first_year]


def company_sics(first_year: int, fetch=None) -> tuple[dict[int, str], set[str]]:
    """({cik: SIC}, report accession numbers): the industry code on each company's latest report (10-K / 10-Q)
    since first_year, and every such report's accession number (used to check where each figure comes from)."""
    seen: dict[int, tuple[str, str]] = {}
    reports: set[str] = set()
    for url in quarter_files(fetch_page(FSDS_PAGE), first_year):
        with zipfile.ZipFile(RangeFile(url, fetch)) as z:
            for cik, v in parse_sub(z.read("sub.txt").decode("utf-8", "replace"), reports).items():
                if cik not in seen or v[0] > seen[cik][0]:
                    seen[cik] = v
    return {cik: sic for cik, (_, sic) in seen.items()}, reports


FORM_INDEX = "https://www.sec.gov/Archives/edgar/full-index/{y}/QTR{q}/form.gz"


QUARTERLY_ACCNS: set[str] = set()   # 10-Q accession numbers seen in the form indexes (an annual figure should link to the 10-K)


def parse_form_index(text: str) -> set[str]:
    """Accession numbers of reports (FIGURE_FORMS: 10-K, 10-Q, 20-F, 40-F …) in one EDGAR quarterly form index.
    10-Q accession numbers are also remembered in QUARTERLY_ACCNS."""
    out = set()
    for line in text.splitlines():
        form = line[:17].strip()
        if form in FIGURE_FORMS:
            m = re.search(r"(\d{10}-\d{2}-\d{6})\.txt\s*$", line)
            if m:
                out.add(m.group(1))
                if form.startswith("10-Q"):
                    QUARTERLY_ACCNS.add(m.group(1))
    return out


def report_accessions(first_year: int, today: date, fetch=None) -> set[str]:
    """Every 10-K / 10-Q filed from first_year to today (EDGAR's quarterly form indexes, about 3 MB each)."""
    out: set[str] = set()
    for y in range(first_year, today.year + 1):
        for q in range(1, 5):
            if (y, q) > (today.year, (today.month - 1) // 3 + 1):
                break
            url = FORM_INDEX.format(y=y, q=q)
            body = (fetch or (lambda u: RangeFile._fetch_all(u)))(url)
            out |= parse_form_index(gzip.decompress(body).decode("latin-1"))
    return out


# ---- figures ------------------------------------------------------------------------------------
CONCEPT = "https://data.sec.gov/api/xbrl/companyconcept/CIK{cik:010d}/{tax}/{tag}.json"
_concepts: dict[tuple[int, str], list] = {}
STATS = {"replaced": 0, "dropped": 0}


def _days(a: str, b: str) -> int:
    return abs((date.fromisoformat(a) - date.fromisoformat(b)).days)


_slot_lock = threading.Lock()
_next_slot = [0.0]
PARALLEL = 4            # lookups at the same time
SPACING = 0.13          # at least this many seconds between request starts (under the SEC's 10 per second)


def _tax(tag: str) -> str:
    return "dei" if tag in DEI_TAGS else "us-gaap"


DEI_TAGS = {"EntityPublicFloat"}


def _load_concept(cik: int, tag: str, get=None) -> None:
    """Fetch one company's figures for one tag into the cache, keeping to the SEC's request rate across threads."""
    if (cik, tag) in _concepts:
        return
    with _slot_lock:
        now = time.monotonic()
        start = max(now, _next_slot[0])
        _next_slot[0] = start + SPACING
    time.sleep(max(0.0, start - now))
    try:
        data = (get or get_json)(CONCEPT.format(cik=cik, tax=_tax(tag), tag=tag))
        _concepts[(cik, tag)] = data.get("units", {}).get("USD", [])
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise
        _concepts[(cik, tag)] = []
    if len(_concepts) % 250 == 0:
        print(f"  checking figures in the companies' own reports: {len(_concepts)} looked up so far", flush=True)


def report_value(cik: int, tag: str, start: str, end: str, reports: set[str], get=None, annual: bool = False) -> dict | None:
    """The figure for this period as stated in the company's own 10-K / 10-Q (the latest such report), from its
    SEC data for this one tag. None if no report states it."""
    key = (cik, tag)
    _load_concept(cik, tag, get)
    hits = [f for f in _concepts[key] if (f.get("form") in FIGURE_FORMS or f.get("accn") in reports)
            and _days(f["end"], end) <= 3 and (_days(f["start"], start) <= 3 if start and f.get("start") else not start and not f.get("start"))]
    if not hits:
        return None
    if annual:  # a full-year figure: the annual report's copy, when there is one
        yearly = [f for f in hits if not str(f.get("form", "")).startswith("10-Q")]
        hits = yearly or hits
    f = max(hits, key=lambda f: f.get("filed", ""))
    return {"v": f["val"], "accn": f["accn"], "start": f.get("start"), "end": f["end"]}


def frame(tag: str, period: str, reports: set[str] | None = None, get=None, only: set[int] | None = None) -> dict[int, dict]:
    """{cik: {"v", "accn", "start", "end"}} for one tag and SEC calendar period ("CY2025" or "CY2026Q3");
    "not found" = empty. Any other error stops the run, so a temporary SEC problem never quietly removes companies.
    The SEC keeps the most recently filed copy of each figure, which is sometimes a proxy statement's (rounded,
    in other units, or different): with `reports` given, such a figure is replaced by the one in the company's own
    10-K / 10-Q, or left out when no report states it. `only`: the companies that are used at all (others are skipped,
    so no time is spent checking their figures)."""
    try:
        data = (get or get_json)(FRAMES.format(tax=_tax(tag), tag=tag, period=period))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return {}
        raise
    rows = [r for r in data.get("data", []) if only is None or int(r["cik"]) in only]
    if reports is not None:  # look up the companies' own report figures first, a few at a time
        annual = bool(re.fullmatch(r"CY\d{4}", period))
        bad = lambda r: r["accn"] not in reports or (annual and r["accn"] in QUARTERLY_ACCNS)
        need = {int(r["cik"]) for r in rows if bad(r) and r.get("end")}
        pool = ThreadPoolExecutor(PARALLEL)
        try:
            list(pool.map(lambda c: _load_concept(c, tag, get), sorted(need)))
        finally:  # on an error, do not wait for the lookups still queued: stop now (last week's files are kept)
            pool.shutdown(wait=True, cancel_futures=True)
    out = {}
    for r in rows:
        cik, f = int(r["cik"]), {"v": r["val"], "accn": r["accn"], "start": r.get("start"), "end": r.get("end")}
        if reports is not None and (f["accn"] not in reports or (annual and f["accn"] in QUARTERLY_ACCNS)):
            f = report_value(cik, tag, f["start"], f["end"], reports, get, annual) if f["end"] else None
            STATS["replaced" if f else "dropped"] += 1
            if not f:
                continue
        out[cik] = f
    return out


def period_figures(period: str, reports: set[str] | None = None, only: set[int] | None = None) -> dict[int, dict]:
    """{cik: {"revenueTags": {tag: fact}, "revenue": fact + tag, "netIncome": fact, "operatingIncome": fact}}.
    Revenue: the company's largest figure among the revenue tags (lenders: net revenue), as on the industry pages."""
    per: dict[int, dict] = {}
    for tag in REV_TAGS:
        for cik, f in frame(tag, period, reports, only=only).items():
            per.setdefault(cik, {}).setdefault("revenueTags", {})[tag] = f
    for d in per.values():
        tags = d["revenueTags"]
        tag = "RevenuesNetOfInterestExpense" if "RevenuesNetOfInterestExpense" in tags else max(tags, key=lambda t: tags[t]["v"])
        d["revenue"] = {**tags[tag], "tag": tag}
    for key, tags in OTHER_TAGS.items():
        for tag in reversed(tags):  # earlier tags in the list win
            for cik, f in frame(tag, period, reports, only=only).items():
                per.setdefault(cik, {})[key] = {**f, "tag": tag}
    return per


def measures(cur: dict, prev: dict | None) -> dict | None:
    """One company in one period: revenue, growth vs a year earlier (same revenue tag in both periods, so a change
    of label is not counted as growth), margins. None without positive revenue (such companies are left out)."""
    rev = cur.get("revenue")
    if not rev or rev["v"] <= 0:
        return None
    out = {"revenue": rev["v"]}
    for key, num in (("netMargin", "netIncome"), ("operatingMargin", "operatingIncome")):
        if cur.get(num):
            out[key] = cur[num]["v"] / rev["v"]
    if cur.get("netIncome"):
        out["profit"] = cur["netIncome"]["v"] > 0
    before = (prev or {}).get("revenueTags", {})
    now = cur.get("revenueTags", {})
    tag = rev.get("tag") if rev.get("tag") in before else max((t for t in now if t in before), key=lambda t: now[t]["v"], default=None)
    if tag and before[tag]["v"] > 0:
        out["revGrowth"] = now[tag]["v"] / before[tag]["v"] - 1
    return out


def summary(values: list[float]) -> dict:
    if len(values) < MIN_COMPANIES:
        return {"n": len(values), "tooFew": True}
    q = statistics.quantiles(sorted(values), n=4, method="inclusive")
    return {"n": len(values), "median": statistics.median(values), "p25": q[0], "p75": q[2]}


def share(flags: list[bool]) -> dict:
    if len(flags) < MIN_COMPANIES:
        return {"n": len(flags), "tooFew": True}
    return {"n": len(flags), "count": sum(flags), "share": sum(flags) / len(flags)}


def group_stats(rows: list[dict]) -> dict:
    return {"companies": len(rows),
            "revGrowth": summary([r["revGrowth"] for r in rows if "revGrowth" in r]),
            "grew": share([r["revGrowth"] > 0 for r in rows if "revGrowth" in r]),
            "netMargin": summary([r["netMargin"] for r in rows if "netMargin" in r]),
            "profitable": share([r["profit"] for r in rows if "profit" in r]),
            "operatingMargin": summary([r["operatingMargin"] for r in rows if "operatingMargin" in r])}


def aggregate(figs: dict[str, dict[int, dict]], periods: list[dict], sics: dict[int, str]) -> dict:
    """{"all"|"big": {sector: {period id: stats}}}; "All sectors" covers every company with a known industry code."""
    out = {"all": {}, "big": {}}
    for p in periods:
        rows: dict[str, list[dict]] = {}
        for cik, cur in figs[p["id"]].items():
            if cik not in sics:
                continue  # no 10-K / 10-Q in the period covered: industry unknown
            m = measures(cur, figs[p["compare"]].get(cik))
            if m:
                rows.setdefault(sector_of(sics[cik]), []).append(m)
        everyone = [m for lst in rows.values() for m in lst]
        for size in ("all", "big"):
            pick = (lambda lst: lst) if size == "all" else (lambda lst: [m for m in lst if m["revenue"] >= BIG[p["kind"]]])
            for s in [ALL, *SECTORS]:
                out[size].setdefault(s, {})[p["id"]] = group_stats(pick(everyone if s == ALL else rows.get(s, [])))
    return out


# ---- periods --------------------------------------------------------------------------------------
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def choose_periods(today: date) -> list[dict]:
    """The latest calendar quarter (Q4 is left out: most companies report the fourth quarter only as part of the
    year) whose reports were due at least 50 days ago, then the last YEARS complete calendar years (a year counts as
    complete from April, when most annual reports are in). Each with the period it is compared with."""
    y, q = today.year, (today.month - 1) // 3 + 1
    while True:
        q -= 1
        if q == 0:
            y, q = y - 1, 4
        end = date(y, 3 * q, 30 if q in (2, 3) else 31)
        if q != 4 and (today - end).days >= 50:
            break
    out = [{"id": f"CY{y}Q{q}", "kind": "quarter", "compare": f"CY{y - 1}Q{q}",
            "label": f"{MONTHS[3 * q - 3]}–{MONTHS[3 * q - 1]} {y}", "end": end.isoformat()}]
    last = today.year - 1 if today.month >= 4 else today.year - 2
    for yr in range(last, last - YEARS, -1):
        out.append({"id": f"CY{yr}", "kind": "year", "compare": f"CY{yr - 1}", "label": str(yr), "end": f"{yr}-12-31"})
    return out


# ---- safety -------------------------------------------------------------------------------------
def problems(new: dict, old: dict | None, max_drop: float = 0.2) -> list[str]:
    """Signs of missing SEC data compared with last week: far fewer companies, or far fewer with a figure, in a
    period both weeks show (any size group; "All sectors")."""
    if not old:
        return []
    out = []
    for p in new["periods"]:
        for size in ("all", "big"):
            o = old.get("data", {}).get(size, {}).get(ALL, {}).get(p["id"])
            n = new["data"].get(size, {}).get(ALL, {}).get(p["id"])
            if not o or not n:
                continue
            checks = [("companies", o.get("companies", 0), n["companies"])] + [
                (k, (o.get(k) or {}).get("n", 0), (n.get(k) or {}).get("n", 0)) for k in ("revGrowth", "netMargin", "operatingMargin")]
            for what, before, now in checks:
                if before >= 100 and now < before * (1 - max_drop):
                    out.append(f"{p['label']} ({size}, {what}): {before} → {now}")
    return out


# ---- "Find companies" rows -----------------------------------------------------------------------
FINDER_COLS = ["ticker", "name", "cik", "sector", "revenue", "revGrowth", "netMargin", "operatingMargin", "profit", "fcf",
               "yearsUp", "qRevenue", "qRevGrowth", "qNetMargin", "accn", "qAccn", "fcfAccn",
               "start", "end", "qStart", "qEnd", "niTag", "yearsUpAtLeast", "niAccn"]
NI_TAG_CODES = {"NetIncomeLoss": "", "NetIncomeLossAvailableToCommonStockholdersBasic": "common", "ProfitLoss": "all"}


def years_up(figs: dict, years: list[dict], cik: int) -> tuple[int | None, bool]:
    """(How many calendar years in a row, up to the latest, revenue was higher than the year before; whether the count
    stopped only because an earlier year has no figure, so it is "at least" that many). None when the latest year's
    change is unknown."""
    n = 0
    for p in years:  # newest first
        m = measures(figs[p["id"]].get(cik, {}), figs[p["compare"]].get(cik))
        if not m or "revGrowth" not in m:
            return (n, True) if n else (None, False)
        if m["revGrowth"] <= 0:
            return n, False
        n += 1
    return n, False


def finder_rows(figs: dict, periods: list[dict], sics: dict[int, str], tickers: dict[int, tuple[str, str]],
                cash: dict[str, dict[int, dict]]) -> list[list]:
    """One row per listed company with figures for the latest complete calendar year (FINDER_COLS order).
    Free cash flow (operating cash flow − capital expenditures, CAPEX_TAGS) only when both are reported, and not for banks,
    insurers and other finance companies, whose cash flow mostly reflects lending and deposits."""
    q = next(p for p in periods if p["kind"] == "quarter")
    years = [p for p in periods if p["kind"] == "year"]
    y = years[0]
    r4 = lambda v: None if v is None else round(v, 4)
    rows = []
    for cik, (ticker, name) in sorted(tickers.items(), key=lambda kv: kv[1][0]):
        if cik not in sics:
            continue
        cur = figs[y["id"]].get(cik, {})
        m = measures(cur, figs[y["compare"]].get(cik))
        if not m:
            continue
        sector = sector_of(sics[cik])
        qm = measures(figs[q["id"]].get(cik, {}), figs[q["compare"]].get(cik)) or {}
        ocf, capex = cash["ocf"].get(cik), cash["capex"].get(cik)
        fcf = ocf["v"] - capex["v"] if ocf and capex and sector != "Banks, insurance & finance" else None
        up, at_least = years_up(figs, years, cik)
        qrev = figs[q["id"]].get(cik, {}).get("revenue") or {}
        rows.append([ticker, name, cik, sector, m["revenue"], r4(m.get("revGrowth")), r4(m.get("netMargin")),
                     r4(m.get("operatingMargin")), m.get("profit"), fcf, up,
                     qm.get("revenue"), r4(qm.get("revGrowth")), r4(qm.get("netMargin")),
                     cur["revenue"]["accn"], qrev.get("accn") if qm else None, ocf["accn"] if fcf is not None else None,
                     cur["revenue"].get("start"), cur["revenue"].get("end"), qrev.get("start") if qm else None,
                     qrev.get("end") if qm else None, NI_TAG_CODES.get((cur.get("netIncome") or {}).get("tag"), ""), at_least,
                     (cur.get("netIncome") or {}).get("accn")])
    return rows


def listed_companies() -> dict[int, tuple[str, str]]:
    """{cik: (ticker, name)} from the SEC's ticker list. A company with several tickers keeps the first ordinary
    one: tickers with a suffix such as "-PA" (usually preferred shares or warrants) only when there is no other."""
    out: dict[int, tuple[str, str]] = {}
    for r in get_json(TICKERS_URL).values():
        cik, t = int(r["cik_str"]), str(r["ticker"]).upper()
        if cik not in out or ("-" in out[cik][0] and "-" not in t):
            out[cik] = (t, r["title"])
    return out


def build(today: date, sics=None, figures=None, with_finder: bool = False):
    periods = choose_periods(today)
    first = min(int(p["compare"][2:6]) for p in periods)
    reports = None
    if sics is None:
        sics, reports = company_sics(first)
        reports |= report_accessions(first, today)
    need = sorted({p["id"] for p in periods} | {p["compare"] for p in periods})
    used = set(sics)
    figs = {pid: (figures(pid) if figures else period_figures(pid, reports, used)) for pid in need}
    data = aggregate(figs, periods, sics)
    finder = None
    if with_finder:
        year = next(p for p in periods if p["kind"] == "year")
        capex: dict[int, dict] = {}
        for tag in reversed(CAPEX_TAGS):  # earlier tags in the list win
            capex.update(frame(tag, year["id"], reports, only=used))
        cash = {"ocf": frame(OCF_TAG, year["id"], reports, only=used), "capex": capex}
        finder = {"updated": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "cols": FINDER_COLS,
                  "year": year, "quarter": periods[0], "sectors": SECTORS,
                  "rows": finder_rows(figs, periods, sics, listed_companies(), cash)}
    overview = {"updated": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "sectors": [ALL, *SECTORS],
            "periods": periods, "minCompanies": MIN_COMPANIES, "big": BIG, "data": data,
            "sources": {"industryCodes": FSDS_PAGE, "figures": "https://www.sec.gov/search-filings/edgar-application-programming-interfaces",
                        "example": FRAMES.format(tax="us-gaap", tag="NetIncomeLoss", period=periods[0]["id"])},
            "companiesWithCode": len(sics)}
    return (overview, finder) if with_finder else overview


def main(argv: list[str]) -> int:
    new, finder = build(datetime.now(timezone.utc).date(), with_finder=True)
    old = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else None
    bad = problems(new, old)
    if bad:
        print("::warning::Sectors page not updated: far fewer companies than last week (likely missing SEC data); "
              "last week's figures are kept.")
        for x in bad:
            print("  ", x)
        return 1
    OUT.write_text(json.dumps(new, separators=(",", ":")), encoding="utf-8")
    old_rows = len(json.loads(FINDER.read_text(encoding="utf-8")).get("rows", [])) if FINDER.exists() else 0
    if old_rows >= 500 and len(finder["rows"]) < old_rows * 0.8:
        print(f"::warning::Find companies not updated: {old_rows} → {len(finder['rows'])} companies (likely missing SEC data); "
              "last week's list is kept.")
        return 1
    FINDER.write_text(json.dumps(finder, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    print(f"Wrote {FINDER.name}: {len(finder['rows'])} listed companies")
    print(f"Figures whose SEC copy was not from a 10-K/10-Q: {STATS['replaced']} replaced by the report's figure, "
          f"{STATS['dropped']} left out (no report states them)")
    print(f"Wrote {OUT.name}: {new['companiesWithCode']} companies with an industry code; periods "
          + ", ".join(p["label"] for p in new["periods"]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
