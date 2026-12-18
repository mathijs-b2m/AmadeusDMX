"""The operator's show preferences (show/prefs.py): sequencing auto or boost, through the show arc."""

from dataclasses import replace

import pytest

from amadeus.director import RuleDirector, direct
from amadeus.engine.sequence import parse
from amadeus.show import prefs
from amadeus.show.arc import PLAIN_LEVEL, ShowArc, shape_plan
from tests.synthetic import synthetic_analysis


@pytest.fixture(scope="module")
def plan():
    a = synthetic_analysis()
    base = direct(a, RuleDirector(), verbose=False)
    # a longer night's worth: the track's phrases over again, the grooves among them
    sections = ["intro", "groove", "groove", "groove", "buildup", "drop", "breakdown", "groove", "groove", "groove",
                "buildup", "drop", "chorus", "verse", "groove", "outro"]  # fmt: skip
    out = []
    for k, sec in enumerate(sections):
        d = base[k % len(base)]
        out.append(replace(d, phrase=k, section=sec, trigger="kick", par_accent="chase", head_light="alternate",
                           movement="sweep", intensity=2, sequence=""))  # fmt: skip
    return out


def test_clean_and_key():
    assert prefs.clean({"sequencing": "boost", "bogus": 1}) == {
        "movement": "auto",
        "sequencing": "boost",
        "ambience": "off",
    }
    assert prefs.clean({"sequencing": "high"})["sequencing"] == "boost"  # (its earlier name)
    assert prefs.clean({"sequencing": "low"})["sequencing"] == "auto"  # (no longer a step)
    assert prefs.clean({"sequencing": "wild", "ambience": "auto"}) == prefs.DEFAULT
    assert prefs.key({}) == (("movement", "auto"), ("sequencing", "auto"), ("ambience", "off"))


def test_auto_a_little(plan):
    got = prefs.shape(plan, {"sequencing": "auto"})
    seq = [d for d in got if d.sequence]
    assert seq  # now and then …
    assert len(seq) <= len(plan) // 3  # … a little
    assert all(d.section in ("groove", "buildup") for d in seq)
    assert all(parse(d.sequence) is not None for d in seq)
    builds = [d for d in seq if d.section == "buildup"]
    assert all(parse(d.sequence).clock == "build" for d in builds)


def test_boost_more_and_faster(plan):
    auto = [d for d in prefs.shape(plan, {"sequencing": "auto"}) if d.sequence]
    boost = [d for d in prefs.shape(plan, {"sequencing": "boost"}) if d.sequence]
    assert len(boost) > 2 * len(auto)
    assert {"drop", "chorus", "groove", "buildup"} <= {d.section for d in boost}
    assert all(parse(d.sequence) is not None for d in boost)
    drops = [parse(d.sequence) for d in boost if d.section == "drop"]
    assert len({str(s) for s in drops}) == len(drops)  # each drop its own


def test_voices_keep_their_part(plan):
    voiced = [replace(d, trigger="dembow") for d in plan]
    assert not any(d.sequence for d in prefs.shape(voiced, {"sequencing": "boost"}))


def test_shape_plan_order(plan):
    """Through the arc's shape: the preferences after the level, the calm knob after them (the warm-up's calm
    looks turn a sequence into colours, no lights going out)."""
    boost = (("sequencing", "boost"),)
    plain = shape_plan(plan, (2, 1, True, False, PLAIN_LEVEL))
    assert not any(d.sequence for d in plain)  # (no preferences in the shape: the plan as it was)
    got = shape_plan(plan, (2, 1, True, False, 5, boost))
    assert any(d.sequence for d in got)
    calm = shape_plan(plan, (0, 1, True, False, PLAIN_LEVEL, boost))
    assert all(parse(d.sequence).mode == "colour" and parse(d.sequence).clock == "1/4" for d in calm if d.sequence)


def test_arc_remembers_and_shapes(tmp_path):
    rig = {"fixtures": [], "elements": [], "stage": {}, "safety": {"master": 1.0}}
    path = tmp_path / "arc.json"
    arc = ShowArc(rig, path=path, now=1000.0)
    assert arc.plan_shape()[5] == (("movement", "auto"), ("sequencing", "auto"), ("ambience", "off"))
    arc.control({"type": "arc", "prefs": {"sequencing": "boost"}}, now=1001.0)
    assert arc.plan_shape()[5] == (("movement", "auto"), ("sequencing", "boost"), ("ambience", "off"))
    assert arc.snapshot(1001.0)["prefs"] == [
        {"name": "movement", "steps": ["auto", "flowing", "beat"], "value": "auto"},
        {"name": "sequencing", "steps": ["auto", "boost"], "value": "boost"},
        {"name": "ambience", "steps": ["off", "on"], "value": "off"},
    ]
    arc.control({"type": "arc", "prefs": {"sequencing": "loud"}}, now=1002.0)  # (unknown: back to auto)
    arc.save(1002.0)
    again = ShowArc(rig, path=path, now=1e9)  # (another night: the taste stays)
    assert again.prefs == {"movement": "auto", "sequencing": "auto", "ambience": "off"}
    arc.control({"type": "arc", "prefs": {"sequencing": "boost"}}, now=1003.0)
    arc.save(1003.0)
    assert ShowArc(rig, path=path, now=1e9).prefs == {"movement": "auto", "sequencing": "boost", "ambience": "off"}
    arc.control({"type": "arc", "lightshow": True}, now=1004.0)
    assert len(arc.plan_shape()) == 5  # (the lightshow plays its plan as made)


def test_auto_gentle_up_to_the_show_as_designed(plan):
    """Auto at levels 1 and 2: fewer sequences than at 3, colours only, never faster than a beat a step."""
    gentle = [d for d in prefs.shape(plan, {"sequencing": "auto"}, 2) if d.sequence]
    usual = [d for d in prefs.shape(plan, {"sequencing": "auto"}, 3) if d.sequence]
    assert gentle and len(gentle) <= len(usual)
    assert all(parse(d.sequence).mode == "colour" for d in gentle)
    assert all(parse(d.sequence).clock in ("1/4", "build") for d in gentle)
    assert [d.sequence for d in prefs.shape(plan, {"sequencing": "boost"}, 2)] == [
        d.sequence for d in prefs.shape(plan, {"sequencing": "boost"}, 3)
    ]  # (Boost is the operator's own ask: as much at every level)
