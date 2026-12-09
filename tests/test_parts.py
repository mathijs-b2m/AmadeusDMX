"""Fixtures made of several lights (a GigBAR: pars, derbies, a laser, a strobe, moving heads on one address): read from
the library's channel names, nothing programmed per model, and played as the lights they are."""

import json

import pytest

from amadeus.engine.state import State
from amadeus.library import fixtures as fxlib
from amadeus.library import parts, shadow
from amadeus.rig.loader import load_rig_dict

GIGBAR_MOVE = "qlc:Chauvet/Chauvet-GigBAR-Move.qxf"


@pytest.fixture
def gigbar(monkeypatch):
    """A GigBAR Move from the catalogue in the library, as `chauvet/gigbar-move`."""
    d = shadow.get(GIGBAR_MOVE)
    d["key"] = "chauvet/gigbar-move"
    lib = {**fxlib.library(), d["key"]: d}
    monkeypatch.setattr(fxlib, "library", lambda: lib)
    fxlib._PARTS.clear()
    return d


def _rig(mode: str, **extra) -> dict:
    fx = {"id": "gig", "fixture": "chauvet/gigbar-move", "mode": mode, "universe": 1, "address": 11, "x": 0.5}
    return {"stage": {"width_m": 8}, "fixtures": [{**fx, "mount": "stand", **extra}]}


def _frame(rig: dict, look) -> bytearray:
    buf = bytearray(512)
    for f in rig["fixtures"]:
        fxlib.patch(buf, f, {e["id"]: look(e) for e in rig["elements"]})
    return buf


def test_names_say_whose_channel_it_is():
    assert parts.label("Par 1 Red") == (("par",), "1", "")
    assert parts.label("Derby 2 Strobe") == (("derby",), "2", "")  # (the strobe is what it does)
    assert parts.label("Right Par: Control") == (("par",), "", "right")
    assert parts.label("Pars / Derby Red") == (("par", "derby"), "", "")
    assert parts.label("White / UV Strobe Speed") == (("strobe",), "", "")
    assert parts.label("Mover 1 Pan") == (("mover",), "1", "")
    assert parts.label("Red 1") is None and parts.label("Auto Program Speed") is None


def test_the_gigbar_move_splits_into_its_lights():
    d = shadow.get(GIGBAR_MOVE)
    found = {p["name"]: p["kind"] for p in d["parts"]["35-ch"]}
    assert found == {"Par 1": "par", "Par 2": "par", "Derby 1": "effect", "Derby 2": "effect", "Laser": "laser",
                     "Strobe": "strobe", "Mover 1": "moving_head", "Mover 2": "moving_head"}  # fmt: skip
    assert "parts" not in d or "3-ch" not in d["parts"]  # (its auto mode: one fixture, as before)


def test_bars_of_like_cells_stay_one_fixture():
    """A pixel bar ("Red 1".."Red 8") or a par bar of pars only keeps its cells, as before."""
    for key in ("qlc:Varytec/Varytec-Gigabar-II.qxf", "qlc:Equinox/Equinox-Gigabar.qxf"):
        assert "parts" not in shadow.get(key), key


def test_every_part_patches_only_its_own_channels():
    """Across the catalogue: every channel of a split mode belongs to exactly one light; each light writes only its
    own channels, and a laser only its off values, whatever the show asks."""
    seen = 0
    for source in ("qlc", "ofl"):
        for key, entry in shadow.load(source)["fixtures"].items():
            d = {**entry["defn"], "key": key}
            for mode, found in d.get("parts", {}).items():
                n = len(d["modes"][mode])
                owned = sorted(o for p in found for o in p["channels"])
                assert owned == list(range(n)), (key, mode)
                for p in found:
                    pd = parts.definition(d, mode, parts.slug(p["name"]))
                    fx = {"id": "p", "fixture": pd["key"], "mode": mode, "universe": 1, "address": 1, "x": 0.5}
                    fxlib._PLANS.clear()
                    orig = fxlib.get
                    try:
                        fxlib.get = lambda k, pd=pd: pd  # noqa: B023
                        buf = bytearray([77]) * 512
                        s = State(dimmer=1.0, r=1.0, g=0.2, b=0.1, white=0.5, pan=0.3, tilt=0.7)
                        fxlib.patch(buf, fx, {e["id"]: s for e in fxlib.expand(fx)})
                    finally:
                        fxlib.get = orig
                    others = [o for o in range(n) if o not in p["channels"]]
                    assert all(buf[o] == 77 for o in others), (key, mode, p["name"])
                    if p["kind"] == "laser":
                        held = dict(p["hold"])
                        assert all(buf[o] == held[o] for o in p["channels"]), (key, mode)
                    seen += 1
    assert seen > 100


