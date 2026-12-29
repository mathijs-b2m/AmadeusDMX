"""One wave of light through the whole rig (timecode shows only): every light plays it, whatever it is and wherever it
hangs, as if the rig were one long strip.

A light has one place in the wave, 0..1, from where it really hangs (`places`), and the crest runs over those places
at one speed. Heads, washes, bars, tubes, wall uplighters: the crest is on all the lights in the same place at once.
Behind the crest the light dies away in a long tail, and the colours lie along it like a spectrum: the brightest one
on the crest, through the accent and the second colour, to the base at the end of the tail. The heads lift their beams
as it passes under them.

- **ways**, one per wave, taking turns: left to right, from the middle out, right to left, from the floor up (a rig
  that is all at one height goes from the middle out instead).
- **in the loud parts** a wave fills the last two bars of eight: once through the rig in the first bar, twice in the
  second, into the next downbeat. The crest wipes away the look that played before it. A more tranquil song
  (`feel`): once a bar, or once in both.
- **in a breakdown** it takes four bars, twice through, and softer.
- **calm music** gets it only in its biggest moments, slowly (CALM_S or more), as a swell in the light that is
  already there: no new colour in a lit beam. The wall uplighters keep to their own slow breathing there.

It stays special: waves are GAP_BARS apart and at most MOST in a song. It never plays over something written for that
very moment (a riser, a landing, a wobble, a riff, a strobe, a blackout: the engine says what is `taken`)."""

from __future__ import annotations

import numpy as np

VERSION = 1
WAYS = ("right", "out", "left", "up")
BARS, SLOW_BARS = 2, 4  # a wave in a loud part, in a breakdown
BLOCK = 8  # it ends with a block of this many bars
GAP_BARS = 16  # from the start of one wave to the start of the next, at least
MOST = 8  # in a song
LOUD = ("drop", "chorus")
SLOW = ("breakdown", "bridge")
STEADY = ("groove", "verse")
SOFT_LEVEL = 0.75  # the crest in a breakdown
FRONT, TAIL = 0.1, 0.6  # the light comes up over this share of the rig, and dies away over this
FLOOR = 0.08  # the washes keep this much light behind the wave (heads and strobes go dark)
WHITE_CREST = 0.45  # how far the accent goes to white on the crest
STOPS = (0.0, 0.14, 0.34, 0.6)  # where along the tail the colours are: crest, accent, second colour, base
LIFT_DEG = 16.0  # the heads lift this far as the crest passes…
LIFT_WIDTH = 0.3  # …within this share of the rig on either side of it
LIFT_FULL_S = 1.8  # a crossing this slow lifts them all the way, a faster one less
LEVEL_M = 1.0  # lights closer than this in height are at one height: no wave upwards
CALM_S, CALM_BARS = 7.0, 4  # calm music: one crossing takes at least this long, whole bars
CALM_MOST, CALM_APART_S = 3, 45.0
CALM_FRONT, CALM_TAIL = 0.45, 0.6
CALM_DIP = 0.4  # the light steps down this much around the swell
CALM_EDGE_S = 2.0  # …fading into and out of it


# ---------------------------------------------------------------- when


def _joined(sections: list[tuple[float, float, str]]) -> list[tuple[float, float, str]]:
    """Sections (start, end, kind) with neighbours of one kind as one."""
    out: list[tuple[float, float, str]] = []
    for a, b, kind in sections:
        if out and out[-1][2] == kind and a - out[-1][1] < 0.1:
            out[-1] = (out[-1][0], b, kind)
        else:
            out.append((a, b, kind))
    return out


def _free(a: float, b: float, taken) -> bool:
    return all(b <= x + 1e-3 or a >= y - 1e-3 for x, y in taken)


