"""Génère les boucles lo-fi originales de assets/music/ (synthèse pure : aucun droit d'auteur tiers).
Usage : python tools/make_music.py   (nécessite numpy, scipy et ffmpeg)"""
import subprocess, tempfile
from pathlib import Path
import numpy as np
from scipy import signal
from scipy.io import wavfile

SR = 44100
OUT = Path(__file__).resolve().parent.parent / "assets" / "music"
CHORDS = {"maj9": [0, 4, 7, 11, 14], "min9": [0, 3, 7, 10, 14], "dom7": [0, 4, 7, 10, 14], "maj7": [0, 4, 7, 11], "min7": [0, 3, 7, 10]}
PENTA = {"maj": [0, 2, 4, 7, 9], "min": [0, 3, 5, 7, 10]}
# nom, tonique (MIDI), gamme, accords (demi-tons, type), bpm, batterie, brillance (Hz), graine
TRACKS = [
    ("matin",    60, "maj", [(0, "maj9"), (9, "min9"), (2, "min9"), (7, "dom7")], 72, "full", 4200, 1),
    ("pluie",    62, "min", [(0, "min9"), (8, "maj7"), (5, "min9"), (7, "dom7")], 66, "none", 3000, 2),
    ("terrasse", 65, "maj", [(0, "maj9"), (9, "min9"), (2, "min9"), (7, "dom7")], 80, "hats", 5000, 3),
    ("nuit",     57, "min", [(0, "min9"), (8, "maj7"), (3, "maj9"), (7, "dom7")], 70, "full", 3200, 4),
    ("cafe",     63, "maj", [(0, "maj9"), (9, "min9"), (2, "min9"), (7, "dom7")], 76, "hats", 4600, 5),
    ("brume",    67, "maj", [(0, "maj9"), (9, "min9"), (2, "min9"), (7, "dom7")], 68, "none", 3400, 6),
    ("neon",     59, "min", [(0, "min9"), (8, "maj7"), (3, "maj9"), (9, "dom7")], 84, "full", 5200, 7),
    ("aube",     58, "maj", [(0, "maj9"), (9, "min9"), (2, "min9"), (7, "dom7")], 74, "hats", 4000, 8),
]


def hz(midi):
    return 440.0 * 2 ** ((midi - 69) / 12)


def place(buf, sig, start):
    end = min(len(buf), start + len(sig))
    if start < len(buf):
        buf[start:end] += sig[: end - start]


def epiano(freq, dur, vel):
    n = int(SR * dur)
    t = np.arange(n) / SR
    index = 1.6 * np.exp(-5 * t)
    tone = np.sin(2 * np.pi * freq * t + index * np.sin(2 * np.pi * freq * t))
    tone += 0.18 * np.sin(2 * np.pi * freq * 7 * t) * np.exp(-14 * t)
    env = np.minimum(t / 0.006, 1) * np.exp(-t / 1.3) * np.minimum((dur - t) / 0.25, 1).clip(0, 1)
    return vel * tone * env


def pluck(freq, dur, vel):
    n = int(SR * dur)
    t = np.arange(n) / SR
    tone = np.sin(2 * np.pi * freq * t) + 0.3 * np.sin(2 * np.pi * 2 * freq * t) * np.exp(-6 * t)
    return vel * tone * np.minimum(t / 0.004, 1) * np.exp(-t / 0.5)


def noise_hit(dur, tau, lo, hi, vel, rng):
    n = int(SR * dur)
    t = np.arange(n) / SR
    sos = signal.butter(2, [lo, hi], btype="band", fs=SR, output="sos")
    return vel * signal.sosfilt(sos, rng.standard_normal(n)) * np.exp(-t / tau)


def kick(vel):
    t = np.arange(int(SR * 0.22)) / SR
    phase = 2 * np.pi * (45 * t + 75 * (1 - np.exp(-30 * t)) / 30)
    return vel * np.sin(phase) * np.exp(-t / 0.09)


