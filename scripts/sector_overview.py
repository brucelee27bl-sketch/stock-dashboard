"""Sectors page: how whole sectors are doing, across US companies in the SEC's data (not only the companies on the site).

For each of the site's everyday sectors (scripts/sector_map.py) and each period (recent calendar years and the latest
calendar quarter with enough reports), the middle company (median) and the share of companies with revenue up or with
a profit. Every figure is Calculated from the companies' own reported figures, as aligned to calendar periods by the
SEC ("frames" API). A company's sector comes from the SEC industry code on its filings (the SEC's quarterly
"Financial Statement Data Sets"; only the small company list inside each file is downloaded).

Written to docs/data/sector-overview.json by the weekly workflow. Nothing is ranked or rated; sectors keep a fixed order.

Usage: py -m scripts.sector_overview
"""
from __future__ import annotations

import http.client
import io
import json
import re
import statistics
import sys
import time
import urllib.error
import urllib.request
import zipfile
from datetime import date, datetime, timedelta, timezone

from scripts.sec import ROOT, get_json, user_agent
from scripts.sector_map import SECTORS, sector_of
from scripts.sectors import REV_TAGS, fetch_page

OUT = ROOT / "docs" / "data" / "sector-overview.json"
FSDS_PAGE = "https://www.sec.gov/data-research/sec-markets-data/financial-statement-data-sets"
FRAMES = "https://data.sec.gov/api/xbrl/frames/us-gaap/{tag}/USD/{period}.json"
OTHER_TAGS = {"netIncome": "NetIncomeLoss", "operatingIncome": "OperatingIncomeLoss"}
YEARS = 5              # complete calendar years shown
MIN_COMPANIES = 10     # fewer companies than this: no median or share is shown
BIG = {"year": 1e9, "quarter": 250e6}   # "larger companies": revenue of $1B+ a year ($250M+ a quarter)
REPORT_FORMS = {"10-K", "10-Q", "10-K/A", "10-Q/A", "10-KT", "10-QT"}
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


def parse_sub(text: str) -> dict[int, tuple[str, str]]:
    """{cik: (filed date, SIC)} from a data set's company list (sub.txt), reports only (10-K / 10-Q)."""
    lines = text.splitlines()
    head = lines[0].split("\t")
    ci, si, fi, fo = (head.index(k) for k in ("cik", "sic", "filed", "form"))
    out: dict[int, tuple[str, str]] = {}
    for line in lines[1:]:
        r = line.split("\t")
        if len(r) <= max(ci, si, fi, fo) or r[fo] not in REPORT_FORMS or not r[si].strip():
            continue
        cik = int(r[ci])
        if cik not in out or r[fi] > out[cik][0]:
            out[cik] = (r[fi], r[si].strip())
    return out


def quarter_files(page: str, first_year: int) -> list[str]:
    """Data set URLs (one per quarter) from first_year on."""
    urls = sorted(set(re.findall(r'href="([^"]*financial-statement-data-sets/(\d{4})q([1-4])\.zip)"', page)))
    return [("https://www.sec.gov" + u if u.startswith("/") else u) for u, y, _ in urls if int(y) >= first_year]


def company_sics(first_year: int, fetch=None) -> dict[int, str]:
    """{cik: SIC}: the industry code on each company's latest report (10-K / 10-Q) since first_year."""
    seen: dict[int, tuple[str, str]] = {}
    for url in quarter_files(fetch_page(FSDS_PAGE), first_year):
        with zipfile.ZipFile(RangeFile(url, fetch)) as z:
            for cik, v in parse_sub(z.read("sub.txt").decode("utf-8", "replace")).items():
                if cik not in seen or v[0] > seen[cik][0]:
                    seen[cik] = v
    return {cik: sic for cik, (_, sic) in seen.items()}


# ---- figures ------------------------------------------------------------------------------------
def frame(tag: str, period: str) -> dict[int, dict]:
    """{cik: {"v", "accn"}} for one tag and SEC calendar period ("CY2025" or "CY2026Q3"); "not found" = empty.
    Any other error stops the run, so a temporary SEC problem never quietly removes companies."""
    try:
        data = get_json(FRAMES.format(tag=tag, period=period))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return {}
        raise
    return {int(r["cik"]): {"v": r["val"], "accn": r["accn"]} for r in data.get("data", [])}


def period_figures(period: str) -> dict[int, dict]:
    """{cik: {"revenueTags": {tag: fact}, "revenue": fact + tag, "netIncome": fact, "operatingIncome": fact}}.
    Revenue: the company's largest figure among the revenue tags (lenders: net revenue), as on the industry pages."""
    per: dict[int, dict] = {}
    for tag in REV_TAGS:
        for cik, f in frame(tag, period).items():
            per.setdefault(cik, {}).setdefault("revenueTags", {})[tag] = f
    for d in per.values():
        tags = d["revenueTags"]
        tag = "RevenuesNetOfInterestExpense" if "RevenuesNetOfInterestExpense" in tags else max(tags, key=lambda t: tags[t]["v"])
        d["revenue"] = {**tags[tag], "tag": tag}
    for key, tag in OTHER_TAGS.items():
        for cik, f in frame(tag, period).items():
            per.setdefault(cik, {})[key] = f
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


def build(today: date, sics=None, figures=None) -> dict:
    periods = choose_periods(today)
    first = min(int(p["compare"][2:6]) for p in periods)
    sics = sics if sics is not None else company_sics(first)
    need = sorted({p["id"] for p in periods} | {p["compare"] for p in periods})
    figs = {pid: (figures or period_figures)(pid) for pid in need}
    data = aggregate(figs, periods, sics)
    return {"updated": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "sectors": [ALL, *SECTORS],
            "periods": periods, "minCompanies": MIN_COMPANIES, "big": BIG, "data": data,
            "sources": {"industryCodes": FSDS_PAGE, "figures": "https://www.sec.gov/search-filings/edgar-application-programming-interfaces",
                        "example": FRAMES.format(tag="NetIncomeLoss", period=periods[0]["id"])},
            "companiesWithCode": len(sics)}


def main(argv: list[str]) -> int:
    new = build(datetime.now(timezone.utc).date())
    old = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else None
    bad = problems(new, old)
    if bad:
        print("::warning::Sectors page not updated: far fewer companies than last week (likely missing SEC data); "
              "last week's figures are kept.")
        for x in bad:
            print("  ", x)
        return 1
    OUT.write_text(json.dumps(new, separators=(",", ":")), encoding="utf-8")
    print(f"Wrote {OUT.name}: {new['companiesWithCode']} companies with an industry code; periods "
          + ", ".join(p["label"] for p in new["periods"]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
