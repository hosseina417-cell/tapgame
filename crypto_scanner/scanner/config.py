"""پیکربندی: مقادیر پیش‌فرض، بارگذاری از فایل JSON و اعتبارسنجی."""
import copy
import json
import logging
import os

log = logging.getLogger(__name__)

TIMEFRAMES = {"15m": 900, "1h": 3600, "4h": 14400, "1d": 86400}
PROVIDERS = ("binance", "coinbase", "kraken")

DEFAULTS = {
    "symbols": [
        "BTC", "ETH", "SOL", "XRP", "BNB", "DOGE", "ADA", "TRX", "AVAX", "LINK",
        "DOT", "LTC", "BCH", "SHIB", "NEAR", "UNI", "SUI", "PEPE", "XLM", "APT",
        "ZEC", "ENA", "WLD", "QNT", "TAO", "STRK", "AAVE", "ONDO", "HBAR", "FET",
        "INJ", "ARB", "ZRO", "FIL", "TIA", "ICP", "DASH", "ALGO", "OP", "POL",
        "SAND", "SEI", "RAY", "RENDER", "ETHFI", "PYTH", "CAKE", "VIRTUAL", "CRV", "RUNE",
        "PENDLE", "ATOM", "LDO", "ETC", "EIGEN", "BONK", "STX", "AR", "NMR", "CFX",
        "CELO", "JTO", "WIF", "APE", "GALA", "FLOKI", "COMP", "PENGU", "PUMP", "TRUMP",
    ],
    "quote": "USDT",
    "timeframe": "4h",
    "scan_interval_seconds": 300,
    "candles": 300,
    "providers": ["binance", "coinbase", "kraken"],
    "min_score": 70,
    "max_workers": 4,
    "network": {"timeout": 12, "retries": 3, "backoff": 1.5},
    "indicators": {
        "rsi_period": 14, "rsi_oversold": 30, "rsi_overbought": 70,
        "macd_fast": 12, "macd_slow": 26, "macd_signal": 9,
        "ema_fast": 20, "ema_slow": 50,
        "sma_mid": 50, "sma_trend": 200,
        "bb_period": 20, "bb_std": 2.0,
        "atr_period": 14, "volume_period": 20,
    },
    "signals": {
        "lookback_bars": 3,
        "volume_multiplier": 1.2,
        "require_volume_confirmation": False,
        "disabled_rules": [],
        "weights": {
            "ema_cross": 30, "macd_cross": 25, "rsi_exit": 25, "bb_reentry": 20,
            "volume": 20, "trend": 10, "momentum": 5,
        },
    },
    "risk": {
        "mode": "atr",               # atr | percent
        "atr_sl_mult": 1.5, "atr_tp_mult": 3.0,
        "sl_percent": 3.0, "tp_percent": 6.0,
        "min_rr": 1.5,
        "max_total_risk_percent": 3.0,
        "max_drift_r": 0.5,
        "capital": 1000.0, "risk_per_trade_percent": 1.0,
    },
    "filters": {
        # penalty=100 یعنی حذف کامل سیگنال خلاف جهت
        "higher_timeframe": {"enabled": True, "ema_period": 50, "penalty": 15},
        "btc_regime": {"enabled": True, "ema_period": 50, "penalty": 15},
        "adx": {"enabled": False, "period": 14, "min": 20, "penalty": 10},
    },
    "pump": {  # هشدار جهش/ریزش ناگهانی (فقط هشدار، نه سیگنال خرید)
        "enabled": True, "timeframe": "15m", "window": 4,
        "min_change_percent": 5.0, "volume_multiplier": 3.0, "cooldown_hours": 4,
    },
    "assistant": {"monthly_loss_limit_percent": 6.0},
    "fundamentals": {
        "enabled": True,
        "cache_seconds": 600,
        "coingecko_ids": {
            "BTC": "bitcoin", "ETH": "ethereum", "SOL": "solana", "XRP": "ripple",
            "BNB": "binancecoin", "DOGE": "dogecoin", "ADA": "cardano", "TRX": "tron",
            "AVAX": "avalanche-2", "LINK": "chainlink", "DOT": "polkadot",
            "LTC": "litecoin", "BCH": "bitcoin-cash", "SHIB": "shiba-inu",
            "NEAR": "near", "UNI": "uniswap", "SUI": "sui", "PEPE": "pepe",
            "XLM": "stellar", "APT": "aptos",
            "ZEC": "zcash", "ENA": "ethena", "WLD": "worldcoin-wld", "QNT": "quant-network",
            "TAO": "bittensor", "STRK": "starknet", "AAVE": "aave", "ONDO": "ondo-finance",
            "HBAR": "hedera-hashgraph", "FET": "fetch-ai", "INJ": "injective-protocol", "ARB": "arbitrum",
            "ZRO": "layerzero", "FIL": "filecoin", "TIA": "celestia", "ICP": "internet-computer",
            "DASH": "dash", "ALGO": "algorand", "OP": "optimism", "POL": "polygon-ecosystem-token",
            "SAND": "the-sandbox", "SEI": "sei-network", "RAY": "raydium", "RENDER": "render-token",
            "ETHFI": "ether-fi", "PYTH": "pyth-network", "CAKE": "pancakeswap-token", "VIRTUAL": "virtual-protocol",
            "CRV": "curve-dao-token", "RUNE": "thorchain", "PENDLE": "pendle", "ATOM": "cosmos",
            "LDO": "lido-dao", "ETC": "ethereum-classic", "EIGEN": "eigenlayer", "BONK": "bonk",
            "STX": "blockstack", "AR": "arweave", "NMR": "numeraire", "CFX": "conflux-token",
            "CELO": "celo", "JTO": "jito-governance-token", "WIF": "dogwifcoin", "APE": "apecoin",
            "GALA": "gala", "FLOKI": "floki", "COMP": "compound-governance-token", "PENGU": "pudgy-penguins",
            "PUMP": "pump-fun", "TRUMP": "official-trump",
        },
    },
    "backtest": {
        "bars": 1500, "fee_percent": 0.1, "slippage_percent": 0.05,
        "allow_short": False, "exit_on_opposite": True, "max_holding_bars": 60,
    },
    "alerts": {"telegram": False, "email": False},
    "output": {"directory": "results", "csv": True, "json": True},
}


