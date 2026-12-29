"""Dubstep's wobble: heard where a bass's filter opens and closes over a sub that sounds on, and nowhere else; the
heads play it with their tilt alone, lit, landing on the wubs, in four variations."""

import numpy as np
import pytest

from amadeus.audio import wobble as heard
from amadeus.director import direct
from amadeus.director.timecode import TimecodeDirector
from amadeus.engine import Engine
from amadeus.engine.motion import DEFAULT_MOTION, MOTION_FPS
from amadeus.rig import geometry
from amadeus.rig.loader import load_rig
from amadeus.timecode import tape
from amadeus.timecode import wobble as W
from tests.test_timecode import tune

SR = 22050


def bass(times, length, sweep=0.12, sub=True):
    """A saw bass on 55 Hz, its filter opening at `times`: over `sweep` seconds, or at once (a chopped note)."""
    t = np.arange(int(length * SR)) / SR
    cut = np.full(len(t), 80.0)
    for k, on in enumerate(times):
        end = times[k + 1] if k + 1 < len(times) else on + 0.3
        rise = np.clip((t - (on - sweep)) / max(sweep, 1e-3), 0, 1)
        fall = np.clip((end - sweep - 0.03 - t) / 0.06, 0, 1)
        cut = np.maximum(cut, 80.0 * (4000.0 / 80.0) ** np.minimum(rise, fall))
    x = np.zeros(len(t))
    for h in range(2, 90):
        x += np.sin(2 * np.pi * 55 * h * t) / h / (1 + (55 * h / cut) ** 6)
    on = 1.0 if sub else (cut > 100)
    return (0.3 * x * (cut > 85) + 0.5 * on * np.sin(2 * np.pi * 55 * t)).astype(np.float32)


@pytest.mark.parametrize("gap", [0.34, 0.2])
def test_a_wobble_is_heard_on_its_wubs(gap):
    times = 2.0 + gap * np.arange(12)
    runs = heard.runs(bass(times, 8, sweep=0.35 * gap), SR)
    assert len(runs) == 1
    got = np.array(runs[0])
    assert len(got) >= 10
    early = np.array([times[np.argmin(np.abs(times - g))] - g for g in got])  # open to the ear before the very top
    assert abs(np.median(early)) < 0.08 and np.ptp(early) < 0.04


def test_chopped_notes_are_no_wobble():
    times = 2.0 + 0.34 * np.arange(12)
    assert heard.runs(bass(times, 8, sweep=0.0, sub=False), SR) == []
    assert heard.runs(np.zeros(3 * SR, np.float32), SR) == []


def test_only_dubstep_wobbles(tmp_path, monkeypatch):
    from amadeus.audio import stems

    a = tune()
    a.path = str(tmp_path / "x.wav")
    (tmp_path / "x.wav").write_bytes(b"x")
    x = bass(2.0 + 0.34 * np.arange(12), 8)
    monkeypatch.setattr(stems, "cached_part", lambda p, name: x if name == "bass" else np.zeros_like(x))
    assert heard.wobbles(a) == []  # (rock)
    a.genre = "dubstep"
    assert len(heard.wobbles(a)) == 1
    monkeypatch.setattr(stems, "cached_part", lambda p, name: None)  # not separated yet
    assert heard.wobbles(a) == []


def test_the_variations_take_turns_where_the_wobble_breaks():
    down = np.arange(0, 60, 2.0)
    runs = [list(2.1 + 6 * k + 0.33 * np.arange(7)) for k in range(8)]
    plan = W.plan(runs, down)
    assert [s["move"] for s in plan[:5]] == ["groups", "cross", "together", "pairs", "groups"]
    assert sum(len(s["at"]) for s in plan) == 56
    long = W.plan([list(2.1 + 0.33 * np.arange(60))], down)  # one without a break changes too, in the end
    assert len({s["move"] for s in long}) >= 2
    assert all(len(s["at"]) >= W.MIN_WUBS for s in long + plan)


def test_who_goes_up_and_who_goes_down():
    xs = [0.1, 0.3, 0.7, 0.9]
    ps = W.places(xs)
    way = {m: [W.part(m, *p, 2) for p in ps] for m in W.MOVES}
    assert [w[1] for w in way["groups"]] == [0, 1, 1, 0]  # mirrored pairs, against each other
    assert [w[1] for w in way["cross"]] == [0, 0, 1, 1]  # the halves against each other, aimed across
    assert way["cross"][0][0] > 0 > way["cross"][3][0]
    assert len(set(way["together"])) == 1
    assert way["pairs"][0] == way["pairs"][1] != way["pairs"][2] == way["pairs"][3]
    two = W.places([0.2, 0.8])
    assert W.part("groups", *two[0], 1)[1] != W.part("groups", *two[1], 1)[1]


