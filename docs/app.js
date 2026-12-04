/* Stock dashboard — plain JavaScript, no libraries.
   Facts only: every number links to its SEC filing; calculated numbers are marked;
   missing numbers say "Not reported". No good/bad colours. */

const $ = (sel, el = document) => el.querySelector(sel);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

document.addEventListener("click", (e) => {
  if (e.target.closest("[data-close]")) e.target.closest("dialog")?.close();
});

async function load(path) {
  const r = await fetch(path, { cache: "no-cache" });
  if (!r.ok) throw new Error(`Could not load ${path}`);
  return r.json();
}

/* ---------- formatting ---------- */
const KIND = {
  epsDiluted: "eps", epsBasic: "eps", dilutedShares: "shares", sharesOutstanding: "shares",
  grossMargin: "pct", operatingMargin: "pct", netMargin: "pct", roe: "pct", roic: "pct", sbcShare: "pct", debtToEquity: "x",
  revenueCagr3: "pct", revenueCagr5: "pct",
};
const kindOf = (k) => KIND[k] || "money";

function money(v, scale) {
  if (v == null) return "";
  const a = Math.abs(v), sign = v < 0 ? "−" : "";
  const s = scale || (a >= 1e9 ? "B" : a >= 1e6 ? "M" : a >= 1e3 ? "K" : "");
  const div = { B: 1e9, M: 1e6, K: 1e3, "": 1 }[s];
  const digits = s === "B" ? 2 : s === "M" ? (a / 1e6 >= 100 ? 0 : 1) : 0;
  return `${sign}$${(a / div).toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits })}${s}`;
}
function shares(v) {
  const a = Math.abs(v);
  if (a >= 1e9) return (v / 1e9).toFixed(3) + "B";
  if (a >= 1e6) return (v / 1e6).toFixed(1) + "M";
  return v.toLocaleString("en-US");
}
function fmt(v, kind) {
  if (v == null) return "";
  switch (kind) {
    case "eps": return (v < 0 ? "−$" : "$") + Math.abs(v).toFixed(2);
    case "shares": return shares(v);
    case "pct": return (v * 100).toFixed(1).replace("-", "−") + "%";
    case "x": return v.toFixed(2) + "×";
    default: return money(v);
  }
}
/* A change: arrow + direction colour (teal up / orange down). Colours show direction only, not good or bad. */
function pct(p) {
  if (p == null) return "";
  if (Math.abs(p * 100).toFixed(1) === "0.0") return `<span class="dir flat">unchanged</span>`;
  return `<span class="dir ${p >= 0 ? "up" : "down"}">${p >= 0 ? "↑" : "↓"} ${Math.abs(p * 100).toFixed(1)}%</span>`;
}
const KEY_HTML = `<p class="key">Colours show <b>direction only</b>, not good or bad:
  <span class="dir up">↑ up</span> <span class="dir down">↓ down</span> ·
  <span class="big">⚡ Big change</span> = moved 20% or more compared with a year earlier.</p>`;
const fyEndLabel = (mmdd, weeks5253) => {
  if (!mmdd) return "";
  if (weeks5253) return `52/53-week year ending on a weekday near ${["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"][+mmdd.slice(0, 2) - 1]} ${+mmdd.slice(2)} (varies by year)`;
  const m = ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"][+mmdd.slice(0, 2) - 1];
  return `${m} ${+mmdd.slice(2)}`;
};
const secIndex = (cik, accn) => `https://www.sec.gov/Archives/edgar/data/${cik}/${accn.replace(/-/g, "")}/${accn}-index.htm`;

/* One value cell: number linked to its filing (or "Not reported"). */
function valueHTML(f, key, cik, opts = {}) {
  if (!f) return `<span class="nr">${esc(opts.missing || "Not reported")}</span>`;
  const kind = f.u === "ratio" ? "pct" : f.u === "x" ? "x" : kindOf(key);
  const tip = [f.c || `Reported in filing (XBRL tag: ${f.t || ""})`,
    f.p ? `Link opens the filing that first reported this value (${f.p})` : "",
    f.filed ? `Most recent filing showing it: ${f.filed}` : "",
    f.o != null ? `First reported as ${fmt(f.o, kind)} — later revised` : "", f.qnote || "",
    f.s && f.s.length > 1 ? `Sources: ${f.s.join(", ")}` : ""].filter(Boolean).join("\n");
  const label = fmt(f.v, kind);
  const accn = f.p || (f.s && f.s[f.s.length - 1]);
  const link = accn ? `<a class="v" href="${secIndex(cik, accn)}" target="_blank" rel="noopener" title="${esc(tip)}">${label}</a>` : label;
  const badge = f.c ? calcBadge(f.c) : "";
  const rev = f.o != null || f.qnote ? `<span class="calc" title="${esc(tip)}">Revised</span>` : "";
  return link + (opts.badges === false ? "" : badge + rev);
}

