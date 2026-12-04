"""'Worth a closer look': short fact sentences, made by fixed rules from the filing data, about things that changed a
lot or are unusual for this company. The rules look both ways (for example revenue lower OR higher in every one of the
last 3 quarters). They say where to look, not whether it is good or bad, and give no reasons the data does not state.
Each links to the section with the details. Works for any company; no rule names a company."""
from __future__ import annotations

from datetime import date

from scripts.valuation import FLAG_ITEMS, flagged_8k

NAMES = {"pe": "price vs profit (P/E)", "pfcf": "price vs spare cash (P/FCF)", "evEbitda": "EV/EBITDA",
         "pb": "price vs book value (P/B)"}
REV_UP = 0.20          # "higher than a year earlier" run: by 20% or more in each quarter
SHARES = 0.05          # share count change worth noting (either way)
INSIDER_SALES = 10     # open-market sales in 12 months worth noting
DEBT = 0.5             # total debt up or down by half or more in a year


def _n(f, k="money"):
    return {"n": f["v"], "k": k, "p": f.get("p") or (f.get("s") or [None])[-1], "c": f.get("c") or False}


def _pct(g, p):
    return {"dir": "up" if g > 0 else "down", "text": f"{'up' if g > 0 else 'down'} {abs(g) * 100:.1f}%", "p": p,
            "c": "Calculated: change vs the same quarter a year earlier"}


def _when(q):
    return f"{q['label']} (ended {q['end']})" if q.get("end") else q["label"]


def _run(qs, test):
    """How many of the latest quarters in a row pass `test` (on the revenue change vs a year earlier)."""
    n = 0
    for q in reversed(qs):
        g = ((q.get("growth") or {}).get("revenue") or {}).get("yoy")
        if g is None or not test(g):
            break
        n += 1
    return n


