"""Rhythm, read from the analysis: the patterns a drum keeps coming back to, how much the music swings, and how many
beats its bars count. What genres from all over the world are told apart by, where the tempo can't tell them.

**Patterns.** A drum's hits are counted in cells of one or more beats, each cut into 16ths (or another grid): per
slot, the share of the drum's hits that land there. A rhythm is a template over those slots: the slots it plays
(the weakest of them counts) minus the slots it never plays. Reggaeton's dembow (amadeus/audio/dembow.py) is the
snare on the 4th and the 7th 16th of a two-beat cell, never on the 3rd (a backbeat) and seldom on the other off-16ths.
A new rhythm is a new entry in TEMPLATES. Every alignment of the cell (it may start on any beat) is tried.

**Swing.** Where the hats' (and the shakers') off-beat notes land: the "and" of the beat halfway (straight, 0.5) or
two thirds of the way (a triplet's swing, 0.67); likewise the 16th between the beat and its "and". Afrobeats' and
amapiano's shakers swing their 16ths, a shuffle swings its 8ths. `swing8`, `swing16` are those positions (0.5–0.75).
`triplets` is the share of the hats' notes that sit nearer a triplet than a 16th: music counted in threes within
the beat (12/8, a compound feel: much of West African music, Arabic 6/8 rhythms). Kept with the genre call's facts,
not played on yet: over 579 cached tracks the hats' onsets gave a click track and some straight techno a swing, and a
track counted at half its tempo has its beat where the "and" should be.

**Bars.** Whether the music repeats every three beats or every four (a waltz, a ranchera, a vals: three):
`bar_beats`, from how alike each beat is to the beat three and four beats on, and which one the kick accents.
The show still counts four beats to a bar everywhere (its phrases, its bars); this is the fact it will count by.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from amadeus.audio.model import Analysis

EMPTY = np.zeros(0), np.zeros(0)


@dataclass(frozen=True)
class Template:
    """A rhythm over the slots of a cell: the voices it is heard in, the cell, the slots it plays and the slots it
    doesn't (each with its weight)."""

    voices: tuple[str, ...]
    on: tuple[int, ...]  # the slots it plays: the weakest of them counts
    against: tuple[tuple[int, float], ...] = ()  # (slot, weight): what it doesn't play
    cell_beats: int = 2
    steps: int = 8

    def score(self, h: np.ndarray) -> float:
        if not h.any():
            return 0.0
        return float(min(h[list(self.on)]) - sum(w * h[k] for k, w in self.against))


TEMPLATES = {
    # Reggaeton: the snare 3+3+2 in two beats (on the 4th and 7th 16th; not the 3rd, which is a backbeat's)
    "dembow": Template(("snare",), on=(3, 6), against=((2, 1.0), (1, 0.5), (5, 0.5), (7, 0.5))),
}


def slots(a: Analysis, voices: tuple[str, ...] = ("snare",), cell_beats: int = 2, steps: int = 8, first: int = 0,
          min_cells: int = 9, min_hits: int = 16):  # fmt: skip
    """The voices' hits in cells of `cell_beats` beats (counted from beat `first`), each cut into `steps`: their times,
    strengths, slot (0..steps-1), and each slot's share of their hits (all zeros when there are too few)."""
    ts = [a.onsets.get(v, EMPTY) for v in voices]
    t = np.concatenate([x[0] for x in ts]) if ts else np.zeros(0)
    s = np.concatenate([x[1] for x in ts]) if ts else np.zeros(0)
    if len(voices) > 1:
        order = np.argsort(t)
        t, s = t[order], s[order]
    cells = a.beats[first::cell_beats]
    if len(cells) < min_cells or len(t) < min_hits:
        return np.zeros(0), np.zeros(0), np.zeros(0, int), np.zeros(steps)
    i = np.searchsorted(cells, t, side="right") - 1
    ok = (i >= 0) & (i < len(cells) - 1)
    i, t, s = i[ok], t[ok], s[ok]
    slot = np.round((t - cells[i]) / (cells[i + 1] - cells[i]) * steps).astype(int) % steps
    return t, s, slot, np.bincount(slot, weights=s, minlength=steps) / max(float(s.sum()), 1e-9)


