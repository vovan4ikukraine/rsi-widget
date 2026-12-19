const state = {
  symbols: [],
  filter: "unlabeled",
  before: 100,
  chart: null,
  authed: false,
};

const $ = (id) => document.getElementById(id);

async function api(path, options = {}) {
  const response = await fetch(path, {
    credentials: "same-origin",
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  const data = await response.json().catch(() => ({}));
  if (response.status === 401) {
    showLogin(data.detail || "Нужен вход");
    throw new Error("unauthorized");
  }
  if (!response.ok) {
    throw new Error(data.detail || "Ошибка запроса");
  }
  return data;
}

function showLogin(message) {
  state.authed = false;
  $("app").classList.add("hidden");
  $("login").classList.remove("hidden");
  $("login-error").textContent = message && message !== "unauthorized" ? message : "";
}

function showApp() {
  state.authed = true;
  $("login").classList.add("hidden");
  $("app").classList.remove("hidden");
}

function stamp(ts) {
  return new Date(ts * 1000).toISOString().replace("T", " ").slice(0, 16) + " UTC";
}

function tag(label) {
  if (!label) return "";
  return `<span class="tag ${label.toLowerCase()}">${label}</span>`;
}

async function boot() {
  try {
    const data = await api("/api/bootstrap");
    showApp();
    state.symbols = data.symbols;
    fillFilters(data.filters);
    fillSymbols(data.symbols);
    const resume = data.resume;
    if (!resume) {
      $("banner").textContent = "Нет локальных свечей. Сначала соберите датасет.";
      return;
    }
    $("symbol").value = resume.symbol;
    fillTimeframes(resume.symbol, resume.timeframe);
    $("filter").value = resume.filter || "unlabeled";
    state.filter = $("filter").value;
    await loadChart({ signal_ts: resume.signal_ts });
  } catch (error) {
    if (error.message !== "unauthorized") showLogin(error.message);
  }
}

function fillFilters(filters) {
  $("filter").innerHTML = "";
  const names = { all: "Все", unlabeled: "Неразмеченные", labeled: "Размеченные", Good: "Good", Bad: "Bad", Review: "Review", Skip: "Skip" };
  for (const filter of filters) {
    const option = document.createElement("option");
    option.value = filter;
    option.textContent = names[filter] || filter;
    $("filter").appendChild(option);
  }
}

function fillSymbols(symbols) {
  $("symbol").innerHTML = "";
  for (const item of symbols) {
    const option = document.createElement("option");
    option.value = item.symbol;
    option.textContent = item.symbol;
    $("symbol").appendChild(option);
  }
}

function fillTimeframes(symbol, selected) {
  const item = state.symbols.find((row) => row.symbol === symbol);
  $("timeframe").innerHTML = "";
  for (const timeframe of item ? item.timeframes : []) {
    const option = document.createElement("option");
    option.value = timeframe;
    option.textContent = timeframe;
    $("timeframe").appendChild(option);
  }
  if (selected) $("timeframe").value = selected;
}

async function loadChart({ signal_ts = null, timestamp = null, reveal = null, before = null } = {}) {
  if (before != null) state.before = before;
  const symbol = $("symbol").value;
  const timeframe = $("timeframe").value;
  const filter = $("filter").value;
  state.filter = filter;
  let chart;
  if (timestamp != null) {
    chart = await api("/api/jump", {
      method: "POST",
      body: JSON.stringify({ symbol, timeframe, timestamp, filter, before: state.before }),
    });
  } else {
    const useReveal = reveal == null ? Boolean(state.chart && state.chart.signal_ts === signal_ts && state.chart.revealed) : reveal;
    const params = new URLSearchParams({
      symbol,
      timeframe,
      signal_ts: String(signal_ts),
      reveal: useReveal ? "1" : "0",
      before: String(state.before),
      filter,
    });
    chart = await api(`/api/chart?${params}`);
  }
  state.chart = chart;
  render(chart);
  await renderList();
}

async function renderList() {
  const symbol = $("symbol").value;
  const timeframe = $("timeframe").value;
  const data = await api(`/api/candidates?symbol=${encodeURIComponent(symbol)}&timeframe=${encodeURIComponent(timeframe)}&filter=${encodeURIComponent(state.filter)}`);
  const list = $("list");
  list.innerHTML = "";
  for (const item of data.candidates) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "item" + (state.chart && item.signal_ts === state.chart.signal_ts ? " active" : "");
    const label = item.manual_label || item.preliminary_label || "—";
    button.innerHTML = `${stamp(item.signal_ts)} ${tag(label)}<small>${item.automatic ? "automatic" : "manual"}</small>`;
    button.addEventListener("click", () => loadChart({ signal_ts: item.signal_ts, reveal: false, before: 100 }));
    list.appendChild(button);
  }
  const stats = data.stats;
  $("progress").textContent = `Итог ${stats.labeled} из ${stats.automatic} · черновик ${stats.preliminary_only}`;
}

function render(chart) {
  $("banner").textContent = chart.blind
    ? "Показаны только свечи до сигнала. Сначала поставьте предварительную оценку."
    : "Открыты 40 свечей после сигнала. Можно сохранить итоговую оценку.";
  draw(chart);
  drawPanel(chart);
}

function makeChart(id, height) {
  const element = $(id);
  element.innerHTML = "";
  return LightweightCharts.createChart(element, {
    width: element.clientWidth || 900,
    height: element.clientHeight || height,
    layout: { background: { color: "#0c0f14" }, textColor: "#8b97a8" },
    grid: { vertLines: { color: "#1c2330" }, horzLines: { color: "#1c2330" } },
    rightPriceScale: { borderColor: "#2a3344" },
    timeScale: { borderColor: "#2a3344", timeVisible: true, secondsVisible: false },
    crosshair: { mode: LightweightCharts.CrosshairMode.Normal },
  });
}

function draw(chart) {
  const price = makeChart("price", 420);
  const rsi = makeChart("rsi", 140);
  const macd = makeChart("macd", 140);
  const stoch = makeChart("stoch", 140);
  const candles = price.addCandlestickSeries({
    upColor: "#3dd68c", downColor: "#ff5d73", borderVisible: false, wickUpColor: "#3dd68c", wickDownColor: "#ff5d73",
  });
  candles.setData(chart.candles);
  const volume = price.addHistogramSeries({ priceScaleId: "volume", priceFormat: { type: "volume" } });
  volume.setData(chart.candles.map((bar) => ({
    time: bar.time,
    value: bar.volume,
    color: bar.close >= bar.open ? "rgba(61,214,140,0.45)" : "rgba(255,93,115,0.45)",
  })));
  price.priceScale("volume").applyOptions({ scaleMargins: { top: 0.78, bottom: 0 } });
  addLine(price, chart.ema20, "#7aa2ff");
  addLine(price, chart.ema50, "#e6b450");
  addLine(price, chart.ema100, "#c084fc");
  addLine(price, chart.ema200, "#94a3b8");
  addLine(price, chart.bb_upper, "rgba(125, 211, 252, 0.7)");
  addLine(price, chart.bb_mid, "rgba(125, 211, 252, 0.35)");
  addLine(price, chart.bb_lower, "rgba(125, 211, 252, 0.7)");
  if (chart.levels.sl != null) candles.createPriceLine({ price: chart.levels.sl, color: "#ff5d73", title: "SL", lineWidth: 1 });
  if (chart.levels.tp_2_0 != null) candles.createPriceLine({ price: chart.levels.tp_2_0, color: "#3dd68c", title: "2R", lineWidth: 1 });
  candles.setMarkers((chart.markers || []).map((item) => ({
    time: item.time, position: "belowBar", color: "#e6b450", shape: "arrowUp", text: "RSI",
  })));
  addLine(rsi, chart.rsi6, "#e6b450");
  addLine(rsi, chart.rsi7, "#7aa2ff");
  addLine(rsi, chart.rsi14, "#c084fc");
  const hist = macd.addHistogramSeries({ priceFormat: { type: "price", precision: 4, minMove: 0.0001 } });
  hist.setData(chart.macd_hist || []);
  addLine(macd, chart.macd, "#7aa2ff");
  addLine(macd, chart.macd_signal, "#e6b450");
  addLine(stoch, chart.stoch_k, "#7aa2ff");
  addLine(stoch, chart.stoch_d, "#e6b450");
  for (const item of [price, rsi, macd, stoch]) item.timeScale().fitContent();
  sync(price, [rsi, macd, stoch]);
  price.subscribeClick((param) => {
    if (!param.time || param.time === chart.signal_ts) return;
    state.before = 100;
    loadChart({ timestamp: param.time });
  });
}

function addLine(chart, data, color) {
  if (!data || !data.length) return;
  const series = chart.addLineSeries({ color, lineWidth: 1, priceLineVisible: false, lastValueVisible: false });
  series.setData(data);
}

function sync(source, targets) {
  source.timeScale().subscribeVisibleLogicalRangeChange((range) => {
    if (!range) return;
    for (const target of targets) target.timeScale().setVisibleLogicalRange(range);
  });
}

function drawPanel(chart) {
  const panel = $("panel");
  const auto = chart.automatic;
  panel.innerHTML = "";
  const title = document.createElement("h2");
  title.textContent = chart.source === "automatic" ? "Автоматический сигнал" : "Ручная свеча";
  panel.appendChild(title);
  addText(panel, stamp(chart.signal_ts));
  addText(panel, `Вход ${chart.entry_price == null ? "—" : chart.entry_price}`);
  addText(panel, `ATR ${chart.atr_at_signal == null ? "—" : chart.atr_at_signal}`);
  addText(panel, `Предварительно: ${chart.preliminary_label || "нет"}`, true);
  addText(panel, `Итог: ${chart.manual_label || "нет"}`, true);
  addActions(panel, "Предварительная оценка", (label) => postLabel("/api/preliminary", label));
  if (!chart.revealed && chart.preliminary_label) {
    const open = document.createElement("button");
    open.className = "wide";
    open.type = "button";
    open.textContent = "Открыть 40 свечей";
    open.addEventListener("click", async () => {
      state.chart = await api("/api/reveal", { method: "POST", body: body({ before: state.before }) });
      render(state.chart);
      await renderList();
    });
    const wrap = document.createElement("div");
    wrap.className = "actions";
    wrap.appendChild(open);
    panel.appendChild(wrap);
    if (chart.preliminary_label === "Skip") {
      const skip = document.createElement("button");
      skip.type = "button";
      skip.className = "wide";
      skip.textContent = "Закрыть как Skip";
      skip.addEventListener("click", () => postLabel("/api/final", "Skip"));
      wrap.appendChild(skip);
    }
  }
  if (chart.revealed) {
    const box = document.createElement("div");
    box.className = "outcome";
    box.innerHTML = `<strong>Автоматический исход</strong><p>1.5R: ${auto ? auto.outcome_1_5 : "—"}</p><p>2R раньше стопа: ${auto ? auto.outcome_2_0 : "—"}</p><p>MFE ${fmt(auto && auto.mfe_r)} · MAE ${fmt(auto && auto.mae_r)}</p>`;
    panel.appendChild(box);
    addActions(panel, "Итоговая оценка", (label) => postLabel("/api/final", label));
  }
}

function addText(parent, text, muted) {
  const p = document.createElement("p");
  if (muted) p.className = "muted";
  p.textContent = text;
  parent.appendChild(p);
}

function addActions(parent, caption, onClick) {
  const title = document.createElement("p");
  title.className = "muted";
  title.textContent = caption;
  parent.appendChild(title);
  const wrap = document.createElement("div");
  wrap.className = "actions";
  for (const label of ["Good", "Bad", "Review", "Skip"]) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = label.toLowerCase();
    button.textContent = label;
    button.addEventListener("click", () => onClick(label));
    wrap.appendChild(button);
  }
  parent.appendChild(wrap);
}