def closer_look(fin: dict, kind: str, ins: dict | None, val: dict | None, subs: dict, today: date,
                why: dict | None = None, guidance_rows: list | None = None) -> list[dict]:
    """[{"section", "parts"}] in a fixed order. Empty when none of the rules applies."""
    out = []
    qs = fin.get("quarterly", [])
    last = qs[-1] if qs else None
    # 1. revenue: lower than a year earlier in each of at least the last 3 quarters, or higher by 20%+ in each
    for test, word in ((lambda g: g < -0.0005, "lower"), (lambda g: g >= REV_UP, "at least 20% higher")):
        n = _run(qs, test)
        if n >= 3:
            g = qs[-1]["growth"]["revenue"]["yoy"]
            out.append({"id": "revenue-lower" if word == "lower" else "revenue-higher", "section": "growing", "parts": [f"Revenue was {word} than a year earlier in each of the last {n} quarters "
                        f"({qs[-n]['label']} to {qs[-1]['label']}{', which ended ' + qs[-1]['end'] if qs[-1].get('end') else ''}); "
                        "in the latest quarter it was ",
                        _pct(g, (qs[-1]["values"].get("revenue") or {}).get("p")), "."]})
    if last:
        t = last.get("ttm") or {}
        ya = next((q for q in qs if q["fy"] == last["fy"] - 1 and q["q"] == last["q"]), None)
        ty = (ya or {}).get("ttm") or {}
        # 2. 12-month result changed from profit to loss or back
        ni, niy = t.get("netIncome"), ty.get("netIncome")
        if ni and niy and (ni["v"] < 0) != (niy["v"] < 0):
            out.append({"id": "result-sign", "section": "profitable", "parts": [f"Over the 12 months to {_when(last)} the company had a ",
                        "loss" if ni["v"] < 0 else "profit", " of ", _n({**ni, "v": abs(ni["v"])}), "; in the 12 months a year earlier it had a ",
                        "loss" if niy["v"] < 0 else "profit", " of ", _n({**niy, "v": abs(niy["v"])}), "."]})
        # 3. free cash flow changed from positive to negative or back
        f, fy = t.get("fcf"), ty.get("fcf")
        if kind != "bank" and f and fy and (f["v"] < 0) != (fy["v"] < 0):
            out.append({"id": "fcf-sign", "section": "cash", "parts": [f"Free cash flow over the 12 months to {_when(last)} was ", _n(f),
                        ", compared with ", _n(fy), " in the 12 months a year earlier."]})
        # 4. net income much higher than operating cash flow (more than 1.5 times)
        ocf = t.get("ocf")
        if kind != "bank" and ni and ocf and ni["v"] > 0 and ni["v"] > 1.5 * ocf["v"]:
            out.append({"id": "income-vs-cash", "section": "cash", "parts": [f"Over the 12 months to {_when(last)}, net income (", _n(ni),
                        ") was more than 1.5 times the cash the business brought in (operating cash flow ", _n(ocf), ")."]})
        # 5. net debt: debt became larger than cash, or smaller; or net debt up by half or more (and by 10%+ of equity)
        nd, ndy = last["values"].get("netDebt"), (ya or {}).get("values", {}).get("netDebt")
        eq = (last["values"].get("equity") or {}).get("v")
        cash_note = " (cash here is cash and cash equivalents only; short-term investments are not counted)."
        if kind != "bank" and nd and ndy:
            if (ndy["v"] < 0) != (nd["v"] < 0):
                out.append({"id": "debt-vs-cash", "section": "owes", "parts": [f"Total debt became {'larger' if nd['v'] >= 0 else 'smaller'} than cash "
                            f"in the year to {_when(last)}: net debt (debt minus cash) went from ", _n(ndy), " to ", _n(nd), cash_note]})
            elif ndy["v"] > 0 and nd["v"] > 1.5 * ndy["v"] and (not eq or eq <= 0 or nd["v"] - ndy["v"] > 0.1 * eq):
                out.append({"id": "net-debt-up", "section": "owes", "parts": [f"Net debt (debt minus cash) rose from ", _n(ndy), " to ", _n(nd),
                            f" in the year to {_when(last)}", cash_note]})
        # 5b. total debt up or down by half or more in a year (a change of more than 2% of total assets) — also when cash still exceeds
        #     debt, so a big change in borrowing is not hidden by a large cash balance
        td, tdy = last["values"].get("totalDebt"), (ya or {}).get("values", {}).get("totalDebt")
        if kind != "bank" and td and tdy and tdy["v"] > 0 and not any(o["section"] == "owes" for o in out):
            ch = td["v"] / tdy["v"] - 1
            assets = (last["values"].get("assets") or {}).get("v")
            if abs(ch) >= DEBT and (not assets or assets <= 0 or abs(td["v"] - tdy["v"]) > 0.02 * assets):
                out.append({"id": "total-debt-up" if ch > 0 else "total-debt-down", "section": "owes", "parts": [
                    f"Total debt {'rose' if ch > 0 else 'fell'} from ", _n(tdy), " to ", _n(td), f" in the year to {_when(last)}: ",
                    {"dir": "up" if ch > 0 else "down", "text": f"{'up' if ch > 0 else 'down'} {abs(ch) * 100:.0f}%", "p": td.get("p"),
                     "c": "Calculated: change vs the same quarter-end a year earlier"}, "."]})
        # 6. diluted share count changed by 5% or more in a year (no reason is given: the data does not state one)
        sq = next((q for q in reversed(qs[-2:]) if ((q.get("growth") or {}).get("dilutedShares") or {}).get("yoy") is not None), None)
        sh = ((sq or {}).get("growth") or {}).get("dilutedShares") or {}
        if sq and abs(sh["yoy"]) >= SHARES:
            out.append({"id": "shares-up" if sh["yoy"] > 0 else "shares-down", "section": "shares", "parts": [f"The diluted share count (weighted average) for {_when(sq)} was ",
                        _pct(sh["yoy"], (sq["values"].get("dilutedShares") or {}).get("p")), " compared with the same quarter a year earlier."]})
    # 6b. stock-based pay: 10% of revenue or more, or a change of 3 percentage points or more in a year (12 months)
    if last:
        t, ty = last.get("ttm") or {}, ((ya or {}).get("ttm") or {}) if qs else {}
        s, r, sy, ry = t.get("sbc"), t.get("revenue"), ty.get("sbc"), ty.get("revenue")
        if s and r and r["v"] > 0:
            share = s["v"] / r["v"]
            prev = sy["v"] / ry["v"] if sy and ry and ry["v"] > 0 else None
            if share >= 0.10 or (prev is not None and abs(share - prev) >= 0.03):
                out.append({"id": "sbc-high" if share >= 0.10 else ("sbc-up" if share > prev else "sbc-down"), "section": "profitable",
                            "parts": [f"Stock-based pay over the 12 months to {_when(last)} was ",
                                      {"n": share, "k": "pct", "p": s.get("p"), "c": "Calculated: stock-based pay ÷ revenue, last 12 months"},
                                      " of revenue", *([" (", {"n": prev, "k": "pct", "p": sy.get("p"), "c": "Calculated: the 12 months before"},
                                                        " in the 12 months before)"] if prev is not None else []), "."]})
    # 7. 8-K items the company itself reported
    for d, c, a in sorted(flagged_8k(subs, today), reverse=True):
        out.append({"id": f"8k-{a}-{c}", "section": "recent", "parts": [f"8-K report filed {d}: Item {c} ({FLAG_ITEMS[c]}) — ",
                    {"n": 0, "k": "link", "p": a, "c": False, "text": "open the filing"}, "."]})
    # 7a. the latest reported period's revenue was outside the company's own outlook range
    tr = [t for t in guidance_rows or [] if t.get("result")]
    same_kind = [t for t in tr[1:] if tr and t["period"].startswith("Q") == tr[0]["period"].startswith("Q") and t["period"] != tr[0]["period"]]
    # only when it differs from the period before (a company that is usually above its range is not flagged every time)
    if tr and tr[0]["result"] != "within" and (not same_kind or same_kind[0]["result"] != tr[0]["result"]):
        g = tr[0]
        out.append({"id": f"guidance-{g['period']}-{g['result']}", "section": "guidance", "parts": [
            f"Revenue for {g['period']} (", {"n": g["actual"]["v"], "k": "money", "p": g["actual"].get("p"), "c": g["actual"].get("c") or False},
            f") was {g['result']} the range the company itself gave in its earnings release of {g['filed']} (",
            {"n": g["low"], "k": "money", "p": g.get("accn"), "c": False}, " to ", {"n": g["high"], "k": "money", "p": g.get("accn"), "c": False}, ")."]})
    # 7b. the latest 10-K added several new risk headings (Item 1A)
    r = (why or {}).get("risks") or {}
    if (r.get("addedCount") or 0) >= 3:
        out.append({"id": f"risks-{r['source'].get('accn', r['period'])}", "section": "risks", "parts": [
            f"An automatic comparison could not match {r['addedCount']} risk headings in the latest 10-K ({r['period']}) to a heading "
            f"in the year before (and {r['removedCount']} from the year before to one now) — ",
            {"n": 0, "k": "link", "p": r["source"].get("accn"), "c": False, "text": "open the 10-K"}, "."]})
    # 8. insiders: any open-market purchases, or many open-market sales, in 12 months
    tot = ((ins or {}).get("totals") or {}).get("12") or {}
    b, sl = tot.get("buys") or {}, tot.get("sales") or {}
    if b.get("count") or (sl.get("count") or 0) >= INSIDER_SALES:
        part = lambda x, word: [f"{x.get('count', 0)} open-market {word}{'s' if x.get('count', 0) != 1 else ''}"] + (
            [" (", {"n": x.get("value") or 0, "k": "money", "p": None, "c": "Calculated: sum of the Form 4 values"},
             f", by {x['people']} {'people' if x['people'] != 1 else 'person'})" if x.get("people") else ")"] if x.get("count") else [])
        out.append({"id": "insiders", "section": "insiders", "parts": ["Insiders in the last 12 months: "] + part(b, "purchase") + [", "]
                    + part(sl, "sale") + ["."]})
    # 9. a valuation ratio outside every one of its last 5 years (at least 4 years with a figure)
    for key, r in ((val or {}).get("ratios") or {}).items():
        o, last_v = r.get("own5"), r.get("latest") or {}
        if key in NAMES and o and o.get("outside") and o["n"] >= 4 and last_v.get("v") is not None:
            out.append({"id": f"ratio-{key}-{o['outside']}", "section": "valuation", "parts": [f"On {last_v['date']} (public float on the 10-K cover) the {NAMES[key]} was ",
                        {"n": last_v["v"], "k": "x", "p": last_v.get("p"), "c": "Calculated: see the valuation section for the formula"},
                        f", {'lower' if o['outside'] == 'below' else 'higher'} than in any of its {o['n']} earlier years with a figure "
                        f"({o['from']}–{o['to']})."]})
    seen, uniq = set(), []
    for o in out:  # e.g. an 8-K that lists the same item twice
        if o["id"] not in seen:
            seen.add(o["id"])
            uniq.append(o)
    return uniq


