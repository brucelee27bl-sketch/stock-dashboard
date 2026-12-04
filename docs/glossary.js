/* Plain-English glossary used by the ⓘ pop-ups.
   General explanations only — NOT from any company's filing. Each entry says where it comes from:
   - fin:  SEC "Beginners' Guide to Financial Statements" (checked: the guide covers this topic)
   - tenk: SEC "How to Read a 10-K"
   - site: this site's own calculation method
   - own:  written for this site in plain language (no specific SEC page covers it)
   Investor.gov could not be checked automatically, so it is not cited. */

const SRC = {
  fin: { title: "SEC: Beginners' Guide to Financial Statements", url: "https://www.sec.gov/about/reports-publications/beginners-guide-financial-statements" },
  tenk: { title: "SEC: How to Read a 10-K (PDF)", url: "https://www.sec.gov/files/reada10k.pdf" },
  site: { title: "This is how this site calculates it.", url: null },
  own: { title: "Written for this site in plain language; no specific SEC page is cited.", url: null },
  ig_insider: { title: "Investor.gov: Insider Trading", url: "https://www.investor.gov/introduction-investing/investing-basics/glossary/insider-trading" },
  ig_form4: { title: "Investor.gov: Forms 3, 4 and 5", url: "https://www.investor.gov/introduction-investing/investing-basics/glossary/forms-3-4-and-5" },
  ig_144: { title: "Investor.gov: Form 144", url: "https://www.investor.gov/introduction-investing/investing-basics/glossary/form-144" },
  ig_13dg: { title: "Investor.gov: Schedules 13D and 13G", url: "https://www.investor.gov/introduction-investing/investing-basics/glossary/schedules-13d-and-13g" },
  sec_10k_form: { title: "SEC: Form 10-K and its instructions (PDF) — see the cover page", url: "https://www.sec.gov/files/form10-k.pdf" },
  ig_mcap: { title: "Investor.gov: Market Capitalization", url: "https://www.investor.gov/introduction-investing/investing-basics/glossary/market-capitalization" },
  sec_10b51: { title: "SEC rule on 10b5-1 plans and the Form 4 checkbox (2022, PDF)", url: "https://www.sec.gov/files/rules/final/2022/33-11138.pdf" },
};

