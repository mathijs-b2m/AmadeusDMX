"""A synth chopped into triplets, alone: the stutter of a melodic techno lead after the drums have dropped out.

"Syren" (Adam Sellouk's remix) comes back after its build with one, at 1:52.8 (2026-12-28): the lead cut into thirds
of a beat, some of them left out, some hit harder. Nothing on the show's grid (beats, eighths, sixteenths) lands on it,
so a chase in time runs through it. Here every chop is found in the separated synths, with how hard it is struck and
how long it sounds.

Two things make it one:

- the chops fall in thirds of a beat: a lead gated in eighths or sixteenths is on the grid, and the show plays that;
- the drums are silent under it. Triplets under a kick are another thing: whole hardstyle and psytrance tracks run on
  them (29 of 240 tracks, up to minutes on end), and there the kick is what the lights play.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from amadeus.audio.speedup import HOP, onsets

VERSION = 1
STRONG = 0.4  # a chop: an onset at least this strong against the strong ones around it
AROUND_S = 6.0
NEAR_S = 0.09  # two onsets closer than this are one chop
GAP_S = 1.3  # chops further apart than this aren't one passage
ALONE_DB, ALONE_S = 12.0, 0.4  # the drums are at least this far under the synth, over this long either side
THIRDS = 0.7  # how sharply the chops fall on a grid of a third of a beat (1: all exactly; at random: ~0.2)…
QUARTERS = 0.6  # …and at most this sharply on one of a quarter: eighths and sixteenths are no triplets
MIN_CHOPS, MIN_BEATS = 14, 7  # a passage has at least this many, over at least this long
OFF_DB = 6.0  # a chop lets go where the synth has fallen this far from its peak


def _db(x: np.ndarray, frames: int) -> np.ndarray:
    """Loudness every HOP, each over this many hops around it."""
    n = len(x) // HOP
    p = (x[: n * HOP].reshape(n, HOP) ** 2).mean(1)
    return 10 * np.log10(np.convolve(p, np.ones(frames) / frames, "same") + 1e-10)


def find(x: np.ndarray, drums: np.ndarray, sr: int, beats: np.ndarray) -> list[dict]:
    """The passages chopped into triplets in a synth part (mono), its drums silent: {"at": times, "s": how hard 0..1,
    "off": where each chop lets go}, in seconds."""
    beats = np.asarray(beats, float)
    if len(beats) < 8 or len(x) < 4 * sr:
        return []
    fps = sr / HOP
    wide = int(2 * ALONE_S * fps)
    alone = _db(x, wide) - _db(drums, wide) >= ALONE_DB
    if not alone.any():
        return []
    t, s = onsets(x, sr)
    if len(t) < MIN_CHOPS:
        return []
    loud = np.array([np.percentile(s[np.abs(t - q) < AROUND_S / 2], 90) for q in t])
    f = np.minimum((t * fps).astype(int), len(alone) - 1)
    keep = (s >= np.maximum(STRONG * loud, 0.25 * float(np.percentile(s, 97)))) & alone[f]
    t, s, loud = t[keep], s[keep], loud[keep]
    kept: list[int] = []
    for k in range(len(t)):
        if not kept or t[k] - t[kept[-1]] >= NEAR_S:
            kept.append(k)
    t, s, loud = t[kept], s[kept], loud[kept]
    if len(t) < MIN_CHOPS:
        return []
    # (the tempo only: the beats themselves can be off after a part that left the grid, like a speed-up)
    beat = float(np.median(np.diff(beats)))
    db = _db(x, 2)
    out = []
    for run in np.split(np.arange(len(t)), np.flatnonzero(np.diff(t) > GAP_S) + 1):
        at = t[run]
        if len(run) < MIN_CHOPS or at[-1] - at[0] < MIN_BEATS * beat:
            continue
        thirds, quarters = (float(np.abs(np.exp(2j * np.pi * at / (beat / n)).mean())) for n in (3, 4))
        if thirds < THIRDS or quarters > QUARTERS:
            continue
        off = []
        for k, q in enumerate(at):
            until = min(at[k + 1] if k + 1 < len(at) else q + beat, q + 2 * beat)
            seg = db[int(q * fps) : max(int(until * fps), int(q * fps) + 2)]
            top = int(np.argmax(seg))
            low = np.flatnonzero(seg[top:] < seg[top] - OFF_DB)
            off.append(round(float(q + (top + low[0]) / fps if len(low) else until), 4))
        hard = np.clip(s[run] / np.maximum(loud[run], 1e-9), 0, 1)
        out.append({"at": np.round(at, 4).tolist(), "s": [round(float(v), 2) for v in hard], "off": off})
    return out


def chops(a) -> list[dict]:
    """The track's triplet passages (`find`), from its separated synths and drums; none when not separated yet."""
    from amadeus.audio import stems

    if not getattr(a, "path", "") or not Path(a.path).is_file():
        return []
    try:
        x, drums = (stems.cached_part(Path(a.path), n) for n in ("other", "drums"))
    except (OSError, ValueError):
        return []
    if x is None or drums is None:
        return []
    n = min(len(x), len(drums))
    return find(x[:n], drums[:n], stems.STEM_SR, a.beats)
