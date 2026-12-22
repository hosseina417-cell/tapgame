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
    python cli.py --report            گزارش معامله کاغذی
    python cli.py --strategies        وضعیت استراتژی‌های کند
    python cli.py --alert BTC above 100000
    python cli.py --size 100 95 [110] حجم مناسب برای ورود، حد ضرر و حد سود
    python cli.py --buy BTC 100 0.5   ثبت معامله شخصی (فروش استقراضی: --short)
    python cli.py --close 1 110       بستن معامله شخصی
    python cli.py --trades            معاملات شخصی و هشدارها
"""
import argparse
import json
import logging
import os
import sys
import time

from scanner import DISCLAIMER, alerts, assistant, backtest, config, evaluate, output, paper, pump, strategies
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


def load_state(folder):
    try:
        with open(os.path.join(folder, "state.json"), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def save_state(folder, state):
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, "state.json")
    with open(path + ".tmp", "w", encoding="utf-8") as fh:
        json.dump(state, fh)
    os.replace(path + ".tmp", path)


def paper_report(cfg, journal, state, btc_price, now):
    return paper.report(journal.items, btc_price, state.get("paper"),
                        cfg["risk"]["risk_per_trade_percent"], now)


def extras(cfg, folder, journal, result, now=None):
    """پامپ/دامپ، هشدار قیمت و گزارش هفتگی؛ متن پیام‌های تازه را برمی‌گرداند."""
    now = now or int(time.time())
    state = load_state(folder)
    btc = result["prices"].get("BTC")
    messages = [pump.line(e) for e in pump.fresh(
        result["pumps"], state.setdefault("pump_seen", {}), now, cfg["pump"]["cooldown_hours"])]
    if messages:
        messages.append("دنبال کردن پامپ معمولا زیان‌ده است؛ این توصیه خرید نیست.")
    store = assistant.Store(os.path.join(folder, "assistant.json"))
    hit = assistant.check_alerts(store.data["alerts"], result["prices"])
    if hit:
        store.save()
        messages += [assistant.alert_line(a) for a in hit]
    if btc and not state.get("paper"):
        state["paper"] = {"time": now, "btc": btc}
        state["report_time"] = now
    if state.get("report_time") and now - state["report_time"] >= paper.WEEK:
        state["report_time"] = now
        messages.append(paper.text(paper_report(cfg, journal, state, btc, now)))
    month = time.strftime("%Y-%m", time.gmtime(now))
    if state.get("loss_warned") != month and assistant.loss_limit_hit(
            store.data["trades"], now, cfg["risk"]["capital"], cfg["assistant"]["monthly_loss_limit_percent"]):
        state["loss_warned"] = month
        messages.append("به حد ضرر ماهانه رسیدید؛ معامله جدید نگیرید.")
    save_state(folder, state)
    return messages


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
    messages = extras(cfg, os.path.join(HERE, cfg["output"]["directory"]), journal, result)
    if messages:
        text = "\n".join(messages)
        print(text)
        if cfg["alerts"]["telegram"]:
            alerts.send_text(text)
        if cfg["alerts"]["email"]:
            alerts.send_email(os.environ, text)
    return result


def run_assistant(cfg, args, folder):
    """دستورهای دستیار؛ None یعنی هیچ‌کدام خواسته نشده."""
    store = assistant.Store(os.path.join(folder, "assistant.json"))
    cost = cfg["backtest"]["fee_percent"] + cfg["backtest"]["slippage_percent"]
    now = int(time.time())
    risk_cfg = cfg["risk"]
    try:
        if args.size:
            entry, stop = float(args.size[0]), float(args.size[1])
            out = assistant.position(entry, stop, risk_cfg["capital"], risk_cfg["risk_per_trade_percent"],
                                     cost, float(args.size[2]) if len(args.size) > 2 else None)
            print("مقدار %g | ارزش %.2f | حداکثر ضرر %.2f | R:R %s" % (
                out["quantity"], out["notional"], out["max_loss"], out["risk_reward"] or "-"))
        elif args.alert:
            if args.alert[0].upper() not in cfg["symbols"]:
                raise ValueError("این ارز در فهرست اسکن نیست")
            store.add_alert(args.alert[0], args.alert[1], float(args.alert[2]))
            store.save()
            print("هشدار ثبت شد.")
        elif args.buy:
            number = store.add_trade(args.buy[0], "SELL" if args.short else "BUY",
                                     float(args.buy[1]), float(args.buy[2]), now)
            store.save()
            print("معامله %d ثبت شد." % number)
        elif args.close:
            trade = store.close_trade(int(args.close[0]), float(args.close[1]), cost, now)
            if not trade:
                print("معامله باز با این شماره پیدا نشد.", file=sys.stderr)
                return 1
            store.save()
            print("سود/زیان خالص: %+.2f" % trade["pnl"])
        elif not args.trades:
            return None
        if args.trades:
            for t in store.data["trades"][-30:]:
                print("#%d %s %s ورود %g مقدار %g %s" % (
                    t["id"], t["side"], t["symbol"], t["entry"], t["quantity"],
                    "سود/زیان %+.2f" % t["pnl"] if t["closed"] else "باز"))
            for a in store.data["alerts"]:
                print("هشدار %s %s %g %s" % (a["symbol"], a["direction"], a["price"],
                                            "(فعال شده)" if a.get("done") else ""))
        print("سود/زیان این ماه: %+.2f" % assistant.month_pnl(store.data["trades"], now))
        if assistant.loss_limit_hit(store.data["trades"], now, risk_cfg["capital"],
                                    cfg["assistant"]["monthly_loss_limit_percent"]):
            print("به حد ضرر ماهانه رسیدید؛ معامله جدید نگیرید.")
        return 0
    except (ValueError, IndexError) as exc:
        print("ورودی نامعتبر: %s" % exc, file=sys.stderr)
        return 2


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
    parser.add_argument("--report", action="store_true")
    parser.add_argument("--strategies", action="store_true")
    parser.add_argument("--alert", nargs=3, metavar=("SYMBOL", "above|below", "PRICE"))
    parser.add_argument("--size", nargs="+", metavar="PRICE")
    parser.add_argument("--buy", nargs=3, metavar=("SYMBOL", "PRICE", "QTY"))
    parser.add_argument("--short", action="store_true")
    parser.add_argument("--close", nargs=2, metavar=("ID", "PRICE"))
    parser.add_argument("--trades", action="store_true")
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

    code = run_assistant(cfg, args, folder)
    if code is not None:
        return code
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

    if args.strategies:
        print(strategies.text(scanner.strategy_snapshot()))
        return 0
    if args.report:
        try:
            btc = scanner.fetch("BTC")[0][-1].close
        except Exception as exc:
            logging.warning("قیمت بیت‌کوین در دسترس نیست: %s", exc)
            btc = None
        print(paper.text(paper_report(cfg, open_journal(), load_state(folder), btc, int(time.time()))))
        return 0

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
