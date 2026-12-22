"""موتور اسکن: داده -> شاخص -> سیگنال -> ریسک -> امتیاز و مرتب‌سازی."""
import logging
import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

from . import indicators, risk, signals
from .config import TIMEFRAMES
from .data import MarketData
from .fundamentals import Fundamentals, adjust

log = logging.getLogger(__name__)


def analyze(symbol, candles, source, cfg, fundamental=None):
    """تحلیل یک ارز. خروجی همیشه یک ردیف است؛ signal ممکن است None باشد."""
    ind = indicators.compute(candles, cfg["indicators"])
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
    result = signals.evaluate(ind, i, cfg)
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
        "rsi": ind["rsi"][i], "atr": ind["atr"][i],
    }
    signal.update(lv)
    signal.update(risk.position_size(lv["entry"], lv["stop_loss"], cfg["risk"]))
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

    def scan_once(self, progress=None, stop=None):
        cfg = self.cfg
        symbols = cfg["symbols"]
        extra = self.fundamentals.fetch(symbols)
        rows, errors, candle_map = [], {}, {}

        def work(symbol):
            if stop is not None and stop.is_set():
                return None
            candles, source = self.fetch(symbol)
            return candles, analyze(symbol, candles, source, cfg, extra.get(symbol))

        with ThreadPoolExecutor(max_workers=max(1, cfg["max_workers"])) as pool:
            jobs = {pool.submit(work, s): s for s in symbols}
            for done, job in enumerate(as_completed(jobs), 1):
                symbol = jobs[job]
                try:
                    out = job.result()
                    if out:
                        candle_map[symbol], row = out
                        rows.append(row)
                except Exception as exc:
                    errors[symbol] = str(exc)
                    log.error("اسکن %s ناموفق: %s", symbol, exc)
                if progress:
                    progress(done, len(symbols), symbol)
        rows.sort(key=lambda r: (r["signal"] is not None, r["score"]), reverse=True)
        return {
            "time": int(time.time()), "timeframe": cfg["timeframe"],
            "rows": rows, "signals": [r["signal"] for r in rows if r["signal"]],
            "errors": errors, "candles": candle_map,
            "fundamentals_error": self.fundamentals.error,
        }
