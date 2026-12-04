"""Plain-English story for each company page, generated from the filing data.

Rules: facts only, neutral words (up / down / higher / lower), every number links to its
filing, no opinions or predictions. Reasons are only given when the filing data itself
shows them (e.g. a tax benefit line, a gain on investments) or in the company's own quoted
words. A sentence is a list of parts:
  "text"                                         plain words
  {"n": value, "k": kind, "p": accn, "c": note}   a number (linked to its filing; c = how it was Calculated)
  {"term": key, "text": "net income"}             a glossary word (ⓘ pop-up on the site)
Sentences whose figures are missing are left out (never estimated).
"""
from __future__ import annotations

import re
from datetime import date, timedelta

from scripts.filing_text import split_sentences

PLAIN_8K = {
    "1.01": "Signed a major agreement",
    "1.02": "Ended a major agreement",
    "1.05": "Cybersecurity incident",
    "2.01": "Completed an acquisition or sale of assets",
    "2.02": "Financial results",
    "2.03": "New debt or similar obligation",
    "2.05": "Exit or restructuring costs (for example job cuts)",
    "2.06": "Major write-down (impairment)",
    "3.01": "Stock-exchange listing notice",
    "3.02": "Shares issued without public registration",
    "4.01": "Change of auditor",
    "4.02": "Earlier financial statements should no longer be relied on",
    "5.01": "Change in control",
    "5.02": "Directors or senior officers (changes or pay)",
    "5.03": "Change to bylaws (company rules) or fiscal year",
    "5.07": "Shareholder vote results",
    "7.01": "Information shared with investors",
    "8.01": "Other event",
}
PLAIN_FORM = {
    "10-K": "Annual report", "10-K/A": "Amended annual report",
    "10-Q": "Quarterly report", "10-Q/A": "Amended quarterly report",
    "DEF 14A": "Proxy statement (annual meeting, board elections, executive pay)",
    "SC 13G": "A large shareholder (5% or more) reported its stake",
    "SC 13G/A": "A large shareholder (5% or more) updated its stake",
    "SC 13D": "An active large shareholder (5% or more) reported its stake",
    "SC 13D/A": "An active large shareholder (5% or more) updated its stake",
    "SCHEDULE 13G": "A large shareholder (5% or more) reported its stake",
    "SCHEDULE 13G/A": "A large shareholder (5% or more) updated its stake",
    "SCHEDULE 13D": "An active large shareholder (5% or more) reported its stake",
    "SCHEDULE 13D/A": "An active large shareholder (5% or more) updated its stake",
    "S-8": "Registered shares for employee stock plans",
    "S-1": "Registration of securities for sale", "S-3": "Registration of securities for possible future sale",
    "S-3ASR": "Registration of securities for possible future sale",
}
INSIDER_FORMS = {"3", "4", "5", "144", "3/A", "4/A", "5/A"}
BIG = 0.2  # an item is "a big part" of net income when it is at least 20% of it


# ---- part builders ------------------------------------------------------------------------
def N(f: dict | None, kind: str = "money"):
    if not f:
        return None
    return {"n": f["v"], "k": kind, "p": f.get("p") or f["s"][-1], "c": f.get("c") or False}


def NA(f: dict | None, kind: str = "money"):
    """The absolute value of a figure (for 'a loss of $X', 'a benefit of $X')."""
    n = N(f, kind)
    return {**n, "n": abs(n["n"])} if n else None


BIG_CHANGE = 0.20  # a change of 20% or more vs a year earlier is highlighted (user's choice, 2026-12-02)


def D(direction: str, size: float):
    """A direction part ("up 12.3%"): shown with an arrow and a direction colour (not good/bad),
    and a "big change" badge when the change is 20% or more."""
    shown = round(size * 100, 1)
    if shown == 0:
        return "unchanged"
    return {"dir": direction, "text": f"{direction} {shown:.1f}%", "big": shown >= BIG_CHANGE * 100}


def T(key: str, text: str):
    return {"term": key, "text": text}


def _ok(parts):
    """Drop a sentence if any of its numbers is missing."""
    return None if parts is None or any(p is None for p in parts) else parts


def change(cur: dict, prior: dict, kind: str = "money", base_words: str = "a year earlier"):
    """'up 12.3% from $1.0B a year earlier' / 'down …' / 'compared with … a year earlier'."""
    if not cur or not prior:
        return None
    a, b = cur["v"], prior["v"]
    if b > 0 and a >= 0 and abs(a / b - 1) <= 5:
        if a == b:
            return ["unchanged from ", N(prior, kind), f" {base_words}"]
        word = "up" if a > b else "down"
        return [D(word, abs(a / b - 1)), " from ", N(prior, kind), f" {base_words}"]
    return ["compared with ", N(prior, kind), f" {base_words}"]


def flat(*items):
    """Join text, numbers and (nested) lists into one sentence; None if a required part is missing."""
    out = []
    for x in items:
        if x is None:
            return None
        if isinstance(x, list):
            inner = flat(*x)
            if inner is None:
                return None
            out.extend(inner)
        else:
            out.append(x)
    return out


def opt(cond, *items):
    """Optional clause: included only when cond is truthy (and its parts exist)."""
    return flat(*items) or [] if cond else []


def money_word(f: dict) -> list:
    """'a profit of $X' / 'a loss of $X'."""
    return ["a profit of ", N(f)] if f["v"] >= 0 else ["a loss of ", NA(f)]


# ---- helpers on the data ---------------------------------------------------------------------
def _year_ago(qs, row):
    return next((q for q in qs if q["fy"] == row["fy"] - 1 and q["q"] == row["q"]), None)


def _dates(row):
    return f"{row['start']} to {row['end']}" if row.get("start") else f"ended {row['end']}"


def _chart_quarters(qs, key, n=20, src="values", calc_flag=True):
    out = []
    for q in qs[-n:]:
        f = q.get(src, {}).get(key)
        out.append({"x": q["label"], "y": f["v"] if f else None, "p": (f or {}).get("p"),
                    "calc": bool(calc_flag and f and f.get("c")), "end": q["end"]})
    return out


def _ytd(qs, key):
    """Year-to-date total of the current fiscal year's quarters (all must be reported)."""
    last = qs[-1]
    rows = [q for q in qs if q["fy"] == last["fy"]]
    if not rows or [q["q"] for q in rows] != list(range(1, last["q"] + 1)):
        return None
    facts = [q["values"].get(key) for q in rows]
    if not all(facts):
        return None
    newest = max(facts, key=lambda f: (f["filed"], f.get("p", "")))
    return {"v": sum(f["v"] for f in facts), "s": sorted({a for f in facts for a in f["s"]}),
            "p": newest.get("p"), "filed": newest["filed"],
            "c": f"Calculated: sum of Q1 to Q{last['q']} FY{last['fy']}", "n": last["q"]}


