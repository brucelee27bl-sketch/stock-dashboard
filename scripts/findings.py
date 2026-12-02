"""Automated findings ("suggestions") from the filing data + their saved history.

Rules only describe what the numbers show. No predictions, no advice, no good/bad words.
Each finding lists the exact figures it is based on (with their filings) and a general
education link from the SEC. The site shows them in a pop-up with a clear disclaimer.
"""
from __future__ import annotations

LEARN_FIN = {"title": "SEC: Beginners' Guide to Financial Statements",
             "url": "https://www.sec.gov/about/reports-publications/beginners-guide-financial-statements"}
LEARN_10K = {"title": "SEC: How to Read a 10-K (PDF)", "url": "https://www.sec.gov/files/reada10k.pdf"}

DISCLAIMER = ("Automated suggestion generated from filing data — not from the company or the SEC. "
              "It may be incomplete or wrong. Not investment advice. Check the linked filings.")


def _money(v: float) -> str:
    a = abs(v)
    s = f"${a / 1e9:,.2f}B" if a >= 1e9 else f"${a / 1e6:,.1f}M" if a >= 1e6 else f"${a:,.0f}"
    return f"−{s}" if v < 0 else s


def _pct(x: float) -> str:
    return f"{x * 100:.1f}%"


def _dp(label: str, period: str, fact: dict, kind: str = "money") -> dict:
    v = fact["v"]
    text = _money(v) if kind == "money" else _pct(v) if kind == "pct" else f"{v:,.0f}"
    return {"label": label, "period": period, "value": text, "sources": [fact.get("p") or fact["s"][-1]],
            "calculated": bool(fact.get("c"))}


