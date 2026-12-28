"""Head motion: where each head points, and a motor simulation of how it really gets there."""

from __future__ import annotations

import bisect
import json
import math
import zipfile
import zlib
from pathlib import Path

import numpy as np

from amadeus import paths, system
from amadeus.director import Decision
from amadeus.director.decision import clock_of
from amadeus.engine.ambience import NAME as AMBIENCE
from amadeus.engine.looks import PREDROP_BEATS, XFADE
from amadeus.engine.rings import RING_FORMATIONS
from amadeus.engine.timing import _ease
from amadeus.library import fixtures as fxlib
from amadeus.rig import geometry, sections
from amadeus.rig import trusses as T
from amadeus.timecode.wobble import FLAT_ACCEL, FLAT_SPEED

MOTION_FPS = 50


TRAJ_CACHE = paths.CACHE / "trajectories"
IK_VERSION = 3  # the solver: cached paths made by an older one are made again (2: unreachable aims keep their turn,
# heads start on the pan turn in the middle of their range; 3: a shared motor follows its middle cell)


DMX_LEAD_S = 0.12  # pan/tilt targets go out this early, so the head lands on the beat


MIN_BEAT_SWING_DEG = 30  # below this a one-beat move looks like a twitch: use two beats instead


TEMPO = [0.6, 1.0, 1.5, 2.0]  # path speed per intensity level: slow when calm, twice as fast at peaks


MOVE_SCALE = [0.6, 0.8, 1.0, 1.2]  # movement size per intensity level: calm parts move less, drops more


POINT_DISTANCE_M = 3.0  # focus/cross: how far in front of the rig the shared point floats
FOCUS_SPREAD_M = 1.5  # …and how wide the heads spread around it: never every beam into one single spot


# The twister: every head circles a shared point in front of the rig, each a step further round than its neighbour.
TWIST_BEATS = (16, 16, 8, 4)  # beats per turn, per intensity level (the same speed for all, or the shape falls apart)
TWIST_MAX_BEATS = 32  # motors too slow for a turn: it takes twice as long, it never gets smaller
TWIST_REACH_M = 4.0  # how far out the shape's waist floats (a wide rig: half its width)
TWIST_DEG = 25.0  # the circle's size, seen from the rig
TWIST_SIZE = {"fan": 1.5, "focus": 0.5}  # wide, a tight rope
TWIST_RING_DEG = 45.0  # on a ring: how far round its beams reach past straight across, like rings.py's twister

# The bed: the beams of the whole rig side by side in one flat fan over the crowd, like a laser's sheet of light, a
# slow wave rolling through it. Gentle by design: it is the sheet that shows, so every head moves little and slowly.
BED_BEATS = (16, 8, 8, 8)  # beats per wave, per intensity level
BED_WAVE_DEG = 9.0  # how far the wave lifts and lowers each beam
BED_RIPPLE = 0.3  # …with a smaller, quicker wave running the other way through it: water, not a sine
BED_SWELL_DEG, BED_SWELL_BEATS = 5.0, 32.0  # the whole bed rising over the crowd and sinking onto it
BED_FAN_DEG = {"fan": 45.0, "focus": -25.0, "cross": -25.0}  # how far the outer beams turn out (crossed: woven)
BED_FAN_DEFAULT_DEG = 22.0
# Played at the crowd, every beam of the rig ends on one line across the room over the crowd, and it is that line
# that waves: the rows' sheets (the truss's coming down, the floor's going up) meet there instead of cutting through
# each other.
BED_HEIGHT_M = 2.3  # the line's height at rest: just over the crowd's heads
BED_FLOOR_M = 0.3  # …sinking onto the crowd as far as this over the floor
BED_LIFT_M = 2.0  # …and lifting over it this far (no higher than the rig's top heads, or just under the ceiling)
BED_NEAR_M = 4.0  # the line lies at least this far in front of the rig
BED_FAR = 0.8  # …and no further out than this share of the room
BED_SWAY, BED_SWAY_BEATS = 0.2, 24.0  # the fan swaying (opening and closing) by this share of itself

DJ_CLEAR_M = 0.8  # focus/cross: every beam passes the DJ's head at least this far off (other looks may sweep over them)
DJ_WAY_OUT = np.array([0.0, 0.6, 0.8])  # …on the side up and towards the audience when it would hit them square on


def clear_of_dj(head_pos: np.ndarray, d: np.ndarray, dj: np.ndarray) -> np.ndarray:
    """Beams of one head (rows of unit directions) that would pass the DJ's head too close, turned just past it: a look
    where all the beams meet would otherwise meet on the DJ, who stands in the middle of the rig. The further off a
    beam already is the less it turns, none at DJ_CLEAR_M, so the look goes on moving."""
    to_dj = dj - head_pos
    along = d @ to_dj
    off = d * along[:, None] - to_dj  # from the DJ's head to the nearest point of the beam
    dist = np.linalg.norm(off, axis=1, keepdims=True)
    way = DJ_WAY_OUT - d * (d @ DJ_WAY_OUT)[:, None]  # (across the beam: along it would turn nothing)
    length = np.linalg.norm(way, axis=1, keepdims=True)
    way = np.where(length > 1e-3, way / np.maximum(length, 1e-3), np.cross(d, [1.0, 0.0, 0.0]))
    side = off + np.clip(1 - dist / DJ_CLEAR_M, 0, 1) * DJ_CLEAR_M * way
    past = to_dj + side / (np.linalg.norm(side, axis=1, keepdims=True) + 1e-9) * DJ_CLEAR_M
    turned = past / np.linalg.norm(past, axis=1, keepdims=True)
    hits = (dist[:, 0] < DJ_CLEAR_M) & (along > 0) & (np.linalg.norm(to_dj) > DJ_CLEAR_M)
    return np.where(hits[:, None], turned, d)


def camera_heads(stage: dict, heads: int, parts: list[list[int]] | None = None) -> tuple[np.ndarray | None, set[int]]:
    """The camera the rig is filmed by (stage.camera_*) and which heads play towards it: `camera_share` of them, spread
    evenly over the rig, so the others keep the look around it. `parts`: heads that go together (a section, a mirrored
    pair), so left and right stay alike; without them head by head. None: no camera."""
    if stage.get("camera_x_m") is None or stage.get("camera_y_m") is None:
        return None, set()
    camera = np.array([stage["camera_x_m"], stage["camera_y_m"], stage.get("camera_z_m", CAMERA_HEIGHT_M)], dtype=float)
    share = min(max(float(stage.get("camera_share", CAMERA_SHARE)), 0.0), 1.0)
    units = parts if parts is not None else [[j] for j in range(heads)]
    return camera, {j for k, u in enumerate(units) if int((k + 1) * share) > int(k * share) for j in u}


def towards_camera(head_pos: np.ndarray, d: np.ndarray, camera: np.ndarray) -> np.ndarray:
    """A head's beams (a direction, or rows of them) pulled towards the camera: the look's movement stays, smaller."""
    to = camera - head_pos
    to = to / (np.linalg.norm(to) + 1e-9)
    out = d * (1 - CAMERA_PULL) + to * CAMERA_PULL
    return out / (np.linalg.norm(out, axis=-1, keepdims=True) + 1e-9)


def focus_spread(point: np.ndarray, d: np.ndarray, side: float, dz: float) -> np.ndarray:
    """Each head's own spot around a shared point (rows of `point`/`d`): across the beam by where the head
    is in the rig (left to the left), up or down a little by its height, so the beams never meet in one spot."""
    d = np.atleast_2d(d)
    d = d / (np.linalg.norm(d, axis=1, keepdims=True) + 1e-9)
    across = np.cross(d, [0.0, 0.0, 1.0])
    flat = np.linalg.norm(across, axis=1, keepdims=True) < 1e-3  # straight up or down: across is x
    across = np.where(flat, [1.0, 0.0, 0.0], across) / np.maximum(np.linalg.norm(across, axis=1, keepdims=True), 1e-3)
    up = np.cross(across, d)
    r = FOCUS_SPREAD_M / 2
    return point + across * side * r + up * float(np.clip(dz, -1, 1)) * r / 2


CAMERA_SHARE = 0.7  # the heads that play towards the camera, unless the rig says otherwise
CAMERA_PULL = 0.75  # how far their beams are pulled there: what is left of the look still moves them
CAMERA_HEIGHT_M = 1.6
DRIFT_U, DRIFT_V = 0.35, 0.4  # "still": a slow drift (share of the aim's swing, ~±20° / ±7°): never frozen
DRIFT_BEATS_U, DRIFT_BEATS_V = 16.0, 12.0  # …sideways and back in 16 beats, up and down in 12 (not in step)


# Paths come back many times a night: each time a path returns in a track it is drawn another way (path_variants).
PATH_LEVELS = (0.0, 0.4, -0.3)  # a sweep or a pendulum on a middle, a high or a low line (share of the aim's swing)
STEP_SPOTS = (  # step_on_beat: the spots it steps round, one per move
    ((-1, -0.6), (1, 0.4), (-0.4, 1), (0.6, -0.8)),  # the classic four
    ((-0.8, -0.8), (0.8, -0.8), (0.8, 0.8), (-0.8, 0.8)),  # a square
    ((0, 1), (0.9, -0.7), (-0.9, -0.7)),  # a triangle
    ((0, 1), (0, -1), (1, 0), (-1, 0)),  # a cross
)
# The sway (cumbia's basic step), one spot per move: out to the left and down, up in the middle, out to the right and
# down, up in the middle (u in SWAY_U of the reach: each move out or in three quarters of a full swing's move).
SWAY_SPOTS = ((-1.0, -0.6), (0.0, 0.6), (1.0, -0.6), (0.0, 0.6))
SWAY_U, SWAY_V = 0.75, 0.5
ZIGZAG = (-1.0, -0.5, 0.0, 0.5, 1.0, 0.5, 0.0, -0.5)  # zigzag: across and back, a step per move
WALK = (-0.6, -0.2, 0.2, 0.6, 0.2, -0.2)  # a bounce walking across (a swing climbing): a new place every two moves
ROSE_X = 1 / 0.769693  # the four-petal rose turned an eighth reaches only this far on either axis
PENDULUM_BEATS = 4.0  # pendulum: one side to the other per bar…
PENDULUM_HANG = 0.2  # …hanging at the end for this share of it, then swinging through to land on the one
SMOOTH_PATHS = {"sweep", "nod", "circle", "figure8", "spiral", "rose", "knot", "scissor"}  # loops: faster, a bit
# smaller at the peaks (the speed stays reachable)
# sized by the motors (or a drift)
FIXED_SIZE = {"bounce", "swing", "sway", "step_on_beat", "zigzag", "follow_lead", "still"}
# Flowing motion: most of the night a smooth path runs at a steady pace of its own, timed in seconds, not beats: the
# same speed at 100 or 175 BPM, and it eases from one phrase's pace into the next instead of starting over on the
# bar. The lights carry the rhythm. Only the peak drops land the heads on the beat (or what the operator chose:
# Decision.move_clock, show/prefs.py). Moves that are steps by nature (swing, bounce, sway, …) always land.
FLOW_BEAT_S = 0.5  # the paths' "beat" when flowing: their shapes keep their lengths in these
FLOW_TEMPO = (0.45, 0.6, 0.75, 0.9)  # …at this pace per intensity level: a circle in ~9 s calm, ~4.5 s at the peak
FLOW_EASE_S = 4.0  # a new phrase's pace eases in over this long
FLOW_FAST = 2.0  # "flow_fast": the same glide at this many times the pace
FLOW_MOVES = SMOOTH_PATHS | {"still", "pendulum", "ballyhoo", "tilt_wave", "bed", "twister"}
FLOW_BED_BEATS = 8.0  # the bed's wave, flowing (the pace per level makes it slower when calm)
FLOW_TWIST_BEATS = 8.0  # a twister's turn, flowing
FLOW_TILT_WAVE_BEATS = 4.0  # a tilt wave, flowing