function changeHTML(g, kind, basis, cik) {
  if (!g) return "";
  const src = basis === "qoq" ? g.qoqP : g.yoyP;
  const wrap = (html) => src && cik ? `<a href="${secIndex(cik, src)}" target="_blank" rel="noopener" style="color:inherit">${html}</a>` : html;
  const from = basis === "qoq" ? g.qoqFrom : g.yoyFrom;
  const p = basis === "qoq" ? g.qoq : g.yoy;
  const lbl = basis === "qoq" ? g.qoqLabel : g.yoyLabel;
  if (from == null) return "";
  if (p == null) return `<span class="chg" title="${esc(lbl)}: ${fmt(from, kind)} (no % shown when a figure is negative or the change is over 500%)">${wrap(`from ${fmt(from, kind)} in ${esc(lbl)}`)}</span>`;
  return `<span class="chg" title="${esc(lbl)}: ${fmt(from, kind)}">${wrap(`${pct(p)} vs ${esc(lbl)}`)}</span>`;
}

/* ---------- charts (SVG, single hue, hover tooltip) ---------- */
function niceTicks(min, max, n = 5) {
  if (min === max) { max = min + 1; }
  const span = max - min, step0 = span / n, mag = Math.pow(10, Math.floor(Math.log10(step0)));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= step0);
  const lo = Math.floor(min / step) * step, hi = Math.ceil(max / step) * step;
  const t = []; for (let v = lo; v <= hi + step / 2; v += step) t.push(+v.toFixed(10));
  return t;
}

