"""Phase 2: insider trades (Form 4, Form 144), large shareholders (Schedules 13D/13G) and company guidance
(the "Outlook" section of the latest earnings press release). All from SEC filings; works for any company.

Parsed filings are kept in docs/data/insiders/<TICKER>.json ("parsed" by accession number), so each daily run
only downloads filings it has not read before.
"""
from __future__ import annotations

import html
import json
import re
from datetime import date, datetime, timedelta

from scripts.describe import html_to_paragraphs
from scripts.filing_text import split_sentences
from scripts.sec import ROOT

STORE = ROOT / "docs" / "data" / "insiders"
MAX_NEW_PER_RUN = 250   # politeness cap: the rest is picked up the next day

# Form 4 transaction codes in plain words (SEC Form 4 instructions)
CODES = {
    "P": "Open-market purchase (P)", "S": "Open-market sale (S)", "A": "Award/grant (A)", "F": "Tax withholding (F)",
    "M": "Exercise/conversion of option or stock unit (M)", "C": "Conversion (C)", "G": "Gift (G)",
    "D": "Returned to the company (D)", "J": "Other (J)", "X": "Option exercise (X)", "W": "Inheritance (W)",
    "I": "Plan transaction (I)", "V": "Voluntary report (V)", "E": "Expiration (E)",
}


def _x(tag: str, text: str) -> str | None:
    """First value of <tag> (optionally <tag><value>…</value>) in an XML document; namespaces ignored."""
    m = re.search(rf"<(?:\w+:)?{tag}>\s*(?:<(?:\w+:)?value>)?\s*([^<]*?)\s*<", text, re.S)
    return html.unescape(m.group(1).strip()) if m and m.group(1).strip() != "" else None


def _num(v: str | None) -> float | None:
    try:
        return float(v.replace(",", "")) if v is not None else None
    except ValueError:
        return None


# ---- Form 4 ------------------------------------------------------------------------------------
def parse_form4(xml: str) -> dict:
    """Owner, role and each stock (non-derivative) transaction of a Form 4."""
    roles = []
    if _x("isDirector", xml) in ("1", "true"):
        roles.append("Director")
    if _x("isOfficer", xml) in ("1", "true"):
        roles.append(_x("officerTitle", xml) or "Officer")
    if _x("isTenPercentOwner", xml) in ("1", "true"):
        roles.append("10% owner")
    # the official Form 4 checkbox only (footnotes can mention 10b5-1 to say a trade was NOT under a plan)
    planned_flag = _x("aff10b5One", xml) in ("1", "true")
    trades = []
    for block in re.findall(r"<nonDerivativeTransaction>(.*?)</nonDerivativeTransaction>", xml, re.S):
        code = _x("transactionCode", block)
        shares = _num(_x("transactionShares", block))
        price = _num(_x("transactionPricePerShare", block))
        ad = _x("transactionAcquiredDisposedCode", block)
        trades.append({
            "date": _x("transactionDate", block), "code": code, "label": CODES.get(code or "", f"Code {code}"),
            "shares": shares, "price": price, "value": (shares * price) if shares and price else None,
            "acquired": ad == "A", "ownedAfter": _num(_x("sharesOwnedFollowingTransaction", block)),
            "security": _x("securityTitle", block),
            "planned": bool(code == "S" and planned_flag),
        })
    return {"owner": _x("rptOwnerName", xml), "role": ", ".join(roles) or "Insider", "trades": trades,
            "issuerCik": _num(_x("issuerCik", xml))}


# ---- Form 144 ----------------------------------------------------------------------------------
def parse_form144(xml: str) -> dict:
    """Proposed sale: person, relationship, shares, market value, approximate sale date."""
    d = _x("approxSaleDate", xml)
    try:
        d = datetime.strptime(d, "%m/%d/%Y").date().isoformat() if d else None
    except ValueError:
        pass
    return {"person": _x("nameOfPersonForWhoseAccountTheSecuritiesAreToBeSold", xml),
            "relationship": _x("relationshipToIssuer", xml), "shares": _num(_x("noOfUnitsSold", xml)),
            "value": _num(_x("aggregateMarketValue", xml)), "saleDate": d}


# ---- Schedules 13D / 13G (structured XML, filed since late 2024) ----------------------------------
def _iso(d: str | None) -> str | None:
    try:
        return datetime.strptime(d, "%m/%d/%Y").date().isoformat() if d and "/" in d else d
    except ValueError:
        return d


