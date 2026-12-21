"""Sequencing: neighbouring lights taking turns in steps and groups, on the beat grid (engine/sequence.py)."""

import json
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from amadeus.director import RuleDirector, direct
from amadeus.engine import Engine
from amadeus.engine.sequence import LINE_MIN, Spec, fit, lines, parse, steps_of
from amadeus.rig import store
from amadeus.rig.loader import load_rig, load_rig_dict
from tests.synthetic import synthetic_analysis

RIGS = sorted(p.stem for p in Path("tests/sets").glob("*.json"))


@pytest.fixture(scope="module")
def track():
    a = synthetic_analysis()
    return a, direct(a, RuleDirector(), verbose=False)


def _engine(track, rig_name, sequence, section="drop", rig=None, **change):
    a, plan = track
    plan = list(plan)
    k = next(i for i, d in enumerate(plan) if d.section == section)
    plan[k] = replace(
        plan[k], sequence=sequence, trigger="kick", head_light="steady", movement="sweep", par_accent="pulse",
        **change,
    )  # fmt: skip
    e = Engine(a, plan, load_rig_dict(rig) if rig else load_rig(f"tests/sets/{rig_name}.json"), real_output=False)
    e._accents = lambda *args, **kw: None  # (the stabs layer over a sequence: here only the sequence)
    return e, e.plan[k]


def _times(e, d, beats=16, per_beat=16):
    beat = float(np.median(np.diff(e.beats)))
    return np.arange(d.start + 0.01, min(d.end, d.start + beats * beat), beat / per_beat)


def test_parse():
    assert parse("4x2 onoff 1/8 pars") == Spec(4, 2, "onoff", "1/8", "pars")
    assert str(parse("2x1 colour build")) == "2x1 colour build auto"
    for bad in ("", "3x2 onoff 1/8", "4x3 onoff 1/8", "4x2 blink 1/8", "4x2 onoff 1/12", "4x2 onoff 1/8 lasers"):
        assert parse(bad) is None


def test_fit_shrinks_size_then_steps():
    assert fit(16, 8, 2) == (8, 2)
    assert fit(4, 2, 4) == (2, 2)  # (the four floor heads: size first)
    assert fit(4, 8, 1) == (4, 1)  # (then the steps)
    assert fit(1, 2, 1) is None


def test_steps_along_a_line():
    assert steps_of(8, 2, 1) == [0, 1, 0, 1, 0, 1, 0, 1]
    assert steps_of(8, 2, 2) == [0, 0, 1, 1, 0, 0, 1, 1]
    assert steps_of(16, 8, 2)[:6] == [0, 0, 1, 1, 2, 2]
    assert steps_of(6, 2, 2) == [0, 0, 1, 1, 0, 0]  # uneven in order, even mirrored: left and right alike
    assert steps_of(6, 4, 1) == [0, 1, 2, 3, 0, 1]  # (uneven either way: in order)
    assert steps_of(6, 4, 1, loop=True) == [0, 1, 2, 3, 0, 1]  # (a ring runs round)


@pytest.mark.parametrize("rig_name", RIGS)
def test_lines(rig_name):
    rig = load_rig(f"tests/sets/{rig_name}.json")
    got = lines(rig)
    ids = [i for ln in got for u in ln.units for i in u]
    assert len(ids) == len(set(ids))  # a light in one line at most
    kinds = {e["id"]: e for e in rig["elements"]}
    for ln in got:
        assert len(ln.units) >= LINE_MIN
        assert all(kinds[i]["kind"] == ln.kind and not kinds[i].get("uplight") for u in ln.units for i in u)
    if rig_name == "ring":
        assert any(ln.loop and ln.kind == "head" and len(ln.units) == 8 for ln in got)  # the sharpies round the ring


def _onoff(e, d, ts):
    """Per light of the sequence: its dimmer over time (master undone), and its step."""
    states = [e._scene(d, float(t)) for t in ts]
    steps = {**e._seq_steps(parse(d.sequence), "par"), **e._seq_steps(parse(d.sequence), "head")}
    played = [eid for eid in steps if eid in states[0]]
    light = np.array([[s[eid].dimmer for s in states] for eid in played])
    return played, steps, light


@pytest.mark.parametrize("rig_name", RIGS)
def test_onoff_takes_turns(track, rig_name):
    """On/off: a step at a time lit, the others completely dark; no light comes on faster than the cap."""
    e, d = _engine(track, rig_name, "4x2 onoff 1/8 all")
    if not e.seq_lines:
        pytest.skip("no line of lights")
    ts = _times(e, d)
    played, steps, light = _onoff(e, d, ts)
    assert played
    peak = light.max()
    assert peak > 0
    lit = light > 0.5 * peak
    dark_share = (light == 0.0).mean()
    assert dark_share > 0.4  # completely dark between turns
    for row in lit:  # a light comes on once a lap, never faster than the cap
        ons = np.flatnonzero(row[1:] & ~row[:-1])
        if len(ons) > 1:
            gap = float(np.min(np.diff(ts[1:][ons])))
            assert 1.0 / gap <= e.seq_cap * 1.15
    for i in range(len(ts)):  # within a line, the lit lights share one step (the one whose turn it is)
        for ln in e.seq_lines:
            on = {steps[x][0] for u in ln.units for x in u if x in steps and lit[played.index(x), i]}
            assert len(on) <= 1