function fmt(value) {
  return value == null ? "—" : Number(value).toFixed(2);
}

function body(extra = {}) {
  return JSON.stringify({
    symbol: $("symbol").value,
    timeframe: $("timeframe").value,
    signal_ts: state.chart.signal_ts,
    filter: state.filter,
    ...extra,
  });
}

async function postLabel(path, label) {
  try {
    state.chart = await api(path, { method: "POST", body: body({ label, before: state.before }) });
    render(state.chart);
    await renderList();
  } catch (error) {
    $("banner").textContent = error.message;
  }
}

$("login-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const response = await fetch("/api/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ password: $("password").value }),
  });
  if (!response.ok) {
    $("login-error").textContent = "Неверный пароль";
    return;
  }
  state.before = 100;
  await boot();
});

$("symbol").addEventListener("change", async () => {
  fillTimeframes($("symbol").value);
  state.before = 100;
  const data = await api(`/api/candidates?symbol=${encodeURIComponent($("symbol").value)}&timeframe=${encodeURIComponent($("timeframe").value)}&filter=${encodeURIComponent(state.filter)}`);
  if (data.candidates.length) await loadChart({ signal_ts: data.candidates[0].signal_ts, reveal: false, before: 100 });
});

$("timeframe").addEventListener("change", async () => {
  state.before = 100;
  const data = await api(`/api/candidates?symbol=${encodeURIComponent($("symbol").value)}&timeframe=${encodeURIComponent($("timeframe").value)}&filter=unlabeled`);
  const rows = data.candidates.length ? data.candidates : (await api(`/api/candidates?symbol=${encodeURIComponent($("symbol").value)}&timeframe=${encodeURIComponent($("timeframe").value)}&filter=all`)).candidates;
  if (rows.length) await loadChart({ signal_ts: rows[0].signal_ts, reveal: false, before: 100 });
});

