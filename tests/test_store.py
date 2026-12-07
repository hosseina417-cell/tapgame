import json
import os
import tempfile
import unittest
from unittest.mock import patch

import store


class CacheTests(unittest.TestCase):
    def test_cache_roundtrip_and_atomic_file(self):
        with tempfile.TemporaryDirectory() as folder:
            payload = {
                "symbol": "BTC",
                "summary": {"current_price": 1.0},
                "candles": [{"timestamp": 1}],
            }
            with patch.object(store, "data_dir", return_value=folder):
                store.save_cache("bitcoin", payload)
                self.assertEqual(store.load_cache("bitcoin"), payload)
                self.assertTrue(os.path.isfile(os.path.join(folder, "market_bitcoin.json")))

    def test_invalid_cache_is_ignored(self):
        with tempfile.TemporaryDirectory() as folder:
            with patch.object(store, "data_dir", return_value=folder):
                with open(os.path.join(folder, "market_ethereum.json"), "w", encoding="utf-8") as handle:
                    json.dump({"summary": [], "candles": "invalid"}, handle)
                self.assertIsNone(store.load_cache("ethereum"))

    def test_unsafe_coin_id_is_rejected(self):
        with self.assertRaises(ValueError):
            store._cache_path("../bitcoin")


if __name__ == "__main__":
    unittest.main()
