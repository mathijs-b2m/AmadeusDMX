"""A light asked to shine strikes full: soft hits, calm phrases and a lowered Brightness lower the glow between
hits, never the strike itself (a group's own ceiling is the rig's `max`, set by eye)."""

import numpy as np

from amadeus.engine.timing import note_env, ring_env, stab_env, strike_scale


def test_soft_hits_strike_full():
    times, weak = np.array([1.0, 2.0]), np.array([0.05, 0.05])
    assert note_env(times, weak, 1.01)[0] == 1.0
    assert ring_env(times, weak, np.array([0.3, 0.3]), 1.01)[0] == 1.0
    assert stab_env(times, weak, 1.01) == 1.0


def test_master_keeps_strikes_lowers_glow():
    for m in (0.55, 0.7, 0.85, 0.3, 0.0):
        assert strike_scale(1.0, m) == 1.0
        assert strike_scale(0.0, m) == 0.0
        assert strike_scale(0.25, m) <= 0.25 * m + 0.01  # the glow follows the master
    assert strike_scale(0.4, 1.0) == 0.4


def test_release_stays_smooth():
    xs = np.linspace(0.0, 1.0, 201)
    for m in (0.55, 0.7, 0.85):
        ys = np.array([strike_scale(x, m) for x in xs])
        assert np.all(np.diff(ys) > 0)  # monotonic: a release never bumps back up
        assert np.max(np.diff(ys)) < 0.03  # no step anywhere on the way down (no blip)
