"""The operator's Ambience (engine/ambience.py): slow light in the music's atmosphere, nothing on the beat."""

import copy
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from amadeus.director import RuleDirector, direct
from amadeus.engine import Engine, ambience, motion
from amadeus.library import fixtures as fxlib
from amadeus.rig import geometry
from amadeus.rig.groups import head_groups, laser_list
from amadeus.rig.loader import load_rig
from amadeus.show import live, prefs, standin
from amadeus.show.arc import PLAIN_LEVEL, ShowArc, shape_plan
from tests.synthetic import synthetic_analysis

SETS = sorted((Path(__file__).parent / "sets").glob("*.json"))
DT = 0.05


def color(s):
    return s.r, s.g, s.b


def plan_for(a, rig):
    return direct(a, RuleDirector(head_groups(rig), laser_list(rig), bool(rig.get("screen"))), verbose=False)


def make(path, tmp, a=None, plan=None):
    motion.TRAJ_CACHE = tmp
    rig = load_rig(path)
    a = a or synthetic_analysis()
    return Engine(a, plan or prefs.ambience(plan_for(a, rig), "on"), rig), rig


@pytest.fixture(scope="module", params=SETS, ids=lambda p: p.stem)
def played(request, tmp_path_factory):
    eng, rig = make(request.param, tmp_path_factory.mktemp("traj"))
    frames = [eng.render(float(t))[1] for t in np.arange(0, eng.a.duration - 0.1, DT)]
    return eng, rig, [{k: copy.copy(s) for k, s in f.items()} for f in frames]


def test_its_own_program(played):
    assert played[0].program == ambience.NAME


def test_light_is_slow(played):
    """No light jumps: nothing hits, blinks or cuts out. (Smoke machines aren't lights.)"""
    _, rig, frames = played
    ids = [e["id"] for e in rig["elements"] if e["kind"] in ("head", "par", "laser", "strobe", "blinder")]
    level = np.array([[f[i].dimmer for i in ids] for f in frames])
    assert np.abs(np.diff(level, axis=0)).max() < 0.04
    assert not any(f[i].strobe_hz for f in frames for i in ids)


def test_heads_take_turns_and_never_all_go_dark(played):
    eng, _, frames = played
    if not eng.heads:
        pytest.skip("no heads")
    level = np.array([[f[h["id"]].dimmer for h in eng.heads] for f in frames])
    assert (level.max(1) > 0.15).all()
    assert (level.min(0) < 0.02).all()  # every head goes dark now and then: its wheels change there


def test_wheels_only_change_in_the_dark(played):
    eng, _, frames = played
    for h in eng.heads:
        for was, now in zip(frames, frames[1:]):
            a, b = was[h["id"]], now[h["id"]]
            if (a.fx, a.gobo, a.layer, a.layer_gobo) != (b.fx, b.gobo, b.layer, b.layer_gobo):
                assert max(a.dimmer, b.dimmer) < 0.03


def test_heads_lay_their_wheels_over_the_gobo(played):
    """Heads with an animation wheel or a scrolling second wheel (fixtures.textures) play them in a song, slowly."""
    eng, _, frames = played
    wheels = {"animation", "gobo2_scroll"}
    rich = [j for j, t in enumerate(eng.head_textures) if t & wheels]
    if not rich:
        pytest.skip("no animation wheel or scrolling second wheel")
    lit = [(f[eng.heads[j]["id"]], eng.head_textures[j]) for f in frames for j in rich]
    playing = [s for s, has in lit if s.dimmer > 0.05 and set(s.layer.split("+")) & has & wheels]
    assert playing
    assert max(s.layer_speed for s in playing) <= max(ambience.SCROLL[1], ambience.ANIM_TURN[1])


def test_lit_heads_glide(played):
    eng, _, frames = played
    for j, h in enumerate(eng.heads):
        fx, defn = eng.head_fx[j]
        s = [f[h["id"]] for f in frames]
        d = np.array([geometry.fk(fx, defn, x.pan, x.tilt) for x in s])
        speed = np.degrees(np.linalg.norm(np.diff(d, axis=0), axis=1)) / DT
        lit = np.array([min(a.dimmer, b.dimmer) > 0.05 for a, b in zip(s, s[1:])])
        assert speed[lit].max(initial=0) < 30  # degrees a second


