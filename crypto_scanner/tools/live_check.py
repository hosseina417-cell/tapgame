"""آزمایش زنده هر منبع داده (نیازمند اینترنت)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scanner import config  # noqa: E402
from scanner.data import MarketData  # noqa: E402
from scanner.fundamentals import Fundamentals  # noqa: E402

for provider in config.PROVIDERS:
    for timeframe in ("1h", "4h", "1d"):
        cfg = config.build({"providers": [provider]})
        try:
            rows, _ = MarketData(cfg).candles("BTC", "USDT", timeframe, 300)
            gaps = sum(1 for a, b in zip(rows, rows[1:])
                       if b.time - a.time != config.TIMEFRAMES[timeframe])
            print("OK   %-8s %-3s candles=%d gaps=%d close=%s" % (
                provider, timeframe, len(rows), gaps, rows[-1].close))
        except Exception as exc:
            print("FAIL %-8s %-3s %s" % (provider, timeframe, exc))

cfg = config.build()
info = Fundamentals(cfg, MarketData(cfg).http)
found = info.fetch(cfg["symbols"])
print("coingecko: %d symbols %s" % (len(found), info.error or ""))
