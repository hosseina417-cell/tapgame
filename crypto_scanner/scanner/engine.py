"""موتور اسکن: داده -> شاخص -> سیگنال -> ریسک -> امتیاز و مرتب‌سازی."""
import logging
import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

from . import indicators, pump, risk, signals, strategies
from .config import TIMEFRAMES
from .data import MarketData
from .fundamentals import Fundamentals, adjust

log = logging.getLogger(__name__)

HIGHER = {"15m": "1h", "1h": "4h", "4h": "1d", "1d": None}


def analyze(symbol, candles, source, cfg, fundamental=None, context=None, price=None):
    """تحلیل یک ارز. خروجی همیشه یک ردیف است؛ signal ممکن است None باشد."""
    ind = indicators.compute(candles, cfg["indicators"], cfg["filters"]["adx"]["period"])
    i = len(candles) - 1
    row = {
        "symbol": symbol, "source": source, "timeframe": cfg["timeframe"],
        "price": candles[i].close, "candle_time": candles[i].time,
        "rsi": ind["rsi"][i], "macd_hist": ind["macd_hist"][i],
        "score": 0, "side": None, "signal": None,
    }
    if ind["sma_trend"][i] is None:
        row["note"] = "تاریخچه کافی نیست (%d کندل)" % len(candles)
        return row
    result = signals.evaluate(ind, i, cfg, context)
    if not result:
        return row
    delta, notes = adjust(fundamental, result["side"])
    score = max(0, min(100, result["score"] + delta))
    row.update(score=score, side=result["side"])
    lv = risk.levels(candles[i].close, ind["atr"][i], result["side"], cfg["risk"])
    if not lv:
        row["note"] = "سطوح ریسک معتبر ساخته نشد"
        return row
    if lv["risk_reward"] < cfg["risk"]["min_rr"]:
        row["note"] = "نسبت ریسک به ریوارد %.2f کمتر از حداقل" % lv["risk_reward"]
        return row
    if score < cfg["min_score"]:
        row["note"] = "امتیاز کمتر از آستانه"
        return row
    signal = {
        "id": "%s-%s-%s-%d" % (symbol, cfg["timeframe"], result["side"], candles[i].time),
        "symbol": symbol, "side": result["side"], "score": score,
        "timeframe": cfg["timeframe"], "source": source,
        "candle_time": candles[i].time,
        "candle_close_time": candles[i].time + TIMEFRAMES[cfg["timeframe"]],
        "reasons": result["reasons"] + notes, "warnings": result["warnings"],
        "rsi": ind["rsi"][i], "atr": ind["atr"][i], "rules": result["rules"],
        "current_price": price, "drift_r": None, "stale": None,
    }
    signal.update(lv)
    signal.update(risk.position_size(lv["entry"], lv["stop_loss"], cfg["risk"]))
    if price:
        signal["drift_r"] = risk.freshness(signal, price)
        signal["stale"] = risk.stale_reason(signal, price, cfg["risk"])
    row["signal"] = signal
    return row


