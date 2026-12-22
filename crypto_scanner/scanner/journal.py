"""دفتر سیگنال‌ها: هر سیگنال ثبت و نتیجه آن (حد سود/ضرر/انقضا) پیگیری می‌شود."""
import json
import logging
import os
import threading

log = logging.getLogger(__name__)


class Journal:
    MAX_ITEMS = 2000

    def __init__(self, path, max_holding_bars=60):
        self.path, self.max_holding_bars = path, max_holding_bars
        self._lock = threading.Lock()
        self.items = []
        try:
            with open(path, encoding="utf-8") as fh:
                self.items = json.load(fh)
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as exc:
            log.error("دفتر سیگنال خوانده نشد: %s", exc)
            try:
                os.replace(path, path + ".bak")
            except OSError:
                pass

    def add(self, signals):
        """سیگنال‌های جدید (بر اساس id) را اضافه و برمی‌گرداند."""
        with self._lock:
            known = {s["id"] for s in self.items}
            new = [dict(s, status="open", exit_price=None, result_percent=None, taken=False)
                   for s in signals if s["id"] not in known]
            self.items.extend(new)
            self.items = self.items[-self.MAX_ITEMS:]
            return new

    def update(self, candle_map, timeframe=None, forming=None, cost_percent=0.0):
        """وضعیت سیگنال‌های باز را به‌روز می‌کند و بسته‌شده‌های جدید را برمی‌گرداند.

        cost_percent کارمزد+لغزش هر سمت است و از نتیجه کم می‌شود. کندل در حال تشکیل
        فقط برای تشخیص لمس حد ضرر/سود استفاده می‌شود.
        """
        closed = []
        with self._lock:
            for item in self.items:
                if item["status"] != "open" or \
                        (timeframe and item.get("timeframe", timeframe) != timeframe):
                    continue
                candles = candle_map.get(item["symbol"])
                if candles:
                    _resolve(item, candles, self.max_holding_bars,
                             (forming or {}).get(item["symbol"]), cost_percent)
                    if item["status"] != "open":
                        closed.append(item)
        return closed

    def mark_taken(self, signal_id, taken=True):
        with self._lock:
            for item in self.items:
                if item["id"] == signal_id:
                    item["taken"] = taken
                    return True
        return False

    def taken_open(self):
        """{id: معامله} برای معاملات بازی که کاربر وارد شده است."""
        with self._lock:
            return {s["id"]: s for s in self.items if s.get("taken") and s["status"] == "open"}

    def exposure(self, capital):
        """(درصد ریسک، ارزش) معاملات بازی که کاربر وارد شده است."""
        with self._lock:
            taken = [s for s in self.items if s.get("taken") and s["status"] == "open"]
        return (sum(s.get("max_loss", 0) for s in taken) / capital * 100,
                sum(s.get("notional", 0) for s in taken))

    def stats(self):
        done = [s for s in self.items if s["status"] != "open"]
        closed = [s for s in done if s["result_percent"] is not None]  # نتیجه نامعلوم حساب نمی‌شود
        wins = sum(1 for s in closed if s["result_percent"] > 0)
        return {"open": len(self.items) - len(done), "closed": len(closed), "wins": wins,
                "win_rate": round(wins / len(closed) * 100, 1) if closed else 0.0}

    def save(self):
        with self._lock:
            os.makedirs(os.path.dirname(os.path.abspath(self.path)), exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(self.items, fh, ensure_ascii=False, indent=1)
            os.replace(tmp, self.path)


def _resolve(item, candles, max_bars, forming=None, cost_percent=0.0):
    d = 1 if item["side"] == "BUY" else -1
    if candles[0].time > item["candle_close_time"]:
        # بخشی از تاریخچه بعد از سیگنال در دسترس نیست؛ نتیجه قابل تعیین نیست
        item["status"] = "expired"
        return
    # فقط کندل‌هایی که بعد از بسته‌شدن کندل سیگنال باز شده‌اند
    later = [c for c in candles if c.time >= item["candle_close_time"]]
    closed_count = len(later)
    if forming and forming.time >= item["candle_close_time"]:
        later.append(forming)
    for n, c in enumerate(later, 1):
        hit_sl = c.low <= item["stop_loss"] if d > 0 else c.high >= item["stop_loss"]
        hit_tp = c.high >= item["take_profit"] if d > 0 else c.low <= item["take_profit"]
        if hit_sl:  # اگر هر دو در یک کندل باشند، محافظه‌کارانه حد ضرر
            status, price = "sl", item["stop_loss"]
        elif hit_tp:
            status, price = "tp", item["take_profit"]
        elif n >= max_bars and n <= closed_count:
            status, price = "expired", c.close
        else:
            continue
        gross = (price - item["entry"]) * d / item["entry"] * 100
        net = gross - cost_percent * (item["entry"] + price) / item["entry"]
        item.update(status=status, exit_price=price, result_percent=round(net, 2),
                    gross_percent=round(gross, 2), closed_time=c.time)
        return
