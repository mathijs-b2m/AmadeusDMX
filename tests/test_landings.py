"""How drops land (amadeus/engine/landings.py): each its own way, always on the downbeat, never dark while it pounds."""

from types import SimpleNamespace

import numpy as np
import pytest

from amadeus.engine import landings
from amadeus.timecode import hard
from tests.test_astra_shows import SETS, show


def test_a_songs_drops_differ_and_songs_start_elsewhere():
    every = [landings.NAMES] * 3
    for seed in range(30):
        got = landings.draw(str(seed), every)
        assert got == landings.draw(str(seed), every) and len(set(got)) == 3
        assert got[-1] in landings.BIG
    firsts = [landings.draw(str(seed), every)[0] for seed in range(200)]
    assert set(firsts) == set(landings.NAMES)
    assert max(firsts.count(n) for n in landings.NAMES) < 60  # (none is the usual one)


def test_a_drop_takes_only_what_it_can():
    assert landings.draw("x", [("slam",)] * 3) == ["slam"] * 3


@pytest.mark.parametrize("name", landings.NAMES)
@pytest.mark.parametrize("path", SETS[:4], ids=lambda p: p.stem)
def test_every_landing_hits_on_the_downbeat(name, path, tmp_path, monkeypatch):
    e, _ = show(path, "club", tmp_path, monkeypatch)
    drop = e.landings[0][0]
    e.landings = [(t, name) for t, _ in e.landings]
    level = lambda t: max((s.dimmer for i, s in e._look(t)[1].items() if i in e.land_ring), default=0)  # noqa: E731
    beat = float(np.median(np.diff(e.beats)))
    assert level(drop + 0.03) > 0.9
    rig = [s.dimmer for i, s in e._look(drop + 0.55 * beat)[1].items() if i in e.land_ring]
    assert np.mean(np.array(rig) > 0.2) > 0.5  # …and the rig is in it within half a beat
    if name == "sweep":
        soft = [s.dimmer for i, s in e._look(drop - 1.5 * beat)[1].items() if i in e.land_ring]
        assert 0.05 < max(soft) <= landings.SWEEP_LEVEL + 0.01 and np.mean(np.array(soft) > 0.05) > 0.9
    if name in ("spotlight", "collapse") and len(set(e.land_ring_before.values())) > 2:
        lit = [sum(s.dimmer > 0.5 for s in e._look(drop - x * beat)[1].values()) for x in (1.9, 0.5, 0.1)]
        assert lit[0] >= lit[1] > 0 == lit[2]


def test_a_drop_never_goes_dark_between_its_notes(tmp_path, monkeypatch):
    e, ts = show(SETS[0], "club", tmp_path, monkeypatch)
    drop = next(b for b in e.tc_tape["read"]["blocks"] if b["role"] == "drop")
    assert drop["heads"] == "hook"
    heads = set(e.tc_tape["heads"])
    for t in ts[(ts > drop["t"] + 0.05) & (ts < drop["end"] - 0.2)]:
        if not any(a - 0.1 <= t <= b + 0.1 for a, b in e.tc_tape["read"]["riff"]):
            assert max(s.dimmer for i, s in e.render(float(t))[1].items() if i in heads) > 0.2, t


@pytest.mark.parametrize("quiet", [True, False])
def test_a_blackout_in_a_drop_needs_a_gap_in_the_music(quiet):
    beats = np.arange(0.0, 20.0, 0.5)
    b = lambda t, end, role: {"t": t, "end": end, "role": role, "colour": "red", "accent": "gold", "heads": "hook",  # noqa: E731
                              "washes": "kicks", "strobes": "off", "move": "still"}  # fmt: skip
    r = {"hook": {"plays": "none"}, "blocks": [b(0.0, 8.0, "build"), b(8.0, 12.0, "drop"), b(12.0, 20.0, "drop")],
         "shots": [{"t": 7.5, "end": 8.0, "do": "blackout"}, {"t": 10.0, "end": 10.5, "do": "blackout"}]}  # fmt: skip
    roles = SimpleNamespace(groups=[["h1"], ["h2"]], wash=[], featured=[])
    got = hard.Writer(r, roles, [], [], {}, beats, beats[::4], 20.0, 0.0, quiet=lambda a, b: quiet).write()
    assert got["darks"] == ([[7.5, 8.0], [10.0, 10.5]] if quiet else [[7.5, 8.0]])
    bed = [k for f in got["fades"] for k in f["keys"] if k[0] > 8.1 and k[0] < 19.9]
    assert quiet or min(k[1] for k in bed) >= hard.BED  # (the same colour goes on: no seam between the blocks)


