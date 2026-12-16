"""The interleave: a row's odd and even heads take turns fast, their beams crossed, each half moving in the dark."""

from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from amadeus.director import RuleDirector, direct
from amadeus.director.vocabulary import MOVEMENTS
from amadeus.engine import Engine
from amadeus.engine.interleave import INTERLEAVE_CYCLE_BEATS, INTERLEAVE_GAP_BEATS
from amadeus.rig import geometry
from amadeus.rig.loader import load_rig
from tests.synthetic import synthetic_analysis

RIGS = sorted(p.stem for p in Path("tests/sets").glob("*.json"))
DT = 0.02


@pytest.fixture(scope="module")
def track():
    a = synthetic_analysis()
    return a, direct(a, RuleDirector(), verbose=False)


def _engine(track, rig_name, section="drop", intensity=3, safety=None):
    a, plan = track
    plan = list(plan)
    k = next(i for i, d in enumerate(plan) if d.section == section)
    plan[k] = replace(
        plan[k], movement="interleave", formation="sync", grouping="unison", aim="crowd", head_light="steady",
        intensity=intensity, dynamics="steady",
    )  # fmt: skip
    rig = load_rig(f"tests/sets/{rig_name}.json")
    if safety:
        rig["safety"].update(safety)
    e = Engine(a, plan, rig, real_output=False)
    if not e.heads:
        pytest.skip("no moving heads")
    return e, plan[k]


def _play(e, d, beats=17.0):
    """Light and beam direction of every head (not a row of bars) from the phrase's second bar (the first is the
    drop moment's: everything hits) to its beat `beats`."""
    js = [j for j in range(len(e.heads)) if j not in e.row_cell]
    beat = float(np.median(np.diff(e.beats)))
    ts = np.arange(d.start + 4 * beat + 0.01, min(d.end, d.start + beats * beat), DT)
    light, dirs = np.zeros((len(js), len(ts))), np.zeros((len(js), len(ts), 3))
    for i, t in enumerate(ts):
        states = e.render(float(t))[1]
        for r, j in enumerate(js):
            s = states[e.heads[j]["id"]]
            fx, defn = e.head_fx[j]
            light[r, i] = max(s.dimmer, s.white)
            dirs[r, i] = geometry.fk(fx, defn, s.pan, s.tilt)
    return js, ts, light, dirs


def _pairs(e, js):
    """Neighbours in a row: (r, r2) indices into js."""
    by = {}
    for r, j in enumerate(js):
        hg = e.hgroup[j]
        by.setdefault(hg["g"], []).append((hg["k"], r))
    out = []
    for row in by.values():
        row.sort()
        out += [(a[1], b[1]) for a, b in zip(row, row[1:]) if b[0] == a[0] + 1]
    return out


def test_in_the_vocabulary():
    assert "interleave" in [m for m, _ in MOVEMENTS]


@pytest.mark.parametrize("rig_name", RIGS)
def test_neighbours_take_turns_on_every_rig(track, rig_name):
    e, d = _engine(track, rig_name)
    js, ts, light, _ = _play(e, d)
    pairs = _pairs(e, js)
    if not pairs:
        pytest.skip("no row of two heads")
    lit = light > 0.5 * e.rig["safety"]["master"]
    for a, b in pairs:
        assert (lit[a] & lit[b]).mean() < 0.02  # never both lit: one half, then the other
        assert lit[a].mean() > 0.2 and lit[b].mean() > 0.2  # …and both play


def test_eighth_notes_in_a_drop_on_the_grid(track):
    e, d = _engine(track, "concert60")
    assert e.interleave_slot(d) == 0.5
    js, ts, light, _ = _play(e, d)
    beat = float(np.median(np.diff(e.beats)))
    grid = np.asarray(e.beats)
    grid = np.sort(np.concatenate([grid, grid[:-1] + np.diff(grid) / 2]))
    for r in range(len(js)):
        on = light[r] > 0.5 * light[r].max()
        onsets = ts[1:][on[1:] & ~on[:-1]]
        assert len(onsets) >= 10  # fast: many hits in four bars
        assert all(np.min(np.abs(grid - t)) < 0.05 for t in onsets)  # each on an eighth note
        gaps = np.diff(onsets)
        assert gaps.min() > 0.9 * beat  # a head is lit every other slot: at most once a beat


def test_a_beat_each_in_a_groove(track):
    e, d = _engine(track, "concert60", section="groove", intensity=2)
    assert e.interleave_slot(d) == 1.0


def test_flash_limit_and_strobe_free_slow_it_down(track):
    e, d = _engine(track, "concert60", safety={"strobe_free": True})
    assert e.interleave_slot(d) == 1.0
    e, d = _engine(track, "concert60", safety={"limit_flashes": True, "max_flash_hz": 1.0})
    beat = float(np.median(np.diff(e.beats)))
    slot = e.interleave_slot(d)
    assert slot > 0.5  # (128 BPM: eighth notes would flash each head 2.1 times a second)
    assert 1 / (2 * slot * beat) <= e.strobe_cap + 1e-6


def test_the_halves_cross(track):
    e, d = _engine(track, "concert60")
    js, ts, light, dirs = _play(e, d, beats=6.5)
    beat = float(np.median(np.diff(e.beats)))
    settled = ts > d.start + 4.5 * beat  # (settled in the figure)
    crossed = 0
    pairs = _pairs(e, js)
    assert pairs
    for a, b in pairs:
        left, right = (a, b) if e.head_pos[js[a]][0] < e.head_pos[js[b]][0] else (b, a)
        dx = dirs[left, settled, 0] - dirs[right, settled, 0]  # sideways: the left beam turned more to the right
        crossed += np.median(dx) > 0.15 or np.median(dx) < -0.15
    assert crossed / len(pairs) > 0.9  # neighbours point apart, one half each way: their beams cross


def test_moves_only_in_the_dark_and_the_figure_changes(track):
    e, d = _engine(track, "concert60")
    beats = 2 * INTERLEAVE_CYCLE_BEATS + 1
    js, ts, light, dirs = _play(e, d, beats=beats)
    beat = float(np.median(np.diff(e.beats)))
    for r in range(len(js)):
        speed = np.degrees(np.linalg.norm(np.gradient(dirs[r], DT, axis=0), axis=1))
        lit = light[r] > 0.5 * light[r].max()
        fast = speed > 120  # travelling (the slow slide of the whole figure is far slower)
        assert (lit & fast).mean() < 0.03  # a half travels while it is dark
        # its place before and after its gap differ: the surprise
        half = e._interleave_half(e._role(d, js[r]))
        gap = (half * INTERLEAVE_CYCLE_BEATS + INTERLEAVE_CYCLE_BEATS - INTERLEAVE_GAP_BEATS) * beat
        before = np.argmin(np.abs(ts - (d.start + gap - 0.6 * beat)))
        after = np.argmin(np.abs(ts - (d.start + gap + INTERLEAVE_GAP_BEATS * beat + 0.6 * beat)))
        if after < len(ts) - 1:
            turn = np.degrees(np.arccos(np.clip(dirs[r, before] @ dirs[r, after], -1, 1)))
            assert turn > 15


def test_calm_parts_never_interleave(track):
    from amadeus.director.arc import apply_arc  # noqa: F401  (the guard lives in the arc)

    a, plan = track
    for d in plan:
        if d.section in ("intro", "breakdown", "bridge", "outro"):
            assert d.movement != "interleave"