$("filter").addEventListener("change", () => renderList().then(async () => {
  const data = await api(`/api/candidates?symbol=${encodeURIComponent($("symbol").value)}&timeframe=${encodeURIComponent($("timeframe").value)}&filter=${encodeURIComponent($("filter").value)}`);
  state.filter = $("filter").value;
  if (data.candidates.length) await loadChart({ signal_ts: data.candidates[0].signal_ts, reveal: false });
}));

$("prev").addEventListener("click", () => state.chart && state.chart.nav.prev_ts && loadChart({ signal_ts: state.chart.nav.prev_ts, reveal: false, before: 100 }));
$("next").addEventListener("click", () => state.chart && state.chart.nav.next_ts && loadChart({ signal_ts: state.chart.nav.next_ts, reveal: false, before: 100 }));
$("more").addEventListener("click", () => state.chart && loadChart({ signal_ts: state.chart.signal_ts, reveal: state.chart.revealed, before: state.before + 400 }));
$("jump-btn").addEventListener("click", () => {
  const value = $("jump").value;
  if (!value) return;
  const timestamp = Math.floor(new Date(value + "Z").getTime() / 1000);
  state.before = 100;
  loadChart({ timestamp });
});
$("logout").addEventListener("click", async () => {
  await api("/api/logout", { method: "POST", body: "{}" });
  showLogin("");
});

document.addEventListener("keydown", (event) => {
  if (!state.authed || event.target.matches("input, select")) return;
  if (event.key === "ArrowLeft") $("prev").click();
  if (event.key === "ArrowRight") $("next").click();
});

boot();
