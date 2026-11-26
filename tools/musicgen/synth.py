"""
synth.py — یک کتابخانهٔ سینتز سادهٔ ولی نسبتاً باکیفیت برای ساخت موسیقی بی‌کلام.

همه‌چیز با numpy/scipy نوشته شده و بدون هیچ سمپل آماده کار می‌کند:
سازها به‌صورت «افکت‌های عددی» ساخته می‌شوند (سوپر‌ساو، پیانو الکتریک،
گیتار Karplus-Strong، پد، بیس، فلوت، زنگ و درام‌های سنتزی).
"""

from __future__ import annotations

import numpy as np
from scipy import signal

SR = 44100


# ---------------------------------------------------------------- pitch utils
_NOTE_BASE = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


def note_to_midi(name: str) -> int:
    """'A4' -> 69 , 'C#3' -> 49 , 'Bb5' -> 82"""
    name = name.strip()
    letter = name[0].upper()
    i = 1
    semis = _NOTE_BASE[letter]
    while i < len(name) and name[i] in "#b":
        semis += 1 if name[i] == "#" else -1
        i += 1
    octave = int(name[i:])
    return 12 * (octave + 1) + semis


def hz(midi: float) -> float:
    return 440.0 * 2.0 ** ((midi - 69.0) / 12.0)


def nhz(name: str) -> float:
    return hz(note_to_midi(name))


# ------------------------------------------------------------------ envelopes
def env_adsr(n: int, a=0.01, d=0.1, s=0.7, r=0.15, sr=SR) -> np.ndarray:
    a_n = max(1, int(a * sr))
    d_n = max(1, int(d * sr))
    r_n = max(1, int(r * sr))
    a_n = min(a_n, n)
    d_n = min(d_n, max(1, n - a_n))
    r_n = min(r_n, max(1, n - a_n - d_n))
    sus_n = max(0, n - a_n - d_n - r_n)
    e = np.concatenate([
        np.linspace(0.0, 1.0, a_n, endpoint=False),
        np.linspace(1.0, s, d_n, endpoint=False),
        np.full(sus_n, s),
        np.linspace(s, 0.0, r_n, endpoint=False),
    ])
    if len(e) < n:
        e = np.pad(e, (0, n - len(e)))
    return e[:n].astype(np.float32)


def env_pluck(n: int, tau=0.35, attack=0.004, sr=SR) -> np.ndarray:
    t = np.arange(n) / sr
    e = np.exp(-t / max(tau, 1e-3))
    a_n = max(2, int(attack * sr))
    e[:a_n] *= np.linspace(0.0, 1.0, a_n)
    return e.astype(np.float32)


# ------------------------------------------------------------ oscillators
def _polyblep_saw(f: float, n: int, phase0: float = 0.0) -> np.ndarray:
    dt = f / SR
    ph = (phase0 + np.arange(n) * dt) % 1.0
    y = 2.0 * ph - 1.0
    # correction near wrap-around
    m = ph < dt
    if np.any(m):
        t = ph[m] / dt
        y[m] -= (t + t - t * t - 1.0)
    m2 = ph > 1.0 - dt
    if np.any(m2):
        t2 = (ph[m2] - 1.0) / dt
        y[m2] -= (t2 * t2 + t2 + t2 + 1.0)
    return y.astype(np.float32)


def _polyblep_square(f: float, n: int, phase0: float = 0.0) -> np.ndarray:
    s1 = _polyblep_saw(f, n, phase0)
    s2 = _polyblep_saw(f, n, (phase0 + 0.5) % 1.0)
    return (0.5 * (s1 - s2)).astype(np.float32)


def _sine(f: float, n: int, phase0: float = 0.0) -> np.ndarray:
    t = np.arange(n) / SR
    return np.sin(2 * np.pi * f * t + phase0).astype(np.float32)


def lowpass(x: np.ndarray, cutoff: float, order: int = 2) -> np.ndarray:
    cutoff = float(np.clip(cutoff, 30.0, SR * 0.45))
    sos = signal.butter(order, cutoff / (SR / 2), btype="low", output="sos")
    return signal.sosfilt(sos, x).astype(np.float32)


def highpass(x: np.ndarray, cutoff: float, order: int = 2) -> np.ndarray:
    cutoff = float(np.clip(cutoff, 20.0, SR * 0.45))
    sos = signal.butter(order, cutoff / (SR / 2), btype="high", output="sos")
    return signal.sosfilt(sos, x).astype(np.float32)


