"""The timecode program: a show written for the song ahead of time, in layers. Notes come out where they were
played; the washes carry a base that fades and follows the music bar by bar (the section names only nudge it),
the narrow heads play; hits play groups, never one light; a melody picks its group by pitch; a jump in the music
lands, with a build before it; the drop is the peak; the flash limits hold; the pause before a
drop is dark; a saved show plays again exactly as it was written."""

from pathlib import Path

import numpy as np
import pytest

from amadeus.audio import notes as notelib
from amadeus.director import direct
from amadeus.director.timecode import TimecodeDirector
from amadeus.engine import Engine
from amadeus.engine import timecode as T
from amadeus.engine.engine import program_of
from amadeus.rig.loader import load_rig
from amadeus.timecode import choreo, tape
from amadeus.timecode import score as scorelib
from tests.test_cinematic import cinematic_analysis
from tests.test_flicker import FPS, fast_cycles

SETS = sorted((Path(__file__).parent / "sets").glob("*.json"))
SR = notelib.SR


def tones(seq, length):
    x = np.zeros(int(length * SR), np.float32)
    for t, d, m in seq:
        f = 440 * 2 ** ((m - 69) / 12)
        tt = np.arange(int(d * SR)) / SR
        env = np.minimum(1, tt / 0.005) * np.exp(-tt * 1.5)
        s = int(t * SR)
        x[s : s + len(tt)] += 0.3 * env * sum(np.sin(2 * np.pi * f * h * tt) / h for h in (1, 2, 3))
    return x


def test_notes_come_out_where_they_were_played():
    pytest.importorskip("onnxruntime")  # the note model (requirements-ml.txt), not installed in CI
    seq = [(0.5, 0.4, 60), (1.2, 0.25, 64), (1.9, 1.0, 67), (3.3, 0.3, 72), (4.1, 0.6, 55)]
    seq += [(t + 6.0, d, m) for t, d, m in seq]  # past the model's first window
    got = notelib.transcribe(tones(seq, 13))
    assert len(got) == len(seq)
    for (t, d, m), gt, gd, gp in zip(seq, got.t, got.dur, got.pitch):
        assert abs(gt - t) < 0.025  # within two of the model's frames
        assert gp == m
        assert abs(gd - d) < 0.1


def test_without_the_note_model_the_score_falls_back_to_the_analysis(tmp_path, monkeypatch):
    """An engine without onnxruntime (the apps ship it; a bare install may not) still writes a timecode show: the
    melody from the analysis' onsets instead of a crash."""
    import soundfile as sf

    a = tune()
    a.path = str(tmp_path / "track.wav")
    sf.write(a.path, tones([(0.5, 0.4, 60)], 2), SR)
    monkeypatch.setattr(notelib, "available", lambda: False)
    monkeypatch.setattr(notelib, "_model", lambda: pytest.fail("the note model was asked for"))
    s = scorelib.build(a)
    assert s.lanes["lead"].source == "onsets" and len(s.lanes["lead"])


def tune(seed=3):
    """The synthetic track with a riff: the same four notes every bar, louder in the drops; and a pause before
    the big drop."""
    a = cinematic_analysis(seed)
    a.genre = "rock"
    bars = a.beats[a.downbeats]
    beat = float(np.median(np.diff(a.beats)))
    t = np.concatenate([b + beat * np.array([0, 1, 2, 3]) for b in bars])
    p = np.tile([0.1, 0.4, 0.7, 1.0], len(bars))
    a.synth_notes = (t, np.full(len(t), 0.8), p)
    drop = a.phrases[7].start
    a.pauses = np.array([[drop - 2 * beat, drop]])
    return a


@pytest.fixture(scope="module")
def show():
    a = tune()
    rig = load_rig("tests/sets/showcase.json")
    return a, rig, Engine(a, direct(a, TimecodeDirector(), verbose=False), rig, real_output=False)


def test_only_the_timecode_director_makes_a_timecode_show(show):
    a, _, e = show
    assert e.program == "timecode"
    assert program_of(a, direct(a, TimecodeDirector(), verbose=False)) == "timecode"


def by_kind(e, kind):
    return [sec for sec in e.tc_tape["sections"] if sec["kind"] == kind]


def base_level(e, t):
    k = int(t * T.GRID_HZ)
    return max((float(lv[min(k, len(lv) - 1)]) for _, lv, _ in e.tc_base), default=0.0)


def test_the_washes_carry_the_base_and_the_narrow_heads_play(show):
    _, rig, e = show
    roles = e.tc_tape["roles"]
    assert roles["wash"] and roles["beams"]
    assert not set(roles["wash"]) & set(roles["beams"])  # two jobs: the base, and the hits
    fams = e.tc_tape["families"]
    assert all(fams[k]["kind"] == "head" for k in roles["beams"])


def test_hits_play_groups_never_one_light(show):
    _, _, e = show
    groups = [set(g) for g in e.tc_tape["roles"]["groups"]]
    assert all(len(g) >= 2 for g in groups)
    for c in e.tc_tape["cues"]:
        if c["lane"] in ("lead", "chase"):
            assert len(c["ids"]) >= 2 or any(set(c["ids"]) < g for g in groups)


