"""Expressive pads: taps a user plays along a song (four pads, on a MIDI controller or the keyboard) that train its
show. Lights don't answer a tap; the show is written again from the song and the taps together.

No pad means anything by itself: not a light, not an instrument. The taps are read per section against the song
itself into an **expression** that knows nothing about lights:

- what they **follow**: a part of the song (its kick, its snare, the melody, the voice…) when most taps land on its
  notes; else a rhythm of their own, kept as a **pattern** over the bar (in sixteenths);
- how **fast**: taps per beat (half time, as it is, double time);
- **punch or swell**: short taps hit, held pads swell; how hard a MIDI pad is hit says how big;
- how the pads **move**: one pad over and over (together), up or down the pads (a sweep), back and forth
  (alternating), or free; and how many different pads (**voices**);
- **space**: a section inside the stretch the user trained where they didn't tap.

A section not trained borrows the expression of a trained one of the same kind (one chorus trains every chorus).
Each program plays the expression with the rig it has (engine/timecode.py): a voice is a place in the rig, from
its outside in, so one group of pars plays it as well as ten groups of heads.

The same file keeps the song's **feel** dial (0 tranquil … 1 epic; none: heard from the song, engine/timecode.py).

Stored per track, for every rig: `config/shows/<track>.pads.json`.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from amadeus import paths

PADS = 4
DIR = paths.CONFIG / "shows"
MATCH_S = 0.08  # a tap this near a note of a part lands on it
FOLLOW = 0.6  # this share of a section's taps on one part's notes: they follow that part
HOLD_S = 0.35  # a pad held this long swells; shorter, it hits
SLOTS = 16  # a bar in sixteenths
CYCLES = (1, 2, 4, 8)  # a pattern is this many bars long: the shortest that holds most of the taps
COVER = 0.7  # …this share of them
PATTERN_SHARE = 0.34  # a sixteenth tapped in this share of the trained bars belongs to the pattern
SPAN_PAD_S = 2.0  # the trained stretch reaches this far past the first and last tap
SPACE_COVER = 0.5  # a section without taps is space only when the user was there for this much of it


@dataclass
class Tap:
    t: float  # in the song (s), as heard
    pad: int  # 0..PADS-1
    vel: float = 0.8  # 0..1 (a keyboard: 0.8)
    hold: float = 0.1  # how long the pad was held (s)


@dataclass
class Expression:
    """What the taps of one section say (or borrowed from a section of the same kind)."""

    start: float
    end: float
    kind: str
    follows: str | None = None  # a part of the song the taps follow, else None (a pattern of their own)
    pattern: list[tuple[int, float | None, float, float]] = field(default_factory=list)  # (sixteenth, voice, lv, hold)
    cycle: int = 1  # the pattern's length in bars (its sixteenths count on over them)
    anchor: float | None = None  # the bar it was tapped from (None, borrowed: the section's first bar)
    sequence: list[float | None] = field(default_factory=list)  # the voices in the order played (following a part)
    rate: float = 0.0  # taps per beat
    every: int = 1  # following a part: one tap on every this many of its notes (2: half time)
    punch: float = 1.0  # share of short taps
    energy: float = 0.5  # 0..1: how hard and how many
    level: float = 0.8  # the taps' mean velocity
    hold: float = 0.1  # their median hold (s)
    motion: str = "together"  # together, sweep, alternate, free
    voices: int = 1
    space: bool = False  # trained, but left without taps
    borrowed: bool = False

    def describe(self) -> str:
        """In a few words, what the engine understood (shown in the app)."""
        if self.space:
            return "space: you left this part alone"
        if self.follows:
            speed = "every note" if self.every == 1 else "every other note" if self.every == 2 else "now and then"
        else:
            speed = "half time" if self.rate < 0.75 else "double time" if self.rate > 1.6 else "on the beat"
        what = f"following the {self.follows}" if self.follows else "your own rhythm"
        touch = "punchy" if self.punch >= 0.6 else "swelling" if self.punch <= 0.3 else "hits and swells"
        how = {"together": "all together", "sweep": "sweeping", "alternate": "back and forth", "free": "free"}
        return f"{what} · {speed} · {touch} · {how[self.motion]}"


# ---------------------------------------------------------------- on disk


def path_for(track: str | Path) -> Path:
    stem = Path(track).name.split(".decoded")[0].removesuffix(".wav")
    stem = re.sub(r"\.[0-9a-f]{8}$", "", stem)  # (a decoded copy's name carries its source's hash)
    stem = re.sub(r"\.(m4a|mp3|flac|wav|aiff?|ogg)$", "", stem, flags=re.I)
    return DIR / f"{stem}.pads.json"


def load(track: str | Path) -> dict:
    """{"taps": [Tap…], "spans": [(start, end)…], "feel": float | None}: every tap trained on this track, the
    stretches trained, and the song's feel dial."""
    p = path_for(track)
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"taps": [], "spans": [], "feel": None}
    feel = d.get("feel")
    return {
        "taps": [Tap(float(x[0]), int(x[1]), *map(float, x[2:4])) for x in d.get("taps", [])],
        "spans": [(float(a), float(b)) for a, b in d.get("spans", [])],
        "feel": None if feel is None else float(feel),
    }


