"""Linked fixtures (rig/links.py): one physical light in several sets."""

from types import SimpleNamespace

import pytest

from amadeus.library import fixtures as fxlib
from amadeus.rig import links, manage, store

SHARPY = {"fixture": "claypaky/sharpy", "mode": "Vector"}


@pytest.fixture
def config(tmp_path, monkeypatch):
    """An empty config folder (and no examples) for the store."""
    monkeypatch.setattr(store, "SETS_DIR", tmp_path / "sets")
    monkeypatch.setattr(store, "RIGS_DIR", tmp_path / "rigs")
    monkeypatch.setattr(store, "ACTIVE_SET", tmp_path / "active-set")
    monkeypatch.setattr(store, "ACTIVE_RIG", tmp_path / "active-rig")
    monkeypatch.setattr(store, "LEGACY_RIG_FILE", tmp_path / "rig.json")
    monkeypatch.setattr(store, "EXAMPLES", tmp_path / "no-examples")
    monkeypatch.setattr(store, "sets", store._Kind(tmp_path / "sets", tmp_path / "active-set", "set"))
    monkeypatch.setattr(store, "rigs", store._Kind(tmp_path / "rigs", tmp_path / "active-rig", "rig"))
    monkeypatch.setattr(store._prepare, "done", False, raising=False)
    (tmp_path / "sets").mkdir()
    (tmp_path / "rigs").mkdir()
    return tmp_path


def fx(fid, address, universe=1, **kw):
    return {"id": fid, **SHARPY, "universe": universe, "address": address, **kw}


def make(name, *fixtures, dmx=None):
    doc = {"description": "", "artnet": {"ip": "127.0.0.1"}, "fixtures": list(fixtures)}
    if dmx:
        doc["dmx"] = dmx
    store.sets.save(name, doc, spread=False)


def get(set_name, fid):
    return next(f for f in store.sets.load(set_name)["fixtures"] if f["id"] == fid)


def spot(x):
    return {"x": x, "y_m": -1.0, "z_m": 4.0, "mount": "hang"}


@pytest.fixture
def two(config):
    """kit and big: beam1 is one light in both, beam2 only in kit, wash1 only in big."""
    make("kit", fx("beam1", 1, link="l-1"), fx("beam2", 41))
    make("big", fx("beam1", 1, link="l-1"), fx("wash1", 101))
    return config


def test_a_change_reaches_the_same_light_in_the_other_set(two):
    doc = store.sets.load("kit")
    doc["fixtures"][0].update(address=201, pan_invert=True)
    store.sets.save("kit", doc)
    assert get("big", "beam1")["address"] == 201 and get("big", "beam1")["pan_invert"] is True
    assert get("big", "wash1")["address"] == 101  # other lights untouched


def test_an_editors_old_copy_cant_undo_a_change_from_a_linked_set(two):
    import time

    stale, loaded = store.sets.load("big"), time.time_ns()  # an editor opened big …
    doc = store.sets.load("kit")
    doc["fixtures"][0]["address"] = 201
    store.sets.save("kit", doc)  # … kit moves beam1 …
    stale["fixtures"][1]["address"] = 121  # … and big's editor saves another change with its old copy
    store.sets.save("big", stale, loaded=loaded)
    assert get("big", "beam1")["address"] == 201  # the old copy didn't win
    assert get("kit", "beam1")["address"] == 201 and get("big", "wash1")["address"] == 121
    fresh, loaded = store.sets.load("big"), time.time_ns()  # loaded after the change: a change of its own
    fresh["fixtures"][0]["address"] = 1
    store.sets.save("big", fresh, loaded=loaded)
    assert get("kit", "beam1")["address"] == 1