def test_the_melody_picks_its_group_by_pitch(show):
    a, _, e = show
    groups = [tuple(sorted(g)) for g in e.tc_tape["roles"]["groups"]]
    swells = [(groups.index(tuple(sorted(f["ids"]))), f["keys"]) for f in e.tc_tape["fades"]
              if tuple(sorted(f["ids"])) in groups]  # fmt: skip
    starts = [(k0[0], g) for g, keys in swells for k0, k1 in zip(keys, keys[1:]) if k0[1] == 0 and k1[1] > 0]
    assert len(starts) > 20  # the melody swells on the groups…
    t, _, p = a.synth_notes
    seen: dict[float, set] = {}
    for t0, g in starts:
        k = int(np.argmin(np.abs(t - t0)))
        if abs(t[k] - t0) < 0.02:
            seen.setdefault(float(p[k]), set()).add(g)
    assert all(len(g) == 1 for g in seen.values())  # a note always lights its own group
    assert len({next(iter(g)) for g in seen.values()}) >= 2  # … and the riff moves between them


def test_a_bowed_line_swells_it_never_flashes_per_note(show):
    _, _, e = show
    assert not [c for c in e.tc_tape["cues"] if c["lane"] in ("lead", "vocal", "bass")]  # (no note is a hit)
    groups = [set(g) for g in e.tc_tape["roles"]["groups"]]
    for f in (f for f in e.tc_tape["fades"] if set(f["ids"]) in groups):
        keys = np.array(f["keys"])[:, :2]
        ups = np.diff(keys[:, 1]) / np.maximum(np.diff(keys[:, 0]), 1e-6)
        assert ups.max() < 0.95 / 0.05  # fading in over at least a few frames


def landings(e):
    return [b for b in e.tc_tape["bars"] if b["hit_start"]]


def test_the_base_fades_and_only_snaps_on_at_a_landing(show):
    _, _, e = show
    snaps = [b["start"] for b in landings(e)] + [b["end"] for b in e.tc_tape["bars"] if b["riser"]]
    snaps += [c["t"] for c in e.tc_tape["cues"] if c["lane"] == "impact"]  # (dark under a stab, which lights it)
    beams = {eid for g in e.tc_tape["roles"]["groups"] for eid in g}
    for ids, lv, _ in e.tc_base:
        if set(ids) & beams:  # (the melody's swells)
            continue
        step = np.abs(np.diff(lv))
        t = np.arange(len(step)) / T.GRID_HZ
        near = np.array([any(abs(x - s_) <= 0.05 for s_ in snaps) for x in t]) | (t > e.a.duration - 0.1)
        assert step[~near].max() < 0.05  # slow fades


def test_the_base_follows_the_music_not_the_section_names(show):
    _, _, e = show
    bars = [b for b in e.tc_tape["bars"] if not b["riser"]]
    energy = np.array([b["rank"] for b in bars])
    level = np.array([base_level(e, b["end"] - 0.05) for b in bars])
    assert np.corrcoef(energy, level)[0, 1] > 0.8
    n = np.array([len(b["base"]) for b in bars])
    assert n[energy >= 0.75].mean() > n[energy < 0.3].mean()  # families join as it gets louder


def test_a_jump_in_the_music_lands_with_a_build_before_it(show):
    _, _, e = show
    first_drop = by_kind(e, "drop")[0]["start"]
    hits = landings(e)
    assert any(abs(b["start"] - first_drop) < 0.05 for b in hits)  # the music jumps there
    bars = e.tc_tape["bars"]
    for h in hits:
        k = bars.index(h)
        if k >= 4:
            before = bars[k - 4 : k]
            assert before[-1]["riser"] and all(b["chase"] for b in before[:-1])
            assert before[-1]["chase"][0] < before[0]["chase"][0]  # the beams speed up into it


def test_the_hit_lights_never_stand_still_while_music_plays(show):
    a, rig, e = show
    hit = [eid for k in e.tc_tape["roles"]["beams"] for u in e.tc_tape["families"][k]["units"] for eid in u]
    for t0 in np.arange(1.0, a.duration - 4, 4.0):  # every four seconds something on them changes
        x = np.array([[e.render(float(t))[1][i].dimmer for i in hit] for t in np.arange(t0, t0 + 4, 0.05)])
        assert np.abs(np.diff(x, axis=0)).sum(axis=1).max() > 0.2, t0


def test_a_loud_song_reads_as_loud_not_as_average():
    """A compressed song, loud from start to end (a few dB apart): its bars aren't spread from dark to bright."""
    edges = np.arange(0, 41, 2.0)
    db = np.concatenate([np.full(20 * 40, -6.0), np.full(20 * 40, -4.0)])  # 40 frames a second
    energy, audible = choreo.bar_energy(db, 40.0, edges)
    assert energy.min() > 0.5 and audible.all()


