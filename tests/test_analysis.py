import unittest

import analysis


def make_candles(closes, volumes=None):
    volumes = volumes or [100.0] * len(closes)
    candles = []
    previous = closes[0]
    for index, close in enumerate(closes):
        open_price = previous
        candles.append({
            "timestamp": float(index * 86400),
            "open": float(open_price),
            "high": float(max(open_price, close) * 1.01),
            "low": float(min(open_price, close) * 0.99),
            "close": float(close),
            "volume": float(volumes[index]),
        })
        previous = close
    return candles


class IndicatorTests(unittest.TestCase):
    def test_rising_history_has_positive_trend_and_bounded_rsi(self):
        closes = [100.0 + index for index in range(120)]
        volumes = [100.0] * 119 + [250.0]
        result = analysis.analyze_technical(make_candles(closes, volumes))
        self.assertTrue(result["available"])
        self.assertEqual(result["candle_count"], 120)
        self.assertGreater(result["sma20"], result["sma50"])
        self.assertGreaterEqual(result["rsi14"], 0.0)
        self.assertLessEqual(result["rsi14"], 100.0)
        self.assertEqual(result["bias"], "strong_positive")
        self.assertIn("volume_confirms_rise", result["reasons"])
        self.assertAlmostEqual(result["volume_ratio"], 2.5)

    def test_falling_history_has_negative_bias(self):
        closes = [220.0 - index for index in range(120)]
        result = analysis.analyze_technical(make_candles(closes))
        self.assertLess(result["sma20"], result["sma50"])
        self.assertEqual(result["rsi14"], 0.0)
        self.assertEqual(result["bias"], "strong_negative")
        self.assertIn("rsi_oversold", result["warnings"])

    def test_flat_market_does_not_become_a_buy_like_bias(self):
        result = analysis.analyze_technical(make_candles([42.0] * 80))
        self.assertEqual(result["rsi14"], 50.0)
        self.assertEqual(result["bias"], "neutral")
        self.assertEqual(result["score"], 0)

    def test_invalid_candles_are_ignored_and_insufficient_history_is_safe(self):
        rows = make_candles([10.0, 11.0, 12.0])
        rows.append({"timestamp": 4, "open": 1, "high": 0, "low": 2, "close": 3, "volume": 1})
        result = analysis.analyze_technical(rows)
        self.assertEqual(result["candle_count"], 3)
        self.assertIsNone(result.get("sma20"))
        self.assertIsNone(result.get("rsi14"))
        self.assertIsNotNone(result["support"])

    def test_empty_history_returns_safe_neutral_result(self):
        result = analysis.analyze_technical([])
        self.assertFalse(result["available"])
        self.assertEqual(result["bias"], "neutral")
        self.assertEqual(result["factor_count"], 0)


class FundamentalTests(unittest.TestCase):
    def test_supply_and_liquidity_metrics(self):
        result = analysis.analyze_fundamentals({
            "market_cap_rank": 2,
            "market_cap": 10_000,
            "fully_diluted_valuation": 12_000,
            "total_volume": 600,
            "circulating_supply": 75,
            "total_supply": 100,
            "max_supply": 150,
            "price_change_percentage_7d": 3.5,
        })
        self.assertEqual(result["market_cap_rank"], 2)
        self.assertAlmostEqual(result["volume_to_market_cap_pct"], 6.0)
        self.assertEqual(result["liquidity_band"], "high")
        self.assertAlmostEqual(result["circulating_to_max_pct"], 50.0)
        self.assertAlmostEqual(result["circulating_to_total_pct"], 75.0)
        self.assertEqual(result["change_7d"], 3.5)

    def test_missing_or_invalid_values_are_not_divided(self):
        result = analysis.analyze_fundamentals({
            "market_cap": 0,
            "total_volume": 5,
            "max_supply": None,
            "circulating_supply": 10,
        })
        self.assertIsNone(result["volume_to_market_cap_pct"])
        self.assertIsNone(result["circulating_to_max_pct"])
        self.assertEqual(result["liquidity_band"], "unavailable")


if __name__ == "__main__":
    unittest.main()
