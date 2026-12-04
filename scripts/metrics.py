"""Derived figures (all labelled Calculated): free cash flow, net debt, margins, ratios,
growth %, trailing-twelve-month (TTM) totals, and the comparison summary."""
from __future__ import annotations

ADDITIVE_KEYS = ["revenue", "grossProfit", "operatingIncome", "pretaxIncome", "incomeTax", "netIncome",
                 "netInterestIncome", "noninterestIncome", "ocf", "capex", "fcf",
                 "acquisitions", "buybacks", "debtIssued", "debtRepaid", "dividends", "restructuring", "da", "sbc"]
GROWTH_KEYS = ADDITIVE_KEYS + ["epsDiluted", "dilutedShares", "cash", "totalDebt", "equity",
                               "sharesOutstanding", "deposits", "loansHeldForSale", "loansHeldForInvestment"]


def _src(*facts):
    """All filings a figure relies on: latest versions and the linked (first-reporting) ones."""
    return sorted({a for f in facts for a in f["s"]} | {f["p"] for f in facts if f.get("p")})


def _calc(v, note, *facts, unit=None):
    newest = max(facts, key=lambda f: (f["filed"], f.get("p") or f["s"][-1]))
    out = {"v": v, "s": _src(*facts), "p": newest.get("p", newest["s"][-1]), "c": note,
           "filed": newest["filed"]}
    if unit:
        out["u"] = unit
    return out


def add_derived(row: dict) -> None:
    v = row["values"]
    if "ocf" in v and "capex" in v:
        v["fcf"] = _calc(v["ocf"]["v"] - v["capex"]["v"],
                         "Calculated: operating cash flow − capital expenditures", v["ocf"], v["capex"])
    if "totalDebt" in v and "cash" in v:
        v["netDebt"] = _calc(v["totalDebt"]["v"] - v["cash"]["v"],
                             "Calculated: total debt − cash and cash equivalents", v["totalDebt"], v["cash"])
    rev = v.get("revenue")
    if rev and rev["v"] > 0:
        for key, num in (("grossMargin", "grossProfit"), ("operatingMargin", "operatingIncome"),
                         ("netMargin", "netIncome")):
            if num in v:
                v[key] = _calc(v[num]["v"] / rev["v"],
                               f"Calculated: {num_label(num)} ÷ revenue", v[num], rev, unit="ratio")
    if rev and rev["v"] > 0 and "sbc" in v:
        v["sbcShare"] = _calc(v["sbc"]["v"] / rev["v"], "Calculated: stock-based pay ÷ revenue", v["sbc"], rev, unit="ratio")
    if "totalDebt" in v and "equity" in v and v["equity"]["v"] > 0:
        v["debtToEquity"] = _calc(v["totalDebt"]["v"] / v["equity"]["v"],
                                  "Calculated: total debt ÷ shareholders' equity",
                                  v["totalDebt"], v["equity"], unit="x")


def num_label(key: str) -> str:
    return {"grossProfit": "gross profit", "operatingIncome": "operating income",
            "netIncome": "net income"}[key]


MAX_PCT = 5.0  # beyond ±500% a percentage stops being informative; show the two figures


def pct_change(cur: float, prior: float) -> float | None:
    """% change only when both figures are zero-or-positive and the earlier one is above zero,
    and the change is within ±500%. Otherwise (a loss, a swing from positive to negative,
    a tiny base) a percentage misleads, so the site shows "from X" with both figures."""
    if prior is None or cur is None or prior <= 0 or cur < 0:
        return None
    ch = (cur - prior) / prior
    return ch if abs(ch) <= MAX_PCT else None


def add_growth(rows: list[dict], quarterly: bool) -> None:
    by_key = {(r["fy"], r.get("q")): r for r in rows}
    for i, r in enumerate(rows):
        g = {}
        if quarterly:
            yoy_row = by_key.get((r["fy"] - 1, r["q"]))
            prev_q = (r["fy"], r["q"] - 1) if r["q"] > 1 else (r["fy"] - 1, 4)
            qoq_row = by_key.get(prev_q)
        else:
            yoy_row = by_key.get((r["fy"] - 1, None))
            qoq_row = None
        for k in GROWTH_KEYS:
            cur = r["values"].get(k)
            if not cur:
                continue
            entry = {}
            if yoy_row and k in yoy_row["values"]:
                entry["yoyFrom"] = yoy_row["values"][k]["v"]
                entry["yoy"] = pct_change(cur["v"], entry["yoyFrom"])
                entry["yoyLabel"] = yoy_row["label"]
                entry["yoyP"] = yoy_row["values"][k].get("p")
            if qoq_row and k in qoq_row["values"]:
                entry["qoqFrom"] = qoq_row["values"][k]["v"]
                entry["qoq"] = pct_change(cur["v"], entry["qoqFrom"])
                entry["qoqLabel"] = qoq_row["label"]
                entry["qoqP"] = qoq_row["values"][k].get("p")
            if entry:
                g[k] = entry
        r["growth"] = g


