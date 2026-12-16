"""The American wedding: LED tubes play patterns along their cells (not one colour per tube), Uncle Joe keeps the
wall uplighting lit all night, and heads that stand beside the DJ never light the wall behind the booth."""

from dataclasses import replace

import numpy as np
import pytest

from amadeus.director import RuleDirector, direct
from amadeus.engine import Engine
from amadeus.engine.state import State
from amadeus.engine.uplights import JOE_LEVEL
from amadeus.rig import geometry
from amadeus.rig.loader import load_rig, load_rig_dict
from amadeus.show.arc import ShowArc
from tests.synthetic import synthetic_analysis

WEDDING = "tests/sets/wedding.json"


@pytest.fixture(scope="module")
def show():
    rig = load_rig(WEDDING)
    a = synthetic_analysis()
    plan = direct(a, RuleDirector(), verbose=False)
    return rig, plan, Engine(a, plan, rig, real_output=False)


def _times(plan, section):
    d = next(d for d in plan if d.section == section)
    return np.linspace(d.start + 0.5, d.end - 0.5, 24)


# ------------------------------------------------------------------ tubes


def test_a_tube_plays_along_its_cells(show):
    _, plan, e = show
    assert len(e.tube_cells) == 6
    tube, cells = next(iter(e.tube_cells.items()))
    us = [u for _, u in cells]
    assert us == sorted(us) and us[0] == 0.0 and us[-1] == 1.0
    varied = 0
    for section in ("groove", "drop"):
        for t in _times(plan, section):
            _, states = e.render(float(t))
            lit = [states[c] for cs in e.tube_cells.values() for c, _ in cs if states[c].lit > 0.05]
            if (
                len(lit) > 4
                and len({(round(s.r, 2), round(s.g, 2), round(s.b, 2), round(s.dimmer, 2)) for s in lit}) > 2
            ):
                varied += 1
    assert varied > 10  # the cells differ: a scroll, a rainbow, a rising band, halves, tubes taking turns …


def test_tube_patterns_turn_with_the_phrases(show):
    _, plan, e = show
    pats = {e._tube_pattern(d) for d in plan}
    assert len(pats) >= 4


# ------------------------------------------------------------------ Uncle Joe


def _uplight_levels(e, plan, joe):
    e.uncle_joe = joe
    try:
        low = []
        for d in plan:
            for t in np.linspace(d.start + 0.2, d.end - 0.2, 6):
                _, states = e.render(float(t))
                low.append(min(states[u].lit for u in e.uplight_ids))
        return np.array(low)
    finally:
        e.uncle_joe = False


def test_uncle_joe_keeps_every_uplighter_lit_in_every_part(show):
    _, plan, e = show
    assert e.uplight_ids
    off = _uplight_levels(e, plan, False)
    on = _uplight_levels(e, plan, True)
    assert off.min() < JOE_LEVEL  # without him the uplighting dips with the music …
    assert on.min() >= JOE_LEVEL - 1e-6  # … with him it never goes under the floor


def test_uncle_joe_still_plays_the_music_in_colour(show):
    _, plan, e = show
    e.uncle_joe = True
    try:
        cols = set()
        for d in plan:
            _, states = e.render(float(d.start + 1.0))
            s = states[e.uplight_ids[0]]
            cols.add((round(s.r, 1), round(s.g, 1), round(s.b, 1)))
    finally:
        e.uncle_joe = False
    assert len(cols) >= 3


def test_uncle_joe_holds_the_uplighting_with_no_music(tmp_path, show):
    rig, _, e = show
    arc = ShowArc(rig, tmp_path / "arc.json", now=0.0)
    assert arc.uplighters and arc.snapshot(0.0)["uncle_joe"] is False
    arc.control({"type": "arc", "uncle_joe": True}, now=0.0)
    states = {u: State() for u in arc.uplighters}
    states[arc.uplighters[0]] = State(dimmer=0.0, strobe_hz=8.0)
    arc.joe(states)
    for s in states.values():
        assert s.lit >= JOE_LEVEL - 1e-6 and s.strobe_hz == 0 and max(s.r, s.g, s.b) > 0.1
    snap = arc.snapshot(0.0)
    assert snap["uncle_joe"] is True and snap["uplighters"] == len(arc.uplighters)
    arc.save(0.0)
    again = ShowArc(rig, tmp_path / "arc.json", now=0.0)
    assert again.uncle_joe  # a setting for the venue: it stays on for the next night


