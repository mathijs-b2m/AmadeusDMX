"""Stage geometry: where fixtures are, and pan/tilt ⇄ beam direction.

World frame (metres): x across the stage from left to right as seen by the
audience, y towards the audience (y = 0 is the front edge of the stage),
z up (z = 0 is the floor).

Beam directions are described by azimuth (0° = towards the audience, +90° =
stage right/audience left... i.e. +x) and elevation (0° = horizontal, +90° = up).

Pan/tilt conventions per fixture (calibrate in the rig if your fixture differs):
- pan: DMX centre (`pan_home_deg`, default half the range) points at the audience.
- tilt: DMX centre (`tilt_home_deg`) points straight out of the base: up for a head
  standing on a stand or the floor, down for a head hanging from a truss.
- `pan_invert` / `tilt_invert` flip the direction of rotation.
"""

from __future__ import annotations

import math

import numpy as np

DEFAULT_STAGE = {
    "width_m": 6.0,  # distance between the outermost fixtures, roughly
    "ceiling_m": 4.5,
    "outdoor": False,  # an open-air stage: no ceiling, the sky is free for beams (ceiling_m is then ignored)
    "room_depth_m": 6.0,  # from the stage edge to the far wall (beams stop there in the visualiser)
    # "room_width_m": the hall's width, its side walls the same distance either side of the stage; when it isn't
    # given, ROOM_SIDE_M either side
    "deck_m": 0.0,  # the stage's height above the hall floor (heights count from the hall floor)
    "deck_scaffold": False,  # the deck stands on scaffold (open tube under it), not on a solid front (drawing only)
    # "room_back_m": how far the room's back wall stands behind the stage's front edge; when it isn't there, 1.5 m
    # behind the rig (drawing only: the apps and the visualiser)
    "dj_floor": False,  # the DJ stands on the floor at a lower console, no riser under them (drawing only)
    # "dj_y_m": where the front of the DJ's booth stands (0 the stage's front edge, back is negative); when it isn't
    # there, it follows the stage and the rig
    "eye_safety": False,  # on: a party laser, which can't be kept out of the audience's eyes, stays dark (lasers only)
    "ceiling_guard": True,  # moving-head beams stay off the ceiling (they reach it no nearer than CEILING_RUN_M)
    "back_guard": True,  # … and never swing back past the rig towards the stage and the DJ
}
ROOM_SIDE_M = 2.0  # the room either side of the stage when the rig doesn't give the hall's width


def room_side(st: dict) -> float:
    """How far the side walls stand out from each edge of the stage (never inside it)."""
    w = float(st["width_m"])
    return max(0.0, (float(st.get("room_width_m") or w + 2 * ROOM_SIDE_M) - w) / 2)


CEILING_RUN_M = (4.0, 10.0)  # a beam going up reaches the ceiling at least the room's depth away (in this range)
CEILING_CLEAR_M = 0.3  # (measured from this far under the ceiling)
UNREACHABLE_SLACK_DEG = 0.5  # aims past the tilt's end: solutions this close to the nearest count as equal (ik)
BACK_Y = 0.2  # a beam may point back at most this much (y of the unit direction; 0.2 ≈ 12° past straight down/up)
BACK_DOWN_DEG = -55.0  # … unless it points down steeper than this: onto the floor near the fixture
MOUNTS = {  # default position per mount type: (y, z) in metres
    "stand": (-0.6, 1.8),
    "hang": (-1.0, 3.0),
    "floor": (-0.4, 0.3),
}


def stage(rig: dict) -> dict:
    return {**DEFAULT_STAGE, **rig.get("stage", {})}


def position(rig: dict, element: dict, fx: dict) -> tuple[float, float, float]:
    """Where an element is. A bar's cells sit along the bar: `offset_m` from its centre, turned by the
    fixture's `rot_deg` (0: the bar runs across the stage). An upright tube stands on its base at `z_m`: its cells go
    up from there."""
    st = stage(rig)
    if element["kind"] == "head":
        y, z = MOUNTS[fx.get("mount", "stand")]
    else:
        y, z = -0.3, 0.4
    y, z = fx.get("y_m", y), fx.get("z_m", z)
    if element.get("upright"):
        x = element["x"] * st["width_m"]
        z = fx.get("z_m", 0.0) + element["length_m"] / 2 + element.get("offset_m", 0.0)
    elif "offset_m" in element:
        r = math.radians(fx.get("rot_deg", 0.0))
        x = fx["x"] * st["width_m"] + element["offset_m"] * math.cos(r)
        y += element["offset_m"] * math.sin(r)
    else:
        x = element["x"] * st["width_m"]
    return (x, y, z)