def test_the_sweep_ends_where_the_drop_stands(tmp_path, monkeypatch):
    """All beams turn the same way across the room, slowly, and are in the drop's place before it hits."""
    monkeypatch.setattr(landings, "draw", lambda seed, options: ["sweep"] * len(options))
    e, _ = show(SETS[0], "club", tmp_path, monkeypatch)
    drop, beat = e.landings[0][0], e._beat_s()
    ts = np.arange(drop - 3 * beat, drop, 0.02)
    turned = []
    for j in range(len(e.heads)):
        d = e._cinematic_head_dirs(np.append(ts, drop + 0.4), j)
        assert np.degrees(np.arccos(np.clip(d[-2] @ d[-1], -1, 1))) < 3.0  # (there already)
        steps = np.degrees(np.arccos(np.clip((d[1:-1] * d[:-2]).sum(1), -1, 1))) / 0.02
        turned.append((float(np.degrees(np.arccos(np.clip(d[0] @ d[-2], -1, 1)))), steps.max()))
    assert np.median([a for a, _ in turned]) > 10  # it is a sweep …
    assert np.median([v for _, v in turned]) < 90  # … and a gentle one


@pytest.mark.parametrize("name", landings.NAMES)
def test_regular_shows_land_the_same_ways(name, monkeypatch):
    from amadeus.director import RuleDirector, direct
    from amadeus.engine import Engine
    from amadeus.rig.groups import head_groups, laser_list
    from amadeus.rig.loader import load_rig
    from tests.synthetic import synthetic_analysis

    monkeypatch.setattr(landings, "draw", lambda seed, options: [name] * len(options))
    rig, a = load_rig(next(p for p in SETS if p.stem == "showcase")), synthetic_analysis()
    e = Engine(a, direct(a, RuleDirector(head_groups(rig), laser_list(rig), False), verbose=False), rig)
    assert e.landings and not e.program
    beat = e._beat_s()
    lit = lambda t: np.array([s.dimmer for i, s in e._look(t)[1].items() if i in e.land_ring])  # noqa: E731
    for drop, _ in e.landings:
        assert lit(drop + 0.03).max() > 0.9
        assert np.mean(lit(drop + 0.55 * beat) > 0.3) > 0.8
        assert lit(drop - 0.1 * beat).max() == 0 or name == "whiteout"
        if name == "sweep":
            assert 0.2 < lit(drop - beat).max() <= landings.SWEEP_LEVEL + 0.01
        elif name in landings.BEFORE:
            assert lit(drop - 0.6 * beat).max() > 0.3


def test_a_strobe_drop_opens_with_one_white_flash(tmp_path, monkeypatch):
    e, _ = show(SETS[0], "club", tmp_path, monkeypatch)
    e.landings = [(t, "strobe") for t, _ in e.landings]
    drop, beat = e.landings[0][0], e._beat_s()
    slow = set(e.wheel_heads) | set(e.mix_heads)  # (no wheel or filter moves in the light: these keep their colour)
    for x in np.arange(0.05, landings.FLASH_BEATS, 0.1):
        now = e._look(drop + x * beat)[1]
        for eid in e.land_ring:
            s = now[eid]
            assert s.dimmer > 0.9 and s.gate == 1 and s.strobe_hz == 0
            assert eid in slow or min(s.r, s.g, s.b) == 1.0
    assert any(e._look(drop + 0.75 * beat)[1][eid].strobe_hz > 0 for eid in e.land_ring)
    assert all(e._look(drop + 1.6 * beat)[1][eid].strobe_hz == 0 for eid in e.land_ring)


BEATS = np.arange(0, 60, 0.5)


def low_end(hit: float, pickup: float = 0.0, under: float = 6.0) -> np.ndarray:
    """10 values a second: quiet, a `pickup` this long and this far `under` the drop, then the drop."""
    t = np.arange(0, 60, 0.1) + 0.01
    return np.where(t >= hit, 40.0, np.where(t >= hit - pickup, 40.0 - under, 20.0))


