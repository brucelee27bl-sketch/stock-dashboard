"""Valuation facts.

1. Public, from the SEC only: every 10-K cover states the market value of the shares held by the public
   (not by insiders / affiliates) on the last business day of the second fiscal quarter
   (XBRL tag dei:EntityPublicFloat). Compared with the company's own revenue, profit and free cash flow
   over the 12 months to that date (Calculated). Once a year; lower than the full market value.
2. Inputs for the private live view: the page itself fetches a current price from Finnhub with the user's
   own key (kept in the user's browser only) and calculates the measures on screen. Nothing priced is
   stored or published here.

Checks (the XBRL data on the cover is sometimes wrong):
 - the date must be the end of the company's second fiscal quarter; if the tagged date does not fit the
   10-K's fiscal year, the second-quarter end from the company's own 10-Q is used and a note says so;
 - a value more than 20x away from the neighbouring years is treated as a data-entry error and not shown.
"""
from __future__ import annotations

from datetime import date, timedelta
from statistics import median

JUMP = 20.0
IN_LINE = 0.15   # "in line with" = within ±15% of the average
# (key, name, kind, formula) — every ratio uses the public float, the company's own market value figure
RATIOS = [("pe", "P/E", "x", "public float ÷ net income of the 12 months to that date"),
          ("pfcf", "P/FCF", "x", "public float ÷ free cash flow of the 12 months to that date"),
          ("fcfYield", "FCF yield", "pct", "free cash flow of the 12 months to that date ÷ public float"),
          ("evEbitda", "EV/EBITDA", "x", "(public float + total debt − cash) ÷ (operating income + depreciation and "
                                          "amortization) of the 12 months to that date"),
          ("pb", "P/B", "x", "public float ÷ shareholders' equity at the quarter end")]
BANK_RATIOS = ("pe", "pb")   # free cash flow and EBITDA say little about lenders


def _d(s: str) -> date:
    return date.fromisoformat(s)


def _report_dates(subs: dict) -> dict:
    r = subs.get("filings", {}).get("recent", {})
    return {a: d for a, d in zip(r.get("accessionNumber", []), r.get("reportDate", [])) if d}


