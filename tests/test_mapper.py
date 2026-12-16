"""The DMX mapper: a fixture the show can't play (only effect, macro or unnamed channels) gets its channels mapped
by hand and plays; mapping a fixture that already plays, without changing anything, leaves it as it was."""

import json
import shutil
import socket
from functools import cache
from pathlib import Path

import pytest

from amadeus.dmx import artnet
from amadeus.engine.state import State
from amadeus.library import fixtures as fxlib
from amadeus.library import mapper
from amadeus.web import rig as web_rig

ROOT = Path(__file__).resolve().parent.parent

EFFECT = {  # as a converter leaves an effect light it couldn't read: every channel held
    "manufacturer": "Test",
    "model": "Effect",
    "kind": "par",
    "physical": {"beam_deg": 25},
    "modes": {
        "5ch": [
            {"attr": "programs", "default": 0},
            {"attr": "red_1", "default": 0},
            {"attr": "green_1", "default": 0},
            {"attr": "blue_1", "default": 0},
            {"attr": "unknown", "default": 0},
        ]
    },
}


@pytest.fixture
def library(monkeypatch, tmp_path):
    shutil.copytree(ROOT / "fixtures", tmp_path, dirs_exist_ok=True)
    (tmp_path / "test").mkdir()
    (tmp_path / "test" / "effect.json").write_text(json.dumps(EFFECT), encoding="utf-8")
    monkeypatch.setattr(fxlib, "LIB_DIR", tmp_path)
    monkeypatch.setattr(fxlib, "USER_DIR", None)
    # a cache of its own: a thread an earlier test left loading the real library can't fill this one after the clear
    monkeypatch.setattr(fxlib, "library", cache(fxlib.library.__wrapped__))
    yield tmp_path


def _as_shown(key: str, mode: str) -> list[dict]:
    return [{"role": c["role"], "cell": c["cell"], "value": c["value"]} for c in mapper.describe(key, mode)["channels"]]


@pytest.mark.parametrize("key", ["beamz/fuze75b-beam", "ayra/compar-kit-2", "dts/katana", "laserworld/cs-1000rgb-mk3"])
def test_saving_what_it_shows_changes_nothing(library, key):
    defn = fxlib.get(key)
    mode = fxlib.default_mode(defn)
    before = json.loads(json.dumps(defn))
    problems = mapper.apply(key, mode, defn["kind"], _as_shown(key, mode))  # the kind as shown, a moving bar's too
    if defn["kind"] == "laser":
        assert problems and "Lasers" in problems[0]
        return
    assert problems == []
    after = fxlib.get(key)
    assert after["modes"] == before["modes"] and after["kind"] == before["kind"]
    assert after["mapped"]["modes"] == [mode]


def test_an_effect_light_plays_once_mapped(library):
    d = mapper.describe("test/effect", "5ch")
    assert not d["plays"] and [c["role"] for c in d["channels"]] == ["hold"] * 5
    chans = [
        {"role": "hold", "value": 0},  # programs off
        {"role": "red"},
        {"role": "green"},
        {"role": "blue"},
        {"role": "hold", "value": 200},
    ]
    assert mapper.apply("test/effect", "5ch", "par", chans) == []
    defn = fxlib.get("test/effect")
    assert mapper.plays(defn, "5ch") and defn["kind"] == "par"
    fx = {"id": "fx1", "fixture": "test/effect", "mode": "5ch", "universe": 1, "address": 1, "x": 0.5}
    buf = bytearray(512)
    fxlib.patch(buf, fx, {"fx1": State(dimmer=1.0, r=1.0, g=0.0, b=0.5)})
    assert list(buf[:5]) == [0, 255, 0, 128, 200]


def test_pan_and_tilt_make_a_moving_head_and_cells_a_bar(library):
    chans = [{"role": "pan"}, {"role": "tilt"}, {"role": "dimmer"}, {"role": "hold"}, {"role": "hold"}]
    assert mapper.apply("test/effect", "5ch", "par", chans) == []
    defn = fxlib.get("test/effect")
    assert defn["kind"] == "moving_head" and defn["physical"]["pan_deg"] == 540 and "motion" in defn
    chans = [{"role": "dimmer"}, {"role": "white", "cell": 1}, {"role": "white", "cell": 2}, {"role": "hold"}] + [
        {"role": "hold"}
    ]
    assert mapper.apply("test/effect", "5ch", "par", chans) == []
    defn = fxlib.get("test/effect")
    assert defn["kind"] == "par_bar" and "pan_deg" not in defn["physical"] and "motion" not in defn
    assert fxlib.heads(defn, "5ch") == [1, 2]