/* series: [{name, color, points:[{x(label or Date), y, f(fact), calc}]}]; type "bar" | "line" */
function drawChart(el, series, { type = "bar", kind = "money", time = false, height = 280 } = {}) {
  el.innerHTML = "";
  el.classList.add("chart");
  const W = Math.max(320, el.clientWidth || 800), H = height, m = { t: 12, r: time ? 70 : 16, b: 28, l: 64 };
  const pts = series.flatMap((s) => s.points.filter((p) => p.y != null));
  if (!pts.length) { el.innerHTML = `<p class="nr">Not reported</p>`; return; }
  const ys = pts.map((p) => p.y);
  let ymin = Math.min(0, ...ys), ymax = Math.max(0, ...ys);
  if (type === "line" && kind === "x") { ymin = Math.min(...ys); ymax = Math.max(...ys); }
  const ticks = niceTicks(ymin, ymax);
  ymin = ticks[0]; ymax = ticks[ticks.length - 1];
  const iw = W - m.l - m.r, ih = H - m.t - m.b;
  const Y = (v) => m.t + ih - ((v - ymin) / (ymax - ymin)) * ih;

  let X, xs, band = 0;
  if (time) {
    const all = pts.map((p) => +p.x);
    const x0 = Math.min(...all), x1 = Math.max(...all);
    X = (d) => m.l + ((+d - x0) / Math.max(1, x1 - x0)) * iw;
  } else {
    xs = series[0].points.map((p) => p.x);
    band = iw / xs.length;
    X = (lbl) => m.l + xs.indexOf(lbl) * band + band / 2;
  }
  const ns = "http://www.w3.org/2000/svg";
  let svg = `<svg xmlns="${ns}" viewBox="0 0 ${W} ${H}" role="img">`;
  svg += `<g class="grid">${ticks.map((t) => `<line x1="${m.l}" x2="${W - m.r}" y1="${Y(t)}" y2="${Y(t)}"/>`).join("")}</g>`;
  svg += `<g class="axis">${ticks.map((t) => `<text x="${m.l - 8}" y="${Y(t) + 4}" text-anchor="end">${esc(fmt(t, kind))}</text>`).join("")}</g>`;
  if (ymin < 0) svg += `<line class="zero" x1="${m.l}" x2="${W - m.r}" y1="${Y(0)}" y2="${Y(0)}"/>`;

  // x labels
  if (time) {
    const all = pts.map((p) => new Date(p.x));
    const y0 = Math.min(...all.map((d) => d.getFullYear())), y1 = Math.max(...all.map((d) => d.getFullYear()));
    const stepY = Math.max(1, Math.ceil((y1 - y0 + 1) / 8));
    for (let y = y0; y <= y1 + 1; y += stepY) {
      const x = X(new Date(`${y}-01-01`));
      if (x >= m.l && x <= W - m.r) svg += `<g class="axis"><text x="${x}" y="${H - 8}" text-anchor="middle">${y}</text></g>`;
    }
  } else {
    const every = Math.ceil(xs.length / Math.floor(iw / 70));
    xs.forEach((lbl, i) => {
      const nearLast = i !== xs.length - 1 && (xs.length - 1 - i) < every;
      if ((i % every === 0 && !nearLast) || i === xs.length - 1) {
        const maxCh = Math.max(4, Math.floor((band * every) / 6.5));  // shorten long labels to fit (full text on hover)
        const shown = String(lbl).length > maxCh ? String(lbl).slice(0, maxCh - 1) + "…" : lbl;
        svg += `<g class="axis"><text x="${X(lbl)}" y="${H - 8}" text-anchor="middle"><title>${esc(lbl)}</title>${esc(shown)}</text></g>`;
      }
    });
  }

  const endLabels = [];
  series.forEach((s) => {
    if (type === "bar") {
      const bw = Math.max(2, Math.min(36, band - 2));
      s.points.forEach((p) => {
        if (p.y == null) return;
        const x = X(p.x) - bw / 2, y0 = Y(0), y1 = Y(p.y);
        const top = Math.min(y0, y1), h = Math.max(1, Math.abs(y1 - y0));
        const r = Math.min(4, bw / 2, h);
        // rounded at the data end, square at the baseline
        const path = p.y >= 0
          ? `M${x},${y0} V${top + r} Q${x},${top} ${x + r},${top} H${x + bw - r} Q${x + bw},${top} ${x + bw},${top + r} V${y0} Z`
          : `M${x},${y0} V${top + h - r} Q${x},${top + h} ${x + r},${top + h} H${x + bw - r} Q${x + bw},${top + h} ${x + bw},${top + h - r} V${y0} Z`;
        svg += `<path d="${path}" fill="${s.color}" fill-opacity="${p.calc ? 0.5 : 1}"/>`;
      });
    } else {
      const seq = s.points.filter((p) => p.y != null);
      const d = seq.map((p, i) => `${i ? "L" : "M"}${X(p.x).toFixed(1)},${Y(p.y).toFixed(1)}`).join(" ");
      svg += `<path d="${d}" fill="none" stroke="${s.color}" stroke-width="2" stroke-linejoin="round"/>`;
      if (time && seq.length && series.length > 1) {
        const last = seq[seq.length - 1];
        endLabels.push({ x: X(last.x) + 6, y: Y(last.y) + 4, name: s.name });
      }
    }
  });
  endLabels.sort((a, b) => a.y - b.y);
  for (let i = 1; i < endLabels.length; i++) if (endLabels[i].y - endLabels[i - 1].y < 14) endLabels[i].y = endLabels[i - 1].y + 14;
  endLabels.forEach((l) => { svg += `<text x="${l.x}" y="${l.y}" font-size="12" fill="currentColor">${esc(l.name)}</text>`; });
  svg += `<line class="hover-line" x1="0" x2="0" y1="${m.t}" y2="${m.t + ih}" stroke="var(--text-3)" stroke-dasharray="3 3" style="display:none"/>`;
  svg += `<rect class="hit" x="${m.l}" y="${m.t}" width="${iw}" height="${ih}" fill="transparent"/>`;
  svg += `</svg>`;
  el.innerHTML = svg;
  el.style.color = "var(--text-2)";
  const tip = document.createElement("div");
  tip.className = "tooltip"; tip.style.display = "none"; el.appendChild(tip);
  const svgEl = $("svg", el), line = $(".hover-line", el);

  svgEl.addEventListener("mousemove", (ev) => {
    const box = svgEl.getBoundingClientRect();
    const px = ((ev.clientX - box.left) / box.width) * W;
    let rows = [], xpos;
    if (time) {
      series.forEach((s) => {
        let best = null;
        s.points.forEach((p) => { if (p.y != null && (!best || Math.abs(X(p.x) - px) < Math.abs(X(best.x) - px))) best = p; });
        if (best) rows.push({ s, p: best });
      });
      if (!rows.length) return;
      const nearest = rows.reduce((a, b) => (Math.abs(X(a.p.x) - px) < Math.abs(X(b.p.x) - px) ? a : b));
      rows = rows.filter((r) => Math.abs(X(r.p.x) - X(nearest.p.x)) < 40);
      xpos = X(nearest.p.x);
    } else {
      const i = Math.min(xs.length - 1, Math.max(0, Math.floor((px - m.l) / band)));
      rows = series.map((s) => ({ s, p: s.points[i] })).filter((r) => r.p);
      xpos = X(xs[i]);
    }
    line.setAttribute("x1", xpos); line.setAttribute("x2", xpos); line.style.display = "";
    tip.innerHTML = rows.map(({ s, p }) =>
      `<div>${series.length > 1 ? `<i style="display:inline-block;width:10px;height:10px;border-radius:2px;background:${s.color};margin-right:6px"></i>${esc(s.name)} · ` : ""}<b>${esc(p.label || p.x)}</b>: ${p.y == null ? "Not reported" : esc(fmt(p.y, kind))}${p.calc ? " <span class='calc'>Calculated</span>" : ""}</div>`).join("");
    tip.style.display = "";
    const left = (xpos / W) * box.width;
    tip.style.left = Math.min(box.width - tip.offsetWidth, Math.max(0, left + 12)) + "px";
    tip.style.top = "0px";
  });
  svgEl.addEventListener("mouseleave", () => { tip.style.display = "none"; line.style.display = "none"; });
  // phones: a tap or finger drag shows the same tooltip
  const onTouch = (ev) => { const t = ev.touches[0]; if (t) svgEl.dispatchEvent(new MouseEvent("mousemove", { clientX: t.clientX, clientY: t.clientY })); };
  svgEl.addEventListener("touchstart", onTouch, { passive: true });
  svgEl.addEventListener("touchmove", onTouch, { passive: true });
}

