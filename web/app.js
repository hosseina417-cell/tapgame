/* CryptoScope PWA: public read-only market data and transparent indicators. */
(() => {
  'use strict';

  const ASSETS = [
    { symbol: 'BTC', id: 'bitcoin', name: 'بیت‌کوین', english: 'Bitcoin' },
    { symbol: 'ETH', id: 'ethereum', name: 'اتریوم', english: 'Ethereum' },
    { symbol: 'BNB', id: 'binancecoin', name: 'بایننس‌کوین', english: 'BNB' },
    { symbol: 'SOL', id: 'solana', name: 'سولانا', english: 'Solana' },
    { symbol: 'XRP', id: 'ripple', name: 'ریپل', english: 'XRP' },
    { symbol: 'ADA', id: 'cardano', name: 'کاردانو', english: 'Cardano' },
    { symbol: 'DOGE', id: 'dogecoin', name: 'دوج‌کوین', english: 'Dogecoin' },
    { symbol: 'TRX', id: 'tron', name: 'ترون', english: 'TRON' },
    { symbol: 'LINK', id: 'chainlink', name: 'چین‌لینک', english: 'Chainlink' },
    { symbol: 'AVAX', id: 'avalanche-2', name: 'آوالانچ', english: 'Avalanche' },
    { symbol: 'DOT', id: 'polkadot', name: 'پولکادات', english: 'Polkadot' },
  ];
  const BINANCE_BASES = ['https://api.binance.com', 'https://api.binance.us'];
  const CACHE_PREFIX = 'cryptoscope-market-v1-';
  const MAX_CANDLES = 180;
  const elements = {};
  let currentSymbol = 'BTC';
  let activeRequest = 0;
  let deferredInstallPrompt = null;
  let chartCandles = [];
  let resizeTimer = null;

  function $(id) {
    if (!elements[id]) elements[id] = document.getElementById(id);
    return elements[id];
  }

  function finiteNumber(value) {
    if (value === null || value === undefined || value === '') return null;
    const number = Number(value);
    return Number.isFinite(number) ? number : null;
  }

  function showStatus(message, state = 'idle') {
    $('status').dataset.state = state;
    $('statusText').textContent = message;
  }

  function localTime(timestamp) {
    const value = finiteNumber(timestamp);
    if (value === null || value <= 0) return 'زمان نامشخص';
    try {
      return new Intl.DateTimeFormat('fa-IR', {
        dateStyle: 'short', timeStyle: 'short',
      }).format(new Date(value));
    } catch (_) {
      return new Date(value).toLocaleString();
    }
  }

  function formatPrice(value) {
    value = finiteNumber(value);
    if (value === null || value <= 0) return '—';
    const decimals = value >= 1000 ? 2 : value >= 1 ? 2 : value >= 0.01 ? 4 : 8;
    return '$' + value.toLocaleString('en-US', {
      minimumFractionDigits: decimals,
      maximumFractionDigits: decimals,
    });
  }

  function formatSignedPrice(value) {
    value = finiteNumber(value);
    if (value === null) return '—';
    if (value < 0) return '−' + formatPrice(Math.abs(value));
    return formatPrice(value);
  }

  function formatLarge(value) {
    value = finiteNumber(value);
    if (value === null || value < 0) return '—';
    const absolute = Math.abs(value);
    const units = [
      { size: 1e12, suffix: 'T' },
      { size: 1e9, suffix: 'B' },
      { size: 1e6, suffix: 'M' },
      { size: 1e3, suffix: 'K' },
    ];
    const unit = units.find((item) => absolute >= item.size);
    return unit
      ? '$' + (value / unit.size).toLocaleString('en-US', { maximumFractionDigits: 2 }) + unit.suffix
      : '$' + value.toLocaleString('en-US', { maximumFractionDigits: 2 });
  }

  function formatSupply(value) {
    value = finiteNumber(value);
    if (value === null || value < 0) return '—';
    const absolute = Math.abs(value);
    const units = [
      { size: 1e12, suffix: 'T' }, { size: 1e9, suffix: 'B' },
      { size: 1e6, suffix: 'M' }, { size: 1e3, suffix: 'K' },
    ];
    const unit = units.find((item) => absolute >= item.size);
    return unit
      ? (value / unit.size).toLocaleString('en-US', { maximumFractionDigits: 2 }) + unit.suffix
      : value.toLocaleString('en-US', { maximumFractionDigits: 4 });
  }

  function formatPercent(value) {
    value = finiteNumber(value);
    if (value === null) return '—';
    return (value > 0 ? '+' : '') + value.toFixed(2) + '%';
  }

  function setText(id, value) {
    $(id).textContent = value === null || value === undefined ? '—' : String(value);
  }

  function setDelta(id, value) {
    const element = $(id);
    const number = finiteNumber(value);
    element.textContent = formatPercent(number);
    element.classList.toggle('positive', number !== null && number > 0);
    element.classList.toggle('negative', number !== null && number < 0);
  }

  function setMetricPrice(id, value) {
    setText(id, formatPrice(value));
  }

  function assetFor(symbol) {
    return ASSETS.find((asset) => asset.symbol === symbol) || ASSETS[0];
  }

  function cacheKey(symbol) {
    return CACHE_PREFIX + symbol;
  }

  function readCache(symbol) {
    try {
      const raw = localStorage.getItem(cacheKey(symbol));
      if (!raw) return null;
      const value = JSON.parse(raw);
      if (!value || typeof value !== 'object' || !value.summary || !Array.isArray(value.candles)) return null;
      return value;
    } catch (_) {
      return null;
    }
  }

  function writeCache(symbol, payload) {
    try {
      localStorage.setItem(cacheKey(symbol), JSON.stringify(payload));
    } catch (_) {
      // The app remains usable when private browsing or storage quota blocks caching.
    }
  }

  async function fetchJson(url, timeoutMs = 12000) {
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), timeoutMs);
    try {
      const response = await fetch(url, {
        method: 'GET',
        mode: 'cors',
        cache: 'no-store',
        signal: controller.signal,
        headers: { Accept: 'application/json' },
      });
      if (!response.ok) {
        if (response.status === 429) throw new Error('سرویس داده موقتاً محدودیت درخواست اعمال کرده است (۴۲۹).');
        throw new Error('پاسخ ناموفق از سرویس داده (HTTP ' + response.status + ').');
      }
      return await response.json();
    } catch (error) {
      if (error && error.name === 'AbortError') throw new Error('پاسخ سرویس داده دیر شد؛ دوباره تلاش کنید.');
      if (error instanceof TypeError) throw new Error('اتصال به سرویس داده برقرار نشد یا دسترسی شبکه محدود است.');
      throw error;
    } finally {
      window.clearTimeout(timeout);
    }
  }

  function normalizeCoinGeckoMarket(row, symbol) {
    if (!row || typeof row !== 'object') throw new Error('ساختار پاسخ بازار معتبر نیست.');
    const price = finiteNumber(row.current_price);
    if (price === null || price <= 0) throw new Error('قیمت معتبر از CoinGecko دریافت نشد.');
    let rank = finiteNumber(row.market_cap_rank);
    if (rank !== null && (!Number.isInteger(rank) || rank <= 0)) rank = null;
    return {
      name: row.name || assetFor(symbol).english,
      symbol,
      current_price: price,
      market_cap: finiteNumber(row.market_cap),
      fully_diluted_valuation: finiteNumber(row.fully_diluted_valuation),
      total_volume: finiteNumber(row.total_volume),
      market_cap_rank: rank,
      circulating_supply: finiteNumber(row.circulating_supply),
      total_supply: finiteNumber(row.total_supply),
      max_supply: finiteNumber(row.max_supply),
      price_change_percentage_24h: finiteNumber(row.price_change_percentage_24h),
      price_change_percentage_7d: finiteNumber(
        row.price_change_percentage_7d !== null && row.price_change_percentage_7d !== undefined
          ? row.price_change_percentage_7d : row.price_change_percentage_7d_in_currency),
      price_change_percentage_30d: finiteNumber(
        row.price_change_percentage_30d !== null && row.price_change_percentage_30d !== undefined
          ? row.price_change_percentage_30d : row.price_change_percentage_30d_in_currency),
      high_24h: finiteNumber(row.high_24h),
      low_24h: finiteNumber(row.low_24h),
    };
  }

  async function fetchCoinGeckoMarket(asset) {
    const query = new URLSearchParams({
      vs_currency: 'usd', ids: asset.id, order: 'market_cap_desc',
      per_page: '1', page: '1', sparkline: 'false',
      price_change_percentage: '24h,7d,30d',
    });
    const rows = await fetchJson('https://api.coingecko.com/api/v3/coins/markets?' + query);
    if (!Array.isArray(rows) || rows.length === 0) throw new Error('CoinGecko داده‌ای برای این دارایی برنگرداند.');
    return normalizeCoinGeckoMarket(rows[0], asset.symbol);
  }

  function normalizeBinanceTicker(row, symbol) {
    const price = row && finiteNumber(row.lastPrice);
    if (price === null || price === undefined || price <= 0) throw new Error('قیمت معتبر از Binance دریافت نشد.');
    return {
      name: assetFor(symbol).english, symbol, current_price: price,
      market_cap: null, fully_diluted_valuation: null,
      total_volume: finiteNumber(row.quoteVolume), market_cap_rank: null,
      circulating_supply: null, total_supply: null, max_supply: null,
      price_change_percentage_24h: finiteNumber(row.priceChangePercent),
      price_change_percentage_7d: null, price_change_percentage_30d: null,
      high_24h: finiteNumber(row.highPrice), low_24h: finiteNumber(row.lowPrice),
    };
  }

  async function fetchBinanceTicker(symbol) {
    const errors = [];
    for (const base of BINANCE_BASES) {
      try {
        const query = new URLSearchParams({ symbol: symbol + 'USDT' });
        const row = await fetchJson(base + '/api/v3/ticker/24hr?' + query);
        return normalizeBinanceTicker(row, symbol);
      } catch (error) { errors.push(error.message); }
    }
    throw new Error(errors[errors.length - 1] || 'تیکر Binance در دسترس نیست.');
  }

  async function fetchMarketSummary(asset) {
    try {
      return { summary: await fetchCoinGeckoMarket(asset), source: 'CoinGecko Markets' };
    } catch (coinGeckoError) {
      try {
        return { summary: await fetchBinanceTicker(asset.symbol), source: 'Binance 24h ticker' };
      } catch (binanceError) {
        throw new Error('قیمت بازار: ' + binanceError.message + '؛ ' + coinGeckoError.message);
      }
    }
  }

  function normalizeBinanceKlines(rows) {
    if (!Array.isArray(rows)) throw new Error('ساختار کندل‌های Binance معتبر نیست.');
    const byTime = new Map();
    for (const row of rows) {
      if (!Array.isArray(row) || row.length < 6) continue;
      const candle = {
        timestamp: finiteNumber(row[0]), open: finiteNumber(row[1]),
        high: finiteNumber(row[2]), low: finiteNumber(row[3]),
        close: finiteNumber(row[4]), volume: finiteNumber(row[5]),
      };
      if (Object.values(candle).some((value) => value === null)) continue;
      if (Math.min(candle.open, candle.high, candle.low, candle.close) <= 0 || candle.volume < 0) continue;
      if (candle.high < Math.max(candle.open, candle.close, candle.low)
        || candle.low > Math.min(candle.open, candle.close)) continue;
      byTime.set(candle.timestamp, candle);
    }
    const result = Array.from(byTime.values()).sort((a, b) => a.timestamp - b.timestamp);
    if (!result.length) throw new Error('کندل معتبر از Binance دریافت نشد.');
    return result;
  }

  async function fetchBinanceCandles(symbol) {
    const errors = [];
    for (const base of BINANCE_BASES) {
      try {
        const query = new URLSearchParams({ symbol: symbol + 'USDT', interval: '1d', limit: String(MAX_CANDLES) });
        const rows = await fetchJson(base + '/api/v3/klines?' + query);
        return normalizeBinanceKlines(rows);
      } catch (error) { errors.push(error.message); }
    }
    throw new Error(errors[errors.length - 1] || 'کندل‌های Binance در دسترس نیستند.');
  }

  function normalizeCoinGeckoOhlc(rows) {
    if (!Array.isArray(rows)) throw new Error('ساختار کندل‌های CoinGecko معتبر نیست.');
    const byTime = new Map();
    for (const row of rows) {
      if (!Array.isArray(row) || row.length < 5) continue;
      const [timestamp, open, high, low, close] = row.slice(0, 5).map(finiteNumber);
      if ([timestamp, open, high, low, close].some((value) => value === null)) continue;
      if (Math.min(open, high, low, close) <= 0 || high < Math.max(open, close, low) || low > Math.min(open, close)) continue;
      byTime.set(timestamp, { timestamp, open, high, low, close, volume: 0 });
    }
    const result = Array.from(byTime.values()).sort((a, b) => a.timestamp - b.timestamp);
    if (!result.length) throw new Error('کندل معتبر از CoinGecko دریافت نشد.');
    return result;
  }

  async function fetchCoinGeckoCandles(asset) {
    const query = new URLSearchParams({ vs_currency: 'usd', days: '180' });
    const rows = await fetchJson('https://api.coingecko.com/api/v3/coins/' + encodeURIComponent(asset.id) + '/ohlc?' + query);
    return normalizeCoinGeckoOhlc(rows);
  }

  async function fetchCandles(asset) {
    try {
      return { candles: await fetchBinanceCandles(asset.symbol), source: 'Binance Spot' };
    } catch (binanceError) {
      try {
        return { candles: await fetchCoinGeckoCandles(asset), source: 'CoinGecko OHLC' };
      } catch (coinGeckoError) {
        throw new Error('کندل روزانه: ' + coinGeckoError.message + '؛ ' + binanceError.message);
      }
    }
  }

  function changeFromCandles(candles, days) {
    if (!Array.isArray(candles) || candles.length < days + 1) return null;
    const latest = candles[candles.length - 1].close;
    const previous = candles[candles.length - 1 - days].close;
    return previous > 0 ? (latest / previous - 1) * 100 : null;
  }

  async function fetchAsset(asset, previousCache) {
    const [marketResult, candleResult] = await Promise.allSettled([
      fetchMarketSummary(asset), fetchCandles(asset),
    ]);
    const now = Date.now();
    const warnings = [];
    let summary;
    let marketSource;
    let marketFetchedAt;
    if (marketResult.status === 'fulfilled') {
      summary = marketResult.value.summary;
      marketSource = marketResult.value.source;
      marketFetchedAt = now;
    } else if (previousCache && previousCache.summary) {
      summary = previousCache.summary;
      marketSource = (previousCache.marketSource || 'ذخیره‌شده') + ' · ذخیره‌شده';
      marketFetchedAt = previousCache.marketFetchedAt || previousCache.fetchedAt || null;
      warnings.push('قیمت تازه دریافت نشد؛ از دادهٔ ذخیره‌شده استفاده شد.');
    } else {
      summary = null;
      warnings.push(marketResult.reason.message || 'قیمت بازار دریافت نشد.');
    }

    let candles;
    let candleSource;
    let candleFetchedAt;
    if (candleResult.status === 'fulfilled') {
      candles = candleResult.value.candles.slice(-MAX_CANDLES);
      candleSource = candleResult.value.source;
      candleFetchedAt = now;
    } else if (previousCache && Array.isArray(previousCache.candles) && previousCache.candles.length) {
      candles = previousCache.candles;
      candleSource = (previousCache.candleSource || 'ذخیره‌شده') + ' · ذخیره‌شده';
      candleFetchedAt = previousCache.candleFetchedAt || previousCache.fetchedAt || null;
      warnings.push('کندل تازه دریافت نشد؛ از کندل‌های ذخیره‌شده استفاده شد.');
    } else {
      candles = [];
      warnings.push(candleResult.reason.message || 'کندل دریافت نشد.');
    }

    if (!summary && candles.length) {
      const last = candles[candles.length - 1];
      summary = {
        name: asset.english, symbol: asset.symbol, current_price: last.close,
        market_cap: null, fully_diluted_valuation: null, total_volume: null,
        market_cap_rank: null, circulating_supply: null, total_supply: null,
        max_supply: null, price_change_percentage_24h: null,
        price_change_percentage_7d: null, price_change_percentage_30d: null,
        high_24h: null, low_24h: null,
      };
      marketSource = candleSource;
      marketFetchedAt = candleFetchedAt;
      warnings.push('قیمت آخرین کندل جایگزین قیمت لحظه‌ای شده است.');
    }
    if (!summary) throw new Error(warnings.join(' '));

    if (summary.price_change_percentage_7d === null) {
      summary.price_change_percentage_7d = changeFromCandles(candles, 7);
    }
    if (summary.price_change_percentage_30d === null) {
      summary.price_change_percentage_30d = changeFromCandles(candles, 30);
    }
    return {
      symbol: asset.symbol,
      summary,
      candles,
      marketSource: marketSource || 'نامشخص',
      candleSource: candleSource || 'در دسترس نیست',
      marketFetchedAt,
      candleFetchedAt,
      fetchedAt: now,
      warnings,
    };
  }

  function validCandles(input) {
    const byTime = new Map();
    for (const row of Array.isArray(input) ? input : []) {
      if (!row || typeof row !== 'object') continue;
      const candle = {
        timestamp: finiteNumber(row.timestamp), open: finiteNumber(row.open),
        high: finiteNumber(row.high), low: finiteNumber(row.low),
        close: finiteNumber(row.close), volume: finiteNumber(row.volume),
      };
      if ([candle.timestamp, candle.open, candle.high, candle.low, candle.close].some((value) => value === null)) continue;
      if (Math.min(candle.open, candle.high, candle.low, candle.close) <= 0) continue;
      if (candle.high < Math.max(candle.open, candle.close, candle.low)
        || candle.low > Math.min(candle.open, candle.close)) continue;
      candle.volume = Math.max(0, candle.volume || 0);
      byTime.set(candle.timestamp, candle);
    }
    return Array.from(byTime.values()).sort((a, b) => a.timestamp - b.timestamp);
  }

  function mean(values) {
    if (!values.length) return null;
    return values.reduce((sum, value) => sum + value, 0) / values.length;
  }

  function sma(values, period) {
    if (period <= 0 || values.length < period) return null;
    return mean(values.slice(-period));
  }

  function emaSeries(values, period) {
    if (!values.length || period <= 0) return [];
    const multiplier = 2 / (period + 1);
    const result = [values[0]];
    for (let index = 1; index < values.length; index += 1) {
      result.push(values[index] * multiplier + result[index - 1] * (1 - multiplier));
    }
    return result;
  }

  function rsi(closes, period = 14) {
    if (period <= 0 || closes.length < period + 1) return null;
    let gain = 0;
    let loss = 0;
    for (let index = 1; index <= period; index += 1) {
      const change = closes[index] - closes[index - 1];
      gain += Math.max(change, 0);
      loss += Math.max(-change, 0);
    }
    let averageGain = gain / period;
    let averageLoss = loss / period;
    for (let index = period + 1; index < closes.length; index += 1) {
      const change = closes[index] - closes[index - 1];
      averageGain = (averageGain * (period - 1) + Math.max(change, 0)) / period;
      averageLoss = (averageLoss * (period - 1) + Math.max(-change, 0)) / period;
    }
    if (averageLoss === 0) return averageGain === 0 ? 50 : 100;
    if (averageGain === 0) return 0;
    const relativeStrength = averageGain / averageLoss;
    return 100 - (100 / (1 + relativeStrength));
  }

  function calculateTechnical(input) {
    const candles = validCandles(input);
    if (!candles.length) return { available: false, candleCount: 0, score: 0, factors: 0, bias: 'neutral', reasons: [], warnings: [] };

    const closes = candles.map((candle) => candle.close);
    const volumes = candles.map((candle) => candle.volume);
    const last = candles[candles.length - 1];
    const sma20 = sma(closes, 20);
    const sma50 = sma(closes, 50);
    const rsi14 = rsi(closes, 14);
    const macdValues = [];
    let macd = null;
    let macdSignal = null;
    let macdHistogram = null;
    if (closes.length >= 26) {
      const fast = emaSeries(closes, 12);
      const slow = emaSeries(closes, 26);
      for (let index = 0; index < closes.length; index += 1) macdValues.push(fast[index] - slow[index]);
      const signal = emaSeries(macdValues, 9);
      macd = macdValues[macdValues.length - 1];
      macdSignal = signal[signal.length - 1];
      macdHistogram = macd - macdSignal;
    }

    let atr14 = null;
    if (candles.length >= 15) {
      const ranges = [];
      for (let index = 1; index < candles.length; index += 1) {
        const current = candles[index];
        const previousClose = candles[index - 1].close;
        ranges.push(Math.max(
          current.high - current.low,
          Math.abs(current.high - previousClose),
          Math.abs(current.low - previousClose),
        ));
      }
      atr14 = mean(ranges.slice(-14));
    }

    const priorVolumes = volumes.slice(-21, -1).filter((value) => value > 0);
    const volumeRatio = last.volume > 0 && priorVolumes.length
      ? last.volume / mean(priorVolumes) : null;
    const recent = candles.slice(-20);
    const support = Math.min(...recent.map((candle) => candle.low));
    const resistance = Math.max(...recent.map((candle) => candle.high));
    const previousClose = closes.length > 1 ? closes[closes.length - 2] : null;
    const changePct = previousClose ? (last.close / previousClose - 1) * 100 : null;

    let score = 0;
    let factors = 0;
    const reasons = [];
    const warnings = [];
    if (sma20 !== null) {
      factors += 1;
      if (last.close > sma20) { score += 1; reasons.push('price_above_sma20'); }
      else if (last.close < sma20) { score -= 1; reasons.push('price_below_sma20'); }
      else reasons.push('price_at_sma20');
    }
    if (sma20 !== null && sma50 !== null) {
      factors += 1;
      if (sma20 > sma50) { score += 1; reasons.push('sma20_above_sma50'); }
      else if (sma20 < sma50) { score -= 1; reasons.push('sma20_below_sma50'); }
      else reasons.push('sma20_equals_sma50');
    }
    if (rsi14 !== null) {
      factors += 1;
      if (rsi14 >= 55 && rsi14 < 70) { score += 1; reasons.push('rsi_positive_momentum'); }
      else if (rsi14 > 30 && rsi14 <= 45) { score -= 1; reasons.push('rsi_negative_momentum'); }
      else if (rsi14 >= 70) warnings.push('rsi_overbought');
      else if (rsi14 <= 30) warnings.push('rsi_oversold');
      else reasons.push('rsi_neutral');
    }
    if (macdHistogram !== null) {
      factors += 1;
      if (macdHistogram > 0) { score += 1; reasons.push('macd_positive'); }
      else if (macdHistogram < 0) { score -= 1; reasons.push('macd_negative'); }
      else reasons.push('macd_neutral');
    }
    if (volumeRatio !== null && changePct !== null) {
      factors += 1;
      if (volumeRatio >= 1.5 && changePct >= 0) { score += 1; reasons.push('volume_confirms_rise'); }
      else if (volumeRatio >= 1.5) { score -= 1; reasons.push('volume_confirms_fall'); }
      else reasons.push('volume_not_elevated');
    }

    const relativeScore = factors ? score / factors : 0;
    let bias = 'neutral';
    if (factors && relativeScore >= 0.60) bias = 'strong_positive';
    else if (factors && relativeScore >= 0.20) bias = 'positive';
    else if (factors && relativeScore <= -0.60) bias = 'strong_negative';
    else if (factors && relativeScore <= -0.20) bias = 'negative';
    return {
      available: true, candleCount: candles.length, latestClose: last.close,
      changePct, sma20, sma50, rsi14, macd, macdSignal, macdHistogram,
      atr14, volumeRatio, support, resistance, score, factors, relativeScore,
      bias, reasons, warnings,
    };
  }

  function calculateFundamentals(summary) {
    const marketCap = finiteNumber(summary.market_cap);
    const volume = finiteNumber(summary.total_volume);
    const circulating = finiteNumber(summary.circulating_supply);
    const maximum = finiteNumber(summary.max_supply);
    const total = finiteNumber(summary.total_supply);
    const volumeToCap = marketCap > 0 && volume !== null ? volume / marketCap * 100 : null;
    const circulatingToMax = maximum > 0 && circulating !== null ? circulating / maximum * 100 : null;
    let liquidityBand = 'unavailable';
    if (volumeToCap !== null) liquidityBand = volumeToCap >= 5 ? 'high' : volumeToCap >= 1 ? 'medium' : 'low';
    return {
      marketCap, volume, rank: finiteNumber(summary.market_cap_rank),
      fdv: finiteNumber(summary.fully_diluted_valuation),
      circulating, total, maximum, volumeToCap, circulatingToMax, liquidityBand,
    };
  }

  const TECH_TEXT = {
    price_above_sma20: 'قیمت پایانی بالاتر از SMA20 است.',
    price_below_sma20: 'قیمت پایانی پایین‌تر از SMA20 است.',
    price_at_sma20: 'قیمت پایانی نزدیک SMA20 است؛ این بررسی امتیازی ندارد.',
    sma20_above_sma50: 'SMA20 بالاتر از SMA50 است.',
    sma20_below_sma50: 'SMA20 پایین‌تر از SMA50 است.',
    sma20_equals_sma50: 'SMA20 و SMA50 تقریباً برابرند.',
    rsi_positive_momentum: 'RSI در بازهٔ مومنتوم مثبت است؛ به‌تنهایی سیگنال خرید نیست.',
    rsi_negative_momentum: 'RSI در بازهٔ مومنتوم ضعیف قرار دارد.',
    rsi_neutral: 'RSI در محدودهٔ میانی است.',
    macd_positive: 'هیستوگرام MACD مثبت است.',
    macd_negative: 'هیستوگرام MACD منفی است.',
    macd_neutral: 'هیستوگرام MACD نزدیک صفر است.',
    volume_confirms_rise: 'حجم اخیر بالاتر از مبنا و تغییر کندل مثبت بوده است.',
    volume_confirms_fall: 'حجم اخیر بالاتر از مبنا و تغییر کندل منفی بوده است.',
    volume_not_elevated: 'حجم اخیر جهش معناداری نسبت به مبنا ندارد.',
  };
  const WARNING_TEXT = {
    rsi_overbought: 'RSI بالای ۷۰ است؛ مومنتوم داغ، ادامهٔ رشد را تضمین نمی‌کند.',
    rsi_oversold: 'RSI زیر ۳۰ است؛ اشباع فروش به‌معنی بازگشت قطعی نیست.',
  };
  const BIAS_TEXT = {
    strong_positive: 'گرایش محاسباتی صعودی پررنگ',
    positive: 'تمایل محاسباتی صعودی',
    neutral: 'خنثی یا متناقض',
    negative: 'تمایل محاسباتی نزولی',
    strong_negative: 'گرایش محاسباتی نزولی پررنگ',
  };

  function replaceNotes(id, items) {
    const list = $(id);
    list.replaceChildren();
    for (const text of items) {
      const item = document.createElement('li');
      item.textContent = text;
      list.appendChild(item);
    }
  }

  function renderTechnical(result) {
    const pill = $('biasPill');
    pill.classList.remove('positive', 'negative', 'neutral');
    if (!result.available) {
      pill.textContent = 'دادهٔ ناکافی';
      pill.classList.add('neutral');
      setText('scoreLine', 'برای محاسبه، کندل‌های معتبر بیشتری لازم است.');
      for (const id of ['rsi', 'sma20', 'sma50', 'macd', 'atr', 'volumeRatio', 'support', 'resistance']) setText(id, '—');
      replaceNotes('technicalNotes', ['دادهٔ تکنیکال در دسترس نیست؛ شاخص‌ها حدس زده نمی‌شوند.']);
      return;
    }
    pill.textContent = BIAS_TEXT[result.bias] || BIAS_TEXT.neutral;
    pill.classList.add(result.bias.includes('positive') ? 'positive' : result.bias.includes('negative') ? 'negative' : 'neutral');
    setText('scoreLine', 'امتیاز خام: ' + (result.score > 0 ? '+' : '') + result.score + ' از ' + result.factors + ' بررسی در دسترس؛ این امتیاز احتمال نیست.');
    setText('rsi', result.rsi14 === null ? '—' : result.rsi14.toFixed(1));
    setMetricPrice('sma20', result.sma20);
    setMetricPrice('sma50', result.sma50);
    setText('macd', formatSignedPrice(result.macdHistogram));
    setMetricPrice('atr', result.atr14);
    setText('volumeRatio', result.volumeRatio === null ? '—' : result.volumeRatio.toFixed(2) + '×');
    setMetricPrice('support', result.support);
    setMetricPrice('resistance', result.resistance);
    const notes = result.reasons.map((key) => TECH_TEXT[key]).filter(Boolean);
    notes.push(...result.warnings.map((key) => WARNING_TEXT[key]).filter(Boolean));
    if (result.candleCount < 50) notes.push('کمتر از ۵۰ کندل در دسترس است؛ SMA50 نمایش داده نمی‌شود.');
    notes.push('کندل روز جاری ممکن است هنوز کامل نشده باشد؛ شاخص‌ها با دریافت داده تغییر می‌کنند.');
    replaceNotes('technicalNotes', notes);
  }

  function renderFundamentals(result) {
    setText('rank', result.rank && result.rank > 0 ? '#' + Math.round(result.rank) : '—');
    setText('marketCap', formatLarge(result.marketCap));
    setText('volume', formatLarge(result.volume));
    setText('volumeCap', formatPercent(result.volumeToCap));
    setText('circulating', formatSupply(result.circulating));
    setText('circulatingMax', formatPercent(result.circulatingToMax));
    setText('fdv', formatLarge(result.fdv));
    setText('totalSupply', formatSupply(result.total));

    const notes = [];
    if (!result.rank || result.marketCap === null) {
      notes.push('رتبه و ارزش بازار در منبع فعلی موجود نیست؛ ممکن است دادهٔ جایگزین Binance نمایش داده شده باشد.');
    } else {
      notes.push('رتبه و ارزش بازار شاخص اندازه‌اند و کیفیت یا امنیت پروژه را تضمین نمی‌کنند.');
    }
    if (result.volumeToCap === null) {
      notes.push('نسبت حجم به ارزش بازار محاسبه نشد؛ دادهٔ نقدشوندگی در منبع فعلی موجود نیست.');
    } else if (result.liquidityBand === 'high') {
      notes.push('نسبت حجم گزارش‌شده بالا است؛ این شاخص عمق دفتر سفارش یا قابلیت اجرای معامله را تضمین نمی‌کند.');
    } else if (result.liquidityBand === 'medium') {
      notes.push('نسبت حجم به ارزش بازار در بازهٔ میانی است؛ لغزش واقعی جداگانه سنجیده نشده.');
    } else {
      notes.push('نسبت حجم گزارش‌شده پایین است؛ لغزش قیمت می‌تواند زیاد باشد.');
    }
    if (result.circulatingToMax !== null) {
      notes.push('حدود ' + result.circulatingToMax.toFixed(1) + '٪ از سقف عرضه در گردش گزارش شده؛ زمان‌بندی آزادسازی بررسی نشده است.');
    } else if (result.maximum === null) {
      notes.push('حداکثر عرضه در منبع عمومی اعلام نشده یا در دسترس نیست.');
    }
    if (result.marketCap === null) notes.push('ارزش بازار، FDV و عرضه به منبع CoinGecko وابسته‌اند و در دادهٔ جایگزین ممکن است خالی باشند.');
    replaceNotes('fundamentalNotes', notes);
  }

  function renderPayload(payload, fromCache = false) {
    const asset = assetFor(payload.symbol || currentSymbol);
    const summary = payload.summary || {};
    const candles = validCandles(payload.candles);
    $('coinTitle').replaceChildren();
    const title = document.createTextNode(asset.name + ' ');
    const symbol = document.createElement('span');
    symbol.textContent = asset.symbol;
    $('coinTitle').append(title, symbol);
    setText('price', formatPrice(summary.current_price || (candles.length ? candles[candles.length - 1].close : null)));
    setDelta('change24', summary.price_change_percentage_24h);
    setDelta('change7', summary.price_change_percentage_7d);
    setDelta('change30', summary.price_change_percentage_30d);
    const high = formatPrice(summary.high_24h);
    const low = formatPrice(summary.low_24h);
    setText('range24', 'بیشینه / کمینهٔ ۲۴ ساعت: ' + high + ' / ' + low);
    setText('sourceTag', (payload.marketSource || 'منبع بازار') + (fromCache ? ' · ذخیره‌شده' : ''));
    setText('chartCount', candles.length + ' کندل · ' + (payload.candleSource || 'منبع نامشخص') + (fromCache ? ' · ذخیره‌شده' : ''));
    chartCandles = candles;
    drawChart();
    renderTechnical(calculateTechnical(candles));
    renderFundamentals(calculateFundamentals(summary));
  }

  async function loadCurrentAsset() {
    const asset = assetFor($('assetSelect').value);
    currentSymbol = asset.symbol;
    const requestId = ++activeRequest;
    const cached = readCache(asset.symbol);
    if (cached) {
      renderPayload(cached, true);
      showStatus('نمایش نسخهٔ ذخیره‌شده از ' + localTime(cached.fetchedAt) + '؛ در حال دریافت دادهٔ تازه…', 'warning');
    } else {
      $('coinTitle').textContent = asset.name + ' ' + asset.symbol;
      setText('price', '—');
      for (const id of ['change24', 'change7', 'change30']) setDelta(id, null);
      setText('range24', 'بیشینه / کمینهٔ ۲۴ ساعت: —');
      setText('sourceTag', 'در حال دریافت…');
      setText('chartCount', '—');
      chartCandles = [];
      drawChart();
      renderTechnical({ available: false });
      renderFundamentals(calculateFundamentals({}));
      showStatus('در حال دریافت قیمت و کندل‌های روزانه…', 'loading');
    }
    $('refreshButton').disabled = true;
    $('refreshButton').classList.add('busy');

    try {
      const payload = await fetchAsset(asset, cached);
      if (requestId !== activeRequest) return;
      renderPayload(payload, false);
      writeCache(asset.symbol, payload);
      if (payload.warnings && payload.warnings.length) {
        showStatus('بروزرسانی با محدودیت: ' + payload.warnings.join(' ')
          + ' زمان دریافت بازار: ' + localTime(payload.marketFetchedAt) + '.', 'warning');
      } else {
        showStatus('تازه شد ' + localTime(payload.fetchedAt)
          + ' · بازار: ' + payload.marketSource + ' · کندل: ' + payload.candleSource, 'success');
      }
    } catch (error) {
      if (requestId !== activeRequest) return;
      const fallback = readCache(asset.symbol);
      if (fallback) {
        renderPayload(fallback, true);
        showStatus('اتصال زنده ناموفق؛ دادهٔ ذخیره‌شده از ' + localTime(fallback.fetchedAt)
          + ' نمایش داده می‌شود. ' + (error.message || ''), 'warning');
      } else {
        showStatus('دریافت ناموفق: ' + (error.message || 'خطای ناشناختهٔ شبکه'), 'error');
      }
    } finally {
      if (requestId === activeRequest) {
        $('refreshButton').disabled = false;
        $('refreshButton').classList.remove('busy');
      }
    }
  }

  function compactPrice(value) {
    if (!Number.isFinite(value)) return '';
    if (value >= 1e6) return '$' + (value / 1e6).toFixed(1) + 'M';
    if (value >= 1e3) return '$' + (value / 1e3).toFixed(1) + 'K';
    if (value >= 1) return '$' + value.toFixed(0);
    if (value >= 0.01) return '$' + value.toFixed(2);
    return '$' + value.toPrecision(2);
  }

  function drawChart() {
    const canvas = $('priceChart');
    const box = canvas.getBoundingClientRect();
    const width = box.width;
    const height = box.height;
    if (!width || !height) return;
    const ratio = Math.min(window.devicePixelRatio || 1, 3);
    canvas.width = Math.round(width * ratio);
    canvas.height = Math.round(height * ratio);
    const context = canvas.getContext('2d');
    context.setTransform(ratio, 0, 0, ratio, 0, 0);
    context.clearRect(0, 0, width, height);
    const candles = chartCandles.filter((candle) => Number.isFinite(candle.close) && candle.close > 0);
    $('chartEmpty').hidden = candles.length > 1;
    if (candles.length < 2) return;

    const padding = { top: 14, right: 61, bottom: 24, left: 7 };
    const plotWidth = Math.max(10, width - padding.left - padding.right);
    const plotHeight = Math.max(10, height - padding.top - padding.bottom);
    const closes = candles.map((candle) => candle.close);
    let low = Math.min(...closes);
    let high = Math.max(...closes);
    if (high === low) { high += high * .01 || 1; low -= low * .01 || 1; }
    const gap = (high - low) * .07;
    low = Math.max(0, low - gap);
    high += gap;
    const xAt = (index) => padding.left + plotWidth * index / (candles.length - 1);
    const yAt = (value) => padding.top + plotHeight * (1 - (value - low) / (high - low));

    context.font = '10px Vazirmatn, sans-serif';
    context.textAlign = 'left';
    context.textBaseline = 'middle';
    for (let index = 0; index <= 4; index += 1) {
      const y = padding.top + plotHeight * index / 4;
      context.beginPath();
      context.strokeStyle = 'rgba(154, 177, 202, .11)';
      context.lineWidth = 1;
      context.moveTo(padding.left, y);
      context.lineTo(padding.left + plotWidth, y);
      context.stroke();
      const value = high - (high - low) * index / 4;
      context.fillStyle = '#70859b';
      context.fillText(compactPrice(value), padding.left + plotWidth + 8, y);
    }

    const gradient = context.createLinearGradient(0, padding.top, 0, padding.top + plotHeight);
    gradient.addColorStop(0, 'rgba(75, 211, 195, .22)');
    gradient.addColorStop(1, 'rgba(75, 211, 195, 0)');
    context.beginPath();
    context.moveTo(xAt(0), yAt(closes[0]));
    for (let index = 1; index < closes.length; index += 1) context.lineTo(xAt(index), yAt(closes[index]));
    context.lineTo(xAt(closes.length - 1), padding.top + plotHeight);
    context.lineTo(xAt(0), padding.top + plotHeight);
    context.closePath();
    context.fillStyle = gradient;
    context.fill();

    context.beginPath();
    context.moveTo(xAt(0), yAt(closes[0]));
    for (let index = 1; index < closes.length; index += 1) context.lineTo(xAt(index), yAt(closes[index]));
    context.strokeStyle = '#4bd3c3';
    context.lineWidth = 2;
    context.lineJoin = 'round';
    context.lineCap = 'round';
    context.stroke();

    const lastX = xAt(closes.length - 1);
    const lastY = yAt(closes[closes.length - 1]);
    context.beginPath();
    context.arc(lastX, lastY, 3.5, 0, Math.PI * 2);
    context.fillStyle = '#41d49a';
    context.fill();
  }

  function populateAssets() {
    const select = $('assetSelect');
    for (const asset of ASSETS) {
      const option = document.createElement('option');
      option.value = asset.symbol;
      option.textContent = asset.name + ' · ' + asset.symbol;
      select.appendChild(option);
    }
    try {
      const last = localStorage.getItem('cryptoscope-last-symbol');
      if (ASSETS.some((asset) => asset.symbol === last)) currentSymbol = last;
    } catch (_) { /* Storage can be disabled. */ }
    select.value = currentSymbol;
  }

  function bindEvents() {
    $('assetSelect').addEventListener('change', () => {
      try { localStorage.setItem('cryptoscope-last-symbol', $('assetSelect').value); } catch (_) { /* no-op */ }
      loadCurrentAsset();
    });
    $('refreshButton').addEventListener('click', loadCurrentAsset);
    $('installButton').addEventListener('click', async () => {
      if (!deferredInstallPrompt) return;
      deferredInstallPrompt.prompt();
      await deferredInstallPrompt.userChoice.catch(() => null);
      deferredInstallPrompt = null;
      $('installButton').hidden = true;
    });
    window.addEventListener('resize', () => {
      window.clearTimeout(resizeTimer);
      resizeTimer = window.setTimeout(drawChart, 100);
    }, { passive: true });
    window.addEventListener('beforeinstallprompt', (event) => {
      event.preventDefault();
      deferredInstallPrompt = event;
      $('installButton').hidden = false;
    });
    window.addEventListener('appinstalled', () => {
      $('installButton').hidden = true;
      showStatus('برنامه به صفحهٔ اصلی دستگاه اضافه شد.', 'success');
    });
  }

  async function registerWorker() {
    if (!('serviceWorker' in navigator)) return;
    try { await navigator.serviceWorker.register('./sw.js', { scope: './' }); }
    catch (_) { /* Live data and the app still work without offline shell caching. */ }
  }

  function start() {
    populateAssets();
    bindEvents();
    loadCurrentAsset();
    window.setInterval(() => {
      if (!document.hidden) loadCurrentAsset();
    }, 5 * 60 * 1000);
    registerWorker();
  }

  if (typeof module !== 'undefined' && module.exports) {
    module.exports = {
      normalizeCoinGeckoMarket,
      normalizeBinanceTicker,
      normalizeBinanceKlines,
      normalizeCoinGeckoOhlc,
      calculateTechnical,
      calculateFundamentals,
      formatPrice,
      formatSignedPrice,
    };
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start, { once: true });
  else start();
})();
