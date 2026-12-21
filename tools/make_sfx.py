"""Génère le jingle d'ouverture et le son de transition (synthèse pure, sans droits tiers)."""
import subprocess, tempfile
from pathlib import Path
import numpy as np
from scipy import signal
from scipy.io import wavfile

OUT = Path(__file__).resolve().parent.parent / "assets" / "sfx"


def bell(freq, dur, sr, vel=1.0):
    t = np.arange(int(sr * dur)) / sr
    tone = sum(a * np.sin(2 * np.pi * freq * r * t) * np.exp(-d * t) for r, a, d in ((1, 1, 3.0), (2.01, 0.35, 5.0), (3.98, 0.15, 9.0)))
    return vel * tone * np.minimum(t / 0.004, 1)


def swoosh(dur, sr, rng, up=True):
    n = int(sr * dur)
    t = np.linspace(0, 1, n)
    noise = rng.standard_normal(n)
    sos = signal.butter(2, [300, 4000], "band", fs=sr, output="sos")
    env = np.sin(np.pi * t) ** 2
    return signal.sosfilt(sos, noise) * env * (0.5 if up else 0.35)


def reverb(x, sr):
    wet = np.zeros_like(x)
    for d, g in ((0.09, 0.3), (0.17, 0.22), (0.29, 0.15), (0.43, 0.1)):
        s = int(sr * d)
        wet[s:] += g * x[:-s]
    return x + wet


def save(x, sr, name, channels, peak, rate=None):
    x = x / np.abs(x).max() * peak
    if channels == 2:
        x = np.stack([x, np.roll(x, int(sr * 0.006))], axis=1)
    with tempfile.TemporaryDirectory() as tmp:
        wav = Path(tmp, "s.wav")
        wavfile.write(wav, sr, (x * 32767).astype(np.int16))
        cmd = ["ffmpeg", "-loglevel", "error", "-y", "-i", str(wav)]
        if rate:
            cmd += ["-ar", str(rate), "-ac", str(channels)]
        subprocess.run([*cmd, "-b:a", "96k", str(OUT / name)], check=True)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(7)
    sr = 44100
    jingle = np.zeros(int(sr * 3.2))
    jingle[: int(sr * 1.2)] += swoosh(1.2, sr, rng) * 0.5
    for i, (f, at) in enumerate(((523.25, 0.55), (659.25, 0.75), (783.99, 0.95), (1046.5, 1.15))):
        b = bell(f, 1.9, sr, 0.8)
        jingle[int(sr * at): int(sr * at) + len(b)] += b[: len(jingle) - int(sr * at)]
    save(reverb(jingle, sr), sr, "jingle.mp3", 2, 0.5)
    sr2 = 24000
    trans = np.zeros(int(sr2 * 1.3))
    trans[: int(sr2 * 0.5)] += swoosh(0.5, sr2, rng) * 0.4
    for f, at in ((783.99, 0.28), (1174.66, 0.42)):
        b = bell(f, 0.9, sr2, 0.8)
        trans[int(sr2 * at): int(sr2 * at) + len(b)] += b[: len(trans) - int(sr2 * at)]
    save(reverb(trans, sr2), sr2, "transition.mp3", 1, 0.25, rate=sr2)


if __name__ == "__main__":
    main()