# ---- sections ------------------------------------------------------------------------------
def growing(fin):
    qs = fin["quarterly"]
    last = qs[-1]
    ya = _year_ago(qs, last)
    rev, rev_ya = last["values"].get("revenue"), (ya or {}).get("values", {}).get("revenue")
    s = [_ok(flat(T("revenue", "Revenue"), " was ", N(rev), f" in {last['label']} ({_dates(last)})",
                  opt(change(rev, rev_ya), ", ", change(rev, rev_ya)), "."))]
    t, t_ya = last.get("ttm", {}).get("revenue"), (ya or {}).get("ttm", {}).get("revenue")
    if t:
        ch = change(t, t_ya, base_words="in the 12 months before")
        s.append(_ok(flat("Over the ", T("ttm", "last 12 months"), ", revenue added up to ", N(t), opt(ch, ", ", ch), ".")))
    streak, direction = 0, None
    for q in reversed(qs):
        g = q.get("growth", {}).get("revenue", {})
        if "revenue" not in q["values"] or g.get("yoyFrom") is None or q["values"]["revenue"]["v"] == g["yoyFrom"]:
            break
        d = "higher" if q["values"]["revenue"]["v"] > g["yoyFrom"] else "lower"
        if direction and d != direction:
            break
        direction = d
        streak += 1
    if streak >= 2:
        s.append([f"Revenue has been {direction} than in the same quarter a year earlier for {streak} "
                  f"quarters in a row (since {qs[-streak]['label']})."])
    if fin["annual"]:
        a = fin["annual"][-1]
        pa = next((x for x in fin["annual"] if x["fy"] == a["fy"] - 1), None)
        ra, rp = a["values"].get("revenue"), (pa or {}).get("values", {}).get("revenue")
        ch = change(ra, rp, base_words=f"in FY{a['fy'] - 1}")
        s.append(_ok(flat("In its last full ", T("fiscal_year", "fiscal year"), f" (FY{a['fy']}), revenue was ",
                          N(ra), opt(ch, ", ", ch), ".")))
        c5 = a["values"].get("revenueCagr5")
        if c5:
            s.append(_ok(flat(f"Over the 5 years to FY{a['fy']}, revenue grew by an average of ",
                              N(c5, "pct"), " a year (", T("cagr", "compound annual growth"), ").")))
    return {"id": "growing", "question": "Is it growing?",
            "terms": ["revenue", "ttm", "fiscal_year", "cagr", "calculated"],
            "sentences": [x for x in s if x],
            "chart": {"title": "Revenue each quarter (last 5 years)", "type": "bar", "kind": "money",
                      "points": _chart_quarters(qs, "revenue")}}


def one_offs(v: dict, label: str) -> list:
    """Sentences naming big items outside the main business, only from lines in the filing data."""
    ni, op, pre, tax = v.get("netIncome"), v.get("operatingIncome"), v.get("pretaxIncome"), v.get("incomeTax")
    out = []
    if not ni or abs(ni["v"]) < 1:
        return out
    big = lambda f: f is not None and abs(f["v"]) >= BIG * abs(ni["v"])
    if tax and tax["v"] < 0 and big(tax):
        out.append(flat(f"In {label} the ", T("income_tax", "income tax"), " line added ", NA(tax),
                        " to net income (an ", T("tax_benefit", "income tax benefit"), ") instead of reducing it",
                        opt(pre, "; ", T("pretax_income", "income before taxes"), " was ", N(pre)), "."))
        va = v.get("valuationAllowance")
        if va and va["v"] < 0 and abs(va["v"]) >= 0.5 * abs(tax["v"]):
            out.append(flat("The company's tax figures show this came mainly from releasing a ",
                            T("valuation_allowance", "valuation allowance"), " of ", NA(va),
                            " — an accounting entry, not cash received."))
    if op and pre and big({"v": pre["v"] - op["v"]}):
        gains = v.get("investmentGains")
        diff = "added" if pre["v"] > op["v"] else "took away"
        out.append(flat("Items outside the main business ", diff, " a large amount: ",
                        T("operating_income", "operating income"), " was ", N(op), ", while ",
                        T("pretax_income", "income before taxes"), " was ", N(pre), ".",
                        opt(big(gains), " This includes a ", "gain" if (gains or {}).get("v", 0) >= 0 else "loss",
                            " on investments of ", NA(gains), ".")))
    return [x for x in out if _ok(x)]


def profitable(fin, kind, why=None):
    qs = fin["quarterly"]
    last = qs[-1]
    ya = _year_ago(qs, last)
    v, vy = last["values"], (ya or {}).get("values", {})
    s, notes = [], one_offs(v, last["label"])
    if notes and ((why or {}).get("explanations") or {}).get("items"):
        topics = {i["topic"] for i in why["explanations"]["items"]}
        if topics & {"other", "tax"}:
            notes.append(["The company's own explanation of these items is quoted under \"Why did the results change?\" below."])
    ni = v.get("netIncome")
    if ni:
        s.append(flat(f"In {last['label']} the company reported ", T("net_income", "net income"), " of ", N(ni),
                      opt(vy.get("netIncome"), "; a year earlier it was ", N(vy.get("netIncome"))), "."))
    if v.get("netMargin"):
        m = v["netMargin"]["v"]
        cents = (f" — about {abs(m) * 100:.0f} cents of {'profit' if m >= 0 else 'loss'} for every $1 of revenue"
                 if not notes and abs(m) <= 1 else "")
        s.append(_ok(flat("That is a ", T("net_margin", "net margin"), " of ", N(v["netMargin"], "pct"), cents,
                          opt(vy.get("netMargin"), " (", N(vy.get("netMargin"), "pct"), " a year earlier)"),
                          " (see the note above)." if notes else ".")))
    if v.get("operatingMargin"):
        s.append(_ok(flat(T("operating_margin", "Operating margin"), " — profit from the main business, before "
                          "interest, taxes and other items, as a share of revenue — was ", N(v["operatingMargin"], "pct"),
                          opt(vy.get("operatingMargin"), ", compared with ", N(vy.get("operatingMargin"), "pct"),
                              " a year earlier"), ".")))
    t, ty = last.get("ttm", {}).get("netIncome"), (ya or {}).get("ttm", {}).get("netIncome")
    if t:
        s.append(_ok(flat("Over the last 12 months, net income was ", money_word(t),
                          opt(ty, "; in the 12 months before it was ", money_word(ty) if ty else None),
                          f" (this includes {last['label']}'s items noted above)." if notes else ".")))
    # stock-based pay (shares given to employees): a real cost that "adjusted" earnings often leave out
    ts, tys, tr, tyr = (last.get("ttm", {}).get("sbc"), (ya or {}).get("ttm", {}).get("sbc"),
                        last.get("ttm", {}).get("revenue"), (ya or {}).get("ttm", {}).get("revenue"))
    if ts and tr and tr["v"] > 0:
        sh = {"v": ts["v"] / tr["v"], "p": ts.get("p"), "c": "Calculated: stock-based pay ÷ revenue, last 12 months"}
        shy = {"v": tys["v"] / tyr["v"], "p": tys.get("p"), "c": "Calculated: stock-based pay ÷ revenue, the 12 months before"} \
            if tys and tyr and tyr["v"] > 0 else None
        s.append(_ok(flat(T("sbc", "Stock-based pay"), " (shares and options given to employees, a cost paid in shares instead of cash) "
                          "over the last 12 months was ", N(ts), ", or ", N(sh, "pct"), " of revenue",
                          opt(shy, " (", N(shy, "pct") if shy else None, " in the 12 months before)"), ".")))
    if kind != "bank":
        ay = [a for a in fin.get("annual", []) if a["values"].get("roic")]
        if ay:
            a1, a0 = ay[-1], (ay[-2] if len(ay) > 1 and ay[-2]["fy"] == ay[-1]["fy"] - 1 else None)
            s.append(_ok(flat(f"In {a1['label']} the ", T("roic", "return on invested capital"), " was ",
                              N(a1["values"]["roic"], "pct"),
                              opt(a0, f" ({a0['label'] if a0 else ''}: ", N(a0["values"]["roic"], "pct") if a0 else None, ")"),
                              " — operating profit after tax for every $1 of shareholders' equity and debt, minus cash"
                              + (" (below zero: an operating loss)." if a1["values"]["roic"]["v"] < 0 else "."))))
    return {"id": "profitable", "question": "Is it profitable?",
            "terms": ["net_income", "net_margin", "operating_income", "operating_margin", "pretax_income",
                      "income_tax", "tax_benefit", "valuation_allowance", "ttm", "sbc", "roic"],
            "notes": notes,
            "sentences": [x for x in s if x],
            "chart": {"title": "Net income each quarter (last 5 years)", "type": "bar", "kind": "money",
                      "points": _chart_quarters(qs, "netIncome")}}