class Scanner:
    def __init__(self, cfg, market=None, fundamentals=None):
        self.cfg = cfg
        self.market = market or MarketData(cfg)
        self.fundamentals = fundamentals or Fundamentals(
            cfg, self.market.http, os.environ.get("COINGECKO_API_KEY"))

    def fetch(self, symbol, limit=None):
        return self.market.candles(symbol, self.cfg["quote"], self.cfg["timeframe"],
                                   limit or self.cfg["candles"])

    def _trend(self, symbol, name, base_candles):
        """سری روند برای فیلترها روی تایم‌فریم بالاتر (برای 1d همان تایم‌فریم)."""
        cfg = self.cfg
        period = cfg["filters"][name]["ema_period"]
        timeframe = HIGHER[cfg["timeframe"]]
        if not timeframe:
            if name == "higher_timeframe":
                return None
            if base_candles is None:
                base_candles = self.fetch(symbol)[0]
            return indicators.trend_series(base_candles, TIMEFRAMES[cfg["timeframe"]], period)
        candles = self.market.candles(symbol, cfg["quote"], timeframe, period + 150)[0]
        return indicators.trend_series(candles, TIMEFRAMES[timeframe], period)

    def _pump(self, symbol):
        cfg = self.cfg["pump"]
        if not cfg["enabled"]:
            return None
        try:
            limit = pump.BASELINE + cfg["window"] + 1
            candles = list(self.market.candles(symbol, self.cfg["quote"], cfg["timeframe"], limit)[0])
            live = self.market.forming.get((symbol, cfg["timeframe"]))
            event = pump.detect(candles + [live] if live else candles, cfg)
        except Exception as exc:
            log.debug("پامپ %s: %s", symbol, exc)
            return None
        return dict(event, symbol=symbol) if event else None

    def strategy_snapshot(self):
        daily = {}
        with ThreadPoolExecutor(max_workers=max(1, self.cfg["max_workers"])) as pool:
            jobs = {pool.submit(self.market.candles, s, self.cfg["quote"], "1d",
                                strategies.LONG + 1): s for s in self.cfg["symbols"]}
            for job in as_completed(jobs):
                try:
                    daily[jobs[job]] = job.result()[0]
                except Exception as exc:
                    log.warning("داده روزانه %s: %s", jobs[job], exc)
        return strategies.snapshot(daily)

    def scan_once(self, progress=None, stop=None):
        cfg = self.cfg
        symbols = cfg["symbols"]
        step = TIMEFRAMES[cfg["timeframe"]]
        extra = self.fundamentals.fetch(symbols)
        rows, errors, candle_map, forming = [], {}, {}, {}
        pumps, prices = [], {}
        btc = None
        if cfg["filters"]["btc_regime"]["enabled"]:
            try:
                btc = self._trend("BTC", "btc_regime", None)
            except Exception as exc:
                log.warning("روند BTC در دسترس نیست: %s", exc)

        def work(symbol):
            if stop is not None and stop.is_set():
                return None
            candles, source = self.fetch(symbol)
            live = self.market.forming.get((symbol, cfg["timeframe"]))
            close_time = candles[-1].time + step
            context = {"higher": None, "btc": None}
            missing = []
            if cfg["filters"]["higher_timeframe"]["enabled"] and HIGHER[cfg["timeframe"]]:
                try:
                    series = self._trend(symbol, "higher_timeframe", candles)
                    context["higher"] = indicators.trend_at(series, close_time)
                except Exception as exc:
                    log.warning("تایم‌فریم بالاتر %s: %s", symbol, exc)
                if context["higher"] is None:
                    missing.append("تأیید تایم‌فریم بالاتر در دسترس نبود")
            if cfg["filters"]["btc_regime"]["enabled"] and symbol != "BTC":
                context["btc"] = indicators.trend_at(btc, close_time)
                if context["btc"] is None:
                    missing.append("روند BTC در دسترس نبود")
            row = analyze(symbol, candles, source, cfg, extra.get(symbol), context,
                          live.close if live else None)
            if row["signal"]:
                row["signal"]["warnings"] += missing
            return candles, live, row, self._pump(symbol)

        with ThreadPoolExecutor(max_workers=max(1, cfg["max_workers"])) as pool:
            jobs = {pool.submit(work, s): s for s in symbols}
            for done, job in enumerate(as_completed(jobs), 1):
                symbol = jobs[job]
                try:
                    out = job.result()
                    if out:
                        candle_map[symbol], live, row, event = out
                        prices[symbol] = (live or candle_map[symbol][-1]).close
                        if event:
                            pumps.append(event)
                        if live:
                            forming[symbol] = live
                        rows.append(row)
                except Exception as exc:
                    errors[symbol] = str(exc)
                    log.error("اسکن %s ناموفق: %s", symbol, exc)
                if progress:
                    progress(done, len(symbols), symbol)
        rows.sort(key=lambda r: (r["signal"] is not None and not r["signal"]["stale"],
                                 r["signal"] is not None, r["score"]), reverse=True)
        return {
            "time": int(time.time()), "timeframe": cfg["timeframe"],
            "rows": rows, "signals": [r["signal"] for r in rows if r["signal"]],
            "errors": errors, "candles": candle_map, "forming": forming, "prices": prices,
            "pumps": sorted(pumps, key=lambda e: -abs(e["change_percent"])),
            "fundamentals_error": self.fundamentals.error,
        }


def process(cfg, result, journal):
    """سقف ریسک، ثبت سیگنال‌های قابل اقدام و پیگیری نتیجه. (جدیدها، بسته‌شده‌ها)"""
    taken_risk, taken_notional = journal.exposure(cfg["risk"]["capital"])
    taken = journal.taken_open()
    for s in result["signals"]:
        if s["id"] in taken:  # حجم معامله‌ای که وارد شده‌اید دوباره محاسبه نمی‌شود
            s.update({k: taken[s["id"]].get(k, 0.0) for k in ("quantity", "notional", "max_loss")})
    risk.allocate([s for s in result["signals"] if s["id"] not in taken],
                  taken_risk, taken_notional, cfg["risk"])
    new = journal.add([s for s in result["signals"] if not s["stale"]])
    bt = cfg["backtest"]
    closed = journal.update(result["candles"], cfg["timeframe"], result["forming"],
                            bt["fee_percent"] + bt["slippage_percent"])
    journal.save()
    return new, closed
