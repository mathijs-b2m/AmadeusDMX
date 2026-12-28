"""The bow strokes of a score: which attacks of the strings a calm show plays as accents, and on which lights.

The reading (reading.py) says where strings lead or drive the music; the attacks themselves are the measured ones
(audio/hits.py), so an accent lands where the bow does. Each takes one group of lights (mirrored pairs), placed by
its pitch: a run walks across the rig instead of one light blinking, and no light is hit again within AGAIN_S. A
soft or sustained part has few attacks, so it stays the calm it is."""

from __future__ import annotations

import re

import numpy as np

STRINGS = re.compile(r"violin|viola|cell[oi]|string|fiddle|contrabass|double.?bass|bowed|pizzicato|spiccato", re.I)
APART_S = 0.11  # two accents are at least this far apart
AGAIN_S = 0.45  # a light isn't hit again within this
FROM = (0.5, 0.22)  # an attack this strong is played (in the calmest part, in the most driving one)
WORK_MIN = 0.28  # a phrase with less energy and drive than this has none
BIG = 1.25  # an attack this much stronger than those around it is a big one: two groups
AROUND_S = 3.0
LEVEL = (0.55, 1.0)  # how high an accent comes up, the calmest part, a driving one
RING_S = (0.45, 1.2)  # how long it lets go
BUSY_S = 1.2  # the glow makes room for this long around the accents
BUSY = 1.6  # accents a second that ask for all the room


def strings_in(reading: dict) -> set[str]:
    """The voices that are strings."""
    return {v["id"] for v in reading["voices"] if STRINGS.search(v["instrument"])}


def work(reading: dict, p: dict, bowed: set[str]) -> float:
    """How hard the strings work in a phrase, 0..1; 0: they don't lead or drive it."""
    leads = p["leads"] or reading["movements"][p["of"]]["leads"]
    drives = [q["drive"] for q in reading["rhythms"]
              if q["t"] < p["end"] - 0.2 and q["end"] > p["t"] + 0.2 and bowed & set(q["voices"])]  # fmt: skip
    if not drives and not bowed & set(leads):
        return 0.0
    w = 0.5 * p["energy"] + 0.5 * max(drives, default=0.5 * p["energy"])
    return w if w >= WORK_MIN else 0.0


def accents(reading: dict, hits, n: int, push: float = 0.5) -> list[dict]:
    """The accents, each with its time, level, ring and groups (of `n`, 0 = the rig's outside)."""
    bowed = strings_in(reading)
    if hits is None or not len(hits) or not bowed or n < 1:
        return []
    t, s, pitch = (np.asarray(x, float) for x in (hits.t, hits.strength, hits.pitch))
    order = np.argsort(t)
    t, s, pitch, decay = t[order], s[order], pitch[order], np.asarray(hits.decay, float)[order]
    out: list[dict] = []
    free = np.full(n, -9.0)  # when each group was last hit
    was = -9.0
    for p in reading["phrases"]:
        w = work(reading, p, bowed)
        if not w:
            continue
        k = np.flatnonzero((t >= p["t"] - 0.02) & (t < p["end"] - 0.02))
        need = FROM[0] + (FROM[1] - FROM[0]) * min(w * (0.7 + 0.6 * push), 1.0)
        k = k[s[k] >= need]
        if not len(k):
            continue
        lo, hi = np.percentile(pitch[k], [10, 90])
        for i in k:
            if t[i] - was < APART_S:
                continue
            can = np.flatnonzero(t[i] - free >= AGAIN_S)
            if not len(can):
                continue
            near = np.abs(t - t[i]) <= AROUND_S
            big = s[i] >= BIG * np.median(s[near])
            at = float(np.clip((pitch[i] - lo) / max(hi - lo, 1e-6), 0, 1)) * (n - 1)
            mine = sorted(can, key=lambda g: (abs(g - at), free[g], g))[: 2 if big and n > 2 else 1]
            free[mine] = was = float(t[i])
            level = LEVEL[0] + (LEVEL[1] - LEVEL[0]) * min(1.5 * w, 1.0)
            out.append({"t": round(float(t[i]), 3), "level": round(1.0 if big else level, 3), "big": bool(big),
                        "ring": round(float(np.clip(2.0 * decay[i], *RING_S)), 3),
                        "groups": [int(g) for g in mine]})  # fmt: skip
    return out


def room(accents: list[dict], ts: np.ndarray) -> np.ndarray:
    """How much room the accents ask of the glow over time, 0..1: none where there are none."""
    if not accents:
        return np.zeros(len(ts))
    t = np.array([a["t"] for a in accents])
    grid = np.arange(0.0, ts[-1] + 0.2, 0.1)
    count = np.histogram(t, np.append(grid, grid[-1] + 0.1))[0].astype(float)
    w = np.hanning(int(2 * BUSY_S / 0.1) + 3)
    rate = np.convolve(count, w / w.sum(), "same") / 0.1
    return np.interp(ts, grid, np.clip(rate / BUSY, 0, 1))


def ring(x):
    """How an accent sounds: held a moment, then let go (`x`: 0 at the attack, 1 when it is over)."""
    return np.clip((1 - x) / 0.85, 0, 1) ** 1.3
