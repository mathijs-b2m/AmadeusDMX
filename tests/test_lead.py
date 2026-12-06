"""The main character (engine/lead.py), what converter 13 plays of a head (gobo spin from words, a second gobo wheel
as a texture, the iris) and the lamp strike (dmx/lamps.py)."""

import dataclasses
import json
import tempfile
from pathlib import Path

import pytest

from amadeus.director import RuleDirector, direct
from amadeus.dmx import lamps
from amadeus.engine import Engine, lead, motion
from amadeus.engine.state import State
from amadeus.library import fixtures as fxlib
from amadeus.library import qlc
from amadeus.rig.groups import head_groups, laser_list
from amadeus.rig.loader import load_rig_dict
from tests.synthetic import synthetic_analysis

SETS = Path(__file__).parent / "sets"
SHOWCASE = SETS / "showcase.json"
MAC700 = "Martin/Martin-MAC-700-Profile.qxf"


def _with_lead(raw: dict, model: str) -> dict:
    """That model's heads in a hand-made group, marked on the rig as the main character."""
    for f in raw["fixtures"]:
        if f["fixture"] == model:
            f["group"] = "stars"
    raw["groups"] = {"stars": {"lead": True}}
    return raw


def _showcase(lead_model: str = "") -> dict:
    raw = json.loads(SHOWCASE.read_text())
    return load_rig_dict(_with_lead(raw, lead_model) if lead_model else raw)


def _engine(rig: dict) -> Engine:
    a = synthetic_analysis()
    plan = direct(a, RuleDirector(head_groups(rig), laser_list(rig), bool(rig.get("screen"))), verbose=False)
    motion.TRAJ_CACHE = Path(tempfile.mkdtemp())
    return Engine(a, plan, rig)


def test_the_lead_heads_are_a_group_of_their_own():
    groups = head_groups(_showcase("claypaky/sharpy"))
    assert groups[0]["cls"] == "lead" and len(groups[0]["ids"]) == 4
    assert all(g["cls"] != "lead" for g in head_groups(_showcase()))


def test_the_plan_is_told_around_the_lead():
    a = synthetic_analysis()
    base = direct(a, RuleDirector(None, None, False), verbose=False)[0]

    def d(section, grouping, intensity=2, featured="overhead"):
        look = {"movement": "sweep", "formation": "mirror", "movement2": "still", "formation2": "sync"}
        return dataclasses.replace(
            base, section=section, intensity=intensity, grouping=grouping, featured=featured, **look
        )

    assert (lead.shape(d("breakdown", "per_group")).grouping, lead.shape(d("breakdown", "unison")).featured) == (
        "solo",
        "lead",
    )
    build = lead.shape(d("buildup", "chase"))
    assert (build.grouping, build.featured) == ("split", "lead")
    assert (build.movement2, build.formation2) != (build.movement, build.formation)  # a real counter-movement
    assert lead.shape(d("drop", "unison")).grouping == "unison"  # the whole rig in a drop
    drop = lead.shape(d("drop", "solo"))
    assert (drop.grouping, drop.featured) == ("split", "lead")
    assert lead.shape(d("verse", "unison", intensity=1)).grouping == "solo"
    planned = d("breakdown", "per_group")
    lead.shape(planned)
    assert planned.grouping == "per_group"  # a copy: the plan as planned stays


def test_the_rest_plays_at_its_own_brightness_unless_brighter_than_the_lead(monkeypatch):
    eng = _engine(_showcase("claypaky/sharpy"))
    assert eng.lead_heads <= eng.camera_heads or eng.camera is None
    calm = [d for d in eng.plan if d.section in lead.CALM]
    assert calm and all((d.grouping, d.featured) == ("solo", "lead") for d in calm)
    rig = _showcase("claypaky/sharpy")
    leads = {f["id"] for f in rig["fixtures"] if f["fixture"] == "claypaky/sharpy"}
    pool = [e for e in rig["elements"] if e["kind"] in ("par", "head") and e["fixture"] not in leads]
    single = [e for e in pool if e["id"] not in eng.blinder_ids]
    single = [e for e in single if sum(x["fixture"] == e["fixture"] for x in rig["elements"]) == 1]
    other = single[0]["fixture"]  # one support fixture twice the lead's light, the rest half of it
    lumens = {f["id"]: 2000.0 if f["id"] in leads else 4000.0 if f["id"] == other else 1000.0 for f in rig["fixtures"]}
    monkeypatch.setattr(lead, "_lumens", lambda f: lumens[f["id"]])
    eng = _engine(rig)
    assert eng.support_ids == {single[0]["id"]: 0.5}  # down to the lead's light; the dimmer ones keep their own


@pytest.mark.parametrize("set_path", sorted(SETS.glob("*.json")), ids=lambda p: p.stem)
def test_every_rig_plays_with_a_lead(set_path):
    """Any rig, any of its head models as the lead: the show still plays."""
    raw = json.loads(set_path.read_text())
    models = [f["fixture"] for f in raw["fixtures"] if fxlib.is_moving(fxlib.get(f["fixture"]))]
    if not models:
        pytest.skip("no moving heads")
    eng = _engine(load_rig_dict(_with_lead(raw, models[0])))
    for t in (2.0, 20.0, 40.0):
        _, states = eng.render(t)
        assert all(0.0 <= s.dimmer <= 1.0 for s in states.values())