def float_history(facts: dict, fin: dict, subs: dict) -> tuple[list[dict], list[str]]:
    rows = facts.get("facts", {}).get("dei", {}).get("EntityPublicFloat", {}).get("units", {}).get("USD", [])
    rd = _report_dates(subs)
    annual_ends = sorted(_d(a["end"]) for a in fin.get("annual", []) if a.get("end"))
    q2_ends = sorted(_d(q["end"]) for q in fin.get("quarterly", []) if q.get("q") == 2 and q.get("end"))
    notes: list[str] = []
    by_fy_end: dict = {}
    for x in rows:
        if not str(x.get("form", "")).startswith("10-K") or not x.get("val"):
            continue
        tagged = _d(x["end"])
        fy_end = _d(rd[x["accn"]]) if x["accn"] in rd else None
        if fy_end is None:  # older filing outside the recent list: the fiscal year that ended shortly before it was filed
            filed = _d(x["filed"])
            fy_end = next((e for e in reversed(annual_ends) if 0 <= (filed - e).days <= 130), None)
        if fy_end is None:
            continue
        expected = next((e for e in q2_ends if 120 <= (fy_end - e).days <= 240), None)
        when, note = tagged, None
        if not 120 <= (fy_end - tagged).days <= 240:
            # only the known copy error is corrected: last year's date left on this year's figure
            if expected is None or not 350 <= (expected - tagged).days <= 380:
                notes.append(f"A cover figure dated {tagged.isoformat()} ({x['form']} filed {x['filed']}) is not shown: "
                             "its date does not fit the filing's fiscal year.")
                continue
            when = expected
            while when.weekday() >= 5:  # the cover figure is for the last business day of the quarter
                when -= timedelta(days=1)
            note = (f"The filing's data dates this figure {tagged.isoformat()}, which does not fit its fiscal year; "
                    f"shown at the last weekday of the company's second fiscal quarter ({when.isoformat()}), "
                    "the day the 10-K cover figure refers to.")
        by_fy_end.setdefault(fy_end.isoformat(), []).append(
            {"date": when.isoformat(), "fyEnd": fy_end.isoformat(), "v": float(x["val"]), "p": x["accn"],
             "form": x["form"], "filed": x["filed"], "dateNote": note})
    # per fiscal year: the latest filed figure first (an amendment replaces the original) ...
    cands = {k: sorted(c, key=lambda h: h["filed"], reverse=True) for k, c in by_fy_end.items()}
    hist = sorted((c[0] for c in cands.values()), key=lambda h: h["date"])

    # scale check against the neighbouring years
    def far(a, b):
        return max(a, b) / max(min(a, b), 1) > JUMP

    v = [h["v"] for h in hist]
    keep = []
    for i, h in enumerate(hist):
        # the odd one out: far from its neighbour(s), while those agree with the years next to them
        if 0 < i < len(v) - 1:
            odd = far(v[i], v[i - 1]) and far(v[i], v[i + 1]) and not far(v[i - 1], v[i + 1])
        elif len(v) >= 3:
            j, k = (1, 2) if i == 0 else (i - 1, i - 2)
            odd = far(v[i], v[j]) and not far(v[j], v[k])
        else:
            odd = False
        if odd:
            # ... unless it fails the scale check while an earlier filing for the same year fits its neighbours
            nb = [v[j] for j in (i - 1, i + 1) if 0 <= j < len(v)]
            alt = next((c for c in cands[h["fyEnd"]][1:] if not any(far(c["v"], n) for n in nb)), None)
            if alt:
                notes.append(f"For {h['date']}, the {h['form']} filed {h['filed']} gives a figure more than {JUMP:.0f} "
                             f"times the neighbouring years (a data-entry error); the {alt['form']} filed {alt['filed']} "
                             "figure is shown instead.")
                keep.append(alt)
                continue
            notes.append(f"The figure for {h['date']} ({h['form']} filed {h['filed']}) is not shown: it is more than "
                         f"{JUMP:.0f} times the neighbouring years, which points to a data-entry error in the filing's data.")
            continue
        keep.append(h)

    # the company's own 12-month figures to that date (Calculated: sum of 4 quarters)
    quarters = fin.get("quarterly", [])
    never_debt = not any(r.get("values", {}).get("totalDebt") for r in quarters + fin.get("annual", []))
    for h in keep:
        d = _d(h["date"])
        q = next((r for r in reversed(quarters) if r.get("end") and abs((_d(r["end"]) - d).days) <= 10), None)
        t = (q or {}).get("ttm", {})
        h["quarter"] = q["label"] if q else None
        for k in ("revenue", "netIncome", "fcf"):
            f = t.get(k)
            h[k] = {"v": f["v"], "c": f.get("c")} if f else None
        rev, ni, fcf = h["revenue"], h["netIncome"], h["fcf"]
        h["ps"] = h["v"] / rev["v"] if rev and rev["v"] > 0 else None
        h["pe"] = h["v"] / ni["v"] if ni and ni["v"] > 0 else None
        h["loss"] = bool(ni and ni["v"] < 0)
        h["noProfit"] = bool(ni and ni["v"] == 0)
        h["fcfYield"] = fcf["v"] / h["v"] if fcf else None
        h["pfcf"] = h["v"] / fcf["v"] if fcf and fcf["v"] > 0 else None
        v = (q or {}).get("values", {})
        eq, cash, debt = v.get("equity"), v.get("cash"), v.get("totalDebt")
        h["pb"] = h["v"] / eq["v"] if eq and eq["v"] > 0 else None
        oi, da = t.get("operatingIncome"), t.get("da")
        ebitda = oi["v"] + da["v"] if oi and da else None
        debt_v = debt["v"] if debt else (0.0 if never_debt else None)
        ev = h["v"] + debt_v - cash["v"] if cash and debt_v is not None else None
        h["ebitda"], h["ev"] = ebitda, ev
        h["evEbitda"] = ev / ebitda if ev is not None and ebitda and ebitda > 0 and ev > 0 else None
        # why a ratio is missing: "missing" = a figure is not in the SEC data for that date (e.g. a company listed
        # recently has no 12-month total yet); "notPositive" = the figure it divides by was zero or below
        base = {"pe": ni, "pfcf": fcf, "fcfYield": fcf, "pb": eq,
                "evEbitda": {"v": min(ebitda, ev)} if ebitda is not None and ev is not None else None}
        h["why"] = {k: "missing" if base[k] is None else "notPositive" for k in base if h[k] is None}
        if h["why"].get("evEbitda") == "notPositive":  # which side: earnings, or cash larger than float + debt
            h["why"]["evEbitda"] = "ebitdaNotPositive" if ebitda <= 0 else "evNotPositive"
        h["balance"] = {"equity": eq and eq["v"], "cash": cash and cash["v"], "debt": debt_v, "noDebtLine": never_debt,
                        "p": (eq or cash or {}).get("p")}
    return keep, notes


