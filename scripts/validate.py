"""Sanity checks run before anything is published.

Errors block publishing (the site keeps yesterday's data). Warnings are listed in the
build report and on the site's status line but do not block.
"""
from __future__ import annotations

from datetime import date, timedelta


def check_company(ticker: str, fin: dict, kind: str, today: date) -> tuple[list[str], list[str]]:
    errors, warnings = [], []
    A, Q = fin["annual"], fin["quarterly"]
    if not Q:
        return [f"{ticker}: no quarterly data extracted"], []

    # Companies without an annual report in the data yet (e.g. recently listed) have no full-year figures:
    # then the latest quarter must have them instead.
    with_years = [a for a in A if "revenue" in a["values"] or "netIncome" in a["values"]]
    if with_years:
        latest, label = with_years[-1]["values"], f"latest fiscal year {with_years[-1]['label']}"
    else:
        latest, label = Q[-1]["values"], f"latest quarter {Q[-1]['label']}"
        warnings.append(f"{ticker}: no full-year figures in the filing data yet; quarterly figures only")
    for k in ("revenue", "netIncome"):
        if k not in latest:
            errors.append(f"{ticker}: {label} has no {k}")

    recent_cut = (today - timedelta(days=5 * 366)).isoformat()
    for r in A + Q:
        v = r["values"]
        if r["end"] >= recent_cut and "assets" in v and "liabilitiesAndEquity" in v:
            a, le = v["assets"]["v"], v["liabilitiesAndEquity"]["v"]
            if a and abs(a - le) / abs(a) > 0.001:
                errors.append(f"{ticker} {r['label']}: assets {a:,} ≠ liabilities + equity {le:,}")
        if "revenue" in v and v["revenue"]["v"] < 0:
            errors.append(f"{ticker} {r['label']}: negative revenue {v['revenue']['v']:,}")
        if kind != "bank" and "revenue" in v and "grossProfit" in v and v["grossProfit"]["v"] > v["revenue"]["v"]:
            errors.append(f"{ticker} {r['label']}: gross profit > revenue")

    # Quarters must add up to the full year when all four were reported directly.
    by_fy: dict = {}
    for q in Q:
        by_fy.setdefault(q["fy"], {})[q["q"]] = q
    for y in A:
        qs = by_fy.get(y["fy"], {})
        if len(qs) != 4:
            continue
        for k in ("revenue", "netIncome", "ocf"):
            if k not in y["values"] or not all(k in qs[i]["values"] for i in range(1, 5)):
                continue
            if y["values"][k].get("qmatch"):
                continue  # quarters match an earlier, filed version of the year (explained recast)
            total = sum(qs[i]["values"][k]["v"] for i in range(1, 5))
            fy = y["values"][k]["v"]
            if abs(total - fy) > max(1.0, abs(fy) * 0.005):
                errors.append(f"{ticker} {y['label']}: quarters of {k} add to {total:,} but full year is {fy:,}")

    last_end = date.fromisoformat(Q[-1]["end"])
    if (today - last_end).days > 200:
        warnings.append(f"{ticker}: latest quarter ({Q[-1]['label']}, ended {Q[-1]['end']}) is over 200 days old")
    for prev, cur in zip(Q, Q[1:]):
        if "revenue" in prev["values"] and "revenue" in cur["values"] and prev["values"]["revenue"]["v"] > 0:
            ch = cur["values"]["revenue"]["v"] / prev["values"]["revenue"]["v"] - 1
            if abs(ch) > 0.6 and cur["end"] >= recent_cut:
                warnings.append(f"{ticker} {cur['label']}: revenue changed {ch:+.0%} vs previous quarter")
    return errors, warnings