/* ---------- findings pop-up ---------- */
async function openFindings(ticker, name) {
  let dlg = $("#findings-dlg");
  if (!dlg) {
    dlg = document.createElement("dialog");
    dlg.id = "findings-dlg";
    document.body.appendChild(dlg);
    dlg.addEventListener("click", (e) => { if (e.target === dlg) dlg.close(); });
  }
  dlg.innerHTML = `<div class="dh"><h2>Findings — ${esc(name || ticker)}</h2><button class="btn" data-close>Close</button></div><div class="db">Loading…</div>`;
  dlg.showModal();
  try {
    const [data, co] = await Promise.all([load(`data/findings/${ticker}.json`), load(`data/${ticker}.json`)]);
    const active = data.findings.filter((f) => f.status === "active");
    $(".db", dlg).innerHTML = `<div class="disclaimer"><b>Suggestion, not a fact from the filing.</b> ${esc(data.disclaimer)}</div>` +
      (active.length ? active.map((f) => findingHTML(f, co.cik)).join("") : `<p class="muted">No active findings right now.</p>`) +
      `<p class="small"><a href="findings.html#${ticker}">See the saved history of all findings for ${esc(ticker)} →</a></p>`;
  } catch (e) {
    $(".db", dlg).innerHTML = `<p class="nr">${esc(e.message)}</p>`;
  }
}