def compare(v: float | None, avg: float | None) -> str | None:
    """'below' / 'in line with' / 'above' — a plain comparison of two numbers (±15% counts as in line)."""
    if v is None or not avg or avg <= 0:
        return None
    r = v / avg - 1
    return "in line with" if abs(r) <= IN_LINE else "below" if r < 0 else "above"


def own_history(hist: list[dict], kind: str) -> dict:
    """For each ratio: the latest year's value and the usual level (median) and range of the 5 and 10 years before it
    (only years where the ratio is meaningful, e.g. not loss years; at least 3 years). `of` = years in the window."""
    out = {}
    keys = BANK_RATIOS if kind == "bank" else [k for k, *_ in RATIOS]
    for key in keys:
        if not hist:
            continue
        last = hist[-1]
        row = {"latest": {"v": last.get(key), "date": last["date"], "p": last["p"], "why": (last.get("why") or {}).get(key)}}
        for n in (5, 10):
            window = hist[-1 - n:-1]
            vals = [(h["date"], h[key]) for h in window if h.get(key) is not None]
            if len(vals) >= 3:
                avg = median(v for _, v in vals)
                lo, hi, cur = min(v for _, v in vals), max(v for _, v in vals), last.get(key)
                row[f"own{n}"] = {"n": len(vals), "of": len(window), "avg": avg, "min": lo, "max": hi,
                                  "from": window[0]["date"][:4], "to": window[-1]["date"][:4], "label": compare(cur, avg),
                                  "outside": None if cur is None else "below" if cur < lo else "above" if cur > hi else None}
        out[key] = row
    return out


# ---- Checks alongside the valuation: facts from the filings, each linked to its section --------------------------
FLAG_ITEMS = {"2.05": "exit or restructuring costs", "4.01": "a change of auditor",
              "4.02": "earlier financial statements should no longer be relied on"}


def _n(f, k="money"):
    return {"n": f["v"], "k": k, "p": f.get("p") or (f.get("s") or [None])[-1], "c": f.get("c") or False} if f else None


def _dir(g, p=None):
    if g is None:
        return "no year-earlier figure"
    if round(g * 1000) == 0:
        return "unchanged"
    return {"dir": "up" if g > 0 else "down", "text": f"{'up' if g > 0 else 'down'} {abs(g) * 100:.1f}%", "p": p,
            "c": "Calculated: change vs the same period a year earlier"}


def _trend(fin: dict, key: str, label: str) -> list | None:
    """'Revenue: $A (FY2023) → $B (FY2024) → $C (FY2025); last 4 quarters vs a year earlier: up 3%, …'"""
    ann = fin.get("annual", [])[-3:]  # the last 3 fiscal years in a row, "not reported" where missing
    if not any(a["values"].get(key) for a in ann):
        return None
    parts = [f"{label}: "]
    for i, a in enumerate(ann):
        parts += ([" → "] if i else []) + ([_n(a["values"][key])] if a["values"].get(key) else ["not reported"]) + [f" ({a['label']})"]
    qs = fin.get("quarterly", [])[-4:]
    gs = [(q["label"], (q.get("growth", {}).get(key) or {}).get("yoy"), (q["values"].get(key) or {}).get("p")) for q in qs]
    if key == "fcf":  # quarterly free cash flow is volatile: the 12-month total is compared instead
        t, ty = (qs[-1].get("ttm") or {}).get("fcf") if qs else None, None
        allq = fin.get("quarterly", [])
        if qs:
            ya = next((q for q in allq if q["fy"] == qs[-1]["fy"] - 1 and q["q"] == qs[-1]["q"]), None)
            ty = (ya or {}).get("ttm", {}).get("fcf")
        if t and ty:
            parts += ["; last 12 months ", _n(t), ", a year earlier ", _n(ty)]
        return parts + ["."]
    if any(g is not None for _, g, _p in gs):
        parts += ["; each of the last 4 quarters vs a year earlier: "]
        for i, (lbl, g, p) in enumerate(gs):
            parts += ([", "] if i else []) + [f"{lbl} ", _dir(g, p)]
    return parts + ["."]


def flagged_8k(subs: dict, today: date, days: int = 365) -> list[tuple[str, str, str]]:
    """[(filed, item, accession)] of 8-K reports in the last `days` days with Item 2.05, 4.01 or 4.02."""
    r = subs.get("filings", {}).get("recent", {})
    cut = (today - timedelta(days=days)).isoformat()
    hits = []
    for i, form in enumerate(r.get("form", [])):
        if not str(form).startswith("8-K") or r["filingDate"][i] < cut:
            continue
        for c in (x.strip() for x in ((r.get("items") or [""] * (i + 1))[i] or "").split(",")):
            if c in FLAG_ITEMS:
                hits.append((r["filingDate"][i], c, r["accessionNumber"][i]))
    return hits


