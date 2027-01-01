# -*- coding: utf-8 -*-
"""
رابط کاربری اندرویدی دیاگ خودرو (OBD-II / ELM327) — فارسی RTL با Kivy.

تب‌ها: اتصال، داده‌های زنده، کدهای خطا، اطلاعات خودرو، گزارش.
تمام عملیات شبکه/بلوتوث در رشتهٔ پس‌زمینه و به‌روزرسانی UI روی-mainthread است.
"""
import json
import os
import threading
import time
import traceback

from kivy.app import App
from kivy.clock import Clock, mainthread
from kivy.core.text import LabelBase
from kivy.core.window import Window
from kivy.metrics import dp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.gridlayout import GridLayout
from kivy.uix.label import Label
from kivy.uix.popup import Popup
from kivy.uix.scrollview import ScrollView
from kivy.uix.textinput import TextInput
from kivy.uix.togglebutton import ToggleButton
from kivy.uix.widget import Widget
from kivy.utils import get_color_from_hex as hexc

import obd
import obd_transport
from elm327 import Elm327

FONT = "Roboto"
_here = os.path.dirname(os.path.abspath(__file__))
_font_path = os.path.join(_here, "assets", "Vazirmatn-Regular.ttf")
_font_bold = os.path.join(_here, "assets", "Vazirmatn-Bold.ttf")
if os.path.exists(_font_path):
    LabelBase.register(name="Vazir", fn_regular=_font_path,
                       fn_bold=_font_bold if os.path.exists(_font_bold) else _font_path)
    FONT = "Vazir"

try:
    import arabic_reshaper
    from bidi.algorithm import get_display
    _reshaper = arabic_reshaper.ArabicReshaper()

    def fa(text):
        try:
            return get_display(_reshaper.reshape(str(text)))
        except Exception:
            return str(text)
except Exception:
    def fa(text):
        return str(text)

# پالت
BG = hexc("#0B1020")
CARD = hexc("#151B2E")
CARD2 = hexc("#1E2640")
GREEN = hexc("#22C55E")
RED = hexc("#EF4444")
YELLOW = hexc("#F59E0B")
BLUE = hexc("#3B82F6")
FG = hexc("#E6EDF3")
DIM = hexc("#8B949E")
ACCENT = hexc("#6366F1")

try:
    Window.clearcolor = BG
except Exception:
    pass


def flabel(text, color=FG, size=14, bold=False, halign="right", h=None):
    lb = Label(text=fa(text), font_name=FONT, color=color,
               font_size=dp(size), bold=bold, halign=halign, valign="middle",
               size_hint_y=None, markup=False)
    lb.bind(width=lambda s, w: setattr(s, "text_size", (w, None)))
    lb.bind(texture_size=lambda s, ts: setattr(s, "height", max(ts[1] + dp(4), dp(h or 0))))
    return lb


class Card(BoxLayout):
    def __init__(self, **kw):
        kw.setdefault("orientation", "vertical")
        kw.setdefault("size_hint_y", None)
        kw.setdefault("padding", [dp(12), dp(10)])
        kw.setdefault("spacing", dp(4))
        super().__init__(**kw)
        from kivy.graphics import Color, RoundedRectangle
        with self.canvas.before:
            Color(rgba=CARD)
            self._bg = RoundedRectangle(radius=[dp(10)])
        self.bind(pos=self._sync, size=self._sync)
        self.bind(minimum_height=self.setter("height"))

    def _sync(self, *a):
        self._bg.pos = self.pos
        self._bg.size = self.size


class Btn(Button):
    def __init__(self, **kw):
        kw.setdefault("font_name", FONT)
        kw.setdefault("font_size", dp(13))
        kw.setdefault("size_hint_y", None)
        kw.setdefault("height", dp(44))
        if "text" in kw:
            kw["text"] = fa(kw["text"])
        super().__init__(**kw)
        self.bind(text=self._shape_text)

    def _shape_text(self, instance, value):
        shaped = fa(value)
        if shaped != value:
            self.unbind(text=self._shape_text)
            self.text = shaped
            self.bind(text=self._shape_text)


class FlatBtn(Btn):
    pass


class Sparkline(Widget):
    """نمودار سادهٔ روند یک پارامتر زنده (RPM/سرعت)."""

    def __init__(self, color=BLUE, label="", **kw):
        super().__init__(**kw)
        self.color = color
        self.label = label
        self.values = []
        self.bind(pos=self._redraw, size=self._redraw)

    def push(self, value):
        try:
            self.values.append(float(value))
            if len(self.values) > 80:
                self.values = self.values[-80:]
            self._redraw()
        except Exception:
            pass

    def _redraw(self, *a):
        self.canvas.clear()
        if not self.values:
            return
        from kivy.graphics import Color, Line, Rectangle
        with self.canvas:
            Color(rgba=CARD2)
            Rectangle(pos=self.pos, size=self.size)
            Color(rgba=(1, 1, 1, 0.07))
            for i in range(1, 4):
                y = self.y + self.height * i / 4.0
                Line(points=[self.x, y, self.x + self.width, y], width=1)
            vals = self.values
            lo, hi = min(vals), max(vals)
            if hi - lo < 1e-6:
                hi = lo + 1
            pad = dp(8)
            pts = []
            for i, v in enumerate(vals):
                x = self.x + pad + (self.width - 2 * pad) * i / max(1, len(vals) - 1)
                y = self.y + pad + (self.height - 2 * pad) * ((v - lo) / (hi - lo))
                pts.append((x, y))
            Color(rgba=self.color)
            Line(points=pts, width=dp(2))
            if pts:
                x, y = pts[-1]
                Color(rgba=self.color)
                Rectangle(pos=(x - dp(3), y - dp(3)), size=(dp(6), dp(6)))