def cash(fin):
    qs = fin["quarterly"]
    last = qs[-1]
    t = last.get("ttm", {})
    ty = (_year_ago(qs, last) or {}).get("ttm", {})
    s = []
    if t.get("ocf") and t.get("capex") and t.get("fcf"):
        s.append(flat("Over the last 12 months the business brought in ", N(t["ocf"]), " of cash from its "
                      "day-to-day operations (", T("ocf", "operating cash flow"), ") and spent ", N(t["capex"]),
                      " on buildings, equipment and similar long-term assets (", T("capex", "capital expenditures"),
                      "). What was left is ", T("fcf", "free cash flow"), ": ", N(t["fcf"]), "."))
        if ty.get("fcf"):
            ch = change(t["fcf"], ty["fcf"], base_words="in the 12 months before")
            s.append(_ok(flat("In the 12 months before, free cash flow was ", N(ty["fcf"]), ".") if ch[0] == "compared with "
                         else flat("Free cash flow was ", ch, ".")))
        if t.get("netIncome"):
            s.append(flat("For comparison, net income over the same 12 months was ", N(t["netIncome"]),
                          ". Cash and profit can differ because of timing and items that are not paid in cash."))
    else:
        a = fin["annual"][-1] if fin["annual"] else None
        av = a["values"] if a else {}
        if av.get("ocf") and av.get("capex") and av.get("fcf"):
            s.append(flat(f"In FY{a['fy']} the business brought in ", N(av["ocf"]), " from operations (",
                          T("ocf", "operating cash flow"), ") and spent ", N(av["capex"]), " on ",
                          T("capex", "capital expenditures"), ", leaving ", T("fcf", "free cash flow"), " of ",
                          N(av["fcf"]), ". (A 12-month total for the latest quarters is not available.)"))
    spend = [(k, w) for k, w in (("buybacks", "buying back its own shares"), ("acquisitions", "buying other businesses"))
             if t.get(k) and t[k]["v"] > 0]
    if spend:
        parts = ["Over the last 12 months it also spent "]
        for i, (k, w) in enumerate(spend):
            parts += ([" and "] if i else []) + [N(t[k]), f" {w}"]
        s.append(flat(*parts, "."))
    return {"id": "cash", "question": "Does it bring in cash?",
            "terms": ["ocf", "capex", "fcf", "net_income", "buybacks", "acquisitions", "ttm"],
            "sentences": [x for x in s if x],
            "chart": {"title": "Free cash flow over rolling 12-month periods (each bar = the 12 months to that quarter; Calculated)",
                      "type": "bar", "kind": "money", "allCalc": True,
                      "points": _chart_quarters(qs, "fcf", src="ttm", calc_flag=False)}}


def lending(fin):
    qs = fin["quarterly"]
    last = qs[-1]
    ya = _year_ago(qs, last)
    v, vy = last["values"], (ya or {}).get("values", {})
    s = []
    if v.get("deposits"):
        s.append(_ok(flat(f"At the end of {last['label']} customers had ", N(v["deposits"]), " in ",
                          T("deposits", "deposits"), " with the company",
                          opt(vy.get("deposits"), ", ", change(v["deposits"], vy.get("deposits"))), ".")))
    if v.get("netInterestIncome"):
        s.append(_ok(flat(T("net_interest_income", "Net interest income"),
                          " — interest earned on loans and investments minus interest paid — was ",
                          N(v["netInterestIncome"]), f" in {last['label']}",
                          opt(vy.get("netInterestIncome"), ", ", change(v["netInterestIncome"], vy.get("netInterestIncome"))), ".")))
    if v.get("noninterestIncome"):
        s.append(_ok(flat(T("noninterest_income", "Non-interest income"), " — fees and other income — was ",
                          N(v["noninterestIncome"]),
                          opt(vy.get("noninterestIncome"), ", ", change(v["noninterestIncome"], vy.get("noninterestIncome"))), ".")))
    if v.get("loansHeldForSale"):
        s.append(_ok(flat("It held ", N(v["loansHeldForSale"]), " of ", T("loans_hfs", "loans held for sale"),
                          opt(vy.get("loansHeldForSale"), ", ", change(v["loansHeldForSale"], vy.get("loansHeldForSale"))),
                          ". It also keeps other loans, which its balance sheet reports on separate lines (some under the "
                          "company's own labels, not in the standard SEC data) — see the balance sheet in its latest report.")))
    ocf = last.get("ttm", {}).get("ocf")
    if ocf:
        s.append(flat(*(["Over the last 12 months it used ", NA(ocf), " of cash in its operations ("]
                        if ocf["v"] < 0 else ["Over the last 12 months its operations brought in ", N(ocf), " of cash ("]),
                      T("ocf", "operating cash flow"), "). For a lender like this, operating cash flow includes loans it "
                      "makes in order to sell them later, so ", T("fcf", "free cash flow"), " is not shown."))
    return {"id": "lending", "question": "How is the lending business doing?",
            "terms": ["deposits", "net_interest_income", "noninterest_income", "loans_hfs", "loans_hfi", "ocf"],
            "sentences": [x for x in s if x],
            "chart": {"title": "Customer deposits at each quarter end (last 5 years)", "type": "line",
                      "kind": "money", "points": _chart_quarters(qs, "deposits")}}


def owes(fin, kind, why=None):
    qs = fin["quarterly"]
    last = qs[-1]
    ya = _year_ago(qs, last)
    v, vy = last["values"], (ya or {}).get("values", {})
    t = last.get("ttm", {})
    has_debt_line = any(r["values"].get("totalDebt") for r in fin["annual"] + qs)
    s = []
    if v.get("cash") and v.get("totalDebt"):
        s.append(flat(f"At the end of {last['label']} ({last['end']}) it had ", N(v["cash"]), " in ",
                      T("cash", "cash and cash equivalents"), " and ", N(v["totalDebt"]), " of ",
                      T("total_debt", "total debt"), "."))
        nd = v.get("netDebt")
        if nd:
            s.append(flat("That is ", NA(nd), " more cash than debt." if nd["v"] < 0 else " more debt than cash (",
                          *([] if nd["v"] < 0 else [T("net_debt", "net debt"), ")."])))
        if vy.get("cash") and vy.get("totalDebt"):
            s.append(flat("A year earlier: cash ", N(vy["cash"]), ", total debt ", N(vy["totalDebt"]), "."))
            rise = v["totalDebt"]["v"] - vy["totalDebt"]["v"]
            spend = [(k, w) for k, w in (("buybacks", "buying back its own shares"),
                                         ("acquisitions", "buying other businesses")) if t.get(k) and t[k]["v"] > 0]
            spent = sum(t[k]["v"] for k, _ in spend)
            # only put the two side by side when the spending is comparable in size to the debt increase
            if vy["totalDebt"]["v"] > 0 and rise > 0.25 * vy["totalDebt"]["v"] and spend and spent >= 0.5 * rise:
                parts = ["Debt rose by ", {"n": rise, "k": "money", "p": v["totalDebt"].get("p"),
                                           "c": "Calculated: total debt now − total debt a year earlier"},
                         " over the year. Over the same 12 months the company spent "]
                for i, (k, w) in enumerate(spend):
                    parts += ([" and "] if i else []) + [N(t[k]), f" {w}"]
                s.append(flat(*parts, "."))
    elif v.get("cash"):
        s.append(flat(f"At the end of {last['label']} ({last['end']}) it had ", N(v["cash"]), " in ",
                      T("cash", "cash and cash equivalents"), ".",
                      " Its balance sheet shows no debt (borrowed money)." if not has_debt_line else
                      " Total debt is not reported for this date."))
    if kind == "bank" and v.get("deposits"):
        s.append(flat("As a bank, it also holds ", N(v["deposits"]), " of customer ", T("deposits", "deposits"),
                      ", which fund its lending and are not counted as debt here."))
    if v.get("equity"):
        s.append(_ok(flat(T("equity", "Shareholders' equity"), " was ", N(v["equity"]),
                          opt(vy.get("equity"), ", ", change(v["equity"], vy.get("equity"))), ".")))
    pts_cash = _chart_quarters(qs, "cash")
    pts_debt = _chart_quarters(qs, "totalDebt")
    series = [{"name": "Cash and cash equivalents", "points": pts_cash}]
    if any(p["y"] is not None for p in pts_debt):
        series.append({"name": "Total debt", "points": pts_debt})
    title = ("Cash and total debt at each quarter end (last 5 years)" if len(series) > 1
             else "Cash and cash equivalents at each quarter end (last 5 years)")
    dq = []
    pr = (why or {}).get("proceeds") or {}
    for qt in pr.get("quotes") or []:
        dq.append(_q("What it said it used borrowed money for (latest report)", qt, pr.get("source")))
    up = (why or {}).get("useOfProceeds")
    if up:
        dq.append(_q(f"What it said it would use the money for ({up['source']['form']} prospectus filed "
                     f"{up['source']['filed']})", up["quote"], up["source"]))
    return {"id": "owes", "question": "What does it owe, and what does it have?", "quotes": dq,
            "terms": ["cash", "total_debt", "net_debt", "equity", "buybacks"] + (["deposits"] if kind == "bank" else []),
            "sentences": [x for x in s if x],
            "chart": {"title": title, "type": "line", "kind": "money", "series": series}}