def checks(fin: dict, subs: dict, ins: dict | None, kind: str, today: date | None = None) -> list[dict]:
    """[{"section": id, "parts": sentence}] — facts only, no conclusion drawn."""
    today = today or date.today()
    out = []
    for key, label, sec in (("revenue", "Revenue", "growing"), ("operatingIncome", "Operating income", "profitable"),
                            ("fcf", "Free cash flow", "cash")):
        if kind == "bank" and key == "fcf":
            continue
        t = _trend(fin, key, label)
        if t:
            out.append({"section": sec, "parts": t})
    ann = fin.get("annual", [])[-3:]
    qs = fin.get("quarterly", [])
    last = qs[-1] if qs else None
    if any(a["values"].get("netDebt") for a in ann) and kind != "bank":
        parts = [{"term": "net_debt", "text": "Net debt"}, " (debt minus cash; below zero = more cash than debt): "]
        for i, a in enumerate(ann):
            parts += ([" → "] if i else []) + ([_n(a["values"]["netDebt"])] if a["values"].get("netDebt") else ["not reported"]) + [f" ({a['label']})"]
        if last and last["values"].get("netDebt") and last["label"] != ann[-1]["label"]:
            parts += [" → ", _n(last["values"]["netDebt"]), f" ({last['label']})"]
        debt, fcf = (last or {}).get("values", {}).get("totalDebt"), (last or {}).get("ttm", {}).get("fcf")
        if debt and fcf and fcf["v"] > 0:
            parts += ["; total debt is ", {"n": debt["v"] / fcf["v"], "k": "x", "p": debt.get("p"),
                                          "c": "Calculated: total debt ÷ free cash flow of the last 12 months"},
                      " the last 12 months' free cash flow"]
        elif debt and fcf:
            parts += ["; free cash flow over the last 12 months was ", _n(fcf), ", so debt ÷ free cash flow is not meaningful"]
        out.append({"section": "owes", "parts": parts + ["."]})
    g = (last or {}).get("growth", {}).get("dilutedShares")
    if g and g.get("yoy") is not None:
        out.append({"section": "shares", "parts": [{"term": "diluted_shares", "text": "Diluted share count"},
                    f" in {last['label']} vs a year earlier: ", _dir(g["yoy"], (last["values"].get("dilutedShares") or {}).get("p")), "."]})
    t = (last or {}).get("ttm", {})
    ni, ocf = t.get("netIncome"), t.get("ocf")
    if ni and ocf and kind != "bank":
        out.append({"section": "cash", "parts": ["Over the last 12 months: net income ", _n(ni), ", operating cash flow ",
                    _n(ocf), "; the difference is ", {"n": ocf["v"] - ni["v"], "k": "money", "p": ocf.get("p"),
                    "c": "Calculated: operating cash flow − net income"},
                    " (a large gap can come from one-off items or timing; see the sections)."]})
    tot = ((ins or {}).get("totals") or {}).get("12")
    if tot:
        b, sl = tot["buys"], tot["sales"]
        out.append({"section": "insiders", "parts": [f"Insiders in the last 12 months: {b['count']} open-market purchase"
                    f"{'s' if b['count'] != 1 else ''}", *([" (", {"n": b["value"], "k": "money", "p": None, "c": "Calculated: sum of the Form 4 values"}, ")"] if b["count"] else []),
                    f", {sl['count']} open-market sale{'s' if sl['count'] != 1 else ''}",
                    *([" (", {"n": sl["value"], "k": "money", "p": None, "c": "Calculated: sum of the Form 4 values"}, ")"] if sl["count"] else []), "."]})
    hits = flagged_8k(subs, today)
    if hits:
        parts = ["8-K reports in the last 12 months with Item 2.05, 4.01 or 4.02: "]
        for j, (d, c, a) in enumerate(sorted(hits, reverse=True)):
            parts += (["; "] if j else []) + [f"{d}, Item {c} ({FLAG_ITEMS[c]}) — ", {"n": 0, "k": "link", "p": a, "c": False, "text": "open the filing"}]
        out.append({"section": "recent", "parts": parts + ["."]})
    else:
        out.append({"section": "recent", "parts": ["No 8-K report in the last 12 months has Item 2.05 (exit or restructuring "
                    "costs), 4.01 (change of auditor) or 4.02 (earlier statements no longer reliable)."]})
    return out


