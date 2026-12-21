"""Sequencing: neighbouring lights taking turns, the way a light jockey runs a line of pars.

A phrase's `sequence` (director/decision.py) says how: "<steps>x<size> <mode> <clock> <lines>", e.g.
"4x2 onoff 1/8 pars". Empty: none (the look as it is).

- **Lines.** The rig's pars and heads, each kind in lines of lights that stand next to each other at about the same
  height and depth (pars on four T-bars across the stage: one line; the heads on the truss one, the heads on the
  floor another), ordered stage left to right; round a ring (or a carré), round it. A fixture's cells (a GigBAR's
  pars) are lights of the line in their own right. A line of fewer than LINE_MIN lights sits a sequence out. Wall
  uplighters (engine/uplights.py), rows of tilting bars (engine/barrow.py) and the rig's main character (lead.py)
  play their own parts.
- **Steps and size.** `size` neighbours work together as a group, the groups take turns in `steps`: light k plays
  step (k // size) % steps. A line too short for the pattern shrinks the size first, then the steps; a pattern that
  doesn't come out even runs mirrored from the middle out when that does (left and right alike).
- **Mode.** "onoff": the step on turn is lit (on with the tick, held, let go: a note, no blip), the others completely
  dark. "colour": every light stays lit, each group in its step's colour of the palette, the colours moving on a
  group a tick. A head with a colour wheel never turns it in the light (engine/wheels.py): in a colour sequence it
  keeps its group's colour and plays on and off. A light with no colour at all (a tungsten PAR 64 on a dimmer)
  plays a colour sequence on and off too: held lit, a line of them would be one white wash.
- **Clock.** Notes per beat: 1/4, 1/8, 1/16, 1/32, every tick on the beat grid (a tempo ramp carries the steps with
  it); "build" climbs the build's ladder into a drop (engine/strobing.py: the snare roll's own steps, else the bars
  left), from 1/4. A light is lit once every `steps` ticks: the clock is halved until no light comes on faster than
  the flash limit allows (and never faster than timing.MIN_GAP_S; a strobe-free set: once a beat), so a fast clock
  runs with many steps. The heads
  take half the pars' clock when both play ("all"): not one big blink.
- **The intensity level** (the night card's 1..5) sets the pace: level 1 half as fast (at most 1/8, a build's ladder
  too), 2 and 3 as planned, 4 and 5 twice as fast (5 at least 1/8).
- **Who plays.** "pars", "heads", "all", or "auto": the pars' lines, the heads' where there are no pars.

The sequence plays over the look's own par accent and head light, under the moments: the drop's hit, the snare roll,
the waves and the blinders come after it. Phrases with a genre's voices (boom-tac, the kit, the growl: TWO_VOICES)
keep their voices: no sequence there. A strobing head keeps its strobe.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from amadeus.director.vocabulary import VOICED
from amadeus.engine.state import State
from amadeus.engine.timing import MIN_GAP_S, _release
from amadeus.library import fixtures as fxlib
from amadeus.library import strobe
from amadeus.rig import geometry

STEPS = (2, 4, 6, 8)
SIZES = (1, 2, 4, 6, 8)
MODES = ("onoff", "colour")
CLOCKS = {"1/4": 1, "1/8": 2, "1/16": 4, "1/32": 8, "build": 0}
WHO = ("auto", "pars", "heads", "all")
LINE_MIN = 4  # a line this long at least runs a sequence
LINE_Z_M = 0.75  # lights this close in height …
LINE_Y_M = 1.5  # … and in depth (front to back) stand in one line
NEIGHBOUR_M = 2.5  # … or this close across the floor (neighbours round a ring)
LOOP_SHAPE = 0.5  # a line this deep against its width, round its middle: a ring, played round
LOOP_MIN = 6
COLOUR_LEVEL = 0.6  # a colour sequence lights its line at least this much (the colours are the point)
HOLD_SHARE, RELEASE_SHARE = 0.55, 0.45  # an on/off step: held this share of its tick, let go over this share
RELEASE_MAX_S = 0.15
# The operator's intensity level (show/arc.py LEVELS) on the clock: this many times as fast, within (slowest, fastest)
# ticks a beat. Level 1: half the speed and never past 1/8 (a build's ladder too); 2 and 3 as planned; 4 and 5 twice
# as fast (5 from 1/8 up). The flash cap still holds after.
LEVEL_PACE = {1: 0.5, 4: 2.0, 5: 2.0}
LEVEL_CLOCK = {1: (1, 2), 5: (2, 8)}


@dataclass(frozen=True)
class Spec:
    steps: int
    size: int
    mode: str
    clock: str
    who: str = "auto"

    def __str__(self) -> str:
        return f"{self.steps}x{self.size} {self.mode} {self.clock} {self.who}"

    @property
    def div(self) -> int:
        return CLOCKS[self.clock]


def parse(text: str) -> Spec | None:
    """A phrase's sequence, or None (empty, or not one: an old or hand-edited plan plays without)."""
    parts = (text or "").split()
    if len(parts) < 3:
        return None
    try:
        steps, size = (int(v) for v in parts[0].split("x"))
    except ValueError:
        return None
    who = parts[3] if len(parts) > 3 else "auto"
    if steps not in STEPS or size not in SIZES or parts[1] not in MODES or parts[2] not in CLOCKS or who not in WHO:
        return None
    return Spec(steps, size, parts[1], parts[2], who)


