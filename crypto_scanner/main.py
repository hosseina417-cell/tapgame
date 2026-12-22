# -*- coding: utf-8 -*-
"""رابط گرافیکی (Kivy) برای اندروید و دسکتاپ.

هشدار ریسک: ابزار تحلیلی و آموزشی است؛ سود تضمین نمی‌شود و معامله خودکار ندارد.
اسکن فقط تا وقتی برنامه باز است انجام می‌شود (صفحه روشن نگه داشته می‌شود).
"""
import json
import logging
import os
import threading
import time

os.environ.setdefault("KIVY_NO_ARGS", "1")

from kivy.app import App
from kivy.clock import Clock, mainthread
from kivy.core.clipboard import Clipboard
from kivy.core.text import Label as CoreLabel
from kivy.core.text import LabelBase
from kivy.core.window import Window
from kivy.graphics import Color, RoundedRectangle
from kivy.metrics import dp, sp
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.label import Label
from kivy.uix.popup import Popup
from kivy.uix.scrollview import ScrollView
from kivy.uix.spinner import Spinner, SpinnerOption
from kivy.uix.textinput import TextInput
from kivy.utils import get_color_from_hex as hexc

import arabic_reshaper
from bidi.algorithm import get_display

from scanner import DISCLAIMER, alerts, backtest, config, output
from scanner.engine import Scanner
from scanner.journal import Journal

log = logging.getLogger("ui")
HERE = os.path.dirname(os.path.abspath(__file__))
LabelBase.register(name="Vazir",
                   fn_regular=os.path.join(HERE, "assets", "Vazirmatn-Regular.ttf"),
                   fn_bold=os.path.join(HERE, "assets", "Vazirmatn-Bold.ttf"))

BG, CARD, CARD2 = hexc("#0B1020"), hexc("#151B2E"), hexc("#232C4A")
FG, DIM = hexc("#E6EDF3"), hexc("#8B949E")
GREEN, RED, YELLOW, ACCENT = hexc("#22C55E"), hexc("#EF4444"), hexc("#F59E0B"), hexc("#6366F1")
_reshaper = arabic_reshaper.ArabicReshaper()


def fa(text):
    """یک خط فارسی/ترکیبی را برای نمایش در Kivy آماده می‌کند."""
    text = str(text)
    if not any("\u0600" <= ch <= "\u06ff" for ch in text):
        return text
    return get_display(_reshaper.reshape(text), base_dir="R")


class RLabel(Label):
    """برچسب راست‌چین با شکستن خط پیش از الگوریتم bidi (ترتیب خطوط حفظ می‌شود)."""

    def __init__(self, text="", size=14, color=FG, bold=False, halign="right", **kw):
        super().__init__(font_name="Vazir", font_size=sp(size), color=color, bold=bold,
                         halign=halign, valign="middle", size_hint_y=None, **kw)
        self.raw = str(text)
        self.bind(width=lambda *a: self._layout(),
                  texture_size=lambda s, ts: setattr(s, "height", ts[1] + dp(4)))
        self._layout()

    def set_text(self, text):
        self.raw = str(text)
        self._layout()

    def _layout(self):
        limit = self.width - dp(4)
        if limit <= dp(120):
            self.text = fa(self.raw)
            return
        measure = CoreLabel(font_name="Vazir", font_size=self.font_size, bold=self.bold)
        lines = []
        for paragraph in self.raw.split("\n"):
            line = ""
            for word in paragraph.split(" "):
                trial = (line + " " + word) if line else word
                if line and measure.get_extents(_reshaper.reshape(trial))[0] > limit:
                    lines.append(line)
                    line = word
                else:
                    line = trial
            lines.append(line)
        self.text_size = (self.width, None)
        self.text = "\n".join(fa(x) for x in lines)


def paint(widget, color, radius=10):
    with widget.canvas.before:
        Color(rgba=color)
        rect = RoundedRectangle(radius=[dp(radius)])
    widget.bind(pos=lambda s, v: setattr(rect, "pos", v), size=lambda s, v: setattr(rect, "size", v))


class VBox(BoxLayout):
    def __init__(self, color=None, **kw):
        kw.setdefault("orientation", "vertical")
        kw.setdefault("size_hint_y", None)
        kw.setdefault("spacing", dp(6))
        super().__init__(**kw)
        self.bind(minimum_height=self.setter("height"))
        if color:
            paint(self, color)