def test_the_beat_is_not_heard(tmp_path):
    """The same music with other kicks, snares and hats: exactly the same light."""
    a = synthetic_analysis()
    path = SETS[0]
    eng, rig = make(path, tmp_path, a)
    b = copy.deepcopy(a)
    b.onsets = {k: (t[: len(t) // 3] + 0.11, s[: len(t) // 3]) for k, (t, s) in b.onsets.items()}
    other, _ = make(path, tmp_path, b, eng.plan)
    for t in np.arange(0, a.duration - 0.1, 1.7):
        one, two = eng.render(float(t))[1], other.render(float(t))[1]
        for e in rig["elements"]:
            if e["kind"] in ("head", "par"):
                assert one[e["id"]].dimmer == two[e["id"]].dimmer and color(one[e["id"]]) == color(two[e["id"]])


def test_fuller_music_more_light(tmp_path):
    eng, _ = make(SETS[0], tmp_path)
    breakdown, drop = eng.a.phrases[5], eng.a.phrases[4]
    assert eng._amb_full((drop.start + drop.end) / 2) > eng._amb_full((breakdown.start + breakdown.end) / 2) + 0.2


def test_melt_keeps_its_light():
    for k in np.linspace(0, 1, 9):
        assert max(ambience.melt((1, 0, 0), (0, 0, 1), k)) == pytest.approx(1)
    assert ambience.melt((0, 0, 0), (0, 0, 0), 0.5) == (0, 0, 0)


def test_layers_only_on_channels_of_their_own():
    """A prism joins a gobo only where it has its own channel, else the gobo plays alone."""
    chans = [{"attr": a} for a in ("gobo", "gobo_rot", "prism", "prism_rot")]
    own = {"beam_fx": {"gobo": {"gobo": [10, 20]}, "prism_spin": {"prism": 90, "prism_rot": {"range": [5, 50]}}}}
    got = dict(fxlib._layers(own, chans, "gobo", "gobo2+prism_spin"))
    assert got == {"prism": 90, "prism_rot": {"range": [5, 50]}}
    shared = {"beam_fx": {"gobo": {"gobo": [10, 20]}, "prism_spin": {"gobo": 200}}}
    assert fxlib._layers(shared, chans, "gobo", "prism_spin") == []


def test_the_arc_leaves_it_alone(tmp_path):
    """No level, knob or stage has the tracks planned again; the lightshow keeps its own plan."""
    arc = ShowArc(
        {"fixtures": [], "elements": [], "stage": {}, "safety": {"master": 1.0}}, tmp_path / "arc.json", 1000.0
    )
    arc.control({"type": "arc", "prefs": {"ambience": "on"}}, now=1001.0)
    shape = arc.plan_shape()
    assert prefs.ambient(shape[5])
    arc.control({"type": "arc", "level": 5}, now=1002.0)
    assert arc.plan_shape() == shape
    arc.control({"type": "arc", "lightshow": True}, now=1003.0)
    assert len(arc.plan_shape()) == 5


def test_the_plan_becomes_ambience():
    a = synthetic_analysis()
    plan = direct(a, RuleDirector(), verbose=False)
    on = shape_plan(plan, (2, 1, True, False, PLAIN_LEVEL, (("sequencing", "boost"), ("ambience", "on"))))
    assert all(d.ambience and not d.sequence for d in on)
    assert [d.palette for d in on] == [d.palette for d in plan]
    assert not any(d.ambience for d in shape_plan(plan, (2, 1, True, False, PLAIN_LEVEL, prefs.key({}))))


def test_the_standin_goes_round_without_a_seam(tmp_path):
    motion.TRAJ_CACHE = tmp_path
    a, plan, eng, _ = standin.build(load_rig(SETS[0]), 120.0, 128.0, kind=prefs.AMBIENCE)
    assert eng.program == ambience.NAME and len({d.palette for d in plan}) == 1
    assert len(eng.amb_moods) == 1
    one, two = eng._ambience_scene(0.0), eng._ambience_scene(eng.amb_dur)
    for eid, was in one.items():
        assert was.dimmer == pytest.approx(two[eid].dimmer, abs=0.02)
        assert color(was) == pytest.approx(color(two[eid]), abs=0.02)
    for j, h in enumerate(eng.heads):
        fx, defn = eng.head_fx[j]
        pan, tilt = eng.traj[h["id"]]
        start, end = (geometry.fk(fx, defn, float(pan[k]), float(tilt[k])) for k in (0, -1))
        assert np.degrees(np.linalg.norm(np.subtract(start, end))) < 2


def test_in_and_out_slowly():
    show = lambda program: (None, None, SimpleNamespace(program=program), "")  # noqa: E731
    assert live.handover_s(show("looks"), show(ambience.NAME)) == live.AMBIENCE_HANDOVER_S
    assert live.handover_s(show(ambience.NAME), show("looks")) == live.AMBIENCE_HANDOVER_S
    assert live.handover_s(show("looks"), show("looks")) == live.HANDOVER_S
    assert live.handover_s(None, show(ambience.NAME)) == live.HANDOVER_S


def test_moods_last():
    plan = [SimpleNamespace(**{"palette": "ab"[k % 2], "start": 10.0 * k, "end": 10.0 * k + 10}) for k in range(20)]
    starts = [s for s, _ in ambience.moods(plan, lambda i: 0.5)]
    assert starts[0] == 0 and np.diff(starts).min() >= ambience.MOOD_MIN_S
    assert plan[-1].end - starts[-1] >= ambience.MOOD_MIN_S
