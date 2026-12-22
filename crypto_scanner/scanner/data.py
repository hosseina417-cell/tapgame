"""دریافت داده بازار از APIهای عمومی (بدون کلید API).

منابع و محدودیت‌های نرخ (در صورت تغییر به مستندات رسمی مراجعه کنید):

* Binance  https://data-api.binance.vision/api/v3/klines
  احراز هویت: ندارد. سقف وزن ۶۰۰۰ در دقیقه برای هر IP؛ هر درخواست klines وزن ۲.
  حداکثر ۱۰۰۰ کندل در هر درخواست. 429 یعنی کاهش سرعت، 418 یعنی مسدودی IP.
  دسترسی به Binance در بعضی کشورها/شبکه‌ها محدود است.
* Coinbase Exchange  https://api.exchange.coinbase.com/products/{BASE}-USD/candles
  احراز هویت: ندارد. حدود ۱۰ درخواست در ثانیه برای هر IP، حداکثر ۳۰۰ کندل.
  تایم‌فریم ۴ ساعته ندارد و از کندل ۱ ساعته ساخته می‌شود.
* Kraken  https://api.kraken.com/0/public/OHLC
  احراز هویت: ندارد. حدود ۱ درخواست در ثانیه. حداکثر ۷۲۰ کندل آخر.

برنامه منابع را به ترتیب پیکربندی امتحان می‌کند. کندلِ هنوز بسته‌نشده حذف می‌شود
تا سیگنال‌ها بعدا «دوباره‌نقاشی» (repaint) نشوند.
"""
import json
import logging
import random
import ssl
import threading
import time
from collections import namedtuple
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen

from .config import TIMEFRAMES

log = logging.getLogger(__name__)

Candle = namedtuple("Candle", "time open high low close volume")  # time = زمان باز شدن (ثانیه)


class DataError(Exception):
    pass


def _ssl_context():
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


class HttpClient:
    """GET JSON با تلاش مجدد، عقب‌نشینی نمایی، رعایت Retry-After و فاصله بین درخواست‌ها."""

    MIN_GAP = {"api.kraken.com": 1.1, "api.exchange.coinbase.com": 0.15,
               "api.coingecko.com": 2.5}

    def __init__(self, timeout=12, retries=3, backoff=1.5, opener=urlopen, sleep=time.sleep):
        self.timeout, self.retries, self.backoff = timeout, retries, backoff
        self._open, self._sleep = opener, sleep
        self._ctx = _ssl_context()
        self._lock = threading.Lock()
        self._next_slot = {}
        self._blocked_until = {}

    def _throttle(self, host):
        if time.time() < self._blocked_until.get(host, 0):
            raise DataError("%s به دلیل محدودیت نرخ موقتا کنار گذاشته شده" % host)
        with self._lock:
            now = time.time()
            slot = max(now, self._next_slot.get(host, 0))
            self._next_slot[host] = slot + self.MIN_GAP.get(host, 0.06)
        if slot > now:
            self._sleep(slot - now)

    def get_json(self, url, params=None, headers=None):
        if params:
            url = url + "?" + urlencode(params)
        host = urlparse(url).netloc
        head = {"User-Agent": "crypto-scanner/1.0", "Accept": "application/json"}
        head.update(headers or {})
        last = None
        for attempt in range(self.retries):
            self._throttle(host)
            wait = self.backoff ** attempt + random.random() * 0.3
            try:
                with self._open(Request(url, headers=head), timeout=self.timeout,
                                context=self._ctx) as resp:
                    return json.loads(resp.read().decode("utf-8"))
            except HTTPError as exc:
                last = "HTTP %s" % exc.code
                retry_after = _retry_after(exc)
                if exc.code == 418 or (exc.code == 429 and retry_after > 30):
                    self._blocked_until[host] = time.time() + max(retry_after, 120)
                    break
                if exc.code == 429:
                    wait = max(wait, retry_after)
                elif exc.code < 500:
                    break  # خطای دائمی (نماد ناموجود، مسدودی منطقه‌ای و ...)
            except (URLError, OSError, ValueError) as exc:
                last = str(getattr(exc, "reason", exc))
            if attempt + 1 < self.retries:
                log.debug("تلاش مجدد %s بعد از %.1fs (%s)", host, wait, last)
                self._sleep(wait)
        raise DataError("%s: %s" % (host, last))


def _retry_after(exc):
    try:
        return float(exc.headers.get("Retry-After", 0))
    except (AttributeError, TypeError, ValueError):
        return 0.0


