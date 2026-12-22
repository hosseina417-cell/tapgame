"""اجرای تمام صفحه‌های رابط با داده ساختگی و گرفتن اسکرین‌شات (برای CI، زیر xvfb).

    python tools/ui_smoke.py OUTPUT_DIR
"""
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]
OUT = os.path.abspath(sys.argv[1])
os.makedirs(OUT, exist_ok=True)
os.environ["KIVY_NO_ARGS"] = "1"

from kivy.config import Config  # noqa: E402

Config.set("graphics", "width", "412")
Config.set("graphics", "height", "860")

from kivy.clock import Clock  # noqa: E402
from kivy.core.window import Window  # noqa: E402

import main  # noqa: E402
from helpers import wave  # noqa: E402
from scanner import engine, fundamentals  # noqa: E402


def fake_fetch(self, symbol, limit=None):
    rows = wave(limit or 300, seed=sum(map(ord, symbol)))
    shift = int(time.time()) - rows[-1].time - 14400
    return [c._replace(time=c.time + shift) for c in rows], "demo"


engine.Scanner.fetch = fake_fetch
fundamentals.Fundamentals.fetch = lambda self, symbols: {}
app = main.ScannerApp()
steps = ["signals", "detail", "market", "journal", "backtest", "settings", "save"]
done = []


def step(dt):
    if not app.result:
        return Clock.schedule_once(step, 1)
    if not steps:
        return app.stop()
    name = steps.pop(0)
    for widget in list(Window.children):
        if widget is not app.root:
            widget.dismiss(animation=False)
    if name == "detail":
        app.show_signal((app.result["signals"] or app.journal.items)[0])
    elif name == "save":
        app.show("settings")
        buttons = [w for w in app.scroll.children[0].children if isinstance(w, main.Button)
                   and w.text == main.fa("ذخیره")]
        buttons[0].dispatch("on_release")
    else:
        app.show(name)
        if name == "backtest":
            app.run_backtest("BTC", app.scroll.children[0].children[0])
    Clock.schedule_once(lambda dt: capture(name), 2.5)


def capture(name):
    Window.screenshot(name=os.path.join(OUT, name + ".png"))
    done.append(name)
    Clock.schedule_once(step, 0.5)


Clock.schedule_once(step, 3)
Clock.schedule_once(lambda dt: app.stop(), 90)
app.run()
print("UI screens:", done)
sys.exit(0 if len(done) == 7 else 1)