def toast(msg, error=False):
    try:
        app = App.get_running_app()
        if app and hasattr(app, "show_toast"):
            app.show_toast(msg, error=error)
    except Exception:
        pass


class ToastPopup(Popup):
    def __init__(self, msg, error=False, **kw):
        super().__init__(title="", size_hint=(0.82, None), height=dp(66),
                         auto_dismiss=True, separator_height=0, **kw)
        self.background_color = CARD2
        self.content = flabel(msg, color=RED if error else FG, size=13, halign="center")
        Clock.schedule_once(lambda dt: self.dismiss(), 2.6)


class ConfirmPopup(Popup):
    def __init__(self, title, message, on_confirm, **kw):
        super().__init__(title=fa(title), size_hint=(0.85, None), height=dp(240), **kw)
        self.background_color = CARD
        box = BoxLayout(orientation="vertical", padding=dp(14), spacing=dp(10))
        box.add_widget(flabel(message, size=13))
        row = BoxLayout(size_hint_y=None, height=dp(46), spacing=dp(8))
        yes = Btn(text="بله، پاک کن", background_color=RED)
        no = Btn(text="انصراف", background_color=CARD2)
        row.add_widget(yes)
        row.add_widget(no)
        box.add_widget(row)
        self.content = box
        yes.bind(on_press=lambda x: (self.dismiss(), on_confirm()))
        no.bind(on_press=lambda x: self.dismiss())


