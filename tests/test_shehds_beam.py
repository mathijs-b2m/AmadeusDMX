"""The SHEHDS Beam 275W 10R (issue #3), made from the maker's own fixture files: their 16-channel layout, the
lamp struck on channel 16, the strobe on the shutter channel."""

from amadeus.dmx import lamps
from amadeus.library import fixtures as fxlib

KEY = "shehds/beam-275w-10r"


def test_the_16_channel_layout_the_makers_files_agree_on():
    defn = fxlib.get(KEY)
    attrs = [c["attr"] for c in fxlib.channels(defn, "16ch")]
    assert attrs[:9] == ["pan", "tilt", "pan_fine", "tilt_fine", "pan_tilt_speed", "frost", "shutter", "dimmer",
                         "color_wheel"]  # fmt: skip
    assert attrs[10] == "gobo" and attrs[13] == "prism" and len(attrs) == 16


def test_the_lamp_is_struck_and_the_shutter_opens():
    defn = fxlib.get(KEY)
    chans = fxlib.channels(defn, "16ch")
    assert chans[15]["lamp_on"] in range(200, 206)
    shutter = chans[6]
    assert 1 <= shutter["default"] <= 50 and shutter["strobe_range"] == [51, 240]
    rig = {"fixtures": [{"id": "b1", "fixture": KEY, "mode": "16ch", "universe": 1, "address": 17}]}
    assert lamps.strike_values(rig) == {1: {16 + 15: chans[15]["lamp_on"]}}
