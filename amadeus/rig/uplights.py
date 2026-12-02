"""Wall uplighters: a tilting bar (a moving bar: tilt only) standing on the floor next to a wall of the room.

Its job is depth: it shines straight up along the wall, onto the ceiling, and it moves only at the night's surprise
(engine/uplights.py). So it is no moving head to the show: it plays in no group of heads and no section, and the
heads' motion never drives it. A tilting bar anywhere else (on a truss, on the stage) is an ordinary head, and so
is one of a row of bars across the room (rig/barrows.py), whose last bar happens to stand near the side wall: a row
plays as one."""

from __future__ import annotations

from amadeus.library import fixtures as fxlib
from amadeus.rig import barrows, geometry

WALL_NEAR_M = 1.0  # a floor bar this close to a side wall, or to the far wall of the room, is a wall uplighter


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


def is_uplight(rig: dict, fx: dict) -> bool:
    """A tilting bar on the floor next to a wall (and not one of a row of bars across the room)."""
    if fx.get("mount") != "floor" or fxlib.get(fx["fixture"]).get("kind") != "moving_bar":
        return False
    return wall_distance(rig, fx) <= WALL_NEAR_M and not _in_row_across(rig, fx)


def uplight_fixtures(rig: dict) -> set[str]:
    return {f["id"] for f in rig.get("fixtures", []) if is_uplight(rig, f)}
