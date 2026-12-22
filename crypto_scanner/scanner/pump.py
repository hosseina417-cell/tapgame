"""تشخیص جهش (پامپ) و ریزش (دامپ) ناگهانی قیمت همراه حجم زیاد.

فقط هشدار است، نه سیگنال خرید: در سنجش تاریخی (EVALUATION.md) میانه بازده پس از پامپ منفی بود.
"""
from .config import TIMEFRAMES

BASELINE = 96  # تعداد کندل برای میانگین حجم عادی


def detect(candles, cfg):
    """candles شامل کندل در حال تشکیل است. خروجی dict رویداد یا None."""
    window = cfg["window"]
    if len(candles) < window + 30:
        return None
    last = candles[-1]
    start = candles[-1 - window].close
    base = candles[-window - BASELINE:-window]
    average = sum(c.volume for c in base) / len(base)
    if start <= 0 or average <= 0:
        return None
    change = (last.close / start - 1) * 100
    ratio = sum(c.volume for c in candles[-window:]) / (average * window)
    if abs(change) < cfg["min_change_percent"] or ratio < cfg["volume_multiplier"]:
        return None
    return {"kind": "PUMP" if change > 0 else "DUMP", "change_percent": round(change, 2),
            "volume_ratio": round(ratio, 1), "price": last.close, "time": last.time,
            "minutes": window * TIMEFRAMES[cfg["timeframe"]] // 60}


def fresh(events, seen, now, cooldown_hours):
    """رویدادهایی که در بازه cooldown اعلام نشده‌اند؛ seen به‌روز می‌شود."""
    for key in [k for k, t in seen.items() if now - t >= cooldown_hours * 3600]:
        del seen[key]
    new = []
    for event in events:
        key = "%s-%s" % (event["symbol"], event["kind"])
        if key not in seen:
            seen[key] = now
            new.append(event)
    return new


def line(event):
    return "%s %s: %+.1f%% در %d دقیقه، حجم %.1f برابر | قیمت %g" % (
        "پامپ" if event["kind"] == "PUMP" else "دامپ", event["symbol"], event["change_percent"],
        event["minutes"], event["volume_ratio"], event["price"])
