"""What lies over a gobo (State.layer): an animation wheel, a second gobo wheel scrolling, read from any fixture's
channel words (library/qlc.py), played by Ambience and calm parts (engine/ambience.py, engine/looks.py) and drawn
(engine/realism.py)."""

import json
import xml.etree.ElementTree as ET

import numpy as np
import pytest

from amadeus.engine.realism import Realism
from amadeus.engine.state import State
from amadeus.library import fixtures as fxlib
from amadeus.library import qlc

MAC700 = "Martin/Martin-MAC-700-Profile.qxf"
MODE = "16-bitExtendedMode"
Q = qlc.NS["q"]


def channel(name: str, caps: list[tuple[int, int, str]], preset: str = "") -> ET.Element:
    ch = ET.Element(f"{{{Q}}}Channel", Name=name, **({"Preset": preset} if preset else {}))
    for lo, hi, words in caps:
        ET.SubElement(ch, f"{{{Q}}}Capability", Min=str(lo), Max=str(hi)).text = words
    return ch


@pytest.fixture(scope="module")
def mac700():
    return qlc.convert(MAC700)


def with_fixture(monkeypatch, defn):
    defn = {**defn, "key": "test/mac700"}
    old = fxlib.get
    monkeypatch.setattr(fxlib, "get", lambda k: defn if k == "test/mac700" else old(k))
    return {"id": "m", "fixture": "test/mac700", "mode": MODE, "address": 1, "x": 0.5}, defn


def test_the_mac_700s_animation_wheel_comes_from_its_manual_words(mac700):
    """QLC+ calls the MAC 700's channels 12 and 13 "Gobo animation wheel control 1/2" without saying what they do:
    the manual's words (MANUAL_WORDS) make them the wheel's place in the beam and its rotation."""
    attrs = [c["attr"] for c in mac700["modes"][MODE]]
    assert "anim" in attrs and "anim_rot" in attrs
    anim = mac700["beam_fx"]["animation"]
    assert anim["anim"] == [34, 44, 184]  # horizontal and vertical continuous, angled continuous
    assert anim["anim_rot"] == {"reverse": [3, 127], "range": [252, 128]}
    assert next(c for c in mac700["modes"][MODE] if c["attr"] == "anim")["default"] == 0  # out of the beam at rest


def test_the_second_gobo_wheel_scrolls(mac700):
    """The static wheel's continuous rotation (the whole wheel turning) is its scroll: slow to fast either way."""
    assert mac700["beam_fx"]["gobo2_scroll"] == {"gobo2": {"range": [221, 203], "reverse": [222, 240]}}


def test_an_animation_wheel_is_read_from_channel_words():
    rot = qlc._classify(channel("Animation wheel rotation", [(0, 9, "Stop"), (10, 127, "CW slow-fast"),
                                                              (128, 255, "CCW slow-fast")]))  # fmt: skip
    assert rot["attr"] == "anim_rot" and rot["default"] == 0
    inn = qlc._classify(channel("Animation wheel", [(0, 15, "Out"), (16, 127, "Indexed"), (128, 255, "Continuous")]))
    assert inn["attr"] == "anim" and inn["default"] == 0
    assert inn["_in"] == [191]  # the turning one first: that one moves


def test_an_effect_wheel_is_no_animation_wheel():
    """Cheap fixtures call their prism, frost or macros an "effect wheel": never an animation wheel."""
    ch = qlc._classify(channel("Effect wheel", [(0, 15, "Open"), (16, 127, "Prism"), (128, 255, "Frost")]))
    assert ch["attr"] != "anim"
    for name in ("Animation macro", "Animation speed fine", "Laser animation"):
        assert qlc._classify(channel(name, [(0, 255, "Run")]))["attr"] not in ("anim", "anim_rot")


def test_a_saved_mac_700_gets_its_animation_wheel_and_scroll(monkeypatch, mac700):
    """A fixture saved before converter 15 held channels 12 and 13: the catalogue gives it the wheel."""
    old = json.loads(json.dumps(mac700))
    old["qlc"]["converter"] = 13
    old["beam_fx"].pop("animation")
    old["beam_fx"].pop("gobo2_scroll")
    for chans in old["modes"].values():
        for c in chans:
            if c["attr"] in ("anim", "anim_rot"):
                c.clear()
                c.update({"attr": "gobo_wheel", "default": 0})
    monkeypatch.setattr(fxlib.shadow, "get", lambda key: mac700)
    fxlib._textures_from_catalogue(old)
    assert old["beam_fx"]["animation"] == mac700["beam_fx"]["animation"]
    assert old["beam_fx"]["gobo2_scroll"] == mac700["beam_fx"]["gobo2_scroll"]
    for mode, chans in old["modes"].items():
        assert [c["attr"] for c in chans] == [c["attr"] for c in mac700["modes"][mode]]


