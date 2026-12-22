"""شاخص‌های تکنیکال (بدون وابستگی خارجی).

همه توابع لیستی هم‌طول ورودی برمی‌گردانند؛ جای مقادیر محاسبه‌نشده None است.
همه محاسبات «علّی» هستند (مقدار i فقط از داده‌های تا i ساخته می‌شود).
"""
import math


def sma(values, period):
    out = [None] * len(values)
    for i in range(period - 1, len(values)):
        out[i] = math.fsum(values[i - period + 1:i + 1]) / period
    return out


def ema(values, period):
    """EMA با مقدار اولیه SMA؛ None های ابتدای ورودی را رد می‌کند."""
    out = [None] * len(values)
    start = next((i for i, v in enumerate(values) if v is not None), len(values))
    seed = start + period - 1
    if seed >= len(values):
        return out
    prev = math.fsum(values[start:seed + 1]) / period
    out[seed] = prev
    alpha = 2.0 / (period + 1)
    for i in range(seed + 1, len(values)):
        prev += alpha * (values[i] - prev)
        out[i] = prev
    return out


def _wilder(values, period, start):
    """هموارسازی Wilder از اندیس start."""
    out = [None] * len(values)
    seed = start + period - 1
    if seed >= len(values):
        return out
    prev = math.fsum(values[start:seed + 1]) / period
    out[seed] = prev
    for i in range(seed + 1, len(values)):
        prev = (prev * (period - 1) + values[i]) / period
        out[i] = prev
    return out


def rsi(closes, period=14):
    n = len(closes)
    gains, losses = [0.0] * n, [0.0] * n
    for i in range(1, n):
        diff = closes[i] - closes[i - 1]
        gains[i], losses[i] = max(diff, 0.0), max(-diff, 0.0)
    avg_gain, avg_loss = _wilder(gains, period, 1), _wilder(losses, period, 1)
    out = [None] * n
    for i in range(n):
        g, l = avg_gain[i], avg_loss[i]
        if g is None:
            continue
        if l == 0:
            out[i] = 50.0 if g == 0 else 100.0
        else:
            out[i] = 100.0 - 100.0 / (1.0 + g / l)
    return out


def macd(closes, fast=12, slow=26, signal=9):
    """برمی‌گرداند (خط MACD، خط سیگنال، هیستوگرام)."""
    ef, es = ema(closes, fast), ema(closes, slow)
    line = [None if a is None or b is None else a - b for a, b in zip(ef, es)]
    sig = ema(line, signal)
    hist = [None if s is None else m - s for m, s in zip(line, sig)]
    return line, sig, hist


def bollinger(closes, period=20, num_std=2.0):
    """برمی‌گرداند (میانی، بالا، پایین) با انحراف معیار جامعه."""
    mid = sma(closes, period)
    upper, lower = [None] * len(closes), [None] * len(closes)
    for i in range(period - 1, len(closes)):
        m = mid[i]
        sd = math.sqrt(math.fsum((x - m) ** 2 for x in closes[i - period + 1:i + 1]) / period)
        upper[i], lower[i] = m + num_std * sd, m - num_std * sd
    return mid, upper, lower


def atr(highs, lows, closes, period=14):
    tr = [0.0] * len(closes)
    for i in range(1, len(closes)):
        tr[i] = max(highs[i] - lows[i], abs(highs[i] - closes[i - 1]),
                    abs(lows[i] - closes[i - 1]))
    return _wilder(tr, period, 1)


def adx(highs, lows, closes, period=14):
    """ADX به روش Wilder (قدرت روند، بدون جهت)."""
    n = len(closes)
    tr, plus, minus = [0.0] * n, [0.0] * n, [0.0] * n
    for i in range(1, n):
        up, down = highs[i] - highs[i - 1], lows[i - 1] - lows[i]
        plus[i] = up if up > down and up > 0 else 0.0
        minus[i] = down if down > up and down > 0 else 0.0
        tr[i] = max(highs[i] - lows[i], abs(highs[i] - closes[i - 1]),
                    abs(lows[i] - closes[i - 1]))
    str_, sp, sm = (_wilder(x, period, 1) for x in (tr, plus, minus))
    dx = [0.0] * n
    for i in range(n):
        if str_[i] is None:
            continue
        total = sp[i] + sm[i]
        dx[i] = 100.0 * abs(sp[i] - sm[i]) / total if total else 0.0
    return _wilder(dx, period, period)


def trend_series(candles, step, period):
    """جهت روند هر کندل (+1 بالای EMA، -1 زیر آن) به همراه زمان بسته‌شدن آن."""
    line = ema([c.close for c in candles], period)
    return [(c.time + step, 1 if c.close > v else -1)
            for c, v in zip(candles, line) if v is not None]


def trend_at(series, close_time):
    """جهت آخرین کندلی که تا close_time بسته شده (بدون نگاه به آینده) یا None."""
    if not series:
        return None
    lo, hi = 0, len(series)
    while lo < hi:
        mid = (lo + hi) // 2
        if series[mid][0] <= close_time:
            lo = mid + 1
        else:
            hi = mid
    return series[lo - 1][1] if lo else None


def compute(candles, params, adx_period=14):
    """همه شاخص‌ها را یک‌جا محاسبه می‌کند."""
    closes = [c.close for c in candles]
    highs = [c.high for c in candles]
    lows = [c.low for c in candles]
    volumes = [c.volume for c in candles]
    line, sig, hist = macd(closes, params["macd_fast"], params["macd_slow"],
                           params["macd_signal"])
    mid, upper, lower = bollinger(closes, params["bb_period"], params["bb_std"])
    # میانگین حجمِ کندل‌های قبلی (بدون کندل جاری)
    vol_avg = [None] + sma(volumes, params["volume_period"])[:-1]
    return {
        "close": closes, "high": highs, "low": lows, "volume": volumes,
        "rsi": rsi(closes, params["rsi_period"]),
        "macd": line, "macd_signal": sig, "macd_hist": hist,
        "ema_fast": ema(closes, params["ema_fast"]),
        "ema_slow": ema(closes, params["ema_slow"]),
        "sma_mid": sma(closes, params["sma_mid"]),
        "sma_trend": sma(closes, params["sma_trend"]),
        "bb_mid": mid, "bb_upper": upper, "bb_lower": lower,
        "atr": atr(highs, lows, closes, params["atr_period"]),
        "volume_avg": vol_avg,
        "adx": adx(highs, lows, closes, adx_period),
    }
