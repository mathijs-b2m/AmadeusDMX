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


def test_the_panel_reads_and_sets_a_group_and_an_editor_save_keeps_it(monkeypatch, tmp_path):
    from types import SimpleNamespace

    from amadeus.web import rig as webrig

    monkeypatch.setattr(store, "sets", store._Kind(tmp_path / "sets", tmp_path / "active-set", "set"))
    monkeypatch.setattr(store, "rigs", store._Kind(tmp_path / "rigs", tmp_path / "active-rig", "rig"))
    monkeypatch.setattr(webrig, "event", lambda *a: None)
    raw = _raw()
    set_doc, rig_doc = store.split(raw, "gear", {})
    store.sets.save("gear", set_doc)
    store.rigs.save("venue", rig_doc)
    show = store.Selection(rig="venue", set="gear")

    def req(body=None, query=None):
        return SimpleNamespace(show=show, body=lambda: dict(body or {}), query=query or {}, client="test")

    groups = webrig.get_groups(req())["groups"]
    name = next(g["name"] for g in groups if g["heads"])
    try:
        assert webrig.set_groups(req({"name": name, "lead": True, "max": 0.5}))["saved"]
        assert store.rigs.load("venue")["groups"] == {name: {"lead": True, "max": 0.5}}
        again = {g["name"]: g for g in webrig.get_groups(req())["groups"]}
        assert again[name]["lead"] and again[name]["max"] == 0.5 and again[name]["cls"] == "lead"
        stale = show.load()
        stale["groups"] = {}  # an editor's older copy
        assert webrig.save_rig(req(stale))["saved"]
        assert store.rigs.load("venue")["groups"] == {name: {"lead": True, "max": 0.5}}
    finally:
        gs.follow(None)


def test_the_editor_picker_sets_one_main_character_and_an_editor_save_keeps_it(monkeypatch, tmp_path):
    from types import SimpleNamespace

    from amadeus.web import rig as webrig

    monkeypatch.setattr(store, "sets", store._Kind(tmp_path / "sets", tmp_path / "active-set", "set"))
    monkeypatch.setattr(store, "rigs", store._Kind(tmp_path / "rigs", tmp_path / "active-rig", "rig"))
    monkeypatch.setattr(webrig, "event", lambda *a: None)
    set_doc, rig_doc = store.split(_raw(), "gear", {})
    store.sets.save("gear", set_doc)
    store.rigs.save("venue", rig_doc)
    show = store.Selection(rig="venue", set="gear")

    def req(body=None):
        return SimpleNamespace(show=show, body=lambda: dict(body or {}), query={}, client="test")

    got = webrig.get_main(req())
    assert got["current"] == "" and got["choices"] and got["choices"][0]["kind"] == "model"
    pick = got["choices"][0]["id"]
    assert webrig.set_main(req({"choice": pick}))["current"] == pick
    stale = show.load()
    stale.pop("main_character", None)  # an editor's older copy
    assert webrig.save_rig(req(stale))["saved"]
    assert webrig.get_main(req())["current"] == pick
    assert webrig.set_main(req({"choice": ""}))["current"] == ""
    assert "main_character" not in store.rigs.load("venue")


def test_of_several_stars_from_before_the_picker_shows_one_it_can_offer():
    raw = _raw()
    rig = load_rig_dict(raw)
    heads = next(g["name"] for g in gs.light_groups(rig) if g["heads"])
    raw["groups"] = {heads: {"lead": True}, "!" + heads: {"lead": True}}  # the other sorts first, names no heads
    rig = load_rig_dict(raw)
    cur = gs.current_choice(rig)
    assert cur == f"group:{heads}"
    assert cur in {c["id"] for c in gs.choices(rig)}


def test_every_group_says_how_it_was_formed():
    """The rig editor's group table: automatic or by hand, and why, for every group on every test rig."""
    for path in sorted(SETS.glob("*.json")):
        for g in gs.light_groups(load_rig_dict(json.loads(path.read_text()))):
            assert g["how"], (path.stem, g["name"])
            assert g["auto"] == (g["how"] != "Grouped by hand"), (path.stem, g["name"])


def test_heads_grouped_by_hand_show_as_a_hand_group_and_the_rest_stay_automatic():
    raw = _raw()
    rig = load_rig_dict(raw)
    first = gs.light_groups(rig)[0]
    picked = first["ids"][:2]
    for f in raw["fixtures"]:
        if f["id"] in picked:
            f["group"] = "my pair"
    groups = {g["name"]: g for g in gs.light_groups(load_rig_dict(raw))}
    assert groups["my pair"]["ids"] == picked and not groups["my pair"]["auto"]
    assert groups["my pair"]["how"] == "Grouped by hand"
    assert all(g["auto"] for n, g in groups.items() if n != "my pair" and not set(g["ids"]) & set(picked))


def test_the_editor_reads_the_groups_of_an_unsaved_layout():
    from amadeus.web.rig import layout_groups

    class Req:
        def __init__(self, body):
            self._body = body

        def body(self):
            return self._body

    raw = _raw()
    out = layout_groups(Req({"rig": raw}))
    assert out["groups"] and out["groups"] == gs.light_groups(load_rig_dict(raw))
    assert layout_groups(Req({}))["groups"] == []
