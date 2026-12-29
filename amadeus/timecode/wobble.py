"""The heads play a dubstep wobble (audio/wobble.py): up on one "wub", down on the next, with nothing but their tilt.

Four variations take turns, a new one every WINDOW_BARS bars, taken where the wobble
breaks:

- **groups**: two groups of mirrored pairs, one up while the other is down;
- **cross**: the beams aim across each other, the left half up while the right half is down;
- **together**: every head the same;
- **pairs**: heads two by two, each two in a direction of their own, the next two the other way up.

The pan is set before the wobble starts and stays put in a variation; the light stays on. Each move is sized by what
the head's tilt motor can do in the time to that wub, at full speed, and leaves just in time to land as the filter
opens: a snap and a stop, like a laser.

Most heads can't swing far enough in the time a quick wobble leaves them: tilting along they only tremble. So a head
plays a variation in one of three ways (`cast`), by how far its own motor gets from wub to wub:

- **snap**: far enough (SNAP_DEG): it tilts on every wub, lit, as above;
- **jump**: too slow, an LED: the heads stand high and low and the light jumps between them, a jump per wub, so the
  beam goes up and down with no motor to wait for. "together" climbs instead, height by height, and back down. All
  of them rise slowly meanwhile, and they take their next place in the dark where there is time;
- **turns**: too slow, a lamp (it can't pulse, its light stays on) or a set without flashes: two groups tilt in turn,
  each on every second wub, with twice the time to swing.
"""

from __future__ import annotations

import bisect

import numpy as np

VERSION = 3  # (2: every wub, at full speed; 3: slow heads let the light jump, or tilt in turn)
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
MIN_DEG = 8.0  # the smallest move told, however quick the wubs
MAX_DEG = 45.0
TRAVEL = 0.9  # share of the time between two wubs the head may travel in: the rest it stands
PUSH_SPEED = 1.3  # the motors at full speed: this much faster than the library's careful top speed…
PUSH_ACCEL = 2.2  # …and this much harder off the mark (its figures are for big swings on the beat, landed in full)
FLAT_SPEED = 2.2  # the real heads are sent jumps, their own motors flat out; this is the path the engine predicts of
FLAT_ACCEL = 6.0  # …it (the visualizers, and what a head is sent on a rig with no-beam zones), near enough a jump
SNAP = 0.75  # a head leaves this share of its counted travel time before the wub (flat out it gets there sooner)
SNAP_DEG = 20.0  # a head whose motor swings this far from wub to wub (by its library figures) tilts on every one
JUMP_DEG = 40.0  # from the low heads to the high ones, where the light jumps between them
JUMP_DRIFT = 0.15  # …of which they rise this share over a variation
JUMP_REL_S = 0.03
CLIMB = 4  # "together" jumping: at most this many heights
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


def motor(motion: dict, bar: bool = False) -> tuple[float, float]:
    """The tilt motor a wobble counts on (top speed, acceleration): pushed well past the careful figures the other
    moves are sized by. A moving bar is heavy: its swing is sized by its own
    figures, and pushed all the same it arrives ahead of the wub, not behind it."""
    vmax, acc = motion["tilt_speed_dps"], motion.get("tilt_accel_dps2", motion["accel_dps2"])
    return (vmax, acc) if bar else (vmax * PUSH_SPEED, acc * PUSH_ACCEL)


def reach(gap: float, vmax: float, acc: float) -> float:
    """How far a tilt snaps in `gap` seconds."""
    s = TRAVEL * gap
    return float(np.clip(acc * s * s / 4 if acc * s / 2 <= vmax else vmax * (s - vmax / acc), MIN_DEG, MAX_DEG))


def travel(deg: float, vmax: float, acc: float) -> float:
    """Seconds a move of `deg` takes, from rest to rest."""
    top = vmax * vmax / acc
    return 2 * np.sqrt(deg / acc) if deg <= top else deg / vmax + vmax / acc


def keys(
    at: list[float], phase: int, vmax: float, acc: float, snap: float = SNAP
) -> tuple[list[tuple[float, float]], float]:
    """A head's goals in one segment: (when it leaves, where to: 1 the top of the swing … −1 the bottom), and how far
    the whole swing is. In place for the first wub; then every wub is a move, as big as the time to it allows, that
    leaves as late as it can to land on it."""
    gaps = np.diff(at)
    degs = [reach(float(g), vmax, acc) for g in gaps]
    deg = max(degs, default=MIN_DEG)
    out = [(at[0], 1.0 if phase == 0 else -1.0)]
    for k, (g, d) in enumerate(zip(gaps, degs), 1):
        way = 1.0 if (k + phase) % 2 == 0 else -1.0
        here = out[-1][1] * deg / 2
        to = float(np.clip(here + way * d, -deg / 2, deg / 2)) if d < deg else way * deg / 2
        leaves = max(at[k] - snap * travel(abs(to - here), vmax, acc), at[k] - 0.95 * float(g))
        out.append((leaves, to / (deg / 2)))
    return out, deg


