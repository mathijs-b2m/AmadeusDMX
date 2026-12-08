"""A row of moving bars (rig/barrows.py): tilting bars side by side across the room, played as one instrument.

To the show its cells are heads like any other (the phrase's light, colour, strobes, the drop: all of it reaches
them), but a row of bars can do what single heads can't, and a path drawn for a head with a pan motor leaves a bar
standing nearly still. So the row plays its own version of the phrase:

- **tilt figures**, bar by bar, from the phrase's movement and formation. The bars nod as one wall of light, roll a
  wave along the row, writhe like a snake, turn over like a plane of beams, dip out one after the other, open from
  the middle out, cross like scissors (every other bar the other way), tip over like a see-saw (one end forward while
  the other stands up), clap (the left half against the right) or open and close like a flower (the middle against
  the ends). A movement that lands on the beat steps the figure on the beat; "still" holds the figure as a pose,
  drifting (heads never freeze). How far a bar swings follows its own tilt motor: big where it can make it, never a
  move it can't land.
- **where it points** (ROW_AIMS): a standing row plays low over the floor into the room ("audience") or up over the
  stage and back to the performers ("up"). A bar's `bar_aim` says which; else the row's place does: with the DJ on
  the floor among the audience and the row in front of them it plays into the room, else up.
- **the line of light**: where the heads take the kick, the row plays the kick as one line of cells from end to end
  (LINES below): a wipe there and back, opening from the middle, closing in, a ripple, every bar its own streak or
  from its middle to its tips, whole bars rolling along or bursting from the middle, bar by bar, filling up, every
  other bar or cell in turn, left and right, scattered, a comet. Every cell is a note started by the kick (the kick
  leads, the line follows within the beat), held and let go gently. Which line a phrase plays goes round by
  section, like the wall uplighters' cells; calm phrases play the row as one light.
"""

from __future__ import annotations

import math

import numpy as np

from amadeus.director.style import BEAT_SECTIONS
from amadeus.engine.motion import DEFAULT_MOTION, RIG_CLEAR_M, plan_motion
from amadeus.engine.timing import MIN_GAP_S, _release
from amadeus.rig import barrows

SWING_DEG = (20.0, 26.0, 32.0, 36.0)  # how far a bar tilts either side of its aim, by the phrase's intensity
CYCLE_BEATS = (16.0, 8.0, 4.0, 2.0)  # a figure's cycle, by intensity: slow when calm, a wave every two beats at peaks
BED_CYCLE_BEATS, BED_SWING_DEG = 8.0, 12.0  # in the heads' bed (motion.py): a wave no faster and no bigger than this
STEP_BEATS = (2, 2, 1, 1)  # a stepped figure: a step every this many beats (four steps a cycle)
# Where a standing row points (elevation: 0 level towards the audience, 90 straight up, past 90 back over the stage):
# its lowest and highest, and its middle by the phrase's aim. A curtain of beams is what a row of bars is for, so the
# ceiling guard doesn't hold it down (nor the wall uplighters).
# - "audience": low over the floor into the room, where the haze shows every beam; up only at the top of a swing.
# - "up": atmosphere over the stage: up, and back towards the performers.
# A bar says which with `bar_aim` (the row takes its first bar's); else the row's place does (row_aim).
ROW_AIMS = {
    "audience": {"range": (8.0, 50.0), "crowd": 22.0, "sky": 30.0, "stage": 30.0},
    "up": {"range": (48.0, 112.0), "crowd": 68.0, "sky": 84.0, "stage": 96.0},
}
LOWEST_DOWN_DEG, HIGHEST_DOWN_DEG = -100.0, -20.0  # a hung bar: from a little past straight down to out over the crowd
CLEAR_LEAST_DEG = 20.0  # a row keeps clear of the fixtures over it while that leaves it this much swing
EYE_MARGIN_DEG = 4.0  # with eye safety on, a row stays this far over the eye rule for low heads
DRIFT_DEG, DRIFT_BEATS = 4.0, 32.0  # a pose's slow drift
STEPPED = {"step_on_beat", "bounce", "swing", "zigzag", "sway"}  # movements that land on the beat
FIGURES = {  # by formation: the figures a phrase picks from (by its path's variant: a return plays the next)
    "sync": ("nod", "seesaw", "clap", "twist"),
    "mirror": ("open", "flower"),
    "wave": ("wave", "chase", "snake", "twist"),
    "fan": ("scissor", "flower", "clap"),
    "cross": ("scissor", "seesaw", "clap"),
    "focus": ("flower", "open"),
}
CHASE_SWING = 0.75  # a chase's dip is quicker than a wave: this much of the swing, so the motor still makes it