def test_the_show_plays_each_light_as_what_it_is(gigbar):
    rig = load_rig_dict(_rig("35-ch"))
    kinds = {e["id"]: e["kind"] for e in rig["elements"]}
    assert kinds == {
        **{"gig/par-1": "par", "gig/par-2": "par", "gig/derby-1": "par", "gig/derby-2": "par"},
        **{"gig/laser": "inert", "gig/strobe": "strobe", "gig/mover-1": "head", "gig/mover-2": "head"},
    }
    assert all(e["part_of"] == "gig" for e in rig["elements"])
    assert all(f["address"] == 11 for f in rig["fixtures"])  # one address, shared
    assert not fxlib.overlaps(rig)  # (its own lights don't overlap each other)
    xs = {e["id"]: e["x"] for e in rig["elements"]}
    assert xs["gig/par-1"] < 0.5 < xs["gig/par-2"] and xs["gig/mover-1"] < xs["gig/mover-2"]
    assert fxlib.effect_light(fxlib.get(rig["fixtures"][2]["fixture"]))  # a derby: drawn as an effect light
    fam = {f["id"]: fxlib.family(f) for f in rig["fixtures"]}
    assert fam["gig/par-1"] == fam["gig/par-2"] != fam["gig/derby-1"] == fam["gig/derby-2"]  # like lights pair

    names = [c["attr"] for c in gigbar["modes"]["35-ch"]]
    base = 10
    lit = _frame(rig, lambda e: State(dimmer=1.0, r=1.0, pan=0.5, tilt=0.5))
    dark = _frame(rig, lambda e: State(dimmer=0.0, r=1.0))
    assert lit[base + 0] == 255 and lit[base + 4] == 127  # par 1: red, its shutter's dimmer full (0..127)
    assert dark[base + 4] == 0
    assert 25 <= lit[base + 10] <= 49  # derby 1: its red macro
    assert dark[base + 10] <= 24  # … and blackout when dark (it has no dimmer)
    assert 5 <= lit[base + 12] <= 127  # turning slowly, clockwise
    assert lit[base + 16 : base + 19] == bytes(3)  # the laser: off
    assert names[21] == "dimmer" and lit[base + 21] == 0  # the UV strobe's dimmer: dark
    assert lit[base + 23] == 127 and lit[base + 25] == 255  # mover 1: pan, its dimmer


def test_tools_on_the_set_fixture_keep_it_whole(gigbar):
    """The light test, Identify and the calibrations name the set's fixture: it stays one."""
    rig = load_rig_dict(_rig("35-ch"), parts=False)
    assert [f["id"] for f in rig["fixtures"]] == ["gig"]


def test_a_gigbar_added_before_gets_its_parts(monkeypatch):
    old = shadow.get(GIGBAR_MOVE)
    old.pop("parts")
    old["qlc"]["converter"] = 13
    fxlib._parts_from_catalogue(old)
    assert [p["name"] for p in old["parts"]["35-ch"]][:2] == ["Par 1", "Par 2"]
    mapped = shadow.get(GIGBAR_MOVE)
    mapped.pop("parts")
    mapped["qlc"]["converter"] = 13
    mapped["mapped"] = {"modes": ["35-ch"]}
    fxlib._parts_from_catalogue(mapped)
    assert "35-ch" not in mapped.get("parts", {})  # (a mode mapped by hand keeps its own channels)


def test_search_lists_a_gigbar_by_its_lights():
    """Adding fixtures: a GigBAR is an "fx bar" with what's on it, not a moving head (catalog._typed)."""
    from amadeus.library import catalog

    d = shadow.get("qlc:Chauvet/Chauvet-GigBAR-Move.qxf")
    assert parts.summary(d) == "2 pars, 2 derbies, strobe, laser, 2 moving heads"
    hits = [h for h in catalog.search("chauvet gigbar move", 5) if h["model"] == "GigBAR Move"]
    assert hits and hits[0]["type"] == "fx bar" and "derbies" in hits[0]["look"]


def _ddf(mode: str, functions: str, count: int, comment: str = "") -> str:
    return (
        f'<device dmxaddresscount="{count}"><information><ddf-library-id>1</ddf-library-id><model>FX Bar</model>'
        f"<vendor>Test</vendor><author>t</author><mode>{mode}</mode><comment>{comment}</comment></information>"
        f"<functions>{functions}</functions></device>"
    )


