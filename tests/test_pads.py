"""The expressive pads: taps a user plays along a song train its show. No pad means anything by itself; the taps
are read against the song into an expression (what they follow, how fast, punch or swell, how the pads move,
space), and every rig plays it with what it has: one group of pars as well as a rig full of heads."""

import numpy as np
import pytest

from amadeus.director import direct
from amadeus.director.timecode import TimecodeDirector
from amadeus.engine import Engine
from amadeus.engine import timecode as T
from amadeus.rig.loader import load_rig, load_rig_dict
from amadeus.show.padlive import PadTaps
from amadeus.timecode import pads
from amadeus.timecode.pads import Tap
from tests.test_timecode import tune

BEATS = np.arange(0.0, 64.0, 0.5)  # 120 BPM
BARS = BEATS[::4]  # a bar every 2 s
SECTIONS = [(0.0, 16.0, "verse"), (16.0, 32.0, "chorus"), (32.0, 48.0, "verse"), (48.0, 64.0, "chorus")]
LANES = {"kick": BEATS[::2].copy(), "snare": BEATS[2::4].copy(), "lead": np.arange(0.25, 64.0, 0.75)}


@pytest.fixture(autouse=True)
def own_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(pads, "DIR", tmp_path)


def read(taps, spans=None, sections=SECTIONS):
    spans = spans if spans is not None else [(min(t.t for t in taps) - 2, max(t.t for t in taps) + 2)]
    return pads.express(taps, spans, sections, BEATS, BARS, LANES)


def test_taps_on_the_kick_follow_the_kick():
    taps = [Tap(t + 0.02, 0) for t in LANES["kick"] if 16 <= t < 32]
    e = read(taps)[1]
    assert e.follows == "kick" and not e.pattern or e.follows == "kick"
    played = [h[0] for h in pads.hits(e, BARS, LANES)]
    assert played == [float(t) for t in LANES["kick"] if 16 <= t < 32]  # the whole section, on the kick


def test_a_rhythm_of_its_own_becomes_a_pattern_over_the_bar():
    taps = [Tap(b + off, 1) for b in BARS if 16 <= b < 24 for off in (0.0, 0.75, 1.5)]
    e = read(taps, [(16.0, 32.0)])[1]
    assert e.follows is None
    assert [p[0] for p in e.pattern] == [0, 6, 12]
    played = [h[0] for h in pads.hits(e, BARS, LANES)]
    assert played == [b + off for b in BARS if 16 <= b < 32 for off in (0.0, 0.75, 1.5)]  # the whole chorus


def test_held_pads_swell_short_ones_hit():
    hit = read([Tap(b, 0, 0.9, 0.08) for b in BARS if 16 <= b < 32])[1]
    swell = read([Tap(b, 0, 0.9, 1.2) for b in BARS if 16 <= b < 32])[1]
    assert hit.punch == 1.0 and "punchy" in hit.describe()
    assert swell.punch == 0.0 and "swelling" in swell.describe()


def test_how_the_pads_move_is_read_not_which_pad():
    beats = [b for b in BEATS if 16 <= b < 32]
    up = read([Tap(t, i % 4) for i, t in enumerate(beats)])[1]
    alt = read([Tap(t, 3 * (i % 2)) for i, t in enumerate(beats)])[1]
    one = read([Tap(t, 2) for t in beats])[1]
    other = read([Tap(t, 0) for t in beats])[1]
    assert (up.motion, up.voices) == ("sweep", 4)
    assert (alt.motion, alt.voices) == ("alternate", 2)
    assert (one.motion, one.voices) == ("together", 1)
    assert one.describe() == other.describe()  # pad 2 or pad 0 alone: the same thing said
    assert {h[1] for h in pads.hits(alt, BARS, LANES)} == {0.0, 1.0}  # two places: the outside and the inside


