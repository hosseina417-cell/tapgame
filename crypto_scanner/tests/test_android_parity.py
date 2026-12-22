"""موتور JavaScript اپ اندروید باید همان نتیجه موتور پایتون را بدهد (نیازمند node)."""
import json
import os
import shutil
import subprocess

import pytest

from scanner import backtest, config, indicators
from scanner.engine import analyze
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
        assert a == pytest.approx(b, rel=1e-9, abs=0.011 if "percent" in path else 1e-7), path
    else:
        assert a == b, path


@pytest.mark.parametrize("seed,overrides", [
    (1, {"min_score": 30}),
    (2, {"min_score": 50, "backtest": {"allow_short": True}}),
    (3, {"min_score": 20, "risk": {"mode": "percent"},
         "signals": {"require_volume_confirmation": True}}),
])
def test_python_and_javascript_engines_match(seed, overrides):
    cfg = config.build(overrides)
    data = wave(700, seed)
    run = subprocess.run([NODE, os.path.join(HERE, "parity.js")], capture_output=True, text=True,
                         input=json.dumps({"candles": data, "cfg": cfg}), check=True)
    js = json.loads(run.stdout)
    same(indicators.compute(data, cfg["indicators"]), js["ind"])
    fund = lambda n: {"rank": 3, "market_cap": 1000, "volume_24h": 80,
                      "change_7d": 6 if n % 2 else -20}
    rows = [analyze("BTC", data[:n], "t", cfg, fund(n)) for n in range(250, 701, 7)]
    assert any(r["signal"] for r in rows)
    same(rows, js["rows"])
    result = backtest.run(data, cfg)
    assert result["trades"] > 0
    same(result, js["bt"])


def test_android_defaults_match_python():
    path = os.path.join(HERE, "..", "android", "www", "defaults.js")
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    assert json.loads(text[text.index("{"):text.rindex("}") + 1]) == config.DEFAULTS
