"""A fixture's own white emitter plays the white inside the show's colour: a white look lights it next to R, G and B,
a tint less, a saturated colour never (it would pale it)."""

from amadeus.engine.state import State
from amadeus.library import fixtures as fxlib

BAR = {"id": "bar1", "fixture": "cameo/pixbar-600-pro", "mode": "6-CHMode2", "universe": 1, "address": 1, "x": 0.5}


def _out(r, g, b, white=0.0):
    buf = bytearray(512)
    fxlib.patch(buf, BAR, {e["id"]: State(dimmer=1.0, r=r, g=g, b=b, white=white) for e in fxlib.expand(BAR)}, 1.0)
    return dict(zip(("red", "green", "blue", "white"), buf[:4]))


def test_a_white_look_lights_the_white_emitter():
    assert _out(1, 1, 1) == {"red": 255, "green": 255, "blue": 255, "white": 255}


def test_a_saturated_colour_leaves_it_dark():
    assert _out(1, 0, 0)["white"] == 0
    assert _out(0.0, 0.3, 1.0)["white"] == 0


def test_a_tint_lights_it_less():
    warm = _out(1.0, 0.85, 0.65)["white"]
    assert 60 < warm < 140


def test_a_flash_white_still_plays():
    assert _out(1, 0, 0, white=1.0)["white"] == 255