def _person(block: str) -> dict:
    return {"holder": _x("reportingPersonName", block),
            "percent": _num(_x("classPercent", block) or _x("percentOfClass", block)),
            "shares": _num(_x("reportingPersonBeneficiallyOwnedAggregateNumberOfShares", block)
                           or _x("aggregateAmountOwned", block) or _x("aggregateAmountBeneficiallyOwned", block)),
            "holderType": _x("typeOfReportingPerson", block)}


def parse_13dg(xml: str) -> dict:
    """Every reporting person (joint filings list several, each with its own stake)."""
    blocks = re.findall(r"<(?:\w+:)?coverPageHeaderReportingPersonDetails>(.*?)</(?:\w+:)?coverPageHeaderReportingPersonDetails>", xml, re.S)
    persons = [_person(b) for b in blocks] or [_person(xml)]
    persons = [x for x in persons if x["holder"]] or [{**_person(xml), "holder": _x("filerName", xml)}]
    return {"persons": persons, "issuer": _x("issuerName", xml), "issuerCik": _num(_x("issuerCik", xml) or _x("issuerCIK", xml)),
            "eventDate": _iso(_x("eventDateRequiresFilingThisStatement", xml) or _x("dateOfEvent", xml))}


# ---- Guidance: the "Outlook" section of the latest earnings release (8-K Item 2.02, exhibit 99.1) ---------
OUTLOOK_V = 3   # raise when outlook_text changes: earlier releases are then read again once
HEADING = re.compile(r"\b(outlook|guidance|expectations?)\b", re.I)  # in a short heading line (any wording around it)
FIGURE = re.compile(r"\$\s?[\d.,]+|\d+(\.\d+)?\s?%|\d[\d,.]*\s?(million|billion)", re.I)


def outlook_text(paras: list[str], max_chars: int = 2200) -> str | None:
    """Paragraphs under an 'Outlook' / 'Guidance' heading, until the next heading. Page numbers are skipped."""
    candidates = []
    for i, p in enumerate(paras):
        if len(p) < 80 and HEADING.search(p) and not p.rstrip().endswith("."):
            out = []
            seg = paras[i + 1:i + 60]
            for j, q in enumerate(seg):
                if re.fullmatch(r"\d{1,3}", q.strip()):
                    continue  # page number
                is_short_text = (len(q) < 60 and not q.rstrip().endswith((".", ";", ":", ","))
                                 and not q.lstrip().startswith(("•", "-", "–")) and not FIGURE.search(q))
                # A short line ends the section (next heading) unless it is a label of the forecast TABLE:
                # then the next line is a short row with a figure (not a sentence).
                # (skip page numbers and further short column labels such as "Updated" / "Prior")
                nxt = next((x.strip() for x in seg[j + 1:j + 5] if not re.fullmatch(r"\d{1,3}", x.strip())
                            and not (len(x) < 25 and not FIGURE.search(x) and not x.rstrip().endswith("."))), "")
                table_label = (len(nxt) < 90 and FIGURE.search(nxt) and not nxt.endswith(".")
                               and not HEADING.search(q))
                if out and is_short_text and not table_label:
                    break
                out.append(q.strip())
                if sum(len(x) for x in out) > max_chars:
                    break
            text = " ".join(out).strip()
            if len(text) < 60:
                continue
            if len(text) > max_chars:
                cut = " ".join(split_sentences(text[:max_chars])[:-1]) or text[:max_chars]
                text = cut.rstrip() + " … (the outlook continues in the release)"
            # a heading that names the period ("…outlook for the first quarter of fiscal 2027 is as follows:") is kept
            head = p.strip() if re.search(r"\b(quarter|fiscal)\b", p, re.I) and len(p) > 25 else ""
            candidates.append((head, text))
    # the heading actually followed by forecast figures (not a headline that only mentions the outlook)
    # the section that actually talks about the outlook (not a headline line followed by the press release intro)
    about = [(h, t) for h, t in candidates if re.search(r"\b(outlook|guidance|expects?|anticipates?|forecasts?)\b", t[:250], re.I)]
    best = next((c for c in about if re.search(r"\$\s?[\d.]+|\d%|\branges?\b", c[1], re.I)), about[0] if about else None)
    if not best:
        return None
    h, t = best
    return (h + " " + t) if h and not re.search(r"\b(quarter|fiscal|full[- ]year)\b", t[:200], re.I) else t


# ---- collect ------------------------------------------------------------------------------------
def _xml_url(cik: int, f: dict) -> str:
    return f"https://www.sec.gov/Archives/edgar/data/{cik}/{f['accn'].replace('-', '')}/{f['doc'].split('/')[-1]}"


