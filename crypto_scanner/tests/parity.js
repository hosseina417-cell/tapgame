// ورودی: JSON {candles, cfg} از stdin؛ خروجی: نتیجه موتور JavaScript برای مقایسه با پایتون.
const C = require("../android/www/core.js");
const { candles, cfg } = JSON.parse(require("fs").readFileSync(0, "utf8"));
const ind = C.compute(candles, cfg.indicators);
const rows = [];
for (let n = 250; n <= candles.length; n += 7) rows.push(C.analyze("BTC", candles.slice(0, n), "t", cfg,
  { rank: 3, market_cap: 1000, volume_24h: 80, change_7d: n % 2 ? 6 : -20 }));
const bt = C.backtest(candles, cfg);
process.stdout.write(JSON.stringify({ ind, rows, bt }));