class ConfigError(ValueError):
    pass


def _merge(base, extra, path=""):
    for key, value in extra.items():
        if key.startswith("_"):
            continue
        if key not in base:
            if path not in ("fundamentals.coingecko_ids.",):
                log.warning("کلید ناشناخته در پیکربندی نادیده گرفته شد: %s%s", path, key)
                continue
        if isinstance(base.get(key), dict):
            if not isinstance(value, dict):
                raise ConfigError("%s%s باید یک شیء باشد" % (path, key))
            _merge(base[key], value, path + key + ".")
        else:
            base[key] = value
    return base


def build(overrides=None):
    cfg = _merge(copy.deepcopy(DEFAULTS), overrides or {})
    validate(cfg)
    return cfg


def load(path=None):
    if not path or not os.path.exists(path):
        return build()
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as exc:
        raise ConfigError("فایل پیکربندی خوانده نشد (%s): %s" % (path, exc))
    return build(data)


def save(cfg, path):
    validate(cfg)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(cfg, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def _require(condition, message):
    if not condition:
        raise ConfigError(message)


def validate(cfg):
    symbols = [str(s).strip().upper() for s in cfg["symbols"] if str(s).strip()]
    _require(symbols, "لیست ارزها خالی است")
    _require(all(s.isalnum() for s in symbols), "نماد ارز فقط حروف و عدد باشد")
    cfg["symbols"] = list(dict.fromkeys(symbols))
    cfg["quote"] = str(cfg["quote"]).upper()
    _require(cfg["timeframe"] in TIMEFRAMES, "تایم‌فریم باید یکی از %s باشد" % ", ".join(TIMEFRAMES))
    _require(cfg["scan_interval_seconds"] >= 30, "فاصله اسکن حداقل ۳۰ ثانیه است")
    _require(cfg["providers"] and all(p in PROVIDERS for p in cfg["providers"]),
             "منبع داده نامعتبر است")
    _require(0 <= cfg["min_score"] <= 100, "آستانه امتیاز باید بین ۰ تا ۱۰۰ باشد")
    for name, item in cfg["filters"].items():
        _require(item["penalty"] >= 0, "filters.%s.penalty منفی نباشد" % name)
        period = item.get("ema_period", item.get("period"))
        _require(isinstance(period, int) and 2 <= period <= 200, "دوره فیلتر %s بین ۲ تا ۲۰۰" % name)
    _require(all(r in ("ema_cross", "macd_cross", "rsi_exit", "bb_reentry")
                 for r in cfg["signals"]["disabled_rules"]), "disabled_rules نامعتبر")
    pump = cfg["pump"]
    _require(pump["timeframe"] in TIMEFRAMES, "pump.timeframe نامعتبر")
    _require(isinstance(pump["window"], int) and 1 <= pump["window"] <= 48, "pump.window بین ۱ تا ۴۸")
    for key in ("min_change_percent", "volume_multiplier", "cooldown_hours"):
        _require(pump[key] > 0, "pump.%s باید مثبت باشد" % key)
    _require(cfg["assistant"]["monthly_loss_limit_percent"] > 0, "حد ضرر ماهانه باید مثبت باشد")
    ind = cfg["indicators"]
    for key, value in ind.items():
        if key in ("rsi_oversold", "rsi_overbought", "bb_std"):
            _require(value > 0, "%s باید مثبت باشد" % key)
        else:
            _require(isinstance(value, int) and value >= 2, "%s باید عدد صحیح >= 2 باشد" % key)
    _require(ind["macd_fast"] < ind["macd_slow"], "macd_fast باید کوچک‌تر از macd_slow باشد")
    _require(ind["ema_fast"] < ind["ema_slow"], "ema_fast باید کوچک‌تر از ema_slow باشد")
    _require(ind["rsi_oversold"] < ind["rsi_overbought"] < 100, "حدود RSI نامعتبر است")
    longest = max(ind["sma_trend"], ind["ema_slow"], ind["macd_slow"] + ind["macd_signal"])
    _require(cfg["candles"] >= longest + 10, "candles باید حداقل %d باشد" % (longest + 10))
    _require(cfg["candles"] <= 700, "candles حداکثر ۷۰۰ است")
    risk = cfg["risk"]
    _require(risk["mode"] in ("atr", "percent"), "risk.mode باید atr یا percent باشد")
    for key in ("atr_sl_mult", "atr_tp_mult", "sl_percent", "tp_percent", "capital",
                "risk_per_trade_percent", "max_total_risk_percent", "max_drift_r"):
        _require(risk[key] > 0, "risk.%s باید مثبت باشد" % key)
    _require(risk["sl_percent"] < 100 and risk["tp_percent"] < 100, "درصد حد ضرر/سود باید کمتر از ۱۰۰ باشد")
    _require(cfg["signals"]["lookback_bars"] >= 1, "lookback_bars حداقل ۱ است")
    _require(100 <= cfg["backtest"]["bars"] <= 5000, "backtest.bars بین ۱۰۰ تا ۵۰۰۰")
