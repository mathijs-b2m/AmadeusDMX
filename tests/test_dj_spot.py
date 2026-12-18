"""DJ spots (engine/djspot.py): a light the rig marks `dj_spot` lights the DJ all show long, steady and warm, at a level
worked out from its output, its distance and how bright the stage is; it plays in no look and no group of heads."""

import json
from pathlib import Path

import numpy as np
import pytest

from amadeus.director import RuleDirector, direct
from amadeus.engine import Engine, djspot
from amadeus.engine.state import State
from amadeus.library import fixtures as fxlib
from amadeus.rig import geometry
from amadeus.rig.group_settings import light_groups
from amadeus.rig.groups import head_groups
from amadeus.rig.loader import load_rig_dict
from tests.synthetic import synthetic_analysis

FPS = 40


def _rig(*spots: str, **stage) -> dict:
    doc = json.loads(Path("tests/sets/showcase.json").read_text())
    doc["stage"].update(stage)
    for f in doc["fixtures"]:
        if f["id"] in spots:
            f["dj_spot"] = True
    return load_rig_dict(doc)


@pytest.fixture(scope="module")
def track():
    a = synthetic_analysis()
    return a, list(direct(a, RuleDirector(), verbose=False))


@pytest.fixture(scope="module")
def played(track):
    """The whole track played frame by frame, with a moving head (aura1) and a par (flat1) as DJ spots."""
    a, plan = track
    e = Engine(a, plan, _rig("aura1", "flat1"))
    ts = np.arange(0.0, plan[-1].end, 1 / FPS)
    return e, ts, [e.render(t)[1] for t in ts]


def _aim_error_deg(e: Engine, s: State, eid: str) -> float:
    el = next(x for x in e.full_rig["elements"] if x["id"] == eid)
    fx = next(f for f in e.full_rig["fixtures"] if f["id"] == el["fixture"])
    d = geometry.fk(fx, fxlib.get(fx["fixture"]), s.dmx_pan, s.dmx_tilt)
    to = e.dj_spots.dj - np.array(geometry.position(e.full_rig, el, fx))
    return float(np.degrees(np.arccos(np.clip(d @ to / np.linalg.norm(to), -1, 1))))


def test_a_dj_spot_plays_in_no_look_and_no_group_of_heads(played):
    e, _, _ = played
    assert "aura1" not in {h["id"] for h in e.heads} and "flat1" not in {p["id"] for p in e.pars}
    rig = _rig("aura1", "flat1")
    assert not any("aura1" in g["ids"] for g in head_groups(rig))
    spot = next(g for g in light_groups(rig) if g["name"] == djspot.GROUP)
    assert set(spot["ids"]) == {"aura1", "flat1"} and not spot["heads"]


def test_the_dj_is_lit_all_show_steady_warm_and_aimed_at(played):
    e, ts, frames = played
    head = [f["aura1"] for f in frames]
    dims = np.array([s.dimmer for s in head])
    assert dims.min() > djspot.DJ_MIN * 0.99  # never dark: drops, builds, breaks
    assert all(s.strobe_hz == 0 and s.gate == 1 and s.fx == "open" for s in head)
    assert all(s.r == 1.0 and s.b < s.g < s.r for s in head)  # warm white
    assert max(_aim_error_deg(e, s, "aura1") for s in head[:: FPS * 4]) < 2.0
    assert len({(s.dmx_pan, s.dmx_tilt) for s in head}) == 1  # it never moves
    assert np.abs(np.diff(dims)).max() < 0.02  # no jumps: the stage's light is followed slowly
    assert all(f["flat1"].dimmer > 0 for f in frames)
    rig_ids = {x["id"] for x in e.full_rig["elements"]}
    assert set(frames[0]) == rig_ids  # every light of the rig gets a state
    dmx = e.dmx(frames[len(frames) // 2])
    assert any(dmx.values())


def test_the_light_on_the_dj_follows_the_stage_and_stays_in_range():
    spots = djspot.DjSpots(_rig("aura1"))
    lo, hi = (spots.levels(x)["aura1"] for x in (0.0, 1.0))
    assert 0 < lo < hi <= 1
    lux = spots.spots["aura1"]["lux"]
    assert lo * lux == pytest.approx(djspot.DJ_LUX[0], rel=0.01)
    assert hi * lux == pytest.approx(djspot.DJ_LUX[1], rel=0.01)
    # between tracks (nothing lit): the DJ still seen
    states = {eid: State() for eid in spots.stage_ids}
    spots.light(states, 0.0)
    assert states["aura1"].dimmer == pytest.approx(lo)


def test_a_brighter_or_closer_spot_plays_lower_and_two_share_the_light():
    one = djspot.DjSpots(_rig("aura1"))
    two = djspot.DjSpots(_rig("aura1", "aura2"))
    assert sum(two.levels(0.5).values()) == pytest.approx(one.levels(0.5)["aura1"], rel=0.05)  # (aura2 mirrors aura1)
    assert djspot.lux_at(10000, 20, 4) > djspot.lux_at(1000, 20, 4) > djspot.lux_at(1000, 20, 8)
    weak = djspot.DjSpots(_rig("flat1"))  # a small par: plays higher than the big wash
    assert weak.levels(0.5)["flat1"] > one.levels(0.5)["aura1"]


def test_the_safety_master_and_a_group_ceiling_still_hold():
    rig = _rig("aura1")
    rig["safety"]["master"] = 0.0
    states: dict = {}
    djspot.DjSpots(rig).light(states, 0.0)
    assert states["aura1"].dimmer == 0
    rig = _rig("aura1")
    rig["groups"] = {djspot.GROUP: {"max": 0.05}}
    djspot.DjSpots(rig).light(states, 0.0)
    assert states["aura1"].dimmer <= 0.05


def test_a_rig_without_dj_spots_plays_as_before(track):
    a, plan = track
    rig = _rig()
    assert djspot.without(rig) is rig and not Engine(a, plan, rig).dj_spots


def test_the_mark_is_kept_on_the_rig_not_the_set():
    from amadeus.rig import store

    doc = json.loads(Path("tests/sets/showcase.json").read_text())
    doc["fixtures"][4]["dj_spot"] = True
    gear, venue = store.split(doc, "showcase", {})
    assert "dj_spot" not in gear["fixtures"][4]
    assert venue["placements"]["showcase"]["aura1"]["dj_spot"] is True