const GLOSSARY = {
  revenue: { t: "Revenue", d: "The money a company earns from selling its products and services during a period, before any costs are taken off. Also called sales or the \"top line\". For banks and lenders this site shows total net revenue: interest earned minus interest paid, plus fees and other income.", s: "fin" },
  net_income: { t: "Net income", d: "What is left of revenue after all costs, interest and taxes are taken off, plus or minus any other gains and losses (for example on investments). It is the company's profit for the period — or its loss, if negative. Also called the \"bottom line\" or earnings.", s: "fin" },
  gross_profit: { t: "Gross profit", d: "Revenue minus the direct cost of making the products or delivering the services that were sold. It does not yet take off other costs such as research, marketing or administration.", s: "fin" },
  gross_margin: { t: "Gross margin", d: "Gross profit as a percentage of revenue. For example, 40% means 40 cents of every $1 of sales is left after the direct costs of what was sold. Calculated by this site from the reported figures.", s: "site" },
  operating_income: { t: "Operating income", d: "Profit from the company's main business: revenue minus the cost of sales and the day-to-day operating costs (such as research, sales and administration). It is before interest, income taxes and other gains or losses.", s: "fin" },
  operating_margin: { t: "Operating margin", d: "Operating income as a percentage of revenue — how much of each $1 of sales is left as profit from the main business, before interest, taxes and other items. Calculated by this site.", s: "site" },
  net_margin: { t: "Net margin", d: "Net income as a percentage of revenue — how much of each $1 of sales ends up as profit after everything. One-off items (for example a large tax benefit or an investment gain) can make it unusually high or low for a period. Calculated by this site.", s: "site" },
  pretax_income: { t: "Income before taxes", d: "Profit after all costs, interest and other gains or losses, but before income tax is taken off.", s: "own" },
  income_tax: { t: "Income tax expense", d: "The income tax the company records for the period. A negative figure is a tax benefit, which adds to net income instead of reducing it.", s: "fin" },
  tax_benefit: { t: "Income tax benefit", d: "When the income tax line is a credit rather than a cost, it adds to net income. There are several possible causes — for example a loss before tax, tax credits, extra tax deductions when employees' stock awards pay out, or releasing a \"valuation allowance\" (see that word). Some of these are accounting entries rather than cash coming in. The tax note in the company's filing explains which applies.", s: "own" },
  valuation_allowance: { t: "Valuation allowance (tax)", d: "Companies can carry forward past losses to reduce future taxes. If they are not confident they will make enough profit to use them, they set aside a \"valuation allowance\" so this future benefit is not counted. When they later become confident, they release it, which shows up as a one-time income tax benefit. It is an accounting entry, not cash.", s: "own" },
  eps: { t: "EPS (earnings per share)", d: "Net income divided by the number of shares. \"Diluted\" EPS also counts shares that could be created from stock options, convertible debt and similar instruments.", s: "fin" },
  diluted_shares: { t: "Diluted shares (weighted average)", d: "The average number of shares during the period, including shares that could be created from options and similar instruments. It is the number used to calculate diluted EPS.", s: "own" },
  ocf: { t: "Operating cash flow", d: "Cash that actually came in (or went out) from the company's day-to-day business during the period. It can differ from net income because some income and costs are not paid in cash at the same time. For lenders it also includes loans they make in order to sell later.", s: "fin" },
  capex: { t: "Capital expenditures (capex)", d: "Cash spent on long-term assets the business uses for years — such as buildings, factories, equipment and certain software. It appears in the \"investing activities\" part of the cash flow statement.", s: "fin" },
  fcf: { t: "Free cash flow", d: "Operating cash flow minus capital expenditures: the cash left over from the business after paying for the long-term assets it needs.", s: "site" },
  acquisitions: { t: "Acquisition spending", d: "Cash paid to buy other businesses (minus the cash those businesses already held), as shown in the cash flow statement.", s: "own" },
  buybacks: { t: "Share buybacks", d: "When a company uses its cash to buy its own shares back. This reduces the number of shares outstanding, so each remaining share represents a slightly larger part of the company.", s: "own" },
  dilution: { t: "Dilution", d: "When the number of shares goes up — for example from new shares given to employees as pay, used to buy another company, or sold to raise money — each existing share represents a slightly smaller part of the company.", s: "own" },
  shares_outstanding: { t: "Shares outstanding", d: "The number of a company's shares held by investors (including insiders). Shares the company has bought back and holds (treasury shares) are not counted.", s: "own" },
  treasury_shares: { t: "Treasury shares", d: "Shares the company has bought back and is holding rather than cancelling. They are not counted as outstanding.", s: "own" },
  cash: { t: "Cash and cash equivalents", d: "Money in the bank plus very short-term, very safe investments that can quickly be turned into cash.", s: "own" },
  total_debt: { t: "Total debt", d: "Money the company has borrowed and must pay back — loans and bonds, short-term and long-term, as shown on the balance sheet. On this site it does not include lease obligations.", s: "own" },
  net_debt: { t: "Net debt", d: "Total debt minus cash and cash equivalents. If it is negative, the company has more cash than debt.", s: "site" },
  equity: { t: "Shareholders' equity", d: "What the company owns (assets) minus what it owes (liabilities) — in accounting terms, the part of the company that belongs to its shareholders. It is a book value, not the stock market value. Large buybacks can reduce it.", s: "fin" },
  assets: { t: "Total assets", d: "Everything the company owns or is owed that has value: cash, investments, money customers owe, inventory, buildings, equipment and more.", s: "fin" },
  debt_to_equity: { t: "Debt-to-equity", d: "Total debt divided by shareholders\' equity. For example 0.5× means $0.50 of borrowed money for every $1 of equity. Note: some textbooks (including the SEC\'s beginners\' guide) use total liabilities instead of total debt; this site uses total debt (borrowings) only.", s: "site" },
  roic: { t: "Return on invested capital (ROIC)", d: "How much profit from the main business, after tax, a company makes for each $1 put into it — by shareholders (equity) and by lenders (debt), minus the cash it holds. This site calculates it as operating income × (1 − the company's own tax rate) ÷ the average invested capital over the year. Cash here is cash and cash equivalents only. A company that grew by buying others carries the purchase price (goodwill) in its equity, which makes invested capital larger and this figure lower. It says nothing about the share price.", s: "site" },
  sbc: { t: "Stock-based pay", d: "Pay given to employees in shares or options instead of cash. It adds new shares (so each existing share is a smaller part of the company) even though no cash leaves the business. Many companies leave it out of their \"adjusted\" earnings; the earnings in the 10-K and 10-Q include it.", s: "site" },
  roe: { t: "Return on equity", d: "Net income divided by average shareholders' equity — how much profit the company made relative to the shareholders' money in the business.", s: "site" },
  deposits: { t: "Deposits", d: "Money customers keep in their accounts with a bank. The bank owes this money back to customers, and uses it to fund its lending.", s: "own" },
  net_interest_income: { t: "Net interest income", d: "Interest a bank or lender earns on its loans and investments, minus the interest it pays on deposits and borrowings.", s: "own" },
  noninterest_income: { t: "Non-interest income", d: "A bank's or lender's income from things other than interest — for example fees, and gains from selling loans.", s: "own" },
  loans_hfs: { t: "Loans held for sale", d: "Loans a lender has made and intends to sell to other investors rather than keep.", s: "own" },
  loans_hfi: { t: "Loans held for investment", d: "Loans a lender intends to keep and collect over time. Some lenders report part of these at amortized cost and part at fair value, on separate lines.", s: "own" },
  quarter: { t: "Quarter", d: "A three-month period. Companies report results every quarter (10-Q) and for the full year (10-K).", s: "own" },
  fiscal_year: { t: "Fiscal year", d: "The company's own 12-month accounting year. It does not have to match the calendar year — for example a fiscal year can run from February to the end of January. This site names a fiscal year after the calendar year it ends in.", s: "tenk" },
  ttm: { t: "Last 12 months", d: "The total of the four most recent reported quarters. It gives a full year of results without waiting for the annual report.", s: "site" },
  cagr: { t: "Compound annual growth", d: "The steady yearly growth rate that would take a figure from its starting value to its ending value over several years. For example, growing from 100 to 200 over 5 years is about 14.9% a year.", s: "site" },
  calculated: { t: "Calculated", d: "A figure this site worked out from numbers the company reported (for example Q4 = full-year total minus the first nine months). Click or tap the \"Calculated\" label next to a number to see exactly how. All other numbers are exactly as reported in the filing.", s: "site" },
  not_reported: { t: "Not reported", d: "The figure is not in the company's filing data for that period (or it cannot be worked out exactly). This site never estimates missing numbers.", s: "site" },
  risk_factors: { t: "Risk factors (Item 1A)", d: "A section of every annual report (10-K) where the company lists the main risks it sees for its business and its shares, each starting with a short heading. Companies add, remove and reword risks from year to year. A listed risk is not a prediction, and the list does not rank how likely or large each risk is.", s: "tenk" },
  form_10k: { t: "10-K (annual report)", d: "The detailed yearly report every US public company files with the SEC: business description, risks, audited financial statements and management's discussion of results.", s: "tenk" },
  form_10q: { t: "10-Q (quarterly report)", d: "The report companies file for each of the first three quarters of their fiscal year. Its financial statements are reviewed by auditors but not fully audited.", s: "own" },
  segment: { t: "Segment", d: "A part of the business that the company reports on separately — for example a product group or a type of customer. Companies choose their own segments, so they differ from company to company.", s: "own" },
  mdna: { t: "MD&A (management's discussion and analysis)", d: "The section of the 10-K and 10-Q where the company's managers explain, in their own words, why the results changed. It is the company's own view, not an independent assessment.", s: "tenk" },
  restructuring: { t: "Restructuring", d: "A reorganisation of the business — for example cutting jobs, closing offices or stopping a product line. The related costs (such as severance pay) are often reported as restructuring charges.", s: "own" },
  industry_median: { t: "Industry median", d: "The middle value when all companies in the industry are lined up from lowest to highest: half are above it and half below. It is less affected by a few very large or very small companies than an average.", s: "site" },
  middle_half: { t: "Middle half of companies", d: "The range between the 25th and 75th percentile: the middle 50% of companies in the industry fall inside it. A company outside this range is unusual for its industry (higher or lower) — which is a fact, not a judgement.", s: "site" },
  sector_group: { t: "Sector (this site's grouping)", d: "A broad group of similar businesses, such as technology or health care. The SEC gives each company an industry code; this site sorts those codes into everyday sectors. It is not an official SEC or stock-index sector, so other websites may place a company differently, and a company with an out-of-date or broad code can look oddly placed.", s: "site" },
  sic: { t: "SEC industry code (SIC)", d: "A 4-digit Standard Industrial Classification code the SEC gives each company to describe its main business. The codes are broad and some are out of date, so companies in one code can be quite different.", s: "own" },
  guidance: { t: "Guidance (company outlook)", d: "What a company says it expects for coming periods — for example next quarter's revenue range. It is the company's own forecast, not a fact, and actual results can be different.", s: "own" },
  public_float: { t: "Public float", d: "The market value of the company's shares held by the public — everyone except insiders and other affiliates — on the last business day of its second fiscal quarter. Every 10-K states it on the cover page. It is lower than the full market value because insiders' shares are left out.", s: "sec_10k_form" },
  market_cap: { t: "Market value (market capitalization)", d: "Share price × number of shares. It is what the stock market values the whole company at, at that moment. It changes every time the price changes.", s: "ig_mcap" },
  pe_ratio: { t: "P/E (price-to-earnings)", d: "Market value ÷ net income over the last 12 months (the same as share price ÷ earnings per share). It says how many years of the current profit the market value equals. It is not shown when there was a loss. On its own it does not say whether a share is cheap or expensive.", s: "site" },
  ps_ratio: { t: "P/S (price-to-sales)", d: "Market value ÷ revenue over the last 12 months. Useful when a company has no profit yet. Different industries usually have very different levels.", s: "site" },
  pfcf_ratio: { t: "P/FCF (price-to-free-cash-flow)", d: "Market value ÷ free cash flow over 12 months. Like P/E, but it uses the spare cash the business produced instead of its profit. It is not shown when free cash flow was zero or below.", s: "site" },
  ev_ebitda: { t: "EV/EBITDA", d: "Enterprise value ÷ EBITDA. Enterprise value (EV) = market value + total debt − cash: roughly what it would cost to buy the whole company and pay off its debt. EBITDA = operating income + depreciation and amortization over 12 months: the main business's profit before interest, taxes and the yearly write-down of equipment and acquired assets. Because it includes debt, it can be used to compare companies that borrow different amounts.", s: "site" },
  pb_ratio: { t: "P/B (price-to-book)", d: "Market value ÷ shareholders' equity (the \"book value\": what the balance sheet says belongs to the shareholders). It is not shown when equity was zero or below.", s: "site" },
  fcf_yield: { t: "Free cash flow yield", d: "Free cash flow over the last 12 months ÷ market value, as a percentage. It shows how much cash the business produced compared with what the market values it at.", s: "site" },
  insider: { t: "Insider", d: "A company's directors, senior officers, and anyone owning more than 10% of its shares. They must report their trades in the company's shares to the SEC within two business days.", s: "ig_insider" },
  form_4: { t: "Form 4", d: "The SEC form an insider files to report buying, selling or receiving the company's shares (within two business days of the trade).", s: "ig_form4" },
  plan_10b5_1: { t: "10b5-1 trading plan", d: "A plan an insider sets up in advance that schedules future sales or purchases (for example a fixed number of shares each month). Trades under such a plan were decided beforehand, at a time when the insider was allowed to trade. Since 2023 the Form 4 has a box to mark them.", s: "sec_10b51" },
  form_144: { t: "Form 144 (proposed sale)", d: "A notice an insider files before selling restricted or control shares, saying how many they plan to sell. The sale may or may not happen.", s: "ig_144" },
  schedule_13g: { t: "Schedule 13G", d: "A report filed by an investor who owns more than 5% of a company's shares and does NOT intend to influence how it is run (a passive investor, such as an index fund).", s: "ig_13dg" },
  schedule_13d: { t: "Schedule 13D", d: "A report filed by an investor who owns more than 5% of a company's shares and may try to influence how it is run (for example by seeking board seats).", s: "ig_13dg" },
  form_8k: { t: "8-K (event report)", d: "A report companies must file within a few days of important events — for example earnings results, big agreements, acquisitions, or changes of directors or officers.", s: "own" },
};

