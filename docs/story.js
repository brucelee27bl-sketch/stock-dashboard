/* Home page (one card per company) and the company "story" page.
   Sentences come pre-built from the data pipeline (scripts/story.py); this file only renders them.
   Loaded after app.js (helpers) and glossary.js (ⓘ pop-ups). */

/* How a number is shown: shares in full; "about 823 million" when the filing rounds to millions. */
/* "$X for every $1": one decimal below $10, whole dollars from $10 (the sentence says "about") */
function perDollar(v) {
  return "$" + (Math.abs(v) >= 10 ? Math.round(v).toLocaleString("en-US") : v.toFixed(1));
}
function numText(p) {
  if (p.k === "sharesM") return `about ${Math.round(p.n / 1e6).toLocaleString("en-US")} million`;
  if (p.k === "shares") return Math.round(p.n).toLocaleString("en-US");
  if (p.k === "per") return perDollar(p.n);
  if (p.k === "link") return p.text || "open the filing";
  return fmt(p.n, ["pct", "x", "eps"].includes(p.k) ? p.k : "money");
}

/* Render one sentence: text, linked numbers (with a tappable "Calculated" label), and glossary words. */
function partsHTML(input, cik, showBig = true) {
  const parts = input.slice();  // work on a copy (punctuation is moved next to "Calculated" labels)
  let out = "";
  let skipNext = false;
  parts.forEach((p, i) => {
    if (skipNext) { skipNext = false; return; }
    const next = parts[i + 1];
    if (typeof p === "string") {
      // keep an opening bracket on the same line as the word that follows it
      if (p.endsWith("(") && next && typeof next === "object" && next.term) {
        out += esc(p.slice(0, -1)) + `<span class="nowrap">(${termHTML(next.term, next.text)}</span>`;
        skipNext = true;
      } else out += esc(p);
      return;
    }
    if (p.term) { out += termHTML(p.term, p.text); return; }
    if (p.dir) {
      const arrow = `<span class="dir ${p.dir}">${p.dir === "up" ? "↑" : "↓"} ${esc(p.text)}</span>`;
      out += (p.p ? `<a class="v" href="${secIndex(cik, p.p)}" target="_blank" rel="noopener" title="Open the SEC filing">${arrow}</a>${p.c ? calcBadge(p.c) : ""}` : arrow) +
        (p.big && showBig ? ` <span class="big" title="Changed 20% or more compared with a year earlier">⚡ Big change</span>` : "");
      return;
    }
    if (p.hide) return;
    const shown = numText(p);
    out += p.p ? `<a class="v" href="${secIndex(cik, p.p)}" target="_blank" rel="noopener" title="Open the SEC filing this number comes from">${esc(shown)}</a>` : esc(shown);
    if (p.c) {
      const nxt = parts[i + 1];
      const m = typeof nxt === "string" ? nxt.match(/^[.,;:)]+/) : null;
      out += `<span class="nowrap">${calcBadge(p.c)}${m ? esc(m[0]) : ""}</span>`;
      if (m) parts[i + 1] = nxt.slice(m[0].length);
    }
  });
  return out;
}

/* Same sentence as plain text (used inside the clickable home-page cards). */
function partsText(parts) {
  return parts.map((p) => typeof p === "string" ? esc(p) : p.term ? esc(p.text)
    : p.dir ? `<span class="dir ${p.dir}">${p.dir === "up" ? "↑" : "↓"} ${esc(p.text)}</span>`
    : p.hide ? "" : `<b>${esc(numText(p))}</b>`).join("");
}

/* Opening of a quote, cut at a sentence end or else at a whole word. */
function firstSentences(text, max = 230) {
  if (!text) return "";
  if (text.length <= max) return text;
  const cut = text.slice(0, max);
  const end = cut.lastIndexOf(". ");
  return end > 80 ? cut.slice(0, end + 1) : cut.slice(0, cut.lastIndexOf(" ")).trimEnd() + " …";
}

function wordsDialog(title, terms) {
  let dlg = document.getElementById("words-dlg");
  if (!dlg) {
    dlg = document.createElement("dialog");
    dlg.id = "words-dlg";
    document.body.appendChild(dlg);
    dlg.addEventListener("click", (e) => { if (e.target === dlg) dlg.close(); });
  }
  dlg.innerHTML = `<div class="dh"><h2>${esc(title)}</h2><button class="btn" data-close>Close</button></div>
    <div class="db">${terms.map(glossaryEntryHTML).join("")}</div>`;
  dlg.showModal();
}

/* One recent filing: plain heading, then the filing's own first sentence(s), quoted. */
function recentItemBody(it) {
  const events = (it.events || []).map((ev) => `<div class="ev">${ev.label ? `<b>${esc(ev.label)}</b>` : ""}
      ${ev.quote ? `<blockquote class="q-small">“${esc(ev.quote)}”</blockquote>` : ""}</div>`).join("");
  return `<div><span class="muted small">${esc(it.date)}</span> — ${esc(it.title)}
      ${it.url ? `<a href="${esc(it.url)}" target="_blank" rel="noopener">Open filing</a>` : ""}</div>${events}
      ${(it.events || []).some((e) => e.quote) ? `<p class="small muted">Quoted word for word from the filing.</p>` : ""}`;
}

/* The company's own words, quoted, with the filing they come from. */
function quoteHTML(q) {
  const src = q.src ? ` — <a href="${esc(q.src.url)}" target="_blank" rel="noopener">${esc(q.src.form)} filed ${esc(q.src.filed)}</a>` : "";
  return `<div class="cquote">${q.heading ? `<b>${esc(q.heading)}</b>` : ""}
    <blockquote class="q-small">“${esc(q.quote)}”</blockquote>
    <p class="small muted">In the company's own words${src}.</p></div>`;
}

/* The company's own revenue outlook (earlier earnings releases) next to the revenue it later reported. "Above",
   "within" and "below" only compare numbers. */
function trackHTML(rows, co) {
  const word = { within: "Within the range", above: "Above the range", below: "Below the range" };
  const body = rows.map((r) => `<tr><td data-l="Period">${esc(r.period)}${r.end ? `<span class="chg">ended ${esc(r.end)}</span>` : ""}</td>
    <td data-l="The company's outlook" style="white-space:normal;text-align:left">${esc(fmt(r.low, "money"))} to ${esc(fmt(r.high, "money"))}
      <span class="chg">“${esc(r.quote.length > 220 ? r.quote.slice(0, 220).replace(/\s+\S*$/, "") + " …" : r.quote)}” —
      ${r.url ? `<a href="${esc(r.url)}" target="_blank" rel="noopener">release filed ${esc(r.filed)}</a>` : `release filed ${esc(r.filed)}`}</span></td>
    <td data-l="Revenue reported">${r.actual ? valueHTML(r.actual, "revenue", co.cik) : `<span class="nr">Not reported yet</span>`}</td>
    <td data-l="Compared">${r.result ? `<b>${esc(word[r.result])}</b>` : "—"}</td></tr>`).join("");
  return `<h3 class="sub-q">Did revenue land within the company's own outlook?</h3>
    <div class="table-wrap stack"><table><thead><tr><th scope="col">Period</th><th scope="col" style="text-align:left">The company's revenue outlook</th>
      <th scope="col">Revenue reported</th><th scope="col">Compared</th></tr></thead><tbody>${body}</tbody></table></div>
    <p class="small muted">Read automatically from the outlook in the company's earlier earnings releases: only plain revenue ranges that name their
      period are used ("approximately $X, plus or minus Y%" becomes the range X − Y% to X + Y%). "Above", "within" and "below" only compare the numbers;
      they do not say whether the result was good or bad. Adjusted, organic or subscription revenue, growth rates and constant-currency outlooks are
      not compared. Check the quote: an outlook can exclude something (for example a recent acquisition).</p>`;
}

/* Risk factor headings found in one year's 10-K only (automatic comparison). */
function riskHTML(c) {
  const list = (xs) => `<ul class="chg-list">${xs.map((x) => `<li>“${esc(x)}”</li>`).join("")}</ul>`;
  const more = (shown, total) => (total > shown ? `<p class="small muted">${total - shown} more are not listed here.</p>` : "");
  return `<p class="small muted">Matched automatically: headings with mostly the same words count as the same risk, so small rewording is not shown.
      A new heading does not say how likely or large a risk is.</p>
    ${c.added.length ? `<h3 class="sub-q">Found in the latest 10-K only (<a href="${esc(c.src.url)}" target="_blank" rel="noopener">${esc(c.src.form)} filed ${esc(c.src.filed)}</a>)</h3>${list(c.added)}${more(c.added.length, c.addedCount)}` : "<p>The automatic comparison found no heading in the latest 10-K that was not in the one before.</p>"}
    ${c.removed.length ? `<h3 class="sub-q">Found in the one before only (<a href="${esc(c.prevSrc.url)}" target="_blank" rel="noopener">${esc(c.prevSrc.form)} filed ${esc(c.prevSrc.filed)}</a>)</h3>${list(c.removed)}${more(c.removed.length, c.removedCount)}` : "<p>The automatic comparison found no heading from the one before that is missing now.</p>"}`;
}

/* Sentences added to / removed from a section of the annual report compared with the year before. */
function changesHTML(c) {
  const list = (xs) => `<ul class="chg-list">${xs.map((x) => `<li>“${esc(x)}”</li>`).join("")}</ul>`;
  if (!c.added.length && !c.removed.length)
    return `<p>The wording of this section is the same as in the previous annual report.</p>`;
  return `<h3 class="sub-q">What changed compared with the previous annual report</h3>
    ${c.added.length ? `<p><b>New or changed wording</b> (<a href="${esc(c.src.url)}" target="_blank" rel="noopener">${esc(c.src.form)} filed ${esc(c.src.filed)}</a>):</p>${list(c.added)}` : ""}
    ${c.removed.length ? `<p><b>Wording no longer there</b> (<a href="${esc(c.prevSrc.url)}" target="_blank" rel="noopener">${esc(c.prevSrc.form)} filed ${esc(c.prevSrc.filed)}</a>):</p>${list(c.removed)}` : ""}
    <p class="small muted">Sentences are compared word for word, so a changed number (for example square feet) shows as both new and removed wording.</p>`;
}

/* ================= SEARCH, ADD, FAVOURITES =================
   The site has no server, so adding a company or changing favourites opens a pre-filled GitHub request
   ("add NVDA"); the repository's workflow applies it and rebuilds the data (about 5 minutes). */
let SITE = null;      // watchlist.json: companies on the site, favourites, repo
let TICKERS = null;   // [[ticker, name], …] for every SEC-listed company
async function siteInfo() {
  if (!SITE) SITE = await load("data/watchlist.json");
  return SITE;
}
function requestURL(command) {
  const repo = SITE?.repo;
  if (!repo) return null;
  const body = `Sent from the Stock Facts site.\n\nPress "Submit new issue" (or "Create") below. The site will update in about 5 minutes; this request then closes itself.`;
  return `https://github.com/${repo}/issues/new?title=${encodeURIComponent(command)}&body=${encodeURIComponent(body)}`;
}
const onSite = (t) => (SITE?.companies || []).some((c) => c.ticker === t);
const isFav = (t) => (SITE?.favourites || []).includes(t);
function starHTML(t) {
  const fav = isFav(t);
  const url = requestURL(`${fav ? "unfavourite" : "favourite"} ${t}`);
  return url ? `<a class="star${fav ? " on" : ""}" href="${esc(url)}" target="_blank" rel="noopener"
    title="${fav ? "Remove from favourites" : "Add to favourites"} — opens a pre-filled GitHub request; press Submit and the site updates in about 5 minutes">${fav ? "★ Favourite" : "☆ Add to favourites"}</a>` : "";
}
/* "Remove from my site": the same pre-filled GitHub request as "Add" ("remove NVDA"); pressing Submit there confirms it. */
function removeHTML(t) {
  const url = requestURL(`remove ${t}`);
  return url ? `<a class="star remove" href="${esc(url)}" target="_blank" rel="noopener"
    title="Opens a pre-filled GitHub request — press Submit to remove ${esc(t)} from your site (about 5 minutes). Nothing changes if you do not submit it.">✕ Remove from my site</a>` : "";
}
function initSearch() {
  const input = document.getElementById("search"), box = document.getElementById("search-results");
  if (!input) return;
  const show = async () => {
    const q = input.value.trim().toLowerCase();
    if (!q) { box.hidden = true; return; }
    await siteInfo();
    if (!TICKERS) TICKERS = await load("data/tickers.json");
    const score = ([t, n]) => {
      const tl = t.toLowerCase(), nl = n.toLowerCase();
      if (tl === q) return 0;
      if (tl.startsWith(q)) return 1;
      if (nl.startsWith(q)) return 2;
      if (nl.includes(q)) return 3;
      return 9;
    };
    const hits = TICKERS.map((r) => [score(r), r]).filter(([sc]) => sc < 9)
      .sort((a, b) => a[0] - b[0] || a[1][0].length - b[1][0].length).slice(0, 10).map(([, r]) => r);
    box.innerHTML = hits.length ? hits.map(([t, n]) => {
      const add = requestURL(`add ${t}`);
      const action = onSite(t) ? `<a class="btn btn-info" href="company.html?t=${encodeURIComponent(t)}">Open</a>${starHTML(t)}${removeHTML(t)}`
        : add ? `<a class="btn btn-info" href="${esc(add)}" target="_blank" rel="noopener"
            title="Opens a pre-filled GitHub request — press Submit; the company's page is ready in about 5 minutes">+ Add to my site</a>` : "";
      return `<div class="sr"><span><b>${esc(t)}</b> <span class="muted">${esc(n)}</span></span><span class="sr-act">${action}</span></div>`;
    }).join("") + `<p class="small muted sr-help">"Add" and "☆" open GitHub with the request already filled in: press Submit, and the site updates in about 5 minutes.</p>`
      : `<p class="small muted sr-help">No US-listed company matches "${esc(input.value)}".</p>`;
    box.hidden = false;
  };
  let t;
  input.addEventListener("input", () => { clearTimeout(t); t = setTimeout(show, 120); });
  input.addEventListener("focus", show);
  document.addEventListener("click", (e) => { if (!e.target.closest(".search")) box.hidden = true; });
  input.addEventListener("keydown", (e) => {
    if (e.key === "Escape") { box.hidden = true; input.blur(); }
    if (e.key === "Enter") { const first = box.querySelector(".sr a"); if (first) first.click(); }
  });
}

/* Insider trades: one row per Form 4 and kind of trade, in neutral colours (a purchase or sale is not "good" or "bad"). */
function tradesHTML(sec, co) {
  const link = (accn) => secIndex(co.cik, accn);
  const CALC = `<span class="calc" title="Calculated by this site from the figures on the Form 4">Calculated</span>`;
  const rows = sec.trades.map((t) => {
    const avg = t.fills > 1;
    const price = t.price ? `${esc(fmt(t.price, "eps"))}${avg ? ` ${CALC}<span class="chg">average of ${t.fills} parts${t.priceLow !== t.priceHigh ? `, ${esc(fmt(t.priceLow, "eps"))}–${esc(fmt(t.priceHigh, "eps"))}` : ""}</span>` : ""}` : `<span class="nr">Not reported</span>`;
    return `<tr><td data-l="Date">${esc(t.date)}</td><td data-l="Who" style="white-space:normal">${esc(t.owner)}<span class="chg">${esc(t.role)}</span></td>
      <td data-l="What" style="white-space:normal">${esc(t.label)}${t.planned ? ` <span class="calc" title="Marked on the Form 4 as made under a pre-arranged 10b5-1 trading plan">10b5-1 plan</span>` : ""}</td>
      <td data-l="Shares">${t.shares ? Math.round(t.shares).toLocaleString("en-US") : `<span class="nr">Not reported</span>`}</td><td data-l="Price">${price}</td>
      <td data-l="Value">${t.value ? `<a class="v" href="${link(t.accn)}" target="_blank" rel="noopener">${esc(fmt(t.value, "money"))}</a> ${CALC}` : `<a href="${link(t.accn)}" target="_blank" rel="noopener">Form 4</a>`}</td></tr>`;
  }).join("");
  const proposed = sec.proposed?.length ? `<h3 class="sub-q">Proposed sales (${termHTML("form_144", "Form 144")}, last 90 days)</h3>
    <ul class="plain">${sec.proposed.map((p) => `<li>${esc(p.filed)} — <b>${esc(p.person || "")}</b>${p.relationship ? ` (${esc(p.relationship)})` : ""}:
      plans to sell ${p.shares != null ? Math.round(p.shares).toLocaleString("en-US") : "?"} shares${p.value ? ` worth about ${esc(fmt(p.value, "money"))}` : ""}${p.saleDate ? ` around ${esc(p.saleDate)}` : ""}
      — <a href="${link(p.accn)}" target="_blank" rel="noopener">open the notice</a></li>`).join("")}</ul>
    <p class="small muted">A Form 144 is a notice of a planned sale; the sale itself is reported later on a Form 4 (above) if it happens.</p>` : "";
  return `<h3 class="sub-q">Trades in the last 12 months (newest first${sec.trades.length >= 60 ? ", latest 60 shown" : ""})</h3>
    <div class="table-wrap trades-wrap stack"><table><thead><tr><th>Date</th><th>Who</th><th>What</th><th>Shares</th><th>Price</th><th>Value</th></tr></thead>
    <tbody>${rows || `<tr><td colspan="6" class="nr">No trades reported in the last 12 months.</td></tr>`}</tbody></table></div>${proposed}`;
}

/* Large shareholders (Schedules 13D / 13G), latest stake per holder as filed. */
function holdersHTML(sec, co) {
  const rows = (sec.holders || []).map((h) => `<tr><td data-l="Holder" style="white-space:normal">${esc(h.holder)}</td>
    <td data-l="Stake">${h.percent != null ? `<a class="v" href="${secIndex(co.cik, h.accn)}" target="_blank" rel="noopener">${h.percent.toFixed(2)}%</a>` : `<a href="${secIndex(co.cik, h.accn)}" target="_blank" rel="noopener">Not reported</a>`}
      ${h.belowFive ? `<span class="chg">below 5%</span>` : ""}</td>
    <td data-l="Shares">${h.shares != null ? Math.round(h.shares).toLocaleString("en-US") : `<span class="nr">Not reported</span>`}</td>
    <td data-l="As of">${esc(h.eventDate || "")}<span class="chg">filed ${esc(h.filed)}</span></td>
    <td data-l="Type">${h.active ? termHTML("schedule_13d", "13D (may seek influence)") : termHTML("schedule_13g", "13G (passive)")}</td></tr>`).join("");
  const older = (sec.olderHolderFilings || []).length ? `<p class="small muted">Older 5%+ ownership reports (before the SEC's structured format):
    ${sec.olderHolderFilings.map((f) => `<a href="${esc(f.url)}" target="_blank" rel="noopener">${esc(f.form)} ${esc(f.filed)}</a>`).join(" · ")}</p>` : "";
  return (rows ? `<div class="table-wrap cmp-wrap stack"><table><thead><tr><th>Holder</th><th>Stake</th><th>Shares</th><th>As of</th><th>Type</th></tr></thead><tbody>${rows}</tbody></table></div>` : "") + older;
}

/* Valuation ratios as plain-language cards: the latest year (public float, from the 10-K cover) vs the company's own
   earlier years and vs similar companies. "Lower / about / higher than usual" only compares numbers (±15%); not a verdict. */
