"""The steps of a riff: every note, stab and stutter of a drop's synth, where it sounds, to about 10 ms.

The separated parts can't give these: a hard, knocking or tearing synth is split over drums, bass and "other", so its
notes are in none of them. They are measured here on the whole recording instead: where the sound above the bass
suddenly gets brighter or louder, close together (a stutter in thirty-seconds is two steps 58 ms apart at 128 BPM).
A step near a thirty-second of the beat grid is put on it; any other stays where it was heard.

A riff is more than notes: a bar with steps where a kick, clap or hat pattern has none (`riffs`). Only those bars play
step by step; a drop that simply thumps keeps its own looks.

Used by both timecode shows: Amadeus' own (engine/timecode.py) and the one from Astra's cue lists (timecode/hard.py)."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np

SR = 22050
HOP, WIN = 88, 512  # 4 ms, 23 ms
BAND = (200.0, 8000.0)  # above the bass: its long notes would hide the steps
TONES = (200.0, 3000.0)
LAG = 3  # brighter than this many hops ago
APART_S = 0.045  # two steps are at least this far apart
STRONG = 0.28  # a step rises at least this much of the strongest one around it (AROUND_S either side)
AROUND_S = 1.9
SNAP_S = 0.018
KICK_NEAR = 0.2  # beats: a kick this close to a step is that step
OVER = 0.45  # a step is over when its sound sank to this share of its top


@dataclass
class Steps:
    t: np.ndarray  # where it starts
    dur: np.ndarray  # how long it sounds
    high: np.ndarray  # how high it is, 0..1 within its stretch
    vel: np.ndarray  # how hard, 0..1

    def within(self, a: float, b: float) -> list[tuple[float, float, float, float]]:
        k = np.flatnonzero((self.t >= a - 0.02) & (self.t < b - 0.02))
        return [(float(self.t[i]), float(self.dur[i]), float(self.high[i]), float(self.vel[i])) for i in k]

    def with_kicks(self, kicks, beat: float) -> Steps:
        """…and the bare kicks: a low blow with nothing above it is a step too (a riff's boom)."""
        t = np.asarray(kicks, float)
        if not len(t):
            return self
        gap = np.min(np.abs(t[:, None] - self.t[None, :]), axis=1) if len(self.t) else np.full(len(t), 9.0)
        t = t[gap > KICK_NEAR * beat]
        n = len(t)
        rows = (self.t, t), (self.dur, np.full(n, 0.5 * beat)), (self.high, np.zeros(n)), (self.vel, np.ones(n))
        order = np.argsort(np.concatenate(rows[0]))
        return Steps(*(np.concatenate(r)[order] for r in rows))


def _spectra(y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    n = max((len(y) - WIN) // HOP, 0)
    f, w = np.fft.rfftfreq(WIN, 1 / SR), np.hanning(WIN).astype(np.float32)
    mag = np.zeros((n, len(f)), np.float32)
    for k in range(0, n, 4096):  # (a whole song at once would take a lot of memory)
        at = np.arange(WIN)[None, :] + HOP * np.arange(k, min(k + 4096, n))[:, None]
        mag[k : k + 4096] = np.abs(np.fft.rfft(y[at] * w, axis=1))
    return f, mag


def measure(y: np.ndarray, t0: float, beats: np.ndarray) -> Steps:
    """The steps in a stretch of the recording (`y`, mono at SR, starting at `t0`)."""
    f, mag = _spectra(y)
    none = np.zeros(0)
    if len(mag) < 50:
        return Steps(none, none, none, none)
    m = mag[:, (f >= BAND[0]) & (f <= BAND[1])]
    loud = np.log1p(200 * m / (float(np.percentile(m, 99.9)) + 1e-9))
    rise = np.zeros(len(m))
    rise[LAG:] = np.maximum(loud[LAG:] - loud[:-LAG], 0).sum(1)
    env = np.sqrt((m**2).sum(1))
    r = int(APART_S * SR / HOP)
    wide = int(AROUND_S * SR / HOP)
    pad = np.pad(rise, r)
    near = np.lib.stride_tricks.sliding_window_view(pad, 2 * r + 1).max(1)
    blocks = np.array([rise[max(k - wide, 0) : k + wide].max() for k in range(0, len(rise), 50)])
    around = np.repeat(blocks, 50)[: len(rise)]
    at = np.flatnonzero((rise >= near) & (rise > STRONG * around) & (rise > 1e-6))
    at = at[np.concatenate([[True], np.diff(at) >= r])] if len(at) else at
    # the window's middle is where it hears a sound begin; the rise tops halfway the lag
    t = t0 + (at * HOP + WIN / 2 - LAG * HOP / 2) / SR
    grid = np.concatenate([beats[:-1] + np.diff(beats) * q / 8 for q in range(8)]) if len(beats) > 1 else none
    grid.sort()
    if len(grid):
        k = np.clip(np.searchsorted(grid, t), 1, len(grid) - 1)
        close = np.where(np.abs(grid[k - 1] - t) < np.abs(grid[k] - t), grid[k - 1], grid[k])
        t = np.where(np.abs(close - t) <= SNAP_S, close, t)
    dur, high = np.zeros(len(at)), np.zeros(len(at))
    tone = (f >= TONES[0]) & (f <= TONES[1])
    for i, k in enumerate(at):
        stop = at[i + 1] if i + 1 < len(at) else min(k + int(0.6 * SR / HOP), len(env))
        body = env[k:stop]
        top = int(np.argmax(body[: int(0.05 * SR / HOP) + 1])) if len(body) else 0
        gone = np.flatnonzero(body[top:] < OVER * body[top]) if len(body) else []
        dur[i] = ((top + gone[0]) if len(gone) else len(body)) * HOP / SR
        s = mag[k + 2 : max(min(k + 14, stop), k + 3)][:, tone].sum(0)
        high[i] = np.log2(max(float((s * f[tone]).sum() / (s.sum() + 1e-9)), 1.0))
    if len(high):
        lo, hi = np.percentile(high, [8, 92])
        high = np.clip((high - lo) / max(hi - lo, 1e-6), 0, 1)
    return Steps(t, dur, high, np.clip(rise[at] / np.maximum(around[at], 1e-9), 0, 1))


@lru_cache(maxsize=4)
def _sound(path: str, changed: int) -> np.ndarray:
    import soundfile as sf
    from scipy.signal import resample_poly

    x, sr = sf.read(path, dtype="float32", always_2d=True)
    g = np.gcd(sr, SR)
    return resample_poly(x.mean(1), SR // g, sr // g).astype(np.float32)


def load(path: str | Path | None, a: float, b: float, beats) -> Steps:
    """The steps between two times of a recording; none when it can't be read."""
    none = np.zeros(0)
    try:
        p = Path(path)
        y = _sound(str(p), p.stat().st_mtime_ns)
    except (OSError, RuntimeError, TypeError):
        return Steps(none, none, none, none)
    lo = max(a - 0.1, 0.0)
    return measure(y[int(lo * SR) : int((b + 0.1) * SR)], int(lo * SR) / SR, np.asarray(beats, float))


ON_GRID = 0.12  # a riff is programmed: its steps are this close to a thirty-second (in thirty-seconds)…
GRID_SHARE = 0.9  # …at least this share of them
ODD = (1, 4)  # a riff's bar has this many steps between the sixteenths: its stutters
RIFF_STEPS = (6, 20)
SAME, SAME_NEAR = 0.7, 4  # it comes back: another bar this near has the same steps, for this share
RIFF_NEAR, RIFF_SHARE = 2, 0.5  # a bar belongs to it when this share of the bars around it are such bars
RIFF_BARS = 3  # …and a drop has at least this many of them


def places(s: Steps, a: float, b: float) -> tuple[np.ndarray, float]:
    """A bar's steps on its thirty-seconds (32 × 0/1), and the share that is on them."""
    at = (np.array([x[0] for x in s.within(a, b)]) - a) / (b - a) * 32
    grid = np.zeros(33)
    if not len(at):
        return grid[:32], 0.0
    on = np.abs(at - np.round(at)) < ON_GRID
    grid[np.round(at[on]).astype(int)] = 1
    return grid[:32], float(on.mean())


def riff_bars(s: Steps, bars: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """The bars of a drop that belong to a programmed riff with stutters, which the lights play note for note: the
    same stutter in the same place, again and again. A fill, a roll, a voice or a distorted kick isn't one."""
    got = [places(s, a, b) for a, b in bars]
    odd = [np.where(np.arange(32) % 2, g, 0) for g, _ in got]
    good = []
    for k, (g, on) in enumerate(got):
        near = [j for j in range(max(k - SAME_NEAR, 0), min(k + SAME_NEAR + 1, len(bars))) if j != k]
        same = max((float((g * got[j][0]).sum() / max(np.maximum(g, got[j][0]).sum(), 1)) for j in near
                    if (odd[k] * odd[j]).any()), default=0.0)  # fmt: skip
        good.append(on >= GRID_SHARE and ODD[0] <= odd[k].sum() <= ODD[1] and same >= SAME
                    and RIFF_STEPS[0] <= g.sum() <= RIFF_STEPS[1])  # fmt: skip
    if sum(good) < RIFF_BARS:
        return []
    around = [np.mean(good[max(k - RIFF_NEAR, 0) : k + RIFF_NEAR + 1]) for k in range(len(bars))]
    out = [k for k, x in enumerate(around) if x >= RIFF_SHARE]
    # (it starts and ends on a bar that is the riff itself, not on its neighbour)
    keep = [k for k in out if good[k] or (k - 1 in out and k + 1 in out)]
    return [bars[k] for k in keep] if len(keep) >= RIFF_BARS else []


# ------------------------------------------------------------------ the lights play it

WAYS = ("pitch", "walk", "sides", "all")  # who plays the next step
STUTTER = 0.16  # steps this close (beats) are a stutter
BOOM = 0.7  # a step with this much silence after it (beats) is a boom: everybody, and it rings
SHOWN = 0.62  # a step is lit for at most this share of the time to the next: the dark between them is the rhythm


def play(s: Steps, a: float, end: float, groups: list[list[str]], beat: float, way: str = "pitch") -> list[dict]:
    """Every step of a stretch as hits: `who` (light ids), when, how long, and what it is ("boom", "stutter",
    "step"). A stutter jumps between the two halves of the heads, so each blow is seen; a boom is everybody."""
    got, n, out = s.within(a, end), len(groups), []
    every = [i for g in groups for i in g]
    halves = [[i for g in groups[::2] for i in g], [i for g in groups[1::2] for i in g]] if n > 1 else [every, every]
    walk = list(range(n)) + list(range(n - 2, 0, -1))
    turn = at = 0
    for k, (t, dur, high, _) in enumerate(got):
        room = (got[k + 1][0] if k + 1 < len(got) else end) - t
        before = t - got[k - 1][0] if k else 9.0
        if min(room, before) < STUTTER * beat:
            what, who = "stutter", halves[turn % 2]
            turn += 1
        elif room > BOOM * beat:
            what, who, turn = "boom", every, 0
        else:
            what, turn = "step", 0
            g = {"pitch": int(round(high * (n - 1))), "walk": walk[at % max(len(walk), 1)] if walk else 0}.get(way, 0)
            who = halves[at % 2] if way == "sides" else every if way == "all" or n < 3 else groups[g]
            if way in ("pitch", "walk") and n > 3:  # (many heads: two pairs a step)
                who = [*who, *groups[(g + n // 2) % n]]
            at += 1
        hold = max(min(dur, SHOWN * room), 0.03)
        ring = min(1.2 * beat, room - hold - 0.03) if what == "boom" else min(0.3 * room, room - hold - 0.03)
        out.append({"t": t, "who": who, "hold": hold, "rel": max(ring, 0.0), "what": what})
    return out