def flow_rate(d: Decision) -> float:
    """A flowing path's pace in its phrase: its beats per second."""
    fast = FLOW_FAST if clock_of(d) == "flow_fast" else 1.0
    return fast * FLOW_TEMPO[max(0, min(3, d.intensity))] * math.sqrt(max(d.pace, 1.0)) / FLOW_BEAT_S


def flows(d: Decision, movement: str) -> bool:
    """Does `movement` (the phrase's, or its other groups') flow in this phrase, or land on the beat?"""
    if movement not in FLOW_MOVES:
        return False
    return clock_of(d) != "beat"


LOOK_OWN = {  # a decision's fields that are not its look (show/arc.py OWN_FIELDS): a held phrase differs only in these
    "phrase", "start", "end", "section", "dynamics", "intensity", "drop_score", "fog", "source", "confidence",
    "probabilities", "prompt", "brightness",
}  # fmt: skip


def path_variants(plan: list, track: str) -> dict[tuple[int, str], int]:
    """Which drawing of its path each phrase plays, per (phrase, movement): a path that comes back in a track is drawn
    the next way (MotionMixin._shape_v), starting somewhere else per track, so a night of circles is not one circle. A
    phrase that holds the look of the phrase before (the show arc holding a look) holds its drawing too."""
    stem = Path(track).stem
    count: dict[str, int] = {}
    out: dict[tuple[int, str], int] = {}
    prev = None
    for d in plan:
        look = {k: v for k, v in d.__dict__.items() if k not in LOOK_OWN}
        held = prev is not None and look == prev[1]
        for mv in sorted({d.movement, d.movement2, "still"}):
            if held and (prev[0].phrase, mv) in out:
                out[(d.phrase, mv)] = out[(prev[0].phrase, mv)]
                continue
            count[mv] = count.get(mv, -1) + 1
            out[(d.phrase, mv)] = count[mv] + zlib.crc32(f"{stem}:{mv}".encode()) % 12
        prev = (d, look)
    return out


WAVE_BEATS = 4.0  # a wave runs over the heads (of the rig or a group) within this many beats


CURVE_DEG = 20.0  # a bar whose cells tilt on their own fans out as a curve: its middle this much down, its ends up


TILT_WAVE_DEG = 30.0  # tilt wave: how far each head tilts up and down (a little less at the fast peak tempo)
TILT_WAVE_SPAN = 1.0  # …and how many waves the row shows at once (1: one full wave from end to end)


POUR_FLOOR_DEG = -70.0  # pour: the beams fall from the top of their aim down to the floor…
POUR_LOW_FLOOR_DEG = 15.0  # …heads standing on the floor fall to just over the crowd's heads instead
POUR_HOLD = 0.06  # share of a pour's cycle at the top, lit, before the fall
POUR_RELEASE_S = (0.12, 0.25)  # at the floor the light lets go over this long (shorter for a slow head), then
# the head flies back up dark
POUR_BEATS = (2, 4, 8)  # a pour's cycle: the shortest the slowest head can fall, let go and fly back up in
POUR_MARGIN = 0.03  # share of the cycle the head is back at the top before its next hit
POUR_LATE = 1.12  # …a slow head may still be finishing its climb as the hit comes (a few degrees, lit)


def _travel(dist: float, vmax: float, acc: float) -> float:
    """Seconds for a rest-to-rest move of `dist` degrees (accelerate, cruise, brake)."""
    if dist <= vmax * vmax / acc:
        return 2 * math.sqrt(dist / acc)
    return dist / vmax + vmax / acc


AIMS = {  # direction aims: centre azimuth/elevation and swing; point aims: (y centre, y half-range, z) of a surface
    # over the crowd and a little onto it, not steeply down: at -32 a 2.6 m truss lit the floor 2-4 m out
    "crowd": {"az": 0, "el": -14, "az_amp": 60, "el_amp": 14, "plane": (2.2, 1.5, 0.0)},
    "stage": {"az": 180, "el": -35, "az_amp": 60, "el_amp": 18, "plane": (-2.2, 1.0, 0.0)},
    "sky": {"az": 0, "el": 60, "az_amp": 50, "el_amp": 20, "plane": (1.0, 2.0, "ceiling")},
    "down": {"az": 0, "el": -70, "az_amp": 40, "el_amp": 12, "plane": (2.2, 1.5, 0.0)},  # a truss over the crowd
}


# a truss's `aim` (amadeus/rig/trusses.py) turns the director's aim for the heads on it: down plays the crowd under
# it (an aim at the sky stays: a build still goes up), towards the audience never plays back at the stage
TRUSS_AIMS = {"down": {"crowd": "down", "stage": "down"}, "audience": {"stage": "crowd"}}
DOWN_LOWEST_DEG = -88.0  # a tilt wave played down stays this side of straight down (past it the beam flips over)


RIG_CLEAR_M = 0.5  # a beam passing this close by another head shines into it


STAGE_FRONT_M = 2.5  # the stage aim (back at the DJ) only from a standing head at least this far in front of the DJ:
# from beside or behind them it lights nothing but the floor and the wall behind the booth; it frames them going up.
# (Not 1 m: GigBARs on stands at the front of a small stage, 1.7 m before the DJ, turned round and froze on the wall.)


LOW_HEAD_M = 1.0  # heads below this over what they stand on (the floor, the deck) aim up and over the crowd
# instead of down onto it


OPEN_SKY = {"el": 66, "az_amp": 60, "el_amp": 18}  # outdoors: the sky aim goes higher and wider (no ceiling)


LOW_CEILING_SWING_DEG = 12.0  # an upward aim under a low ceiling: this much swing below the ceiling limit


LOW_AIMS = {
    "crowd": {"el": 14, "el_amp": 15, "plane": (3.0, 1.5, 1.9)},  # focus points float above the crowd
    "stage": {"el": 30, "el_amp": 15, "plane": (-2.5, 1.0, 2.5)},  # up the back wall
}


DEFAULT_MOTION = {"pan_speed_dps": 180, "tilt_speed_dps": 150, "accel_dps2": 600}  # conservative if unknown


def plan_motion(fx: dict, defn: dict) -> dict:
    """The motion a head's moves are sized by: a stand-in (`plays_as`) moves like the model it stands in for, so it
    swings with them; where it really is (the trajectory) still follows its own motor."""
    if fx.get("plays_as") and (family := fxlib.family(fx)) != fx["fixture"]:
        return fxlib.get(family).get("motion") or defn.get("motion", DEFAULT_MOTION)
    return defn.get("motion", DEFAULT_MOTION)


def _slew(target: np.ndarray, vmax: float, amax: float, dt: float) -> np.ndarray:
    """Follow `target` like a motor: |velocity| <= vmax, |acceleration| <= amax, braking in time."""
    out = np.empty_like(target)
    pos, vel = float(target[0]), 0.0
    for i, goal in enumerate(target):
        err = goal - pos
        v_want = math.copysign(min(vmax, math.sqrt(2 * amax * abs(err))), err)  # slow down before arriving
        vel += max(-amax * dt, min(amax * dt, v_want - vel))
        pos += vel * dt
        out[i] = pos
    return out


