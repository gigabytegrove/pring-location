"""Makes the app's own alert sounds, from nothing but sine waves and noise, so there is no license to worry about.
Run from the repository root:  python3 tools/make-tones.py   (needs numpy and ffmpeg)
pring.ogg and siren.ogg are older and stay as they are. A new tone also needs a line in Tones.kt."""
import subprocess
from pathlib import Path

import numpy as np

SR = 44100
OUT = Path("android/app/src/main/res/raw")
rng = np.random.default_rng(7)


def t(s):
    return np.arange(int(SR * s)) / SR


def note(f, s, decay=5.0, partials=((1, 1.0),), attack=0.004):
    x = t(s)
    y = sum(a * np.sin(2 * np.pi * f * m * x) * np.exp(-decay * (0.6 + 0.4 * m) * x) for m, a in partials)
    return y * np.minimum(1, x / attack) * np.minimum(1, (s - x) / 0.01)


def sweep(f, attack=0.01):
    """A tone whose pitch follows f, an array of frequencies."""
    n = len(f)
    fade = np.minimum(1, np.arange(n) / (attack * SR)) * np.minimum(1, (n - np.arange(n)) / (attack * SR))
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * fade


def mix(length, *parts):
    y = np.zeros(int(SR * length))
    for at, s, gain in parts:
        i = int(at * SR)
        s = s[:len(y) - i]
        y[i:i + len(s)] += s * gain
    return y


BELL = ((1, 1), (2.0, .5), (2.76, .35), (5.4, .15))
WOOD = ((1, 1), (3.93, .35), (9.2, .08))
BRASS = tuple((k, 1 / k) for k in range(1, 9))


def tones():
    yield "doorbell", mix(2.2, (0, note(659.3, 1.2, 3, BELL), 1), (.45, note(523.3, 1.6, 2.6, BELL), 1))
    yield "marimba", mix(1.8, *((i * .13, note(f, .9, 6, WOOD), 1) for i, f in enumerate((523.3, 659.3, 784, 1046.5))))
    yield "bubbles", mix(1.0, *((at, sweep(np.geomspace(f, f * 2.1, int(SR * .075)), .008), g) for at, f, g in ((0, 520, .9), (.11, 700, 1), (.24, 940, .9))))
    yield "bells", mix(2.4, *((i * .3, note(f, 1.5, 3, BELL), 1) for i, f in enumerate((1046.5, 784, 1046.5, 1318.5))))
    yield "harp", mix(2.0, *((i * .07, note(f, 1.3, 3.2, ((1, 1), (2, .45), (3, .2), (4, .1))), .8) for i, f in enumerate((392, 493.9, 587.3, 784, 987.8, 1174.7))))
    thump = lambda: note(190, .16, 26, ((1, 1), (1.6, .5))) + .25 * rng.normal(size=int(SR * .16)) * np.exp(-90 * t(.16))
    yield "knock", mix(1.4, (0, thump(), 1), (.17, thump(), .9), (.42, thump(), 1))
    yield "sonar", mix(2.0, (0, note(1480, 1.7, 2.6, ((1, 1), (2, .12)), .01), 1), (.36, note(1480, 1.2, 3.5, ((1, 1),), .01), .35), (.72, note(1480, .9, 4, ((1, 1),), .01), .14))
    up = np.concatenate([np.geomspace(1500, 3100, int(SR * .22)), np.full(int(SR * .06), 3100)])
    down = np.concatenate([np.geomspace(1500, 3000, int(SR * .12)), np.geomspace(3000, 1300, int(SR * .3))])
    yield "whistle", mix(1.6, (0, sweep(up), 1), (.36, sweep(down), 1), (.86, sweep(up), 1), (1.2, sweep(up), .0))
    beep = lambda f: np.tanh(2.5 * sweep(np.full(int(SR * .11), f), .004))
    yield "alarm", mix(1.6, *((b * .8 + i * .16, beep(f), .8) for b in range(2) for i, f in enumerate((2093, 2093, 2637, 2093))))
    yield "horn", mix(1.8, (0, note(349.2, .4, .4, BRASS, .03), .8), (.5, note(349.2, .4, .4, BRASS, .03), .8), (0, note(440, .4, .4, BRASS, .03), .7), (.5, note(440, .4, .4, BRASS, .03), .7))


if __name__ == "__main__":
    for name, y in tones():
        y = np.tanh(1.3 * y / np.abs(y).max())  # evens out loudness between tones
        y = (y / np.abs(y).max() * 0.89 * 32767).astype("<i2")
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "s16le", "-ar", str(SR), "-ac", "1", "-i", "-", "-map_metadata", "-1", "-fflags", "+bitexact",
                        "-flags:a", "+bitexact", "-c:a", "libvorbis", "-q:a", "4", str(OUT / f"{name}.ogg")], input=y.tobytes(), check=True)
        print(name, f"{len(y) / SR:.1f} s")
