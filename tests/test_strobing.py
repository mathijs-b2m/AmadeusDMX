"""Strobing as an operator plays it: the build's ladder (1/4 → 1/8 → 1/16 → 1/32, the last two on the fixtures' strobe
channels), the gentle colour strobe, gobos strobing, and the flash limit as an opt-in setting."""

import json
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from amadeus.director import RuleDirector, direct
from amadeus.dmx import flashlimit
from amadeus.engine import Engine
from amadeus.engine import strobing as S
from amadeus.library import fixtures as fxlib
from amadeus.library import strobe
from amadeus.rig.groups import head_groups, laser_list
from amadeus.rig.loader import load_rig
from tests.synthetic import synthetic_analysis

SETS = sorted((Path(__file__).parent / "sets").glob("*.json"))
SHOWCASE = Path(__file__).parent / "sets" / "showcase.json"


@pytest.fixture(scope="module")
def track():
    return synthetic_analysis()


def _engine(track, path=SHOWCASE, edit=None, **safety):
    rig = load_rig(path)
    rig["safety"].update(safety)
    plan = direct(track, RuleDirector(head_groups(rig), laser_list(rig), bool(rig.get("screen"))), verbose=False)
    if edit:
        plan = [edit(d) for d in plan]
    return Engine(track, plan, rig), rig


def _build(e):
    return next(d for d in e.plan if e._into_drop(d) and d.section == "buildup")


def _channel_values(rig, states):
    """Per fixture: the values its strobe channels play (only those away from their quiet default)."""
    out = {}
    for fx in rig["fixtures"]:
        if not fxlib.patched(fx):
            continue
        buf = bytearray(512)
        fxlib.patch(buf, fx, states, 1.0)
        for off, c in enumerate(fxlib.channels(fxlib.get(fx["fixture"]), fx["mode"])):
            if "strobe_range" in c and buf[fx["address"] - 1 + off] != c.get("default"):
                out.setdefault(fx["id"], []).append(buf[fx["address"] - 1 + off])
    return out


# ------------------------------------------------------------ the setting


def test_no_flash_limit_unless_it_is_switched_on(tmp_path):
    flashlimit.use(tmp_path / "flash-limit.json")
    try:
        assert strobe.fast({}) and strobe.flash_hz({}) == strobe.DIMMER_MAX_HZ
        assert strobe.fast({"max_flash_hz": 3, "allow_fast_strobe": False})  # (what sets stored before: no limit)
        flashlimit.save(True, 3)
        assert not strobe.fast({}) and strobe.flash_hz({}) == 3
        assert strobe.fast({"limit_flashes": False})  # a set saying so itself wins
        assert strobe.flash_hz({"limit_flashes": True, "max_flash_hz": 4}) == 4
        assert strobe.flash_hz({"strobe_free": True}) == 0 and not strobe.fast({"strobe_free": True})
        assert json.loads((tmp_path / "flash-limit.json").read_text()) == {"on": True, "max_flash_hz": 3.0}
    finally:
        flashlimit.use(Path(str(tmp_path)) / "none.json")


# ------------------------------------------------------------ the build's ladder


