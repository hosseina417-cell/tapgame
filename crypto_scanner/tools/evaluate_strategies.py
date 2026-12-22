"""سنجش استراتژی‌های کند و رفتار قیمت پس از پامپ/دامپ (برای بازتولید EVALUATION.md).

    pip install pyarrow && python tools/evaluate_strategies.py <پوشه داده>
قالب داده مثل tools/evaluate_history.py است (پوشه‌های 1d و 4h).
تصمیم هر روز با بسته‌شدن روز قبل گرفته و از قیمت باز همان روز اجرا می‌شود.
"""
import datetime as dt
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(HERE), HERE]

from evaluate_history import SPLIT, load  # noqa: E402
from scanner import config  # noqa: E402

COST = 0.0015  # کارمزد + لغزش هر سمت
DAY = 86400


def month_start(t):
    return int(t - t % DAY)


def closes_before(series, days, t, n):
    """n قیمت بسته‌شدن روزهای قبل از t (یا None)."""
    index = days.get(t)
    if index is None or index < n:
        return None
    return [c.close for c in series[index - n:index]]


def above_sma(series, days, t, n=200):
    values = closes_before(series, days, t, n)
    return None if values is None else values[-1] > sum(values) / n


def simulate(data, index, start, end, choose, every=1):
    """choose(t) -> لیست نمادها با وزن برابر؛ هر every روز یک بار بازبینی."""
    equity = peak = 1.0
    drawdown, weights = 0.0, {}
    for n, t in enumerate(range(start, end - DAY, DAY)):
        if n % every == 0:
            picks = [s for s in choose(t) if t in index[s] and t + DAY in index[s]]
            new = {s: 1.0 / len(picks) for s in picks} if picks else {}
            turnover = sum(abs(new.get(s, 0) - weights.get(s, 0)) for s in set(new) | set(weights))
            equity *= 1 - turnover * COST
            weights = new
        growth, total = {}, 1.0 - sum(weights.values())
        for s, w in weights.items():
            i, j = index[s].get(t), index[s].get(t + DAY)
            ratio = data[s][j].open / data[s][i].open if i is not None and j is not None else 1.0
            growth[s] = w * ratio
            total += w * ratio
        equity *= total
        weights = {s: v / total for s, v in growth.items()}  # وزن‌ها با قیمت جابه‌جا می‌شوند
        peak = max(peak, equity)
        drawdown = max(drawdown, 1 - equity / peak)
    return (equity - 1) * 100, drawdown * 100


def weekly_dca(data, index, start, end, symbol="BTC"):
    units = paid = 0.0
    last = None
    for t in range(start, end, 7 * DAY):
        i = index[symbol].get(t)
        if i is not None:
            units += (1 - COST) / data[symbol][i].open
            paid += 1
            last = i
    final = data[symbol][max(index[symbol].values())].close
    return (units * final / paid - 1) * 100 if last is not None else 0.0


def pumps(folder, symbols, start, end):
    """تغییر قیمت پس از کندل ۴ ساعته با جهش یا ریزش بزرگ و حجم زیاد."""
    out = {}
    for threshold in (8, -8):
        ahead = {6: [], 42: []}
        for s in symbols:
            c = load(folder, s, "4h")
            skip = 0
            for i in range(50, len(c) - 42):
                if i < skip or not start <= c[i].time < end:
                    continue
                change = (c[i].close / c[i - 1].close - 1) * 100
                average = sum(x.volume for x in c[i - 48:i]) / 48
                if change * (1 if threshold > 0 else -1) >= abs(threshold) and average and c[i].volume >= 3 * average:
                    entry = c[i + 1].open
                    for bars in ahead:
                        ahead[bars].append((c[i + bars].close / entry - 1) * 100 - 2 * COST * 100)
                    skip = i + 6
        out[threshold] = ahead
    return out


def median(values):
    values = sorted(values)
    n = len(values)
    return (values[(n - 1) // 2] + values[n // 2]) / 2 if n else 0.0


def main(folder):
    symbols = [s for s in config.DEFAULTS["symbols"]
               if os.path.exists(os.path.join(folder, "1d", s + "USDT.parquet"))]
    data = {s: load(folder, s, "1d") for s in symbols}
    index = {s: {month_start(c.time): i for i, c in enumerate(v)} for s, v in data.items()}
    first = int(dt.datetime(2019, 1, 1, tzinfo=dt.timezone.utc).timestamp())
    last = max(index["BTC"]) + DAY
    original = symbols[:20]

    def btc_on(t):
        return above_sma(data["BTC"], index["BTC"], t)

    def trend(universe):
        return lambda t: [s for s in universe if above_sma(data[s], index[s], t)]

    def momentum(universe, top=5, look=30):
        def choose(t):
            if not btc_on(t):
                return []
            scored = []
            for s in universe:
                v = closes_before(data[s], index[s], t, look + 1)
                if v and t in index[s]:
                    scored.append((v[-1] / v[0] - 1, s))
            return [s for gain, s in sorted(scored, reverse=True)[:top] if gain > 0]
        return choose

    strategies = [
        ("BTC buy&hold", lambda t: ["BTC"], 10 ** 6),
        ("BTC above 200d average", lambda t: ["BTC"] if btc_on(t) else [], 1),
        ("20 coins above own 200d average", trend(original), 7),
        ("momentum top5 of 20, weekly", momentum(original), 7),
        ("momentum top5 of all, weekly", momentum(symbols), 7),
        ("equal weight 20, weekly", lambda t: [s for s in original if t in index[s]], 7),
    ]
    print("symbols: %d" % len(symbols))
    for period, a, b in (("2019-2023", first, SPLIT), ("2024-now", SPLIT, last)):
        print("\n== %s ==" % period)
        for name, choose, every in strategies:
            ret, dd = simulate(data, index, a, b, choose, every)
            print("%-34s return=%+9.0f%% maxDD=%3.0f%%" % (name, ret, dd))
        # ارزش نهایی در پایان همان دوره
        cut = {s: v[:index[s].get(b - DAY, len(v) - 1) + 1] for s, v in data.items() if s == "BTC"}
        idx = {"BTC": {month_start(c.time): i for i, c in enumerate(cut["BTC"])}}
        print("%-34s return=%+9.0f%% (on money paid in)" % ("BTC weekly DCA", weekly_dca(cut, idx, a, b)))

    print("\n== after a 4h move of 8%+ with 3x volume (net of costs, buy next open) ==")
    for period, a, b in (("2019-2023", first, SPLIT), ("2024-now", SPLIT, last)):
        for threshold, ahead in pumps(folder, symbols, a, b).items():
            for bars, values in ahead.items():
                if values:
                    print("%s %-4s after %2dh: n=%5d median=%+.1f%% mean=%+.1f%% up=%.0f%%" % (
                        period, "PUMP" if threshold > 0 else "DUMP", bars * 4, len(values), median(values),
                        sum(values) / len(values), 100 * sum(v > 0 for v in values) / len(values)))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
