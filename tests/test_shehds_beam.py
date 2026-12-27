"""The SHEHDS Beam 275W 10R (issue #3), made from the maker's own fixture files: their 16-channel layout, the
lamp struck on channel 16, the shutter and the gobo shake held where the light is steady (its manual, the
reporter's test)."""

from amadeus.dmx import lamps
from amadeus.engine.state import State
from amadeus.library import fixtures as fxlib

KEY = "shehds/beam-275w-10r"


def test_the_16_channel_layout_the_makers_files_agree_on():
    defn = fxlib.get(KEY)
    attrs = [c["attr"] for c in fxlib.channels(defn, "16ch")]
    assert attrs[:9] == ["pan", "tilt", "pan_fine", "tilt_fine", "pan_tilt_speed", "frost", "shutter", "dimmer",
                         "color_wheel"]  # fmt: skip
    assert attrs[10] == "gobo" and attrs[13] == "prism" and len(attrs) == 16


def test_the_lamp_is_struck():
    defn = fxlib.get(KEY)
    chans = fxlib.channels(defn, "16ch")
    assert chans[15]["lamp_on"] in range(200, 206)
    rig = {"fixtures": [{"id": "b1", "fixture": KEY, "mode": "16ch", "universe": 1, "address": 17}]}
    assert lamps.strike_values(rig) == {1: {16 + 15: chans[15]["lamp_on"]}}


def test_the_shutter_stays_steady_and_the_gobo_still():
    """Shutter 25 flashed the reporter's light, 255 kept it steady; a fast strobe plays on the dimmer, since the
    charts disagree on the shutter channel's speeds."""
    fx = {"id": "h", "fixture": KEY, "mode": "16ch", "universe": 1, "address": 1, "x": 0.5}
    for state in ({"dimmer": 0.1}, {"dimmer": 1.0}, {"dimmer": 1.0, "strobe_hz": 16.0}, {"dimmer": 0.0}):
        buf = bytearray(512)
        fxlib.patch(buf, fx, {"h": State(r=1.0, g=1.0, b=1.0, **state)}, limit=1.0)
        assert buf[6] == 255 and buf[11] >= 192
