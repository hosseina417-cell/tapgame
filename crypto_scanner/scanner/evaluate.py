"""سنجش گروهی استراتژی روی چند ارز: سرمایه مشترک، سقف ریسک کل، تفکیک دوره و قانون.

معیار اصلی «میانگین R» است: سود/زیان خالص هر معامله تقسیم بر ریسک اولیه آن؛ منفی یعنی
استراتژی پس از کارمزد و لغزش زیان‌ده بوده است. محدودیت‌ها: معاملات هر ارز مستقل ساخته
می‌شوند و سپس سقف ریسک روی آن‌ها اعمال می‌شود؛ افت سرمایه فقط بر سود و زیان بسته‌شده
است (افت لحظه‌ای بزرگ‌تر است)؛ ارزهای فعلیِ پرمعامله انتخاب شده‌اند (سوگیری بقا).
"""
from . import backtest, indicators
from .config import TIMEFRAMES
from .engine import HIGHER

RULES = ("ema_cross", "macd_cross", "rsi_exit", "bb_reentry")


def filter_series(symbol, cfg, higher=None, btc=None):
    """(سری روند تایم‌فریم بالاتر، سری روند BTC) طبق فیلترهای فعال.

    higher و btc کندل‌های تایم‌فریم بالاتر هستند (برای 1d کندل BTC روزانه).
    """
    timeframe = HIGHER[cfg["timeframe"]]
    step = TIMEFRAMES[timeframe or cfg["timeframe"]]
    f = cfg["filters"]
    higher_series = btc_series = None
    if higher and timeframe and f["higher_timeframe"]["enabled"]:
        higher_series = indicators.trend_series(higher, step, f["higher_timeframe"]["ema_period"])
    if btc and symbol != "BTC" and f["btc_regime"]["enabled"]:
        btc_series = indicators.trend_series(btc, step, f["btc_regime"]["ema_period"])
    return higher_series, btc_series


def symbol_trades(symbol, candles, cfg, higher=None, btc=None):
    result = backtest.run(candles, cfg, *filter_series(symbol, cfg, higher, btc))
    return [dict(t, symbol=symbol) for t in result["trade_list"]]


def portfolio(trades, cfg):
    """شبیه‌سازی سرمایه مشترک با ریسک ثابت هر معامله و سقف ریسک کل، بدون اهرم."""
    rc = cfg["risk"]
    equity = peak = float(rc["capital"])
    max_dd, open_positions, taken = 0.0, [], []

    def settle(before):
        nonlocal equity, peak, max_dd
        open_positions.sort(key=lambda p: (p["exit"], p["symbol"]))
        while open_positions and (before is None or open_positions[0]["exit"] < before):
            p = open_positions.pop(0)
            equity += p["r"] * p["risk"]
            peak = max(peak, equity)
            max_dd = max(max_dd, (peak - equity) / peak * 100)

    for t in sorted(trades, key=lambda x: (x["entry_time"], -x["score"], x["symbol"])):
        settle(t["entry_time"])
        if equity <= 0:
            break
        risk_amount = equity * rc["risk_per_trade_percent"] / 100
        notional = min(risk_amount / t["stop_frac"],
                       equity - sum(p["notional"] for p in open_positions))
        risk_amount = notional * t["stop_frac"]
        limit = equity * rc["max_total_risk_percent"] / 100
        if notional <= equity * 0.01 or \
                sum(p["risk"] for p in open_positions) + risk_amount > limit * 1.0001:
            continue
        open_positions.append({"exit": t["exit_time"], "r": t["r"], "risk": risk_amount,
                               "notional": notional, "symbol": t["symbol"]})
        taken.append(t)
    settle(None)
    return dict(summary(taken), signals=len(trades),
                total_return_percent=round((equity / rc["capital"] - 1) * 100, 2),
                max_drawdown_percent=round(max_dd, 2))


def summary(trades):
    """آمار مستقل از اندازه پوزیشن."""
    wins = [t["r"] for t in trades if t["r"] > 0]
    loss = -sum(t["r"] for t in trades if t["r"] <= 0)
    n = len(trades)
    return {
        "trades": n,
        "win_rate": round(len(wins) / n * 100, 1) if n else 0.0,
        "avg_r": round(sum(t["r"] for t in trades) / n, 3) if n else 0.0,
        "profit_factor": round(sum(wins) / loss, 2) if loss else None,
    }


def rule_stats(trades):
    """عملکرد معاملاتی که هر قانون در آن‌ها محرک بوده (یک معامله ممکن است چند قانون داشته باشد)."""
    return {rule: summary([t for t in trades if rule in t["rules"]]) for rule in RULES}


def report(trades, cfg, split):
    """نتیجه کل و دو دوره قبل و بعد از split (ثانیه یونیکس)."""
    before = [t for t in trades if t["entry_time"] < split]
    after = [t for t in trades if t["entry_time"] >= split]
    return {
        "split": split,
        "periods": {"all": portfolio(trades, cfg), "before": portfolio(before, cfg),
                    "after": portfolio(after, cfg)},
        "rules": {"before": rule_stats(before), "after": rule_stats(after)},
    }


def middle(trades):
    """نقطه تقسیم پیش‌فرض: وسط بازه زمانی معاملات."""
    times = [t["entry_time"] for t in trades]
    return (min(times) + max(times)) // 2 if times else 0