def test_an_old_copy_doesnt_move_a_linked_light_back_on_the_rig(two):
    import time

    store.rigs.save("club", {"placements": {"kit": {"beam1": spot(0.2)}, "big": {"beam1": spot(0.2)}}})
    big = store.Selection(rig="club", set="big")
    stale = big.load()
    stale[store.LOADED] = time.time_ns()
    kit = store.Selection(rig="club", set="kit")
    merged = kit.load()
    next(f for f in merged["fixtures"] if f["id"] == "beam1")["x"] = 0.6
    kit.save(merged)
    big.save(stale)
    places = store.rigs.load("club")["placements"]
    assert places["big"]["beam1"]["x"] == 0.6 and places["kit"]["beam1"]["x"] == 0.6


def test_a_save_that_drops_the_link_field_keeps_the_link(two):
    doc = store.sets.load("kit")
    doc["fixtures"][0].pop("link")
    doc["fixtures"][0]["address"] = 301
    store.sets.save("kit", doc)
    assert get("kit", "beam1")["link"] == "l-1"
    assert get("big", "beam1")["address"] == 301


def test_removing_a_field_spreads(two):
    doc = store.sets.load("kit")
    doc["fixtures"][0]["pan_invert"] = True
    store.sets.save("kit", doc)
    doc = store.sets.load("kit")
    doc["fixtures"][0].pop("pan_invert")
    store.sets.save("kit", doc)
    assert "pan_invert" not in get("big", "beam1")


def test_a_rename_goes_to_every_set_and_where_it_hangs(two):
    from amadeus.web import rig as api

    store.rigs.save("club", {"placements": {"kit": {"beam1": spot(0.2)}, "big": {"beam1": spot(0.2)}}})
    req = SimpleNamespace(body=lambda: {"set": "kit", "from": "beam1", "to": "left"}, client="test")
    assert api.rename_fixture(req) == {"ok": True}
    assert get("big", "left")["link"] == "l-1"
    places = store.rigs.load("club")["placements"]
    assert set(places["kit"]) == {"left"} and set(places["big"]) == {"left"}


def test_a_rename_that_clashes_in_another_set_is_refused_before_anything_changes(two):
    from amadeus.web import rig as api

    req = SimpleNamespace(body=lambda: {"set": "kit", "from": "beam1", "to": "wash1"}, client="test")
    out = api.rename_fixture(req)
    assert out[1] == 400 and "big already has a fixture called wash1" in out[0]["error"]
    assert get("kit", "beam1") and get("big", "beam1")


def test_overlaps_a_move_makes_in_the_other_set_are_reported(two):
    doc = store.sets.load("kit")
    doc["fixtures"][0]["address"] = 101  # onto wash1 in big; kit itself is fine
    store.sets.save("kit", doc)
    assert fxlib.overlaps(store.sets.load("kit")) == []
    warnings = links.overlaps_elsewhere("kit")
    assert len(warnings) == 1 and warnings[0].startswith("in big: ") and "wash1" in warnings[0]


def test_save_rig_answers_with_linked_sets_and_their_overlaps(two):
    from amadeus.web import rig as api

    doc = store.sets.load("kit")
    doc["fixtures"][0]["address"] = 101
    req = SimpleNamespace(body=lambda: doc, query={"set": "kit", "setonly": "1"}, client="test")
    out = api.save_rig(req)
    assert out["saved"] and out["linked_sets"] == ["big"]
    assert any(w.startswith("in big:") for w in out["warnings"])


def test_where_a_linked_light_hangs_is_shared_on_the_same_rig(two):
    store.rigs.save("club", {"placements": {"kit": {"beam1": spot(0.2)}, "big": {"wash1": spot(0.8)}}})
    show = store.Selection(rig="club", set="kit")
    merged = show.load()
    beam = next(f for f in merged["fixtures"] if f["id"] == "beam1")
    beam["x"] = 0.4
    show.save(merged)
    places = store.rigs.load("club")["placements"]
    assert places["big"]["beam1"]["x"] == 0.4 and places["big"]["wash1"]["x"] == 0.8
    other = store.Selection(rig="club", set="big").load()
    assert not next(f for f in other["fixtures"] if f["id"] == "beam1").get(store.UNPLACED)


