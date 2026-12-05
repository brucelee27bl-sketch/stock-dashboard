"""The summary at the top of a company page: one card per key question (growing, profitable, cash, owes vs has,
valuation vs its own past, outlook vs results). Each card: the latest figure (linked), its change vs a year earlier,
a small trend (last 5 years of quarters), one sentence describing the pattern in the data (facts only, neutral words),
a general explanation of why investors look at it (labelled as general, with an SEC source), and the "worth a closer
look" items that belong to that topic. Never a verdict, a score or a prediction."""
from __future__ import annotations

from scripts.story import D, N, NA, _year_ago

# closer-look sections -> card ids (the rest are listed under the cards)
CARD_OF = {"growing": "growing", "profitable": "profitable", "cash": "cash", "lending": "cash", "owes": "owes",
           "valuation": "valuation", "guidance": "outlook"}
SEC_FIN = "fin"   # glossary.js source key: SEC "Beginners' Guide to Financial Statements"
SEC_OWN = "own"

WHY = {
    "growing": ("Revenue is the money coming in from sales. Investors often look at whether it is growing, how steadily, "
                "and whether growth is speeding up or slowing down.", SEC_FIN),
    "profitable": ("Net income is what is left after all costs. Investors often look at whether a company makes a profit "
                   "regularly, and at how much of each $1 of sales it keeps (the margin). One-off items can make a single "
                   "period look unusually good or bad.", SEC_FIN),
    "cash": ("Free cash flow is the cash the business brought in, minus what it spent on equipment and buildings. "
             "Investors often compare it with net income. The two differ for ordinary reasons — for example heavy spending on "
             "equipment (taken off free cash flow at once, but spread over years in net income), costs that use no cash "
             "(such as depreciation or pay in shares), or customers who have not paid yet.", SEC_FIN),
    "lending": ("For a bank, customer deposits are the main money it lends out. Investors often look at whether deposits "
                "are growing or shrinking.", SEC_FIN),
    "owes": ("Debt has to be repaid with interest. Investors often compare debt with the cash a company holds, and watch "
             "how fast debt changes.", SEC_FIN),
    "valuation": ("A ratio like P/E compares the market value of the shares with what the company earns. Comparing it "
                  "with the company's own past years shows whether the market values it higher or lower than it used "
                  "to — it does not say whether the price is right.", "ig_mcap"),
    "outlook": ("Many companies give a forecast for the next quarter or year. Comparing their own range with what they "
                "later reported shows how their results compared with what they said. A range is the company's own estimate; "
                "actual results can differ for many reasons.", SEC_OWN),
}


def _spark(qs, key, src="values", n=20):
    pts = []
    for q in qs[-n:]:
        f = (q.get(src) or {}).get(key)
        pts.append({"x": q["label"], "y": f["v"] if f else None, "calc": bool(f and f.get("c")) and src != "ttm"})
    return pts if sum(p["y"] is not None for p in pts) >= 4 else None


def _yoy(cur, prev):
    """A direction part vs a year earlier, or None when a % is not meaningful."""
    if not cur or not prev:
        return None
    a, b = cur["v"], prev["v"]
    if b > 0 and a >= 0 and abs(a / b - 1) <= 5:
        return D("up" if a > b else "down", abs(a / b - 1)) if a != b else "unchanged"
    return None


def _run(qs, key, src="values", n=8):
    """Of the last n quarters with a year-earlier figure: how many were higher / lower, and the latest unbroken run."""
    rows = []
    for q in qs:
        ya = _year_ago(qs, q)
        a, b = (q.get(src) or {}).get(key), ((ya or {}).get(src) or {}).get(key)
        if a and b and a["v"] != b["v"]:  # an unchanged quarter is neither higher nor lower
            rows.append(a["v"] > b["v"])
    rows = rows[-n:]
    if not rows:
        return None
    streak = 0
    for x in reversed(rows):
        if x != rows[-1]:
            break
        streak += 1
    return {"n": len(rows), "up": sum(rows), "streak": streak, "last_up": rows[-1]}


