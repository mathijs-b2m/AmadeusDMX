"""A calm timecode show written from a score read by ear (amadeus/timecode/reading.py), beside the one our own
analysis writes (engine/timecode.py, `_tc_waves`). Same lights, same casting, same guards; other reasons to move:

- **voices**: each voice of the music has lights of its own for the whole song (low voices at the rig's outside,
  high ones in the middle; the themes on the main character's lights when the rig has one). A part lights the voices
  you listen to, and more groups join as more layers play;
- **parts**: each has its colour, beam and height of glow, from its tension and density. The heads dim out for a
  moment to change colour, so no lit beam ever changes; the washes melt over;
- **phrases**: inside a part every musical sentence has its own energy, its own leading voice and its own gesture: it
  holds, grows, falls away, is one voice alone, is answered, or everybody joins; the heads open, close, lift or sink;
- **one climax**: until it, the glow stays under CAP and the full rig is kept back;
- **swells**: the lights of the swelling voices grow with it, along its own curve, to the measured top; then they
  strike, sink, stay, or go dark with the music;
- **themes**: a theme's place for the heads comes back every time the theme does;
- **rhythms**: the voice's groups breathe in turn on the beat that was found in the onsets, faster when it speeds up;
- **bow strokes** (bows.py): where strings lead or drive, their attacks light one mirrored pair after another over
  the glow, which makes room for them; a soft, sustained part has none;
- **strikes**, only on measured hits, let go as long as they ring; **silences** are dark, a held breath dims.

It gives what the program saves and plays: `fades` (level and colour per group), `looks` (which look a head has on,
for its gobo), `table` (the looks), `motion` (how the heads hang and sway over time) and `wall`."""

from __future__ import annotations

import numpy as np

from amadeus.engine.timing import STRIKE
from amadeus.timecode import bows, choreo

