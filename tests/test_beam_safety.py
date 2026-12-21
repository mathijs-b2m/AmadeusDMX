"""Beam safety: powerful beams play on real lights as they do in the visualiser, and never all meet in one spot."""

from dataclasses import replace

import numpy as np
import pytest

from amadeus.director import RuleDirector, direct
from amadeus.engine import Engine, motion
from amadeus.rig.loader import load_rig
from tests.synthetic import synthetic_analysis


@pytest.fixture(scope="module")
def plan_and_rig():
    a = synthetic_analysis()
    return a, direct(a, RuleDirector(), verbose=False), load_rig("tests/sets/showcase.json")


def test_powerful_beams_play_on_real_lights_as_in_the_visualiser(plan_and_rig):
    """A Sharpy or a 10R beam is no longer held dark when the DMX goes to real lights: the show the visualiser
    shows is the show the lights play (issue #3: a SHEHDS 275W 10R dark in Perform + Visualise)."""
    a, plan, rig = plan_and_rig
    sim, real = Engine(a, plan, rig), Engine(a, plan, rig, real_output=True)
    lit = 0.0
    for t in np.arange(plan[0].start, plan[-1].end, 0.5):
        s, r = sim.render(float(t))[1], real.render(float(t))[1]
        for e in real.heads:
            assert r[e["id"]].dimmer == s[e["id"]].dimmer
            lit += r[e["id"]].dimmer
    assert lit > 0


def test_focus_spreads_the_beams_instead_of_one_spot(plan_and_rig):
    a, plan, rig = plan_and_rig
    e = Engine(a, plan, rig)
    d = replace(plan[0], formation="focus", aim="crowd")
    t = np.array([(d.start + d.end) / 2])
    spots = []
    for j, p in enumerate(e.head_pos):  # where each beam passes the focus distance
        out = e._head_dir_v(d, t, j)[0]
        spots.append(p + out * np.linalg.norm(np.mean(e.head_pos, axis=0) - p + 3.0))
    spots = np.array(spots)
    assert np.ptp(spots[:, 0]) > 0.8  # spread out across…
    pts = motion.focus_spread(np.zeros(3), np.array([0.0, 1.0, 0.0]), 1.0, 0.0)
    assert np.isclose(np.linalg.norm(pts), motion.FOCUS_SPREAD_M / 2)  # …about 1.5 m wide