@pytest.mark.parametrize("rig_name", ["showcase", "small", "wedding", "ring"])
def test_colour_keeps_lit(track, rig_name):
    """Colour: every light that mixes colour lit, the groups in different colours of the palette at once."""
    e, d = _engine(track, rig_name, "2x1 colour 1/4 pars")
    ts = _times(e, d, beats=8, per_beat=4)
    steps = [eid for eid in e._seq_steps(parse(d.sequence), "par") if eid not in e.seq_onoff]
    if not steps:
        pytest.skip("no line of colour pars")
    for t in ts:
        s = e._scene(d, float(t))
        assert all(s[eid].dimmer > 0 for eid in steps)
        assert len({(round(s[eid].r, 3), round(s[eid].g, 3), round(s[eid].b, 3)) for eid in steps}) >= 2


def test_colourless_lights_take_turns_in_a_colour_sequence(track):
    """Tungsten PAR 64s on a dimmer can't show the colours: a colour sequence plays them on and off (their group's
    turn), never the whole line held lit in white."""
    s, r = (json.loads(Path(f"examples/{k}/melkweg-max.json").read_text()) for k in ("sets", "rigs"))
    e, d = _engine(track, "melkweg", "8x1 colour 1/8 pars", rig=store.compose(s, r, "melkweg-max"))
    steps = e._seq_steps(parse(d.sequence), "par")
    pars = [eid for eid in steps if eid in e.seq_onoff and eid not in e.seq_wheel]
    assert pars, "the Melkweg's PAR 64s play the sequence"
    light = np.array([[e._scene(d, float(t))[eid].dimmer for eid in pars] for t in _times(e, d, beats=8, per_beat=8)])
    assert (light == 0.0).mean() > 0.5  # mostly dark: a group at a time
    assert (light.max(axis=1) > 0.5).mean() > 0.5  # but some group lit most of the time


def test_voices_keep_their_part(track):
    """A phrase with a genre's voices (boom-tac) plays them: the sequence sits it out."""
    e, d = _engine(track, "showcase", "4x2 onoff 1/8 all")
    d2 = replace(d, trigger="dembow")
    e.plan[d.phrase] = d2
    plain = replace(d2, sequence="")
    for t in _times(e, d2, beats=4, per_beat=4):
        a, b = e._scene(d2, float(t)), e._scene(plain, float(t))
        assert all(a[k].dimmer == b[k].dimmer for k in a)


def test_empty_sequence_changes_nothing(track):
    e, d = _engine(track, "showcase", "")
    for t in _times(e, d, beats=4, per_beat=4):
        e._scene(d, float(t))
        assert not e.seq_played


def test_build_ladder_climbs(track):
    """'build': the clock climbs the build's ladder into the drop (1/4 → 1/32), each light within the cap."""
    a, plan = track
    k = next(i for i, d in enumerate(plan) if d.section == "buildup" and plan[i + 1].section == "drop")
    plan = list(plan)
    plan[k] = replace(plan[k], sequence="8x1 onoff build pars", trigger="kick", par_accent="pulse")
    e = Engine(a, plan, load_rig("tests/sets/showcase.json"), real_output=False)
    d = e.plan[k]
    _, _, period = e.beat_info(d.start + 1)
    early = e._seq_div(parse(d.sequence), d, d.start + 1, 8, period, False)
    late = e._seq_div(parse(d.sequence), d, d.end - 0.1, 8, period, False)
    assert early == 1 and late > early


def test_strobe_free_once_a_beat(track):
    """A strobe-free set: a light in a sequence comes on once a beat at most, whatever the clock."""
    a, plan = track
    k = next(i for i, d in enumerate(plan) if d.section == "drop")
    plan = list(plan)
    plan[k] = replace(plan[k], sequence="2x1 onoff 1/32 pars", trigger="kick", par_accent="pulse")
    rig = load_rig("tests/sets/showcase.json")
    rig["safety"]["strobe_free"] = True
    e = Engine(a, plan, rig, real_output=False)
    d = e.plan[k]
    _, _, period = e.beat_info(d.start + 2)
    assert e._seq_div(parse(d.sequence), d, d.start + 2, 2, period, False) / period / 2 <= 1 / period + 1e-6


def test_the_level_sets_the_pace(track):
    """Level 1: half the speed, never past 1/8; level 4 and 5: twice as fast; 2 and 3 as planned."""
    e, d = _engine(track, "showcase", "4x1 onoff 1/8 pars")
    spec = parse(d.sequence)
    _, _, period = e.beat_info(d.start + 2)
    at = {}
    for level in (None, 1, 2, 3, 4, 5):
        e.op_level = level
        at[level] = e._seq_div(spec, d, d.start + 2, 8, period, False)
    assert at[None] == at[2] == at[3] == 2
    assert at[1] == 1 and at[4] == at[5] == 4
    e.op_level = 1  # (a build's ladder stops at 1/8)
    build = replace(d, sequence="8x1 onoff build pars")
    e.build_notes = lambda d, t: 8
    assert e._seq_div(parse(build.sequence), build, d.start + 2, 8, period, False) == 2
