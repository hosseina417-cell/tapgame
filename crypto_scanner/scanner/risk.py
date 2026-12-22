"""مدیریت ریسک: حد ضرر، حد سود، نسبت ریسک به ریوارد و حجم پیشنهادی."""


def levels(entry, atr_value, side, risk_cfg):
    """برمی‌گرداند dict سطوح معامله یا None اگر سطح معتبری ساخته نشود."""
    if entry <= 0:
        return None
    if risk_cfg["mode"] == "atr":
        if not atr_value or atr_value <= 0:
            return None
        stop_dist = atr_value * risk_cfg["atr_sl_mult"]
        take_dist = atr_value * risk_cfg["atr_tp_mult"]
    else:
        stop_dist = entry * risk_cfg["sl_percent"] / 100.0
        take_dist = entry * risk_cfg["tp_percent"] / 100.0
    d = 1 if side == "BUY" else -1
    stop, take = entry - d * stop_dist, entry + d * take_dist
    if stop <= 0 or take <= 0:
        return None
    return {"entry": entry, "stop_loss": stop, "take_profit": take,
            "risk_reward": round(take_dist / stop_dist, 2),
            "stop_percent": round(stop_dist / entry * 100, 2),
            "take_percent": round(take_dist / entry * 100, 2)}


def position_size(entry, stop, risk_cfg):
    """حجم بر اساس ریسک ثابت هر معامله؛ بدون اهرم (حداکثر برابر سرمایه).

    کارمزد و لغزش در این عدد نیست و در گپ قیمتی ضرر می‌تواند بیشتر شود.
    """
    per_unit = abs(entry - stop)
    if per_unit <= 0 or entry <= 0:
        return {"quantity": 0.0, "notional": 0.0, "max_loss": 0.0}
    budget = risk_cfg["capital"] * risk_cfg["risk_per_trade_percent"] / 100.0
    quantity = min(budget / per_unit, risk_cfg["capital"] / entry)
    return {"quantity": quantity, "notional": quantity * entry,
            "max_loss": quantity * per_unit}


def freshness(signal, price):
    """فاصله قیمت فعلی از ورود بر حسب واحد ریسک (R). مثبت یعنی به سمت حد سود."""
    d = 1 if signal["side"] == "BUY" else -1
    return (price - signal["entry"]) * d / abs(signal["entry"] - signal["stop_loss"])


def stale_reason(signal, price, risk_cfg):
    """دلیل از دست رفتن سیگنال یا None."""
    drift = freshness(signal, price)
    d = 1 if signal["side"] == "BUY" else -1
    if (price - signal["stop_loss"]) * d <= 0:
        return "قیمت فعلی از حد ضرر گذشته است"
    if (price - signal["take_profit"]) * d >= 0:
        return "قیمت فعلی به حد سود رسیده است"
    if drift > risk_cfg["max_drift_r"]:
        return "قیمت از نقطه ورود دور شده است (%.1fR جلوتر)" % drift
    if drift < -risk_cfg["max_drift_r"]:
        return "قیمت خلاف سیگنال حرکت کرده است (%.1fR)" % drift
    return None


def allocate(signals, taken_risk_percent, taken_notional, risk_cfg):
    """سقف ریسک کل: سیگنال‌ها به ترتیب امتیاز از بودجه باقی‌مانده سهم می‌گیرند.

    معاملاتی که کاربر «وارد شده‌ام» علامت زده از بودجه کم می‌شوند. ارزش کل از سرمایه
    بیشتر نمی‌شود (بدون اهرم).
    """
    capital = risk_cfg["capital"]
    risk_left = max(0.0, capital * (risk_cfg["max_total_risk_percent"] - taken_risk_percent) / 100)
    cash_left = max(0.0, capital - taken_notional)
    for s in sorted(signals, key=lambda x: -x["score"]):
        if s.get("stale"):
            s.update(quantity=0.0, notional=0.0, max_loss=0.0)
            continue
        size = position_size(s["entry"], s["stop_loss"], risk_cfg)
        if not size["quantity"]:
            continue
        factor = min(1.0, risk_left / size["max_loss"], cash_left / size["notional"])
        factor = 0.0 if factor < 0.05 else factor  # پوزیشن خیلی کوچک بی‌معنی است
        for key in ("quantity", "notional", "max_loss"):
            s[key] = size[key] * factor
        risk_left -= s["max_loss"]
        cash_left -= s["notional"]
        if factor < 0.999:
            s["warnings"].append("سقف ریسک کل پر است؛ وارد نشوید" if not factor
                                 else "حجم به دلیل سقف ریسک کل کاهش یافت")
    return signals