def test_the_drop_is_the_peak(show):
    _, _, e = show

    def mean(kind):
        ts = [t for sec in by_kind(e, kind) for t in np.arange(sec["start"], sec["end"], 0.25)]
        return np.mean([np.mean([s.dimmer for s in e.render(float(t))[1].values()]) for t in ts])

    assert mean("drop") > mean("groove") + 0.1
    assert mean("drop") > mean("breakdown") + 0.1


def test_the_pause_before_the_drop_is_dark(show):
    a, _, e = show
    start, drop = a.pauses[0]
    for t in np.arange(start + 0.35, drop - 0.05, 0.05):  # (the hit before it may still let go)
        assert max(s.dimmer for s in e.render(float(t))[1].values()) < 0.05, t
    assert sum(s.dimmer > 0.5 for s in e.render(float(drop) + 0.03)[1].values()) > 0  # … and the drop lands


@pytest.mark.parametrize("name", ["showcase", "concert60", "small"])
def test_no_fixture_flashes_faster_than_the_set_allows(name):
    a = tune()
    rig = load_rig(f"tests/sets/{name}.json")
    e = Engine(a, direct(a, TimecodeDirector(), verbose=False), rig, real_output=False)
    for eid, (_, items) in e.cine_events.items():  # (a strobe as fast as it strobes)
        gap = (1 / e.tc_hz if eid in e.cine_strobes and e.tc_hz > 0 else e.tc_gap) - 1e-6
        played = sorted({round(float(t0), 6) for t0, *_ in items})
        assert all(b - x >= gap for x, b in zip(played, played[1:])), eid


@pytest.mark.parametrize("name", ["showcase", "small"])
def test_no_light_flickers(name):
    a = tune()
    rig = load_rig(f"tests/sets/{name}.json")
    e = Engine(a, direct(a, TimecodeDirector(), verbose=False), rig, real_output=False)
    ts = np.arange(0, a.duration, 1 / FPS)
    frames = [e.render(float(t))[1] for t in ts]
    fastest = e.tc_gap - 0.01
    for eid in frames[0]:
        x = np.array([f[eid].dimmer for f in frames])
        assert fast_cycles(x, fastest_s=fastest) <= 0.03 * a.duration, eid


@pytest.mark.parametrize("path", SETS, ids=lambda p: p.stem)
def test_every_rig_plays_it(path):
    a = tune()
    rig = load_rig(path)
    e = Engine(a, direct(a, TimecodeDirector(), verbose=False), rig, real_output=False)
    assert e.program == "timecode"
    lit = [sum(s.dimmer > 0.05 for s in e.render(float(t))[1].values()) for t in np.arange(0, a.duration, 0.5)]
    assert max(lit) > 0
    stats = e.tc_tape["stats"]
    assert stats["impact"]["share"] == 1.0  # every drop lands
    from amadeus.engine.motion import LOW_HEAD_M
    from amadeus.rig import geometry

    for j, pos in enumerate(e.head_pos):  # a head on the floor plays up over the crowd, never at its own feet
        if geometry.over_ground(pos, e.stage) < LOW_HEAD_M:
            d = e._cinematic_head_dirs(np.arange(0.0, a.duration, 2.0), j)
            assert d[:, 2].min() > 0, e.heads[j]["id"]


def test_a_saved_show_plays_again_as_it_was_written(show, tmp_path, monkeypatch):
    a, rig, e = show
    monkeypatch.setattr(tape, "DIR", tmp_path)
    path = tape.save(tape.path_for(a.path, rig), e.tc_tape)
    edited = tape.load(path)
    edited["cues"] = [c for c in edited["cues"] if c["lane"] != "lead"]  # (as the editor would: the lead taken out)
    tape.save(path, edited)
    again = Engine(a, direct(a, TimecodeDirector(), verbose=False), rig, real_output=False)
    assert again.tc_tape["key"] == e.tc_tape["key"]
    assert not any(c["lane"] == "lead" for c in again.tc_tape["cues"])
    monkeypatch.setattr(T.TimecodeMixin, "tc_rebuild", True)  # --rebuild writes it afresh
    fresh = Engine(a, direct(a, TimecodeDirector(), verbose=False), rig, real_output=False)
    assert len(fresh.tc_tape["cues"]) == len(e.tc_tape["cues"])


def test_a_show_written_for_another_rig_is_written_again(show, tmp_path, monkeypatch):
    a, rig, e = show
    monkeypatch.setattr(tape, "DIR", tmp_path)
    stale = dict(e.tc_tape, key="something else", cues=[])
    tape.save(tape.path_for(a.path, rig), stale)
    again = Engine(a, direct(a, TimecodeDirector(), verbose=False), rig, real_output=False)
    assert len(again.tc_tape["cues"]) == len(e.tc_tape["cues"])