function ratiosHTML(sec, co, sectors) {
  const defs = sec.ratioDefs || [], R = sec.ratios || {};
  if (!defs.length || !Object.keys(R).length) return "";
  const band = sec.inLine || 0.15;
  const NAMES = { pe: ["Price vs profit", "pe_ratio"], pfcf: ["Price vs spare cash", "pfcf_ratio"], fcfYield: ["Spare cash vs price", "fcf_yield"],
    evEbitda: ["Whole company (with debt) vs main-business earnings", "ev_ebitda"], pb: ["Price vs book value", "pb_ratio"] };
  const ind = sectors ? industryFor(co, sectors) : null;
  const mine = sectors?.companies?.[co.ticker]?.valuation;
  const peerStat = (key) => {
    if (!ind) return null;
    for (const lv of ind.levels) { const st = lv.valuation?.[key]; if (st && st.median != null) return { ...st, level: lv }; }
    return null;
  };
  const cmp = (v, avg) => (v == null || !avg || avg <= 0) ? null : Math.abs(v / avg - 1) <= band ? "in line with" : v < avg ? "below" : "above";
  const word = { below: "Lower than usual", "in line with": "About usual", above: "Higher than usual" };
  const ownWord = (o) => o.outside === "below" ? `Lower than in any of those years` : o.outside === "above" ? `Higher than in any of those years`
    : word[o.label] || "No comparison (the usual level is zero or below)";
  const pword = { below: "Lower than similar companies", "in line with": "About the same as similar companies", above: "Higher than similar companies" };
  const show = (v, kind) => kind === "pct" ? fmt(v, "pct") : `${v.toFixed(1).replace("-", "−")}×`;
  // one plain sentence: what the number means in dollars
  const plain = (key, v) => ({
    pe: `The shares held by the public were valued at about ${perDollar(v)} for each $1 of profit over 12 months.`,
    pfcf: `The shares held by the public were valued at about ${perDollar(v)} for each $1 of spare cash (free cash flow) over 12 months.`,
    fcfYield: v >= 0 ? `For each $100 the public's shares were worth, the business produced about ${fmt(v * 100, "eps")} of spare cash over 12 months.`
      : `The business used more cash than it brought in over 12 months (free cash flow below zero).`,
    evEbitda: `The public's shares plus the company's debt, minus its cash, came to about ${perDollar(v)} for each $1 the main business earned before interest, taxes, depreciation and amortization.`,
    pb: `The shares held by the public were valued at about ${perDollar(v)} for each $1 of shareholders' equity on the balance sheet.`,
  }[key]);
  // a bar from low to high with the company's dot (and, for peers, the median as a tick)
  // a bar from the lowest to the highest value shown (numbers at both ends), the shaded range, a labelled tick and the dot
  const bar = (lo, hi, dot, tick, label, kind, tickWord) => {
    const a = Math.min(lo, dot, tick ?? dot), b = Math.max(hi, dot, tick ?? dot), span = b - a || 1;
    const pos = (x) => `${(((x - a) / span) * 92 + 4).toFixed(1)}%`;
    return `<div class="rbar" role="img" aria-label="${esc(label)}"><span class="rbar-lo">${esc(show(a, kind))}</span><span class="rbar-track">
      <i class="rbar-range" style="left:${pos(lo)};width:calc(${pos(hi)} - ${pos(lo)})"></i>${tick != null ? `<i class="rbar-tick" style="left:${pos(tick)}"><b>${esc(tickWord)}</b></i>` : ""}
      <i class="rbar-dot" style="left:${pos(dot)}"></i></span><span class="rbar-hi">${esc(show(b, kind))}</span></div>`;
  };
  const cards = defs.map(([key, , kind, formula]) => {
    const r = R[key] || {}, last = r.latest || {}, [title, term] = NAMES[key];
    if (last.v == null) {
      const notPos = { pe: "the profit over 12 months was zero or below (a loss)", pfcf: "the spare cash (free cash flow) over 12 months was zero or below",
        pb: "shareholders' equity was zero or below", fcfYield: "a figure it needs is missing" }[key];
      const why = last.why === "missing" ? `Not enough data yet: a figure it needs for ${esc(last.date || "that date")} is not in the SEC data (for example, a company listed recently has no 12-month total yet).`
        : last.why === "ebitdaNotPositive" ? "Not shown: the main business's earnings before interest, taxes, depreciation and amortization (EBITDA) were zero or below."
        : last.why === "evNotPositive" ? "Not shown: the company's cash was larger than the public float plus its debt."
        : last.why === "notPositive" ? `Not shown: ${notPos}.` : "Not shown.";
      return `<div class="rcard"><h4>${termHTML(term, title)}</h4><p class="nr">${why}</p></div>`;
    }
    const o5 = r.own5, o10 = r.own10, ps = peerStat(key), mv = mine?.[key];
    const own = o5 || o10;
    const ownLine = own ? `<div class="rrow"><div class="rrow-h">Its own earlier years, ${esc(own.from)}–${esc(own.to)}${own.n < own.of ? ` <span class="muted small">(${own.n} of ${own.of} years have this ratio; the others had a loss or no figure)</span>` : ""}</div>
        ${bar(own.min, own.max, last.v, own.avg, `${show(last.v, kind)} compared with its range of ${show(own.min, kind)} to ${show(own.max, kind)}, usual level ${show(own.avg, kind)}`, kind, "usual")}
        <p><b>${esc(ownWord(own))}</b> <span class="muted">— usual (middle) level ${esc(show(own.avg, kind))}, range ${esc(show(own.min, kind))} to ${esc(show(own.max, kind))}</span>${calcBadge(`Calculated: the middle value (median) of this ratio in the ${own.n} years before the latest with a figure (${own.from}–${own.to}), each on the same public-float basis. "About usual" = within ±${Math.round(band * 100)}% of it.`)}</p>
        ${o5 && o10 && o10.n > o5.n ? `<p class="small muted">Over ${esc(o10.from)}–${esc(o10.to)} (${o10.n} years with a figure): ${esc(ownWord(o10).toLowerCase())}, usual level ${esc(show(o10.avg, kind))}.</p>` : ""}</div>`
      : `<div class="rrow"><div class="rrow-h">Its own past</div><p class="muted">Fewer than 3 earlier years with this figure.</p></div>`;
    const peerLine = !sectors ? `<div class="rrow"><div class="rrow-h">Similar companies</div><p class="muted">Loading…</p></div>`
      : !ps || mv == null ? `<div class="rrow"><div class="rrow-h">Similar companies</div><p class="muted">${!ps ? "Not enough similar companies with this figure." : `Not available for ${esc(co.ticker)} on the comparison basis.`}</p></div>`
      : `<div class="rrow"><div class="rrow-h">Similar companies <span class="muted small">(${ps.n} in ${esc(ps.level.label)})</span></div>
        ${bar(ps.p25, ps.p75, mv, ps.median, `${co.ticker} ${show(mv, kind)}; middle half of similar companies ${show(ps.p25, kind)} to ${show(ps.p75, kind)}; median ${show(ps.median, kind)}`, kind, "median")}
        <p><b>${esc(pword[cmp(mv, ps.median)] || "No comparison (the median is zero or below)")}</b> <span class="muted">— on a calendar-${sectors.valuationYear} basis, the same for every company: ${esc(co.ticker)} ${esc(show(mv, kind))}, median ${esc(show(ps.median, kind))}; the shaded part is the middle half of them</span>${calcBadge(`Calculated: each company's public float (10-K cover, during ${sectors.valuationYear}) with its calendar-year ${sectors.valuationYear} figures — the same basis for ${co.ticker} and the ${ps.n} companies in ${ps.level.label} (SEC codes ${ps.level.range}). "About the same" = within ±${Math.round(band * 100)}% of the median.`)}</p></div>`;
    return `<div class="rcard"><h4>${termHTML(term, title)} <span class="muted small">(${esc(defs.find((d) => d[0] === key)[1])})</span></h4>
      <p class="rval"><a class="v" href="${secIndex(co.cik, last.p)}" target="_blank" rel="noopener">${esc(show(last.v, kind))}</a>${calcBadge(`Calculated: ${formula}. Public float on ${last.date} (10-K cover).`)}
        <span class="small muted">on ${esc(last.date)}</span></p>
      <p>${esc(plain(key, last.v))}</p>${ownLine}${peerLine}</div>`;
  }).join("");
  return `<h3 class="sub-q">Valuation ratios — compared with its own past and with similar companies</h3>
    <p class="small muted">"Lower" or "higher than usual" only compares numbers; it does not mean good or bad — a ratio is often low or high for a reason
      (for example the market expects profits to fall or to grow). All use the public float from the 10-K cover (once a year), which leaves out shares
      held by insiders and other affiliates — so a company with large insider holdings shows lower ratios than one without.${sec.bank ? " For banks and lenders only P/E and P/B are shown." : ""}</p>
    <div class="rkey" aria-hidden="true"><span><i class="k-dot"></i> this company (latest)</span><span><i class="k-tick"></i> usual level of its own earlier years, or median of similar companies</span>
      <span><i class="k-range"></i> its own range, or the middle half of similar companies</span><span>numbers at the ends: the lowest and highest values on the bar</span></div>
    <div class="rcards">${cards}</div>`;
}

/* Facts to read next to the valuation (each links to its section); no conclusion is drawn. */
function checksHTML(sec, co, st) {
  const c = sec.checks || [];
  if (!c.length) return "";
  const has = (id) => st.sections.some((s) => s.id === id);
  return `<h3 class="sub-q">Checks alongside the valuation</h3>
    <p class="small muted">Facts from the filings that are often read together with valuation ratios. They are not a verdict.</p>
    <ul class="checks">${c.map((x) => `<li>${partsHTML(x.parts, co.cik, false)}${has(x.section) ? ` <a class="small" href="#${esc(x.section)}">See section →</a>` : ""}</li>`).join("")}</ul>`;
}

/* Yearly public float (SEC, 10-K cover) with the company's own 12-month figures to that date. */
function floatHTML(sec, co) {
  const h = sec.floatHistory || [];
  const L = (p, t) => `<a class="v" href="${secIndex(co.cik, p)}" target="_blank" rel="noopener">${t}</a>`;
  const C = `<span class="calc">Calculated</span>`;
  const row = (r) => `<tr><td data-l="Date">${esc(r.date)}${r.dateNote ? `<span class="chg" title="${esc(r.dateNote)}">date corrected ⓘ</span>` : ""}</td>
    <td data-l="Public float">${L(r.p, esc(fmt(r.v, "money")))}<span class="chg">${esc(r.form)} filed ${esc(r.filed)}</span></td>
    <td data-l="Revenue (12 months)">${r.revenue ? `${esc(fmt(r.revenue.v, "money"))} ${C}` : `<span class="nr">Not reported</span>`}</td>
    <td data-l="Float ÷ revenue">${r.ps ? `${esc(fmt(r.ps, "x"))} ${C}` : "—"}</td>
    <td data-l="Float ÷ net income">${r.pe ? `${esc(fmt(r.pe, "x"))} ${C}` : r.loss ? "Loss" : "—"}</td>
    ${sec.bank ? "" : `<td data-l="FCF ÷ float">${r.fcfYield != null ? `${esc(fmt(r.fcfYield, "pct"))} ${C}` : "—"}</td>`}</tr>`;
  const all = h.slice().reverse();
  const head = `<thead><tr><th>Date</th><th>Public float</th><th>Revenue (12 months)</th><th>Float ÷ revenue</th><th>Float ÷ net income</th>${sec.bank ? "" : "<th>FCF ÷ float</th>"}</tr></thead>`;
  const rows = all.slice(0, 5).map(row).join("");
  const older = all.length > 5 ? `<details class="older"><summary>Show ${all.length - 5} earlier years</summary>
    <div class="table-wrap stack"><table>${head}<tbody>${all.slice(5).map(row).join("")}</tbody></table></div></details>` : "";
  const notes = [...(sec.floatNotes || []), ...h.filter((r) => r.dateNote).map((r) => r.dateNote)];
  return (rows ? `<h3 class="sub-q">Each year, from the company's 10-K cover (public — the same for everyone)</h3>
    <div class="table-wrap stack"><table>${head}<tbody>${rows}</tbody></table></div>${older}
    <p class="small muted">The 12-month figures are the sum of the four quarters to that date (Calculated). Because the public float leaves out insiders' and other affiliates' shares, these multiples are usually lower than the usual P/E and P/S.${sec.bank ? " Free cash flow measures are not shown for banks and lenders: their cash flow mostly reflects lending activity (loans made and repaid), not the business's spare cash." : ""}</p>`
    : `<p class="nr">The company's 10-K cover figures are not available in the SEC data.</p>`) +
    (notes.length ? `<p class="small muted">${notes.map(esc).join(" ")}</p>` : "");
}

/* ---- Private live view: price from Finnhub with the user's OWN key, kept only in this browser. ----
   Nothing here is sent anywhere except the request to Finnhub; nothing is saved to the public site. */
