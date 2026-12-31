"""Two voices of one synth that take turns: a bright yelp up high and a low answer after it, over the kick and the bass
(the drop of "Syren", Adam Sellouk's remix, 2:12). The step detector (timecode/steps.py) hears the loud yelps only: the
answer comes in while the yelp still rings, and the sound as a whole gets no louder.

So both are measured on their own, in the separated melodic part: a voice starts where its band rises out of a valley.
Bars where the two really alternate, and that come in a row, are played as turns: the high voice on one side of the
heads, the low one on the other.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from scipy.signal import butter, sosfiltfilt

HIGH_HZ = (700.0, 5000.0)
LOW_HZ = (100.0, 260.0)
STEP_S = 0.01
WINDOW_S = 0.03
RISE_DB = 7.0  # a voice starts where its band rises this much out of the valley before it…
UNDER_DB = 13.0  # …to this close to its loud notes around here…
NEAR_S = 4.0
START_DB = 5.0  # …and it starts where it comes this near its peak
APART_S = 0.05  # a low note this close to a high one is the same hit
CLEAR = (4, 0.85, 0.5)  # a bar has this many of both voices, this share of its notes is followed by the other voice,
LOOSE = (3, 0.7, 0.65)  # …and the answers come after times this alike (in sixteenths). The bars around it: a bit less
ANSWER = (0.5, 1.7)  # an answer comes about a sixteenth after its call: slower ones are two parts of their own
MIN_BARS = 2


@dataclass
class Turns:
    high: np.ndarray = field(default_factory=lambda: np.zeros(0))
    low: np.ndarray = field(default_factory=lambda: np.zeros(0))
    spans: list[tuple[float, float]] = field(default_factory=list)

    def within(self, a: float, b: float) -> list[tuple[float, bool]]:
        """(when, is it the high voice) from a to b, in order."""
        rows = [(float(t), True) for t in self.high] + [(float(t), False) for t in self.low]
        return sorted(r for r in rows if a - 0.03 <= r[0] < b - 0.03)


def level(y: np.ndarray, sr: int, band: tuple[float, float]) -> np.ndarray:
    """How loud this band is, in dB, every STEP_S."""
    p = sosfiltfilt(butter(4, band, "band", fs=sr, output="sos"), np.asarray(y, float)) ** 2
    c = np.concatenate([[0.0], np.cumsum(p)])
    w = int(WINDOW_S * sr)
    i = (np.arange(int(len(p) / sr / STEP_S)) * STEP_S * sr).astype(int)
    i = i[i + w < len(c)]
    return 10 * np.log10((c[i + w] - c[i]) / w + 1e-12)


def starts(db: np.ndarray) -> np.ndarray:
    """Where the voice in this band starts, in seconds."""
    out: list[float] = []
    near = int(NEAR_S / STEP_S)
    low = high = 0  # the valley and the peak after it
    rising = False
    for k in range(1, len(db) + 1):
        done = k == len(db)
        if rising:
            if not done and db[k] > db[high]:
                high = k
            elif done or db[k] < db[high] - RISE_DB:
                loud = np.percentile(db[max(high - near, 0) : high + near], 97)
                if db[high] >= loud - UNDER_DB:
                    j = low + int(np.argmax(db[low : high + 1] >= db[high] - START_DB))
                    out.append(j * STEP_S + WINDOW_S / 2)
                low, rising = k, False
        elif not done:
            if db[k] < db[low]:
                low = k
            elif db[k] > db[low] + RISE_DB:
                high, rising = k, True
    return np.array(out)


def alternate(notes: list[tuple[float, bool]], sixteenth: float) -> int:
    """Do the voices take turns in this bar: 2 clearly, 1 roughly, 0 no."""
    pairs = list(zip(notes, notes[1:]))
    answers = [(y[0] - x[0]) / sixteenth for x, y in pairs if x[1] and not y[1]]
    if not answers or not ANSWER[0] <= np.median(answers) <= ANSWER[1]:
        return 0
    n = sum(h for _, h in notes)
    got = min(n, len(notes) - n), np.mean([x[1] != y[1] for x, y in pairs]), np.std(answers)
    return sum(got[0] >= each and got[1] >= switches and got[2] <= alike for each, switches, alike in (CLEAR, LOOSE))


def read(high: np.ndarray, low: np.ndarray, bars: list[tuple[float, float]]) -> Turns:
    """The bars where the two voices take turns, MIN_BARS or more in a row."""
    if len(high):
        low = np.array([t for t in low if np.min(np.abs(high - t)) > APART_S])
    found = Turns(high, low)
    good = [alternate(found.within(a, b), (b - a) / 16) for a, b in bars]
    k = 0
    while k < len(bars):
        e = k
        while e < len(bars) and good[e]:
            e += 1
        if e - k >= MIN_BARS and max(good[k:e]) == 2:
            found.spans.append((bars[k][0], bars[e - 1][1]))
        k = max(e, k + 1)
    return found


def measure(y: np.ndarray, sr: int, bars: list[tuple[float, float]]) -> Turns:
    return read(starts(level(y, sr, HIGH_HZ)), starts(level(y, sr, LOW_HZ)), bars)
