"""The heads play a dubstep wobble (audio/wobble.py): up on one "wub", down on the next, with nothing but their tilt.

Four variations take turns, a new one every WINDOW_BARS bars, taken where the wobble
breaks:

- **groups**: two groups of mirrored pairs, one up while the other is down;
- **cross**: the beams aim across each other, the left half up while the right half is down;
- **together**: every head the same;
- **pairs**: heads two by two, each two in a direction of their own, the next two the other way up.

The pan is set before the wobble starts and stays put in a variation; the light stays on. Each move is sized by what
the head's tilt motor can do between two wubs and leaves just in time to land as the filter opens. Where that would be
a twitch (MIN_DEG: sixteenths on a slow head) the head takes every second wub, still landing on one.
"""

from __future__ import annotations

import bisect

import numpy as np

VERSION = 1
MOVES = ("groups", "cross", "together", "pairs")
WINDOW_BARS = 2  # a variation plays this many bars, then the next one takes over where the wobble breaks…
LONGEST_BARS = 4  # …or, in one that goes on and on, after this many
MIN_WUBS = 3  # a variation plays at least this many wubs: fewer join the one beside them
JOIN_S = 1.5  # two wobbles closer than this are one stretch: the heads stay in place between them
LEAD_IN_S = (0.6, 2.5)  # the heads turn to a wobble's place over this (the further, the longer), to be there at
LEAD_PACE = 0.5  # …its first wub: at this share of the pan's top speed…
REST_S = 4.0  # in a break shorter than this the heads wait where they are, instead of going back and forth
ABOUT_DEG = 100.0  # further round than this the motor takes its own shortest way, not a glide
LEAD_OUT_S = 1.0  # …and back into the show's picture over this
WHEEL_S = 0.9  # a head with a colour wheel is dark this long before and after a wobble: the wheel turns there
TAIL_S = 0.25  # the last wub sounds on this long
MIN_DEG = 12.0  # a smaller move than this looks like a twitch
MAX_DEG = 50.0
TRAVEL = 0.9  # share of the time between two wubs the head may travel in
PUSH = 1.25  # told to go this much further than the motor's estimate: a fast head shows it, a slow one just turns
CROSS_DEG = 32.0
FAN_DEG = 22.0
PAIR_DEG = (30.0, -14.0, 48.0, 6.0)  # pairs: each two's direction, seen from the middle, outside in
# the middle of the swing: the first that fits the room…
CENTRES = (-14.0, -20.0, -26.0, -8.0, 0.0, 10.0, 20.0, 30.0, 40.0, -34.0)
LOW_CENTRES = (30.0, 24.0, 36.0, 42.0, 18.0, 12.0)  # …for a head on the floor: up over the crowd


def plan(runs: list[list[float]], downbeats) -> list[dict]:
    """The wobbles as the show plays them: {"t", "end", "move", "at": the times the filter is open}."""
    down = [float(d) for d in downbeats]
    out: list[dict] = []
    count, since = -1, -99  # (the variation, and the bar it took over in)
    for run in runs:
        for k, t in enumerate(run):
            bar = bisect.bisect_right(down, t + 0.05) - 1
            w = count
            if bar - since >= (LONGEST_BARS if k else WINDOW_BARS):
                count, since = count + 1, bar
                w = count
            fresh = not out or out[-1]["w"] != w or t - out[-1]["at"][-1] > JOIN_S
            if fresh:
                out.append({"w": w, "move": MOVES[count % len(MOVES)], "at": []})
            out[-1]["at"].append(round(float(t), 4))
    kept: list[dict] = []
    for s in out:
        near = bool(kept) and s["at"][0] - kept[-1]["at"][-1] <= JOIN_S
        if near and len(s["at"]) < MIN_WUBS:
            kept[-1]["at"] += s["at"]
        elif near and len(kept[-1]["at"]) < MIN_WUBS:
            kept[-1] = {**s, "at": kept[-1]["at"] + s["at"]}
        else:
            kept.append(s)
    out = [s for s in kept if len(s["at"]) >= MIN_WUBS]
    for k, s in enumerate(out):
        s["t"] = s["at"][0]
        s["end"] = round(s["at"][-1] + TAIL_S, 4)
        if k + 1 < len(out) and out[k + 1]["at"][0] - s["at"][-1] <= JOIN_S:
            s["end"] = out[k + 1]["at"][0]  # (straight on into the next variation)
        del s["w"]
    return out