const LIVE_KEY = "finnhubKey";
function marketOpen(d = new Date()) {
  const p = Object.fromEntries(new Intl.DateTimeFormat("en-US", { timeZone: "America/New_York", weekday: "short", hour: "numeric", minute: "numeric", hourCycle: "h23" })
    .formatToParts(d).map((x) => [x.type, x.value]));
  const m = +p.hour * 60 + +p.minute;
  return !["Sat", "Sun"].includes(p.weekday) && m >= 570 && m < 960;  // 9:30–16:00 New York (on holidays it shows the last price)
}
function initLive(sec, co, root) {
  const inp = sec.live;
  let timer = null, run = 0;
  const symbol = co.ticker.replace(/-/g, ".");  // SEC writes BRK-B, Finnhub BRK.B
  const askKey = () => {
    const k = prompt("Paste your free Finnhub API key.\n\nIt is saved only in this browser on this device (not on the website, not on GitHub). Remove it any time with the 'Remove key' button.");
    if (k && k.trim()) { localStorage.setItem(LIVE_KEY, k.trim()); draw(); window.dispatchEvent(new Event("finnhub-key")); }
  };
  // while the market is closed, check every 5 minutes (without calling Finnhub) whether it has opened
  const waitForOpen = () => { timer = setTimeout(() => (marketOpen() ? draw() : waitForOpen()), 5 * 60000); };
  const draw = async () => {
    clearTimeout(timer);
    const me = ++run;  // a newer call replaces this one (no double refresh chains)
    const key = localStorage.getItem(LIVE_KEY);
    if (!inp) { root.innerHTML = ""; return; }
    if (inp.unavailable) { root.innerHTML = `<div class="live-box"><b>Today's price and measures — private view</b><p class="nr">${esc(inp.unavailable)}</p></div>`; return; }
    if (!key) {
      root.innerHTML = `<div class="live-box"><b>Today's price and measures — private view</b>
        <p class="small">Prices come from a third party (Finnhub) and its free plan is for personal use only, so they are not published on this site.
        To see them on <i>your</i> screen, add your own free Finnhub key — it stays in this browser only.</p>
        <button class="btn" id="live-add">Add my Finnhub key</button></div>`;
      $("#live-add", root).onclick = askKey;
      return;
    }
    let q, badKey = false;
    try {
      const r = await fetch(`https://finnhub.io/api/v1/quote?symbol=${encodeURIComponent(symbol)}&token=${encodeURIComponent(key)}`, { cache: "no-store" });
      if (r.status === 401 || r.status === 403) { badKey = true; throw new Error("Finnhub did not accept the key (check it, or the free plan may not cover this)"); }
      if (r.status === 429) throw new Error("Finnhub's free limit was reached — it will try again in a minute");
      if (!r.ok) throw new Error(`Finnhub answered ${r.status}`);
      q = await r.json();
      if (!q || !q.c) throw new Error("Finnhub has no current price for this ticker");
    } catch (e) {
      if (me !== run) return;
      root.innerHTML = `<div class="live-box"><b>Today's price — private view</b><p class="nr">${esc(e.message)}.</p>
        <button class="btn" id="live-rm">Remove key</button> <button class="btn" id="live-add">Change key</button></div>`;
      $("#live-rm", root).onclick = () => { localStorage.removeItem(LIVE_KEY); draw(); window.dispatchEvent(new Event("finnhub-key")); };
      $("#live-add", root).onclick = askKey;
      if (!badKey) timer = setTimeout(draw, 60000);  // a rejected key is not retried
      return;
    }
    if (me !== run) return;
    const price = q.c, mcap = price * inp.shares;
    const when = q.t ? new Date(q.t * 1000).toLocaleString() : "";
    const chg = q.pc ? (price - q.pc) / q.pc : null;
    const C = (t) => `<span class="calc" title="${esc(t)}">Calculated</span>`;
    const ni = inp.netIncome?.v, rev = inp.revenue?.v, fcf = inp.fcf?.v;
    const line = (label, term, val, plain, how) => `<tr><td data-l="Measure">${termHTML(term, label)}</td><td data-l="Value"><b>${val}</b></td>
      <td data-l="In plain words" style="white-space:normal;text-align:left">${plain}<span class="chg">How: ${how}</span></td></tr>`;
    const per = (x) => esc(perDollar(x));
    const pe = ni > 0 ? mcap / ni : null, ps = rev > 0 ? mcap / rev : null, fy = fcf != null ? fcf / mcap : null;
    const qtr = esc(inp.quarter);
    const open = marketOpen();
    root.innerHTML = `<div class="live-box">
      <p><b>Price: ${esc(fmt(price, "eps"))}</b>${chg != null ? ` <span class="dir ${chg >= 0 ? "up" : "down"}">${chg >= 0 ? "↑" : "↓"} ${(Math.abs(chg) * 100).toFixed(2)}% vs previous close ${esc(fmt(q.pc, "eps"))}</span>` : ""}
        <span class="small muted"> · ${esc(when)} · ${open ? "market open — refreshes every minute" : "market closed — last price"}</span></p>
      <p class="small third-party">Third-party price (Finnhub) — not from the company or the SEC. Shown only in this browser.</p>
      <div class="table-wrap stack"><table><tbody>
      ${line("Market value", "market_cap", esc(fmt(mcap, "money")) + " " + C("price × shares"),
        `All its shares together are worth about ${esc(fmt(mcap, "money"))} at today's price.`, `price × ${Math.round(inp.shares).toLocaleString("en-US")} shares outstanding on ${esc(inp.sharesDate)} (<a href="${secIndex(co.cik, inp.sharesAccn)}" target="_blank" rel="noopener">filing cover</a>)`)}
      ${line("P/E", "pe_ratio", ni == null ? "Not reported" : ni > 0 ? esc(fmt(pe, "x")) + " " + C("market value ÷ net income") : ni < 0 ? "Not meaningful (loss)" : "Not meaningful (no profit)",
        ni == null ? "Net income is not reported in the filing data, so there is no P/E."
          : ni > 0 ? `At today's price, the company is valued at about ${per(pe)} for every $1 of profit it made in the 12 months to ${qtr}.`
          : ni < 0 ? `The company lost money in the 12 months to ${qtr}, so there is no profit to compare the price with.`
          : `The company made no profit in the 12 months to ${qtr}, so there is no P/E.`, `market value ÷ net income of the 12 months to ${esc(inp.quarter)} (${ni != null ? esc(fmt(ni, "money")) : "Not reported"})`)}
      ${line("P/S", "ps_ratio", rev > 0 ? esc(fmt(ps, "x")) + " " + C("market value ÷ revenue") : rev == null ? "Not reported" : "Not meaningful (no revenue)",
        rev > 0 ? `At today's price, the company is valued at about ${per(ps)} for every $1 of sales in the 12 months to ${qtr}.`
          : rev == null ? "Revenue is not reported in the filing data." : `The company reported no revenue in the 12 months to ${qtr}.`, `market value ÷ revenue of the 12 months to ${esc(inp.quarter)} (${rev != null ? esc(fmt(rev, "money")) : "Not reported"})`)}
      ${sec.bank ? "" : line("FCF yield", "fcf_yield", fcf != null ? esc(fmt(fy, "pct")) + " " + C("free cash flow ÷ market value") : "Not reported",
        fcf == null ? "Free cash flow is not reported in the filing data."
          : fcf >= 0 ? `For every $100 the company is valued at, its business produced about ${esc(fmt(fy * 100, "eps"))} of spare cash in the 12 months to ${qtr}.`
          : `In the 12 months to ${qtr}, the cash from the business did not cover its spending on equipment and property (free cash flow ${esc(fmt(fcf, "money"))}), so there was no spare cash.`, `free cash flow of the 12 months to ${esc(inp.quarter)} ÷ market value`)}
      ${sec.bank ? "" : line("P/FCF", "pfcf_ratio", fcf > 0 ? esc(fmt(mcap / fcf, "x")) + " " + C("market value ÷ free cash flow") : fcf == null ? "Not reported" : "Not meaningful (no spare cash)",
        fcf > 0 ? `At today's price, the company is valued at about ${per(mcap / fcf)} for every $1 of spare cash its business produced in the 12 months to ${qtr}.` : "Free cash flow was not above zero, so there is no P/FCF.",
        `market value ÷ free cash flow of the 12 months to ${esc(inp.quarter)}`)}
      ${sec.bank ? "" : (() => {
        const ev = inp.cash && inp.debt ? mcap + inp.debt.v - inp.cash.v : null, eb = inp.ebitda?.v;
        const ok = ev != null && eb > 0 && ev > 0;
        return line("EV/EBITDA", "ev_ebitda", ok ? esc(fmt(ev / eb, "x")) + " " + C("(market value + total debt − cash) ÷ EBITDA") : "Not reported or not meaningful",
          ok ? `Market value plus debt minus cash is about ${per(ev / eb)} for every $1 of EBITDA in the 12 months to ${qtr}.` : "EBITDA, debt or cash is missing, or EBITDA or the value with debt was not above zero.",
          `(market value + total debt ${inp.debt?.none ? "(no borrowings line: counted as none) " : ""}− cash at the end of ${esc(inp.quarter)}) ÷ (operating income + depreciation and amortization, 12 months)`);
      })()}
      ${line("P/B", "pb_ratio", inp.equity?.v > 0 ? esc(fmt(mcap / inp.equity.v, "x")) + " " + C("market value ÷ shareholders' equity") : "Not reported or not meaningful",
        inp.equity?.v > 0 ? `At today's price, the company is valued at about ${per(mcap / inp.equity.v)} for every $1 of shareholders' equity on its balance sheet at the end of ${qtr}.` : "Shareholders' equity is missing or not above zero.",
        `market value ÷ shareholders' equity at the end of ${esc(inp.quarter)}`)}
      </tbody></table></div>
      <p class="small muted">Facts only — these numbers do not say whether the share is cheap or expensive. Today's ratios use the full market value, so they are not compared with the yearly ratios above (which use the public float).
        <button class="btn" id="live-rm">Remove key from this browser</button></p></div>`;
    $("#live-rm", root).onclick = () => { localStorage.removeItem(LIVE_KEY); draw(); window.dispatchEvent(new Event("finnhub-key")); };
    if (open) timer = setTimeout(draw, 60000); else waitForOpen();
  };
  draw();
}

/* ---- Private view: next earnings date and estimates (Finnhub, the user's own key, this browser only).
   Third-party data, in its own block apart from the filing facts and labelled as such. Finnhub's terms allow personal
   use only, so nothing here is published or saved on the site. Buy/sell opinions and price targets are not shown. */
const EARN_WHEN = { bmo: "before the market opens", amc: "after the market closes", dmh: "during market hours" };
const nyToday = () => new Intl.DateTimeFormat("en-CA", { timeZone: "America/New_York", year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date());
function earningsHTML(list, today, ticker, symbol) {
  const okDate = (s) => typeof s === "string" && /^\d{4}-\d{2}-\d{2}$/.test(s) && !isNaN(Date.parse(`${s}T12:00:00Z`)) && new Date(`${s}T12:00:00Z`).toISOString().slice(0, 10) === s;
  const rows = (Array.isArray(list) ? list : []).filter((r) => r && typeof r === "object" && okDate(r.date) && (!r.symbol || !symbol || r.symbol === symbol))
    .sort((a, b) => (a.date < b.date ? -1 : 1));
  const num = (v) => typeof v === "number" && isFinite(v);
  const hasActual = (r) => num(r.epsActual) || num(r.revenueActual);
  const next = rows.find((r) => r.date > today || (r.date === today && !hasActual(r)));
  const recent = rows.filter((r) => r.date <= today && hasActual(r)).pop();
  const day = (d) => new Date(`${d}T12:00:00Z`).toLocaleDateString("en-US", { weekday: "long", year: "numeric", month: "long", day: "numeric", timeZone: "UTC" });
  const eps = (v) => (num(v) ? esc(fmt(v, "eps")) : "Not available");
  const money = (v) => (num(v) ? esc(fmt(v, "money")) : "Not available");
  const when = (r) => (Object.hasOwn(EARN_WHEN, r.hour) ? `, ${EARN_WHEN[r.hour]}` : "");
  const label = (r) => (num(r.quarter) && num(r.year) ? ` (Finnhub's label: fiscal Q${r.quarter} ${r.year} — the company's own fiscal year, which may not match the calendar year)` : "");
  let body = next
    ? `<p><b>Next results expected: ${esc(day(next.date))}</b>${esc(when(next))}${esc(label(next))}.</p>
       <div class="table-wrap stack"><table><tbody>
         <tr><td data-l="Estimate of">Earnings per share (adjusted, non-GAAP)</td><td data-l="Estimate"><b>${eps(next.epsEstimate)}</b></td></tr>
         <tr><td data-l="Estimate of">Revenue (as Finnhub reports it)</td><td data-l="Estimate"><b>${money(next.revenueEstimate)}</b></td></tr>
       </tbody></table></div>`
    : `<p class="nr">No upcoming results date for ${esc(ticker)} in Finnhub's calendar for the next 4 months.</p>`;
  if (recent) body += `<p class="small">Latest results, ${esc(day(recent.date))}, as Finnhub reports them: earnings per share (adjusted) ${eps(recent.epsActual)}
      vs the estimate of ${eps(recent.epsEstimate)}; revenue ${money(recent.revenueActual)} vs ${money(recent.revenueEstimate)}.
      The company's own figures are in its filings, in the sections above.</p>`;
  return `<div class="live-box earn-box"><h3 class="sub-q">Next earnings date and estimates — private view</h3>
    <p class="small third-party">Third-party data — not from the company or the SEC. Shown only in this browser (Finnhub, your own key).</p>
    ${body}
    <p class="small muted">Estimates are forecasts — by analysts, and for revenue also Finnhub's own — not facts, and they change. "Adjusted" (non-GAAP)
      earnings leave out some costs (for example one-off items, stock-based pay or the write-down of acquired assets), so they can differ from the
      earnings per share in the company's 10-Q or 10-K. Dates are the expected announcement day and can move.</p></div>`;
}
function initEarnings(co, root) {
  const symbol = co.ticker.replace(/-/g, ".");
  let run = 0;
  const draw = async () => {
    const me = ++run;  // a newer call (e.g. the key was removed meanwhile) replaces this one
    const key = localStorage.getItem(LIVE_KEY);
    if (!key) { root.innerHTML = ""; return; }
    const today = nyToday(), base = Date.parse(`${today}T12:00:00Z`), iso = (t) => new Date(t).toISOString().slice(0, 10);
    let html;
    try {
      const r = await fetch(`https://finnhub.io/api/v1/calendar/earnings?symbol=${encodeURIComponent(symbol)}&from=${iso(base - 100 * 864e5)}&to=${iso(base + 120 * 864e5)}&token=${encodeURIComponent(key)}`, { cache: "no-store" });
      if (r.status === 401 || r.status === 403) throw new Error("Not available with your Finnhub key or plan");
      if (r.status === 429) throw new Error("Finnhub's free limit was reached — reload the page in a minute");
      if (!r.ok) throw new Error(`Finnhub answered ${r.status}`);
      const j = await r.json().catch(() => null);
      html = earningsHTML(j && j.earningsCalendar, today, co.ticker, symbol);
    } catch (e) {
      const msg = /^(Not available|Finnhub)/.test(e.message) ? e.message : "Finnhub could not be reached — check the connection and reload the page";
      html = `<div class="live-box earn-box"><h3 class="sub-q">Next earnings date — private view</h3><p class="nr">${esc(msg)}.</p></div>`;
    }
    if (me === run && localStorage.getItem(LIVE_KEY) === key) root.innerHTML = html;
  };
  window.addEventListener("finnhub-key", draw);
  window.addEventListener("storage", (e) => { if (e.key === LIVE_KEY) draw(); });  // key changed in another tab
  draw();
}

/* General explanation of the valuation measures (not from the filing; no verdicts). */
document.addEventListener("click", (e) => { if (e.target.closest("[data-val-help]")) valuationHelp(); });
function valuationHelp() {
  let dlg = document.getElementById("val-help");
  if (!dlg) {
    dlg = document.createElement("dialog");
    dlg.id = "val-help";
    document.body.appendChild(dlg);
    dlg.addEventListener("click", (e) => { if (e.target === dlg) dlg.close(); });
  }
  dlg.innerHTML = `<div class="dh"><h2>How to read these numbers</h2><button class="btn" data-close>Close</button></div>
  <div class="db">
    <p class="disclaimer">General explanation — not from the filing, not from the company. Not investment advice.</p>
    <h3>What each number is</h3>
    <ul>
      <li><b>Market value</b> — share price × number of shares: what it would cost to buy the whole company at today's price.</li>
      <li><b>P/E</b> — how many dollars buyers pay for each $1 of the company's yearly profit (last 12 months).</li>
      <li><b>P/S</b> — how many dollars buyers pay for each $1 of the company's yearly sales. Useful when there is no profit.</li>
      <li><b>FCF yield</b> — the spare cash the business produced in a year, as a share of its market value. Not shown for banks and lenders, whose cash flow mostly reflects lending.</li>
    </ul>
    <h3>Why one number alone does not mean "cheap" or "expensive"</h3>
    <ul>
      <li><b>Growth:</b> buyers usually pay more for each $1 of profit or sales when they expect a company to grow fast, and less when they expect slow growth or decline. A high or low number often reflects those expectations — which may or may not come true.</li>
      <li><b>Industry:</b> typical levels differ a lot between industries — for example, businesses that keep a large part of each sale as profit usually have a higher P/S than businesses with thin profit margins.</li>
      <li><b>One-off items:</b> a one-time gain, tax benefit or charge can make a year's profit unusually high or low, which moves the P/E a lot. The "Is it profitable?" section on this page points these out.</li>
      <li><b>Small or negative profit:</b> when profit is very small the P/E becomes very large; when there is a loss there is no P/E at all.</li>
      <li><b>Timing:</b> the price changes every minute, but the profit, sales and cash figures only change when a new quarterly report is filed.</li>
    </ul>
    <h3>Why the yearly figures (from the 10-K cover) differ from today's</h3>
    <p>The yearly figures use the <b>public float</b>: the value of the shares held by the public on one day in the middle of the company's year. Shares held by insiders and other affiliates (such as large owners) are left out, and the price is from that day, not today. So the yearly multiples are usually lower than today's P/E and P/S — but after a big price fall they can be higher. Compare the yearly figures with each other, not with today's.</p>
    <p class="small">Sources for the general points: <a href="https://www.investor.gov/introduction-investing/investing-basics/glossary/market-capitalization" target="_blank" rel="noopener">Investor.gov: Market Capitalization</a> ·
      <a href="https://www.sec.gov/about/reports-publications/beginners-guide-financial-statements" target="_blank" rel="noopener">SEC: Beginners' Guide to Financial Statements</a> ·
      <a href="https://www.sec.gov/files/form10-k.pdf" target="_blank" rel="noopener">SEC: Form 10-K (cover page: public float)</a></p>
  </div>`;
  dlg.showModal();
}

/* Keep an open page up to date: check every 5 minutes; when the site has new data, refresh in place of
   the reader (same scroll position). Not while a pop-up is open. */
function autoRefresh(path, updated) {
  const y = sessionStorage.getItem("keepScroll");
  if (y) { sessionStorage.removeItem("keepScroll"); setTimeout(() => window.scrollTo(0, +y), 400); }
  setInterval(async () => {
    if (document.hidden || document.querySelector("dialog[open]")) return;
    const d = await load(path).catch(() => null);
    if (d && d.updated && updated && d.updated !== updated) {
      const busy = document.activeElement?.matches("input, textarea, select") || document.querySelector("details[open]:not(.rs-box)");
      if (!busy) {
        sessionStorage.setItem("keepScroll", String(window.scrollY));
        location.reload();
      } else if (!document.getElementById("new-data-bar")) {
        const bar = document.createElement("div");
        bar.id = "new-data-bar";
        bar.className = "new-data-bar";
        bar.innerHTML = `New data is available. <button class="btn">Show it</button>`;
        bar.querySelector("button").onclick = () => { sessionStorage.setItem("keepScroll", String(window.scrollY)); location.reload(); };
        document.body.appendChild(bar);
        window.dispatchEvent(new Event("scroll"));  // lift the ↑ button above the bar
      }
    }
  }, 5 * 60 * 1000);
}

/* ================= MY RESEARCH (private: this browser only) =================
   Your own notes, checklist and positions. Saved only in this browser's storage (localStorage "myResearch"):
   never sent to GitHub, the website or anyone else. The price for gain/loss comes from Finnhub with your own key. */
const RESEARCH_KEY = "myResearch";
const DEFAULT_CHECKS = ["I understand what it sells and who buys it", "I have read the latest 10-K (at least Item 1 and Item 1A)",
  "I know why revenue went up or down", "I know whether it brings in cash", "I have looked at what it owes vs what it has",
  "I have checked the share count (dilution / buybacks)", "I have read the insider trades and the latest 8-Ks"];
const isObj = (x) => !!x && typeof x === "object" && !Array.isArray(x);
/* Any stored or imported data is cleaned to the expected shape first, so a damaged file can never break a page. */
function cleanResearch(d) {
  const checklist = Array.isArray(d?.checklist) ? d.checklist.map((x) => String(x).trim()).filter(Boolean).slice(0, 50) : [];
  const companies = {};
  for (const [t, c] of Object.entries(isObj(d?.companies) ? d.companies : {})) {
    if (!isObj(c) || !/^[A-Za-z0-9.\-]{1,12}$/.test(t)) continue;
    const ticks = {};
    if (isObj(c.ticks)) for (const [k, v] of Object.entries(c.ticks)) if (v === true) ticks[String(k)] = true;
    const lots = (Array.isArray(c.lots) ? c.lots : []).map((l) => ({ date: typeof l?.date === "string" ? l.date.slice(0, 10) : "", shares: +l?.shares, price: +l?.price }))
      .filter((l) => Number.isFinite(l.shares) && l.shares > 0 && Number.isFinite(l.price) && l.price >= 0);
    companies[t.toUpperCase()] = { notes: typeof c.notes === "string" ? c.notes.slice(0, 100000) : "", ticks, lots, updated: Number.isFinite(+c.updated) ? +c.updated : undefined };
  }
  return { checklist: checklist.length ? checklist : DEFAULT_CHECKS.slice(), companies };
}
function loadResearch() {
  try { return cleanResearch(JSON.parse(localStorage.getItem(RESEARCH_KEY) || "{}")); }
  catch { return cleanResearch({}); }
}
function saveResearch(r) {
  try { localStorage.setItem(RESEARCH_KEY, JSON.stringify(r)); return true; }
  catch { alert("Could not save: this browser is not allowing the site to store data (for example in private browsing, or the storage is full)."); return false; }
}
function researchOf(r, t) { return r.companies[t] || (r.companies[t] = { notes: "", ticks: {}, lots: [] }); }
const ticked = (c, x) => Object.prototype.hasOwnProperty.call(c.ticks || {}, x) && c.ticks[x] === true;
function hasResearch(c, list) {
  return !!c && (!!(c.notes || "").trim() || (c.lots || []).length > 0 || (list || []).some((x) => ticked(c, x)));
}
const lastExport = () => localStorage.getItem("myResearchExported");

function exportResearch() {
  const blob = new Blob([JSON.stringify(loadResearch(), null, 2)], { type: "application/json" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = `my-research-${new Date().toISOString().slice(0, 10)}.json`;
  try { localStorage.setItem("myResearchExported", new Date().toISOString().slice(0, 10)); } catch { /* not essential */ }
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
}
function importResearch(done) {
  const inp = document.createElement("input");
  inp.type = "file"; inp.accept = ".json,application/json";
  inp.onchange = async () => {
    try {
      const f = inp.files[0];
      if (!f) return;
      if (f.size > 5e6) throw new Error("the file is too large");
      const d = JSON.parse(await f.text());
      if (!isObj(d) || !isObj(d.companies)) throw new Error("not a My research file");
      if (!confirm("Replace the notes, checklist and positions in this browser with the ones in this file?")) return;
      if (saveResearch(cleanResearch(d))) done && done();
    } catch (e) { alert("Could not read that file: " + e.message); }
  };
  inp.click();
}

const privateNote = () => `<p class="small third-party">Private — saved only in this browser on this device. Not on the website, not on GitHub, not sent anywhere.
  To move it to another device (or keep a backup), use “Export” here and “Import” there. Clearing this browser's site data deletes it.
  ${lastExport() ? `Last exported ${esc(lastExport())}.` : "Not exported yet."}</p>`;

function researchSectionHTML() {
  return `<section class="card story" id="research"><div class="q-head"><h2><span class="q-ico" aria-hidden="true">📝</span>My research (private)</h2>
    <span class="q-tools"><a class="to-top" href="#glance">↑ Top</a></span></div><div id="research-root"></div></section>`;
}

function initResearch(co, root) {
  const t = co.ticker;
  let quote = null, tm = null, pending = null, redrawLater = false;
  const flush = () => {  // save notes typed in the last moment (before a redraw, or when leaving the page)
    clearTimeout(tm);
    if (pending == null) return;
    const r2 = loadResearch(), c2 = researchOf(r2, t);
    c2.notes = pending; c2.updated = Date.now(); pending = null; saveResearch(r2);
  };
  window.addEventListener("pagehide", flush);
  const draw = () => {
    flush();
    redrawLater = false;
    const r = loadResearch(), c = researchOf(r, t);
    const done = r.checklist.filter((x) => ticked(c, x)).length;
    const lots = c.lots || [];
    const sh = lots.reduce((a, l) => a + l.shares, 0), cost = lots.reduce((a, l) => a + l.shares * l.price, 0);
    const money = (v) => esc(fmt(v, "eps"));
    const big = (v) => (Math.abs(v) >= 1e6 ? esc(fmt(v, "money")) : (v < 0 ? "−" : "") + "$" + Math.abs(v).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 }));
    let pos = "";
    if (lots.length) {
      const rows = lots.map((l, i) => `<tr><td data-l="Date">${esc(l.date || "—")}</td><td data-l="Shares">${esc(l.shares.toLocaleString("en-US"))}</td>
        <td data-l="Price paid">${money(l.price)}</td><td data-l="Cost">${big(l.shares * l.price)}</td>
        <td data-l=""><button class="btn" data-rm-lot="${i}" title="Delete this purchase">✕</button></td></tr>`).join("");
      let now = "";
      if (quote?.c) {
        const val = sh * quote.c, gain = val - cost, pct = cost ? gain / cost : null;
        const dir = gain > 0 ? "up" : gain < 0 ? "down" : "";
        const when = quote.t ? new Date(quote.t * 1000).toLocaleString() : "";
        now = `<p>At the latest price of <b>${money(quote.c)}</b> (Finnhub, third party${when ? `, ${esc(when)}` : ""}; may be delayed) your ${esc(sh.toLocaleString("en-US"))} shares are worth <b>${big(val)}</b>
          <span class="calc" title="shares × latest price">Calculated</span>: ${dir ? `<span class="dir ${dir}">${dir === "up" ? "↑" : "↓"}</span> ` : ""}
          <b>${big(gain)}</b> (${pct != null ? esc((pct * 100).toFixed(1).replace("-", "−")) + "%" : "—"}) vs the ${big(cost)} you paid. <span class="small muted">Before fees, dividends and taxes.</span></p>`;
      } else if (quote?.error) now = `<p class="nr">Today's value not shown: ${esc(quote.error)}.</p>`;
      else if (!localStorage.getItem(LIVE_KEY)) now = `<p class="small muted">Add your Finnhub key (in the Valuation section) to see today's value and gain or loss.</p>`;
      pos = `<div class="table-wrap stack"><table><thead><tr><th scope="col">Date bought</th><th scope="col">Shares</th><th scope="col">Price paid</th><th scope="col">Cost</th><th scope="col"></th></tr></thead>
        <tbody>${rows}</tbody></table></div>
        <p>In total: <b>${esc(sh.toLocaleString("en-US"))} shares</b> for <b>${big(cost)}</b>${sh ? `, an average of ${money(cost / sh)} a share` : ""}
          <span class="calc" title="added up from the purchases you entered">Calculated</span>.</p>${now}`;
    }
    const wasOpen = root.querySelector("details")?.open;
    const has = hasResearch(c, r.checklist);
    root.innerHTML = `<details class="rs-box" ${wasOpen ?? has ? "open" : ""}><summary><b>${has ? "Show / hide my notes" : "Add my own notes, checklist or purchases"}</b>
      <span class="muted small">— private, this browser only</span></summary>${privateNote()}
      <h3 class="sub-q">My notes</h3>
      <textarea id="rs-notes" rows="5" style="width:100%;box-sizing:border-box;font:inherit" placeholder="Why am I looking at this company? What would change my mind? What do I still need to check?">${esc(c.notes || "")}</textarea>
      <p class="small muted" id="rs-saved">${c.updated ? `Last saved ${esc(new Date(c.updated).toLocaleString())}` : "Saved automatically as you type."}</p>
      <h3 class="sub-q">My checklist <span class="muted small">(${done} of ${r.checklist.length} ticked)</span></h3>
      <ul class="plain">${r.checklist.map((x, i) => `<li><label><input type="checkbox" data-tick="${i}" ${ticked(c, x) ? "checked" : ""}> ${esc(x)}</label></li>`).join("")}</ul>
      <p class="small"><button class="btn" id="rs-edit-list">Edit my checklist</button> <span class="muted">— the same list is used for every company</span></p>
      <div id="rs-list-editor" hidden><textarea rows="8" style="width:100%;box-sizing:border-box;font:inherit">${esc(r.checklist.join("\n"))}</textarea>
        <p class="small muted">One item per line.</p><p><button class="btn" id="rs-list-save">Save checklist</button> <button class="btn" id="rs-list-cancel">Cancel</button></p></div>
      <h3 class="sub-q">My position <span class="muted small">(optional)</span></h3>
      ${pos || `<p class="small muted">No purchases entered.</p>`}
      <form id="rs-lot" class="small" style="display:flex;flex-wrap:wrap;gap:8px;align-items:end">
        <label>Date bought<br><input type="date" name="date"></label>
        <label>Shares<br><input type="number" name="shares" min="0" step="any" required style="width:8em"></label>
        <label>Price paid per share ($)<br><input type="number" name="price" min="0" step="any" required style="width:8em"></label>
        <button class="btn" type="submit">Add purchase</button></form>
      <p class="small"><button class="btn" id="rs-export">Export all my research</button> <button class="btn" id="rs-import">Import</button>
        ${has ? `<button class="btn" id="rs-clear">Delete my research for ${esc(t)}</button>` : ""}</p></details>`;
    $("#rs-notes", root).oninput = (e) => {
      clearTimeout(tm);
      pending = e.target.value;
      tm = setTimeout(() => { flush(); const s = $("#rs-saved", root); if (s) s.textContent = "Saved " + new Date().toLocaleTimeString(); }, 400);
    };
    root.querySelectorAll("[data-tick]").forEach((b) => (b.onchange = () => {
      const r2 = loadResearch(), c2 = researchOf(r2, t);
      c2.ticks[r2.checklist[+b.dataset.tick]] = b.checked; c2.updated = Date.now(); saveResearch(r2); draw();
    }));
    root.querySelectorAll("[data-rm-lot]").forEach((b) => (b.onclick = () => {
      if (!confirm("Delete this purchase?")) return;
      const r2 = loadResearch(), c2 = researchOf(r2, t);
      c2.lots.splice(+b.dataset.rmLot, 1); saveResearch(r2); draw();
    }));
    $("#rs-lot", root).onsubmit = (e) => {
      e.preventDefault();
      const f = new FormData(e.target), shares = +f.get("shares"), price = +f.get("price");
      if (!(shares > 0) || !(price >= 0)) return;
      const r2 = loadResearch(), c2 = researchOf(r2, t);
      c2.lots = c2.lots || []; c2.lots.push({ date: f.get("date") || "", shares, price }); c2.updated = Date.now(); saveResearch(r2);
      draw(); getQuote();
    };
    const ed = $("#rs-list-editor", root);
    $("#rs-edit-list", root).onclick = () => { ed.hidden = false; ed.querySelector("textarea").focus(); };
    $("#rs-list-cancel", root).onclick = () => { ed.hidden = true; };
    $("#rs-list-save", root).onclick = () => {
      const items = ed.querySelector("textarea").value.split("\n").map((x) => x.trim()).filter(Boolean);
      if (!items.length) return;
      flush();
      const r2 = loadResearch(); r2.checklist = items;
      for (const c2 of Object.values(r2.companies)) for (const k of Object.keys(c2.ticks)) if (!items.includes(k)) delete c2.ticks[k];  // no hidden old ticks
      saveResearch(r2); draw();
    };
    $("#rs-export", root).onclick = exportResearch;
    $("#rs-import", root).onclick = () => importResearch(() => { quote = null; draw(); getQuote(); });
    const clr = $("#rs-clear", root);
    if (clr) clr.onclick = () => { if (confirm(`Delete your notes, ticks and purchases for ${t}?`)) { const r2 = loadResearch(); delete r2.companies[t]; saveResearch(r2); quote = null; draw(); } };
  };
  const getQuote = async () => {
    const key = localStorage.getItem(LIVE_KEY), c = loadResearch().companies[t];
    if (!key || !(c?.lots || []).length) { if (quote) { quote = null; safeDraw(); } return; }
    try {
      const r = await fetch(`https://finnhub.io/api/v1/quote?symbol=${encodeURIComponent(t.replace(/-/g, "."))}&token=${encodeURIComponent(key)}`, { cache: "no-store" });
      if (!r.ok) throw new Error(`Finnhub answered ${r.status}`);
      const q = await r.json();
      quote = q?.c ? q : { error: "Finnhub has no current price for this ticker" };
    } catch (e) { quote = { error: e.message }; }
    safeDraw();
  };
  // never redraw while you are typing in the box: wait until you leave it
  const safeDraw = () => { if (root.contains(document.activeElement)) redrawLater = true; else draw(); };
  root.addEventListener("focusout", () => setTimeout(() => { if (redrawLater && !root.contains(document.activeElement)) draw(); }, 0));
  draw();
  getQuote();
  window.addEventListener("finnhub-key", getQuote);
}

/* Home page: which companies you have notes / ticks / purchases for (this browser only). */
function myResearchHTML(cos) {
  const r = loadResearch();
  const mine = Object.entries(r.companies).filter(([, c]) => hasResearch(c, r.checklist)).sort(([a], [b]) => a.localeCompare(b));
  if (!mine.length) return `<p class="small muted">📝 Tip: each company page has a private “My research” box for your own notes, checklist and purchases (saved only in this browser).
    <button class="btn" id="rs-import-home">Import my research</button></p>`;
  const name = (t) => cos.find((c) => c.ticker === t)?.name || "";
  return `<div class="live-box"><b>📝 My research (private — this browser only)</b>
    <ul class="plain">${mine.map(([t, c]) => {
      const done = r.checklist.filter((x) => ticked(c, x)).length, sh = c.lots.reduce((a, l) => a + l.shares, 0);
      return `<li><a href="company.html?t=${encodeURIComponent(t)}#research"><b>${esc(t)}</b></a> <span class="muted">${esc(name(t))}</span> —
        checklist ${done} of ${r.checklist.length}${sh ? ` · ${esc(sh.toLocaleString("en-US"))} shares entered` : ""}${(c.notes || "").trim() ? " · notes" : ""}</li>`;
    }).join("")}</ul>
    <p class="small"><button class="btn" id="rs-export-home">Export all my research</button> <button class="btn" id="rs-import-home">Import</button>
      <span class="muted">${lastExport() ? `Last exported ${esc(lastExport())}` : "Not exported yet"} — clearing this browser's site data deletes it.</span></p></div>`;
}
function wireResearchHome(cos) {
  const ex = $("#rs-export-home"), im = $("#rs-import-home");
  if (ex) ex.onclick = exportResearch;
  if (im) im.onclick = () => importResearch(() => location.reload());
}

/* ================= HOME PAGE ================= */
async function initHome() {
  const w = await siteInfo();
  header(w.updated);
  const cos = w.companies;  // small summaries only: fast even with many companies
  const cutoff = new Date(Date.now() - 30 * 864e5).toISOString().slice(0, 10);
  const recentAll = cos.flatMap((co) => (co.recent || [])
    .filter((it) => it.date >= cutoff).map((it) => ({ ...it, ticker: co.ticker })))
    .sort((a, b) => (a.date < b.date ? 1 : -1));
  const newHTML = recentAll.length
    ? `<ul class="plain">${recentAll.map((it) => `<li><b>${esc(it.ticker)}</b> ${recentItemBody(it)}</li>`).join("")}</ul>`
    : `<p class="muted">No company reports were filed in the last 30 days (insider trading forms are not listed here).</p>`;

  const html = `
    <h1>My companies</h1>
    <p class="sub">Each page explains how the company is doing, in plain words, using only its own official SEC filings.
      Click any number to see the filing it comes from. Click any underlined word marked ⓘ for a simple explanation.</p>
    ${KEY_HTML}
    ${myResearchHTML(cos)}
    ${companyListHTML(cos)}
    <p class="small muted">To add any other US-listed company, use the search box at the top. To remove one, open its page and press "✕ Remove from my site". To see how whole sectors are doing, open <a href="sectors.html">Sectors</a>; to look for companies by their figures, open <a href="find.html">Find companies</a>.</p>
    ${(w.notUpdated || []).length ? `<div class="note">Not updated today (the data failed a safety check, so the previous data is shown):
      ${w.notUpdated.map(esc).join("; ")}</div>` : ""}
    <h2>Company reports filed in the last 30 days</h2><div class="card">${newHTML}</div>`;
  $("main").innerHTML = html;
  wireResearchHome(cos);
  autoRefresh("data/watchlist.json", w.updated);
}

/* One compact row per company: favourites first, then every company under its sector. */
function companyListHTML(cos) {
  const byName = (a, b) => a.ticker.localeCompare(b.ticker);
  const table = (list) => `<div class="co-list" role="list">${list.map(rowHTML).join("")}</div>`;
  if (!cos.length) return `<p>No companies yet. Use the search box at the top to add one.</p>`;
  const favs = cos.filter((co) => isFav(co.ticker)).sort(byName);
  const order = SITE?.sectors;
  if (!order) return (favs.length ? `<h2>★ Favourites</h2>${table(favs)}` : "") + `<h2>All my companies</h2>${table([...cos].sort(byName))}`;  // older data
  const bySector = new Map(order.map((s) => [s, []]));
  for (const co of [...cos].sort(byName)) {
    const s = co.sector || "Other";
    if (!bySector.has(s)) bySector.set(s, []);
    bySector.get(s).push(co);
  }
  const groups = [...bySector].filter(([, list]) => list.length);
  return (favs.length ? `<h2>★ Favourites</h2>${table(favs)}` : "") +
    `<h2>All my companies by sector <span class="muted small">(${cos.length})</span></h2>
    <p class="small muted">${termHTML("sector_group", "Sectors")} are this site's own grouping, based on the industry code the SEC gives each company.${favs.length ? " Favourites (★) are shown above and named in their sector." : ""}</p>` +
    groups.map(([s, list]) => {
      const fav = list.filter((co) => isFav(co.ticker)), rest = list.filter((co) => !isFav(co.ticker));
      const favLine = fav.length ? `<p class="small fav-line">★ ${fav.map((co) => `<a href="company.html?t=${encodeURIComponent(co.ticker)}"><b>${esc(co.ticker)}</b></a>`).join(", ")}
        <span class="muted">— in Favourites above</span></p>` : "";
      return `<h3 class="sector-h">${esc(s)} <span class="muted small">(${list.length})</span></h3>${favLine}${rest.length ? table(rest) : ""}`;
    }).join("") +
    (favs.length ? "" : `<p class="small muted">Tip: open a company and press "☆ Add to favourites" to pin it at the top of this list.</p>`);
}

function rowHTML(co) {
  const st = { latest: co.latest, newer: co.newer };
  const sm = co.summary || {};
  const rev = sm.revenue, ni = sm.netIncome;
  const change = sm.revenueYoy != null ? `<span class="chg-inline">${pct(sm.revenueYoy)} vs a year earlier</span>` : "";
  const note = co.note ? `<span class="row-note" title="${esc(partsText(co.note).replace(/<[^>]+>/g, ""))}">ⓘ one-off item</span>` : "";
  const stale = co.stale ? `<span class="row-note">not updated today</span>` : "";
  const bigs = co.bigChanges || [];
  const bigBadge = bigs.length ? `<span class="big" title="${esc(bigs.map((b) => `${b.label} ${b.dir === "up" ? "↑" : "↓"} ${(b.pct * 100).toFixed(1)}%`).join(" · "))}">⚡ ${bigs.length} big change${bigs.length > 1 ? "s" : ""}</span>` : "";
  return `<a class="co-row" role="listitem" href="company.html?t=${encodeURIComponent(co.ticker)}"
      title="${esc(co.about?.text ? firstSentences(co.about.text, 200) : co.name)}">
    <span class="r-star">${isFav(co.ticker) ? "★" : ""}</span>
    <span class="r-name"><b>${esc(co.ticker)}</b> <span class="muted">${esc(co.name)}</span>
      ${bigs.length ? `<span class="r-bigs">${bigs.map((b) => `${esc(b.label)} <span class="dir ${b.dir}">${b.dir === "up" ? "↑" : "↓"} ${(b.pct * 100).toFixed(1)}%</span>`).join(" · ")}</span>` : ""}</span>
    <span class="r-q muted small">${st.latest ? esc(st.latest.label) : ""}${st.newer ? `<span class="row-note" title="A newer results filing is out than the figures shown; see the company's page">Newer filing out</span>` : ""}${bigBadge ? `${st.newer ? "" : "<br>"}${bigBadge}` : ""}</span>
    <span class="r-rev"><span class="muted small">Revenue</span> ${rev ? `<b>${esc(fmt(rev.v, "money"))}</b>` : '<span class="nr">Not reported</span>'} ${change}</span>
    <span class="r-ni"><span class="muted small">Net income</span> ${ni ? `<b>${esc(fmt(ni.v, "money"))}</b>` : '<span class="nr">Not reported</span>'} ${note}${stale}</span>
    <span class="r-open">Open →</span></a>`;
}

function cardHTML(co) {
  {
    const st = co.story || { sections: [] };
      const grow = st.sections.find((s) => s.id === "growing");
      const prof = st.sections.find((s) => s.id === "profitable");
      return `<a class="co-card" href="company.html?t=${co.ticker}">
        <div class="co-head"><span class="co-name">${esc(co.name)}</span><span class="co-tkr">${esc(co.ticker)}</span>${isFav(co.ticker) ? '<span class="co-star" title="Favourite">★</span>' : ""}</div>
        <p class="co-about">${co.about?.text ? `“${esc(firstSentences(co.about.text))}”` : `<span class="nr">Business description not available — see the 10-K</span>`}</p>
        ${st.latest ? `<p class="co-latest">Latest results: <b>${esc(st.latest.label)}</b> (${esc(st.latest.start)} to ${esc(st.latest.end)})${st.newer ? ` <span class="row-note">Newer results filing out</span>` : ""}</p>` : ""}
        ${grow?.sentences?.[0] ? `<p>${partsText(grow.sentences[0])}</p>` : ""}
        ${prof?.sentences?.[0] ? `<p>${partsText(prof.sentences[0])}</p>` : ""}
        ${prof?.notes?.length ? `<p class="card-note"><b>Note:</b> ${partsText(prof.notes[0])}</p>` : ""}
        <span class="co-open">Open ${esc(co.ticker)}'s page →</span></a>`;
  }
}

/* Each question gets its own colour (validated colour-blind-safe palette) and icon. */
/* Orange and teal are reserved for direction (↓ / ↑), and green is avoided (it reads as "good"),
   so sections and charts use blue, pink, violet and amber only. */
const ACCENTS = {
  about: ["--muted-acc", "🏢"], industry: ["--s4", "🏭"], compare: ["--s7", "⚖️"], "all-numbers": ["--muted-acc", "🔢"],
  growing: ["--s1", "📈"], sells: ["--s5", "🛒"], profitable: ["--s7", "💰"], explain: ["--s7", "🔍"],
  cash: ["--s1", "💵"], lending: ["--s1", "🏦"], owes: ["--s4", "⚖"], shares: ["--s5", "🧩"],
  people: ["--s4", "👥"], where: ["--s7", "📍"], risks: ["--s5", "📋"], recent: ["--muted-acc", "🗞"],
  guidance: ["--s7", "🧭"], insiders: ["--s5", "👤"], holders: ["--s4", "🏛"], valuation: ["--s1", "💲"],
};
/* Second line in a two-line chart: validated pairs only (blue+pink, amber+blue, …). */
const SECOND = { "--s1": "--s5", "--s4": "--s1", "--s5": "--s1", "--s7": "--s4" };

/* A newer results filing is out than the figures on this page (the SEC's figures follow the 10-Q / 10-K). */
function formHTML(form) {
  const key = form.startsWith("8-K") ? "form_8k" : form.startsWith("10-K") ? "form_10k" : "form_10q";
  return termHTML(key, form);
}
function newerHTML(st) {
  const n = st.newer;
  if (!n) return "";
  const open = (url, text) => url ? ` (<a href="${esc(url)}" target="_blank" rel="noopener">${text}</a>)` : "";
  const r = n.release, p = n.report;
  return `<div class="note" id="newer"><b>A newer company filing about results is out.</b>
    ${r ? `On ${esc(r.filed)} the company filed an ${formHTML(r.form)}${open(r.url, "open it")} under “Results of Operations and Financial Condition”${open(r.pressUrl, "open the press release")}.
      This can be full results, early (preliminary) figures or other results information.
      ${r.quote ? `In the company's own words: “${esc(r.quote)}”` : ""}` : ""}
    ${p ? `On ${esc(p.filed)} the company filed its ${formHTML(p.form)}${open(p.url, "open it")} for the period ending ${esc(p.period)}; this page does not include those figures yet.` : ""}
    The financial results below still use <b>${esc(st.latest.label)}</b> (to ${esc(st.latest.end)}). They update once the figures of
    ${p ? "that report" : `the next quarterly or annual report (${formHTML("10-Q")} or ${formHTML("10-K")})`} are in the SEC data.
    ${r?.forecast ? `“What does the company expect?” already quotes the newer release.` : ""}</div>`;
}

/* "At a glance": one short fact line per section, each linking to it (lines are built by scripts/story.py). */
function glanceHTML(st, co) {
  if (!st.sections?.length) return "";
  const row = (id, q, line) => `<li><a class="g-q" href="#${id}"><span aria-hidden="true">${(ACCENTS[id] || [, "•"])[1]}</span> ${esc(q)}</a>
    <span class="g-fact">${line}</span><a class="g-go" href="#${id}" tabindex="-1" aria-hidden="true">Go ↓</a></li>`;
  const rows = [row("about", "What does it do?", co.about?.text
    ? `<span class="muted">The company's own description, quoted from its 10-K</span>` : `<span class="nr">Not available</span>`)];
  rows.push(...st.sections.map((s) => row(s.id, s.question,
    s.glance ? partsHTML(s.glance, co.cik, false) : `<span class="muted">See the section</span>`)));
  if (localStorage.getItem(LIVE_KEY)) rows.push(row("earn-root", "When are the next results?", `<span class="muted">Private view with your Finnhub key: next earnings date and estimates (third-party)</span>`));
  rows.push(row("industry", "How does it compare with its industry?", `<span class="muted">Key ratios next to the industry median</span>`));
  rows.push(row("compare", "Compare with another company", `<span class="muted">Pick a company to compare over the same years</span>`));
  rows.push(row("all-numbers", "Show all the numbers", `<span class="muted">Full tables, long-term charts and every recent filing</span>`));
  return `<section class="card glance" id="glance"><h2>At a glance</h2>
    <p class="small muted">${st.latest ? `Latest results: <b>${esc(st.latest.label)}</b> (to ${esc(st.latest.end)}). ` : ""}One line per section — click a line to go there; "↑ Top" brings you back. Every number links to its filing.</p>
    <ul class="glance-list">${rows.join("")}</ul></section>`;
}
function glanceListHTML(st, co) {
  const m = glanceHTML(st, co).match(/<ul class="glance-list">[\s\S]*<\/ul>/);
  return m ? m[0] : "";
}

/* ================= SUMMARY (top of a company page) =================
   One card per key question: the latest figure (linked), its change vs a year earlier, a small 5-year trend, one
   sentence on the pattern in the data, "worth a closer look" markers for that topic, and a general explanation of why
   investors look at it. Facts only: no scores, no verdicts. */
function sparkSVG(c) {
  const pts = c.spark || [];
  const ys = [...pts, ...(c.spark2 || [])].map((p) => p.y).filter((y) => y != null);
  if (ys.length < 4) return "";
  const W = 240, H = 46, lo = Math.min(0, ...ys), hi = Math.max(0, ...ys), span = hi - lo || 1;
  const Y = (y) => H - 2 - ((y - lo) / span) * (H - 4);
  const zero = Y(0);
  let body = "";
  if (c.spark2) {  // two lines: cash and total debt
    const line = (arr, cls) => {
      const xs = arr.map((p, i) => (p.y == null ? null : `${((i + 0.5) * W / arr.length).toFixed(1)},${Y(p.y).toFixed(1)}`)).filter(Boolean);
      return `<polyline class="${cls}" points="${xs.join(" ")}"/>`;
    };
    body = line(pts, "sp-a") + line(c.spark2, "sp-b");
  } else {
    const bw = W / pts.length;
    body = pts.map((p, i) => {
      if (p.y == null) return "";
      const y = Y(p.y), top = Math.min(y, zero), h = Math.max(1, Math.abs(zero - y));
      return `<rect class="${p.calc ? "sp-calc" : "sp-bar"}${p.y < 0 ? " sp-neg" : ""}" x="${(i * bw + 1).toFixed(1)}" y="${top.toFixed(1)}" width="${Math.max(1, bw - 2).toFixed(1)}" height="${h.toFixed(1)}"><title>${esc(p.x)}: ${esc(fmt(p.y, "money"))}${p.calc ? " (Calculated)" : ""}</title></rect>`;
    }).join("");
  }
  const first = pts.find((p) => p.y != null)?.x || "", last = pts[pts.length - 1]?.x || "";
  return `<figure class="sp"><svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" role="img" aria-label="${esc(c.sparkLabel || "")}">
      <line class="sp-zero" x1="0" x2="${W}" y1="${zero.toFixed(1)}" y2="${zero.toFixed(1)}"/>${body}</svg>
    <figcaption class="sp-cap"><span>${esc(first)}</span><span>${esc(c.spark2 ? "" : c.sparkLabel?.split(",")[0] || "")}</span><span>${esc(last)}</span></figcaption>
    ${!c.spark2 && pts.some((p) => p.calc && p.y != null) ? `<div class="sp-key">Lighter bars = Calculated (Q4 = full year − first 9 months)</div>` : ""}
    ${c.id === "cash" && !c.spark2 && c.section !== "lending" ? `<div class="sp-key">Each bar: a 12-month total, Calculated</div>` : ""}
    ${c.spark2 ? `<div class="sp-key"><span><i class="k-a"></i>Cash</span><span><i class="k-b"></i>Total debt</span></div>` : ""}</figure>`;
}
function rangeSVG(r) {
  const a = Math.min(r.min, r.v), b = Math.max(r.max, r.v), pad = (b - a) * 0.12 || 1;
  const lo = a - pad, hi = b + pad, X = (v) => ((v - lo) / (hi - lo)) * 100;
  return `<div class="sm-range" aria-label="Its lowest to highest ${r.from}–${r.to}, its average, and the latest figure">
      <div class="rr-band" style="left:${X(r.min).toFixed(1)}%;width:${(X(r.max) - X(r.min)).toFixed(1)}%"></div>
      <div class="rr-avg" style="left:${X(r.avg).toFixed(1)}%" title="Its average ${esc(fmt(r.avg, "x"))}"></div>
      <div class="rr-dot" style="left:${X(r.v).toFixed(1)}%" title="Latest ${esc(fmt(r.v, "x"))}"></div></div>
    <div class="rr-ends"><span style="left:${X(r.min).toFixed(1)}%">${esc(fmt(r.min, "x"))}</span><span style="left:${X(r.max).toFixed(1)}%">${esc(fmt(r.max, "x"))}</span></div>
    <div class="sp-key"><span><i class="k-band"></i>its lowest–highest ${esc(r.from)}–${esc(r.to)}</span><span><i class="k-avg"></i>its average</span><span><i class="k-dot"></i>latest</span></div>`;
}
function summaryHTML(st, co) {
  const sm = st.summary;
  if (!sm?.cards?.length) return "";
  const has = (id) => id === "valuation" || st.sections.some((s) => s.id === id);
  const src = (k) => (typeof SRC !== "undefined" && SRC[k]) || null;
  const card = (c) => {
    const flags = c.flags || [];
    const fig = c.fig ? `<div class="sm-fig">${partsHTML([c.fig], co.cik, false)}</div>`
      : c.word ? `<div class="sm-fig sm-word">${esc(c.word)}</div>` : "";
    const chg = c.chg ? `<div class="sm-chg">${partsHTML([c.chg, " vs a year earlier"], co.cik, true)}</div>`
      : c.prev ? `<div class="sm-chg muted">A year earlier: ${esc(c.prevWord || "")}${partsHTML([c.prev], co.cik, false)}</div>` : "";
    const counts = c.counts ? `<div class="sm-counts">${["above", "within", "below"].map((k) => `<span><b>${c.counts[k]}</b> ${k}</span>`).join("")}<span class="muted">of ${c.counts.n}</span></div>` : "";
    const s = c.why && src(c.why.src);
    return `<article class="sm-card${flags.length ? " sm-flagged" : ""}">
      <h3><a href="#${esc(has(c.section) ? c.section : "all-numbers")}">${esc(c.title)}</a></h3>
      ${flags.length ? `<p class="sm-flag">⚑ Worth a closer look${flags.length > 1 ? ` (${flags.length})` : ""}</p>` : ""}
      <div class="sm-label">${esc(c.label)}</div>${fig}${c.fig2 ? `<div class="sm-fig2">${partsHTML(c.fig2, co.cik, false)}</div>` : ""}${chg}${counts}
      ${c.range ? rangeSVG(c.range) : sparkSVG(c)}
      ${c.pattern ? `<p class="sm-pattern">${partsHTML(c.pattern, co.cik, false)}</p>` : ""}
      ${flags.map((f) => `<p class="sm-flag-text">⚑ ${partsHTML(f.parts, co.cik, false)}</p>`).join("")}
      ${c.why ? `<details class="sm-why"><summary>ⓘ Why investors look at this</summary><p>${esc(c.why.text)}</p>
        <p class="small muted">General explanation — not from the filing.${s?.url ? ` Source: <a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.title)}</a>` : ""}</p></details>` : ""}
      <a class="sm-go" href="#${esc(has(c.section) ? c.section : "all-numbers")}">See the details →</a></article>`;
  };
  const others = sm.otherFlags || [];
  const intro = co.about?.text ? firstSentences(co.about.text, 220) : "";
  return `<section class="card summary" id="glance"><h2>Summary</h2>
    ${intro ? `<p class="sm-intro">“${esc(intro)}” <span class="small muted">— the company's own words, from its 10-K (<a href="#about">more</a>)</span></p>` : ""}
    <p class="small muted">${st.latest ? `Latest results: <b>${esc(st.latest.label)}</b> (${esc(st.latest.start)} to ${esc(st.latest.end)}). ` : ""}Every number links to its filing. Colours show direction only, not good or bad.</p>
    ${sm.flagCount ? `<p class="sm-count">⚑ <b>${sm.flagCount} thing${sm.flagCount > 1 ? "s" : ""} worth a closer look</b> <span class="small muted">— big or unusual changes, in either direction. Automated suggestion from filing data — not from the company or the SEC. May be incomplete or wrong. Not investment advice. Check the linked filings. <a href="#closer">How these are found</a></span></p>`
      : `<p class="sm-count small muted">Nothing stands out by the "worth a closer look" rules in the latest filings.</p>`}
    <div class="sm-grid">${sm.cards.map(card).join("")}</div>
    ${others.length ? `<div class="sm-others"><b>⚑ Also worth a closer look:</b><ul>${others.map((x) => `<li>${partsHTML(x.parts, co.cik, false)}${has(x.section) ? ` <a class="small" href="#${esc(x.section)}">See section →</a>` : ""}</li>`).join("")}</ul></div>` : ""}
    <details class="sm-more" id="glance-all"><summary>One line for every section of this page</summary>${glanceListHTML(st, co)}</details>
    ${closerHTML(st, co)}</section>`;
}

/* Key-number tiles at the top of a company page: the latest figures with their change vs a year earlier.
   Same figures as the sections below (linked, Calculated labels kept); a tile jumps to its section. */
function tilesHTML(co, st) {
  const qs = co.quarterly || [];
  const last = qs[qs.length - 1];
  if (!last) return "";
  const yearAgo = qs.find((q) => q.fy === last.fy - 1 && q.q === last.q);
  const vs = (cur, prev, kind) => {
    if (!cur || !prev) return `<span class="muted">No year-earlier figure</span>`;
    const a = cur.v, b = prev.v;
    if (b > 0 && a >= 0 && Math.abs(a / b - 1) <= 5) return `${pct(a / b - 1)} <span class="muted">vs a year earlier</span>`;
    return `<span class="muted">A year earlier: ${esc(fmt(b, kind))}</span>`;
  };
  const has = (id) => st.sections.some((s) => s.id === id);
  const tile = (label, term, f, key, prev, kind, href, when) => `<div class="kt">
      <a class="kt-name" href="${href}">${esc(label)}<span class="kt-go" aria-hidden="true">→</span></a>
      <div class="kt-v">${valueHTML(f, key, co.cik)}</div>
      <div class="kt-chg">${f ? vs(f, prev, kind) : ""}</div><div class="kt-when">${esc(when)}${term ? ` · ${termHTML(term, "what is this?")}` : ""}</div></div>`;
  const v = last.values || {}, y = yearAgo?.values || {}, t = last.ttm || {}, ty = yearAgo?.ttm || {};
  const tiles = [
    tile("Revenue", "revenue", v.revenue, "revenue", y.revenue, "money", has("growing") ? "#growing" : "#all-numbers", `Quarter ${last.label}`),
    tile("Net income", "net_income", v.netIncome, "netIncome", y.netIncome, "money", has("profitable") ? "#profitable" : "#all-numbers", `Quarter ${last.label}`),
  ];
  if (co.kind !== "bank" && (t.fcf || v.fcf))
    tiles.push(tile("Free cash flow", "fcf", t.fcf, "fcf", ty.fcf, "money", has("cash") ? "#cash" : "#all-numbers", "Last 12 months"));
  if (co.kind === "bank" && v.deposits)
    tiles.push(tile("Deposits", "deposits", v.deposits, "deposits", y.deposits, "money", has("lending") ? "#lending" : "#owes", `End of ${last.label}`));
  tiles.push(tile("Cash", "cash", v.cash, "cash", y.cash, "money", "#owes", `End of ${last.label}`));
  tiles.push(tile("Total debt", "total_debt", v.totalDebt, "totalDebt", y.totalDebt, "money", "#owes", `End of ${last.label}`));
  return `<div class="kt-row" aria-label="Key numbers">${tiles.join("")}</div>`;
}

/* "Worth a closer look": fact sentences made by fixed rules (big or unusual changes, in either direction). */
function closerHTML(st, co) {
  if (!Array.isArray(st.closer)) return "";
  const has = (id) => id === "valuation" || st.sections.some((s) => s.id === id);
  if (st.summary?.cards?.length) return `<details class="sm-more" id="closer"><summary>About "worth a closer look": how these are found, earlier items</summary>
    <p class="small muted">Automated suggestion from filing data — not from the company or the SEC. May be incomplete or wrong. Not investment advice.
      Check the linked filings. These are things that changed a lot or are unusual for this company (the rules look both ways); they do not say
      whether something is good or bad, or why it happened.</p>
    ${closerRest(st, co)}</details>`;
  return `<section class="card closer" id="closer"><h2>Worth a closer look</h2>
    <p class="small muted">Automated suggestion from filing data — not from the company or the SEC. May be incomplete or wrong. Not investment advice.
      Check the linked filings. These are things that changed a lot or are unusual for this company (the rules look both ways); they do not say
      whether something is good or bad, or why it happened.</p>
    ${st.closer.length ? (() => {
      const li = (x) => `<li>${partsHTML(x.parts, co.cik, false)}${x.since ? ` <span class="small muted">· shown since ${esc(x.since)}</span>` : ""}${has(x.section) ? ` <a class="small" href="#${esc(x.section)}">See section →</a>` : ""}</li>`;
      return `<ul class="checks">${st.closer.slice(0, 3).map(li).join("")}</ul>` + (st.closer.length > 3
        ? `<details class="closer-more"><summary>Show ${st.closer.length - 3} more</summary><ul class="checks">${st.closer.slice(3).map(li).join("")}</ul></details>` : "");
    })() : `<p>Nothing stands out by these rules in the latest filings.</p>`}
    ${closerRest(st, co)}</section>`;
}
function closerRest(st, co) {
  return `${(st.closerEnded || []).length ? `<details class="small"><summary>Earlier items no longer shown (${st.closerEnded.length})</summary><ul class="checks">${st.closerEnded.map((h) =>
      `<li><span class="muted">${esc(h.firstSeen)} to ${esc(h.endedOn)}:</span> ${partsHTML(h.parts, co.cik, false)}</li>`).join("")}</ul>
      <p class="muted">Wording as last shown. Every item ever shown is kept; the full list is in the <a href="findings.html#${encodeURIComponent(co.ticker)}">Findings log</a>.</p></details>` : ""}
    <details class="small"><summary>What is checked</summary><ul>
      <li>Revenue lower than a year earlier in each of the last 3 quarters or more, or at least 20% higher in each</li>
      <li>Total debt up or down by half or more in a year (a change of more than 2% of total assets), when the net debt rules below did not already apply</li>
      <li>12-month result changed from profit to loss or from loss to profit; free cash flow changed from positive to negative or back</li>
      <li>Net income over 12 months more than 1.5 times operating cash flow</li>
      <li>Total debt became larger or smaller than cash and cash equivalents within a year; or net debt up by half or more in a year
        (and by more than 10% of shareholders' equity)</li>
      <li>Diluted share count (weighted average) up or down by 5% or more vs the same quarter a year earlier</li>
      <li>8-K reports with Item 2.05 (exit or restructuring costs), 4.01 (change of auditor) or 4.02 (earlier statements no longer reliable) in the last 12 months</li>
      <li>Revenue for the latest reported period outside the range the company itself gave in its earnings release (above or below)</li>
      <li>An automatic comparison cannot match 3 or more risk headings in the latest 10-K to one in the year before</li>
      <li>Insiders: any open-market purchases, or ${10} or more open-market sales, in the last 12 months</li>
      <li>A valuation ratio (public float, latest 10-K cover) lower or higher than in each of its last 5 years (at least 4 with a figure)</li>
      <li>Banks and lenders: the free cash flow, cash and net debt rules are not used</li>
      </ul></details>`;
}

/* Section menu: a side menu on wide screens, a scrolling row of buttons on narrow ones; it stays on screen and
   marks the section you are in. */
const NAV_NAMES = { glance: "Summary", research: "My research (private)", "earn-root": "Next earnings (private)", closer: "Worth a closer look", about: "What it does", growing: "Growing?", sells: "What it sells", profitable: "Profitable?",
  explain: "Why it changed", guidance: "Outlook", cash: "Cash", lending: "Lending", owes: "Owes vs has", shares: "Share count",
  valuation: "Valuation", insiders: "Insiders", holders: "Big holders", people: "Employees", where: "Locations", risks: "Risks",
  recent: "Recent filings", industry: "Vs industry", compare: "Compare", "all-numbers": "All numbers" };
function sectionNav(st) {
  const hasKey = !!localStorage.getItem(LIVE_KEY);
  const ids = ["closer", "glance", "about", ...st.sections.map((s) => s.id).flatMap((id) => (id === "valuation" && hasKey ? [id, "earn-root"] : [id])),
    "research", "industry", "compare", "all-numbers"].filter((id) => document.getElementById(id) && !(id === "closer" && document.getElementById(id).tagName === "DETAILS"));
  const nav = document.createElement("nav");
  nav.className = "sec-nav";
  nav.setAttribute("aria-label", "Sections of this page");
  nav.innerHTML = `<ul>${ids.map((id) => `<li><a href="#${id}" data-nav="${id}">${esc(NAV_NAMES[id] || st.sections.find((s) => s.id === id)?.question || id)}</a></li>`).join("")}</ul>`;
  const main = $("main"), body = document.createElement("div");
  body.className = "story-main";
  while (main.firstChild) body.appendChild(main.firstChild);
  main.classList.add("has-nav");
  main.append(nav, body);
  const links = Object.fromEntries([...nav.querySelectorAll("a")].map((a) => [a.dataset.nav, a]));
  let current = null;
  const mark = (id) => {
    if (id === current || !links[id]) return;
    if (current) links[current].removeAttribute("aria-current");
    current = id;
    links[id].setAttribute("aria-current", "location");
    const a = links[id], box = nav;  // keep the marked item visible inside the menu, without moving the page
    if (box.scrollWidth > box.clientWidth) box.scrollTo({ left: a.offsetLeft - 12, behavior: "smooth" });
    else if (a.offsetTop < box.scrollTop || a.offsetTop > box.scrollTop + box.clientHeight - 30) box.scrollTo({ top: a.offsetTop - 40 });
  };
  const io = new IntersectionObserver((es) => {
    const vis = es.filter((e) => e.isIntersecting).sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top);
    if (vis.length) mark(vis[0].target.id);
  }, { rootMargin: "-20% 0px -70% 0px" });
  ids.forEach((id) => io.observe(document.getElementById(id)));
  mark(ids[0]);
  // at the very bottom the last section may never reach the marking line
  window.addEventListener("scroll", () => {
    if (window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 4) mark(ids[ids.length - 1]);
  }, { passive: true });
}

/* Jump links: smooth scroll, open folded sections, briefly highlight where you landed; a floating ↑ button. */
const scrollMode = () => (matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth");
function goTo(target, how) {
  if (target.tagName === "DETAILS") target.open = true;
  target.scrollIntoView({ behavior: how, block: "start" });
  if (!target.hasAttribute("tabindex")) target.setAttribute("tabindex", "-1");  // keyboard / screen reader continue from here
  target.focus({ preventScroll: true });
  if (target.id !== "glance") {
    target.classList.remove("flash");
    void target.offsetWidth;  // restart the highlight
    target.classList.add("flash");
  }
}
document.addEventListener("click", (e) => {
  if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;  // new tab etc.
  const a = e.target.closest('a[href^="#"]');
  if (!a || a.getAttribute("href").length < 2) return;
  const href = a.getAttribute("href");
  const target = document.getElementById(href.slice(1));
  if (!target && href !== "#glance") return;
  e.preventDefault();
  if (!target) { window.scrollTo({ top: 0, behavior: scrollMode() }); return; }  // no "At a glance" box: page top
  goTo(target, scrollMode());
  history.replaceState(null, "", href);
});
function topButton() {
  if (document.getElementById("top-btn")) return;
  const b = document.createElement("a");
  b.id = "top-btn";
  b.href = "#glance";
  b.className = "top-btn";
  b.title = "Back to the top (Summary)";
  b.setAttribute("aria-label", "Back to the top");
  b.textContent = "↑";
  document.body.appendChild(b);
  const show = () => {
    b.classList.toggle("show", window.scrollY > 800);
    b.classList.toggle("lifted", !!document.getElementById("new-data-bar"));
  };
  window.addEventListener("scroll", show, { passive: true });
  show();
}

/* "Big changes vs a year earlier" strip at the top of a company page. */
function bigStripHTML(bigs, cik) {
  if (!bigs.length) return `<p class="small muted">No key figure changed by 20% or more compared with a year earlier.</p>`;
  const money = (b) => b.label === "Shares outstanding" ? Math.round(b.to).toLocaleString("en-US") : fmt(b.to, "money");
  return `<div class="bigs"><span class="big">⚡ Big changes vs a year earlier</span>${bigs.map((b) =>
    `<${b.p ? "a" : "span"} class="chip" ${b.p ? `href="${secIndex(cik, b.p)}" target="_blank" rel="noopener"` : ""}
       title="${esc(b.label)}: ${esc(b.label === "Shares outstanding" ? Math.round(b.from).toLocaleString("en-US") : fmt(b.from, "money"))} → ${esc(money(b))} (${esc(b.basis)}). Opens the filing.">
       ${esc(b.label)} <span class="dir ${b.dir}">${b.dir === "up" ? "↑" : "↓"} ${(b.pct * 100).toFixed(1)}%</span></${b.p ? "a" : "span"}>`).join("")}</div>`;
}

/* ================= COMPANY vs ITS INDUSTRY (weekly SEC data, docs/data/sectors.json) ================= */
const SECTOR_METRICS = ["revGrowth", "grossMargin", "operatingMargin", "netMargin"];
const SECTOR_LABELS = { revGrowth: "Revenue growth (vs previous year)", grossMargin: "Gross margin",
  operatingMargin: "Operating margin", netMargin: "Net margin" };

/* The company's industry entry, with the most specific level that has enough companies (per measure and year). */
function industryFor(co, sectors) {
  const sic = sectors?.companies?.[co.ticker]?.sic;
  const s = sic && sectors.sectors[sic];
  return s ? { sic, name: s.name, levels: s.levels } : null;
}
function industryStat(ind, key, year) {
  for (const lv of ind.levels) {
    const st = lv.metrics?.[key]?.[year];
    if (st && st.median != null) return { ...st, level: lv };
  }
  const last = ind.levels[ind.levels.length - 1];
  return { tooFew: true, n: last.metrics?.[key]?.[year]?.n ?? 0, level: last };
}
function industryMedianValues(ind, key) {
  const out = {};
  for (const y of Object.keys(ind.levels[0].metrics[key] || {})) {
    const st = industryStat(ind, key, y);
    if (st.median != null) out[y] = { v: st.median, median: true, st, label: `median of ${st.n} companies` };
  }
  return out;
}
function industryCompanyValues(co, sectors, key) {
  const vals = sectors?.companies?.[co.ticker]?.values?.[key] || {};
  const out = {};
  for (const [y, f] of Object.entries(vals))
    out[y] = { v: f.v, p: f.accn, u: "ratio", c: key === "revGrowth" ? "Calculated: change vs the previous calendar year (SEC calendar-year data)"
      : "Calculated from the SEC's calendar-year figures", label: `${f.start} to ${f.end}` };
  return out;
}
function medianCellHTML(f, kind, key) {
  const st = f.st;
  const val = key === "revGrowth" ? pct(f.v) : esc(fmt(f.v, kind));
  return `<span title="Median of ${st.n} companies (${esc(st.level.label)}, SEC codes ${esc(st.level.range)})">${val}</span>${calcBadge(
    `Calculated: the middle value of ${st.n} companies in ${st.level.label} (SEC industry codes ${st.level.range}), from the SEC's calendar-year data`)}` +
    `<span class="chg">${st.level.level !== "industry" ? "Broader group, " : ""}SEC codes ${esc(st.level.range)} · ${st.n} companies</span>`;
}

function initIndustry(co, sectors) {
  const root = document.getElementById("industry-root");
  const ind = industryFor(co, sectors);
  if (!ind) {
    root.innerHTML = `<p class="muted">Industry figures for ${esc(co.ticker)} are not ready yet — they are collected weekly (and shortly after a company is added).</p>`;
    return;
  }
  const keys = co.kind === "bank" ? ["revGrowth", "netMargin"] : SECTOR_METRICS;
  root.innerHTML = `<p>How ${esc(co.ticker)} compares with other US-listed companies in its industry
      (<b>${esc(ind.name)}</b>, SEC industry code ${esc(ind.sic)}), year by year. The <b>median</b> is the middle company;
      the <b>middle half</b> is the range covering the middle 50% of companies.</p>
    <div class="controls"><label>Measure <select id="ind-metric">${keys.map((k) => `<option value="${k}">${esc(SECTOR_LABELS[k])}</option>`).join("")}</select></label></div>
    <div class="legend" id="ind-legend"></div><div id="ind-chart"></div>
    <div class="table-wrap ind-wrap"><table id="ind-table"></table></div>
    <p class="small muted">To compare like with like, ${esc(co.ticker)}'s figures here use the same SEC calendar-year data as its industry
      (each company's fiscal year as matched by the SEC to the nearest calendar year), so they can differ slightly from the fiscal-year
      figures above. The SEC's industry codes are broad and sometimes out of date; companies that label their figures differently are
      not included. When an industry has fewer than ${sectors.minCompanies} companies with data, a broader group of related industry codes is used
      (shown in each row). Every company counts equally, whatever its size, so groups with many small companies can have
      medians far from the largest companies'. Figures reported in currencies other than US dollars, and margins or growth beyond
      ±500% (usually a sign that two figures do not share a definition), are left out. Industry data updated ${esc(sectors.updated)}.
      ${co.kind === "bank" ? " For banks only revenue growth and net margin are shown: gross and operating profit are not used by banks." : ""}</p>`;
  const draw = () => {
    const key = $("#ind-metric").value;
    const mine = industryCompanyValues(co, sectors, key);
    const years = [...new Set([...Object.keys(ind.levels[0].metrics[key] || {}), ...Object.keys(mine)])].sort();
    const rows = years.slice().reverse().map((y) => {
      const st = industryStat(ind, key, y), f = mine[y];
      const me = f ? (key === "revGrowth" ? `<a class="v" href="${secIndex(co.cik, f.p)}" target="_blank" rel="noopener">${pct(f.v)}</a>${calcBadge(f.c)}`
        : valueHTML(f, key, co.cik)) : `<span class="nr">Not reported</span>`;
      const med = st.median != null ? (key === "revGrowth" ? pct(st.median) : esc(fmt(st.median, "pct"))) +
        calcBadge(`Calculated: the middle value of ${st.n} companies in ${st.level.label} (SEC industry codes ${st.level.range})`)
        : `<span class="nr">Not enough companies (${st.n})</span>`;
      const mid = st.median != null ? `${esc(fmt(st.p25, "pct"))} to ${esc(fmt(st.p75, "pct"))}${calcBadge(
        `Calculated: the 25th to 75th percentile of the ${st.n} companies — the middle half of the group`)}` +
        (st.p75 - st.p25 > 1 ? `<span class="chg" style="white-space:normal">Very wide range: the companies in this group are very different from one another.</span>` : "") : "";
      const yr = (sectors.incompleteYears || []).includes(y) ? `${y}<span class="chg">year not complete — companies so far</span>` : y;
      const grp = st.median != null ? `<span class="chg">${st.level.level !== "industry" ? `Broader group: ${esc(st.level.label)}, SEC codes ${esc(st.level.range)}` : esc(st.level.label)} · ${st.n} companies</span>` : "";
      return `<tr><td data-l="Calendar year">${yr}</td><td data-l="${esc(co.ticker)}">${me}</td><td data-l="Industry median">${med}${grp}</td><td data-l="Middle half">${mid}</td></tr>`;
    }).join("");
    $("#ind-table").innerHTML = `<thead><tr><th>Calendar year</th><th>${esc(co.ticker)}</th><th>Industry median</th><th>Middle half of companies</th></tr></thead><tbody>${rows}</tbody>`;
    const series = [{ name: co.ticker, color: "var(--s1)", points: years.map((y) => ({ x: y, y: mine[y] ? mine[y].v : null, label: y })) },
      { name: "Industry median", color: "var(--s4)", points: years.map((y) => { const st = industryStat(ind, key, y); return { x: y, y: st.median ?? null, label: `${y} (median of ${st.n})` }; }) }];
    const lvls = new Set(years.map((y) => industryStat(ind, key, y).level.range));
    $("#ind-legend").innerHTML = series.map((s) => `<span><i style="background:${s.color}"></i>${esc(s.name)}</span>`).join("") +
      `<span>${esc(SECTOR_LABELS[key])} · ${termHTML("calculated", "Calculated")}</span>` +
      (lvls.size > 1 ? `<span>Some years use a broader group of industry codes (see the table).</span>` : "");
    drawChart($("#ind-chart"), series, { type: "line", kind: "pct", height: 220 });
  };
  $("#ind-metric").onchange = draw;
  draw();
  window.addEventListener("resize", debounce(draw, 250));
}

/* ================= COMPARE WITH ANOTHER COMPANY (same calendar years) ================= */
const CMP_METRICS = [
  ["revGrowth", "Revenue growth (vs previous year)", "pct"],
  ["grossMargin", "Gross margin", "pct"],
  ["operatingMargin", "Operating margin", "pct"],
  ["netMargin", "Net margin", "pct"],
  ["fcfMargin", "Free cash flow margin (free cash flow ÷ revenue)", "pct"],
  ["debtToEquity", "Debt-to-equity", "x"],
  ["sharesChange", "Change in diluted share count (vs previous year)", "pct"],
];

/* One value per calendar year (the year in which most of the fiscal year falls), with its filing link. */
function yearValues(co, key) {
  const out = {};
  for (const a of co.annual || []) {
    const v = a.values || {}, g = a.growth || {};
    let f = null;
    if (key === "revGrowth" && g.revenue?.yoy != null) f = { v: g.revenue.yoy, p: v.revenue?.p, c: "Calculated: change vs the previous fiscal year" };
    else if (key === "sharesChange" && g.dilutedShares?.yoy != null) f = { v: g.dilutedShares.yoy, p: v.dilutedShares?.p, c: "Calculated: change vs the previous fiscal year" };
    else if (key === "fcfMargin" && co.kind !== "bank" && v.fcf && v.revenue && v.revenue.v > 0) f = { v: v.fcf.v / v.revenue.v, p: v.fcf.p, c: "Calculated: free cash flow ÷ revenue" };
    else if (v[key]) f = v[key];
    // the calendar year in which most of the fiscal year falls (its middle), e.g. Feb 2025–Jan 2026 -> 2025
    const mid = new Date((Date.parse(a.start) + Date.parse(a.end)) / 2).getUTCFullYear();
    if (f) out[String(mid)] = { ...f, u: f.u || (key === "debtToEquity" ? "x" : "ratio"), label: a.label, end: a.end };
  }
  return out;
}

function initCompare(co, sectors) {
  const root = document.getElementById("compare-root");
  const others = (SITE?.companies || []).filter((c) => c.ticker !== co.ticker);
  const ind = industryFor(co, sectors);
  if (!others.length && !ind) {
    root.innerHTML = `<p class="muted">Add another company (search box at the top) to compare it with ${esc(co.ticker)}.</p>`;
    return;
  }
  root.innerHTML = `<p>Pick a company on your site to compare ${esc(co.ticker)} with, year by year. Years are matched by the
      <b>calendar year in which most of each company's fiscal year falls</b> (fiscal years shown under each figure), using the same definitions for both.</p>
    <div class="controls">
      <label>Compare with <select id="cmp-with">${others.map((c) => `<option value="${esc(c.ticker)}">${esc(c.ticker)} — ${esc(c.name)}</option>`).join("")}${ind ? `<option value="__industry__">Industry median — ${esc(ind.name)}</option>` : ""}</select></label>
      <span id="cmp-intro-extra" class="small"></span>
      <label>Measure <select id="cmp-metric">${CMP_METRICS.map(([k, l]) => `<option value="${k}">${esc(l)}</option>`).join("")}</select></label>
    </div>
    <div class="legend" id="cmp-legend"></div><div id="cmp-chart"></div>
    <div id="cmp-banknote"></div>
    <div class="table-wrap cmp-wrap"><table id="cmp-table"></table></div>
    <p class="small muted">All figures are worked out from each company's own filings; click a figure to open the filing it comes from.
      Different industries (for example a bank and a chipmaker) often have very different typical margins.</p>`;
  const cache = {};
  const draw = async () => {
    const other = $("#cmp-with").value, key = $("#cmp-metric").value;
    const [, label, kind] = CMP_METRICS.find(([k]) => k === key);
    let oc, a, b;
    if (other === "__industry__") {
      if (!SECTOR_METRICS.includes(key)) {
        $("#cmp-table").innerHTML = ""; $("#cmp-chart").innerHTML = ""; $("#cmp-legend").innerHTML = "";
        $("#cmp-banknote").innerHTML = `<div class="note">Industry figures are available for revenue growth and the three margins only.</div>`;
        return;
      }
      // like-for-like: both sides from the SEC's calendar-year data
      oc = { ticker: "Industry median", cik: co.cik, kind: "" };
      a = industryCompanyValues(co, sectors, key);
      b = industryMedianValues(ind, key);
    } else {
      if (!cache[other]) cache[other] = await load(`data/${other}.json`);
      oc = cache[other];
      a = yearValues(co, key); b = yearValues(oc, key);
    }
    const years = [...new Set([...Object.keys(a), ...Object.keys(b)])].sort().slice(-10);
    const isChange = key === "revGrowth" || key === "sharesChange";
    const cell = (f, c) => f && f.median ? medianCellHTML(f, kind, key)
      : !f ? `<span class="nr">Not reported</span>`
      : (isChange ? `<a class="v" href="${f.p ? secIndex(c.cik, f.p) : "#"}" target="_blank" rel="noopener">${pct(f.v)}</a>${f.c ? calcBadge(f.c) : ""}`
                  : valueHTML(f, key, c.cik)) + `<span class="chg">${esc(f.label)}</span>`;
    const bank = [co, oc].filter((c) => c.kind === "bank");
    if (other === "__industry__") bank.length = 0;
    $("#cmp-banknote").innerHTML = bank.length ? `<div class="note">${bank.map((c) => esc(c.ticker)).join(", ")} is a bank. For a bank,
      debt-to-equity leaves out customer deposits (its main source of funding), and operating cash flow includes loans it makes,
      so free cash flow margin is not shown for banks and debt-to-equity does not compare like-for-like with other companies.</div>` : "";
    $("#cmp-table").innerHTML = `<thead><tr><th>Calendar year</th><th>${esc(co.ticker)}</th><th>${esc(oc.ticker)}</th></tr></thead><tbody>` +
      years.slice().reverse().map((y) => `<tr><td>${y}</td><td>${cell(a[y], co)}</td><td>${cell(b[y], oc)}</td></tr>`).join("") + "</tbody>";
    $("#cmp-intro-extra").innerHTML = other === "__industry__"
      ? `Comparing with the <b>industry median</b> (${esc(ind.name)}): both use the SEC's calendar-year data, as in the industry section above.` : "";
    const series = [[co, a, "var(--s1)"], [oc, b, other === "__industry__" ? "var(--s4)" : "var(--s5)"]].map(([c, vals, color]) => ({
      name: c.ticker, color, points: years.map((y) => ({ x: y, y: vals[y] ? vals[y].v : null, label: vals[y] ? `${y} (${vals[y].label})` : y })) }));
    $("#cmp-legend").innerHTML = series.map((s) => `<span><i style="background:${s.color}"></i>${esc(s.name)}</span>`).join("") +
      `<span>${esc(label)} · ${termHTML("calculated", "Calculated")} from the filings</span>`;
    drawChart($("#cmp-chart"), series, { type: "line", kind, height: 240 });
  };
  $("#cmp-with").onchange = draw;
  $("#cmp-metric").onchange = draw;
  draw().catch((e) => { root.insertAdjacentHTML("beforeend", `<p class="nr">${esc(e.message)}</p>`); });
  window.addEventListener("resize", debounce(() => draw().catch(() => {}), 250));
}

/* ================= COMPANY PAGE ================= */
async function initStory() {
  const ticker = (new URLSearchParams(location.search).get("t") || "").toUpperCase();
  let co;
  try { co = await load(`data/${ticker}.json`); } catch {
    const w = await siteInfo().catch(() => null);
    header(w?.updated);
    const former = (w?.former || []).find((c) => c.ticker === ticker);
    const add = ticker && requestURL(`add ${ticker}`);
    $("main").innerHTML = `<h1>${esc(ticker || "Company")}</h1><p>${former ? `${esc(ticker)} was removed from your site on ${esc(former.removedOn)}.
      Its findings history is kept in the <a href="findings.html#${encodeURIComponent(ticker)}">Findings log</a>.` : `This company is not on your site.`}</p>
      ${add && /^[A-Z][A-Z0-9.\-]{0,9}$/.test(ticker) ? `<p><a class="btn btn-info" href="${esc(add)}" target="_blank" rel="noopener">+ Add ${esc(ticker)} to my site</a>
        <span class="small muted">Opens a pre-filled GitHub request; press Submit and its page is ready in about 5 minutes.</span></p>` : ""}
      <p><a href="index.html">← My companies</a></p>`;
    return;
  }
  await siteInfo().catch(() => null);
  header(co.updated);
  document.title = `${co.ticker} — ${co.name}`;
  const st = co.story || { sections: [] };
  const latestFiling = co.filings.find((f) => ["10-Q", "10-K"].includes(f.form) && f.reportDate === st.latest?.end);

  const about = co.about?.text
    ? `<blockquote>“${esc(co.about.text)}”</blockquote>
       <p class="small muted">Quoted word for word from the company's ${termHTML("form_10k", "annual report (10-K)")} for the fiscal year ending ${esc(co.about.period)} —
       <a href="${esc(co.about.url)}" target="_blank" rel="noopener">open the 10-K</a>. This is the company's own description of itself.</p>`
    : `<p class="nr">Not available — <a href="${esc(co.about?.url || "#")}" target="_blank" rel="noopener">see the company's 10-K</a>.</p>`;

  $("main").innerHTML = `
    <p class="small"><a href="index.html">← My companies</a></p>
    <h1>${esc(co.name)} <span class="muted">(${esc(co.ticker)})</span></h1>
    <p class="sub">${co.sector ? `${termHTML("sector_group", "Sector")}: <a href="sectors.html?s=${encodeURIComponent(co.sector)}">${esc(co.sector)}</a> · ` : ""}${co.sicDescription || co.sic ? `${co.sicDescription ? `${esc(co.sicDescription)} ` : ""}${co.sic ? `(${termHTML("sic", `SEC code ${co.sic}`)})` : ""} · ` : ""}${termHTML("fiscal_year", "Fiscal year")}: ${esc(fyEndLabel(co.fiscalYearEnd, co.weeks5253))}
      · <button class="btn btn-info" id="fbtn" title="Automated suggestions — hidden by default">ⓘ Findings (suggestions)</button>
      ${onSite(co.ticker) ? starHTML(co.ticker) + removeHTML(co.ticker) : ""}</p>
    ${(SITE?.companies || []).find((c) => c.ticker === co.ticker)?.stale ? `<div class="note">This company's data was not updated in the latest run because it failed a safety check; the information below is from the previous update (${esc(co.updated)}).</div>` : ""}
    ${st.summary?.cards?.length ? "" : tilesHTML(co, st)}
    ${st.summary?.cards?.length ? "" : closerHTML(st, co)}
    ${newerHTML(st)}
    ${st.summary?.cards?.length ? summaryHTML(st, co) : glanceHTML(st, co)}
    <section class="card story" id="about"><div class="q-head"><h2>What does it do?</h2><span class="q-tools"><a class="to-top" href="#glance">↑ Top</a></span></div>${about}</section>
    ${st.latest ? `<p class="latest-line">The answers below use the latest results: <b>${esc(st.latest.label)}</b>
      (${esc(st.latest.start)} to ${esc(st.latest.end)})${latestFiling ? `, from the company's ${termHTML(latestFiling.form === "10-K" ? "form_10k" : "form_10q", latestFiling.form)} filed ${esc(latestFiling.filed)}
      (<a href="${esc(latestFiling.url)}" target="_blank" rel="noopener">open it</a>)` : ""}.
      Every number links to the filing it comes from.</p>` : ""}
    ${KEY_HTML}
    ${bigStripHTML(st.bigChanges || [], co.cik)}
    <div id="sections"></div>
    ${researchSectionHTML()}
    <section class="card story acc" style="--sec: var(--s4)" id="industry"><div class="q-head"><h2><span class="q-ico">🏭</span>How does it compare with its industry?</h2>
      <button class="btn btn-info" id="ind-words">ⓘ What do these words mean?</button></div>
      <div id="industry-root"><p class="muted">Loading industry figures…</p></div></section>
    <section class="card story acc" style="--sec: var(--s7)" id="compare"><div class="q-head"><h2><span class="q-ico">⚖️</span>Compare with another company</h2></div>
      <div id="compare-root"></div></section>
    <details class="card" id="all-numbers"><summary><b>Show all the numbers</b> <span class="muted small">— full tables by quarter and year, long-term charts, and every recent filing</span></summary>
      <div id="details-root"><p class="muted">Loading…</p></div></details>`;
  $("#fbtn").onclick = () => openFindings(co.ticker, co.name);
  if (document.getElementById("glance")) topButton();

  const host = $("#sections");
  const charts = [];
  st.sections.forEach((sec, i) => {
    const el = document.createElement("section");
    el.className = "card story acc";
    el.id = sec.id;
    el.style.setProperty("--sec", `var(${(ACCENTS[sec.id] || ["--muted-acc"])[0]})`);
    let body = "";
    if (sec.id === "recent") {
      body = sec.items.length
        ? `<p>In the last ${sec.days} days the company filed these reports with the SEC:</p><ul class="plain">${sec.items.map((it) => `<li>${recentItemBody(it)}</li>`).join("")}</ul>`
        : `<p>No company reports were filed in the last ${sec.days} days.</p>`;
      if (sec.insiderCount) body += `<p class="small muted">Not listed: ${sec.insiderCount} insider trading forms (Forms 3, 4, 5 and 144) filed in the same period.</p>`;
    } else {
      const sents = (sec.sentences || []).map((s, j) => `<p>${partsHTML(s, co.cik, j === 0)}</p>`);  // ⚡ on the headline sentence only
      if (sec.notes?.length) sents.splice(1, 0, `<div class="note-box"><b>Note — items outside the main business this quarter:</b>${sec.notes.map((s) => `<p>${partsHTML(s, co.cik, false)}</p>`).join("")}</div>`);
      body = (sec.intro ? `<p>${esc(sec.intro)}</p>` : "") + sents.join("");
      if (sec.forecast && sec.quotes?.length) body += `<p><span class="big forecast-badge">Company forecast — not a fact</span></p>`;
      if (sec.quotes?.length) body += sec.quotes.map(quoteHTML).join("");
      if (sec.trades) body += tradesHTML(sec, co);
      if (sec.holders || sec.olderHolderFilings) body += holdersHTML(sec, co);
      if (sec.id === "valuation") body += `<p><button class="btn btn-info" data-val-help>ⓘ How to read these numbers</button></p>
        <div id="val-ratios">${ratiosHTML(sec, co, null)}</div>${checksHTML(sec, co, st)}<div id="live-root"></div>` + floatHTML(sec, co) + `<div id="earn-root"></div>`;
      if (sec.changes) body += changesHTML(sec.changes);
      if (sec.riskChanges) body += riskHTML(sec.riskChanges);
      if (sec.track) body += trackHTML(sec.track, co);
      if (sec.riskSrc) body += `<p class="small"><a href="${esc(sec.riskSrc.url)}" target="_blank" rel="noopener">Open the latest 10-K</a></p>`;
      if (!sents.length && !sec.quotes?.length && sec.id !== "valuation") body += `<p class="nr">Not reported in the filing data.</p>`;
      if (sec.footnote) body += `<p class="small muted">${esc(sec.footnote)}</p>`;
      if (sec.chart) body += `<h3 class="chart-title">${esc(sec.chart.title)}</h3><div class="legend" id="lg-${i}"></div><div id="ch-${i}"></div>`;
      if (sec.whereCash) {
        body += `<h3 class="sub-q">Where did the cash go?</h3>` + sec.whereCash.sentences.map((s) => `<p>${partsHTML(s, co.cik, false)}</p>`).join("");
        body += `<h3 class="chart-title">${esc(sec.whereCash.chart.title)}</h3><div class="legend" id="lg-${i}b"></div><div id="ch-${i}b"></div>`;
      }
    }
    el.innerHTML = `<div class="q-head"><h2><span class="q-ico" aria-hidden="true">${(ACCENTS[sec.id] || [, "•"])[1]}</span>${esc(sec.question)}</h2>
      <span class="q-tools">${sec.terms?.length ? `<button class="btn btn-info" data-words="${i}">ⓘ What do these words mean?</button>` : ""}
      <a class="to-top" href="#glance">↑ Top</a></span></div>${body}`;
    host.appendChild(el);
    if (sec.chart) charts.push([i, sec.chart, sec.id]);
    if (sec.whereCash) charts.push([`${i}b`, sec.whereCash.chart, sec.id]);
  });
  host.addEventListener("click", (e) => {
    const b = e.target.closest("[data-words]");
    if (b) { const sec = st.sections[+b.dataset.words]; wordsDialog(sec.question, sec.terms); }
  });

  const drawAll = () => charts.forEach(([i, c, id]) => {
    const acc = (ACCENTS[id] || ["--s1"])[0];
    const colors = [`var(${acc})`, `var(${SECOND[acc] || "--s5"})`];
    const series = (c.series || [{ name: c.title, points: c.points }]).map((s, j) => ({
      name: s.name, color: colors[j % colors.length],
      points: s.points.map((p) => ({ x: c.time ? new Date(p.x) : p.x, y: p.y, calc: p.calc, label: c.time ? `As of ${p.x}` : p.end ? `${p.x} (ended ${p.end})` : p.x })),
    }));
    const lg = $(`#lg-${i}`);
    const hasCalc = series.some((s) => s.points.some((p) => p.calc && p.y != null));
    lg.innerHTML = (series.length > 1 ? series.map((s) => `<span><i style="background:${s.color}"></i>${esc(s.name)}</span>`).join("") : "") +
      (c.allCalc ? `<span>Every bar is ${termHTML("calculated", "Calculated")}: a total of the last four quarters.</span>`
        : hasCalc && c.type === "bar" ? `<span>Lighter bars = ${termHTML("calculated", "Calculated")} (for example Q4 = full year minus the first nine months)</span>` : "") +
      `<span>Point at (or tap) the chart for exact figures.</span>`;
    drawChart($(`#ch-${i}`), series, { type: c.type, kind: c.kind, time: !!c.time, height: 240 });
  });
  sectionNav(st);
  drawAll();
  // opened with a section link (e.g. company.html?t=XYZ#cash): go there once the page is built (and again after the
  // sections below finish loading, unless the reader has started scrolling by then)
  let userScrolled = false;
  for (const ev of ["wheel", "touchmove", "keydown", "mousedown"]) window.addEventListener(ev, () => { userScrolled = true; }, { once: true, passive: true });
  if (location.hash.length > 1) { const t = document.getElementById(location.hash.slice(1)); if (t) setTimeout(() => goTo(t, "auto"), 50); }
  window.addEventListener("resize", debounce(drawAll, 200));

  const vsec = st.sections.find((s) => s.id === "valuation");
  if (vsec && $("#live-root")) initLive(vsec, co, $("#live-root"));
  if ($("#earn-root")) initEarnings(co, $("#earn-root"));
  if ($("#research-root")) initResearch(co, $("#research-root"));
  autoRefresh(`data/${co.ticker}.json`, co.updated);

  const sectors = await load("data/sectors.json").catch(() => null);
  initIndustry(co, sectors);
  if (vsec && $("#val-ratios")) $("#val-ratios").innerHTML = ratiosHTML(vsec, co, sectors);
  initCompare(co, sectors);
  // a link straight to a section further down (e.g. #industry): the sections above it have just finished loading,
  // which moved it, so go there again
  if (location.hash.length > 1 && !userScrolled) { const t = document.getElementById(location.hash.slice(1)); if (t) requestAnimationFrame(() => goTo(t, "auto")); }
  $("#ind-words").onclick = () => wordsDialog("How does it compare with its industry?", ["industry_median", "middle_half", "sic", "calculated"]);

  let detailsDone = false;
  $("#all-numbers").addEventListener("toggle", (e) => {
    if (e.target.open && !detailsDone) { detailsDone = true; renderDetails(co, $("#details-root")); }
  });
}