def plan(sections, edges, taken, feel: float = 1.0, high: bool = True) -> list[dict]:
    """The waves of a song with a beat: {"t", "end", "way", "at": when each crossing starts, "level"}. `sections`:
    (start, end, kind); `edges`: the bar lines; `high`: the rig has lights at different heights."""
    edges = np.asarray(edges, float)
    if len(edges) < BARS + 2:
        return []
    bar = float(np.median(np.diff(edges)))
    found: list[tuple[int, int, int, str]] = []  # (how much it is wanted, first bar, last bar + 1, kind)
    for a, b, kind in _joined(sections):
        if kind not in LOUD + SLOW + STEADY:
            continue
        i, j = int(np.argmin(np.abs(edges - a))), int(np.argmin(np.abs(edges - b)))
        n = SLOW_BARS if kind in SLOW else BARS
        ends = range(i + BLOCK, j + 1, BLOCK)
        want = 0 if kind in LOUD else 1 if kind in SLOW else 2
        found += [(want, e - n, e, kind) for e in ends]
    kept: list[tuple[int, int, str]] = []
    for _, i, j, kind in sorted(found):
        if len(kept) >= MOST or any(abs(i - k) < GAP_BARS for k, _, _ in kept):
            continue
        steady = np.abs(np.diff(edges[i : j + 1]) - bar).max() < 0.25 * bar  # (no bar of another length in it)
        if steady and _free(edges[i], edges[j], taken):
            kept.append((i, j, kind))
    out = []
    for k, (i, j, kind) in enumerate(sorted(kept)):
        e = edges[i : j + 1]
        if kind in SLOW:
            at = [e[0], e[2]]
        elif feel < 1 / 3:
            at = [e[0]]
        elif feel < 2 / 3:
            at = [e[0], e[1]]
        else:
            at = [e[0], e[1], (e[1] + e[2]) / 2]
        way = WAYS[k % len(WAYS)]
        out.append({
            "t": round(float(e[0]), 4),
            "end": round(float(e[-1]), 4),
            "way": "out" if way == "up" and not high else way,
            "at": [round(float(x), 4) for x in at],
            "level": SOFT_LEVEL if kind in SLOW else 1.0,
        })  # fmt: skip
    return out


def plan_calm(sections, edges, taken, loud, high: bool = True) -> list[dict]:
    """The waves of calm music: one slow crossing in the biggest moments, where nothing else changes. `loud(a, b)`:
    how loud the music is there."""
    edges = np.asarray(edges, float)
    if len(edges) < CALM_BARS + 2:
        return []
    bar = float(np.median(np.diff(edges)))
    n = max(CALM_BARS, int(np.ceil(CALM_S / max(bar, 1e-3))))
    found = []
    for i in range(1, len(edges) - n - 1):
        a, b = float(edges[i]), float(edges[i + n])
        if _free(a - CALM_EDGE_S, b + CALM_EDGE_S, taken) and b - a < 2 * n * bar:
            found.append((-loud(a, b), a, b))
    kept: list[tuple[float, float]] = []
    for _, a, b in sorted(found):
        if len(kept) < CALM_MOST and all(abs(a - x) >= CALM_APART_S for x, _ in kept):
            kept.append((a, b))
    ways = ("out", "up", "out") if high else ("out",)  # (calm music stays symmetric)
    return [{"t": round(a, 4), "end": round(b, 4), "way": ways[k % len(ways)], "at": [round(a, 4)], "level": 1.0,
             "calm": True} for k, (a, b) in enumerate(sorted(kept))]  # fmt: skip


# ---------------------------------------------------------------- where


def _spread(v: np.ndarray) -> np.ndarray:
    """Values as places 0..1: half by the distance, half by their turn, so that a gap in the rig is neither a jump nor
    a long wait in the dark. Lights in one place stay in one place."""
    v = np.round(np.asarray(v, float), 2)
    own, turn = np.unique(v, return_inverse=True)
    if len(own) < 2:
        return np.zeros(len(v))
    return 0.5 * (v - own[0]) / (own[-1] - own[0]) + 0.5 * turn.reshape(-1) / (len(own) - 1)


def places(spots: dict[str, tuple[float, float, float]]) -> dict[str, dict[str, float]]:
    """Per way, each light's place in the wave, from where it hangs (metres)."""
    ids = list(spots)
    if not ids:
        return {w: {} for w in WAYS}
    p = np.array([spots[i] for i in ids], float)
    right = _spread(p[:, 0])
    middle = (p[:, 0].min() + p[:, 0].max()) / 2
    by = {"right": right, "left": 1.0 - right, "out": _spread(np.abs(p[:, 0] - middle)), "up": _spread(p[:, 2])}
    if np.ptp(p[:, 0]) < 0.05:  # (one stack of lights: the only way is up)
        by = dict.fromkeys(WAYS, by["up"])
    return {w: dict(zip(ids, map(float, v))) for w, v in by.items()}