def test_a_section_borrows_its_kind_and_space_is_heard():
    taps = [Tap(t, 0) for t in LANES["kick"] if 16 <= t < 32]
    ex = read(taps, [(0.0, 32.0)])
    assert ex[0].space  # trained (the stretch covers it) but left alone
    assert ex[1].follows == "kick" and not ex[1].borrowed
    assert ex[3].borrowed and ex[3].follows == "kick"  # the other chorus plays it too
    assert ex[2] is not None and ex[2].space and ex[2].borrowed  # the other verse: space, like the first
    assert pads.hits(ex[0], BARS, LANES) == []


def test_tapping_again_replaces_what_was_tapped_there_and_the_feel_dial_stays():
    pads.add("song.wav", [Tap(10.0, 0), Tap(11.0, 1)])
    pads.set_feel("song.wav", 0.7)
    d = pads.add("song.wav", [Tap(10.5, 2)])
    assert [(t.t, t.pad) for t in d["taps"]] == [(10.5, 2)]
    assert pads.feel("song.wav") == 0.7
    k = pads.key("song.wav")
    assert pads.forget("song.wav") and pads.load("song.wav")["taps"] == [] and pads.feel("song.wav") == 0.7
    assert pads.key("song.wav") != k
    pads.set_feel("song.wav", None)
    assert pads.key("song.wav") == "" and pads.feel("song.wav") is None  # nothing left: no file


PARS = {
    "fixtures": [
        {"id": f"par{i}", "fixture": "generic/par-64", "mode": "1ch", "universe": 1, "address": i, "x": x,
         "mount": "hang", "y_m": -1.0, "z_m": 3.0}
        for i, x in enumerate((0.2, 0.4, 0.6, 0.8), start=1)
    ],
    "stage": {"width_m": 6},
}  # fmt: skip


def _engine(a, rig):
    return Engine(a, direct(a, TimecodeDirector(), verbose=False), rig, real_output=False)


def _train_on_kicks(a, sec):
    beat = float(np.median(np.diff(a.beats)))
    taps = [Tap(float(t), i % 2 * 3, 1.0, 0.05) for i, t in enumerate(a.beats) if sec[0] <= t < sec[1]][::2]
    assert taps
    pads.add(a.path, taps)
    return taps, beat


@pytest.mark.parametrize("rig", ["pars", "showcase"])
def test_every_rig_plays_the_taps(rig):
    """One group of pars and a rig full of heads both play what was tapped: accents where the taps fell (and on,
    through the section), on their outside and inside alternately."""
    a = tune()
    a.path = "trained-song.wav"
    r = load_rig_dict(PARS) if rig == "pars" else load_rig("tests/sets/showcase.json")
    plain = _engine(a, r).tc_tape
    sec = next(s for s in plain["sections"] if s["end"] - s["start"] > 8)
    taps, _ = _train_on_kicks(a, (sec["start"], sec["start"] + (sec["end"] - sec["start"]) / 2))
    trained = _engine(a, r).tc_tape
    assert trained["key"] != plain["key"]  # trained: written again
    assert any(sec["start"] <= e["start"] < sec["end"] for e in trained["expression"])
    extra = trained["fades"][len(plain["fades"]) :] if len(trained["fades"]) > len(plain["fades"]) else []
    assert extra, "the taps became accents"
    peaks = []
    for f in extra:
        k = np.array(f["keys"], float)
        peaks += [float(t) for t, lv in k[:, :2] if lv > 0.5]
    for tap in taps:  # every tap has an accent right after it
        assert any(0 <= p - tap.t < 0.2 for p in peaks), tap.t
    assert max(peaks) > max(t.t for t in taps) + 1.0  # …and the section goes on playing it