# ---------------------------------------------------------------------------
# کنترل‌کنندهٔ ارتباط (worker thread)
# ---------------------------------------------------------------------------
class DiagController(object):
    def __init__(self, on_event=None):
        self.on_event = on_event
        self.elm = None
        self.busy = False
        self.supported = set()
        self.values = {}
        self.live_errors = {}
        self.dtc_result = None
        self.vin = None
        self.standard = None
        self.freezes = {}
        self.log = []
        self._lock = threading.Lock()

    def _emit(self, event, payload=None):
        if self.on_event:
            Clock.schedule_once(lambda dt: self.on_event(event, payload), 0)

    def _add_log(self, direction, text):
        text = text.replace("\r", " ").replace("\n", " ").strip()
        if not text:
            return
        with self._lock:
            self.log.append((direction, text))
            if len(self.log) > 300:
                self.log = self.log[-300:]
        self._emit("log")

    def _run(self, fn, *args):
        if self.busy:
            self._emit("toast", ("در حال اجرای عملیات دیگری هستید، کمی صبر کنید", False))
            return
        self.busy = True
        self._emit("busy", True)

        def worker():
            try:
                fn(*args)
            except Exception as e:
                self._emit("error", str(e))
                self._emit("toast", (str(e), True))
            finally:
                self.busy = False
                self._emit("busy", False)

        threading.Thread(target=worker, daemon=True).start()

    def connect(self, transport):
        if self.busy:
            return
        self.disconnect()
        self._emit("connecting", True)
        self._run(self._connect_worker, transport)

    def _connect_worker(self, transport):
        elm = Elm327(transport, logger=self._add_log)
        try:
            elm.connect()
            self.elm = elm
            self.supported = obd.discover_supported_pids(elm)
            self.values, self.live_errors = obd.read_dashboard(elm, self.supported)
            try:
                self.vin = obd.read_vin(elm)
            except Exception:
                self.vin = None
            try:
                self.standard = obd.read_pid(elm, 0x1C)
            except Exception:
                self.standard = None
            info = {
                "adapter": elm.adapter_info,
                "protocol": elm.protocol,
                "pids": len(self.supported),
                "vin": self.vin,
                "standard": self.standard,
            }
            self._emit("connected", info)
            self._emit("live", (self.values, self.live_errors))
            self._emit("vehicle", {
                "vin": self.vin, "standard": self.standard,
                "adapter": elm.adapter_info, "protocol": elm.protocol,
                "supported": sorted(self.supported),
                "freezes": self.freezes,
            })
        except Exception as e:
            elm.close()
            self.elm = None
            self._emit("error", str(e))
            raise

    def is_connected(self):
        return self.elm is not None and self.elm.connected

    def disconnect(self):
        elm = self.elm
        self.elm = None
        if elm is not None:
            try:
                elm.close()
            except Exception:
                pass
        self.supported = set()
        self.values = {}
        self.live_errors = {}
        self.dtc_result = None
        self.vin = None
        self.standard = None
        self.freezes = {}
        self._emit("disconnected", None)

    def refresh_live(self):
        if not self.is_connected():
            return
        self._run(self._live_worker)

    def _live_worker(self):
        if not self.is_connected():
            return
        values, errors = obd.read_dashboard(self.elm, self.supported)
        self.values, self.live_errors = values, errors
        self._emit("live", (values, errors))

    def scan_dtcs(self):
        if not self.is_connected():
            toast("ابتدا به آداپتور متصل شوید", True)
            return
        self._run(self._scan_worker)

    def _scan_worker(self):
        if not self.is_connected():
            return
        self.dtc_result = obd.scan_all_dtcs(self.elm)
        self._emit("dtc", self.dtc_result)
        # وضعیت چراغ چک را هم به‌روزرسانی کنیم
        try:
            mil = obd.read_pid(self.elm, 0x01)
            if isinstance(mil, dict):
                self.values[0x01] = mil
                self._emit("live", (self.values, self.live_errors))
        except Exception:
            pass

    def clear_dtcs(self):
        if not self.is_connected():
            toast("ابتدا به آداپتور متصل شوید", True)
            return
        self._run(self._clear_worker)

    def _clear_worker(self):
        obd.clear_dtcs(self.elm)
        self.dtc_result = None
        self._emit("dtc", None)
        self._emit("toast", ("کدهای خطا پاک شدند", False))
        self._scan_worker()

    def load_vehicle(self):
        if not self.is_connected():
            toast("ابتدا به آداپتور متصل شوید", True)
            return
        self._run(self._vehicle_worker)

    def _vehicle_worker(self):
        if not self.is_connected():
            return
        data = {}
        try:
            data["vin"] = obd.read_vin(self.elm)
        except Exception as e:
            data["vin_error"] = str(e)
        try:
            data["standard"] = obd.read_pid(self.elm, 0x1C)
        except Exception:
            data["standard"] = None
        try:
            data["freezes"] = obd.read_freeze_frame(self.elm)
        except Exception:
            data["freezes"] = {}
        try:
            data["readiness"] = obd.read_pid(self.elm, 0x01)
        except Exception:
            data["readiness"] = None
        data["adapter"] = self.elm.adapter_info
        data["protocol"] = self.elm.protocol
        data["supported"] = sorted(self.supported)
        self.vin = data["vin"]
        self.standard = data["standard"]
        self.freezes = data["freezes"]
        self._emit("vehicle", data)

    def report(self):
        return {
            "time": time.strftime("%Y-%m-%d %H:%M:%S"),
            "connected": self.is_connected(),
            "adapter": self.elm.adapter_info if self.elm else "",
            "protocol": self.elm.protocol if self.elm else "",
            "vin": self.vin,
            "obd_standard": self.standard,
            "supported_pids": sorted(self.supported),
            "live": {
                "%02X" % pid: obd.format_pid(pid, val)
                for pid, val in sorted(self.values.items())
            },
            "dtcs": self.dtc_result["codes"] if self.dtc_result else [],
            "dtc_status": self.dtc_result["status"] if self.dtc_result else {},
            "freeze_frame": {
                "%02X" % pid: obd.format_pid(pid, val)
                for pid, val in sorted(self.freezes.items())
            },
            "log": ["%s %s" % (d, t) for d, t in list(self.log)[-100:]],
        }


# ---------------------------------------------------------------------------
# صفحات
# ---------------------------------------------------------------------------
class BaseScreen(BoxLayout):
    def __init__(self, app, **kw):
        super().__init__(orientation="vertical", spacing=dp(8), padding=[dp(10), dp(8)], **kw)
        self.app = app


