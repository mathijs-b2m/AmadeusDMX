"""The bed: moving heads like lasers, a flat fan of steady beams over the crowd with a slow wave rolling through."""

from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from amadeus.director import RuleDirector, direct
from amadeus.director.arc import apply_arc
from amadeus.engine import Engine
from amadeus.rig import geometry
from amadeus.rig.loader import load_rig
from tests.synthetic import synthetic_analysis

SETS = sorted(str(p) for p in Path("tests/sets").glob("*.json"))


def _bed(path, formation="sync", aim="crowd", intensity=1, **more):
    a = synthetic_analysis()
    plan = direct(a, RuleDirector(), verbose=False)
    k = next(i for i, d in enumerate(plan) if d.section == "groove")
    plan[k] = replace(plan[k], movement="bed", formation=formation, aim=aim, intensity=intensity, **more)
    return Engine(a, plan, load_rig(path), real_output=False), plan[k]


def _row(e):
    """The biggest row of heads hanging over the stage, left to right."""
    rows: dict[int, list[int]] = {}
    for j, g in enumerate(e.hgroup):
        if g["kind"] == "row" and e.head_pos[j][2] >= 3.0:
            rows.setdefault(g["g"], []).append(j)
    return sorted(max(rows.values(), key=len), key=lambda j: e.head_pos[j][0])


def _el(dirs):
    return np.degrees(np.arcsin(np.clip(dirs[:, 2], -1, 1)))


def _az(dirs):
    return np.degrees(np.arctan2(dirs[:, 0], dirs[:, 1]))


@pytest.mark.parametrize("path", SETS)
def test_every_rig_plays_the_bed_gently_and_never_stands_still(path):
    e, d = _bed(path)
    if not e.heads:
        pytest.skip("no moving heads")
    ts = np.arange(d.start + 0.5, d.end - 0.5, 0.02)
    period = float(np.median(np.diff(e.beats)))
    for j in range(len(e.heads)):
        dirs = e._head_dir_v(d, ts, j)
        assert np.all(np.isfinite(dirs))
        step = np.degrees(np.arccos(np.clip((dirs[1:] * dirs[:-1]).sum(axis=1), -1, 1))) / 0.02
        if j in e.row_cell:  # (a row of moving bars plays its own figure: barrow.py)
            continue
        if e.zones.heads:  # (a beam that meets a keep-out zone jumps past it, in every movement)
            continue
        assert step.max() < 45  # degrees a second: a slow wave, nothing a motor has to hurry for
        if len(ts) * 0.02 > 8 * period:  # (a whole wave fits in the phrase)
            assert np.ptp(_el(dirs)) > 4 or np.ptp(_az(dirs)) > 4  # …and no head parked


def test_the_beams_lie_in_one_fan_and_a_wave_rolls_through_it():
    e, d = _bed("tests/sets/concert60.json", move_clock="beat")  # (its waves in one phrase: the beat's clock)
    ts = np.linspace(d.start + 1, d.end - 1, 600)
    row = _row(e)
    dirs = [e._head_dir_v(d, ts, j) for j in row]
    az = np.array([_az(v) for v in dirs])
    el = np.array([_el(v) for v in dirs])
    assert np.all(np.diff(az.mean(axis=1)) > 0)  # side by side: each beam turned a little further out
    assert np.all(el.max(axis=1) - el.min(axis=1) < 40)  # gentle: far less than a tilt wave
    assert np.all(el.max(axis=1) - el.min(axis=1) > 6)  # …but the sheet does wave (metres, far out)
    # the wave rolls: at one moment the row shows a slope, not one height
    assert np.ptp(el[:, 100]) > 3
    lags = [int(np.argmax(np.correlate(el[i] - el[i].mean(), el[0] - el[0].mean(), "full"))) for i in range(len(row))]
    assert lags[-1] != lags[0]


def test_the_bed_stays_over_the_crowd():
    e, d = _bed("tests/sets/concert60.json", move_clock="beat")  # (a whole swell in one phrase: the beat's clock)
    ts = np.linspace(d.start + 1, d.end - 1, 300)
    for j in range(len(e.heads)):
        pos = e.head_pos[j]
        if geometry.over_ground(pos, e.stage) < 3.0:  # (low heads lift their bed: up and over the crowd)
            continue
        dirs = e._head_dir_v(d, ts, j)
        assert np.all(dirs[:, 1] > 0)  # towards the audience
        assert _el(dirs).max() < 10  # a sheet just over their heads, not beams in the roof
        ends = pos[2] + dirs[:, 2] / dirs[:, 1] * (e._bed_line()[0] - pos[1])  # its height at the bed's line
        assert ends.min() < 1.0 and 3.0 < ends.max() < 5.0  # …that sinks onto them and lifts over them