@dataclass
class Line:
    kind: str  # "par" | "head"
    units: list[list[str]]  # in order (stage left to right, or round the ring): each unit's lights play as one
    loop: bool = False


STACK_M = 0.15  # a fixture's cells this close across the floor (an upright tube's): one unit, they play as one


def lines(rig: dict, skip=frozenset()) -> list[Line]:
    """The rig's pars and heads in lines (see the module's doc), the longest first; `skip`: lights that play their
    own part. Lights of one model chain into lines first; what is left of a kind (too few of a model to make a line)
    chains with the rest of its kind."""
    fixtures = {f["id"]: f for f in rig["fixtures"]}
    units: dict[tuple, dict] = {}
    for e in rig["elements"]:
        if e["kind"] not in ("par", "head") or e.get("uplight") or e["id"] in skip:
            continue
        f = fixtures[e["fixture"]]
        p = np.asarray(geometry.position(rig, e, f))
        key = (e["kind"], f["id"], round(p[0] / STACK_M), round(p[1] / STACK_M))
        u = units.setdefault(key, {"kind": e["kind"], "model": fxlib.family(f), "ids": [], "ps": []})
        u["ids"].append(e["id"])
        u["ps"].append(p)
    items = [(u["kind"], u["model"], u["ids"], np.mean(u["ps"], axis=0)) for u in units.values()]
    out, rest = [], {}
    by_model: dict[tuple, list] = {}
    for it in items:
        by_model.setdefault((it[0], it[1]), []).append(it)
    for (kind, _), its in by_model.items():
        for chain in _chains(its):
            if len(chain) >= LINE_MIN:
                out.append(chain)
            else:
                rest.setdefault(kind, []).extend(chain)
    lines_ = list(out)
    for its in rest.values():
        lines_ += [c for c in _chains(its) if len(c) >= LINE_MIN]
    result = []
    for chain in lines_:
        ps = np.array([it[3] for it in chain])
        dx, dy = np.ptp(ps[:, 0]), np.ptp(ps[:, 1])
        loop = bool(len(chain) >= LOOP_MIN and dy >= LOOP_SHAPE * max(dx, 1e-6) and dy > 1.0)
        if loop:  # round its middle, from stage left on
            c = ps[:, :2].mean(axis=0)
            ang = np.arctan2(ps[:, 1] - c[1], ps[:, 0] - c[0])
            order = np.argsort((ang - math.pi) % (2 * math.pi))
        else:
            order = np.lexsort((ps[:, 1], np.round(ps[:, 0], 2)))
        result.append(Line(chain[0][0], [chain[i][2] for i in order], loop))
    result.sort(key=lambda ln: (-len(ln.units), ln.kind, ln.units[0][0]))
    return result