/* Which glossary entry explains each table row */
const METRIC_TERM = {
  revenue: "revenue", grossProfit: "gross_profit", operatingIncome: "operating_income", pretaxIncome: "pretax_income",
  incomeTax: "income_tax", netIncome: "net_income", netInterestIncome: "net_interest_income",
  noninterestIncome: "noninterest_income", epsDiluted: "eps", epsBasic: "eps", dilutedShares: "diluted_shares",
  cash: "cash", totalDebt: "total_debt", netDebt: "net_debt", equity: "equity", assets: "assets", deposits: "deposits",
  loansHeldForSale: "loans_hfs", loansHeldForInvestment: "loans_hfi", sharesOutstanding: "shares_outstanding",
  ocf: "ocf", capex: "capex", fcf: "fcf", acquisitions: "acquisitions", buybacks: "buybacks",
  grossMargin: "gross_margin", operatingMargin: "operating_margin", netMargin: "net_margin",
  debtToEquity: "debt_to_equity", roe: "roe", roic: "roic", sbc: "sbc", sbcShare: "sbc",
};

/* A word with a small ⓘ; clicking it opens the explanation. */
function termHTML(key, text) {
  if (!GLOSSARY[key]) return esc(text);
  return `<button type="button" class="term" data-term="${key}" aria-label="${esc(text)} — what does ${esc(GLOSSARY[key].t)} mean?">${esc(text)}<span class="i" aria-hidden="true">ⓘ</span></button>`;
}

