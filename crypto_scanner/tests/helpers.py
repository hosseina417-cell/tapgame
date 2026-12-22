import math
import random

from scanner.data import Candle


def candles(closes, volume=100.0, step=14400, start=0):
    out, prev = [], closes[0]
    for i, c in enumerate(closes):
        out.append(Candle(start + i * step, prev, max(prev, c) + 1, min(prev, c) - 1, c, volume))
        prev = c
    return out


def wave(n=900, seed=1):
    rnd = random.Random(seed)
    closes, level = [], 100.0
    for i in range(n):
        level += rnd.gauss(0, 1.2)
        closes.append(max(5.0, level + 8 * math.sin(i / 17.0)))
    return [c._replace(volume=rnd.uniform(50, 250)) for c in candles(closes)]