def _shares_part(c):
    """Cover-page share count; counts given 'in millions' in the filing are shown as 'about N million'."""
    rounded = c["v"] >= 1e8 and c["v"] % 1_000_000 == 0
    return {"n": c["v"], "k": "sharesM" if rounded else "shares", "p": c["p"], "c": False}, rounded


def shares(fin, why=None):
    cs = fin.get("coverShares") or []
    qs = fin["quarterly"]
    s = []
    if cs:
        now = cs[-1]
        target = date.fromisoformat(now["date"]) - timedelta(days=365)
        older = [c for c in cs if date.fromisoformat(c["date"]) <= target + timedelta(days=45)]
        then = older[-1] if older else None
        pn, rn = _shares_part(now)
        s.append(["The company had ", pn, " ", T("shares_outstanding", "shares outstanding"),
                  f" on {now['date']} (as stated on the cover of its latest report"
                  + ("; the filing gives this figure rounded to the nearest million" if rn else "") + ")."])
        if then:
            pt, rt = _shares_part(then)
            ch = (now["v"] - then["v"]) / then["v"]
            word = "fewer" if ch < 0 else "more"
            s.append([f"On {then['date']} it had ", pt, f" — so there are now {'about ' if (rn or rt) else ''}"
                      f"{abs(ch) * 100:.1f}% {word} shares."])
            size = "a slightly " if abs(ch) < 0.05 else "a "
            if ch < 0:
                s.append([f"Fewer shares means each share is {size}larger slice of the company (often the "
                          "result of ", T("buybacks", "share buybacks"), ")."])
            elif ch > 0:
                s.append([f"More shares means each existing share is {size}smaller slice of the company (",
                          T("dilution", "dilution"), ")."])
    bb = qs[-1].get("ttm", {}).get("buybacks") if qs else None
    if bb and bb["v"] > 0:
        s.append(flat("Over the last 12 months it spent ", N(bb), " buying back its own shares."))
    elif qs:
        y = _ytd(qs, "buybacks")
        if y and y["v"] > 0:
            s.append(flat(f"In the first {y['n']} quarter{'s' if y['n'] > 1 else ''} of FY{qs[-1]['fy']} it spent ",
                          N(y), " buying back its own shares (a 12-month total is not available)."))
    pts = [{"x": c["date"], "y": c["v"], "p": c["p"], "calc": False, "end": c["date"]}
           for c in cs if c["date"] >= (date.fromisoformat(cs[-1]["date"]) - timedelta(days=5 * 366)).isoformat()] if cs else []
    ps = (why or {}).get("potentialShares") or {}
    pq = [_q("Shares that could be created in future (from its latest report)", qt, ps.get("source"))
          for qt in ps.get("quotes") or []]
    if pq:
        s.append(["The company's latest report also describes rights that could create a large number of new "
                  "shares (each is at least 5% of the shares outstanding today) — quoted below."])
    return {"id": "shares", "question": "Is the share count going up or down?", "quotes": pq,
            "terms": ["shares_outstanding", "buybacks", "dilution"],
            "sentences": [x for x in s if x],
            "chart": {"title": "Shares outstanding (from each report's cover page, last 5 years)", "type": "line",
                      "kind": "shares", "time": True, "points": pts}}


def recent(filings, today: date, quotes: dict | None = None, days: int = 90):
    """Recent company reports in plain words, each with the filing's own first sentence quoted."""
    quotes = quotes or {}
    cutoff = (today - timedelta(days=days)).isoformat()
    items, insider = [], 0
    for f in filings:
        if f["filed"] < cutoff:
            continue
        if f["form"] in INSIDER_FORMS:
            insider += 1
            continue
        q = quotes.get(f["accn"]) or {}
        if f["form"].startswith("8-K"):
            codes = [i["code"] for i in f.get("items", []) if i["code"] in PLAIN_8K]
            events = [{"label": PLAIN_8K[c], "code": c, "quote": (q.get("items") or {}).get(c)} for c in codes]
            if any(e["quote"] for e in events):
                events = [e for e in events if e["quote"]]
            title = "Event report (8-K)" + (" — amended" if f["form"] == "8-K/A" else "")
        else:
            label = PLAIN_FORM.get(f["form"])
            if not label:
                continue
            period = (f" for the period ending {f['reportDate']}" if f.get("reportDate")
                      and f["form"] in ("10-K", "10-Q", "10-K/A", "10-Q/A") else "")
            reg = q.get("registration") or ""
            if f["form"].startswith(("S-1", "S-3")) and re.search(r"selling (stock|share|security)holders?", reg, re.I):
                label = "Registration of shares that existing shareholders may resell"
            title = f"{label} ({f['form']}){period}"
            events = [{"label": "", "code": "", "quote": reg}] if reg else []
        items.append({"date": f["filed"], "form": f["form"], "title": title, "events": events, "url": f.get("url")})
    return {"id": "recent", "question": "What happened recently?",
            "terms": ["form_10k", "form_10q", "form_8k"],
            "items": items, "insiderCount": insider, "days": days}


# ---- Phase 2: insiders, large shareholders, guidance (see scripts/insiders.py) --------------------------
def guidance_section(ins: dict | None, fin: dict | None = None):
    g = (ins or {}).get("guidance")
    if not g or not g.get("url"):
        g = next((h for h in (ins or {}).get("guidanceHistory") or [] if h.get("url")), None)  # an earlier release
        if not g:
            return None
    sec = _guidance_quote(g)
    try:
        from scripts.guidance import track
        rows = track((ins or {}).get("guidanceHistory") or [], fin or {})
    except Exception:  # an optional table: never blocks the section
        rows = []
    if rows:
        sec["track"] = rows
    return sec