VERSION = 3  # bump when the show it writes changes (saved shows are written again)
GRID_S = 0.05
MOTION_S = 0.1
CAP = 0.8  # the glow outside the climax
BED = (0.05, 0.3)  # every hit light's glow under the leading voices (the calmest part, the fullest)
GLOW = (0.3, 0.75)  # the leading voices' glow
CLIMAX = 0.95  # …and everyone at the one climax
THEME_UP = 0.12  # a theme's voice stands out by this
UP_S, DOWN_S = 1.0, 2.0  # a group comes up from dark over this, and goes down over this
PHRASE_FROM = 0.45  # a growing phrase starts at this share of its glow, a falling one ends there
SWELL_FROM = 0.45  # a swell starts from this share of the glow it finds…
SWELL_TOP = (0.45, 1.0)  # …to this (the weakest, the strongest)
DIM_S = (1.8, 0.4)  # dimming out to change a look; just before a strike or a swell's top (an intake of breath)
DARK_S = 0.15  # …dark this long before the new part (a colour wheel turns)
OPEN_S = (1.5, 0.05)  # and back in; on a strike
MELT_S = 2.0  # the washes' colour melts over this
PULSE_DEPTH = (0.25, 0.65)  # how far a group sinks between its pulses (a gentle rhythm, a driving one)
PULSE_IN, PULSE_OUT = 0.08, 1.4  # a pulse comes up over this, and lets go over this at most
MAKE_ROOM = 0.55  # the glow sinks by this share under a stretch full of bow strokes
WASH_LIFT = 0.35  # a big one lifts the washes by this
PULSE_FROM = 0.3  # a rhythm with less drive than this isn't played
STRIKE_ALL = 0.7  # a strike this strong takes the whole rig, a smaller one the lights of its voices
STRIKE_OUT = (0.8, 4.0)
END_S = 5.0
COLOURS = {  # (the washes, the beams), as the reading names them
    "sea": ((0.0, 0.33, 0.72), (0.75, 0.9, 1.0)),
    "night": ((0.04, 0.07, 0.7), (1.0, 0.82, 0.55)),
    "moon": ((0.3, 0.45, 1.0), (0.9, 0.95, 1.0)),
    "forest": ((0.0, 0.5, 0.15), (0.8, 1.0, 0.7)),
    "dusk": ((0.38, 0.0, 0.85), (1.0, 0.6, 0.2)),
    "rose": ((0.95, 0.08, 0.35), (1.0, 0.7, 0.75)),
    "blood": ((0.65, 0.0, 0.02), (1.0, 0.12, 0.05)),
    "ember": ((0.8, 0.06, 0.0), (1.0, 0.7, 0.3)),
    "dawn": ((1.0, 0.42, 0.05), (1.0, 0.9, 0.75)),
    "gold": ((1.0, 0.5, 0.08), (1.0, 0.75, 0.35)),
}
GOBO = {"open": None, "waves": "curves", "stars": "dots", "rings": "rings"}
POSES = {  # how far the outer head turns out (degrees), how high they all point (over the crowd; up is for one pose)
    "gathered": (4.0, -11.0),
    "open": (22.0, -14.0),
    "wide": (46.0, -13.0),
    "crossed": (-26.0, -13.0),
    "raised": (14.0, 36.0),
    "low": (14.0, -20.0),
}
TURN_S = (2.5, 0.5)  # the heads travel into a part's pose from this long before it to this long after
GESTURE_S = (0.8, 0.8)  # a phrase's gesture takes this long before and after its start
HEADS = {  # what it does to the place: the fan times this, plus degrees out, degrees up, degrees of swing
    "stay": (1.0, 0.0, 0.0, 0.0),
    "spread": (1.0, 15.0, 2.0, 0.0),
    "gather": (0.35, 0.0, 0.0, 0.0),
    "rise": (1.0, 0.0, 14.0, 0.0),
    "sink": (1.0, 0.0, -8.0, 0.0),
    "swing": (1.0, 0.0, 3.0, 14.0),
}
SWAY = (3.0, 30.0)  # degrees across, the stillest part and the most moving…
SWAY_S = (26.0, 7.0)  # …and how long one sway takes
LIFT = (2.0, 10.0)
LOWEST = -28.0
SWELL_HEIGHT, SWELL_LIFT = 44.0, 0.6  # the song's biggest swell raises the beams this share of the way to this height…
SWELL_RARE = 3.0  # …and a smaller one far less: this music swells all the time, and up is for the big ones


def smooth(x):
    x = np.clip(x, 0.0, 1.0)
    return x * x * (3 - 2 * x)


def steps(ts, starts, values, before: float, after: float) -> np.ndarray:
    """A value per part, moved smoothly from one to the next around each start."""
    out = np.full(len(ts), float(values[0]))
    for t, was, now in zip(starts[1:], values, values[1:]):
        out += (now - was) * smooth((ts - (t - before)) / max(before + after, 1e-6))
    return out


def cast(reading: dict, n: int, lead: list[int]) -> dict[str, int]:
    """Each voice's group of hit lights. Low voices sit outside (group 0), high ones in the middle; with a main
    character on the rig, the voices that carry the themes are theirs."""
    order = {"low": 0, "middle": 1, "high": 2}
    sing = {v for th in reading["themes"] for p in th["plays"] for v in p["voices"][:1]}
    sing |= {m["leads"][0] for m in reading["movements"] if m["leads"]} if not sing else set()
    out: dict[str, int] = {}
    rest = [g for g in range(n) if g not in lead] or list(range(n))
    for places, vs in ((lead, [v for v in reading["voices"] if v["id"] in sing]) if lead else ([], []),
                       (rest, [v for v in reading["voices"] if not lead or v["id"] not in sing])):  # fmt: skip
        vs = sorted(vs, key=lambda v: order[v["register"]])
        for k, v in enumerate(vs):
            out[v["id"]] = places[int(round(k / max(len(vs) - 1, 1) * (len(places) - 1)))]
    return out


