"""Wall uplighters (rig/uplights.py): tilting bars and pars on the floor by the walls, for depth in the room and on
camera. A par has no motor: it plays the run and its cells, and at the surprise it only lights up full.

- **aim**: straight up, along the wall onto the ceiling, all night. They are no moving heads: the heads' motion
  never drives them.
- **light**: a run along the walls on the beat grid, one step a beat from the stage to the back of the room (bars
  at the same depth, a mirrored pair across the room, are one step). Each step is a note: on at the beat, held,
  let go gently while the next one comes, so the run flows instead of blinking. The level is the phrase's (the
  look's intensity), not the loudness from moment to moment, and well under the heads' (a layer behind the show:
  they leave the heads their headroom), except at the peaks (a phrase at full intensity: the drops), where a
  step lights its cells full. An RGBW bar has no dimmer: at 55% of a saturated colour it hardly showed. Where the
  beat doesn't drive the music (a breakdown, an intro, the kick gone), the run steps once a bar, softer.
- **cells**: how a bar's cells play each step is the director's pick per phrase (`Decision.wall_cells`,
  director/rules.py; PATTERNS below): one light in calm phrases; in phrases that drive, a pattern along the bar. Each
  cell is its own short note started on the grid (never off it), so only part of the bar is lit at a time: it
  moves, and stays dimmer.
- **move**: only at the night's surprise (`surprise`: a phrase the show arc grants once or twice a night, the
  moment the LED wall counts into; show/arc.py). On its downbeat the steps lean in towards the room, one a beat,
  lit full; four bars later they stand back up, one a beat. Never more: a move seen every drop is no surprise.
- **Uncle Joe** (the night card's switch, show/arc.py): the uplighting never goes dark, so nobody walking to the
  toilets in the dark trips. The run keeps playing, as colour: every uplighter rests at JOE_LEVEL in the phrase's
  base colour, and a step's note lifts it from there towards full in the accent colour. A phrase that would black
  them out (dark) keeps them at rest.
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
RUN_LEVEL = 0.55  # a step at its peak: well under the heads, so they keep their headroom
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
        placed.sort(key=lambda p: p[0])  # from the stage to the back of the room
        for y, ids in placed:
            if self.up_steps and y - self._up_step_y < STEP_GAP_M:
                self.up_steps[-1] += ids
            else:
                self.up_steps.append(list(ids))
                self._up_step_y = y

    def _uplight_quiet(self, d, t: float) -> bool:
        """No beat to lock on: a calm section, or the kick gone for a while inside one."""
        if d.section not in BEAT_SECTIONS:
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

    def _uplight_states(self, d, t: float, out: dict[str, State]) -> None:
        """The uplighters' states in a look (before its intensity: the phrase sets their level)."""
        if not self.uplight_ids:
            return
        cols = self._colours(d)
        col = cols[0]
        accent = cols[2 % len(cols)]
        joe = self.uncle_joe
        pattern = self._uplight_pattern(d)
        lean_now, lean_dmx = self._uplight_lean(t), self._uplight_lean(t + DMX_LEAD_S)
        for s, ids in enumerate(self.up_steps):
            for eid in ids:
                level = max(self._uplight_run(d, t, s, eid, pattern), lean_now[s])  # leaning in: lit full
                c = col
                if joe:  # never dark: the run's notes lift the light from its rest and play the accent colour
                    k = min(level / PEAK_LEVEL, 1.0)
                    level = JOE_LEVEL + (1.0 - JOE_LEVEL) * k
                    c = tuple(a + (b - a) * k for a, b in zip(col, accent))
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
