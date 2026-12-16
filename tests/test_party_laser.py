"""Party lasers: the laser dots in a cheap effect light (a "4-in-1" magic ball). Off unless the DMX mapper gives the
channel the "Laser" role; then the show lights it in drops and the heaviest phrases, never with eye safety on. A
manual read with AI never switches one on, whatever it calls the channel."""

import shutil
from functools import cache
from pathlib import Path
from types import SimpleNamespace

import pytest

from amadeus.engine.party_lasers import PartyLasersMixin
from amadeus.engine.state import State
from amadeus.library import fixtures as fxlib
from amadeus.library import manual, mapper

ROOT = Path(__file__).resolve().parent.parent

# the X36's 14 channels as its manual names them (Starshine Lights X36 product manual)
X36 = [
    ("Kaleidoscope motor", "other"),
    ("Rotation amplitude", "other"),
    ("Laser motor", "other"),
    ("Master dimmer", "dimmer"),
    ("Main strobe", "shutter"),
    ("Red dimmer", "red"),
    ("Green dimmer", "green"),
    ("Blue dimmer", "blue"),
    ("White dimmer", "white"),
    ("UV dimmer", "uv"),
    ("Red laser dimmer", "red"),  # what an AI may well answer: a red output…
    ("Green laser dimmer", "dimmer"),  # …or a dimmer
    ("White strobe", "shutter"),
    ("Macro control", "auto"),
]


def _answer(channels, value=255):
    rows = [
        {
            "name": n,
            "function": f,
            "cell": 0,
            "value": value,
            "ranges": [{"from": 0, "to": 255, "what": n}],
            "colours": [],
        }
        for n, f in channels
    ]
    return {"manufacturer": "Starshine", "model": "X36", "type": "par", "modes": [{"name": "14CH", "channels": rows}]}


@pytest.fixture
def library(monkeypatch, tmp_path):
    shutil.copytree(ROOT / "fixtures", tmp_path, dirs_exist_ok=True)
    monkeypatch.setattr(fxlib, "LIB_DIR", tmp_path)
    monkeypatch.setattr(fxlib, "USER_DIR", None)
    monkeypatch.setattr(fxlib, "library", cache(fxlib.library.__wrapped__))
    yield tmp_path


def test_a_manual_never_switches_a_laser_on():
    got = manual.chart(_answer(X36)["modes"][0])["channels"]
    by = {c["name"]: c for c in got}
    for name in ("Red laser dimmer", "Green laser dimmer", "Laser motor"):
        assert by[name]["role"] == mapper.HOLD and by[name]["value"] == 0, name
    assert by["Red dimmer"]["role"] == "red" and by["Master dimmer"]["role"] == "dimmer"


def test_a_laser_before_the_leds_doesnt_take_their_colour():
    got = manual.chart(_answer([("Red laser", "red"), ("Red", "red"), ("Dimmer", "dimmer")])["modes"][0])["channels"]
    assert [c["role"] for c in got] == [mapper.HOLD, "red", "dimmer"] and got[0]["value"] == 0


def test_the_hidden_dimmer_is_never_a_laser():
    got = manual.chart(_answer([("Laser", "other"), ("Program", "auto")])["modes"][0])
    assert got["channels"][0]["role"] == mapper.HOLD and not got["guessed"]


def test_made_from_its_manual_the_lasers_are_dark_in_the_show(library):
    made = manual.create(_answer(X36), 14, "X36_Product_Manual.pdf")
    assert "problems" not in made
    fx = {"id": "x36", "fixture": made["key"], "mode": made["mode"], "universe": 1, "address": 1, "x": 0.5}
    buf = bytearray(512)
    fxlib.patch(buf, fx, {e["id"]: State(dimmer=1.0, r=1.0, g=1.0, b=1.0, laser=1.0) for e in fxlib.expand(fx)})
    assert buf[10] == 0 and buf[11] == 0  # channels 11 and 12
    buf = bytearray(512)
    fxlib.test_light(buf, fx)
    assert buf[10] == 0 and buf[11] == 0  # nor in the light test