def test_motifs_find_a_riff_again():
    bars = np.arange(0, 17, 2.0)
    t = np.concatenate([b + np.array([0, 0.5, 1.0, 1.5]) for b in bars[:-1]])
    pitch = np.tile([60, 63, 67, 63], len(bars) - 1).astype(float)
    pitch[16:20] = [50, 50, 50, 50]  # one bar plays something else
    lane = scorelib.Lane("lead", t, np.full(len(t), 0.3), pitch, np.ones(len(t)))
    m = scorelib.motifs(lane, bars)
    assert len(set(m[:16])) == 1 and m[16] != m[0] and m[20] == m[0]


def test_white_only_lights_join_the_base_last():
    from types import SimpleNamespace

    from amadeus.timecode import choreo

    def fam(name, kind, white, floor=True, n=4):
        return {"name": name, "kind": kind, "white": white, "floor": floor, "units": [[f"{name}{i}"] for i in range(n)]}

    fams = [fam("par64", "par", True, n=8), fam("rgb", "par", False), fam("beam", "head", False, False)]
    fams[2]["beam_min"] = 3.0
    x_of = {u[0]: i / 10 for f in fams for i, u in enumerate(f["units"])}
    r = choreo.roles(SimpleNamespace(lanes={}), fams, x_of)
    assert r.wash == [1, 0] and r.white == [0]  # the colour carries the quiet parts, the white comes in late
    assert choreo.wash_level(0.4, 1, 2) == 0.0 < choreo.wash_level(0.4, 0, 2)


def test_a_deck_track_says_how_far_its_timecode_show_is(show):
    from amadeus.show import tracks

    a, rig, e = show
    shows = tracks.TrackShows(rig, "rules", Path("."))
    seen = []
    shows._step = lambda f, **kw: (seen.append(kw), tracks.TrackShows._step(shows, f, **kw))
    shows._engine("deck.wav", a, e.plan, "timecode")
    steps = [kw["timecode_step"] for kw in seen if "timecode_step" in kw]
    assert steps == [0, 1, 2, 3, 4]  # (the deck's chip: Timecode 1/4 … 4/4)
    st = shows.status["deck.wav"]
    assert st["timecode"] == "done" and st["timecode_from"] == "written"


def test_a_light_and_its_mirror_image_are_hit_together(show):
    _, _, e = show
    mirror = e._tc_mirror()
    assert mirror  # (the showcase rig has pairs)
    for c in e.tc_tape["cues"]:
        ids = set(c["ids"])
        for eid in ids:
            # a mirror image that was asked for too is in the same hit
            assert (
                mirror.get(eid) is None
                or mirror[eid] in ids
                or all(mirror[eid] not in set(g) or eid not in set(g) for g in e.tc_tape["roles"]["groups"])
            )


def test_the_heads_sway_mirrored(show):
    _, _, e = show
    xs = [float(h.get("x", 0.5)) for h in e.heads]
    mid = (min(xs) + max(xs)) / 2
    j = 0
    k = int(np.argmin([abs(x - (2 * mid - xs[j])) for x in xs]))
    assert k != j
    ts = np.linspace(10, 25, 50)
    assert not any(w["t"] - 1 < ts[-1] and w["end"] + 1 > ts[0] for w in e.tc_waves)  # (a wave runs across the rig)
    a, b = e._cinematic_head_dirs(ts, j), e._cinematic_head_dirs(ts, k)
    # their sway moves together: the change in height over time is the same on both sides
    assert np.corrcoef(np.diff(a[:, 2]), np.diff(b[:, 2]))[0, 1] > 0.9


@pytest.fixture(scope="module")
def calm():
    a = tune()
    a.genre = "cinematic"
    rig = load_rig("tests/sets/showcase.json")
    return a, rig, Engine(a, direct(a, TimecodeDirector(), verbose=False), rig, real_output=False)


def test_calm_music_has_no_hits_and_no_strobes(calm):
    _, _, e = calm
    s = e.tc_tape
    assert s["calm"]
    assert not [c for c in s["cues"] if c["lane"] in ("impact", "snare", "kick", "riser", "chase")]
    assert not any(b["hit_start"] or b["riser"] or b["snare"] or b["kick"] or b["chase"] for b in s["bars"])
    assert len(s["moves"]) == 1  # one picture: the heads wave in it


def test_calm_music_builds_gently_and_waves(calm):
    _, _, e = calm
    s = e.tc_tape
    lv = [b["level"] for b in s["bars"]]
    assert max(np.diff(lv)) <= choreo.CALM_RISE_PER_BAR + 1e-6
    groups = [tuple(sorted(g)) for g in s["roles"]["groups"]]
    waved = [f for f in s["fades"] if tuple(sorted(f["ids"])) in groups]
    assert any(b["wave"] for b in s["bars"]) and waved


def test_calm_colours_change_slowly(calm):
    _, _, e = calm
    base = np.array(e.tc_tape["fades"][0]["keys"], float)
    bar = e._tc_bar()
    for (t0, *_, r0, g0, b0), (t1, *_, r1, g1, b1) in zip(base, base[1:]):
        if t1 - t0 > 0.05:  # (a step per bar at most 1/CALM_COLOUR_BARS)
            assert max(abs(r1 - r0), abs(g1 - g0), abs(b1 - b0)) <= 1.0 / T.CALM_COLOUR_BARS + 1e-3 or t1 - t0 > bar