class MotionMixin:
    """Head targets per phrase and the motor simulation behind them (cached on disk)."""

    def _reach(self, j: int) -> dict[str, tuple[float, float]]:
        """How big a beat-locked swing head j can land at this song's tempo, per aim, as (u, v) multipliers.

        A move gets one beat if the head can make a clear swing (>= MIN_BEAT_SWING_DEG) in that time,
        otherwise two beats: twice the time is four times the distance for a motor that accelerates.
        Distance with a triangular speed profile: accel * t^2 / 4, capped by top speed and 90°.
        """
        fx, defn = self.head_fx[j]
        motion = plan_motion(fx, defn)
        period = float(np.median(np.diff(self.beats))) if len(self.beats) > 2 else 0.45

        def reach(vmax, acc, beats):
            t = 0.9 * period * beats  # leave a little rest at each landing
            return min(acc * t * t / 4, vmax * t * 0.75, 90.0)

        axes, frac = {}, {}
        for axis in ("pan", "tilt"):
            vmax = motion[f"{axis}_speed_dps"]
            acc = motion.get(f"{axis}_accel_dps2", motion["accel_dps2"])
            beats = 1 if reach(vmax, acc, 1) >= MIN_BEAT_SWING_DEG else 2
            dist = reach(vmax, acc, beats)
            axes[axis] = (dist, beats)
            frac[axis] = min(0.98, _travel(dist, vmax, acc) / (beats * period))  # share of the move spent travelling
        self.move_beats[j] = (axes["pan"][1], axes["tilt"][1])
        self.move_travel[j] = (frac["pan"], frac["tilt"])
        out = {}
        for name, aim in AIMS.items():
            if geometry.over_ground(self.head_pos[j], self.stage) < LOW_HEAD_M:
                aim = {**aim, **LOW_AIMS.get(name, {})}
            out[name] = (axes["pan"][0] / aim["az_amp"], axes["tilt"][0] / aim["el_amp"])
        return out

    def _follow_lead(self, t: float, j: int) -> tuple[float, float]:
        """Up/down with the melody's pitch; a sideways step with each new note (eased, motor-friendly)."""
        v = float(self.lead_pitch[self._frame(t)]) * 2 - 1
        i = bisect.bisect_right(self.lead_t, t)

        def spot(k):  # a well-spread sideways position per note (golden ratio), different per head
            return ((k * 0.618 + j * 0.37) % 1.0) * 2 - 1

        if i == 0:
            return 0.0, v
        a = _ease(min((t - self.lead_t[i - 1]) / 0.35, 1.0))
        return 0.7 * (spot(i - 1) + (spot(i) - spot(i - 1)) * a), v

    def _shape(
        self, m: str, pos: float, seed: int, tempo: float = 1.0, j: int = 0, var: int = 0
    ) -> tuple[float, float]:
        """_shape_v at one position.

        Positions depend on the musical position (beat number + fraction), never on
        t / beat-length: the beat length wobbles, and dividing time by it makes patterns jump.
        """
        u, v = self._shape_v(m, np.array([float(pos)]), seed, tempo, j, var)
        return float(u[0]), float(v[0])

    def _init_truss_aims(self, rig: dict, fixtures: dict):
        """Per head: its truss's aim ("audience", "down" or None)."""
        trusses = {t["id"]: t for t in rig.get("trusses", [])}
        self.truss_aim = [
            T.light_aim(trusses[t]) if (t := fixtures[e["fixture"]].get("truss")) in trusses else None
            for e in self.heads
        ]

    def _aim_name(self, name: str, j: int) -> str:
        """The director's aim for head j, turned by its truss's aim. A head on the floor can't play up the back wall
        while beams may not point back (the back guard would bend them down into the floor next to it): it plays up.
        Nor does a head standing beside or behind the DJ (totems flanking the booth): aimed back it lights only the
        wall behind the booth, which nobody watches; its beams go up behind the DJ, framing them. A head hung over
        the stage still aims back: from up there it lights the stage floor round the DJ."""
        mode = self.truss_aim[j] if getattr(self, "truss_aim", None) else None
        name = TRUSS_AIMS.get(mode, {}).get(name, name)
        if name != "stage":
            return name
        low = geometry.over_ground(self.head_pos[j], self.stage) < LOW_HEAD_M
        if low and self.stage.get("back_guard", True):
            return "sky"
        dj = getattr(self, "dj_head", None)
        if dj is None:
            return name
        hung = self.head_fx[j][0].get("mount", "hang") == "hang"  # (hung over the stage: a backlight on its floor)
        if not hung and float(self.head_pos[j][1]) < float(dj[1]) + STAGE_FRONT_M:
            return "sky"
        return name

    def _fit_aim(self, name: str, head_pos) -> dict:
        """An aim for this head: floor heads aim up over the crowd; outdoors the sky aim reaches higher; an aim up
        into a low ceiling comes down
        under it with a swing it can still make (clamped flat it would freeze the movement)."""
        aim = AIMS.get(name, AIMS["crowd"])
        if name == "sky" and self.stage.get("outdoor"):
            aim = {**aim, **OPEN_SKY}
        if geometry.over_ground(head_pos, self.stage) < LOW_HEAD_M:
            aim = {**aim, **LOW_AIMS.get(name, {})}
        top = geometry.ceiling_top_deg(head_pos, self.stage)
        if top is not None and aim["el"] + aim["el_amp"] > top and aim["el"] > 0:
            amp = min(aim["el_amp"], LOW_CEILING_SWING_DEG)
            aim = {**aim, "el": top - amp, "el_amp": amp}
        return aim

    def _pace_now(self) -> float:
        return max(getattr(self, "_pace", 1.0), 1.0)

    def _twist_beats(self, intensity: int, pace: float = 1.0, rate: float = 0.0) -> float:
        """Beats per turn of the twister: the level's (faster at a pace), doubled until the slowest head can make
        the circle. Flowing (`rate`: the flowing clock's beats per second): in the flowing clock's beats."""
        beats = float(TWIST_BEATS[max(0, min(3, intensity))]) / max(pace, 1.0)
        beat_s = self._beat_s()
        if rate:
            beats = FLOW_TWIST_BEATS
            beat_s = 1.0 / rate
        motions = [plan_motion(fx, defn) for fx, defn in self.head_fx]
        speed = min((min(m["pan_speed_dps"], m["tilt_speed_dps"]) for m in motions), default=1e9)
        accel = min(
            (min(m.get(f"{a}_accel_dps2", m["accel_dps2"]) for a in ("pan", "tilt")) for m in motions), default=1e9
        )
        while beats < TWIST_MAX_BEATS:
            w = 2 * math.pi / (beats * beat_s)
            if w * TWIST_DEG <= speed and w * w * TWIST_DEG <= accel:
                break
            beats *= 2
        return beats

    def _twister_v(self, d: Decision, pos: np.ndarray, role: dict, j: int, flow: bool = False) -> np.ndarray:
        """Head j's beam in the twister, at `pos` (beats). Every head aims at its own place on a circle round the
        shared point, the places spread once round the circle over the row (on a ring: over the ring, past straight
        across), the whole circle turning: seen together a twisted hourglass. Mirror: the right half is the left
        half's mirror image, two twisters turning against each other. A head that plays towards the camera turns
        round the lens, at full size (pulled there, it would keep a quarter of its circle)."""
        head_pos = self.head_pos[j]
        f, side = role["formation"], role["side"]
        aim = self._fit_aim(self._aim_name(d.aim, j), head_pos)
        axis = np.asarray(geometry.direction(aim["az"], aim["el"]), dtype=float).reshape(3)
        centre = np.mean(self.head_pos, axis=0) if role["centre"] is None else role["centre"]
        reach = max(TWIST_REACH_M, 0.5 * role["width"])
        middle = centre + axis * reach
        if j in self.camera_heads:
            middle = self.camera
            reach = float(np.linalg.norm(middle - head_pos))
            axis = (middle - head_pos) / max(reach, 1e-6)
        radius = reach * math.tan(math.radians(TWIST_DEG)) * TWIST_SIZE.get(f, 1.0)
        e1 = np.cross(axis, (0.0, 0.0, 1.0))
        e1 = e1 / n if (n := np.linalg.norm(e1)) > 1e-6 else np.array([1.0, 0.0, 0.0])
        e2 = np.cross(e1, axis)
        ring = self.rings[j] if self.rings else None
        if ring:
            place = ring["angle"] + math.pi + math.radians(TWIST_RING_DEG)
        elif f == "mirror":
            place = abs(side) * math.pi
        else:
            place = 2 * math.pi * role["idx"] / max(role["count"], 1)
        way = -1.0 if self._path_var(d, "twister") % 2 else 1.0  # every other time it turns the other way
        per_turn = self._twist_beats(d.intensity, d.pace, flow_rate(d) if flow else 0.0)
        turn = place + way * 2 * math.pi * (pos + role["phase"]) / per_turn
        flip = -1.0 if f == "mirror" and side > 0 and not ring else 1.0
        point = middle + radius * (flip * np.cos(turn)[:, None] * e1 + np.sin(turn)[:, None] * e2)
        vec = point - head_pos
        return vec / (np.linalg.norm(vec, axis=1, keepdims=True) + 1e-9)

    def _bed_v(self, d: Decision, pos: np.ndarray, role: dict, j: int, flow: bool = False) -> np.ndarray:
        """Head j's beam in the bed, at `pos` (beats). The beams lie side by side in one fan, each turned out by
        where its head hangs, all at one height: a sheet of light over the crowd. A slow wave rolls through the
        sheet from one side to the other (mirror: from the middle out; wave: two at once), a smaller one against
        it, and the whole sheet rises over the crowd and sinks onto it. Fan: wide; focus and cross: the beams
        cross each other, a woven bed. A ring plays it like any row, by where its heads hang from left to right
        (out of the ring, its beams to the sides would have to stay flat over the walls: no sheet)."""
        head_pos = self.head_pos[j]
        f, side = role["formation"], role["side"]
        aim_name = self._aim_name(d.aim, j)
        aim = self._fit_aim(aim_name, head_pos)
        var = self._path_var(d, "bed")
        pace = 1.0 if flow else max(d.pace, 1.0)  # (flowing: the clock has the level's pace in it)
        period = FLOW_BED_BEATS if flow else BED_BEATS[max(0, min(3, d.intensity))] / pace
        across = abs(side) if f == "mirror" else (side + 1) / 2
        if var % 2 and f != "mirror":  # every other time it rolls the other way
            across = 1 - across
        span = 2.0 if f == "wave" else 1.0
        wave = np.sin(2 * math.pi * (pos / period - across * span))
        wave = wave + BED_RIPPLE * np.sin(2 * math.pi * (pos / (0.75 * period) + across * 1.5 * span) + 1.0)
        swell = np.sin(2 * math.pi * pos / (BED_SWELL_BEATS / pace))
        el = BED_WAVE_DEG * wave + BED_SWELL_DEG * swell
        most = BED_WAVE_DEG * (1 + BED_RIPPLE) + BED_SWELL_DEG  # the furthest the bed goes up or down
        line = self._bed_line() if aim_name == "crowd" else None
        if line is not None and head_pos[1] > line[0] - 1.0:  # (a head out over the crowd, past the line)
            line = None
        centre = aim["el"]
        sway = np.sin(2 * math.pi * pos / BED_SWAY_BEATS + 0.9 * var)
        fan = BED_FAN_DEG.get(f, BED_FAN_DEFAULT_DEG)
        if f in ("sync", "wave"):  # the whole fan sways to one side and the other
            az = aim["az"] + side * fan + BED_SWAY * fan * sway
        else:  # it opens and closes
            az = aim["az"] + side * fan * (1 + BED_SWAY * sway)
        if line is not None:  # at the crowd: its beam ends on the waving line, turned out by its place in the fan
            y, dip, lift = line
            run = y - head_pos[1]
            height = el / most
            z = BED_HEIGHT_M + np.where(height > 0, lift, dip) * height
            x = head_pos[0] + run * np.tan(np.radians(np.clip(az, -60.0, 60.0)))
            vec = np.stack([x - head_pos[0], np.full_like(z, run), z - head_pos[2]], axis=1)
            return vec / np.linalg.norm(vec, axis=1, keepdims=True)
        if aim_name == "down":  # straight down already: the bed waves round it, never over it
            el = el * min(1.0, (centre - DOWN_LOWEST_DEG) / most)
        elif geometry.over_ground(head_pos, self.stage) >= LOW_HEAD_M and aim["el"] < 0:
            # its lowest point still lands out over the crowd (the throw line): a low truss lifts its bed rather
            # than having it squeezed flat
            centre = max(centre, float(np.max(geometry.throw_lowest_deg(head_pos, self.stage, az))) + most)
        return self._direction_v(az, centre + el)

    def _bed_line(self) -> tuple[float, float, float]:
        """The line over the crowd the bed's beams end on: how far out it lies (y), how far it dips and lifts
        (metres round BED_HEIGHT_M). Out where the top heads' crowd aim comes down to it, inside the room, and
        past the throw line (the beams land out over the crowd)."""
        if (line := getattr(self, "_bed_line_at", None)) is None:
            st = self.stage
            high = [p for p in self.head_pos if geometry.over_ground(p, st) >= LOW_HEAD_M] or list(self.head_pos)
            top = max(float(p[2]) for p in high)
            back = float(np.mean([p[1] for p in high]))
            run = (top - BED_HEIGHT_M) / math.tan(math.radians(-AIMS["crowd"]["el"]))
            near = max(back + BED_NEAR_M, geometry.throw_m(st) + 1.0)
            y = min(max(back + run, near), max(BED_FAR * float(st.get("room_depth_m", 6.0) or 6.0), near))
            lift = min(BED_LIFT_M, max(top - BED_HEIGHT_M, 0.8))
            if (ceiling := st.get("ceiling_m")) and not st.get("outdoor"):
                lift = max(min(lift, float(ceiling) - 0.5 - BED_HEIGHT_M), 0.3)
            line = self._bed_line_at = (y, BED_HEIGHT_M - BED_FLOOR_M, lift)
        return line

    def _head_dir(self, d: Decision, t: float, j: int) -> np.ndarray:
        """World direction head j should point in: shape × formation × aim."""
        beat, phase, _ = self.beat_info(t)
        pos = beat + phase
        at = pos
        n = len(self.heads)
        side = (j / max(n - 1, 1)) * 2 - 1 if n > 1 else 0.0  # -1 left .. +1 right
        f = d.formation
        if f == "wave":
            pos -= j  # one beat later per head
        seed = j if f in ("wave",) else 0  # ballyhoo: same random path unless the heads are offset anyway
        tempo = TEMPO[max(0, min(3, d.intensity))] * d.pace
        self._pace = d.pace
        aim_name = self._aim_name(d.aim, j)
        self._reach_uv = self.reach_uv[j].get(aim_name, (1.0, 1.0))
        self._move_beats = self.move_beats.get(j, (1, 1))
        self._move_travel = self.move_travel.get(j, (0.9, 0.9))
        if d.movement == "follow_lead":
            u, v = self._follow_lead(t, j)
        else:
            u, v = self._shape(d.movement, pos, seed, tempo, j, self._path_var(d, d.movement))
        if d.movement in SMOOTH_PATHS and tempo > 1:
            u, v = u / math.sqrt(tempo), v / math.sqrt(tempo)  # faster loops, a bit smaller: speed stays reachable
        if d.movement not in FIXED_SIZE:  # these keep their size
            scale = MOVE_SCALE[max(0, min(3, d.intensity))]
            u, v = u * scale, v * scale
        head_pos = self.head_pos[j]
        aim = self._fit_aim(aim_name, head_pos)
        W = self.stage["width_m"]

        az = aim["az"] + u * aim["az_amp"]
        el = aim["el"] + v * aim["el_amp"]
        if d.movement == "twister":
            out = self._twister_v(d, np.array([at]), self._role(d, j), j)[0]
        elif d.movement == "bed":
            out = self._bed_v(d, np.array([at]), self._role(d, j), j)[0]
        elif f in ("focus", "cross"):
            # A shared point that moves with the same angles as the other formations, at a fixed distance in
            # front of the middle of the rig; every head aims at it (cross: at a point shifted to the other side).
            centre = np.mean(self.head_pos, axis=0)
            aim_d = geometry.direction(az, el)
            point = focus_spread(centre + aim_d * POINT_DISTANCE_M, aim_d, side, head_pos[2] - centre[2])[0]
            if f == "cross":
                point = point + np.array([-side * max(0.2 * W, 0.8), 0.0, 0.0])
            vec = point - head_pos
            out = vec / (np.linalg.norm(vec) + 1e-9)
        else:
            if f == "mirror" and side > 0:
                az = 2 * aim["az"] - az
            elif f == "fan":
                az += side * 30
                if (cp := self._cell_place(j)) is not None:
                    el += CURVE_DEG * (2 * cp * cp - 1)
            out = geometry.direction(az, el)

        # (the twister turns round the lens by itself; the bed is one sheet: pulled to the lens it would be a cone)
        if j in self.camera_heads and d.movement not in ("twister", "bed"):
            out = towards_camera(head_pos, out, self.camera)
        if d.dynamics == "rise":  # swing up towards the drop
            progress = min(max((t - d.start) / max(d.end - d.start, 1e-6), 0), 1)
            up = geometry.direction(0, 75)
            out = out * (1 - 0.8 * progress) + up * 0.8 * progress
            out /= np.linalg.norm(out) + 1e-9
        if self.zones.heads:  # artistic zones: off the walls/set, inside the keep-in area
            out = self.zones.filter(head_pos, out[None])[0]
        out = self._room_safe_v(out[None], j)
        # (last: the limits above can turn a beam back onto the DJ)
        if f in ("focus", "cross") or d.movement == "twister":
            out = clear_of_dj(head_pos, out, self.dj_head)
        return geometry.eye_safe(out[0], head_pos[2], self.stage)

    # ---------------------------------------------------------------- pour

    def _pour_levels(self, j: int, aim_name: str) -> tuple[float, float]:
        """A pour's top (high, under the ceiling) and floor elevation for head j."""
        sky = self._fit_aim("sky", self.head_pos[j])
        top = sky["el"] + 0.5 * sky["el_amp"]
        low = geometry.over_ground(self.head_pos[j], self.stage) < LOW_HEAD_M
        floor = POUR_LOW_FLOOR_DEG if low else POUR_FLOOR_DEG
        if aim_name == "down":  # a truss that plays down: the fall ends straight under it
            floor = min(floor, DOWN_LOWEST_DEG + 3)
        return top, min(floor, top - 30.0)

    def _pour_fall_s(self, j: int, dist: float) -> float:
        fx, defn = self.head_fx[j]
        motion = plan_motion(fx, defn)
        return _travel(dist, motion["tilt_speed_dps"], motion.get("tilt_accel_dps2", motion["accel_dps2"]))

    def _pour_period(self, d: Decision) -> float:
        """Beats per pour: the shortest cycle (two beats at the peaks, else four, else eight) in which the slowest
        head can fall, let go and fly back up in time for the next hit."""
        key = (d.phrase, d.intensity)
        cache = self.__dict__.setdefault("_pour_cache", {})
        if key not in cache:
            beat = float(np.median(np.diff(self.beats))) if len(self.beats) > 2 else 0.45
            need = 0.0
            for j in range(len(self.heads)):
                top, floor = self._pour_levels(j, self._aim_name(d.aim, j))
                fall = self._pour_fall_s(j, top - floor)
                need = max(need, (2 * fall + POUR_RELEASE_S[0]) / (1 - POUR_HOLD - POUR_MARGIN) / POUR_LATE)
            options = POUR_BEATS if d.intensity >= 3 else POUR_BEATS[1:]
            cache[key] = float(next((b for b in options if b * beat >= need), options[-1]))
        return cache[key]

    def _pour_cycle(self, d: Decision, pos, j: int, role: dict):
        """Where head j is in its pour (0..1 of the cycle) at musical positions `pos` (beats), and the cycle's
        beats. Sync: all together; wave: one after the other along the row (a bar whose cells tilt on their own:
        along the bar), a cascade over one cycle; mirror: from the centre out; individual: each head its own
        start, on a beat."""
        period = self._pour_period(d)
        f = role["formation"]
        cp = self._cell_place(j)
        across = (cp + 1) / 2 if cp is not None else (role["side"] + 1) / 2
        lag = 0.0
        if f == "wave":
            lag = across * period
        elif f == "mirror":
            lag = (abs(cp) if cp is not None else abs(role["side"])) * period / 2
        if role["seed"] is not None:  # individual: its own start, landing on a beat
            lag += round(role["phase"]) % period
        return np.mod((pos - lag) / period, 1.0), period

    def _pour_marks(self, d: Decision, j: int, period: float) -> tuple[float, float, float, float]:
        """A pour's moments for head j, as shares of its cycle: the fall starts, the light lets go (at the floor,
        or where the beam would enter the audience's eye height), the head flies back up; and how long the light
        takes to let go."""
        beat = float(np.median(np.diff(self.beats))) if len(self.beats) > 2 else 0.45
        cycle_s = period * beat
        aim_name = self._aim_name(d.aim, j)
        top, floor = self._pour_levels(j, aim_name)
        fall = self._pour_fall_s(j, top - floor) / cycle_s
        spare = 1.0 - POUR_HOLD - POUR_MARGIN - 2 * fall
        release = min(max(spare, POUR_RELEASE_S[0] / cycle_s), POUR_RELEASE_S[1] / cycle_s)
        arrive = POUR_HOLD + fall
        st = self.stage
        az = AIMS.get(aim_name, AIMS["crowd"])["az"]
        if st["eye_safety"] and math.cos(math.radians(az)) > 0.15:
            hi = 10.0 if self.head_pos[j][2] >= 2.5 else st["audience_min_up_deg"]
            if floor < hi < top:  # dark before the beam crosses eye height: no flash on the way through
                arrive = POUR_HOLD + fall * (top - hi) / (top - floor)
        back = max(1.0 - POUR_MARGIN - fall, arrive + release)
        return POUR_HOLD, arrive, back, release

    def _pour_dir_v(self, d: Decision, pos, j: int, role: dict, aim_name: str) -> np.ndarray:
        """Pour: high and lit, a rapid fall to the floor, dark at the floor, a rapid flight back up. The targets
        jump; the motors make the moves as fast as they go."""
        frac, period = self._pour_cycle(d, pos, j, role)
        start, _, back, _ = self._pour_marks(d, j, period)
        top, floor = self._pour_levels(j, aim_name)
        aim = self._fit_aim(aim_name, self.head_pos[j])
        side = role["side"]
        az = aim["az"] + side * {"fan": 30, "mirror": 15}.get(role["formation"], 0)
        el = np.where((frac >= start) & (frac < back), floor, top)
        return self._direction_v(np.full_like(el, az, dtype=float), el)

    def pour_light(self, d: Decision, t: float, j: int, role: dict) -> float:
        """A pour's light for head j at t: on at the top, held through the fall, let go at the floor, dark on the
        way back up (the hit on the next cycle's start)."""
        beat, phase, _ = self.beat_info(t)
        frac, period = self._pour_cycle(d, np.array([beat + phase]), j, role)
        frac = float(frac[0])
        _, arrive, _, release = self._pour_marks(d, j, period)
        if frac < arrive:
            return 1.0
        if frac < arrive + release:
            return 1.0 - _ease((frac - arrive) / release)
        return 0.0

    def _drop_ahead(self, i: int, t: float) -> int | None:
        """Index of the drop phrase if one starts within the next beat (for moving in black)."""
        if i + 1 in self.drop_idx:
            _, _, period = self.beat_info(t)
            if 0 < self.plan[i + 1].start - t <= period * PREDROP_BEATS:
                return i + 1
        return None

    def _motor_owner(self, j: int) -> str:
        """Whose motor head j rides on: its bar's (cells of a moving bar share one), or its own (a moving head,
        a cell of a bar with a motor per cell)."""
        e = self.heads[j]
        fx, defn = self.head_fx[j]
        return e["id"] if fxlib.cell_motors(defn, fx["mode"]) else e["fixture"]

    def _cell_place(self, j: int) -> float | None:
        """Where head j sits along a bar whose cells tilt on their own (-1 one end .. +1 the other), else None."""
        fx, defn = self.head_fx[j]
        e = self.heads[j]
        if "offset_m" not in e or not fxlib.cell_motors(defn, fx["mode"]):
            return None
        return float(np.clip(e["offset_m"] / max(fxlib.bar_length_m(fx, defn) / 2, 1e-6), -1, 1))

    def _motor_leaders(self) -> dict[str, int]:
        """Per motor (_motor_owner): the head it follows. The cells of a fixture with one motor for all of them (a
        moving bar, a unit of three heads on one yoke) follow their middle cell; with an even count, the middle cell
        nearer the stage's centre. Following the first cell, a unit on the left followed its outer end and its
        mirror twin on the right its inner one: the two played different points of a wave."""
        cells: dict[str, list[int]] = {}
        for j in range(len(self.heads)):
            cells.setdefault(self._motor_owner(j), []).append(j)
        leaders = {}
        for owner, js in cells.items():
            js = sorted(js, key=lambda j: float(self.heads[j].get("x", 0.0)))
            mid = js[(len(js) - 1) // 2 : len(js) // 2 + 1]  # one cell, or the two in the middle
            leaders[owner] = min(mid, key=lambda j: abs(float(self.heads[j].get("x", 0.5)) - 0.5))
        return leaders

    def _share_motors(self):
        """The cells of a fixture with one motor all follow its leading cell (_motor_leaders)."""
        leaders = self._motor_leaders()
        for j, e in enumerate(self.heads):
            lead = self.heads[leaders[self._motor_owner(j)]]["id"]
            if lead != e["id"] and lead in self.traj:
                self.traj[e["id"]] = self.traj[lead]
                self.goals[e["id"]] = self.goals[lead]

    def _cached_trajectories(self) -> dict[str, tuple[np.ndarray, np.ndarray]]:
        """Motor simulation, cached on disk: it takes seconds per head for a whole track (a 60-head rig:
        ~15 s). The key covers the track, the plan, the rig and this code, so a cache is never stale."""
        import hashlib

        if not self.heads:
            return {}
        h = hashlib.sha1()
        for src in sorted(Path(__file__).parent.glob("*.py")) + [Path(geometry.__file__), Path(sections.__file__)]:
            h.update(src.read_bytes())
        h.update(
            json.dumps(
                [
                    str(self.a.path),
                    round(float(self.a.duration), 3),
                    [d.__dict__ for d in self.plan],
                    self.rig["fixtures"],
                    self.stage,
                    self.rig.get("zones", []),
                    self.rig.get("trusses", []),  # a ring's shape and a truss's aim
                    self.dj_head.tolist(),  # (it also follows the LED wall)
                    self.program,  # a program's head pictures depend on its hits
                    self._program_key(),
                    [(p.pickup_kind, round(p.pickup_start, 3)) for p in self.a.phrases if p.pickup_beats],
                    IK_VERSION,
                    [(g["g"], g["k"], g["m"], g["kind"], round(g["gside"], 3)) for g in self.hgroup],  # the sections
                ],
                sort_keys=True,
                default=str,
            ).encode()
        )
        for e in self.heads:  # the fixture definitions (motion, ranges) matter too
            fx = next(f for f in self.rig["fixtures"] if f["id"] == e["fixture"])
            h.update(json.dumps(fxlib.get(fx["fixture"]), sort_keys=True).encode())
        path = TRAJ_CACHE / f"{Path(str(self.a.path)).stem[:40]}.{h.hexdigest()[:16]}.traj.npz"
        if path.exists():
            try:
                z = np.load(path)
                ids = [e["id"] for e in self.heads]
                self.goals = {eid: (z[f"gp:{eid}"], z[f"gt:{eid}"]) for eid in ids}
                return {eid: (z[f"p:{eid}"], z[f"t:{eid}"]) for eid in ids}
            except (OSError, KeyError, ValueError, zipfile.BadZipFile):  # damaged (an older crash): made again
                pass
        # kept as the cache keeps them (float32): a track's first show moves exactly as every later one
        traj = {eid: (p.astype(np.float32), t.astype(np.float32)) for eid, (p, t) in self._trajectories_fast().items()}
        self.goals = {eid: tuple(g.astype(np.float32) for g in gs) for eid, gs in self.goals.items()}
        try:
            TRAJ_CACHE.mkdir(parents=True, exist_ok=True)
            arrays = {}
            for eid, (p, t) in traj.items():
                arrays[f"p:{eid}"], arrays[f"t:{eid}"] = p, t
                arrays[f"gp:{eid}"], arrays[f"gt:{eid}"] = self.goals[eid]
            system.save_npz(path, **arrays)
            for old in sorted(TRAJ_CACHE.glob("*.traj.npz"), key=lambda p: p.stat().st_mtime)[:-40]:
                old.unlink()  # keep the 40 most recent
        except OSError:
            pass
        return traj

    def _program_key(self) -> list | None:
        """What a program's head paths come from, besides the plan."""
        if self.program == AMBIENCE:  # the music's atmosphere
            return [self.amb_moods, float(self.amb_full.sum())]
        return [len(self.cine_hits), float(self.cine_hits.t.sum()), self.CINE_VERSION] if self.program else None

    def _path_var(self, d: Decision, movement: str) -> int:
        """Which drawing of its path phrase `d` plays (path_variants)."""
        if getattr(self, "_path_vars_of", None) is not self.plan:
            self._path_vars_of = self.plan
            self._path_vars = path_variants(self.plan, str(self.a.path))
        return self._path_vars.get((d.phrase, movement), 0)

    def _shape_v(self, m: str, pos: np.ndarray, seed: int, tempo: float, j: int, var: int = 0, alt: float = 1.0):
        """Path in a unit square (u = sideways, v = up/down or near/far) at `pos` (beats). `var`: which drawing of
        the path this phrase plays (path_variants): another shape of it, another line, the other way round, never
        smaller along its main axis. `alt`: the scissor's side, +1 or -1 every other head."""
        z = np.zeros_like(pos)
        if m == "sweep":  # flat, an arch over the crowd, a smile, a slant; on a middle, a high or a low line
            w = 2 * math.pi * pos * tempo / 16
            u = np.sin(w)
            v = (z, 0.6 * np.cos(2 * w), -0.6 * np.cos(2 * w), 0.5 * u)[var % 4]
            return u, v + PATH_LEVELS[(var // 4) % len(PATH_LEVELS)]
        if m == "nod":  # straight, on a slant, or nodding while it drifts across
            w = 2 * math.pi * pos * tempo / 8
            v = np.sin(w)
            return (z, 0.5 * v, 0.6 * np.sin(w / 4))[var % 3], v
        if m == "circle":  # a circle, a wide or a tall ellipse, a tilted one; one way round, then the other
            w = 2 * math.pi * pos * tempo / 8
            way = -1.0 if (var // 4) % 2 else 1.0
            u, v = (
                (np.sin(w), np.cos(w)),
                (np.sin(w), 0.55 * np.cos(w)),
                (0.6 * np.sin(w), np.cos(w)),
                (np.sin(w), 0.75 * np.sin(w + math.pi / 3)),
            )[var % 4]
            return way * u, v
        if m == "figure8":  # lying, standing, lying the other way round
            w = 2 * math.pi * pos * tempo / 8
            return ((np.sin(w), np.sin(2 * w)), (0.6 * np.sin(2 * w), np.sin(w)), (-np.sin(w), np.sin(2 * w)))[var % 3]
        if m == "spiral":  # a circle that opens wide and closes again every four bars
            w = 2 * math.pi * pos * tempo / 8
            r = 0.6 - 0.4 * np.cos(2 * math.pi * pos / 16 + (math.pi if var % 2 else 0.0))
            way = -1.0 if (var // 2) % 2 else 1.0
            return way * r * np.sin(w), r * np.cos(w)
        if m == "rose":  # a flower: four petals (a plus, an X) or three (pointing up, pointing down)
            w = 2 * math.pi * pos * tempo / 20  # (through the middle it turns fast: as fast as a figure eight)
            k = var % 4
            r = np.cos((3 if k % 2 else 2) * w)
            if k == 2:  # the X: turned an eighth, stretched back to a full swing on both axes
                return ROSE_X * r * np.sin(w + math.pi / 4), ROSE_X * r * np.cos(w + math.pi / 4)
            return r * np.sin(w), (-1.0 if k == 3 else 1.0) * r * np.cos(w)
        if m == "knot":  # a Lissajous knot: three loops across and two up, two and three, three and four
            w = 2 * math.pi * pos * tempo / 24
            a, b = ((3, 2), (2, 3), (3, 4))[var % 3]
            return np.sin(a * w), np.sin(b * w + math.pi / 4)
        if m == "scissor":  # every other head the other way: the beams keep crossing; across, up and down, or both
            w = 2 * math.pi * pos * tempo / 8
            s = alt * np.sin(w)
            return ((s, z), (0.25 * alt + z, s), (s, 0.6 * s))[var % 3]
        if m == "pendulum":  # one side to the other per bar: it hangs, swings through and lands on the one
            q = pos * self._pace_now() / PENDULUM_BEATS
            k = np.floor(q).astype(np.int64)
            hang = 0.0 if getattr(self, "_flowing", False) else PENDULUM_HANG  # flowing: an even swing, no landing
            x = np.clip((np.mod(q, 1.0) - hang) / (1 - hang), 0.0, 1.0)
            u0 = np.where(np.mod(k, 2) == 0, -1.0, 1.0)
            u = u0 - 2 * u0 * (0.5 - 0.5 * np.cos(math.pi * x))
            v = (-0.5 * (1 - u * u), 0.5 * (1 - u * u), z)[var % 3]  # a bob dipping through the middle, or lifting
            return u, v + PATH_LEVELS[(var // 3) % len(PATH_LEVELS)]
        ru, rv = self._reach_uv
        nb_pan, nb_tilt = self.move_beats.get(j, (1, 1))
        tr_pan, tr_tilt = self.move_travel.get(j, (0.9, 0.9))

        def step(n, travel):  # hold at the landing, then jump the target so the head arrives on the next landing
            n = max(1, round(n / self._pace_now()))  # (at a pace: a move a beat where the motors take two)
            q = pos / n
            return np.floor(q).astype(np.int64), np.where(np.mod(q, 1.0) >= 1.0 - travel, 1.0, 0.0)

        def between(seq, k, ld):  # from spot k to spot k + 1 of a cycle
            seq = np.asarray(seq, dtype=float)
            a, b = seq[np.mod(k, len(seq))], seq[np.mod(k + 1, len(seq))]
            return a + (b - a) * (ld[:, None] if seq.ndim > 1 else ld)

        if m == "step_on_beat":  # a spot per move: the classic four, a square, a triangle, a cross
            k, ld = step(max(nb_pan, nb_tilt), max(tr_pan, tr_tilt) * 0.6)  # diagonal steps are shorter
            s = between(STEP_SPOTS[var % len(STEP_SPOTS)], k, ld)
            return 0.35 * ru * s[:, 0], 0.35 * rv * s[:, 1]
        if m == "sway":  # the basic step: out and down, up in the middle, out the other way and down, up again
            k, ld = step(max(nb_pan, nb_tilt), max(tr_pan, tr_tilt))
            s = between(SWAY_SPOTS, k, ld)
            return SWAY_U * ru * s[:, 0], SWAY_V * rv * s[:, 1]
        if m == "zigzag":  # across the room in steps, up and down on every one, then back
            k, ld = step(max(nb_pan, nb_tilt), max(tr_pan, tr_tilt))  # (a full bounce or swing every move)
            across = 0.8 * between(ZIGZAG, k, ld)
            updown = 0.5 * between((1.0, -1.0), k, ld)
            if var % 2:  # standing: up the room in steps, left and right on every one
                return 0.5 * ru * updown * 2, across
            return across, rv * updown
        if m == "bounce":  # up and down, landing on the beat; straight, on a slant, or walking across
            k, ld = step(nb_tilt, tr_tilt)
            v0 = np.where(np.mod(k, 2) == 0, 1.0, -1.0)
            sway = v0 + (-v0 - v0) * ld
            if var % 3 == 1:
                return 0.25 * ru * sway, 0.5 * rv * sway
            if var % 3 == 2:  # a new place every second landing
                return 0.5 * ru * between(WALK, k // 2, ld * (np.mod(k, 2) == 1)), 0.5 * rv * sway
            return z, 0.5 * rv * sway
        if m == "swing":  # left and right, landing on the beat; flat, on a slant, or climbing
            k, ld = step(nb_pan, tr_pan)
            u0 = np.where(np.mod(k, 2) == 0, 1.0, -1.0)
            sway = u0 + (-u0 - u0) * ld
            if var % 3 == 1:
                return 0.5 * ru * sway, 0.25 * rv * sway
            if var % 3 == 2:
                return 0.5 * ru * sway, 0.5 * rv * between(WALK, k // 2, ld * (np.mod(k, 2) == 1))
            return 0.5 * ru * sway, z
        if m == "ballyhoo":

            def rnd(k):
                return np.mod(np.sin(k * 12.9898 + (seed + 101 * var) * 78.233) * 43758.5453, 1.0) * 2 - 1

            bp = 2 / self._pace_now()  # beats per stretch
            seg = np.floor(pos / bp)
            x = np.clip(np.mod(pos, bp) / bp, 0.0, 1.0)
            a = 0.5 - 0.5 * np.cos(math.pi * x)
            amp = 0.6
            return (
                amp * (rnd(seg) + (rnd(seg + 1) - rnd(seg)) * a),
                amp * (rnd(seg + 1000) + (rnd(seg + 1001) - rnd(seg + 1000)) * a),
            )
        w = seed * 1.3 + var * 0.9  # still: a slow drift, never frozen
        return (
            DRIFT_U * np.sin(2 * math.pi * pos / DRIFT_BEATS_U + w),
            DRIFT_V * np.sin(2 * math.pi * pos / DRIFT_BEATS_V + 2 * w),
        )

    @staticmethod
    def _direction_v(az, el):
        a, e = np.radians(az), np.radians(el)
        return np.stack([np.cos(e) * np.sin(a), np.cos(e) * np.cos(a), np.sin(e)], axis=-1)

    def _eye_safe_v(self, out: np.ndarray, head_z: float) -> np.ndarray:
        st = self.stage
        if not st["eye_safety"]:
            return out
        elev = np.degrees(np.arcsin(np.clip(out[:, 2], -1, 1)))
        lo = -st["audience_min_down_deg"]
        hi = 10.0 if head_z >= 2.5 else st["audience_min_up_deg"]
        bad = (out[:, 1] > 0.15) & (elev > lo - 3) & (elev < hi + 3)
        if not bad.any():
            return out
        new_el = np.where(elev - lo < hi - elev, lo - 3, hi + 3)
        az = np.degrees(np.arctan2(out[:, 0], out[:, 1]))
        fixed = self._direction_v(az, new_el)
        return np.where(bad[:, None], fixed, out)

    def _flow_pos_v(self, ts: np.ndarray) -> np.ndarray:
        """The flowing clock at times `ts`, in its beats: one clock for the whole track, so a path runs on through a
        phrase change; each phrase's pace (flow_rate) eases into the next over FLOW_EASE_S."""
        if getattr(self, "_flow_of", None) is not self.plan:
            dt = 1 / MOTION_FPS
            t = np.arange(int((float(self.a.duration) + 2 * FLOW_EASE_S) / dt) + 2) * dt
            if self.plan:
                at = np.clip(np.searchsorted(self.starts, t, side="right") - 1, 0, len(self.plan) - 1)
                rate = np.array([flow_rate(d) for d in self.plan])[at]
            else:
                rate = np.full(len(t), FLOW_TEMPO[1] / FLOW_BEAT_S)
            k = max(1, int(FLOW_EASE_S / dt))
            eased = np.convolve(np.pad(rate, (k // 2, k - 1 - k // 2), mode="edge"), np.ones(k) / k, mode="valid")
            clock = np.concatenate([[0.0], np.cumsum(eased[:-1]) * dt])
            self._flow_t, self._flow_c, self._flow_r, self._flow_of = t, clock, eased, self.plan
        t, c, r = self._flow_t, self._flow_c, self._flow_r
        ts = np.asarray(ts, dtype=float)
        out = np.interp(ts, t, c)
        late = ts > t[-1]  # (past the track: on at its last pace)
        return np.where(late, c[-1] + (ts - t[-1]) * r[-1], out)

    def _head_dir_v(self, d: Decision, ts: np.ndarray, j: int) -> np.ndarray:
        """_head_dir for many times at once (one decision, one head)."""
        if d.movement == "follow_lead" and not self.multi:  # retired option: the scalar path
            return np.array([self._head_dir(d, float(t), j) for t in ts]).reshape(-1, 3)
        beat, phase, _ = self._beat_info_v(ts)
        pos = beat + phase
        role = self._role(d, j)
        side, idx, count = role["side"], role["idx"], role["count"]
        f, movement = role["formation"], role["movement"]
        flow = flows(d, movement)
        if flow:  # a steady pace of its own, in seconds (beat and phase stay the music's: the bars' rows use them)
            pos = self._flow_pos_v(ts)
        beats = pos + role["phase"]  # (the tilt wave makes its own offsets: by place in the row)
        ring = self.rings[j] if self.rings else None  # a head on a round truss plays the circle (rings.py)
        if f == "wave" and ring:  # round the ring
            pos = self._ring_wave_pos(ring, pos)
        elif f == "wave":  # one beat per head, but a wave spans at most WAVE_BEATS (60 heads: not 60 beats)
            pos = pos - idx * min(1.0, WAVE_BEATS / max(count - 1, 1))
        pos = pos + role["phase"]
        seed = role["seed"] if role["seed"] is not None else (idx if f in ("wave",) else 0)
        tempo = TEMPO[max(0, min(3, d.intensity))] * d.pace
        self._pace = 1.0 if flow else d.pace
        self._flowing = flow
        aim_name = self._aim_name(d.aim, j)
        self._reach_uv = self.reach_uv[j].get(aim_name, (1.0, 1.0))
        var = self._path_var(d, movement)
        alt = 1.0
        if movement == "scissor":  # every other head the other way (mirrored: counted from the outside in)
            k = min(idx, count - 1 - idx) if f == "mirror" else idx
            alt = -1.0 if k % 2 else 1.0
        u, v = self._shape_v(movement, pos, seed, 1.0 if flow else tempo, j, var, alt)
        self._flowing = False
        if movement in SMOOTH_PATHS and tempo > 1 and not flow:  # (flowing: never fast, never smaller)
            u, v = u / math.sqrt(tempo), v / math.sqrt(tempo)
        if movement not in FIXED_SIZE:  # (the drift: as is)
            scale = MOVE_SCALE[max(0, min(3, d.intensity))]
            u, v = u * scale, v * scale
        head_pos = self.head_pos[j]
        aim = self._fit_aim(aim_name, head_pos)
        W = role["width"]
        az = aim["az"] + u * aim["az_amp"]
        el = aim["el"] + v * aim["el_amp"]
        cp = self._cell_place(j)  # a cell of a bar whose cells tilt on their own: its waves roll along the bar
        row = self._row_dir_v(d, beat + phase, j, role, aim, aim_name)  # in a row of bars: its figure (barrow.py)
        if row is not None:
            out = row
        elif movement == "pour":
            out = self._pour_dir_v(d, beat + phase, j, role, aim_name)
        elif movement == "interleave":  # odd and even heads cross, each half moving while it is dark (interleave.py)
            out = self._interleave_dir_v(d, beat + phase, j, role, aim_name)
        elif movement == "twister":
            out = self._twister_v(d, pos if flow else beat + phase, role, j, flow)
        elif movement == "bed":
            out = self._bed_v(d, beats, role, j, flow)
        elif movement == "tilt_wave" or (f == "wave" and cp is not None and not ring):
            # A row of heads tilting up and down in a wave that rolls over the row: each head a step behind its
            # neighbour by where it hangs (left to right; mirrored: from the centre out). One wave per bar, every
            # two beats at the peaks. The beams fan out a little so the row reads as a row.
            period = FLOW_TILT_WAVE_BEATS if flow else (2.0 if d.intensity >= 3 else 4.0) / max(d.pace, 1.0)
            amp = TILT_WAVE_DEG * (0.8 if period < 4 else 1.0)
            across = abs(side) if f == "mirror" else (side + 1) / 2
            if var % 2 and f != "mirror":  # every other time it rolls the other way
                across = 1 - across
            if cp is not None:  # the whole wave on each bar, its cells one after the other
                across = abs(cp) if f == "mirror" else (cp + 1) / 2
            if ring:  # round the ring, the beams out of it
                across = ring["frac"]
            span = TILT_WAVE_SPAN * (0.5 if (var // 2) % 2 else 1.0)  # …and half the time half a wave at once
            wave = np.sin(2 * math.pi * (beats / period - across * span))
            centre = aim["el"] - 8 if aim["el"] < 0 else aim["el"]  # over the crowd: room for the top of the wave
            if aim_name == "down":  # straight down already: the wave rolls round it, never over it
                centre = aim["el"]
                amp = min(amp, centre - DOWN_LOWEST_DEG)
            az = np.full_like(ts, aim["az"] + side * (30 if f == "fan" else 15), dtype=float)
            if ring:
                az = np.full_like(ts, self._crown_az(ring), dtype=float)
            elif aim_name != "down" and geometry.over_ground(head_pos, self.stage) >= LOW_HEAD_M:
                # the bottom of the wave lands over the crowd (the throw line), not at the stage: a low head lifts
                # its wave rather than having it squeezed flat
                centre = max(centre, float(geometry.throw_lowest_deg(head_pos, self.stage, az[0])) + amp)
            el = centre + amp * wave + role["vside"] * 6
            out = self._direction_v(az, el)
        elif ring and f in RING_FORMATIONS:  # a crown, a cone, a twister
            out = self._ring_dir_v(f, ring, aim, u, v, head_pos)
        elif f in ("focus", "cross"):  # a shared point: of the whole rig, or of this head's group
            centre = np.mean(self.head_pos, axis=0) if role["centre"] is None else role["centre"]
            aim_d = self._direction_v(az, el)
            point = focus_spread(centre + aim_d * POINT_DISTANCE_M, aim_d, side, head_pos[2] - centre[2])
            if f == "cross":
                point = point + np.array([-side * max(0.2 * W, 0.8), 0.0, 0.0])
            vec = point - head_pos
            out = vec / (np.linalg.norm(vec, axis=1, keepdims=True) + 1e-9)
        else:
            if f == "mirror" and side > 0:
                az = 2 * aim["az"] - az
            elif f == "fan":
                az = az + side * 30
                el = el + role["vside"] * 12  # a tower fans out in height
                if cp is not None:  # cells with their own motors: the bar bends into a curve
                    el = el + CURVE_DEG * (2 * cp * cp - 1)
            elif f == "wave" and role["vside"]:
                el = el + role["vside"] * 6
            out = self._direction_v(az, el)
        # (the twister turns round the lens by itself; the bed is one sheet: pulled to the lens it would be a cone)
        if row is not None:  # (a row of bars plays as one: no bar leaves its figure for the camera)
            pass
        elif j in self.camera_heads and movement not in ("twister", "bed", "interleave"):
            out = towards_camera(head_pos, out, self.camera)
        if d.dynamics == "rise":
            progress = np.clip((ts - d.start) / max(d.end - d.start, 1e-6), 0, 1)[:, None]
            up = geometry.direction(0, 75)
            out = out * (1 - 0.8 * progress) + up * 0.8 * progress
            out = out / (np.linalg.norm(out, axis=1, keepdims=True) + 1e-9)
        if self.zones.heads:
            out = self.zones.filter(head_pos, out)
        if row is not None:  # (a row of bars stands its beams up: its own range, barrow.py)
            out = self._throw_v(out, j)
        else:
            out = self._room_safe_v(out, j)  # off the ceiling, not back at the DJ, not into the rig
        # (last: the limits above can turn a beam back onto the DJ)
        if row is None and (f in ("focus", "cross") or movement == "twister"):
            out = clear_of_dj(head_pos, out, self.dj_head)
        return self._eye_safe_v(out, head_pos[2])

    def _room_safe_v(self, out: np.ndarray, j: int) -> np.ndarray:
        """The room's limits for head j's beams (geometry.room_safe_v). A beam aimed back turns steep, or sideways
        where steep would shine into the rig (a tower: into the head under it): whichever passes fewer heads, for
        the whole phrase (switching between them would jump)."""
        head_pos = self.head_pos[j]
        steep = geometry.room_safe_v(out, head_pos, self.stage)
        if self.stage.get("back_guard", True) and len(self.heads) >= 2 and not np.array_equal(steep, out):
            side = geometry.room_safe_v(out, head_pos, self.stage, sideways=True)
            steep = side if self._into_rig(side, j) < self._into_rig(steep, j) else steep
        return self._throw_v(steep, j)

    def _throw_v(self, out: np.ndarray, j: int) -> np.ndarray:
        """Head j's beams towards the audience over the crowd, off the side walls by the stage (geometry.throw_v).
        A truss that plays down onto the crowd under it keeps its steep beams; a low head aims up: only the walls."""
        if getattr(self, "truss_aim", None) and self.truss_aim[j] == "down":
            return out
        head_pos = self.head_pos[j]
        low = geometry.over_ground(head_pos, self.stage) < LOW_HEAD_M
        return geometry.throw_v(out, head_pos, self.stage, floor=not low)

    def _into_rig(self, dirs: np.ndarray, j: int) -> int:
        """How many of head j's beams (rows of `dirs`) pass close by another head."""
        v = np.delete(np.asarray(self.head_pos, dtype=float), j, axis=0) - self.head_pos[j]  # (N-1, 3)
        s = dirs @ v.T  # (T, N-1): how far along each beam each other head is
        across = np.sqrt(np.maximum((v * v).sum(axis=1)[None, :] - s * s, 0.0))
        return int(((s > RIG_CLEAR_M) & (s < 10.0) & (across < RIG_CLEAR_M)).any(axis=1).sum())

    def _head_dirs_v(self, ts: np.ndarray, j: int) -> np.ndarray:
        """A head's target directions over time: per phrase, with the crossfade and the move-in-black before drops."""
        if self.program == AMBIENCE:
            return self._ambience_head_dirs(ts, j)
        if self.program:  # cinematic, lightshow
            return self._cinematic_head_dirs(ts, j)
        out = np.empty((len(ts), 3))
        idx = np.maximum(0, np.searchsorted(self.starts, ts, side="right") - 1)
        _, _, period = self._beat_info_v(ts)
        for i in np.unique(idx):
            sel = np.flatnonzero(idx == i)
            t_i = ts[sel]
            d = self.plan[i]
            res = self._head_dir_v(d, t_i, j)
            lead = self._pickup_of(i + 1)
            if lead is not None and lead.pickup_kind == "early":  # the next section leads in: move into it now
                into = t_i >= lead.pickup_start
                if into.any():
                    k = (t_i[into] - lead.pickup_start) / max(self.plan[i + 1].start - lead.pickup_start, 1e-6)
                    k = (0.5 - 0.5 * np.cos(math.pi * np.clip(k, 0.0, 1.0)))[:, None]
                    nxt = self._head_dir_v(self.plan[i + 1], t_i[into], j)
                    blend = res[into] * (1 - k) + nxt * k
                    res[into] = blend / (np.linalg.norm(blend, axis=1, keepdims=True) + 1e-9)
            if i > 0 and i not in self.drop_idx and not self._led_in(i):  # (led in: already there)
                xf = (t_i - d.start) < XFADE
                if xf.any():
                    k = np.clip((t_i[xf] - d.start) / XFADE, 0.0, 1.0)
                    k = (0.5 - 0.5 * np.cos(math.pi * k))[:, None]
                    prev = self._head_dir_v(self.plan[i - 1], t_i[xf], j)
                    blend = prev * (1 - k) + res[xf] * k
                    res[xf] = blend / (np.linalg.norm(blend, axis=1, keepdims=True) + 1e-9)
            if i + 1 in self.drop_idx:
                gap = self.plan[i + 1].start - t_i
                ahead = (gap > 0) & (gap <= period[sel] * PREDROP_BEATS)
                if ahead.any():
                    res[ahead] = self._head_dir_v(self.plan[i + 1], t_i[ahead], j)
            out[sel] = res
        return out

    def _trajectories_fast(self) -> dict[str, tuple[np.ndarray, np.ndarray]]:
        dt = 1 / MOTION_FPS
        ts = np.arange(0, self.a.duration + 1, dt)
        n = len(self.heads)
        if n == 0:
            return {}
        dirs = np.stack([self._head_dirs_v(ts, j) for j in range(n)], axis=1)  # (T, N, 3)
        for j, (fx, _) in enumerate(self.head_fx):  # side-mounted (rolled) fixtures: solve in their own frame
            R = geometry.mount_roll(fx)
            if R is not None:
                dirs[:, j, :] = dirs[:, j, :] @ R  # row vectors: d_local = Rᵀ d
        P, T_, PH, TH, UP, VP, VT, AP, AT, INVP, INVT, ROT = (np.empty(n) for _ in range(12))
        for j, (fx, defn) in enumerate(self.head_fx):
            P[j], T_[j], PH[j], TH[j] = geometry._ranges(fx, defn)
            UP[j] = geometry._up(fx)
            motion = defn.get("motion", DEFAULT_MOTION)
            VP[j], VT[j] = motion["pan_speed_dps"], motion["tilt_speed_dps"]
            AP[j] = motion.get("pan_accel_dps2", motion["accel_dps2"])
            AT[j] = motion.get("tilt_accel_dps2", motion["accel_dps2"])
            INVP[j], INVT[j] = bool(fx.get("pan_invert")), bool(fx.get("tilt_invert"))
            ROT[j] = fx.get("rot_deg", 0.0)
        lo_p = np.where(INVP > 0, -(P - PH), -PH)
        hi_p = np.where(INVP > 0, PH, P - PH)
        lo_t = np.where(INVT > 0, -(T_ - TH), -TH)
        hi_t = np.where(INVT > 0, TH, T_ - TH)
        mid_p = (lo_p + hi_p) / 2
        ks = np.array([-2, -1, 0, 1, 2], float) * 360.0
        wp, wt = 1 / VP, 1 / VT
        # IK pieces that don't depend on the motor position, for all frames at once
        theta = np.degrees(np.arccos(np.clip(dirs[:, :, 2] * UP, -1.0, 1.0)))  # (T, N)
        flat = np.hypot(dirs[:, :, 0], dirs[:, :, 1]) < 1e-6
        phi_raw = np.degrees(np.arctan2(dirs[:, :, 0], dirs[:, :, 1])) + ROT[None, :]  # the fixture's own front
        # moving bars (no pan motor): tilt only, forwards or backwards in the plane of the bar's front
        bar = P == 0
        if bar.any():
            r = np.radians(ROT)
            front = dirs[:, :, 0] * np.sin(-r)[None, :] + dirs[:, :, 1] * np.cos(-r)[None, :]
            bar_theta = np.degrees(np.arctan2(front, dirs[:, :, 2] * UP[None, :]))
        pos = vel = None
        phi_out, theta_out = np.empty((len(ts), n)), np.empty((len(ts), n))
        # keep-out zones are a physical stop for the motors: a head never turns into one, it slides along it
        avoid = bool(self.zones.avoid)
        if avoid:
            HP = np.array(self.head_pos, dtype=float)
            ROLL = [geometry.mount_roll(fx) for fx, _ in self.head_fx]
            # a moving bar's cells share its motor: the leading cell's move is checked for every cell of the bar
            owner = [self._motor_owner(j) for j in range(n)]
            lead = self._motor_leaders()
            cells: dict[str, list[int]] = {}
            for j in range(n):
                cells.setdefault(owner[j], []).append(j)
            ROWS = np.array(
                [k for j in range(n) for k in (cells[owner[j]] if lead[owner[j]] == j else [j])]
            )  # positions to test, per row
            OWNER = np.array(
                [j for j in range(n) for _ in (cells[owner[j]] if lead[owner[j]] == j else [j])]
            )  # whose motor each row is

            slot = np.full(n, -1)
            every = np.arange(n)

            def blocked(p, sel):
                """Would heads `sel` at motor positions p (rows match sel) point into a zone (any cell of a bar)?"""
                slot[:] = -1
                slot[sel] = np.arange(len(sel))
                k = slot[OWNER]
                mask = k >= 0
                own, kk = OWNER[mask], k[mask]
                hit = self.zones.blocked(HP[ROWS[mask]], pointing(p[kk], own))
                out = np.zeros(len(sel), dtype=bool)
                np.logical_or.at(out, kk, hit)
                return out

            RM = np.stack([R if R is not None else np.eye(3) for R in ROLL])  # (n, 3, 3)
            ROLLED = np.array([R is not None for R in ROLL])

            def pointing(p, sel):
                """World beam directions for motor positions p (rows: phi, theta in degrees) of heads `sel`."""
                az = np.radians(p[:, 0] - ROT[sel])
                th = np.radians(p[:, 1])
                d = np.stack([np.sin(th) * np.sin(az), np.sin(th) * np.cos(az), UP[sel] * np.cos(th)], axis=1)
                r = ROLLED[sel]
                if r.any():
                    d[r] = np.einsum("nij,nj->ni", RM[sel][r], d[r])
                return d

        push = self._motor_push(ts)  # (a program's own: timecode.py)
        goal_phi, goal_theta = np.empty((len(ts), n)), np.empty((len(ts), n))
        for s_ in range(len(ts)):
            th = theta[s_]
            ph = np.where(flat[s_], pos[:, 0] if pos is not None else 0.0, phi_raw[s_])
            # candidates in the reference order: (phi, theta) then (phi + 180, -theta), each with k = -2..2
            cp = np.concatenate([ph[:, None] + ks, ph[:, None] + 180.0 + ks], axis=1)  # (N, 10)
            ct = np.concatenate([np.repeat(th[:, None], 5, 1), np.repeat(-th[:, None], 5, 1)], axis=1)
            ok = (
                (cp >= lo_p[:, None] - 1e-6)
                & (cp <= hi_p[:, None] + 1e-6)
                & (ct >= lo_t[:, None] - 1e-6)
                & (ct <= hi_t[:, None] + 1e-6)
            )
            if pos is None:  # the first frame: the pan's turn nearest the middle of its range (geometry.ik)
                cost = np.abs(cp - mid_p[:, None]) + np.abs(ct)
            else:
                cost = np.abs(cp - pos[:, 0:1]) * wp[:, None] + np.abs(ct - pos[:, 1:2]) * wt[:, None]
            cost = np.where(ok, cost, np.inf)
            best = np.argmin(cost, axis=1)
            rows = np.arange(n)
            gp, gt = cp[rows, best], ct[rows, best]
            none = ~ok.any(axis=1)
            if none.any():  # unreachable: as geometry.ik, the tilt as far as it goes, the pan on a turn near the head
                pan_ok = (cp >= lo_p[:, None] - 1e-6) & (cp <= hi_p[:, None] + 1e-6)
                ctc = np.clip(ct, lo_t[:, None], hi_t[:, None])
                err = np.where(pan_ok, np.abs(ct - ctc), np.inf)
                near = pan_ok & (err <= err.min(axis=1, keepdims=True) + geometry.UNREACHABLE_SLACK_DEG)
                if pos is None:
                    c2 = np.abs(cp - mid_p[:, None]) + np.abs(ctc)
                else:
                    c2 = np.abs(cp - pos[:, 0:1]) * wp[:, None] + np.abs(ctc - pos[:, 1:2]) * wt[:, None]
                b2 = np.argmin(np.where(near, c2, np.inf), axis=1)
                some = pan_ok.any(axis=1)
                gp = np.where(none, np.where(some, cp[rows, b2], np.clip(ph, lo_p, hi_p)), gp)
                gt = np.where(none, np.where(some, ctc[rows, b2], np.clip(th, lo_t, hi_t)), gt)
            if bar.any():
                gp = np.where(bar, 0.0, gp)
                gt = np.where(bar, np.clip(bar_theta[s_], lo_t, hi_t), gt)
            goal = np.stack([gp, gt], axis=1)
            goal_phi[s_], goal_theta[s_] = gp, gt
            if pos is None:
                pos, vel = goal.copy(), np.zeros((n, 2))
            vmax = np.stack([VP, VT], axis=1)
            acc = np.stack([AP, AT], axis=1)
            if push is not None and push[0][s_]:
                vmax[push[1], 1] *= FLAT_SPEED
                acc[push[1], 1] *= FLAT_ACCEL
            err = goal - pos
            v_want = np.copysign(np.minimum(vmax, np.sqrt(2 * acc * np.abs(err))), err)
            vel = vel + np.clip(v_want - vel, -acc * dt, acc * dt)
            step = vel * dt
            if (
                push is not None and push[0][s_]
            ):  # as quick as this it would tremble about its goal: it lands and stands
                there = push[1] & (step[:, 1] * err[:, 1] >= 0) & (np.abs(step[:, 1]) >= np.abs(err[:, 1]))
                step[there, 1], vel[there, 1] = err[there, 1], 0.0
            new = pos + step
            if avoid:
                # only moves INTO a zone are stopped: a head that is in one (a moving bar's target can't always
                # dodge, it only tilts) may always move, so it gets out instead of getting stuck
                stuck = np.flatnonzero(blocked(new, every))
                if len(stuck):  # (already inside, only for the few that would be stopped)
                    stuck = stuck[~blocked(pos[stuck], stuck)]
                for axis in (0, 1):  # slide: keep only the pan move, or only the tilt move
                    if not len(stuck):
                        break
                    only = pos[stuck].copy()
                    only[:, axis] += step[stuck, axis]
                    ok = ~blocked(only, stuck)
                    new[stuck[ok]] = only[ok]
                    vel[stuck[ok], 1 - axis] = 0.0
                    stuck = stuck[~ok]
                if len(stuck):  # neither: wait at the edge
                    new[stuck] = pos[stuck]
                    vel[stuck] = 0.0
            pos = new
            phi_out[s_], theta_out[s_] = pos[:, 0], pos[:, 1]
        out = {}
        for j, e in enumerate(self.heads):
            fx, defn = self.head_fx[j]
            pan, tilt = geometry.to_dmx(fx, defn, phi_out[:, j], theta_out[:, j])
            out[e["id"]] = (np.clip(pan, 0, 1), np.clip(tilt, 0, 1))
            if avoid:  # the real fixture is told the path that goes around the zones, not the raw targets
                gpan, gtilt = geometry.to_dmx(fx, defn, phi_out[:, j], theta_out[:, j])
            else:
                gpan, gtilt = geometry.to_dmx(fx, defn, goal_phi[:, j], goal_theta[:, j])
            self.goals[e["id"]] = (np.clip(gpan, 0, 1), np.clip(gtilt, 0, 1))
        return out