def climax(movements: list[dict]) -> int:
    """The one moment everything leads to: the tensest part called a climax, else the tensest part."""
    named = [k for k, m in enumerate(movements) if m["role"] == "climax"] or range(len(movements))
    return max(named, key=lambda k: (movements[k]["tension"], k))


def height(m: dict) -> float:
    """How big a part is, 0..1."""
    return 0.6 * m["tension"] + 0.4 * m["density"]


def keys_of(ts, lv, rgb, tol: float = 0.006) -> list[list[float]]:
    """The curve as few points: every point the straight line between its neighbours doesn't give."""
    keep = np.zeros(len(ts), bool)
    keep[[0, -1]] = True
    turn = np.flatnonzero(np.abs(np.diff(rgb, axis=0)).max(1) > 1e-4)  # where a colour changes
    keep[turn] = keep[turn + 1] = True
    todo = list(zip(np.flatnonzero(keep)[:-1], np.flatnonzero(keep)[1:]))
    while todo:
        a, b = todo.pop()
        if b - a < 2:
            continue
        line = lv[a] + (lv[b] - lv[a]) * (ts[a + 1 : b] - ts[a]) / (ts[b] - ts[a])
        off = np.abs(lv[a + 1 : b] - line)
        k = int(np.argmax(off))
        if off[k] > tol:
            keep[a + 1 + k] = True
            todo += [(a, a + 1 + k), (a + 1 + k, b)]
    return [[round(float(t), 4), round(float(v), 3), *(round(float(x), 3) for x in c)]
            for t, v, c in zip(ts[keep], lv[keep], rgb[keep])]  # fmt: skip


def grid(reading: dict, duration: float, more=()) -> np.ndarray:
    """The show's clock: even steps, and a pair of points at everything that starts at once."""
    ts = [np.arange(0.0, duration + 1.0, GRID_S)]
    exact = [s["t"] for s in reading["strikes"]] + [m["t"] for m in reading["movements"][1:]]
    exact += [s["peak"] for s in reading["swells"]] + [x for s in reading["silences"] for x in (s["t"], s["end"])]
    exact += [p["t"] for p in reading["phrases"][1:]] + list(more)
    exact = np.array(exact) if exact else np.zeros(0)
    ts += [exact, exact - 0.01, exact + 0.02]
    ts = np.unique(np.round(np.concatenate(ts), 3))
    return ts[ts >= 0]


def _curve(kind: str, x: np.ndarray) -> np.ndarray:
    x = np.clip(x, 0.0, 1.0)
    if kind == "late":
        return x**2.4
    if kind == "early":
        return x**0.55
    if kind == "waves":
        return np.clip(x + 0.12 * np.sin(6 * np.pi * x) * (1 - x), 0, 1)
    return x


def _follow(ts, want, up_s, down_s) -> np.ndarray:
    out = np.zeros(len(ts))
    out[0] = 0.0
    for i in range(1, len(ts)):
        dt = ts[i] - ts[i - 1]
        out[i] = out[i - 1] + min(max(want[i] - out[i - 1], -dt / down_s), dt / up_s)
    return out


def _changes(r: dict, looks: list[int]) -> list[tuple[float, float, float]]:
    """Where the heads change look: (when, dimmed out over, back in over). Just before a strike or a swell's top it
    is short: the swell isn't thrown away, the dark is its intake of breath."""
    out = []
    for m, was, now in zip(r["movements"][1:], looks, looks[1:]):
        if was == now:
            continue
        t = m["t"]
        struck = any(abs(s["t"] - t) < 0.2 for s in r["strikes"])
        rising = any(s["t"] < t - 0.5 and abs(s["peak"] - t) < 2.5 for s in r["swells"])
        quick = struck or rising
        out.append((t, DIM_S[quick], OPEN_S[struck or (rising and m["role"] == "climax")]))
    return out