# (azimuth, elevation) by default; a smoke machine blows forward, a little up
STATIC_AIM = {"par": (0.0, 80.0), "blinder": (0.0, 7.0), "strobe": (0.0, 8.0), "smoke": (0.0, 10.0)}


# a par hanging from a truss or bar: down over the floor in front (an uplighter's aim is up)
HUNG_PAR_AIM = (0.0, -40.0)
# the lights on a GigBAR standing on its stand face the dance floor, the bar tilted a little down
STANDING_PART_AIM = (0.0, -20.0)


def static_aim(fx: dict, kind: str) -> tuple[float, float]:
    """Where a fixture without motors shines, [azimuth°, elevation°] (0° = towards the audience, elevation 90° =
    straight up): its own `aim`, else its kind's; a hung par shines down."""
    if fx.get("aim"):
        return tuple(fx["aim"])
    if kind == "par" and fx.get("mount") == "hang":
        return HUNG_PAR_AIM
    if fx.get("part_of") and kind in ("par", "strobe"):
        return STANDING_PART_AIM
    return STATIC_AIM.get(kind, (0.0, 80.0))


def static_dir(fx: dict, kind: str) -> np.ndarray:
    """Where a fixture without motors shines (static_aim), turned with the fixture (`rot_deg`)."""
    az, el = static_aim(fx, kind)
    return direction(az - fx.get("rot_deg", 0.0), el)


def direction(azimuth_deg: float, elevation_deg: float) -> np.ndarray:
    a, e = math.radians(azimuth_deg), math.radians(elevation_deg)
    return np.array([math.cos(e) * math.sin(a), math.cos(e) * math.cos(a), math.sin(e)])


def mount_roll(fx: dict) -> np.ndarray | None:
    """A fixture clamped on the side of a box truss: rolled about the truss axis (`mount_roll_deg`; 90 = on the
    front face, base against the truss and the head towards the audience; 270 = the back face). It is the
    hanging fixture (0°), turned: returns that rotation (local → world), or None."""
    roll = fx.get("mount_roll_deg", 0.0)
    if not roll or fx.get("mount", "stand") != "hang":
        return None
    t, r = math.radians(roll), math.radians(fx.get("rot_deg", 0.0))
    a = np.array([math.cos(r), math.sin(r), 0.0])  # the truss axis
    K = np.array([[0, -a[2], a[1]], [a[2], 0, -a[0]], [-a[1], a[0], 0]])
    return np.eye(3) + math.sin(t) * K + (1 - math.cos(t)) * K @ K  # Rodrigues


def mount_up(fx: dict) -> np.ndarray:
    """Direction from the fixture's base to its head (for drawing): down when hanging, up on a stand,
    out of the truss face when rolled onto its side."""
    up = np.array([0.0, 0.0, _up(fx)])
    R = mount_roll(fx)
    return R @ up if R is not None else up


def _up(fx: dict) -> float:
    return -1.0 if fx.get("mount", "stand") == "hang" else 1.0


def _ranges(fx: dict, defn: dict):
    P, T = defn["physical"].get("pan_deg", 0) or 0, defn["physical"]["tilt_deg"]  # P = 0: no pan motor (moving bar)
    return P, T, fx.get("pan_home_deg", P / 2), fx.get("tilt_home_deg", T / 2)


def fk(fx: dict, defn: dict, pan_norm: float, tilt_norm: float) -> np.ndarray:
    """DMX pan/tilt (0..1) → unit beam direction in the world."""
    P, T, ph, th = _ranges(fx, defn)
    # rot_deg: the fixture turned on its truss (counter-clockwise seen from above); its "front" turns with it
    phi = math.radians((pan_norm * P - ph) * (-1 if fx.get("pan_invert") else 1) - fx.get("rot_deg", 0.0))
    theta = math.radians((tilt_norm * T - th) * (-1 if fx.get("tilt_invert") else 1))
    s = math.sin(theta)
    d = np.array([s * math.sin(phi), s * math.cos(phi), _up(fx) * math.cos(theta)])
    R = mount_roll(fx)
    return R @ d if R is not None else d


