// ساخته‌شده از scanner/config.py توسط android/build.py
window.DEFAULT_CONFIG = {
 "symbols": [
  "BTC",
  "ETH",
  "SOL",
  "XRP",
  "BNB",
  "DOGE",
  "ADA",
  "TRX",
  "AVAX",
  "LINK",
  "DOT",
  "LTC",
  "BCH",
  "SHIB",
  "NEAR",
  "UNI",
  "SUI",
  "PEPE",
  "XLM",
  "APT"
 ],
 "quote": "USDT",
 "timeframe": "4h",
 "scan_interval_seconds": 300,
 "candles": 300,
 "providers": [
  "binance",
  "coinbase",
  "kraken"
 ],
 "min_score": 70,
 "max_workers": 4,
 "network": {
  "timeout": 12,
  "retries": 3,
  "backoff": 1.5
 },
 "indicators": {
  "rsi_period": 14,
  "rsi_oversold": 30,
  "rsi_overbought": 70,
  "macd_fast": 12,
  "macd_slow": 26,
  "macd_signal": 9,
  "ema_fast": 20,
  "ema_slow": 50,
  "sma_mid": 50,
  "sma_trend": 200,
  "bb_period": 20,
  "bb_std": 2.0,
  "atr_period": 14,
  "volume_period": 20
 },
 "signals": {
  "lookback_bars": 3,
  "volume_multiplier": 1.2,
  "require_volume_confirmation": false,
  "disabled_rules": [],
  "weights": {
   "ema_cross": 30,
   "macd_cross": 25,
   "rsi_exit": 25,
   "bb_reentry": 20,
   "volume": 20,
   "trend": 10,
   "momentum": 5
  }
 },
 "risk": {
  "mode": "atr",
  "atr_sl_mult": 1.5,
  "atr_tp_mult": 3.0,
  "sl_percent": 3.0,
  "tp_percent": 6.0,
  "min_rr": 1.5,
  "max_total_risk_percent": 3.0,
  "max_drift_r": 0.5,
  "capital": 1000.0,
  "risk_per_trade_percent": 1.0
 },
 "filters": {
  "higher_timeframe": {
   "enabled": true,
   "ema_period": 50,
   "penalty": 15
  },
  "btc_regime": {
   "enabled": true,
   "ema_period": 50,
   "penalty": 15
  },
  "adx": {
   "enabled": false,
   "period": 14,
   "min": 20,
   "penalty": 10
  }
 },
 "fundamentals": {
  "enabled": true,
  "cache_seconds": 600,
  "coingecko_ids": {
   "BTC": "bitcoin",
   "ETH": "ethereum",
   "SOL": "solana",
   "XRP": "ripple",
   "BNB": "binancecoin",
   "DOGE": "dogecoin",
   "ADA": "cardano",
   "TRX": "tron",
   "AVAX": "avalanche-2",
   "LINK": "chainlink",
   "DOT": "polkadot",
   "LTC": "litecoin",
   "BCH": "bitcoin-cash",
   "SHIB": "shiba-inu",
   "NEAR": "near",
   "UNI": "uniswap",
   "SUI": "sui",
   "PEPE": "pepe",
   "XLM": "stellar",
   "APT": "aptos"
  }
 },
 "backtest": {
  "bars": 1500,
  "fee_percent": 0.1,
  "slippage_percent": 0.05,
  "allow_short": false,
  "exit_on_opposite": true,
  "max_holding_bars": 60
 },
 "alerts": {
  "telegram": false,
  "email": false
 },
 "output": {
  "directory": "results",
  "csv": true,
  "json": true
 }
};
