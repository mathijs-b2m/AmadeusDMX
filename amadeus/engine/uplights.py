"""Wall uplighters (rig/uplights.py): tilting bars and pars on the floor by the walls, for depth in the room and on
camera. A par has no motor: it plays the run and its cells, and at the surprise it only lights up full.

- **aim**: straight up, along the wall onto the ceiling, all night. They are no moving heads: the heads' motion
  never drives them.
- **light**: the ring of uplighters plays like a light jockey's: a play per phrase (PLAYS), turning from phrase to
  phrase and song to song, and never the whole ring flashing at once. With a beat: the ring split in 2, 4, 6 or 8
  groups taking turns (GROUPS: halves, quarters round the room or there and back, six scattered groups, opposite
  pairs turning like a propeller), every other one on the kick and the rest on the snare, the sides answering each
  other, heads chasing round the room, a rainbow turning a place a beat, or the run along the walls (one step a beat
  from the stage to the back of the room: bars at the same depth, a mirrored pair across the room, are one step). A
  build fills the ring up to the drop. Calm music (no beat to lock on) glows: a colour tide round the room, a breath
  a bar, a slow rainbow. Every note is a note (on at the beat, held, let go gently) over a bed, and colour changes
  land on the beat. The level is the phrase's (the look's intensity), not the loudness from moment to moment, under
  the heads (they keep their headroom), except at the peaks (a phrase at full intensity: the drops), where a note
  lights full. An RGBW bar has no dimmer: at 55% of a saturated colour it hardly showed. A beat quicker than
  FAST_BEAT_S plays every other beat.
- **cells**: how a bar's cells play each step is the director's pick per phrase (`Decision.wall_cells`,
  director/rules.py; PATTERNS below): one light in calm phrases; in phrases that drive, a pattern along the bar. Each
  cell is its own short note started on the grid (never off it), so only part of the bar is lit at a time: it
  moves, and stays dimmer.
- **move**: only at the night's surprise (`surprise`: a phrase the show arc grants once or twice a night, the
  moment the LED wall counts into; show/arc.py). On its downbeat the steps lean in towards the room, one a beat,
  lit full; four bars later they stand back up, one a beat. Never more: a move seen every drop is no surprise.
- **Uncle Joe** (the night card's switch, show/arc.py): the uplighting never goes dark, so nobody walking to the
  toilets in the dark trips. The plays go on above JOE_LEVEL (every one of them, colours and all; the run's notes also
  turn from the base colour to the accent), and a phrase that would black them out (dark) plays its ring instead.
"""

from __future__ import annotations

import bisect
import math

import numpy as np

from amadeus.director.rules import wall_cells_for
from amadeus.director.style import BEAT_SECTIONS
from amadeus.engine.motion import DEFAULT_MOTION, DMX_LEAD_S
from amadeus.engine.state import State
from amadeus.engine.timing import _ease, _release
from amadeus.library import fixtures as fxlib
from amadeus.rig import geometry

STEP_GAP_M = 0.75  # bars this close in depth are one step of the run (a mirrored pair across the room)
HOLD_STEPS, RELEASE_STEPS = 0.5, 1.5  # a step's note: held this many steps, let go over this many
RUN_LEVEL = 0.75  # a note at its peak: under the heads, so they keep their headroom
PEAK_LEVEL = 1.0  # … but full in a phrase at full intensity (the drops): seen next to the heads
PEAK_INTENSITY = 3  # a look's intensity (0..3) from which a phrase is a peak
QUIET_LEVEL = 0.35  # a run once a bar (no beat to lock on) is softer
CELL_HOLD, CELL_RELEASE = 0.1, 0.4  # a cell's note in a pattern, in steps: short, so the pattern travels
CELL_SPREAD = 0.8  # the pattern runs over the bar in this much of a step (the last cell lights here)
LEAN_DEG = 35.0  # the surprise: leaning in this far from straight up …
EYE_MARGIN_DEG = 3.0  # … never under the eye rule for low heads (audience_min_up_deg) plus this
SURPRISE_HOLD_BEATS = 16  # leaning for four bars, then back up
COMET_RELEASE = 1.2  # a comet's cells let go this slowly: a long tail behind the head
JOE_LEVEL = 0.5  # Uncle Joe: the uplighters never go under this
BED_LEVEL = 0.3  # the ring's bed under its notes in a phrase with a beat (the run along the walls has none)
CALM_LEVEL = 0.55  # … and its glow in calm music
FAST_BEAT_S = 0.36  # a beat quicker than this: a play's notes land on every other beat (never a flicker)

