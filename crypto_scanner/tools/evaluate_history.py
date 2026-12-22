"""سنجش گروهی استراتژی روی تاریخچه بلند (برای بازتولید EVALUATION.md).

داده: فایل‌های parquet کندل Binance با چیدمان <dir>/<tf>/<SYM>USDT.parquet
    git clone --depth 1 -b data --filter=blob:none --sparse \\
        https://github.com/sungholee0221-ops/crypto-market-data.git md
    (سپس git sparse-checkout برای پوشه‌های 4h و 1d)
اجرا:  pip install pyarrow && python tools/evaluate_history.py md
مجموعه داده شخص ثالث است؛ کامل بودن آن تضمین نمی‌شود.
"""
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scanner import config, evaluate  # noqa: E402
from scanner.data import Candle  # noqa: E402

SPLIT = int(dt.datetime(2024, 1, 1, tzinfo=dt.timezone.utc).timestamp())


def load(folder, symbol, timeframe):
    import pyarrow.parquet as pq
    table = pq.read_table(os.path.join(folder, timeframe, symbol + "USDT.parquet")).to_pydict()

    def seconds(x):
        if isinstance(x, dt.datetime):
            return int(x.replace(tzinfo=dt.timezone.utc).timestamp())
        return int(x // 1000 if x < 1e14 else x // 1000000)

    columns = [table[k] for k in ("open_time", "open", "high", "low", "close", "volume")]
    return [Candle(seconds(t), *rest) for t, *rest in zip(*columns)]


def variant(min_score, filters, disabled=()):
    return {"min_score": min_score, "signals": {"disabled_rules": list(disabled)},
            "filters": {"higher_timeframe": {"enabled": filters},
                        "btc_regime": {"enabled": filters}}}


VARIANTS = [
    ("v1.0: no filters, score 50", variant(50, False)),
    ("filters, score 50", variant(50, True)),
    ("no filters, score 70", variant(70, False)),
    ("v1.1 default: filters, score 70", variant(70, True)),
    ("filters, score 70, no RSI rule", variant(70, True, ["rsi_exit"])),
]


def main(folder):
    symbols = config.DEFAULTS["symbols"][:20]  # سنجش سیگنال‌ها روی ۲۰ ارز اصلی
    cache = {}

    def data(symbol, timeframe):
        if (symbol, timeframe) not in cache:
            cache[symbol, timeframe] = load(folder, symbol, timeframe)
        return cache[symbol, timeframe]

    for timeframe in ("4h", "1d"):
        print("\n== %s ==" % timeframe)
        for name, overrides in VARIANTS:
            cfg = config.build(overrides)
            cfg["timeframe"] = timeframe
            trades = []
            for s in symbols:
                trades += evaluate.symbol_trades(s, data(s, timeframe), cfg,
                                                 data(s, "1d"), data("BTC", "1d"))
            report = evaluate.report(trades, cfg, SPLIT)
            for period in ("before", "after"):
                x = report["periods"][period]
                every = evaluate.summary([t for t in trades
                                          if (t["entry_time"] < SPLIT) == (period == "before")])
                print("%-34s %-6s trades=%5d win=%5.1f%% avgR=%+.3f (all signals %+.3f, n=%d) "
                      "return=%+7.1f%% maxDD=%5.1f%%" % (
                    name, period, x["trades"], x["win_rate"], x["avg_r"], every["avg_r"], every["trades"],
                    x["total_return_percent"], x["max_drawdown_percent"]))
            if name.startswith("v1.1"):
                for period in ("before", "after"):
                    for rule, x in report["rules"][period].items():
                        print("    %-6s %-11s trades=%4d avgR=%+.3f" % (
                            period, rule, x["trades"], x["avg_r"]))

    changes = []
    for s in symbols:
        later = [c for c in data(s, "1d") if c.time >= SPLIT]
        changes.append((later[-1].close / later[0].open - 1) * 100)
    ordered = sorted(changes)
    print("\nbuy&hold since split: mean %+.1f%%, median %+.1f%%" % (
        sum(changes) / len(changes), (ordered[9] + ordered[10]) / 2))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
