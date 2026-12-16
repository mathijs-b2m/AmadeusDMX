"""The test bench: several lights of a set driven by hand at once, the same look on different models, and any channel
set by hand. And the light test's output stays open while values are tried (it blacked out at every slider step)."""

import time

import pytest

from amadeus.dmx import artnet, limiter, outputs
from amadeus.library import fixtures as fxlib
from amadeus.rig import bench
from amadeus.web import rig as web_rig

POINTE = {"id": "p1", "fixture": "robe/pointe", "universe": 1, "address": 1}
AURA = {"id": "a1", "fixture": "martin/mac-aura", "universe": 1, "address": 101}


def fx(f):
    return {"x": 0.5} | f | {"mode": fxlib.default_mode(fxlib.get(f["fixture"]))}


def attrs(f):
    return [c["attr"] for c in fxlib.channels(fxlib.get(f["fixture"]), f["mode"])]


def at(f, values, attr):
    return values[attrs(f).index(attr)]


class Req:
    client = "test"

    def __init__(self, body):
        self._body = body

    def body(self):
        return self._body


@pytest.fixture(autouse=True)
def full(monkeypatch):
    monkeypatch.setattr(limiter, "level", lambda: 1.0)


def test_one_look_plays_on_every_model():
    look = {"dimmer": 0.5, "rgb": [1, 0, 0]}
    for f in (fx(POINTE), fx(AURA)):
        v = bench.values(f, {"look": look})["values"]
        assert at(f, v, "dimmer") in (127, 128)
        assert at(f, v, "pan") in (127, 128)  # the middle of its travel
    assert at(fx(AURA), bench.values(fx(AURA), {"look": look})["values"], "green") == 0


def test_the_same_angle_on_heads_with_another_travel():
    f = fx(AURA)
    pan = fxlib.get(f["fixture"])["physical"]["pan_deg"]
    v = bench.values(f, {"look": {"pan": pan / 4}})["values"]
    assert at(f, v, "pan") in (191, 192)
    v = bench.values(f | {"pan_invert": True}, {"look": {"pan": pan / 4}})["values"]
    assert at(f, v, "pan") in (63, 64)


def test_a_channel_set_by_hand_holds_until_the_look_changes_it():
    f = fx(AURA)
    dim = [c["attr"] for c in fxlib.channels(fxlib.get(f["fixture"]), f["mode"])].index("dimmer")
    played = bench.values(f, {"look": {"dimmer": 1.0}})["played"][dim]
    light = {"look": {"dimmer": 1.0}, "hand": [[dim, 40, played]]}
    assert bench.values(f, light)["values"][dim] == 40
    light["look"] = {"dimmer": 1.0, "pan": 30}  # something else moved: it holds
    assert bench.values(f, light)["hand"] == [[dim, 40, played]]
    light["look"] = {"dimmer": 0.2}
    out = bench.values(f, light)
    assert out["hand"] == [] and out["values"][dim] == 51


def test_a_light_switched_off_is_dark_where_it_stands():
    f = fx(AURA)
    look = {"dimmer": 1.0, "pan": 45}
    on, off = (bench.values(f, {"look": look, "on": o})["values"] for o in (True, False))
    assert at(f, off, "dimmer") == 0 and at(f, off, "pan") == at(f, on, "pan")


def test_the_limiter_holds_for_channels_set_by_hand(monkeypatch):
    monkeypatch.setattr(limiter, "level", lambda: 0.5)
    f = fx(AURA)
    dim = [c["attr"] for c in fxlib.channels(fxlib.get(f["fixture"]), f["mode"])].index("dimmer")
    then = bench.values(f, {"look": {}})["played"][dim]
    assert bench.values(f, {"look": {}, "hand": [[dim, 255, then]]})["values"][dim] == 128


def test_lasers_and_lights_without_an_address_stay_off():
    assert bench.refusal(fx({"id": "l", "fixture": "laserworld/cs-1000rgb-mk3", "universe": 1, "address": 1}))
    assert bench.refusal(fx({"id": "a", "fixture": "martin/mac-aura", "universe": 1}))


def test_the_bench_lights_several_and_the_output_stays_open(monkeypatch):
    sent, opened = [], []

    class Sender:
        def send(self, unis):
            sent.append({u: bytes(b) for u, b in unis.items()})

        def blackout(self, unis):
            sent.append({u: bytes(512) for u in unis})

        def close(self):
            pass

    monkeypatch.setattr(outputs, "open_output", lambda *a, **k: opened.append(1) or Sender())
    monkeypatch.setattr(artnet, "hold", lambda s: None)
    monkeypatch.setattr(artnet, "release", lambda: None)
    rig = {"stage": {"width_m": 6.0}, "fixtures": [fx(POINTE) | {"x": 0.3}, fx(AURA) | {"x": 0.6}], "trusses": []}

    def post(dimmer, ids=("p1", "a1"), **more):
        lights = [{"fixture": i, "look": {"dimmer": dimmer}} for i in ids]
        return web_rig.bench_lights(Req({"rig": rig, "lights": lights} | more))

    try:
        r = post(1.0)
        assert [v["fixture"] for v in r["lights"]] == ["p1", "a1"]
        for k in range(8):
            time.sleep(0.03)
            post(0.5 + k / 20)
        time.sleep(0.06)
        assert len(opened) == 1
        p, a = (f["address"] - 1 + attrs(f).index("dimmer") for f in (fx(POINTE), fx(AURA)))
        assert sent and all(frame[1][p] > 100 and frame[1][a] > 100 for frame in sent)  # never dark in between
        assert web_rig.bench_lights(Req({"rig": rig, "lights": [{"fixture": "nope"}]}))[1] == 400
    finally:
        post(0, ids=())
        end = time.monotonic() + 2
        while web_rig._test["thread"] is not None and time.monotonic() < end:
            time.sleep(0.01)
    assert not any(sent[-1][1])  # off: dark