@pytest.mark.parametrize("path", ["tests/sets/concert60.json", "tests/sets/fuze24.json", "tests/sets/small.json"])
def test_every_head_plays_the_bed_with_a_steady_thin_open_beam(path):
    # whatever the plan says about the light, the groups and the layers
    e, d = _bed(path, head_light="random", grouping="solo", layer_split="alternate", beam_fx="prism", intensity=2)
    e._path_var(d, "bed")
    e._path_vars[(d.phrase, "bed")] = 0  # (the open drawing: no needle gobos)
    ids = [h["id"] for h in e.heads]
    lit = []
    for t in np.arange(d.start + 1.0, d.end - 1.0, 0.37):
        states = e.render(float(t))[1]
        lit.append([states[i].dimmer for i in ids])
        assert all(states[i].fx == "open" and states[i].zoom == 0.0 for i in ids)
    lit = np.array(lit)
    full = lit.max()
    assert np.all((lit > 0.99 * full).mean(axis=0) > 0.8)  # every head on at full (but for a drum roll's turns)


def test_mirror_waves_from_the_middle_out():
    e, d = _bed("tests/sets/concert60.json", formation="mirror")
    ts = np.linspace(d.start + 1, d.end - 1, 200)
    row = _row(e)
    el = np.array([_el(e._head_dir_v(d, ts, j)) for j in row])
    assert np.allclose(el, el[::-1], atol=1.0)  # left and right alike


def test_the_bed_gives_way_at_the_biggest_moments_and_cleans_up_its_look():
    a = synthetic_analysis()
    plan = direct(a, RuleDirector(), verbose=False)
    big = replace(plan[0], section="drop", movement="bed", intensity=3)
    apply_arc(big, {"role": "main_drop", "energy": 0.9}, None, None)
    assert big.movement != "bed"
    calm = replace(plan[0], section="breakdown", movement="bed", head_light="flick", grouping="split",
                   layer_split="alternate", beam_fx="prism_spin", intensity=1)  # fmt: skip
    apply_arc(calm, {"role": "", "energy": 0.3}, None, None)
    assert (calm.movement, calm.head_light, calm.grouping, calm.layer_split, calm.beam_fx) == (
        "bed", "steady", "unison", "none", "open",
    )  # fmt: skip


def test_gobos_that_look_like_lasers_are_found_from_their_pictures():
    from amadeus.library import fixtures as fxlib
    from amadeus.library import gobos

    sharpy = fxlib.get("claypaky/sharpy")
    found = gobos.needles(sharpy)
    wheel = gobos.wheel(sharpy, "gobo")
    assert found and len(found) < len(wheel)  # its beam reducers and dot plates, not the whole wheel
    assert gobos.needle("name/pinhole") and gobos.needle("name/small-dots")
    assert not gobos.needle("name/triangle") and not gobos.needle("name/gobo-3")
    plate = np.zeros((64, 64), np.uint8)
    plate[30:34, 30:34] = 255
    assert np.array_equal(gobos.decode_png(gobos.encode_png(plate)) > 0.5, plate > 0)


def test_every_other_bed_plays_needle_gobos_on_the_heads_that_have_them():
    e, d = _bed("tests/sets/fuze24.json")
    e._path_var(d, "bed")
    have = [j for j in range(len(e.heads)) if e.gobo_needles[j]]
    assert have
    t = float(d.start + 4.0)
    for var, needles in ((0, False), (1, False), (2, True), (3, True), (4, False)):
        e._path_vars[(d.phrase, "bed")] = var
        states = e.render(t)[1]
        for j, h in enumerate(e.heads):
            st = states[h["id"]]
            if needles and j in have:
                assert st.fx == "gobo" and st.gobo + 1 in e.gobo_needles[j]
            else:
                assert st.fx == "open"
            assert st.zoom == 0.0


@pytest.mark.parametrize("path", ["tests/sets/concert60.json", "tests/sets/fuze24.json"])
def test_every_row_ends_on_the_same_waving_line(path):
    # the truss's sheet comes down, the floor's goes up: they meet over the crowd instead of cutting through each other
    e, d = _bed(path)
    if e.zones.heads:
        pytest.skip("keep-out zones bend the beams")
    y = e._bed_line()[0]
    ts = np.linspace(d.start + 1, d.end - 1, 50)
    mid = np.mean([p[0] for p in e.head_pos])
    rows: dict[int, list[int]] = {}
    for j, g in enumerate(e.hgroup):
        if g["kind"] == "row":
            rows.setdefault(g["g"], []).append(j)
    middle = [min(js, key=lambda j: abs(e.head_pos[j][0] - mid)) for js in rows.values()]  # one head of every row
    ends = []
    for j in middle:
        pos, dirs = e.head_pos[j], e._head_dir_v(d, ts, j)
        ends.append(pos[2] + dirs[:, 2] / dirs[:, 1] * (y - pos[1]))
    assert len({round(float(e.head_pos[j][2]), 1) for j in middle}) > 1
    assert np.ptp(np.array(ends), axis=0).max() < 1.6  # (metres: neighbours a step along the wave, of 4)