def bandpass(x: np.ndarray, lo: float, hi: float, order: int = 2) -> np.ndarray:
    lo = float(np.clip(lo, 20, SR * 0.4))
    hi = float(np.clip(hi, lo * 1.2, SR * 0.45))
    sos = signal.butter(order, [lo / (SR / 2), hi / (SR / 2)], btype="band", output="sos")
    return signal.sosfilt(sos, x).astype(np.float32)


# ------------------------------------------------------------- instruments
def supersaw(f: float, dur: float, voice=7, detune=0.11, cutoff=6000.0, bright=1.0) -> np.ndarray:
    n = int(dur * SR)
    rng = np.random.default_rng(int(f) % 9973)
    out = np.zeros(n, dtype=np.float32)
    for i in range(voice):
        spread = (i / max(1, voice - 1) - 0.5) * 2.0
        cents = spread * detune * 100.0
        fi = f * 2.0 ** (cents / 1200.0)
        if fi > SR * 0.45:
            continue
        out += _polyblep_saw(fi, n, rng.random()) * (1.0 - 0.25 * abs(spread))
    out /= max(1.0, voice * 0.55)
    out = lowpass(out, cutoff * (0.7 + 0.5 * bright), order=2)
    return out


def pad(f: float, dur: float, cutoff=1800.0, voice=6) -> np.ndarray:
    n = int(dur * SR)
    x = supersaw(f, dur, voice=voice, detune=0.18, cutoff=cutoff, bright=0.5)
    x *= env_adsr(n, a=min(1.2, dur * 0.25), d=0.4, s=0.85, r=min(1.5, dur * 0.4))
    return x


def electric_piano(f: float, dur: float, vel=0.8) -> np.ndarray:
    n = int(dur * SR)
    t = np.arange(n) / SR
    out = np.zeros(n, dtype=np.float32)
    # inharmonic partials of a tine EP
    partials = [(1.0, 1.0, 1.6), (2.0, 0.42, 0.9), (3.0, 0.16, 0.55),
                (4.02, 0.09, 0.4), (6.1, 0.04, 0.25)]
    for mult, amp, tau in partials:
        fi = f * mult
        if fi > SR * 0.45:
            continue
        out += amp * np.sin(2 * np.pi * fi * t + mult * 0.7) * np.exp(-t / (tau * (1.2 - 0.4 * vel)))
    # small bark attack
    bark = bandpass(np.random.default_rng(3).standard_normal(n).astype(np.float32), f * 2, f * 7) * 0.03
    out += bark * np.exp(-t / 0.05)
    out *= env_pluck(n, tau=2.2, attack=0.003)
    return 0.55 * vel * out


def pluck_guitar(f: float, dur: float, damping=0.992, vel=0.8) -> np.ndarray:
    """Karplus-Strong با اجرای بلوکی (سریع با numpy)."""
    n = int(dur * SR)
    period = max(2, int(SR / f))
    rng = np.random.default_rng(int(f * 7) % 99991)
    buf = rng.uniform(-1.0, 1.0, period).astype(np.float32)
    # نرم‌سازی اولیه برای صدای گوشتی‌تر
    buf = 0.5 * (buf + np.roll(buf, 1))
    out = np.zeros(n, dtype=np.float32)
    g = damping if damping < 1 else 0.995
    pos = 0
    while pos < n:
        blk = min(period, n - pos)
        out[pos:pos + blk] = buf[:blk]
        # فیلتر پایین‌گذر میانگین متحرک + افت دامنه
        buf = g * 0.5 * (buf + np.roll(buf, 1))
        pos += blk
    out *= env_pluck(n, tau=max(0.4, 3.0 / (f / 110.0 + 1.0)), attack=0.002)
    return 0.7 * vel * out


def bass(f: float, dur: float, drive=1.0, cutoff=900.0) -> np.ndarray:
    n = int(dur * SR)
    s = 0.75 * _sine(f, n) + 0.45 * lowpass(_polyblep_saw(f, n), cutoff, order=2)
    s += 0.25 * _sine(f * 2, n)
    s = lowpass(s, cutoff * 1.3, order=2)
    if drive > 1.0:
        s = np.tanh(s * drive) / np.tanh(drive)
    s *= env_adsr(n, a=0.008, d=0.18, s=0.75, r=min(0.12, dur * 0.3))
    return 0.6 * s


