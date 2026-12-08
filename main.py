# -*- coding: utf-8 -*-
"""CryptoScope — a Persian, read-only crypto market analysis app."""
from __future__ import annotations

import os
import threading
from datetime import datetime

from kivy.app import App
from kivy.clock import Clock
from kivy.core.text import LabelBase
from kivy.core.window import Window
from kivy.graphics import Color, Ellipse, Line, Rectangle, RoundedRectangle
from kivy.metrics import dp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.label import Label
from kivy.uix.scrollview import ScrollView
from kivy.uix.spinner import Spinner
from kivy.uix.widget import Widget

import analysis
import market_data
import store


ASSETS = {
    "BTC": {"id": "bitcoin", "name": "Bitcoin", "fa_name": "بیت‌کوین"},
    "ETH": {"id": "ethereum", "name": "Ethereum", "fa_name": "اتریوم"},
    "BNB": {"id": "binancecoin", "name": "BNB", "fa_name": "بایننس‌کوین"},
    "SOL": {"id": "solana", "name": "Solana", "fa_name": "سولانا"},
    "XRP": {"id": "ripple", "name": "XRP", "fa_name": "ریپل"},
    "ADA": {"id": "cardano", "name": "Cardano", "fa_name": "کاردانو"},
    "DOGE": {"id": "dogecoin", "name": "Dogecoin", "fa_name": "دوج‌کوین"},
    "TRX": {"id": "tron", "name": "TRON", "fa_name": "ترون"},
    "LINK": {"id": "chainlink", "name": "Chainlink", "fa_name": "چین‌لینک"},
    "AVAX": {"id": "avalanche-2", "name": "Avalanche", "fa_name": "آوالانچ"},
    "DOT": {"id": "polkadot", "name": "Polkadot", "fa_name": "پولکادات"},
}

BG = (0.035, 0.055, 0.095, 1)
CARD = (0.075, 0.095, 0.15, 1)
CARD_ALT = (0.105, 0.13, 0.20, 1)
FG = (0.91, 0.94, 0.98, 1)
DIM = (0.58, 0.65, 0.75, 1)
TEAL = (0.16, 0.82, 0.76, 1)
GREEN = (0.20, 0.78, 0.48, 1)
RED = (0.95, 0.32, 0.36, 1)
YELLOW = (0.96, 0.69, 0.24, 1)
BLUE = (0.34, 0.57, 0.96, 1)

HERE = os.path.dirname(os.path.abspath(__file__))
FONT = "Roboto"
_FONT_REGULAR = os.path.join(HERE, "assets", "Vazirmatn-Regular.ttf")
_FONT_BOLD = os.path.join(HERE, "assets", "Vazirmatn-Bold.ttf")
if os.path.exists(_FONT_REGULAR):
    LabelBase.register(
        name="Vazir",
        fn_regular=_FONT_REGULAR,
        fn_bold=_FONT_BOLD if os.path.exists(_FONT_BOLD) else _FONT_REGULAR,
    )
    FONT = "Vazir"

try:
    import arabic_reshaper
    from bidi.algorithm import get_display

    _RESHAPER = arabic_reshaper.ArabicReshaper()

    def fa(text):
        text = str(text)
        try:
            return get_display(_RESHAPER.reshape(text), base_dir="R")
        except TypeError:
            return get_display(_RESHAPER.reshape(text))
        except Exception:
            return text
except Exception:
    def fa(text):
        return str(text)

try:
    Window.clearcolor = BG
except Exception:
    pass


def make_label(text="", size=13, color=FG, bold=False, halign="right", height=None,
               shaped=True, valign="middle"):
    label = Label(
        text=fa(text) if shaped else str(text),
        font_name=FONT,
        font_size=dp(size),
        color=color,
        bold=bold,
        halign=halign,
        valign=valign,
        size_hint_y=None,
        markup=False,
    )
    label.bind(width=lambda widget, width: setattr(widget, "text_size", (max(width - dp(2), 0), None)))
    if height is None:
        label.bind(texture_size=lambda widget, value: setattr(
            widget, "height", max(value[1] + dp(7), dp(23))))
    else:
        label.height = dp(height)
    return label


def format_price(value):
    if value is None:
        return "—"
    try:
        value = float(value)
    except (TypeError, ValueError):
        return "—"
    if value >= 1000:
        return "$%s" % format(value, ",.2f")
    if value >= 1:
        return "$%.2f" % value
    if value >= 0.01:
        return "$%.4f" % value
    if value > 0:
        return "$%.8f" % value
    return "—"