def test_beeps_are_no_wobble():
    """Clean notes over a sub, opening as slowly as a filter does: thin lines, not a wobble (Bass Head 0:28, 2:45)."""
    t = np.arange(8 * SR) / SR
    level = np.zeros(len(t))
    for on in 2.0 + 0.34 * np.arange(12):
        level = np.maximum(level, np.clip((t - on + 0.1) / 0.1, 0, 1) * np.clip((on + 0.15 - t) / 0.05, 0, 1))
    beeps = level * (np.sin(2 * np.pi * 660 * t) + 0.3 * np.sin(2 * np.pi * 1980 * t))
    x = (0.3 * beeps + 0.5 * np.sin(2 * np.pi * 55 * t)).astype(np.float32)
    assert heard.runs(x, SR) == []


def test_every_head_plays_every_wub_as_far_as_it_gets():
    at = [0.0, 0.35, 0.7, 0.87, 1.04, 1.39]  # eighths and sixteenths
    for vmax, acc in ((700, 4000), W.motor({"tilt_speed_dps": 160, "accel_dps2": 800}), (140, 700)):
        goals, deg = W.keys(at, 0, vmax, acc)
        assert len(goals) == len(at) and W.MIN_DEG <= deg <= W.MAX_DEG
        assert all(-1 <= g[1] <= 1 for g in goals)
        way = np.sign(np.diff([g[1] for g in goals]))
        assert list(way) == [-1, 1, -1, 1, -1]  # up and down in turn
        leaves = [g[0] for g in goals]
        assert leaves == sorted(leaves) and all(a <= b for a, b in zip(leaves, at))
    bar = {"tilt_speed_dps": 140, "accel_dps2": 700}
    assert W.motor(bar, True) == (140, 700) < W.motor(bar)


@pytest.fixture(scope="module", params=["showcase", "small", "fuze24"])
def shows(request, tmp_path_factory):
    a = tune()
    beat = float(np.median(np.diff(a.beats)))
    bars = a.beats[a.downbeats]
    runs = [list(bars[k] + beat / 2 * np.arange(10)) for k in range(16, 32, 4)]
    with pytest.MonkeyPatch.context() as m:
        m.setattr(tape, "DIR", tmp_path_factory.mktemp("shows"))
        m.setattr(heard, "wobbles", lambda a: runs)
        return Engine(a, direct(a, TimecodeDirector(), verbose=False), load_rig(f"tests/sets/{request.param}.json"))


def test_the_heads_wobble_with_their_tilt_alone_and_stay_lit(shows):
    e = shows
    assert [s["move"] for s in e.tc_wob] == list(W.MOVES)
    for s in e.tc_wob:
        swings = []
        for j, h in enumerate(e.heads):
            pan_range, tilt_range, *_ = geometry._ranges(*e.head_fx[j])
            pan, tilt = e.traj[h["id"]]
            k = slice(int(s["at"][1] * MOTION_FPS), int(s["at"][-1] * MOTION_FPS))
            assert np.ptp(pan[k]) * pan_range < 6, (s["move"], h["id"])
            swings.append(np.ptp(tilt[k]) * tilt_range)
            if pan_range:  # a snap: its top speed is well over that of the same move at the careful motor figures
                motion, swing = e.head_fx[j][1].get("motion", DEFAULT_MOTION), np.ptp(tilt[k]) * tilt_range
                acc = motion.get("tilt_accel_dps2", motion["accel_dps2"])
                careful = min(motion["tilt_speed_dps"], np.sqrt(acc * swing))
                assert np.abs(np.diff(tilt[k])).max() * tilt_range * MOTION_FPS > 1.4 * careful, h["id"]
        assert np.median(swings) >= 0.7 * W.MIN_DEG and min(swings) > 4
        colours = set()
        for t in np.arange(s["at"][0] + 0.02, s["at"][-1], 0.05):
            states = e.render(float(t))[1]
            assert all(states[h["id"]].dimmer > 0.95 and states[h["id"]].gate == 1 for h in e.heads)
            first = states[e.heads[0]["id"]]
            colours.add((round(first.r, 2), round(first.g, 2), round(first.b, 2)))
        assert len(colours) == 1


def test_a_show_without_a_wobble_is_the_show_it_was():
    a = tune()
    e = Engine(a, direct(a, TimecodeDirector(), verbose=False), load_rig("tests/sets/small.json"))
    assert e.tc_wob == [] and "wobble" not in e.tc_tape
    assert not [c for c in e.tc_tape["cues"] if c["lane"] == "wobble"]
