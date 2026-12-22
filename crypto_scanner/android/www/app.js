/* رابط کاربری اپ. اسکن فقط تا وقتی برنامه باز است انجام می‌شود. */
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
  var get = C.createClient(transport);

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
      "take_profit", "risk_reward", "quantity", "status", "exit_price", "result_percent", "reasons", "warnings"];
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
    var queue = conf.symbols.slice();
    setStatus("در حال اسکن...");
    fundamentals(conf).then(function (f) {
      function worker() {
        var symbol = queue.shift();
        if (!symbol || gen !== generation) return Promise.resolve();
        return C.fetchCandles(get, conf, symbol, conf.candles).then(function (r) {
          candleMap[symbol] = r.candles;
          rows.push(C.analyze(symbol, r.candles, r.source, conf, f[0][symbol]));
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
        rows.sort(function (a, b) { return (!!b.signal - !!a.signal) || (b.score - a.score); });
        finish(conf, { time: Math.floor(Date.now() / 1000), rows: rows, errors: errors,
          signals: rows.filter(function (r) { return r.signal; }).map(function (r) { return r.signal; }),
          fundError: f[1] }, candleMap);
      });
    }).then(function () { return null; }, function (e) { return e; }).then(function (error) {
      busy = false;
      if (gen === generation) nextScan = Date.now() + conf.scan_interval_seconds * 1000;
      if (error) { setStatus("خطا: " + error.message); console.error(error); } else tick();
    });
  }
  function finish(conf, res, candleMap) {
    result = res;
    result.candles = candleMap;
    var known = {};
    journal.forEach(function (s) { known[s.id] = true; });
    var fresh = res.signals.filter(function (s) { return !known[s.id]; });
    fresh.forEach(function (s) {
      journal.push(Object.assign({ status: "open", exit_price: null, result_percent: null }, s));
    });
    journal = journal.slice(-500);
    journal.forEach(function (s) {
      var candles = candleMap[s.symbol];
      if (s.status === "open" && candles && s.timeframe === conf.timeframe)
        C.resolve(s, candles, conf.backtest.max_holding_bars);
    });
    store("journal", journal);
    var log = load("scanlog", []);
    log.push({ time: res.time, timeframe: conf.timeframe, signals: res.signals.map(function (s) { return s.id; }),
      errors: Object.keys(res.errors) });
    store("scanlog", log.slice(-200));
    if (fresh.length) alertUser(fresh);
    // تنظیمات و بک‌تست بازسازی نمی‌شوند تا ورودی کاربر پاک نشود
    if (tab === "signals" || tab === "market" || tab === "journal") show(tab, true);
  }
  function alertUser(list) {
    var line = list.slice(0, 5).map(function (s) { return sideName(s.side) + " " + s.symbol + " (" + s.score + ")"; });
    N.notifyUser("سیگنال جدید (آموزشی)", line.join("، "));
    if (secrets.telegramToken && secrets.telegramChat) {
      var text = list.slice(0, 5).map(message).join("\n\n").slice(0, 3500);
      transport("https://api.telegram.org/bot" + encodeURIComponent(secrets.telegramToken).replace(/%3A/g, ":") +
        "/sendMessage?chat_id=" + encodeURIComponent(secrets.telegramChat) + "&text=" + encodeURIComponent(text), "")
        .then(function (r) { if (r.status !== 200) setStatus("ارسال تلگرام ناموفق بود"); });
    }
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
      " | " + esc(s.reasons.map(function (r) { return r.split(" (+")[0]; }).join("، ")) + "</div></div>");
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
      '<div class="row" style="margin-top:10px"><button id="copy">کپی</button><button id="share">اشتراک‌گذاری</button></div></div>');
    node.querySelector("#copy").onclick = function () { N.copy(message(s)); this.textContent = "کپی شد"; };
    node.querySelector("#share").onclick = function () { N.share(message(s)); };
    openModal(node);
  }

  var pages = {
    signals: function (box) {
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
        '<div class="muted">نتیجه‌ها بدون کارمزد و لغزش‌اند و فقط در تایم‌فریم فعلی پیگیری می‌شوند.</div></div>'));
      var buttons = el('<div class="row"><button>کپی CSV</button><button>اشتراک CSV</button><button>پاک کردن دفتر</button></div>');
      buttons.children[0].onclick = function () { N.copy(csv(500)); this.textContent = "کپی شد"; };
      buttons.children[1].onclick = function () { N.share(csv(100)); };
      buttons.children[2].onclick = function () {
        if (this.dataset.sure) { journal = []; store("journal", journal); show("journal"); }
        else { this.dataset.sure = 1; this.textContent = "مطمئنید؟"; }
      };
      box.appendChild(buttons);
      var names = { open: "باز", tp: "حد سود", sl: "حد ضرر", expired: "منقضی" };
      journal.slice(-60).reverse().forEach(function (s) {
        var res = s.result_percent === null ? "" : (s.result_percent > 0 ? "+" : "") + s.result_percent + "%";
        var card = el('<div class="card ' + cls(s.side) + '"><div class="title"><span><span class="side">' + sideName(s.side) +
          "</span> " + esc(s.symbol) + '</span><span class="' + (s.result_percent === null ? "" : s.result_percent > 0 ? "good" : "bad") + '">' +
          names[s.status] + " " + ltr(res) + '</span></div><div class="muted">' + ltr(stamp(s.candle_close_time) + " | " + s.timeframe) +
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
        C.fetchCandles(get, conf, symbol, conf.backtest.bars).then(function (d) {
          var r = C.backtest(d.candles, conf);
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
      box.appendChild(node);
    },
    settings: settingsPage
  };

  var FIELDS = [["عمومی"], ["min_score", "حداقل امتیاز (۰ تا ۱۰۰)"], ["scan_interval_seconds", "فاصله اسکن (ثانیه)"],
    ["candles", "تعداد کندل"], ["مدیریت ریسک"], ["risk.atr_sl_mult", "حد ضرر: ضریب ATR"], ["risk.atr_tp_mult", "حد سود: ضریب ATR"],
    ["risk.sl_percent", "حد ضرر درصدی"], ["risk.tp_percent", "حد سود درصدی"], ["risk.min_rr", "حداقل ریسک به ریوارد"],
    ["risk.capital", "سرمایه (دلار)"], ["risk.risk_per_trade_percent", "ریسک هر معامله (درصد)"], ["شاخص‌ها"],
    ["indicators.rsi_period", "دوره RSI"], ["indicators.rsi_oversold", "اشباع فروش"], ["indicators.rsi_overbought", "اشباع خرید"],
    ["indicators.macd_fast", "MACD سریع"], ["indicators.macd_slow", "MACD کند"], ["indicators.macd_signal", "خط سیگنال MACD"],
    ["indicators.ema_fast", "EMA سریع"], ["indicators.ema_slow", "EMA کند"], ["indicators.sma_mid", "SMA میان‌مدت"],
    ["indicators.sma_trend", "SMA روند"], ["indicators.bb_period", "دوره بولینگر"], ["indicators.bb_std", "انحراف معیار بولینگر"],
    ["indicators.atr_period", "دوره ATR"], ["indicators.volume_period", "دوره میانگین حجم"],
    ["signals.volume_multiplier", "ضریب تأیید حجم"], ["signals.lookback_bars", "اعتبار محرک (تعداد کندل)"], ["بک‌تست"],
    ["backtest.bars", "تعداد کندل بک‌تست"], ["backtest.fee_percent", "کارمزد هر سمت (درصد)"],
    ["backtest.slippage_percent", "لغزش هر سمت (درصد)"], ["backtest.max_holding_bars", "حداکثر نگهداری (کندل)"]];
  var FLAGS = [["fundamentals.enabled", "داده بنیادی CoinGecko"], ["signals.require_volume_confirmation", "تأیید حجم اجباری"],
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
        C.validate(next);
        node.querySelectorAll("[data-secret]").forEach(function (i) { secrets[i.dataset.secret] = i.value.trim(); });
        store("secrets", secrets);
        store("config", next);
        applied(next);
        q("#s-msg").textContent = "ذخیره شد";
      } catch (e) { q("#s-msg").textContent = "خطا: " + e.message; }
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
    N.keepScreenOn(auto);
  }

  document.querySelectorAll("nav button").forEach(function (b) { b.onclick = function () { show(b.dataset.tab); }; });
  $("scan").onclick = scan;
  $("auto").onclick = function () { auto = !auto; store("auto", auto); nextScan = 0; updateAuto(); tick(); };
  $("modal-close").onclick = closeModal;
  window.onBack = function () {
    if (closeModal()) return true;
    if (tab !== "signals") { show("signals"); return true; }
    return false;
  };
  updateAuto();
  N.askNotifications();
  show("signals");
  if (!load("seenDisclaimer", false))
    openModal(el("<div><h3>هشدار ریسک</h3><p>" + DISCLAIMER + "</p><p class=\"muted\">امتیاز سیگنال فقط هم‌گرایی قوانین تکنیکال را نشان می‌دهد و احتمال سود نیست. اسکن فقط وقتی برنامه باز است انجام می‌شود.</p></div>"));
  setInterval(tick, 1000);
  tick();
})();