class ConnectScreen(BaseScreen):
    def __init__(self, app, **kw):
        super().__init__(app, **kw)
        self.mode = "bluetooth"
        self._build()

    def _build(self):
        scroll = ScrollView()
        box = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(8),
                        padding=[dp(4), dp(4)])
        box.bind(minimum_height=box.setter("height"))

        box.add_widget(flabel("اتصال به آداپتور ELM327", size=18, bold=True))
        box.add_widget(flabel(
            "آداپتور را در سوکت OBD-II خودرو بزنید و کلید را ON کنید. "
            "برای بلوتوث ابتدا آداپتور را در گوشی جفت (Pair) کنید.",
            color=DIM, size=12))

        mode_row = BoxLayout(size_hint_y=None, height=dp(42), spacing=dp(6))
        self.bt_toggle = ToggleButton(text=fa("بلوتوث"), group="transport", state="down",
                                      font_name=FONT, font_size=dp(13), background_color=ACCENT)
        self.wifi_toggle = ToggleButton(text=fa("Wi-Fi"), group="transport",
                                        font_name=FONT, font_size=dp(13), background_color=CARD2)
        self.bt_toggle.bind(on_press=lambda x: self.set_mode("bluetooth"))
        self.wifi_toggle.bind(on_press=lambda x: self.set_mode("wifi"))
        mode_row.add_widget(self.bt_toggle)
        mode_row.add_widget(self.wifi_toggle)
        box.add_widget(mode_row)

        self.mode_holder = BoxLayout(orientation="vertical", size_hint_y=None,
                                     spacing=dp(8))
        self.mode_holder.bind(minimum_height=self.mode_holder.setter("height"))
        box.add_widget(self.mode_holder)

        # ----- بلوتوث -----
        self.bt_card = Card()
        self.bt_card.add_widget(flabel("دستگاه بلوتوث جفت‌شده", size=13, bold=True))
        b_list = Btn(text="نمایش فهرست دستگاه‌ها", background_color=CARD2)
        b_list.bind(on_press=self.show_devices)
        self.bt_card.add_widget(b_list)
        b_on = Btn(text="روشن‌کردن بلوتوث", background_color=CARD2)
        b_on.bind(on_press=self.turn_on_bt)
        self.bt_card.add_widget(b_on)
        mac_row = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(6))
        mac_row.add_widget(flabel("MAC آدرس:", size=12, h=dp(44)))
        self.mac = TextInput(text="", multiline=False, font_name=FONT,
                             size_hint=(0.65, None), height=dp(40),
                             hint_text="00:1D:43:00:00:00")
        mac_row.add_widget(self.mac)
        self.bt_card.add_widget(mac_row)
        self.mode_holder.add_widget(self.bt_card)

        # ----- Wi-Fi -----
        self.wifi_card = Card()
        self.wifi_card.add_widget(flabel("آداپتور Wi-Fi (ELM327)", size=13, bold=True))
        ip_row = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(6))
        ip_row.add_widget(flabel("IP آدرس:", size=12, h=dp(44)))
        self.ip = TextInput(text="192.168.0.10", multiline=False, font_name=FONT,
                            size_hint=(0.65, None), height=dp(40))
        ip_row.add_widget(self.ip)
        self.wifi_card.add_widget(ip_row)
        port_row = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(6))
        port_row.add_widget(flabel("پورت:", size=12, h=dp(44)))
        self.port = TextInput(text="35000", multiline=False, font_name=FONT,
                              size_hint=(0.65, None), height=dp(40), input_type="number")
        port_row.add_widget(self.port)
        self.wifi_card.add_widget(port_row)
        self.wifi_card.add_widget(flabel(
            "برای بسیاری از آداپتورهای Wi-Fi پورت 35000 و برای برخی 23 است.",
            color=DIM, size=11))
        self.mode_holder.add_widget(self.wifi_card)

        self.connect_btn = Btn(text="اتصال به آداپتور", background_color=GREEN)
        self.connect_btn.bind(on_press=self.do_connect)
        box.add_widget(self.connect_btn)
        self.disconnect_btn = Btn(text="قطع اتصال", background_color=RED)
        self.disconnect_btn.bind(on_press=lambda x: self.app.controller.disconnect())
        box.add_widget(self.disconnect_btn)

        self.status = flabel("وضعیت: متصل نیست", color=DIM, size=13)
        box.add_widget(self.status)

        info = Card()
        info.add_widget(flabel("اطلاعات آداپتور و خودرو", size=13, bold=True))
        self.info = flabel("—", color=DIM, size=12)
        info.add_widget(self.info)
        box.add_widget(info)

        box.add_widget(flabel(
            "نکته: برخی خودروها برای خواندن VIN یا کدهای دائمی به کلید ON و "
            "پروتکل CAN نیاز دارند. در صورت NO DATA موتور را روشن کنید.",
            color=DIM, size=11))
        scroll.add_widget(box)
        self.add_widget(scroll)
        self.set_mode("bluetooth")

    def set_mode(self, mode):
        self.mode = mode
        self.bt_toggle.state = "down" if mode == "bluetooth" else "normal"
        self.wifi_toggle.state = "down" if mode == "wifi" else "normal"
        self.bt_toggle.background_color = ACCENT if mode == "bluetooth" else CARD2
        self.wifi_toggle.background_color = ACCENT if mode == "wifi" else CARD2
        active = self.bt_card if mode == "bluetooth" else self.wifi_card
        if active.parent is not self.mode_holder:
            self.mode_holder.clear_widgets()
            self.mode_holder.add_widget(active)

    def turn_on_bt(self, *a):
        ok, msg = obd_transport.enable_bluetooth()
        toast(msg or ("بلوتوث روشن شد" if ok else "امکان روشن‌کردن بلوتوث نبود"), error=not ok)

    def show_devices(self, *a):
        ok, msg = obd_transport.android_permissions()
        if not ok:
            toast(msg, True)
            return
        devices, err = obd_transport.list_paired_devices()
        if err:
            toast(err, True)
            return
        if not devices:
            toast("هیچ دستگاه جفت‌شده‌ای یافت نشد؛ ابتدا آداپتور را در تنظیمات بلوتوث جفت کنید", True)
            return
        box = BoxLayout(orientation="vertical", spacing=dp(6), padding=dp(10),
                        size_hint_y=None)
        box.bind(minimum_height=box.setter("height"))
        content = ScrollView(size_hint=(1, 1))
        for name, addr in devices:
            b = Btn(text="%s  (%s)" % (name, addr), background_color=CARD2)
            b.bind(on_press=lambda x, mac=addr: self._pick_device(mac))
            box.add_widget(b)
        content.add_widget(box)
        self._device_popup = Popup(title="دستگاه‌های جفت‌شده", content=content,
                                   size_hint=(0.9, 0.65), background_color=CARD)
        self._device_popup.open()

    def _pick_device(self, mac):
        self.mac.text = mac
        try:
            self._device_popup.dismiss()
        except Exception:
            pass

    def do_connect(self, *a):
        if self.app.controller.busy:
            return
        if self.mode == "bluetooth":
            ok, msg = obd_transport.android_permissions()
            if not ok:
                toast(msg, True)
                return
            transport = obd_transport.BluetoothTransport(self.mac.text.strip())
        else:
            try:
                port = int(self.port.text.strip() or "35000")
            except ValueError:
                toast("پورت معتبر وارد کنید", True)
                return
            transport = obd_transport.TcpTransport(self.ip.text.strip(), port)
        self.app.controller.connect(transport)

    def set_status(self, text, color=FG):
        self.status.text = fa(text)
        self.status.color = color

    def set_info(self, text):
        self.info.text = fa(text)