def growing(fin, kind):
    qs = fin["quarterly"]
    last = qs[-1]
    ya = _year_ago(qs, last) or {}
    rev, prev = last["values"].get("revenue"), (ya.get("values") or {}).get("revenue")
    if not rev:
        return None
    r = _run(qs, "revenue")
    pattern = None
    if r and r["n"] >= 4:
        if r["streak"] == r["n"]:
            pattern = [f"Revenue was {'higher' if r['last_up'] else 'lower'} than a year earlier in each of the last {r['n']} quarters."]
        else:
            pattern = [f"Revenue was higher than a year earlier in {r['up']} of the last {r['n']} quarters"
                       f"{'; the latest ' + str(r['streak']) + ' in a row were ' + ('higher' if r['last_up'] else 'lower') if r['streak'] >= 2 else ''}."]
        g = [(q.get("growth", {}).get("revenue") or {}).get("yoy") for q in qs[-3:]]
        if len(g) == 3 and all(x is not None for x in g) and all(x > 0 for x in g):
            if g[0] < g[1] < g[2]:
                pattern.append(" The growth rate rose in each of the last 3 quarters.")
            elif g[0] > g[1] > g[2]:
                pattern.append(" The growth rate fell in each of the last 3 quarters (still growing).")
    return {"id": "growing", "title": "Is it growing?", "label": f"Revenue, {last['label']}", "fig": N(rev),
            "chg": _yoy(rev, prev), "prevF": prev, "spark": _spark(qs, "revenue"), "sparkLabel": "Revenue each quarter, last 5 years",
            "pattern": pattern}


def profitable(fin, kind):
    qs = fin["quarterly"]
    last = qs[-1]
    ya = _year_ago(qs, last) or {}
    ni, prev = last["values"].get("netIncome"), (ya.get("values") or {}).get("netIncome")
    if not ni:
        return None
    recent = [q["values"].get("netIncome") for q in qs[-8:]]
    known = [f for f in recent if f]
    pattern = []
    if len(known) >= 4:
        n, k = sum(f["v"] > 0 for f in known), len(known)
        pattern.append(f"A loss in each of the last {k} quarters." if n == 0 and all(f["v"] < 0 for f in known) else
                       f"A profit in {n} of the last {k} quarters" + (" (a loss or zero in the others)." if 0 <= n < k else "."))
    m, my = last["values"].get("netMargin"), (ya.get("values") or {}).get("netMargin")
    if m and my and ni["v"] > 0:
        pattern += [" Net margin ", {"n": m["v"], "k": "pct", "p": m.get("p"), "c": "Calculated: net income ÷ revenue"},
                    f" ({'higher' if round(m['v'], 3) > round(my['v'], 3) else 'lower' if round(m['v'], 3) < round(my['v'], 3) else 'about the same'} than ",
                    {"n": my["v"], "k": "pct", "p": my.get("p"), "c": "Calculated: net income ÷ revenue"}, " a year earlier)."]
    fig = N(ni) if ni["v"] >= 0 else NA(ni)
    return {"id": "profitable", "title": "Is it profitable?",
            "label": f"Net income, {last['label']}" if ni["v"] >= 0 else f"Net loss, {last['label']}", "fig": fig,
            "chg": _yoy(ni, prev), "prevF": prev, "spark": _spark(qs, "netIncome"), "sparkLabel": "Net income each quarter, last 5 years",
            "pattern": pattern or None}


