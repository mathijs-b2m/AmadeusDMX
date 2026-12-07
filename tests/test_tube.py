"""LED tubes (Chauvet Freedom Stick, Astera Titan): standing, they stand upright with their cells stacked from the
base; hung, they lie along the truss like a batten. The apps are told to draw them as a glowing stick."""

import pytest

from amadeus.library import catalog
from amadeus.library import fixtures as fxlib
from amadeus.rig import geometry
from amadeus.show.feed import element_info

STICK = "qlc:Chauvet/Chauvet-Freedom-Stick.qxf"  # 16 RGB pixels, 1.55 m long on the file's second axis


@pytest.fixture(autouse=True)
def _stick_in_library(monkeypatch):
    stick, real = catalog.definition(STICK), fxlib.get
    monkeypatch.setattr(fxlib, "get", lambda key: stick if key == STICK else real(key))


def _fx(**kw):
    return {"id": "t1", "fixture": STICK, "mode": "50ch", "universe": 1, "address": 1, "x": 0.25, "y_m": 1.0,
            "z_m": 0.0, "mount": "floor", **kw}  # fmt: skip


def _rig(fx):
    return {"fixtures": [fx], "stage": {"width_m": 8.0}, "elements": fxlib.expand(fx, 8.0)}


def test_tubes_are_known_by_name_and_shape():
    assert fxlib.tube(fxlib.get(STICK)) and fxlib.get(STICK)["kind"] == "par_bar"
    assert fxlib.tube({"kind": "par_bar", "model": "Pixel Line", "physical": {"size_mm": [1000, 40, 45]}})
    assert not fxlib.tube({"kind": "par_bar", "model": "COLORband", "physical": {"size_mm": [1000, 150, 80]}})
    assert not fxlib.tube({"kind": "moving_head", "model": "Titan"})
    assert not fxlib.tube({"kind": "par", "model": "LED Par 56"})


def test_a_tube_is_as_long_as_its_longest_side():
    assert fxlib.bar_length_m(_fx(), fxlib.get(STICK)) == 1.55


def test_a_standing_tube_stacks_its_cells_upwards_from_its_base():
    fx = _fx()
    rig = _rig(fx)
    els = rig["elements"]
    assert len(els) == 16 and all(e["upright"] and e["x"] == 0.25 for e in els)
    zs = [geometry.position(rig, e, fx)[2] for e in els]
    assert zs == sorted(zs) and 0 < zs[0] < 0.1 and 1.45 < zs[-1] < 1.55
    assert {geometry.position(rig, e, fx)[:2] for e in els} == {(2.0, 1.0)}
    info = element_info(rig, els[0])
    assert info["body"] == "tube" and info["upright"] and info["cells"] == 16


def test_a_hung_tube_lies_along_its_truss():
    fx = _fx(mount="hang", z_m=4.0)
    rig = _rig(fx)
    els = rig["elements"]
    assert not any(e.get("upright") for e in els)
    assert len({e["x"] for e in els}) == 16
    assert {geometry.position(rig, e, fx)[2] for e in els} == {4.0}
    assert "upright" not in element_info(rig, els[0])