class DashboardScreen(BaseScreen):
    def __init__(self, app, **kw):
        super().__init__(app, **kw)
        self.pid_cards = {}
        self._build()

    def _build(self):
        scroll = ScrollView()
        box = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(8),
                        padding=[dp(4), dp(4)])
        box.bind(minimum_height=box.setter("height"))

        head = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
        head.add_widget(flabel("داده‌های زندهٔ موتور", size=17, bold=True))
        refresh = Btn(text="بروزرسانی", size_hint=(0.42, None), background_color=CARD2)
        refresh.bind(on_press=lambda x: self.app.controller.refresh_live())
        head.add_widget(refresh)
        box.add_widget(head)

        self.mil = flabel("چراغ چک: نامشخص", color=DIM, size=13)
        box.add_widget(self.mil)

        charts = BoxLayout(orientation="vertical", size_hint_y=None, height=dp(200), spacing=dp(6))
        charts.add_widget(flabel("روند دور موتور (RPM)", color=DIM, size=11, h=dp(18)))
        self.rpm_chart = Sparkline(color=GREEN)
        charts.add_widget(self.rpm_chart)
        charts.add_widget(flabel("روند سرعت (km/h)", color=DIM, size=11, h=dp(18)))
        self.speed_chart = Sparkline(color=BLUE)
        charts.add_widget(self.speed_chart)
        box.add_widget(charts)

        box.add_widget(flabel("پارامترها", size=13, bold=True))
        self.grid = GridLayout(cols=2, size_hint_y=None, spacing=dp(6), padding=[0, 0, 0, dp(4)])
        self.grid.bind(minimum_height=self.grid.setter("height"))
        box.add_widget(self.grid)
        scroll.add_widget(box)
        self.add_widget(scroll)

    def reset(self):
        self.mil.text = fa("چراغ چک: نامشخص")
        self.mil.color = DIM
        self.rpm_chart.values = []
        self.speed_chart.values = []
        self.rpm_chart._redraw()
        self.speed_chart._redraw()
        for val in self.pid_cards.values():
            val.text = "—"

    def _card_for(self, pid):
        fa_name = obd.PID_DEFS[pid][0]
        card = Card(padding=[dp(10), dp(6)])
        title = flabel(fa_name, color=DIM, size=11, h=dp(18))
        val = flabel("—", color=FG, size=16, bold=True, h=dp(26))
        card.add_widget(title)
        card.add_widget(val)
        self.grid.add_widget(card)
        return val

    def update(self, values, errors):
        mil = values.get(0x01)
        if isinstance(mil, dict):
            self.mil.text = fa("چراغ چک: %s  |  خطاهای ذخیره‌شده: %d" %
                               ("روشن" if mil["mil"] else "خاموش", mil["dtc_count"]))
            self.mil.color = RED if mil["mil"] else GREEN
        else:
            self.mil.text = fa("چراغ چک: نامشخص")
            self.mil.color = DIM
        if 0x0C in values:
            self.rpm_chart.push(values[0x0C])
        if 0x0D in values:
            self.speed_chart.push(values[0x0D])
        for pid, val in sorted(values.items()):
            if pid == 0x01:
                continue
            if pid not in self.pid_cards:
                self.pid_cards[pid] = self._card_for(pid)
            self.pid_cards[pid].text = fa(obd.format_pid(pid, val))