function findingHTML(f, cik, withHistory = false) {
  const rows = (f.data || []).map((d) => `<tr><td>${esc(d.label)}</td><td>${esc(d.period)}</td><td>${(d.sources || []).length
    ? `<a href="${secIndex(cik, d.sources[0])}" target="_blank" rel="noopener">${esc(d.value)}</a>` : esc(d.value)}${d.calculated ? ' <span class="calc">Calculated</span>' : ""}</td></tr>`).join("");
  const status = f.status === "active" ? "Active" : `No longer true (since ${esc(f.endedOn)})`;
  const hist = withHistory && f.history && f.history.length > 1
    ? `<details><summary class="small">History (${f.history.length} updates)</summary><ul class="small">${f.history.map((h) =>
      `<li>${esc(h.date)} (data through ${esc(h.asOf)}): ${esc(h.text)}</li>`).join("")}</ul></details>` : "";
  return `<div class="finding"><h3>${esc(f.title)}</h3><p>${esc(f.text)}</p>
    <table><thead><tr><th>Figure</th><th>Period</th><th>Value (links to filing)</th></tr></thead><tbody>${rows}</tbody></table>
    <div class="meta">${status} · first seen ${esc(f.firstSeen)} · last confirmed ${esc(f.lastConfirmed)} · data through ${esc(f.asOf)}
    · Background: <a href="${esc(f.learn?.url)}" target="_blank" rel="noopener">${esc(f.learn?.title)}</a></div>${hist}</div>`;
}

/* ---------- shared header ---------- */
function header(updated) {
  const h = document.createElement("header");
  h.className = "top";
  h.innerHTML = `<a class="brand" href="index.html">Stock Facts</a>
    <nav><a href="index.html">My companies</a><a href="sectors.html">Sectors</a><a href="find.html">Find companies</a><a href="findings.html">Findings log</a></nav>
    <div class="search"><input id="search" type="search" autocomplete="off" placeholder="Search any US company — name or ticker"
      aria-label="Search any US-listed company by name or ticker"><div id="search-results" class="search-results" hidden></div></div>
    <span class="updated">${updated ? `Data last changed ${esc(updated)} · checked every hour · Source: SEC EDGAR` : ""}</span>`;
  document.body.prepend(h);
  if (typeof initSearch === "function") initSearch();
}

const linkTo = (c, accn, text) => accn ? `<a href="${secIndex(c.cik, accn)}" target="_blank" rel="noopener" style="color:inherit">${esc(text)}</a>` : esc(text);
/* A company whose filing data never contains a borrowings line */
const noDebtLine = (co) => co.annual.concat(co.quarterly).some((r) => r.values.totalDebt) ? "Not reported" : "No borrowings line in the filing data";

function debounce(fn, ms) { let t; return () => { clearTimeout(t); t = setTimeout(fn, ms); }; }

/* ================= COMPANY PAGE ================= */
const SECTIONS = [
  ["Income statement", ["revenue", "netInterestIncome", "noninterestIncome", "grossProfit", "operatingIncome", "pretaxIncome", "incomeTax", "netIncome", "epsDiluted", "epsBasic", "dilutedShares"]],
  ["Balance sheet (end of period)", ["cash", "totalDebt", "netDebt", "equity", "assets", "deposits", "loansHeldForSale", "loansHeldForInvestment", "sharesOutstanding"]],
  ["Cash flow", ["ocf", "capex", "fcf", "acquisitions", "buybacks", "sbc"]],
  ["Ratios", ["grossMargin", "operatingMargin", "netMargin", "debtToEquity", "roe", "roic", "sbcShare"]],
];
const FLOW = new Set(["revenue", "netInterestIncome", "noninterestIncome", "grossProfit", "operatingIncome", "pretaxIncome", "netIncome", "ocf", "capex", "fcf", "acquisitions", "buybacks", "sbc", "epsDiluted", "epsBasic"]);
const DEFS = {
  loansHeldForSale: "As tagged in the filing data (LoansReceivableHeldForSaleAmount).",
  loansHeldForInvestment: "Only loans held for investment carried at amortized cost (net of allowance). Loans held for investment at fair value may be reported under a company-specific label that is not in the standard SEC data — see the balance sheet in the latest filing.",
  incomeTax: "As reported. A negative figure is a tax benefit (it adds to net income).",
  sharesOutstanding: "As reported; where the filing's 'issued and outstanding' figure includes treasury shares, issued − treasury (Calculated).",
  deposits: "Customer deposits on the balance sheet.",
  totalDebt: "Borrowings on the balance sheet (short- and long-term). Excludes lease liabilities.",
  netDebt: "Total debt minus cash and cash equivalents (Calculated). Negative = more cash than debt.",
  fcf: "Operating cash flow minus capital expenditures (Calculated).",
  roic: "Annual only: operating income × (1 − the company's own tax rate) ÷ average invested capital (shareholders' equity + total debt − cash and cash equivalents, start and end of year). Calculated. Not shown when invested capital or equity is zero or below at either date, or for banks and lenders.",
  sbc: "Shares and options given to employees as pay, from the cash flow statement (where it is added back because no cash is paid); the income-statement figure only when the company does not report that line.",
  sbcShare: "Stock-based pay ÷ revenue. Calculated.",
  roe: "Annual: net income ÷ average equity (start and end of year). Quarterly view: last 12 months' net income ÷ average equity now and a year earlier. Calculated.",
  dilutedShares: "Weighted-average diluted shares used for EPS. Not reported separately for Q4.",
  epsDiluted: "As reported. Q4 is not reported separately in the data and cannot be calculated exactly, so it shows Not reported.",
  revenue: "Total revenue as reported. For banks: total net revenue (after interest expense).",
};