class Card(ButtonBehavior, VBox):
    def __init__(self, **kw):
        kw.setdefault("padding", [dp(12), dp(8)])
        kw.setdefault("color", CARD)
        super().__init__(**kw)


def button(text, on_press, color=CARD2, height=46, **kw):
    b = Button(text=fa(text), font_name="Vazir", font_size=sp(14), size_hint_y=None,
               height=dp(height), background_normal="", background_color=color, **kw)
    b.bind(on_release=lambda *a: on_press())
    return b


def row(*widgets, height=46):
    box = BoxLayout(size_hint_y=None, height=dp(height), spacing=dp(6))
    for w in widgets:
        box.add_widget(w)
    return box


class LtrOption(SpinnerOption):
    def __init__(self, **kw):
        kw.setdefault("height", dp(44))
        super().__init__(**kw)


def spinner(value, values):
    return Spinner(text=value, values=values, option_cls=LtrOption, size_hint_y=None,
                   height=dp(46), background_normal="", background_color=CARD2)


def popup(title, content_box):
    scroll = ScrollView()
    scroll.add_widget(content_box)
    outer = BoxLayout(orientation="vertical", spacing=dp(8))
    outer.add_widget(scroll)
    p = Popup(title=fa(title), title_font="Vazir", title_align="right", content=outer,
              size_hint=(0.95, 0.85))
    outer.add_widget(button("بستن", p.dismiss, ACCENT))
    p.open()
    return p


def side_name(side):
    return "خرید" if side == "BUY" else "فروش"


