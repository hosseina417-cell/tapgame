# -*- coding: utf-8 -*-
"""Pure, dependency-free technical and market-fundamental calculations.

This module deliberately produces descriptive indicators rather than trade
instructions.  It is kept free of Kivy/network imports so the calculations can
be tested on desktop and in CI.
"""
from __future__ import annotations

import math
from statistics import mean


def _number(value):
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return result if math.isfinite(result) else None


def _valid_candles(candles):
    """Return valid, unique candles sorted by timestamp.

    Expected candle keys are timestamp, open, high, low, close and volume.
    Invalid rows are ignored instead of poisoning the indicator calculations.
    """
    by_time = {}
    for row in candles or []:
        if not isinstance(row, dict):
            continue
        values = {key: _number(row.get(key)) for key in
                  ("timestamp", "open", "high", "low", "close", "volume")}
        if any(values[key] is None for key in
               ("timestamp", "open", "high", "low", "close")):
            continue
        if min(values["open"], values["high"], values["low"], values["close"]) <= 0:
            continue
        if (values["high"] < max(values["open"], values["close"], values["low"])
                or values["low"] > min(values["open"], values["close"])):
            continue
        values["volume"] = max(0.0, values["volume"] or 0.0)
        by_time[values["timestamp"]] = values
    return [by_time[key] for key in sorted(by_time)]


def simple_moving_average(values, period):
    values = list(values or [])
    if period <= 0 or len(values) < period:
        return None
    return mean(values[-period:])


def _ema_series(values, period):
    values = list(values or [])
    if not values or period <= 0:
        return []
    alpha = 2.0 / (period + 1.0)
    result = [float(values[0])]
    for value in values[1:]:
        result.append(float(value) * alpha + result[-1] * (1.0 - alpha))
    return result


def exponential_moving_average(values, period):
    series = _ema_series(values, period)
    return series[-1] if len(series) >= period else None


def relative_strength_index(closes, period=14):
    """Wilder RSI. Flat data returns 50; one-way data returns 0 or 100."""
    closes = [_number(value) for value in (closes or [])]
    if period <= 0 or len(closes) < period + 1 or any(v is None for v in closes):
        return None
    changes = [closes[i] - closes[i - 1] for i in range(1, len(closes))]
    gains = [max(change, 0.0) for change in changes]
    losses = [max(-change, 0.0) for change in changes]
    average_gain = mean(gains[:period])
    average_loss = mean(losses[:period])
    for index in range(period, len(changes)):
        average_gain = ((average_gain * (period - 1)) + gains[index]) / period
        average_loss = ((average_loss * (period - 1)) + losses[index]) / period
    if average_loss == 0:
        return 50.0 if average_gain == 0 else 100.0
    if average_gain == 0:
        return 0.0
    relative_strength = average_gain / average_loss
    return 100.0 - (100.0 / (1.0 + relative_strength))


def _atr(candles, period=14):
    if len(candles) < period + 1:
        return None
    true_ranges = []
    for index in range(1, len(candles)):
        current = candles[index]
        previous_close = candles[index - 1]["close"]
        true_ranges.append(max(
            current["high"] - current["low"],
            abs(current["high"] - previous_close),
            abs(current["low"] - previous_close),
        ))
    return mean(true_ranges[-period:]) if len(true_ranges) >= period else None


