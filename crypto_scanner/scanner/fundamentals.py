"""داده بنیادی/بازاری از CoinGecko (اختیاری).

API: https://api.coingecko.com/api/v3/coins/markets
احراز هویت: اختیاری؛ کلید Demo رایگان در COINGECKO_API_KEY (هدر x-cg-demo-api-key).
محدودیت: بدون کلید سقف پایین و مشترک بر اساس IP است؛ به همین دلیل همه ارزها در یک
درخواست گرفته و نتیجه کش می‌شود. خطا در این بخش اسکن را متوقف نمی‌کند.
"""
import logging
import time

log = logging.getLogger(__name__)
URL = "https://api.coingecko.com/api/v3/coins/markets"


class Fundamentals:
    def __init__(self, cfg, http, api_key=None):
        self.cfg, self.http, self.api_key = cfg["fundamentals"], http, api_key
        self._cache, self._stamp = {}, 0.0
        self.error = None

    def fetch(self, symbols):
        if not self.cfg["enabled"]:
            return {}
        ids = {self.cfg["coingecko_ids"][s]: s for s in symbols
               if s in self.cfg["coingecko_ids"]}
        fresh = time.time() - self._stamp < self.cfg["cache_seconds"]
        if not ids or (fresh and set(ids.values()) <= set(self._cache)):
            return self._cache
        headers = {"x-cg-demo-api-key": self.api_key} if self.api_key else {}
        try:
            rows = self.http.get_json(URL, {
                "vs_currency": "usd", "ids": ",".join(ids), "per_page": 250,
                "price_change_percentage": "7d"}, headers)
            self._cache = {ids[r["id"]]: {
                "rank": r.get("market_cap_rank"),
                "market_cap": r.get("market_cap"),
                "volume_24h": r.get("total_volume"),
                "change_7d": r.get("price_change_percentage_7d_in_currency"),
                "ath_change": r.get("ath_change_percentage"),
            } for r in rows if r.get("id") in ids}
            self._stamp, self.error = time.time(), None
        except Exception as exc:
            self.error = "داده بنیادی در دسترس نیست: %s" % exc
            log.warning(self.error)
        return self._cache


def adjust(data, side):
    """تعدیل امتیاز در بازه -10 تا +10 همراه با توضیح."""
    if not data:
        return 0, []
    d = 1 if side == "BUY" else -1
    delta, notes = 0, []
    rank = data.get("rank")
    if rank and rank <= 20:
        delta += 3
        notes.append("بنیادی: رتبه %d بازار (+3)" % rank)
    cap, vol = data.get("market_cap"), data.get("volume_24h")
    if cap and vol is not None:
        turnover = vol / cap * 100
        if turnover < 1:
            delta -= 5
            notes.append("بنیادی: نقدشوندگی ضعیف، گردش %.1f%% (-5)" % turnover)
        elif turnover > 5:
            delta += 3
            notes.append("بنیادی: نقدشوندگی خوب، گردش %.1f%% (+3)" % turnover)
    change = data.get("change_7d")
    if change is not None:
        if 0 < change * d <= 15:
            delta += 4
            notes.append("بنیادی: تغییر ۷ روزه %+.1f%% همسو (+4)" % change)
        elif change * d < -15:
            delta -= 5
            notes.append("بنیادی: تغییر ۷ روزه %+.1f%% خلاف جهت (-5)" % change)
    return max(-10, min(10, delta)), notes