def test_problems_are_said_and_nothing_is_saved(library):
    before = fxlib.get("test/effect")["modes"]
    assert any("lights it" in p for p in mapper.apply("test/effect", "5ch", "par", [{"role": "hold"}] * 5))
    assert any("5 channels" in p for p in mapper.apply("test/effect", "5ch", "par", [{"role": "red"}]))
    assert any("DMX value" in p for p in mapper.apply("test/effect", "5ch", "par", [{"role": "red", "value": 300}] * 5))
    chans = [{"role": "pan"}, {"role": "red"}] + [{"role": "hold"}] * 3
    assert any("pan and tilt" in p for p in mapper.apply("test/effect", "5ch", "moving_head", chans))
    assert fxlib.get("test/effect")["modes"] == before


def test_the_mapper_sends_raw_values_to_try_a_channel(library, monkeypatch, tmp_path):
    monkeypatch.setattr(artnet, "HOLD_FILE", tmp_path / "dmx-hold")
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(("127.0.0.1", 0))
    sock.settimeout(1.0)
    rig = {
        "artnet": {"ip": "127.0.0.1", "port": sock.getsockname()[1], "fps": 40},
        "fixtures": [{"id": "fx1", "fixture": "test/effect", "mode": "5ch", "universe": 1, "address": 10, "x": 0.5}],
    }

    class Req:
        def __init__(self, body):
            self._body = body

        def body(self):
            return self._body

    try:
        r = web_rig.test_light(Req({"fixture": "fx1", "rig": rig, "on": True, "raw": [7, 0, 255, 0, 99]}))
        assert r["channels"] == [10, 14]
        pkt, _ = sock.recvfrom(1024)
        assert list(pkt[18 + 9 : 18 + 14]) == [7, 0, 255, 0, 99]
        bad = web_rig.test_light(Req({"fixture": "fx1", "rig": rig, "on": True, "raw": [300]}))
        assert isinstance(bad, tuple) and bad[1] == 400
    finally:
        web_rig.test_light(Req({"fixture": "fx1", "rig": rig, "on": False}))
        sock.close()


def test_the_library_names_and_ranges_come_along_when_at_hand():
    from amadeus.library import qlc

    if not (qlc.REPO_DIR / "resources" / "fixtures" / "beamZ" / "beamZ-BUV-463-LED-UV.qxf").exists():
        pytest.skip("the QLC+ library isn't downloaded")
    names = mapper.source_channels({"qlc": {"key": "beamZ/beamZ-BUV-463-LED-UV.qxf"}}, "Default")
    assert [n["name"] for n in names][:3] == ["Master dimmer", "Strobe", "Auto"]
    assert [51, 100, "Auto Program 1"] in names[2]["ranges"]


def test_tried_light_stays_under_the_brightness_limiter(library, tmp_path):
    from amadeus.dmx import limiter

    before = limiter.FILE
    limiter.use(tmp_path / "limiter.json")
    try:
        limiter.save(0.5)
        fx = {"id": "fx1", "fixture": "test/effect", "mode": "5ch", "universe": 1, "address": 1, "x": 0.5}
        buf = bytearray(512)
        fxlib.test_raw(buf, fx, [255, 255, 255, 40, 255], light={1, 2})
        assert list(buf[:5]) == [255, 128, 128, 40, 255]  # programs and unknowns as they are: they aren't light
    finally:
        limiter.use(before)