def _guidance_quote(g: dict) -> dict:
    src = {"accn": g["accn"], "form": "8-K (earnings release, exhibit 99.1)", "filed": g["filed"], "url": g["url"]}
    if not g.get("text"):
        return {"id": "guidance", "question": "What does the company expect?", "terms": ["guidance", "form_8k"],
                "sentences": [["Its latest earnings release (filed " + g["filed"] + ") has no separate outlook section "
                               "that could be quoted — open the release to read it."]], "quotes": [], "src": src}
    has_figures = re.search(r"\$\s?[\d.,]+|\d\s?%|\d\s?(million|billion)", g["text"], re.I)
    note = ("The forecast figures are in a table in the release — open it to see them." if not has_figures else
            "The release continues with forecast tables — open it to see them." if g["text"].rstrip().endswith(":") else None)
    return {"id": "guidance", "question": "What does the company expect?", "terms": ["guidance", "form_8k"],
            "intro": "The company's own forecast, quoted word for word from its latest earnings press release. "
                     "This is what the company says it expects — not a fact, and it can turn out differently.",
            "quotes": [_q("Outlook (the company's own words)", g["text"], src)], "sentences": [], "footnote": note,
            "forecast": True}


def group_trades(trades: list[dict]) -> list[dict]:
    """One row per filing and kind of trade: a single Form 4 often reports many small fills of one sale.
    Shares and value are added up; the price is the share-weighted average (Calculated), with the range."""
    groups: dict = {}
    for tr in trades:
        k = (tr["accn"], tr["code"], tr["owner"])
        g = groups.setdefault(k, {**tr, "shares": 0.0, "value": 0.0, "fills": 0, "prices": [], "dates": set()})
        g["shares"] += tr["shares"] or 0
        g["value"] += tr["value"] or 0
        g["fills"] += 1
        g["dates"].add(tr["date"])
        if tr["price"]:
            g["prices"].append(tr["price"])
    out = []
    for g in groups.values():
        g["price"] = (g["value"] / g["shares"]) if g["shares"] and g["value"] else None
        g["priceLow"], g["priceHigh"] = (min(g["prices"]), max(g["prices"])) if g["prices"] else (None, None)
        g["date"] = max(g["dates"])
        g["value"] = g["value"] or None
        del g["prices"], g["dates"]
        out.append(g)
    return sorted(out, key=lambda g: (g["date"], g["accn"]), reverse=True)


def insiders_section(ins: dict | None):
    if not ins or not (ins.get("trades") or ins.get("proposed")):
        return None
    t3, t12 = ins["totals"]["3"], ins["totals"]["12"]
    s = []

    def money(v):
        return {"n": v, "k": "money", "p": None, "c": "Calculated: sum of the trades reported on Form 4"}
    for label, t in (("last 3 months", t3), ("last 6 months", ins["totals"]["6"]), ("last 12 months", t12)):
        b, sl = t["buys"], t["sales"]
        parts = [f"In the {label}, insiders reported "]
        parts += ([f"{b['count']} open-market purchase{'s' if b['count'] != 1 else ''} worth ", money(b["value"])]
                  if b["count"] else ["no open-market purchases"])
        parts += [" and "]
        parts += ([f"{sl['count']} open-market sale{'s' if sl['count'] != 1 else ''} worth ", money(sl["value"]),
                   f" (by {sl['people']} {'person' if sl['people'] == 1 else 'people'})"] if sl["count"] else ["no open-market sales"])
        parts += ["."]
        if sl["count"] and sl.get("plannedValue"):
            parts += [" Of the sales, ", money(sl["plannedValue"]), " were marked on the form as made under a pre-arranged ",
                      T("plan_10b5_1", "10b5-1 trading plan"), "."]
        s.append(parts)
    s.append(["Awards, option or stock-unit exercises and shares withheld for tax are listed below but not counted as "
              "buying or selling, because they are not decisions to trade on the open market. Grants of options and stock "
              "units themselves (the second table of a Form 4) are not listed."])
    return {"id": "insiders", "question": "Are insiders buying or selling?",
            "terms": ["insider", "form_4", "plan_10b5_1", "form_144"], "sentences": s,
            "trades": group_trades(ins["trades"])[:60], "proposed": ins.get("proposed", [])[:15],
            "footnote": "Insiders are the company's directors, senior officers and owners of more than 10% of its shares. "
                        "Each row is one Form 4 filed with the SEC (a filing often reports one sale made in several "
                        "parts: the shares are added up and the price is the average). Click the value to open the filing. "
                        "If an insider filed a correction (Form 4/A), the corrected figures replace the original."}


def holders_section(ins: dict | None):
    if not ins or not (ins.get("holders") or ins.get("olderHolderFilings")):
        return None
    return {"id": "holders", "question": "Who owns 5% or more?", "terms": ["schedule_13g", "schedule_13d"],
            "sentences": [["Investors who own more than 5% of the company's shares must report it to the SEC. "
                           "These are the latest stakes as filed (passive investors file a 13G; investors who may try to "
                           "influence the company file a 13D). A joint filing lists each related holder with its own stake."]],
            "footnote": ("A stake below 5% (including 0%) means the holder's latest filing reports it is no longer above "
                         "5% — for example after selling, or after moving the shares to a related company that now files "
                         "for them.") if any(h.get("belowFive") for h in ins.get("holders", [])) else None,
            "holders": ins.get("holders", []), "olderHolderFilings": ins.get("olderHolderFilings", [])}


# ---- "why" sections: the company's own words and figures (see scripts/why.py) ------------------------
def _q(heading: str, quote: str, src: dict | None) -> dict:
    return {"heading": heading, "quote": quote, "src": src}


def sells(fin, why):
    seg = (why or {}).get("segments")
    if not seg:
        return None
    acc = seg["source"]["accn"]
    total = sum(x["v"] for x in seg["lines"])
    s = []
    for x in seg["lines"]:
        cur = {"v": x["v"], "s": [acc], "p": acc, "filed": seg["source"]["filed"]}
        prior = {"v": x["prior"], "s": [acc], "p": acc, "filed": seg["source"]["filed"]} if x.get("prior") else None
        share = {"v": x["v"] / total, "s": [acc], "p": acc, "filed": cur["filed"],
                 "c": "Calculated: this line ÷ the sum of all lines shown"}
        ch = change(cur, prior)
        s.append(_ok(flat(f"{x['label']}: ", N(cur), " (", N(share, "pct"), " of the total shown)", opt(ch, ", ", ch), ".")))
    note = None if seg["addsUp"] else ("These lines are as tagged in the filing; together they do not exactly match total "
                                       "revenue (the company reports other items or adjustments separately).")
    return {"id": "sells", "question": "What does it sell?",
            "terms": ["revenue", "segment"],
            "intro": (f"Revenue in {seg['period']} by {'business segment' if seg['axis'] == 'segment' else 'product or service'}, "
                      "as reported in the company's quarterly filing:"),
            "sentences": [x for x in s if x], "footnote": note, "src": seg["source"], "period": seg["period"],
            "chart": {"title": f"Revenue by {'segment' if seg['axis'] == 'segment' else 'product or service'}, "
                               f"{seg['period']}", "type": "bar", "kind": "money",
                      "points": [{"x": x["label"], "y": x["v"], "p": acc, "calc": False, "end": ""} for x in seg["lines"]]}}


def explain(why):
    ex = (why or {}).get("explanations") or {}
    items = ex.get("items") or []
    if not items:
        return None
    return {"id": "explain", "question": "Why did the results change?",
            "terms": ["form_10q", "mdna"],
            "intro": "The company's own explanations, quoted word for word from the management discussion (MD&A) "
                     "in its latest report:",
            "quotes": [_q(i["heading"], i["quote"], ex["source"]) for i in items], "sentences": []}


