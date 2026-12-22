"""دفتر سیگنال‌ها: هر سیگنال ثبت و نتیجه آن (حد سود/ضرر/انقضا) پیگیری می‌شود."""
import json
import logging
import os
import threading

log = logging.getLogger(__name__)


class Journal:
    MAX_ITEMS = 500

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
            new = [dict(s, status="open", exit_price=None, result_percent=None)
                   for s in signals if s["id"] not in known]
            self.items.extend(new)
            self.items = self.items[-self.MAX_ITEMS:]
            return new

    def update(self, candle_map, timeframe=None):
        """وضعیت سیگنال‌های باز را با کندل‌های بعد از سیگنال به‌روز می‌کند."""
        with self._lock:
            for item in self.items:
                if item["status"] != "open" or \
                        (timeframe and item.get("timeframe", timeframe) != timeframe):
                    continue
                candles = candle_map.get(item["symbol"])
                if candles:
                    _resolve(item, candles, self.max_holding_bars)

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


def _resolve(item, candles, max_bars):
    d = 1 if item["side"] == "BUY" else -1
    if candles[0].time > item["candle_close_time"]:
        # بخشی از تاریخچه بعد از سیگنال در دسترس نیست؛ نتیجه قابل تعیین نیست
        item["status"] = "expired"
        return
    # فقط کندل‌هایی که بعد از بسته‌شدن کندل سیگنال باز شده‌اند
    later = [c for c in candles if c.time >= item["candle_close_time"]]
    for n, c in enumerate(later, 1):
        hit_sl = c.low <= item["stop_loss"] if d > 0 else c.high >= item["stop_loss"]
        hit_tp = c.high >= item["take_profit"] if d > 0 else c.low <= item["take_profit"]
        if hit_sl:  # اگر هر دو در یک کندل باشند، محافظه‌کارانه حد ضرر
            status, price = "sl", item["stop_loss"]
        elif hit_tp:
            status, price = "tp", item["take_profit"]
        elif n >= max_bars:
            status, price = "expired", c.close
        else:
            continue
        item.update(status=status, exit_price=price,
                    result_percent=round((price - item["entry"]) * d / item["entry"] * 100, 2))
        return