def high(spots: dict[str, tuple[float, float, float]]) -> bool:
    z = [p[2] for p in spots.values()]
    return bool(z) and max(z) - min(z) >= LEVEL_M


# ---------------------------------------------------------------- what a light does


def now(waves: list[dict], t: float) -> dict | None:
    """The wave that plays at t (a calm one fades in before its first crossing and out after it)."""
    for w in waves:
        edge = CALM_EDGE_S if w.get("calm") else 0.0
        if w["t"] - edge <= t < w["end"] + edge:
            return w
    return None


def behind(w: dict, t, place: float):
    """How far the last crest to reach this place is behind it, as a share of the rig: 0 on the crest, below 0
    before the first one arrives (or just before the next, once that is nearer than its front)."""
    t = np.asarray(t, float)
    ends = [*w["at"][1:], w["end"]]
    front = CALM_FRONT if w.get("calm") else FRONT
    d = (t - w["at"][0]) / (ends[0] - w["at"][0]) - place
    for a, b in zip(w["at"][1:], ends[1:]):
        nxt = (t - a) / (b - a) - place
        d = np.where(nxt >= -front, nxt, d)
    return d


def shape(d, front: float = FRONT, tail: float = TAIL):
    """The light at a distance behind the crest, 0..1."""
    d = np.asarray(d, float)
    up = np.clip(1.0 + d / front, 0.0, 1.0)
    down = np.clip(1.0 - d / tail, 0.0, 1.0)
    return np.where(d < 0, up * up * (3 - 2 * up), down**1.5)


def level(w: dict, t: float, place: float) -> float:
    """A light's level in the wave: the crest that comes, over the tail of the one that went."""
    ends = [*w["at"][1:], w["end"]]
    return w["level"] * max(float(shape((t - a) / (b - a) - place)) for a, b in zip(w["at"], ends))


def swell(w: dict, t: float, place: float) -> tuple[float, float]:
    """A calm wave: (how much the light around it steps down, how much this light swells), 0..1."""
    edge = float(np.clip(min(t - w["t"] + CALM_EDGE_S, w["end"] + CALM_EDGE_S - t) / CALM_EDGE_S, 0.0, 1.0))
    edge = edge * edge * (3 - 2 * edge)
    # (the crest starts below the first light and leaves past the last: it comes and goes, never switches)
    d = (t - w["t"]) / (w["end"] - w["t"]) * (1 + CALM_FRONT) - 0.5 * CALM_FRONT - place
    return CALM_DIP * edge, edge * float(shape(d, CALM_FRONT, CALM_TAIL))


def spectrum(cols: list[tuple]) -> list[tuple]:
    """The colours along the wave, crest first, from a palette (base, second, accent, …)."""
    base, second, accent = (tuple(map(float, cols[k % len(cols)])) for k in (0, 1, 2))
    return [tuple(c + (1 - c) * WHITE_CREST for c in accent), accent, second, base]


def colour(d: float, along: list[tuple]) -> tuple[float, float, float]:
    """The colour at a distance behind the crest."""
    return tuple(float(np.interp(d, STOPS, [c[k] for c in along])) for k in range(3))


def lift(w: dict, ts: np.ndarray, place: float) -> np.ndarray:
    """How far a head lifts its beam, in degrees, over time."""
    out = np.zeros(len(ts))
    if w.get("calm"):
        return out
    for a, b in zip(w["at"], [*w["at"][1:], w["end"]]):
        d = (ts - a) / (b - a) - place
        size = LIFT_DEG * min((b - a) / LIFT_FULL_S, 1.0)
        out = np.maximum(out, size * np.where(np.abs(d) < LIFT_WIDTH, 0.5 + 0.5 * np.cos(np.pi * d / LIFT_WIDTH), 0.0))
    return out
