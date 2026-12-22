#!/usr/bin/env python3
"""رابط خط فرمان اسکنر.  هشدار ریسک: ابزار آموزشی است و سود تضمین نمی‌شود.

    python cli.py                     اسکن پیوسته
    python cli.py --once              یک بار اسکن
    python cli.py --backtest          بک‌تست همه ارزها
    python cli.py --backtest BTC ETH  بک‌تست ارزهای مشخص
    python cli.py --evaluate          سنجش گروهی (سرمایه مشترک، دو دوره، تفکیک قانون)
    python cli.py --journal           نمایش معاملات باز
    python cli.py --taken ID          «وارد شده‌ام» (از سقف ریسک کل کم می‌شود)
    python cli.py --untake ID         لغو علامت
"""
import argparse
import logging
import os
import sys
import time

from scanner import DISCLAIMER, alerts, backtest, config, evaluate, output
from scanner.engine import HIGHER, Scanner, process
from scanner.journal import Journal

HERE = os.path.dirname(os.path.abspath(__file__))


def setup_logging(folder, verbose):
    os.makedirs(folder, exist_ok=True)
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[logging.StreamHandler(sys.stderr),
                  logging.FileHandler(os.path.join(folder, "scanner.log"), encoding="utf-8")])


def run_scan(cfg, scanner, journal):
    result = scanner.scan_once()
    new, closed = process(cfg, result, journal)
    output.record(cfg, HERE, result, new)
    print(output.render(result))
    if closed:
        print(output.render_closed(closed))
    st = journal.stats()
    print("دفتر سیگنال: %d باز، %d بسته، نرخ برد %.1f%%" % (st["open"], st["closed"], st["win_rate"]))
    alerts.notify(cfg, new, closed=closed)
    return result


def filter_candles(cfg, scanner, symbol, timeframe):
    """کندل‌های لازم برای فیلترها؛ None یعنی در دسترس نبود."""
    try:
        return scanner.market.candles(symbol, cfg["quote"], timeframe, cfg["backtest"]["bars"])[0]
    except Exception as exc:
        logging.warning("فیلتر %s %s اعمال نمی‌شود: %s", symbol, timeframe, exc)
        return None


def run_evaluate(cfg, scanner, symbols):
    """سنجش گروهی روی داده‌ای که منبع در دسترس می‌دهد (حداکثر backtest.bars کندل)."""
    higher = HIGHER[cfg["timeframe"]]
    btc = filter_candles(cfg, scanner, "BTC", higher or cfg["timeframe"])
    trades = []
    for symbol in symbols:
        try:
            candles = scanner.fetch(symbol, cfg["backtest"]["bars"])[0]
            trades += evaluate.symbol_trades(
                symbol, candles, cfg,
                filter_candles(cfg, scanner, symbol, higher) if higher else None, btc)
            print("%s ..." % symbol, file=sys.stderr)
        except Exception as exc:
            logging.error("سنجش %s: %s", symbol, exc)
    if not trades:
        print("معامله‌ای ساخته نشد.")
        return 1
    print(output.render_report(evaluate.report(trades, cfg, evaluate.middle(trades))))
    return 0


def run_backtest(cfg, scanner, symbols):
    rows = []
    higher = HIGHER[cfg["timeframe"]]
    btc = filter_candles(cfg, scanner, "BTC", higher or cfg["timeframe"])
    for symbol in symbols:
        try:
            candles, source = scanner.fetch(symbol, cfg["backtest"]["bars"])
            r = backtest.run(candles, cfg, *evaluate.filter_series(
                symbol, cfg, filter_candles(cfg, scanner, symbol, higher) if higher else None, btc))
            rows.append([symbol, source, r["bars_tested"], r["trades"], r["win_rate"],
                         r["total_pnl"], r["total_return_percent"], r["max_drawdown_percent"],
                         r["profit_factor"] if r["profit_factor"] is not None else "-",
                         r["buy_hold_percent"]])
        except Exception as exc:
            logging.error("بک‌تست %s: %s", symbol, exc)
    if rows:
        print(output.table(["SYMBOL", "SOURCE", "BARS", "TRADES", "WIN%", "PNL", "RETURN%",
                            "MAXDD%", "PF", "BUY&HOLD%"], rows))
    print(DISCLAIMER)
    return 0 if rows else 1