def add_ttm(quarters: list[dict]) -> None:
    """Trailing twelve months = sum of the last 4 consecutive quarters (Calculated)."""
    for i, r in enumerate(quarters):
        r["ttm"] = {}
        if i < 3:
            continue
        window = quarters[i - 3:i + 1]
        # must be 4 consecutive quarters
        seq = [(w["fy"] * 4 + w["q"]) for w in window]
        if seq != list(range(seq[0], seq[0] + 4)):
            continue
        for k in ADDITIVE_KEYS:
            if all(k in w["values"] for w in window):
                facts = [w["values"][k] for w in window]
                r["ttm"][k] = _calc(sum(f["v"] for f in facts),
                                    f"Calculated: sum of {window[0]['label']} to {window[-1]['label']}", *facts)
        # TTM return on equity: TTM net income ÷ average of equity now and 4 quarters earlier
        ni = r["ttm"].get("netIncome")
        eq_now = r["values"].get("equity")
        eq_then = quarters[i - 4]["values"].get("equity") if i >= 4 and \
            quarters[i - 4]["fy"] * 4 + quarters[i - 4]["q"] == seq[0] - 1 else None
        if ni and eq_now and eq_then and (eq_now["v"] + eq_then["v"]) > 0:
            avg = (eq_now["v"] + eq_then["v"]) / 2
            r["ttm"]["roe"] = _calc(ni["v"] / avg,
                                    "Calculated: trailing-12-month net income ÷ average shareholders' equity "
                                    f"({quarters[i - 4]['label']} and {r['label']})",
                                    ni, eq_now, eq_then, unit="ratio")


def add_annual_roe(years: list[dict]) -> None:
    for prev, cur in zip(years, years[1:]):
        if cur["fy"] != prev["fy"] + 1:
            continue
        v = cur["values"]
        if "netIncome" in v and "equity" in v and "equity" in prev["values"]:
            avg = (v["equity"]["v"] + prev["values"]["equity"]["v"]) / 2
            if avg > 0:
                v["roe"] = _calc(v["netIncome"]["v"] / avg,
                                 "Calculated: net income ÷ average shareholders' equity (start and end of year)",
                                 v["netIncome"], v["equity"], prev["values"]["equity"], unit="ratio")


def add_annual_roic(years: list[dict]) -> None:
    """Return on invested capital per fiscal year (Calculated): operating income after the company's own tax rate,
    ÷ the average of invested capital (shareholders' equity + total debt − cash) at the start and end of the year.
    The tax rate is income tax ÷ income before taxes, kept between 0% and 50%; 0% when there was no taxable profit.
    Not calculated without the tax figures, or when invested capital is zero or below."""
    never_debt = not any("totalDebt" in y["values"] for y in years)
    for prev, cur in zip(years, years[1:]):
        if cur["fy"] != prev["fy"] + 1:
            continue
        v, pv = cur["values"], prev["values"]
        oi, tax, pre = v.get("operatingIncome"), v.get("incomeTax"), v.get("pretaxIncome")
        if not oi or not tax or not pre:
            continue
        raw = tax["v"] / pre["v"] if pre["v"] > 0 else None
        rate = 0.0 if raw is None or oi["v"] <= 0 else min(max(raw, 0.0), 0.5)
        rate_note = ("no tax used: operating loss" if oi["v"] <= 0 else "no tax used: no taxable profit" if raw is None
                     else "no tax used: the company had a tax benefit" if raw < 0
                     else f"tax rate capped at 50% (the company's own was {raw * 100:.0f}%)" if raw > 0.5
                     else f"the company's own tax rate {rate * 100:.0f}%")

        def invested(x):
            if "equity" not in x or "cash" not in x or ("totalDebt" not in x and not never_debt):
                return None
            return x["equity"]["v"] + (x["totalDebt"]["v"] if "totalDebt" in x else 0.0) - x["cash"]["v"]
        a, b = invested(v), invested(pv)
        if a is None or b is None or a <= 0 or b <= 0 or v["equity"]["v"] <= 0 or pv["equity"]["v"] <= 0:
            continue  # invested capital (or equity) zero or below at either date: an average would not mean much
        facts = [f for f in (oi, tax, pre, v["equity"], v["cash"], pv["equity"], pv["cash"], v.get("totalDebt"), pv.get("totalDebt")) if f]
        v["roic"] = _calc(oi["v"] * (1 - rate) / ((a + b) / 2),
                          f"Calculated: operating income × (1 − tax rate; {rate_note}) ÷ average invested capital "
                          "(shareholders' equity + total debt − cash and cash equivalents, start and end of year)"
                          + ("; no total-debt line reported: counted as 0" if never_debt else ""), *facts, unit="ratio")


