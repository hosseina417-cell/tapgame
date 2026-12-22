#!/usr/bin/env python3
"""رابط خط فرمان اسکنر.  هشدار ریسک: ابزار آموزشی است و سود تضمین نمی‌شود.

    python cli.py                     اسکن پیوسته
    python cli.py --once              یک بار اسکن
    python cli.py --backtest          بک‌تست همه ارزها
    python cli.py --backtest BTC ETH  بک‌تست ارزهای مشخص
"""
import argparse
import logging
import os
import sys
import time

from scanner import DISCLAIMER, alerts, backtest, config, output
from scanner.engine import Scanner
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
    new = journal.add(result["signals"])
    journal.update(result["candles"], cfg["timeframe"])
    journal.save()
    output.record(cfg, HERE, result, new)
    print(output.render(result))
    s = journal.stats()
    print("دفتر سیگنال: %d باز، %d بسته، نرخ برد %.1f%%" % (s["open"], s["closed"], s["win_rate"]))
    alerts.notify(cfg, new)
    return result


def run_backtest(cfg, scanner, symbols):
    rows = []
    for symbol in symbols:
        try:
            candles, source = scanner.fetch(symbol, cfg["backtest"]["bars"])
            r = backtest.run(candles, cfg)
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
        config.validate(cfg)
    except config.ConfigError as exc:
        print("خطای پیکربندی: %s" % exc, file=sys.stderr)
        return 2

    folder = os.path.join(HERE, cfg["output"]["directory"])
    setup_logging(folder, args.verbose)
    alerts.load_secrets(os.path.join(HERE, "secrets.env"))
    scanner = Scanner(cfg)
    print(DISCLAIMER)

    if args.backtest is not None:
        return run_backtest(cfg, scanner, [s.upper() for s in args.backtest] or cfg["symbols"])

    journal = Journal(os.path.join(folder, "journal.json"), cfg["backtest"]["max_holding_bars"])
    try:
        while True:
            started = time.time()
            try:
                result = run_scan(cfg, scanner, journal)
                if args.once:
                    return 0 if result["rows"] else 1
            except Exception:
                logging.exception("اسکن ناموفق بود")
                if args.once:
                    return 1
            time.sleep(max(5, cfg["scan_interval_seconds"] - (time.time() - started)))
    except KeyboardInterrupt:
        print("\nمتوقف شد.")
        return 0


if __name__ == "__main__":
    sys.exit(main())