def write(r: dict, roles: choreo.Roles, families: list[dict], duration: float, push: float = 0.5,
          palette: list | None = None, hits=None) -> dict:  # fmt: skip
    """The show. `push` 0..1: how hard it moves and pulses (the song's feel, the operator's level). `palette`: a
    named show's own two colours, over the reading's. `hits`: the measured attacks (audio/hits.py), for the strings."""
    strokes = bows.accents(r, hits, len(roles.groups), push)
    parts, ts = r["movements"], grid(r, duration, [q["t"] for q in strokes])
    busy = bows.room(strokes, ts)
    starts = [m["t"] for m in parts]
    n, top = len(roles.groups), climax(parts)
    lead = [g for g in roles.lead if g < n]
    voice = cast(r, n, lead) if n else {}

    # the looks: a colour with a beam, each once
    names = [("", m["beams"]) if palette else (m["colour"], m["beams"]) for m in parts]
    order = list(dict.fromkeys(names))
    table = [[*(palette or COLOURS[c]), GOBO[b]] for c, b in order]
    looks = [order.index(x) for x in names]
    changes = _changes(r, looks)
    look_at = np.array(looks)[np.clip(np.searchsorted(starts, ts, side="right") - 1, 0, None)]

    big = [height(m) for m in parts]
    size = steps(ts, starts, big, 1.0, 1.0)
    cap = np.full(len(ts), CAP)
    cap[(ts >= parts[top]["t"] - 0.005) & (ts < parts[top]["end"])] = 1.0

    # what the music does to every light: silences, the end
    gate = np.ones(len(ts))
    for s in r["silences"]:
        low = 0.0 if s["dark"] else 0.3
        back = 0.02 if any(abs(x["t"] - s["end"]) < 0.3 for x in r["strikes"]) else 0.7
        g = np.ones(len(ts))
        fall = 0.15 if s["dark"] else 0.5
        g = np.where(ts >= s["t"], 1 - (1 - low) * np.clip((ts - s["t"]) / fall, 0, 1), g)
        g = np.where(ts >= s["end"], low + (1 - low) * np.clip((ts - s["end"]) / back, 0, 1), g)
        gate = np.minimum(gate, g)
    last = r.get("last")
    off, ring = (last["t"], max(last["ring"], 1.0)) if last else (duration - END_S, END_S)
    if duration - off > 20:  # (not the end after all)
        off, ring = duration - END_S, END_S
    off = min(off + 0.3, duration - 0.5)
    gate *= np.clip(1 - (ts - off) / min(ring, duration - off), 0, 1) ** 1.3

    def swell(env, floor, mine) -> np.ndarray:
        for s in r["swells"]:
            if not mine(s):
                continue
            a, p, e = s["t"], s["peak"], s["end"]
            i0 = int(np.searchsorted(ts, a))
            if i0 >= len(ts):
                continue
            peak = min(SWELL_TOP[0] + (SWELL_TOP[1] - SWELL_TOP[0]) * s["strength"], float(cap[np.searchsorted(ts, p)]))
            foot = SWELL_FROM * env[i0]
            foot = min(foot, peak)
            up = (ts >= a) & (ts < p)
            x = (ts[up] - a) / (p - a)
            line = foot + (peak - foot) * _curve(s["curve"], x)
            into = smooth((ts[up] - a) / min(1.0, p - a))  # (sinks into its start: no step)
            env[up] = env[up] * (1 - into) + line * into
            down = ts >= p
            if s["after"] == "cut_to_silence":
                hush = down & (ts < p + 1.2)
                env[hush] *= np.clip(1 - (ts[hush] - p) / 0.15, 0, 1)
                back = (ts >= p + 1.2) & (ts < p + 3.2)
                env[back] *= smooth((ts[back] - p - 1.2) / 2.0)
                continue
            hold = max(e, p + 0.5) if s["after"] == "stays_up" else p
            fall = 3.0 if s["after"] == "stays_up" else max(min(e - p, 8.0), 1.2)
            env[down] = np.maximum(env[down], peak * (1 - smooth((ts[down] - hold) / fall)))
        return np.maximum(env, floor)

    def strikes(env, mine) -> np.ndarray:
        for s in r["strikes"]:
            if not mine(s) or any(0.02 < t - s["t"] < 0.6 for t, _, _ in changes):
                continue  # (none just before a look changes: the beam is dark by then)
            on = ts >= s["t"] - 1e-6
            out = float(np.clip(1.3 * s["ring"], *STRIKE_OUT))
            env[on] = np.maximum(env[on], STRIKE * np.clip(1 - (ts[on] - s["t"]) / out, 0, 1) ** 1.6)
        return env

    # the hit lights: the voices
    fades, head_looks = [], []
    beams = np.array([table[k][1] for k in look_at], float)
    walk = lead + [g for g in range(n) if g not in lead]
    for g, ids in enumerate(roles.groups):
        want = np.zeros(len(ts))
        for p in r["phrases"]:
            k, light = p["of"], p["light"]
            m = parts[k]
            on = (ts >= p["t"]) & (ts < p["end"])
            first = [voice[v] for v in (p["leads"] or m["leads"])[:2] if v in voice] or walk[:1]
            full = k == top or light == "all"
            join = n if full else max(1 + int(round((n - 1) * m["density"])) - (n > 2), len(set(first)))
            lit = sorted(range(n), key=lambda q: (q not in first, abs(q - first[0]), q))[:join]
            glow = CLIMAX if k == top else GLOW[0] + (GLOW[1] - GLOW[0]) * (0.4 * big[k] + 0.6 * p["energy"])
            bed = BED[0] + (BED[1] - BED[0]) * big[k]
            lv = glow if g in first or full else 0.8 * glow if g in lit else bed
            x = (ts[on] - p["t"]) / max(p["end"] - p["t"], 1e-6)
            if light == "solo":
                lv = glow if g == first[0] else 0.4 * BED[0]
            elif light == "answer" and len(set(first)) > 1 and g in first:
                lv = np.where((x < 0.5) == (g == first[0]), glow, bed)
            elif light in ("grow", "sink"):
                lv = lv * (PHRASE_FROM + (1 - PHRASE_FROM) * (x if light == "grow" else 1 - x))
            want[on] = lv
        for th in r["themes"]:
            for p in th["plays"]:
                if g in {voice[v] for v in p["voices"] if v in voice}:
                    on = (ts >= p["t"]) & (ts < p["end"])
                    want[on] += THEME_UP * (want[on] > BED[1])  # (where it speaks: its phrases say when)
        env = _follow(ts, np.minimum(want, cap), UP_S, DOWN_S)
        whose = lambda s, g=g: not s["voices"] or g in {voice.get(v) for v in s["voices"]}  # noqa: E731
        env = swell(env, 0.0, whose)
        for q in r["rhythms"]:  # the groups of its voices breathe in turn
            if q["drive"] < PULSE_FROM or len(q["beats"]) < 4:
                continue
            own = sorted({voice[v] for v in q["voices"] if v in voice}) or list(range(n))
            if q["drive"] >= 0.6 and len(own) < n:  # (a driving one takes everyone along)
                own = list(range(n))
            if g not in own:
                continue
            turn = own + own[-2:0:-1]
            at = [t for k, t in enumerate(q["beats"]) if turn[k % len(turn)] == g and (len(own) > 1 or k % 2 == 0)]
            on = (ts >= q["beats"][0]) & (ts < q["end"])
            pulse = np.zeros(len(ts))
            for t, nxt in zip(at, [*at[1:], at[-1] + 4 if at else 0]):
                out = min(max(nxt - t - PULSE_IN, 0.3), PULSE_OUT)
                x = ts - t
                pulse = np.maximum(pulse, np.where((x > -PULSE_IN) & (x < 0), 1 + x / PULSE_IN, 0))
                pulse = np.maximum(pulse, np.where((x >= 0) & (x < out), np.clip(1 - x / out, 0, 1) ** 1.3, 0))
            depth = (PULSE_DEPTH[0] + (PULSE_DEPTH[1] - PULSE_DEPTH[0]) * q["drive"]) * (0.6 + 0.8 * push)
            edge = smooth((ts - q["beats"][0]) / 1.5) * smooth((q["end"] - ts) / 1.5)
            depth = np.where(on, np.clip(depth, 0, 0.8) * edge, 0) * (1 - busy)
            env = env * (1 - depth + depth * pulse)
        env = np.minimum(env, cap) if g not in lead else env
        env = env * (1 - MAKE_ROOM * busy)
        for q in strokes:
            if g in q["groups"]:
                i0, i1 = np.searchsorted(ts, [q["t"] - 1e-6, q["t"] + q["ring"]])
                env[i0:i1] = np.maximum(env[i0:i1], q["level"] * bows.ring((ts[i0:i1] - q["t"]) / q["ring"]))
        env = strikes(env, lambda s, w=whose: s["strength"] >= STRIKE_ALL or w(s))
        for t, dim, back in changes:
            env = env * np.where(ts < t, np.clip((t - DARK_S - ts) / dim, 0, 1), 1)
            env = env * np.where(ts >= t, np.clip((ts - t) / back + (back < 0.1), 0, 1), 1) if back > 0.1 else env
        env *= gate
        # each stretch of one look dark where it meets the next
        for t, _, _ in changes:
            env[(ts >= t - 0.011) & (ts < t - 0.001)] = 0.0
        fades.append({"ids": list(ids), "keys": keys_of(ts, np.clip(env, 0, 1), beams)})
        at_t = [0.0, *(t for t, _, _ in changes)]
        head_looks.append({"ids": list(ids), "keys": [[round(t, 4), int(look_at[np.searchsorted(ts, t + 1e-3)])]
                                                      for t in at_t]})  # fmt: skip

    # the washes: the parts' size and colour, under everything
    colour = np.stack([steps(ts, starts, [table[k][0][c] for k in looks], MELT_S / 2, MELT_S / 2) for c in range(3)], 1)
    for m, was, now in zip(parts[1:], looks, looks[1:]):  # (on a strike the colour lands with it)
        if was != now and any(abs(s["t"] - m["t"]) < 0.2 for s in r["strikes"]):
            near = np.abs(ts - m["t"]) <= MELT_S / 2 + 0.06
            colour[near & (ts < m["t"] - 0.001)] = table[was][0]
            colour[near & (ts >= m["t"] - 0.001)] = table[now][0]
    wall = np.zeros(len(ts))
    for j, f in enumerate(roles.wash):
        levels = [choreo.wash_level(1.0 if k == top else b, j, len(roles.wash)) for k, b in enumerate(big)]
        env = _follow(ts, steps(ts, starts, levels, 0.2, 1.0), UP_S, DOWN_S)
        base = env.copy()
        env = swell(env, 0.0, lambda s: s["strength"] >= 0.5)
        env = np.where(base > 0.02, env, env if j == 0 else 0.6 * env)
        env = np.minimum(env, cap)
        for q in strokes if j == 0 else ():  # (the big strokes lift the first washes with them)
            i0, i1 = np.searchsorted(ts, [q["t"] - 1e-6, q["t"] + 2 * q["ring"]])
            if q["big"] and i1 > i0 and base[i0] > 0.02:
                lift = WASH_LIFT * q["level"] * bows.ring((ts[i0:i1] - q["t"]) / (2 * q["ring"]))
                env[i0:i1] = np.maximum(env[i0:i1], np.minimum(base[i0:i1] + lift, 1.0))
        env = strikes(env, lambda s: s["strength"] >= STRIKE_ALL) * gate
        fades.append({"ids": [i for u in families[f]["units"] for i in u],
                      "keys": keys_of(ts, np.clip(env, 0, 1), colour)})  # fmt: skip
        wall = np.maximum(wall, env)
    return {
        "fades": fades,
        "looks": head_looks,
        "table": table,
        "moods": [[round(t, 4), int(k)] for t, k in zip(starts, looks)],
        "wall": keys_of(ts, 0.12 + 0.5 * wall * (gate > 0) if len(roles.wash) else 0.12 + 0.4 * size, colour),
        "motion": motion(r, duration, push),
        "voices": voice,
        "strokes": len(strokes),
    }


