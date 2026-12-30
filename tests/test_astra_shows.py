"""Timecode shows written from GPT-6.3 Astra's reading (amadeus/timecode/reading.py), beside Amadeus' own: what it
says plays on what we measured, on every kind of rig; what it holds back isn't given away; and without it, or with the
setting off, nothing changes."""

import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
import soundfile as sf

from amadeus.director import direct
from amadeus.director.timecode import TimecodeDirector
from amadeus.engine import Engine
from amadeus.engine import wheels as W
from amadeus.rig.loader import load_rig
from amadeus.timecode import hard, reading, tape
from tests.test_cinematic import cinematic_analysis
from tests.test_timecode import SR, tones

SETS = sorted((Path(__file__).parent / "sets").glob("*.json"))
FPS = 40


def club(a):
    d = a.beats[a.downbeats]
    n = len(d)
    at = lambda f: float(d[int(f * n)]) + 0.3  # noqa: E731  (heard late: put back on the bar)
    b = lambda t, role, c, acc, heads, washes, strobes, move: dict(  # noqa: E731
        start_s=t, role=role, heard="", colour=c, accent=acc, heads=heads, washes=washes, strobes=strobes,
        move=move, why="",
    )  # fmt: skip
    return {
        "story": "s", "held_back": "white", "hook": {"heard": "", "plays": "lead"}, "doubts": "",
        "blocks": [
            b(0.0, "intro", "blue", "cyan", "solo", "glow", "off", "still"),
            b(at(0.15), "groove", "blue", "cyan", "chase", "pump", "off", "wave"),
            b(at(0.3), "build", "uv", "ice", "ladder", "snare", "off", "rise"),
            b(at(0.4), "build", "uv", "ice", "ladder", "ladder", "ladder", "still"),
            b(at(0.5), "drop", "blue", "cyan", "hook", "kicks", "off", "snap"),
            b(at(0.65), "break", "gold", "gold", "beams", "glow", "off", "circle"),
            b(at(0.8), "drop", "red", "white", "strobe", "strobe", "bar", "split"),
        ],
        "shots": [{"t_s": at(0.5) - 1.0, "do": "blackout", "beats": 1, "why": ""},
                  {"t_s": at(0.9), "do": "white_hit", "beats": 1, "why": ""}],
    }  # fmt: skip


def calm(a):
    m = lambda t, role, tension, leads, colour, pose: dict(  # noqa: E731
        start_s=t, role=role, heard="", tension=tension, density=tension, leads=leads, colour=colour, beams="open",
        pose=pose, motion=0.4, why="")  # fmt: skip
    d = a.duration
    return {
        "story": "s", "held_back": "gold", "doubts": "",
        "voices": [{"id": "V1", "instrument": "cello", "register": "low"},
                   {"id": "V2", "instrument": "violin", "register": "high"}],
        "themes": [], "swells": [], "rhythms": [], "moments": [],
        "movements": [m(0.0, "opening", 0.1, ["V1"], "night", "low"), m(d * 0.4, "build", 0.6, ["V2"], "sea", "open"),
                      m(d * 0.6, "climax", 1.0, ["V1", "V2"], "gold", "raised"),
                      m(d * 0.85, "ending", 0.1, ["V1"], "moon", "low")],
    }  # fmt: skip


def show(path, kind, tmp_path, monkeypatch, by="astra"):
    a = cinematic_analysis(3)
    a.genre = "edm" if kind == "club" else "cinematic"
    a.genre_facts = {"groove": 0.9 if kind == "club" else 0.1}
    wav = tmp_path / "track.wav"
    sf.write(wav, tones([(0.5, 0.4, 60)], 2), SR)
    a.path = str(wav)
    monkeypatch.setattr(tape, "DIR", tmp_path / "shows")
    monkeypatch.setattr(reading.astra, "CACHE", tmp_path / "astra")
    monkeypatch.setattr(reading, "only", by)
    file = reading.cache_file(wav, kind)
    file.parent.mkdir(exist_ok=True)
    file.write_text(json.dumps(club(a) if kind == "club" else calm(a)), encoding="utf-8")
    e = Engine(a, direct(a, TimecodeDirector(), verbose=False), load_rig(path))
    return e, np.arange(0.0, a.duration - 0.2, 1 / FPS)