def test_a_light_taken_down_is_taken_down_for_the_other_set_too(two):
    store.rigs.save("club", {"placements": {"kit": {"beam1": spot(0.2)}, "big": {"beam1": spot(0.2)}}})
    show = store.Selection(rig="club", set="kit")
    merged = show.load()
    beam = next(f for f in merged["fixtures"] if f["id"] == "beam1")
    for k in store.PLACEMENT_KEYS:
        beam.pop(k, None)
    beam.update(beam.get(store.UNPLACED) or {})
    beam[store.UNPLACED] = {k: beam[k] for k in ("x", "y_m", "z_m", "mount") if k in beam}
    show.save(merged)
    assert "beam1" not in store.rigs.load("club").get("placements", {}).get("big", {})


def test_a_set_not_on_the_rig_is_not_put_there(two):
    store.rigs.save("club", {"placements": {"kit": {"beam1": spot(0.2)}}})
    show = store.Selection(rig="club", set="kit")
    merged = show.load()
    next(f for f in merged["fixtures"] if f["id"] == "beam1")["x"] = 0.5
    show.save(merged)
    assert "big" not in store.rigs.load("club")["placements"]


def test_unlink_makes_it_a_light_of_its_own(two):
    assert links.unlink("kit", "beam1")
    assert "link" not in get("kit", "beam1") and "link" not in get("big", "beam1")  # a lone link is tidied
    doc = store.sets.load("kit")
    doc["fixtures"][0]["address"] = 201
    store.sets.save("kit", doc)
    assert get("big", "beam1")["address"] == 1


def test_linked_with_lists_the_other_sets(two):
    assert links.linked_with("kit") == {"beam1": [{"set": "big", "id": "beam1"}]}
    assert links.linked_sets("big") == ["kit"]
    assert [s["linked"] for s in store.set_info()] == [1, 1]


def test_copy_in_brings_the_same_lights_or_copies(two):
    out = links.copy_in("big", "kit", ["beam2"], linked=True)
    assert out["added"] == ["beam2"] and get("kit", "beam2")["link"] == get("big", "beam2")["link"]
    again = links.copy_in("big", "kit", ["beam1"], linked=True)
    assert again["added"] == [] and "already" in again["skipped"][0]
    copy = links.copy_in("big", "kit", ["beam1"], linked=False)
    assert copy["added"] == ["beam1-2"] and "link" not in get("big", "beam1-2")


def test_a_linked_copy_of_a_set_is_the_same_lights(two):
    manage.new_set("kit2", copy_of="kit", linked=True)
    doc = store.sets.load("kit2")
    doc["fixtures"][1]["address"] = 401
    store.sets.save("kit2", doc)
    assert get("kit", "beam2")["address"] == 401
    manage.new_set("kit3", copy_of="kit")
    assert all("link" not in f for f in store.sets.load("kit3")["fixtures"])


def test_duplicates_finds_lights_copied_by_hand_and_join_links_them(config):
    make("kit", fx("afh1", 1), fx("beam1", 41))
    make("chegit", fx("afh1", 100), fx("other", 200))
    dups = links.duplicates()
    assert [d["id"] for d in dups] == ["afh1"] and dups[0]["differs"] == ["address"]
    store.rigs.save("club", {"placements": {"kit": {"afh1": spot(0.1)}}})
    out = links.join("afh1", ["kit", "chegit"], truth="kit")
    assert sorted(out["sets"]) == ["chegit", "kit"]
    assert get("chegit", "afh1")["address"] == 1 and get("chegit", "afh1")["link"] == get("kit", "afh1")["link"]
    assert links.duplicates() == []


def test_join_links_several_at_once_and_writes_nothing_when_one_clashes(config):
    make("a", fx("beam1", 1), fx("beam2", 41))
    make("b", fx("beam1", 11), fx("beam2", 51))
    out = links.join(["beam1", "beam2"], ["a", "b"], truth="a")
    assert out["sets"] == ["a", "b"] and get("b", "beam2")["address"] == 41
    make("c", fx("beam3", 61, link="l-9"))
    make("d", fx("beam3", 61), fx("y", 1, link="l-9"))  # d's y is c's beam3 already: d would hold it twice
    before = [store.sets.load("c"), store.sets.load("d")]
    with pytest.raises(links.LinkError):
        links.join("beam3", ["c", "d"], truth="c")
    assert [store.sets.load("c"), store.sets.load("d")] == before