def test_every_fixture_says_what_it_can_do():
    rig = {"stage": {"width_m": 6.0}, "fixtures": [fx(POINTE) | {"x": 0.3}, fx(AURA) | {"x": 0.6}], "trusses": []}
    p, a = web_rig.bench_lights(Req({"rig": rig, "describe": True}))["lights"]
    assert p["moves"] and p["beams"] and p["channels"][0]["n"] == 1
    assert a["colour"] and a["zoom"] and not a["refusal"]


def test_a_hazer_makes_smoke_only_when_asked():
    f = fx({"id": "h", "fixture": "mdg/atme", "universe": 1, "address": 1})
    assert not bench.refusal(f) and bench.describe(f)["smoke"]["type"] in ("haze", "fog")
    assert at(f, bench.values(f, {"look": {"dimmer": 1.0}})["values"], "fog") == 0
    assert at(f, bench.values(f, {"look": {"smoke": 1.0}})["values"], "fog") == 255
    assert at(f, bench.values(f, {"look": {"smoke": 1.0}, "on": False})["values"], "fog") == 0
    by_hand = {"look": {}, "on": False, "hand": [[attrs(f).index("fog"), 200, 0]]}
    assert at(f, bench.values(f, by_hand)["values"], "fog") == 0  # off is off, also set on its channel


def follow(lead, mirror, **more):
    return {"fixture": "b", "follows": {"fixture": lead, "mirror": mirror}} | more


def test_a_clone_gets_the_other_lights_own_values():
    lead, f = fx(AURA), fx(AURA) | {"id": "b", "address": 201, "pan_invert": True}
    order = {"fixture": "a1", "look": {"dimmer": 1.0, "pan": 40, "tilt": 20}}
    played = bench.values(lead, order)["played"]
    n = attrs(lead).index("zoom")
    order["hand"] = [[n, 77, played[n]]]
    want = bench.values(lead, order)["values"]
    assert want[n] == 77
    got = bench.following(f, follow("a1", False), lead, order)
    assert got["values"] == want and got["hand"] == []  # as if both had one address, whatever its own calibration
    # the one it follows is dark for the moment ("Only" on the clone): the clone isn't
    assert bench.following(f, follow("a1", False), lead, order | {"on": False})["values"] == want
    dark = bench.following(f, follow("a1", False, on=False), lead, order)["values"]
    assert at(f, dark, "dimmer") == 0 and at(f, dark, "pan") == at(f, want, "pan")


def test_a_mirror_turns_its_pan_the_other_way_only():
    lead, f = fx(POINTE), fx(POINTE) | {"id": "b", "address": 201}
    order = {"fixture": "p1", "look": {"dimmer": 1.0, "pan": 33, "tilt": 20}}
    a = bench.values(lead, order)["values"]
    b = bench.following(f, follow("p1", True), lead, order)["values"]
    names = attrs(f)
    assert {names[i] for i in range(len(a)) if a[i] != b[i]} <= {"pan", "pan_fine"}

    def pan(v):
        return at(f, v, "pan") * 256 + at(f, v, "pan_fine")

    assert pan(a) != pan(b) and pan(a) + pan(b) == 65535


def test_another_model_follows_the_look():
    lead, f = fx(POINTE), fx(AURA) | {"id": "b"}
    order = {"fixture": "p1", "look": {"dimmer": 0.5, "rgb": [1, 0, 0], "pan": 30}, "hand": [[0, 9, 0]]}
    for mirror, pan in ((False, 30), (True, -30)):
        want = bench.values(f, {"look": order["look"] | {"pan": pan}})["values"]
        assert bench.following(f, follow("p1", mirror), lead, order)["values"] == want


def test_a_light_follows_one_that_is_on_the_bench_and_follows_none():
    rig = {"stage": {"width_m": 6.0}, "trusses": [],
           "fixtures": [fx(AURA) | {"x": 0.3}, fx(AURA) | {"id": "b", "address": 201, "x": 0.6}]}  # fmt: skip
    lead = {"fixture": "a1", "look": {"dimmer": 1.0}}

    def post(*lights):
        return web_rig.bench_lights(Req({"rig": rig, "lights": list(lights), "preview": True}))

    a, b = post(lead, follow("a1", False))["lights"]
    assert a["values"] == b["values"]
    assert post(follow("a1", False), lead)["lights"][0]["values"] == a["values"]  # whichever comes first
    assert post(follow("a1", False))[1] == 400
    assert post(follow("b", False))[1] == 400
    assert post(lead | {"follows": {"fixture": "b"}}, follow("a1", False))[1] == 400
