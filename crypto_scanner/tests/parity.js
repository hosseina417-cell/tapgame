// ورودی: JSON {candles, cfg} از stdin؛ خروجی: نتیجه موتور JavaScript برای مقایسه با پایتون.
const C = require("../android/www/core.js");
const { candles, higher, btc, cfg } = JSON.parse(require("fs").readFileSync(0, "utf8"));
const ind = C.compute(candles, cfg.indicators, cfg.filters.adx.period);
const rows = [];
const trend = C.trendSeries(higher, 86400, 50);
for (let n = 250; n <= candles.length; n += 7) {
  const close = candles[n - 1][0] + 14400;
  rows.push(C.analyze("BTC", candles.slice(0, n), "t", cfg,
    { rank: 3, market_cap: 1000, volume_24h: 80, change_7d: n % 2 ? 6 : -20 },
    { higher: C.trendAt(trend, close), btc: 1 }, candles[n - 1][4] + (n % 5) - 2));
}
const series = C.filterSeries("ETH", cfg, higher, btc);
const bt = C.backtest(candles, cfg, series[0], series[1]);
const signals = JSON.parse(JSON.stringify(rows.filter(r => r.signal).map(r => r.signal).slice(0, 8)));
C.allocate(signals, 0.5, 100, cfg.risk);
const trades = [];
["BTC", "ETH", "SOL", "ADA"].forEach((s, i) =>
  trades.push(...C.symbolTrades(s, candles.slice(i * 9), cfg, higher, btc)));
const report = C.report(trades, cfg, C.middle(trades));
const journal = signals.map(s => Object.assign({ status: "open", result_percent: null }, s));
journal.forEach(s => C.resolve(s, candles.slice(0, 600), 60, candles[600], 0.15));
const spike = candles.slice(0, 200).map(c => c.slice());
const tail = spike[199]; tail[4] *= 1.2; tail[2] = Math.max(tail[2], tail[4]); tail[5] *= 40;
const pumpEvent = C.detectPump(spike, cfg.pump);
const snap = C.snapshot({ BTC: candles.slice(0, 260), A: candles.slice(100, 400), B: candles.slice(300, 560), C: higher });
const paper = C.paperReport(journal, 110, { time: 0, btc: 100 }, 1, candles[599][0]);
const size = C.sizing(100, 95, 1000, 1, 0.15, 112);
const pnl = C.tradePnl({ side: "SELL", entry: 100, quantity: 2 }, 90, 0.15);
process.stdout.write(JSON.stringify({ ind, rows, bt, signals, report, journal, pumpEvent, snap, paper, size, pnl }));