/* ================= SECTORS PAGE (all US companies in the SEC data, weekly: docs/data/sector-overview.json) =================
   Medians and shares of companies, Calculated from the companies' own reported figures. Sectors keep a fixed order:
   nothing is ranked or rated. */
const SECTOR_COLS = [
  ["revGrowth", "Revenue vs a year earlier", "median"],
  ["grew", "Companies with revenue up", "share"],
  ["netMargin", "Net margin", "median"],
  ["profitable", "Companies with a profit", "share"],
  ["operatingMargin", "Operating margin", "median"],
];
const SECTOR_TERMS = { revGrowth: ["revenue", "Revenue"], netMargin: ["net_margin", "Net margin"], operatingMargin: ["operating_margin", "Operating margin"] };

const SECTOR_ICONS = { "All sectors": "🌐", Technology: "💻", "Communications & media": "📡", "Health care": "🏥",
  "Banks, insurance & finance": "🏦", "Real estate": "🏠", Energy: "⛽", Utilities: "💡", Materials: "🧱",
  "Industry, transport & business services": "🏭", "Consumer products": "🛒", "Shops, leisure & consumer services": "🛍️", Other: "•" };
const SECTOR_WHAT = { revGrowth: "revenue vs a year earlier", grew: "companies whose revenue was higher than a year earlier", netMargin: "net income ÷ revenue",
  profitable: "companies with net income above zero (companies without revenue are not counted)", operatingMargin: "operating income ÷ revenue" };

