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

JUMP = 20.0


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
    return keep, notes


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
    return {"shares": cs["v"], "sharesDate": cs["date"], "sharesAccn": cs.get("p"), "quarter": q["label"],
            "quarterEnd": q["end"], "revenue": f("revenue"), "netIncome": f("netIncome"), "fcf": f("fcf")}


def section(facts: dict, fin: dict, subs: dict, kind: str) -> dict:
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
            "terms": ["public_float", "market_cap", "pe_ratio", "ps_ratio", "fcf_yield", "calculated"],
            "intro": "Facts only: these figures describe the price the market put on the company — they do not say "
                     "whether that price is high or low.",
            "sentences": s, "floatHistory": hist, "floatNotes": notes, "live": live_inputs(fin),
            "chart": {"title": "Public float each year (market value of shares held by the public, from the 10-K cover)",
                      "type": "bar", "kind": "money",
                      "points": [{"x": h["date"][:4], "y": h["v"], "p": h["p"], "calc": False, "end": h["date"]}
                                 for h in hist[-12:]]} if len(hist) >= 2 else None,
            "bank": kind == "bank",
            "footnote": "The public float is the only market value a company reports itself, once a year. It leaves "
                        "out shares held by insiders and large affiliated holders, so it is lower than the full "
                        "market value." if hist else None}