def _chains(items: list) -> list[list]:
    """Units chained together: each within LINE_Z_M in height of one already in, and in the same depth band
    (LINE_Y_M) or right next to it (NEIGHBOUR_M: round a ring)."""
    root = list(range(len(items)))

    def find(i: int) -> int:
        while root[i] != i:
            root[i] = root[root[i]]
            i = root[i]
        return i

    for i, a in enumerate(items):
        for j in range(i):
            b = items[j]
            near = abs(a[3][1] - b[3][1]) <= LINE_Y_M or math.dist(a[3][:2], b[3][:2]) <= NEIGHBOUR_M
            if abs(a[3][2] - b[3][2]) <= LINE_Z_M and near:
                root[find(i)] = find(j)
    groups: dict[int, list] = {}
    for i, it in enumerate(items):
        groups.setdefault(find(i), []).append(it)
    return list(groups.values())


def fit(n: int, steps: int, size: int) -> tuple[int, int] | None:
    """The pattern a line of n lights plays: the size shrunk first, then the steps, until steps × size fit."""
    while steps * size > n:
        if size > 1:
            size = max(s for s in SIZES if s < size)
        elif steps > STEPS[0]:
            steps = max(s for s in STEPS if s < steps)
        else:
            return None
    return steps, size


def steps_of(n: int, steps: int, size: int, loop: bool = False) -> list[int]:
    """Each light's step along a line of n (after `fit`): in order, or mirrored from the middle out when only that
    comes out even (a ring runs round: never mirrored)."""
    groups = -(-n // size)
    mirror = False
    if not loop and groups % steps:
        half = -(-n // 2)
        mirror = (-(-half // size)) % steps == 0
    out = []
    for k in range(n):
        i = min(k, n - 1 - k) if mirror else k
        out.append((i // size) % steps)
    return out


def colour_order(cols) -> list:
    """The palette as a colour sequence plays it: the base, the accent, then the colours between."""
    n = len(cols)
    first = [0, 2 % n] if n > 1 else [0]
    return [cols[i] for i in dict.fromkeys(first + list(range(n)))]


class SequenceMixin:
    """The engine's sequences (see the module's doc). Needs pars, heads, row_cell, lead_ids, wheels, beat_info,
    build_notes, rig."""

    def _init_sequence(self, rig: dict) -> None:
        skip = {self.heads[j]["id"] for j in getattr(self, "row_cell", {})} | set(getattr(self, "lead_ids", ()))
        self.seq_lines = lines(rig, skip)
        self.seq_played: set[str] = set()
        self._seq_cache: dict[tuple, dict[str, int]] = {}
        defs = {f["id"]: f for f in rig["fixtures"]}
        mixes = {}
        for e in rig["elements"]:
            f = defs[e["fixture"]]
            if f["fixture"] not in mixes:
                mixes[f["fixture"]] = self._has_colour(e)
        wheels = getattr(self, "wheels", {})
        # Lights that can't mix colour play a colour sequence on and off: a wheel in its group's colour, a light
        # with no colour at all (a tungsten PAR 64 on a dimmer) just its turn. Held lit, they'd be one white wash.
        self.seq_onoff = {e["id"] for e in rig["elements"] if not mixes[defs[e["fixture"]]["fixture"]]}
        self.seq_wheel = {eid for eid in self.seq_onoff if eid in wheels}
        self.seq_free = bool(rig["safety"].get("strobe_free"))  # (a strobe-free set: a light lit once a beat at most)
        cap = strobe.flash_hz(rig["safety"])
        self.seq_cap = min(cap if cap > 0 else 1.0 / MIN_GAP_S, 1.0 / MIN_GAP_S)  # (a light lit, at most this often)

    def _seq_steps(self, spec: Spec, kind: str) -> dict[str, tuple[int, int]]:
        """Per light of the lines that play: (its step, the line's steps)."""
        key = (spec.steps, spec.size, kind)
        if key not in self._seq_cache:
            out = {}
            for ln in self.seq_lines:
                if ln.kind != kind:
                    continue
                got = fit(len(ln.units), spec.steps, spec.size)
                if got is None:
                    continue
                st = steps_of(len(ln.units), *got, loop=ln.loop)
                out |= {eid: (s, got[0]) for u, s in zip(ln.units, st) for eid in u}
            self._seq_cache[key] = out
        return self._seq_cache[key]

    def _seq_kinds(self, spec: Spec) -> tuple[str, ...]:
        have = {ln.kind for ln in self.seq_lines}
        if spec.who == "all":
            return tuple(k for k in ("par", "head") if k in have)
        if spec.who == "auto":
            return ("par",) if "par" in have else ("head",) if "head" in have else ()
        want = spec.who[:-1]  # pars → par
        return (want,) if want in have else ()

    def _seq_div(self, spec: Spec, d, t: float, steps: int, period: float, slower: bool) -> float:
        """Ticks per beat at t: the spec's clock (or the build's ladder), halved for the heads next to the pars, and
        halved until a light (lit once every `steps` ticks) keeps the cap."""
        div = float(spec.div)
        if spec.clock == "build":
            div = float(max(self.build_notes(d, t), 1))
        level = getattr(self, "op_level", None)
        if level is not None:  # the operator's intensity level: slower clocks below the show as designed, faster above
            lo, hi = LEVEL_CLOCK.get(level, (1, 8))
            div = min(max(div * LEVEL_PACE.get(level, 1.0), lo), hi)
        if slower and div > 1:
            div /= 2
        cap = min(self.seq_cap, 1.0 / max(period, 1e-3)) if self.seq_free else self.seq_cap
        while div > 0.25 and div / max(period, 1e-3) / steps > cap + 1e-6:
            div /= 2
        return div

    def _sequence_states(self, d, t: float, out: dict[str, State], cols) -> None:
        """Play the phrase's sequence over the look's pars and heads (in place). `seq_played`: the lights it
        played (the accents layer their stabs over them: looks._accents)."""
        self.seq_played = set()
        spec = parse(getattr(d, "sequence", ""))
        if spec is None or not self.seq_lines or d.trigger in VOICED:
            return
        kinds = self._seq_kinds(spec)
        order = colour_order(cols)
        beat, phase, period = self.beat_info(t)
        for kind in kinds:
            if kind == "head" and (d.head_light in ("off", "run") or d.movement in ("pour", "interleave")):
                continue
            if kind == "par" and d.par_accent == "run":
                continue
            slower = kind == "head" and len(kinds) > 1
            for eid, (step, steps) in self._seq_steps(spec, kind).items():
                st = out.get(eid)
                if st is None or st.strobe_hz > 0:
                    continue
                self.seq_played.add(eid)
                div = self._seq_div(spec, d, t, steps, period, slower)
                pos = (beat + phase) * div
                tick = int(math.floor(pos + 1e-9))
                dt = (pos - tick) * period / div
                if spec.mode == "colour" and eid not in self.seq_onoff:
                    c = order[((step + tick) % steps) % len(order)]
                    st.r, st.g, st.b = c
                    st.dimmer = max(st.dimmer, COLOUR_LEVEL)
                    continue
                if spec.mode == "colour" and eid in self.seq_wheel:  # a wheel: its group's colour, on and off
                    st.r, st.g, st.b = order[step % len(order)]
                tick_s = period / div
                hold, rel = HOLD_SHARE * tick_s, min(RELEASE_SHARE * tick_s, RELEASE_MAX_S)
                if tick % steps == step:  # its turn: on with the tick, held, let go
                    v = _release(dt, 1.0, hold, rel)
                elif (tick - 1) % steps == step:  # (the last turn's release running on: let go, no cut)
                    v = _release(dt + tick_s, 1.0, hold, rel)
                else:
                    v = 0.0  # completely dark
                st.dimmer = v
                st.white *= v