/* A tiny trend line (no axis) for a sector card; the exact figures are in the chart further down. */
function sparkHTML(vals) {
  const pts = vals.map((v, i) => [i, v]).filter(([, v]) => v != null);
  if (pts.length < 2) return "";
  const lo = Math.min(0, ...pts.map(([, v]) => v)), hi = Math.max(0, ...pts.map(([, v]) => v)), W = 120, H = 30;
  const X = (i) => 2 + (i / (vals.length - 1)) * (W - 4), Y = (v) => H - 2 - ((v - lo) / (hi - lo || 1)) * (H - 4);
  return `<svg class="spark" viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" aria-hidden="true"><line x1="0" x2="${W}" y1="${Y(0)}" y2="${Y(0)}" class="spark-0"/>
    <polyline points="${pts.map(([i, v]) => `${X(i).toFixed(1)},${Y(v).toFixed(1)}`).join(" ")}"/></svg>`;
}

function sectorCell(st, kind, what, periodLabel, sizeWords) {
  if (!st || st.tooFew) return `<span class="nr" title="Fewer than the minimum number of companies with this figure">Not enough companies (${st ? st.n : 0})</span>`;
  if (kind === "share") {
    return `${esc((st.share * 100).toFixed(0))}%${calcBadge(`Calculated: ${st.count} of ${st.n} ${sizeWords} (${periodLabel}) — ${what}`)}
      <span class="chg">${st.count} of ${st.n}</span>`;
  }
  const val = what.startsWith("revenue") ? pct(st.median) : esc(fmt(st.median, "pct"));
  return `${val}${calcBadge(`Calculated: the middle value (median) of ${st.n} ${sizeWords} (${periodLabel}); the middle half of them are between ${fmt(st.p25, "pct")} and ${fmt(st.p75, "pct")}`)}
    <span class="chg">middle half ${esc(fmt(st.p25, "pct"))} to ${esc(fmt(st.p75, "pct"))}</span>`;
}

