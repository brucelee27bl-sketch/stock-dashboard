"""'Did they deliver what they said?': the revenue outlook in the company's own earnings releases (8-K Item 2.02,
exhibit 99.1), next to the revenue it later reported (10-Q / 10-K). Only plain revenue ranges that name their period are
read ("fourth quarter of fiscal 2027", "full year FY27"); adjusted, organic or subscription revenue, growth rates and
constant-currency figures are not comparable with the reported figure and are left out. The quote is always shown."""
from __future__ import annotations

import re

ORD = {"first": 1, "second": 2, "third": 3, "fourth": 4}
NUM = r"(\d{1,3}(?:,\d{3})*(?:\.\d+)?)"
UNIT = r"(billion|million|B|M)\b"
QTR = re.compile(r"\b(first|second|third|fourth)\s+(?:fiscal\s+)?quarter(?:\s+of)?\s+(?:fiscal\s+(?:year\s+)?|FY\s?)?'?(\d{4}|\d{2})\b"
                 r"|\bQ([1-4])\s*(?:of\s+)?(?:fiscal\s+(?:year\s+)?|FY\s?)'?(\d{4}|\d{2})\b", re.I)
YEAR = re.compile(r"\b(?:full[- ]year|fiscal\s+year|full\s+fiscal\s+year)\s+(?:of\s+)?(?:fiscal\s+(?:year\s+)?|FY\s?)?'?(\d{4}|\d{2})\b"
                  r"|\b(?:full[- ]year)\s+FY\s?'?(\d{2,4})\b|\b(?:for|in)\s+(?:fiscal\s+(?:year\s+)?)?(20\d{2}),?\s", re.I)
RANGE = re.compile(r"\$\s?" + NUM + r"\s*(?:" + UNIT + r")?\s*(?:to|-|–|and)\s*\$?\s?" + NUM + r"\s*" + UNIT, re.I)
PLUS_PCT = re.compile(r"\$\s?" + NUM + r"\s*" + UNIT + r",?\s*plus\s+or\s+minus\s+" + NUM + r"\s*%", re.I)
PLUS_ABS = re.compile(r"\$\s?" + NUM + r"\s*" + UNIT + r",?\s*plus\s+or\s+minus\s+\$\s?" + NUM + r"\s*" + UNIT, re.I)
NOT_PLAIN = re.compile(r"(adjusted|organic|subscription|support|net revenue|constant currency|non-gaap|recurring|segment)\W*\w*\W*\w*\W*$", re.I)
# the word just before "revenue" must not name a part of the business ("Data Center revenue", "product revenue")
BEFORE_OK = re.compile(r"(^|[\s•(:,–—-])(total|the|its|our|quarter|quarterly|year|annual|fiscal|fy\s?'?\d{2,4}|q[1-4]|\d{4}|\d{2}|"
                       r"of|for|and|expects?|expected|guidance|updated|prior|updatedprior|outlook|initiates|raises|reaffirms|full)?\s*$", re.I)
EXCLUDING = re.compile(r"\b(excluding|ex-|pro forma|organic|adjusted|constant currency)\b", re.I)


def _amt(n: str, unit: str | None) -> float:
    m = {"billion": 1e9, "b": 1e9, "million": 1e6, "m": 1e6}[(unit or "").lower()]
    return float(n.replace(",", "")) * m


def _fy(y: str) -> int:
    y = int(y)
    return y + 2000 if y < 100 else y


BARE_QTR = re.compile(r"\b(first|second|third|fourth)\s+(fiscal\s+)?quarter\b|\bQ[1-4]\b", re.I)


def _period(text: str) -> dict | None:
    """The last period named in the text (a quarter, or a full year). A year inside a quarter phrase ("fourth quarter of
    fiscal year 2027") belongs to the quarter; a quarter named without its year makes the period unclear (None)."""
    best, spans = None, []
    for m in QTR.finditer(text):
        q = ORD[m.group(1).lower()] if m.group(1) else int(m.group(3))
        best = (m.start(), {"kind": "Q", "q": q, "fy": _fy(m.group(2) or m.group(4))})
        spans.append((m.start(), m.end()))
    for m in YEAR.finditer(text):
        if any(a <= m.start() < b for a, b in spans):
            continue
        if best is None or m.start() > best[0]:
            best = (m.start(), {"kind": "FY", "fy": _fy(m.group(1) or m.group(2) or m.group(3))})
    if best and best[1]["kind"] == "FY" and any(not any(a <= b.start() < e for a, e in spans) for b in BARE_QTR.finditer(text)):
        return None  # e.g. "For fiscal 2027, fourth quarter revenue …": a quarter, but which year is not clear enough
    return best[1] if best else None


