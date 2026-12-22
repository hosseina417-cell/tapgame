import pytest

from scanner import config, fundamentals, indicators, risk, signals
from scanner.engine import analyze
from helpers import wave


def base_ind(n=5):
    keys = ["close", "rsi", "macd", "macd_signal", "macd_hist", "ema_fast", "ema_slow",
            "sma_trend", "bb_lower", "bb_upper", "volume", "volume_avg"]
    ind = {k: [None] * n for k in keys}
    ind["close"] = [100.0] * n
    ind["volume"] = [100.0] * n
    ind["volume_avg"] = [100.0] * n
    return ind


def test_macd_cross_buy_with_volume_and_trend():
    cfg, ind = config.build(), base_ind()
    ind["macd"] = [-1, -1, -1, -1, 1]
    ind["macd_signal"] = [0] * 5
    ind["macd_hist"] = [-1, -1, -1, -1, 1]
    ind["sma_trend"] = [90.0] * 5
    ind["volume"][-1] = 200.0
    result = signals.evaluate(ind, 4, cfg)
    assert result["side"] == "BUY"
    assert result["score"] == 25 + 20 + 10 + 5
    assert any("MACD" in r for r in result["reasons"])


def test_mirror_sell_and_counter_trend_penalty():
    cfg, ind = config.build(), base_ind()
    ind["rsi"] = [75, 75, 75, 72, 65]
    ind["sma_trend"] = [90.0] * 5  # قیمت بالای روند است پس فروش خلاف روند
    result = signals.evaluate(ind, 4, cfg)
    assert result["side"] == "SELL" and result["score"] == 25 - 10


def test_no_trigger_means_no_signal_and_volume_can_be_required():
    cfg, ind = config.build(), base_ind()
    assert signals.evaluate(ind, 4, cfg) is None
    ind["macd"], ind["macd_signal"] = [-1, -1, -1, -1, 1], [0] * 5
    cfg["signals"]["require_volume_confirmation"] = True
    assert signals.evaluate(ind, 4, cfg) is None


def test_stale_cross_outside_lookback_is_ignored():
    cfg, ind = config.build(), base_ind(10)
    ind["macd"] = [-1, 1] + [1] * 8
    ind["macd_signal"] = [0] * 10
    assert signals.evaluate(ind, 9, cfg) is None


def test_atr_and_percent_levels():
    rc = config.build()["risk"]
    buy = risk.levels(100, 2, "BUY", rc)
    assert (buy["stop_loss"], buy["take_profit"], buy["risk_reward"]) == (97, 106, 2.0)
    sell = risk.levels(100, 2, "SELL", rc)
    assert (sell["stop_loss"], sell["take_profit"]) == (103, 94)
    pct = risk.levels(200, None, "BUY", dict(rc, mode="percent"))
    assert (pct["stop_loss"], pct["take_profit"]) == pytest.approx((194, 212))
    assert risk.levels(100, 0, "BUY", rc) is None
    assert risk.levels(1, 5, "BUY", rc) is None  # حد ضرر منفی


def test_position_size_respects_risk_and_no_leverage():
    rc = config.build()["risk"]
    size = risk.position_size(100, 97, rc)
    assert size["max_loss"] == pytest.approx(10)
    tight = risk.position_size(100, 99.99, rc)
    assert tight["notional"] == pytest.approx(1000)


def test_analyze_threshold_and_signal_fields():
    cfg = config.build({"min_score": 0})
    data = wave(600)
    found = [analyze("BTC", data[:n], "test", cfg)["signal"] for n in range(300, 600)]
    found = [s for s in found if s]
    assert found
    s = found[0]
    assert s["reasons"] and 0 <= s["score"] <= 100 and s["risk_reward"] >= cfg["risk"]["min_rr"]
    strict = config.build({"min_score": 100})
    assert all(analyze("BTC", data[:n], "t", strict)["signal"] is None or
               analyze("BTC", data[:n], "t", strict)["score"] == 100 for n in range(300, 400))


def test_short_history_yields_no_signal():
    row = analyze("NEW", wave(120), "test", config.build())
    assert row["signal"] is None and "کافی" in row["note"]


def test_fundamental_adjustment_is_bounded():
    data = {"rank": 1, "market_cap": 100, "volume_24h": 10, "change_7d": 5}
    assert fundamentals.adjust(data, "BUY")[0] == 10
    assert fundamentals.adjust(None, "BUY") == (0, [])
    bad = {"rank": 500, "market_cap": 1000, "volume_24h": 1, "change_7d": -30}
    assert fundamentals.adjust(bad, "BUY")[0] == -10
