/* موتور اسکنر برای اپ اندروید؛ همان قوانین پکیج پایتون scanner/ (برابری با تست بررسی می‌شود).
 * هشدار ریسک: ابزار تحلیلی و آموزشی است؛ توصیه مالی نیست و سودی تضمین نمی‌شود.
 * منابع داده و محدودیت‌ها در scanner/data.py مستند شده است. */
(function (root) {
  "use strict";
  var TIMEFRAMES = { "15m": 900, "1h": 3600, "4h": 14400, "1d": 86400 };

  /* ---------- شاخص‌ها ---------- */
  function filled(n, v) { var a = new Array(n); for (var i = 0; i < n; i++) a[i] = v; return a; }
  function sum(a, from, to) { var s = 0; for (var i = from; i < to; i++) s += a[i]; return s; }
  function sma(v, p) {
    var out = filled(v.length, null);
    for (var i = p - 1; i < v.length; i++) out[i] = sum(v, i - p + 1, i + 1) / p;
    return out;
  }
  function ema(v, p) {
    var out = filled(v.length, null), start = 0;
    while (start < v.length && v[start] === null) start++;
    var seed = start + p - 1;
    if (seed >= v.length) return out;
    var prev = sum(v, start, seed + 1) / p, alpha = 2 / (p + 1);
    out[seed] = prev;
    for (var i = seed + 1; i < v.length; i++) { prev += alpha * (v[i] - prev); out[i] = prev; }
    return out;
  }
  function wilder(v, p, start) {
    var out = filled(v.length, null), seed = start + p - 1;
    if (seed >= v.length) return out;
    var prev = sum(v, start, seed + 1) / p;
    out[seed] = prev;
    for (var i = seed + 1; i < v.length; i++) { prev = (prev * (p - 1) + v[i]) / p; out[i] = prev; }
    return out;
  }
  function rsi(c, p) {
    var n = c.length, g = filled(n, 0), l = filled(n, 0), out = filled(n, null), i;
    for (i = 1; i < n; i++) { var d = c[i] - c[i - 1]; g[i] = Math.max(d, 0); l[i] = Math.max(-d, 0); }
    var ag = wilder(g, p, 1), al = wilder(l, p, 1);
    for (i = 0; i < n; i++) {
      if (ag[i] === null) continue;
      out[i] = al[i] === 0 ? (ag[i] === 0 ? 50 : 100) : 100 - 100 / (1 + ag[i] / al[i]);
    }
    return out;
  }
  function macd(c, fast, slow, signal) {
    var ef = ema(c, fast), es = ema(c, slow);
    var line = ef.map(function (a, i) { return a === null || es[i] === null ? null : a - es[i]; });
    var sig = ema(line, signal);
    var hist = line.map(function (m, i) { return sig[i] === null ? null : m - sig[i]; });
    return [line, sig, hist];
  }
  function bollinger(c, p, k) {
    var mid = sma(c, p), up = filled(c.length, null), low = filled(c.length, null);
    for (var i = p - 1; i < c.length; i++) {
      var s = 0;
      for (var j = i - p + 1; j <= i; j++) s += (c[j] - mid[i]) * (c[j] - mid[i]);
      var sd = Math.sqrt(s / p);
      up[i] = mid[i] + k * sd; low[i] = mid[i] - k * sd;
    }
    return [mid, up, low];
  }
  function atr(h, l, c, p) {
    var tr = filled(c.length, 0);
    for (var i = 1; i < c.length; i++)
      tr[i] = Math.max(h[i] - l[i], Math.abs(h[i] - c[i - 1]), Math.abs(l[i] - c[i - 1]));
    return wilder(tr, p, 1);
  }
  /* کندل: [time, open, high, low, close, volume] */
  function compute(candles, p) {
    var close = candles.map(function (k) { return k[4]; });
    var high = candles.map(function (k) { return k[2]; });
    var low = candles.map(function (k) { return k[3]; });
    var volume = candles.map(function (k) { return k[5]; });
    var m = macd(close, p.macd_fast, p.macd_slow, p.macd_signal);
    var bb = bollinger(close, p.bb_period, p.bb_std);
    return {
      close: close, high: high, low: low, volume: volume,
      rsi: rsi(close, p.rsi_period), macd: m[0], macd_signal: m[1], macd_hist: m[2],
      ema_fast: ema(close, p.ema_fast), ema_slow: ema(close, p.ema_slow),
      sma_mid: sma(close, p.sma_mid), sma_trend: sma(close, p.sma_trend),
      bb_mid: bb[0], bb_upper: bb[1], bb_lower: bb[2],
      atr: atr(high, low, close, p.atr_period),
      volume_avg: [null].concat(sma(volume, p.volume_period).slice(0, -1))
    };
  }

  /* ---------- سیگنال ---------- */
  function crossed(a, b, i, look, d) {
    var series = Array.isArray(b);
    for (var j = i; j > Math.max(i - look, 0); j--) {
      var a0 = a[j - 1], a1 = a[j], b0 = series ? b[j - 1] : b, b1 = series ? b[j] : b;
      if (a0 === null || a1 === null || b0 === null || b1 === null) continue;
      if ((a0 - b0) * d <= 0 && (a1 - b1) * d > 0) return j;
    }
    return null;
  }
  function valid(a, b, i, d) { return a[i] !== null && b !== null && (a[i] - b) * d >= 0; }
  function fmt1(x) { return x.toFixed(1); }

  function evaluateSide(ind, i, cfg, side) {
    var p = cfg.indicators, s = cfg.signals, w = s.weights, look = s.lookback_bars;
    var d = side === "BUY" ? 1 : -1, reasons = [], warnings = [], bars = [], score = 0, j;
    function add(key, bar, text) { score += w[key]; bars.push(bar); reasons.push(text + " (+" + w[key] + ")"); }
    j = crossed(ind.ema_fast, ind.ema_slow, i, look, d);
    if (j !== null && valid(ind.ema_fast, ind.ema_slow[i], i, d))
      add("ema_cross", j, "تقاطع " + (d > 0 ? "صعودی" : "نزولی") + " EMA" + p.ema_fast + " و EMA" + p.ema_slow);
    j = crossed(ind.macd, ind.macd_signal, i, look, d);
    if (j !== null && valid(ind.macd, ind.macd_signal[i], i, d))
      add("macd_cross", j, "عبور MACD به " + (d > 0 ? "بالای" : "زیر") + " خط سیگنال");
    var level = d > 0 ? p.rsi_oversold : p.rsi_overbought;
    j = crossed(ind.rsi, level, i, look, d);
    if (j !== null && valid(ind.rsi, level, i, d))
      add("rsi_exit", j, "خروج RSI از " + (d > 0 ? "اشباع فروش" : "اشباع خرید") + " (سطح " + level + ")");
    var band = d > 0 ? ind.bb_lower : ind.bb_upper;
    j = crossed(ind.close, band, i, look, d);
    if (j !== null && valid(ind.close, band[i], i, d))
      add("bb_reentry", j, "بازگشت قیمت به داخل باند " + (d > 0 ? "پایین" : "بالای") + " بولینگر");
    if (!bars.length) return null;

    var ratio = 0;
    bars.concat([i]).forEach(function (k) {
      if (ind.volume_avg[k]) ratio = Math.max(ratio, ind.volume[k] / ind.volume_avg[k]);
    });
    if (ratio >= s.volume_multiplier) {
      score += w.volume;
      reasons.push("تأیید حجم: " + fmt1(ratio) + " برابر میانگین (+" + w.volume + ")");
    } else if (s.require_volume_confirmation) return null;
    else warnings.push("حجم تأیید نمی‌کند (" + fmt1(ratio) + " برابر میانگین)");

    var trend = ind.sma_trend[i];
    if (trend !== null) {
      if ((ind.close[i] - trend) * d > 0) {
        score += w.trend; reasons.push("همسو با روند SMA" + p.sma_trend + " (+" + w.trend + ")");
      } else {
        score -= w.trend; warnings.push("خلاف روند SMA" + p.sma_trend + " (-" + w.trend + ")");
      }
    }
    var h0 = ind.macd_hist[i - 1], h1 = ind.macd_hist[i];
    if (h0 !== null && h1 !== null && (h1 - h0) * d > 0) {
      score += w.momentum; reasons.push("شتاب MACD همسو (+" + w.momentum + ")");
    }
    var v = ind.rsi[i];
    if (v !== null && ((d > 0 && v >= p.rsi_overbought) || (d < 0 && v <= p.rsi_oversold))) {
      score -= 10; warnings.push("RSI در ناحیه اشباعِ مخالف است (-10)");
    }
    return { side: side, score: Math.max(0, Math.min(100, score)), reasons: reasons, warnings: warnings };
  }
  function evaluate(ind, i, cfg) {
    if (i < 1) return null;
    var found = [evaluateSide(ind, i, cfg, "BUY"), evaluateSide(ind, i, cfg, "SELL")].filter(Boolean);
    if (!found.length) return null;
    found.sort(function (a, b) { return b.score - a.score; });
    var best = found[0];
    if (found.length === 2) {
      var penalty = Math.floor(found[1].score / 2);
      if (best.score === found[1].score) return null;
      best.score = Math.max(0, best.score - penalty);
      best.warnings.push("سیگنال مخالف هم وجود دارد (-" + penalty + ")");
    }
    return best;
  }

  /* ---------- ریسک ---------- */
  function round2(x) { return Math.round(x * 100) / 100; }
  function levels(entry, a, side, rc) {
    if (entry <= 0) return null;
    var stopDist, takeDist;
    if (rc.mode === "atr") {
      if (!a || a <= 0) return null;
      stopDist = a * rc.atr_sl_mult; takeDist = a * rc.atr_tp_mult;
    } else {
      stopDist = entry * rc.sl_percent / 100; takeDist = entry * rc.tp_percent / 100;
    }
    var d = side === "BUY" ? 1 : -1, stop = entry - d * stopDist, take = entry + d * takeDist;
    if (stop <= 0 || take <= 0) return null;
    return { entry: entry, stop_loss: stop, take_profit: take, risk_reward: round2(takeDist / stopDist),
      stop_percent: round2(stopDist / entry * 100), take_percent: round2(takeDist / entry * 100) };
  }
  function positionSize(entry, stop, rc, capital) {
    var unit = Math.abs(entry - stop), cap = capital === undefined ? rc.capital : capital;
    if (unit <= 0 || entry <= 0) return { quantity: 0, notional: 0, max_loss: 0 };
    var q = Math.min(cap * rc.risk_per_trade_percent / 100 / unit, cap / entry);
    return { quantity: q, notional: q * entry, max_loss: q * unit };
  }

  /* ---------- بنیادی ---------- */
  function adjust(data, side) {
    if (!data) return [0, []];
    var d = side === "BUY" ? 1 : -1, delta = 0, notes = [];
    if (data.rank && data.rank <= 20) { delta += 3; notes.push("بنیادی: رتبه " + data.rank + " بازار (+3)"); }
    if (data.market_cap && data.volume_24h !== null && data.volume_24h !== undefined) {
      var t = data.volume_24h / data.market_cap * 100;
      if (t < 1) { delta -= 5; notes.push("بنیادی: نقدشوندگی ضعیف، گردش " + fmt1(t) + "% (-5)"); }
      else if (t > 5) { delta += 3; notes.push("بنیادی: نقدشوندگی خوب، گردش " + fmt1(t) + "% (+3)"); }
    }
    var c = data.change_7d;
    if (c !== null && c !== undefined) {
      var sc = (c >= 0 ? "+" : "") + fmt1(c);
      if (c * d > 0 && c * d <= 15) { delta += 4; notes.push("بنیادی: تغییر ۷ روزه " + sc + "% همسو (+4)"); }
      else if (c * d < -15) { delta -= 5; notes.push("بنیادی: تغییر ۷ روزه " + sc + "% خلاف جهت (-5)"); }
    }
    return [Math.max(-10, Math.min(10, delta)), notes];
  }

  function analyze(symbol, candles, source, cfg, fundamental) {
    var ind = compute(candles, cfg.indicators), i = candles.length - 1;
    var row = { symbol: symbol, source: source, timeframe: cfg.timeframe, price: candles[i][4],
      candle_time: candles[i][0], rsi: ind.rsi[i], macd_hist: ind.macd_hist[i], score: 0, side: null, signal: null };
    if (ind.sma_trend[i] === null) { row.note = "تاریخچه کافی نیست (" + candles.length + " کندل)"; return row; }
    var r = evaluate(ind, i, cfg);
    if (!r) return row;
    var adj = adjust(fundamental, r.side);
    var score = Math.max(0, Math.min(100, r.score + adj[0]));
    row.score = score; row.side = r.side;
    var lv = levels(candles[i][4], ind.atr[i], r.side, cfg.risk);
    if (!lv) { row.note = "سطوح ریسک معتبر ساخته نشد"; return row; }
    if (lv.risk_reward < cfg.risk.min_rr) { row.note = "نسبت ریسک به ریوارد کمتر از حداقل"; return row; }
    if (score < cfg.min_score) { row.note = "امتیاز کمتر از آستانه"; return row; }
    var signal = { id: symbol + "-" + cfg.timeframe + "-" + r.side + "-" + candles[i][0], symbol: symbol,
      side: r.side, score: score, timeframe: cfg.timeframe, source: source, candle_time: candles[i][0],
      candle_close_time: candles[i][0] + TIMEFRAMES[cfg.timeframe],
      reasons: r.reasons.concat(adj[1]), warnings: r.warnings, rsi: ind.rsi[i], atr: ind.atr[i] };
    Object.assign(signal, lv, positionSize(lv.entry, lv.stop_loss, cfg.risk));
    row.signal = signal;
    return row;
  }

  /* ---------- بک‌تست ---------- */
  function backtest(candles, cfg) {
    var bt = cfg.backtest, rc = cfg.risk, fee = bt.fee_percent / 100, slip = bt.slippage_percent / 100;
    var ind = compute(candles, cfg.indicators), warm = cfg.indicators.sma_trend;
    var startEq = rc.capital, equity = startEq, peak = startEq, maxDd = 0;
    var trades = [], pos = null, pending = null;
    function close(price, bar, why) {
      var d = pos.d, f = price * (1 - d * slip);
      var pnl = (f - pos.entry) * d * pos.qty - fee * pos.qty * (f + pos.entry);
      equity += pnl;
      trades.push({ side: pos.side, entry_time: pos.time, exit_time: candles[bar][0], entry: pos.entry,
        exit: f, pnl: pnl, reason: why, score: pos.score });
      pos = null;
    }
    for (var i = warm; i < candles.length; i++) {
      var k = candles[i], open = k[1], high = k[2], low = k[3], cl = k[4];
      if (pending && !pos) {
        var pd = pending.side === "BUY" ? 1 : -1, entry = open * (1 + pd * slip);
        var lv = levels(entry, pending.atr, pending.side, rc);
        if (lv && equity > 0 && lv.risk_reward >= rc.min_rr) {
          var size = positionSize(entry, lv.stop_loss, rc, equity);
          pos = { side: pending.side, d: pd, entry: entry, qty: size.quantity, stop: lv.stop_loss,
            take: lv.take_profit, time: k[0], bar: i, score: pending.score };
        }
      }
      pending = null;
      if (pos) {
        var d = pos.d, stop = pos.stop, take = pos.take;
        if ((open - stop) * d <= 0) close(open, i, "gap_stop");
        else if ((open - take) * d >= 0) close(open, i, "gap_take");
        else if (d > 0 ? low <= stop : high >= stop) close(stop, i, "stop_loss");
        else if (d > 0 ? high >= take : low <= take) close(take, i, "take_profit");
        else if (i - pos.bar + 1 >= bt.max_holding_bars) close(cl, i, "timeout");
      }
      var r = evaluate(ind, i, cfg);
      if (r && r.score >= cfg.min_score) {
        if (pos && r.side !== pos.side && bt.exit_on_opposite) close(cl, i, "opposite_signal");
        else if (!pos && i + 1 < candles.length && (r.side === "BUY" || bt.allow_short))
          pending = { side: r.side, score: r.score, atr: ind.atr[i] };
      }
      var mark = equity + (pos ? (cl - pos.entry) * pos.d * pos.qty : 0);
      peak = Math.max(peak, mark);
      if (peak > 0) maxDd = Math.max(maxDd, (peak - mark) / peak * 100);
    }
    if (pos) {
      close(candles[candles.length - 1][4], candles.length - 1, "end_of_data");
      peak = Math.max(peak, equity);
      maxDd = Math.max(maxDd, (peak - equity) / peak * 100);
    }
    var wins = trades.filter(function (t) { return t.pnl > 0; });
    var gw = wins.reduce(function (s, t) { return s + t.pnl; }, 0);
    var gl = -trades.reduce(function (s, t) { return s + (t.pnl <= 0 ? t.pnl : 0); }, 0);
    var first = candles.length > warm ? candles[warm][4] : null;
    return { trades: trades.length, win_rate: trades.length ? Math.round(wins.length / trades.length * 1000) / 10 : 0,
      total_pnl: round2(equity - startEq), total_return_percent: round2((equity / startEq - 1) * 100),
      max_drawdown_percent: round2(maxDd), profit_factor: gl ? round2(gw / gl) : null,
      final_equity: round2(equity),
      buy_hold_percent: first ? round2((candles[candles.length - 1][4] / first - 1) * 100) : null,
      bars_tested: Math.max(0, candles.length - warm), trade_list: trades };
  }

  /* ---------- دفتر سیگنال ---------- */
  function resolve(item, candles, maxBars) {
    var d = item.side === "BUY" ? 1 : -1, n = 0;
    if (candles[0][0] > item.candle_close_time) { item.status = "expired"; return; }
    for (var i = 0; i < candles.length; i++) {
      var c = candles[i];
      if (c[0] < item.candle_close_time) continue;
      n++;
      var hitSl = d > 0 ? c[3] <= item.stop_loss : c[2] >= item.stop_loss;
      var hitTp = d > 0 ? c[2] >= item.take_profit : c[3] <= item.take_profit;
      var status, price;
      if (hitSl) { status = "sl"; price = item.stop_loss; }
      else if (hitTp) { status = "tp"; price = item.take_profit; }
      else if (n >= maxBars) { status = "expired"; price = c[4]; }
      else continue;
      item.status = status; item.exit_price = price;
      item.result_percent = round2((price - item.entry) * d / item.entry * 100);
      return;
    }
  }

  /* ---------- پیکربندی ---------- */
  function validate(cfg) {
    function need(ok, msg) { if (!ok) throw new Error(msg); }
    cfg.symbols = cfg.symbols.map(function (s) { return String(s).trim().toUpperCase(); })
      .filter(function (s) { return s; });
    cfg.symbols = cfg.symbols.filter(function (s, i) { return cfg.symbols.indexOf(s) === i; });
    need(cfg.symbols.length, "لیست ارزها خالی است");
    need(cfg.symbols.every(function (s) { return /^[A-Z0-9]+$/.test(s); }), "نماد ارز فقط حروف لاتین و عدد");
    need(TIMEFRAMES[cfg.timeframe], "تایم‌فریم نامعتبر");
    need(cfg.scan_interval_seconds >= 30, "فاصله اسکن حداقل ۳۰ ثانیه است");
    need(cfg.min_score >= 0 && cfg.min_score <= 100, "آستانه امتیاز ۰ تا ۱۰۰");
    var p = cfg.indicators;
    Object.keys(p).forEach(function (k) {
      if (k === "rsi_oversold" || k === "rsi_overbought" || k === "bb_std") need(p[k] > 0, k + " باید مثبت باشد");
      else need(Number.isInteger(p[k]) && p[k] >= 2, k + " باید عدد صحیح حداقل ۲ باشد");
    });
    need(p.macd_fast < p.macd_slow, "MACD سریع باید کوچک‌تر از کند باشد");
    need(p.ema_fast < p.ema_slow, "EMA سریع باید کوچک‌تر از کند باشد");
    need(p.rsi_oversold < p.rsi_overbought && p.rsi_overbought < 100, "حدود RSI نامعتبر");
    var longest = Math.max(p.sma_trend, p.ema_slow, p.macd_slow + p.macd_signal);
    need(cfg.candles >= longest + 10 && cfg.candles <= 700, "تعداد کندل باید بین " + (longest + 10) + " و ۷۰۰ باشد");
    var r = cfg.risk;
    ["atr_sl_mult", "atr_tp_mult", "sl_percent", "tp_percent", "capital", "risk_per_trade_percent"]
      .forEach(function (k) { need(r[k] > 0, k + " باید مثبت باشد"); });
    need(r.sl_percent < 100 && r.tp_percent < 100, "درصد حد ضرر/سود باید کمتر از ۱۰۰ باشد");
    need(cfg.signals.lookback_bars >= 1, "اعتبار محرک حداقل ۱ کندل");
    need(cfg.backtest.bars >= 100 && cfg.backtest.bars <= 5000, "کندل بک‌تست ۱۰۰ تا ۵۰۰۰");
    return cfg;
  }

  /* ---------- داده ---------- */
  var GAP = { "api.kraken.com": 1100, "api.exchange.coinbase.com": 150, "api.coingecko.com": 2500 };
  /* transport(url, apiKey) -> Promise<{status, body, retryAfter}> */
  function createClient(transport, opts) {
    opts = opts || {};
    var sleep = opts.sleep || function (ms) { return new Promise(function (r) { setTimeout(r, ms); }); };
    var next = {}, blocked = {}, retries = opts.retries || 3;
    return function getJson(url, apiKey) {
      var host = url.split("/")[2], attempt = 0, last = "";
      function fail() { return Promise.reject(new Error(host + ": " + last)); }
      function run() {
        if (Date.now() < (blocked[host] || 0)) { last = "محدودیت نرخ؛ موقتا متوقف"; return fail(); }
        var now = Date.now(), slot = Math.max(now, next[host] || 0);
        next[host] = slot + (GAP[host] || 60);
        return (slot > now ? sleep(slot - now) : Promise.resolve())
          .then(function () { return transport(url, apiKey || ""); })
          .then(function (res) {
            var wait = Math.pow(1.5, attempt) * 1000 + Math.random() * 300;
            if (res.status >= 200 && res.status < 300) {
              try { return JSON.parse(res.body); } catch (e) { last = "پاسخ نامعتبر"; }
            } else {
              last = res.status > 0 ? "HTTP " + res.status : "خطای شبکه " + res.body;
              var ra = parseFloat(res.retryAfter) || 0;
              if (res.status === 418 || (res.status === 429 && ra > 30)) {
                blocked[host] = Date.now() + Math.max(ra, 120) * 1000; return fail();
              }
              if (res.status === 429) wait = Math.max(wait, ra * 1000);
              else if (res.status > 0 && res.status < 500) return fail();
            }
            if (++attempt >= retries) return fail();
            return sleep(wait).then(run);
          });
      }
      return run();
    };
  }
  function num(x) { return parseFloat(x); }
  function resample(candles, step) {
    var out = [];
    candles.forEach(function (c) {
      var b = c[0] - c[0] % step, p = out[out.length - 1];
      if (p && p[0] === b) { p[2] = Math.max(p[2], c[2]); p[3] = Math.min(p[3], c[3]); p[4] = c[4]; p[5] += c[5]; }
      else out.push([b, c[1], c[2], c[3], c[4], c[5]]);
    });
    return out;
  }
  function usdOnly(q) { if (["USD", "USDT", "USDC"].indexOf(q) < 0) throw new Error("فقط بازار دلاری"); }
  var providers = {
    binance: function (get, base, quote, tf, limit) {
      var hosts = ["https://data-api.binance.vision", "https://api.binance.com"];
      function paged(host) {
        var rows = [], end = null;
        function page() {
          var n = Math.min(1000, limit - rows.length);
          var url = host + "/api/v3/klines?symbol=" + base + quote + "&interval=" + tf + "&limit=" + n +
            (end ? "&endTime=" + end : "");
          return get(url).then(function (batch) {
            if (batch.length) { rows = batch.concat(rows); end = batch[0][0] - 1; }
            if (batch.length === n && rows.length < limit) return page();
            return rows.map(function (r) {
              return [Math.floor(r[0] / 1000), num(r[1]), num(r[2]), num(r[3]), num(r[4]), num(r[5])];
            });
          });
        }
        return page();
      }
      return paged(hosts[0]).catch(function () { return paged(hosts[1]); });
    },
    coinbase: function (get, base, quote, tf, limit) {
      usdOnly(quote);
      var step = TIMEFRAMES[tf], src = tf === "4h" ? 3600 : step, needed = limit * (step / src);
      var end = Math.floor(Date.now() / 1000), rows = {};
      function done() {
        var list = Object.keys(rows).map(Number).sort(function (a, b) { return a - b; })
          .map(function (t) { return rows[t]; });
        if (src !== step) list = resample(list, step);
        return list.slice(-limit);
      }
      function page() {
        var start = end - src * 300;
        var url = "https://api.exchange.coinbase.com/products/" + base + "-USD/candles?granularity=" + src +
          "&start=" + new Date(start * 1000).toISOString() + "&end=" + new Date(end * 1000).toISOString();
        return get(url).then(function (batch) {
          if (!Array.isArray(batch) || !batch.length) return done();
          batch.forEach(function (r) { rows[r[0]] = [r[0], num(r[3]), num(r[2]), num(r[1]), num(r[4]), num(r[5])]; });
          end = start;
          return Object.keys(rows).length < needed ? page() : done();
        });
      }
      return page();
    },
    kraken: function (get, base, quote, tf, limit) {
      usdOnly(quote);
      var pair = ({ BTC: "XBT", DOGE: "XDG" }[base] || base) + "USD";
      return get("https://api.kraken.com/0/public/OHLC?pair=" + pair + "&interval=" + TIMEFRAMES[tf] / 60)
        .then(function (p) {
          if (p.error && p.error.length) throw new Error("kraken: " + p.error.join(", "));
          var key = Object.keys(p.result).filter(function (k) { return k !== "last"; })[0];
          return p.result[key].map(function (r) {
            return [r[0], num(r[1]), num(r[2]), num(r[3]), num(r[4]), num(r[6])];
          }).slice(-limit);
        });
    }
  };
  /* کندل‌های بسته‌شده با جایگزینی خودکار منبع */
  function fetchCandles(get, cfg, symbol, limit, clock) {
    var tf = cfg.timeframe, step = TIMEFRAMES[tf], errors = [], i = 0;
    function attempt() {
      if (i >= cfg.providers.length) return Promise.reject(new Error(errors.join("؛ ")));
      var name = cfg.providers[i++];
      return Promise.resolve()
        .then(function () { return providers[name](get, symbol, cfg.quote, tf, limit + 1); })
        .then(function (raw) {
          var now = clock ? clock() : Date.now() / 1000;
          var closed = raw.filter(function (c) { return c[0] + step <= now && c[4] > 0; }).slice(-limit);
          if (!closed.length) throw new Error("داده‌ای برنگشت");
          if (now - closed[closed.length - 1][0] > 3 * step) throw new Error("داده قدیمی است");
          return { candles: closed, source: name };
        })
        .catch(function (e) { errors.push(name + ": " + e.message); return attempt(); });
    }
    return attempt();
  }
  function fetchFundamentals(get, cfg, apiKey) {
    var ids = {}, list = [];
    cfg.symbols.forEach(function (s) {
      var id = cfg.fundamentals.coingecko_ids[s];
      if (id) { ids[id] = s; list.push(id); }
    });
    if (!cfg.fundamentals.enabled || !list.length) return Promise.resolve({});
    return get("https://api.coingecko.com/api/v3/coins/markets?vs_currency=usd&per_page=250&price_change_percentage=7d&ids=" +
      list.join(","), apiKey).then(function (rows) {
      var out = {};
      rows.forEach(function (r) {
        if (ids[r.id]) out[ids[r.id]] = { rank: r.market_cap_rank, market_cap: r.market_cap,
          volume_24h: r.total_volume, change_7d: r.price_change_percentage_7d_in_currency };
      });
      return out;
    });
  }

  var api = { TIMEFRAMES: TIMEFRAMES, sma: sma, ema: ema, rsi: rsi, atr: atr, compute: compute,
    evaluate: evaluate, levels: levels, positionSize: positionSize, adjust: adjust, analyze: analyze,
    backtest: backtest, resolve: resolve, validate: validate, createClient: createClient,
    fetchCandles: fetchCandles, fetchFundamentals: fetchFundamentals, resample: resample };
  if (typeof module !== "undefined") module.exports = api; else root.Core = api;
})(this);