def generate(fin: dict, kind: str) -> list[dict]:
    qs = fin["quarterly"]
    out: list[dict] = []
    if len(qs) < 5:
        return out
    last = qs[-1]
    v, g = last["values"], last.get("growth", {})

    # 1. Revenue streak vs same quarter a year earlier
    streak, direction = 0, None
    for q in reversed(qs):
        yoy = q.get("growth", {}).get("revenue", {}).get("yoy")
        if yoy is None or yoy == 0:
            break
        d = "higher" if yoy > 0 else "lower"
        if direction is None:
            direction = d
        if d != direction:
            break
        streak += 1
    if streak >= 4:
        data = [_dp("Revenue", q["label"], q["values"]["revenue"]) for q in qs[-streak:]][-8:]
        out.append({
            "id": f"revenue-yoy-streak-{direction}",
            "title": f"Revenue {direction} than a year earlier for {streak} quarters in a row",
            "text": (f"In every reported quarter from {qs[-streak]['label']} through {last['label']} "
                     f"({streak} quarters), revenue was {direction} than in the same quarter one year before."),
            "data": data, "learn": LEARN_FIN})

    # 2. Operating margin moved >= 5 percentage points vs same quarter last year
    yoy_row = next((q for q in qs if q["fy"] == last["fy"] - 1 and q["q"] == last["q"]), None)
    if yoy_row and "operatingMargin" in v and "operatingMargin" in yoy_row["values"]:
        a, b = yoy_row["values"]["operatingMargin"]["v"], v["operatingMargin"]["v"]
        if abs(b - a) >= 0.05:
            word = "higher" if b > a else "lower"
            out.append({
                "id": f"operating-margin-shift-{word}",
                "title": f"Operating margin {abs(b - a) * 100:.1f} percentage points {word} than a year earlier",
                "text": (f"Operating margin was {_pct(b)} in {last['label']} vs {_pct(a)} in {yoy_row['label']}. "
                         "The filing's management discussion (MD&A) usually explains what changed."),
                "data": [_dp("Operating margin", yoy_row["label"], yoy_row["values"]["operatingMargin"], "pct"),
                         _dp("Operating margin", last["label"], v["operatingMargin"], "pct")],
                "learn": LEARN_10K})

    # 3. Share count change >= 3% year over year (dilution or reduction)
    sh = g.get("dilutedShares", {})
    if sh.get("yoy") is not None and abs(sh["yoy"]) >= 0.03 and yoy_row:
        word = "up" if sh["yoy"] > 0 else "down"
        data = [_dp("Diluted shares (weighted avg.)", yoy_row["label"], yoy_row["values"]["dilutedShares"], "num"),
                _dp("Diluted shares (weighted avg.)", last["label"], v["dilutedShares"], "num")]
        if "buybacks" in last.get("ttm", {}):
            data.append(_dp("Share buybacks, last 12 months", last["label"], last["ttm"]["buybacks"]))
        out.append({
            "id": f"share-count-{word}",
            "title": f"Diluted share count {word} {_pct(abs(sh['yoy']))} in a year",
            "text": (f"Weighted-average diluted shares went from {sh['yoyFrom']:,.0f} ({yoy_row['label']}) to "
                     f"{v['dilutedShares']['v']:,.0f} ({last['label']}). "
                     + ("More shares means each share is a smaller slice of the company (dilution)."
                        if word == "up" else "Fewer shares means each share is a larger slice of the company.")),
            "data": data, "learn": LEARN_FIN})

    # 4. Cash vs debt position (non-banks; bank balance sheets work differently)
    if kind != "bank" and "cash" in v:
        debt = v.get("totalDebt")
        if debt and v["cash"]["v"] > debt["v"]:
            out.append({
                "id": "cash-exceeds-debt",
                "title": "Cash is larger than total debt",
                "text": (f"At {last['end']} the company reported cash and cash equivalents of {_money(v['cash']['v'])} "
                         f"and total debt of {_money(debt['v'])}."),
                "data": [_dp("Cash and cash equivalents", last["label"], v["cash"]),
                         _dp("Total debt", last["label"], debt)], "learn": LEARN_FIN})
        elif debt and debt["v"] > v["cash"]["v"] and "netDebt" in v:
            out.append({
                "id": "debt-exceeds-cash",
                "title": "Total debt is larger than cash",
                "text": (f"At {last['end']} total debt was {_money(debt['v'])} and cash and cash equivalents "
                         f"{_money(v['cash']['v'])} (net debt {_money(v['netDebt']['v'])})."),
                "data": [_dp("Total debt", last["label"], debt),
                         _dp("Cash and cash equivalents", last["label"], v["cash"])], "learn": LEARN_FIN})

    # 5. Total debt changed >= 50% vs a year earlier
    dg = g.get("totalDebt", {})
    if dg.get("yoy") is not None and abs(dg["yoy"]) >= 0.5 and yoy_row:
        word = "increased" if dg["yoy"] > 0 else "decreased"
        out.append({
            "id": f"debt-big-change-{word}",
            "title": f"Total debt {word} {_pct(abs(dg['yoy']))} in a year",
            "text": (f"Total debt went from {_money(dg['yoyFrom'])} ({yoy_row['label']}) to "
                     f"{_money(v['totalDebt']['v'])} ({last['label']}). The debt note in the filing lists "
                     "each borrowing."),
            "data": [_dp("Total debt", yoy_row["label"], yoy_row["values"]["totalDebt"]),
                     _dp("Total debt", last["label"], v["totalDebt"])], "learn": LEARN_10K})

    # 6. Trailing-12-month profit sign change
    t_now = last.get("ttm", {}).get("netIncome")
    t_then = yoy_row.get("ttm", {}).get("netIncome") if yoy_row else None
    if t_now and t_then and (t_now["v"] > 0) != (t_then["v"] > 0):
        word = "profit" if t_now["v"] > 0 else "loss"
        out.append({
            "id": f"ttm-net-income-turned-{word}",
            "title": f"Last-12-months net income turned to a {word}",
            "text": (f"Net income over the 12 months to {last['label']} was {_money(t_now['v'])}, "
                     f"vs {_money(t_then['v'])} for the 12 months to {yoy_row['label']}."),
            "data": [_dp("Net income, 12 months", yoy_row["label"], t_then),
                     _dp("Net income, 12 months", last["label"], t_now)], "learn": LEARN_FIN})

    # 7. Latest quarter's net income far outside the previous 4 quarters
    prev4 = [q["values"]["netIncome"]["v"] for q in qs[-5:-1] if "netIncome" in q["values"]]
    if "netIncome" in v and len(prev4) == 4:
        avg = sum(prev4) / 4
        ni = v["netIncome"]["v"]
        spread = max(abs(x) for x in prev4)
        if spread > 0 and abs(ni - avg) > 3 * spread:
            out.append({
                "id": "net-income-outlier",
                "title": f"{last['label']} net income is far from the previous four quarters",
                "text": (f"Net income was {_money(ni)} in {last['label']}, vs an average of {_money(avg)} over the "
                         "previous four quarters. One-time items (for example tax changes, gains or charges) are "
                         "usually described in the filing's notes and MD&A."),
                "data": [_dp("Net income", q["label"], q["values"]["netIncome"]) for q in qs[-5:]
                         if "netIncome" in q["values"]],
                "learn": LEARN_10K})

    # 7b. Tax benefit larger than pre-tax income: net income above income before taxes
    tax, pre = v.get("incomeTax"), v.get("pretaxIncome")
    if tax and pre and "netIncome" in v and tax["v"] < 0 and abs(tax["v"]) > max(abs(pre["v"]), 1):
        out.append({
            "id": "tax-benefit-exceeds-pretax",
            "title": f"{last['label']}: an income tax benefit is larger than income before taxes",
            "text": (f"In {last['label']} the income tax line was a benefit of {_money(-tax['v'])}, while income "
                     f"before taxes was {_money(pre['v'])}; net income was {_money(v['netIncome']['v'])}. "
                     "Margins and return on equity for this period include that benefit. The tax note in the "
                     "filing explains it (for example, a release of a valuation allowance)."),
            "data": [_dp("Income before taxes", last["label"], pre),
                     _dp("Income tax expense (negative = benefit)", last["label"], tax),
                     _dp("Net income", last["label"], v["netIncome"])],
            "learn": LEARN_10K})

    # 8. Free cash flow well below net income over 12 months (non-banks)
    t = last.get("ttm", {})
    if kind != "bank" and "fcf" in t and "netIncome" in t and t["netIncome"]["v"] > 0 \
            and t["fcf"]["v"] < 0.5 * t["netIncome"]["v"]:
        out.append({
            "id": "fcf-below-net-income",
            "title": "Free cash flow less than half of net income (last 12 months)",
            "text": (f"Over the 12 months to {last['label']}, free cash flow was {_money(t['fcf']['v'])} and net "
                     f"income {_money(t['netIncome']['v'])}. Profit and cash can differ because of timing, "
                     "non-cash items and investment spending."),
            "data": [_dp("Free cash flow, 12 months", last["label"], t["fcf"]),
                     _dp("Net income, 12 months", last["label"], t["netIncome"])], "learn": LEARN_FIN})

    # 9. Figures revised after first being reported (last 3 years)
    revised = []
    for row in qs[-12:]:
        for k in ("revenue", "netIncome", "epsDiluted", "ocf"):
            f = row["values"].get(k)
            if f and "o" in f and not f.get("c"):
                revised.append((row, k, f))
    if revised:
        row, k, f = revised[-1]
        out.append({
            "id": "figures-revised",
            "title": f"{len(revised)} figure(s) changed after first being reported",
            "text": (f"Example: {k} for {row['label']} was first reported as {f['o']:,} and later shown as "
                     f"{f['v']:,} in a newer filing. Companies sometimes reclassify or revise prior periods; "
                     "the newer filing explains why. (This is not necessarily a restatement.)"),
            "data": [{"label": f"{k} (first reported)", "period": row["label"], "value": f"{f['o']:,}",
                      "sources": [f["os"]], "calculated": False},
                     {"label": f"{k} (latest)", "period": row["label"], "value": f"{f['v']:,}",
                      "sources": f["s"], "calculated": False}],
            "learn": LEARN_10K})
    return out