def test_ddf_sub_devices_join_into_one_bar():
    """The DDF library keeps some GigBARs as one file per light, added to the bar by hand ("8 channel (01 PAR 1-2)"):
    joined in order into the one mode they make, its lights the parts; the laser held at its off value."""
    from amadeus.library import ddf

    rgb = '<rgb><red dmxchannel="0"/><green dmxchannel="1"/><blue dmxchannel="2"/></rgb>'
    laser = (
        '<rawstep dmxchannel="0" name="Color"><step caption="off" mindmx="0" maxdmx="5"/>'
        '<step caption="red" mindmx="6" maxdmx="255"/></rawstep>'
    )
    files = [
        _ddf("8 channel (01 PAR 1-2)", rgb, 3),
        _ddf("8 channel (02 DERBY 1)", '<rgb><red dmxchannel="0"/></rgb>', 1),
        _ddf("8 channel (03 Laser 1)", laser, 1),
    ]
    d = ddf.convert(files)
    assert list(d["modes"]) == ["8ch"] and len(d["ddf"]["joined_from"]) == 3
    found = {p["name"]: p for p in d["parts"]["8ch"]}
    assert set(found) == {"Par 1", "Par 2", "Derby", "Laser"}
    assert found["Par 2"]["channels"] == [3, 4, 5] and found["Laser"]["hold"] == [[7, 0]]
    assert d["modes"]["8ch"][7]["default"] == 0  # (whole: the laser stays off too)


def test_ddf_like_sub_devices_are_cells_and_old_modes_move():
    """'insert this first 4x' + 'insert this last': a bar of four like pars (cells); a set made with one of the
    old sub-device modes plays the joined mode."""
    from amadeus.library import ddf

    rgb = '<rgb><red dmxchannel="0"/><green dmxchannel="1"/><blue dmxchannel="2"/></rgb>'
    files = [_ddf("13 Channel Mode (insert this first 4x)", rgb, 3, "Als erstes 4x einfügen"),
             _ddf("13 Channel Mode (insert this last)", '<dimmer dmxchannel="0"/>', 1)]  # fmt: skip
    d = ddf.convert(files)
    chans = d["modes"]["13ch"]
    assert d["kind"] == "par_bar" and "parts" not in d
    assert [c.get("head") for c in chans[:12:3]] == [1, 2, 3, 4] and chans[12]["attr"] == "dimmer"
    d["key"] = "test/fx-bar"
    assert fxlib.joined_mode(d, d["ddf"]["joined_from"][0]) == "13ch"
    assert fxlib.joined_mode(d, "nonsense") == "nonsense"


def test_shipped_ddf_gigbar_plays_as_its_lights():
    d = shadow.get("ddf:chauvet/gigbar-move-ils")
    kinds = sorted(p["kind"] for p in d["parts"]["52ch"])
    assert kinds.count("par") == 2 and kinds.count("effect") == 2 and kinds.count("moving_head") == 2
    laser = next(p for p in d["parts"]["52ch"] if p["kind"] == "laser")
    assert all(v == 0 for _, v in laser["hold"])


def test_a_ddf_gigbar_added_before_is_joined():
    """A DDF GigBAR in your library from before: one mode per light then; the catalogue's joined mode and parts now."""
    fresh = shadow.get("ddf:chauvet/gigbar-move-ils")
    old = {**fresh, "modes": {m: [] for m in fresh["ddf"]["joined_from"]}, "ddf": {**fresh["ddf"], "converter": 3}}
    old.pop("parts")
    old["ddf"].pop("joined_from")
    fxlib._parts_from_catalogue(old)
    assert list(old["modes"]) == ["52ch"] and "52ch" in old["parts"]


def test_a_joined_ddf_gigbar_is_written_back(tmp_path, monkeypatch):
    """The apps draw the rig from the fixture files: the joined bar goes into yours, or they'd show one moving head."""
    fresh = shadow.get("ddf:chauvet/gigbar-move-ils")
    old = {**fresh, "modes": {m: [] for m in fresh["ddf"]["joined_from"]}, "ddf": {**fresh["ddf"], "converter": 3}}
    old.pop("parts")
    old["ddf"].pop("joined_from")
    old["note"] = "mine"
    (tmp_path / "lib").mkdir()
    (tmp_path / "mine" / "chauvet").mkdir(parents=True)
    path = tmp_path / "mine" / "chauvet" / "gigbar-move-ils.json"
    path.write_text(json.dumps(old))
    monkeypatch.setattr(fxlib, "LIB_DIR", tmp_path / "lib")
    monkeypatch.setattr(fxlib, "USER_DIR", tmp_path / "mine")
    fxlib.library.cache_clear()
    try:
        fxlib.library()
    finally:
        fxlib.library.cache_clear()
    saved = json.loads(path.read_text())
    assert list(saved["modes"]) == ["52ch"] and "52ch" in saved["parts"] and saved["note"] == "mine"
    assert saved["ddf"]["converter"] == 4