def way(at: list[float], motion: dict, lamp: bool) -> str:
    """How a head plays these wubs (see the module's text): "snap", "jump" or "turns"."""
    acc = motion.get("tilt_accel_dps2", motion["accel_dps2"])
    gap = float(np.median(np.diff(at)))
    if reach(gap, motion["tilt_speed_dps"], acc) >= SNAP_DEG:
        return "snap"
    return "turns" if lamp else "jump"


def two(move: str, spots: list[tuple[float, float, int]]) -> list[int]:
    """Which of two groups each head is in, never all in one (`spots`: `places` of these heads alone)."""
    rings = 1 + max(p[2] for p in spots)
    if move == "together":
        move = "groups"
    out = [part(move, *p, rings)[1] for p in spots]
    if len(set(out)) > 1 or len(out) < 2:
        return out
    return [k % 2 for k in range(len(out))]  # (all in one line, or two in the middle: one by one)


def steps(move: str, spots: list[tuple[float, float, int]]) -> tuple[list[int], list[int]]:
    """Heads the light jumps between: (each one's height, 0 the lowest, the heights in the order they light)."""
    rings = 1 + max(p[2] for p in spots)
    if move == "together" and rings > 2:  # it climbs from the outside in, and back
        n = min(rings, CLIMB)
        size = [sum(p[2] == r for p in spots) for r in range(rings)]
        mid = [(sum(size[:r]) + size[r] / 2) / len(spots) for r in range(rings)]  # (about as many heads per height)
        at = [int(m * n) for m in mid]
        floors = sorted(set(at))
        n = len(floors)
        if n > 2:
            return [floors.index(at[p[2]]) for p in spots], [*range(n), *range(n - 2, 0, -1)]
    return [1 - g for g in two(move, spots)], [1, 0]


def jumps(at: list[float], end: float, gap: float) -> list[tuple[float, float]]:
    """When the light jumps, (from, to): on every wub, or on every second, third… where a light would come back
    sooner than `gap` (the flash limit). It is always lit somewhere."""
    on: list[float] = []
    for t in at:
        if not on or t - on[-1] >= gap / 2 - 1e-6:
            on.append(t)
    return list(zip(on, [*on[1:], end]))


def cast(segments: list[dict], heads: list[tuple[str, float, dict, bool]], gap: float) -> None:
    """Who plays each variation how, written into it. `heads`: per motor its name, its x, its motion and whether its
    light can't jump. "how": {name: [way, azimuth, group or height 0..1]}; "lit": the jumps, [from, to, names]."""
    last: set[str] = set()  # (lit as the variation before ended)
    for s in segments:
        by: dict[str, list] = {"snap": [], "jump": [], "turns": []}
        for h in heads:
            by[way(s["at"], h[2], h[3])].append(h)
        for slow in ("jump", "turns"):  # (nobody to take turns with)
            if len(by[slow]) == 1:
                by["snap"] += by.pop(slow)
                by[slow] = []
        s["how"], s["lit"] = {}, []
        for how in ("snap", "jump", "turns"):
            mine = by[how]
            if not mine:
                continue
            everyone = places([h[1] for h in heads])
            spots = everyone if how == "snap" else places([h[1] for h in mine])
            rings = 1 + max(p[2] for p in spots)
            if how == "snap":
                mine = [h for h in heads if h in mine]
                spots = [p for h, p in zip(heads, everyone) if h in mine]
                level = [part(s["move"], *p, rings)[1] for p in spots]
            elif how == "turns":
                level = two(s["move"], spots)
            else:
                height, order = steps(s["move"], spots)
                level = [round(k / max(height), 3) for k in height]
                who = [[h[0] for h, k in zip(mine, height) if k == o] for o in order]
                # (first the ones that were dark: they are the ones that could move there)
                first = min(range(len(who)), key=lambda k: len(last & set(who[k])))
                lit = [[a, b, who[(first + k) % len(who)]] for k, (a, b) in enumerate(jumps(s["at"], s["end"], gap))]
                s["lit"] = lit
            for h, p, lv in zip(mine, spots, level):
                s["how"][h[0]] = [how, part(s["move"], *p, rings)[0], lv]
        last = set(s["lit"][-1][2]) if s["lit"] else set()


def in_turn(at: list[float], group: int) -> list[float]:
    """The wubs a head tilts on where two groups take turns: in place for the first, then every second one."""
    return [at[0], *at[1 + group :: 2]]