def sub_bass(f: float, dur: float) -> np.ndarray:
    n = int(dur * SR)
    return (0.8 * _sine(f, n) * env_adsr(n, a=0.01, d=0.2, s=0.9, r=0.06)).astype(np.float32)


def lead(f: float, dur: float, cutoff=4200.0, vib=0.005) -> np.ndarray:
    n = int(dur * SR)
    t = np.arange(n) / SR
    mod = 1.0 + vib * np.sin(2 * np.pi * 5.2 * t) * np.minimum(1.0, t / 0.25)
    ph = np.cumsum(mod) * f / SR
    sq = 2.0 * (ph % 1.0) - 1.0
    sq = lowpass(sq, cutoff, order=2)
    s = 0.55 * sq + 0.45 * _sine(f, n) + 0.2 * _sine(f * 2, n)
    s *= env_adsr(n, a=0.012, d=0.12, s=0.8, r=min(0.2, dur * 0.3))
    return 0.45 * s.astype(np.float32)


def flute(f: float, dur: float) -> np.ndarray:
    n = int(dur * SR)
    t = np.arange(n) / SR
    vib = 1.0 + 0.004 * np.sin(2 * np.pi * 5.0 * t)
    s = np.sin(2 * np.pi * np.cumsum(vib) * f / SR)
    s += 0.22 * np.sin(2 * np.pi * np.cumsum(vib) * f * 2 / SR)
    s += 0.06 * np.sin(2 * np.pi * np.cumsum(vib) * f * 3 / SR)
    rng = np.random.default_rng(int(f) % 977)
    breath = bandpass(rng.standard_normal(n).astype(np.float32), max(400, f), f * 6) * 0.06
    s = s + breath
    s *= env_adsr(n, a=0.05, d=0.15, s=0.8, r=min(0.25, dur * 0.4))
    return 0.35 * s.astype(np.float32)


def bell(f: float, dur: float, vel=0.8) -> np.ndarray:
    n = int(dur * SR)
    t = np.arange(n) / SR
    out = np.zeros(n, dtype=np.float32)
    for k, (mult, amp, tau) in enumerate([(1.0, 1.0, 1.4), (2.76, 0.5, 0.9),
                                         (5.4, 0.28, 0.5), (8.93, 0.14, 0.3), (13.3, 0.07, 0.18)]):
        fi = f * mult
        if fi > SR * 0.45:
            continue
        out += amp * np.sin(2 * np.pi * fi * t + k) * np.exp(-t / tau)
    out *= env_pluck(n, tau=1.6, attack=0.002)
    return 0.4 * vel * out


def marimba(f: float, dur: float) -> np.ndarray:
    n = int(dur * SR)
    t = np.arange(n) / SR
    s = np.sin(2 * np.pi * f * t) * np.exp(-t / 0.35)
    s += 0.35 * np.sin(2 * np.pi * f * 4.0 * t) * np.exp(-t / 0.09)
    return (0.5 * s * env_pluck(n, tau=0.5, attack=0.002)).astype(np.float32)


# ------------------------------------------------------------------- drums
def kick(dur=0.5, punch=1.0) -> np.ndarray:
    n = int(dur * SR)
    t = np.arange(n) / SR
    f = 48 + 90 * np.exp(-t / 0.045)
    body = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / 0.22)
    click = np.exp(-t / 0.004) * 0.35 * np.sin(2 * np.pi * 1400 * t)
    x = (body + click) * punch
    return (0.9 * np.tanh(x * 1.3)).astype(np.float32)


def snare(dur=0.3) -> np.ndarray:
    n = int(dur * SR)
    t = np.arange(n) / SR
    rng = np.random.default_rng(11)
    noise = bandpass(rng.standard_normal(n).astype(np.float32), 1200, 7500) * np.exp(-t / 0.09)
    tone = (np.sin(2 * np.pi * 185 * t) + 0.6 * np.sin(2 * np.pi * 330 * t)) * np.exp(-t / 0.06)
    return (0.55 * noise + 0.45 * tone).astype(np.float32)