@pytest.mark.parametrize("hit, pickup, lands", [
    (20.0, 0.0, 20.0),  # where it was written
    (21.5, 0.0, 21.5),  # Shot Me Down: three beats later
    (19.5, 0.0, 19.5),  # …and its second drop a beat earlier
    (18.0, 0.0, 18.0),  # Sandstorm: a whole bar earlier
    (20.0, 1.0, 20.0),  # Macacoa: a softer pickup before it is not the drop
    (26.0, 0.0, 20.0),  # too far away to be this drop
])  # fmt: skip
def test_a_written_drop_starts_where_the_low_end_comes_in(hit, pickup, lands):
    assert hard.struck(20.0, BEATS, low_end(hit, pickup), 10.0) == pytest.approx(lands)


def written(kicks, strobes="off", grid=False, opens="intro"):
    """A song with 20 s before its drop (at 24 s), whose heads play the melody."""
    beats = np.arange(0.0, 40.0, 0.5)
    b = lambda t, end, role, heads, **k: {"t": t, "end": end, "role": role, "colour": "red", "accent": "gold",  # noqa: E731
        "heads": heads, "washes": "glow", "strobes": "off", "move": "sweep", **k}  # fmt: skip
    r = {"hook": {"plays": "none"}, "shots": [{"t": 9.0, "end": 9.5, "do": "burst"}], "blocks": [
        b(0.0, 10.0, opens, "glow"), b(10.0, 20.0, "break", "beams", accent="cyan"), b(20.0, 24.0, "build", "ladder"),
        b(24.0, 32.0, "drop", "hook"), b(32.0, 40.0, "drop", "hook", strobes=strobes)]}  # fmt: skip
    roles = SimpleNamespace(groups=[["h1"], ["h2"]], wash=[], featured=[])
    lanes = {"kick": SimpleNamespace(t=np.asarray(kicks, float), s=np.ones(len(kicks)))}
    w = hard.Writer(r, roles, [], [], lanes, beats, beats[::4], 40.0, 0.0, quiet=lambda a, b: False, grid=grid)
    return w.write()


def glow(got: dict, t: float) -> float:
    rows = [np.array(f["keys"]) for f in got["fades"] if "h1" in f["ids"]]
    return max(float(np.interp(t, k[:, 0], k[:, 1], left=0.0, right=0.0)) for k in rows)


FOUR = np.arange(24.0, 40.0, 0.5)


@pytest.mark.parametrize(("kicks", "strobes", "grid", "pulses"), [
    (FOUR, "off", False, True),
    (FOUR, "bar", False, False),  # the strobes mark the beat there
    (FOUR[::4], "off", False, False),  # no kick there: no pulse
    (FOUR[::3], "off", True, True),  # hardstyle: the grid plays what the detector lost
])  # fmt: skip
def test_you_see_the_kick_of_a_drop_without_strobes(kicks, strobes, grid, pulses):
    got = written(kicks, strobes, grid)
    lifts = [glow(got, t + 0.04) - glow(got, t - 0.04) for t in np.arange(25.0, 31.0, 0.5)]
    assert min(lifts) > 0.4 if pulses else max(np.abs(lifts)) < 0.01
    assert min(glow(got, t) for t in np.arange(24.1, 31.9, 0.02)) >= hard.BED - 0.01


def test_a_song_that_opens_without_a_beat_opens_calm():
    got = written(FOUR)
    ts = np.arange(0.0, 19.0, 0.05)
    assert not [c for c in got["cues"] if c["t"] < 19.9] and not [q for q in got["strobes"] if q["t"] < 19.9]
    assert np.abs(np.diff([glow(got, t) for t in ts])).max() / 0.05 < 0.6  # (nothing blinks)
    el = np.array(got["motion"]["el"])[: int(19 / got["motion"]["step"])]
    assert np.abs(np.diff(el)).max() / got["motion"]["step"] < 6.0  # degrees a second
    assert got["motion"]["sway"][int(5 / got["motion"]["step"])] == hard.OPEN_SWAY[0]


def test_a_song_with_a_beat_in_its_intro_keeps_it():
    got = written(np.arange(0.0, 40.0, 0.5))
    assert [q for q in got["strobes"] if q["t"] < 19.9]
