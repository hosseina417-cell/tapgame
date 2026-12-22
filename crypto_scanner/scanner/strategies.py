"""وضعیت فعلی استراتژی‌های کند روی کندل‌های روزانه (اطلاعی، نه توصیه).

نتیجه سنجش تاریخی در EVALUATION.md؛ بازتولید با tools/evaluate_strategies.py.
"""
LONG = 200
LOOKBACK = 30


def snapshot(daily, top=5):
    """daily = {نماد: کندل‌های روزانه بسته‌شده}."""
    above, below, gains = [], [], []
    for symbol, candles in daily.items():
        closes = [c.close for c in candles]
        if len(closes) >= LONG:
            (above if closes[-1] > sum(closes[-LONG:]) / LONG else below).append(symbol)
        if len(closes) > LOOKBACK:
            gains.append((closes[-1] / closes[-1 - LOOKBACK] - 1, symbol))
    btc_on = True if "BTC" in above else False if "BTC" in below else None
    ranked = sorted(gains, reverse=True)[:top]
    return {
        "btc_on": btc_on, "above": sorted(above), "below": sorted(below),
        "momentum": [{"symbol": s, "gain_percent": round(g * 100, 1)} for g, s in ranked
                     if g > 0] if btc_on else [],
    }


def text(snap):
    state = {True: "بالای میانگین ۲۰۰روزه (روند مثبت)", False: "زیر میانگین ۲۰۰روزه (نقد بمانید)",
             None: "داده کافی نیست"}[snap["btc_on"]]
    lines = ["بیت‌کوین: " + state,
             "ارزهای بالای میانگین ۲۰۰روزه (%d از %d): %s" % (
                 len(snap["above"]), len(snap["above"]) + len(snap["below"]),
                 ", ".join(snap["above"]) or "-")]
    lines.append("قوی‌ترین‌های ۳۰ روز: " + (", ".join(
        "%s %+.0f%%" % (m["symbol"], m["gain_percent"]) for m in snap["momentum"]) or "-"))
    return "\n".join(lines)