def pattern(a: Analysis, name: str) -> float:
    """How clearly the track plays the rhythm TEMPLATES[name] (the best alignment of its cell). -1..1, 0 without it."""
    tpl = TEMPLATES[name]
    return max(
        0.0,
        *(tpl.score(slots(a, tpl.voices, tpl.cell_beats, tpl.steps, first)[3]) for first in range(tpl.cell_beats)),
    )


def profile(a: Analysis, voice: str, cell_beats: int = 4, steps: int = 16) -> list[float]:
    """A voice's share per slot of a cell (the alignment where its hits gather most on the cell's first slot): what a
    new template is measured from (`amadeus rhythm TRACK`)."""
    hs = [slots(a, (voice,), cell_beats, steps, first)[3] for first in range(cell_beats)]
    return [round(float(x), 3) for x in max(hs, key=lambda h: h[0])]


def pattern_hits(a: Analysis, voices: tuple[str, ...] = ("snare",), cell_beats: int = 4, steps: int = 16,
                 share: float = 0.1, gap_beats: float = 0.5) -> tuple[np.ndarray, np.ndarray]:  # fmt: skip
    """The voices' hits on the slots their pattern keeps coming back to (a slot with at least `share` of the hits), at
    least `gap_beats` apart (a fill or a ghost note is no part of it): a drum's part, without its noise. Slots on the
    beat are left out where the pattern has others (the beat is the kick's). The alignment of the cell where the
    pattern stands out most is taken. (times, strengths)"""
    best = max((slots(a, voices, cell_beats, steps, first) for first in range(cell_beats)), key=lambda x: x[3].max())
    t, s, slot, h = best
    if not len(t):
        return np.zeros(0), np.zeros(0, np.float32)
    pattern = set(np.flatnonzero(h >= share).tolist())
    on_beat = set(range(0, steps, steps // cell_beats))
    if pattern - on_beat:
        pattern -= on_beat
    beat = float(np.median(np.diff(a.beats))) if len(a.beats) > 1 else 0.5
    kept: list[int] = []
    for k in np.flatnonzero(np.isin(slot, list(pattern))):
        if not kept or t[k] - t[kept[-1]] >= gap_beats * beat:
            kept.append(k)
    return t[kept], np.clip(s[kept], 0, 1).astype(np.float32)


# ---------------------------------------------------------------- swing

SWING_VOICES = ("hat",)  # the hats and the shakers carry the swing (a snare's ghost notes are too few)
SWING_MIN_NOTES = 32  # fewer off-beat notes than this: straight, nothing to tell


def _phases(a: Analysis, voices=SWING_VOICES) -> np.ndarray:
    """Where each of the voices' notes falls within its beat (0..1)."""
    b = a.beats
    if len(b) < 9:
        return np.zeros(0)
    t = np.concatenate([a.onsets.get(v, EMPTY)[0] for v in voices])
    i = np.searchsorted(b, t, side="right") - 1
    ok = (i >= 0) & (i < len(b) - 1)
    p = (t[ok] - b[i[ok]]) / (b[i[ok] + 1] - b[i[ok]])
    # the grid may sit a little before or after the hits (the attack shift): measure from where the notes on the
    # beat land, so a late grid isn't heard as swing
    near = (p + 0.5) % 1.0 - 0.5
    on = near[np.abs(near) < 0.1]
    return (p - (float(np.median(on)) if len(on) >= 8 else 0.0)) % 1.0


def swing(a: Analysis) -> dict:
    """{"swing8", "swing16", "triplets"}: where the "and" of the beat lands (0.5 straight, 0.67 a triplet's swing),
    where the 16th between the beat and its "and" lands within that half beat (likewise), and the share of notes
    nearer a triplet than a 16th."""
    p = _phases(a)
    out = {"swing8": 0.5, "swing16": 0.5, "triplets": 0.0}
    if len(p) < SWING_MIN_NOTES:
        return out
    ands = p[(p > 0.4) & (p < 0.78)]  # the "and", straight or swung (not the 16ths around it)
    if len(ands) >= SWING_MIN_NOTES // 2:
        out["swing8"] = round(float(np.median(ands)), 3)
    half = (p % 0.5) * 2  # within each half beat
    es = half[(half > 0.38) & (half < 0.78)]
    if len(es) >= SWING_MIN_NOTES // 2:
        out["swing16"] = round(float(np.median(es)), 3)
    off = p[(p > 0.08) & (p < 0.92)]  # notes off the beat: on a 16th or on a triplet?
    if len(off):
        d16 = np.min(np.abs(off[:, None] - np.array([0.25, 0.5, 0.75])), axis=1)
        d3 = np.min(np.abs(off[:, None] - np.array([1 / 3, 2 / 3])), axis=1)
        out["triplets"] = round(float(np.mean(d3 < d16 * 0.6)), 2)
    return out


# ---------------------------------------------------------------- bars

BAR_MARGIN = 0.12  # bars of three: the beat three on must be this much more alike than four on …
ACCENT_MARGIN = 0.08  # … and the kick (the low end) accent every third beat by this much more than every fourth
# (measured over 581 cached tracks: one called three, Nu Genea's "Carè". A club track counted at 2/3 of its tempo, 86
# for 128, also repeats every three of its counted beats; its kick, on every one of them, accents none: four)


def _beat_matrix(env: np.ndarray, frames: np.ndarray, beat_len: int, points: int = 12) -> np.ndarray:
    """Per beat, its envelope at `points` evenly spaced moments (beat-locked, so a drifting tempo still lines up)."""
    rows = [env[f : f + beat_len] for f in frames if f + beat_len <= len(env)]
    if not rows:
        return np.zeros((0, points))
    x = np.linspace(0, beat_len - 1, points)
    return np.array([np.interp(x, np.arange(beat_len), r) for r in rows])


def _similarity(m: np.ndarray, lag: int) -> float:
    """How alike the music is `lag` beats on: the correlation of every beat's envelope with the one `lag` on
    (accents count: a loud beat against a soft one is unlike)."""
    if len(m) < 4 * lag + 4:
        return 0.0
    x, y = m[:-lag].ravel(), m[lag:].ravel()
    if x.std() < 1e-9 or y.std() < 1e-9:
        return 0.0
    return float(np.corrcoef(x, y)[0, 1])


def _accent(strength: np.ndarray, period: int) -> float:
    """How much stronger the strongest beat of a `period`-beat bar is than the others (0..1)."""
    n = len(strength) // period * period
    if n < 4 * period:
        return 0.0
    m = strength[:n].reshape(-1, period).mean(axis=0)
    return float((m.max() - np.delete(m, m.argmax()).mean()) / (m.max() + 1e-9))


def bars(a: Analysis) -> dict:
    """{"bar_beats": 3 or 4, "bar3", "bar4"}: how alike the music is 3 and 4 beats on (the low end and the highs, on
    average), and the beats a bar counts."""
    frames = (a.beats * a.fps).astype(int)
    frames = frames[frames >= 0]
    if len(frames) < 24:
        return {"bar_beats": 4, "bar3": 0.0, "bar4": 0.0}
    beat_len = int(round(np.median(np.diff(frames))))
    low = np.maximum(a.bands_db["sub"], a.bands_db["bass"])
    mats = [_beat_matrix(env, frames, beat_len) for env in (low, a.bands_db["high"])]
    sim = {lag: float(np.mean([_similarity(m, lag) for m in mats])) for lag in (3, 4)}
    level = np.array([low[f : f + max(2, beat_len // 3)].max() for f in frames if f < len(low)])
    level = level - level.min()
    three = sim[3] > sim[4] + BAR_MARGIN and _accent(level, 3) > _accent(level, 4) + ACCENT_MARGIN
    return {"bar_beats": 3 if three else 4, "bar3": round(sim[3], 2), "bar4": round(sim[4], 2)}


def feel(a: Analysis) -> dict:
    """Swing and bars together, for the genre call's facts."""
    return {**swing(a), **bars(a)}
