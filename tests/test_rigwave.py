"""One wave through the whole rig, in timecode shows: every light plays it at its own place, the crest crosses the rig
at one speed, it stays rare, keeps clear of what is written for a moment, and leaves no holes."""

from pathlib import Path

import numpy as np
import pytest

from amadeus.director import direct
from amadeus.director.lightshow import LightshowDirector
from amadeus.director.timecode import TimecodeDirector
from amadeus.engine import Engine
from amadeus.rig.loader import load_rig
from amadeus.timecode import rigwave as R
from tests.test_astra_shows import show as astra_show
from tests.test_timecode import tune

SETS = sorted((Path(__file__).parent / "sets").glob("*.json"))
BAR = 2.0


def edges(bars=65):
    return np.arange(bars) * BAR


def test_places_go_by_where_a_light_hangs_not_by_what_it_is():
    spots = {"par": (0.0, 0.0, 0.3), "head": (4.0, -2.0, 4.0), "bar": (8.0, 0.0, 0.3), "twin": (4.0, 1.0, 0.3)}
    p = R.places(spots)
    assert p["right"]["par"] == 0.0 and p["right"]["bar"] == 1.0
    assert p["right"]["head"] == p["right"]["twin"]  # one place, one moment
    assert all(p["left"][i] == pytest.approx(1 - p["right"][i]) for i in spots)
    assert p["out"]["par"] == p["out"]["bar"] == 1.0 and p["out"]["head"] == 0.0
    assert p["up"]["head"] == 1.0 and p["up"]["par"] == 0.0


def test_waves_are_rare_and_end_on_a_bar_line_of_eight():
    song = [(0, 32, "intro"), (32, 96, "drop"), (96, 128, "drop")]
    waves = R.plan(song, edges(), [])
    assert waves
    starts = [w["t"] for w in waves]
    assert all(b - a >= R.GAP_BARS * BAR for a, b in zip(starts, starts[1:]))
    assert all((w["end"] - 32) % (8 * BAR) == 0 for w in waves)
    assert len({w["way"] for w in waves}) == len(waves)  # each one another way


def test_a_wave_keeps_clear_of_what_is_written_there():
    song = [(0, 128, "drop")]
    first = R.plan(song, edges(), [])[0]
    assert all(w["t"] != first["t"] for w in R.plan(song, edges(), [(first["t"] + 1, first["t"] + 1.5)]))


def test_a_tranquil_song_gets_slower_waves():
    song = [(0, 128, "drop")]
    assert [len(R.plan(song, edges(), [], f)[0]["at"]) for f in (0.1, 0.5, 1.0)] == [1, 2, 3]


def test_the_crest_crosses_the_rig_at_one_speed():
    w = {"t": 0.0, "end": 2.0, "way": "right", "at": [0.0], "level": 1.0}
    ts = np.arange(0, 2, 0.01)
    peaks = [ts[int(np.argmax([R.level(w, t, p) for t in ts]))] for p in (0.0, 0.25, 0.5, 0.75)]
    assert np.allclose(np.diff(peaks), 0.5, atol=0.02)


@pytest.mark.parametrize("path", SETS, ids=lambda p: p.stem)
def test_every_light_of_every_rig_plays_it(path):
    a, rig = tune(), load_rig(path)
    e = Engine(a, direct(a, TimecodeDirector(), verbose=False), rig, real_output=False)
    assert e.tc_waves
    master = rig["safety"]["master"]
    for w in e.tc_waves:
        place = e.tc_places[w["way"]]
        assert {x["id"] for x in rig["elements"] if x["kind"] in ("head", "par")} <= place.keys()
        lamps = [i for i in place if i not in e.cine_strobes]
        ts = np.arange(w["t"], w["end"] - 0.02, 0.05)
        frames = [e.render(float(t))[1] for t in ts]
        first = w["at"][1] if len(w["at"]) > 1 else w["end"]
        lit = held = 0
        for t, f in zip(ts, frames):
            for i in lamps:
                want = R.level(w, t, place[i])
                if want > 0.3 and (t - w["t"]) / (first - w["t"]) >= place[i]:
                    lit += 1
                    held += f[i].dimmer >= 0.6 * want * master
        assert held >= 0.98 * lit  # (no holes: a head crossing the audience's eyes, a wheel turning)


def test_astras_shows_have_waves_too_and_keep_what_it_holds_back(tmp_path, monkeypatch):
    e, _ = astra_show(SETS[0], "club", tmp_path, monkeypatch)
    assert e.tc_waves
    blocks = e.tc_tape["read"]["blocks"]
    for w in e.tc_waves:
        inside = [b for b in blocks if b["t"] < w["end"] - 0.05 and b["end"] > w["t"] + 0.05]
        assert all(b["role"] != "build" for b in inside)  # (its strobes climb there)
        assert w["lamps"] == (inside[0]["strobes"] != "off")


def test_only_a_timecode_show_has_waves():
    a, rig = tune(), load_rig("tests/sets/small.json")
    assert not Engine(a, direct(a, LightshowDirector(), verbose=False), rig, real_output=False).tc_waves


def test_calm_music_swells_slowly_in_the_colour_that_is_there():
    a, rig = tune(), load_rig("tests/sets/showcase.json")
    a.genre = "cinematic"
    e = Engine(a, direct(a, TimecodeDirector(), verbose=False), rig, real_output=False)
    assert e.tc_waves and all(w["calm"] and w["end"] - w["t"] >= R.CALM_S for w in e.tc_waves)
    w = e.tc_waves[0]
    ts = np.arange(w["t"] - 3, w["end"] + 3, 1 / 20)
    frames = [e.render(float(t))[1] for t in ts]
    for i in e.tc_places[w["way"]]:
        lv = np.array([f[i].dimmer for f in frames])
        assert np.abs(np.diff(lv)).max() < 0.15, i  # (it swells, it never switches)