class Aims:
    """`fk` for many heads at once: what the visualisers get every frame, on a big rig the dearest part of it."""

    def __init__(self, heads: list[tuple[dict, dict]]):
        def each(f):
            return np.array([f(fx, defn) for fx, defn in heads], dtype=float)

        self.P, self.T, self.ph, self.th = each(_ranges).reshape(-1, 4).T
        self.pan_way = each(lambda fx, _: -1 if fx.get("pan_invert") else 1)
        self.tilt_way = each(lambda fx, _: -1 if fx.get("tilt_invert") else 1)
        self.rot = each(lambda fx, _: fx.get("rot_deg", 0.0))
        self.up = each(lambda fx, _: _up(fx))
        self.rolled = [(k, R) for k, (fx, _) in enumerate(heads) if (R := mount_roll(fx)) is not None]

    def __call__(self, pan, tilt) -> np.ndarray:
        phi = np.radians((np.asarray(pan) * self.P - self.ph) * self.pan_way - self.rot)
        theta = np.radians((np.asarray(tilt) * self.T - self.th) * self.tilt_way)
        s = np.sin(theta)
        d = np.stack([s * np.sin(phi), s * np.cos(phi), self.up * np.cos(theta)], axis=1)
        for k, R in self.rolled:
            d[k] = R @ d[k]
        return d


def ik(
    fx: dict, defn: dict, d: np.ndarray, prev: tuple[float, float] | None, w_pan: float = 1.0, w_tilt: float = 1.0
) -> tuple[float, float]:
    """Unit direction → (phi, theta) in degrees relative to home, the solution closest to `prev`.

    Every direction has two pan/tilt solutions (pan + 180°, tilt mirrored) and, with
    more than 360° of pan, extra ±360° copies. Choosing the nearest one in *time*
    (weights = 1/speed) avoids pointless half-turns.
    """
    P, T, ph, th = _ranges(fx, defn)
    R = mount_roll(fx)
    if R is not None:  # solve in the fixture's own frame (as if it hung under the truss)
        d = R.T @ np.asarray(d, dtype=float)
    if not P:  # a moving bar: tilt only, forwards or backwards in the plane of its front
        lo_t, hi_t = (-(T - th), th) if fx.get("tilt_invert") else (-th, T - th)
        r = math.radians(fx.get("rot_deg", 0.0))
        front = float(d[0]) * math.sin(-r) + float(d[1]) * math.cos(-r)
        theta = math.degrees(math.atan2(front, float(d[2]) * _up(fx)))
        return 0.0, min(max(theta, lo_t), hi_t)
    c = max(-1.0, min(1.0, float(d[2]) * _up(fx)))
    theta = math.degrees(math.acos(c))
    if math.hypot(d[0], d[1]) < 1e-6:
        phi = prev[0] if prev else 0.0
    else:
        phi = math.degrees(math.atan2(d[0], d[1])) + fx.get("rot_deg", 0.0)
    # reachable phi/theta (relative to home, before inversion): DMX 0..range maps to these
    lo_p, hi_p = (-(P - ph), ph) if fx.get("pan_invert") else (-ph, P - ph)
    lo_t, hi_t = (-(T - th), th) if fx.get("tilt_invert") else (-th, T - th)
    cands, near = [], []
    for p0, t0 in ((phi, theta), (phi + 180.0, -theta)):
        for k in (-2, -1, 0, 1, 2):
            p = p0 + 360.0 * k
            if lo_p - 1e-6 <= p <= hi_p + 1e-6:
                tc = min(max(t0, lo_t), hi_t)
                if abs(tc - t0) <= 1e-6:
                    cands.append((p, t0))
                near.append((p, tc, abs(tc - t0)))
    if not cands:
        # unreachable (a beam a little past the end of the tilt): the tilt goes as far as it can, the pan stays on a
        # turn near the head. Clamping the plain pan instead can land a whole turn away, and a head aimed around the
        # end of its tilt (a wave at the horizon) then spins back and forth on every beat
        least = min((c[2] for c in near), default=None)
        cands = [(p, t) for p, t, err in near if err <= least + UNREACHABLE_SLACK_DEG] if near else []
        cands = cands or [(min(max(phi, lo_p), hi_p), min(max(theta, lo_t), hi_t))]
    if prev is None:
        # no position yet: the pan's turn nearest the middle of its range. Its home may sit at an end stop (a 540°
        # head calibrated at 540°: front again at 180°); started there, the first beam across the front would
        # have to go a whole turn round
        mid = (lo_p + hi_p) / 2
        return min(cands, key=lambda pt: abs(pt[0] - mid) + abs(pt[1]))
    return min(cands, key=lambda pt: abs(pt[0] - prev[0]) * w_pan + abs(pt[1] - prev[1]) * w_tilt)


