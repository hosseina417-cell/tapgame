"""قوانین سیگنال و امتیازدهی (۰ تا ۱۰۰).

محرک‌ها (در lookback_bars کندل بسته‌شده اخیر رخ داده و هنوز معتبر باشند):
  خرید:  EMA سریع از زیر به بالای EMA کند / MACD از زیر به بالای خط سیگنال /
         خروج RSI از اشباع فروش / بازگشت قیمت به داخل باند پایین بولینگر
  فروش:  عکس همین چهار قانون.
تأییدها: حجم بالاتر از میانگین (در کندل محرک یا کندل آخر)، همسویی با روند SMA200
(خلاف روند امتیاز منفی دارد) و جهت هیستوگرام MACD.
بدون حداقل یک محرک، هیچ سیگنالی ساخته نمی‌شود. امتیاز، «قدرت هم‌گرایی قوانین»
است و احتمال سود نیست.
"""

BUY, SELL = "BUY", "SELL"


def _crossed(a, b, i, lookback, direction):
    """اندیس آخرین تقاطع a از b در جهت direction (+1 رو به بالا) یا None."""
    for j in range(i, max(i - lookback, 0), -1):
        a0, a1 = a[j - 1], a[j]
        b0 = b[j - 1] if isinstance(b, list) else b
        b1 = b[j] if isinstance(b, list) else b
        if None in (a0, a1, b0, b1):
            continue
        if (a0 - b0) * direction <= 0 and (a1 - b1) * direction > 0:
            return j
    return None


def _valid(a, b, i, direction):
    return a[i] is not None and b is not None and (a[i] - b) * direction >= 0


def evaluate_side(ind, i, cfg, side):
    """امتیاز و دلایل یک سمت در کندل i. اگر محرکی نباشد None."""
    p, s = cfg["indicators"], cfg["signals"]
    w, look = s["weights"], s["lookback_bars"]
    d = 1 if side == BUY else -1
    reasons, warnings, trigger_bars = [], [], []
    score = 0

    rules = []

    def add(key, bar, text):
        nonlocal score
        if key in s["disabled_rules"]:
            return
        rules.append(key)
        score += w[key]
        trigger_bars.append(bar)
        reasons.append("%s (+%d)" % (text, w[key]))

    j = _crossed(ind["ema_fast"], ind["ema_slow"], i, look, d)
    if j is not None and _valid(ind["ema_fast"], ind["ema_slow"][i], i, d):
        add("ema_cross", j, "تقاطع %s EMA%d و EMA%d" % (
            "صعودی" if d > 0 else "نزولی", p["ema_fast"], p["ema_slow"]))

    j = _crossed(ind["macd"], ind["macd_signal"], i, look, d)
    if j is not None and _valid(ind["macd"], ind["macd_signal"][i], i, d):
        add("macd_cross", j, "عبور MACD به %s خط سیگنال" % ("بالای" if d > 0 else "زیر"))

    level = p["rsi_oversold"] if d > 0 else p["rsi_overbought"]
    j = _crossed(ind["rsi"], level, i, look, d)
    if j is not None and _valid(ind["rsi"], level, i, d):
        add("rsi_exit", j, "خروج RSI از %s (سطح %g)" % (
            "اشباع فروش" if d > 0 else "اشباع خرید", level))

    band = ind["bb_lower"] if d > 0 else ind["bb_upper"]
    j = _crossed(ind["close"], band, i, look, d)
    if j is not None and _valid(ind["close"], band[i], i, d):
        add("bb_reentry", j, "بازگشت قیمت به داخل باند %s بولینگر" % (
            "پایین" if d > 0 else "بالای"))

    if not trigger_bars:
        return None

    ratios = [ind["volume"][k] / ind["volume_avg"][k]
              for k in set(trigger_bars + [i]) if ind["volume_avg"][k]]
    ratio = max(ratios) if ratios else 0.0
    volume_ok = ratio >= s["volume_multiplier"]
    if volume_ok:
        score += w["volume"]
        reasons.append("تأیید حجم: %.1f برابر میانگین (+%d)" % (ratio, w["volume"]))
    elif s["require_volume_confirmation"]:
        return None
    else:
        warnings.append("حجم تأیید نمی‌کند (%.1f برابر میانگین)" % ratio)

    trend = ind["sma_trend"][i]
    if trend is not None:
        if (ind["close"][i] - trend) * d > 0:
            score += w["trend"]
            reasons.append("همسو با روند SMA%d (+%d)" % (p["sma_trend"], w["trend"]))
        else:
            score -= w["trend"]
            warnings.append("خلاف روند SMA%d (-%d)" % (p["sma_trend"], w["trend"]))

    h0, h1 = ind["macd_hist"][i - 1], ind["macd_hist"][i]
    if h0 is not None and h1 is not None and (h1 - h0) * d > 0:
        score += w["momentum"]
        reasons.append("شتاب MACD همسو (+%d)" % w["momentum"])

    value = ind["rsi"][i]
    if value is not None and ((d > 0 and value >= p["rsi_overbought"]) or
                              (d < 0 and value <= p["rsi_oversold"])):
        score -= 10
        warnings.append("RSI در ناحیه اشباعِ مخالف است (-10)")

    return {"side": side, "score": max(0, min(100, score)),
            "reasons": reasons, "warnings": warnings, "rules": rules}


def apply_filters(result, ind, i, cfg, context):
    """تأیید تایم‌فریم بالاتر، وضعیت BTC و قدرت روند (ADX)."""
    f, d = cfg["filters"], 1 if result["side"] == BUY else -1
    score = result["score"]
    for key, name, label in (("higher", "higher_timeframe", "روند تایم‌فریم بالاتر"),
                             ("btc", "btc_regime", "روند بیت‌کوین")):
        direction = (context or {}).get(key)
        if not f[name]["enabled"] or direction is None:
            continue
        if direction == d:
            result["reasons"].append("همسو با %s" % label)
        else:
            score -= f[name]["penalty"]
            result["warnings"].append("خلاف %s (-%d)" % (label, f[name]["penalty"]))
    strength = ind["adx"][i] if f["adx"]["enabled"] else None
    if strength is not None and strength < f["adx"]["min"]:
        score -= f["adx"]["penalty"]
        result["warnings"].append("بازار کم‌روند، ADX %.0f (-%d)" % (strength, f["adx"]["penalty"]))
    result["score"] = max(0, score)
    return result


def evaluate(ind, i, cfg, context=None):
    """بهترین سمت در کندل i یا None. سیگنال‌های متناقض امتیاز را کم می‌کنند."""
    if i < 1:
        return None
    found = [r for r in (evaluate_side(ind, i, cfg, BUY), evaluate_side(ind, i, cfg, SELL)) if r]
    if not found:
        return None
    found.sort(key=lambda r: r["score"], reverse=True)
    best = found[0]
    if len(found) == 2:
        penalty = found[1]["score"] // 2
        if best["score"] == found[1]["score"]:
            return None
        best["score"] = max(0, best["score"] - penalty)
        best["warnings"].append("سیگنال مخالف هم وجود دارد (-%d)" % penalty)
    return apply_filters(best, ind, i, cfg, context)
