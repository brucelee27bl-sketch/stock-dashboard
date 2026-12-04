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


def closer_look(fin: dict, kind: str, ins: dict | None, val: dict | None, subs: dict, today: date) -> list[dict]:
    """[{"section", "parts"}] in a fixed order. Empty when none of the rules applies."""
    out = []
    qs = fin.get("quarterly", [])
    last = qs[-1] if qs else None
    # 1. revenue: lower than a year earlier in each of at least the last 3 quarters, or higher by 20%+ in each
    for test, word in ((lambda g: g < -0.0005, "lower"), (lambda g: g >= REV_UP, "at least 20% higher")):
        n = _run(qs, test)
        if n >= 3:
            g = qs[-1]["growth"]["revenue"]["yoy"]
            out.append({"section": "growing", "parts": [f"Revenue was {word} than a year earlier in each of the last {n} quarters "
                        f"({qs[-n]['label']} to {_when(qs[-1])}); in the latest quarter it was ",
                        _pct(g, (qs[-1]["values"].get("revenue") or {}).get("p")), "."]})
    if last:
        t = last.get("ttm") or {}
        ya = next((q for q in qs if q["fy"] == last["fy"] - 1 and q["q"] == last["q"]), None)
        ty = (ya or {}).get("ttm") or {}
        # 2. 12-month result changed from profit to loss or back
        ni, niy = t.get("netIncome"), ty.get("netIncome")
        if ni and niy and (ni["v"] < 0) != (niy["v"] < 0):
            out.append({"section": "profitable", "parts": [f"Over the 12 months to {_when(last)} the company had a ",
                        "loss" if ni["v"] < 0 else "profit", " of ", _n({**ni, "v": abs(ni["v"])}), "; in the 12 months a year earlier it had a ",
                        "loss" if niy["v"] < 0 else "profit", " of ", _n({**niy, "v": abs(niy["v"])}), "."]})
        # 3. free cash flow changed from positive to negative or back
        f, fy = t.get("fcf"), ty.get("fcf")
        if kind != "bank" and f and fy and (f["v"] < 0) != (fy["v"] < 0):
            out.append({"section": "cash", "parts": [f"Free cash flow over the 12 months to {_when(last)} was ", _n(f),
                        ", compared with ", _n(fy), " in the 12 months a year earlier."]})
        # 4. net income much higher than operating cash flow (more than 1.5 times)
        ocf = t.get("ocf")
        if kind != "bank" and ni and ocf and ni["v"] > 0 and ni["v"] > 1.5 * ocf["v"]:
            out.append({"section": "cash", "parts": [f"Over the 12 months to {_when(last)}, net income (", _n(ni),
                        ") was more than 1.5 times the cash the business brought in (operating cash flow ", _n(ocf), ")."]})
        # 5. net debt: debt became larger than cash, or smaller; or net debt up by half or more (and by 10%+ of equity)
        nd, ndy = last["values"].get("netDebt"), (ya or {}).get("values", {}).get("netDebt")
        eq = (last["values"].get("equity") or {}).get("v")
        cash_note = " (cash here is cash and cash equivalents only; short-term investments are not counted)."
        if kind != "bank" and nd and ndy:
            if (ndy["v"] < 0) != (nd["v"] < 0):
                out.append({"section": "owes", "parts": [f"Total debt became {'larger' if nd['v'] >= 0 else 'smaller'} than cash "
                            f"in the year to {_when(last)}: net debt (debt minus cash) went from ", _n(ndy), " to ", _n(nd), cash_note]})
            elif ndy["v"] > 0 and nd["v"] > 1.5 * ndy["v"] and (not eq or eq <= 0 or nd["v"] - ndy["v"] > 0.1 * eq):
                out.append({"section": "owes", "parts": [f"Net debt (debt minus cash) rose from ", _n(ndy), " to ", _n(nd),
                            f" in the year to {_when(last)}", cash_note]})
        # 6. diluted share count changed by 5% or more in a year (no reason is given: the data does not state one)
        sh = (last.get("growth") or {}).get("dilutedShares") or {}
        if sh.get("yoy") is not None and abs(sh["yoy"]) >= SHARES:
            out.append({"section": "shares", "parts": [f"The diluted share count (weighted average) for {_when(last)} was ",
                        _pct(sh["yoy"], (last["values"].get("dilutedShares") or {}).get("p")), " compared with the same quarter a year earlier."]})
    # 7. 8-K items the company itself reported
    for d, c, a in sorted(flagged_8k(subs, today), reverse=True):
        out.append({"section": "recent", "parts": [f"8-K report filed {d}: Item {c} ({FLAG_ITEMS[c]}) — ",
                    {"n": 0, "k": "link", "p": a, "c": False, "text": "open the filing"}, "."]})
    # 8. insiders: any open-market purchases, or many open-market sales, in 12 months
    tot = ((ins or {}).get("totals") or {}).get("12") or {}
    b, sl = tot.get("buys") or {}, tot.get("sales") or {}
    if b.get("count") or (sl.get("count") or 0) >= INSIDER_SALES:
        part = lambda x, word: [f"{x.get('count', 0)} open-market {word}{'s' if x.get('count', 0) != 1 else ''}"] + (
            [" (", {"n": x.get("value") or 0, "k": "money", "p": None, "c": "Calculated: sum of the Form 4 values"},
             f", by {x['people']} {'people' if x['people'] != 1 else 'person'})" if x.get("people") else ")"] if x.get("count") else [])
        out.append({"section": "insiders", "parts": ["Insiders in the last 12 months: "] + part(b, "purchase") + [", "]
                    + part(sl, "sale") + ["."]})
    # 9. a valuation ratio outside every one of its last 5 years (at least 4 years with a figure)
    for key, r in ((val or {}).get("ratios") or {}).items():
        o, last_v = r.get("own5"), r.get("latest") or {}
        if key in NAMES and o and o.get("outside") and o["n"] >= 4 and last_v.get("v") is not None:
            out.append({"section": "valuation", "parts": [f"On {last_v['date']} (public float on the 10-K cover) the {NAMES[key]} was ",
                        {"n": last_v["v"], "k": "x", "p": last_v.get("p"), "c": "Calculated: see the valuation section for the formula"},
                        f", {'lower' if o['outside'] == 'below' else 'higher'} than in any of its {o['n']} earlier years with a figure "
                        f"({o['from']}–{o['to']})."]})
    return out
