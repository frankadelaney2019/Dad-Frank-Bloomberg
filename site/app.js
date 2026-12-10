/* BBTERM web: static front end. Data comes from data/*.json, built by scripts/build_data.py. */
(() => {
  "use strict";
  const $ = (s) => document.querySelector(s);
  const AMBER = "#ffb000", UP = "#00dc5a", DOWN = "#ff4646", BLUE = "#00aaff", PURPLE = "#dc5aff", GREY = "#787878";
  const FUNCS = new Set(["GP", "DES", "N", "CF", "BT"]);
  const PERIODS = { "1Y": 252, "2Y": 504, "5Y": 1260, "10Y": 2520 };
  const cache = {};
  let index = { tickers: [], macro: [] };
  let links = [];

  const HELP = `
<b class="k">COMMANDS</b>  type, then Enter (the &lt;GO&gt; key)<br><br>
<table>
<tr><td class="k">NVDA</td><td>load chart, news and backtest</td></tr>
<tr><td class="k">NVDA GP</td><td>daily candles with 50 and 200 day averages</td></tr>
<tr><td class="k">NVDA GP 5Y</td><td>chart over 1Y 2Y 5Y 10Y</td></tr>
<tr><td class="k">NVDA DES</td><td>description and key stats</td></tr>
<tr><td class="k">NVDA N</td><td>news, click a row to open it</td></tr>
<tr><td class="k">NVDA CF</td><td>SEC EDGAR filings</td></tr>
<tr><td class="k">NVDA BT</td><td>50/200 day cross vs buy and hold, 10 years</td></tr>
<tr><td class="k">NVDA BT 20 100</td><td>backtest with custom fast and slow averages</td></tr>
<tr><td class="k">WEI</td><td>reload world markets</td></tr>
<tr><td class="k">FRED UNRATE</td><td>macro series from FRED</td></tr>
<tr><td class="k">LIST</td><td>tickers available on this site</td></tr>
<tr><td class="k">HELP</td><td>this screen</td></tr>
</table><br>
Click a world markets row to chart it. Press / or Esc to jump to the command line.<br>
Prices are delayed and refreshed about every 30 minutes. Tickers come from <b>watchlist.txt</b> in the repo.`;

  // ---------- formatting ----------
  const fmt = (x, nd = 2) => (x == null || isNaN(x) ? "--" : Number(x).toLocaleString("en-US", { minimumFractionDigits: nd, maximumFractionDigits: nd }));
  const pct = (x) => (x == null || isNaN(x) ? "--" : (x >= 0 ? "+" : "") + (x * 100).toFixed(1) + "%");
  const big = (x) => {
    if (x == null || isNaN(x)) return "--";
    for (const [u, d] of [["T", 1e12], ["B", 1e9], ["M", 1e6]]) if (Math.abs(x) >= d) return fmt(x / d) + u;
    return fmt(x, 0);
  };
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
  const safeUrl = (u) => (/^https:\/\//i.test(u || "") ? u : "");
  const status = (msg, err = false) => { const s = $("#status"); s.textContent = msg; s.classList.toggle("err", err); };
  const ago = (iso) => {
    if (!iso) return "";
    const m = Math.round((Date.now() - new Date(iso)) / 60000);
    return m < 60 ? `${m} min ago` : m < 1440 ? `${Math.round(m / 60)} h ago` : `${Math.round(m / 1440)} d ago`;
  };

  async function getJSON(path) {
    if (cache[path]) return cache[path];
    const r = await fetch(path, { cache: "no-cache" });
    if (!r.ok) throw new Error(`${path}: HTTP ${r.status}`);
    return (cache[path] = await r.json());
  }

  // ---------- charts ----------
  const chartOpts = {
    layout: { background: { color: "#000" }, textColor: AMBER, fontFamily: "Menlo, Consolas, monospace" },
    grid: { vertLines: { color: "#1a1200" }, horzLines: { color: "#1a1200" } },
    rightPriceScale: { borderColor: AMBER },
    timeScale: { borderColor: AMBER },
    crosshair: { mode: 0 },
    autoSize: true,
  };
  const mainChart = LightweightCharts.createChart($("#chart"), chartOpts);
  const btChart = LightweightCharts.createChart($("#bt_chart"), chartOpts);
  let mainSeries = [];
  let btSeries = [];
  const clear = (chart, list) => { list.forEach((s) => chart.removeSeries(s)); list.length = 0; };

  function sma(vals, n) {
    const out = new Array(vals.length).fill(null);
    let sum = 0;
    for (let i = 0; i < vals.length; i++) {
      sum += vals[i];
      if (i >= n) sum -= vals[i - n];
      if (i >= n - 1) out[i] = sum / n;
    }
    return out;
  }

  // ---------- backtest (same rules as backtest.py) ----------
  function backtest(bars, fast, slow, cost = 0.001, oos = 0.3) {
    const o = bars.map((b) => b[1]), c = bars.map((b) => b[4]);
    const f = sma(c, fast), s = sma(c, slow);
    const sig = c.map((_, i) => (f[i] != null && s[i] != null && f[i] > s[i] ? 1 : 0));
    const n = bars.length, r = new Array(n).fill(0), bh = new Array(n).fill(0);
    let trades = 0, invested = 0;
    for (let i = 1; i < n; i++) {
      const pos = sig[i - 1], prev = i >= 2 ? sig[i - 2] : 0;  // decided at close i-1, filled at open i
      bh[i] = c[i] / c[i - 1] - 1;
      if (pos && prev) r[i] = c[i] / c[i - 1] - 1;
      else if (pos && !prev) { r[i] = c[i] / o[i] - 1 - cost; trades++; }
      else if (!pos && prev) { r[i] = o[i] / c[i - 1] - 1 - cost; trades++; }
      invested += pos;
    }
    const split = Math.floor(n * (1 - oos));
    const stats = (x) => {
      if (x.length < 2) return {};
      let eq = 1, peak = 1, mdd = 0, sum = 0, sq = 0;
      for (const v of x) { eq *= 1 + v; peak = Math.max(peak, eq); mdd = Math.min(mdd, eq / peak - 1); sum += v; sq += v * v; }
      const mean = sum / x.length, sd = Math.sqrt(sq / x.length - mean * mean), yrs = x.length / 252;
      return { ret: eq - 1, cagr: Math.pow(eq, 1 / yrs) - 1, sharpe: sd > 0 ? (mean / sd) * Math.sqrt(252) : NaN, mdd };
    };
    const curve = (x) => { let e = 1; return x.map((v, i) => ({ time: bars[i][0], value: (e *= 1 + v) })); };
    return {
      fast, slow, trades, exposure: invested / n, split: bars[split][0],
      rows: [
        ["Full", stats(r), stats(bh)],
        ["In sample", stats(r.slice(0, split)), stats(bh.slice(0, split))],
        ["Out of sample", stats(r.slice(split)), stats(bh.slice(split))],
      ],
      equity: curve(r), bhEquity: curve(bh),
    };
  }

  // ---------- loaders ----------
  async function loadTicker(sym) {
    if (!index.tickers.includes(sym)) {
      throw new Error(`${sym} is not on this site's watchlist. Type LIST to see tickers, or add it to watchlist.txt in the repo.`);
    }
    return getJSON(`data/tickers/${encodeURIComponent(sym)}.json`);
  }

  async function loadWorld(force = false) {
    if (force) delete cache["data/world.json"];
    const w = await getJSON("data/world.json");
    const tb = $("#wei tbody");
    tb.innerHTML = "";
    for (const r of w.rows) {
      const cls = (r.chg ?? 0) >= 0 ? "up" : "down";
      const tr = document.createElement("tr");
      tr.innerHTML = `<td>${esc(r.region)}</td><td>${esc(r.name)}</td><td class="n">${fmt(r.last)}</td>` +
        `<td class="n ${cls}">${fmt(r.chg)}</td><td class="n ${cls}">${fmt(r.pct)}%</td>`;
      tr.onclick = () => run(`${r.sym} GP`);
      tb.appendChild(tr);
    }
    $("#p_wei h2").textContent = `WORLD MARKETS  WEI   updated ${ago(w.updated)}`;
  }

  function showDesc(html) { const d = $("#desc"); d.innerHTML = html; d.hidden = false; $("#chart").style.display = "none"; }
  function showChart() { $("#desc").hidden = true; $("#chart").style.display = ""; }

  async function gp(sym, period) {
    const bars = (await loadTicker(sym)).bars;
    const closes = bars.map((b) => b[4]);
    const s50 = sma(closes, 50), s200 = sma(closes, 200);
    const n = PERIODS[period];
    const start = Math.max(0, bars.length - n);
    const view = bars.slice(start);
    showChart();
    clear(mainChart, mainSeries);
    if (n <= 504) {
      const cs = mainChart.addCandlestickSeries({ upColor: UP, downColor: DOWN, borderUpColor: UP, borderDownColor: DOWN, wickUpColor: UP, wickDownColor: DOWN });
      cs.setData(view.map((b) => ({ time: b[0], open: b[1], high: b[2], low: b[3], close: b[4] })));
      mainSeries.push(cs);
    } else {
      const ln = mainChart.addLineSeries({ color: AMBER, lineWidth: 1 });
      ln.setData(view.map((b) => ({ time: b[0], value: b[4] })));
      mainSeries.push(ln);
    }
    for (const [vals, color, title] of [[s50, BLUE, "50D"], [s200, PURPLE, "200D"]]) {
      const ln = mainChart.addLineSeries({ color, lineWidth: 1, title, priceLineVisible: false, lastValueVisible: false });
      ln.setData(view.map((b, i) => ({ time: b[0], value: vals[start + i] })).filter((p) => p.value != null));
      mainSeries.push(ln);
    }
    mainChart.timeScale().fitContent();
    const last = closes.at(-1), prev = closes.at(-2);
    $("#chart_title").textContent = `${sym} GP  ${period}   LAST ${fmt(last)}  ${((last / prev - 1) * 100).toFixed(2)}%   ` +
      `50D ${fmt(s50.at(-1))}  200D ${fmt(s200.at(-1))}   as of ${bars.at(-1)[0]}`;
  }

  async function des(sym) {
    const t = await loadTicker(sym);
    const p = t.profile || {};
    const row = (k1, v1, k2, v2) => `<tr><td class="k">${k1}</td><td>${esc(v1)}</td><td class="k">${k2}</td><td>${esc(v2)}</td></tr>`;
    const last = t.bars.at(-1)?.[4];
    showDesc(`<table>
      ${row("NAME", p.longName || p.shortName || sym, "PRICE", fmt(p.regularMarketPrice ?? last))}
      ${row("SECTOR", p.sector || "--", "MKT CAP", big(p.marketCap))}
      ${row("INDUSTRY", p.industry || "--", "P/E", fmt(p.trailingPE))}
      ${row("52W HIGH", fmt(p.fiftyTwoWeekHigh), "52W LOW", fmt(p.fiftyTwoWeekLow))}
      ${row("DIV YLD", fmt(p.dividendYield), "BETA", fmt(p.beta))}
      ${row("EMPLOYEES", p.fullTimeEmployees ? fmt(p.fullTimeEmployees, 0) : "--", "FWD P/E", fmt(p.forwardPE))}
      </table><div class="sum">${esc(p.longBusinessSummary || "")}</div>`);
    $("#chart_title").textContent = `${sym} DES`;
  }

  function fillList(title, head, rows) {
    $("#news_head").innerHTML = head.map((h) => `<th>${h}</th>`).join("");
    const tb = $("#news tbody");
    tb.innerHTML = "";
    links = [];
    rows.forEach((cells, i) => {
      const tr = document.createElement("tr");
      tr.innerHTML = cells.map((c) => `<td>${esc(c)}</td>`).join("");
      tr.onclick = () => { const u = safeUrl(links[i]); if (u) window.open(u, "_blank", "noopener"); };
      tb.appendChild(tr);
      links.push(cells.link);
    });
    $("#news_title").textContent = title;
  }

  async function news(sym) {
    const t = await loadTicker(sym);
    const rows = (t.news || []).map((n) => Object.assign([n.time, (n.source || "").slice(0, 16), n.title], { link: n.link }));
    fillList(`${sym} N   ${rows.length} stories   click opens`, ["TIME", "SOURCE", "HEADLINE"], rows);
  }

  async function cf(sym) {
    const t = await loadTicker(sym);
    const rows = (t.filings || []).map((f) => Object.assign([f.date, f.form, f.desc], { link: f.link }));
    fillList(`${sym} CF   SEC EDGAR filings   click opens`, ["DATE", "FORM", "DESCRIPTION"], rows);
    if (!rows.length) status(`${sym} CF: no SEC filings (funds, crypto and non US names have none)`);
  }

  async function bt(sym, fast, slow) {
    const t = await loadTicker(sym);
    if (t.bars.length < slow + 50) throw new Error(`${sym}: not enough history for a ${slow} day average`);
    const res = backtest(t.bars, fast, slow);
    let html = `<table><thead><tr><th>PERIOD</th><th></th><th class="n">RETURN</th><th class="n">CAGR</th><th class="n">SHARPE</th><th class="n">MAX DD</th></tr></thead><tbody>`;
    for (const [label, s, b] of res.rows) {
      const win = s.cagr > b.cagr ? "up" : "down";
      html += `<tr><td>${label}</td><td class="${win}">RULE</td><td class="n">${pct(s.ret)}</td><td class="n">${pct(s.cagr)}</td><td class="n">${fmt(s.sharpe)}</td><td class="n">${pct(s.mdd)}</td></tr>`;
      html += `<tr class="dim"><td></td><td>B&amp;H</td><td class="n">${pct(b.ret)}</td><td class="n">${pct(b.cagr)}</td><td class="n">${fmt(b.sharpe)}</td><td class="n">${pct(b.mdd)}</td></tr>`;
    }
    $("#bt_stats").innerHTML = html + "</tbody></table>";
    $("#bt_title").textContent = `${sym} BT  SMA ${fast}/${slow} vs B&H   ${res.trades} trades   ${(res.exposure * 100).toFixed(0)}% invested   ` +
      `0.1% cost/trade, next bar fills   out of sample from ${res.split}`;
    clear(btChart, btSeries);
    const b = btChart.addLineSeries({ color: GREY, lineWidth: 1, title: "B&H" });
    b.setData(res.bhEquity);
    const e = btChart.addLineSeries({ color: AMBER, lineWidth: 2, title: "RULE" });
    e.setData(res.equity);
    e.setMarkers([{ time: res.split, position: "aboveBar", color: DOWN, shape: "arrowDown", text: "OUT OF SAMPLE" }]);
    btSeries.push(b, e);
    btChart.timeScale().fitContent();
  }

  async function fred(id) {
    const m = await getJSON("data/macro.json");
    const s = m.series.find((x) => x.id === id);
    if (!s) throw new Error(m.series.length ? `FRED series on this site: ${m.series.map((x) => x.id).join(", ")}` :
      "No FRED data yet. Add a FRED_API_KEY repository secret (free at fred.stlouisfed.org).");
    showChart();
    clear(mainChart, mainSeries);
    const ln = mainChart.addLineSeries({ color: AMBER, lineWidth: 2 });
    ln.setData(s.points.map(([time, value]) => ({ time, value })));
    mainSeries.push(ln);
    mainChart.timeScale().fitContent();
    const last = s.points.at(-1);
    $("#chart_title").textContent = `FRED ${id}  ${s.name}   LAST ${fmt(last[1])}  ${last[0]}`;
  }

  // ---------- command line ----------
  async function run(text) {
    const toks = text.toUpperCase().replace("<GO>", "").split(/\s+/).filter((t) => t && t !== "US" && t !== "EQUITY");
    if (!toks.length) return;
    const [head, func, ...args] = toks;
    try {
      if (head === "HELP" || head === "?") { showDesc(HELP); $("#chart_title").textContent = "HELP"; status("HELP"); return; }
      if (head === "LIST") { showDesc(`<b class="k">TICKERS ON THIS SITE</b><br><br>${(index.watchlist || index.tickers).map(esc).join("  ")}<br><br>World markets rows can be charted too (GP and BT).<br><br>Edit watchlist.txt in the repo to change them.`); $("#chart_title").textContent = "LIST"; status("LIST"); return; }
      if (head === "WEI") { await loadWorld(true); status("World markets reloaded"); return; }
      if (head === "FRED") { await fred(func || "UNRATE"); status(`FRED ${func || "UNRATE"} loaded`); return; }
      if (func && !FUNCS.has(func)) throw new Error(`Unknown function ${func}. Type HELP.`);
      status(`Loading ${head} ${func || ""} ...`);
      if (!func) { await Promise.all([gp(head, "1Y"), news(head), bt(head, 50, 200)]); }
      else if (func === "GP") await gp(head, PERIODS[args[0]] ? args[0] : "1Y");
      else if (func === "DES") await des(head);
      else if (func === "N") await news(head);
      else if (func === "CF") await cf(head);
      else if (func === "BT") {
        const nums = args.map(Number).filter((x) => Number.isInteger(x) && x > 0);
        const fast = nums[0] || 50, slow = nums[1] || 200;
        if (fast >= slow) throw new Error("BT needs fast < slow, for example NVDA BT 20 100");
        await bt(head, fast, slow);
      }
      const t = cache[`data/tickers/${encodeURIComponent(head)}.json`];
      status(`${head} ${func || ""} loaded   data ${t ? ago(t.updated) : ""}   ${index.demo ? "DEMO DATA" : "Yahoo Finance, delayed"}`);
    } catch (e) {
      status(e.message, true);
    }
  }

  $("#cmdform").addEventListener("submit", (ev) => {
    ev.preventDefault();
    const v = $("#cmd").value.trim();
    $("#cmd").value = "";
    if (v) run(v);
  });
  document.addEventListener("keydown", (ev) => {
    if ((ev.key === "/" || ev.key === "Escape") && document.activeElement !== $("#cmd")) { ev.preventDefault(); $("#cmd").focus(); }
  });

  const tick = () => { $("#clock").textContent = new Date().toLocaleString("en-US", { weekday: "short", day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false }); };
  tick(); setInterval(tick, 1000);

  (async () => {
    try {
      index = await getJSON("data/index.json");
      await loadWorld();
      const first = new URLSearchParams(location.search).get("cmd") || (index.tickers.includes("NVDA") ? "NVDA" : index.tickers[0]);
      if (first) await run(first);
      setInterval(() => { delete cache["data/index.json"]; getJSON("data/index.json").then((x) => { index = x; }); loadWorld(true).catch(() => {}); }, 5 * 60000);
    } catch (e) {
      status(`No data yet (${e.message}). The data workflow has to run once before the site works.`, true);
    }
  })();
})();
