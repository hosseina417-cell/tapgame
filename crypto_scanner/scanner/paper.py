"""گزارش معامله کاغذی: اگر همه سیگنال‌های ثبت‌شده اجرا می‌شدند چه می‌شد، در برابر بیت‌کوین.

ساده‌سازی: هر معامله بسته‌شده با ریسک ثابت، پشت سر هم مرکب می‌شود؛ سقف ریسک هم‌زمان
اعمال نمی‌شود و معاملات باز حساب نمی‌شوند.
"""
WEEK = 7 * 86400


def report(items, btc_price, start, risk_percent, now):
    """start = {"time", "btc"} لحظه آغاز معامله کاغذی یا None."""
    closed = [s for s in items if s["status"] != "open" and s.get("result_percent") is not None
              and s.get("stop_percent")
              and (not start or (s.get("closed_time") or 0) >= start["time"])]
    closed.sort(key=lambda s: s.get("closed_time") or 0)

    def stats(group):
        results = [s["result_percent"] / s["stop_percent"] for s in group]
        equity = 1.0
        for r in results:
            equity *= 1 + risk_percent / 100 * r
        n = len(results)
        return {"trades": n,
                "win_rate": round(100 * sum(r > 0 for r in results) / n, 1) if n else 0.0,
                "avg_r": round(sum(results) / n, 3) if n else 0.0,
                "return_percent": round((equity - 1) * 100, 2)}

    btc = None
    if start and start.get("btc") and btc_price:
        btc = round((btc_price / start["btc"] - 1) * 100, 2)
    return {"week": stats([s for s in closed if (s.get("closed_time") or 0) >= now - WEEK]),
            "all": stats(closed), "open": sum(s["status"] == "open" for s in items),
            "days": int((now - start["time"]) // 86400) if start else 0, "btc_percent": btc}


def text(r):
    def part(name, x):
        return "%s: %d معامله بسته، برد %.1f%%، میانگین R %+.3f، بازده فرضی %+.2f%%" % (
            name, x["trades"], x["win_rate"], x["avg_r"], x["return_percent"])
    lines = ["گزارش معامله کاغذی (روز %d، %d باز)" % (r["days"], r["open"]),
             part("۷ روز اخیر", r["week"]), part("از آغاز", r["all"])]
    if r["btc_percent"] is not None:
        lines.append("نگه‌داشتن بیت‌کوین در همین مدت: %+.2f%%" % r["btc_percent"])
    if r["all"]["trades"] < 30:
        lines.append("کمتر از ۳۰ معامله؛ هنوز برای قضاوت کافی نیست.")
    return "\n".join(lines)