def live_inputs(fin: dict) -> dict | None:
    """What the page needs to turn a current price into measures (all from the filings)."""
    q = (fin.get("quarterly") or [None])[-1]
    cs = (fin.get("coverShares") or [None])[-1]
    if not q or not cs:
        return None
    t = q.get("ttm", {})
    # The cover share count must be recent and match the shares the earnings are spread over; otherwise it is
    # probably one class of several (or out of date), and price x shares would be wrong.
    if (_d(q["end"]) - _d(cs["date"])).days > 240:
        return {"unavailable": "The company's latest share count in the SEC data is too old to calculate a market value."}
    dil = (q.get("values", {}).get("dilutedShares") or {}).get("v")
    if dil and not 0.7 <= cs["v"] / dil <= 1.3:
        return {"unavailable": "Not available for this company: its share count on the filing cover does not match the "
                               "shares its earnings are spread over — usually because it has several share classes."}

    def f(k):
        x = t.get(k)
        return {"v": x["v"], "c": x.get("c")} if x else None
    v = q.get("values", {})
    never_debt = not any(r.get("values", {}).get("totalDebt") for r in fin.get("quarterly", []) + fin.get("annual", []))
    oi, da = t.get("operatingIncome"), t.get("da")
    bal = lambda k: {"v": v[k]["v"], "p": v[k].get("p")} if v.get(k) else None
    return {"shares": cs["v"], "sharesDate": cs["date"], "sharesAccn": cs.get("p"), "quarter": q["label"],
            "quarterEnd": q["end"], "revenue": f("revenue"), "netIncome": f("netIncome"), "fcf": f("fcf"),
            "equity": bal("equity"), "cash": bal("cash"),
            "debt": bal("totalDebt") or ({"v": 0.0, "none": True} if never_debt else None),
            "ebitda": {"v": oi["v"] + da["v"], "c": "Calculated: operating income + depreciation and amortization, "
                       "12 months"} if oi and da else None}


def section(facts: dict, fin: dict, subs: dict, kind: str, ins: dict | None = None, today: date | None = None) -> dict:
    hist, notes = float_history(facts, fin, subs)
    s = []
    if hist:
        h = hist[-1]
        num = lambda v, k="money", c=None, p=None: {"n": v, "k": k, "p": p, "c": c}
        s.append([f"On {h['date']}, the shares held by the public (not by insiders or other affiliates, such as "
                  "large owners) were worth ", num(h["v"], p=h["p"]),
                  f", as stated on the cover of the company's {h['form']} filed {h['filed']}."])
        cmp = []
        if h["ps"]:
            cmp.append(["about ", num(h["ps"], "per", "Calculated: public float ÷ revenue of the 12 months to that date"),
                        " for every $1 of sales"])
        if h["pe"]:
            cmp.append(["about ", num(h["pe"], "per", "Calculated: public float ÷ net income of the 12 months to that date"),
                        " for every $1 of profit"])
        if cmp:
            parts = ["Comparing that amount with the company's results over the previous 12 months: "]
            for i, c in enumerate(cmp):
                parts += ([", and "] if i else []) + c
            if not h["pe"] and (h["loss"] or h["noProfit"]):
                parts += [" (it lost money over those 12 months, so there is no profit to compare with)" if h["loss"]
                          else " (it made no profit over those 12 months)"]
            s.append(parts + [". Because some shares are left out, this is lower than a full price-to-sales "
                              "or price-to-earnings figure would be on that day."])
    return {"id": "valuation", "question": "What is the company valued at?",
            "terms": ["public_float", "market_cap", "pe_ratio", "ps_ratio", "pfcf_ratio", "fcf_yield", "ev_ebitda", "pb_ratio",
                      "net_debt", "calculated"],
            "intro": "Facts only: these figures describe the price the market put on the company — they do not say "
                     "whether that price is high or low.",
            "sentences": s, "floatHistory": hist, "floatNotes": notes, "live": live_inputs(fin),
            "ratios": own_history(hist, kind), "ratioDefs": [list(r) for r in RATIOS if kind != "bank" or r[0] in BANK_RATIOS],
            "inLine": IN_LINE, "checks": checks(fin, subs, ins, kind, today),
            "chart": {"title": "Public float each year (market value of shares held by the public, from the 10-K cover)",
                      "type": "bar", "kind": "money",
                      "points": [{"x": h["date"][:4], "y": h["v"], "p": h["p"], "calc": False, "end": h["date"]}
                                 for h in hist[-12:]]} if len(hist) >= 2 else None,
            "bank": kind == "bank",
            "footnote": "The public float is the only market value a company reports itself, once a year. It leaves "
                        "out shares held by insiders and large affiliated holders, so it is lower than the full "
                        "market value." if hist else None}