def test_the_laser_role_lets_the_show_play_it(library):
    made = manual.create(_answer(X36), 14, "X36_Product_Manual.pdf")
    key, mode = made["key"], made["mode"]
    shown = mapper.describe(key, mode)
    assert any(r["role"] == "party_laser" for r in shown["roles"])
    chans = [{"role": c["role"], "cell": c["cell"], "value": c["value"], "attr": c["attr"]} for c in shown["channels"]]
    chans[10]["role"] = "party_laser"  # the red laser: played; the green one stays off
    assert mapper.apply(key, mode, "par", chans) == []
    defn = fxlib.get(key)
    assert fxlib.party_laser(defn)
    assert mapper.describe(key, mode)["channels"][10]["role"] == "party_laser"
    fx = {"id": "x36", "fixture": key, "mode": mode, "universe": 1, "address": 1, "x": 0.5}
    for on, want in ((1.0, 255), (0.0, 0)):
        buf = bytearray(512)
        fxlib.patch(buf, fx, {e["id"]: State(dimmer=1.0, laser=on) for e in fxlib.expand(fx)})
        assert buf[10] == want and buf[11] == 0


def _show(section="drop", intensity=2, eye_safety=False, heavy=()):
    show = PartyLasersMixin()
    show.stage = {"eye_safety": eye_safety}
    show.rig = {"safety": {"master": 1.0}}
    show.party_laser_ids = ["x36"]
    show.party_heavy = set(heavy)
    return show, SimpleNamespace(section=section, intensity=intensity)


@pytest.mark.parametrize(
    "section, intensity, heavy, on",
    [("drop", 2, (), True), ("drop", 1, (), False), ("verse", 3, (), False), ("chorus", 1, (4,), True)],
)
def test_the_show_lights_it_in_drops_and_the_heaviest_phrases(section, intensity, heavy, on):
    show, d = _show(section, intensity, heavy=heavy)
    states = {"x36": State(dimmer=1.0)}
    show._party_lasers(4, d, states)
    assert states["x36"].laser == (1.0 if on else 0.0)


def test_never_with_eye_safety_on():
    show, d = _show(eye_safety=True)
    states = {"x36": State(dimmer=1.0)}
    show._party_lasers(0, d, states)
    assert states["x36"].laser == 0.0


def test_a_blend_never_leaves_it_half_on():
    a, b = State(laser=0.0), State(laser=1.0)
    assert a.blend(b, 0.3).laser == 0.0 and a.blend(b, 0.7).laser == 1.0


def test_the_check_has_an_answer_for_a_laser():
    laser = [a for a in mapper.CHECK if a.get("attr") == "laser"]
    assert laser and laser[0]["role"] == "hold" and laser[0]["value"] == 0


def test_a_rig_with_one_plays_it(library, tmp_path):
    made = manual.create(_answer(X36), 14, "X36_Product_Manual.pdf")
    shown = mapper.describe(made["key"], made["mode"])
    chans = [{"role": c["role"], "cell": c["cell"], "value": c["value"], "attr": c["attr"]} for c in shown["channels"]]
    chans[10]["role"] = "party_laser"
    assert mapper.apply(made["key"], made["mode"], "par", chans) == []
    fx = {"id": "x36", "fixture": made["key"], "mode": made["mode"], "universe": 1, "address": 1, "x": 0.5}
    show = PartyLasersMixin()
    show.a = SimpleNamespace(phrases=[])
    show.plan = []
    show._init_party_lasers({"fixtures": [fx]})
    assert show.party_laser_ids == [e["id"] for e in fxlib.expand(fx)] and show.party_laser_ids