def test_a_ring_round_the_lens_wears_the_beams_colour_and_rests_with_the_head(library, monkeypatch):
    chans = [{"role": "pan"}, {"role": "tilt"}, {"role": "red"}, {"role": "green"}, {"role": "ring_color"}]
    ring = [
        {"name": "red", "from": 20, "to": 39, "rgb": [1, 0, 0]},
        {"name": "off", "from": 0, "to": 19, "rgb": [0, 0, 0]},  # added last, lowest on the channel
        {"name": "green", "from": 40, "to": 59, "rgb": [0, 1, 0]},
        {"name": "white", "from": 60, "to": 79, "rgb": [1, 1, 1]},
    ]
    assert mapper.apply("test/effect", "5ch", "par", chans, ring=ring) == []
    defn = fxlib.get("test/effect")
    assert [s["name"] for s in defn["ring_color"]["slots"]] == ["off", "red", "green", "white"]
    assert [s["name"] for s in mapper.describe("test/effect", "5ch")["ring"]] == ["off", "red", "green", "white"]

    clock = [100.0]
    monkeypatch.setattr(fxlib.time, "monotonic", lambda: clock[0])
    fxlib._rings.clear()
    fx = {"id": "ring1", "fixture": "test/effect", "mode": "5ch", "universe": 1, "address": 1, "x": 0.5}

    def ring_at(t, **state):
        clock[0] = t
        buf = bytearray(512)
        fxlib.patch(buf, fx, {"ring1": State(**state)})
        return buf[4]

    assert ring_at(100.0, dimmer=0.0) == 9  # resting: off
    assert ring_at(100.1, dimmer=1.0, r=1.0) == 29  # the first hit: red at once
    assert ring_at(100.3, dimmer=1.0, r=1.0, g=1.0, b=1.0) == 29  # a white flash doesn't blip it
    assert ring_at(100.4, dimmer=1.0, r=1.0) == 29
    assert ring_at(101.0, dimmer=0.0) == 29  # between notes it stays lit
    assert ring_at(101.2, dimmer=1.0, g=1.0) == 29  # a new colour, not yet lasted
    assert ring_at(102.3, dimmer=1.0, g=1.0) == 49  # …now it has
    assert ring_at(106.0, dimmer=0.0) == 9  # the head rests: off

    assert mapper.apply("test/effect", "5ch", "par", chans) == []  # mapped again without naming: the named colours stay
    assert fxlib.get("test/effect")["ring_color"]["slots"][0]["name"] == "off"


def test_the_visualiser_draws_the_ring_in_the_colour_the_dmx_gives_it(library, monkeypatch):
    from amadeus.engine.realism import Realism
    from amadeus.show import feed as feedlib

    chans = [{"role": "pan"}, {"role": "tilt"}, {"role": "red"}, {"role": "green"}, {"role": "ring_color"}]
    ring = [
        {"name": "off", "from": 0, "to": 19, "rgb": [0, 0, 0]},
        {"name": "red", "from": 20, "to": 39, "rgb": [1, 0, 0]},
    ]
    assert mapper.apply("test/effect", "5ch", "par", chans, ring=ring) == []
    fx = {"id": "ring1", "fixture": "test/effect", "mode": "5ch", "universe": 1, "address": 1, "x": 0.5}
    plain = {"id": "fuze", "fixture": "beamz/fuze75b-beam", "universe": 1, "address": 20, "x": 0.2}
    plain["mode"] = fxlib.default_mode(fxlib.get(plain["fixture"]))
    rig = {"fixtures": [fx, plain], "elements": [e for f in (fx, plain) for e in fxlib.expand(f)]}
    feed = feedlib.Feed({**rig, "safety": {"max_flash_hz": 3}}, Realism(rig), 0.025)
    feed.head_fk = {}  # no geometry needed for this
    monkeypatch.setattr(fxlib.time, "monotonic", lambda: 50.0)
    fxlib._rings.clear()
    ids = feed.ids

    def ring_of(eid, out):
        return out["ring"][ids.index(eid)]

    out = feed.fixture_fields({e: State(dimmer=1.0, r=1.0) for e in ids})
    assert ring_of("ring1", out) == [1, 0, 0] and ring_of("fuze", out) is None
    buf = bytearray(512)
    fxlib.patch(buf, fx, {"ring1": State(dimmer=1.0, r=1.0)})
    assert buf[4] == 29  # the DMX, asked at the same moment, agrees
    monkeypatch.setattr(fxlib.time, "monotonic", lambda: 60.0)
    assert ring_of("ring1", feed.fixture_fields({e: State() for e in ids})) is None  # resting: off


def test_a_fixtures_lens_is_set_as_its_manual_gives_it(library):
    key = "beamz/fuze75s-spot"
    assert fxlib.set_lens(key, 0.2) and fxlib.set_lens(key, 10, 8)  # problems: nothing saved
    assert fxlib.set_lens(key, 6.5, 30, 2200) == []
    phys = fxlib.get(key)["physical"]
    assert phys["beam_deg"] == 6.5 and phys["beam_deg_max"] == 30 and phys["lumens"] == 2200
    assert fxlib.set_lens(key, 4) == []  # no zoom range any more; the light stays as it was
    phys = fxlib.get(key)["physical"]
    assert phys["beam_deg"] == 4 and "beam_deg_max" not in phys and phys["lumens"] == 2200