/* ---- Private view on the Sectors page: today's move of the closest S&P sector fund (Finnhub, the user's own key).
   The site's sectors are its own grouping, so each fund is only an approximate match. Third-party prices, shown only in
   this browser; nothing is published (Finnhub's terms: personal use only). */
const SECTOR_FUNDS = {
  "All sectors": ["SPY", "SPDR S&P 500 ETF Trust (the S&P 500 index)"],
  Technology: ["XLK", "Technology Select Sector SPDR Fund"],
  "Communications & media": ["XLC", "Communication Services Select Sector SPDR Fund"],
  "Health care": ["XLV", "Health Care Select Sector SPDR Fund"],
  "Banks, insurance & finance": ["XLF", "Financial Select Sector SPDR Fund"],
  "Real estate": ["XLRE", "Real Estate Select Sector SPDR Fund"],
  Energy: ["XLE", "Energy Select Sector SPDR Fund"],
  Utilities: ["XLU", "Utilities Select Sector SPDR Fund"],
  Materials: ["XLB", "Materials Select Sector SPDR Fund"],
  "Industry, transport & business services": ["XLI", "Industrial Select Sector SPDR Fund"],
  "Consumer products": ["XLP", "Consumer Staples Select Sector SPDR Fund"],
  "Shops, leisure & consumer services": ["XLY", "Consumer Discretionary Select Sector SPDR Fund"],
};
function fundsHTML(rows, when) {
  const ok = (x) => typeof x === "number" && isFinite(x) && x > 0;
  const body = rows.map(({ sector, sym, name, q, err }) => {
    const chg = q && ok(q.c) && ok(q.pc) ? (q.c - q.pc) / q.pc : null;
    const move = err ? `<span class="nr">${esc(err)}</span>` : chg == null ? `<span class="nr">Not available</span>`
      : Math.abs(chg * 100).toFixed(2) === "0.00" ? `<span class="dir flat">unchanged</span>`
      : `<span class="dir ${chg >= 0 ? "up" : "down"}">${chg >= 0 ? "↑" : "↓"} ${(Math.abs(chg) * 100).toFixed(2)}%</span>`;
    return `<tr><td data-l="Sector" style="white-space:normal;text-align:left"><b>${esc(sector)}</b></td>
      <td data-l="Closest fund" style="white-space:normal;text-align:left">${esc(sym)} <span class="muted small">${esc(name)}</span></td>
      <td data-l="Price">${q && ok(q.c) ? esc(fmt(q.c, "eps")) : "—"}</td><td data-l="vs previous close">${move}</td></tr>`;
  }).join("");
  return `<div class="live-box"><h3 class="sub-q">Today's move of sector funds — private view</h3>
    <p class="small third-party">Third-party prices (Finnhub) — not from the companies or the SEC. Shown only in this browser.</p>
    <div class="table-wrap stack"><table><thead><tr><th scope="col" style="text-align:left">Sector (this site's grouping)</th><th scope="col" style="text-align:left">Closest S&amp;P sector fund</th>
      <th scope="col">Price</th><th scope="col">vs previous close</th></tr></thead><tbody>${body}</tbody></table></div>
    <p class="small muted">${esc(when)}. Each fund holds the large S&amp;P 500 companies of one S&amp;P sector. This site's sectors are its own grouping of SEC
      industry codes and include companies of every size, so a fund is only an approximate match. The biggest differences: large internet search and
      social media companies are under "Technology" here but in S&amp;P's communication services; clothing, toys, appliances and car makers are under
      "Consumer products" here but in S&amp;P's consumer discretionary, while supermarkets are under "Shops" here but in S&amp;P's consumer staples; home
      builders and travel companies are under "Industry" here but in consumer discretionary, and payment processors are in S&amp;P's financials; "Real
      estate" here also includes mortgage REITs. A day's price move says nothing about the companies' results shown above.</p>
    <p class="small"><button class="btn" id="fd-refresh">Refresh</button> <button class="btn" id="fd-change">Change key</button> <button class="btn" id="fd-remove">Remove key from this browser</button></p></div>`;
}
function initSectorFunds(root) {
  let run = 0, last = 0;
  const askKey = () => {
    const k = prompt("Paste your free Finnhub API key.\n\nIt is saved only in this browser on this device (not on the website, not on GitHub). Remove it any time with the 'Remove key' button.");
    if (k && k.trim()) { localStorage.setItem(LIVE_KEY, k.trim()); window.dispatchEvent(new Event("finnhub-key")); }
  };
  const draw = async () => {
    const me = ++run, key = localStorage.getItem(LIVE_KEY);
    if (!key) {
      root.innerHTML = `<div class="live-box"><h3 class="sub-q">Today's move of sector funds — private view</h3>
        <p class="small">Prices come from a third party (Finnhub) and its free plan is for personal use only, so they are not published on this site.
        With your own free Finnhub key (saved only in this browser) this shows how the closest sector fund moved today.</p>
        <button class="btn" id="fd-addkey">Add my Finnhub key</button></div>`;
      $("#fd-addkey", root).onclick = askKey;
      return;
    }
    root.innerHTML = `<div class="live-box"><h3 class="sub-q">Today's move of sector funds — private view</h3><p class="small muted">Loading…</p></div>`;
    last = Date.now();
    const rows = [];
    let stop = null;
    for (const [sector, [sym, name]] of Object.entries(SECTOR_FUNDS)) {  // one after another: 12 requests, well within the free limit
      if (me !== run || localStorage.getItem(LIVE_KEY) !== key) return;   // a newer draw (key changed) has taken over
      if (stop) { rows.push({ sector, sym, name, q: null, err: "Not checked (stopped after the message above)" }); continue; }
      let q = null, err = null;
      try {
        const r = await fetch(`https://finnhub.io/api/v1/quote?symbol=${encodeURIComponent(sym)}&token=${encodeURIComponent(key)}`, { cache: "no-store" });
        if (r.status === 401) { err = "Finnhub did not accept the key"; stop = err; }
        else if (r.status === 403) err = "Not available with your Finnhub plan";
        else if (r.status === 429) { err = "Finnhub's free limit was reached — try Refresh in a minute"; stop = err; }
        else if (!r.ok) err = `Finnhub answered ${r.status}`;
        else q = await r.json().catch(() => null);
      } catch { err = "Finnhub could not be reached"; stop = err; }
      rows.push({ sector, sym, name, q, err });
    }
    if (me !== run || localStorage.getItem(LIVE_KEY) !== key) return;
    const t = rows.map((r) => r.q && r.q.t).filter((x) => typeof x === "number").sort().pop();
    root.innerHTML = fundsHTML(rows, `${marketOpen() ? "Market open" : "Market closed — last prices"}${t ? ` · as of ${new Date(t * 1000).toLocaleString()}` : ""}`);
    const rb = $("#fd-refresh", root);
    rb.onclick = () => { if (Date.now() - last >= 30000) draw(); };
    rb.disabled = true; setTimeout(() => { rb.disabled = false; }, 30000);   // at most one refresh every 30 seconds
    $("#fd-change", root).onclick = askKey;
    $("#fd-remove", root).onclick = () => { localStorage.removeItem(LIVE_KEY); window.dispatchEvent(new Event("finnhub-key")); };
  };
  window.addEventListener("finnhub-key", draw);
  window.addEventListener("storage", (e) => { if (e.key === LIVE_KEY) draw(); });
  draw();
}

