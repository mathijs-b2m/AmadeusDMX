"""Wall uplighters: a tilting bar (a moving bar: tilt only) standing on the floor next to a wall of the room, or a
par on the floor by a wall shining up it (the uplighting of a ballroom: a wedding DJ's battery pars round the walls).

Its job is depth: it shines straight up along the wall, onto the ceiling, and it moves only at the night's surprise
(engine/uplights.py). So it is no moving head to the show: it plays in no group of heads and no section, and the
heads' motion never drives it. A tilting bar anywhere else (on a truss, on the stage) is an ordinary head, and so
is one of a row of bars across the room (rig/barrows.py), whose last bar happens to stand near the side wall: a row
plays as one. A par also lights the wall behind the stage when the rig gives it (`room_back_m`): at a wedding the
wall behind the DJ is lit like the others. An LED tube (it glows all round) or an effect light is no uplighter, nor is
a par aimed low (into the room)."""

from __future__ import annotations

import math

from amadeus.library import fixtures as fxlib
from amadeus.rig import barrows, geometry

WALL_NEAR_M = 1.0  # a floor bar this close to a side wall, or to the far wall of the room, is a wall uplighter
UP_DEG = 45.0  # a floor par aimed at least this high is one too (pars on the floor shine up by default)


def wall_distance(rig: dict, fx: dict) -> float:
    """How far a fixture stands from the nearest wall of the room: a side wall, or the far wall behind the
    audience (the stage's back is the stage, not a wall to light)."""
    st = geometry.stage(rig)
    w = float(st["width_m"])
    side = geometry.room_side(st)
    x = float(fx.get("x", 0.5)) * w
    y = float(fx.get("y_m", geometry.MOUNTS["floor"][0]))
    far = float(st.get("room_depth_m") or 6.0)
    return min(x + side, w + side - x, far - y)


def _side_distance(rig: dict, fx: dict) -> float:
    st = geometry.stage(rig)
    w, side = float(st["width_m"]), geometry.room_side(st)
    x = float(fx.get("x", 0.5)) * w
    return min(x + side, w + side - x)


def _in_row_across(rig: dict, fx: dict) -> bool:
    """One of a row of bars across the room: three bars or more, or a row that reaches away from the side walls (two
    bars each by its own wall of a narrow room are a mirrored pair of uplighters). A row along the far wall lights
    that wall."""
    st = geometry.stage(rig)
    if float(st.get("room_depth_m") or 6.0) - float(fx.get("y_m", geometry.MOUNTS["floor"][0])) <= WALL_NEAR_M:
        return False
    for row in barrows.across_rows(rig):
        if any(f["id"] == fx["id"] for f in row):
            return len(row) >= 3 or any(_side_distance(rig, f) > WALL_NEAR_M for f in row)
    return False


def _given_wall_distance(rig: dict, fx: dict) -> float:
    """How far a fixture stands from the nearest wall the rig gives (`room_width_m`: the side walls,
    `room_depth_m`: the far one, `room_back_m`: the one behind the stage); far, when it gives none: a guessed
    wall makes no uplighter."""
    st, given = geometry.stage(rig), rig.get("stage", {})  # (geometry.stage fills in a room depth: not a wall)
    if st.get("outdoor"):
        return math.inf
    w = float(st["width_m"])
    x = float(fx.get("x", 0.5)) * w
    y = float(fx.get("y_m", geometry.MOUNTS["floor"][0]))
    out = [math.inf]
    if given.get("room_width_m"):
        side = geometry.room_side(st)
        out += [x + side, w + side - x]
    if given.get("room_depth_m"):
        out.append(float(st["room_depth_m"]) - y)
    if given.get("room_back_m") is not None:
        out.append(y + float(st["room_back_m"]))
    return min(out)


def _par_uplight(rig: dict, fx: dict, defn: dict) -> bool:
    if defn.get("kind") not in ("par", "par_bar") or fxlib.tube(defn) or fxlib.effect_light(defn) or fxlib.inert(defn):
        return False
    if geometry.static_aim(fx, "par")[1] < UP_DEG:
        return False
    return _given_wall_distance(rig, fx) <= WALL_NEAR_M


def is_uplight(rig: dict, fx: dict) -> bool:
    """A tilting bar on the floor next to a wall (and not one of a row of bars across the room), or a par on the
    floor by a wall, shining up."""
    if fx.get("mount") != "floor" or fx.get("dj_spot"):  # (a light on the DJ lights the DJ: engine/djspot.py)
        return False
    defn = fxlib.get(fx["fixture"])
    if defn.get("kind") != "moving_bar":
        return _par_uplight(rig, fx, defn)
    return wall_distance(rig, fx) <= WALL_NEAR_M and not _in_row_across(rig, fx)


def uplight_fixtures(rig: dict) -> set[str]:
    return {f["id"] for f in rig.get("fixtures", []) if is_uplight(rig, f)}