def format_signed_price(value):
    """Format signed indicator values such as MACD without hiding negatives."""
    try:
        value = float(value)
    except (TypeError, ValueError):
        return "—"
    if value < 0:
        return "−" + format_price(abs(value))
    return format_price(value)


def format_usd(value):
    if value is None:
        return "—"
    try:
        value = float(value)
    except (TypeError, ValueError):
        return "—"
    absolute = abs(value)
    if absolute >= 1_000_000_000_000:
        return "$%.2fT" % (value / 1_000_000_000_000)
    if absolute >= 1_000_000_000:
        return "$%.2fB" % (value / 1_000_000_000)
    if absolute >= 1_000_000:
        return "$%.2fM" % (value / 1_000_000)
    if absolute >= 1_000:
        return "$%.2fK" % (value / 1_000)
    return "$%.2f" % value


def format_supply(value):
    if value is None:
        return "—"
    try:
        value = float(value)
    except (TypeError, ValueError):
        return "—"
    absolute = abs(value)
    if absolute >= 1_000_000_000_000:
        return "%.2fT" % (value / 1_000_000_000_000)
    if absolute >= 1_000_000_000:
        return "%.2fB" % (value / 1_000_000_000)
    if absolute >= 1_000_000:
        return "%.2fM" % (value / 1_000_000)
    if absolute >= 1_000:
        return "%.2fK" % (value / 1_000)
    return "%.4f" % value


def format_percent(value):
    if value is None:
        return "—"
    try:
        value = float(value)
    except (TypeError, ValueError):
        return "—"
    return ("+" if value > 0 else "") + "%.2f%%" % value


class Card(BoxLayout):
    def __init__(self, **kwargs):
        kwargs.setdefault("orientation", "vertical")
        kwargs.setdefault("size_hint_y", None)
        kwargs.setdefault("padding", (dp(14), dp(11)))
        kwargs.setdefault("spacing", dp(7))
        super().__init__(**kwargs)
        with self.canvas.before:
            Color(rgba=CARD)
            self._background = RoundedRectangle(radius=[dp(15)] * 4)
        self.bind(pos=self._sync_background, size=self._sync_background)
        self.bind(minimum_height=self.setter("height"))

    def _sync_background(self, *_args):
        self._background.pos = self.pos
        self._background.size = self.size


class PriceChart(Widget):
    """Lightweight line chart drawn with Kivy Canvas; no plotting dependency."""
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.closes = []
        self.bind(pos=self.redraw, size=self.redraw)

    def set_candles(self, candles):
        self.closes = [float(c["close"]) for c in (candles or [])
                       if isinstance(c, dict) and c.get("close") is not None]
        self.redraw()

    def redraw(self, *_args):
        self.canvas.clear()
        width = self.width
        height = self.height
        if width <= dp(20) or height <= dp(20):
            return
        left = self.x + dp(5)
        right = self.right - dp(5)
        bottom = self.y + dp(8)
        top = self.top - dp(8)
        plot_height = max(dp(10), top - bottom)
        with self.canvas:
            Color(0.18, 0.22, 0.31, 0.75)
            for fraction in (0.2, 0.4, 0.6, 0.8):
                y = bottom + plot_height * fraction
                Line(points=[left, y, right, y], width=0.65)
            if len(self.closes) < 2:
                return
            low = min(self.closes)
            high = max(self.closes)
            span = high - low
            if span <= 0:
                span = max(abs(high) * 0.01, 1.0)
                low -= span / 2.0
            inset = plot_height * 0.06
            usable_height = plot_height - 2 * inset
            points = []
            denominator = max(1, len(self.closes) - 1)
            for index, value in enumerate(self.closes):
                x = left + (right - left) * index / denominator
                y = bottom + inset + (value - low) / span * usable_height
                points.extend((x, y))
            Color(rgba=TEAL)
            Line(points=points, width=dp(1.8), joint="round", cap="round")
            Color(rgba=GREEN)
            Ellipse(pos=(points[-2] - dp(3), points[-1] - dp(3)), size=(dp(6), dp(6)))