/* The "Calculated" label: clicking it shows exactly how the number was worked out. */
function calcBadge(note) {
  const n = typeof note === "string" ? note : "Worked out by this site from figures the company reported.";
  return `<button type="button" class="calc calcb" data-note="${esc(n)}" aria-label="How this number was calculated">Calculated</button>`;
}

function glossaryEntryHTML(key) {
  const g = GLOSSARY[key];
  if (!g) return "";
  const src = SRC[g.s];
  return `<div class="gloss-entry"><h4>${esc(g.t)}</h4><p>${esc(g.d)}</p>
    <p class="gloss-src">General explanation — not from the company's filing.
    ${src.url ? `Source: <a href="${src.url}" target="_blank" rel="noopener">${esc(src.title)}</a>` : esc(src.title)}</p></div>`;
}

/* One shared pop-over, placed next to the clicked word or label. */
let popOpener = null;
function showPop(btn, html, label) {
  let pop = document.getElementById("term-pop");
  if (!pop) {
    pop = document.createElement("div");
    pop.id = "term-pop";
    pop.setAttribute("role", "dialog");
    document.body.appendChild(pop);
  }
  pop.setAttribute("aria-label", label);
  pop.innerHTML = html + `<button type="button" class="btn gloss-close">Close</button>`;
  pop.style.display = "block";
  const r = btn.getBoundingClientRect();
  const w = Math.min(380, window.innerWidth - 24);
  pop.style.width = w + "px";
  pop.style.left = Math.max(12, Math.min(window.scrollX + r.left, window.scrollX + window.innerWidth - w - 12)) + "px";
  pop.style.top = window.scrollY + r.bottom + 8 + "px";
  popOpener = btn;
  pop.querySelector(".gloss-close").focus();
}
function hidePop() {
  const pop = document.getElementById("term-pop");
  if (pop && pop.style.display !== "none") {
    pop.style.display = "none";
    if (popOpener) popOpener.focus();
    popOpener = null;
  }
}

document.addEventListener("click", (e) => {
  const t = e.target.closest(".term");
  const c = e.target.closest(".calcb");
  if (t) { e.preventDefault(); e.stopPropagation(); showPop(t, glossaryEntryHTML(t.dataset.term), GLOSSARY[t.dataset.term]?.t || "Explanation"); return; }
  if (c) {
    e.preventDefault(); e.stopPropagation();
    showPop(c, `<div class="gloss-entry"><h4>How this number was calculated</h4><p>${esc(c.dataset.note)}</p>
      <p class="gloss-src">Worked out by this site from figures in the company's filings. Click the number itself to open the filing.</p></div>`, "How this number was calculated");
    return;
  }
  const pop = document.getElementById("term-pop");
  if (pop && (e.target.closest(".gloss-close") || !e.target.closest("#term-pop"))) hidePop();
});
document.addEventListener("keydown", (e) => { if (e.key === "Escape") hidePop(); });