def stretches(segments: list[dict]) -> list[tuple[float, float]]:
    """From when to when the heads are wobbling, segments that join as one."""
    out: list[list[float]] = []
    for s in segments:
        if out and s["t"] - out[-1][1] < 1e-3:
            out[-1][1] = s["end"]
        else:
            out.append([s["t"], s["end"]])
    return [(a, b) for a, b in out]


def places(xs: list[float]) -> list[tuple[float, float, int]]:
    """Per head (its x): (side −1 left / 0 middle / 1 right, how far out 0..1, its ring counted from the outside)."""
    mid = (min(xs) + max(xs)) / 2
    span = max(max(xs) - mid, 1e-3)
    off = [round(abs(x - mid) / span, 2) for x in xs]
    rings: list[float] = []
    for o in sorted(set(off), reverse=True):
        if not rings or rings[-1] - o > 0.04:
            rings.append(o)
    return [(0.0 if o < 0.02 else float(np.sign(x - mid)), o, int(np.argmin([abs(r - o) for r in rings])))
            for x, o in zip(xs, off)]  # fmt: skip


def part(move: str, side: float, out: float, ring: int, rings: int) -> tuple[float, int]:
    """A head's part in a variation: (its azimuth, 0: up on the first wub / 1: down on it)."""
    right = int(side > 0)
    if move == "together":
        return 0.0, 0
    if move == "cross":
        return -side * CROSS_DEG * (0.5 + 0.5 * out), right
    if move == "groups":  # (one pair of heads: the two are the two groups)
        return side * FAN_DEG * out, ring % 2 if rings > 1 else right
    two = ring // 2
    return side * PAIR_DEG[two % len(PAIR_DEG)], two % 2 if rings > 2 else right


def reach(gap: float, vmax: float, acc: float) -> float:
    """How far a tilt is told to move in `gap` seconds."""
    s = TRAVEL * gap
    return min(PUSH * min(acc * s * s / 4, 0.75 * vmax * s), MAX_DEG)


def landings(at: list[float], vmax: float, acc: float) -> list[float]:
    """The wubs a tilt can land on with a move worth seeing: all of them, or those far enough apart."""
    out = [at[0]]
    for t in at[1:]:
        if reach(t - out[-1] + 0.01, vmax, acc) >= MIN_DEG:
            out.append(t)
    return out


def travel(deg: float, vmax: float, acc: float) -> float:
    """Seconds a move of `deg` takes, from rest to rest."""
    top = vmax * vmax / acc
    return 2 * np.sqrt(deg / acc) if deg <= top else deg / vmax + vmax / acc


def keys(at: list[float], phase: int, vmax: float, acc: float) -> tuple[list[tuple[float, int]], float]:
    """A head's goals in one segment: (when it leaves, 1 up / −1 down), and how far it swings. It is in place for the
    first wub; each move leaves its travel time before the wub it lands on."""
    land = landings(at, vmax, acc)
    gaps = np.diff(land)
    deg = max(reach(float(np.percentile(gaps, 25)), vmax, acc), MIN_DEG) if len(gaps) else MIN_DEG
    way = [1 if (k + phase) % 2 == 0 else -1 for k in range(len(land))]
    need = travel(deg / PUSH, vmax, acc)
    out = [(land[0], way[0])]
    for k in range(1, len(land)):
        out.append((max(land[k] - need, land[k - 1] + 0.02), way[k]))
    return out, deg