def test_the_level_waves_leave_a_timecode_show_alone(show):
    from amadeus.show.arc import ShowArc

    _, _, e = show
    arc = ShowArc.__new__(ShowArc)
    arc.level = 5
    arc.flash_hz = 4.0
    assert arc.wave_starts(e, 60.0) == []


def test_groups_pair_each_light_with_its_mirror_image_across_uneven_families():
    """Families of different sizes side by side (truss heads, floor heads, bars): pairing by count would join a
    light with someone else's mirror image; every group holds a light and its mirror image together."""
    x_of = {"t1": 0.1, "t2": 0.2, "t3": 0.3, "t4": 0.4, "t5": 0.6, "t6": 0.7, "t7": 0.8, "t8": 0.9,
            "f1": 0.04, "f2": 0.96, "b1": 0.17, "b2": 0.4, "b3": 0.64, "b4": 0.87, "tot": 0.25}  # fmt: skip
    truss = [["t1"], ["t2"], ["t3"], ["t4"], ["t5"], ["t6"], ["t7"], ["t8"]]
    floor = [["f1"], ["f2"]]
    bars = [["b1"], ["b2"], ["b3"], ["b4"]]
    stray = [["tot"]]
    fams = [truss, floor, bars, stray]
    units = sorted((u for f in fams for u in f), key=lambda u: x_of[u[0]])
    groups = choreo.mirrored_groups(units, x_of=x_of, families=fams)
    where = {i: g for g, ids in enumerate(groups) for i in ids}
    for a, b in [("t1", "t8"), ("t2", "t7"), ("t3", "t6"), ("t4", "t5"), ("f1", "f2"), ("b1", "b4"), ("b2", "b3")]:
        assert where[a] == where[b], (a, b, groups)
    assert sorted(where) == sorted(x_of)  # nobody left out


def test_a_fixture_not_mounted_on_the_rig_never_plays():
    from amadeus.rig.loader import load_rig_dict

    rig = load_rig_dict({"fixtures": [
        {"id": "p1", "fixture": "beamz/fuze75b-beam", "mode": "12ch", "universe": 1, "address": 1, "x": 0.3},
        {"id": "p2", "fixture": "beamz/fuze75b-beam", "mode": "12ch", "universe": 1, "address": 13, "x": 0.7,
         "_unplaced": {"x": 0.7, "y_m": 0.5}},
    ], "stage": {"width_m": 6}})  # fmt: skip
    assert [f["id"] for f in rig["fixtures"]] == ["p1"]
    assert all(e["fixture"] != "p2" and not e["id"].startswith("p2") for e in rig["elements"])


def _group_fades(s):
    groups = [tuple(sorted(g)) for g in s["roles"]["groups"]]
    return [f for f in s["fades"] if tuple(sorted(f["ids"])) in groups]


def test_calm_groups_light_up_and_dim_slowly(calm):
    _, _, e = calm
    for f in _group_fades(e.tc_tape):
        k = np.array(f["keys"], float)
        dt, dv = np.diff(k[:, 0]), np.diff(k[:, 1])
        if e.tc_tape["feel"] < T.CALM_HIT_FEEL:  # (epic: a big hit lifts a lit group at once)
            assert (dv <= dt / e._calm("up") + 2e-3).all()  # up from dark to full over this at the quickest
        assert (-dv <= dt / e._calm("down") + 2e-3).all()  # down over this


def test_calm_groups_take_over_and_change_colour_only_in_the_dark(calm):
    _, _, e = calm
    fades = _group_fades(e.tc_tape)
    assert len(fades) >= 2
    for f in fades:
        k = np.array(f["keys"], float)
        for a, b in zip(k, k[1:]):
            if (a[2:] != b[2:]).any():
                assert a[1] < 0.03  # a lit beam never changes colour
    # they take turns: some moment where one group leads and another only glows under it
    ts = np.arange(0, e.a.duration, 0.5)
    lv = np.array([np.interp(ts, *np.array(f["keys"], float)[:, :2].T) for f in fades])
    assert ((lv.max(0) > T.CALM_LEVEL[0] - 0.05) & (lv.min(0) <= T.CALM_BED[1] + 0.01)).any()


