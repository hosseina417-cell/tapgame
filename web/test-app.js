'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const listeners = {};
const document = {
  readyState: 'loading',
  addEventListener(name, callback) { listeners[name] = callback; },
};
const window = { addEventListener() {} };
const moduleObject = { exports: {} };
const sandbox = { document, window, module: moduleObject, exports: moduleObject.exports, console };
const source = fs.readFileSync(path.join(__dirname, 'app.js'), 'utf8');
vm.runInNewContext(source, sandbox, { filename: 'app.js' });
const app = moduleObject.exports;

function makeCandles(closes, volumes) {
  const amounts = volumes || closes.map(() => 100);
  return closes.map((close, index) => {
    const previous = index ? closes[index - 1] : close;
    return {
      timestamp: index * 86400000,
      open: previous,
      high: Math.max(previous, close) * 1.01,
      low: Math.min(previous, close) * 0.99,
      close,
      volume: amounts[index],
    };
  });
}

function test(name, callback) {
  try {
    callback();
    process.stdout.write('✓ ' + name + '\n');
  } catch (error) {
    process.stderr.write('✗ ' + name + '\n' + error.stack + '\n');
    process.exitCode = 1;
  }
}

test('rising candles produce a positive trend and RSI is bounded', () => {
  const closes = Array.from({ length: 120 }, (_, index) => 100 + index);
  const volumes = closes.map((_, index) => index === 119 ? 250 : 100);
  const result = app.calculateTechnical(makeCandles(closes, volumes));
  assert.equal(result.available, true);
  assert.equal(result.candleCount, 120);
  assert.ok(result.sma20 > result.sma50);
  assert.ok(result.rsi14 >= 0 && result.rsi14 <= 100);
  assert.equal(result.bias, 'strong_positive');
  assert.ok(result.reasons.includes('volume_confirms_rise'));
  assert.equal(result.volumeRatio, 2.5);
});

test('falling candles produce a negative trend', () => {
  const closes = Array.from({ length: 120 }, (_, index) => 220 - index);
  const result = app.calculateTechnical(makeCandles(closes));
  assert.ok(result.sma20 < result.sma50);
  assert.equal(result.rsi14, 0);
  assert.equal(result.bias, 'strong_negative');
  assert.ok(result.warnings.includes('rsi_oversold'));
});

test('flat data remains neutral rather than creating bullish points', () => {
  const result = app.calculateTechnical(makeCandles(Array(80).fill(42)));
  assert.equal(result.rsi14, 50);
  assert.equal(result.bias, 'neutral');
  assert.equal(result.score, 0);
});

test('malformed candle rows are ignored and short history is safe', () => {
  const candles = makeCandles([10, 11, 12]);
  candles.push({ timestamp: 4, open: 1, high: 0, low: 2, close: 3, volume: 1 });
  const result = app.calculateTechnical(candles);
  assert.equal(result.candleCount, 3);
  assert.equal(result.sma20, null);
  assert.equal(result.rsi14, null);
  assert.equal(result.support > 0, true);
});

test('market capitalization, turnover and supply ratios normalize safely', () => {
  const result = app.calculateFundamentals({
    market_cap: 10000,
    total_volume: 600,
    circulating_supply: 75,
    total_supply: 100,
    max_supply: 150,
    market_cap_rank: 2,
  });
  assert.equal(result.volumeToCap, 6);
  assert.equal(result.liquidityBand, 'high');
  assert.equal(result.circulatingToMax, 50);
});

test('Binance candle parser sorts rows and drops impossible prices', () => {
  const result = app.normalizeBinanceKlines([
    [86400000, '11', '13', '10', '12', '200'],
    [0, '10', '12', '9', '11', '100'],
    [172800000, '12', '10', '11', '12', '100'],
  ]);
  assert.equal(result.length, 2);
  assert.equal(result[0].timestamp, 0);
  assert.equal(result[1].close, 12);
});

test('CoinGecko missing market fields and unknown price display as unavailable', () => {
  assert.equal(app.formatPrice(null), '—');
  assert.match(app.formatSignedPrice(-1.25), /^−\$/);
  const result = app.normalizeCoinGeckoMarket({ current_price: 100, price_change_percentage_7d: null,
    price_change_percentage_7d_in_currency: 4.5 }, 'BTC');
  assert.equal(result.price_change_percentage_7d, 4.5);
  assert.equal(result.market_cap, null);
});