def parse_outlook(text: str | None) -> list[dict]:
    """[{"period", "low", "high", "quote"}] for each plain revenue range with a stated period."""
    if not text:
        return []
    out = []
    parts = [p.strip() for p in re.split(r"•|(?<=\.)\s+(?=[A-Z])", text) if p.strip()]
    for i, seg in enumerate(parts):
        for m in re.finditer(r"\brevenue\b", seg, re.I):
            if NOT_PLAIN.search(seg[:m.start()][-40:]) or not BEFORE_OK.search(seg[:m.start()][-30:]):
                continue  # adjusted / organic / subscription / segment revenue: not the reported total
            tail = seg[m.end():m.end() + 140]
            if re.match(r"\W*(growth|grew|to grow|increase)", tail, re.I):
                continue  # a growth rate, not an amount
            r = PLUS_PCT.search(tail) or PLUS_ABS.search(tail) or RANGE.search(tail)
            if not r or tail[:r.start()].count("%") or re.search(r"\b(growth|up|increase)\b", tail[:r.start()], re.I) \
                    or EXCLUDING.search(tail[:r.start()]):
                continue
            if r.re is PLUS_PCT:
                mid, pct = _amt(r.group(1), r.group(2)), float(r.group(3)) / 100
                low, high = mid * (1 - pct), mid * (1 + pct)
            elif r.re is PLUS_ABS:
                mid, d = _amt(r.group(1), r.group(2)), _amt(r.group(3), r.group(4))
                low, high = mid - d, mid + d
            else:
                low, high = _amt(r.group(1), r.group(2) or r.group(4)), _amt(r.group(3), r.group(4))
            if not 0 < low <= high or high > 1.5 * low:
                continue
            own = seg[:m.start()] + " " + tail[:r.start()]
            if BARE_QTR.search(own) and not QTR.search(own):
                continue  # "for the fourth quarter" with no year: not compared
            period = _period(own)
            if not period:  # an outlook heading just before ("Outlook for the fourth quarter of fiscal 2027:")
                prev = [p for p in parts[max(0, i - 2):i] if re.search(r"outlook|guidance|expect|anticipat|forecast", p, re.I)]
                period = _period(" ".join(prev))
            if not period:
                continue  # no period named: not compared
            end = m.end() + r.end()
            out.append({"period": period, "low": low, "high": high, "quote": seg[:min(end, 400)]})
            break
    seen, uniq = set(), []
    for o in out:  # the same period twice in one release (e.g. a table with "Updated" and "Prior"): the first
        k = (o["period"]["kind"], o["period"].get("q"), o["period"]["fy"])
        if k not in seen:
            seen.add(k)
            uniq.append(o)
    return uniq


def track(history: list[dict], fin: dict, kind: str = "standard") -> list[dict]:
    """Rows: release, period, the outlook range, the revenue reported for that period (when reported)."""
    rows = []
    qs = {(q["fy"], q["q"]): q for q in fin.get("quarterly", [])}
    ys = {a["fy"]: a for a in fin.get("annual", [])}
    for h in history or []:
        for o in parse_outlook(h.get("text")):
            p = o["period"]
            row = qs.get((p["fy"], p["q"])) if p["kind"] == "Q" else ys.get(p["fy"])
            label = (f"Q{p['q']} FY{p['fy']}" if p["kind"] == "Q" else f"FY{p['fy']}")
            if row and row.get("end") and row["end"] < h["filed"]:
                continue  # the outlook was given after that period had ended (not a forecast)
            actual = (row or {}).get("values", {}).get("revenue")
            res = None
            if actual:
                a = actual["v"]
                res = "within" if o["low"] <= a <= o["high"] else "above" if a > o["high"] else "below"
            rows.append({"filed": h["filed"], "accn": h.get("accn"), "url": h.get("url"), "period": label,
                         "end": (row or {}).get("end"), "low": o["low"], "high": o["high"], "quote": o["quote"],
                         "actual": actual and {"v": actual["v"], "p": actual.get("p"), "c": actual.get("c")}, "result": res})
    rows.sort(key=lambda r: (r["filed"], r["period"]), reverse=True)
    return rows[:12]