class BinanceProvider:
    name = "binance"
    HOSTS = ("https://data-api.binance.vision", "https://api.binance.com")

    def __init__(self, http):
        self.http = http

    def fetch(self, base, quote, timeframe, limit):
        symbol = base + quote
        last = None
        for host in self.HOSTS:
            try:
                return self._paged(host, symbol, timeframe, limit)
            except DataError as exc:
                last = exc
        raise last

    def _paged(self, host, symbol, timeframe, limit):
        rows, end = [], None
        while len(rows) < limit:
            params = {"symbol": symbol, "interval": timeframe,
                      "limit": min(1000, limit - len(rows))}
            if end:
                params["endTime"] = end
            batch = self.http.get_json(host + "/api/v3/klines", params)
            if not batch:
                break
            rows = batch + rows
            end = batch[0][0] - 1
            if len(batch) < params["limit"]:
                break
        return [Candle(r[0] // 1000, float(r[1]), float(r[2]), float(r[3]),
                       float(r[4]), float(r[5])) for r in rows]


class CoinbaseProvider:
    name = "coinbase"
    URL = "https://api.exchange.coinbase.com/products/%s-USD/candles"

    def __init__(self, http):
        self.http = http

    def fetch(self, base, quote, timeframe, limit):
        if quote not in ("USD", "USDT", "USDC"):
            raise DataError("coinbase: فقط بازار دلاری")
        step = TIMEFRAMES[timeframe]
        source_step = 3600 if timeframe == "4h" else step
        needed = limit * (step // source_step)
        end = int(time.time())
        rows = {}
        while len(rows) < needed:
            start = end - source_step * 300
            batch = self.http.get_json(self.URL % base, {
                "granularity": source_step,
                "start": datetime.fromtimestamp(start, timezone.utc).isoformat(),
                "end": datetime.fromtimestamp(end, timezone.utc).isoformat()})
            if not isinstance(batch, list) or not batch:
                break
            for t, low, high, open_, close, volume in batch:
                rows[t] = Candle(t, float(open_), float(high), float(low), float(close),
                                 float(volume))
            end = start
        candles = [rows[t] for t in sorted(rows)]
        if source_step != step:
            candles = resample(candles, step)
        return candles[-limit:]


class KrakenProvider:
    name = "kraken"
    URL = "https://api.kraken.com/0/public/OHLC"
    ALIASES = {"BTC": "XBT", "DOGE": "XDG"}

    def __init__(self, http):
        self.http = http

    def fetch(self, base, quote, timeframe, limit):
        if quote not in ("USD", "USDT", "USDC"):
            raise DataError("kraken: فقط بازار دلاری")
        payload = self.http.get_json(self.URL, {
            "pair": self.ALIASES.get(base, base) + "USD",
            "interval": TIMEFRAMES[timeframe] // 60})
        if payload.get("error"):
            raise DataError("kraken: %s" % ", ".join(payload["error"]))
        rows = next(v for k, v in payload["result"].items() if k != "last")
        return [Candle(int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4]),
                       float(r[6])) for r in rows][-limit:]


def resample(candles, step):
    """ادغام کندل‌های کوچک‌تر در کندل‌های بزرگ‌تر (بر اساس مرز زمانی UTC)."""
    out = []
    for c in candles:
        bucket = c.time - c.time % step
        if out and out[-1].time == bucket:
            p = out[-1]
            out[-1] = Candle(bucket, p.open, max(p.high, c.high), min(p.low, c.low),
                             c.close, p.volume + c.volume)
        else:
            out.append(Candle(bucket, c.open, c.high, c.low, c.close, c.volume))
    return out


class MarketData:
    """دریافت کندل‌ها با جایگزینی خودکار منبع."""

    def __init__(self, cfg, http=None, clock=time.time):
        net = cfg["network"]
        self.http = http or HttpClient(net["timeout"], net["retries"], net["backoff"])
        self.clock = clock
        classes = {p.name: p for p in (BinanceProvider, CoinbaseProvider, KrakenProvider)}
        self.providers = [classes[name](self.http) for name in cfg["providers"]]
        self.forming = {}  # (نماد، تایم‌فریم) -> کندل در حال تشکیل (فقط برای قیمت لحظه‌ای)

    def candles(self, base, quote, timeframe, limit):
        """برمی‌گرداند (کندل‌های بسته‌شده، نام منبع)."""
        step = TIMEFRAMES[timeframe]
        errors = []
        for provider in self.providers:
            try:
                raw = provider.fetch(base, quote, timeframe, limit + 1)
                now = self.clock()
                closed = [c for c in raw if c.time + step <= now and c.close > 0][-limit:]
                if not closed:
                    raise DataError("داده‌ای برنگشت")
                if now - closed[-1].time > 3 * step:
                    raise DataError("داده قدیمی است (نماد متوقف شده؟)")
                live = [c for c in raw if c.time + step > now]
                if live:
                    self.forming[(base, timeframe)] = live[-1]
                else:
                    self.forming.pop((base, timeframe), None)
                return closed, provider.name
            except Exception as exc:  # یک منبع خراب نباید اسکن را متوقف کند
                errors.append("%s: %s" % (provider.name, exc))
                log.debug("%s از %s: %s", base, provider.name, exc)
        raise DataError("؛ ".join(errors))