SHORT_TERM_TAGS = ("CommercialPaper", "ShortTermDebt")


def _debt_label(label: str, fact: dict) -> str:
    """Borrowing reported on a short-term / commercial-paper line is labelled as such: companies that roll
    short-term debt over report large gross amounts in and out."""
    if any(x in (fact.get("t") or "") for x in SHORT_TERM_TAGS):
        return f"{label} (short-term / commercial paper, gross)"
    return label


def where_cash(fin):
    t = dict(fin.get("ttmYtd") or {})
    t.update(fin["quarterly"][-1].get("ttm", {}) if fin["quarterly"] else {})  # 4-quarter sums first, else year-to-date method
    rows = [("Day-to-day operations", "ocf", 1), ("New borrowing", "debtIssued", 1),
            ("Buildings and equipment", "capex", -1), ("Share buybacks", "buybacks", -1),
            ("Buying other businesses", "acquisitions", -1), ("Dividends", "dividends", -1),
            ("Debt repaid", "debtRepaid", -1)]
    have = [(_debt_label(label, t[k]), t[k], sign) for label, k, sign in rows if t.get(k) and t[k]["v"] != 0]
    if len(have) < 3:
        return None, None
    ins = [h for h in have if h[2] > 0]
    outs = [h for h in have if h[2] < 0]
    s = []
    if ins:
        s.append(flat("Over the last 12 months, cash came in from: ",
                      *[[("; " if i else ""), lbl.lower(), " ", N(f)] for i, (lbl, f, _) in enumerate(ins)], "."))
    if outs:
        s.append(flat("Cash went out for: ",
                      *[[("; " if i else ""), lbl.lower(), " ", N(f)] for i, (lbl, f, _) in enumerate(outs)], "."))
    last = fin["quarterly"][-1]
    ya = next((q for q in fin["quarterly"] if q["fy"] == last["fy"] - 1 and q["q"] == last["q"]), None)
    d_now, d_then = last["values"].get("totalDebt"), (ya or {}).get("values", {}).get("totalDebt")
    yn = fin.get("ytdNow") or {}
    extra = [(_debt_label(lbl, yn[k]), yn[k]) for lbl, k in (("new borrowing", "debtIssued"), ("debt repaid", "debtRepaid"))
             if k not in t and k in yn and yn[k]["v"] > 0 and yn[k]["q"] < 4]
    if extra:
        q, fy = extra[0][1]["q"], extra[0][1]["fy"]
        parts = [f"Year to date (the first {q} quarter{'s' if q > 1 else ''} of FY{fy}), as reported: "]
        for i, (lbl, f) in enumerate(extra):
            parts += (["; "] if i else []) + [lbl, " ", N(f)]
        s.append(flat(*parts, " (a 12-month total is not available in the standard filing data)."))
    elif "debtIssued" not in t and d_now and d_then and d_now["v"] > d_then["v"] * 1.1:
        s.append(["New borrowing over the last 12 months is not available as a single figure in the standard filing "
                  "data, although total debt rose — see the cash flow statement in the latest report."])
    s.append(["Only the main lines of the cash flow statement are shown, so these do not add up to the change in cash."])
    chart = {"title": "Where the cash came from (+) and went (−), last 12 months", "type": "bar", "kind": "money",
             "allCalc": True,
             "points": [{"x": lbl, "y": sign * f["v"], "p": f.get("p"), "calc": False, "end": ""} for lbl, f, sign in have]}
    return [x for x in s if x], chart


def people(fin, why, today: date):
    w = why or {}
    s, quotes = [], []
    hc = w.get("headcount") or []
    if hc:
        now = hc[0]
        nf = {"v": now["n"], "s": [now["source"]["accn"]], "p": now["source"]["accn"]}
        line = ["Employees: ", {**N(nf, "shares")}, f" at the end of its fiscal year ({now['period']})"]
        if len(hc) > 1:
            pv = hc[1]
            pf = {"v": pv["n"], "s": [pv["source"]["accn"]], "p": pv["source"]["accn"]}
            ch = (now["n"] - pv["n"]) / pv["n"]
            line += [", compared with ", N(pf, "shares"), " a year earlier (", D("up" if ch >= 0 else "down", abs(ch)),
                     {"n": abs(ch), "k": "pct", "p": now["source"]["accn"], "hide": True,
                            "c": "Calculated: change between the two employee counts stated in the 10-Ks"}, ")"]
        s.append(line + [". (As stated in its annual reports; usually given as an approximate number.)"])
    qs = fin["quarterly"]
    if qs:
        last = qs[-1]
        r = last["values"].get("restructuring")
        rt = last.get("ttm", {}).get("restructuring")
        if rt and rt["v"] > 0:
            s.append(flat("Restructuring charges (costs of reorganising, such as severance pay and closing offices) were ",
                          N(rt), " over the last 12 months", opt(r, f", including ", N(r), f" in {last['label']}"), "."))
        elif r and r["v"] > 0:
            s.append(flat(f"Restructuring charges in {last['label']} were ", N(r), "."))
    for r8 in w.get("restructuring8k") or []:
        quotes.append(_q(f"Restructuring announcement (8-K filed {r8['source']['filed']})", r8["quote"], r8["source"]))
    red = w.get("reductions") or {}
    for qt in red.get("quotes") or []:
        quotes.append(_q("From its latest report", qt, red.get("source")))
    if not s and not quotes:
        return None
    return {"id": "people", "question": "People and costs: jobs and restructuring",
            "terms": ["restructuring", "form_8k"],
            "sentences": s, "quotes": quotes,
            "footnote": ("Any savings or cost figures inside the quotes are the company's own estimates." if quotes else None)}


def where(why):
    p = (why or {}).get("properties")
    if not p or not p.get("current"):
        return None
    out = {"id": "where", "question": "Where does it operate?", "terms": ["form_10k"], "sentences": [],
           "intro": "Offices and facilities, quoted from Item 2 (Properties) of its latest annual report:",
           "quotes": [_q("", " ".join(p["current"][:4]), p["source"])]}
    if p.get("previous"):
        out["changes"] = {"added": p.get("added", []), "removed": p.get("removed", []),
                          "src": p["source"], "prevSrc": p["previous"]["source"]}
    return out


def risks(why):
    """What changed in the risk factors (10-K Item 1A headings, this year vs the year before), quoted."""
    r = (why or {}).get("risks")
    if not r:
        return None
    out = {"id": "risks", "question": "What changed in the risks?", "terms": ["risk_factors", "form_10k", "calculated"], "sentences": [],
           "intro": "Every annual report (10-K) lists the risks the company itself sees, in Item 1A (Risk Factors), each starting with a "
                    "heading. This site compares the headings with the year before automatically; headings found in one year only are "
                    "quoted below, word for word. The matching can miss or mismatch some — the full lists are in the two 10-Ks."}
    if r.get("unavailable"):
        out["sentences"] = [[f"No comparison is shown: {r.get('reason') or 'its risk headings could not be read reliably from the 10-K'}."]]
        out["riskSrc"] = r["source"]
        return out
    calc = lambda n, accn: {"n": n, "k": "shares", "p": accn, "c": "Calculated: headings this site found in the 10-K's Item 1A"}
    out["sentences"] = [[f"The site found ", calc(r["count"], r["source"].get("accn")), f" risk headings in the latest 10-K ({r['period']}) and ",
                         calc(r["previous"]["count"], r["previous"]["source"].get("accn")), f" in the one before ({r['previous']['period']}). "
                         "Found in the latest only: ", {"n": r["addedCount"], "k": "shares", "p": r["source"].get("accn"),
                                                        "c": "Calculated: headings this site could not match to one in the year before"},
                         "; found in the one before only: ", {"n": r["removedCount"], "k": "shares", "p": r["previous"]["source"].get("accn"),
                                                               "c": "Calculated: headings this site could not match to one in the latest 10-K"}, "."]]
    out["riskChanges"] = {"added": r["added"], "removed": r["removed"], "addedCount": r["addedCount"], "removedCount": r["removedCount"],
                          "src": r["source"], "prevSrc": r["previous"]["source"]}
    return out


