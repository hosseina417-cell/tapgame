/* رابط کاربری اپ. اسکن تا وقتی برنامه باز است (یا پایش پس‌زمینه روشن است) انجام می‌شود. */
(function () {
  "use strict";
  var C = window.Core, N = window.Native;
  var DISCLAIMER = "هشدار ریسک: این برنامه فقط ابزار تحلیل و آموزش است و توصیه مالی نیست. سود تضمین نمی‌شود و ممکن است تمام سرمایه خود را از دست بدهید. هیچ معامله‌ای به‌صورت خودکار انجام نمی‌شود.";

  /* ---------- پل شبکه ---------- */
  var waiting = {}, seq = 0;
  window.onHttp = function (id, status, body, retryAfter) {
    var w = waiting[id];
    if (w) { delete waiting[id]; clearTimeout(w.timer); w.done({ status: status, body: body, retryAfter: retryAfter }); }
  };
  function transport(url, apiKey) {
    return new Promise(function (done) {
      var id = "r" + (++seq);
      waiting[id] = { done: done, timer: setTimeout(function () { window.onHttp(id, -1, "timeout", ""); }, 45000) };
      N.httpGet(id, url, apiKey);
    });
  }
  var sleepers = {};
  window.onWake = function (id) { var f = sleepers[id]; delete sleepers[id]; if (f) f(); };
  function nativeSleep(ms) {
    return new Promise(function (done) { var id = "s" + (++seq); sleepers[id] = done; N.sleep(id, Math.ceil(ms)); });
  }
  var get = C.createClient(transport, { sleep: nativeSleep });
  var LOSS_NOTE = "در سنجش تاریخی ۲۰ ارز اصلی، این قوانین در دوره ۲۰۲۴ تا ۲۰۲۶ پس از کارمزد زیان‌ده بودند. سیگنال‌ها را توصیه خرید ندانید.";

  /* ---------- ذخیره‌سازی ---------- */
  function load(key, fallback) {
    try { var v = JSON.parse(localStorage.getItem(key)); return v === null ? fallback : v; } catch (e) { return fallback; }
  }
  function store(key, value) {
    try { localStorage.setItem(key, JSON.stringify(value)); } catch (e) { setStatus("فضای ذخیره‌سازی پر است"); }
  }
  function clone(o) { return JSON.parse(JSON.stringify(o)); }
  function merge(base, extra) {
    Object.keys(extra || {}).forEach(function (k) {
      if (!(k in base)) return;
      if (base[k] && typeof base[k] === "object" && !Array.isArray(base[k])) merge(base[k], extra[k]);
      else base[k] = extra[k];
    });
    return base;
  }
  function loadConfig() {
    try { return C.validate(merge(clone(window.DEFAULT_CONFIG), load("config", {}))); }
    catch (e) { return clone(window.DEFAULT_CONFIG); }
  }
  var cfg = loadConfig();
  var secrets = load("secrets", {});
  var journal = load("journal", []);
  // فهرست پیش‌فرض نسخه قبل (۲۰ ارز) با فهرست بزرگ‌تر جایگزین می‌شود
  if (cfg.symbols.join(",") === window.DEFAULT_CONFIG.symbols.slice(0, 20).join(",")) {
    cfg.symbols = window.DEFAULT_CONFIG.symbols.slice();
  }
  var helper = load("assistant", { alerts: [], trades: [] });
  var paperState = load("paper", {});
  var pumpList = load("pumps", []), pumpSeen = load("pumpSeen", {});
  var snapshot = load("snapshot", null);
  var result = null, busy = false, auto = load("auto", true), nextScan = 0, tab = "signals", generation = 0;
  var fundCache = { time: 0, key: "", data: {} };

  /* ---------- کمکی‌ها ---------- */
  function $(id) { return document.getElementById(id); }
  function esc(s) {
    return String(s).replace(/[&<>"']/g, function (c) { return "&#" + c.charCodeAt(0) + ";"; });
  }
  function price(v) {
    if (v === null || v === undefined) return "-";
    if (v >= 1000) return v.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    if (v >= 1) return v.toFixed(4);
    return v.toFixed(v < 0.001 ? 8 : 6);
  }
  function ltr(s) { return '<span class="ltr">' + esc(s) + "</span>"; }
  function stamp(t) { return new Date(t * 1000).toISOString().slice(0, 16).replace("T", " ") + " UTC"; }
  function sideName(s) { return s === "BUY" ? "خرید" : "فروش"; }
  function cls(s) { return s === "BUY" ? "buy" : s === "SELL" ? "sell" : ""; }
  function setStatus(t) { $("status").textContent = t; }
  function el(html) { var d = document.createElement("div"); d.innerHTML = html; return d.firstElementChild; }

  function message(s) {
    return sideName(s.side) + " " + s.symbol + " | امتیاز " + s.score + " | " + s.timeframe +
      "\nورود " + price(s.entry) + "\nحد ضرر " + price(s.stop_loss) + "\nحد سود " + price(s.take_profit) +
      "\nریسک به ریوارد 1:" + s.risk_reward.toFixed(2) + "\nمنبع " + s.source + " | " + stamp(s.candle_close_time) +
      "\nدلایل: " + s.reasons.join("، ") + (s.warnings.length ? "\nهشدارها: " + s.warnings.join("، ") : "") +
      "\n\n" + DISCLAIMER;
  }
  function csv(limit) {
    var cols = ["id", "symbol", "side", "score", "timeframe", "source", "candle_close_time", "entry", "stop_loss",
      "take_profit", "risk_reward", "quantity", "taken", "status", "exit_price", "result_percent", "reasons", "warnings"];
    function cell(v) {
      if (v === null || v === undefined) return "";
      if (Array.isArray(v)) v = v.join(" | ");
      v = String(v);
      return /[",\n]/.test(v) ? '"' + v.replace(/"/g, '""') + '"' : v;
    }
    return "\ufeff" + cols.join(",") + "\n" + journal.slice(-limit).map(function (s) {
      return cols.map(function (k) { return cell(k === "candle_close_time" ? stamp(s[k]) : s[k]); }).join(",");
    }).join("\n");
  }

  /* ---------- اسکن ---------- */
  function fundamentals(conf) {
    var key = conf.symbols.join(",");
    if (!conf.fundamentals.enabled) return Promise.resolve([{}, null]);
    if (fundCache.key === key && Date.now() - fundCache.time < conf.fundamentals.cache_seconds * 1000)
      return Promise.resolve([fundCache.data, null]);
    return C.fetchFundamentals(get, conf, secrets.coingecko).then(function (data) {
      fundCache = { time: Date.now(), key: key, data: data };
      return [data, null];
    }).catch(function (e) { return [{}, "داده بنیادی در دسترس نیست: " + e.message]; });
  }
  function scan() {
    if (busy) return;
    busy = true;
    var conf = cfg, gen = generation, rows = [], errors = {}, candleMap = {}, done = 0;
    var queue = conf.symbols.slice(), forming = {}, pumps = [], prices = {};
    setStatus("در حال اسکن...");
    var btc = conf.filters.btc_regime.enabled ?
      C.fetchTrend(get, conf, "BTC", "btc_regime").catch(function () { return null; }) : Promise.resolve(null);
    Promise.all([fundamentals(conf), btc]).then(function (pre) {
      var f = pre[0];
      function worker() {
        var symbol = queue.shift();
        if (!symbol || gen !== generation) return Promise.resolve();
        return C.scanSymbol(get, conf, symbol, f[0][symbol], pre[1]).then(function (r) {
          candleMap[symbol] = r.candles;
          if (r.forming) forming[symbol] = r.forming;
          prices[symbol] = (r.forming || r.candles[r.candles.length - 1])[4];
          rows.push(r.row);
          if (!conf.pump.enabled) return null;
          return C.scanPump(get, conf, symbol).then(function (e) { if (e) pumps.push(e); }, function () {});
        }).catch(function (e) { errors[symbol] = e.message; }).then(function () {
          done++;
          setStatus("در حال اسکن " + done + " از " + conf.symbols.length);
          return worker();
        });
      }
      var workers = [];
      for (var i = 0; i < conf.max_workers; i++) workers.push(worker());
      return Promise.all(workers).then(function () {
        if (gen !== generation) return; // تنظیمات در حین اسکن عوض شده
        function rank(r) { return r.signal ? (r.signal.stale ? 1 : 2) : 0; }
        rows.sort(function (a, b) { return (rank(b) - rank(a)) || (b.score - a.score); });
        finish(conf, { time: Math.floor(Date.now() / 1000), rows: rows, errors: errors,
          signals: rows.filter(function (r) { return r.signal; }).map(function (r) { return r.signal; }),
          fundError: f[1] }, candleMap, forming);
        extras(conf, prices, pumps);
      });
    }).then(function () { return null; }, function (e) { return e; }).then(function (error) {
      busy = false;
      if (gen === generation) nextScan = Date.now() + conf.scan_interval_seconds * 1000;
      if (error) { setStatus("خطا: " + error.message); console.error(error); } else tick();
    });
  }
  function openTaken() {
    var map = {};
    journal.forEach(function (s) { if (s.taken && s.status === "open") map[s.id] = s; });
    return map;
  }
  function finish(conf, res, candleMap, forming) {
    result = res;
    result.candles = candleMap;
    var taken = openTaken(), risk = 0, notional = 0;
    Object.keys(taken).forEach(function (id) { risk += taken[id].max_loss || 0; notional += taken[id].notional || 0; });
    res.signals.forEach(function (s) {
      var t = taken[s.id];
      if (t) { s.quantity = t.quantity; s.notional = t.notional; s.max_loss = t.max_loss; }
    });
    C.allocate(res.signals.filter(function (s) { return !taken[s.id]; }),
      risk / conf.risk.capital * 100, notional, conf.risk);
    var known = {};
    journal.forEach(function (s) { known[s.id] = true; });
    var fresh = res.signals.filter(function (s) { return !s.stale && !known[s.id]; });
    fresh.forEach(function (s) {
      journal.push(Object.assign({ status: "open", exit_price: null, result_percent: null, taken: false }, s));
    });
    journal = journal.slice(-2000);
    var closed = [];
    journal.forEach(function (s) {
      var candles = candleMap[s.symbol];
      if (s.status === "open" && candles && s.timeframe === conf.timeframe) {
        C.resolve(s, candles, conf.backtest.max_holding_bars, forming[s.symbol],
          conf.backtest.fee_percent + conf.backtest.slippage_percent);
        if (s.status !== "open") closed.push(s);
      }
    });
    store("journal", journal);
    var log = load("scanlog", []);
    log.push({ time: res.time, timeframe: conf.timeframe, signals: res.signals.map(function (s) { return s.id; }),
      errors: Object.keys(res.errors) });
    store("scanlog", log.slice(-200));
    alertUser(fresh, closed);
    var ok = res.rows.length;
    N.serviceStatus("آخرین اسکن " + new Date().toTimeString().slice(0, 5) + (ok ?
      " | " + res.signals.filter(function (s) { return !s.stale; }).length + " سیگنال فعال" : " | دریافت داده ناموفق"));
    // تنظیمات و بک‌تست بازسازی نمی‌شوند تا ورودی کاربر پاک نشود
    if (tab === "signals" || tab === "market" || tab === "journal") show(tab, true);
  }
  var STATUS = { open: "باز", tp: "حد سود", sl: "حد ضرر", expired: "منقضی" };
  function percent(v) { return v === null || v === undefined ? "?" : (v > 0 ? "+" : "") + v + "%"; }
  function alertUser(fresh, closed) {
    if (!fresh.length && !closed.length) return;
    function closedLine(s) {
      return s.symbol + ": " + STATUS[s.status] + " " + percent(s.result_percent) + (s.taken ? " (وارد شده بودید)" : "");
    }
    if (fresh.length) N.notifyUser("سیگنال جدید (آموزشی)", fresh.slice(0, 5).map(function (s) {
      return sideName(s.side) + " " + s.symbol + " (" + s.score + ")";
    }).join("، "));
    if (closed.length) N.notifyUser("سیگنال بسته شد", closed.slice(0, 5).map(closedLine).join("، "));
    sendTelegram(fresh.slice(0, 5).map(message).concat(closed.slice(0, 5).map(closedLine)).join("\n\n"));
  }
  function sendTelegram(text) {
    if (!secrets.telegramToken || !secrets.telegramChat) return;
    transport("https://api.telegram.org/bot" + encodeURIComponent(secrets.telegramToken).replace(/%3A/g, ":") +
      "/sendMessage?chat_id=" + encodeURIComponent(secrets.telegramChat) + "&text=" + encodeURIComponent(text.slice(0, 3500)), "")
      .then(function (r) { if (r.status !== 200) setStatus("ارسال تلگرام ناموفق بود"); });
  }

  /* ---------- پامپ، هشدار قیمت، معامله کاغذی ---------- */
  var lastPrices = {};
  function pumpLine(e) {
    return (e.kind === "PUMP" ? "پامپ " : "دامپ ") + e.symbol + ": " + percent(e.change_percent) + " در " + e.minutes +
      " دقیقه، حجم " + e.volume_ratio + " برابر | قیمت " + price(e.price);
  }
  function paperNow() {
    return C.paperReport(journal, lastPrices.BTC, paperState.start, cfg.risk.risk_per_trade_percent,
      Math.floor(Date.now() / 1000));
  }
  function paperText(r) {
    function part(name, x) {
      return name + ": " + x.trades + " معامله بسته، برد " + x.win_rate + "%، میانگین R " + x.avg_r +
        "، بازده فرضی " + percent(x.return_percent);
    }
    return ["گزارش معامله کاغذی (روز " + r.days + "، " + r.open + " باز)", part("۷ روز اخیر", r.week), part("از آغاز", r.all)]
      .concat(r.btc_percent === null ? [] : ["نگه‌داشتن بیت‌کوین در همین مدت: " + percent(r.btc_percent)])
      .concat(r.all.trades < 30 ? ["کمتر از ۳۰ معامله؛ هنوز برای قضاوت کافی نیست."] : []).join("\n");
  }
  function lossLimit() {
    var now = Math.floor(Date.now() / 1000), pnl = C.monthPnl(helper.trades, now);
    return { pnl: pnl, hit: pnl <= -cfg.risk.capital * cfg.assistant.monthly_loss_limit_percent / 100 };
  }
  function extras(conf, prices, pumps) {
    var now = Math.floor(Date.now() / 1000), texts = [];
    lastPrices = prices;
    var fresh = C.freshEvents(pumps, pumpSeen, now, conf.pump.cooldown_hours);
    store("pumpSeen", pumpSeen);
    if (fresh.length) {
      pumpList = fresh.map(function (e) { return Object.assign({ seen: now }, e); }).concat(pumpList).slice(0, 50);
      store("pumps", pumpList);
      var body = fresh.slice(0, 8).map(pumpLine).join("\n");
      N.notifyUser("پامپ/دامپ (توصیه خرید نیست)", body);
      texts.push(body + "\nدنبال کردن پامپ معمولا زیان‌ده است.");
    }
    var hit = C.checkAlerts(helper.alerts, prices);
    if (hit.length) {
      store("assistant", helper);
      var lines = hit.map(function (a) {
        return a.symbol + (a.direction === "above" ? " بالای " : " زیر ") + price(a.price) +
          " شد (اکنون " + price(a.current) + ")";
      }).join("\n");
      N.notifyUser("هشدار قیمت", lines);
      texts.push("هشدار قیمت:\n" + lines);
    }
    if (prices.BTC && !paperState.start) {
      paperState = { start: { time: now, btc: prices.BTC }, report: now };
      store("paper", paperState);
    }
    if (paperState.report && now - paperState.report >= 7 * 86400) {
      paperState.report = now;
      store("paper", paperState);
      N.notifyUser("گزارش هفتگی", "گزارش معامله کاغذی آماده است (بخش ابزار)");
      texts.push(paperText(paperNow()));
    }
    if (texts.length) sendTelegram(texts.join("\n\n"));
    if (tab === "tools" && !editing() && !dirty()) show(tab, true);
  }
  function editing() { return /INPUT|SELECT|TEXTAREA/.test((document.activeElement || {}).tagName || ""); }
  function dirty() {
    return Array.prototype.some.call($("page").querySelectorAll("input"), function (i) { return i.value !== ""; });
  }

  /* ---------- صفحه ابزار ---------- */
  function number(node, id) {
    var v = Number(node.querySelector(id).value);
    if (!(v > 0)) throw new Error("عدد مثبت وارد کنید");
    return v;
  }
  function symbolOf(node, id) {
    var s = node.querySelector(id).value.trim().toUpperCase();
    if (cfg.symbols.indexOf(s) < 0) throw new Error("این ارز در فهرست اسکن نیست");
    return s;
  }
  function field(id, label, type) {
    return "<label>" + label + '</label><input id="' + id + '" dir="ltr"' + (type === "text" ? "" : ' type="number" step="any"') + ">";
  }
  function cost() { return cfg.backtest.fee_percent + cfg.backtest.slippage_percent; }
  function toolsPage(box) {
    var limit = lossLimit();
    var node = el('<div><div id="msg" class="warn"></div>' +
      "<h3>پامپ و دامپ</h3>" + (cfg.pump.enabled ? "" : '<div class="warn">خاموش است (تنظیمات)</div>') +
      '<div class="muted">فقط هشدار؛ خرید در پامپ معمولا زیان‌ده بوده. بررسی در هر اسکن انجام می‌شود.</div>' +
      (pumpList.slice(0, 10).map(function (e) {
        return '<div class="card ' + (e.kind === "PUMP" ? "buy" : "sell") + '">' + esc(pumpLine(e)) +
          '<div class="muted">' + ltr(stamp(e.seen)) + "</div></div>";
      }).join("") || '<div class="muted">هنوز رویدادی دیده نشده.</div>') +
      "<h3>گزارش معامله کاغذی</h3><div class=\"card\">" + esc(paperText(paperNow())).replace(/\n/g, "<br>") + "</div>" +
      '<h3>استراتژی‌های کند</h3><div class="muted">وضعیت امروز روی کندل روزانه؛ توصیه نیست. بازبینی هفتگی کافی است.</div>' +
      '<div id="snap"></div><div class="row"><button id="snap-run">محاسبه</button></div>' +
      "<h3>محاسبه حجم معامله</h3>" + field("z-entry", "قیمت ورود") + field("z-stop", "حد ضرر") +
      field("z-take", "حد سود (اختیاری)") + '<div class="row" style="margin-top:8px"><button id="z-run">محاسبه</button></div><div id="z-out"></div>' +
      "<h3>هشدار قیمت</h3>" + field("a-symbol", "ارز", "text") + field("a-price", "قیمت") +
      '<div class="row" style="margin-top:8px"><button id="a-above">وقتی بالاتر رفت</button><button id="a-below">وقتی پایین‌تر رفت</button></div><div id="alerts"></div>' +
      "<h3>معاملات من (ثبت دستی)</h3><div class=\"muted\">سود/زیان این ماه: " + ltr(limit.pnl.toFixed(2) + " $") + "</div>" +
      (limit.hit ? '<div class="bad">به حد ضرر ماهانه رسیدید؛ معامله جدید نگیرید.</div>' : "") +
      field("t-symbol", "ارز", "text") + field("t-price", "قیمت ورود") + field("t-qty", "مقدار") +
      '<div class="row" style="margin-top:8px"><button id="t-buy">ثبت خرید</button><button id="t-short">ثبت فروش استقراضی</button></div><div id="trades"></div></div>');
    function q(s) { return node.querySelector(s); }
    function guard(fn) {
      return function () { try { fn(); } catch (e) { q("#msg").textContent = "خطا: " + e.message; q("#msg").scrollIntoView(); } };
    }
    function saved() { store("assistant", helper); show("tools", true); }
    function showSnapshot() {
      if (!snapshot) return;
      var s = snapshot.data;
      q("#snap").innerHTML = '<div class="card"><b>' + (s.btc_on === true ? "بیت‌کوین بالای میانگین ۲۰۰روزه (روند مثبت)" :
        s.btc_on === false ? "بیت‌کوین زیر میانگین ۲۰۰روزه (نقد بمانید)" : "داده بیت‌کوین کافی نیست") + "</b><br>" +
        "بالای میانگین خود (" + s.above.length + " از " + (s.above.length + s.below.length) + "): " + ltr(s.above.join(", ") || "-") +
        "<br>قوی‌ترین‌های ۳۰ روز: " + ltr(s.momentum.map(function (m) { return m.symbol + " " + percent(m.gain_percent); }).join(", ") || "-") +
        '<div class="muted">' + ltr(stamp(snapshot.time)) + "</div></div>";
    }
    showSnapshot();
    q("#snap-run").onclick = function () {
      var button = this, queue = cfg.symbols.slice(), daily = {}, done = 0, conf = cfg;
      button.disabled = true;
      function worker() {
        var symbol = queue.shift();
        if (!symbol) return Promise.resolve();
        return C.fetchCandles(get, Object.assign({}, conf, { timeframe: "1d" }), symbol, 201)
          .then(function (r) { daily[symbol] = r.candles; }, function () {})
          .then(function () { button.textContent = (++done) + " از " + conf.symbols.length; return worker(); });
      }
      var workers = [];
      for (var i = 0; i < conf.max_workers; i++) workers.push(worker());
      Promise.all(workers).then(function () {
        if (Object.keys(daily).length) {
          snapshot = { time: Math.floor(Date.now() / 1000), data: C.snapshot(daily) };
          store("snapshot", snapshot);
          showSnapshot();
        } else q("#snap").textContent = "داده‌ای دریافت نشد";
        button.disabled = false;
        button.textContent = "محاسبه";
      });
    };
    q("#z-run").onclick = guard(function () {
      var out = C.sizing(number(node, "#z-entry"), number(node, "#z-stop"), cfg.risk.capital,
        cfg.risk.risk_per_trade_percent, cost(), Number(q("#z-take").value) || null);
      q("#z-out").innerHTML = '<div class="card">مقدار: ' + ltr(price(out.quantity)) + "<br>ارزش: " + ltr("$" + out.notional.toFixed(2)) +
        "<br>حداکثر ضرر: " + ltr("$" + out.max_loss.toFixed(2)) +
        (out.risk_reward === null ? "" : "<br>ریسک به ریوارد پس از کارمزد: " + ltr("1:" + out.risk_reward)) + "</div>";
    });
    [["#a-above", "above"], ["#a-below", "below"]].forEach(function (x) {
      q(x[0]).onclick = guard(function () {
        helper.alerts.push({ symbol: symbolOf(node, "#a-symbol"), direction: x[1], price: number(node, "#a-price") });
        saved();
      });
    });
    [["#t-buy", "BUY"], ["#t-short", "SELL"]].forEach(function (x) {
      q(x[0]).onclick = guard(function () {
        var id = helper.trades.reduce(function (m, t) { return Math.max(m, t.id); }, 0) + 1;
        var symbol = q("#t-symbol").value.trim().toUpperCase();
        if (!/^[A-Z0-9]+$/.test(symbol)) throw new Error("نماد نامعتبر");
        helper.trades.push({ id: id, symbol: symbol, side: x[1], entry: number(node, "#t-price"),
          quantity: number(node, "#t-qty"), opened: Math.floor(Date.now() / 1000), closed: null, exit: null, pnl: null });
        saved();
      });
    });
    helper.alerts.forEach(function (a, i) {
      var row = el('<div class="card">' + ltr(a.symbol + (a.direction === "above" ? " ≥ " : " ≤ ") + a.price) +
        (a.done ? " (فعال شد)" : "") + "<button>حذف</button></div>");
      row.querySelector("button").onclick = function () { helper.alerts.splice(i, 1); saved(); };
      q("#alerts").appendChild(row);
    });
    helper.trades.slice(-30).reverse().forEach(function (t) {
      var row = el('<div class="card ' + cls(t.side) + '">' + sideName(t.side) + " " + esc(t.symbol) + " | ورود " +
        ltr(price(t.entry)) + " × " + ltr(String(t.quantity)) +
        (t.closed ? ' | <span class="' + (t.pnl > 0 ? "good" : "bad") + '">' + ltr(t.pnl.toFixed(2) + " $") + "</span>" :
          '<input dir="ltr" type="number" step="any" placeholder="قیمت خروج" value="">' +
          '<div class="row"><button class="close">بستن</button></div>') + "</div>");
      var button = row.querySelector(".close");
      if (button) button.onclick = guard(function () {
        var exit = Number(row.querySelector("input").value);
        if (!(exit > 0)) throw new Error("قیمت خروج را وارد کنید");
        t.closed = Math.floor(Date.now() / 1000); t.exit = exit;
        t.pnl = Math.round(C.tradePnl(t, exit, cost()) * 100) / 100;
        saved();
      });
      q("#trades").appendChild(row);
    });
    box.appendChild(node);
  }

  function tick() {
    if (busy) return;
    if (auto && Date.now() >= nextScan) { scan(); return; }
    if (result) {
      var t = new Date(result.time * 1000).toTimeString().slice(0, 8);
      setStatus("آخرین اسکن " + t + " | " + (auto ? "بعدی تا " + Math.max(0, Math.ceil((nextScan - Date.now()) / 1000)) +
        " ثانیه" : "اسکن خودکار متوقف است"));
    }
  }

  /* ---------- نمودار ---------- */
  function chart(s, candles) {
    if (!candles) return "";
    var data = candles.slice(-60), W = 360, H = 190;
    var lo = Math.min.apply(null, data.map(function (c) { return c[3]; }).concat([s.stop_loss, s.take_profit]));
    var hi = Math.max.apply(null, data.map(function (c) { return c[2]; }).concat([s.stop_loss, s.take_profit]));
    function y(v) { return (H - 8 - (v - lo) / (hi - lo || 1) * (H - 16)).toFixed(1); }
    var step = W / data.length, out = '<svg viewBox="0 0 ' + W + " " + H + '" preserveAspectRatio="none">';
    data.forEach(function (c, i) {
      var x = (i * step + step / 2).toFixed(1), color = c[4] >= c[1] ? "#22c55e" : "#ef4444";
      var top = +y(Math.max(c[1], c[4])), bottom = Math.max(+y(Math.min(c[1], c[4])), top + 1);
      out += '<path stroke="' + color + '" d="M' + x + " " + y(c[2]) + "V" + y(c[3]) + '"/><path stroke="' + color +
        '" stroke-width="' + (step * 0.65).toFixed(1) + '" d="M' + x + " " + top + "V" + bottom + '"/>';
    });
    [[s.entry, "#e6edf3"], [s.stop_loss, "#ef4444"], [s.take_profit, "#22c55e"]].forEach(function (l) {
      out += '<path stroke="' + l[1] + '" stroke-dasharray="5 4" d="M0 ' + y(l[0]) + "H" + W + '"/>';
    });
    return out + '</svg><div class="muted">خط‌چین: سفید ورود، قرمز حد ضرر، سبز حد سود</div>';
  }

  /* ---------- صفحه‌ها ---------- */
  function openModal(node) { $("modal-body").innerHTML = ""; $("modal-body").appendChild(node); $("modal").hidden = false; $("modal-body").scrollTop = 0; }
  function closeModal() {
    if ($("modal").hidden) return false;
    $("modal").hidden = true;
    store("seenDisclaimer", true);
    return true;
  }
  function levelsGrid(s) {
    return '<div class="grid"><div><small>ورود</small><b>' + price(s.entry) + '</b></div>' +
      '<div><small>حد ضرر</small><b class="bad">' + price(s.stop_loss) + '</b></div>' +
      '<div><small>حد سود</small><b class="good">' + price(s.take_profit) + "</b></div></div>";
  }
  function signalCard(s) {
    var card = el('<div class="card ' + cls(s.side) + '"><div class="title"><span><span class="side">' + sideName(s.side) +
      "</span> " + esc(s.symbol) + "</span><span>" + ltr(s.score + "/100") + '</span></div><div class="score"><i style="width:' +
      s.score + '%"></i></div>' + levelsGrid(s) + '<div class="muted">ریسک به ریوارد ' + ltr("1:" + s.risk_reward.toFixed(2)) +
      " | " + esc(s.reasons.map(function (r) { return r.split(" (+")[0]; }).join("، ")) + "</div>" +
      (s.current_price ? '<div class="muted">قیمت فعلی ' + ltr(price(s.current_price)) + "</div>" : "") +
      (s.stale ? '<div class="bad">✗ از دست رفته؛ وارد نشوید: ' + esc(s.stale) + "</div>" : "") +
      (s.quantity === 0 && !s.stale ? '<div class="warn">سقف ریسک کل پر است</div>' : "") + "</div>");
    card.onclick = function () { showSignal(s); };
    return card;
  }
  function showSignal(s) {
    function list(a) { return "<ul>" + a.map(function (r) { return "<li>" + esc(r) + "</li>"; }).join("") + "</ul>"; }
    var node = el('<div class="' + cls(s.side) + '"><div class="title"><span><span class="side">' + sideName(s.side) + "</span> " +
      esc(s.symbol) + "</span><span>" + ltr(s.score + "/100") + '</span></div><div class="muted">' + ltr(s.timeframe) + " | " + ltr(s.source) +
      " | " + ltr(stamp(s.candle_close_time)) + "</div>" + levelsGrid(s) +
      chart(s, result && s.timeframe === cfg.timeframe && result.candles[s.symbol]) +
      "<div>ریسک به ریوارد: " + ltr("1:" + s.risk_reward.toFixed(2)) + "<br>فاصله حد ضرر: " + ltr(s.stop_percent + "%") +
      " | حد سود: " + ltr(s.take_percent + "%") + "<br>حجم پیشنهادی: " + ltr(price(s.quantity) + " " + s.symbol) +
      "<br>ارزش: " + ltr("$" + s.notional.toFixed(2)) + " | حداکثر ضرر تقریبی: " + ltr("$" + s.max_loss.toFixed(2)) + "</div>" +
      "<h3>دلایل سیگنال</h3>" + list(s.reasons) + (s.warnings.length ? "<h3>هشدارها</h3>" + list(s.warnings) : "") +
      (s.side === "SELL" ? '<div class="warn">در بازار اسپات، «فروش» یعنی خروج از دارایی؛ فروش استقراضی ریسک بسیار بیشتری دارد.</div>' : "") +
      (s.current_price ? "<div>قیمت در آخرین اسکن: " + ltr(price(s.current_price)) + "</div>" : "") +
      (s.stale ? '<div class="bad">از دست رفته؛ وارد نشوید: ' + esc(s.stale) + "</div>" : "") +
      '<div class="row" style="margin-top:10px"><button id="taken" class="primary" hidden></button></div>' +
      '<div class="row"><button id="copy">کپی</button><button id="share">اشتراک‌گذاری</button></div></div>');
    var entry = journal.filter(function (x) { return x.id === s.id; })[0];
    var button = node.querySelector("#taken");
    if (entry && entry.status === "open") {
      button.hidden = false;
      var label = function () { button.textContent = entry.taken ? "لغو «وارد شده‌ام»" : "وارد این معامله شده‌ام"; };
      label();
      button.onclick = function () {
        entry.taken = !entry.taken;
        store("journal", journal);
        label();
        if (tab === "journal") show(tab, true);
      };
    }
    node.querySelector("#copy").onclick = function () { N.copy(message(s)); this.textContent = "کپی شد"; };
    node.querySelector("#share").onclick = function () { N.share(message(s)); };
    openModal(node);
  }

  /* کندل‌های تاریخی؛ null یعنی در دسترس نبود (فیلتر مربوط اعمال نمی‌شود) */
  function history(conf, symbol, timeframe) {
    return C.fetchCandles(get, Object.assign({}, conf, { timeframe: timeframe }), symbol, conf.backtest.bars)
      .then(function (r) { return r.candles; }, function () { return null; });
  }
  function groupTest(button, out) {
    var conf = cfg, higher = C.HIGHER[conf.timeframe], trades = [], queue = conf.symbols.slice(), failed = [];
    button.disabled = true;
    history(conf, "BTC", higher || conf.timeframe).then(function (btc) {
      function next() {
        var symbol = queue.shift();
        if (!symbol) return Promise.resolve();
        out.textContent = "در حال سنجش " + symbol + " (" + (conf.symbols.length - queue.length) + " از " + conf.symbols.length + ")";
        return C.fetchCandles(get, conf, symbol, conf.backtest.bars).then(function (d) {
          return (higher ? history(conf, symbol, higher) : Promise.resolve(null)).then(function (h) {
            trades = trades.concat(C.symbolTrades(symbol, d.candles, conf, h, btc));
          });
        }).catch(function () { failed.push(symbol); }).then(function () {
          return nativeSleep(50).then(next);
        });
      }
      return next();
    }).then(function () {
      if (!trades.length) { out.textContent = "معامله‌ای ساخته نشد."; return; }
      var rep = C.report(trades, conf, C.middle(trades));
      function line(name, x) {
        return '<div class="card"><b>' + name + "</b><br>معاملات " + ltr(x.trades) + " | برد " + ltr(x.win_rate + "%") +
          " | میانگین R " + '<span class="ltr ' + (x.avg_r > 0 ? "good" : "bad") + '">' + x.avg_r + "</span>" +
          (x.total_return_percent === undefined ? "" : "<br>بازده " + ltr(x.total_return_percent + "%") +
            " | بیشترین افت " + ltr(x.max_drawdown_percent + "%")) + "</div>";
      }
      var names = { ema_cross: "تقاطع EMA", macd_cross: "تقاطع MACD", rsi_exit: "خروج RSI", bb_reentry: "باند بولینگر" };
      out.innerHTML = line("کل دوره", rep.periods.all) + line("نیمه اول", rep.periods.before) +
        line("نیمه دوم (از " + ltr(stamp(rep.split).slice(0, 10)) + ")", rep.periods.after) +
        "<h3>هر قانون در نیمه دوم</h3>" + C.RULES.map(function (r) { return line(names[r], rep.rules.after[r]); }).join("") +
        (failed.length ? '<div class="warn">بدون داده: ' + esc(failed.join(", ")) + "</div>" : "") +
        '<div class="muted">میانگین R منفی یعنی پس از کارمزد زیان‌ده. اگر تنظیمات را با دیدن نیمه اول انتخاب می‌کنید، فقط با نیمه دوم قضاوت کنید.</div>';
    }).catch(function (e) { out.textContent = "خطا: " + e.message; })
      .then(function () { button.disabled = false; });
  }

  var pages = {
    signals: function (box) {
      if (lossLimit().hit) box.appendChild(el('<div class="card sell bad">به حد ضرر ماهانه رسیدید؛ معامله جدید نگیرید.</div>'));
      if (!result) { box.appendChild(el('<div class="muted">منتظر نتیجه اسکن...</div>')); return; }
      if (!result.signals.length) box.appendChild(el('<div class="card">الان سیگنالی با امتیاز حداقل ' + cfg.min_score +
        " وجود ندارد. وضعیت همه ارزها در بخش «بازار» است.</div>"));
      result.signals.forEach(function (s) { box.appendChild(signalCard(s)); });
      var n = Object.keys(result.errors).length;
      if (n) box.appendChild(el('<div class="warn">دریافت داده ' + n + " ارز ناموفق بود (جزئیات در بخش بازار). اینترنت یا منبع داده را بررسی کنید.</div>"));
    },
    market: function (box) {
      if (!result) { box.appendChild(el('<div class="muted">هنوز اسکنی انجام نشده.</div>')); return; }
      if (result.fundError) box.appendChild(el('<div class="warn">' + esc(result.fundError) + "</div>"));
      result.rows.forEach(function (r) {
        var card = el('<div class="card ' + cls(r.side) + '"><div class="title"><span>' + esc(r.symbol) + " " + ltr(price(r.price)) +
          '</span><span class="side">' + (r.side ? sideName(r.side) + " " + r.score : "-") + '</span></div><div class="muted">RSI ' +
          (r.rsi === null ? "-" : r.rsi.toFixed(1)) + " | " + ltr(r.source) + (r.note ? " | " + esc(r.note) : "") + "</div></div>");
        if (r.signal) card.onclick = function () { showSignal(r.signal); };
        box.appendChild(card);
      });
      Object.keys(result.errors).forEach(function (k) {
        box.appendChild(el('<div class="warn">' + esc(k + ": " + result.errors[k].slice(0, 200)) + "</div>"));
      });
    },
    journal: function (box) {
      var done = journal.filter(function (s) { return s.status !== "open"; });
      var closed = done.filter(function (s) { return s.result_percent !== null; });
      var wins = closed.filter(function (s) { return s.result_percent > 0; }).length;
      box.appendChild(el('<div class="card">باز: ' + (journal.length - done.length) + " | بسته: " + closed.length +
        " | نرخ برد: " + ltr((closed.length ? (wins / closed.length * 100).toFixed(1) : "0") + "%") +
        '<div class="muted">نتیجه‌ها پس از کارمزد و لغزش‌اند و فقط در تایم‌فریم فعلی پیگیری می‌شوند. معامله‌ای را که وارد شده‌اید علامت بزنید تا از سقف ریسک کل کم شود.</div></div>'));
      var buttons = el('<div class="row"><button>کپی CSV</button><button>اشتراک CSV</button><button>پاک کردن دفتر</button></div>');
      buttons.children[0].onclick = function () { N.copy(csv(500)); this.textContent = "کپی شد"; };
      buttons.children[1].onclick = function () { N.share(csv(100)); };
      buttons.children[2].onclick = function () {
        if (this.dataset.sure) { journal = []; store("journal", journal); show("journal"); }
        else { this.dataset.sure = 1; this.textContent = "مطمئنید؟"; }
      };
      box.appendChild(buttons);
      journal.slice(-60).reverse().forEach(function (s) {
        var res = s.result_percent === null ? "" : (s.result_percent > 0 ? "+" : "") + s.result_percent + "%";
        var card = el('<div class="card ' + cls(s.side) + '"><div class="title"><span><span class="side">' + sideName(s.side) +
          "</span> " + esc(s.symbol) + '</span><span class="' + (s.result_percent === null ? "" : s.result_percent > 0 ? "good" : "bad") + '">' +
          (s.taken ? "★ " : "") + STATUS[s.status] + " " + ltr(res) + '</span></div><div class="muted">' + ltr(stamp(s.candle_close_time) + " | " + s.timeframe) +
          " | ورود " + ltr(price(s.entry)) + " | امتیاز " + s.score + "</div></div>");
        card.onclick = function () { showSignal(s); };
        box.appendChild(card);
      });
    },
    backtest: function (box) {
      var node = el('<div><div class="muted">قوانین تنظیمات فعلی روی داده تاریخی آزمایش می‌شود. نتیجه گذشته تضمینی برای آینده نیست.</div>' +
        "<label>ارز</label><select id=\"bt-symbol\">" + cfg.symbols.map(function (s) { return "<option>" + esc(s) + "</option>"; }).join("") +
        '</select><div class="row" style="margin-top:8px"><button id="bt-run" class="primary">اجرای بک‌تست</button></div><div id="bt-out"></div></div>');
      node.querySelector("#bt-run").onclick = function () {
        var button = this, symbol = node.querySelector("#bt-symbol").value, out = node.querySelector("#bt-out"), conf = cfg;
        button.disabled = true;
        out.textContent = "در حال دریافت داده و محاسبه...";
        history(conf, "BTC", C.HIGHER[conf.timeframe] || conf.timeframe).then(function (btc) {
          return C.fetchCandles(get, conf, symbol, conf.backtest.bars).then(function (d) {
            var higher = C.HIGHER[conf.timeframe];
            return (higher ? history(conf, symbol, higher) : Promise.resolve(null)).then(function (h) {
              var series = C.filterSeries(symbol, conf, h, btc);
              return [d, C.backtest(d.candles, conf, series[0], series[1])];
            });
          });
        }).then(function (pair) {
          var d = pair[0], r = pair[1];
          var equity = [conf.risk.capital];
          r.trade_list.forEach(function (t) { equity.push(equity[equity.length - 1] + t.pnl); });
          var lo = Math.min.apply(null, equity), hi = Math.max.apply(null, equity);
          var line = equity.map(function (v, i) {
            return (i / Math.max(1, equity.length - 1) * 360).toFixed(1) + "," + (180 - (v - lo) / (hi - lo || 1) * 170).toFixed(1);
          }).join(" ");
          var rows = [["تعداد کندل آزمایش‌شده", r.bars_tested], ["تعداد معاملات", r.trades], ["نرخ برد", r.win_rate + "%"],
            ["سود کل (دلار)", r.total_pnl], ["بازده کل", r.total_return_percent + "%"], ["بیشترین افت سرمایه", r.max_drawdown_percent + "%"],
            ["ضریب سود", r.profit_factor === null ? "-" : r.profit_factor], ["خرید و نگهداری", r.buy_hold_percent === null ? "-" : r.buy_hold_percent + "%"]];
          out.innerHTML = '<div class="card"><b>' + ltr(symbol + " | " + conf.timeframe + " | " + d.source) + "</b><br>" +
            rows.map(function (x) { return x[0] + ": " + ltr(x[1]); }).join("<br>") + "</div>" +
            '<svg viewBox="0 0 360 190" preserveAspectRatio="none"><polyline fill="none" stroke="#6366f1" stroke-width="2" points="' +
            line + '"/></svg><div class="muted">منحنی سرمایه پس از هر معامله. با کارمزد و لغزش؛ بدون داده بنیادی. تعداد کم معاملات اعتبار آماری ندارد.</div>';
        }).catch(function (e) { out.textContent = "خطا: " + e.message; })
          .then(function () { button.disabled = false; });
      };
      node.appendChild(el('<div><h3>سنجش گروهی</h3><div class="muted">همه ارزها با سرمایه مشترک و سقف ریسک کل، در دو نیمه زمانی و به تفکیک قانون. چند دقیقه طول می‌کشد.</div>' +
        '<div class="row" style="margin-top:8px"><button id="group">اجرای سنجش گروهی</button></div><div id="group-out"></div>' +
        '<div class="warn">' + LOSS_NOTE + "</div></div>"));
      node.querySelector("#group").onclick = function () { groupTest(this, node.querySelector("#group-out")); };
      box.appendChild(node);
    },
    tools: toolsPage,
    settings: settingsPage
  };

  var FIELDS = [["عمومی"], ["min_score", "حداقل امتیاز (۰ تا ۱۰۰)"], ["scan_interval_seconds", "فاصله اسکن (ثانیه)"],
    ["candles", "تعداد کندل"], ["مدیریت ریسک"], ["risk.atr_sl_mult", "حد ضرر: ضریب ATR"], ["risk.atr_tp_mult", "حد سود: ضریب ATR"],
    ["risk.sl_percent", "حد ضرر درصدی"], ["risk.tp_percent", "حد سود درصدی"], ["risk.min_rr", "حداقل ریسک به ریوارد"],
    ["risk.capital", "سرمایه (دلار)"], ["risk.risk_per_trade_percent", "ریسک هر معامله (درصد)"],
    ["risk.max_total_risk_percent", "سقف ریسک کل (درصد)"], ["risk.max_drift_r", "حداکثر فاصله مجاز از ورود (R)"],
    ["فیلترها"], ["filters.higher_timeframe.penalty", "جریمه خلاف تایم‌فریم بالاتر (۱۰۰ = حذف)"],
    ["filters.btc_regime.penalty", "جریمه خلاف روند BTC (۱۰۰ = حذف)"], ["filters.adx.min", "حداقل ADX"],
    ["filters.adx.penalty", "جریمه ADX کم"], ["شاخص‌ها"],
    ["indicators.rsi_period", "دوره RSI"], ["indicators.rsi_oversold", "اشباع فروش"], ["indicators.rsi_overbought", "اشباع خرید"],
    ["indicators.macd_fast", "MACD سریع"], ["indicators.macd_slow", "MACD کند"], ["indicators.macd_signal", "خط سیگنال MACD"],
    ["indicators.ema_fast", "EMA سریع"], ["indicators.ema_slow", "EMA کند"], ["indicators.sma_mid", "SMA میان‌مدت"],
    ["indicators.sma_trend", "SMA روند"], ["indicators.bb_period", "دوره بولینگر"], ["indicators.bb_std", "انحراف معیار بولینگر"],
    ["indicators.atr_period", "دوره ATR"], ["indicators.volume_period", "دوره میانگین حجم"],
    ["signals.volume_multiplier", "ضریب تأیید حجم"], ["پامپ/دامپ و دستیار"], ["pump.min_change_percent", "حداقل جهش یا ریزش (درصد)"],
    ["pump.volume_multiplier", "حداقل حجم (برابر میانگین)"], ["pump.window", "پنجره (تعداد کندل ۱۵ دقیقه‌ای)"],
    ["pump.cooldown_hours", "فاصله تکرار هشدار (ساعت)"], ["assistant.monthly_loss_limit_percent", "حد ضرر ماهانه (درصد سرمایه)"], ["signals.lookback_bars", "اعتبار محرک (تعداد کندل)"], ["بک‌تست"],
    ["backtest.bars", "تعداد کندل بک‌تست"], ["backtest.fee_percent", "کارمزد هر سمت (درصد)"],
    ["backtest.slippage_percent", "لغزش هر سمت (درصد)"], ["backtest.max_holding_bars", "حداکثر نگهداری (کندل)"]];
  var FLAGS = [["pump.enabled", "هشدار پامپ و دامپ"], ["filters.higher_timeframe.enabled", "فیلتر تایم‌فریم بالاتر"], ["filters.btc_regime.enabled", "فیلتر روند BTC"],
    ["filters.adx.enabled", "فیلتر ADX"], ["fundamentals.enabled", "داده بنیادی CoinGecko"], ["signals.require_volume_confirmation", "تأیید حجم اجباری"],
    ["backtest.allow_short", "فروش استقراضی در بک‌تست"], ["backtest.exit_on_opposite", "خروج با سیگنال مخالف در بک‌تست"]];
  var SECRETS = [["telegramToken", "توکن ربات تلگرام (اختیاری)", "password"], ["telegramChat", "شناسه چت تلگرام", "text"],
    ["coingecko", "کلید CoinGecko (اختیاری)", "password"]];
  function at(obj, path) { return path.split(".").reduce(function (o, k) { return o[k]; }, obj); }
  function put(obj, path, v) {
    var parts = path.split("."), key = parts.pop();
    parts.reduce(function (o, k) { return o[k]; }, obj)[key] = v;
  }

  function settingsPage(box) {
    function options(list, value) {
      return list.map(function (o) { return "<option" + (o === value ? " selected" : "") + ">" + o + "</option>"; }).join("");
    }
    var html = "<div><label>ارزها (با کاما جدا کنید)</label><textarea id=\"s-symbols\" rows=\"4\" dir=\"ltr\">" + esc(cfg.symbols.join(",")) +
      "</textarea><label>تایم‌فریم</label><select id=\"s-timeframe\">" + options(Object.keys(C.TIMEFRAMES), cfg.timeframe) +
      "</select><label>منبع داده اول (بقیه پشتیبان)</label><select id=\"s-provider\">" + options(["binance", "coinbase", "kraken"], cfg.providers[0]) +
      "</select><label>روش حد ضرر و سود</label><select id=\"s-mode\">" + options(["atr", "percent"], cfg.risk.mode) + "</select>";
    FIELDS.forEach(function (f) {
      html += f.length === 1 ? "<h3>" + f[0] + "</h3>" :
        "<label>" + f[1] + '</label><input type="number" step="any" dir="ltr" data-path="' + f[0] + '" value="' + at(cfg, f[0]) + '">';
    });
    html += "<h3>گزینه‌ها و هشدار</h3>";
    FLAGS.forEach(function (f) {
      html += "<label>" + f[1] + '</label><select data-flag="' + f[0] + '">' + options(["ON", "OFF"], at(cfg, f[0]) ? "ON" : "OFF") + "</select>";
    });
    SECRETS.forEach(function (f) {
      html += "<label>" + f[1] + '</label><input dir="ltr" type="' + f[2] + '" data-secret="' + f[0] + '" value="' + esc(secrets[f[0]] || "") + '">';
    });
    [["ema_cross", "قانون تقاطع EMA"], ["macd_cross", "قانون تقاطع MACD"], ["rsi_exit", "قانون خروج RSI"],
      ["bb_reentry", "قانون باند بولینگر"]].forEach(function (r) {
      html += "<label>" + r[1] + '</label><select data-rule="' + r[0] + '">' +
        options(["ON", "OFF"], cfg.signals.disabled_rules.indexOf(r[0]) >= 0 ? "OFF" : "ON") + "</select>";
    });
    html += "<h3>پایش پس‌زمینه</h3><div class=\"muted\">با بستن صفحه هم اسکن ادامه می‌یابد (اعلان دائمی). باتری مصرف می‌کند و برخی گوشی‌ها آن را می‌بندند؛ " +
      "بهینه‌سازی باتری را برای این برنامه خاموش کنید.</div><div class=\"row\" style=\"margin-top:6px\"><button id=\"s-bg\"></button></div>";
    html += '<div id="s-msg" class="warn"></div><div class="row" style="margin-top:8px"><button id="s-save" class="primary">ذخیره</button>' +
      '<button id="s-reset">پیش‌فرض</button></div><div class="muted">' + DISCLAIMER + "</div></div>";
    var node = el(html);
    function q(s) { return node.querySelector(s); }
    function applied(next) {
      cfg = next; generation++; result = null; nextScan = 0; fundCache.time = 0;
    }
    q("#s-save").onclick = function () {
      try {
        var next = clone(cfg);
        next.symbols = q("#s-symbols").value.split(/[,\s،]+/);
        next.timeframe = q("#s-timeframe").value;
        var first = q("#s-provider").value;
        next.providers = [first].concat(["binance", "coinbase", "kraken"].filter(function (p) { return p !== first; }));
        next.risk.mode = q("#s-mode").value;
        node.querySelectorAll("[data-path]").forEach(function (i) {
          var v = Number(i.value);
          if (i.value.trim() === "" || !isFinite(v)) throw new Error("عدد نامعتبر: " + i.dataset.path);
          put(next, i.dataset.path, v);
        });
        node.querySelectorAll("[data-flag]").forEach(function (i) { put(next, i.dataset.flag, i.value === "ON"); });
        next.signals.disabled_rules = [];
        node.querySelectorAll("[data-rule]").forEach(function (i) {
          if (i.value === "OFF") next.signals.disabled_rules.push(i.dataset.rule);
        });
        C.validate(next);
        node.querySelectorAll("[data-secret]").forEach(function (i) { secrets[i.dataset.secret] = i.value.trim(); });
        store("secrets", secrets);
        store("config", next);
        applied(next);
        q("#s-msg").textContent = "ذخیره شد";
      } catch (e) { q("#s-msg").textContent = "خطا: " + e.message; }
    };
    var bgLabel = function (on) { q("#s-bg").textContent = on ? "خاموش کردن پایش پس‌زمینه" : "روشن کردن پایش پس‌زمینه"; };
    bgLabel(N.isBackground());
    q("#s-bg").onclick = function () {
      var on = !N.isBackground();
      if (on) { auto = true; store("auto", auto); N.askNotifications(); }
      N.setBackground(on);
      updateAuto();
      bgLabel(on);
    };
    q("#s-reset").onclick = function () {
      localStorage.removeItem("config");
      applied(loadConfig());
      show("settings");
    };
    box.appendChild(node);
  }

  function show(name, keepScroll) {
    var page = $("page"), top = page.scrollTop;
    tab = name;
    document.querySelectorAll("nav button").forEach(function (b) { b.className = b.dataset.tab === name ? "active" : ""; });
    page.innerHTML = "";
    pages[name](page);
    page.scrollTop = keepScroll ? top : 0;
  }
  function updateAuto() {
    $("auto").textContent = auto ? "توقف اسکن خودکار" : "شروع اسکن خودکار";
    N.keepScreenOn(auto && !N.isBackground());
  }

  document.querySelectorAll("nav button").forEach(function (b) { b.onclick = function () { show(b.dataset.tab); }; });
  $("scan").onclick = scan;
  $("auto").onclick = function () {
    auto = !auto; store("auto", auto); nextScan = 0;
    if (!auto && N.isBackground()) N.setBackground(false); // توقف اسکن، پایش پس‌زمینه را هم خاموش می‌کند
    updateAuto(); tick();
  };
  $("modal-close").onclick = closeModal;
  window.onBack = function () {
    if (closeModal()) return true;
    if (tab !== "signals") { show("signals"); return true; }
    return false;
  };
  window.onTick = tick;
  updateAuto();
  N.askNotifications();
  show("signals");
  if (!load("seenDisclaimer", false))
    openModal(el("<div><h3>هشدار ریسک</h3><p>" + DISCLAIMER + "</p><p class=\"muted\">امتیاز سیگنال فقط هم‌گرایی قوانین تکنیکال را نشان می‌دهد و احتمال سود نیست. اسکن وقتی برنامه باز است انجام می‌شود؛ پایش پس‌زمینه را می‌توانید در تنظیمات روشن کنید.</p><p class=\"warn\">" + LOSS_NOTE + "</p></div>"));
  setInterval(tick, 1000);
  tick();
})();