def to_dmx(fx: dict, defn: dict, phi: float, theta: float) -> tuple[float, float]:
    P, T, ph, th = _ranges(fx, defn)
    phi *= -1 if fx.get("pan_invert") else 1
    theta *= -1 if fx.get("tilt_invert") else 1
    return ((phi + ph) / P if P else phi * 0 + 0.5), (theta + th) / T


def over_ground(pos, st: dict) -> float:
    """How high a fixture is over what it stands on: the stage's deck behind its front edge, the hall floor in front."""
    deck = float(st.get("deck_m", 0.0) or 0.0)
    z = float(pos[2])
    return z - deck if deck > 0 and float(pos[1]) <= 0.0 and z >= deck else z


def ceiling_top_deg(head_pos, st: dict) -> float | None:
    """The highest elevation a head's beam may have under the ceiling guard (None: guard off, or outdoors)."""
    if not st.get("ceiling_guard", True) or st.get("outdoor"):
        return None
    lo, hi = CEILING_RUN_M
    run = min(hi, max(lo, float(st.get("room_depth_m", 6.0))))
    room = float(st.get("ceiling_m", 4.5)) - CEILING_CLEAR_M - float(head_pos[2])
    return math.degrees(math.atan2(room, run)) if room > 0 else 0.0


def room_safe_v(d: np.ndarray, head_pos, st: dict, sideways: bool = False) -> np.ndarray:
    """Default limits for moving-head beams (rows of unit directions), for every rig unless switched off:
    off the ceiling (`ceiling_guard`: up only so far that the beam reaches the ceiling at least the room's depth
    away) and not backwards (`back_guard`: never back past the rig towards the stage and the DJ, unless steeply
    down onto the floor near the fixture, or steeply up). A beam aimed back is turned that steep, or `sideways`
    (in a row of heads that runs it along the row, into the others; from a tower, across the stage)."""
    d = np.asarray(d, dtype=float)
    el = np.degrees(np.arcsin(np.clip(d[:, 2], -1, 1)))
    az = np.degrees(np.arctan2(d[:, 0], d[:, 1]))
    changed = np.zeros(len(d), dtype=bool)
    top = ceiling_top_deg(head_pos, st)
    if top is not None:
        over = el > top
        el = np.where(over, top, el)
        changed |= over
    if st.get("back_guard", True):
        h = np.cos(np.radians(el))
        limit = np.degrees(np.arccos(np.clip(-BACK_Y / np.maximum(h, 1e-6), -1, 1)))  # the widest |azimuth| allowed
        back = (np.abs(az) > limit) & (el > BACK_DOWN_DEG)
        if sideways:
            az = np.where(back, np.sign(az + 1e-9) * limit, az)
        else:
            steep = np.degrees(np.arccos(np.clip(BACK_Y / np.maximum(np.abs(np.cos(np.radians(az))), 1e-6), -1, 1)))
            upward = (el > 0) & (steep <= (top if top is not None else 90.0))  # (under a low ceiling: down instead)
            el = np.where(back, np.where(upward, steep, np.maximum(-steep, BACK_DOWN_DEG)), el)
        changed |= back
    if not changed.any():
        return d
    a, e = np.radians(az), np.radians(el)
    fixed = np.stack([np.cos(e) * np.sin(a), np.cos(e) * np.cos(a), np.sin(e)], axis=-1)
    return np.where(changed[:, None], fixed, d)


THROW_SHARE = 0.4  # a beam towards the audience first meets the floor this share of the room's depth out
THROW_MAX_M = 5.0  # … (at most this far past the stage's front edge): over and into the crowd, not at the DJ's feet
THROW_WALL = (0.5, 8.0)  # … and a side wall no nearer than this share of the depth (at most this far): a narrow hall
# keeps its beams over the crowd, not on the walls beside it
THROW_KNEE_DEG = (12.0, 8.0)  # azimuth, elevation: the last degrees before a limit a swing past it is squeezed into


def throw_m(st: dict, wall: bool = False) -> float:
    """How far past the stage's front edge a beam towards the audience may first meet the floor (`wall`: a side
    wall)."""
    depth = float(st.get("room_depth_m", 6.0) or 6.0)
    share, most = THROW_WALL if wall else (THROW_SHARE, THROW_MAX_M)
    return min(most, share * depth)