def test_calm_lights_share_one_colour_and_a_gobo_in_the_quiet(calm):
    _, _, e = calm
    fades = _group_fades(e.tc_tape)
    ts = np.arange(1, e.a.duration - 1, 0.5)
    heads = {c for m in T.CALM_MOODS for c in [tuple(round(x, 3) for x in m[1])]}
    for t in ts:  # every lit group in one of the moods' one colour, never a mix of palettes
        lit = set()
        for f in fades:
            k = np.array(f["keys"], float)
            i = max(int(np.searchsorted(k[:, 0], t, side="right")) - 1, 0)
            if np.interp(t, k[:, 0], k[:, 1]) > 0.05:
                lit.add(tuple(round(x, 3) for x in k[i, 2:]))
        assert lit <= heads and len(lit) <= 2  # (two only while one mood takes over from the next)
    assert e.tc_tape["moods"] and e.tc_tape["looks"]
    quiet = [a for a, m in e.tc_tape["moods"] if T.CALM_MOODS[m][2]]
    if quiet and e.tc_look_of:  # a quiet mood: the heads project its gobo, turning slowly
        t = quiet[0] + 12.0
        fx = {s.fx for eid, s in e._cinematic_scene(t).items() if eid in e.tc_look_of}
        assert "gobo_rotate" in fx


def test_the_feel_goes_from_tranquil_to_epic(calm):
    _, _, e = calm
    assert 0.0 <= e.tc_tape["feel"] <= 1.0
    tape = e.tc_tape
    try:
        e.tc_tape = {**tape, "feel": 0.0}
        calm_ = (e._calm("up"), e._calm("turn"), e._calm("sway_s"))
        e.tc_tape = {**tape, "feel": 1.0}
        epic = (e._calm("up"), e._calm("turn"), e._calm("sway_s"))
    finally:
        e.tc_tape = tape
    assert calm_ == (T.CALM_UP_S, T.CALM_TURN_S, T.CALM_SWAY_S)
    assert all(b < a for a, b in zip(calm_, epic))  # epic: quicker swells, quicker takeovers, quicker waves
    e.tc_feel_dial = 0.8  # the song's own dial wins over what was heard
    try:
        assert e.tc_feel == 0.8
    finally:
        del e.tc_feel_dial


def test_calm_music_has_no_blinder_slam(calm):
    _, _, e = calm
    assert all(e.blinder_level(t) == 0.0 for t in np.arange(0, e.a.duration, 0.25))


def test_calm_heads_waver_wide_and_slowly(calm):
    _, _, e = calm
    ts = np.arange(0, 40, 0.05)
    for j in range(len(e.heads)):
        d = e._cinematic_head_dirs(ts, j)
        az = np.degrees(np.arctan2(d[:, 0], d[:, 1]))
        assert np.ptp(az) > 6.0  # it moves (never frozen)…
        assert np.abs(np.diff(az)).max() < 1.0  # …and calmly (under 20°/s)


def test_a_new_section_never_blinks_the_heads(show):
    """Between phrases the heads glide into the next picture, lit; only a landing (a drop after a build) moves in
    the dark, and a section in the same picture doesn't move at all."""
    _, _, e = show
    moves = e.tc_tape["moves"]
    landings = {round(b["start"], 4) for b in e.tc_tape["bars"] if b["hit_start"]}
    for m in moves[1:]:
        assert not m["dark"] or m["t"] in landings, m
    for a, b in zip(moves, moves[1:]):
        assert b["dark"] or a["pic"] != b["pic"]  # (no move to the picture the heads are in)
    glide = [m for m in moves if m.get("glide")]
    assert glide
    j = 0
    for m in glide:  # the heads travel smoothly into it: no step in the bars before
        ts = np.arange(m["t"] - m["glide"] - 0.5, m["t"] + 0.5, 0.025)
        d = e._cinematic_head_dirs(ts, j)
        step = np.degrees(np.arccos(np.clip(np.sum(d[1:] * d[:-1], axis=1), -1, 1)))
        assert step.max() < 3.0, (m, step.max())
        assert not any(e._pre_move(float(t)) for t in ts if t < m["t"] - 0.01)


def test_a_glowing_melody_line_keeps_its_colour(show):
    """A swell that starts while the one before still glows carries on in its colour: a lit beam never runs
    through other colours (a new colour comes in the dark)."""
    _, _, e = show
    groups = [tuple(sorted(g)) for g in e.tc_tape["roles"]["groups"]]
    for f in e.tc_tape["fades"]:
        if tuple(sorted(f["ids"])) not in groups:
            continue
        k = np.array(f["keys"], float)
        for a, b in zip(k, k[1:]):
            if (np.abs(a[2:] - b[2:]) > 1e-3).any() and b[0] - a[0] < 1.0:
                assert min(a[1], b[1]) < 0.03, (a, b)


def _lead_fams():
    def fam(name, kind, beam, n=4, floor=False):
        return {"name": name, "kind": kind, "white": False, "floor": floor, "beam_min": beam,
                "units": [[f"{name}{i}"] for i in range(n)]}  # fmt: skip

    return [fam("mini", "head", 4.0, n=6), fam("mac", "head", 18.0)]


