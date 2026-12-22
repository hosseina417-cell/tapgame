from helpers import candles, wave

from scanner import alerts, config, evaluate, indicators, risk, signals
from scanner.data import Candle
from scanner.engine import process
from scanner.journal import Journal


def sig(symbol="BTC", score=80, **over):
    s = {"id": "%s-1" % symbol, "symbol": symbol, "side": "BUY", "score": score, "timeframe": "4h",
         "entry": 100.0, "stop_loss": 95.0, "take_profit": 110.0, "candle_close_time": 0,
         "stale": None, "warnings": [], "reasons": []}
    s.update(over)
    return s


def test_stale_signals():
    rc = config.build()["risk"]
    assert risk.stale_reason(sig(), 101, rc) is None
    assert "دور" in risk.stale_reason(sig(), 104, rc)
    assert "خلاف" in risk.stale_reason(sig(), 97, rc)
    assert "حد ضرر" in risk.stale_reason(sig(), 94, rc)
    assert "حد سود" in risk.stale_reason(sig(), 111, rc)
    short = sig(side="SELL", stop_loss=105.0, take_profit=90.0)
    assert risk.freshness(short, 96) > 0 and "دور" in risk.stale_reason(short, 96, rc)


def test_total_risk_cap_and_no_leverage():
    rc = config.build()["risk"]
    items = [sig("S%d" % i, 90 - i) for i in range(6)]
    risk.allocate(items, 0, 0, rc)
    assert sum(s["max_loss"] for s in items) <= 30 + 1e-9
    assert sum(s["notional"] for s in items) <= 1000 + 1e-9
    assert items[0]["max_loss"] > 0 and items[-1]["quantity"] == 0 and items[-1]["warnings"]
    full = [sig()]
    risk.allocate(full, 3.0, 600, rc)
    assert full[0]["quantity"] == 0


def test_adx_high_in_trend_and_trend_has_no_lookahead():
    up = candles([100 + i * 2 for i in range(100)])
    assert indicators.compute(up, config.build()["indicators"])["adx"][-1] > 60
    series = indicators.trend_series(up, 14400, 20)
    first_close = series[0][0]
    assert indicators.trend_at(series, first_close - 1) is None
    assert indicators.trend_at(series, first_close) == 1
    assert indicators.trend_at(None, 10) is None


def test_filters_penalise_counter_trend():
    cfg = config.build()
    ind = {"adx": [10.0]}
    base = {"side": "BUY", "score": 80, "reasons": [], "warnings": []}
    out = signals.apply_filters(dict(base, reasons=[], warnings=[]), ind, 0, cfg,
                                {"higher": -1, "btc": 1})
    assert out["score"] == 65 and len(out["warnings"]) == 1
    cfg["filters"]["adx"]["enabled"] = True
    out = signals.apply_filters(dict(base, reasons=[], warnings=[]), ind, 0, cfg,
                                {"higher": -1, "btc": -1})
    assert out["score"] == 40


def test_disabled_rules_never_trigger():
    data = wave(600, 4)
    cfg = config.build({"signals": {"disabled_rules": ["rsi_exit"]}})
    ind = indicators.compute(data, cfg["indicators"])
    found = [signals.evaluate(ind, i, cfg) for i in range(200, 600)]
    assert any(found) and all("rsi_exit" not in r["rules"] for r in found if r)


def test_taken_exposure_fees_and_forming_candle(tmp_path):
    journal = Journal(str(tmp_path / "j.json"))
    journal.add([sig(max_loss=10.0, notional=200.0)])
    assert journal.exposure(1000) == (0, 0)
    assert journal.mark_taken("BTC-1") and not journal.mark_taken("nope")
    assert journal.exposure(1000) == (1.0, 200.0)
    history = [Candle(0, 100, 101, 99, 100, 1)]
    live = Candle(14400, 100, 111, 99, 108, 1)
    closed = journal.update({"BTC": history}, "4h", {"BTC": live}, cost_percent=0.15)
    assert closed[0]["status"] == "tp" and closed[0]["gross_percent"] == 10.0
    assert closed[0]["result_percent"] == round(10 - 0.15 * 2.1, 2)
    assert "حد سود" in alerts.message([], closed)


def test_process_skips_stale_and_notifies_closed(tmp_path, monkeypatch):
    cfg = config.build()
    journal = Journal(str(tmp_path / "j.json"))
    result = {"signals": [sig(), sig("ETH", stale="x")], "candles": {}, "forming": {}}
    new, closed = process(cfg, result, journal)
    assert [s["symbol"] for s in new] == ["BTC"] and not closed
    sent = []
    monkeypatch.setattr(alerts, "send_telegram", lambda *a: sent.append(a))
    env = {"TELEGRAM_BOT_TOKEN": "t", "TELEGRAM_CHAT_ID": "1"}
    cfg["alerts"]["telegram"] = True
    alerts.notify(cfg, [], env, closed=[dict(sig(), status="sl", result_percent=-5.3)])
    assert len(sent) == 1


def test_portfolio_respects_total_risk_cap():
    cfg = config.build()
    trade = {"entry_time": 10, "exit_time": 20, "score": 80, "r": 1.0, "stop_frac": 0.1,
             "rules": ["ema_cross"]}
    report = evaluate.report([dict(trade, symbol="S%d" % i) for i in range(10)], cfg, 100)
    total = report["periods"]["all"]
    assert total["signals"] == 10 and total["trades"] == 3
    assert total["total_return_percent"] == 3.0
    assert report["rules"]["before"]["ema_cross"]["trades"] == 10