async function initSectors() {
  const [d, w] = await Promise.all([load("data/sector-overview.json"), siteInfo().catch(() => null)]);
  header(w?.updated);
  document.title = "Sectors — Stock Facts";
  const mine = {};
  for (const c of w?.companies || []) (mine[c.sector || "Other"] ||= []).push(c.ticker);
  const want = new URLSearchParams(location.search).get("s");
  const sectors = d.sectors.filter((s) => s === "All sectors" || Object.values(d.data.all[s] || {}).some((x) => x.companies));
  $("main").innerHTML = `
    <h1>Sectors</h1>
    <p class="sub">How whole sectors are doing, using the figures that US-listed companies report to the SEC — thousands of companies,
      not only the ones on your site. For each sector you see the <b>middle company</b> (the ${termHTML("industry_median", "median")})
      and how many companies had revenue up or made a profit. Every figure is ${termHTML("calculated", "Calculated")} by this site;
      nothing here says which sector is better.</p>
    <p class="key">Colours show <b>direction only</b>, not good or bad: <span class="dir up">↑ up</span> <span class="dir down">↓ down</span>.</p>
    ${Date.now() - Date.parse(d.updated.replace(" UTC", "Z").replace(" ", "T")) > 9 * 864e5 ? `<div class="note">These figures were not updated this week (last update ${esc(d.updated)}).</div>` : ""}
    <div class="controls">
      <label>Period <select id="sx-period">${d.periods.map((p) => `<option value="${esc(p.id)}">${esc(p.kind === "quarter" ? `${p.label} (latest quarter)` : `${p.label} (calendar year)`)}</option>`).join("")}</select></label>
      <label>Companies <select id="sx-size"><option value="all">All companies with revenue</option>
        <option value="big" id="sx-big">Larger companies only</option></select></label>
    </div>
    <p class="small muted" id="sx-about"></p>
    <div class="sx-cards" id="sx-cards"></div>
    <h2>Compare sectors on one measure</h2>
    <div class="controls"><label>Measure <select id="sx-bar-metric">${SECTOR_COLS.map(([k, label]) => `<option value="${k}">${esc(label)}</option>`).join("")}</select></label></div>
    <p class="small muted">Sectors are always in the same order (not sorted). Every value is ${termHTML("calculated", "Calculated")}; the table below has the details.</p>
    <div class="sx-bars" id="sx-bars"></div>
    <div id="sx-funds"></div>
    <details class="card sx-table-box"><summary>Show everything as a table</summary><div class="table-wrap stack"><table id="sx-table"></table></div></details>
    <h2 id="sx-detail-h">One sector over the years</h2>
    <div class="controls"><label>Sector <select id="sx-sector">${sectors.map((s) => `<option${s === want ? " selected" : ""}>${esc(s)}</option>`).join("")}</select></label>
      <label>Measure <select id="sx-metric">${SECTOR_COLS.map(([k, label]) => `<option value="${k}">${esc(label)}</option>`).join("")}</select></label></div>
    <div class="legend" id="sx-legend"></div><div id="sx-chart"></div>
    <details class="card small sx-help"><summary>How to read this page (where the figures come from, what is left out)</summary>
      <ul>
        <li><b>Sectors</b> are ${termHTML("sector_group", "this site's own grouping")} of the industry code the SEC gives each company (its latest 10-K or 10-Q).
          Companies whose code says little about their business can look oddly placed.</li>
        <li><b>Every company counts once, whatever its size.</b> Under "All companies" there are many small companies, and many of them make losses;
          "Larger companies only" shows companies with revenue of $1 billion or more in a year ($250 million or more in a quarter), judged by their revenue in the period shown.</li>
        <li><b>Very wide ranges</b> (for example a middle half from −275% to 7%) come from companies with small revenue and large losses: the loss can be many times the revenue.</li>
        <li><b>Revenue vs a year earlier</b> compares each company with itself, using the same revenue line in both periods. Companies without revenue
          (for example many young drug developers) are left out of every figure on this page.</li>
        <li><b>Periods</b> are calendar periods as lined up by the SEC: each company's fiscal year or quarter is matched to the nearest calendar
          period, so figures can differ slightly from the company's own fiscal periods. October–December quarters are not shown: most companies report the
          fourth quarter only inside their annual report.</li>
        <li><b>Not included:</b> companies that label their figures differently from the standard SEC labels, figures in other currencies, and
          companies with no 10-K or 10-Q since ${esc(String(Math.min(...d.periods.map((p) => +p.compare.slice(2, 6)))))}.
          When fewer than ${d.minCompanies} companies have a figure, it is not shown.</li>
        <li>For banks and insurers, "operating margin" is often not reported, and their revenue is measured differently from other companies'.</li>
      </ul>
      <p>Sources: industry codes from the <a href="${esc(d.sources.industryCodes)}" target="_blank" rel="noopener">SEC's Financial Statement Data Sets</a>;
        figures from the <a href="${esc(d.sources.figures)}" target="_blank" rel="noopener">SEC's XBRL "frames" data</a>
        (example: <a href="${esc(d.sources.example)}" target="_blank" rel="noopener">net income, ${esc(d.periods[0].label)}</a>).
        Updated weekly; last update ${esc(d.updated)}. ${d.companiesWithCode.toLocaleString("en-US")} companies with an industry code.</p>
    </details>`;

  const draw = () => {
    const pid = $("#sx-period").value, size = $("#sx-size").value;
    const p = d.periods.find((x) => x.id === pid);
    const cmp = p.kind === "quarter" ? `the same quarter a year earlier (${p.compare.slice(2, 6)})` : `${p.compare.slice(2)}`;
    const sizeWords = size === "big" ? "larger companies" : "companies with revenue";
    $("#sx-big").textContent = `Larger companies only (revenue of ${p.kind === "quarter" ? "$250M+ in the quarter" : "$1B+ in the year"})`;
    $("#sx-about").innerHTML = `${esc(p.kind === "quarter" ? `Quarter ${p.label}` : `Calendar year ${p.label}`)}, compared with ${esc(cmp)}.
      ${p.kind === "quarter" ? "Reports for a quarter keep arriving for weeks after it ends; the company counts show how many are in so far." : ""}`;
    const head = `<thead><tr><th scope="col">Sector</th><th scope="col">Companies</th>${SECTOR_COLS.map(([k, label]) => `<th scope="col">${SECTOR_TERMS[k] ? termHTML(SECTOR_TERMS[k][0], label) : esc(label)}</th>`).join("")}</tr></thead>`;
    const rows = sectors.map((s) => {
      const x = d.data[size]?.[s]?.[pid] || {};
      const cells = SECTOR_COLS.map(([k, label, kind]) => `<td data-l="${esc(label)}">${sectorCell(x[k], kind,
        { revGrowth: "revenue vs a year earlier", grew: "companies whose revenue was higher than a year earlier", netMargin: "net income ÷ revenue",
          profitable: "companies with net income above zero (companies without revenue are not counted)", operatingMargin: "operating income ÷ revenue" }[k], p.label, sizeWords)}</td>`).join("");
      const own = s === "All sectors" ? "" : (mine[s] || []).map((t) => `<a href="company.html?t=${encodeURIComponent(t)}">${esc(t)}</a>`).join(", ");
      return `<tr${s === "All sectors" ? ` class="sx-all"` : ""}><td data-l="Sector" style="white-space:normal"><b>${esc(s)}</b>${own ? `<span class="chg">Yours: ${own}</span>` : ""}</td>
        <td data-l="Companies">${(x.companies || 0).toLocaleString("en-US")}</td>${cells}</tr>`;
    }).join("");
    $("#sx-table").innerHTML = head + `<tbody>${rows}</tbody>`;

    // cards: three headline figures per sector and a small trend line of revenue change over the calendar years
    const years = d.periods.filter((x) => x.kind === "year").reverse();
    const big = (st, kind, what) => !st || st.tooFew ? `<span class="nr">Not enough companies</span>`
      : (kind === "share" ? esc(`${(st.share * 100).toFixed(0)}%`) : what === "revGrowth" ? pct(st.median) : esc(fmt(st.median, "pct")))
        + calcBadge(kind === "share" ? `Calculated: ${st.count} of ${st.n} ${sizeWords} (${p.label}) — ${SECTOR_WHAT[what]}`
          : `Calculated: the middle value (median) of ${st.n} ${sizeWords} (${p.label}) — ${SECTOR_WHAT[what]}; the middle half are between ${fmt(st.p25, "pct")} and ${fmt(st.p75, "pct")}`);
    $("#sx-cards").innerHTML = sectors.filter((s) => s !== "Other" || (d.data[size]?.[s]?.[pid]?.companies || 0) >= d.minCompanies).map((s) => {
      const x = d.data[size]?.[s]?.[pid] || {};
      const own = s === "All sectors" ? "" : (mine[s] || []).map((t) => `<a href="company.html?t=${encodeURIComponent(t)}">${esc(t)}</a>`).join(" ");
      const trend = sparkHTML(years.map((yp) => { const st = d.data[size]?.[s]?.[yp.id]?.revGrowth; return st && !st.tooFew ? st.median : null; }));
      return `<article class="sx-card${s === "All sectors" ? " sx-card-all" : ""}">
        <h3><span aria-hidden="true">${SECTOR_ICONS[s] || "•"}</span> ${esc(s)}</h3>
        <p class="small muted">${(x.companies || 0).toLocaleString("en-US")} ${esc(sizeWords)}</p>
        <dl><div><dt>Revenue vs a year earlier <span class="muted">(median)</span></dt><dd>${big(x.revGrowth, "median", "revGrowth")}</dd></div>
          <div><dt>Companies with a profit</dt><dd>${big(x.profitable, "share", "profitable")}</dd></div>
          <div><dt>Net margin <span class="muted">(median)</span></dt><dd>${big(x.netMargin, "median", "netMargin")}</dd></div></dl>
        ${trend ? `<p class="sx-trend">${trend}<span class="small muted">Revenue change, ${esc(years[0].label)}–${esc(years[years.length - 1].label)}</span></p>` : ""}
        ${own ? `<p class="small">Yours: ${own}</p>` : ""}
        <button type="button" class="btn sx-more" data-sector="${esc(s)}">Over the years →</button></article>`;
    }).join("");
    drawBars();
  };
  const drawBars = () => {
    const pid = $("#sx-period").value, size = $("#sx-size").value, key = $("#sx-bar-metric").value;
    const [, label, kind] = SECTOR_COLS.find((c) => c[0] === key);
    const val = (s) => { const st = d.data[size]?.[s]?.[pid]?.[key]; return st && !st.tooFew ? (kind === "share" ? st.share : st.median) : null; };
    const vals = sectors.map(val).filter((v) => v != null);
    const lo = Math.min(0, ...vals), hi = Math.max(0, ...vals), span = hi - lo || 1;
    $("#sx-bars").innerHTML = `<p class="small muted">${esc(label)}${kind === "median" ? " — middle company (median)" : " — share of companies"}, ${esc(d.periods.find((x) => x.id === pid).label)}</p>` +
      sectors.map((s) => {
        const v = val(s);
        if (v == null) return `<div class="sx-bar"><span class="sx-bar-name">${esc(s)}</span><span class="sx-bar-track"></span><span class="sx-bar-val nr">Not enough companies</span></div>`;
        const left = ((Math.min(v, 0) - lo) / span) * 100, width = (Math.abs(v) / span) * 100;
        const cls = key === "revGrowth" ? (v >= 0 ? "up" : "down") : "neutral";
        const txt = key === "revGrowth" ? `${v >= 0 ? "↑" : "↓"} ${(Math.abs(v) * 100).toFixed(1)}%` : kind === "share" ? `${(v * 100).toFixed(0)}%` : fmt(v, "pct");
        return `<div class="sx-bar${s === "All sectors" ? " sx-bar-all" : ""}"><span class="sx-bar-name">${esc(s)}</span>
          <span class="sx-bar-track">${lo < 0 ? `<i class="sx-zero" style="left:${((0 - lo) / span) * 100}%"></i>` : ""}<i class="sx-fill ${cls}" style="left:${left}%;width:${Math.max(width, 0.4)}%"></i></span>
          <span class="sx-bar-val">${esc(txt)}</span></div>`;
      }).join("");
  };
  const drawDetail = () => {
    const s = $("#sx-sector").value, key = $("#sx-metric").value;
    const [, label, kind] = SECTOR_COLS.find((c) => c[0] === key);
    const years = d.periods.filter((p) => p.kind === "year").reverse();
    const val = (p, sz) => { const st = d.data[sz]?.[s]?.[p.id]?.[key]; return st && !st.tooFew ? (kind === "share" ? st.share : st.median) : null; };
    const series = [{ name: `All companies with revenue`, color: "var(--s1)", points: years.map((p) => ({ x: p.label, y: val(p, "all"), label: p.label })) },
      { name: "Larger companies only", color: "var(--s5)", points: years.map((p) => ({ x: p.label, y: val(p, "big"), label: p.label })) }];
    $("#sx-legend").innerHTML = series.map((x) => `<span><i style="background:${x.color}"></i>${esc(x.name)}</span>`).join("") +
      `<span>${esc(s)} · ${esc(label)}${kind === "median" ? " (median)" : " (share of companies)"} · calendar years · ${termHTML("calculated", "Calculated")}</span>`;
    if (series.every((x) => x.points.every((pt) => pt.y == null))) {
      $("#sx-chart").innerHTML = `<p class="nr">Not enough companies with this figure in ${esc(s)} for any year.</p>`;
    } else {
      drawChart($("#sx-chart"), series, { type: "line", kind: "pct", height: 240 });
      $("#sx-chart svg")?.setAttribute("aria-label", `${s}: ${label} by calendar year, all companies and larger companies`);
    }
  };
  $("#sx-period").onchange = draw;
  $("#sx-size").onchange = () => { draw(); drawDetail(); };
  $("#sx-sector").onchange = drawDetail;
  $("#sx-bar-metric").onchange = drawBars;
  $("#sx-cards").addEventListener("click", (e) => {
    const b = e.target.closest(".sx-more");
    if (!b) return;
    $("#sx-sector").value = b.dataset.sector;
    drawDetail();
    document.getElementById("sx-detail-h").scrollIntoView({ behavior: scrollMode(), block: "start" });
    $("#sx-sector").focus({ preventScroll: true });
  });
  $("#sx-metric").onchange = drawDetail;
  draw();
  drawDetail();
  initSectorFunds($("#sx-funds"));
  window.addEventListener("resize", debounce(drawDetail, 250));
  if (want) setTimeout(() => document.getElementById("sx-detail-h")?.scrollIntoView(), 50);
}

