"""What the user sets per group of lights on a rig (rig/group_settings.py): the main character and a ceiling."""

import json
import tempfile
from pathlib import Path

import numpy as np

from amadeus.director import RuleDirector, direct
from amadeus.engine import Engine, motion
from amadeus.rig import group_settings as gs
from amadeus.rig import store
from amadeus.rig.groups import head_groups, laser_list
from amadeus.rig.loader import load_rig_dict
from tests.synthetic import synthetic_analysis

SETS = Path(__file__).parent / "sets"


def _raw(name: str = "showcase") -> dict:
    return json.loads((SETS / f"{name}.json").read_text())


def _engine(rig: dict) -> Engine:
    a = synthetic_analysis()
    plan = direct(a, RuleDirector(head_groups(rig), laser_list(rig), bool(rig.get("screen"))), verbose=False)
    motion.TRAJ_CACHE = Path(tempfile.mkdtemp())
    return Engine(a, plan, rig)


def test_every_light_is_in_one_group_heads_first():
    for path in sorted(SETS.glob("*.json")):
        rig = load_rig_dict(json.loads(path.read_text()))
        groups = gs.light_groups(rig)
        ids = [f for g in groups for f in g["ids"]]
        assert len(ids) == len(set(ids)), path.stem
        assert len({g["name"] for g in groups}) == len(groups), path.stem
        flags = [g["heads"] for g in groups]
        assert flags == sorted(flags, reverse=True), path.stem  # the head groups first
        assert all(not g["lead"] and g["max"] == 1.0 for g in groups)
        smoke = {e["fixture"] for e in rig["elements"] if e["kind"] == "smoke"}
        assert not smoke & set(ids)


def test_a_group_named_on_the_rig_is_the_main_character():
    raw = _raw()
    first = head_groups(load_rig_dict(raw))[0]["name"]
    raw["groups"] = {first: {"lead": True}}
    rig = load_rig_dict(raw)
    groups = head_groups(rig)
    assert groups[0]["name"] == first and groups[0]["cls"] == "lead"
    assert [g for g in gs.light_groups(rig) if g["lead"]][0]["name"] == first


def test_a_group_never_gets_brighter_than_its_ceiling():
    raw = _raw()
    plain = _engine(load_rig_dict(raw))
    name = gs.light_groups(plain.rig)[1]["name"]
    raw["groups"] = {name: {"max": 0.3}}
    capped = _engine(load_rig_dict(raw))
    mine = {e for e, g in capped.group_of.items() if g == name}
    assert mine
    lit = False
    for t in np.linspace(2, synthetic_analysis().duration - 1, 30):
        _, a = plain.render(float(t))
        _, b = capped.render(float(t))
        for eid in mine:
            assert b[eid].dimmer <= 0.3 + 1e-9 and b[eid].white <= 0.3 + 1e-9
            assert abs(b[eid].dimmer - min(a[eid].dimmer, 0.3)) < 1e-6  # limited, not scaled
            lit |= a[eid].dimmer > 0.3
        for eid in set(a) - mine:  # the others as they were
            assert abs(a[eid].dimmer - b[eid].dimmer) < 1e-6
    assert lit


def test_a_running_show_follows_a_saved_ceiling():
    raw = _raw()
    eng = _engine(load_rig_dict(raw))
    name = gs.light_groups(eng.rig)[0]["name"]
    try:
        gs.follow({name: {"max": 0.1}})
        for t in (10.0, 20.0, 30.0):
            _, states = eng.render(t)
            assert all(states[e].dimmer <= 0.1 + 1e-9 for e, g in eng.group_of.items() if g == name)
    finally:
        gs.follow(None)


def test_setting_a_group_and_saving_the_rig_keeps_it():
    doc = {"stage": {"width_m": 8}}
    gs.change(doc, "overhead", max_level=0.6)
    gs.change(doc, "MAC 700", lead=True)
    assert doc["groups"] == {"overhead": {"max": 0.6}, "MAC 700": {"lead": True}}
    gs.change(doc, "overhead", max_level=0.0)
    assert doc["groups"]["overhead"] == {"max": gs.MIN_MAX}  # never fully dark
    gs.change(doc, "overhead", max_level=1.0)
    gs.change(doc, "MAC 700", lead=False)
    assert "groups" not in doc  # back as it was: nothing kept
    gs.change(doc, "back", max_level=0.5)
    merged = {"stage": {"width_m": 8}, "fixtures": []}  # an editor that never read the groups
    _, rig = store.split(merged, "s", doc)
    assert rig["groups"] == {"back": {"max": 0.5}}