def motion(r: dict, duration: float, push: float) -> dict:
    """How the heads hang over time: `fan` (how far the outer ones turn out), `el` (how high), `sway` and `lift` (how
    far they wave across and up) and `phase` (how far the wave is), every MOTION_S."""
    parts = r["movements"]
    ts = np.arange(0.0, duration + 1.0, MOTION_S)
    marks = [(m["t"], m["pose"]) for m in parts]
    for th in r["themes"]:
        for p in th["plays"]:
            marks = [q for q in marks if not p["t"] - 2.0 <= q[0] < p["end"] - 1.0] + [(p["t"], th["pose"])]
            after = next((m for m in reversed(parts) if m["t"] <= p["end"]), parts[0])
            marks.append((p["end"], after["pose"]))
    marks.sort(key=lambda q: q[0])
    kept: list[tuple[float, str]] = []
    for q in marks:  # (a pose holds a while: a theme right after another takes over where it starts)
        if kept and q[0] - kept[-1][0] < 3.5:
            kept[-1] = (kept[-1][0], q[1])
        elif not kept or q[1] != kept[-1][1]:
            kept.append(q)
    at = [q[0] for q in kept]
    fan = steps(ts, at, [POSES[q[1]][0] for q in kept], *TURN_S)
    el = steps(ts, at, [POSES[q[1]][1] for q in kept], *TURN_S)
    starts = [m["t"] for m in parts]
    move = steps(ts, starts, [m["motion"] for m in parts], 1.0, 2.0) * (0.6 + 0.8 * push)
    move = np.clip(move, 0, 1)
    phrases = r["phrases"]  # each phrase's own gesture, on top of the part's place
    begins = [p["t"] for p in phrases]
    gesture = lambda q: steps(ts, begins, [HEADS[p["heads"]][q] for p in phrases], *GESTURE_S)  # noqa: E731
    fan, el = fan * gesture(0) + gesture(1) * np.where(fan < 0, -1, 1), np.maximum(el + gesture(2), LOWEST)
    swing = gesture(3)
    for s in r["silences"]:  # (the music holds its breath: so do the heads)
        if s["end"] - s["t"] > 0.3:
            move *= 1 - 0.9 * smooth((ts - s["t"] + 0.3) / 0.6) * smooth((s["end"] + 0.6 - ts) / 0.6)
    rise = np.zeros(len(ts))
    for s in r["swells"]:
        x = np.where(ts < s["peak"], _curve(s["curve"], (ts - s["t"]) / (s["peak"] - s["t"])),
                     1 - smooth((ts - s["peak"]) / 4.0))  # fmt: skip
        rise = np.maximum(rise, np.where(ts >= s["t"], x, 0) * s["strength"])
    width = max(int(1.0 / MOTION_S), 1)
    rise = np.convolve(np.pad(rise, width, "edge"), np.ones(width) / width, "same")[width:-width]
    speed = 1.0 / (SWAY_S[0] + (SWAY_S[1] - SWAY_S[0]) * move)
    speed = np.where(move < 0.02, 0.2 * speed, speed)
    phase = 2 * np.pi * np.cumsum(speed) * MOTION_S
    big = (rise / max(float(rise.max()), 1e-6)) ** SWELL_RARE * min(float(rise.max()) * 1.5, 1.0)
    el = el + SWELL_LIFT * np.maximum(SWELL_HEIGHT - el, 0.0) * big
    rows = {"fan": fan, "el": el, "sway": SWAY[0] + (SWAY[1] - SWAY[0]) * move + swing,
            "lift": LIFT[0] + (LIFT[1] - LIFT[0]) * move, "phase": phase}  # fmt: skip
    return {"step": MOTION_S, **{k: [round(float(x), 3) for x in v] for k, v in rows.items()}}
