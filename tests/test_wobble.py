"""Dubstep's wobble: heard where a bass's filter opens and closes over a sub that sounds on, and nowhere else; the
heads play it in four variations: tilting, lit, where their motors can; the light jumping between them where not."""

import numpy as np
import pytest

from amadeus.audio import wobble as heard
from amadeus.director import direct
from amadeus.director.timecode import TimecodeDirector
from amadeus.engine import Engine, landings
from amadeus.engine.motion import MOTION_FPS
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


def quick(n):
    return {"tilt_speed_dps": n, "accel_dps2": 20 * n}


def cast(who, gap_s=0.214, move="groups", limit=0.0):
    at = [k * gap_s for k in range(9)]
    segments = [{"move": move, "at": at, "t": at[0], "end": at[-1] + W.TAIL_S}]
    W.cast(segments, who, limit)
    return segments[0]


def test_a_head_snaps_where_it_can_and_the_light_jumps_where_it_cannot():
    slow = {"tilt_speed_dps": 160, "accel_dps2": 800}
    eighths, quarters = [0, 0.214, 0.428, 0.642], [0, 0.43, 0.86]
    assert W.way(eighths, slow, False) == "jump" and W.way(eighths, slow, True) == "turns"
    assert W.way(quarters, slow, False) == W.way(quarters, slow, True) == "snap"
    assert W.way(eighths, quick(400), False) == "snap"
    alone = cast([("a", 0.5, slow, False)])
    assert alone["how"]["a"][0] == "snap" and not alone["lit"]


@pytest.mark.parametrize("move", W.MOVES)
@pytest.mark.parametrize("xs", [[0.1, 0.9], [0.5, 0.5, 0.5], [0.1, 0.4, 0.6, 0.9], [k / 11 for k in range(12)]])
def test_the_light_is_always_on_somewhere_and_jumps_on_every_wub(move, xs):
    slow = {"tilt_speed_dps": 160, "accel_dps2": 800}
    s = cast([(f"h{k}", x, slow, False) for k, x in enumerate(xs)], move=move)
    height = {n: h[2] for n, h in s["how"].items()}
    assert [a for a, _, _ in s["lit"]] == s["at"]
    assert all(b == a for (_, b, _), (a, _, _) in zip(s["lit"], s["lit"][1:])) and s["lit"][-1][1] == s["end"]
    for (_, _, was), (_, _, now) in zip(s["lit"], s["lit"][1:]):
        assert was and now and not set(was) & set(now)
        assert {height[n] for n in was}.isdisjoint(height[n] for n in now)
    assert {n for _, _, who in s["lit"] for n in who} == set(height)  # everybody plays
    assert {min(height.values()), max(height.values())} == {0, 1}


def test_a_flash_limit_leaves_jumps_out():
    slow = {"tilt_speed_dps": 160, "accel_dps2": 800}
    s = cast([("a", 0.1, slow, False), ("b", 0.9, slow, False)], gap_s=0.107, limit=1 / 3)
    for n in "ab":
        on = [a for a, _, who in s["lit"] if n in who]
        assert np.diff(on).min() >= 1 / 3
    assert {a for a, _, _ in s["lit"]} <= set(s["at"])


def test_lamps_tilt_in_turn_on_every_second_wub():
    slow = {"tilt_speed_dps": 160, "accel_dps2": 800}
    # (the lamps all in one ring of the whole rig: still two groups among themselves)
    s = cast([("a", 0.1, slow, False), ("b", 0.9, slow, False), ("m1", 0.45, slow, True), ("m2", 0.55, slow, True)])
    assert s["how"]["m1"][0] == s["how"]["m2"][0] == "turns" and not any("m1" in who for *_, who in s["lit"])
    groups = [s["how"][n][2] for n in ("m1", "m2")]
    assert sorted(groups) == [0, 1]
    first, second = (W.in_turn(s["at"], g)[1:] for g in (0, 1))
    assert sorted(first + second) == s["at"][1:]
    wide, far = (W.keys(at, 0, *W.motor(slow))[1] for at in (s["at"], W.in_turn(s["at"], 0)))
    assert far >= 2 * wide


def wobbling_show(rig, tmp, spread=0.5):
    a = tune()
    beat = float(np.median(np.diff(a.beats)))
    bars = a.beats[a.downbeats]
    runs = [list(bars[k] + spread * beat * np.arange(round(5 / spread))) for k in range(16, 32, 4)]
    with pytest.MonkeyPatch.context() as m:
        m.setattr(tape, "DIR", tmp)
        m.setattr(heard, "wobbles", lambda a: runs)
        return Engine(a, direct(a, TimecodeDirector(), verbose=False), rig)


