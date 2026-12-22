import io
import json
from urllib.error import HTTPError, URLError

import pytest

from scanner import config, data
from scanner.engine import Scanner
from helpers import wave


class Resp(io.BytesIO):
    pass


def client(outcomes, sleeps=None):
    calls = []

    def opener(req, timeout, context):
        calls.append(req.full_url)
        item = outcomes.pop(0)
        if isinstance(item, Exception):
            raise item
        return Resp(json.dumps(item).encode())

    http = data.HttpClient(retries=3, opener=opener,
                           sleep=(sleeps.append if sleeps is not None else lambda s: None))
    return http, calls


def err(code, headers=None):
    return HTTPError("u", code, "x", headers or {}, None)


def test_retry_then_success_and_retry_after():
    sleeps = []
    http, calls = client([URLError("down"), err(429, {"Retry-After": "7"}), {"ok": 1}], sleeps)
    assert http.get_json("https://x.test/a") == {"ok": 1}
    assert len(calls) == 3 and max(sleeps) >= 7


def test_client_error_is_not_retried_and_ban_blocks_host():
    http, calls = client([err(400)])
    with pytest.raises(data.DataError):
        http.get_json("https://x.test/a")
    assert len(calls) == 1
    http, calls = client([err(418, {"Retry-After": "300"})])
    for _ in range(2):
        with pytest.raises(data.DataError):
            http.get_json("https://x.test/a")
    assert len(calls) == 1


class Fake:
    def __init__(self, name, rows=None):
        self.name, self.rows = name, rows

    def fetch(self, *args):
        if self.rows is None:
            raise data.DataError("boom")
        return self.rows


def test_fallback_and_unclosed_candle_dropped():
    rows = wave(20)
    market = data.MarketData(config.build(), clock=lambda: rows[-1].time + 10)
    market.providers = [Fake("a"), Fake("b", rows)]
    got, source = market.candles("BTC", "USDT", "4h", 10)
    assert source == "b" and got[-1] == rows[-2] and len(got) == 10


def test_stale_data_rejected():
    rows = wave(20)
    market = data.MarketData(config.build(), clock=lambda: rows[-1].time + 10 ** 7)
    market.providers = [Fake("a", rows)]
    with pytest.raises(data.DataError):
        market.candles("BTC", "USDT", "4h", 10)


def test_resample():
    rows = [data.Candle(i * 3600, i, i + 1, i - 1, i + 0.5, 1) for i in range(8)]
    out = data.resample(rows, 14400)
    assert out[0] == data.Candle(0, 0, 4, -1, 3.5, 4) and len(out) == 2


def test_binance_parsing_and_pagination():
    page = lambda a, b: [[t * 1000, "1", "2", "0.5", "1.5", "10"] for t in range(a, b)]
    http, calls = client([page(500, 1500), page(0, 500)])
    out = data.BinanceProvider(http).fetch("BTC", "USDT", "1h", 1500)
    assert len(out) == 1500 and out[0].time == 0 and "endTime=499999" in calls[1]


def test_scanner_survives_bad_symbol(monkeypatch):
    cfg = config.build({"symbols": ["BTC", "BAD"], "min_score": 0,
                        "fundamentals": {"enabled": False}})
    scanner = Scanner(cfg)
    rows = wave(300)

    def fake(symbol, limit=None):
        if symbol == "BAD":
            raise data.DataError("no")
        return rows, "fake"

    monkeypatch.setattr(scanner, "fetch", fake)
    result = scanner.scan_once()
    assert list(result["errors"]) == ["BAD"] and [r["symbol"] for r in result["rows"]] == ["BTC"]


def test_config_validation(tmp_path):
    assert len(config.build()["symbols"]) == 20
    for bad in ({"timeframe": "2h"}, {"candles": 50}, {"symbols": []},
                {"indicators": {"ema_fast": 60}}, {"risk": {"mode": "x"}}):
        with pytest.raises(config.ConfigError):
            config.build(bad)
    path = tmp_path / "c.json"
    path.write_text('{"symbols": ["btc", "BTC"], "min_score": 70}')
    cfg = config.load(str(path))
    assert cfg["symbols"] == ["BTC"] and cfg["min_score"] == 70
