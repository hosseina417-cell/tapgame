"""بک‌تست ساده همان قوانین سیگنال زنده.

فرض‌ها:
  * سیگنال در بسته‌شدن کندل i، ورود در قیمت باز کندل i+1 (بدون نگاه به آینده).
  * اگر حد ضرر و سود در یک کندل لمس شوند، حد ضرر در نظر گرفته می‌شود.
  * گپ: اگر کندل آن‌سوی حد باز شود، خروج در قیمت باز.
  * کارمزد و لغزش در هر دو سمت؛ یک معامله باز در هر لحظه؛ بدون اهرم.
  * داده بنیادی استفاده نمی‌شود (تاریخچه آن در دسترس نیست).
  * فروش استقراضی (short) فقط با allow_short و بدون هزینه فاندینگ.
نتیجه گذشته تضمینی برای آینده نیست.
"""
from . import indicators, risk, signals
from .config import TIMEFRAMES


def run(candles, cfg, higher=None, btc=None, step=None):
    """higher/btc: سری‌های روند indicators.trend_series برای فیلترها (اختیاری)."""
    bt, rc = cfg["backtest"], cfg["risk"]
    fee, slip = bt["fee_percent"] / 100.0, bt["slippage_percent"] / 100.0
    ind = indicators.compute(candles, cfg["indicators"], cfg["filters"]["adx"]["period"])
    step = step or TIMEFRAMES[cfg["timeframe"]]
    warmup = cfg["indicators"]["sma_trend"]
    start_equity = equity = peak = float(rc["capital"])
    max_dd = 0.0
    trades, position, pending = [], None, None

    def close_position(price, bar, why):
        nonlocal equity, position
        d = position["d"]
        fill = price * (1 - d * slip)
        pnl = (fill - position["entry"]) * d * position["qty"]
        pnl -= fee * position["qty"] * (fill + position["entry"])
        equity += pnl
        trades.append({"r": pnl / (position["qty"] * position["risk_unit"]),
                       "stop_frac": position["risk_unit"] / position["entry"],
                       "rules": position["rules"],
                       "side": position["side"], "entry_time": position["time"],
                       "exit_time": candles[bar].time, "entry": position["entry"],
                       "exit": fill, "pnl": pnl, "reason": why, "score": position["score"]})
        position = None

    for i in range(warmup, len(candles)):
        c = candles[i]
        if pending and position is None:
            side, score, atr_value, rules = pending
            d = 1 if side == "BUY" else -1
            entry = c.open * (1 + d * slip)
            lv = risk.levels(entry, atr_value, side, rc)
            if lv and equity > 0 and lv["risk_reward"] >= rc["min_rr"]:
                size = risk.position_size(entry, lv["stop_loss"], dict(rc, capital=equity))
                position = {"side": side, "d": d, "entry": entry, "qty": size["quantity"],
                            "stop": lv["stop_loss"], "take": lv["take_profit"],
                            "time": c.time, "bar": i, "score": score, "rules": rules,
                            "risk_unit": abs(entry - lv["stop_loss"])}
        pending = None

        if position:
            d, stop, take = position["d"], position["stop"], position["take"]
            if (c.open - stop) * d <= 0:
                close_position(c.open, i, "gap_stop")
            elif (c.open - take) * d >= 0:
                close_position(c.open, i, "gap_take")
            elif (c.low <= stop if d > 0 else c.high >= stop):
                close_position(stop, i, "stop_loss")
            elif (c.high >= take if d > 0 else c.low <= take):
                close_position(take, i, "take_profit")
            elif i - position["bar"] + 1 >= bt["max_holding_bars"]:
                close_position(c.close, i, "timeout")

        close_time = c.time + step
        result = signals.evaluate(ind, i, cfg, {
            "higher": indicators.trend_at(higher, close_time),
            "btc": indicators.trend_at(btc, close_time)})
        if result and result["score"] >= cfg["min_score"]:
            opposite = position and result["side"] != position["side"]
            if opposite and bt["exit_on_opposite"]:
                close_position(c.close, i, "opposite_signal")
            elif position is None and i + 1 < len(candles) and (
                    result["side"] == "BUY" or bt["allow_short"]):
                pending = (result["side"], result["score"], ind["atr"][i], result["rules"])

        # سرمایه لحظه‌ای برای محاسبه افت سرمایه
        mark = equity
        if position:
            mark += (c.close - position["entry"]) * position["d"] * position["qty"]
        peak = max(peak, mark)
        if peak > 0:
            max_dd = max(max_dd, (peak - mark) / peak * 100)

    if position:
        close_position(candles[-1].close, len(candles) - 1, "end_of_data")
        peak = max(peak, equity)
        max_dd = max(max_dd, (peak - equity) / peak * 100)

    wins = [t for t in trades if t["pnl"] > 0]
    gross_win = sum(t["pnl"] for t in wins)
    gross_loss = -sum(t["pnl"] for t in trades if t["pnl"] <= 0)
    first = candles[warmup].close if len(candles) > warmup else None
    return {
        "trades": len(trades),
        "win_rate": round(len(wins) / len(trades) * 100, 1) if trades else 0.0,
        "total_pnl": round(equity - start_equity, 2),
        "total_return_percent": round((equity / start_equity - 1) * 100, 2),
        "max_drawdown_percent": round(max_dd, 2),
        "profit_factor": round(gross_win / gross_loss, 2) if gross_loss else None,
        "final_equity": round(equity, 2),
        "buy_hold_percent": round((candles[-1].close / first - 1) * 100, 2) if first else None,
        "bars_tested": max(0, len(candles) - warmup),
        "trade_list": trades,
    }