def cash(fin, kind):
    qs = fin["quarterly"]
    last = qs[-1]
    ya = _year_ago(qs, last) or {}
    t, ty = last.get("ttm") or {}, ya.get("ttm") or {}
    if kind == "bank":
        dep, prev = last["values"].get("deposits"), (ya.get("values") or {}).get("deposits")
        if not dep:
            return None
        r = _run(qs, "deposits")
        pattern = None
        if r and r["n"] >= 4:
            pattern = [f"Deposits were {'higher' if r['last_up'] else 'lower'} than a year earlier in each of the last {r['n']} quarters."
                       if r["streak"] == r["n"] else f"Deposits were higher than a year earlier in {r['up']} of the last {r['n']} quarters."]
        return {"id": "cash", "section": "lending", "title": "How is the lending business doing?", "label": f"Customer deposits, end of {last['label']}",
                "fig": N(dep), "chg": _yoy(dep, prev), "prevF": prev, "spark": _spark(qs, "deposits"), "sparkLabel": "Deposits at each quarter end, last 5 years",
                "pattern": pattern, "why": "lending"}
    fcf = t.get("fcf")
    if not fcf:
        return None
    pattern = []
    ni, ocf = t.get("netIncome"), t.get("ocf")
    if ni and ni["v"] > 0:
        word = "higher than" if fcf["v"] > ni["v"] else "lower than" if fcf["v"] < ni["v"] else "the same as"
        pattern += ["Over the last 12 months free cash flow was ", word, " net income (", N(ni), ")."]
    elif ni and ni["v"] < 0:
        pattern += ["Over the last 12 months there was a net loss of ", NA(ni), " while free cash flow was ",
                    "positive." if fcf["v"] > 0 else "also negative."]
    return {"id": "cash", "title": "Does it bring in cash?",
            "label": "Free cash flow, last 12 months",
            "fig": N(fcf), "chg": _yoy(fcf, ty.get("fcf")), "prevF": ty.get("fcf"),
            "spark": _spark(qs, "fcf", src="ttm"), "sparkLabel": "Free cash flow over 12 months, at each quarter, last 5 years",
            "pattern": pattern or None}


def owes(fin, kind):
    qs = fin["quarterly"]
    last = qs[-1]
    ya = _year_ago(qs, last) or {}
    v, vy = last["values"], ya.get("values") or {}
    c, d = v.get("cash"), v.get("totalDebt")
    if not c or kind == "bank":
        return None
    pattern = []
    if d:
        if c["v"] == d["v"]:
            pattern += ["Cash and total debt were the same."]
        elif c["v"] > d["v"]:
            pattern += ["Cash was more than total debt (", N(d), ")."]
        else:
            pattern += ["Total debt (", N(d), ") was more than cash."]
        dch = _yoy(d, vy.get("totalDebt"))
        if isinstance(dch, dict):
            pattern += [" Total debt ", dch, " vs a year earlier."]
        pattern += [" (Cash here is cash and cash equivalents; short-term investments are not counted.)"]
    else:
        has_line = any(r["values"].get("totalDebt") for r in fin["annual"] + qs)
        pattern = ["Total debt not reported for this quarter." if has_line else "No debt shown in the filing data."]
    second = _spark(qs, "totalDebt")
    return {"id": "owes", "title": "What does it owe vs have?", "label": f"Cash and cash equivalents, end of {last['label']}", "fig": N(c),
            "fig2": (["Total debt ", N(d)] if d else None),
            "chg": _yoy(c, vy.get("cash")), "spark": _spark(qs, "cash"), "spark2": second,
            "sparkLabel": "Cash" + (" and total debt" if second else "") + " at each quarter end, last 5 years",
            "pattern": pattern}


def valuation(val, kind):
    if not val or not val.get("ratios"):
        return None
    key = "pb" if kind == "bank" else "pe"
    r = val["ratios"].get(key) or {}
    lt, own = r.get("latest"), r.get("own5")
    name = dict((d[0], d[1]) for d in val.get("ratioDefs") or []).get(key, key.upper())
    if not lt or lt.get("v") is None or not own or own.get("min") is None:
        return {"id": "valuation", "title": "Valued higher or lower than before?", "label": name,
                "fig": None, "pattern": [f"Not enough years with a {name} figure to compare (for example years with a loss)."]}
    word = {"above": "higher than", "below": "lower than", "in line with": "close to", "in line": "close to"}.get(own.get("label"), None)
    outside = (f" That is higher than in any of those years." if lt["v"] > own["max"] else
               f" That is lower than in any of those years." if lt["v"] < own["min"] else "")
    pattern = [f"{name} on {lt['date']} (public float on the 10-K cover): ",
               {"n": lt["v"], "k": "x", "p": lt.get("p"), "c": "Calculated: public float ÷ net income of the 12 months to that date" if key == "pe"
                else "Calculated: public float ÷ shareholders' equity"},
               f" — {word} its average of ", {"n": own["avg"], "k": "x", "p": None, "c": f"Calculated: average of {own['n']} years ({own['from']}–{own['to']})"},
               f" over {own['from']}–{own['to']} (range ", {"n": own["min"], "k": "x", "p": None, "c": "Calculated"}, " to ",
               {"n": own["max"], "k": "x", "p": None, "c": "Calculated"}, ")." + outside] if word else None
    return {"id": "valuation", "title": "Valued higher or lower than before?", "label": f"{name} as of {lt['date']} (public float, latest 10-K)",
            "fig": {"n": lt["v"], "k": "x", "p": lt.get("p"), "c": "Calculated"},
            "range": {"min": own["min"], "max": own["max"], "avg": own["avg"], "v": lt["v"], "from": own["from"], "to": own["to"]},
            "pattern": pattern}


