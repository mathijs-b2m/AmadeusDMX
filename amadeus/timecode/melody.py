"""Where a track's melody leads, and its notes: the synth line or the stabs you would hum, bar by bar.

Read from the separated melodic part ("other": the synths, without drums, bass and voice), as steps where they sound
(timecode/steps.py). The note model misses the squeals and stabs of club music (none of the riff of Showtek's FTS);
their steps are plain. What makes them a melody and not a wash of noise or a pad is that they come back: a bar whose
notes fall on the places another bar near it has too.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from pathlib import Path

import numpy as np

from amadeus.timecode import steps as steplib
from amadeus.timecode import turns as turnlib

GRID = 32  # a bar's thirty-seconds
NOTES = (4, 18)  # a bar of melody has this many
VEL = 0.35  # a note is at least this strong
SAME, NEAR = 0.65, 4  # it comes back: a bar this near shares this much of its places
WITHIN = 0.8  # …or this much of its places are a motif's (under the kicks a few of its notes are lost)
SEEN = 3  # a motif: a bar that comes back at least this often in the song
AGAIN = 0.8  # in a drop, with room for a note that lands one place off: a bar this near is this much the same…
PHRASE, EVERY = (
    0.72,
    4,
)  # …or two bars in a row are, fours of bars away: a drop's hook takes turns with others
UNDER_DB = 12.0  # it is heard: at most this far under the song's loud melodic bars
RUN_BARS = 2  # it leads for at least this many bars; one bar that varies between them belongs to it


CHANT_OVER_DB, CHANT_WITH_DB = 6.0, 0.0  # a voice in a rhythm leads where it is this much over the synths, and in the
CHANT_BARS = 4  # bars next to those while it is not under them, for this many bars at least

PULSE_HZ = (20.0, 110.0)  # a buzzing synth swells this many times a second: faster than any light can be sent
PULSE_SAME, PULSE_DEEP = 0.6, 0.12  # …each swell like the last (correlation), this deep (of its loudness)

TRIPLETS = steplib.TRIPLETS
LOUD_DB = 5.0  # a riff's own notes: this close to its loud ones…
SOFT_DB = 11.0  # …and this close: the quicker notes between them. Softer still is the kick leaking in
ON_GRID = 0.1  # a riff's notes sit this near the triplets (of a step); a distorted kick's harmonics fall anywhere
CORE = 0.6  # a note this share of the bars have belongs to the riff, also where a louder sound hides its attack


@dataclass
class Synth:
    """The separated melodic part itself: its sound and every step in it."""

    y: np.ndarray
    sr: int
    steps: steplib.Steps
    more: list = field(default_factory=list)  # the bars that lead in a drop besides `read`'s
    chant: steplib.Steps | None = None  # a voice in a rhythm, and the bars where that is what leads
    chants: list = field(default_factory=list)

    def buzzes(self, t: float, dur: float) -> bool:
        """Does the sound that starts at `t` stutter within itself: a loudness that swells again and again, too fast to
        play as notes (MORTEN's "London": 80 times a second)?"""
        from scipy.signal import butter, sosfiltfilt

        a = int((t + 0.01) * self.sr)
        part = self.y[max(a, 0) : a + int(min(max(dur, 0.08), 0.25) * self.sr)]
        if len(part) < 0.06 * self.sr:
            return False
        nyquist = 0.45 * self.sr
        part = sosfiltfilt(butter(4, [250, min(6000, nyquist)], "band", fs=self.sr, output="sos"), part)
        step = max(int(self.sr / 1000), 1)
        loud = sosfiltfilt(butter(3, 200, "low", fs=self.sr, output="sos"), np.abs(part))[::step][8:-8]
        x, fps = np.arange(len(loud)), self.sr / step
        swell = loud - np.polyval(np.polyfit(x, loud, 2), x)
        if swell.std() < PULSE_DEEP * loud.mean():
            return False
        same = 0.0
        for lag in range(int(fps / PULSE_HZ[1]), min(int(fps / PULSE_HZ[0]), len(swell) * 2 // 3)):
            p, q = swell[lag:], swell[:-lag]
            same = max(same, float((p * q).sum() / np.sqrt((p**2).sum() * (q**2).sum() + 1e-12)))
        return same >= PULSE_SAME

    def level(self, t: float) -> float:
        a = max(int((t + 0.005) * self.sr), 0)
        part = self.y[a : a + int(0.06 * self.sr)]
        return 20 * float(np.log10(np.abs(part).max() + 1e-6)) if len(part) else -120.0

    def turns(self, bars: list[tuple[float, float]]) -> turnlib.Turns:
        """Where a high and a low voice of it take turns (timecode/turns.py)."""
        return turnlib.measure(self.y, self.sr, bars)

    def triplets(self, bars: list[tuple[float, float]]) -> steplib.Steps | None:
        """The notes of a riff in triplets over these bars, without the kicks around them: how strong each is, 1 for
        the riff's own and less for the quick ones between. None when the part hardly plays."""
        rows = []
        for k, (a, b) in enumerate(bars):
            for i in np.flatnonzero((self.steps.t >= a - 0.03) & (self.steps.t < b - 0.03)):
                t = float(self.steps.t[i])
                rows.append((t, float(self.steps.high[i]), self.level(t), k, (t - a) / (b - a) * TRIPLETS))
        if len(rows) < 4 * len(bars):
            return None
        t, high, db, bar, at = (np.array(c, float) for c in zip(*rows))
        near = np.array([np.percentile(db[np.abs(bar - k) <= 2], 85) for k in range(len(bars))])
        soft = db - near[bar.astype(int)]
        loud = soft >= -LOUD_DB
        if loud.sum() < 3 * len(bars):
            return None
        shift = float(np.median(at[loud] - np.round(at[loud])))
        off = np.abs(at - shift - np.round(at - shift))[loud]
        if np.median(off) > ON_GRID:
            return None
        slot = np.round(at - shift).astype(int) % TRIPLETS
        have = np.zeros((len(bars), TRIPLETS), bool)
        have[bar[loud].astype(int), slot[loud]] = True
        core = np.flatnonzero(have.mean(0) >= CORE)
        own = loud | np.isin(slot, core)  # (one of the riff's own that came out softer once is no quick one)
        out = [(x, h, 1.0 if o else 0.4) for x, h, s, o in zip(t, high, soft, own) if s >= -SOFT_DB]
        for k, (a, b) in enumerate(bars):
            for p in core:
                x = a + (p + shift) * (b - a) / TRIPLETS
                if all(abs(x - q[0]) > 0.045 for q in out) and self.level(x) >= near[k] - LOUD_DB:
                    out.append((x, 0.5, 1.0))
        out.sort()
        t, high, vel = (np.array(c, float) for c in zip(*out))
        return steplib.Steps(t, np.full(len(t), 0.05), high, vel)


def places(s: steplib.Steps, a: float, b: float) -> np.ndarray:
    row = np.zeros(GRID, bool)
    t = s.t[(s.t >= a - 0.03) & (s.t < b - 0.03) & (s.vel >= VEL)]
    row[np.clip(np.round((t - a) / (b - a) * GRID).astype(int), 0, GRID - 1)] = True
    return row


def alike(x: np.ndarray, y: np.ndarray) -> float:
    return float((x & y).sum() / max((x | y).sum(), 1))


def again(x: np.ndarray, y: np.ndarray) -> float:
    """How much two bars are the same when a note may land one place off: 1 all of it, 0 no more than chance (full bars
    always have a note nearby)."""

    def share(x, y):
        wide = y.copy()
        wide[1:] |= y[:-1]
        wide[:-1] |= y[1:]
        chance = wide.mean()
        return ((x & wide).sum() / max(x.sum(), 1) - chance) / max(1 - chance, 0.05)

    return float(share(x, y) + share(y, x)) / 2


def returns(rows: list[np.ndarray], ok: np.ndarray) -> list[int]:
    """The bars that come back with a note here and there one place off: near, or as a phrase of two further on."""
    n, out = len(rows), set()
    good = np.flatnonzero(ok)
    for k in good:
        for j in good:
            if j <= k:
                continue
            same = again(rows[k], rows[j])
            if j - k <= NEAR and same >= AGAIN:
                out |= {int(k), int(j)}
            far = (j - k) % EVERY == 0 and j + 1 < n and ok[k + 1] and ok[j + 1] and same >= PHRASE
            if far and again(rows[k + 1], rows[j + 1]) >= PHRASE:
                out |= {int(q) for q in (k, k + 1, j, j + 1)}
    return sorted(out)


def motifs(rows: list[np.ndarray], ok: np.ndarray) -> list[np.ndarray]:
    """The bars that come back most, fullest first."""
    out: list[np.ndarray] = []
    for k in np.flatnonzero(ok):
        same = [rows[j] for j in np.flatnonzero(ok) if alike(rows[k], rows[j]) >= SAME]
        if len(same) >= SEEN and not any(alike(rows[k], m) >= SAME for m in out):
            out.append(np.mean(same, axis=0) >= 0.5)
    return sorted(out, key=lambda m: -m.sum())


def read(s: steplib.Steps, level: np.ndarray, bars: list[tuple[float, float]], mix: steplib.Steps | None = None):
    """(the notes, the stretches where they lead). `level`: the part's loudness per bar (dB); `mix`: the steps of the
    whole recording, for the notes that a kick hid in the separated part."""
    rows = [places(s, a, b) for a, b in bars]
    n = np.array([r.sum() for r in rows])
    ref = np.percentile(level, 90) if len(level) else 0.0
    loud = np.asarray(level) >= ref - UNDER_DB
    ok = loud & (n >= NOTES[0]) & (n <= NOTES[1])
    known = motifs(rows, ok)
    lead = np.zeros(len(bars), bool)
    for k in np.flatnonzero(ok):
        near = [j for j in range(max(k - NEAR, 0), min(k + NEAR + 1, len(bars))) if j != k and ok[j]]
        lead[k] = any(alike(rows[k], rows[j]) >= SAME for j in near) or any(
            (rows[k] & m).sum() >= WITHIN * n[k] for m in known if m.sum() <= 2 * n[k])  # fmt: skip
    for k in range(1, len(bars) - 1):
        if lead[k - 1] and lead[k + 1] and loud[k] and n[k] >= 2:
            lead[k] = True
    # a riff's line ends in a bar where its own notes go on, one or two of them missing (MORTEN's "London", 0:52)
    ends = [k for k in range(1, len(bars)) if lead[k - 1] and not lead[k] and loud[k] and n[k] == NOTES[0] - 1
            and any(not (rows[k] & ~m).any() for m in known)]  # fmt: skip
    lead[ends] = True
    out: list[tuple[float, float]] = []
    count: list[int] = []
    for k in np.flatnonzero(lead):
        a, b = bars[k]
        if out and a - out[-1][1] < 0.05:
            out[-1], count[-1] = (out[-1][0], b), count[-1] + 1
        else:
            out.append((a, b))
            count.append(1)
    out = [x for x, c in zip(out, count) if c >= RUN_BARS]
    t, dur, high, vel = [list(x) for x in (s.t, s.dur, s.high, s.vel)]
    for k in np.flatnonzero(lead) if mix is not None else ():
        a, b = bars[k]
        fits = [m for m in known if (rows[k] & m).sum() >= WITHIN * n[k] and alike(rows[k], m) >= 0.5]
        if not fits:
            continue
        m = max(fits, key=lambda m: m.sum())  # (the fullest: as the riff sounds on its own)
        there = places(mix, a, b)
        for p in np.flatnonzero(m & ~rows[k] & there):
            if rows[k][max(p - 1, 0) : p + 2].any():
                continue
            at = a + p * (b - a) / GRID
            j = int(np.argmin(np.abs(mix.t - at)))
            for row, x in zip((t, dur, high, vel), (mix.t[j], mix.dur[j], 0.5, mix.vel[j])):
                row.append(float(x))
    order = np.argsort(t, kind="stable")
    got = steplib.Steps(*(np.array(x, float)[order] for x in (t, dur, high, vel)))
    return replace(got.only(got.vel >= VEL), moving=tuple(out)), out


def chants(voice: steplib.Steps, level: np.ndarray, under: np.ndarray, bars: list[tuple[float, float]]):
    """(a voice's syllables, the bars where it is the rhythm of the song): the same ones in the same places again, over
    whatever synths there are. `level`, `under`: how loud the voice and the synths are per bar (dB)."""
    notes, spans = read(voice, level, bars)
    has = [any(a - 0.05 <= x and y <= b + 0.05 for a, b in spans) for x, y in bars]
    over = np.asarray(level) - np.asarray(under)
    out: list[tuple[float, float]] = []
    k = 0
    while k < len(bars):
        n = k
        while n < len(bars) and has[n] and over[n] >= CHANT_WITH_DB:
            n += 1
        if n - k >= CHANT_BARS and np.sum(over[k:n] >= CHANT_OVER_DB) >= CHANT_BARS:
            out += bars[k:n]
        k = max(n, k + 1)
    return notes, out


def load(path: str | Path | None, beats, bars: list[tuple[float, float]], mix: steplib.Steps | None = None):
    """A song's melody, when its parts were separated: (the notes, where they lead, the part itself)."""
    from scipy.signal import resample_poly

    from amadeus.audio import stems

    try:
        y = stems.cached_part(path, "other") if path else None
    except (OSError, ValueError):
        y = None
    if y is None or not len(y) or not bars:
        return None, [], None
    y = np.asarray(y, np.float32)
    sr = stems.STEM_SR

    def loudness(y):
        return np.array([20 * np.log10(np.sqrt(np.mean(y[int(a * sr) : max(int(b * sr), int(a * sr) + 1)] ** 2)) + 1e-6)
                         if int(a * sr) < len(y) else -120.0 for a, b in bars])  # fmt: skip

    def heard_in(y):
        fine = resample_poly(y, steplib.SR // g, sr // g).astype(np.float32)
        return steplib.measure(fine, 0.0, np.asarray(beats, float))

    g = int(np.gcd(sr, steplib.SR))
    level, own = loudness(y), heard_in(y)
    heard = own if own.heard is None else replace(own, t=own.heard)
    rows = [places(own, a, b) for a, b in bars]
    n = np.array([r.sum() for r in rows])
    ok = (level >= np.percentile(level, 90) - UNDER_DB) & (n >= NOTES[0]) & (n <= NOTES[1])
    more = [bars[k] for k in returns(rows, ok)]
    try:
        voice = stems.cached_part(path, "vocals")
    except (OSError, ValueError):
        voice = None
    chant, where = None, []
    if voice is not None and len(voice):
        voice = np.asarray(voice, np.float32)
        chant, where = chants(heard_in(voice), loudness(voice), level, bars)
    return *read(own, level, bars, mix), Synth(y, sr, heard, more, chant, where)
