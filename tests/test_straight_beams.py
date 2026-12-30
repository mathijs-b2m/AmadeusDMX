"""Where beams go in the room: never onto the wall behind the stage from the floor, also without the back guard, and
mostly straight ahead in a narrow hall (geometry.straight_v)."""

import json
import math
from pathlib import Path

import numpy as np
import pytest

from amadeus.director import RuleDirector, direct
from amadeus.director.timecode import TimecodeDirector
from amadeus.engine import Engine
from amadeus.engine.motion import LOW_HEAD_M
from amadeus.rig import geometry
from amadeus.rig.loader import load_rig_dict
from tests.synthetic import synthetic_analysis
from tests.test_timecode import tune

HALL = {"width_m": 6.0, "room_width_m": 6.2, "room_depth_m": 16.0, "ceiling_m": 4.0}


def _towards(az_deg):
    return np.array([geometry.direction(a, -10.0) for a in np.atleast_1d(az_deg)])


def _az(d):
    return np.degrees(np.arctan2(d[:, 0], d[:, 1]))


def test_a_head_by_a_wall_stays_near_straight_ahead_and_still_reaches_across():
    left, right = np.array([0.4, -1.5, 2.6]), np.array([5.6, -1.5, 2.6])
    swing = np.array([-20.0, 0.0, 10.0, 20.0, 40.0])
    a = _az(geometry.straight_v(_towards(swing), left, HALL))
    assert np.allclose(a[[0, 1, 4]], swing[[0, 1, 4]])  # outwards: the wall's own limit; its furthest reach: the same
    assert 0 < a[2] < 4 and 5 < a[3] < 12
    assert np.all(np.diff(a) > 0)  # never folds back
    assert np.allclose(a, -_az(geometry.straight_v(_towards(-swing), right, HALL)))  # left and right alike


def test_a_head_in_the_middle_or_a_room_of_unknown_width_is_left_alone():
    d = _towards([-30.0, 5.0, 30.0])
    assert np.array_equal(geometry.straight_v(d, [3.0, -1.5, 2.6], HALL), d)
    open_room = {k: v for k, v in HALL.items() if k != "room_width_m"}
    assert np.array_equal(geometry.straight_v(d, [0.4, -1.5, 2.6], open_room), d)


def _on_the_floor(name):
    """A test rig with every light on the floor, some in front of the DJ and some beside them, and no back guard."""
    rig = json.loads(Path(f"tests/sets/{name}.json").read_text())
    for k, f in enumerate(rig["fixtures"]):
        f.pop("truss", None)
        f.update(mount="floor", z_m=0.25, y_m=0.25 if k % 2 else -1.0)
    rig = load_rig_dict(rig)
    rig["stage"] = {**rig.get("stage", {}), "back_guard": False}
    return rig


@pytest.mark.parametrize("director", ["rules", "timecode"])
@pytest.mark.parametrize("name", ["small", "fuze24", "showcase"])
def test_floor_heads_never_light_the_wall_behind_the_stage(name, director):
    a = tune() if director == "timecode" else synthetic_analysis()
    plan = direct(a, RuleDirector() if director == "rules" else TimecodeDirector(), verbose=False)
    e = Engine(a, plan, _on_the_floor(name), real_output=False)
    assert director == "rules" or e.program == "timecode"
    if director == "timecode":  # every place the heads can be sent to, whichever this song happens to use
        aims = [(pic[j], j) for pic in e.cine_pictures for j in range(len(e.heads))]
        assert all(math.cos(math.radians(az)) > -geometry.BACK_Y for (az, _), _ in aims)
    ts = np.arange(0.0, a.duration, 0.1)
    for j, (_, defn) in enumerate(e.head_fx):
        assert geometry.over_ground(e.head_pos[j], e.stage) < LOW_HEAD_M
        if (defn["physical"].get("pan_deg") or 0) > 0:  # (a tilting bar plays its own figures: barrow.py)
            d = e._head_dirs_v(ts, j)
            back = (d[:, 1] < -geometry.BACK_Y - 0.02) & (d[:, 2] < 0.9)
            assert not back.any(), (e.heads[j]["id"], ts[back][:3])