# What the ring of uplighters plays in a phrase, picked per phrase from the section's list (UplightsMixin._up_play):
# a light jockey with a ring of pars around the room never just steps one round it. Every play keeps the lights as
# notes on the grid (on at the beat, held, let go) and changes colour on the beat, never between.
PLAYS = {
    "calm": ("tide", "breathe", "spin"),  # no beat: a colour tide round the room, a breath a bar, a slow rainbow
    "buildup": ("fill", "chase", "quarters", "run"),  # the ring fills up to the drop, a chase, quarters, the run
    "beat": ("quarters", "boomtac", "chase", "sides", "propeller", "rainbow", "bounce", "sixths", "run", "halves"),
    "peak": ("propeller", "quarters", "boomtac", "chase", "sixths", "rainbow", "sides", "bounce"),
}
# The ring split into groups that take turns on the beat, never all of it at once: (groups, how it splits, order).
# "block": groups of neighbours (a quarter of the room); "mix": every g-th light (with 8 groups on a ring of 16:
# opposite pairs, a propeller). Order: round the groups a beat each, there and back, or a fixed scattered order.
GROUPS = {
    "halves": (2, "block", "round"),  # the front half of the room against the back half
    "quarters": (4, "block", "round"),  # a quarter of the room a beat, round and round
    "bounce": (4, "block", "pingpong"),  # … there and back
    "sixths": (6, "mix", "scatter"),  # six interleaved groups in a scattered order
    "propeller": (8, "mix", "round"),  # opposite pairs turning round the room
}
SCATTER = (0, 3, 1, 5, 2, 4, 7, 6)

# A cell's start in a step (in steps after its beat), by pattern: rank is its place along the bar (0 at the stage
# end, 1 at the back end), j the step's number in the run, k the cell's number along the bar.
PATTERNS = {
    "whole": lambda rank, j, k: 0.0,  # one light
    "fall": lambda rank, j, k: rank * CELL_SPREAD,  # a waterfall from the stage end to the back: on with the run
    "rise": lambda rank, j, k: (1 - rank) * CELL_SPREAD,  # against the run: the wall zigzags
    "bounce": lambda rank, j, k: (rank if j % 2 == 0 else 1 - rank) * CELL_SPREAD,  # there and back, step by step
    "out": lambda rank, j, k: abs(rank - 0.5) * 2 * CELL_SPREAD,  # from the middle to the ends
    "in": lambda rank, j, k: (1 - abs(rank - 0.5) * 2) * CELL_SPREAD,  # from the ends to the middle: gathering
    "split": lambda rank, j, k: 0.5 * (k % 2),  # every other cell on the beat, the rest on its "and"
    "halves": lambda rank, j, k: 0.5 * (rank >= 0.5),  # the stage half on the beat, the back half on its "and"
    "comet": lambda rank, j, k: rank * CELL_SPREAD,  # a waterfall with a long tail (COMET_RELEASE)
    "scatter": lambda rank, j, k: ((k * 7 + 3) % 11) / 10 * CELL_SPREAD,  # the cells in a fixed scattered order
    "dark": None,  # blacked out: room for the heads on a heavy streak
}


