"""Songs whose drums are the show: hip-hop and reggaeton. Their beat is a boom and a clap in a pattern that comes back
bar after bar, and what people wait for is where the drummer breaks it: the drums stop, and a few hits bring them back.

Read from the separated drums. A **boom** is a hit of the low end, a **clap** one of the crack above it (a snare, a
clap, a rim); one hit can be both. The bars where they play make the pattern; against it stand the **fills**: from
where the drums drop out in a bar, or play what the pattern hasn't, to the bar line after it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

SLOTS = 16  # a bar's sixteenths
HOP = 64  # ~3 ms at the stems' 22 kHz
LOW, CRACK = (35, 130), (900, 5000)  # Hz
RISE_S = 0.03
JUMP_DB = {"low": 8.0, "crack": 10.0}  # a hit: its band jumps this much within RISE_S…
NEAR_DB = {"low": 10.0, "crack": 7.0}  # …to within this much of the loud hits around it (hats and ghost notes: under)
LOCAL_S = 8.0
FLOOR_DB = 30.0  # nothing this far under the song's loud hits is a hit: what leaks into the drums where there are none
APART_S = 0.1  # a drum's hits are at least this far apart (a loud kick wavers within itself)
TOGETHER_S = 0.035  # a boom and a clap this close are one hit
ON_SLOT = 0.36  # a hit belongs to the sixteenth it is this close to (in sixteenths)
BAR_HITS = 3  # a bar with this many has drums
CORE = 0.5  # the pattern: the sixteenths most of those bars have a hit on
MIN_BARS = 8  # fewer than this: no beat to speak of
DEMBOW = 0.6  # the 3+3+2: this share of the bars have both its sixteenths off the beat
LIKE = 0.6  # the bars must play the pattern this much, on the whole
STOP_SLOTS = 3  # the drums stop when this many sixteenths pass without a hit where the pattern has STOP_HITS
STOP_HITS = 2
AROUND = 8  # what a bar should play is what this many bars on either side of it do
NEW_HITS = 3  # …or a fill plays this many hits the pattern hasn't, in half a bar


@dataclass
class Groove:
    t: np.ndarray  # every hit of the drums (s)
    boom: np.ndarray  # is it one?
    clap: np.ndarray
    vel: np.ndarray  # 0..1
    bars: list[tuple[float, float]] = field(default_factory=list)  # where the drums play, bar by bar
    fills: list[tuple[float, float]] = field(default_factory=list)  # from the break in the pattern to the bar line
    booms: np.ndarray | None = None  # the pattern: per sixteenth, the share of the bars with a boom there
    claps: np.ndarray | None = None

    def within(self, a: float, b: float) -> list[tuple[float, bool, bool, float]]:
        k = np.flatnonzero((self.t >= a - 0.03) & (self.t < b - 0.03))
        return [(float(self.t[i]), bool(self.boom[i]), bool(self.clap[i]), float(self.vel[i])) for i in k]


def _hits(level: np.ndarray, times: np.ndarray, fps: float, jump: float, near: float):
    """One band's hits: when each starts, how loud it gets, and how hard against those around it."""
    from scipy.ndimage import minimum_filter1d
    from scipy.signal import find_peaks

    w = max(2, int(RISE_S * fps))
    up = level - minimum_filter1d(level, w, origin=(w - 1) // 2)
    look = max(1, int(0.03 * fps))
    peaks, _ = find_peaks(np.where(up >= jump, up, 0), distance=max(1, int(APART_S * fps)))
    if not len(peaks):
        return np.zeros(0), np.zeros(0), np.zeros(0)
    loud = np.array([level[p : p + look].max() for p in peaks])
    ok = loud >= np.percentile(loud, 95) - FLOOR_DB
    peaks, loud = peaks[ok], loud[ok]
    at = times[peaks]
    lo, hi = np.searchsorted(at, at - LOCAL_S), np.searchsorted(at, at + LOCAL_S)
    ref = np.array([np.percentile(loud[a:b], 85) for a, b in zip(lo, hi)])
    ok = loud >= ref - near
    start = []
    for p in peaks[ok]:  # it starts where it is halfway up
        q = p
        half = level[p : p + look].max() - jump
        while q > 0 and p - q < w and level[q - 1] > half:
            q -= 1
        start.append(times[q])
    return np.array(start), loud[ok], np.clip(1 - (ref - loud)[ok] / (1.6 * near), 0.3, 1.0)


def hits(drums: np.ndarray, sr: int) -> Groove:
    """Every boom and clap in a separated drum track."""
    from scipy.signal import stft

    y = np.asarray(drums, np.float32)
    f, t, Z = stft(y, sr, nperseg=512, noverlap=512 - HOP)
    power = np.abs(Z) ** 2
    fps = sr / HOP
    band = {n: 10 * np.log10(power[(f >= a) & (f < b)].sum(0) + 1e-9) for n, (a, b) in (("low", LOW), ("crack", CRACK))}
    bt, _, bv = _hits(band["low"], t, fps, JUMP_DB["low"], NEAR_DB["low"])
    ct, _, cv = _hits(band["crack"], t, fps, JUMP_DB["crack"], NEAR_DB["crack"])
    rows = [(x, True, False, v) for x, v in zip(bt, bv)]
    for x, v in zip(ct, cv):
        k = int(np.argmin(np.abs(bt - x))) if len(bt) else -1
        if k >= 0 and abs(bt[k] - x) < TOGETHER_S:
            rows[k] = (min(rows[k][0], x), True, True, max(rows[k][3], v))
        else:
            rows.append((x, False, True, v))
    rows.sort()
    cols = list(zip(*rows)) if rows else [[], [], [], []]
    return Groove(np.array(cols[0], float), np.array(cols[1], bool), np.array(cols[2], bool), np.array(cols[3], float))


def read(g: Groove, bars: list[tuple[float, float]]) -> Groove | None:
    """The pattern those hits play over the song's bars, and where it breaks; None when there is none."""
    grid = np.zeros((len(bars), 2, SLOTS))
    for k, (a, b) in enumerate(bars):
        for t, boom, clap, _ in g.within(a, b):
            x = (t - a) / (b - a) * SLOTS
            s = int(round(x))
            if 0 <= s < SLOTS and abs(x - s) <= ON_SLOT:
                grid[k, 0, s] = max(grid[k, 0, s], boom)
                grid[k, 1, s] = max(grid[k, 1, s], clap)
    every = grid.max(1)
    there = every.sum(1) >= BAR_HITS
    if there.sum() < MIN_BARS:
        return None
    share = grid[there].mean(0)
    core = every[there].mean(0) >= CORE
    if core.sum() < BAR_HITS or not (share[1] >= CORE).any():
        return None
    like = [(row * core).sum() / core.sum() for row in every[there]]
    if np.mean(like) < LIKE:
        return None
    fills = []
    for k in np.flatnonzero(there):
        a, b = bars[k]
        near = every[max(k - AROUND, 0) : k + AROUND + 1][there[max(k - AROUND, 0) : k + AROUND + 1]]
        core = near.mean(0) >= CORE  # (a song's last chorus may have a beat of its own)
        row, at = every[k], None
        for s in range(SLOTS):
            e = s
            while e < SLOTS and not row[e]:
                e += 1
            if s >= 4 and e < SLOTS and e - s >= STOP_SLOTS and core[s:e].sum() >= STOP_HITS and row[e:].sum() >= 2:
                at = s
                break
        if at is None and (row[8:] * ~core[8:]).sum() >= NEW_HITS:
            at = 8 + int(np.flatnonzero(row[8:] * ~core[8:])[0])
        if at is not None:
            fills.append((a + at * (b - a) / SLOTS, b))
    g.bars = [bars[k] for k in np.flatnonzero(there)]
    g.fills, g.booms, g.claps = fills, share[0], share[1]
    return g


GENRES = ("reggaeton", "hiphop")
UNSURE = ("", "pop")  # …and what is called this may be reggaeton all the same: when its drums play the dembow


def leads(g: Groove | None, genre: str) -> bool:
    """Are this song's drums its show? (A club track's beat is a grid, and its synths are what you hear.)"""
    if g is None:
        return False
    either = np.maximum(g.booms, g.claps)
    return genre in GENRES or genre in UNSURE and any(min(either[k + 3], either[k + 6]) >= DEMBOW for k in (0, 8))


def starts(y: np.ndarray, sr: int) -> float:
    """When the drums start to play, in seconds: from there on they are about as loud as in the rest of the song."""
    n = len(y) // sr
    if n < 8:
        return 0.0
    db = 10 * np.log10((np.asarray(y[: n * sr], float).reshape(n, sr) ** 2).mean(1) + 1e-12)
    on = db > np.percentile(db, 90) - 22
    return float(next((k for k in range(n - 4) if on[k] and on[k : k + 4].mean() >= 0.75), 0))


def load(path: str | Path | None, bars: list[tuple[float, float]]) -> Groove | None:
    """A song's drums, when they were separated and play a pattern."""
    from amadeus.audio import stems

    try:
        drums = stems.cached_part(path, "drums") if path else None
    except (OSError, ValueError):
        return None
    return read(hits(np.asarray(drums), stems.STEM_SR), bars) if drums is not None and len(drums) else None