def main(argv=None):
    parser = argparse.ArgumentParser(description="Crypto signal scanner (analysis only)")
    parser.add_argument("--config", default=os.path.join(HERE, "config.json"))
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--backtest", nargs="*", metavar="SYMBOL")
    parser.add_argument("--evaluate", nargs="*", metavar="SYMBOL")
    parser.add_argument("--journal", action="store_true")
    parser.add_argument("--taken", metavar="ID")
    parser.add_argument("--untake", metavar="ID")
    parser.add_argument("--telegram", action="store_true", help="فعال‌کردن هشدار تلگرام")
    parser.add_argument("--test-telegram", action="store_true", help="ارسال پیام آزمایشی")
    parser.add_argument("--timeframe", choices=list(config.TIMEFRAMES))
    parser.add_argument("--min-score", type=int)
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)

    try:
        cfg = config.load(args.config)
        if args.timeframe:
            cfg["timeframe"] = args.timeframe
        if args.min_score is not None:
            cfg["min_score"] = args.min_score
        if args.telegram:
            cfg["alerts"]["telegram"] = True
        config.validate(cfg)
    except config.ConfigError as exc:
        print("خطای پیکربندی: %s" % exc, file=sys.stderr)
        return 2

    folder = os.path.join(HERE, cfg["output"]["directory"])
    setup_logging(folder, args.verbose)
    alerts.load_secrets(os.path.join(HERE, "secrets.env"))
    path = os.path.join(folder, "journal.json")

    if args.test_telegram:
        ok = alerts.send_text("پیام آزمایشی اسکنر کریپتو\n" + DISCLAIMER)
        print("ارسال شد." if ok else "ناموفق؛ TELEGRAM_BOT_TOKEN و TELEGRAM_CHAT_ID را بررسی کنید.")
        return 0 if ok else 1

    def open_journal():
        return Journal(path, cfg["backtest"]["max_holding_bars"])

    if args.taken or args.untake:
        journal = open_journal()
        if not journal.mark_taken(args.taken or args.untake, bool(args.taken)):
            print("شناسه پیدا نشد؛ فهرست: python cli.py --journal", file=sys.stderr)
            return 1
        journal.save()
        print("ثبت شد.")
        return 0
    if args.journal:
        print(output.render_open(open_journal().items))
        return 0

    scanner = Scanner(cfg)
    print(DISCLAIMER)

    if args.backtest is not None:
        return run_backtest(cfg, scanner, [s.upper() for s in args.backtest] or cfg["symbols"])

    if args.evaluate is not None:
        return run_evaluate(cfg, scanner, [s.upper() for s in args.evaluate] or cfg["symbols"])

    failures = 0
    try:
        while True:
            started = time.time()
            ok = False
            try:
                # هر بار از فایل خوانده می‌شود تا --taken در ترمینال دیگر از دست نرود
                result = run_scan(cfg, scanner, open_journal())
                ok = bool(result["rows"])
            except Exception:
                logging.exception("اسکن ناموفق بود")
            if args.once:
                return 0 if ok else 1
            failures = 0 if ok else failures + 1
            if failures == 3 and cfg["alerts"]["telegram"]:  # یک بار، تا پایش بی‌صدا نمیرد
                alerts.send_text("اسکنر سه بار پیاپی هیچ داده‌ای نگرفت؛ سرور و منبع داده را بررسی کنید.")
            time.sleep(max(5, cfg["scan_interval_seconds"] - (time.time() - started)))
    except KeyboardInterrupt:
        print("\nمتوقف شد.")
        return 0


if __name__ == "__main__":
    sys.exit(main())