/* The full tables, charts and filings list ("Show all the numbers"), rendered into root. */
function renderDetails(co, root) {
  const st = { view: "quarterly", basis: "yoy", all: false, chart: "revenue" };
  root.innerHTML = `
    ${co.kind === "bank" ? `<div class="note">Bank holding company (reports customer deposits). Revenue = total net revenue after interest expense.
      Lines such as gross profit and operating income are not reported in its filings.</div>` : ""}
    ${co.fiscalYearEnd && (co.fiscalYearEnd !== "1231" || co.weeks5253) ? `<div class="note">Fiscal years are named by the calendar year they end in
      (e.g. FY${co.annual.at(-1)?.fy} = ${esc(co.annual.at(-1)?.start)} to ${esc(co.annual.at(-1)?.end)}). Column headers show exact dates.</div>` : ""}
    <h3>Financial statements</h3>
    <div class="controls">
      <span class="seg" id="seg-view"><button data-v="quarterly">Quarterly</button><button data-v="annual">Annual</button></span>
      <span class="seg" id="seg-basis"><button data-v="yoy">vs same quarter last year</button><button data-v="qoq">vs previous quarter</button></span>
      <label class="small"><input type="checkbox" id="all"> Show all periods (back to ${esc(co.annual[0]?.label || "")})</label>
    </div>
    <p class="small muted">Click a number to open its SEC filing. Hover for the XBRL tag, filing date and any calculation.
      <span class="calc">Calculated</span> = worked out from reported figures. <span class="calc">Revised</span> = a later filing changed it.</p>
    <div class="table-wrap"><table id="fin"></table></div>
    <h3>Long-term chart</h3>
    <div class="controls"><select id="chart-metric"></select><span class="small muted" id="chart-note"></span></div>
    <div class="card"><div id="chart"></div></div>
    <h3>Shares outstanding over time</h3>
    <p class="small muted">Shares outstanding as stated on the cover page of each 10-K / 10-Q, on the date stated there.
      Falling = fewer shares (e.g. buybacks); rising = more shares (e.g. stock awards, share issues).</p>
    <div class="card"><div id="shares-chart"></div><div class="table-wrap" style="margin-top:10px;max-height:240px;overflow-y:auto"><table id="shares-table"></table></div></div>
    <h3>Recent SEC filings</h3><div class="card"><ul class="plain" id="filings"></ul></div>`;

  const L = co.labels;
  const BANK_ONLY = new Set(["netInterestIncome", "noninterestIncome", "deposits", "loansHeldForSale", "loansHeldForInvestment"]);
  const has = (k) => (co.kind === "bank" || !BANK_ONLY.has(k)) &&
    (co.annual.some((r) => r.values[k]) || co.quarterly.some((r) => r.values[k] || r.ttm?.[k]));

  // chart metric options
  const chartKeys = SECTIONS.flatMap(([, ks]) => ks).filter(has);
  $("#chart-metric").innerHTML = chartKeys.map((k) => `<option value="${k}">${esc(L[k])}</option>`).join("");

  function render() {
    for (const [id, key] of [["#seg-view", "view"], ["#seg-basis", "basis"]])
      document.querySelectorAll(`${id} button`).forEach((b) => b.setAttribute("aria-pressed", b.dataset.v === st[key]));
    $("#seg-basis").style.display = st.view === "annual" ? "none" : "";
    const rows = st.view === "annual" ? co.annual : co.quarterly;
    const cols = (st.all ? rows : rows.slice(-(st.view === "annual" ? 10 : 12))).slice().reverse();
    const basis = st.view === "annual" ? "yoy" : st.basis;
    const get = (r, k) => (k === "roe" && st.view === "quarterly") ? r.ttm?.roe : r.values[k];
    let html = `<thead><tr><th>${st.view === "annual" ? "Fiscal year" : "Fiscal quarter"}</th>${cols.map((r) =>
      `<th>${esc(r.label)}<span class="dates">${esc(r.start)} → ${esc(r.end)}</span></th>`).join("")}</tr></thead><tbody>`;
    for (const [title, keys] of SECTIONS) {
      const ks = keys.filter(has).filter((k) => !(co.kind === "bank" && k === "roic"));  // ROIC says little about lenders
      if (!ks.length) continue;
      html += `<tr class="section"><td colspan="${cols.length + 1}">${title}</td></tr>`;
      for (const k of ks) {
        const lbl = k === "roe" && st.view === "quarterly" ? "Return on equity (last 12 months)" : L[k];
        html += `<tr><td>${METRIC_TERM[k] ? termHTML(METRIC_TERM[k], lbl) : esc(lbl)}${DEFS[k] ? `<span class="chg" style="white-space:normal">${esc(DEFS[k])}</span>` : ""}</td>${cols.map((r) =>
          `<td>${!get(r, k) && r.dropped?.[k] ? `<span class="nr" title="${esc(r.dropped[k])}">Not shown ⓘ</span>`
            : valueHTML(get(r, k), k, co.cik, k === "totalDebt" || k === "netDebt" ? { missing: noDebtLine(co) } : {})}${k === "roe" ? "" : changeHTML(r.growth?.[k], kindOf(k), basis, co.cik)}</td>`).join("")}</tr>`;
      }
    }
    $("#fin").innerHTML = html + "</tbody>";
    drawCompanyChart();
  }

  function drawCompanyChart() {
    const k = $("#chart-metric").value || "revenue";
    const rows = (st.view === "annual" ? co.annual : co.quarterly).filter((r) => r.end >= "2009-01-01");
    const kind = ["grossMargin", "operatingMargin", "netMargin", "roe"].includes(k) ? "pct" : k === "debtToEquity" ? "x" : kindOf(k);
    const pts = rows.map((r) => {
      const f = (k === "roe" && st.view === "quarterly") ? r.ttm?.roe : r.values[k];
      return { x: r.label, y: f ? f.v : null, calc: !!f?.c, label: `${r.label} (${r.start} → ${r.end})` };
    });
    $("#chart-note").textContent = `${st.view === "annual" ? "Annual" : "Quarterly"}, from 2009 where reported. ` +
      (FLOW.has(k) ? "Lighter bars = Calculated." : "") + (DEFS[k] ? " " + DEFS[k] : "");
    drawChart($("#chart"), [{ name: L[k], color: "var(--accent)", points: pts }],
      { type: FLOW.has(k) ? "bar" : "line", kind });
  }

  document.querySelectorAll("#seg-view button").forEach((b) => (b.onclick = () => { st.view = b.dataset.v; render(); }));
  document.querySelectorAll("#seg-basis button").forEach((b) => (b.onclick = () => { st.basis = b.dataset.v; render(); }));
  $("#all").onchange = (e) => { st.all = e.target.checked; render(); };
  $("#chart-metric").onchange = drawCompanyChart;
  window.addEventListener("resize", debounce(drawCompanyChart, 200));
  render();

  const cs = (co.coverShares || []).filter((x) => x.date >= "2009-01-01");
  const drawShares = () => drawChart($("#shares-chart"), [{ name: "Shares outstanding", color: "var(--accent)",
    points: cs.map((x) => ({ x: new Date(x.date), y: x.v, label: `As of ${x.date}` })) }], { type: "line", kind: "shares", time: true, height: 240 });
  if (cs.length) {
    drawShares();
    window.addEventListener("resize", debounce(drawShares, 200));
    $("#shares-table").innerHTML = `<thead><tr><th>As of</th><th>Shares outstanding</th><th>Change vs previous</th></tr></thead><tbody>` +
      cs.slice().reverse().map((x, i, arr) => {
        const prev = arr[i + 1];
        const ch = prev && prev.v > 0 ? `${pct((x.v - prev.v) / prev.v)} <span class="calc">Calculated</span>` : "";
        return `<tr><td>${esc(x.date)}</td><td><a class="v" href="${secIndex(co.cik, x.p)}" target="_blank" rel="noopener">${x.v.toLocaleString("en-US")}</a></td><td>${ch}</td></tr>`;
      }).join("") + "</tbody>";
  } else {
    $("#shares-chart").innerHTML = `<p class="nr">Not reported</p>`;
  }

  const n144 = co.filings.filter((f) => f.form === "144").length;
  $("#filings").innerHTML = co.filings.filter((f) => !["4", "3", "5", "144"].includes(f.form)).slice(0, 40).map((f) =>
    `<li><span class="tag">${esc(f.form)}</span>${f.url ? `<a href="${esc(f.url)}" target="_blank" rel="noopener">${esc(f.formLabel || f.description || f.form)}</a>` : esc(f.formLabel)}
     <span class="muted small">filed ${esc(f.filed)}${f.reportDate ? ` · period ${esc(f.reportDate)}` : ""}${f.items.length ? " · Items: " + f.items.map((i) => esc(`${i.code} ${i.label}`)).join("; ") : ""}</span></li>`).join("") +
    `<li class="small muted">Hidden here: insider trade forms (Form 3/4/5)${n144 ? ` and ${n144} Form 144 notices (proposed insider sales)` : ""} among the latest filings —
      <a href="https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=${co.cik}&type=144" target="_blank" rel="noopener">see Form 144 on EDGAR</a>. </li>`;
}