class DtcScreen(BaseScreen):
    def __init__(self, app, **kw):
        super().__init__(app, **kw)
        self._build()

    def _build(self):
        scroll = ScrollView()
        box = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(8),
                        padding=[dp(4), dp(4)])
        box.bind(minimum_height=box.setter("height"))
        box.add_widget(flabel("کدهای خطا (DTC)", size=18, bold=True))
        box.add_widget(flabel(
            "خطاهای فعلی (Mode 03)، در انتظار (07) و دائمی (0A) خوانده می‌شوند.",
            color=DIM, size=11))
        row = BoxLayout(size_hint_y=None, height=dp(46), spacing=dp(6))
        b_scan = Btn(text="خواندن خطاها", background_color=GREEN)
        b_scan.bind(on_press=lambda x: self.app.controller.scan_dtcs())
        b_clear = Btn(text="پاک‌کردن خطاها", background_color=RED)
        b_clear.bind(on_press=self.confirm_clear)
        row.add_widget(b_scan)
        row.add_widget(b_clear)
        box.add_widget(row)

        self.summary = flabel("هنوز اسکن نشده است", color=DIM, size=12)
        box.add_widget(self.summary)
        self.list = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(6))
        self.list.bind(minimum_height=self.list.setter("height"))
        box.add_widget(self.list)
        scroll.add_widget(box)
        self.add_widget(scroll)

    def confirm_clear(self, *a):
        if not self.app.controller.is_connected():
            toast("ابتدا به آداپتور متصل شوید", True)
            return
        ConfirmPopup(
            "تأیید پاک‌سازی",
            "پاک‌کردن کدهای خطا، حافظهٔ خطاهای خودرو و وضعیت چراغ چک را تغییر می‌دهد. "
            "پس از پاک‌سازی، خودرو باید دوباره سنجش آمادگی (Drive Cycle) را انجام دهد. ادامه می‌دهید؟",
            self.app.controller.clear_dtcs,
        ).open()

    def update(self, result):
        self.list.clear_widgets()
        if result is None:
            self.summary.text = fa("کدها پاک شدند / هنوز اسکن نشده است")
            self.summary.color = DIM
            return
        status = result.get("status", {})
        self.summary.text = fa("  |  ".join("%s: %s" % (k, v) for k, v in status.items()))
        self.summary.color = FG
        codes = result.get("codes", [])
        if not codes:
            self.list.add_widget(flabel("هیچ کد خطایی ثبت نشده است ✅", color=GREEN, size=14))
            return
        for item in codes:
            card = Card()
            head = BoxLayout(size_hint_y=None, height=dp(28))
            head.add_widget(flabel(item["code"], color=RED, size=16, bold=True))
            head.add_widget(flabel(" · ".join(item["statuses"]), color=YELLOW, size=11))
            card.add_widget(head)
            card.add_widget(flabel(item["description"], color=FG, size=12))
            self.list.add_widget(card)


class VehicleScreen(BaseScreen):
    def __init__(self, app, **kw):
        super().__init__(app, **kw)
        self._build()

    def _build(self):
        scroll = ScrollView()
        box = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(8),
                        padding=[dp(4), dp(4)])
        box.bind(minimum_height=box.setter("height"))
        head = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(8))
        head.add_widget(flabel("اطلاعات خودرو", size=18, bold=True))
        b = Btn(text="دریافت", size_hint=(0.35, None), background_color=ACCENT)
        b.bind(on_press=lambda x: self.app.controller.load_vehicle())
        head.add_widget(b)
        box.add_widget(head)

        card = Card()
        card.add_widget(flabel("شماره شناسایی (VIN)", color=DIM, size=11))
        self.vin = flabel("—", size=16, bold=True)
        card.add_widget(self.vin)
        card.add_widget(flabel("استاندارد OBD", color=DIM, size=11))
        self.standard = flabel("—", size=13)
        card.add_widget(self.standard)
        card.add_widget(flabel("آداپتور / پروتکل", color=DIM, size=11))
        self.protocol = flabel("—", size=12)
        card.add_widget(self.protocol)
        card.add_widget(flabel("تعداد PIDهای پشتیبانی‌شده", color=DIM, size=11))
        self.pid_count = flabel("—", size=13)
        card.add_widget(self.pid_count)
        box.add_widget(card)

        box.add_widget(flabel("وضعیت آمادگی سنجش آلایندگی", size=13, bold=True))
        self.readiness = Card()
        self.readiness.add_widget(flabel("—", color=DIM, size=12))
        box.add_widget(self.readiness)

        box.add_widget(flabel("فریم یخ‌زده (لحظهٔ بروز خطا)", size=13, bold=True))
        self.freeze = Card()
        self.freeze.add_widget(flabel("—", color=DIM, size=12))
        box.add_widget(self.freeze)

        box.add_widget(flabel("فهرست PIDهای پشتیبانی‌شده", size=13, bold=True))
        self.pid_list = Card()
        self.pid_list.add_widget(flabel("—", color=DIM, size=11))
        box.add_widget(self.pid_list)

        scroll.add_widget(box)
        self.add_widget(scroll)

    def update(self, data):
        vin = data.get("vin")
        self.vin.text = fa(vin or "دریافت نشد")
        self.vin.color = FG if vin else DIM
        self.standard.text = fa(str(data.get("standard") or "—"))
        self.protocol.text = fa("%s  |  %s" % (data.get("adapter") or "—",
                                               data.get("protocol") or "—"))
        pids = data.get("supported") or []
        self.pid_count.text = fa("%d PID" % len(pids))
        self.pid_list.clear_widgets()
        if pids:
            self.pid_list.add_widget(flabel(", ".join("%02X" % p for p in pids),
                                            color=DIM, size=11))
        else:
            self.pid_list.add_widget(flabel("—", color=DIM, size=11))

        rdy = data.get("readiness") or data.get("live_mil")
        self.readiness.clear_widgets()
        if isinstance(rdy, dict) and "readiness" in rdy:
            for name, status in rdy["readiness"]:
                color = GREEN if status == "تکمیل شده" else (
                    DIM if status == "پشتیبانی نمی‌شود" else YELLOW)
                self.readiness.add_widget(flabel("%s: %s" % (name, status), color=color, size=12))
        else:
            self.readiness.add_widget(flabel("برای خواندن وضعیت آمادگی، ابتدا اتصال برقرار کنید و «دریافت» را بزنید.",
                                             color=DIM, size=11))

        fr = data.get("freezes") or {}
        self.freeze.clear_widgets()
        if fr:
            for pid, val in sorted(fr.items()):
                name = obd.PID_DEFS.get(pid, ("PID %02X" % pid,))[0]
                self.freeze.add_widget(flabel("%s: %s" % (name, obd.format_pid(pid, val)), size=12))
        else:
            self.freeze.add_widget(flabel("فریم یخ‌زده‌ای یافت نشد معمولاً زمانی است که خطای فعلی وجود نداشته باشد.",
                                          color=DIM, size=11))