def test_a_calm_song_lets_the_taps_lead_the_takeovers():
    a = tune()
    a.genre = "cinematic"
    a.path = "calm-song.wav"
    pads.set_feel(a.path, 0.0)  # tranquil: every swell as slow as it is
    r = load_rig("tests/sets/showcase.json")
    plain = _engine(a, r).tc_tape
    assert plain["calm"]
    sec = next(s for s in plain["sections"] if s["end"] - s["start"] > 8)
    pads.add(a.path, [Tap(sec["start"] + k * 2.0, 0 if k % 2 else 3, 1.0, 1.0) for k in range(4)])
    trained = _engine(a, r).tc_tape
    assert trained["fades"] != plain["fades"]
    groups = [tuple(sorted(g)) for g in trained["roles"]["groups"]]
    for f in trained["fades"]:  # still gentle: no step quicker than the fade allows
        if tuple(sorted(f["ids"])) in groups:
            k = np.array(f["keys"], float)
            dt, dv = np.diff(k[:, 0]), np.diff(k[:, 1])
            assert (dv <= dt / T.CALM_UP_S + 2e-3).all()


def test_the_feel_dial_wins_over_what_is_heard():
    a = tune()
    a.genre = "cinematic"
    a.path = "dialled.wav"
    r = load_rig("tests/sets/showcase.json")
    pads.set_feel(a.path, 1.0)
    assert _engine(a, r).tc_tape["feel"] == 1.0
    pads.set_feel(a.path, 0.0)
    assert _engine(a, r).tc_tape["feel"] == 0.0


class _Shows:
    def __init__(self):
        self.asked = []

    def retrain(self, file):
        self.asked.append(file)
        return True


def test_live_taps_are_stamped_in_the_song_and_train_at_the_next_section():
    shows = _Shows()
    p = PadTaps(shows)
    p.playing("song.wav", 10.0, 1.0, 3, now=100.0)
    p.message({"type": "pad", "pad": 2, "down": True, "vel": 0.6}, now=100.5)
    p.message({"type": "pad", "pad": 2, "down": False}, now=101.25)
    assert shows.asked == [] and p.status("song.wav")["fresh"] == 1  # not yet: at the next section
    p.playing("song.wav", 12.0, 1.0, 3, now=102.0)
    assert shows.asked == []
    p.playing("song.wav", 14.0, 1.0, 4, now=104.0)
    assert shows.asked == ["song.wav"]
    (tap,) = pads.load("song.wav")["taps"]
    assert (round(tap.t, 2), tap.pad, round(tap.vel, 2), round(tap.hold, 2)) == (10.5, 2, 0.6, 0.75)
    p.message({"type": "feel", "value": 0.3}, now=104.0)
    assert pads.feel("song.wav") == 0.3 and shows.asked[-1] == "song.wav"
    p.message({"type": "pad", "forget": True}, now=104.0)
    assert pads.load("song.wav")["taps"] == [] and p.status("song.wav")["trained"] == 0


def test_taps_stopping_at_a_section_end_leave_the_next_one_alone():
    taps = [Tap(t, 0) for t in BEATS if 10 <= t < 15.9]  # up to the end of the first verse
    ex = read(taps)  # the stretch reaches 2 s into the chorus
    assert ex[0].follows or ex[0].pattern
    assert ex[1] is None or not ex[1].space  # not left alone: the user had just stopped


def test_tapping_a_calm_song_never_makes_it_darker():
    """Busy taps in a calm climax add to the music's own takeovers: brighter over all, and no group lower than the
    breath between the taps."""
    a = tune()
    a.genre = "cinematic"
    a.path = "busy-calm.wav"
    pads.set_feel(a.path, 0.0)
    r = load_rig("tests/sets/showcase.json")
    plain = _engine(a, r)
    sec = next(s for s in plain.tc_tape["sections"] if s["end"] - s["start"] > 8)
    beats = [float(t) for t in a.beats if sec["start"] <= t < sec["end"]]
    pads.add(a.path, [Tap(t, i % 4, 1.0, 0.1) for i, t in enumerate(beats)])
    trained = _engine(a, r)
    groups = [tuple(sorted(g)) for g in trained.tc_tape["roles"]["groups"]]

    def level(tape, g, t):
        for f in tape["fades"]:
            if tuple(sorted(f["ids"])) == g:
                k = np.array(f["keys"], float)
                return float(np.interp(t, k[:, 0], k[:, 1]))
        return 0.0

    ts = np.arange(sec["start"], sec["end"], 0.25)
    for g in groups:
        p = np.array([level(plain.tc_tape, g, t) for t in ts])
        q = np.array([level(trained.tc_tape, g, t) for t in ts])
        assert (q >= p * (1.0 - T.CALM_PULSE_DIP) - 0.02).all(), g  # (no lower than the breath between taps)
    assert sum(np.mean([level(trained.tc_tape, g, t) for t in ts]) for g in groups) > sum(
        np.mean([level(plain.tc_tape, g, t) for t in ts]) for g in groups
    )


