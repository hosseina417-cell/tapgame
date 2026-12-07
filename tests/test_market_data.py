import unittest
from unittest.mock import patch

import market_data


class NormalizationTests(unittest.TestCase):
    def test_coingecko_market_normalization(self):
        row = {
            "name": "Bitcoin",
            "symbol": "btc",
            "current_price": 68000.25,
            "market_cap": 1_300_000_000_000,
            "fully_diluted_valuation": 1_400_000_000_000,
            "total_volume": 25_000_000_000,
            "market_cap_rank": 1,
            "circulating_supply": 19_000_000,
            "total_supply": 19_000_000,
            "max_supply": 21_000_000,
            "price_change_percentage_24h": -1.2,
            "price_change_percentage_7d": None,
            "price_change_percentage_7d_in_currency": 4.5,
            "price_change_percentage_30d": None,
        }
        result = market_data.normalize_coingecko_market(row)
        self.assertEqual(result["symbol"], "BTC")
        self.assertEqual(result["market_cap_rank"], 1)
        self.assertEqual(result["current_price"], 68000.25)
        self.assertIsNone(result["price_change_percentage_30d"])

    def test_market_requires_a_finite_positive_price(self):
        with self.assertRaises(market_data.MarketDataError):
            market_data.normalize_coingecko_market({"current_price": float("nan")})
        with self.assertRaises(market_data.MarketDataError):
            market_data.normalize_binance_ticker({"lastPrice": "0"}, "BTC")

    def test_binance_candle_normalization_and_sorting(self):
        rows = [
            [86400000, "11", "13", "10", "12", "200"],
            [0, "10", "12", "9", "11", "100"],
            [172800000, "12", "10", "11", "12", "100"],  # impossible high
        ]
        result = market_data.normalize_binance_klines(rows)
        self.assertEqual(len(result), 2)
        self.assertEqual(result[0]["timestamp"], 0.0)
        self.assertEqual(result[1]["close"], 12.0)

    def test_coingecko_ohlc_has_no_invented_volume(self):
        result = market_data.normalize_coingecko_ohlc([
            [1000, 10, 13, 9, 12],
            [2000, 12, 14, 11, 13],
        ])
        self.assertEqual(len(result), 2)
        self.assertEqual(result[0]["volume"], 0.0)

    def test_empty_candle_payload_fails_cleanly(self):
        with self.assertRaises(market_data.MarketDataError):
            market_data.normalize_binance_klines([])

    def test_fetch_uses_binance_fallback_without_fundamental_fields(self):
        summary = market_data.normalize_binance_ticker({
            "lastPrice": "100",
            "priceChangePercent": "2.5",
            "quoteVolume": "5000",
            "highPrice": "105",
            "lowPrice": "95",
        }, "BTC")
        candles = [{
            "timestamp": 1.0, "open": 98.0, "high": 102.0,
            "low": 97.0, "close": 100.0, "volume": 10.0,
        }]
        with (
            patch.object(market_data, "_fetch_coingecko_market", side_effect=market_data.MarketDataError("offline")),
            patch.object(market_data, "_fetch_binance_ticker", return_value=summary),
            patch.object(market_data, "_fetch_binance_klines", return_value=candles),
        ):
            result = market_data.fetch_asset("bitcoin", "BTC")
        self.assertEqual(result["market_source"], "Binance 24h ticker")
        self.assertEqual(result["candle_source"], "Binance Spot")
        self.assertIsNone(result["summary"]["market_cap"])
        self.assertEqual(result["summary"]["current_price"], 100.0)


if __name__ == "__main__":
    unittest.main()