def collect(ticker: str, cik: int, subs: dict, today: date, fetch, company_name: str) -> dict:
    """fetch(url)->text, or None (offline: only what was parsed before)."""
    from scripts.why import filings_of, src
    path = STORE / f"{ticker}.json"
    store = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"parsed": {}}
    parsed = store["parsed"]
    fl = filings_of(subs)
    since12 = (today - timedelta(days=372)).isoformat()
    since3y = (today - timedelta(days=3 * 366)).isoformat()
    wanted = [f for f in fl if (f["form"] in ("4", "4/A", "144") and f["filed"] >= since12)
              or (f["form"] in ("SCHEDULE 13G", "SCHEDULE 13G/A", "SCHEDULE 13D", "SCHEDULE 13D/A") and f["filed"] >= since3y)]
    new = 0
    for f in wanted:
        if f["accn"] in parsed or fetch is None or new >= MAX_NEW_PER_RUN:
            continue
        try:
            xml = fetch(_xml_url(cik, f))
        except Exception as e:
            print(f"!! {ticker} {f['form']} {f['accn']}: {e}")
            continue
        new += 1
        if f["form"].startswith("4"):
            parsed[f["accn"]] = {"form": f["form"], **parse_form4(xml)}
        elif f["form"] == "144":
            parsed[f["accn"]] = {"form": "144", **parse_form144(xml)}
        else:
            parsed[f["accn"]] = {"form": f["form"], **parse_13dg(xml)}
    meta = {f["accn"]: f for f in fl}

    # keep the store small: drop parsed filings older than about 3 years
    for a in [a for a in parsed if a in meta and meta[a]["filed"] < since3y]:
        parsed.pop(a)
    own_cik = int(cik)

    # --- insider trades (last 12 months) ---
    # A corrected filing (4/A) replaces the original: for each owner and trade date, only the latest-filed
    # filing's trades are kept, so nothing is counted twice.
    latest_for: dict = {}
    for accn, p in parsed.items():
        if not str(p.get("form", "")).startswith("4") or accn not in meta:
            continue
        if p.get("issuerCik") and int(p["issuerCik"]) != own_cik:
            continue  # the company's own trades in ANOTHER company's shares
        for t in p["trades"]:
            key = (p["owner"], t.get("date"))
            if key not in latest_for or meta[accn]["filed"] > meta[latest_for[key]]["filed"]:
                latest_for[key] = accn
    trades = []
    for accn, p in parsed.items():
        if not str(p.get("form", "")).startswith("4") or accn not in meta:
            continue
        for t in p["trades"]:
            if latest_for.get((p["owner"], t.get("date"))) != accn:
                continue  # replaced by a later correction
            if t.get("date") and t["date"] >= since12:
                trades.append({**t, "owner": html.unescape(p["owner"] or ""), "role": html.unescape(p["role"] or ""),
                               "accn": accn, "filed": meta[accn]["filed"]})
    trades.sort(key=lambda t: (t["date"], t["accn"]), reverse=True)

    def totals(days: int) -> dict:
        cut = (today - timedelta(days=days)).isoformat()
        sel = [t for t in trades if t["date"] >= cut]
        out = {}
        for key, codes in (("buys", {"P"}), ("sales", {"S"})):
            ts = [t for t in sel if t["code"] in codes]
            out[key] = {"count": len(ts), "shares": sum(t["shares"] or 0 for t in ts),
                        "value": sum(t["value"] or 0 for t in ts),
                        "people": len({t["owner"] for t in ts})}
        planned = [t for t in sel if t["code"] == "S" and t["planned"]]
        out["sales"]["plannedValue"] = sum(t["value"] or 0 for t in planned)
        out["other"] = {"count": len([t for t in sel if t["code"] not in ("P", "S")])}
        return out

    # --- proposed sales (Form 144, last 90 days) ---
    cut90 = (today - timedelta(days=90)).isoformat()
    proposed = sorted(({**p, "accn": a, "filed": meta[a]["filed"]} for a, p in parsed.items()
                       if p.get("form") == "144" and a in meta and meta[a]["filed"] >= cut90),
                      key=lambda x: x["filed"], reverse=True)

    # --- large shareholders: latest structured 13D/13G per holder about THIS company ---
    holders: dict = {}
    first_word = re.sub(r"[^a-z]", "", (company_name or ticker).lower().split()[0])[:6]
    for a, p in sorted(parsed.items(), key=lambda kv: meta.get(kv[0], {}).get("filed", "")):
        if not p.get("form", "").startswith("SCHEDULE") or a not in meta:
            continue
        if p.get("issuerCik"):
            if int(p["issuerCik"]) != own_cik:
                continue  # the company's own stake in another company, not a holder of this one
        else:
            issuer = re.sub(r"[^a-z]", "", (p.get("issuer") or "").lower())
            if first_word and issuer and first_word not in issuer:
                continue
        for person in p.get("persons") or ([{"holder": p.get("holder"), "percent": p.get("percent"),
                                              "shares": p.get("shares")}] if p.get("holder") else []):
            name = html.unescape(person["holder"] or "")
            if not name:
                continue
            holders[name] = {**person, "holder": name, "issuer": p.get("issuer"), "eventDate": _iso(p.get("eventDate")),
                             "accn": a, "filed": meta[a]["filed"], "form": p["form"], "active": "13D" in p["form"],
                             "amended": p["form"].endswith("/A"),
                             "belowFive": person.get("percent") is not None and person["percent"] < 5}
    big = sorted(holders.values(), key=lambda h: (h.get("belowFive", False), -(h.get("percent") or 0)))
    older = [{"form": f["form"], "filed": f["filed"], "accn": f["accn"], "url": src(f, cik)["url"]}
             for f in fl if f["form"] in ("SC 13G", "SC 13G/A", "SC 13D", "SC 13D/A") and f["filed"] >= since3y][:12]

    # --- guidance: the Outlook section of the latest earnings release, and of earlier ones (kept, read once) ---
    def read_release(f: dict) -> dict:
        out = {"accn": f["accn"], "filed": f["filed"], "text": None, "url": None, "v": OUTLOOK_V}
        try:
            idx = fetch(f"https://www.sec.gov/Archives/edgar/data/{cik}/{f['accn'].replace('-', '')}/{f['accn']}-index.htm")
            m = re.search(r'href="(/Archives/[^"]+)"[^<]*</a>\s*</td>\s*<td[^>]*>\s*EX-99\.1\s*<', idx, re.S) \
                or next((re.search(r'href="(/Archives/[^"]+)"', r) for r in re.findall(r"<tr[^>]*>(.*?)</tr>", idx, re.S)
                         if re.search(r"EX-99\.1(?!\d)", r) and "href" in r), None)
            if m:
                url = "https://www.sec.gov" + m.group(1)
                out.update({"url": url, "text": outlook_text(html_to_paragraphs(fetch(url)))})
        except Exception as e:
            print(f"!! {ticker} earnings release {f['accn']}: {e}")
            out["failed"] = True
        return out

    releases = [f for f in fl if f["form"] == "8-K" and "2.02" in f["items"]
                and f["filed"] >= (today - timedelta(days=760)).isoformat()][:8]
    guidance = store.get("guidance")
    er = releases[0] if releases else next((f for f in fl if f["form"].startswith("8-K") and "2.02" in f["items"]), None)
    # re-read when there is a newer release, or when no outlook was found last time (so improvements apply)
    if er and fetch is not None and (not guidance or guidance.get("accn") != er["accn"] or not guidance.get("text")
                                     or guidance.get("v") != OUTLOOK_V):
        guidance = read_release(er)
    # earlier releases read under older reading rules (or that failed) are read again once
    hist = {h["accn"]: h for h in store.get("guidanceHistory") or [] if not h.get("failed") and h.get("v") == OUTLOOK_V}
    if guidance and guidance.get("accn") and not guidance.get("failed"):
        hist[guidance["accn"]] = guidance
    for f in releases:
        if f["accn"] not in hist and fetch is not None and not (guidance and guidance.get("accn") == f["accn"]):
            hist[f["accn"]] = read_release(f)
    history = sorted(hist.values(), key=lambda h: h["filed"], reverse=True)[:8]

    store.update({"ticker": ticker, "updated": today.isoformat(), "parsed": parsed, "guidance": guidance,
                  "guidanceHistory": history})
    STORE.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(store, separators=(",", ":")), encoding="utf-8")
    return {"trades": trades[:200], "totals": {m: totals(d) for m, d in (("3", 92), ("6", 183), ("12", 366))},
            "proposed": proposed[:30], "holders": big[:15], "olderHolderFilings": older, "guidance": guidance,
            "guidanceHistory": history,
            "pending": len([f for f in wanted if f["accn"] not in parsed])}
