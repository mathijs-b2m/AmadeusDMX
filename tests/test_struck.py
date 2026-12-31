"""The sounds the beat grid knows nothing of: a hit that speeds up into a blur, and a synth chopped into triplets on its
own. Found where they are and nowhere else; every hit is seen, and it is dark in between."""

import numpy as np
import pytest

from amadeus.audio import chops as choplib
from amadeus.audio import speedup as speeduplib
from amadeus.director import direct
from amadeus.director.timecode import TimecodeDirector
from amadeus.engine import Engine
from amadeus.rig.loader import load_rig
from amadeus.timecode import struck, tape
from tests.test_timecode import tune

SR = 22050


def struck_at(times, length, ring=0.08):
    """A bright stab at each time."""
    rng = np.random.default_rng(1)
    stab = rng.normal(size=int(0.4 * SR)) * np.exp(-np.arange(int(0.4 * SR)) / (ring * SR))
    x = np.zeros(int(length * SR) + len(stab))
    for t in times:
        x[int(t * SR) : int(t * SR) + len(stab)] += stab
    return (0.2 * x[: int(length * SR)]).astype(np.float32)


def bouncing(start=2.0, gap=1.3, shorter=0.94, last=0.09):
    out = [start]
    while gap > last:
        out.append(out[-1] + gap)
        gap *= shorter
    return np.array(out)


def test_a_hit_that_speeds_up_is_followed_hit_by_hit():
    times = bouncing()
    found = speeduplib.find(struck_at(times, times[-1] + 2, ring=0.03), SR)
    assert len(found) == 1
    at = np.array(found[0]["at"])
    near = np.abs(times[:, None] - at[None]).min(1)
    assert (near[:-4] < 0.02).all()


def test_a_roll_on_the_grid_and_a_steady_beat_are_no_speed_up():
    beat = 0.48
    roll = np.concatenate(
        [2 + beat * np.arange(8), 2 + beat * (8 + np.arange(16) / 2), 2 + beat * (16 + np.arange(32) / 4)]
    )
    assert speeduplib.find(struck_at(roll, 14, ring=0.03), SR) == []
    assert speeduplib.find(struck_at(1 + beat * np.arange(30), 16), SR) == []


def test_only_triplets_with_the_drums_out_are_chops():
    beat = 0.48
    beats = np.arange(0, 20, beat)
    steps = [k for k in range(48) if k % 8 not in (2, 5)]  # (some left out)
    times = 2.4 + beat / 3 * np.array(steps)
    x = struck_at(times, 14)
    quiet = np.zeros_like(x)
    found = choplib.find(x, quiet, SR, beats)
    assert len(found) == 1
    assert np.abs(times[:, None] - np.array(found[0]["at"])[None]).min(1).max() < 0.03
    assert choplib.find(x, struck_at(np.arange(0, 13, beat), 14), SR, beats) == []  # a kick under it
    sixteenths = struck_at(2.4 + beat / 4 * np.array(steps), 14)
    assert choplib.find(sixteenths, quiet, SR, beats) == []


def test_the_blur_flashes_once_per_hit():
    at = bouncing()
    (b,) = struck.blurs({"speedups": [{"at": at.tolist(), "end": at[-1] + 1}], "chops": []})
    for t in [q[0] for q in b["hz"]][:-1]:
        since, _ = struck.flashes(b["hz"], t + 0.004, 99.0)
        assert since < 0.02
    assert [q[1] for q in b["hz"]] == sorted(q[1] for q in b["hz"]) and b["hz"][-1][1] <= struck.MAX_HZ


@pytest.fixture(scope="module", params=["showcase", "small", "fuze24"])
def show(request, tmp_path_factory):
    a = tune()
    at = bouncing(start=12.03)
    end = float(at[-1]) + 1.5
    first = end + 0.9
    cut = first + 0.17 * np.array([k for k in range(36) if k % 8 not in (2, 5)])
    ups = [{"at": at.tolist(), "end": end}]
    chops = [{"at": cut.tolist(), "s": [1.0] * len(cut), "off": (cut + 0.1).tolist()}]
    with pytest.MonkeyPatch.context() as m:
        m.setattr(tape, "DIR", tmp_path_factory.mktemp("shows"))
        m.setattr(speeduplib, "speedups", lambda a: ups)
        m.setattr(choplib, "chops", lambda a: chops)
        m.setattr(Engine, "_tc_groove_feel", lambda self: 1.0)
        e = Engine(a, direct(a, TimecodeDirector(), verbose=False), load_rig(f"tests/sets/{request.param}.json"))
    return e, at, end, cut


def lights(e, t):
    out = e.render(float(t))[1]
    ups = set(e.uplight_ids or ())
    return {i: s.dimmer * s.gate for i, s in out.items() if i not in ups}


def test_every_hit_is_seen_and_the_silence_is_dark(show):
    e, at, end, cut = show
    slow = [t for t, g in zip(at, np.diff(at)) if g >= struck.STROBE_GAP_S]
    for t in [*slow, *cut]:
        assert max(lights(e, t + 0.015).values()) > 0.9, t
    for t, g in zip(at, np.diff(at)):
        if g > 0.4:  # …and let go before the next
            assert max(lights(e, t + 0.9 * g).values()) < 0.1, t
    for t in np.arange(end + 0.1, cut[0] - 0.05, 0.1):
        assert max(lights(e, t).values()) < 0.05, t


def test_it_grows_from_a_few_lights_to_a_strobe(show):
    e, at, end, _ = show
    lit = [sum(v > 0.5 for v in lights(e, t + 0.015).values()) for t in at[:-1]]
    k = int(np.flatnonzero(np.diff(at) < struck.JOIN_S[1])[0])
    assert lit[k] >= lit[0] and lit[k] > 0.5 * len(e.tc_tape["roles"]["groups"])
    hz = [max(s.strobe_hz for s in e.render(float(t))[1].values()) for t in (at[0] + 0.01, at[-6], end - 0.1)]
    assert hz[0] == 0 and 6 <= hz[1] <= hz[2] <= struck.MAX_HZ


def test_the_flash_limit_holds():
    a = tune()
    at = bouncing(start=12.03)
    rig = load_rig("tests/sets/small.json")
    rig["safety"]["max_flash_hz"] = 3
    rig["safety"]["limit_flashes"] = True
    with pytest.MonkeyPatch.context() as m:
        m.setattr(speeduplib, "speedups", lambda a: [{"at": at.tolist(), "end": float(at[-1]) + 1}])
        e = Engine(a, direct(a, TimecodeDirector(), verbose=False), rig)
    last: dict[str, float] = {}
    for c in e.tc_tape["cues"]:
        if c["lane"] == "struck":
            for i in c["ids"]:
                assert c["t"] - last.get(i, -9) >= 1 / 3 - 1e-3
                last[i] = c["t"]
    assert max(s.strobe_hz for s in e.render(float(at[-1]))[1].values()) <= 3.01


def test_a_song_that_speeds_up_for_minutes_is_no_single_moment():
    """Eric Prydz' Opus: its plucks come closer together all through the three minutes of its intro."""
    times = [1.0]
    while times[-1] < 95:
        times.append(times[-1] + 0.45 * (0.1 / 0.45) ** (times[-1] / 95))
    assert not speeduplib.find(struck_at(times, 97, ring=0.02), SR)
