import pytest
from helpers import candles

import cli
from scanner import assistant, config, paper, pump, strategies
from scanner.journal import Journal


def test_pump_and_dump_need_both_move_and_volume():
    cfg = config.build()["pump"]
    base = candles([100.0] * 110, step=900)
    spike = [c._replace(close=110.0, high=111.0, volume=1000.0) for c in base[-1:]]
    event = pump.detect(base[:-1] + spike, cfg)
    assert event["kind"] == "PUMP" and event["change_percent"] == 10.0 and event["minutes"] == 60
    assert pump.detect(base[:-1] + [spike[0]._replace(close=90.0, low=89.0)], cfg)["kind"] == "DUMP"
    assert pump.detect(base[:-1] + [spike[0]._replace(volume=100.0)], cfg) is None
    assert pump.detect(base, cfg) is None and pump.detect(base[:10], cfg) is None


def test_pump_cooldown():
    seen, event = {}, {"symbol": "X", "kind": "PUMP"}
    assert pump.fresh([event], seen, 1000, 4) == [event]
    assert pump.fresh([event], seen, 2000, 4) == []
    assert pump.fresh([event], seen, 1000 + 4 * 3600, 4) == [event]


def test_strategy_snapshot_stays_in_cash_when_btc_is_weak():
    up = candles([100 + i for i in range(220)], step=86400)
    down = candles([400 - i for i in range(220)], step=86400)
    snap = strategies.snapshot({"BTC": up, "A": up, "B": down})
    assert snap["btc_on"] and snap["above"] == ["A", "BTC"] and snap["momentum"]
    assert strategies.snapshot({"BTC": down, "A": up})["momentum"] == []


def test_paper_report_compares_with_btc():
    items = [{"status": "tp", "result_percent": 10.0, "stop_percent": 5.0, "closed_time": 100},
             {"status": "sl", "result_percent": -5.0, "stop_percent": 5.0, "closed_time": 10 ** 7},
             {"status": "open", "result_percent": None, "stop_percent": 5.0}]
    out = paper.report(items, 110.0, {"time": 0, "btc": 100.0}, 1.0, 10 ** 7 + 1)
    assert out["all"] == {"trades": 2, "win_rate": 50.0, "avg_r": 0.5, "return_percent": 0.98}
    assert out["week"]["trades"] == 1 and out["open"] == 1 and out["btc_percent"] == 10.0


def test_position_size_includes_costs_and_no_leverage():
    out = assistant.position(100, 95, 1000, 1, cost_percent=0.15, take=110)
    assert out["max_loss"] == pytest.approx(10) and out["notional"] < 200 and out["risk_reward"] < 2
    assert assistant.position(100, 99.9, 1000, 5)["notional"] == pytest.approx(1000)
    with pytest.raises(ValueError):
        assistant.position(100, 100, 1000, 1)


def test_trades_loss_limit_and_price_alerts(tmp_path):
    store = assistant.Store(str(tmp_path / "a.json"))
    number = store.add_trade("btc", "buy", 100, 10, 1000)
    assert store.close_trade(number, 90, 0.0, 2000)["pnl"] == -100
    assert store.close_trade(number, 90, 0.0, 2000) is None
    assert assistant.loss_limit_hit(store.data["trades"], 3000, 1000, 6)
    assert not assistant.loss_limit_hit(store.data["trades"], 3000 + 40 * 86400, 1000, 6)
    store.add_alert("eth", "below", 50)
    assert assistant.check_alerts(store.data["alerts"], {"ETH": 60}) == []
    assert len(assistant.check_alerts(store.data["alerts"], {"ETH": 49})) == 1
    assert assistant.check_alerts(store.data["alerts"], {"ETH": 49}) == []


def test_extras_sends_weekly_report_once(tmp_path):
    cfg = config.build()
    journal = Journal(str(tmp_path / "j.json"))
    result = {"prices": {"BTC": 100.0}, "pumps": []}
    assert cli.extras(cfg, str(tmp_path), journal, result, now=1000) == []
    messages = cli.extras(cfg, str(tmp_path), journal, result, now=1000 + paper.WEEK)
    assert len(messages) == 1 and "کاغذی" in messages[0]
    assert cli.extras(cfg, str(tmp_path), journal, result, now=1001 + paper.WEEK) == []
