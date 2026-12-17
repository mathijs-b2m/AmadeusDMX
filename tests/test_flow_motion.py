"""Flowing head motion: smooth paths at a steady pace of their own (in seconds, whatever the tempo), easing from one
phrase's pace into the next; only peak drops land the heads on the beat, or what the Movement preference says."""

from dataclasses import replace

import numpy as np
import pytest

from amadeus.director import RuleDirector, direct
from amadeus.engine import Engine
from amadeus.engine import motion as M
from amadeus.rig.loader import load_rig
from amadeus.show import prefs
from tests.synthetic import synthetic_analysis

RIG = "tests/sets/concert60.json"


def _engine(bpm, plan_of=None):
    a = synthetic_analysis(bpm=bpm)
    plan = list(direct(a, RuleDirector(), verbose=False))
    if plan_of:
        plan = plan_of(plan)
    return Engine(a, plan, load_rig(RIG), real_output=False)


def _calm(plan, movement="circle", intensity=1):
    calm = dict(movement2="still", formation="mirror", grouping="unison", section="groove", dynamics="steady")
    return [replace(d, movement=movement, intensity=intensity, move_clock="auto", **calm) for d in plan]


@pytest.mark.parametrize("m", ("circle", "sweep", "pendulum", "figure8", "tilt_wave"))
def test_a_flowing_path_moves_the_same_at_any_tempo(m):
    slow, fast = _engine(100, lambda p: _calm(p, m)), _engine(160, lambda p: _calm(p, m))
    ts = np.linspace(5.0, 25.0, 400)
    for j in (0, 3):
        a, b = slow._head_dir_v(slow.plan[0], ts, j), fast._head_dir_v(fast.plan[0], ts, j)
        assert np.allclose(a, b, atol=1e-6), (m, j)


def test_a_beat_path_follows_the_tempo():
    slow = _engine(100, lambda p: [replace(d, move_clock="beat") for d in _calm(p)])
    fast = _engine(160, lambda p: [replace(d, move_clock="beat") for d in _calm(p)])
    ts = np.linspace(5.0, 25.0, 400)
    assert not np.allclose(slow._head_dir_v(slow.plan[0], ts, 0), fast._head_dir_v(fast.plan[0], ts, 0), atol=0.01)


def test_a_new_pace_eases_in_without_a_jump():
    """Two phrases of the same circle at different levels: the heads run on through the change."""

    def two_paces(plan):
        plan = _calm(plan)
        return [replace(d, intensity=0 if i % 2 else 3) for i, d in enumerate(plan)]

    e = _engine(128, two_paces)
    edge = e.plan[1].start
    ts = np.arange(edge - 3, edge + 3, 1 / M.MOTION_FPS)
    dirs = e._head_dirs_v(ts, 0)
    step = np.degrees(np.arccos(np.clip((dirs[1:] * dirs[:-1]).sum(axis=1), -1, 1)))
    assert step.max() < 3.0  # degrees per frame (50 fps): no jump
    pos = e._flow_pos_v(ts)
    assert np.all(np.diff(pos) > 0)  # one clock, always running on


def test_auto_lands_only_peak_drops():
    d = replace(_calm(direct(synthetic_analysis(), RuleDirector(), verbose=False))[0])
    assert M.flows(d, "circle") and M.flows(replace(d, section="drop", intensity=2), "circle")
    assert not M.flows(replace(d, section="drop", intensity=3), "circle")
    assert not M.flows(d, "swing")  # a step by nature lands
    assert M.flows(replace(d, section="drop", intensity=3, move_clock="flow"), "circle")
    assert not M.flows(replace(d, move_clock="beat"), "circle")


def test_most_of_a_track_flows():
    plan = direct(synthetic_analysis(), RuleDirector(), verbose=False)
    share = np.mean([M.flows(d, d.movement) for d in plan])
    assert share >= 0.5, share  # (a short, drop-heavy track: real AI plans flow ~83% of the time)


def test_movement_preference():
    plan = direct(synthetic_analysis(), RuleDirector(), verbose=False)
    plan = [replace(d, movement="swing", movement2="bounce") if i % 2 else d for i, d in enumerate(plan)]
    assert prefs.movement(plan, "auto") == plan
    flowing = prefs.movement(plan, "flowing")
    assert all(d.move_clock in ("flow", "flow_fast") and d.movement not in prefs.SMOOTH_OF for d in flowing)
    assert all(M.flows(d, d.movement) for d in flowing if d.movement in M.FLOW_MOVES)
    assert {d.movement2 for d in flowing[1::2]} == {"nod"}
    beat = prefs.movement(plan, "beat")
    assert not any(M.flows(d, d.movement) for d in beat)
    assert prefs.clean({"movement": "beat"})["movement"] == "beat"


def test_flow_fast_glides_twice_as_fast():
    plain = _engine(128, lambda p: [replace(d, move_clock="flow") for d in _calm(p)])
    fast = _engine(128, lambda p: [replace(d, move_clock="flow_fast") for d in _calm(p)])
    ts = np.array([10.0, 20.0])
    assert np.isclose(np.diff(fast._flow_pos_v(ts))[0], 2 * np.diff(plain._flow_pos_v(ts))[0], rtol=1e-6)
    assert M.flows(replace(fast.plan[0], move_clock="flow_fast"), "circle")


def test_the_director_chooses_the_clock():
    from amadeus.director.vocabulary import LAYERS

    options = dict((name, [v for v, _ in opts]) for name, opts, _ in LAYERS)
    assert options["move_clock"] == ["flow", "flow_fast", "beat"]  # (a question to the AI)
    plan = direct(synthetic_analysis(), RuleDirector(), verbose=False)
    clocks = [d.move_clock for d in plan]
    assert set(clocks) <= {"flow", "flow_fast", "beat"} and "flow" in clocks  # (the rules choose too)
    assert all(c == "beat" for d, c in zip(plan, clocks, strict=True) if d.section == "drop" and d.intensity >= 3)