@pytest.mark.parametrize("kind", ["club", "calm"])
@pytest.mark.parametrize("path", SETS, ids=lambda p: p.stem)
def test_it_plays_on_every_rig(path, kind, tmp_path, monkeypatch):
    e, ts = show(path, kind, tmp_path, monkeypatch)
    assert e.tc_tape["by"] == "astra"
    frames = [e.render(float(t))[1] for t in ts]
    top = [max(max(s.dimmer, s.white) for s in f.values()) for f in frames]
    assert max(top) > 0.7 and np.isfinite(top).all()
    for eid, w in e.wheel_heads.items():  # no colour wheel turns in a lit beam
        sent = [w.index((f[eid].r, f[eid].g, f[eid].b)) for f in frames]
        busy = -1.0
        for k in range(1, len(sent)):
            if sent[k] != sent[k - 1]:
                busy = ts[k] + W.travel_s(len(w.slots), w.slot_s, sent[k - 1], sent[k]) - 1 / W.TRACE_FPS
            if 1.0 < ts[k] < busy:  # (a song's first moment finds its first colour, in every timecode show)
                assert max(frames[k][eid].dimmer, frames[k][eid].white) <= W.DARK, f"{eid} at {ts[k]:.2f}"


def test_the_first_drop_keeps_what_is_held_back(tmp_path, monkeypatch):
    e, ts = show(SETS[0], "club", tmp_path, monkeypatch)
    blocks = e.tc_tape["read"]["blocks"]
    first, last = (b for b in blocks if b["role"] == "drop")
    downs = e.downbeat_times
    assert all(np.min(np.abs(downs - b["t"])) < 0.01 for b in blocks[1:])
    lit = lambda b: [s for t in ts if b["t"] < t < b["end"] - 0.2 for s in e.render(float(t))[1].values()  # noqa: E731
                     if s.dimmer > 0.3]  # fmt: skip
    white = lambda s: min(s.r, s.g, s.b) > 0.9  # noqa: E731
    assert not any(white(s) or s.strobe_hz for s in lit(first))
    assert any(white(s) for s in lit(last)) and any(s.strobe_hz for s in lit(last))


def test_the_blackout_runs_into_the_drop_and_the_build_climbs_once(tmp_path, monkeypatch):
    e, _ = show(SETS[0], "club", tmp_path, monkeypatch)
    drop = next(b for b in e.tc_tape["read"]["blocks"] if b["role"] == "drop")
    a, b = next((a, b) for a, b in e.tc_tape["darks"] if b <= drop["t"] + 0.01)
    assert abs(b - drop["t"]) < 0.01
    e.landings = []  # (the show as written: how a drop lands goes over it, test_landings.py)
    dark = e.render((a + b) / 2)[1]
    assert max(max(s.dimmer, s.white) for s in dark.values()) == 0
    heads = set(e.tc_tape["heads"])
    played = sorted(e.tc_tape["strobes"], key=lambda s: (s["t"], s["div"]))
    climb = [s["div"] for s in played if s["t"] < drop["t"] and heads & set(s["ids"])]
    assert climb == sorted(climb) and climb[-1] == 8


def test_strobe_free_and_the_flash_limit_hold(tmp_path, monkeypatch):
    raw = json.loads(SETS[0].read_text(encoding="utf-8"))
    raw.setdefault("safety", {}).update({"limit_flashes": True, "max_flash_hz": 3})
    path = tmp_path / "limited.json"
    path.write_text(json.dumps(raw), encoding="utf-8")
    e, ts = show(path, "club", tmp_path, monkeypatch)
    frames = [e.render(float(t))[1] for t in ts]
    for eid in e.tc_tape["heads"]:
        assert max(f[eid].strobe_hz for f in frames) <= 3 + 1e-6
        on = np.array([f[eid].lit for f in frames]) > 0.4
        ups = ts[1:][on[1:] & ~on[:-1]]
        assert not len(ups) > 4 or (ups[4:] - ups[:-4]).min() >= 1.0  # never five in a second


def test_amadeus_own_show_stays_beside_it(tmp_path, monkeypatch):
    ours, _ = show(SETS[0], "club", tmp_path, monkeypatch, by="amadeus")
    assert "by" not in ours.tc_tape and ours.tc_reading is None
    show(SETS[0], "club", tmp_path, monkeypatch)
    assert len(list((tmp_path / "shows").glob("*.timecode.json"))) == 2
    again, _ = show(SETS[0], "club", tmp_path, monkeypatch, by="amadeus")
    assert again.tc_from == "saved" and again.tc_tape["cues"] == ours.tc_tape["cues"]