def test_duplicates_leave_the_shipped_examples_out(config):
    (config / "no-examples" / "sets").mkdir(parents=True)
    (config / "no-examples" / "sets" / "showcase.json").write_text("{}")
    make("showcase", fx("beam1", 1))
    make("playground", fx("beam1", 1))
    make("mine", fx("beam1", 1))
    assert [m["set"] for m in links.duplicates()[0]["members"]] == ["mine", "playground"]


def test_combine_makes_one_set_of_the_same_lights_hung_where_they_were(config):
    make("kit", fx("beam1", 1), fx("beam2", 41), dmx={"1": {"device": "node", "output": 1}})
    make("macs", fx("beam1", 1), fx("beam2", 300), fx("mac1", 41), dmx={"2": {"device": "node", "output": 2}})
    store.rigs.save("studio", {"placements": {"kit": {"beam1": spot(0.2), "beam2": spot(0.3)},
                                              "macs": {"mac1": spot(0.7)}}})  # fmt: skip
    plan = links.combine_plan("kit", ["macs"])
    assert plan["same"] == ["beam1", "beam2"]
    mac = next(r for r in plan["fixtures"] if r["id"] == "mac1")
    assert mac["clash_with"] == "beam2" and mac["suggest"]  # mac1 at 41 runs into kit's beam2
    out = links.combine("all", "kit", ["macs"], moves={"macs/mac1": mac["suggest"]})
    doc = store.sets.load("all")
    assert sorted(f["id"] for f in doc["fixtures"]) == ["beam1", "beam2", "mac1"]
    assert fxlib.overlaps(doc) == []
    assert set(doc["dmx"]) == {"1", "2"}
    assert get("macs", "beam2")["address"] == 41  # joined: the base set's address is the light's
    assert get("macs", "mac1")["address"] == mac["suggest"]["address"]  # the light moved in its own set too
    assert all(f.get("link") for f in doc["fixtures"])
    assert out["rigs"] == ["studio"]
    assert set(store.rigs.load("studio")["placements"]["all"]) == {"beam1", "beam2", "mac1"}
    store.sets.save("all", {**doc, "fixtures": [{**f, "pan_invert": True} for f in doc["fixtures"]]})
    assert get("kit", "beam1")["pan_invert"] and get("macs", "mac1")["pan_invert"]


def test_combine_brings_a_different_light_with_a_taken_name_in_renamed(config):
    make("kit", fx("beam1", 1))
    aura = next(iter(fxlib.get("martin/mac-aura")["modes"]))
    make("other", {"id": "beam1", "fixture": "martin/mac-aura", "mode": aura, "universe": 2, "address": 1})
    plan = links.combine_plan("kit", ["other"])
    assert plan["same"] == [] and plan["fixtures"][1]["new_id"] == "beam1-2"
    links.combine("both", "kit", ["other"])
    assert sorted(f["id"] for f in store.sets.load("both")["fixtures"]) == ["beam1", "beam1-2"]
    assert "link" not in get("both", "beam1-2")


def test_mcp_undo_puts_back_every_set_a_change_spread_to(two, monkeypatch, tmp_path):
    from amadeus import mcp

    monkeypatch.setattr(mcp, "UNDO_DIR", tmp_path / "undo")
    show = store.Selection(rig="club", set="kit")
    store.rigs.save("club", {})
    merged = show.load()
    next(f for f in merged["fixtures"] if f["id"] == "beam1")["address"] = 301
    out = mcp.save_show({"set": "kit", "rig": "club", "show": merged})
    assert out["saved"] and out["linked_sets"] == ["big"]
    assert get("big", "beam1")["address"] == 301
    mcp.undo_last_change({})
    assert get("big", "beam1")["address"] == 1 and get("kit", "beam1")["address"] == 1