def _soft_above(x: np.ndarray, lo, knee: float, least: float) -> np.ndarray:
    """x, but everything from `least` (the furthest a swing goes) to lo + knee scaled into [lo, lo + knee]: a swing
    past the limit keeps moving, smaller (never parked on the limit)."""
    top = lo + knee
    squeezed = top - (top - x) * knee / np.maximum(top - least, knee)
    return np.where(x < top, np.maximum(squeezed, lo), x)


def throw_lowest_deg(head_pos, st: dict, az):
    """The lowest elevation a beam towards the audience at azimuth `az` may have: it meets the floor at throw_m."""
    reach = max(throw_m(st) - float(head_pos[1]), 0.5)
    run = reach / np.maximum(np.cos(np.radians(az)), 0.2)  # the horizontal run to the throw line at this azimuth
    return -np.degrees(np.arctan2(float(head_pos[2]), run))


def throw_v(d: np.ndarray, head_pos, st: dict, floor: bool = True) -> np.ndarray:
    """Beams towards the audience thrown over the crowd (rows of unit directions): sideways only so far that the beam
    meets a side wall well out over the crowd, and down only so far that it meets the floor no nearer than throw_m
    past the stage's edge. A narrow hall keeps its beams off the walls by the stage; a head over the DJ never lights the
    floor at their feet. Swings past a limit are squeezed, not clipped (a head never freezes on the limit). Beams
    the back guard turned (steeply down by the head, or back) are left alone. The walls count only where the rig
    gives the hall's width (`room_width_m`). `floor` False: only the walls (a low head aiming up)."""
    d = np.asarray(d, dtype=float)
    pz = float(head_pos[2])
    el = np.degrees(np.arcsin(np.clip(d[:, 2], -1, 1)))
    az = np.degrees(np.arctan2(d[:, 0], d[:, 1]))
    # forwards and sideways, up to the back guard's own sideways limit (one rule for both: a sweep past straight
    # sideways never jumps); not the beams the back guard turned steeply down beside the head or up behind it
    back = math.degrees(math.acos(-BACK_Y)) + 1.0
    fwd = (np.abs(az) <= back) & (el > BACK_DOWN_DEG)
    if not fwd.any():
        return d
    new_az = az
    if (limits := wall_limits_deg(head_pos, st)) is not None:
        lim_l, lim_r = limits
        k = min(THROW_KNEE_DEG[0], 0.5 * min(lim_r, lim_l))
        new_az = -_soft_above(-_soft_above(az, -lim_l, k, -back), -lim_r, k, -back)
    new_el = el
    if floor and pz > 0.3:
        new_el = _soft_above(el, throw_lowest_deg(head_pos, st, new_az), THROW_KNEE_DEG[1], BACK_DOWN_DEG)
    changed = fwd & ((np.abs(new_az - az) > 1e-6) | (np.abs(new_el - el) > 1e-6))
    if not changed.any():
        return d
    a, e = np.radians(new_az), np.radians(new_el)
    fixed = np.stack([np.cos(e) * np.sin(a), np.cos(e) * np.cos(a), np.sin(e)], axis=-1)
    return np.where(changed[:, None], fixed, d)


LEAN_CURVE = 3.5  # how strongly a head by a side wall holds its beam straight ahead (1: not at all)


def wall_limits_deg(head_pos, st: dict) -> tuple[float, float] | None:
    """How far a beam may turn left and right before it meets a side wall too near the stage (None: walls not known)."""
    if not st.get("room_width_m") or st.get("outdoor"):
        return None  # (walls only where the rig gives the hall: not a guess)
    W, side = float(st["width_m"]), room_side(st)
    reach = max(throw_m(st, wall=True) - float(head_pos[1]), 0.5)
    left, right = float(head_pos[0]) + side, W + side - float(head_pos[0])
    return math.degrees(math.atan2(max(left, 0.05), reach)), math.degrees(math.atan2(max(right, 0.05), reach))


