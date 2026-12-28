"""The strings' bow strokes in a calm timecode show from Astra's score (timecode/bows.py)."""

from types import SimpleNamespace

import numpy as np

from amadeus.audio import analysis, astra
from amadeus.timecode import bows


def reading(energy=0.7, drive=0.8, instrument="Violins, running figures", leads=("V1",)):
    return {
        "voices": [{"id": "V1", "instrument": instrument, "register": "high"}],
        "movements": [{"leads": list(leads)}],
        "phrases": [{"t": 0.0, "end": 20.0, "of": 0, "leads": list(leads), "energy": energy}],
        "rhythms": [{"t": 0.0, "end": 20.0, "drive": drive, "voices": ["V1"]}] if drive else [],
    }


def hits(gap=0.2, strength=0.6):
    t = np.arange(0.5, 19.5, gap)
    s = np.full(len(t), strength)
    s[::8] = min(1.6 * strength, 1.0)

    class H(SimpleNamespace):
        def __len__(self):
            return len(self.t)

    return H(t=t, strength=s, pitch=0.5 + 0.5 * np.sin(t), decay=np.full(len(t), 0.2))


def test_driving_strings_walk_over_the_lights():
    h = hits()
    got = bows.accents(reading(), h, 4)
    assert len(got) > 0.8 * len(h) and {g for q in got for g in q["groups"]} == {0, 1, 2, 3}
    assert all(np.min(np.abs(h.t - q["t"])) < 1e-3 for q in got)  # (only where a bow really strikes)
    for g in range(4):  # never a light twice in a hurry
        assert np.diff([q["t"] for q in got if g in q["groups"]]).min() >= bows.AGAIN_S - 1e-3
    assert any(q["big"] and len(q["groups"]) == 2 for q in got)


def test_soft_strings_and_other_instruments_keep_still():
    assert bows.accents(reading(energy=0.2, drive=0.1), hits(), 4) == []
    assert bows.accents(reading(instrument="Grand piano"), hits(), 4) == []
    assert bows.accents(reading(), None, 4) == [] and bows.accents(reading(), hits(), 0) == []
    assert bows.accents(reading(energy=0.7), hits(strength=0.1), 4) == []


def test_the_glow_makes_room_only_around_the_strokes():
    ts = np.arange(0.0, 60.0, 0.05)
    room = bows.room(bows.accents(reading(), hits(), 4), ts)
    assert room[(ts > 5) & (ts < 15)].min() > 0.9 and room[ts > 25].max() == 0


def test_a_file_and_its_decoded_copy_are_one_recording(tmp_path, monkeypatch):
    song, copy = tmp_path / "song.m4a", tmp_path / "song.decoded.wav"
    song.write_bytes(b"packed")
    copy.write_bytes(b"decoded")
    monkeypatch.setattr(analysis, "readable_audio", lambda p, *a: copy)
    assert astra.sound_key(song) == astra.sound_key(copy)