def test_without_uncle_joe_the_arc_leaves_the_uplighting_alone(tmp_path, show):
    rig, _, _ = show
    arc = ShowArc(rig, tmp_path / "arc.json", now=0.0)
    states = {u: State(dimmer=0.0) for u in arc.uplighters}
    arc.joe(states)
    assert all(s.lit == 0 for s in states.values())


# ------------------------------------------------------------------ the wall behind the booth


def test_heads_beside_the_dj_never_aim_back_at_the_wall(show):
    _, plan, e = show
    st = e.stage
    back = -float(st["room_back_m"])
    for d in plan:
        stage = replace(d, aim="stage")
        e.plan = [stage if p is d else p for p in plan]
        ts = np.linspace(d.start + 0.3, d.end - 0.3, 30)
        for j in range(len(e.heads)):
            assert e._aim_name("stage", j) == "sky"
            p = np.asarray(e.head_pos[j], float)
            for v in e._head_dirs_v(ts, j):
                v = v / np.linalg.norm(v)
                end, _, _ = geometry.beam_end(p, v, st, max_len=30.0)
                assert end[1] > back + 0.5  # nothing lands on (or at the foot of) the wall behind the DJ
        e.plan = plan
        break


def test_heads_in_front_of_the_dj_still_light_the_stage():
    rig = load_rig("tests/sets/concert60.json")
    a = synthetic_analysis()
    e = Engine(a, direct(a, RuleDirector(), verbose=False), rig, real_output=False)
    front = [j for j, p in enumerate(e.head_pos) if p[1] > e.dj_head[1] + 1.0]
    assert front and all(e._aim_name("stage", j) in ("stage", "sky") for j in front)
    assert any(e._aim_name("stage", j) == "stage" for j in front)


def test_tubes_step_on_the_beat_and_never_flash_as_one(show):
    """The beat patterns: each cell plays notes on the beat, and on no beat do all the tubes come on together."""
    from amadeus.engine.tubes import BEAT_PATTERNS
    from tests.test_flicker import fast_cycles

    _, plan, e = show
    d = next(d for d in plan if d.section == "drop")
    cells = [c for cs in e.tube_cells.values() for c, _ in cs]
    was = e._tube_pattern
    for pattern in BEAT_PATTERNS:
        e._tube_pattern = lambda _d, p=pattern: p
        try:
            ts = np.arange(d.start + 0.1, d.end - 0.1, 1 / 40)
            lv = np.array([[s[c].dimmer for c in cells] for s in (e.render(float(t))[1] for t in ts)])
        finally:
            e._tube_pattern = was
        assert sum(fast_cycles(c) for c in lv.T) == 0, pattern
        assert np.ptp(lv, axis=0).max() > 0.3, pattern  # the cells move
        rise = (np.diff(lv, axis=0) > 0.3).mean(
            axis=1
        )  # the share of the cells coming on at once (a note, not the glow)
        assert rise.max() < 0.6, pattern


def test_heads_on_stands_just_before_the_dj_play_up_not_back():
    """GigBARs on T-bars at the front of a small stage, under 2 m before the DJ: aimed back they'd turn round onto
    the booth and the wall behind it (and freeze there); they play up over the crowd instead."""
    rig = load_rig_dict(
        {
            "stage": {"width_m": 4.0, "ceiling_m": 5.0, "room_depth_m": 8.0},
            "trusses": [{"id": "s", "type": "tbar", "length_m": 1.2, "x_m": 0.8, "y_m": -0.5, "z_m": 2.4}],
            "fixtures": [
                {"id": f"h{k}", "fixture": "beamz/fuze75b-beam", "universe": 1, "address": 1 + 20 * k, "x": x,
                 "y_m": -0.5, "z_m": 2.4, "mount": "stand", "truss": "s", "truss_pos_m": x * 4 - 0.8,
                 "truss_side": "top"}
                for k, x in enumerate((0.15, 0.25))
            ],
        }
    )  # fmt: skip
    a = synthetic_analysis()
    e = Engine(a, direct(a, RuleDirector(), verbose=False), rig, real_output=False)
    assert all(p[1] - e.dj_head[1] < 2.5 for p in e.head_pos)
    assert all(e._aim_name("stage", j) == "sky" for j in range(len(e.heads)))