def test_the_contracts_name_what_the_writers_play():
    for name in ("HEAD_PLAYS", "WASH_PLAYS", "STROBE_PLAYS", "MOVES", "SHOTS", "CLUB_COLOURS"):
        assert getattr(reading, name)
    assert set(hard.SHOT_BEATS) == set(reading.SHOTS)
    text = reading.prompt("club") + reading.prompt("calm")
    assert "{" not in text and "start_s" not in text and "t_s" not in text


@pytest.mark.parametrize("kind", ["club", "calm"])
def test_the_answers_short_names_become_ours(kind):
    from amadeus.audio import astra

    a = cinematic_analysis(3)
    said = club(a) if kind == "club" else calm(a)
    said["moments" if kind == "calm" else "shots"] = [{"t_s": 3.0, "do": "blackout", "beats": 1}]
    assert reading.received(astra.renamed(said, reading.NAMES)) == said
    assert "why" not in json.dumps(reading.contract(kind)) and "start_s" not in json.dumps(reading.contract(kind))


@pytest.mark.parametrize("answers", [True, False])
def test_live_the_own_show_plays_until_astra_has_answered(answers, tmp_path, monkeypatch, capsys):
    import threading

    from amadeus.show.tracks import SHOW_PIECE, TrackShows

    e, _ = show(SETS[0], "club", tmp_path, monkeypatch)
    reading.cache_file(Path(e.a.path), "club").unlink()
    asked, again = [], []

    def get(a, tell=None):
        asked.append(a.path)
        if not answers:
            raise ValueError("no credits remaining")

    monkeypatch.setattr(reading, "get", get)
    shows = TrackShows(load_rig(SETS[0]), "rules", tmp_path)
    shows.timecoded["song.mp3"] = True
    assert shows.wanted("song.mp3") == SHOW_PIECE
    monkeypatch.setattr(shows, "retrain", lambda file: again.append(file) or True)
    for _ in range(2):  # (asked once a track, however often its show is written)
        shows._let_astra_write("song.mp3", e.a)
        for t in threading.enumerate():
            if t.name == "astra-score":
                t.join(5)
    assert asked == [e.a.path]
    assert shows._written_by("song.mp3", e) == "astra"
    e.tc_reading = None
    assert shows._written_by("song.mp3", e) == "amadeus"
    shows.scoring["song.mp3"] = True
    assert shows._written_by("song.mp3", e) == "listening"
    monkeypatch.setattr(reading, "only", "amadeus")
    assert shows._written_by("song.mp3", e) == ""
    assert again == (["song.mp3"] if answers else [])
    assert answers or "Amadeus' own stays" in capsys.readouterr().out


def test_its_own_phrases_go_to_the_apps(tmp_path, monkeypatch):
    from amadeus.show import feed

    for kind, roles in (("club", {"drop", "break"}), ("calm", {"climax"})):
        e, _ = show(SETS[0], kind, tmp_path, monkeypatch)
        hello = json.loads(feed.hello(e.a, e.plan, e.rig, None, title="t", director="d", read=e.tc_read))
        got = hello["written"]
        assert len(hello["plan"]) == len(e.plan) and roles <= {p["role"] for p in got}
        assert got[0]["start"] == 0 and all(p["end"] == q["start"] for p, q in zip(got, got[1:]))
        assert all(p["source"] == "astra" and p["rows"] and p["colours"] for p in got)
    own, _ = show(SETS[0], "club", tmp_path, monkeypatch, by="amadeus")
    assert own.tc_read is None


def test_phrases_cut_finer_than_the_movements(tmp_path, monkeypatch):
    a = cinematic_analysis(3)
    r = calm(a)
    p = lambda t, light: dict(start_s=t, heard="x", leads=["V2"], energy=6, light=light, heads="rise")  # noqa: E731
    starts = np.arange(0.0, a.duration - 2, 4.0)
    r["phrases"] = [p(float(t), light) for t, light in zip(starts, list(reading.PHRASE_LIGHT) * 20)]
    monkeypatch.setattr(reading.astra, "CACHE", tmp_path)
    read = reading.align(r, a)
    got = read["phrases"]
    assert len(got) >= len(starts) and {m["t"] for m in read["movements"]} <= {q["t"] for q in got}
    assert all(q["end"] - q["t"] >= reading.PHRASE_MIN_S - 0.01 for q in got)
    assert all(read["movements"][q["of"]]["t"] <= q["t"] < read["movements"][q["of"]]["end"] for q in got)