class UplightsMixin:
    """Wall uplighters: light and aim, worked out once per track."""

    uncle_joe = False  # the night card's Uncle Joe: the uplighting stays lit (set by show/live.py from the arc)

    def _init_uplights(self, rig: dict, fixtures: dict):
        self.surprise: int | None = None  # the phrase they lean in at (set by the show arc, or the player)
        els = [e for e in rig["elements"] if e.get("uplight")]
        self.uplight_ids = [e["id"] for e in els]
        self.up_steps: list[list[str]] = []
        self.up_aim: dict[str, tuple[float, float, float, float]] = {}  # element → (pan, up, lean, travel s)
        self.up_rank: dict[str, float] = {}  # a cell's place along its bar: 0 the stage end .. 1 the back end
        self.up_index: dict[str, int] = {}  # … and its number along the bar, from the stage end
        self.up_single: set[str] = set()  # the cells that are a whole light: no cells to run a pattern over
        self.up_ring: dict[str, int] = {}  # a cell's uplighter's place round the room (0 .. up_n - 1)
        self.up_side: dict[str, int] = {}  # … and its side: 0 stage left, 1 stage right
        self.up_n = 0
        self.up_plays: dict[int, str] = {}  # the play of each phrase, picked once (_up_play)
        if not els:
            return
        st = self.stage
        units: dict[str, list[dict]] = {}
        for e in els:
            units.setdefault(e["fixture"], []).append(e)
        placed = []
        for fid, cells in units.items():
            fx = fixtures[fid]
            defn = fxlib.get(fx["fixture"])
            at = [geometry.position(rig, e, fx) for e in cells]
            pos = np.mean(at, axis=0)
            order = sorted(range(len(cells)), key=lambda i: (round(float(at[i][1]), 3), float(at[i][0])))
            for r, i in enumerate(order):
                self.up_rank[cells[i]["id"]] = r / max(len(cells) - 1, 1)
                self.up_index[cells[i]["id"]] = r
            if len(cells) == 1:  # one light: its notes on the beat (a pattern's last place lands just before the next)
                self.up_single.add(cells[0]["id"])
            placed.append((float(pos[1]), [e["id"] for e in cells]))
            if not fxlib.is_moving(defn):  # a par: no aim to send, nothing to lean
                for e in cells:
                    self.up_aim[e["id"]] = (0.0, 0.0, 0.0, 0.0)
                continue
            pan, up = geometry.to_dmx(fx, defn, *geometry.ik(fx, defn, np.array([0.0, 0.0, 1.0]), None))
            lean_deg = LEAN_DEG
            if st.get("eye_safety"):
                lean_deg = min(lean_deg, 90.0 - st["audience_min_up_deg"] - EYE_MARGIN_DEG)
            r = math.radians(fx.get("rot_deg", 0.0))
            front = np.array([-math.sin(r), math.cos(r)])  # the way the bar tilts (its front, seen from above)
            middle = np.array([st["width_m"] / 2, float(st.get("room_depth_m") or 6.0) / 2]) - pos[:2]
            if front @ middle < 0:
                front = -front
            a = math.radians(lean_deg)
            d = np.array([front[0] * math.sin(a), front[1] * math.sin(a), math.cos(a)])
            _, lean = geometry.to_dmx(fx, defn, *geometry.ik(fx, defn, d, None))
            speed = float(defn.get("motion", DEFAULT_MOTION)["tilt_speed_dps"])
            for e in cells:
                self.up_aim[e["id"]] = (pan, up, lean, max(0.15, lean_deg / max(speed, 1.0)))
        self._init_ring(units, rig, fixtures)
        placed.sort(key=lambda p: p[0])  # from the stage to the back of the room
        for y, ids in placed:
            if self.up_steps and y - self._up_step_y < STEP_GAP_M:
                self.up_steps[-1] += ids
            else:
                self.up_steps.append(list(ids))
                self._up_step_y = y

    def _init_ring(self, units: dict[str, list[dict]], rig: dict, fixtures: dict) -> None:
        """The uplighters in order round the room (by their angle from its middle, from stage left round the back),
        a bar of cells counting as one."""
        at = {
            fid: np.mean([geometry.position(rig, e, fixtures[fid]) for e in cells], axis=0)
            for fid, cells in units.items()
        }
        mid = np.mean(list(at.values()), axis=0)
        order = sorted(at, key=lambda f: math.atan2(float(at[f][1] - mid[1]), float(at[f][0] - mid[0])))
        self.up_n = len(order)
        for r, fid in enumerate(order):
            for e in units[fid]:
                self.up_ring[e["id"]] = r
                self.up_side[e["id"]] = int(float(at[fid][0]) > float(mid[0]))

    def _up_play(self, d, quiet: bool) -> str:
        """The ring's play in phrase `d`: turning through the section's list from phrase to phrase and song to
        song, so the room sees all of it over a night."""
        if quiet:
            kind = "calm"
        elif d.section == "buildup":
            kind = "buildup"
        else:
            kind = "peak" if d.intensity >= PEAK_INTENSITY else "beat"
        names = PLAYS[kind]
        name = self.up_plays.get(d.phrase)
        if name in names or (name and kind != "calm"):
            return name
        return names[(d.phrase + len(self.beats)) % len(names)]

    def _uplight_quiet(self, d, t: float) -> bool:
        """No beat to lock on: a calm section, or the kick gone for a while inside one."""
        if d.section not in BEAT_SECTIONS and d.section != "buildup":
            return True
        return any(s <= t < e for s, e, _ in self.kick_breaks)

    def _uplight_pattern(self, d) -> str:
        """How a bar's cells play this phrase: the director's pick (`wall_cells`), or the rule's for plans without
        one. Calm phrases always play a bar as one light."""
        if d.wall_cells in PATTERNS:
            name = d.wall_cells
        else:
            i = d.phrase if 0 <= d.phrase < len(self.plan) and self.plan[d.phrase] is d else None
            last = self.plan[i - 1] if i else None
            n = sum(1 for p in self.plan[: i or 0] if p.section == d.section)
            name = wall_cells_for(d, n, last)
        if name != "dark" and d.section not in BEAT_SECTIONS and d.section != "buildup":
            return "whole"
        return name if name in PATTERNS else "whole"

    def _uplight_run(self, d, t: float, s: int, eid: str, pattern: str) -> float:
        """A cell's level (0..1) in the run along the walls, a step a beat (a bar when quiet): cell `eid` of
        step `s`, its note started by the pattern."""
        n = len(self.up_steps)
        quiet = self._uplight_quiet(d, t)
        grid = self.downbeat_times if quiet else self.beats
        k = bisect.bisect_right(grid, t) - 1
        if k < 0 or not n:
            return 0.0
        k0 = min(bisect.bisect_left(grid, d.start - 0.02), k)  # the phrase's first step: the run starts at the stage
        top = QUIET_LEVEL if quiet else PEAK_LEVEL if d.intensity >= PEAK_INTENSITY else RUN_LEVEL
        if pattern == "dark":
            return 0.0
        hold, release = (HOLD_STEPS, RELEASE_STEPS) if pattern == "whole" else (CELL_HOLD, CELL_RELEASE)
        if pattern == "comet":
            release = COMET_RELEASE
        lag_of, rank, idx = PATTERNS[pattern], self.up_rank.get(eid, 0.0), self.up_index.get(eid, 0)
        if eid in self.up_single:
            lag_of = PATTERNS["whole"]
        v = 0.0
        for j in range(max(k0, k - math.ceil(hold + release + 1)), k + 1):
            if (j - k0) % n != s:
                continue
            length = float(grid[j + 1] - grid[j]) if j + 1 < len(grid) else self.beat_info(t)[2] * (4 if quiet else 1)
            dt = t - float(grid[j]) - lag_of(rank, j - k0, idx) * length
            if dt >= 0:
                v = max(v, _release(dt, top, hold * length, release * length))
        return v

    def _uplight_lean(self, t: float) -> list[float]:
        """How far each step leans in (0 up .. 1 leaning): only in the surprise phrase."""
        n = len(self.up_steps)
        if self.surprise is None or not 0 <= self.surprise < len(self.plan) or not n:
            return [0.0] * n
        b = self.beats
        k = bisect.bisect_left(b, self.plan[self.surprise].start - 0.02)
        out = []
        for s in range(n):
            if k + s + SURPRISE_HOLD_BEATS >= len(b):
                out.append(0.0)
                continue
            t_in, t_out = float(b[k + s]), float(b[k + s + SURPRISE_HOLD_BEATS])
            travel = max((a[3] for a in self.up_aim.values()), default=0.0) or 0.3  # (pars only: their light comes up)
            out.append(_ease(min(max((t - t_in) / travel, 0.0), 1.0)) - _ease(min(max((t - t_out) / travel, 0.0), 1.0)))
        return out

    @staticmethod
    def _joe_dimmer(level: float, intensity: float, safe: float) -> float:
        """Uncle Joe: an uplighter's level after the phrase's intensity, which scales only the run above the floor
        (scaled whole, a calm phrase would sink the uplighting under it)."""
        return safe * (JOE_LEVEL + max(level - JOE_LEVEL, 0.0) * intensity)

    def _beat_in_bar(self, j: int) -> int:
        """Beat j's place in its bar (0 the downbeat)."""
        b = self.beats
        k = bisect.bisect_right(self.downbeat_times, float(b[j]) + 0.02) - 1
        if k < 0:
            return j % 4
        return j - bisect.bisect_left(b, float(self.downbeat_times[k]) - 0.02)

    def _uplight_play(self, d, t: float, play: str, eid: str, pattern: str, cols) -> tuple[float, tuple]:
        """A cell's level (0..1) and colour in the ring's play: notes on the beat grid over a bed, a colour that
        steps on the beat."""
        n = max(self.up_n, 1)
        i, side = self.up_ring.get(eid, 0), self.up_side.get(eid, 0)
        rank, idx = self.up_rank.get(eid, 0.0), self.up_index.get(eid, 0)
        peak = d.intensity >= PEAK_INTENSITY
        top = PEAK_LEVEL if peak else RUN_LEVEL
        nc = len(cols)
        col = lambda k: cols[k % nc]  # noqa: E731
        if play in ("tide", "breathe", "spin"):  # calm: no beat to lock on, all of them glowing
            bars, k = self.downbeat_times, bisect.bisect_right(self.downbeat_times, t) - 1
            bar_s = float(bars[k + 1] - bars[k]) if 0 <= k < len(bars) - 1 else self.beat_info(t)[2] * 4
            if play == "tide":  # the palette as a tide round the room, a turn in four bars
                x = (i / n + (t - d.start) / (bar_s * 4)) * nc
                a, w = int(math.floor(x)), x - math.floor(x)
                w = _ease(w)
                c = tuple(p + (q - p) * w for p, q in zip(col(a), col(a + 1)))
                return CALM_LEVEL, c
            if play == "spin":  # every uplighter its own colour, the colours turning a place a bar
                kk = max(k, 0)
                w = _ease((t - float(bars[kk])) / (bar_s * 0.25)) if k >= 0 else 1.0
                c0, c1 = col(i + kk - 1), col(i + kk)
                return CALM_LEVEL, tuple(p + (q - p) * w for p, q in zip(c0, c1))
            v = CALM_LEVEL  # breathe: a slow note on every downbeat, neighbours in two colours swapping each bar
            if k >= 0:
                v = max(v, _release(t - float(bars[k]), min(top, CALM_LEVEL + 0.25), bar_s * 0.25, bar_s * 0.75))
            return v, col(i % 2 + max(k, 0))
        b = self.beats
        k = bisect.bisect_right(b, t) - 1
        if k < 0:
            return BED_LEVEL, col(0)
        k0 = min(bisect.bisect_left(b, d.start - 0.02), k)
        length = float(b[k + 1] - b[k]) if k + 1 < len(b) else self.beat_info(t)[2]
        every = 2 if length < FAST_BEAT_S else 1
        lag_of = PATTERNS.get(pattern) if pattern not in ("whole", "dark") else None
        bed = BED_LEVEL
        v = 0.0
        c = col(0)
        if play == "fill":  # the ring fills up from stage left and right to the drop, a light a beat; then the halves
            # take turns on the beat
            span = max(bisect.bisect_left(b, d.end - 0.02) - k0, 1)
            lit = math.ceil((k - k0 + 1) / span * n)
            far = min(i, n - 1 - i) * 2 + (i > (n - 1) / 2)  # its place counted from both ends of the ring
            c = col(2) if far < lit else col(0)
            if far < lit:
                bed = top * 0.8
            last_bar = bisect.bisect_left(b, d.end - 0.02) - k <= 4
            for j in range(max(k0, k - 2), k + 1):
                hit = (
                    far == lit - 1
                    and j == k
                    or (last_bar and (j - k0) % every == 0 and (i + (j - k0) // every) % 2 == 0)
                )
                if hit:
                    dt = t - float(b[j])
                    if dt >= 0:
                        v = max(v, _release(dt, top, 0.25 * length, 0.75 * length))
            return max(v, bed), c
        p = k - k0  # beats into the phrase
        for j in range(max(k0, k - 3), k + 1):
            if (j - k0) % every:
                continue
            q, bib = j - k0, self._beat_in_bar(j)
            hold, release, level = 0.25, 0.75, top
            if play in GROUPS:  # the ring in groups taking turns, a group a beat, the downbeat's hardest
                g, split, order = GROUPS[play]
                g = max(min(g, n), 1)
                mine = i * g // n if split == "block" else i % g
                if order == "pingpong" and g > 1:
                    r = q % (2 * g - 2)
                    turn = r if r < g else 2 * g - 2 - r
                elif order == "scatter":
                    turn = [x for x in SCATTER if x < g][q % g]
                else:
                    turn = q % g
                if mine != turn:
                    continue
                hold, release = 0.3, 1.2
                level = top if bib == 0 else top * 0.8
                cj = col(mine + q // (g * 2))
            elif play == "boomtac":  # every other uplighter on the kick, the rest on the snare
                if (i % 2) != (bib % 2):
                    continue
                hold, release, cj = 0.4, 1.0, col(i % 2 * 2 + q // 8)
            elif play == "sides":  # stage left on one and three, stage right on two and four
                if side != bib % 2:
                    continue
                hold, release, cj = 0.4, 1.0, col(side + q // 4)
            elif play == "chase":  # heads running round the room a place a beat, with a tail
                gap = max(n // max(n // 4, 1), 1)
                if (i - q // every) % gap:
                    continue
                hold, release, cj = 0.2, 1.6, col(2 + q // (gap * 2))
            elif play == "rainbow":  # every uplighter its own colour, turning a place a beat; every other one lifted
                if bib or (i + (q // 4)) % 2:  # on the downbeat, the other half the bar after
                    continue
                hold, release, cj = 0.5, 2.0, None
            else:
                continue
            lag = lag_of(rank, q, idx) * length if lag_of and eid not in self.up_single else 0.0
            dt = t - float(b[j]) - lag
            if dt >= 0:
                e = _release(dt, level, hold * length, release * length)
                if e > v and cj is not None:
                    c = cj
                v = max(v, e)
        if play == "rainbow":
            w = _ease((t - float(b[k])) / (0.2 * length))
            c = tuple(x + (y - x) * w for x, y in zip(col(i + p - 1), col(i + p)))
            bed = top * 0.6
        elif v <= 0.0:  # between its notes: the colour it played last
            c = col(i % 2 + p // 4)
        return max(v, bed), c

    def _uplight_states(self, d, t: float, out: dict[str, State]) -> None:
        """The uplighters' states in a look (before its intensity: the phrase sets their level)."""
        if not self.uplight_ids:
            return
        cols = self._colours(d)
        col = cols[0]
        accent = cols[2 % len(cols)]
        joe = self.uncle_joe
        pattern = self._uplight_pattern(d)
        quiet = self._uplight_quiet(d, t)
        play = self._up_play(d, quiet)
        if pattern == "dark" and not joe:
            play = "run"  # (blacked out: room for the heads)
        lean_now, lean_dmx = self._uplight_lean(t), self._uplight_lean(t + DMX_LEAD_S)
        for s, ids in enumerate(self.up_steps):
            for eid in ids:
                if play == "run":
                    level, c = self._uplight_run(d, t, s, eid, pattern), col
                    if joe:  # the run's notes lift the light from its rest and play the accent colour
                        k = min(level / PEAK_LEVEL, 1.0)
                        c = tuple(a + (b - a) * k for a, b in zip(col, accent))
                else:
                    level, c = self._uplight_play(d, t, play, eid, pattern, cols)
                level = max(level, lean_now[s])  # leaning in: lit full
                if joe:  # never dark: the play rides above the uplighting's rest
                    level = JOE_LEVEL + (1.0 - JOE_LEVEL) * min(level / PEAK_LEVEL, 1.0)
                pan, up, lean, _ = self.up_aim[eid]
                out[eid] = State(
                    dimmer=level,
                    r=c[0],
                    g=c[1],
                    b=c[2],
                    pan=pan,
                    tilt=up + (lean - up) * lean_now[s],
                    dmx_pan=pan,
                    dmx_tilt=up + (lean - up) * lean_dmx[s],
                )