def build_story(fin: dict, kind: str, filings: list[dict], today: date, quotes: dict | None = None,
                why: dict | None = None, ins: dict | None = None, val: dict | None = None,
                results: list[dict] | None = None) -> dict:
    if not fin["quarterly"]:
        return {"sections": []}
    last = fin["quarterly"][-1]
    why = why or {}
    money_sec = lending(fin) if kind == "bank" else cash(fin)
    if kind != "bank":
        wc, chart = where_cash(fin)
        if wc:
            money_sec["whereCash"] = {"sentences": wc, "chart": chart}
    sections = [growing(fin), sells(fin, why), profitable(fin, kind, why), explain(why), guidance_section(ins, fin),
                money_sec, owes(fin, kind, why), shares(fin, why), val, insiders_section(ins), holders_section(ins),
                people(fin, why, today), where(why), risks(why), recent(filings, today, quotes)]
    sections = [x for x in sections if x]
    for sec in sections:
        try:
            g = glance_line(sec, fin, ins)
        except Exception:  # an optional line: never stop the build
            g = None
        sec["glance"] = _ok(g)
    try:
        newer = newer_results(last["end"], results if results is not None else filings, quotes, ins)
    except Exception as e:  # an optional note: never stop the build
        print(f"!! newer-filing note skipped ({type(e).__name__}: {e})")
        newer = None
    return {"latest": {"label": last["label"], "start": last["start"], "end": last["end"]},
            "newer": newer,
            "bigChanges": big_changes(fin), "sections": sections}


REPORT_FORMS = ("10-Q", "10-K", "10-QT", "10-KT")
ENDED = re.compile(r"\b(?:ended|ending)\s+(?:on\s+)?(?:([a-z]{3,9})\.?\s+(\d{1,2})|(\d{1,2})\s+([a-z]{3,9})\.?),?\s+(\d{4})", re.I)
MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")


def _days(d: str, n: int) -> str:
    return (date.fromisoformat(d) + timedelta(days=n)).isoformat()


def _periods_named(quote: str | None, filed: str) -> list[str]:
    """Dates in '… quarter ended October 31, 2026' as ISO dates. Dates after the filing date are forecasts, not results."""
    out = []
    for m1, d1, d2, m2, y in ENDED.findall(quote or ""):
        try:
            out.append(date(int(y), MONTHS.index((m1 or m2)[:3].lower()) + 1, int(d1 or d2)).isoformat())
        except ValueError:  # not a month name, or not a real date
            pass
    return [d for d in out if d <= filed]


def results_candidates(end: str, filings: list[dict]) -> list[dict]:
    """8-Ks with Item 2.02 (results) that could be about a later period than `end`, newest first."""
    # the page's period end comes from the figures data; a report's own date can differ by a few days
    used = min((f["filed"] for f in filings if f["form"] in REPORT_FORMS and f.get("reportDate")
                and _days(end, -7) <= f["reportDate"] <= _days(end, 7)), default="")
    # a quarter lasts about 91 days; 80 leaves room for early (preliminary) results and 52/53-week years
    return sorted((f for f in filings if f["form"] in ("8-K", "8-K/A") and f["filed"] >= _days(end, 80) and f["filed"] > used
                   and any(i["code"] == "2.02" for i in f.get("items", []))), key=lambda f: f["filed"], reverse=True)


def newer_results(end: str, filings: list[dict], quotes: dict | None = None, ins: dict | None = None) -> dict | None:
    """A results filing (8-K Item 2.02) or a quarterly/annual report newer than the period the page's figures use.
    The SEC's figures data follows the 10-Q/10-K, which can be filed days or weeks after the earnings release.
    The period is never guessed: the 8-K's own sentence is quoted instead."""
    def quote(f):
        return (((quotes or {}).get(f["accn"]) or {}).get("items") or {}).get("2.02")
    named, unnamed = [], []
    for f in results_candidates(end, filings):
        periods = _periods_named(quote(f), f["filed"])
        if periods:
            if max(periods) > _days(end, 7):
                named.append(f)
            # else: it is about the period already shown (or an older one)
        elif f["form"] == "8-K":  # a correction (8-K/A) that names no period may be about the old one
            unnamed.append(f)
    rel = (named or unnamed or [None])[0]
    rep = max((f for f in filings if f["form"] in REPORT_FORMS and f.get("reportDate") and f["reportDate"] > _days(end, 20)),
              key=lambda f: f["reportDate"], default=None)
    if not rel and not rep:
        return None
    out = {}
    if rel:
        g = (ins or {}).get("guidance") or {}
        same = g.get("accn") == rel["accn"]
        q = quote(rel)
        out["release"] = {"filed": rel["filed"], "form": rel["form"], "url": rel.get("url"),
                          "quote": split_sentences(q)[0] if q else None,
                          "pressUrl": g.get("url") if same else None, "forecast": bool(same and g.get("text"))}
    if rep:
        out["report"] = {"filed": rep["filed"], "form": rep["form"], "url": rep.get("url"), "period": rep["reportDate"]}
    return out


# ---- "At a glance": one short fact line per section, shown at the top of the page --------------------------
def _vs(cur, prior):
    """'↑ 12.3% vs a year earlier' when a % change is meaningful, else '(a year earlier $X)'."""
    if not cur or not prior:
        return []
    a, b = cur["v"], prior["v"]
    if b > 0 and a >= 0 and abs(a / b - 1) <= 5:
        return [", unchanged vs a year earlier"] if a == b else [", ", D("up" if a > b else "down", abs(a / b - 1)), " vs a year earlier"]
    return [" (a year earlier ", N(prior), ")"]


def _signed(f):
    """'$2.4B' or 'a loss of $1.1B'."""
    return [N(f)] if f["v"] >= 0 else ["a loss of ", NA(f)]


