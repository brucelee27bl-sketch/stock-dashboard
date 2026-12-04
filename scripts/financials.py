"""Turn an SEC companyfacts document into clean annual + quarterly financials.

Every value carries its source: the filing accession number(s), the XBRL tag, and
- if it was not reported directly - a plain-English "Calculated" note.
Nothing is estimated: if a figure cannot be reported or derived exactly, it is left out
and the site shows "Not reported".
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, timedelta

FORMS = {"10-K", "10-K/A", "10-Q", "10-Q/A", "10-KT", "10-KT/A"}

# --- Metric definitions -----------------------------------------------------------
# Duration metrics that can be added up (Q1+Q2+Q3+Q4 = FY): priority-ordered tags.
ADDITIVE = {
    "revenue": [
        "RevenuesNetOfInterestExpense",  # banks / lenders: total net revenue
        "Revenues",
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "RevenueFromContractWithCustomerIncludingAssessedTax",
        "SalesRevenueNet",
    ],
    "grossProfit": ["GrossProfit"],
    "operatingIncome": ["OperatingIncomeLoss"],
    "pretaxIncome": [
        # income-statement line "income before income taxes (and equity income)"; has quarterly coverage
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments",
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
    ],
    "incomeTax": ["IncomeTaxExpenseBenefit"],
    "investmentGains": ["GainLossOnInvestments"],
    "debtIssued": ["ProceedsFromIssuanceOfLongTermDebt", "ProceedsFromIssuanceOfDebt", "ProceedsFromIssuanceOfSeniorLongTermDebt",
                   "ProceedsFromDebtNetOfIssuanceCosts", "ProceedsFromDebtMaturingInMoreThanThreeMonths",
                   "ProceedsFromIssuanceOfUnsecuredDebt", "ProceedsFromIssuanceOfSecuredDebt",
                   "ProceedsFromIssuanceOfCommercialPaper", "ProceedsFromShortTermDebt"],
    "debtRepaid": ["RepaymentsOfLongTermDebt", "RepaymentsOfDebt", "RepaymentsOfSeniorDebt",
                   "RepaymentsOfDebtMaturingInMoreThanThreeMonths", "RepaymentsOfUnsecuredDebt", "RepaymentsOfSecuredDebt",
                   "RepaymentsOfCommercialPaper", "RepaymentsOfShortTermDebt"],
    "dividends": ["PaymentsOfDividendsCommonStock", "PaymentsOfDividends"],
    "restructuring": ["RestructuringCharges"],
    "valuationAllowance": ["IncomeTaxReconciliationChangeInDeferredTaxAssetsValuationAllowance"],
    "netIncome": ["NetIncomeLoss", "NetIncomeLossAvailableToCommonStockholdersBasic", "ProfitLoss"],
    "netInterestIncome": ["InterestIncomeExpenseNet"],
    "noninterestIncome": ["NoninterestIncome"],
    "ocf": ["NetCashProvidedByUsedInOperatingActivities"],
    "acquisitions": ["PaymentsToAcquireBusinessesNetOfCashAcquired"],
    "buybacks": ["PaymentsForRepurchaseOfCommonStock"],
    # "capex" is a composite, built in _capex_map()
}
# Duration metrics that cannot be added up (no Q4 by subtraction).
NON_ADDITIVE = {
    "epsDiluted": (["EarningsPerShareDiluted"], "USD/shares"),
    "epsBasic": (["EarningsPerShareBasic"], "USD/shares"),
    "dilutedShares": (["WeightedAverageNumberOfDilutedSharesOutstanding"], "shares"),
}
# Point-in-time (balance sheet) metrics.
INSTANT = {
    "cash": ["CashAndCashEquivalentsAtCarryingValue",
             "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"],
    "equity": ["StockholdersEquity",
               "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"],
    "assets": ["Assets"],
    "liabilitiesAndEquity": ["LiabilitiesAndStockholdersEquity"],
    "deposits": ["Deposits"],
    "loansHeldForSale": ["LoansReceivableHeldForSaleAmount"],
    "loansHeldForInvestment": ["FinancingReceivableExcludingAccruedInterestAfterAllowanceForCreditLoss",
                               "LoansAndLeasesReceivableNetReportedAmount"],
    "sharesOutstanding": ["CommonStockSharesOutstanding"],
    "sharesIssued": ["CommonStockSharesIssued"],
    "treasuryShares": ["TreasuryStockCommonShares", "TreasuryStockShares"],
    # "totalDebt" is a composite, built in _debt_map()
}

LABELS = {
    "revenue": "Revenue",
    "grossProfit": "Gross profit",
    "operatingIncome": "Operating income",
    "pretaxIncome": "Income before taxes",
    "netIncome": "Net income",
    "netInterestIncome": "Net interest income",
    "noninterestIncome": "Non-interest income",
    "epsDiluted": "EPS (diluted)",
    "epsBasic": "EPS (basic)",
    "dilutedShares": "Diluted shares (weighted average)",
    "cash": "Cash and cash equivalents",
    "totalDebt": "Total debt",
    "netDebt": "Net debt",
    "equity": "Shareholders' equity",
    "assets": "Total assets",
    "deposits": "Customer deposits",
    "loansHeldForSale": "Loans held for sale",
    "loansHeldForInvestment": "Loans held for investment, at amortized cost (net)",
    "incomeTax": "Income tax expense (negative = tax benefit)",
    "investmentGains": "Gains (losses) on investments",
    "debtIssued": "New borrowing (cash received)",
    "debtRepaid": "Debt repaid",
    "dividends": "Dividends paid",
    "restructuring": "Restructuring charges",
    "valuationAllowance": "Change in tax valuation allowance",
    "revenueCagr3": "Revenue growth per year, 3 years",
    "revenueCagr5": "Revenue growth per year, 5 years",
    "sharesOutstanding": "Shares outstanding (period end)",
    "sharesIssued": "Shares issued (period end)",
    "treasuryShares": "Treasury shares (bought back and held)",
    "ocf": "Operating cash flow",
    "capex": "Capital expenditures",
    "fcf": "Free cash flow",
    "acquisitions": "Acquisition spending",
    "buybacks": "Share buybacks",
    "sbc": "Stock-based pay (non-cash)",
    "sbcShare": "Stock-based pay ÷ revenue",
    "roic": "Return on invested capital",
    "da": "Depreciation and amortization",
    "grossMargin": "Gross margin",
    "operatingMargin": "Operating margin",
    "netMargin": "Net margin",
    "debtToEquity": "Debt-to-equity",
    "roe": "Return on equity",
}


# --- Helpers ----------------------------------------------------------------------
def d(s: str) -> date:
    return date.fromisoformat(s)


def period_class(start: str, end: str) -> str | None:
    """Quarter / first half / nine months / full year. Ranges allow 52/53-week years and retail calendars
    with 12-12-12-16-week quarters (24- and 36-week year-to-date periods)."""
    days = (d(end) - d(start)).days + 1
    if 80 <= days <= 120:
        return "Q"
    if 160 <= days <= 200:
        return "H1"
    if 240 <= days <= 290:
        return "9M"
    if 350 <= days <= 380:
        return "FY"
    return None


def fiscal_year_label(fy_end: date) -> int:
    """Name of a fiscal year = calendar year it ends in, except 52/53-week years that
    spill a few days into January (e.g. ends 2 Jan 2021 -> FY2020)."""
    if fy_end.month == 1 and fy_end.day <= 7:
        return fy_end.year - 1
    return fy_end.year


def _rows(facts: dict, tag: str, unit: str) -> list[dict]:
    for ns in ("us-gaap", "dei"):
        node = facts.get("facts", {}).get(ns, {}).get(tag)
        if node and unit in node.get("units", {}):
            return [r for r in node["units"][unit] if r.get("form") in FORMS]
    return []


# --- Facts, versions and tags -----------------------------------------------------------
# A "fact" is {v: value, s: [accession numbers], p: accession to link to, t: XBRL tag,
# filed: date, c: "Calculated: ..." (only if derived), o/os: first-reported value/filing}.
# Internal keys starting with "_" are dropped before publishing.

def _key(r: dict, instant: bool):
    if instant:
        return r["end"]
    return (r["start"], r["end"]) if r.get("start") else None


def tag_map(facts: dict, tag: str, unit: str, instant: bool) -> dict:
    """All periods reported under one tag. Value = the latest filed version (reflects any
    revision). `_alts` keeps every version of this tag (oldest first); `o` is set only when
    this same tag was first reported with a different value."""
    groups: dict = defaultdict(list)
    for r in _rows(facts, tag, unit):
        k = _key(r, instant)
        if k is not None:
            groups[k].append(r)
    out = {}
    for k, rs in groups.items():
        rs.sort(key=lambda r: (r["filed"], r["accn"]))
        last = rs[-1]
        versions = [{"v": r["val"], "s": [r["accn"]], "p": r["accn"], "filed": r["filed"], "t": tag} for r in rs]
        # link to the filing that first reported the value now shown
        first_same = next(x for x in versions if x["v"] == last["val"])
        f = {"v": last["val"], "s": [last["accn"]], "p": first_same["p"], "t": tag,
             "filed": last["filed"], "_alts": versions}
        if versions[0]["v"] != last["val"]:
            f["o"], f["os"] = versions[0]["v"], versions[0]["p"]
        out[k] = f
    return out


def tag_maps(facts: dict, tags: list[str], unit: str, instant: bool) -> list[tuple[str, dict]]:
    return [(t, m) for t in tags if (m := tag_map(facts, t, unit, instant))]


def merge(maps: list[tuple[str, dict]]) -> dict:
    """Per period, the first tag (priority order) that has a value. `_all` keeps every
    version under every tag (used only to explain recast years)."""
    out: dict = {}
    allv: dict = defaultdict(list)
    for _, m in maps:
        for k, f in m.items():
            out.setdefault(k, f)
            allv[k].extend(f.get("_alts", [f]))
    for k, f in out.items():
        out[k] = {**f, "_all": allv[k]}
    return out


def _newest(parts: list[dict]) -> str:
    return max(parts, key=lambda x: x["filed"])["p"]


def _combine(parts: list[dict], note: str) -> dict:
    f = {"v": sum(p["v"] for p in parts), "s": sorted({a for p in parts for a in p["s"]} | {p["p"] for p in parts}),
         "p": _newest(parts), "t": " + ".join(p["t"] for p in parts),
         "filed": max(p["filed"] for p in parts)}
    if note:
        f["c"] = note
    return f


def _sub(a: dict, b: dict, note: str) -> dict:
    return {"v": a["v"] - b["v"], "s": sorted(set(a["s"]) | set(b["s"]) | {a["p"], b["p"]}), "p": _newest([a, b]),
            "t": a["t"], "filed": max(a["filed"], b["filed"]), "c": note}


def pick_versions(cur: dict, prev: dict) -> tuple[dict, dict, str]:
    """Choose versions of a longer total (`cur`) and the shorter total (`prev`) that were
    reported on the same basis, so a later recast of either never lands in the result.
    Rule: take the first `cur` version filed on/after the latest `prev`; if none exists
    (prev was re-filed later), pair the latest `cur` with the `prev` version filed before it."""
    cv = cur.get("_alts") or [cur]
    pv = prev.get("_alts") or [prev]
    p = pv[-1]
    later = [c for c in cv if c["filed"] >= p["filed"]]
    note = ""
    if later:
        c = later[0]
    else:
        c = cv[-1]
        before = [x for x in pv if x["filed"] <= c["filed"]]
        if before:
            p = before[-1]
    if c["v"] != cv[-1]["v"]:
        note = " (uses the total as first reported, on the same basis as the earlier figure; it was later revised)"
    elif p["v"] != pv[-1]["v"]:
        note = " (uses the earlier figure as first reported, on the same basis as the total; it was later revised)"
    return c, p, note


# --- Composite metrics -------------------------------------------------------------------
def _capex_maps(facts: dict) -> list[tuple[str, dict]]:
    """Capital expenditures. Software purchases are added only where the company tags them
    separately; periods built from different tag sets are never subtracted from each other."""
    ppe = tag_map(facts, "PaymentsToAcquirePropertyPlantAndEquipment", "USD", False)
    sw = [tag_map(facts, t, "USD", False) for t in ("PaymentsForSoftware", "PaymentsToDevelopSoftware")]
    comp = {}
    for k, f in ppe.items():
        extra = [m[k] for m in sw if k in m]
        comp[k] = _combine([f] + extra, "Calculated: sum of property/equipment and software purchases") if extra else f
    out = [("ppe", comp)] if comp else []
    prod = tag_map(facts, "PaymentsToAcquireProductiveAssets", "USD", False)
    if prod:
        out.append(("PaymentsToAcquireProductiveAssets", prod))
    return out


DA_TAGS = ["DepreciationDepletionAndAmortization", "DepreciationAndAmortization", "DepreciationAmortizationAndAccretionNet"]


def _da_maps(facts: dict) -> list[tuple[str, dict]]:
    """Depreciation and amortization: per period the LARGEST of the tags that include amortization (companies sometimes
    use one tag for a partial footnote line and another for the full cash-flow line). A tag for depreciation only is
    not used, so EBITDA is never understated by leaving out amortization; such companies show "Not reported"."""
    maps = [tag_map(facts, t, "USD", False) for t in DA_TAGS]
    comp: dict = {}
    for m in maps:
        for k, f in m.items():
            if k not in comp or f["v"] > comp[k]["v"]:
                comp[k] = f
    return [("da", comp)] if comp else []


def _sbc_maps(facts: dict) -> list[tuple[str, dict]]:
    """Stock-based pay from the cash-flow statement (ShareBasedCompensation). The income-statement expense tag is used
    only for a company that never reports the cash-flow line, so quarters are never mixed from the two definitions."""
    cf = tag_map(facts, "ShareBasedCompensation", "USD", False)
    if cf:
        return [("ShareBasedCompensation", cf)]
    alt = tag_map(facts, "AllocatedShareBasedCompensationExpense", "USD", False)
    return [("AllocatedShareBasedCompensationExpense", alt)] if alt else []


def _debt_map(facts: dict) -> dict:
    """Total debt (borrowings only, leases excluded), per balance-sheet date."""
    def m(tag):
        return tag_map(facts, tag, "USD", True)

    combined = m("DebtLongtermAndShorttermCombinedAmount")
    lt_total, lt_nc, lt_cur = m("LongTermDebt"), m("LongTermDebtNoncurrent"), m("LongTermDebtCurrent")
    debt_cur, st = m("DebtCurrent"), m("ShortTermBorrowings")
    cl_nc, cl_cur = m("LongTermDebtAndCapitalLeaseObligations"), m("LongTermDebtAndCapitalLeaseObligationsCurrent")
    conv, conv_cur = m("ConvertibleNotesPayable"), m("ConvertibleNotesPayableCurrent")

    dates = set().union(combined, lt_total, lt_nc, cl_nc, conv, st, debt_cur)
    out = {}
    for dt in dates:
        if dt in combined:
            out[dt] = combined[dt]
            continue
        if dt in lt_total:
            parts = [lt_total[dt]]
        elif dt in lt_nc:
            parts = [lt_nc[dt]] + [x for x in (lt_cur.get(dt) or debt_cur.get(dt),) if x]
        elif dt in cl_nc:
            parts = [cl_nc[dt]] + ([cl_cur[dt]] if dt in cl_cur else [])
        elif dt in conv:
            parts = [conv[dt]] + ([conv_cur[dt]] if dt in conv_cur else [])
        else:
            parts = [debt_cur[dt]] if dt in debt_cur else []
        if dt in st:
            parts.append(st[dt])
        if not parts:
            continue
        out[dt] = parts[0] if len(parts) == 1 else _combine(parts, "Calculated: sum of the debt lines on the balance sheet")
    return out


# --- Fiscal calendar ------------------------------------------------------------------
def fiscal_calendar(duration_maps: list[dict]) -> list[dict]:
    annual = Counter()
    for mp in duration_maps:
        for (start, end) in mp:
            if period_class(start, end) == "FY":
                annual[(start, end)] += 1
    by_end: dict = {}
    for (start, end), n in annual.items():
        if end not in by_end or n > by_end[end][1]:
            by_end[end] = (start, n)
    years = []
    for end in sorted(by_end):
        start = by_end[end][0]
        if years and d(start) <= d(years[-1]["end"]) - timedelta(days=10):
            continue  # skip overlapping (e.g. odd transition periods)
        years.append({"fy": fiscal_year_label(d(end)), "start": start, "end": end})
    if not years:
        # No annual report in the data yet (e.g. a company that listed recently): the year-to-date periods in its
        # quarterly reports start on the first day of its fiscal year.
        starts = Counter()
        for mp in duration_maps:
            for (start, end) in mp:
                if period_class(start, end) in ("H1", "9M"):
                    starts[start] += 1
        for start in sorted(starts):
            if years and d(start) <= d(years[-1]["end"]):
                continue
            end = d(start) + timedelta(days=364)
            years.append({"fy": fiscal_year_label(end), "start": start, "end": end.isoformat()})
        latest = max((e for mp in duration_maps for (_, e) in mp), default=None)
        for y in years:
            if latest and y["end"] > latest:
                y["inProgress"] = True  # the year is not complete: no full-year row
        return years
    if years:  # add the fiscal year in progress
        last = years[-1]
        start = d(last["end"]) + timedelta(days=1)
        end = start + (d(last["end"]) - d(last["start"]))
        years.append({"fy": fiscal_year_label(end), "start": start.isoformat(),
                      "end": end.isoformat(), "inProgress": True})
    return years


def _locate(end: date, years: list[dict]):
    for y in years:
        ys, ye = d(y["start"]), d(y["end"])
        if ys <= end <= ye + timedelta(days=7):
            q = round((end - ys).days / 91.3)
            return y, min(max(q, 1), 4)
    return None


def build_periods(years: list[dict], duration_maps: list[dict]) -> list[dict]:
    """Quarter list (fy, q, start, end) using reported quarter dates."""
    ends: dict = defaultdict(Counter)
    starts: dict = defaultdict(Counter)
    for mp in duration_maps:
        for (start, end) in mp:
            cls = period_class(start, end)
            loc = _locate(d(end), years) if cls else None
            if not loc:
                continue
            y, q = loc
            expected = {"Q": None, "H1": 2, "9M": 3, "FY": 4}[cls]
            if expected and expected != q:
                continue
            if cls != "Q" and abs((d(start) - d(y["start"])).days) > 7:
                continue  # a year-to-date period must start at the fiscal-year start
            ends[(y["fy"], q)][end] += 1
            if cls == "Q":
                starts[(y["fy"], q)][start] += 1
    periods = []
    for y in years:
        prev_end = d(y["start"]) - timedelta(days=1)
        for q in range(1, 5):
            c = ends.get((y["fy"], q))
            if not c:
                prev_end = None  # gap: the next quarter's start must come from its own data
                continue
            end = c.most_common(1)[0][0]
            if starts.get((y["fy"], q)):
                start = starts[(y["fy"], q)].most_common(1)[0][0]
            elif prev_end is not None:
                start = (prev_end + timedelta(days=1)).isoformat()
            else:
                start = None
            periods.append({"fy": y["fy"], "q": q, "start": start, "end": end, "label": f"Q{q} FY{y['fy']}"})
            prev_end = d(end)
    return periods


# --- Value lookup -----------------------------------------------------------------
def _index(mp: dict) -> dict:
    idx = {}
    for (start, end), f in mp.items():
        cls = period_class(start, end)
        if cls:
            idx.setdefault((end, cls), f)
    return idx


YTD = {1: "Q", 2: "H1", 3: "9M", 4: "FY"}
RESTATED_NOTE = ("Not shown: this quarter would have to be calculated from figures the company later re-stated "
                 "(for example after a spin-off), so the result would not be reliable.")
SHARE_INSTANTS = {"sharesOutstanding", "sharesIssued", "treasuryShares"}
WHAT = {2: "first-half total − Q1", 3: "nine-month total − first-half total",
        4: "full-year total − nine-month total"}


def quarter_value(merged_idx: dict, tag_idx: list[tuple[str, dict]], pkey: dict,
                  fy: int, q: int, additive: bool) -> dict | None:
    p = pkey.get((fy, q))
    if not p:
        return None
    direct = merged_idx.get((p["end"], "Q"))
    if direct:
        return direct
    if not additive or q == 1:
        return None
    prev_p = pkey.get((fy, q - 1))
    # Derive only from figures reported under the SAME tag (same definition).
    for tag, idx in tag_idx:
        cur = idx.get((p["end"], YTD[q]))
        if not cur:
            continue
        prev = idx.get((prev_p["end"], YTD[q - 1])) if prev_p else None
        if prev and prev["t"] != cur["t"]:
            continue  # e.g. property/equipment + software vs property/equipment only
        if prev:
            c, pv, extra = pick_versions(cur, prev)
            return _sub(c, pv, f"Calculated: {WHAT[q]}{extra}")
        # fallback: year-to-date total − the earlier quarters (all on the same tag)
        earlier = [quarter_value(merged_idx, tag_idx, pkey, fy, k, True) for k in range(1, q)]
        if all(earlier) and all(e["t"] == cur["t"] for e in earlier):
            word = "full-year" if q == 4 else "year-to-date"
            return _sub(cur, _combine(earlier, ""), f"Calculated: {word} total − earlier quarters")
    return None


def _fix_outstanding(inst: dict) -> None:
    """Some companies tag the same number as shares 'issued' and 'outstanding' while also
    holding treasury shares (bought back, not cancelled). Then outstanding = issued − treasury
    (Calculated). Companies whose issued and outstanding figures differ are left as reported."""
    out, iss, trs = inst["sharesOutstanding"], inst["sharesIssued"], inst["treasuryShares"]
    for dt, f in list(out.items()):
        i, t = iss.get(dt), trs.get(dt)
        if i and t and t["v"] > 0 and i["v"] == f["v"]:
            out[dt] = _sub(i, t, "Calculated: shares issued − treasury shares (the filing's 'issued and "
                                 "outstanding' figure includes shares the company bought back and holds)")
            out[dt]["t"] = f["t"]


# --- Main entry -------------------------------------------------------------------
def extract(facts: dict) -> dict:
    dur_tags = {k: tag_maps(facts, tags, "USD", False) for k, tags in ADDITIVE.items()}
    dur_tags["capex"] = _capex_maps(facts)
    dur_tags["da"] = _da_maps(facts)
    dur_tags["sbc"] = _sbc_maps(facts)
    non_tags = {k: tag_maps(facts, tags, unit, False) for k, (tags, unit) in NON_ADDITIVE.items()}
    dur = {k: merge(v) for k, v in dur_tags.items()}
    nonadd = {k: merge(v) for k, v in non_tags.items()}
    inst = {k: merge(tag_maps(facts, tags, "shares" if k in SHARE_INSTANTS else "USD", True))
            for k, tags in INSTANT.items()}
    inst["totalDebt"] = _debt_map(facts)
    _fix_outstanding(inst)

    core = [dur["revenue"], dur["netIncome"], dur["ocf"]]
    years = fiscal_calendar(core)
    periods = build_periods(years, core)
    pkey = {(p["fy"], p["q"]): p for p in periods}

    idx = {k: _index(mp) for k, mp in {**dur, **nonadd}.items()}
    tidx = {k: [(t, _index(m)) for t, m in v] for k, v in {**dur_tags, **non_tags}.items()}

    def inst_at(metric: str, end: str):
        mp = inst[metric]
        if end in mp:
            return mp[end]
        e = d(end)
        for delta in (1, -1, 2, -2, 3, -3):
            k = (e + timedelta(days=delta)).isoformat()
            if k in mp:
                return mp[k]
        return None

    quarterly = []
    for p in periods:
        vals = {}
        for k in dur:
            f = quarter_value(idx[k], tidx[k], pkey, p["fy"], p["q"], True)
            if f:
                vals[k] = f
        for k in nonadd:
            f = quarter_value(idx[k], tidx[k], pkey, p["fy"], p["q"], False)
            if f:
                vals[k] = f
        for k in inst:
            f = inst_at(k, p["end"])
            if f:
                vals[k] = f
        quarterly.append({**p, "values": vals})

    annual = []
    for y in years:
        if y.get("inProgress"):
            continue
        vals = {}
        for k in {**dur, **nonadd}:
            f = idx[k].get((y["end"], "FY"))
            if f:
                vals[k] = f
        for k in inst:
            f = inst_at(k, y["end"])
            if f:
                vals[k] = f
        annual.append({"fy": y["fy"], "start": y["start"], "end": y["end"],
                       "label": f"FY{y['fy']}", "values": vals})

    # Where the four quarters add up to another filed version of the full-year figure
    # (e.g. the year was later recast for a new accounting standard), say so.
    qby = defaultdict(dict)
    for r in quarterly:
        qby[r["fy"]][r["q"]] = r
    for a in annual:
        qs = qby.get(a["fy"], {})
        if len(qs) != 4:
            continue
        for k in dur:
            f = a["values"].get(k)
            if not f or not all(k in qs[i]["values"] for i in range(1, 5)):
                continue
            total = sum(qs[i]["values"][k]["v"] for i in range(1, 5))
            if abs(total - f["v"]) <= max(1.0, abs(f["v"]) * 0.005):
                continue
            match = next((c for c in f.get("_all", [])
                          if abs(total - c["v"]) <= max(1.0, abs(c["v"]) * 0.005)), None)
            if match:
                where = ("a different line in the same filing" if match["p"] in f["s"] or match["p"] == f.get("p")
                         else "a newer filing that revised or re-presented it")
                f["qnote"] = (f"The four quarters of this year add up to {match['v']:,}, the figure reported "
                              f"in filing {match['p']} (XBRL tag {match['t']}). The full-year figure shown "
                              f"comes from {where}.")
                f["qmatch"] = True
                continue
            # The quarters do not add up to any filed version of the year: the company re-stated part of its
            # history (e.g. after a spin-off). A quarter this site CALCULATED from mixed versions would be
            # wrong, so it is not shown. Quarters the company filed itself are kept, with a note.
            calc = [i for i in range(1, 5) if qs[i]["values"][k].get("c")]
            if calc:
                for i in calc:
                    qs[i]["values"].pop(k)
                    qs[i].setdefault("dropped", {})[k] = RESTATED_NOTE
            else:
                f["qnote"] = (f"The four quarters as filed add up to {total:,}. The full-year figure shown differs "
                              "because a later filing re-stated it (for example after a spin-off or an accounting change).")
                f["qmatch"] = True

    # Gross profit above revenue is impossible: either a quarter calculated from mixed versions (not shown), or
    # the two tagged lines use different definitions (e.g. revenue tagged for one part of the business only),
    # in which case gross profit is not shown for that period.
    for r in quarterly + annual:
        v = r["values"]
        if "grossProfit" in v and "revenue" in v and v["grossProfit"]["v"] > v["revenue"]["v"]:
            calc = [k for k in ("grossProfit", "revenue") if v[k].get("c")]
            for k in calc or ["grossProfit"]:
                v.pop(k)
                r.setdefault("dropped", {})[k] = RESTATED_NOTE if calc else (
                    "Not shown: gross profit as tagged in the filing is larger than revenue as tagged, so the two "
                    "lines do not use the same definition for this period.")

    # 12-month totals from year-to-date figures (used when a quarter is missing, e.g. a flow only
    # tagged in some quarters): last full year − last year's year-to-date + this year's year-to-date,
    # all under the same tag.
    ttm_ytd = {}
    if periods:
        lp = periods[-1]
        prev_p = pkey.get((lp["fy"] - 1, lp["q"]))
        prev_year = next((y for y in years if y["fy"] == lp["fy"] - 1 and not y.get("inProgress")), None)
        for k, tags in tidx.items():
            if k not in dur:
                continue
            for tag, ix in tags:
                if lp["q"] == 4:
                    fy = ix.get((lp["end"], "FY"))
                    if fy:
                        ttm_ytd[k] = {**fy, "c": f"Full fiscal year FY{lp['fy']}"}
                        break
                    continue
                cur = ix.get((lp["end"], YTD[lp["q"]]))
                old = ix.get((prev_p["end"], YTD[lp["q"]])) if prev_p else None
                fyp = ix.get((prev_year["end"], "FY")) if prev_year else None
                if cur and old and fyp:
                    v = fyp["v"] - old["v"] + cur["v"]
                    ttm_ytd[k] = {"v": v, "s": sorted(set(cur["s"]) | set(old["s"]) | set(fyp["s"])),
                                  "p": cur.get("p", cur["s"][-1]), "t": tag, "filed": cur["filed"],
                                  "c": f"Calculated: FY{lp['fy'] - 1} total − its first {lp['q']} quarter(s) "
                                       f"+ the first {lp['q']} quarter(s) of FY{lp['fy']} (12 months to {lp['label']})"}
                    break

    # Year-to-date figures for the current fiscal year, as reported (no calculation needed)
    ytd_now = {}
    if periods:
        lp = periods[-1]
        for k in dur:
            for tag, ix in tidx.get(k, []):
                f = ix.get((lp["end"], YTD[lp["q"]]))
                if f:
                    ytd_now[k] = {**f, "q": lp["q"], "fy": lp["fy"]}
                    break

    cover = []
    for key, f in sorted(tag_map(facts, "EntityCommonStockSharesOutstanding", "shares", True).items()):
        cover.append({"date": key, "v": f["v"], "s": f["s"], "p": f["p"], "filed": f["filed"]})

    lengths = {(d(y["end"]) - d(y["start"])).days + 1 for y in years if not y.get("inProgress")}
    return {"years": years, "annual": annual, "quarterly": quarterly, "coverShares": cover, "ttmYtd": ttm_ytd, "ytdNow": ytd_now,
            "weeks5253": bool(lengths & {364, 371}) and len(lengths) > 1}