def test_a_breath_before_the_climax_never_swallows_it(tmp_path, monkeypatch):
    a = cinematic_analysis(3)
    r = calm(a)
    at = r["movements"][2]["start_s"]
    r["movements"].insert(2, {**r["movements"][0], "start_s": at - 0.7, "role": "stillness"})
    roles = [m["role"] for m in reading.align(r, a)["movements"]]
    assert roles == ["opening", "build", "climax", "ending"]


def test_the_heads_play_the_crowd_and_climb_only_where_it_builds(tmp_path, monkeypatch):
    """Low over the crowd (they hung at the ceiling half the show); up in a build and as a drop hits."""
    e, _ = show(SETS[0], "club", tmp_path, monkeypatch)
    m = e.tc_motion
    blocks = e.tc_tape["read"]["blocks"]
    at = np.arange(len(m["el"])) * m["step"]
    tops = {}
    for k, b in enumerate(blocks):
        end = blocks[k + 1]["t"] if k + 1 < len(blocks) else e.a.duration
        on = (at > b["t"] + 3.0) & (at < end - 0.3)
        if on.any():
            tops.setdefault(b["role"], []).append(float(m["el"][on].max()))
    assert "build" in tops and max(tops["build"]) > 25
    assert all(max(v) <= 17 for role, v in tops.items() if role != "build"), repr(tops)
    j = next(j for j, p in enumerate(e.head_pos) if p[2] > 2.5)
    calm = next(b["t"] for b in blocks if b["role"] not in ("build", "drop") and b["move"] not in ("rise", "sink"))
    d = e._cinematic_head_dirs(np.arange(calm + 0.5, calm + 1.5, 0.1), j)
    assert (d[:, 2] < 0).all()  # (down on the crowd)


@pytest.mark.parametrize("move", ["snap", "split", "cross", "rise", "still"])
@pytest.mark.parametrize("off", [0.00003, -0.00003], ids=["before", "after"])
def test_a_drop_of_one_bar_finds_its_bar_line(move, off):
    """A block's start is rounded, the bar line it stands on isn't: a hair before it, the line is still the drop's."""
    beats = np.arange(0.0, 20.0, 0.5) + 0.0003
    beats[16] -= off  # the drop's bar line, one side of its rounded start …
    beats[20] += off  # … and the next block's on the other
    downs = beats[::4]
    at = [round(float(downs[k]), 4) for k in (0, 4, 5, 9)]
    blocks = [{"t": a, "end": b, "role": role, "move": m}
              for a, b, role, m in zip(at, at[1:], ("build", "drop", "drop"), ("rise", move, "split"))]  # fmt: skip
    roles = SimpleNamespace(groups=[["h1"], ["h2"]], wash=[], featured=[])
    m = hard.Writer({"blocks": blocks}, roles, [], [], {}, beats, downs, 20.0, 0.0).motion()
    el = np.array(m["el"])
    assert np.isfinite(el).all()
    assert el[int((at[1] + 1.0) / m["step"])] == pytest.approx(hard.DROP_UP[1])  # its first bar goes up …
    assert el[int((at[2] + 1.0) / m["step"])] < 0  # … then the beams come down on the crowd


def test_a_calm_show_hangs_over_the_crowd_and_only_its_biggest_swell_goes_up():
    from amadeus.timecode import scored

    part = {"t": 0.0, "end": 120.0, "pose": "open", "motion": 0.4}
    swells = [{"t": t, "peak": t + 8.0, "strength": x, "curve": "even"} for t, x in ((10.0, 0.5), (60.0, 1.0))]
    r = {"movements": [part], "themes": [], "phrases": [{"t": 0.0, "heads": "stay"}], "silences": [], "swells": swells}
    m = scored.motion(r, 120.0, 0.5)
    el, at = np.array(m["el"]), np.arange(len(m["el"])) * m["step"]
    assert el[at < 9].max() < -10 and el[(at > 10) & (at < 30)].max() < 0
    assert el[(at > 60) & (at < 75)].max() > 12 and np.abs(np.diff(el)).max() < 2.5  # (it climbs, never jumps)
