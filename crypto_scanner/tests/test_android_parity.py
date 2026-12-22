"""موتور JavaScript اپ اندروید باید همان نتیجه موتور پایتون را بدهد (نیازمند node)."""
import json
import os
import shutil
import subprocess

import pytest

from scanner import assistant, backtest, config, evaluate, indicators, paper, pump, risk, strategies
from scanner import journal as journal_module
from scanner.engine import analyze
from scanner.journal import Journal
from helpers import wave

HERE = os.path.dirname(os.path.abspath(__file__))
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(not NODE, reason="node نصب نیست")


def same(a, b, path="$"):
    if isinstance(a, dict):
        assert isinstance(b, dict), path
        for key in set(a) | set(b):
            same(a.get(key), b.get(key), path + "." + key)
    elif isinstance(a, list):
        assert len(a) == len(b), path
        for i, (x, y) in enumerate(zip(a, b)):
            same(x, y, "%s[%d]" % (path, i))
    elif isinstance(a, float) or isinstance(b, float):
        assert a is not None and b is not None, "%s %r %r" % (path, a, b)
        assert a == pytest.approx(b, rel=1e-9, abs=0.011 if "percent" in path else 0.101 if "win_rate" in path else 1e-7), path  # گرد کردن مرزی
    else:
        assert a == b, path


@pytest.mark.parametrize("seed,overrides", [
    (1, {"min_score": 30}),
    (2, {"min_score": 50, "backtest": {"allow_short": True}, "filters": {"adx": {"enabled": True}}}),
    (3, {"min_score": 20, "risk": {"mode": "percent"},
         "signals": {"require_volume_confirmation": True, "disabled_rules": ["rsi_exit"]}}),
])
def test_python_and_javascript_engines_match(seed, overrides, tmp_path):
    cfg = config.build(overrides)
    data = wave(700, seed)
    higher = [c._replace(time=i * 86400) for i, c in enumerate(wave(150, seed + 10))]
    btc = [c._replace(time=i * 86400) for i, c in enumerate(wave(150, seed + 20))]
    run = subprocess.run([NODE, os.path.join(HERE, "parity.js")], capture_output=True, text=True,
                         input=json.dumps({"candles": data, "higher": higher, "btc": btc, "cfg": cfg}),
                         check=True)
    js = json.loads(run.stdout)
    same(indicators.compute(data, cfg["indicators"], cfg["filters"]["adx"]["period"]), js["ind"])
    fund = lambda n: {"rank": 3, "market_cap": 1000, "volume_24h": 80,
                      "change_7d": 6 if n % 2 else -20}
    trend = indicators.trend_series(higher, 86400, 50)
    rows = [analyze("BTC", data[:n], "t", cfg, fund(n),
                    {"higher": indicators.trend_at(trend, data[n - 1].time + 14400), "btc": 1},
                    data[n - 1].close + n % 5 - 2)
            for n in range(250, 701, 7)]
    assert any(r["signal"] for r in rows)
    same(rows, js["rows"])
    result = backtest.run(data, cfg, *evaluate.filter_series("ETH", cfg, higher, btc))
    assert result["trades"] > 0
    same(result, js["bt"])

    signals = [r["signal"] for r in rows if r["signal"]][:8]
    risk.allocate(signals, 0.5, 100, cfg["risk"])
    same(signals, js["signals"])
    trades = []
    for i, symbol in enumerate(["BTC", "ETH", "SOL", "ADA"]):
        trades += evaluate.symbol_trades(symbol, data[i * 9:], cfg, higher, btc)
    same(evaluate.report(trades, cfg, evaluate.middle(trades)), js["report"])
    journal = Journal(str(tmp_path / "j.json"))
    journal.items = [dict(s, status="open", result_percent=None) for s in signals]
    for item in journal.items:
        journal_module._resolve(item, data[:600], 60, data[600], 0.15)
    same(journal.items, js["journal"])

    spike = data[:200]
    tail = spike[-1]
    spike[-1] = tail._replace(close=tail.close * 1.2, high=max(tail.high, tail.close * 1.2), volume=tail.volume * 40)
    event = pump.detect(spike, cfg["pump"])
    assert event
    same(event, js["pumpEvent"])
    same(strategies.snapshot({"BTC": data[:260], "A": data[100:400], "B": data[300:560], "C": higher}), js["snap"])
    same(paper.report(journal.items, 110, {"time": 0, "btc": 100}, 1, data[599].time), js["paper"])
    same(assistant.position(100, 95, 1000, 1, 0.15, 112), js["size"])
    assert assistant.pnl({"side": "SELL", "entry": 100, "quantity": 2}, 90, 0.15) == pytest.approx(js["pnl"])


def test_android_defaults_match_python():
    path = os.path.join(HERE, "..", "android", "www", "defaults.js")
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    assert json.loads(text[text.index("{"):text.rindex("}") + 1]) == config.DEFAULTS
