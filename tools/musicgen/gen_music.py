"""
gen_music.py — ساخت آهنگ‌های بی‌کلام (instrumental) به‌صورت الگوریتمی.

برای هر قطعه: تنظیم (arrangement) از بخش‌ها ساخته می‌شود، آکورد و بیس و ملودی
و درام روی هم میکس می‌شوند و خروجی MP3 داده می‌شود.

اجرا:  python gen_music.py --out out/ --only 1,2,5
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from dataclasses import dataclass, field
from typing import List, Sequence

import numpy as np
from scipy.io import wavfile

import synth as S

SR = S.SR

SCALES = {
    "major": [0, 2, 4, 5, 7, 9, 11],
    "minor": [0, 2, 3, 5, 7, 8, 10],
    "dorian": [0, 2, 3, 5, 7, 9, 10],
    "hijaz": [0, 1, 4, 5, 7, 8, 10],
    "phrygian": [0, 1, 3, 5, 7, 8, 10],
    "lydian": [0, 2, 4, 6, 7, 9, 11],
    "harmonic_minor": [0, 2, 3, 5, 7, 8, 11],
}


def scale_pitches(root: int, name: str, lo: int, hi: int) -> List[int]:
    steps = SCALES[name]
    out = []
    for octv in range(-2, 9):
        for st in steps:
            p = root + 12 * octv + st
            if lo <= p <= hi:
                out.append(p)
    return sorted(set(out))


def chord(root: int, name: str, degree: int) -> List[int]:
    """آکورد سه‌صدایی ساده روی درجهٔ داده‌شده از گام."""
    steps = SCALES[name]
    n = len(steps)
    base = steps[degree % n] + 12 * (degree // n)
    third = steps[(degree + 2) % n] + 12 * ((degree + 2) // n)
    fifth = steps[(degree + 4) % n] + 12 * ((degree + 4) // n)
    return [root + base, root + third, root + fifth]


# --------------------------------------------------------------- track bus
class Bus:
    def __init__(self, seconds: float, name: str = ""):
        self.n = int(seconds * SR)
        self.buf = np.zeros((self.n, 2), dtype=np.float32)
        self.name = name

    def add(self, x: np.ndarray, at: float, gain=1.0, pan=0.0):
        if x.ndim == 2:
            x = x.mean(axis=1)
        i = int(at * SR)
        if i < 0:
            x = x[-i:]
            i = 0
        if i >= self.n:
            return
        m = min(len(x), self.n - i)
        if m <= 0:
            return
        seg = x[:m] * gain
        # equal-power pan
        ang = (np.clip(pan, -1, 1) + 1) * np.pi / 4
        self.buf[i:i + m, 0] += seg * np.cos(ang)
        self.buf[i:i + m, 1] += seg * np.sin(ang)

    def sum(self) -> np.ndarray:
        return self.buf


# --------------------------------------------------------------- patterns
@dataclass
class Style:
    name: str
    bpm: float
    scale: str
    root: int
    prog: Sequence[int]          # درجات آکورد
    bars: int = 32
    harmonics: str = "pad"       # pad | ep | supersaw | guitar | marimba | bell
    lead_inst: str = "lead"
    lead_density: float = 0.55
    bass_kind: str = "sub"       # sub | finger | synth | none
    drums: str = "pop"           # pop | house | trap | lofi | none | cinematic | bossa | flamenco
    swing: float = 0.0
    reverb_mix: float = 0.28
    delay: float = 0.0
    cutoff: float = 4200.0
    brightness: float = 0.6
    arp: bool = False
    perc: bool = True
    energy: float = 1.0


def _inst_harm(style: Style, pitches: List[int], dur: float, vel=0.8) -> np.ndarray:
    """یک آکورد با ساز هارمونیک انتخاب‌شده؛ خروجی استریو."""
    parts = []
    for k, p in enumerate(pitches):
        f = S.hz(p)
        if style.harmonics == "pad":
            x = S.pad(f, dur * 1.25, cutoff=style.cutoff, voice=5)
        elif style.harmonics == "ep":
            x = S.electric_piano(f, min(dur * 1.6, 3.0), vel=vel)
        elif style.harmonics == "supersaw":
            x = S.supersaw(f, dur, voice=6, detune=0.12, cutoff=style.cutoff, bright=style.brightness)
            x *= S.env_adsr(len(x), a=0.02, d=0.25, s=0.7, r=0.18)
        elif style.harmonics == "guitar":
            x = S.pluck_guitar(f, min(dur * 2.2, 3.5), damping=0.994, vel=vel)
        elif style.harmonics == "marimba":
            x = S.marimba(f, min(dur * 2, 1.6))
        elif style.harmonics == "bell":
            x = S.bell(f, min(dur * 2.5, 3.0), vel=vel)
        else:
            x = S.pad(f, dur, cutoff=style.cutoff)
        parts.append((x, k))
    n = max(len(x) for x, _ in parts)
    st = np.zeros((n, 2), dtype=np.float32)
    for x, k in parts:
        spread = -0.45 + 0.9 * (k / max(1, len(parts) - 1))
        ang = (spread + 1) * np.pi / 4
        st[:len(x), 0] += x * np.cos(ang) * 0.8
        st[:len(x), 1] += x * np.sin(ang) * 0.8
    return st / max(1.0, len(parts) * 0.55)


# ----------------------------------------------------------------- melody
def make_motif(rng: np.random.Generator, scale: List[int], chord_tones: List[int],
               steps: int = 8, density=0.6, lo=64, hi=84) -> List[tuple]:
    """توالی (گام زمانی، پیچ، طول) برای یک میزان ۸ ضربی."""
    notes = []
    i = 0
    degs = [p for p in scale if lo <= p <= hi]
    while i < steps:
        if rng.random() < density:
            if rng.random() < 0.55:
                p = chord_tones[int(rng.integers(len(chord_tones)))] + 12
                while p < lo:
                    p += 12
                while p > hi:
                    p -= 12
            else:
                p = degs[int(rng.integers(len(degs)))]
            length = int(rng.choice([1, 1, 2, 2, 3]))
            length = min(length, steps - i)
            notes.append((i, p, length))
            i += length
        else:
            i += 1
    return notes


# ------------------------------------------------------------------- drums
def drum_hit(bus: Bus, kind: str, at: float, gain=1.0, pan=0.0):
    x = {
        "kick": S.kick,
        "snare": S.snare,
        "clap": S.clap,
        "hat": S.hat,
        "ohat": lambda: S.hat(open_=True),
        "shaker": S.shaker,
        "rim": S.rim,
        "tom": S.tom,
    }[kind]()
    bus.add(x, at, gain, pan)


def drum_pattern(bus: Bus, style: Style, bars: int, bpm: float, start_bar=0,
                 energy=1.0, fill=True):
    beat = 60.0 / bpm
    step = beat / 4.0
    rng = np.random.default_rng(int(bpm * 13) + bars)
    kind = style.drums
    for b in range(bars):
        bar_t = (start_bar + b) * 4 * beat
        last = (b == bars - 1)
        if kind == "house":
            for k in (0, 4, 8, 12):
                if k in (4, 12) and rng.random() < 0.25 * energy:
                    continue
                drum_hit(bus, "kick", bar_t + k * step, 0.95)
            for k in (4, 12):
                drum_hit(bus, "clap", bar_t + k * step, 0.55 + 0.1 * energy, 0.05)
            for k in (2, 6, 10, 14):
                drum_hit(bus, "ohat", bar_t + k * step, 0.24, 0.25)
            for k in range(16):
                if k % 2 == 1:
                    drum_hit(bus, "hat", bar_t + k * step, 0.16 + 0.1 * (k % 4 == 3), -0.2)
            if rng.random() < 0.3:
                drum_hit(bus, "shaker", bar_t + 14 * step, 0.25, 0.3)
        elif kind == "trap":
            for k in (0, 6, 10):
                drum_hit(bus, "kick", bar_t + k * step, 0.95)
            for k in (8,):
                drum_hit(bus, "snare", bar_t + k * step, 0.7)
            for k in (4, 12):
                drum_hit(bus, "clap", bar_t + k * step, 0.35, 0.1)
            k = 0
            while k < 16:
                r = rng.random()
                if r < 0.62:
                    drum_hit(bus, "hat", bar_t + k * step, 0.17 + 0.08 * rng.random(), 0.35)
                k += 1 if rng.random() < 0.78 else 0.5
            if last and fill:
                for k in range(12, 16):
                    drum_hit(bus, "snare", bar_t + k * step, 0.2 + 0.1 * (k - 12), -0.1)
        elif kind == "lofi":
            for k in (0, 7, 10):
                drum_hit(bus, "kick", bar_t + k * step, 0.85)
            for k in (4, 12):
                drum_hit(bus, "rim", bar_t + k * step, 0.5, 0.15)
            for k in range(0, 16, 2):
                if rng.random() < 0.85:
                    drum_hit(bus, "hat", bar_t + (k + (0.33 if style.swing else 0)) * step, 0.16, -0.25)
            if rng.random() < 0.35:
                drum_hit(bus, "shaker", bar_t + 15 * step, 0.2, 0.35)
        elif kind == "pop":
            for k in (0, 8):
                drum_hit(bus, "kick", bar_t + k * step, 0.95)
            if energy > 0.8:
                drum_hit(bus, "kick", bar_t + 11 * step, 0.5)
            for k in (4, 12):
                drum_hit(bus, "snare", bar_t + k * step, 0.6)
            for k in range(0, 16, 2):
                drum_hit(bus, "hat", bar_t + k * step, 0.14 + 0.06 * (k % 4 == 0), -0.2)
            if last and fill:
                for j, k in enumerate((12, 13, 14, 15)):
                    drum_hit(bus, "snare", bar_t + k * step, 0.18 + 0.09 * j, 0.1)
        elif kind == "cinematic":
            if b % 2 == 0:
                drum_hit(bus, "kick", bar_t, 0.9)
            if b % 4 == 2:
                for k in (8,):
                    drum_hit(bus, "tom", bar_t + k * step, 0.4)
            if energy > 0.7 and b % 2 == 1:
                drum_hit(bus, "shaker", bar_t + 8 * step, 0.2, 0.3)
        elif kind == "bossa":
            for k in (0, 3, 6, 10, 13):
                drum_hit(bus, "rim", bar_t + k * step, 0.35, 0.2)
            for k in (2, 8):
                drum_hit(bus, "kick", bar_t + k * step, 0.5)
            for k in range(0, 16, 2):
                drum_hit(bus, "shaker", bar_t + k * step, 0.13 + 0.05 * (k % 4), 0.35)
        elif kind == "flamenco":
            for k in (2, 3, 6, 8, 10, 11, 14):
                drum_hit(bus, "clap", bar_t + k * step, 0.3, -0.1)
            for k in (0, 8):
                drum_hit(bus, "kick", bar_t + k * step, 0.45)
            for k in (4, 12):
                drum_hit(bus, "rim", bar_t + k * step, 0.3, 0.25)
            for k in range(0, 16):
                if rng.random() < 0.5:
                    drum_hit(bus, "shaker", bar_t + k * step, 0.1, 0.4)


# ------------------------------------------------------------------ player
def compose(style: Style, seed: int = 0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    bpm = style.bpm
    beat = 60.0 / bpm
    bar = 4 * beat
    bars = style.bars
    total = bars * bar + 4.0
    bass_bus = Bus(total, "bass")
    harm_bus = Bus(total, "harm")
    lead_bus = Bus(total, "lead")
    arp_bus = Bus(total, "arp")
    drum_bus = Bus(total, "drums")
    perc_bus = Bus(total, "perc")

    prog = list(style.prog)
    scale = scale_pitches(style.root, style.scale, 36, 96)
    root_low = style.root + 12 * ((48 - style.root) // 12)

    prev_mel_end = None
    motif = None
    for b in range(bars):
        t0 = b * bar
        deg = prog[b % len(prog)]
        ch = chord(style.root, style.scale, deg)
        # چیدمان آکورد در محدودهٔ میانه
        voices = []
        for p in ch:
            q = p
            while q < 55:
                q += 12
            while q > 76:
                q -= 12
            voices.append(q)
        voices = sorted(set(voices))

        section = b // 8  # هر ۸ میزان یک بخش، ۴ بخش
        energy = (0.55, 0.8, 1.0, 0.85)[min(section, 3)]
        if b < 4:
            energy *= 0.7

        # ---- هارمونی
        if style.harmonics in ("pad", "supersaw"):
            harm_bus.add(_inst_harm(style, voices, bar * 0.98, vel=0.7 + 0.2 * energy), t0, 0.75)
        elif style.harmonics in ("ep", "guitar"):
            # کمپینگ با ریتم
            rhythm = [(0, 1.0), (1.5, 0.6), (2.5, 0.5)] if style.harmonics == "guitar" else [(0, 1.2), (2, 1.0), (3.5, 0.6)]
            for off, ln in rhythm:
                if rng.random() < 0.85:
                    harm_bus.add(_inst_harm(style, voices, ln * beat, vel=0.55 + 0.35 * energy),
                                 t0 + off * beat, 0.7, pan=0.15)
        else:
            for off in (0, 2):
                harm_bus.add(_inst_harm(style, voices, beat * 1.6, vel=0.6 + 0.3 * energy),
                             t0 + off * beat, 0.6)

        # ---- بیس
        if style.bass_kind != "none":
            broot = style.root + ((ch[0] - style.root) % 12)
            while broot > 45:
                broot -= 12
            while broot < 28:
                broot += 12
            if style.bass_kind == "sub":
                patt = [(0, 1.6), (2.5, 0.9)] if energy < 0.9 else [(0, 1.2), (1.5, 0.6), (2.5, 0.8), (3.5, 0.4)]
                for off, ln in patt:
                    bass_bus.add(S.sub_bass(S.hz(broot), ln * beat), t0 + off * beat, 0.8)
                    bass_bus.add(S.bass(S.hz(broot), ln * beat, drive=1.0), t0 + off * beat, 0.28)
            elif style.bass_kind == "finger":
                for off in (0.0, 1.0, 2.0, 3.0):
                    if rng.random() < 0.9:
                        p = broot + (0 if off % 2 == 0 else 7)
                        bass_bus.add(S.bass(S.hz(p), beat * 0.85, drive=1.1, cutoff=700), t0 + off * beat, 0.72)
            else:  # synth
                for k in range(8):
                    if k in (2, 6):
                        continue
                    bass_bus.add(S.bass(S.hz(broot), beat * 0.42, drive=1.4, cutoff=1100), t0 + k * beat * 0.5, 0.62)

        # ---- آرپ
        if style.arp:
            steps = 8
            arp_notes = voices + [v + 12 for v in voices]
            for k in range(steps):
                p = arp_notes[(k * 2) % len(arp_notes)]
                x = S.marimba(S.hz(p), 0.4) if style.harmonics == "marimba" else S.bell(S.hz(p), 0.6)
                arp_bus.add(x, t0 + k * beat / 2, 0.28 * (0.6 + 0.4 * energy), pan=0.35 if k % 2 else -0.35)

        # ---- ملودی (موتیف با تکرار و تغییر)
        if b >= 4 and (b // 8) % 2 == 1 or (b >= 12 and rng.random() < 0.5):
            if motif is None or b % 8 == 0:
                motif = make_motif(rng, [p for p in scale if 62 <= p <= 84], [v for v in voices],
                                   steps=8, density=style.lead_density)
            for (pos, pitch, ln) in motif:
                if rng.random() < 0.12:
                    continue
                if prev_mel_end is not None and rng.random() < 0.25:
                    pitch = prev_mel_end + int(rng.choice([-2, -1, 1, 2]))
                    lo, hi = 60, 88
                    pitch = int(np.clip(pitch, lo, hi))
                prev_mel_end = pitch
                dur = ln * beat * 0.5
                if style.lead_inst == "flute":
                    x = S.flute(S.hz(pitch), max(0.2, dur * 1.1))
                elif style.lead_inst == "guitar":
                    x = S.pluck_guitar(S.hz(pitch), max(0.4, dur * 2), vel=0.85)
                elif style.lead_inst == "ep":
                    x = S.electric_piano(S.hz(pitch), max(0.3, dur * 1.4), vel=0.85)
                else:
                    x = S.lead(S.hz(pitch), max(0.18, dur), cutoff=style.cutoff * 1.2)
                lead_bus.add(x, t0 + pos * beat * 0.5, 0.62 * energy, pan=-0.05)

        # ---- پرکاشن اضافی
        if style.perc and energy > 0.75:
            for k in (3, 11):
                if rng.random() < 0.5:
                    perc_bus.add(S.shaker(), t0 + k * beat * 0.5, 0.22, pan=0.4)

    # ---- درام
    if style.drums != "none":
        intro = 0 if style.bars < 24 else 4
        drum_pattern(drum_bus, style, bars - intro, bpm, start_bar=intro,
                     energy=min(1.2, style.energy), fill=True)

    # ---- میکس (استیجینگ خودکار: هر استم به سطح هدف RMS می‌رسد)
    harm = harm_bus.sum()
    lead = lead_bus.sum()
    arp = arp_bus.sum()
    bassx = bass_bus.sum()
    drums = drum_bus.sum()
    perc = perc_bus.sum()

    lead = S.ping_pong_delay(lead, beat * 0.5, feedback=0.3, mix=0.22) if style.delay else lead
    harm = S.reverb(harm, size=1.0, damp=0.4, mix=style.reverb_mix)
    arp = S.reverb(arp, size=1.2, damp=0.5, mix=0.35)
    lead = S.reverb(lead, size=1.1, damp=0.4, mix=0.28)
    drums = S.reverb(drums, size=0.8, damp=0.6, mix=0.1)
    perc = S.reverb(perc, size=0.9, damp=0.6, mix=0.15)

    def rms_db(x):
        r = float(np.sqrt(np.mean(x.astype(np.float64) ** 2)))
        return 20 * np.log10(r + 1e-12)

    def norm(x, target_db):
        if float(np.max(np.abs(x))) < 1e-6:
            return x
        return x * (10 ** ((target_db - rms_db(x)) / 20.0))

    # سطح هدف (dBFS RMS) هر استم — باس کمی پایین‌تر تا گل‌آلود نشود
    stems = [
        (harm,  -19.0),
        (drums, -20.5),
        (bassx, -22.5),
        (lead,  -25.0),
        (arp,   -31.0),
        (perc,  -34.0),
    ]
    mix = np.zeros_like(harm)
    for st, tgt in stems:
        mix += norm(st, tgt)

    # ---- تیلت EQ ملایم: کم کردن باس اضافه + کمی حضور
    low = np.stack([S.lowpass(mix[:, 0], 150), S.lowpass(mix[:, 1], 150)], axis=1)
    mix = mix - 0.42 * low
    high = np.stack([S.highpass(mix[:, 0], 2600), S.highpass(mix[:, 1], 2600)], axis=1)
    mix = mix + 0.30 * high
    mix = S.stereo_widen(mix, 0.1)
    mix[:, 0] = S.highpass(mix[:, 0], 32)
    mix[:, 1] = S.highpass(mix[:, 1], 32)
    out = S.master(mix, drive=2.3, fade=(0.08, 2.5))
    return out


def write_mp3(path: str, audio: np.ndarray, kbps: int = 160, title="", artist="", album=""):
    import lameenc
    enc = lameenc.Encoder()
    enc.set_bit_rate(kbps)
    enc.set_in_sample_rate(SR)
    enc.set_channels(2)
    enc.set_quality(2)
    if title or artist or album:
        enc.set_id3(True)
    data = enc.encode(S.to_pcm16(audio))
    data += enc.flush()
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)


def write_wav(path: str, audio: np.ndarray):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    wavfile.write(path, SR, (np.clip(audio, -1, 1) * 32767).astype(np.int16))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="out")
    ap.add_argument("--spec", required=True, help="json file with style list")
    ap.add_argument("--only", default="")
    ap.add_argument("--kbps", type=int, default=160)
    args = ap.parse_args()

    with open(args.spec, encoding="utf-8") as f:
        specs = json.load(f)
    only = {int(x) for x in args.only.split(",") if x.strip()}
    for i, sp in enumerate(specs, start=1):
        if only and i not in only:
            continue
        meta = {k: v for k, v in sp.items()
                if k not in Style.__dataclass_fields__ or k == "name"}
        st = Style(**{k: v for k, v in sp.items() if k in Style.__dataclass_fields__})
        t = time.time()
        audio = compose(st, seed=i * 7)
        path = os.path.join(args.out, sp["file"])
        write_mp3(path, audio, kbps=args.kbps)
        print(f"[{i:02d}] {sp['file']}  {len(audio)/SR:.1f}s  "
              f"peak={np.max(np.abs(audio)):.2f}  {time.time()-t:.1f}s", flush=True)


if __name__ == "__main__":
    main()
