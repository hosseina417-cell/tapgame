# -*- coding: utf-8 -*-
"""Public crypto-market data adapters (CoinGecko and Binance, read-only).

No account, trading, or API-key permissions are used. Network requests are
bounded, HTTPS-only, and executed by the UI in a worker thread.
"""
from __future__ import annotations

import json
import math
import ssl
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

COINGECKO_BASE = "https://api.coingecko.com/api/v3"
BINANCE_BASES = ("https://api.binance.com", "https://api.binance.us")
REQUEST_TIMEOUT = 12
MAX_RESPONSE_BYTES = 2 * 1024 * 1024
USER_AGENT = "CryptoScopeAndroid/1.0 (market-data; read-only)"


class MarketDataError(RuntimeError):
    """Raised when no supported public data source can provide the request."""


def _number(value):
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return result if math.isfinite(result) else None


def _request_json(url, timeout=REQUEST_TIMEOUT):
    request = Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
        "Accept-Language": "en-US,en;q=0.8",
    })
    context = None
    try:
        import certifi
        context = ssl.create_default_context(cafile=certifi.where())
    except Exception:
        context = ssl.create_default_context()
    try:
        with urlopen(request, timeout=timeout, context=context) as response:
            body = response.read(MAX_RESPONSE_BYTES + 1)
    except HTTPError as exc:
        if exc.code == 429:
            raise MarketDataError("منبع داده موقتاً محدودیت درخواست اعمال کرده است (HTTP 429).")
        raise MarketDataError("پاسخ ناموفق از منبع داده (HTTP %s)." % exc.code)
    except (URLError, TimeoutError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        raise MarketDataError("اتصال به منبع داده برقرار نشد: %s" % str(reason)[:100])
    if len(body) > MAX_RESPONSE_BYTES:
        raise MarketDataError("پاسخ منبع داده بیش از اندازه بزرگ است.")
    try:
        return json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise MarketDataError("پاسخ منبع داده JSON معتبر نیست: %s" % str(exc)[:80])


def normalize_coingecko_market(row):
    """Normalize a CoinGecko /coins/markets row to stable app field names."""
    if not isinstance(row, dict):
        raise MarketDataError("ساختار پاسخ بازار معتبر نیست.")
    price = _number(row.get("current_price"))
    if price is None or price <= 0:
        raise MarketDataError("قیمت جاری در پاسخ بازار وجود ندارد.")
    rank = row.get("market_cap_rank")
    try:
        rank = int(rank) if rank is not None and int(rank) > 0 else None
    except (TypeError, ValueError, OverflowError):
        rank = None
    return {
        "name": str(row.get("name") or ""),
        "symbol": str(row.get("symbol") or "").upper(),
        "current_price": price,
        "market_cap": _number(row.get("market_cap")),
        "fully_diluted_valuation": _number(row.get("fully_diluted_valuation")),
        "total_volume": _number(row.get("total_volume")),
        "market_cap_rank": rank,
        "circulating_supply": _number(row.get("circulating_supply")),
        "total_supply": _number(row.get("total_supply")),
        "max_supply": _number(row.get("max_supply")),
        "price_change_percentage_24h": _number(
            row.get("price_change_percentage_24h")
            if row.get("price_change_percentage_24h") is not None
            else row.get("price_change_percentage_24h_in_currency")),
        "price_change_percentage_7d": _number(
            row.get("price_change_percentage_7d")
            if row.get("price_change_percentage_7d") is not None
            else row.get("price_change_percentage_7d_in_currency")),
        "price_change_percentage_30d": _number(
            row.get("price_change_percentage_30d")
            if row.get("price_change_percentage_30d") is not None
            else row.get("price_change_percentage_30d_in_currency")),
        "high_24h": _number(row.get("high_24h")),
        "low_24h": _number(row.get("low_24h")),
        "last_updated": row.get("last_updated"),
    }


def _fetch_coingecko_market(coin_id):
    params = urlencode({
        "vs_currency": "usd",
        "ids": coin_id,
        "order": "market_cap_desc",
        "per_page": "1",
        "page": "1",
        "sparkline": "false",
        "price_change_percentage": "24h,7d,30d",
    })
    payload = _request_json("%s/coins/markets?%s" % (COINGECKO_BASE, params))
    if not isinstance(payload, list) or not payload:
        raise MarketDataError("CoinGecko برای این دارایی داده‌ای برنگرداند.")
    return normalize_coingecko_market(payload[0])


def normalize_binance_ticker(row, symbol):
    """Normalize the Binance 24-hour ticker response."""
    if not isinstance(row, dict):
        raise MarketDataError("ساختار تیکر Binance معتبر نیست.")
    price = _number(row.get("lastPrice"))
    if price is None or price <= 0:
        raise MarketDataError("قیمت جاری در تیکر Binance وجود ندارد.")
    return {
        "name": symbol,
        "symbol": symbol,
        "current_price": price,
        "market_cap": None,
        "fully_diluted_valuation": None,
        "total_volume": _number(row.get("quoteVolume")),
        "market_cap_rank": None,
        "circulating_supply": None,
        "total_supply": None,
        "max_supply": None,
        "price_change_percentage_24h": _number(row.get("priceChangePercent")),
        "price_change_percentage_7d": None,
        "price_change_percentage_30d": None,
        "high_24h": _number(row.get("highPrice")),
        "low_24h": _number(row.get("lowPrice")),
        "last_updated": None,
    }


def _fetch_binance_ticker(symbol):
    failures = []
    for base in BINANCE_BASES:
        params = urlencode({"symbol": symbol + "USDT"})
        try:
            payload = _request_json("%s/api/v3/ticker/24hr?%s" % (base, params))
            return normalize_binance_ticker(payload, symbol)
        except MarketDataError as exc:
            failures.append(str(exc))
    raise MarketDataError("؛ ".join(failures[-2:]) or "تیکر Binance در دسترس نیست.")


def normalize_binance_klines(rows):
    """Normalize Binance kline arrays; rejects malformed or impossible rows."""
    if not isinstance(rows, list):
        raise MarketDataError("ساختار کندل‌های Binance معتبر نیست.")
    result = []
    for row in rows:
        if not isinstance(row, (list, tuple)) or len(row) < 6:
            continue
        timestamp = _number(row[0])
        values = [_number(value) for value in row[1:6]]
        if timestamp is None or any(value is None for value in values):
            continue
        open_price, high, low, close, volume = values
        if min(open_price, high, low, close) <= 0 or volume < 0:
            continue
        if high < max(open_price, close, low) or low > min(open_price, close):
            continue
        result.append({
            "timestamp": timestamp,
            "open": open_price,
            "high": high,
            "low": low,
            "close": close,
            "volume": volume,
        })
    result.sort(key=lambda candle: candle["timestamp"])
    unique = {candle["timestamp"]: candle for candle in result}
    result = [unique[key] for key in sorted(unique)]
    if not result:
        raise MarketDataError("کندل قابل استفاده از Binance دریافت نشد.")
    return result


def _fetch_binance_klines(symbol, interval="1d", limit=120):
    failures = []
    for base in BINANCE_BASES:
        params = urlencode({
            "symbol": symbol + "USDT",
            "interval": interval,
            "limit": str(max(60, min(int(limit), 500))),
        })
        try:
            payload = _request_json("%s/api/v3/klines?%s" % (base, params))
            return normalize_binance_klines(payload)
        except MarketDataError as exc:
            failures.append(str(exc))
    raise MarketDataError("؛ ".join(failures[-2:]) or "کندل‌های Binance در دسترس نیستند.")


def normalize_coingecko_ohlc(rows):
    """Normalize CoinGecko OHLC rows (volume is not supplied by that endpoint)."""
    if not isinstance(rows, list):
        raise MarketDataError("ساختار کندل‌های CoinGecko معتبر نیست.")
    candles = []
    for row in rows:
        if not isinstance(row, (list, tuple)) or len(row) < 5:
            continue
        values = [_number(value) for value in row[:5]]
        if any(value is None for value in values):
            continue
        timestamp, open_price, high, low, close = values
        if min(open_price, high, low, close) <= 0:
            continue
        if high < max(open_price, close, low) or low > min(open_price, close):
            continue
        candles.append({
            "timestamp": timestamp,
            "open": open_price,
            "high": high,
            "low": low,
            "close": close,
            "volume": 0.0,
        })
    unique = {candle["timestamp"]: candle for candle in candles}
    candles = [unique[key] for key in sorted(unique)]
    if not candles:
        raise MarketDataError("کندل قابل استفاده از CoinGecko دریافت نشد.")
    return candles


def _fetch_coingecko_ohlc(coin_id, days=180):
    params = urlencode({"vs_currency": "usd", "days": str(days)})
    payload = _request_json("%s/coins/%s/ohlc?%s" % (COINGECKO_BASE, coin_id, params))
    return normalize_coingecko_ohlc(payload)


def fetch_asset(coin_id, symbol):
    """Fetch market summary and 120 daily candles with independent fallbacks."""
    errors = []
    summary = None
    market_source = None
    try:
        summary = _fetch_coingecko_market(coin_id)
        market_source = "CoinGecko Markets"
    except MarketDataError as exc:
        errors.append("CoinGecko market: " + str(exc))
    if summary is None:
        try:
            summary = _fetch_binance_ticker(symbol)
            market_source = "Binance 24h ticker"
        except MarketDataError as exc:
            errors.append("Binance ticker: " + str(exc))

    candles = None
    candle_source = None
    try:
        candles = _fetch_binance_klines(symbol, interval="1d", limit=120)
        candle_source = "Binance Spot"
    except MarketDataError as exc:
        errors.append("Binance candles: " + str(exc))
    if candles is None:
        try:
            candles = _fetch_coingecko_ohlc(coin_id, days=180)
            candle_source = "CoinGecko OHLC"
        except MarketDataError as exc:
            errors.append("CoinGecko OHLC: " + str(exc))

    if not candles:
        detail = "؛ ".join(errors[-3:])
        raise MarketDataError(
            "قیمت تاریخی دریافت نشد. اتصال اینترنت و محدودیت سرویس داده را بررسی کنید."
            + (" " + detail[:220] if detail else "")
        )
    if summary is None:
        summary = {
            "name": symbol,
            "symbol": symbol,
            "current_price": candles[-1]["close"],
            "market_cap": None,
            "fully_diluted_valuation": None,
            "total_volume": None,
            "market_cap_rank": None,
            "circulating_supply": None,
            "total_supply": None,
            "max_supply": None,
            "price_change_percentage_24h": None,
            "price_change_percentage_7d": None,
            "price_change_percentage_30d": None,
            "high_24h": None,
            "low_24h": None,
            "last_updated": None,
        }
        market_source = candle_source
    elif not summary.get("current_price"):
        summary["current_price"] = candles[-1]["close"]

    return {
        "coin_id": coin_id,
        "symbol": symbol,
        "summary": summary,
        "candles": candles[-180:],
        "market_source": market_source,
        "candle_source": candle_source,
        "fetched_at": time.time(),
    }