def add_metric_row(parent, items, registry):
    row = BoxLayout(orientation="horizontal", size_hint_y=None, height=dp(59), spacing=dp(6))
    for key, title in items:
        if key is None:
            row.add_widget(Widget())
            continue
        cell = BoxLayout(orientation="vertical", spacing=dp(1), padding=(dp(2), 0))
        cell.add_widget(make_label(title, size=10, color=DIM, halign="center", height=dp(24)))
        value = make_label("—", size=13, color=FG, bold=True, halign="center", height=dp(28), shaped=False)
        cell.add_widget(value)
        registry[key] = value
        row.add_widget(cell)
    parent.add_widget(row)


TECH_REASON_TEXT = {
    "price_above_sma20": "قیمت پایانی بالاتر از میانگین ۲۰ کندل است.",
    "price_below_sma20": "قیمت پایانی پایین‌تر از میانگین ۲۰ کندل است.",
    "sma20_above_sma50": "میانگین ۲۰ کندل بالاتر از میانگین ۵۰ کندل است.",
    "sma20_below_sma50": "میانگین ۲۰ کندل پایین‌تر از میانگین ۵۰ کندل است.",
    "rsi_positive_momentum": "RSI در بازهٔ مومنتوم مثبت قرار دارد؛ به‌تنهایی سیگنال خرید نیست.",
    "rsi_negative_momentum": "RSI در بازهٔ مومنتوم ضعیف قرار دارد.",
    "rsi_neutral": "RSI در محدودهٔ میانی است.",
    "macd_positive": "هیستوگرام MACD مثبت است.",
    "macd_negative": "هیستوگرام MACD منفی است.",
    "volume_confirms_rise": "حجم اخیر از میانگین بالاتر و تغییر آخرین کندل مثبت است.",
    "volume_confirms_fall": "حجم اخیر از میانگین بالاتر و تغییر آخرین کندل منفی است.",
    "volume_not_elevated": "حجم اخیر جهش معناداری نسبت به میانگین مبنا ندارد.",
}
TECH_WARNING_TEXT = {
    "rsi_overbought": "RSI بالای ۷۰ است؛ احتمال داغ‌شدن مومنتوم را در نظر بگیر.",
    "rsi_oversold": "RSI زیر ۳۰ است؛ اشباع فروش بازگشت قیمت را تضمین نمی‌کند.",
}
BIAS_TEXT = {
    "strong_positive": "گرایش صعودی پررنگ",
    "positive": "تمایل صعودی",
    "neutral": "خنثی یا متناقض",
    "negative": "تمایل نزولی",
    "strong_negative": "گرایش نزولی پررنگ",
}