# ------------------------------------------------------------------ a party bar's lights, said by hand

BAR = {  # a cheap bar whose channels name no light: two heads and a par, as a converter leaves it
    "manufacturer": "Test",
    "model": "Bar",
    "kind": "par",
    "physical": {"beam_deg": 25},
    "modes": {"17ch": [{"attr": f"channel_{n}", "default": 0} for n in range(1, 18)]},
}
HEAD = ["pan", "tilt", "dimmer", "red", "green", "blue"]


def _bar(library, lights, light_of, roles):
    (library / "test" / "bar.json").write_text(json.dumps(BAR), encoding="utf-8")
    fxlib.library.cache_clear()
    chans = [{"role": r, "cell": 0, "value": 0, "light": k} for r, k in zip(roles, light_of, strict=True)]
    return mapper.apply("test/bar", "17ch", "moving_head", chans, lights=lights)


def test_a_bar_marked_by_hand_plays_as_its_lights(library):
    lights = [{"name": "Left head", "kind": "moving_head"}, {"name": "Right head", "kind": "moving_head"},
              {"name": "Wash", "kind": "par"}]  # fmt: skip
    roles = HEAD + HEAD + ["dimmer", "red", "green", "blue", "hold"]
    assert _bar(library, lights, [1] * 6 + [2] * 6 + [3] * 4 + [0], roles) == []
    defn = fxlib.get("test/bar")
    got = defn["parts"]["17ch"]
    assert [(p["name"], p["kind"]) for p in got] == [("Left head", "moving_head"), ("Right head", "moving_head"),
                                                     ("Wash", "par")]  # fmt: skip
    assert got[1]["channels"] == list(range(6, 12)) and defn["kind"] == "moving_head"
    shown = mapper.describe("test/bar", "17ch")
    assert shown["lights"] == lights and [c["light"] for c in shown["channels"]][5:8] == [1, 2, 2]
    # back to one light: the parts go
    assert _bar(library, [], [0] * 17, HEAD + ["hold"] * 11) == []
    assert "parts" not in fxlib.get("test/bar") and mapper.describe("test/bar", "17ch")["lights"] == []


def test_a_light_without_its_channels_is_said(library):
    lights = [{"name": "Head", "kind": "moving_head"}, {"name": "Par", "kind": "par"}]
    roles = ["pan", "dimmer", "red", "green", "blue", "tilt"] + ["hold"] * 11
    problems = _bar(library, lights, [1, 1, 2, 2, 2, 0] + [0] * 11, roles)
    assert any("own pan and tilt" in p for p in problems) and any("which light" in p for p in problems)
    assert "parts" not in fxlib.get("test/bar")


def test_like_pars_marked_as_lights_are_a_bars_cells(library):
    lights = [{"name": f"Par {k}", "kind": "par"} for k in (1, 2, 3)]
    roles = ["red", "green", "blue"] * 3 + ["hold"] * 8
    assert _bar(library, lights, [1, 1, 1, 2, 2, 2, 3, 3, 3] + [0] * 8, roles) == []
    defn = fxlib.get("test/bar")
    assert "parts" not in defn and defn["kind"] == "par_bar"
    assert [c.get("head") for c in defn["modes"]["17ch"][:9]] == [1, 1, 1, 2, 2, 2, 3, 3, 3]


def test_a_converted_gigbar_saved_as_shown_keeps_its_parts(library):
    from amadeus.library import catalog

    (library / "chauvet" / "gigbar-move.json").unlink(missing_ok=True)
    fxlib.library.cache_clear()
    key = catalog.add("qlc:Chauvet/Chauvet-GigBAR-Move.qxf")
    fxlib.library.cache_clear()
    before = json.loads(json.dumps(fxlib.get(key)["parts"]))
    shown = mapper.describe(key, "35-ch")
    assert len(shown["lights"]) == 8
    chans = [{k: c[k] for k in ("role", "cell", "light", "value", "attr")} for c in shown["channels"]]
    assert mapper.apply(key, "35-ch", shown["kind"], chans, lights=shown["lights"]) == []
    assert fxlib.get(key)["parts"] == before