def add_cagr(years: list[dict]) -> None:
    """Compound annual revenue growth over 3 and 5 years (Calculated). Only when both
    end-points are reported, positive, and the years are consecutive fiscal years."""
    by_fy = {y["fy"]: y for y in years}
    for y in years:
        rev = y["values"].get("revenue")
        for n in (3, 5):
            base = by_fy.get(y["fy"] - n, {}).get("values", {}).get("revenue")
            if rev and base and rev["v"] > 0 and base["v"] > 0:
                y["values"][f"revenueCagr{n}"] = _calc(
                    (rev["v"] / base["v"]) ** (1 / n) - 1,
                    f"Calculated: compound annual growth of revenue from FY{y['fy'] - n} to FY{y['fy']}",
                    rev, base, unit="ratio")


def enrich(fin: dict) -> dict:
    for r in fin["annual"] + fin["quarterly"]:
        add_derived(r)
    add_annual_roe(fin["annual"])
    add_annual_roic(fin["annual"])
    add_cagr(fin["annual"])
    add_growth(fin["annual"], quarterly=False)
    add_growth(fin["quarterly"], quarterly=True)
    add_ttm(fin["quarterly"])
    return fin


def summary(fin: dict) -> dict:
    """Latest-quarter snapshot used by the watchlist comparison table."""
    qs = [q for q in fin["quarterly"] if "revenue" in q["values"] or "netIncome" in q["values"]]
    if not qs:
        return {}
    last = qs[-1]
    v, g, t = last["values"], last.get("growth", {}), last.get("ttm", {})

    def val(src, k):
        return src[k] if k in src else None

    shares_yoy = None
    if "dilutedShares" in g:
        shares_yoy = {"v": g["dilutedShares"].get("yoy"), "from": g["dilutedShares"].get("yoyFrom"),
                      "to": v["dilutedShares"]["v"], "fromLabel": g["dilutedShares"].get("yoyLabel"),
                      "fromP": g["dilutedShares"].get("yoyP"), "toP": v["dilutedShares"].get("p")}
    return {
        "period": last["label"], "start": last["start"], "end": last["end"],
        "revenue": val(v, "revenue"), "revenueYoy": g.get("revenue", {}).get("yoy"),
        "revenueYoyFrom": g.get("revenue", {}).get("yoyFrom"),
        "netIncome": val(v, "netIncome"), "pretaxIncome": val(v, "pretaxIncome"), "incomeTax": val(v, "incomeTax"),
        "ttmPretaxIncome": val(t, "pretaxIncome"),
        "grossMargin": val(v, "grossMargin"), "operatingMargin": val(v, "operatingMargin"),
        "netMargin": val(v, "netMargin"),
        "ttmRevenue": val(t, "revenue"), "ttmNetIncome": val(t, "netIncome"), "ttmFcf": val(t, "fcf"),
        "ttmRoe": val(t, "roe"),
        "cash": val(v, "cash"), "totalDebt": val(v, "totalDebt"), "netDebt": val(v, "netDebt"),
        "debtToEquity": val(v, "debtToEquity"), "epsDiluted": val(v, "epsDiluted"),
        "dilutedSharesYoy": shares_yoy,
        "netInterestIncome": val(v, "netInterestIncome"), "noninterestIncome": val(v, "noninterestIncome"),
        "deposits": val(v, "deposits"), "depositsYoy": g.get("deposits", {}).get("yoy"),
        "loansHeldForSale": val(v, "loansHeldForSale"), "loansHeldForInvestment": val(v, "loansHeldForInvestment"),
    }


def annual_summary(fin: dict) -> dict:
    """Latest full fiscal year snapshot for the annual comparison table."""
    if not fin["annual"]:
        return {}
    a = fin["annual"][-1]
    v, g = a["values"], a.get("growth", {})
    keys = ["revenue", "revenueCagr3", "revenueCagr5", "grossMargin", "operatingMargin", "netMargin",
            "pretaxIncome", "netIncome", "epsDiluted", "fcf", "roe"]
    out = {"period": a["label"], "start": a["start"], "end": a["end"],
           "revenueYoy": g.get("revenue", {}).get("yoy"), "revenueYoyFrom": g.get("revenue", {}).get("yoyFrom")}
    for k in keys:
        out[k] = v.get(k)
    return out