def _save(track: str | Path, d: dict):
    p = path_for(track)
    if not d["taps"] and d.get("feel") is None:
        p.unlink(missing_ok=True)
        return
    p.parent.mkdir(parents=True, exist_ok=True)
    body = {
        "taps": [[round(t.t, 3), int(t.pad), round(t.vel, 2), round(t.hold, 3)] for t in d["taps"]],
        "spans": [[round(x, 3), round(y, 3)] for x, y in d["spans"]],
        **({"feel": round(float(d["feel"]), 2)} if d.get("feel") is not None else {}),
    }
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(body, separators=(",", ":")) + "\n", encoding="utf-8")
    tmp.replace(p)


def feel(track: str | Path) -> float | None:
    """The song's feel dial, None: Auto (heard from the song)."""
    return load(track)["feel"]


def set_feel(track: str | Path, value: float | None):
    d = load(track)
    d["feel"] = None if value is None else float(np.clip(value, 0.0, 1.0))
    _save(track, d)


def key(track: str | Path) -> str:
    """What the training is (for a show's key: trained again, written again); "" when untrained."""
    p = path_for(track)
    try:
        return hashlib.sha1(p.read_bytes()).hexdigest()[:10]
    except OSError:
        return ""


def add(track: str | Path, taps: list[Tap]) -> dict:
    """Train: these taps replace the ones trained before over the stretch they cover."""
    if not taps:
        return load(track)
    d = load(track)
    a = min(t.t for t in taps) - SPAN_PAD_S
    b = max(t.t for t in taps) + SPAN_PAD_S
    kept = [t for t in d["taps"] if not a <= t.t <= b]
    spans = _merge([*d["spans"], (max(a, 0.0), b)])
    out = {"taps": sorted(kept + list(taps), key=lambda t: t.t), "spans": spans, "feel": d["feel"]}
    _save(track, out)
    return out


def forget(track: str | Path) -> bool:
    """Forget the training (the feel dial stays)."""
    d = load(track)
    if not d["taps"]:
        return False
    _save(track, {"taps": [], "spans": [], "feel": d["feel"]})
    return True


def _merge(spans: list[tuple[float, float]]) -> list[tuple[float, float]]:
    out: list[list[float]] = []
    for a, b in sorted(spans):
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return [(a, b) for a, b in out]


# ---------------------------------------------------------------- reading the taps


def _voices(taps: list[Tap]) -> tuple[list[float | None], int, str]:
    """Each tap's voice (its pad's place among the pads used, 0..1; None when one pad is used: all together),
    how many voices, and how the pads move."""
    used = sorted({t.pad for t in taps})
    if len(used) <= 1:
        return [None] * len(taps), 1, "together"
    rank = {p: i / (len(used) - 1) for i, p in enumerate(used)}
    v = [rank[t.pad] for t in taps]
    order = {p: i for i, p in enumerate(used)}
    steps = np.diff([order[t.pad] for t in taps])
    steps = steps[steps != 0]
    near = steps[np.abs(steps) == 1]  # (to the pad next to it: a sweep goes on, its jump back doesn't count)
    if not len(steps):
        motion = "together"
    elif len(used) == 2 or (len(steps) > 1 and float(np.mean(np.sign(steps[1:]) != np.sign(steps[:-1]))) >= 0.7):
        motion = "alternate"
    elif len(near) >= 0.6 * len(steps) and abs(float(np.mean(np.sign(near)))) >= 0.7:
        motion = "sweep"
    else:
        motion = "free"
    return v, len(used), motion


def _bar_of(t: float, downbeats: np.ndarray) -> tuple[int, float, float]:
    """The bar a time falls in: (its index, start, length)."""
    k = int(np.searchsorted(downbeats, t, side="right")) - 1
    k = min(max(k, 0), len(downbeats) - 2)
    a, b = float(downbeats[k]), float(downbeats[k + 1])
    return k, a, max(b - a, 1e-3)


def express(
    taps: list[Tap],
    spans: list[tuple[float, float]],
    sections: list[tuple[float, float, str]],
    beats: np.ndarray,
    downbeats: np.ndarray,
    lanes: dict[str, np.ndarray],
    kind_of=lambda n: n,
) -> list[Expression | None]:
    """Per section, what its taps say (None: not trained, and nothing of its kind trained either)."""
    beats, downbeats = np.asarray(beats, float), np.asarray(downbeats, float)
    if len(downbeats) < 2:
        return [None] * len(sections)
    out: list[Expression | None] = []
    for a, b, name in sections:
        mine = [t for t in taps if a <= t.t < b]
        covered = sum(max(0.0, min(y, b) - max(x, a)) for x, y in spans) >= SPACE_COVER * (b - a)
        if not mine:
            out.append(Expression(a, b, kind_of(name), space=True) if covered else None)
            continue
        out.append(_read(mine, a, b, kind_of(name), beats, downbeats, lanes))
    for i, e in enumerate(out):  # a section not trained borrows one of its kind
        if e is None:
            kind = kind_of(sections[i][2])
            same = [(abs(j - i), x) for j, x in enumerate(out) if x is not None and not x.borrowed and x.kind == kind]
            if same:
                src = min(same, key=lambda q: q[0])[1]
                out[i] = Expression(**{**src.__dict__, "start": sections[i][0], "end": sections[i][1],
                                       "borrowed": True})  # fmt: skip
    return out