def merge_history(old: dict | None, current: list[dict], today: str, as_of: str) -> dict:
    """Keep every finding ever made. Active ones refresh; ones no longer triggered are
    marked 'No longer true' (never deleted); returning ones are re-activated."""
    hist = {f["id"]: f for f in (old or {}).get("findings", [])}
    seen = set()
    for f in current:
        seen.add(f["id"])
        h = hist.get(f["id"])
        snap = {"date": today, "asOf": as_of, "title": f["title"], "text": f["text"]}
        if not h:
            hist[f["id"]] = {**f, "status": "active", "firstSeen": today, "lastConfirmed": today,
                             "asOf": as_of, "history": [snap]}
            continue
        changed = h.get("text") != f["text"] or h.get("status") != "active"
        h.update({**f, "status": "active", "lastConfirmed": today, "asOf": as_of})
        h.pop("endedOn", None)
        if changed:
            h["history"].append(snap)
    for fid, h in hist.items():
        if fid not in seen and h.get("status") == "active":
            h["status"] = "ended"
            h["endedOn"] = today
            h["history"].append({"date": today, "asOf": as_of, "title": h["title"],
                                 "text": "No longer shown by the latest data."})
    ordered = sorted(hist.values(), key=lambda h: (h["status"] != "active", h["firstSeen"]), reverse=False)
    return {"disclaimer": DISCLAIMER, "findings": ordered}
