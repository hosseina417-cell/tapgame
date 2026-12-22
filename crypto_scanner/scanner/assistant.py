"""دستیار مدیریت ریسک: حجم معامله، هشدار قیمت، دفتر معاملات شخصی و حد ضرر ماهانه.

هیچ سفارشی ارسال نمی‌شود؛ همه چیز ثبت دستی است.
"""
import json
import os
from datetime import datetime, timezone


def position(entry, stop, capital, risk_percent, cost_percent=0.0, take=None):
    """حجمی که ضرر تا حد ضرر (با کارمزد و لغزش هر سمت) برابر ریسک تعیین‌شده شود؛ بدون اهرم."""
    if entry <= 0 or stop <= 0 or entry == stop or capital <= 0 or risk_percent <= 0:
        raise ValueError("ورود، حد ضرر، سرمایه و ریسک باید مثبت باشند و حد ضرر با ورود برابر نباشد")
    cost = cost_percent / 100
    per_unit = abs(entry - stop) + cost * (entry + stop)
    quantity = min(capital * risk_percent / 100 / per_unit, capital / entry)
    out = {"side": "BUY" if stop < entry else "SELL", "quantity": quantity,
           "notional": quantity * entry, "max_loss": quantity * per_unit, "risk_reward": None}
    if take:
        out["risk_reward"] = round((abs(take - entry) - cost * (entry + take)) / per_unit, 2)
    return out


def pnl(trade, exit_price, cost_percent=0.0):
    d = 1 if trade["side"] == "BUY" else -1
    gross = (exit_price - trade["entry"]) * d * trade["quantity"]
    return gross - cost_percent / 100 * trade["quantity"] * (trade["entry"] + exit_price)


def month_pnl(trades, now):
    def month(ts):
        return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m")
    return sum(t["pnl"] for t in trades if t.get("closed") and month(t["closed"]) == month(now))


def loss_limit_hit(trades, now, capital, limit_percent):
    return month_pnl(trades, now) <= -capital * limit_percent / 100


def check_alerts(alerts, prices):
    """هشدارهایی که اکنون فعال شدند (هر هشدار فقط یک بار)."""
    hit = []
    for a in alerts:
        price = prices.get(a["symbol"])
        if a.get("done") or price is None:
            continue
        if (price >= a["price"]) if a["direction"] == "above" else (price <= a["price"]):
            a["done"] = True
            hit.append(dict(a, current=price))
    return hit


def alert_line(a):
    return "هشدار قیمت: %s %s %g شد (اکنون %g)" % (
        a["symbol"], "بالای" if a["direction"] == "above" else "زیر", a["price"], a["current"])


class Store:
    """ذخیره هشدارها و معاملات شخصی در یک فایل JSON."""

    def __init__(self, path):
        self.path = path
        self.data = {"alerts": [], "trades": []}
        try:
            with open(path, encoding="utf-8") as fh:
                self.data.update(json.load(fh))
        except FileNotFoundError:
            pass

    def add_alert(self, symbol, direction, price):
        if direction not in ("above", "below") or price <= 0:
            raise ValueError("جهت باید above یا below و قیمت مثبت باشد")
        self.data["alerts"].append({"symbol": symbol.upper(), "direction": direction, "price": price})

    def add_trade(self, symbol, side, entry, quantity, now):
        side = side.upper()
        if side not in ("BUY", "SELL") or entry <= 0 or quantity <= 0:
            raise ValueError("سمت BUY یا SELL و قیمت و مقدار مثبت")
        number = 1 + max([t["id"] for t in self.data["trades"]], default=0)
        self.data["trades"].append({"id": number, "symbol": symbol.upper(), "side": side,
                                    "entry": entry, "quantity": quantity, "opened": now,
                                    "closed": None, "exit": None, "pnl": None})
        return number

    def close_trade(self, number, exit_price, cost_percent, now):
        for t in self.data["trades"]:
            if t["id"] == number and not t["closed"] and exit_price > 0:
                t.update(closed=now, exit=exit_price, pnl=round(pnl(t, exit_price, cost_percent), 2))
                return t
        return None

    def save(self):
        os.makedirs(os.path.dirname(os.path.abspath(self.path)), exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(self.data, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, self.path)
