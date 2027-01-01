# -*- coding: utf-8 -*-
"""کنترل‌کنندهٔ رابط کاربری را بدون نیاز به نصب Kivy تست می‌کند."""
import importlib.util
import os
import sys
import types
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests.test_obd import FakeTransport, standard_elm_responses


class _Dummy(object):
    def __init__(self, **kw):
        for k, v in kw.items():
            setattr(self, k, v)
        self.children = []
        self.parent = None

    def bind(self, **kw):
        pass

    def unbind(self, **kw):
        pass

    def add_widget(self, w):
        w.parent = self
        self.children.append(w)

    def remove_widget(self, w):
        if w in self.children:
            self.children.remove(w)
            w.parent = None

    def clear_widgets(self):
        for w in self.children:
            w.parent = None
        self.children = []

    def setter(self, name):
        return lambda *a: None


def _install_kivy_stubs():
    """اگر Kivy نصب نیست، حداقل ماژول‌های لازم برای import کردن obd_ui را جعل می‌کند."""
    if importlib.util.find_spec("kivy") is not None:
        return []
    created = []

    def mod(name):
        m = types.ModuleType(name)
        sys.modules[name] = m
        created.append(name)
        return m

    mod("kivy")
    for sub in ("app", "clock", "core", "core.text", "core.window", "metrics", "uix",
                "uix.boxlayout", "uix.button", "uix.gridlayout", "uix.label", "uix.popup",
                "uix.scrollview", "uix.textinput", "uix.togglebutton", "uix.widget",
                "utils", "graphics"):
        mod("kivy." + sub)

    sys.modules["kivy.app"].App = type("App", (_Dummy,), {
        "get_running_app": staticmethod(lambda: None)})

    class ClockStub(object):
        @staticmethod
        def schedule_once(fn, t=0):
            fn(0)

        @staticmethod
        def schedule_interval(*a):
            pass

    sys.modules["kivy.clock"].Clock = ClockStub
    sys.modules["kivy.clock"].mainthread = lambda fn: fn
    sys.modules["kivy.core.text"].LabelBase = type("LabelBase", (), {
        "register": staticmethod(lambda **kw: None)})
    sys.modules["kivy.core.window"].Window = _Dummy(clearcolor=None, bind=lambda *a: None)
    sys.modules["kivy.metrics"].dp = lambda x: x
    for sub, cls in (("uix.boxlayout", "BoxLayout"), ("uix.button", "Button"),
                     ("uix.gridlayout", "GridLayout"), ("uix.label", "Label"),
                     ("uix.popup", "Popup"), ("uix.scrollview", "ScrollView"),
                     ("uix.textinput", "TextInput"), ("uix.togglebutton", "ToggleButton"),
                     ("uix.widget", "Widget")):
        setattr(sys.modules["kivy." + sub], cls, type(cls, (_Dummy,), {}))
    sys.modules["kivy.utils"].get_color_from_hex = lambda h: h
    return created


class TestController(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._created = _install_kivy_stubs()
        global obd_ui
        import obd_ui as _ui
        obd_ui = _ui

    @classmethod
    def tearDownClass(cls):
        for name in cls._created:
            sys.modules.pop(name, None)

    def test_full_controller_flow(self):
        events = []
        ctrl = obd_ui.DiagController(lambda e, p: events.append(e))
        ctrl.connect(FakeTransport(standard_elm_responses()))
        self.assertTrue(ctrl.is_connected())
        self.assertEqual(ctrl.values[0x0C], 1726.0)
        self.assertIn("connected", events)

        ctrl.scan_dtcs()
        self.assertEqual([c["code"] for c in ctrl.dtc_result["codes"]],
                         ["P0133", "P0142"])

        ctrl.load_vehicle()
        self.assertEqual(ctrl.vin, "JVB")
        self.assertEqual(ctrl.freezes[0x05], 50)

        ctrl.refresh_live()
        rep = ctrl.report()
        self.assertTrue(rep["connected"])
        self.assertEqual(rep["live"]["0C"], "1726 rpm")
        self.assertEqual(len(rep["dtcs"]), 2)
        ctrl.disconnect()
        self.assertFalse(ctrl.is_connected())


if __name__ == "__main__":
    unittest.main()