def outlook(story):
    g = next((s for s in story["sections"] if s["id"] == "guidance"), None)
    if not g:
        return None
    done = [r for r in g.get("track") or [] if r.get("result")]
    if not done:
        return {"id": "outlook", "section": "guidance", "title": "Did it deliver on its outlook?", "label": "Revenue vs its own range",
                "fig": None, "pattern": ["No revenue range from its earnings releases could be compared with reported revenue yet "
                                         "(the outlook is quoted in the section)." if g.get("quotes") else
                                         "Its latest earnings release has no separate outlook section to compare."]}
    c = {k: sum(r["result"] == k for r in done) for k in ("above", "within", "below")}
    last = done[0]
    return {"id": "outlook", "section": "guidance", "title": "Did it deliver on its outlook?",
            "label": f"Latest: {last['period']}", "word": f"{last['result'].capitalize()} its range",
            "fig": None, "counts": {**c, "n": len(done)},
            "pattern": [f"Reported revenue vs the company's own range in its earlier earnings releases: above in {c['above']}, "
                        f"within in {c['within']}, below in {c['below']} of the last {len(done)} outlooks compared."]}


def summary_cards(fin: dict, kind: str, story: dict, val: dict | None) -> dict | None:
    if not fin.get("quarterly"):
        return None
    cards = []
    for f in (growing, profitable, cash, owes):
        try:
            c = f(fin, kind)
        except Exception as e:  # one card never blocks the page
            print(f"!! summary card {f.__name__} skipped ({type(e).__name__}: {e})")
            c = None
        if c:
            cards.append(c)
    for f, arg in ((valuation, val), (outlook, story)):
        try:
            c = f(arg, kind) if f is valuation else f(arg)
        except Exception as e:
            print(f"!! summary card {f.__name__} skipped ({type(e).__name__}: {e})")
            c = None
        if c:
            cards.append(c)
    for c in cards:  # no meaningful % (e.g. a loss a year earlier): show the year-earlier figure instead
        if c.get("fig") and not c.get("chg") and c.get("prevF"):
            pf = c["prevF"]
            c["prev"] = N(pf) if pf["v"] >= 0 else NA(pf)
            c["prevWord"] = ({"profitable": "a loss of ", "cash": "negative free cash flow of "}.get(c["id"], "minus ") if pf["v"] < 0
                             else "a profit of " if c["id"] == "profitable" else "")
        c.pop("prevF", None)
    by_id = {c["id"]: c for c in cards}
    prof = next((s for s in story.get("sections") or [] if s.get("id") == "profitable"), None)
    if prof and prof.get("notes") and by_id.get("profitable") and by_id["profitable"].get("pattern"):
        by_id["profitable"]["pattern"].append(" This quarter includes items outside the main business (see the details), "
                                              "which affect net income and the margin.")
    others = []
    for item in story.get("closer") or []:
        cid = CARD_OF.get(item.get("section"))
        if cid in by_id:
            by_id[cid].setdefault("flags", []).append(item)
        else:
            others.append(item)
    for c in cards:
        c.setdefault("section", c["id"])
        w = WHY.get(c.pop("why", None) or c["id"])
        if w:
            c["why"] = {"text": w[0], "src": w[1]}
    return {"cards": cards, "otherFlags": others, "flagCount": len(story.get("closer") or [])}