def clap(dur=0.28) -> np.ndarray:
    n = int(dur * SR)
    rng = np.random.default_rng(17)
    x = np.zeros(n, dtype=np.float32)
    base = bandpass(rng.standard_normal(n).astype(np.float32), 900, 4200)
    for off in (0.0, 0.011, 0.022):
        i = int(off * SR)
        seg = n - i
        tt = np.arange(seg) / SR
        x[i:] += base[:seg] * np.exp(-tt / 0.055)
    return (0.6 * x).astype(np.float32)


def hat(dur=0.09, open_=False) -> np.ndarray:
    n = int(dur * SR if not open_ else 0.35 * SR)
    t = np.arange(n) / SR
    rng = np.random.default_rng(23)
    x = highpass(rng.standard_normal(n).astype(np.float32), 7000, order=4)
    tau = 0.12 if open_ else 0.022
    return (0.42 * x * np.exp(-t / tau)).astype(np.float32)


def shaker(dur=0.07) -> np.ndarray:
    n = int(dur * SR)
    t = np.arange(n) / SR
    rng = np.random.default_rng(29)
    x = bandpass(rng.standard_normal(n).astype(np.float32), 4000, 12000)
    e = np.exp(-t / 0.018)
    e[:int(0.006 * SR)] *= np.linspace(0, 1, int(0.006 * SR))
    return (0.3 * x * e).astype(np.float32)


def rim(dur=0.08) -> np.ndarray:
    n = int(dur * SR)
    t = np.arange(n) / SR
    x = np.sin(2 * np.pi * 1750 * t) * np.exp(-t / 0.008)
    x += 0.5 * bandpass(np.random.default_rng(31).standard_normal(n).astype(np.float32), 2000, 6000) * np.exp(-t / 0.006)
    return (0.45 * x).astype(np.float32)


def tom(f=140.0, dur=0.35) -> np.ndarray:
    n = int(dur * SR)
    t = np.arange(n) / SR
    fr = f * (1 + 0.5 * np.exp(-t / 0.03))
    x = np.sin(2 * np.pi * np.cumsum(fr) / SR) * np.exp(-t / 0.12)
    x += 0.15 * bandpass(np.random.default_rng(37).standard_normal(n).astype(np.float32), 300, 3000) * np.exp(-t / 0.03)
    return (0.55 * x).astype(np.float32)


# ------------------------------------------------------------------- fx
def _comb(x: np.ndarray, delay_s: float, g: float) -> np.ndarray:
    d = max(1, int(delay_s * SR))
    b = np.zeros(d + 1, dtype=np.float64)
    b[0] = 1.0
    a = np.zeros(d + 1, dtype=np.float64)
    a[0] = 1.0
    a[d] = -g
    return signal.lfilter(b, a, x).astype(np.float32)


def _allpass(x: np.ndarray, delay_s: float, g: float = 0.5) -> np.ndarray:
    d = max(1, int(delay_s * SR))
    b = np.zeros(d + 1, dtype=np.float64)
    b[0] = -g
    b[d] = 1.0
    a = np.zeros(d + 1, dtype=np.float64)
    a[0] = 1.0
    a[d] = -g
    return signal.lfilter(b, a, x).astype(np.float32)


_IR_CACHE = {}


def make_ir(size=1.0, damp=0.4, sr=SR, seed=7) -> np.ndarray:
    """ایمپالس ریسپانس سینتزی (نویز میراشونده + انعکاس‌های اولیه)."""
    key = (round(size, 3), round(damp, 3), sr, seed)
    if key in _IR_CACHE:
        return _IR_CACHE[key]
    length = max(0.6, 2.8 * size)
    n = int(length * sr)
    t = np.arange(n) / sr
    rng = np.random.default_rng(seed)
    tau = 0.52 * size
    env = np.exp(-t / tau) * (1.0 - np.exp(-t / 0.012))
    ir = rng.standard_normal(n).astype(np.float32) * env
    ir = lowpass(ir, 11000.0 * (1.0 - 0.45 * damp), order=2)
    ir = highpass(ir, 120.0, order=2)
    # انعکاس‌های اولیه
    for dt, g in ((0.011, 0.5), (0.019, 0.34), (0.031, 0.24), (0.047, 0.16)):
        i = int(dt * size * sr)
        if i < n:
            ir[i] += g * 0.25
    ir /= np.sqrt(np.sum(ir.astype(np.float64) ** 2)) + 1e-9
    ir = ir.astype(np.float32)
    _IR_CACHE[key] = ir
    return ir