/* ================= FIND COMPANIES (weekly docs/data/finder.json) =================
   The user sets the filters; the site lists every listed company that matches, A–Z by default. No scores, no picks,
   and nothing is added to the user's site unless they press "+ Add". */
const FIND_FILTERS = [
  ["sector", "Sector", null],
  ["rev", "Revenue in the year", [["", "Any"], ["1e7", "$10M or more"], ["1e8", "$100M or more"], ["1e9", "$1B or more"], ["1e10", "$10B or more"]]],
  ["growth", "Revenue vs the year before", [["", "Any"], ["up", "Higher"], ["0.1", "Up 10% or more"], ["0.2", "Up 20% or more"], ["down", "Lower"]]],
  ["streak", "Years in a row with revenue up", [["", "Any"], ["2", "2 or more"], ["3", "3 or more"], ["5", "All 5 years checked"]]],
  ["profit", "Profit in the year", [["", "Any"], ["yes", "Made a profit"], ["no", "Made a loss"]]],
  ["margin", "Net margin in the year", [["", "Any"], ["0", "0% or more"], ["0.1", "10% or more"], ["0.2", "20% or more"]]],
  ["fcf", "Free cash flow in the year", [["", "Any"], ["pos", "Above zero"], ["neg", "Below zero"]]],
  ["qgrowth", "Latest quarter: revenue vs a year earlier", [["", "Any"], ["up", "Higher"], ["0.1", "Up 10% or more"], ["0.2", "Up 20% or more"], ["down", "Lower"]]],
];
const FIND_SORTS = { ticker: "Company", revenue: "Revenue", revGrowth: "vs year before", yearsUp: "Years up", netMargin: "Net margin", fcf: "Free cash flow", qRevGrowth: "Latest quarter" };

function findMatch(r, f) {
  // "Higher" / "Lower" match what the list shows: a change under 0.05% is shown as "unchanged"
  const atLeast = (v, want) => want === "" || (want === "up" ? v != null && v >= 0.0005 : want === "down" ? v != null && v <= -0.0005 : v != null && v >= +want);
  return (!f.sector || r.sector === f.sector) && (!f.rev || r.revenue >= +f.rev) && atLeast(r.revGrowth, f.growth || "")
    && (!f.streak || (r.yearsUp ?? -1) >= +f.streak) && (!f.profit || r.profit === (f.profit === "yes"))
    && atLeast(r.netMargin, f.margin || "") && (!f.fcf || (r.fcf != null && (f.fcf === "pos" ? r.fcf > 0 : r.fcf < 0)))
    && atLeast(r.qRevGrowth, f.qgrowth || "");
}

async function initFinder() {
  const [d, w] = await Promise.all([load("data/finder.json"), siteInfo().catch(() => null)]);
  header(w?.updated);
  document.title = "Find companies — Stock Facts";
  const rows = d.rows.map((r) => Object.fromEntries(d.cols.map((c, i) => [c, r[i]])));
  const Y = d.year.label, Q = d.quarter.label;
  const q = new URLSearchParams(location.search);
  const allowed = (k, list) => (k === "sector" ? d.sectors : list.map(([v]) => v));
  const f = Object.fromEntries(FIND_FILTERS.map(([k, , list]) => [k, allowed(k, list).includes(q.get(k)) ? q.get(k) : ""]));
  let sort = Object.hasOwn(FIND_SORTS, q.get("sort") || "") ? q.get("sort") : "ticker", desc = q.get("dir") === "desc", shown = 50;
  const opts = (k, list) => list.map(([v, label]) => `<option value="${esc(v)}"${f[k] === v ? " selected" : ""}>${esc(label)}</option>`).join("");
  $("main").innerHTML = `
    <h1>Find companies</h1>
    <p class="sub">Choose what you are looking for; the list shows the US-listed companies in the SEC's data that match
      (${rows.length.toLocaleString("en-US")} companies with revenue in ${esc(Y)}), using the figures they reported in their 10-K and 10-Q reports.
      The site does not pick, score or recommend companies — and nothing is added to your site unless you press "+ Add".</p>
    <p class="key">Colours show <b>direction only</b>, not good or bad: <span class="dir up">↑ up</span> <span class="dir down">↓ down</span>.</p>
    <div class="card"><div class="find-grid">${FIND_FILTERS.map(([k, label, list]) => `<label>${esc(label)}${k === "qgrowth" ? ` (${esc(Q)})` : k === "sector" ? "" : ` (${esc(Y)})`}
      <select data-f="${k}">${k === "sector" ? opts(k, [["", "Any"], ...d.sectors.map((s) => [s, s])]) : opts(k, list)}</select></label>`).join("")}</div>
      <p class="small"><button class="btn" id="fd-reset">Clear all filters</button></p></div>
    <p class="small muted">Figures are for each company's fiscal year that the SEC matches to calendar year ${esc(Y)} (the months are shown under
      each revenue figure), and its quarter matched to ${esc(Q)}. Past figures do not say how a company or its shares will do. More below the list.</p>
    <div class="controls"><label>Sort by <select id="fd-sort">${Object.entries(FIND_SORTS).map(([k, label]) => `<option value="${k}">${esc(label === "Company" ? "Company (A–Z)" : label)}</option>`).join("")}</select></label>
      <label>Order <select id="fd-dir"><option value="asc">Lowest first</option><option value="desc">Highest first</option></select></label></div>
    <p id="fd-count" aria-live="polite"></p>
    <div class="table-wrap stack"><table id="fd-table"></table></div>
    <p id="fd-more"></p>
    <div class="card small"><h3>How to read this list</h3><ul>
      <li>Figures are for <b>calendar year ${esc(Y)}</b> and the latest calendar quarter, <b>${esc(Q)}</b>, as lined up by the SEC: each company's fiscal
        year or quarter is matched to the nearest calendar period. For a company whose year ends in June, "${esc(Y)}" is July ${esc(String(+Y - 1))}–June ${esc(Y)},
        even if a newer year has been reported since — the months are shown under each revenue figure. Figures on a company's own page can therefore differ.</li>
      <li>Only figures stated in a company's 10-K or 10-Q are used. When the SEC's copy of a figure came from another document (for example a proxy
        statement), the figure in the company's own report is used instead, or the figure is left out.</li>
      <li>"Revenue vs the year before" compares each company with itself, using the same revenue line in both years. "Years in a row" counts back
        from ${esc(Y)} (at most 5: ${esc(String(+Y - 4))}–${esc(Y)}).</li>
      <li>${termHTML("fcf", "Free cash flow")} = operating cash flow − spending on property and equipment (Calculated). Not shown for banks, insurers and other
        finance companies, whose cash flow mostly reflects lending and deposits.</li>
      <li>Companies without revenue in ${esc(Y)}, companies whose figures use other labels or currencies, and companies without a 10-K or 10-Q in recent years are not listed.
        "Not reported" means the figure is not in the SEC's standard data — open the company's filing to check. Many companies never report their fourth
        quarter on its own, so they have no figure for some calendar quarters.</li>
      <li>Free cash flow uses spending on property and equipment as reported; a company's own page may also count software purchases, so it can differ slightly.</li>
      <li>Past figures do not say how a company or its shares will do. Updated weekly; last update ${esc(d.updated)}.
        Source: the companies' own figures in the <a href="https://www.sec.gov/search-filings/edgar-application-programming-interfaces" target="_blank" rel="noopener">SEC's XBRL data</a>.</li>
    </ul></div>`;

  const cell = (v, kind, note) => v == null ? `<span class="nr">Not reported</span>` : (kind === "chg" ? pct(v) : esc(fmt(v, kind))) + (note ? calcBadge(note) : "");
  const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const my = (iso) => iso ? `${MON[+iso.slice(5, 7) - 1]} ${iso.slice(0, 4)}` : "";
  const niWords = { "": "net income", common: "net income available to common shareholders (after preferred dividends)",
    all: "profit including the share of minority owners" };
  const draw = () => {
    const p = new URLSearchParams();
    for (const [k, v] of Object.entries(f)) if (v) p.set(k, v);
    if (sort !== "ticker") p.set("sort", sort);
    if (desc) p.set("dir", "desc");
    history.replaceState(null, "", p.toString() ? `?${p}` : location.pathname);
    const list = rows.filter((r) => findMatch(r, f));
    const key = (r) => r[sort];
    list.sort((a, b) => {
      const x = key(a), y = key(b);
      if (x == null && y == null) return a.ticker.localeCompare(b.ticker);
      if (x == null) return 1;
      if (y == null) return -1;
      const c = typeof x === "string" ? x.localeCompare(y) : x - y;
      return (desc ? -c : c) || a.ticker.localeCompare(b.ticker);
    });
    $("#fd-count").innerHTML = `<b>${list.length.toLocaleString("en-US")}</b> of ${rows.length.toLocaleString("en-US")} companies match,
      sorted by ${esc(FIND_SORTS[sort] === "Company" ? "company name" : FIND_SORTS[sort].toLowerCase())}, ${sort === "ticker" ? (desc ? "Z–A" : "A–Z") : desc ? "highest first" : "lowest first"}.` +
      (f.fcf ? ` <span class="small muted">Banks, insurers and other finance companies have no free cash flow figure here, so this filter leaves them out.</span>` : "");
    $("#fd-sort").value = sort;
    $("#fd-dir").value = desc ? "desc" : "asc";
    const th = (k) => `<th scope="col"${sort === k ? ` aria-sort="${desc ? "descending" : "ascending"}"` : ""}><button type="button" class="sort-btn" data-sort="${k}">${esc(FIND_SORTS[k])}${sort === k ? (desc ? " ▼" : " ▲") : ""}</button></th>`;
    const body = list.slice(0, shown).map((r) => {
      const on = onSite(r.ticker), add = requestURL(`add ${r.ticker}`);
      const action = on ? `<a class="btn btn-info" href="company.html?t=${encodeURIComponent(r.ticker)}">Open</a>`
        : add ? `<a class="btn btn-info" href="${esc(add)}" target="_blank" rel="noopener" title="Opens a pre-filled GitHub request — press Submit; the company's page is ready in about 5 minutes">+ Add</a>` : "";
      const link = (accn, html) => accn ? `<a class="v" href="${secIndex(r.cik, accn)}" target="_blank" rel="noopener">${html}</a>` : html;
      return `<tr><td data-l="Company" style="white-space:normal;text-align:left"><b>${esc(r.ticker)}</b> <span class="muted">${esc(r.name)}</span><span class="chg">${esc(r.sector)}</span></td>
        <td data-l="Revenue ${esc(Y)}">${link(r.accn, esc(fmt(r.revenue, "money")))}${r.start ? `<span class="chg">${esc(my(r.start))}–${esc(my(r.end))}</span>` : ""}</td>
        <td data-l="vs year before">${cell(r.revGrowth, "chg", `Calculated: revenue ${Y} vs ${+Y - 1}, same revenue line`)}</td>
        <td data-l="Years up">${r.yearsUp == null ? `<span class="nr">Not reported</span>` : `${r.yearsUp}${r.yearsUpAtLeast ? "+" : ""}${calcBadge(`Calculated: calendar years in a row, up to ${Y}, with revenue higher than the year before (at most 5 checked)${r.yearsUpAtLeast ? "; earlier years have no figure in the SEC data, so it may be more" : ""}`)}`}</td>
        <td data-l="Net margin">${r.netMargin == null ? `<span class="nr">Not reported</span>` : link(r.niAccn, esc(fmt(r.netMargin, "pct"))) + calcBadge(`Calculated: ${niWords[r.niTag || ""] || "net income"} ÷ revenue`)}</td>
        <td data-l="Free cash flow">${r.fcf == null ? `<span class="nr">${r.sector === "Banks, insurance & finance" ? "Not shown for finance companies" : "Not reported"}</span>` : link(r.fcfAccn, esc(fmt(r.fcf, "money"))) + calcBadge("Calculated: operating cash flow − spending on property and equipment")}</td>
        <td data-l="Latest quarter">${r.qRevGrowth == null ? `<span class="nr">${r.qRevenue != null ? `No figure for the same quarter a year earlier` : `No figure for ${esc(Q)} in the SEC data`}</span>` : link(r.qAccn, pct(r.qRevGrowth)) + calcBadge(`Calculated: revenue ${Q} vs the same quarter a year earlier`) + (r.qStart ? `<span class="chg">${esc(my(r.qStart))}–${esc(my(r.qEnd))}</span>` : "")}</td>
        <td data-l="">${action}</td></tr>`;
    }).join("");
    $("#fd-table").innerHTML = `<thead><tr>${th("ticker")}<th scope="col">${termHTML("revenue", `Revenue ${Y}`)}</th>${["revGrowth", "yearsUp", "netMargin", "fcf", "qRevGrowth"].map(th).join("")}<th scope="col"><span class="sr-only">Action</span></th></tr></thead>
      <tbody>${body || `<tr><td colspan="8" class="nr">No company matches all these filters.</td></tr>`}</tbody>`;
    $("#fd-more").innerHTML = list.length > shown ? `<button class="btn" id="fd-more-btn">Show ${Math.min(50, list.length - shown)} more</button> <span class="small muted">(showing ${shown} of ${list.length.toLocaleString("en-US")})</span>` : "";
  };
  document.querySelectorAll("[data-f]").forEach((s) => (s.onchange = () => { f[s.dataset.f] = s.value; shown = 50; draw(); }));
  $("#fd-sort").onchange = (e) => { sort = e.target.value; shown = 50; draw(); };
  $("#fd-dir").onchange = (e) => { desc = e.target.value === "desc"; shown = 50; draw(); };
  $("#fd-reset").onclick = () => { for (const k in f) f[k] = ""; document.querySelectorAll("[data-f]").forEach((s) => (s.value = "")); shown = 50; draw(); };
  $("main").addEventListener("click", (e) => {
    const b = e.target.closest(".sort-btn");
    if (b) { const k = b.dataset.sort; desc = sort === k ? !desc : false; sort = k; draw(); $(`.sort-btn[data-sort="${k}"]`)?.focus(); }
    if (e.target.closest("#fd-more-btn")) {
      const before = shown;
      shown += 50; draw();
      const row = $("#fd-table tbody").rows[before];
      if (row) { row.setAttribute("tabindex", "-1"); row.focus(); }
    }
  });
  draw();
}

const page = document.body.dataset.page;
({ index: initHome, company: initStory, findings: initFindingsLog, sectors: initSectors, find: initFinder })[page]?.().catch((e) => {
  $("main").innerHTML = `<p class="nr">Could not load data: ${esc(e.message)}</p>`;
});