@pytest.fixture(scope="module", params=["showcase", "small", "fuze24"])
def shows(request, tmp_path_factory):
    return wobbling_show(load_rig(f"tests/sets/{request.param}.json"), tmp_path_factory.mktemp("shows"))


def tilts(e, j, a, b):
    """(how far head j turns, how far it tilts, its fastest tilt) from a to b."""
    pan_range, tilt_range, *_ = geometry._ranges(*e.head_fx[j])
    pan, tilt = (x[int(a * MOTION_FPS) : int(b * MOTION_FPS)] for x in e.traj[e.heads[j]["id"]])
    return np.ptp(pan) * pan_range, np.ptp(tilt) * tilt_range, np.abs(np.diff(tilt)).max() * tilt_range * MOTION_FPS


def one_colour(e, s):
    """Every head keeps its colour, lit or dark, until its last light goes out: no wheel turns between two jumps."""
    at = np.arange(s["at"][0] + 0.02, s["at"][-1], 0.05)
    states = [(t, e.render(float(t))[1]) for t in at]
    for j, h in enumerate(e.heads):
        me = e._motor_owner(j)
        until = max((b for _, b, who in s["lit"] if me in who), default=s["end"])
        mine = [st[h["id"]] for t, st in states if t < until]
        if len({(round(q.r, 2), round(q.g, 2), round(q.b, 2)) for q in mine}) > 1:
            return False
    return True


def drop_hit(e, t):
    """Is this a drop's first hit? The whole rig is in it, also where the bass wobbles from its first beat on."""
    return any(0 <= t - drop < landings.FULL_BEATS * e.beat_info(t)[2] for drop, _ in e.landings)


def test_the_light_jumps_between_heads_that_stand_still(shows):
    e = shows
    assert [s["move"] for s in e.tc_wob] == list(W.MOVES)
    jumped = hits = 0
    for s in e.tc_wob:
        for j, h in enumerate(e.heads):
            how, *_ = s["how"][e._motor_owner(j)]
            if how != "jump":
                continue
            jumped += 1
            turn, tilt, fastest = tilts(e, j, s["at"][1], s["at"][-1])
            assert turn < 6 and tilt < 12 and fastest < 60, (s["move"], h["id"])
        for t, end, who in s["lit"]:
            for at in (t + 0.02, (t + end) / 2):
                states = e.render(float(at))[1]
                hit = drop_hit(e, at)
                hits += hit
                for j, h in enumerate(e.heads):
                    if s["how"][e._motor_owner(j)][0] == "jump" and (at > t + 0.04 or e._motor_owner(j) in who):
                        full = 0.95 * (e.rig["safety"]["master"] if hit else 1)
                        on = hit or e._motor_owner(j) in who
                        assert (states[h["id"]].dimmer > full) == on, (s["move"], h["id"], at)
        assert one_colour(e, s)
    assert jumped and hits


def test_heads_standing_at_eye_height_stay_lit(tmp_path):
    """A standing beam is moved clear of the audience's eyes: in them the engine would black it out."""
    e = wobbling_show(load_rig("tests/sets/concert60.json"), tmp_path)
    for s in e.tc_wob:
        for t, end, who in s["lit"]:
            states = e.render((t + end) / 2)[1]
            assert all(states[h["id"]].dimmer > 0.95 for j, h in enumerate(e.heads) if e._motor_owner(j) in who)


def test_slow_wubs_and_strobe_free_sets_tilt_lit(tmp_path):
    rig = load_rig("tests/sets/showcase.json")
    slow = wobbling_show(rig, tmp_path / "a", 1.0)
    rig = load_rig("tests/sets/showcase.json")
    rig["safety"]["strobe_free"] = True
    free = wobbling_show(rig, tmp_path / "b")
    for e, ways in ((slow, {"snap"}), (free, {"turns", "snap"})):
        for s in e.tc_wob:
            assert {h[0] for h in s["how"].values()} <= ways and not s["lit"]
            for j, h in enumerate(e.heads):
                turn, tilt, fastest = tilts(e, j, s["at"][1], s["at"][-1])
                assert turn < 6 and tilt > 4 and fastest > 60, (s["move"], h["id"])
            for t in np.arange(s["at"][0] + 0.02, s["at"][-1], 0.05):
                states = e.render(float(t))[1]
                assert all(states[h["id"]].dimmer > 0.95 and states[h["id"]].gate == 1 for h in e.heads)
            assert one_colour(e, s)
    assert any(h[0] == "turns" for s in free.tc_wob for h in s["how"].values())


def test_a_show_without_a_wobble_is_the_show_it_was():
    a = tune()
    e = Engine(a, direct(a, TimecodeDirector(), verbose=False), load_rig("tests/sets/small.json"))
    assert e.tc_wob == [] and "wobble" not in e.tc_tape
    assert not [c for c in e.tc_tape["cues"] if c["lane"] == "wobble"]