def merge_history(old: dict | None, current: list[dict], today: str, unchecked: tuple = ()) -> dict:
    """Keep every flag ever shown (never deleted), like the Findings log: active ones are refreshed with the latest
    wording; ones no longer flagged are marked ended with the date; returning ones become active again.
    `unchecked`: id prefixes whose rule could not be checked this time (e.g. insider data could not be read):
    their items are left exactly as they were, so a temporary problem is never recorded as a change."""
    hist = {h["id"]: h for h in ((old or {}).get("items") or []) if isinstance(h, dict) and h.get("id")}
    seen = set()
    for c in current:
        seen.add(c["id"])
        h = hist.get(c["id"])
        if not h:
            hist[c["id"]] = {**c, "status": "active", "firstSeen": today, "lastConfirmed": today}
            continue
        if h.get("status") != "active":
            h.setdefault("earlier", []).append({"firstSeen": h.get("firstSeen"), "endedOn": h.get("endedOn")})
            h["firstSeen"] = today
        h.update({**c, "status": "active", "lastConfirmed": today})
        h.pop("endedOn", None)
    for cid, h in hist.items():
        if cid not in seen and h.get("status") == "active" and not cid.startswith(tuple(unchecked)):
            h.update({"status": "ended", "endedOn": today})
    active = sorted((h for h in hist.values() if h.get("status") == "active"), key=lambda h: h.get("firstSeen") or "")
    ended = sorted((h for h in hist.values() if h.get("status") != "active"), key=lambda h: h.get("endedOn") or "", reverse=True)
    return {"items": active + ended}