def test_the_mac_700_spins_its_gobos_layers_its_second_wheel_and_narrows_its_iris():
    d = qlc.convert(MAC700)
    fx = d["beam_fx"]
    assert fx["gobo"]["gobo"] == [13, 17, 21, 25, 29, 33]  # still: the indexed gobos
    assert fx["gobo_rotate"]["gobo"] == [37, 41, 45, 49, 53, 57]  # turning: the same gobos set to rotate
    assert fx["gobo_rotate"]["gobo_rotation"] == {"range": [3, 127], "reverse": [252, 128]}  # [slow, fast]
    assert len(fx["gobo2"]["gobo2"]) >= 2
    assert len(d["gobo_names"]) == 6
    chans = d["modes"]["16-bitExtendedMode"]
    iris = next(c for c in chans if c["attr"] == "iris")
    assert (iris["open"], iris["closed"]) == (0, 199)
    assert next(c for c in chans if c["attr"] == "shutter")["lamp_on"] == 232

    fixture = {"id": "m", "fixture": "martin/mac-700-profile", "mode": "16-bitExtendedMode", "address": 1, "x": 0.5}
    defn = {**d, "key": "martin/mac-700-profile"}
    attrs = [c["attr"] for c in chans]
    old_get = fxlib.get
    fxlib.get = lambda k: defn if k == "martin/mac-700-profile" else old_get(k)
    try:
        st = State(dimmer=1.0, fx="gobo", gobo=2, layer="gobo2", iris=1.0)
        buf = bytearray(512)
        fxlib.patch(buf, fixture, {"m": st})
        assert buf[attrs.index("gobo")] == 21
        assert buf[attrs.index("gobo2")] == fx["gobo2"]["gobo2"][2 % len(fx["gobo2"]["gobo2"])]
        assert buf[attrs.index("iris")] == round(199 * fxlib.IRIS_TIGHTEST)  # narrow, never closed
        st = State(dimmer=1.0, fx="open", layer="gobo2")
        buf = bytearray(512)
        fxlib.patch(buf, fixture, {"m": st})
        assert buf[attrs.index("gobo2")] == 0 and buf[attrs.index("iris")] == 0  # an open beam stays open
    finally:
        fxlib.get = old_get


def test_a_saved_mac_700_gets_its_turning_gobos_second_wheel_iris_and_lamp():
    fresh = qlc.convert(MAC700)
    old = json.loads(json.dumps(fresh))
    old["qlc"]["converter"] = 11
    old["beam_fx"].pop("gobo_rotate")
    old["beam_fx"].pop("gobo2")
    old["beam_fx"]["gobo"]["gobo"] = fresh["beam_fx"]["gobo"]["gobo"] + fresh["beam_fx"]["gobo_rotate"]["gobo"]
    for chans in old["modes"].values():
        for c in chans:
            if c["attr"] in ("gobo_rotation", "gobo2"):
                c["attr"] = "gobo_wheel"
            if c["attr"] == "iris":
                c.clear()
                c.update({"attr": "iris_msb", "default": 216})
            c.pop("lamp_on", None)
    shadow_get = fxlib.shadow.get
    fxlib.shadow.get = lambda key: fresh
    try:
        fxlib._turning_from_catalogue(old)
    finally:
        fxlib.shadow.get = shadow_get
    assert old["beam_fx"]["gobo"] == fresh["beam_fx"]["gobo"]
    assert old["beam_fx"]["gobo_rotate"] == fresh["beam_fx"]["gobo_rotate"]
    for mode, chans in old["modes"].items():
        assert [c["attr"] for c in chans] == [c["attr"] for c in fresh["modes"][mode]]
        assert next(c for c in chans if c["attr"] == "shutter")["lamp_on"] == 232


def test_the_lamps_are_struck_once_as_the_output_starts(monkeypatch):
    rig = {"fixtures": [{"id": "m", "fixture": "x/lamp", "mode": "m", "address": 10, "universe": 2}]}
    monkeypatch.setattr(lamps.fxlib, "get", lambda key: {"modes": {"m": []}})
    monkeypatch.setattr(
        lamps.fxlib, "channels", lambda defn, mode: [{"attr": "shutter", "default": 34, "lamp_on": 232}]
    )
    strike = lamps.Strike(rig)
    assert strike.values == {2: {9: 232}}
    clock = [100.0]
    monkeypatch.setattr(lamps.time, "monotonic", lambda: clock[0])
    out = strike.apply({2: bytes(512)})
    assert out[2][9] == 232
    clock[0] += lamps.STRIKE_S + 0.1
    assert strike.done and strike.apply({2: bytes(512)})[2][9] == 0
    assert lamps.lamp_on_value([(0, 19, "Shutter closed"), (228, 237, "Lamp on"), (248, 255, "Lamp off")]) == 232
    assert lamps.lamp_on_value([(0, 255, "Lamp off")]) is None