def straight_v(d: np.ndarray, head_pos, st: dict) -> np.ndarray:
    """Beams kept from leaning across a narrow hall (rows of unit directions). The wall beside a head stops its swing
    outwards (throw_v) and not its swing inwards: left alone, every head near a wall leans across the room, the left
    ones right and the right ones left, and the rig hardly ever shines straight ahead. So the swing inwards stays near
    straight ahead and reaches across only at its top, more so the nearer the wall. Its furthest reach is the same."""
    d = np.asarray(d, dtype=float)
    limits = wall_limits_deg(head_pos, st)
    if limits is None or abs(limits[0] - limits[1]) < 0.5:
        return d
    inwards, top = (1.0 if limits[0] < limits[1] else -1.0), max(limits)
    power = 1.0 + (LEAN_CURVE - 1.0) * (1.0 - min(limits) / top)
    a = inwards * np.degrees(np.arctan2(d[:, 0], d[:, 1]))
    lean = (a > 0) & (a < top)
    if not lean.any():
        return d
    az = np.radians(inwards * top * (np.clip(a, 0.0, top) / top) ** power)
    flat = np.hypot(d[:, 0], d[:, 1])
    return np.where(lean[:, None], np.stack([flat * np.sin(az), flat * np.cos(az), d[:, 2]], axis=-1), d)


def _truss_rear(t: dict) -> float:
    """The y of a truss's back edge (a ring or a carré: its whole round, to be safe)."""
    y = float(t.get("y_m", 0.0))
    if t.get("vertical"):
        return y
    if t.get("shape") == "circle":
        return y - float(t.get("diameter_m", 4.0)) / 2
    if t.get("shape") == "carre":
        return y - math.hypot(float(t.get("width_m", 3.0)), float(t.get("depth_m", 3.0))) / 2
    return y - abs(math.sin(math.radians(float(t.get("rot_deg", 0.0))))) * float(t.get("length_m", 2.0)) / 2


def dj_head(rig: dict, ys: list[float], heads: int) -> np.ndarray:
    """Where the DJ's head is, as the apps draw the booth (Scenery): the middle of the stage, on the riser of a big
    rig, in front of the LED wall. `ys`: how far back every light stands; `heads`: how many moving heads the rig has."""
    st = stage(rig)
    trusses = rig.get("trusses", [])
    W, raised = float(st["width_m"]), max(0.0, float(st.get("deck_m", 0.0) or 0.0))
    big, floor = W >= 6 or heads >= 8, bool(st.get("dj_floor"))
    walls = [
        t for t in trusses if t.get("type") == "scaffold" and not t.get("vertical") and abs(t.get("rot_deg", 0.0)) < 1
    ]
    wall = max(walls, key=lambda t: t["length_m"], default=None)
    fixed = st.get("room_back_m") is not None
    back = -float(st["room_back_m"]) if fixed else min(-2.5, min([*ys, *map(_truss_rear, trusses)], default=-1.0) - 1.5)
    if rig.get("screen") and wall is None and not fixed:  # the back wall stands behind the LED wall
        back = min(back, (min(-4.5, back + 1.5) - 2.2 if big else -2.0) - 0.8)
    front = float(wall["y_m"]) + float(wall.get("depth_m", 1.0)) / 2 if wall else None
    deck_back = front if front is not None else back if fixed else min(-3.0, back + 1.0)
    placed = st.get("dj_y_m")
    booth_y, z = max(-1.3, back + 1.1) if fixed else -1.3, 0.0
    if raised > 0 or (big and not floor):
        z = raised if raised > 0 else 0.15
    if big:
        ry = max(deck_back + (0.5 if front is None else 2.8), -4.5)
        if fixed and front is None:
            ry = min(-0.3, max(ry, back + 2.2))
        booth_y = ry - 0.4
        if not floor:
            z += 0.8
    if placed is not None:
        booth_y = float(placed)
    return np.array([W / 2, booth_y - 0.9, z + 1.62])


def beam_end(pos, d, st: dict, max_len: float = 12.0):
    """Where the beam lands: floor, ceiling (indoors), or max_len away. Returns (point, length, surface)."""
    p = np.asarray(pos, dtype=float)
    if d[2] < -1e-3:
        t, surf = -p[2] / d[2], "floor"
        deck = float(st.get("deck_m", 0.0))
        if deck > 0 and p[2] > deck:  # it lands on the stage (behind its front edge) at the deck's height
            on = p + d * ((deck - p[2]) / d[2])
            if on[1] <= 0.0:
                t = (deck - p[2]) / d[2]
    elif d[2] > 1e-3 and not st.get("outdoor"):
        t, surf = (st["ceiling_m"] - p[2]) / d[2], "ceiling"
    else:
        t, surf = max_len, "air"
    if t > max_len:
        t, surf = max_len, "air"
    return p + d * t, t, surf