/* ================= FINDINGS LOG PAGE ================= */
async function initFindingsLog() {
  const w = await load("data/watchlist.json");
  header(w.updated);
  const all = await Promise.all(w.companies.map(async (c) => ({ c, f: await load(`data/findings/${c.ticker}.json`), co: await load(`data/${c.ticker}.json`),
    cl: await load(`data/closer/${c.ticker}.json`).catch(() => null) })));
  // companies removed from the site: their findings history is kept
  for (const c of w.former || []) {
    const f = await load(`data/findings/${c.ticker}.json`).catch(() => null);
    if (f) all.push({ c: { ...c, name: `${c.name || ""} — removed from your site on ${c.removedOn}` }, f, co: { cik: c.cik },
      cl: await load(`data/closer/${c.ticker}.json`).catch(() => null) });
  }
  $("main").innerHTML = `<h1>Findings log</h1>
    <div class="disclaimer"><b>Automated suggestions, not facts from the filings.</b> ${esc(all[0]?.f.disclaimer || "")}
    Every finding ever generated is kept here — with the date it first appeared, when it was last confirmed, and when it stopped being true.</div>
    <div class="controls"><label class="small"><input type="checkbox" id="ended" checked> Include findings that are no longer true</label></div>
    <div id="log"></div>`;
  const draw = () => {
    const showEnded = $("#ended").checked;
    $("#log").innerHTML = all.map(({ c, f, co, cl }) => {
      const list = f.findings.filter((x) => showEnded || x.status === "active");
      const cls = ((cl && cl.items) || []).filter((x) => showEnded || x.status === "active");
      return `<h2 id="${esc(c.ticker)}"><a href="company.html?t=${encodeURIComponent(c.ticker)}">${esc(c.ticker)}</a> <span class="muted small">${esc(c.name)}</span></h2>
        <div class="card">${list.length ? list.map((x) => findingHTML(x, co.cik, true)).join("") : '<p class="muted">None.</p>'}
        ${cls.length ? `<h3 class="sub-q">"Worth a closer look" items</h3><ul class="checks">${cls.map((x) => `<li>${partsHTML(x.parts, co.cik, false)}
          <span class="small muted">· ${x.status === "active" ? `shown since ${esc(x.firstSeen)}` : `shown ${esc(x.firstSeen)} to ${esc(x.endedOn)} (no longer shown)`}</span></li>`).join("")}</ul>` : ""}</div>`;
    }).join("");
    if (location.hash) document.getElementById(location.hash.slice(1))?.scrollIntoView();
  };
  $("#ended").onchange = draw;
  draw();
}