def render(name, root, scale, chords, bpm, drums, bright, seed):
    rng = np.random.default_rng(seed)
    beat = 60 / bpm
    bar = 4 * beat
    bars = 32
    length = int(SR * bar * bars)
    tail = int(SR * 3)
    left = np.zeros(length + tail)
    right = np.zeros(length + tail)
    mono = np.zeros(length + tail)
    for b in range(bars):
        offset, kind = chords[(b // 2) % 4]
        t0 = b * bar
        base = root + offset
        notes = [base + i for i in CHORDS[kind]]
        notes = [n - 12 if n > root + 14 else n for n in notes]
        if b % 2 == 0:  # accord tenu deux mesures, arpégé légèrement
            for k, n in enumerate(notes):
                s = int(SR * (t0 + k * 0.03 + rng.uniform(0, 0.012)))
                v = epiano(hz(n), 2 * bar * 0.97, 0.16)
                place(left, v, s)
                place(right, v, s + int(SR * 0.004))
        bass = hz(base - 24 if base - 24 >= 28 else base - 12)
        for pos in ([0, 2.5] if b % 2 == 0 else [0, 1.5, 3]):
            place(mono, epiano(bass, beat * 1.4, 0.34) * 0.9, int(SR * (t0 + pos * beat)))
        if drums != "none":
            for step in range(8):
                swing = 0.12 * beat if step % 2 else 0
                s = int(SR * (t0 + step * beat / 2 + swing))
                place(mono, noise_hit(0.05, 0.012, 6000, 12000, rng.uniform(0.05, 0.11) * (1.3 if step % 2 else 1), rng), s)
            if drums == "full":
                for pos in (0, 2.5 if b % 2 else 2):
                    place(mono, kick(0.55), int(SR * (t0 + pos * beat)))
                for pos in (1, 3):
                    place(mono, noise_hit(0.22, 0.07, 180, 5000, 0.42, rng), int(SR * (t0 + pos * beat + 0.01)))
        if rng.random() < 0.7:  # petite mélodie pentatonique clairsemée
            for _ in range(rng.integers(1, 4)):
                pos = rng.choice([0.5, 1, 1.5, 2, 2.5, 3, 3.5]) * beat
                n = root + 12 + offset * 0 + int(rng.choice(PENTA[scale])) + 12 * int(rng.integers(0, 2))
                v = pluck(hz(n), 1.2, 0.09)
                place(left, v, int(SR * (t0 + pos)))
                place(right, v * 0.8, int(SR * (t0 + pos)) + int(SR * 0.015))
    left += mono
    right += mono
    # boucle sans couture : la queue sonore revient sur le début
    for ch in (left, right):
        ch[:tail] += ch[length:]
    left, right = left[:length], right[:length]
    # grain vinyle
    crackle = np.zeros(length)
    for p in rng.integers(0, length, int(bars * bar * 1.5)):
        crackle[p] = rng.uniform(-1, 1) * 0.02
    hiss = signal.sosfilt(signal.butter(2, 3000, "high", fs=SR, output="sos"), rng.standard_normal(length)) * 0.003
    out = []
    for ch in (left, right):
        ch = ch + crackle + hiss
        ch = signal.sosfilt(signal.butter(2, bright, "low", fs=SR, output="sos"), ch)
        ch = signal.sosfilt(signal.butter(2, 40, "high", fs=SR, output="sos"), ch)
        out.append(ch)
    for ch_i in (0, 1):  # petite réverbération par échos
        ch = out[ch_i]
        wet = np.zeros_like(ch)
        for d, g in ((0.083, 0.28), (0.137, 0.2), (0.211, 0.14)):
            wet += g * np.roll(ch, int(SR * (d + 0.006 * ch_i)))
        out[ch_i] = ch + wet
    stereo = np.stack(out, axis=1)
    stereo *= 0.79 / np.abs(stereo).max()
    return stereo


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for i, spec in enumerate(TRACKS, 1):
        audio = render(*spec)
        with tempfile.TemporaryDirectory() as tmp:
            wav = Path(tmp, "t.wav")
            wavfile.write(wav, SR, (audio * 32767).astype(np.int16))
            target = OUT / f"{i:02}-{spec[0]}.mp3"
            subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(wav), "-b:a", "80k", str(target)], check=True)
        print(target.name, round(len(audio) / SR), "s", target.stat().st_size // 1024, "Ko")


if __name__ == "__main__":
    main()