def test_the_main_character_plays_never_only_carries_the_base():
    """A wide head marked as the main character (the rig's groups): it is no longer only the base under the
    beams; it plays in groups of its own, first, and the beams stay beams."""
    from types import SimpleNamespace

    fams = _lead_fams()
    x_of = {u[0]: (i + 0.5) / len(f["units"]) for f in fams for i, u in enumerate(f["units"])}
    plain = choreo.roles(SimpleNamespace(lanes={}), fams, x_of)
    assert plain.wash == [1] and plain.beams == [0] and not plain.lead  # (without a lead: the MACs are the base)
    r = choreo.roles(SimpleNamespace(lanes={}), fams, x_of, lead={"mac0", "mac1", "mac2", "mac3"})
    assert 1 in r.beams and 0 in r.beams  # the lead plays, the minis still play
    assert r.wash == [1]  # (nothing else could carry the base: the lead does, and plays over it)
    assert r.lead and all(i.startswith("mac") for k in r.lead for i in r.groups[k])
    assert r.lead == list(range(len(r.lead)))  # its groups come first
    assert {i for g in r.groups for i in g} >= {f"mini{i}" for i in range(6)}


def test_calm_music_the_main_character_leads_every_wave(calm):
    _, _, e = calm
    t0 = e.tc_tape
    fam = t0["families"][t0["roles"]["beams"][-1]]
    lead = {i for u in fam["units"] for i in u}
    e2 = Engine(e.a, direct(e.a, TimecodeDirector(), verbose=False), e.rig, real_output=False)
    e2.lead_ids = lead
    s = e2.tc_write(e2.tc_key())
    groups = s["roles"]["groups"]
    assert set(groups[0]) <= lead  # its groups come first
    grid = np.arange(0.0, s["duration"], 0.25)

    def glow(ids):
        ks = [np.array(f["keys"], float) for f in s["fades"] if f["ids"] == ids]
        return np.max([np.interp(grid, k[:, 0], k[:, 1]) for k in ks], axis=0) if ks else np.zeros(len(grid))

    lit = grid[glow(groups[0]) > 0.05]
    assert len(lit) > 0.5 * len(grid)  # lit through the song (dark only to change colour)
    others = [g for g in groups if set(g).isdisjoint(lead)]
    assert others and glow(groups[0]).mean() > max(glow(g).mean() for g in others)  # it glows most


def _at_feel(monkeypatch, feel, genre="rock"):
    a = tune()
    a.genre = genre
    monkeypatch.setattr(T.TimecodeMixin, "tc_feel_dial", feel, raising=False)
    rig = load_rig("tests/sets/showcase.json")
    return Engine(a, direct(a, TimecodeDirector(), verbose=False), rig, real_output=False).tc_tape


def _hits_per_light(s):
    n: dict[str, int] = {}
    for c in s["cues"]:
        for i in c["ids"]:
            n[i] = n.get(i, 0) + 1
    return sum(n.values()) / max(len(n), 1) / s["duration"]


def test_a_tranquil_groove_steps_slowly_and_keeps_the_drums_off_the_rig(monkeypatch):
    """A sung ballad at Tranquil is not a club track at full force: the chase steps every half bar or slower, no
    kick or snare on the rig, no riser; Epic plays as written for the club, the middle in between."""
    calm, mid, epic = (_at_feel(monkeypatch, f) for f in (0.05, 0.5, 1.0))
    steps = lambda s: [x for b in s["bars"] for x in b["chase"]]  # noqa: E731
    assert min(steps(calm)) >= 1.0 and np.median(steps(calm)) >= 2.0
    assert not any(b["kick"] or b["snare"] or b["riser"] or b["tutti"] for b in calm["bars"])
    assert 0 < sum(b["kick"] for b in mid["bars"]) <= sum(b["kick"] for b in epic["bars"])  # (its biggest bars)
    assert np.median(steps(calm)) > np.median(steps(mid)) > np.median(steps(epic))
    assert _hits_per_light(calm) * 2 < _hits_per_light(mid) < _hits_per_light(epic)


def test_epic_is_the_show_as_written_for_the_club(monkeypatch):
    """Epic (and a club track's heard feel) changes nothing: the same cues as no feel at all."""
    epic = _at_feel(monkeypatch, 1.0, genre="house")
    heard = _at_feel(monkeypatch, None, genre="house")
    assert heard["feel"] == 1.0 and heard["cues"] == epic["cues"]


def test_a_song_is_heard_by_its_tempo():
    """Auto: a slow song is calmer than a fast one; a sung song never chases the eighths; a club track is epic."""

    class E(T.TimecodeMixin):
        tc_calm = False

        def __init__(self, bpm, genre="", form="", facts=None):
            self.a = type("A", (), {"bpm": bpm, "genre": genre, "form": form, "form_facts": facts or {}})()

    assert E(90)._tc_groove_feel() < 1 / 3 + 0.05 < E(130)._tc_groove_feel()
    assert E(150, form="song")._tc_groove_feel() < choreo.NAMES_FEEL
    assert E(90, genre="house")._tc_groove_feel() == 1.0
    assert E(90, facts={"synth_led": 0.9})._tc_groove_feel() == 1.0


