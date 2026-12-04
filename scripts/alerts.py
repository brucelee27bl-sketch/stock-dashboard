"""Alert list (docs/data/alerts.json) for the owner's private email digest: new reports, important 8-K items and new
"Worth a closer look" items for the companies on the site, from the last 30 days. Facts only, each with a link.
The owner's own Google Apps Script reads this file every hour and emails anything it has not seen before; nothing
personal is stored here (the file only repeats what the public site already shows)."""
from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

REPORTS = {"10-K": "Annual report (10-K)", "10-Q": "Quarterly report (10-Q)", "10-K/A": "Amended annual report (10-K/A)",
           "10-Q/A": "Amended quarterly report (10-Q/A)", "20-F": "Annual report (20-F)", "20-F/A": "Amended annual report (20-F/A)",
           "40-F": "Annual report (40-F)", "10-KT": "Transition report (10-KT)", "10-KT/A": "Amended transition report (10-KT/A)",
           "NT 10-K": "Notice of late annual report (NT 10-K)", "NT 10-Q": "Notice of late quarterly report (NT 10-Q)"}
ITEMS = {"1.01": "a major agreement", "1.02": "a major agreement ended", "1.03": "bankruptcy or receivership",
         "1.05": "a cybersecurity incident", "2.01": "an acquisition or sale completed", "2.02": "results",
         "2.03": "new debt or a similar obligation", "2.04": "an event that speeds up a debt or obligation",
         "2.05": "exit or restructuring costs", "2.06": "an impairment (write-down)", "3.01": "a delisting notice",
         "4.01": "a change of auditor", "4.02": "earlier statements no longer reliable", "5.01": "a change in control",
         "5.02": "director or officer changes"}
SITE = "https://brucelee27bl-sketch.github.io/stock-dashboard/"
DAYS = 30


def money(v: float) -> str:
    """The same rounding as the site (app.js money())."""
    a, sign = abs(v), "−" if v < 0 else ""
    if a >= 1e9:
        return f"{sign}${a / 1e9:,.2f}B"
    if a >= 1e6:
        return f"{sign}${a / 1e6:,.{0 if a / 1e6 >= 100 else 1}f}M"
    if a >= 1e3:
        return f"{sign}${a / 1e3:,.0f}K"
    return f"{sign}${a:,.0f}"


def plain(parts: list) -> str:
    """A sentence from the site's parts, as plain text."""
    out = []
    for p in parts:
        if isinstance(p, str):
            out.append(p)
        elif p.get("hide"):
            continue
        elif "text" in p:
            out.append(("↑ " if p.get("dir") == "up" else "↓ " if p.get("dir") == "down" else "") + str(p["text"]))
        elif "n" in p:
            k, n = p.get("k"), p["n"]
            txt = (f"{n * 100:.1f}%" if k == "pct" else f"{n:.2f}×" if k == "x" else f"{n:,.0f}" if k == "shares"
                   else f"about {round(n / 1e6):,} million" if k == "sharesM" else f"${n:.2f}" if k in ("eps", "per") else money(n))
            out.append(txt.replace("-", "−") + ("*" if p.get("c") else ""))   # * = Calculated (explained in the email)
    return "".join(out)


def build(docs: Path, tickers: list[str], today: date) -> dict:
    cut = (today - timedelta(days=DAYS)).isoformat()
    items = []
    for t in tickers:
        p = docs / f"{t}.json"
        if not p.exists():
            continue
        d = json.loads(p.read_text(encoding="utf-8"))
        page = f"{SITE}company.html?t={t}"
        for f in d.get("filings") or []:
            if (f.get("filed") or "") < cut:
                continue
            codes = [i["code"] for i in f.get("items") or [] if i.get("code") in ITEMS]
            if f["form"] in REPORTS:
                text = f"{REPORTS[f['form']]}" + (f" for the period ending {f['reportDate']}" if f.get("reportDate") else "")
            elif f["form"].startswith("8-K") and codes:
                text = f"{f['form']} report: " + ", ".join(f"Item {c} ({ITEMS[c]})" for c in codes)
            else:
                continue
            items.append({"id": f"filing-{f['accn']}", "ticker": t, "name": d.get("name"), "date": f["filed"], "kind": "filing",
                          "text": text, "url": f.get("url"), "page": page})
        for c in (d.get("story") or {}).get("closer") or []:
            since = c.get("since")
            if str(c.get("id", "")).startswith("8k-"):
                continue  # the 8-K itself is already in the list as a filing
            if since and since >= cut:
                items.append({"id": f"closer-{t}-{c['id']}-{since}", "ticker": t, "name": d.get("name"), "date": since,
                              "kind": "closer", "text": "Worth a closer look: " + plain(c.get("parts") or []),
                              "url": f"{page}#closer", "page": page})
    items.sort(key=lambda x: (x["date"], x["ticker"], x["id"]), reverse=True)
    return {"note": "Facts from the public site, for the owner's email digest. No prices, no opinions. * = Calculated by the site.", "days": DAYS,
            "items": items[:300]}