def _read(mine, a, b, kind, beats, downbeats, lanes) -> Expression:
    ts = np.array([t.t for t in mine])
    voice, voices, motion = _voices(mine)
    e = Expression(a, b, kind, voices=voices, motion=motion)
    e.level = float(np.mean([t.vel for t in mine]))
    e.hold = float(np.median([t.hold for t in mine]))
    e.punch = float(np.mean([t.hold < HOLD_S for t in mine]))
    lo, hi = ts.min(), ts.max()
    nb = int(np.sum((beats >= lo - 0.25) & (beats <= hi + 0.25))) if len(beats) else 0
    e.rate = len(mine) / max(nb, 1)
    e.energy = float(np.clip(0.5 * e.level + 0.5 * min(e.rate / 2.0, 1.0), 0.0, 1.0))
    best, share = None, 0.0  # what they follow: the part whose notes most taps land on
    for name, notes in lanes.items():
        n = np.asarray(notes, float)
        n = n[(n >= a - MATCH_S) & (n < b + MATCH_S)]
        if len(n) < 2:
            continue
        k = np.searchsorted(n, ts)
        near = np.minimum(np.abs(ts - n[np.clip(k - 1, 0, len(n) - 1)]), np.abs(ts - n[np.clip(k, 0, len(n) - 1)]))
        hit = float(np.mean(near <= MATCH_S))
        dense = len(n) / max(len(mine), 1)  # (a part with notes everywhere catches any tap: it must not win)
        if hit >= FOLLOW and dense <= 3.0 and hit > share:
            best, share = name, hit
            heard = int(np.sum((n >= lo - MATCH_S) & (n <= hi + MATCH_S)))
            e.every = max(1, int(round(heard / max(len(mine), 1))))
    e.follows = best
    e.sequence = list(voice)
    placed = []  # (bar index, sixteenth, tap, voice)
    for t, v in zip(mine, voice):
        k, st, ln = _bar_of(t.t, downbeats)
        placed.append((k, int(round((t.t - st) / ln * SLOTS)), t, v))
    placed = [(k + q // SLOTS, q % SLOTS, t, v) for k, q, t, v in placed]  # (a tap on the next downbeat)
    k0 = min(k for k, *_ in placed)
    for c in CYCLES:  # the shortest cycle that holds most of the taps
        at: dict[int, list] = {}
        for k, q, t, v in placed:
            at.setdefault(((k - k0) % c) * SLOTS + q, []).append(((k - k0) // c, t, v))
        cycles = max((k - k0) // c for k, *_ in placed) + 1
        keep = {
            pos: got for pos, got in at.items() if len({n for n, _, _ in got}) / cycles >= PATTERN_SHARE or cycles == 1
        }
        if sum(len(g) for g in keep.values()) >= COVER * len(placed) or c == CYCLES[-1]:
            break
    e.cycle, e.anchor = c, float(downbeats[min(k0, len(downbeats) - 1)])
    for pos in sorted(keep):
        got = keep[pos]
        vs = [v for _, _, v in got if v is not None]
        e.pattern.append((pos, float(np.mean(vs)) if vs else None, float(np.mean([t.vel for _, t, _ in got])),
                          float(np.median([t.hold for _, t, _ in got]))))  # fmt: skip
    return e


def hits(
    e: Expression, downbeats: np.ndarray, lanes: dict[str, np.ndarray]
) -> list[tuple[float, float | None, float, float]]:
    """The expression played over its whole section: (time, voice, level, hold) per accent."""
    if e.space:
        return []
    out: list[tuple[float, float | None, float, float]] = []
    if e.follows and e.follows in lanes:
        n = np.asarray(lanes[e.follows], float)
        n = n[(n >= e.start) & (n < e.end)]
        seq = e.sequence or [None]
        for i, t in enumerate(n[:: e.every]):
            out.append((float(t), seq[i % len(seq)], e.level, e.hold))
        return out
    downbeats = np.asarray(downbeats, float)
    first = int(np.searchsorted(downbeats, e.start - 0.05))
    anchor = first
    if e.anchor is not None and e.start - 0.05 <= e.anchor < e.end:
        anchor = int(np.argmin(np.abs(downbeats - e.anchor)))
    for k in range(len(downbeats) - 1):
        s, nxt = float(downbeats[k]), float(downbeats[k + 1])
        if nxt <= e.start or s >= e.end:
            continue
        here = ((k - anchor) % e.cycle) * SLOTS
        for pos, v, lv, hold in e.pattern:
            if here <= pos < here + SLOTS:
                t = s + (nxt - s) * (pos - here) / SLOTS
                if e.start <= t < e.end:
                    out.append((t, v, lv, hold))
    return out