def test_taps_on_a_calm_song_pulse_gently_in_their_rhythm():
    """Tapped pads in a calm song: the place they played breathes on each tap (a soft rise, a long fade), in the
    mood's own colour, and never darker than the song alone would be outside the dip between taps."""
    a = tune()
    a.genre = "cinematic"
    a.path = "pulse-calm.wav"
    pads.set_feel(a.path, 0.0)
    r = load_rig("tests/sets/showcase.json")
    plain = _engine(a, r)
    sec = next(s for s in plain.tc_tape["sections"] if s["end"] - s["start"] > 8)
    beats = [float(t) for t in a.beats if sec["start"] + 2 <= t < sec["end"] - 2][::2]
    pads.add(a.path, [Tap(t, 0, 1.0, 0.08) for t in beats])
    tape = _engine(a, r).tc_tape
    swings = []
    for f in tape["fades"]:
        k = np.array(f["keys"], float)
        inside = k[(k[:, 0] >= beats[0]) & (k[:, 0] <= beats[-1])]
        if len(inside) > 2 * len(beats):  # (the group that breathes on the taps)
            lv = np.array([np.interp(t + T.CALM_PULSE[0], k[:, 0], k[:, 1]) for t in beats])
            low = np.array([np.interp(t - 0.05, k[:, 0], k[:, 1]) for t in beats[1:]])
            swings.append(float(np.mean(lv[1:] - low)))
            assert len({tuple(c) for c in inside[:, 2:]}) == 1  # one colour: the mood's
    assert swings and max(swings) > 0.1  # a visible pulse on every tap


def _calm_engine(a, r, level=None):
    return Engine(a, direct(a, TimecodeDirector(), verbose=False), r, real_output=False, level=level)


def test_epic_and_the_intensity_level_drive_a_calm_songs_big_parts():
    """Calm music can be lifted: the feel past half, the operator's intensity level and a small set make the song's
    big parts swing the heads on the beat; tranquil at the plain level they only waver."""
    a = tune()
    a.genre = "cinematic"
    a.path = "lift.wav"
    r = load_rig("tests/sets/showcase.json")
    pads.set_feel(a.path, 0.0)
    calm = _calm_engine(a, r, level=2)
    assert calm.tc_tape["drive"] == 0.0
    pads.set_feel(a.path, 1.0)
    epic = _calm_engine(a, r, level=2)
    harder = _calm_engine(a, r, level=5)
    gentler = _calm_engine(a, r, level=1)
    assert gentler.tc_tape["drive"] < epic.tc_tape["drive"] < harder.tc_tape["drive"]
    assert epic.tc_tape["key"] != harder.tc_tape["key"]  # (the level writes it again)
    # the biggest phrase: the driven heads travel much further than the wavering ones, and hold on the beat
    k = int(np.argmax(harder.tc_ranks))
    t0, t1 = harder.starts[k], (harder.starts[k + 1] if k + 1 < len(harder.starts) else a.duration)
    ts = np.arange(t0 + 0.5, t1 - 0.5, 0.05)

    def travel(e):
        d = e._cinematic_head_dirs(ts, 0)
        return float(np.sum(np.linalg.norm(np.diff(d, axis=0), axis=1)))

    assert travel(harder) > 2.0 * travel(calm)