SPREAD = 0.5  # the line crosses the row in this share of the time to the next hit
LINE_MARGIN_S = 0.03  # … and so much shorter that a cell's two starts stay a flicker's gap (MIN_GAP_S) apart
CELL_HOLD, CELL_RELEASE = 0.15, 0.45  # a cell's note in a line, in the same measure: short, so the line travels
COMET_RELEASE = 1.0  # a comet's cells let go this slowly: a tail behind its head
ROW_LIGHTS = {"pulse", "stutter", "beat", "alternate", "random", "run"}  # head light on the kick: the row's line
TURN_LIGHTS = {"pulse", "stutter", "beat"}  # … of which these share the kicks out by the phrase's pattern
GLOW = {"pulse": 0.25, "stutter": 0.25}  # the level a light keeps between its hits (looks.py)


# A cell's start after its hit (0..1 of SPREAD), or None when it sits this hit out. x: its place along the row (0 at
# stage left, 1 at stage right); i, n: its bar and how many bars; r: its place along its own bar; k: its number along
# its bar; h: the hit's number.
def _pair(i: int, n: int) -> int:  # a bar's mirrored pair, counted from the outside in
    return min(i, n - 1 - i)


LINES = {
    "whole": lambda x, i, n, r, k, h: 0.0,  # one light
    "wipe": lambda x, i, n, r, k, h: x if h % 2 == 0 else 1 - x,  # end to end, and back on the next hit
    "open": lambda x, i, n, r, k, h: abs(2 * x - 1),  # from the middle of the row out to both ends
    "close": lambda x, i, n, r, k, h: 1 - abs(2 * x - 1),  # from both ends in: gathering
    "ripple": lambda x, i, n, r, k, h: abs(2 * x - 1) if h % 2 == 0 else 1 - abs(2 * x - 1),  # out, then back in
    "zip": lambda x, i, n, r, k, h: (r if (i < n / 2) == (h % 2 == 0) else 1 - r) * 0.5,  # every bar its own streak,
    # towards the middle of the row, away from it on the next hit
    "tips": lambda x, i, n, r, k, h: abs(2 * r - 1) * 0.5,  # every bar from its own middle out to its tips
    "roll": lambda x, i, n, r, k, h: (i if h % 2 == 0 else n - 1 - i) / n,  # whole bars, one after the other, and back
    "burst": lambda x, i, n, r, k, h: ((n + 1) // 2 - 1 - _pair(i, n)) / ((n + 1) // 2),  # whole bars, middle out
    "steps": lambda x, i, n, r, k, h: 0.0 if h % ((n + 1) // 2) == _pair(i, n) else None,  # a pair of bars a hit,
    # from the outside in
    "fill": lambda x, i, n, r, k, h: 0.0 if _pair(i, n) <= h % ((n + 1) // 2) else None,  # … the row filling up,
    # a pair more every hit, then from the ends again
    "split": lambda x, i, n, r, k, h: 0.0 if (i + h) % 2 == 0 else None,  # every other bar, taking turns
    "halves": lambda x, i, n, r, k, h: 0.0 if (x < 0.5) == (h % 2 == 0) else None,  # left, right, left, right
    "checker": lambda x, i, n, r, k, h: 0.0 if (i + k + h) % 2 == 0 else None,  # every other cell, swapping
    "scatter": lambda x, i, n, r, k, h: ((k * 7 + i * 4 + 3) % 11) / 10,  # the cells in a fixed scattered order
    "comet": lambda x, i, n, r, k, h: x,  # a wipe with a long tail (COMET_RELEASE)
}
RULE_LINES = {  # by section, one after the other as the section's phrases come by
    "groove": ["whole", "wipe", "open", "split", "roll", "halves", "tips"],
    "verse": ["whole", "open", "whole", "wipe", "tips"],
    "buildup": ["close", "steps", "zip", "fill", "ripple"],
    "chorus": ["wipe", "open", "zip", "split", "roll", "tips", "checker", "burst"],
    "drop": [
        "wipe",
        "open",
        "zip",
        "steps",
        "roll",
        "comet",
        "checker",
        "burst",
        "close",
        "split",
        "ripple",
        "scatter",
        "fill",
        "halves",
        "tips",
    ],  # fmt: skip
}
GENTLE_LINES = ["whole", "open", "whole", "wipe", "tips", "whole", "roll"]  # under intensity 2
# simple four-on-the-floor music (a style on the grid: disco, pop): only the lines whose cells all land on the beat
ON_BEAT_LINES = {"whole", "steps", "fill", "split", "halves", "checker"}


def line_for(d, n_before: int) -> str:
    """The line a row of bars plays its kicks as in phrase `d`, the `n_before`-th of its section."""
    options = RULE_LINES.get(d.section)
    if not options or d.section not in BEAT_SECTIONS and d.section != "buildup":
        return "whole"
    if d.intensity < 2 and d.section != "buildup":
        options = GENTLE_LINES
    return options[n_before % len(options)]


def _widest(els: np.ndarray, blocked: np.ndarray) -> tuple[float, float] | None:
    """The widest run of elevations not blocked, if it spans at least CLEAR_LEAST_DEG."""
    best, start = (0, 0), None
    for k, b in enumerate([*blocked, True]):
        if not b and start is None:
            start = k
        elif b and start is not None:
            best, start = max(best, (k - start, start)), None
    n, k0 = best
    if n < 1 or els[k0 + n - 1] - els[k0] < CLEAR_LEAST_DEG:
        return None
    return float(els[k0]), float(els[k0 + n - 1])


def figure_for(movement: str, formation: str, var: int) -> str:
    """The tilt figure a row of bars plays for a phrase's movement and formation (`var`: its path's variant)."""
    if movement in ("scissor", "interleave"):  # (the interleave's halves: every other bar the other way)
        return "scissor"
    if movement in ("tilt_wave", "twister", "bed"):
        return "open" if formation == "mirror" else "wave"
    pick = FIGURES.get(formation, FIGURES["sync"])
    return pick[var % len(pick)]


def figure(name: str, i: int, n: int, var: int = 0) -> tuple[float, float]:
    """Bar i of n in a figure: (how far it swings and which way: -1..1, how much of a cycle it runs behind)."""
    s = 2 * i / (n - 1) - 1 if n > 1 else 0.0
    back = (var // 2) % 2 == 1  # every other time the other way round
    along = n - 1 - i if back else i
    if name in ("wave", "chase"):  # a wave rolling along the row; a chase: one bar after the other dips out
        return 1.0, along / n
    if name == "snake":  # more than a wave and a half on the row at once: neighbours far apart, it writhes
        return 1.0, (1.6 * along / n) % 1.0
    if name == "twist":  # half a wave over the row: a plane of beams turning over
        return 1.0, along / (2 * n)
    if name == "open":  # mirrored: from the ends to the middle (or from the middle out), a quarter cycle in all
        pairs = (n + 1) // 2
        m = min(i, n - 1 - i)
        return 1.0, (pairs - 1 - m if back else m) / (2 * pairs)
    if name == "scissor":  # every other bar the other way
        return (-1.0 if i % 2 else 1.0), 0.0
    if name == "seesaw":  # a plank: one end forward as the other stands up
        return (-s if back else s), 0.0
    if name == "clap":  # the left half against the right half
        return (0.0 if s == 0 else math.copysign(1.0, s)), 0.0
    if name == "flower":  # the middle against the ends: opening and closing
        return math.cos(math.pi * s), 0.0
    return 1.0, 0.0  # nod: one wall of light


def swing(name: str, u):
    """A figure's swing (-1..1) at `u` cycles: a sine, or for a chase a dip out of the line and back."""
    if name == "chase":
        return 2 * np.cos(math.pi * u) ** 4 - 1
    return np.sin(2 * math.pi * u)


def row_aim(bars: list[dict], y: float, stage: dict, dj) -> str:
    """Where a standing row of bars points (ROW_AIMS): what its bars say (`bar_aim`), else by its place: with the
    DJ on the floor among the audience and the row in front of them, low into the room; else (along the front of a
    stage, behind the DJ) up over the stage."""
    for f in bars:
        if f.get("bar_aim") in ROW_AIMS:
            return f["bar_aim"]
    return "audience" if stage.get("dj_floor") and y > float(dj[1]) else "up"


class BarRowMixin:
    """Rows of moving bars: their tilt figures and their line of light."""

    def _init_barrows(self, rig: dict, fixtures: dict):
        self.bar_rows: list[list[str]] = []  # per row: its bars (fixture ids), stage left to stage right
        self.row_cell: dict[int, dict] = {}  # head → where it is in its row
        cells: dict[str, list[int]] = {}
        for j, e in enumerate(self.heads):
            cells.setdefault(e["fixture"], []).append(j)
        for row in barrows.across_rows(rig):
            groups: dict[int, list[dict]] = {}  # (a bar given a group of its own by hand plays with that group)
            for f in row:
                if f["id"] in cells:
                    groups.setdefault(self.hgroup[cells[f["id"]][0]]["g"], []).append(f)
            for bars in groups.values():
                if len(bars) < 2:
                    continue
                js = [j for f in bars for j in cells[f["id"]]]
                xs = [float(self.head_pos[j][0]) for j in js]
                x0, width = min(xs), max(max(xs) - min(xs), 1e-6)
                aim = row_aim(bars, float(np.mean([self.head_pos[j][1] for j in js])), self.stage, self.dj_head)
                for i, f in enumerate(bars):
                    r = math.radians(f.get("rot_deg", 0.0))
                    front = np.array([-math.sin(r), math.cos(r), 0.0])  # the way the bar tilts, seen from above
                    if front[1] < 0:
                        front = -front  # towards the audience
                    own = sorted(cells[f["id"]], key=lambda j: float(self.head_pos[j][0]))
                    speed = float(plan_motion(f, self.head_fx[own[0]][1]).get("tilt_speed_dps", 0) or 0)
                    for k, j in enumerate(own):
                        self.row_cell[j] = {
                            "row": len(self.bar_rows),
                            "bar": i,
                            "bars": len(bars),
                            "x": (float(self.head_pos[j][0]) - x0) / width,
                            "r": k / max(len(own) - 1, 1),
                            "k": k,
                            "aim": aim,
                            "front": front,
                            "speed": speed or float(DEFAULT_MOTION["tilt_speed_dps"]),
                        }
                hung = bars[0].get("mount") == "hang"
                lo, hi = (LOWEST_DOWN_DEG, HIGHEST_DOWN_DEG) if hung else ROW_AIMS[aim]["range"]
                if not hung and self.stage.get("eye_safety"):  # the eye rule for low heads: the whole swing above
                    lo = max(lo, float(self.stage["audience_min_up_deg"]) + EYE_MARGIN_DEG)  # it, not bent up to it
                    hi = max(hi, lo + 2 * SWING_DEG[0])
                span = self._row_clear(js, lo, hi)
                for j in js:
                    self.row_cell[j].update(hung=hung, range=span)
                self.bar_rows.append([f["id"] for f in bars])

    def _row_clear(self, js: list[int], lo: float, hi: float) -> tuple[float, float]:
        """The part of a row's swing (elevations lo..hi) in which none of its beams shines into another fixture of
        the rig (a truss of heads over a row on the floor) nor into a zone the rig keeps beams out of: the widest
        stretch clear of them all. With hardly any room left (CLEAR_LEAST_DEG) the zones alone decide (the user's
        own rule; a swing squeezed into one would stand still), else the row keeps its swing."""
        mine = set(js)
        others = np.array([p for o, p in enumerate(self.head_pos) if o not in mine], dtype=float).reshape(-1, 3)
        els = np.arange(lo, hi + 0.5, 1.0)
        if len(els) < 2:
            return lo, hi
        e = np.radians(els)
        into_rig = np.zeros(len(els), dtype=bool)
        into_zone = np.zeros(len(els), dtype=bool)
        for j in js:
            front = self.row_cell[j]["front"]
            d = np.cos(e)[:, None] * front[None, :] + np.sin(e)[:, None] * np.array([0.0, 0.0, 1.0])[None, :]
            if len(others):
                v = others - np.asarray(self.head_pos[j], dtype=float)  # (O, 3)
                along = d @ v.T  # (A, O): how far along each beam each other fixture is
                across = np.sqrt(np.maximum((v * v).sum(axis=1)[None, :] - along * along, 0.0))
                into_rig |= ((along > RIG_CLEAR_M) & (along < 10.0) & (across < RIG_CLEAR_M)).any(axis=1)
            if self.zones.heads:  # a beam the zones bend is in one
                into_zone |= (d * self.zones.filter(self.head_pos[j], d)).sum(axis=1) < math.cos(math.radians(1.0))
        for blocked in (into_rig | into_zone, into_zone):
            span = _widest(els, blocked)
            if span is not None:
                return span
        return lo, hi

    # ------------------------------------------------------------ tilt

    def _row_dir_v(self, d, pos: np.ndarray, j: int, role: dict, aim: dict, aim_name: str) -> np.ndarray | None:
        """Where head j's bar points at `pos` (beats) in its row's figure; None for a head of no row, and for a
        movement that plays its own light (the pour)."""
        c = self.row_cell.get(j)
        movement = role["movement"]
        if c is None or movement == "pour":
            return None
        level = max(0, min(3, d.intensity))
        pace = max(d.pace, 1.0)
        var = self._path_var(d, movement)
        name = figure_for(movement, role["formation"], var)
        gain, behind = figure(name, c["bar"], c["bars"], var)
        beat_s = self._beat_s()
        amp = SWING_DEG[level] * (CHASE_SWING if name == "chase" else 1.0)
        lo, hi = c["range"]
        if c["hung"]:  # down over the crowd, as the phrase's aim says (an aim up: out over the crowd)
            centre = float(aim["el"]) if aim["el"] < 0 else HIGHEST_DOWN_DEG
        else:  # standing: its row's aim
            where = ROW_AIMS[c["aim"]]
            centre = where.get(aim_name, where["sky"])
        amp = min(amp, (hi - lo) / 2)
        centre = min(max(centre, lo + amp), hi - amp)
        if movement == "still":  # the figure as a pose, drifting slowly
            p = (0.0 if name == "nod" else 0.8 * gain * float(swing(name, 0.25 - behind))) + (
                DRIFT_DEG / max(amp, 1e-6)
            ) * np.sin(2 * math.pi * (pos / DRIFT_BEATS - behind))
        elif movement in STEPPED:  # four steps a cycle, each landing on its beat
            nb = max(1, round(STEP_BEATS[level] / pace))
            amp = min(amp, c["speed"] * nb * beat_s * 0.85)  # a step it lands before the beat after
            share = min(max(amp / max(c["speed"], 1.0) / (nb * beat_s) * 1.2, 0.25), 1.0)  # of a step: on its way
            k, frac = np.floor(pos / nb), np.mod(pos / nb, 1.0)
            x = np.clip((frac - (1 - share)) / share, 0.0, 1.0)
            q = (k + 0.5 - 0.5 * np.cos(math.pi * x)) / 4
            p = gain * swing(name, q - behind)
        else:  # a smooth swing: as far as the motor makes it in the cycle
            cycle = CYCLE_BEATS[level] / pace
            if movement == "bed":  # the bed: the row waves along with the heads' sheet, as slowly and as little
                cycle, amp = max(cycle, BED_CYCLE_BEATS / pace), min(amp, BED_SWING_DEG)
            amp = min(amp, c["speed"] * cycle * beat_s / (2 * math.pi) * 0.9)
            p = gain * swing(name, pos / cycle - behind)
        el = np.radians(np.clip(centre + amp * p, lo, hi))
        return np.cos(el)[:, None] * c["front"][None, :] + np.sin(el)[:, None] * np.array([0.0, 0.0, 1.0])[None, :]

    # ------------------------------------------------------------ light

    def _row_line(self, d) -> str:
        """Which line phrase `d` plays (line_for)."""
        forced = getattr(self, "_row_line_of", None)  # (tests: this phrase plays this line)
        if forced is not None and forced[0] is d:
            return forced[1]
        if getattr(self, "_row_lines_plan", None) is not self.plan:
            self._row_lines_plan, self._row_lines = self.plan, {}
        name = self._row_lines.get(id(d))
        if name is None:
            i = d.phrase if 0 <= d.phrase < len(self.plan) and self.plan[d.phrase] is d else 0
            n = sum(1 for p in self.plan[:i] if p.section == d.section)
            name = line_for(d, n)
            if getattr(self, "on_grid", False) and name not in ON_BEAT_LINES:  # a sweep within the beat: no
                on_beat = [x for x in RULE_LINES.get(d.section, ()) if x in ON_BEAT_LINES] or ["whole"]
                name = on_beat[n % len(on_beat)]
            self._row_lines[id(d)] = name
        return name

    def _row_lines_cut(self, last, d) -> set[str]:
        """The cells that cut from phrase `last` into `d` instead of fading: a row's, when either plays a line (a
        line fading into another lights a cell twice in a beat)."""
        if not self.row_cell or (self._row_line(last) == "whole" and self._row_line(d) == "whole"):
            return set()
        return {self.heads[j]["id"] for j in self.row_cell}

    def _row_light(
        self, d, t: float, j: int, light: str, trigger: str, hit: int, pattern: str, rank: int
    ) -> float | None:
        """Head j's level in its row's line of light, on the hits of `trigger` (`hit`: the one playing now). None:
        not the row's to play (no row, the row as one light, the kick out): the head's own light stands."""
        c = self.row_cell.get(j)
        if c is None or hit < 0 or light not in ROW_LIGHTS:
            return None
        name = self._row_line(d)
        if name == "whole":
            return None
        times, strengths = self._note_times(trigger)
        lag_of = LINES[name]
        hold_max, release_max = self._hit_shape()
        release = COMET_RELEASE if name == "comet" else CELL_RELEASE
        eid, nh, beat_s = self.heads[j]["id"], len(self.heads), self._beat_s()
        v = 0.0
        for h in range(max(0, hit - 2), hit + 1):
            if h >= len(times):
                break
            gap = min(float(times[h + 1] - times[h]) if h + 1 < len(times) else beat_s, 2 * beat_s)
            if gap < MIN_GAP_S:  # a flam: the hit after plays it
                continue
            if light in TURN_LIGHTS and not self._kick_on(pattern, eid, rank, nh, h):
                continue  # not this light's kick in the phrase's pattern
            lag = lag_of(c["x"], c["bar"], c["bars"], c["r"], c["k"], h)
            if lag is None:
                continue
            # (a line that turns round lights its end cell late, then first on the next hit: never closer than a
            # light may flicker)
            dt = t - float(times[h]) - lag * max(min(SPREAD * gap, gap - MIN_GAP_S - LINE_MARGIN_S), 0.0)
            if dt < 0:
                continue
            level = round((0.6 + 0.4 * min(1.0, float(strengths[h]))) * 5) / 5
            v = max(v, _release(dt, level, min(CELL_HOLD * gap, hold_max), min(release * gap, release_max)))
        glow = GLOW.get(light, 0.0)
        return glow + (1 - glow) * v
