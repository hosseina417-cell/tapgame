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