def test_the_visualisers_draw_its_dots_while_the_show_lights_it(library):
    from amadeus.engine import party_lasers
    from amadeus.engine.realism import Realism
    from amadeus.show import feed as feedlib

    made = manual.create(_answer(X36), 14, "X36_Product_Manual.pdf")
    shown = mapper.describe(made["key"], made["mode"])
    chans = [{"role": c["role"], "cell": c["cell"], "value": c["value"], "attr": c["attr"]} for c in shown["channels"]]
    chans[10]["role"] = chans[11]["role"] = "party_laser"  # both lasers played
    assert mapper.apply(made["key"], made["mode"], "par", chans) == []
    fx = {"id": "x36", "fixture": made["key"], "mode": made["mode"], "universe": 1, "address": 1, "x": 0.5}
    rig = {"fixtures": [fx], "elements": fxlib.expand(fx), "safety": {"max_flash_hz": 3}}
    feed = feedlib.Feed(rig, Realism(rig), 0.025)
    ids = feed.ids
    dark = feed.fixture_fields({e: State(dimmer=1.0, r=1.0) for e in ids})
    assert not any((dark.get("lz") or [None])[: len(ids)])  # off: no dots
    lit = feed.fixture_fields({e: State(laser=1.0) for e in ids})  # on, LEDs dark: the dots still show
    beams = lit["lz"][0]
    assert len(beams) == 2 * party_lasers.DOTS
    colours = {tuple(b[3:6]) for b in beams}
    assert colours == {(1.0, 0.05, 0.05), (0.1, 1.0, 0.15)}  # red and green, from the channels' names
    assert all(b[6] == 1.0 for b in beams)
    feed.tick += 40  # a second later
    later = feed.fixture_fields({e: State(laser=1.0) for e in ids})["lz"][0]
    assert later[0][:3] != beams[0][:3]  # they turn


def test_hung_its_dots_fly_down_over_the_floor():
    from amadeus.engine import party_lasers

    assert party_lasers.aim({"mount": "hang"}, "par")[2] < -0.5
    assert party_lasers.aim({"mount": "floor"}, "par")[2] > 0.5  # on the floor: up, as the par shines
    assert party_lasers.aim({"mount": "hang", "aim": [0, 30]}, "par")[2] > 0.4  # its own aim wins


def test_a_hung_par_shines_down_unless_aimed():
    from amadeus.rig import geometry

    assert geometry.static_dir({"mount": "hang"}, "par")[2] < -0.5  # an X36 under a bar: down over the floor
    assert geometry.static_dir({"mount": "floor"}, "par")[2] > 0.9  # an uplighter on the floor: up
    assert geometry.static_dir({"mount": "hang", "aim": [0, 60]}, "par")[2] > 0.8  # its own aim wins
    assert geometry.static_dir({"mount": "hang"}, "blinder")[2] < 0.2  # other kinds keep theirs


def test_an_effect_light_is_drawn_as_one(library):
    made = manual.create(_answer(X36), 14, "X36_Product_Manual.pdf")
    assert fxlib.effect_light(fxlib.get(made["key"]))  # its laser channels say so, though "X36" doesn't
    assert fxlib.effect_light({"kind": "par", "model": "Magic Ball 6x3W", "modes": {}})
    assert fxlib.effect_light({"kind": "par", "model": "Derby 4-in-1", "modes": {}})
    assert not fxlib.effect_light({"kind": "par", "model": "LED Par 64", "modes": {}})
    assert not fxlib.effect_light({"kind": "moving_head", "model": "Laser Beam 7R", "modes": {}})


def test_a_live_show_through_the_mixer_keeps_it_lit():
    # a live show mixes the decks (show/mixer.py): the dominant deck's party laser goes out as it is, never dropped
    from amadeus.show.mixer import Mixer

    rig = {
        "elements": [{"id": "x36", "kind": "par", "fixture": "x36"}],
        "fixtures": [{"id": "x36", "fixture": "generic/par-64"}],
    }
    deck = lambda n: SimpleNamespace(deck=n)
    loud, quiet = {"x36": State(dimmer=1.0, laser=1.0)}, {"x36": State(dimmer=1.0)}
    states, _ = Mixer(rig).mix([(1.0, loud, deck(1), None, 0.0, 0)])
    assert states["x36"].laser == 1.0
    states, _ = Mixer(rig).mix([(1.0, loud, deck(1), None, 0.0, 0), (0.4, quiet, deck(2), None, 0.0, 0)])
    assert states["x36"].laser == 1.0  # the deck the show follows wins: no half-lit laser
    states, _ = Mixer(rig).mix([(0.3, loud, deck(1), None, 0.0, 0), (1.0, quiet, deck(2), None, 0.0, 0)])
    assert states["x36"].laser == 0.0