def analyze_technical(candles):
    """Calculate trend indicators and a transparent, non-predictive bias score.

    The score is a count of simple directional checks, not a probability or a
    buy/sell recommendation. ``factor_count`` shows how many checks were
    available for the supplied history.
    """
    valid = _valid_candles(candles)
    if not valid:
        return {
            "available": False,
            "candle_count": 0,
            "score": 0,
            "factor_count": 0,
            "bias": "neutral",
            "reasons": [],
            "warnings": [],
        }

    closes = [candle["close"] for candle in valid]
    volumes = [candle["volume"] for candle in valid]
    last = valid[-1]
    sma20 = simple_moving_average(closes, 20)
    sma50 = simple_moving_average(closes, 50)
    ema12 = exponential_moving_average(closes, 12)
    ema26 = exponential_moving_average(closes, 26)
    rsi14 = relative_strength_index(closes, 14)

    macd_series = []
    macd_histogram = None
    macd_line = None
    macd_signal = None
    if len(closes) >= 26:
        fast = _ema_series(closes, 12)
        slow = _ema_series(closes, 26)
        macd_series = [fast[i] - slow[i] for i in range(len(closes))]
        signal_series = _ema_series(macd_series, 9)
        macd_line = macd_series[-1]
        macd_signal = signal_series[-1]
        macd_histogram = macd_line - macd_signal

    atr14 = _atr(valid, 14)
    volume_ratio = None
    if len(volumes) >= 2 and volumes[-1] > 0:
        reference = [value for value in volumes[-21:-1] if value > 0]
        if reference:
            volume_ratio = volumes[-1] / mean(reference)

    recent = valid[-20:]
    support = min(candle["low"] for candle in recent)
    resistance = max(candle["high"] for candle in recent)
    prior_close = closes[-2] if len(closes) > 1 else None
    change_pct = ((last["close"] / prior_close) - 1.0) * 100.0 if prior_close else None

    score = 0
    factors = 0
    reasons = []
    warnings = []

    if sma20 is not None:
        factors += 1
        if last["close"] > sma20:
            score += 1
            reasons.append("price_above_sma20")
        elif last["close"] < sma20:
            score -= 1
            reasons.append("price_below_sma20")
        else:
            reasons.append("price_at_sma20")
    if sma20 is not None and sma50 is not None:
        factors += 1
        if sma20 > sma50:
            score += 1
            reasons.append("sma20_above_sma50")
        elif sma20 < sma50:
            score -= 1
            reasons.append("sma20_below_sma50")
        else:
            reasons.append("sma20_equals_sma50")
    if rsi14 is not None:
        factors += 1
        if 55.0 <= rsi14 < 70.0:
            score += 1
            reasons.append("rsi_positive_momentum")
        elif 30.0 < rsi14 <= 45.0:
            score -= 1
            reasons.append("rsi_negative_momentum")
        elif rsi14 >= 70.0:
            warnings.append("rsi_overbought")
        elif rsi14 <= 30.0:
            warnings.append("rsi_oversold")
        else:
            reasons.append("rsi_neutral")
    if macd_histogram is not None:
        factors += 1
        if macd_histogram > 0:
            score += 1
            reasons.append("macd_positive")
        elif macd_histogram < 0:
            score -= 1
            reasons.append("macd_negative")
        else:
            reasons.append("macd_neutral")
    if volume_ratio is not None and change_pct is not None:
        factors += 1
        if volume_ratio >= 1.5:
            if change_pct >= 0:
                score += 1
                reasons.append("volume_confirms_rise")
            else:
                score -= 1
                reasons.append("volume_confirms_fall")
        else:
            reasons.append("volume_not_elevated")

    relative_score = score / float(factors) if factors else 0.0
    if factors and relative_score >= 0.60:
        bias = "strong_positive"
    elif factors and relative_score >= 0.20:
        bias = "positive"
    elif factors and relative_score <= -0.60:
        bias = "strong_negative"
    elif factors and relative_score <= -0.20:
        bias = "negative"
    else:
        bias = "neutral"

    return {
        "available": True,
        "candle_count": len(valid),
        "latest_close": last["close"],
        "change_pct": change_pct,
        "sma20": sma20,
        "sma50": sma50,
        "ema12": ema12,
        "ema26": ema26,
        "rsi14": rsi14,
        "macd": macd_line,
        "macd_signal": macd_signal,
        "macd_histogram": macd_histogram,
        "atr14": atr14,
        "volume_ratio": volume_ratio,
        "support": support,
        "resistance": resistance,
        "score": score,
        "factor_count": factors,
        "relative_score": relative_score,
        "bias": bias,
        "reasons": reasons,
        "warnings": warnings,
    }


def analyze_fundamentals(market):
    """Summarize public market-cap and supply metrics; no composite grade."""
    market = market if isinstance(market, dict) else {}
    market_cap = _number(market.get("market_cap"))
    volume = _number(market.get("total_volume"))
    circulating = _number(market.get("circulating_supply"))
    maximum = _number(market.get("max_supply"))
    total = _number(market.get("total_supply"))
    volume_to_cap_pct = (volume / market_cap * 100.0
                         if volume is not None and market_cap and market_cap > 0 else None)
    circulating_to_max_pct = (circulating / maximum * 100.0
                              if circulating is not None and maximum and maximum > 0 else None)
    circulating_to_total_pct = (circulating / total * 100.0
                                if circulating is not None and total and total > 0 else None)
    if volume_to_cap_pct is None:
        liquidity_band = "unavailable"
    elif volume_to_cap_pct >= 5.0:
        liquidity_band = "high"
    elif volume_to_cap_pct >= 1.0:
        liquidity_band = "medium"
    else:
        liquidity_band = "low"
    return {
        "market_cap_rank": market.get("market_cap_rank"),
        "market_cap": market_cap,
        "fully_diluted_valuation": _number(market.get("fully_diluted_valuation")),
        "total_volume": volume,
        "volume_to_market_cap_pct": volume_to_cap_pct,
        "liquidity_band": liquidity_band,
        "circulating_supply": circulating,
        "total_supply": total,
        "max_supply": maximum,
        "circulating_to_max_pct": circulating_to_max_pct,
        "circulating_to_total_pct": circulating_to_total_pct,
        "change_24h": _number(market.get("price_change_percentage_24h")),
        "change_7d": _number(market.get("price_change_percentage_7d")),
        "change_30d": _number(market.get("price_change_percentage_30d")),
    }