def reverb(x: np.ndarray, size=1.0, damp=0.35, mix=0.25) -> np.ndarray:
    """ریورب استریو با کانولوشن FFT (سریع)."""
    if x.ndim == 1:
        x = np.stack([x, x], axis=1)
    dry = x.astype(np.float32)
    wet = np.empty_like(dry)
    for ch in range(2):
        ir = make_ir(size, damp, seed=7 + 11 * ch)
        w = signal.fftconvolve(dry[:, ch], ir)[: len(dry)]
        wet[:, ch] = w.astype(np.float32)
    peak = float(np.max(np.abs(wet))) + 1e-9
    dry_peak = float(np.max(np.abs(dry))) + 1e-9
    wet *= dry_peak / peak * 1.6
    return ((1 - mix) * dry + mix * wet).astype(np.float32)


def ping_pong_delay(x: np.ndarray, time_s: float, feedback=0.35, mix=0.3, taps=4) -> np.ndarray:
    if x.ndim == 1:
        x = np.stack([x, x], axis=1)
    d = max(1, int(time_s * SR))
    wetL = np.zeros(len(x), dtype=np.float32)
    wetR = np.zeros(len(x), dtype=np.float32)
    src = 0.5 * (x[:, 0] + x[:, 1])
    gain = 1.0
    for i in range(1, taps + 1):
        gain *= feedback
        sh = d * i
        if sh >= len(x):
            break
        tgt = wetL if i % 2 else wetR
        tgt[sh:] += src[:len(x) - sh] * gain
    wet = np.stack([wetL, wetR], axis=1)
    wet[:, 0] = lowpass(wet[:, 0], 5200)
    wet[:, 1] = lowpass(wet[:, 1], 5200)
    return ((1 - mix) * x + mix * wet).astype(np.float32)


def stereo_widen(x: np.ndarray, amount=0.15) -> np.ndarray:
    if x.ndim == 1:
        x = np.stack([x, x], axis=1)
    mid = 0.5 * (x[:, 0] + x[:, 1])
    side = 0.5 * (x[:, 0] - x[:, 1])
    d = int(0.011 * SR)
    side = np.concatenate([np.zeros(d, dtype=np.float32), side[:-d]]) * (1 + amount)
    return np.stack([mid + side, mid - side], axis=1).astype(np.float32)


def compress(x: np.ndarray, thresh_db=-20.0, ratio=3.0, tau=0.055, makeup_db=3.0) -> np.ndarray:
    """کمپرسور سادهٔ استریو با فولوور یک‌قطبی (برای بلندی صدای مناسب موبایل)."""
    mono = np.abs(x).max(axis=1).astype(np.float32)
    a = np.exp(-1.0 / (tau * SR))
    env = signal.lfilter([1 - a], [1, -a], mono).astype(np.float32)
    thr = 10 ** (thresh_db / 20.0)
    g = np.ones_like(env)
    m = env > thr
    g[m] = (thr / env[m]) ** (1.0 - 1.0 / ratio)
    g = signal.lfilter([1 - a], [1, -a], g).astype(np.float32)
    out = x * g[:, None] * (10 ** (makeup_db / 20.0))
    return out.astype(np.float32)


def master(x: np.ndarray, drive=1.15, ceiling=0.955, fade=(0.05, 2.0)) -> np.ndarray:
    x = x.astype(np.float32)
    peak = float(np.max(np.abs(x))) + 1e-9
    x = x / peak
    x = compress(x, thresh_db=-19.0, ratio=3.0, tau=0.06, makeup_db=4.0)
    peak = float(np.max(np.abs(x))) + 1e-9
    x = x / peak
    x = np.tanh(x * drive) / np.tanh(drive)
    fi = int(fade[0] * SR)
    fo = int(fade[1] * SR)
    if fi > 0:
        x[:fi] *= np.linspace(0, 1, fi)[:, None]
    if fo > 0 and fo < len(x):
        x[-fo:] *= np.linspace(1, 0, fo)[:, None]
    peak = float(np.max(np.abs(x))) + 1e-9
    return (x / peak * ceiling).astype(np.float32)


def to_pcm16(x: np.ndarray) -> bytes:
    return (np.clip(x, -1, 1) * 32767.0).astype("<i2").tobytes()