def test_a_mode_mapped_by_hand_keeps_its_channels(monkeypatch, mac700):
    old = json.loads(json.dumps(mac700))
    old["qlc"]["converter"] = 13
    old["beam_fx"].pop("animation")
    old["mapped"] = {"modes": list(old["modes"])}
    for chans in old["modes"].values():
        for c in chans:
            if c["attr"] in ("anim", "anim_rot"):
                c.clear()
                c.update({"attr": "gobo_wheel", "default": 0})
    monkeypatch.setattr(fxlib.shadow, "get", lambda key: mac700)
    fxlib._textures_from_catalogue(old)
    assert "animation" not in old["beam_fx"]
    assert all(c["attr"] not in ("anim", "anim_rot") for chans in old["modes"].values() for c in chans)


def test_what_a_mac_700_can_lay_over_its_gobo(mac700):
    chans = fxlib.channels(mac700, MODE)
    assert fxlib.textures(mac700, chans) >= {"animation", "gobo2", "gobo2_scroll", "prism"}
    plain = {
        **mac700,
        "beam_fx": {k: v for k, v in mac700["beam_fx"].items() if k not in ("animation", "gobo2_scroll")},
    }
    assert not fxlib.textures(plain, chans) & {"animation", "gobo2_scroll"}


def test_the_animation_wheel_turns_at_the_layers_speed(monkeypatch, mac700):
    fixture, defn = with_fixture(monkeypatch, mac700)
    attrs = [c["attr"] for c in fxlib.channels(defn, MODE)]

    def dmx(**kw):
        buf = bytearray(512)
        fxlib.patch(buf, fixture, {"m": State(dimmer=1.0, fx="gobo", gobo=2, iris=1.0, **kw)})
        return buf

    still = dmx()
    assert still[attrs.index("anim")] == 0 and still[attrs.index("anim_rot")] == 0  # no layer: the wheel stays out
    slow, fast = dmx(layer="animation", layer_speed=0.05), dmx(layer="animation", layer_speed=0.6)
    assert slow[attrs.index("anim")] in (34, 44, 184)
    rot = mac700["beam_fx"]["animation"]["anim_rot"]
    for buf in (slow, fast):  # turning, one way or the other
        v = buf[attrs.index("anim_rot")]
        assert min(rot["range"]) <= v <= max(rot["range"]) or min(rot["reverse"]) <= v <= max(rot["reverse"])
    assert slow[attrs.index("anim_rot")] != fast[attrs.index("anim_rot")]
    scroll = dmx(layer="gobo2_scroll", layer_speed=0.0)
    assert 203 <= scroll[attrs.index("gobo2")] <= 240  # the static wheel turning as a whole
    assert scroll[attrs.index("anim")] == 0


def test_the_visualiser_hears_of_the_layers(monkeypatch, mac700):
    """realism.beams: the gobo list carries the second wheel, its scroll and the animation wheel."""
    fixture, defn = with_fixture(monkeypatch, mac700)
    rig = {"fixtures": [{**fixture, "kind": "head", "pos": [0, 0, 4]}],
           "elements": [{"id": "m", "kind": "head", "fixture": "m"}]}  # fmt: skip
    real = Realism(rig)
    g = real.beams({"m": State(dimmer=1.0, fx="gobo", gobo=1, layer="animation+gobo2", layer_speed=0.2)}, 0.1)
    gobo = g["m"][1]
    assert len(gobo) == 10 and gobo[6] != -1 and gobo[8] == 1 and gobo[9] != 0
    plain = real.beams({"m": State(dimmer=1.0, fx="gobo", gobo=1)}, 0.1)["m"][1]
    assert plain[6:] == [-1, 0.0, 0, 0.0]


def test_a_build_up_turns_the_animation_wheel_ever_faster(tmp_path):
    """The normal show (looks.py): a gobo in a build-up gets the animation wheel in front, faster as it builds; calm
    parts lay one of the head's textures over the gobo."""
    from pathlib import Path

    from amadeus.engine import Engine, motion
    from amadeus.rig.loader import load_rig
    from tests.synthetic import synthetic_analysis
    from tests.test_ambience import plan_for

    motion.TRAJ_CACHE = tmp_path
    rig = load_rig(Path(__file__).parent / "sets" / "concert60.json")
    a = synthetic_analysis()
    plan = plan_for(a, rig)
    for d in plan:  # (a gobo in every build-up, whatever the director chose)
        if d.section == "buildup":
            d.beam_fx = "gobo"
    eng = Engine(a, plan, rig)
    rich = [h["id"] for j, h in enumerate(eng.heads) if "animation" in eng.head_textures[j]]
    assert rich
    for d in (d for d in plan if d.section == "buildup"):
        speeds = []
        for t in np.linspace(d.start + 0.5, d.end - 0.5, 8):
            states = eng.render(float(t))[1]
            speeds += [states[h].layer_speed for h in rich if states[h].layer == "animation"]
        assert speeds and speeds[-1] > speeds[0]