def test_a_song_is_planned_by_its_parts_never_with_drops():
    """A song (its form named verses and choruses) gets those as its sections: no drops, no buildups made up from
    how loud it gets; a club track keeps the loudness names."""
    a = tune()
    club = [d.section for d in direct(a, TimecodeDirector(), verbose=False)]
    assert "drop" in club
    parts = ["intro", "verse", "chorus", "verse", "chorus", "bridge", "chorus", "chorus", "outro"]
    for p, part in zip(a.phrases, parts * len(a.phrases)):
        p.part, p.drop_score = part, 0.0
    song = direct(a, TimecodeDirector(), verbose=False)
    assert [d.section for d in song] == [p.part for p in a.phrases]
    assert {choreo.kind_of(d.section) for d in song} <= set(choreo.KINDS)


def _profile_fams():
    kind = {"kind": "head", "projects": True}
    minis = {**kind, "units": [[f"mini{k}"] for k in range(4)], "floor": False, "beam_min": 3.0}
    macs = {**kind, "units": [[f"mac{k}"] for k in range(4)], "floor": True, "beam_min": 16.0}
    pars = {"kind": "par", "units": [["par0"], ["par1"]], "floor": True, "beam_min": 25.0}
    x_of = {f"{n}{k}": (k + 0.5) / 4 for n in ("mini", "mac") for k in range(4)} | {"par0": 0.2, "par1": 0.8}
    return [minis, macs, pars], x_of


def test_wide_profile_heads_play_along_and_take_nobodys_turn():
    from types import SimpleNamespace

    fams, x_of = _profile_fams()
    r = choreo.roles(SimpleNamespace(lanes={}), fams, x_of)
    assert r.wash == [2] and not r.lead  # (the PARs carry the base, the MACs don't)
    assert sorted(r.featured) == ["mac0", "mac1", "mac2", "mac3"]
    plain = choreo.roles(SimpleNamespace(lanes={}), [fams[0], fams[2]], x_of)
    assert [[i for i in g if i.startswith("mini")] for g in r.groups] == plain.groups
    assert {i for g in r.groups for i in g if i.startswith("mac")} == set(r.featured)
    # somebody else is the main character: the MACs play beside them
    starred = choreo.roles(SimpleNamespace(lanes={}), fams, x_of, lead={f"mini{k}" for k in range(4)})
    assert 1 in starred.beams and 1 not in starred.wash
    assert all(i.startswith("mini") for i in starred.featured)


def test_a_featured_lights_cue_is_its_own():
    cues = [{"t": 1.0, "ids": ["mini0", "mac0"]}, {"t": 2.0, "ids": ["mac0"]}]
    assert [c["ids"] for c in choreo.own_cues(cues, ["mac0"])] == [["mini0"], ["mac0"], ["mac0"]]


def test_a_projected_look_changes_only_in_the_dark():
    from amadeus.timecode import projection

    lit = np.ones(2000, bool)  # 20 s at 100 Hz: dark at 5.0-5.6 and 12.0-12.1 (too short for a wheel)
    lit[500:560] = lit[1200:1210] = False
    got = projection.in_the_dark([0.0, 4.0, 11.0], lit, 100.0)
    assert [k for _, k in got] == [0, 1]
    assert 5.0 <= got[1][0] <= 5.3
    assert projection.in_the_dark([0.0, 4.0], np.ones(2000, bool), 100.0) == [(0.0, 0)]


def test_a_dark_colour_opens_and_keeps_its_hue():
    from amadeus.timecode import projection

    r, g, b = projection.lift(0.0, 0.1, 1.0)
    assert b == 1.0 and r < g < 0.6
    assert sum(w * x for w, x in zip(projection.LUMA, (r, g, b))) == pytest.approx(projection.LEVEL)
    assert projection.lift(0.0, 0.9, 1.0) == (0.0, 0.9, 1.0)  # (bright enough as it is)


def test_a_cmy_head_with_a_wheel_mixes_its_colours():
    """Its wheel is no limit: the colour the show asks for goes to the filters, not to the nearest slot."""
    from amadeus.engine.engine import Engine
    from amadeus.engine.state import State

    mixer, wheel = State(dimmer=1.0, r=0.0, g=0.9, b=1.0), State(dimmer=1.0, r=0.0, g=0.9, b=1.0)
    slots = {"color_wheel": {"slots": [{"name": "open", "rgb": [1, 1, 1]}, {"name": "red", "rgb": [1, 0, 0]}]}}
    e = _BareEngine(wheels={"mac": slots, "mini": slots}, mix_heads={"mac": None})
    Engine._finish(e, {"mac": mixer, "mini": wheel}, 0.0)
    assert (mixer.r, mixer.g, mixer.b) == (0.0, 0.9, 1.0)
    assert (wheel.r, wheel.g, wheel.b) != (0.0, 0.9, 1.0)


class _BareEngine:
    """Just enough of an engine for `_finish`: no heads to move, no smoke, no lasers."""

    program, traj, traj_n, wheel_as, lasers, dj_spots = "", {}, 2, {}, [], None

    def __init__(self, **k):
        self.__dict__.update(k)

    def _fog(self, states, t):
        pass