def test_a_build_climbs_quarters_eighths_sixteenths_thirty_seconds(track):
    e, _ = _engine(track)
    d = _build(e)
    bar = 4 * e._beat_s()
    n = round((d.end - d.start) / bar)
    notes = [e.build_notes(d, d.start + (k + 0.5) * bar) for k in range(n)]
    assert notes[: n // 2] == [0] * (n // 2)  # the first half builds without it
    climbed = [x for x in notes if x]
    assert climbed == sorted(climbed) and set(climbed) == set(S.LADDER)  # 1/4, 1/8, 1/16, 1/32, in that order
    assert notes[-1] == 8  # the last bar in 1/32s


def test_the_top_of_the_build_strobes_on_the_strobe_channels(track):
    e, rig = _engine(track)
    d = _build(e)
    bar = 4 * e._beat_s()
    t = d.end - 0.6 * bar  # the 1/32 rung, before the breath of darkness before the drop
    states = e.render(t)[1]
    strobes = [x["id"] for x in rig["elements"] if x["kind"] == "strobe"]
    on = [eid for eid in e.strobe_reach if eid not in e.uplight_ids and eid not in e.strobe_base]
    assert strobes and all(strobe.on_channel(states[eid].strobe_hz) for eid in strobes)
    base = [eid for eid in e.strobe_base if eid in e.strobe_reach]
    assert base and not any(states[eid].strobe_hz for eid in base)  # the base layer keeps the kick: not all of it
    assert all(strobe.on_channel(states[eid].strobe_hz) and states[eid].dimmer > 0.6 for eid in on)
    assert all(min(states[eid].r, states[eid].g, states[eid].b) > 0.95 for eid in on)  # white
    played = _channel_values(rig, states)
    assert len(played) >= 0.8 * len({x["fixture"] for x in rig["elements"] if x["id"] in on})
    t8 = d.end - 2.5 * bar  # the 1/8 rung: on the dimmer, on the beat
    assert all(not strobe.on_channel(e.render(t8)[1][eid].strobe_hz) for eid in strobes)


def test_a_dimmer_without_a_strobe_channel_strobes_at_most_its_fastest(track):
    e, rig = _engine(track)
    d = _build(e)
    ts = np.arange(d.end - 4 * e._beat_s(), d.end - e._beat_s(), 1 / 400)
    on = np.array([e.grid_flash(float(t), 8)[0] for t in ts]) > 0
    starts = ts[1:][on[1:] & ~on[:-1]]
    assert len(starts) > 4 and np.diff(starts).min() >= 1 / strobe.DIMMER_MAX_HZ - 0.005


@pytest.mark.parametrize("path", SETS, ids=lambda p: p.stem)
def test_the_flash_limit_holds_the_whole_ladder(track, path):
    e, rig = _engine(track, path, limit_flashes=True, max_flash_hz=4)
    d = _build(e)
    for t in np.arange(d.start, d.end, 1 / 40):
        st = e.render(float(t))[1]
        assert all(s.strobe_hz <= 4 + 1e-6 for s in st.values())
        assert not _channel_values(rig, st)  # every strobe channel quiet: the dimmers flash, on the beat


def test_strobe_free_keeps_the_strobes_dark_in_the_build(track):
    e, rig = _engine(track, strobe_free=True)
    d = _build(e)
    for t in np.arange(d.end - 2 * 4 * e._beat_s(), d.end, 0.05):
        st = e.render(float(t))[1]
        assert all(s.strobe_hz == 0 for s in st.values())


def test_a_roll_strobes_on_the_channels_from_its_sixteenths(track):
    from tests.test_rolls import rolled

    a, first, drop = rolled.__wrapped__()
    rig = load_rig(SHOWCASE)
    plan = direct(a, RuleDirector(head_groups(rig), laser_list(rig), bool(rig.get("screen"))), verbose=False)
    e = Engine(a, plan, rig)
    period = 60 / 128
    sixteenths = next(j for j in range(first, len(a.roll)) if a.roll[j] == 4)
    t = float(a.beats[sixteenths]) + 0.3 * period
    st = e.render(t)[1]
    chan = [eid for eid in e.roll_lights if eid in e.strobe_reach and st[eid].strobe_hz > 0]
    assert chan and all(abs(st[eid].strobe_hz - 4 / e._beat_s()) < 0.01 for eid in chan)
    quarters = float(a.beats[first]) + 0.3 * period  # the quarter notes: on the dimmer, hit by hit
    assert all(s.strobe_hz == 0 for s in e.render(quarters)[1].values() if s.dimmer > 0.3)


# ------------------------------------------------------------ the gentle strobe


@pytest.mark.parametrize("path", SETS, ids=lambda p: p.stem)
def test_a_phrase_now_and_then_shimmers_dimmed_in_its_colour(track, path):
    e, rig = _engine(track, path)
    shimmer = [d for d in e.plan if e.shimmer_kind(d)]
    assert 1 <= len(shimmer) <= len(e.plan) // S.SHIMMER_EVERY + 1
    d = shimmer[0]
    bar = 4 * e._beat_s()
    t = d.start + (S.SHIMMER_BLOCK - 1.5) * bar  # the last two bars of its first eight
    st = e.render(t)[1]
    lights = [eid for eid in e.shimmer_units[e.shimmer_kind(d)] if st[eid].dimmer > 0]
    assert lights and all(strobe.on_channel(st[eid].strobe_hz) for eid in lights)
    assert all(st[eid].white == 0 and st[eid].dimmer <= S.SHIMMER_LEVEL + 1e-6 for eid in lights)
    assert _channel_values(rig, st)
    plain = e.render(d.start + 1.5 * bar)[1]  # the rest: plain
    assert not any(strobe.on_channel(plain[eid].strobe_hz) for eid in lights)


def test_gobos_shimmer_on_the_heads(track):
    e, rig = _engine(track, edit=lambda d: replace(d, beam_fx="gobo_rotate", head_light="steady"))
    d = next(d for d in e.plan if e.shimmer_kind(d))
    assert e.shimmer_kind(d) == "head"
    st = e.render(d.start + (S.SHIMMER_BLOCK - 1.5) * 4 * e._beat_s())[1]
    heads = [eid for eid in e.shimmer_units["head"] if st[eid].strobe_hz > 0]
    assert heads and all(st[eid].fx == "gobo_rotate" for eid in heads)


def test_no_shimmer_with_the_flash_limit_or_strobe_free(track):
    for safety in ({"limit_flashes": True}, {"strobe_free": True}):
        e, _ = _engine(track, **safety)
        assert not any(e.shimmer_kind(d) for d in e.plan)


def test_heads_strobe_a_drop_on_the_beat_with_short_bursts_on_their_channel(track):
    from amadeus.engine import looks as L

    e, rig = _engine(
        track, SETS[0], edit=lambda d: replace(d, head_light="strobe", grouping="unison", layer_split="none")
    )
    drop = next(d for d in e.plan if d.section == "drop")
    bar = 4 * e._beat_s()
    heads = [x["id"] for x in rig["elements"] if x["kind"] == "head"]
    bars = int((drop.end - drop.start) / bar + 0.25)
    lead = next(h for h in heads if h not in e.strobe_base)
    burst = [k for k in range(bars) if strobe.on_channel(e.render(drop.start + (k + 0.5) * bar)[1][lead].strobe_hz)]
    assert burst == [k for k in range(bars) if k % L.HEAD_BURST_BARS == L.HEAD_BURST_BARS - 1]  # one bar in eight
    st = e.render(drop.start + (L.HEAD_BURST_BARS - 0.5) * bar)[1]
    playing = [h for h in heads if h not in e.strobe_base]
    assert e.strobe_base and len(playing) >= len(heads) // 2 - 1  # a heads-only rig: every other pair keeps the kick
    assert all(strobe.on_channel(st[h].strobe_hz) for h in playing) and _channel_values(rig, st)
    assert not any(st[h].strobe_hz for h in e.strobe_base)
    beat = e.render(drop.start + 1.5 * bar)[1]  # elsewhere: on the beat, on the dimmer
    assert all(0 < beat[h].strobe_hz <= 1 / e._beat_s() + 1e-6 for h in playing) and not _channel_values(rig, beat)


def test_the_real_strobe_in_a_long_build_is_a_bar_each(track):
    e, _ = _engine(track)
    d = _build(e)
    bar = 4 * e._beat_s()
    long = replace(d, start=d.end - 32 * bar)
    fast = [k for k in range(32) if e.build_notes(long, long.start + (k + 0.5) * bar) >= 4]
    assert fast == [30, 31]
