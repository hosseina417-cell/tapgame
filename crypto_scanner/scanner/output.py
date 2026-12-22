"""نمایش جدول کنسول و ثبت نتایج در CSV و JSON Lines همراه با زمان."""
import csv
import json
import os
from datetime import datetime, timezone

from . import DISCLAIMER

CSV_FIELDS = ["logged_at", "id", "symbol", "side", "score", "timeframe", "source",
              "candle_close_time", "entry", "stop_loss", "take_profit", "risk_reward",
              "quantity", "notional", "max_loss", "reasons", "warnings"]


def price(value):
    if value is None:
        return "-"
    if value >= 1000:
        return "{:,.2f}".format(value)
    if value >= 1:
        return "%.4f" % value
    return "%.8f" % value if value < 0.001 else "%.6f" % value


def stamp(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def table(headers, rows):
    widths = [max(len(str(x)) for x in col) for col in zip(headers, *rows)]
    line = "+" + "+".join("-" * (w + 2) for w in widths) + "+"
    fmt = lambda r: "|" + "|".join(" %-*s " % (w, x) for w, x in zip(widths, r)) + "|"
    return "\n".join([line, fmt(headers), line] + [fmt(r) for r in rows] + [line])


def render(result):
    out = ["", "Scan %s | timeframe %s" % (stamp(result["time"]), result["timeframe"])]
    if result["signals"]:
        rows = [[s["symbol"], s["side"], s["score"], price(s["entry"]), price(s["stop_loss"]),
                 price(s["take_profit"]), "1:%.2f" % s["risk_reward"], price(s["quantity"]),
                 s["source"]] for s in result["signals"]]
        out.append(table(["SYMBOL", "SIDE", "SCORE", "ENTRY", "STOP", "TAKE", "R:R", "QTY",
                          "SOURCE"], rows))
        for s in result["signals"]:
            out.append("%s %s (امتیاز %d):" % (s["symbol"], s["side"], s["score"]))
            out += ["   - " + r for r in s["reasons"]]
            out += ["   ! " + w for w in s["warnings"]]
    else:
        out.append("سیگنالی بالاتر از آستانه پیدا نشد.")
    if result["errors"]:
        out.append("خطا در %d ارز: %s" % (len(result["errors"]), ", ".join(result["errors"])))
    if result.get("fundamentals_error"):
        out.append(result["fundamentals_error"])
    out.append(DISCLAIMER)
    return "\n".join(out)


def write_csv(path, signals, logged_at):
    """فقط سیگنال‌های داده‌شده را به انتهای CSV اضافه می‌کند."""
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    new_file = not os.path.exists(path)
    with open(path, "a", newline="", encoding="utf-8-sig" if new_file else "utf-8") as fh:
        writer = csv.DictWriter(fh, CSV_FIELDS, extrasaction="ignore")
        if new_file:
            writer.writeheader()
        for s in signals:
            writer.writerow(dict(s, logged_at=stamp(logged_at),
                                 candle_close_time=stamp(s["candle_close_time"]),
                                 reasons=" | ".join(s["reasons"]),
                                 warnings=" | ".join(s["warnings"])))


def write_json(path, result):
    """هر اسکن یک خط JSON."""
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    record = {"logged_at": stamp(result["time"]), "timeframe": result["timeframe"],
              "signals": result["signals"], "errors": result["errors"],
              "scores": {r["symbol"]: r["score"] for r in result["rows"]},
              "disclaimer": DISCLAIMER}
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")


def record(cfg, base_dir, result, new_signals):
    out = cfg["output"]
    folder = os.path.join(base_dir, out["directory"])
    if out["csv"]:
        write_csv(os.path.join(folder, "signals.csv"), new_signals, result["time"])
    if out["json"]:
        path = os.path.join(folder, "scans.jsonl")
        if os.path.exists(path) and os.path.getsize(path) > 5_000_000:
            os.replace(path, path + ".old")
        write_json(path, result)