class ScannerApp(App):
    title = "Crypto Scanner"

    # ---------- راه‌اندازی ----------
    def build(self):
        Window.clearcolor = BG
        self.data_dir = self.user_data_dir
        os.makedirs(self.data_dir, exist_ok=True)
        logging.getLogger().addHandler(self._log_handler())
        self.config_path = os.path.join(self.data_dir, "config.json")
        self.secrets_path = os.path.join(self.data_dir, "secrets.json")
        self.seen_path = os.path.join(self.data_dir, "disclaimer_ok")
        self.reload_settings()
        self.result = None
        self.busy = False
        self.next_scan = 0
        self.stop_event = threading.Event()
        self.auto = True
        self.tab = "signals"

        root = BoxLayout(orientation="vertical", padding=dp(6), spacing=dp(6))
        root.add_widget(RLabel("اسکنر کریپتو", size=19, bold=True, halign="center"))
        root.add_widget(RLabel("فقط آموزشی؛ سود تضمین نمی‌شود. معامله خودکار ندارد.",
                               size=11, color=YELLOW, halign="center"))
        self.status = RLabel("آماده", size=12, color=DIM, halign="center")
        root.add_widget(self.status)
        self.auto_button = button("توقف اسکن خودکار", self.toggle_auto)
        root.add_widget(row(self.auto_button, button("اسکن الان", self.scan, ACCENT)))
        self.scroll = ScrollView()
        root.add_widget(self.scroll)
        nav = BoxLayout(size_hint_y=None, height=dp(52), spacing=dp(4))
        self.nav = {}
        for key, label in (("settings", "تنظیمات"), ("backtest", "بک‌تست"),
                           ("journal", "دفتر"), ("market", "بازار"), ("signals", "سیگنال‌ها")):
            self.nav[key] = button(label, lambda k=key: self.show(k), height=52)
            nav.add_widget(self.nav[key])
        root.add_widget(nav)
        self.show("signals")
        Clock.schedule_interval(self.tick, 1)
        if not os.path.exists(self.seen_path):
            Clock.schedule_once(lambda dt: self.show_disclaimer(), 0.5)
        return root

    def _log_handler(self):
        from logging.handlers import RotatingFileHandler
        h = RotatingFileHandler(os.path.join(self.data_dir, "scanner.log"),
                                maxBytes=500_000, backupCount=1, encoding="utf-8")
        h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
        return h

    def reload_settings(self):
        path = self.config_path if os.path.exists(self.config_path) else \
            os.path.join(HERE, "config.json")
        try:
            self.cfg = config.load(path)
        except config.ConfigError as exc:
            log.error("%s", exc)
            self.cfg = config.build()
        self.secrets = {}
        try:
            with open(self.secrets_path, encoding="utf-8") as fh:
                self.secrets = json.load(fh)
        except (OSError, ValueError):
            pass
        self.scanner = Scanner(self.cfg)
        self.scanner.fundamentals.api_key = self.secrets.get("COINGECKO_API_KEY")
        self.journal = Journal(os.path.join(self.data_dir, "journal.json"),
                               self.cfg["backtest"]["max_holding_bars"])

    def show_disclaimer(self):
        box = VBox(padding=dp(8))
        box.add_widget(RLabel(DISCLAIMER, size=15))
        box.add_widget(RLabel("امتیاز سیگنال فقط هم‌گرایی قوانین تکنیکال را نشان می‌دهد "
                              "و احتمال سود نیست. قبل از هر تصمیم خودتان بررسی کنید.",
                              size=13, color=DIM))
        p = popup("هشدار ریسک", box)
        p.bind(on_dismiss=lambda *a: open(self.seen_path, "w").close())

    def on_pause(self):
        return True

    def on_stop(self):
        self.stop_event.set()

    # ---------- اسکن ----------
    def toggle_auto(self):
        self.auto = not self.auto
        self.auto_button.text = fa("توقف اسکن خودکار" if self.auto else "شروع اسکن خودکار")
        self.next_scan = 0

    def tick(self, dt):
        if self.busy:
            return
        if self.auto and time.time() >= self.next_scan:
            self.scan()
        elif self.result:
            tail = "اسکن بعدی: %d ثانیه" % max(0, self.next_scan - time.time()) if self.auto \
                else "اسکن خودکار متوقف است"
            self.status.set_text("آخرین اسکن %s | %s" % (
                time.strftime("%H:%M:%S", time.localtime(self.result["time"])), tail))

    def scan(self):
        if self.busy:
            return
        self.busy = True
        self.status.set_text("در حال اسکن...")
        threading.Thread(target=self._scan_worker, args=(self.scanner, self.journal, self.cfg),
                         daemon=True).start()

    def _scan_worker(self, scanner, journal, cfg):
        try:
            result = scanner.scan_once(progress=self._progress, stop=self.stop_event)
            new = journal.add(result["signals"])
            journal.update(result["candles"])
            journal.save()
            output.record(cfg, self.data_dir, result, new)
            alerts.notify(cfg, new, self.secrets)
            self._scan_done(result, None)
        except Exception as exc:
            log.exception("scan failed")
            self._scan_done(None, str(exc))

    @mainthread
    def _progress(self, done, total, symbol):
        self.status.set_text("در حال اسکن %s (%d از %d)" % (symbol, done, total))

    @mainthread
    def _scan_done(self, result, error):
        self.busy = False
        self.next_scan = time.time() + self.cfg["scan_interval_seconds"]
        if error:
            self.status.set_text("خطا: " + error)
            return
        self.result = result
        log.info("scan done: %d rows, %d signals, %d errors", len(result["rows"]),
                 len(result["signals"]), len(result["errors"]))
        print("SCAN_DONE rows=%d signals=%d errors=%d" % (
            len(result["rows"]), len(result["signals"]), len(result["errors"])))
        if self.tab in ("signals", "market", "journal"):
            self.show(self.tab)
        self.tick(0)

    # ---------- صفحه‌ها ----------
    def show(self, tab):
        self.tab = tab
        for key, b in self.nav.items():
            b.background_color = ACCENT if key == tab else CARD2
        box = VBox(padding=[0, dp(4)])
        getattr(self, "page_" + tab)(box)
        self.scroll.clear_widgets()
        self.scroll.add_widget(box)
        self.scroll.scroll_y = 1

    def page_signals(self, box):
        if not self.result:
            box.add_widget(RLabel("منتظر نتیجه اولین اسکن...", color=DIM, halign="center"))
            return
        if not self.result["signals"]:
            box.add_widget(RLabel("الان سیگنالی بالاتر از امتیاز %d وجود ندارد. "
                                  "وضعیت همه ارزها در بخش «بازار» است." % self.cfg["min_score"],
                                  color=DIM, halign="center"))
        for s in self.result["signals"]:
            card = Card()
            color = GREEN if s["side"] == "BUY" else RED
            card.add_widget(RLabel("%s %s | امتیاز %d از ۱۰۰" % (
                side_name(s["side"]), s["symbol"], s["score"]), size=17, bold=True, color=color))
            card.add_widget(RLabel("ورود: %s\nحد ضرر: %s  (%.2f%%)\nحد سود: %s  (%.2f%%)\n"
                                   "ریسک به ریوارد: 1:%.2f" % (
                                       output.price(s["entry"]), output.price(s["stop_loss"]),
                                       s["stop_percent"], output.price(s["take_profit"]),
                                       s["take_percent"], s["risk_reward"])))
            card.add_widget(RLabel("، ".join(r.split(" (+")[0] for r in s["reasons"]),
                                   size=12, color=DIM))
            card.bind(on_release=lambda w, s=s: self.show_signal(s))
            box.add_widget(card)
        if self.result["errors"]:
            box.add_widget(RLabel("دریافت داده %d ارز ناموفق بود (جزئیات در بخش بازار)."
                                  % len(self.result["errors"]), size=12, color=YELLOW))

    def show_signal(self, s):
        box = VBox(padding=dp(8))
        box.add_widget(RLabel("%s %s | امتیاز %d" % (side_name(s["side"]), s["symbol"], s["score"]),
                              size=18, bold=True))
        box.add_widget(RLabel("تایم‌فریم: %s | منبع: %s\nبسته‌شدن کندل: %s" % (
            s["timeframe"], s["source"], output.stamp(s["candle_close_time"])), size=12, color=DIM))
        box.add_widget(RLabel("ورود: %s\nحد ضرر: %s\nحد سود: %s\nریسک به ریوارد: 1:%.2f" % (
            output.price(s["entry"]), output.price(s["stop_loss"]),
            output.price(s["take_profit"]), s["risk_reward"])))
        box.add_widget(RLabel("حجم پیشنهادی: %s %s\nارزش: %.2f | حداکثر ضرر: %.2f دلار" % (
            output.price(s["quantity"]), s["symbol"], s["notional"], s["max_loss"])))
        box.add_widget(RLabel("دلایل سیگنال", bold=True, color=GREEN))
        for reason in s["reasons"]:
            box.add_widget(RLabel("- " + reason, size=13))
        if s["warnings"]:
            box.add_widget(RLabel("هشدارها", bold=True, color=YELLOW))
            for warning in s["warnings"]:
                box.add_widget(RLabel("- " + warning, size=13))
        if s["side"] == "SELL":
            box.add_widget(RLabel("در بازار اسپات، «فروش» یعنی خروج از دارایی؛ فروش استقراضی "
                                  "ریسک بسیار بیشتری دارد.", size=12, color=YELLOW))
        text = alerts.message([s])
        box.add_widget(button("کپی متن سیگنال", lambda: Clipboard.copy(text)))
        popup("جزئیات سیگنال", box)

    def page_market(self, box):
        if not self.result:
            box.add_widget(RLabel("هنوز اسکنی انجام نشده.", color=DIM, halign="center"))
            return
        for r in self.result["rows"]:
            card = Card()
            color = DIM if not r["side"] else (GREEN if r["side"] == "BUY" else RED)
            side = side_name(r["side"]) if r["side"] else "بدون محرک"
            card.add_widget(RLabel("%s | %s | %s %d" % (
                r["symbol"], output.price(r["price"]), side, r["score"]), color=color, bold=True))
            rsi = "-" if r["rsi"] is None else "%.1f" % r["rsi"]
            card.add_widget(RLabel("RSI %s | %s %s" % (rsi, r["source"], r.get("note", "")),
                                   size=11, color=DIM))
            box.add_widget(card)
        for symbol, error in self.result["errors"].items():
            box.add_widget(RLabel("%s: %s" % (symbol, error[:200]), size=11, color=YELLOW))

    def page_journal(self, box):
        stats = self.journal.stats()
        box.add_widget(RLabel("باز: %d | بسته: %d | نرخ برد: %.1f%%" % (
            stats["open"], stats["closed"], stats["win_rate"]), bold=True, halign="center"))
        box.add_widget(button("کپی CSV سیگنال‌ها", self.copy_csv))
        names = {"open": "باز", "tp": "حد سود", "sl": "حد ضرر", "expired": "منقضی"}
        for s in reversed(self.journal.items[-60:]):
            card = Card()
            result = "" if s["result_percent"] is None else " %+.2f%%" % s["result_percent"]
            color = FG if s["status"] == "open" else (GREEN if s["result_percent"] > 0 else RED)
            card.add_widget(RLabel("%s %s | %s%s" % (
                side_name(s["side"]), s["symbol"], names[s["status"]], result),
                color=color, bold=True))
            card.add_widget(RLabel("%s | ورود %s | امتیاز %d" % (
                output.stamp(s["candle_close_time"]), output.price(s["entry"]), s["score"]),
                size=11, color=DIM))
            card.bind(on_release=lambda w, s=s: self.show_signal(s))
            box.add_widget(card)

    def copy_csv(self):
        path = os.path.join(self.data_dir, self.cfg["output"]["directory"], "signals.csv")
        try:
            with open(path, encoding="utf-8-sig") as fh:
                Clipboard.copy(fh.read()[-200_000:])
            self.status.set_text("CSV کپی شد")
        except OSError:
            self.status.set_text("هنوز سیگنالی ثبت نشده")

    def page_backtest(self, box):
        box.add_widget(RLabel("قوانین همین تنظیمات روی داده تاریخی آزمایش می‌شود. "
                              "نتیجه گذشته تضمینی برای آینده نیست.", size=12, color=DIM))
        picker = spinner(self.cfg["symbols"][0], self.cfg["symbols"])
        box.add_widget(picker)
        out = RLabel("", size=14)
        box.add_widget(button("اجرای بک‌تست", lambda: self.run_backtest(picker.text, out), ACCENT))
        box.add_widget(out)

    def run_backtest(self, symbol, out):
        out.set_text("در حال دریافت داده و محاسبه...")
        scanner, cfg = self.scanner, self.cfg

        def worker():
            try:
                candles, source = scanner.fetch(symbol, cfg["backtest"]["bars"])
                r = backtest.run(candles, cfg)
                text = ("%s | %s | %s\nتعداد کندل آزمایش‌شده: %d\nتعداد معاملات: %d\n"
                        "نرخ برد: %.1f%%\nسود کل: %.2f دلار (%.2f%%)\nبیشترین افت سرمایه: %.2f%%\n"
                        "ضریب سود: %s\nخرید و نگهداری: %s%%" % (
                            symbol, cfg["timeframe"], source, r["bars_tested"], r["trades"],
                            r["win_rate"], r["total_pnl"], r["total_return_percent"],
                            r["max_drawdown_percent"], r["profit_factor"], r["buy_hold_percent"]))
                print("BACKTEST_DONE %s trades=%d" % (symbol, r["trades"]))
            except Exception as exc:
                log.exception("backtest failed")
                text = "خطا: %s" % exc
            Clock.schedule_once(lambda dt: out.set_text(text))

        threading.Thread(target=worker, daemon=True).start()

    FIELDS = (
        ("عمومی", None), ("min_score", "حداقل امتیاز (۰ تا ۱۰۰)"),
        ("scan_interval_seconds", "فاصله اسکن (ثانیه)"), ("candles", "تعداد کندل"),
        ("مدیریت ریسک", None), ("risk.atr_sl_mult", "حد ضرر: ضریب ATR"),
        ("risk.atr_tp_mult", "حد سود: ضریب ATR"), ("risk.sl_percent", "حد ضرر درصدی"),
        ("risk.tp_percent", "حد سود درصدی"), ("risk.min_rr", "حداقل ریسک به ریوارد"),
        ("risk.capital", "سرمایه (دلار)"), ("risk.risk_per_trade_percent", "ریسک هر معامله (درصد)"),
        ("شاخص‌ها", None), ("indicators.rsi_period", "دوره RSI"),
        ("indicators.rsi_oversold", "اشباع فروش"), ("indicators.rsi_overbought", "اشباع خرید"),
        ("indicators.macd_fast", "MACD سریع"), ("indicators.macd_slow", "MACD کند"),
        ("indicators.macd_signal", "خط سیگنال MACD"), ("indicators.ema_fast", "EMA سریع"),
        ("indicators.ema_slow", "EMA کند"), ("indicators.sma_mid", "SMA میان‌مدت"),
        ("indicators.sma_trend", "SMA روند"), ("indicators.bb_period", "دوره بولینگر"),
        ("indicators.bb_std", "انحراف معیار بولینگر"), ("indicators.atr_period", "دوره ATR"),
        ("indicators.volume_period", "دوره میانگین حجم"),
        ("signals.volume_multiplier", "ضریب تأیید حجم"),
        ("signals.lookback_bars", "اعتبار محرک (تعداد کندل)"),
        ("بک‌تست", None), ("backtest.bars", "تعداد کندل بک‌تست"),
        ("backtest.fee_percent", "کارمزد هر سمت (درصد)"),
    )
    SECRET_FIELDS = ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "COINGECKO_API_KEY")
    FLAGS = (("fundamentals.enabled", "داده بنیادی CoinGecko"),
             ("signals.require_volume_confirmation", "تأیید حجم اجباری"),
             ("backtest.allow_short", "فروش استقراضی در بک‌تست"),
             ("alerts.telegram", "هشدار تلگرام"))

    def _get(self, cfg, path):
        for part in path.split("."):
            cfg = cfg[part]
        return cfg

    def _set(self, cfg, path, value):
        parts = path.split(".")
        for part in parts[:-1]:
            cfg = cfg[part]
        cfg[parts[-1]] = value

    def page_settings(self, box):
        def field(value, **kw):
            return TextInput(text=str(value), multiline=False, size_hint_y=None, height=dp(44),
                             font_size=sp(14), write_tab=False, **kw)

        def labelled(label, widget):
            box.add_widget(RLabel(label, size=12, color=DIM))
            box.add_widget(widget)
            return widget

        symbols = labelled("ارزها (با کاما جدا کنید)", TextInput(
            text=",".join(self.cfg["symbols"]), size_hint_y=None, height=dp(100), font_size=sp(14)))
        frame = labelled("تایم‌فریم", spinner(self.cfg["timeframe"], list(config.TIMEFRAMES)))
        source = labelled("منبع داده اول (بقیه پشتیبان)",
                          spinner(self.cfg["providers"][0], list(config.PROVIDERS)))
        mode = labelled("روش حد ضرر و سود", spinner(self.cfg["risk"]["mode"], ["atr", "percent"]))
        inputs, flags, secrets = {}, {}, {}
        for path, label in self.FIELDS:
            if label is None:
                box.add_widget(RLabel(path, size=16, bold=True, color=YELLOW))
            else:
                inputs[path] = labelled(label, field(self._get(self.cfg, path)))
        box.add_widget(RLabel("گزینه‌ها و هشدار", size=16, bold=True, color=YELLOW))
        for path, label in self.FLAGS:
            flags[path] = labelled(label, spinner(
                "ON" if self._get(self.cfg, path) else "OFF", ["ON", "OFF"]))
        for key in self.SECRET_FIELDS:
            secrets[key] = labelled(key, field(self.secrets.get(key, ""),
                                               password=key != "TELEGRAM_CHAT_ID"))
        message = RLabel("", color=YELLOW)

        def save():
            try:
                new = json.loads(json.dumps(self.cfg))
                new["symbols"] = [s for s in symbols.text.replace("\n", ",").split(",") if s.strip()]
                new["timeframe"] = frame.text
                new["providers"] = [source.text] + [p for p in config.PROVIDERS if p != source.text]
                new["risk"]["mode"] = mode.text
                for path, widget in inputs.items():
                    old = self._get(config.DEFAULTS, path)
                    number = float(widget.text.strip())
                    self._set(new, path, int(number) if isinstance(old, int)
                              and number.is_integer() else number)
                for path, widget in flags.items():
                    self._set(new, path, widget.text == "ON")
                config.save(new, self.config_path)
                with open(self.secrets_path, "w", encoding="utf-8") as fh:
                    json.dump({k: w.text.strip() for k, w in secrets.items() if w.text.strip()}, fh)
                self.reload_settings()
                self.result, self.next_scan = None, 0
                message.set_text("ذخیره شد")
            except (ValueError, config.ConfigError) as exc:
                message.set_text("خطا: %s" % exc)

        def reset():
            if os.path.exists(self.config_path):
                os.remove(self.config_path)
            self.reload_settings()
            self.result, self.next_scan = None, 0
            self.show("settings")

        box.add_widget(button("ذخیره", save, ACCENT))
        box.add_widget(message)
        box.add_widget(button("بازگشت به پیش‌فرض", reset))


if __name__ == "__main__":
    ScannerApp().run()