class CryptoScopeApp(App):
    title = "CryptoScope | تحلیل بازار"

    def build(self):
        self._request_id = 0
        self._busy = False
        self._periodic_event = None
        self._market_data = None
        self._current_symbol = "BTC"

        root = BoxLayout(orientation="vertical", padding=(dp(11), dp(8)), spacing=dp(7))
        with root.canvas.before:
            Color(rgba=BG)
            self._root_background = Rectangle(pos=root.pos, size=root.size)
        root.bind(pos=self._sync_root_background, size=self._sync_root_background)

        header = BoxLayout(orientation="vertical", size_hint_y=None, height=dp(61), spacing=dp(1))
        header.add_widget(make_label("کریپتو | دیده‌بان بازار", size=19, bold=True, color=FG))
        header.add_widget(make_label("تحلیل تکنیکال و نمای بنیادی دارایی‌های دیجیتال", size=11, color=DIM))
        root.add_widget(header)

        controls = BoxLayout(orientation="horizontal", size_hint_y=None, height=dp(45), spacing=dp(7))
        self.asset_spinner = Spinner(
            text="BTC",
            values=tuple(ASSETS.keys()),
            size_hint=(1, None),
            height=dp(43),
            font_name=FONT,
            font_size=dp(15),
            color=FG,
            background_normal="",
            background_down="",
            background_color=CARD_ALT,
        )
        self.asset_spinner.bind(text=self._on_asset_changed)
        controls.add_widget(self.asset_spinner)
        self.refresh_button = Button(
            text=fa("بروزرسانی"),
            size_hint=(None, None),
            width=dp(105),
            height=dp(43),
            font_name=FONT,
            font_size=dp(13),
            color=FG,
            background_normal="",
            background_down="",
            background_color=BLUE,
        )
        self.refresh_button.bind(on_release=self.refresh_market)
        controls.add_widget(self.refresh_button)
        root.add_widget(controls)

        self.status_label = make_label("آمادهٔ دریافت دادهٔ بازار…", size=9, color=DIM, height=dp(38))
        root.add_widget(self.status_label)

        self.scroll = ScrollView(do_scroll_x=False, bar_width=dp(3), scroll_type=["bars", "content"])
        self.page = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(9), padding=(0, dp(2), 0, dp(8)))
        self.page.bind(minimum_height=self.page.setter("height"))
        self.scroll.add_widget(self.page)
        root.add_widget(self.scroll)
        self._build_cards()
        return root

    def _sync_root_background(self, root, *_args):
        self._root_background.pos = root.pos
        self._root_background.size = root.size

    def _build_cards(self):
        self.market_card = Card()
        self.market_card.add_widget(make_label("قیمت و عملکرد بازار", size=14, bold=True, color=FG))
        identity = BoxLayout(orientation="horizontal", size_hint_y=None, height=dp(35), spacing=dp(8))
        self.coin_fa_name = make_label("بیت‌کوین", size=17, bold=True, color=FG, height=dp(34))
        identity.add_widget(self.coin_fa_name)
        self.coin_name = make_label("Bitcoin · BTC", size=12, color=DIM, halign="left", height=dp(34), shaped=False)
        identity.add_widget(self.coin_name)
        self.market_card.add_widget(identity)
        self.price_label = make_label("—", size=27, bold=True, color=FG, halign="left", height=dp(45), shaped=False)
        self.market_card.add_widget(self.price_label)
        self.daily_metrics = {}
        add_metric_row(self.market_card, [
            ("change24", "تغییر ۲۴ ساعت"),
            ("change7", "تغییر ۷ روز"),
            ("change30", "تغییر ۳۰ روز"),
        ], self.daily_metrics)
        self.market_extra = make_label("بیشینه و کمینهٔ ۲۴ ساعت: —", size=11, color=DIM, height=dp(25))
        self.market_card.add_widget(self.market_extra)
        self.page.add_widget(self.market_card)

        chart_card = Card()
        chart_card.add_widget(make_label("نمودار قیمت پایانی · کندل روزانه", size=14, bold=True, color=FG))
        self.chart = PriceChart(size_hint_y=None, height=dp(170))
        chart_card.add_widget(self.chart)
        self.chart_info = make_label("۱۲۰ کندل اخیر · منبع: —", size=10, color=DIM, height=dp(24))
        chart_card.add_widget(self.chart_info)
        self.page.add_widget(chart_card)

        self.tech_card = Card()
        self.tech_card.add_widget(make_label("تحلیل تکنیکال", size=14, bold=True, color=FG))
        self.bias_label = make_label("در انتظار داده…", size=15, bold=True, color=YELLOW, height=dp(30))
        self.tech_card.add_widget(self.bias_label)
        self.score_label = make_label("امتیاز خام: —", size=11, color=DIM, height=dp(24))
        self.tech_card.add_widget(self.score_label)
        self.tech_metrics = {}
        add_metric_row(self.tech_card, [("rsi", "RSI (14)"), ("sma20", "SMA (20)"), ("sma50", "SMA (50)")], self.tech_metrics)
        add_metric_row(self.tech_card, [("macd", "هیستوگرام MACD"), ("atr", "ATR (14)"), ("volume_ratio", "حجم نسبی")], self.tech_metrics)
        add_metric_row(self.tech_card, [("support", "حمایت ۲۰ کندل"), ("resistance", "مقاومت ۲۰ کندل"), (None, "")], self.tech_metrics)
        self.tech_notes = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(2))
        self.tech_notes.bind(minimum_height=self.tech_notes.setter("height"))
        self.tech_card.add_widget(self.tech_notes)
        self.page.add_widget(self.tech_card)

        self.fund_card = Card()
        self.fund_card.add_widget(make_label("نمای بنیادی و توکنومیک عمومی", size=14, bold=True, color=FG))
        self.fund_metrics = {}
        add_metric_row(self.fund_card, [("rank", "رتبهٔ بازار"), ("market_cap", "ارزش بازار"), ("volume", "حجم ۲۴ ساعت")], self.fund_metrics)
        add_metric_row(self.fund_card, [("volume_cap", "حجم / ارزش بازار"), ("circ_supply", "عرضهٔ در گردش"), ("circ_max", "درصد از سقف عرضه")], self.fund_metrics)
        add_metric_row(self.fund_card, [("fdv", "ارزش رقیق‌شده"), ("change7", "تغییر ۷ روز"), ("change30", "تغییر ۳۰ روز")], self.fund_metrics)
        self.fund_notes = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(2))
        self.fund_notes.bind(minimum_height=self.fund_notes.setter("height"))
        self.fund_card.add_widget(self.fund_notes)
        self.page.add_widget(self.fund_card)

        source_card = Card()
        source_card.add_widget(make_label("منابع و محدودیت‌ها", size=13, bold=True, color=FG))
        source_card.add_widget(make_label(
            "قیمت و کندل‌ها از API عمومی CoinGecko و Binance دریافت می‌شود؛ در صورت محدودیت یکی از منابع، برنامه از منبع جایگزین استفاده می‌کند.",
            size=11, color=DIM))
        source_card.add_widget(make_label(
            "دادهٔ بنیادی این نسخه به ارزش بازار، حجم و عرضه محدود است؛ ارزیابی کامل تیم، کاربرد، درآمد، امنیت قرارداد، آن‌چین و برنامهٔ آزادسازی توکن انجام نمی‌شود.",
            size=11, color=DIM))
        source_card.add_widget(make_label(
            "گرایش فنی خروجی چند اندیکاتور ساده است، نه احتمال موفقیت یا توصیهٔ خریدوفروش. بازار رمزارز پرریسک است؛ تصمیم مالی با مسئولیت خود شماست.",
            size=11, color=YELLOW))
        self.page.add_widget(source_card)

    def on_start(self):
        self._show_cached(self._current_symbol)
        self.refresh_market()
        self._periodic_event = Clock.schedule_interval(self._periodic_refresh, 300)

    def on_stop(self):
        if self._periodic_event is not None:
            self._periodic_event.cancel()
        self._request_id += 1

    def _periodic_refresh(self, _dt):
        if not self._busy:
            self.refresh_market()

    def _on_asset_changed(self, _spinner, symbol):
        if symbol not in ASSETS:
            return
        self._current_symbol = symbol
        self._show_cached(symbol)
        self.refresh_market()

    @staticmethod
    def _timestamp_text(payload):
        try:
            return datetime.fromtimestamp(float(payload.get("fetched_at"))).strftime("%Y-%m-%d %H:%M")
        except (AttributeError, TypeError, ValueError, OSError, OverflowError):
            return "زمان نامشخص"

    def _show_cached(self, symbol):
        coin = ASSETS[symbol]
        cached = store.load_cache(coin["id"])
        if cached:
            self._render_asset(cached, cached=True)
            self.status_label.text = fa(
                "نمایش نسخهٔ ذخیره‌شده از %s؛ در حال دریافت دادهٔ تازه…" % self._timestamp_text(cached))
            self.status_label.color = YELLOW
        else:
            self._clear_values()
            self.status_label.text = fa("در حال دریافت دادهٔ بازار…")
            self.status_label.color = DIM

    def _clear_values(self):
        self.coin_fa_name.text = fa(ASSETS[self._current_symbol]["fa_name"])
        self.coin_name.text = "%s · %s" % (ASSETS[self._current_symbol]["name"], self._current_symbol)
        self.price_label.text = "—"
        for value in self.daily_metrics.values():
            value.text = "—"
            value.color = DIM
        for value in self.tech_metrics.values():
            value.text = "—"
        for value in self.fund_metrics.values():
            value.text = "—"
        self.bias_label.text = fa("در انتظار داده…")
        self.score_label.text = fa("امتیاز خام: —")
        self.market_extra.text = fa("بیشینه و کمینهٔ ۲۴ ساعت: —")
        self.chart_info.text = fa("۱۲۰ کندل اخیر · منبع: —")
        self.chart.set_candles([])
        self._set_notes(self.tech_notes, [])
        self._set_notes(self.fund_notes, [])

    def refresh_market(self, *_args):
        symbol = self.asset_spinner.text if hasattr(self, "asset_spinner") else "BTC"
        if symbol not in ASSETS:
            return
        self._current_symbol = symbol
        coin = ASSETS[symbol]
        self._request_id += 1
        request_id = self._request_id
        self._busy = True
        self.refresh_button.disabled = True
        self.status_label.text = fa("در حال دریافت قیمت و کندل‌ها…")
        self.status_label.color = BLUE

        def worker():
            try:
                payload = market_data.fetch_asset(coin["id"], symbol)
                try:
                    store.save_cache(coin["id"], payload)
                except Exception:
                    pass
                Clock.schedule_once(
                    lambda _dt, rid=request_id, data=payload: self._finish_refresh(rid, data, None), 0)
            except Exception as exc:
                message = str(exc) or "خطای ناشناخته در دریافت داده"
                Clock.schedule_once(
                    lambda _dt, rid=request_id, error=message: self._finish_refresh(rid, None, error), 0)

        threading.Thread(target=worker, name="market-fetch-%s" % symbol, daemon=True).start()

    def _finish_refresh(self, request_id, payload, error):
        if request_id != self._request_id:
            return
        self._busy = False
        self.refresh_button.disabled = False
        if payload:
            self._render_asset(payload, cached=False)
            updated = self._timestamp_text(payload)
            market_source = payload.get("market_source") or "—"
            candle_source = payload.get("candle_source") or "—"
            self.status_label.text = fa(
                "تازه شد: %s به‌وقت دستگاه · بازار: %s · کندل: %s" % (updated, market_source, candle_source))
            self.status_label.color = GREEN
        else:
            cached = store.load_cache(ASSETS[self._current_symbol]["id"])
            if cached:
                self._render_asset(cached, cached=True)
                self.status_label.text = fa(
                    "دریافت زنده ناموفق؛ دادهٔ ذخیره‌شده از %s نمایش داده می‌شود. %s" % (
                        self._timestamp_text(cached), error or ""))
                self.status_label.color = YELLOW
            else:
                self._clear_values()
                self.status_label.text = fa("دریافت داده ناموفق: %s" % (error or "خطای شبکه"))
                self.status_label.color = RED

    def _render_asset(self, payload, cached=False):
        if not isinstance(payload, dict):
            return
        symbol = payload.get("symbol") or self._current_symbol
        if symbol not in ASSETS:
            symbol = self._current_symbol
        coin = ASSETS[symbol]
        summary = payload.get("summary") if isinstance(payload.get("summary"), dict) else {}
        candles = payload.get("candles") if isinstance(payload.get("candles"), list) else []

        self.coin_fa_name.text = fa(coin["fa_name"])
        self.coin_name.text = "%s · %s" % (coin["name"], symbol)
        price = summary.get("current_price")
        if price is None and candles:
            price = candles[-1].get("close")
        self.price_label.text = format_price(price)
        self.chart.set_candles(candles)

        self._set_delta(self.daily_metrics["change24"], summary.get("price_change_percentage_24h"))
        self._set_delta(self.daily_metrics["change7"], summary.get("price_change_percentage_7d"))
        self._set_delta(self.daily_metrics["change30"], summary.get("price_change_percentage_30d"))
        high = format_price(summary.get("high_24h"))
        low = format_price(summary.get("low_24h"))
        self.market_extra.text = fa("بیشینه و کمینهٔ ۲۴ ساعت: %s  /  %s" % (high, low))
        self.chart_info.text = fa("%s کندل روزانه · منبع: %s%s" % (
            len(candles), payload.get("candle_source") or "—", " · ذخیره‌شده" if cached else ""))

        technical = analysis.analyze_technical(candles)
        self._render_technical(technical)
        fundamental = analysis.analyze_fundamentals(summary)
        self._render_fundamentals(fundamental)
        self._market_data = payload

    def _set_delta(self, label, value):
        label.text = format_percent(value)
        if value is None:
            label.color = DIM
        elif float(value) > 0:
            label.color = GREEN
        elif float(value) < 0:
            label.color = RED
        else:
            label.color = FG

    def _render_technical(self, result):
        if not result.get("available"):
            self.bias_label.text = fa("دادهٔ تکنیکال کافی نیست")
            self.bias_label.color = YELLOW
            self.score_label.text = fa("برای محاسبه، کندل‌های معتبر بیشتری لازم است.")
            for value in self.tech_metrics.values():
                value.text = "—"
            self._set_notes(self.tech_notes, [])
            return

        bias = result.get("bias", "neutral")
        self.bias_label.text = fa("گرایش محاسباتی: " + BIAS_TEXT.get(bias, BIAS_TEXT["neutral"]))
        if bias in ("strong_positive", "positive"):
            self.bias_label.color = GREEN
        elif bias in ("strong_negative", "negative"):
            self.bias_label.color = RED
        else:
            self.bias_label.color = YELLOW
        self.score_label.text = fa("امتیاز خام: %+d از %d بررسی در دسترس" % (
            result.get("score", 0), result.get("factor_count", 0)))

        values = {
            "rsi": "%.1f" % result["rsi14"] if result.get("rsi14") is not None else "—",
            "sma20": format_price(result.get("sma20")),
            "sma50": format_price(result.get("sma50")),
            "macd": format_signed_price(result.get("macd_histogram")),
            "atr": format_price(result.get("atr14")),
            "volume_ratio": "%.2fx" % result["volume_ratio"] if result.get("volume_ratio") is not None else "—",
            "support": format_price(result.get("support")),
            "resistance": format_price(result.get("resistance")),
        }
        for key, value in values.items():
            if key in self.tech_metrics:
                self.tech_metrics[key].text = value

        notes = [TECH_REASON_TEXT[key] for key in result.get("reasons", []) if key in TECH_REASON_TEXT]
        notes.extend(TECH_WARNING_TEXT[key] for key in result.get("warnings", []) if key in TECH_WARNING_TEXT)
        if result.get("candle_count", 0) < 50:
            notes.append("تعداد کندل کمتر از ۵۰ است؛ میانگین ۵۰روزه در دسترس نیست.")
        self._set_notes(self.tech_notes, notes)

    def _render_fundamentals(self, result):
        rank = result.get("market_cap_rank")
        circulating_pct = result.get("circulating_to_max_pct")
        volume_cap = result.get("volume_to_market_cap_pct")
        values = {
            "rank": "#%s" % rank if rank else "—",
            "market_cap": format_usd(result.get("market_cap")),
            "volume": format_usd(result.get("total_volume")),
            "volume_cap": format_percent(volume_cap),
            "circ_supply": format_supply(result.get("circulating_supply")),
            "circ_max": format_percent(circulating_pct),
            "fdv": format_usd(result.get("fully_diluted_valuation")),
            "change7": format_percent(result.get("change_7d")),
            "change30": format_percent(result.get("change_30d")),
        }
        for key, value in values.items():
            self.fund_metrics[key].text = value
        if result.get("change_7d") is not None:
            value = float(result["change_7d"])
            self.fund_metrics["change7"].color = GREEN if value > 0 else RED if value < 0 else FG
        if result.get("change_30d") is not None:
            value = float(result["change_30d"])
            self.fund_metrics["change30"].color = GREEN if value > 0 else RED if value < 0 else FG

        notes = []
        if rank:
            notes.append("رتبهٔ بازار #%s شاخص اندازه است و کیفیت یا امنیت پروژه را تضمین نمی‌کند." % rank)
        else:
            notes.append("رتبه و ارزش بازار در منبع فعلی موجود نیست؛ ممکن است منبع جایگزین استفاده شده باشد.")
        if volume_cap is None:
            notes.append("نسبت حجم به ارزش بازار محاسبه نشد؛ دادهٔ نقدشوندگی محدود است.")
        elif result.get("liquidity_band") == "high":
            notes.append("حجم گزارش‌شده نسبتاً بالا است؛ این مقدار تضمین‌کنندهٔ نقدشوندگی قابل اجرا نیست.")
        elif result.get("liquidity_band") == "medium":
            notes.append("نسبت حجم به ارزش بازار در بازهٔ میانی است؛ عمق دفتر سفارش جداگانه بررسی نشده.")
        else:
            notes.append("نسبت حجم به ارزش بازار پایین است؛ لغزش قیمت می‌تواند قابل‌توجه باشد.")
        if circulating_pct is not None:
            notes.append("حدود %.1f%% از سقف عرضه در گردش گزارش شده؛ قفل‌ها و آزادسازی‌های آینده در این عدد منعکس نیست." % circulating_pct)
        elif result.get("max_supply") is None:
            notes.append("حداکثر عرضه اعلام نشده یا دادهٔ آن در منبع عمومی در دسترس نیست.")
        if result.get("market_cap") is None:
            notes.append("دادهٔ این بخش ناقص است؛ شاخص‌های بنیادی به API عمومی CoinGecko وابسته‌اند.")
        self._set_notes(self.fund_notes, notes)

    @staticmethod
    def _set_notes(container, lines):
        container.clear_widgets()
        if not lines:
            lines = ["پس از دریافت داده، توضیح شاخص‌ها اینجا نمایش داده می‌شود."]
        for line in lines:
            container.add_widget(make_label("• " + line, size=11, color=DIM))


if __name__ == "__main__":
    CryptoScopeApp().run()
