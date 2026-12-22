import pytest

from scanner import backtest, config, output
from scanner.data import Candle
from scanner.journal import Journal
from helpers import wave


def test_backtest_report_is_consistent():
    cfg = config.build({"min_score": 30})
    r = backtest.run(wave(1200), cfg)
    assert r["trades"] == len(r["trade_list"]) > 0
    assert r["total_pnl"] == pytest.approx(sum(t["pnl"] for t in r["trade_list"]), abs=0.01)
    assert 0 <= r["win_rate"] <= 100 and 0 <= r["max_drawdown_percent"] <= 100
    assert all(t["side"] == "BUY" for t in r["trade_list"])


def test_backtest_has_no_lookahead():
    cfg = config.build({"min_score": 30})
    data = wave(1200)
    full = backtest.run(data, cfg)["trade_list"]
    part = backtest.run(data[:800], cfg)["trade_list"]
    done = [t for t in part if t["reason"] != "end_of_data"]
    assert done and done == full[:len(done)]


def test_fees_reduce_result():
    data = wave(1200)
    free = config.build({"min_score": 30, "backtest": {"fee_percent": 0, "slippage_percent": 0}})
    paid = config.build({"min_score": 30, "backtest": {"fee_percent": 0.5}})
    assert backtest.run(data, paid)["total_pnl"] < backtest.run(data, free)["total_pnl"]


def sig(**kw):
    base = {"id": "a", "symbol": "BTC", "side": "BUY", "entry": 100.0, "stop_loss": 95.0,
            "take_profit": 110.0, "candle_close_time": 100, "score": 60}
    base.update(kw)
    return base


def test_journal_tracks_outcome_and_dedups(tmp_path):
    j = Journal(str(tmp_path / "j.json"))
    assert len(j.add([sig()])) == 1 and j.add([sig()]) == []
    before = Candle(0, 100, 200, 1, 100, 1)  # پیش از سیگنال: نادیده
    j.update({"BTC": [before, Candle(100, 100, 111, 99, 110, 1)]})
    assert j.items[0]["status"] == "tp" and j.items[0]["result_percent"] == 10
    j.save()
    assert Journal(str(tmp_path / "j.json")).stats() == {
        "open": 0, "closed": 1, "wins": 1, "win_rate": 100.0}


def test_journal_both_hit_counts_as_stop_for_short(tmp_path):
    j = Journal(str(tmp_path / "j.json"))
    j.add([sig(side="SELL", stop_loss=105.0, take_profit=90.0)])
    j.update({"BTC": [Candle(100, 100, 106, 89, 100, 1)]})
    assert j.items[0]["status"] == "sl" and j.items[0]["result_percent"] == -5


def test_csv_appends_with_single_header(tmp_path):
    path = str(tmp_path / "s.csv")
    s = sig(reasons=["a", "b"], warnings=[])
    output.write_csv(path, [s], 0)
    output.write_csv(path, [s], 0)
    lines = open(path, encoding="utf-8-sig").read().strip().splitlines()
    assert len(lines) == 3 and lines[0].startswith("logged_at,")


def test_journal_ignores_other_timeframe_and_missing_history(tmp_path):
    j = Journal(str(tmp_path / "j.json"))
    j.add([sig(timeframe="4h")])
    later = [Candle(100, 100, 111, 99, 110, 1)]
    j.update({"BTC": later}, "1h")
    assert j.items[0]["status"] == "open"
    j.update({"BTC": [Candle(5000, 100, 111, 99, 110, 1)]}, "4h")
    assert j.items[0]["status"] == "expired" and j.items[0]["result_percent"] is None
    assert j.stats()["closed"] == 0 and j.stats()["open"] == 0