class ReportScreen(BaseScreen):
    def __init__(self, app, **kw):
        super().__init__(app, **kw)
        self._build()

    def _build(self):
        scroll = ScrollView()
        box = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(8),
                        padding=[dp(4), dp(4)])
        box.bind(minimum_height=box.setter("height"))
        box.add_widget(flabel("گزارش و ثبت ارتباط", size=18, bold=True))
        row = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(6))
        b1 = Btn(text="ذخیره JSON", background_color=GREEN)
        b1.bind(on_press=lambda x: self.save("json"))
        b2 = Btn(text="ذخیره متنی", background_color=BLUE)
        b2.bind(on_press=lambda x: self.save("txt"))
        row.add_widget(b1)
        row.add_widget(b2)
        box.add_widget(row)
        self.summary = flabel("—", color=DIM, size=12)
        box.add_widget(self.summary)
        box.add_widget(flabel("گزارش لحظه‌ای", size=13, bold=True))
        self.preview = TextInput(text="", readonly=True, font_name=FONT,
                                 size_hint_y=None, height=dp(220), multiline=True)
        box.add_widget(self.preview)
        box.add_widget(flabel("ثبت دستورات ELM327", size=13, bold=True))
        self.log = TextInput(text="", readonly=True, font_name=FONT,
                             size_hint_y=None, height=dp(220), multiline=True)
        box.add_widget(self.log)
        scroll.add_widget(box)
        self.add_widget(scroll)

    def refresh(self):
        rep = self.app.controller.report()
        txt = json.dumps({k: v for k, v in rep.items() if k != "log"},
                         ensure_ascii=False, indent=2)
        self.preview.text = txt
        self.log.text = "\n".join(("> " if d == ">" else "< ") + t
                                  for d, t in self.app.controller.log[-120:])
        self.summary.text = fa("زمان: %s  |  وضعیت: %s  |  خطاهای ثبت‌شده: %d" % (
            rep["time"], "متصل" if rep["connected"] else "قطع", len(rep["dtcs"])))

    def save(self, fmt):
        rep = self.app.controller.report()
        app = App.get_running_app()
        folder = os.path.join(app.user_data_dir, "reports")
        try:
            os.makedirs(folder, exist_ok=True)
            stamp = time.strftime("%Y%m%d_%H%M%S")
            path = os.path.join(folder, "obd_report_%s.%s" % (stamp, fmt))
            content = json.dumps(rep, ensure_ascii=False, indent=2) if fmt == "json" else self._plain(rep)
            with open(path, "w", encoding="utf-8") as f:
                f.write(content)
            toast("گزارش ذخیره شد:\n%s" % path)
        except Exception as e:
            toast("خطا در ذخیرهٔ گزارش: %s" % e, True)

    def _plain(self, rep):
        lines = ["گزارش دیاگ OBD-II — %s" % rep["time"],
                 "وضعیت اتصال: %s" % ("متصل" if rep["connected"] else "قطع"),
                 "آداپتور: %s" % rep["adapter"], "پروتکل: %s" % rep["protocol"],
                 "VIN: %s" % rep["vin"], "استاندارد OBD: %s" % rep["obd_standard"],
                 "", "=== داده‌های زنده ==="]
        lines += ["%s: %s" % (k, v) for k, v in rep["live"].items()]
        lines += ["", "=== کدهای خطا ==="]
        if rep["dtcs"]:
            lines += ["%s — %s [%s]" % (d["code"], d["description"], ", ".join(d["statuses"]))
                      for d in rep["dtcs"]]
        else:
            lines.append("هیچ کد خطایی یافت نشد / اسکن نشده است")
        lines += ["", "=== فریم یخ‌زده ==="]
        lines += ["%s: %s" % (k, v) for k, v in rep["freeze_frame"].items()]
        return "\n".join(lines)