def glance_line(sec: dict, fin: dict, ins: dict | None) -> list | None:
    """Short facts only, from the same figures as the section itself (linked, Calculated labels kept)."""
    qs = fin["quarterly"]
    last = qs[-1]
    ya = _year_ago(qs, last) or {}
    v, vy, t, ty = last["values"], ya.get("values", {}), last.get("ttm", {}), ya.get("ttm", {})
    sid = sec["id"]
    if sid == "growing" and v.get("revenue"):
        return flat(f"Revenue in {last['label']}: ", N(v["revenue"]), _vs(v["revenue"], vy.get("revenue")))
    if sid == "sells":
        best = max(sec["chart"]["points"], key=lambda p: p["y"])
        line = next((x for x in sec["sentences"] if x and isinstance(x[0], str) and x[0] == f"{best['x']}: "), None)
        if not line or len(line) < 4 or not isinstance(line[1], dict) or not isinstance(line[3], dict):
            return None
        return [f"Biggest revenue line in {sec.get('period') or 'the latest quarter'}: {best['x']}, ", line[1], " (",
                line[3], " of the total shown)"]
    if sid == "profitable" and v.get("netIncome"):
        return flat(f"Net income in {last['label']}: ", _signed(v["netIncome"]),
                    opt(vy.get("netIncome"), " (a year earlier ", _signed(vy["netIncome"]) if vy.get("netIncome") else None, ")"))
    if sid == "explain":
        n = len(sec.get("quotes") or [])
        return [f"{n} explanation{'s' if n != 1 else ''} in the company's own words, from its latest report"]
    if sid == "guidance":
        done = [r for r in sec.get("track") or [] if r.get("result")]
        if done:
            c = {k: sum(r["result"] == k for r in done) for k in ("above", "within", "below")}
            return [f"Revenue vs the company's own outlook ranges, {len(done)} outlook{'s' if len(done) != 1 else ''} with reported "
                    f"revenue: above {c['above']}, within {c['within']}, below {c['below']} (latest: {done[0]['period']}, {done[0]['result']})"]
        return ([f"The company's own forecast, quoted from its earnings release filed {sec['quotes'][0]['src']['filed']}"]
                if sec.get("quotes") else ["Its latest earnings release has no separate outlook section to quote"])
    if sid == "cash":
        if t.get("fcf"):
            return flat("Free cash flow over the last 12 months: ", N(t["fcf"]), _vs(t["fcf"], ty.get("fcf")))
        a = fin["annual"][-1] if fin["annual"] else None
        if a and a["values"].get("fcf"):
            return flat(f"Free cash flow in FY{a['fy']}: ", N(a["values"]["fcf"]))
        return None
    if sid == "lending" and v.get("deposits"):
        return flat(f"Customer deposits at the end of {last['label']}: ", N(v["deposits"]), _vs(v["deposits"], vy.get("deposits")))
    if sid == "owes" and v.get("cash"):
        has_debt_line = any(r["values"].get("totalDebt") for r in fin["annual"] + qs)
        return flat(f"At the end of {last['label']}: cash ", N(v["cash"]),
                    opt(v.get("totalDebt"), ", total debt ", N(v.get("totalDebt"))),
                    [] if v.get("totalDebt") else [", total debt not reported" if has_debt_line else ", no debt shown"])
    if sid == "shares":
        cs = fin.get("coverShares") or []
        if not cs:
            return None
        now = cs[-1]
        pn, rn = _shares_part(now)
        out = ["", pn, f" shares on {now['date']}"]
        target = date.fromisoformat(now["date"]) - timedelta(days=365)
        older = [c for c in cs if date.fromisoformat(c["date"]) <= target + timedelta(days=45)]
        if older:
            ch = (now["v"] - older[-1]["v"]) / older[-1]["v"]
            approx = rn or _shares_part(older[-1])[1]
            out += [", unchanged from a year earlier"] if round(ch * 1000) == 0 else \
                [", ", D("up" if ch > 0 else "down", abs(ch)), " from about a year earlier"
                 + (" (approximate: the filing rounds the count to millions)" if approx else "")]
        return out
    if sid == "valuation":
        h = (sec.get("floatHistory") or [None])[-1]
        if not h:
            return ["Today's market value: see the section (needs your own price key)"]
        return [T("public_float", "Public float"), f" on {h['date']} (from the 10-K cover): ",
                {"n": h["v"], "k": "money", "p": h["p"], "c": False},
                ". Today's market value: see the section (needs your own price key)"]
    if sid == "insiders" and ins:
        tt = ins["totals"]["3"]
        b, sl = tt["buys"], tt["sales"]
        calc = "Calculated: sum of the trades reported on Form 4"
        out = [f"Last 3 months: {b['count']} open-market purchase{'s' if b['count'] != 1 else ''}"]
        if b["count"]:
            out += [" (", {"n": b["value"], "k": "money", "p": None, "c": calc}, ")"]
        out += [f", {sl['count']} open-market sale{'s' if sl['count'] != 1 else ''}"]
        if sl["count"]:
            out += [" (", {"n": sl["value"], "k": "money", "p": None, "c": calc}, ")"]
        return out
    if sid == "holders":
        hs = [h for h in sec.get("holders") or [] if not h.get("belowFive")]
        return ([f"{len(hs)} holder{'s' if len(hs) != 1 else ''} reported 5% or more in their latest filing"] if hs
                else ["No holder reports 5% or more in its latest filing"])
    if sid == "people":
        first = (sec.get("sentences") or [None])[0]
        if first and first[0] == "Employees: " and len(first) >= 3 and isinstance(first[1], dict):
            d = next((p for p in first if (isinstance(p, dict) and "dir" in p) or p == "unchanged"), None)
            pct = next((p for p in first if isinstance(p, dict) and p.get("hide")), None)
            return first[:3] + ([", ", d] + ([pct] if pct else []) + [" vs a year earlier"] if d else [])
        if t.get("restructuring") and t["restructuring"]["v"] > 0:
            return flat("Restructuring charges over the last 12 months: ", N(t["restructuring"]))
        n = len(sec.get("quotes") or [])
        return [f"{n} restructuring statement{'s' if n != 1 else ''} quoted from its filings"] if n else None
    if sid == "where":
        ch = sec.get("changes")
        if ch and (ch["added"] or ch["removed"]):
            return [f"Offices and facilities from its latest 10-K: {len(ch['added'])} added and {len(ch['removed'])} "
                    "removed compared with the year before"]
        return ["Offices and facilities, quoted from its latest 10-K"]
    if sid == "risks":
        ch = sec.get("riskChanges")
        if not ch:
            return ["No comparison of risk headings for this company (see the section)"]
        return [f"Automatic comparison of the latest 10-K's risk headings with the year before: {ch['addedCount']} found only in the "
                f"latest, {ch['removedCount']} only in the one before"]
    if sid == "recent":
        n = len(sec["items"])
        if not n:
            return [f"No company reports filed in the last {sec['days']} days"]
        return [f"{n} company report{'s' if n != 1 else ''} filed in the last {sec['days']} days; latest on "
                f"{sec['items'][0]['date']}: {sec['items'][0]['title']}"]
    return None


def big_changes(fin: dict) -> list[dict]:
    """Key figures that moved 20% or more vs a year earlier (latest quarter, or last 12 months for cash flow).
    Only % changes that are meaningful (both figures zero or positive, earlier one above zero)."""
    qs = fin["quarterly"]
    if not qs:
        return []
    last = qs[-1]
    ya = _year_ago(qs, last) or {"values": {}, "ttm": {}}
    rows = [("Revenue", last["values"].get("revenue"), ya["values"].get("revenue"), "quarter"),
            ("Net income", last["values"].get("netIncome"), ya["values"].get("netIncome"), "quarter"),
            ("Free cash flow (12 months)", last.get("ttm", {}).get("fcf"), ya.get("ttm", {}).get("fcf"), "12 months"),
            ("Cash", last["values"].get("cash"), ya["values"].get("cash"), "quarter end"),
            ("Total debt", last["values"].get("totalDebt"), ya["values"].get("totalDebt"), "quarter end")]
    cs = fin.get("coverShares") or []
    if cs:
        now = cs[-1]
        target = date.fromisoformat(now["date"]) - timedelta(days=365)
        older = [c for c in cs if date.fromisoformat(c["date"]) <= target + timedelta(days=45)]
        if older:
            rows.append(("Shares outstanding", {"v": now["v"], "p": now["p"]}, {"v": older[-1]["v"], "p": older[-1]["p"]},
                         "about a year"))
    out = []
    for label, cur, prev, basis in rows:
        if not cur or not prev or prev["v"] <= 0 or cur["v"] < 0:
            continue
        ch = cur["v"] / prev["v"] - 1
        if round(abs(ch) * 100, 1) >= BIG_CHANGE * 100 and abs(ch) <= 5:
            out.append({"label": label, "dir": "up" if ch > 0 else "down", "pct": abs(ch), "from": prev["v"],
                        "to": cur["v"], "p": cur.get("p"), "basis": basis})
    return out