class DiagApp(App):
    title = "دیاگ خودرو · OBD-II"
    TABS = (
        ("اتصال", ConnectScreen),
        ("زنده", DashboardScreen),
        ("خطاها", DtcScreen),
        ("خودرو", VehicleScreen),
        ("گزارش", ReportScreen),
    )

    def build(self):
        self.controller = DiagController(self.on_event)
        root = BoxLayout(orientation="vertical", spacing=dp(4), padding=[dp(6), dp(6), dp(6), dp(4)])
        self.top = BoxLayout(size_hint_y=None, height=dp(46), spacing=dp(8))
        self.top.add_widget(flabel("دیاگ خودرو · OBD-II", size=17, bold=True))
        self.conn_badge = flabel("● قطع", color=DIM, size=12)
        self.top.add_widget(self.conn_badge)
        root.add_widget(self.top)

        self.screens = {}
        self.body = BoxLayout()
        for key, cls in self.TABS:
            scr = cls(self)
            self.screens[key] = scr
        root.add_widget(self.body)

        self.nav = BoxLayout(size_hint_y=None, height=dp(52), spacing=dp(4))
        self.nav_btns = {}
        for key, _ in self.TABS:
            b = Btn(text=key, background_color=CARD2)
            b.bind(on_press=lambda x, k=key: self.select_tab(k))
            self.nav.add_widget(b)
            self.nav_btns[key] = b
        root.add_widget(self.nav)
        Window.bind(on_key_down=self._on_key)
        self.select_tab("اتصال")
        Clock.schedule_interval(self._tick, 2.0)
        return root

    def _tick(self, dt):
        if self.controller.is_connected() and not self.controller.busy:
            self.controller.refresh_live()

    def _on_key(self, window, key, scancode, codepoint, modifiers):
        if key == 27:  # Android Back
            if self.current_tab != "اتصال":
                self.select_tab("اتصال")
                return True
        return False

    def select_tab(self, key):
        self.current_tab = key
        self.body.clear_widgets()
        self.body.add_widget(self.screens[key])
        for k, b in self.nav_btns.items():
            b.background_color = ACCENT if k == key else CARD2
        if key == "گزارش":
            self.screens["گزارش"].refresh()

    def show_toast(self, msg, error=False):
        ToastPopup(msg, error=error).open()

    @mainthread
    def on_event(self, event, payload):
        c = self.controller
        if event == "connecting":
            self._set_conn("● در حال اتصال...", YELLOW)
            self.screens["اتصال"].set_status("در حال اتصال و شناسایی آداپتور...", YELLOW)
            self.screens["اتصال"].connect_btn.disabled = True
        elif event == "connected":
            self._set_conn("● متصل", GREEN)
            self.screens["اتصال"].set_status("متصل ✓  (%d PID پشتیبانی‌شده)" % payload["pids"], GREEN)
            self.screens["اتصال"].set_info(
                "آداپتور: %s\nپروتکل: %s\nVIN: %s\nاستاندارد: %s" % (
                    payload["adapter"] or "—", payload["protocol"] or "—",
                    payload["vin"] or "یافت نشد", payload["standard"] or "—"))
            self.select_tab("زنده")
            toast("اتصال برقرار شد")
        elif event == "disconnected":
            self._set_conn("● قطع", DIM)
            self.screens["اتصال"].set_status("وضعیت: متصل نیست", DIM)
            self.screens["اتصال"].set_info("—")
            self.screens["اتصال"].connect_btn.disabled = False
            self.screens["زنده"].reset()
            self.screens["خطاها"].update(None)
        elif event == "error":
            self._set_conn("● خطا", RED)
            self.screens["اتصال"].set_status("خطا: %s" % payload, RED)
            self.screens["اتصال"].connect_btn.disabled = False
        elif event == "busy":
            self.screens["اتصال"].connect_btn.disabled = bool(payload) or c.is_connected()
        elif event == "live":
            values, errors = payload
            self.screens["زنده"].update(values, errors)
            if isinstance(values.get(0x01), dict):
                self.screens["خودرو"].update({"readiness": values[0x01]})
        elif event == "dtc":
            self.screens["خطاها"].update(payload)
        elif event == "vehicle":
            self.screens["خودرو"].update(payload)
        elif event == "log":
            if self.current_tab == "گزارش":
                self.screens["گزارش"].refresh()
        elif event == "toast":
            msg, is_err = payload
            toast(msg, error=is_err)

    def _set_conn(self, text, color):
        self.conn_badge.text = fa(text)
        self.conn_badge.color = color

    def on_stop(self):
        self.controller.disconnect()


def main():
    # مجوزهای اندرویدی هنگام شروع درخواست می‌شود
    try:
        if obd_transport.is_android():
            obd_transport.android_permissions()
    except Exception:
        pass
    DiagApp().run()


if __name__ == "__main__":
    main()
