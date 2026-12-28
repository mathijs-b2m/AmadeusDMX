"""Astra's shows start in parts: what there is of an answer plays while the rest still comes in (audio/astra.py,
`Growing`; timecode/reading.py, `load`; show/tracks.py, `_part_plays`)."""

import json
import threading
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import pytest

from amadeus.audio import astra
from amadeus.director import astra as D
from amadeus.engine import Engine
from amadeus.show.tracks import PART_AHEAD_S, TrackShows
from amadeus.timecode import reading
from tests.test_astra_live import answer, live, settle  # noqa: F401 (a fixture)
from tests.test_astra_shows import SETS, calm, club, show
from tests.test_cinematic import cinematic_analysis


def nested(r: dict, kind: str) -> dict:
    """A reading as Astra gives it: part by part, all that happens in each, in short names."""
    r = json.loads(json.dumps(r))
    parts = r["blocks" if kind == "club" else "movements"]
    ends = [*(p["start_s"] for p in parts[1:]), 1e9]
    if kind == "calm":
        r["returns"] = [{"id": th["id"], **x} for th in r["themes"] for x in th.pop("returns")]
    for name in reading.INSIDE["blocks" if kind == "club" else "movements"]:
        rows, at = r.pop(name, []), "t_s" if name in reading.SENT_AT else "start_s"
        for p, end in zip(parts, ends):
            p[name] = [x for x in rows if p["start_s"] <= x[at] < end]
    return astra.renamed(r, reading.NAMES)


def rich(a) -> dict:
    r, d = calm(a), a.duration
    r["themes"] = [
        {
            "id": "T1",
            "heard": "",
            "pose": "wide",
            "returns": [
                {"start_s": 1.0, "end_s": d * 0.2, "voices": ["V1"]},
                {"start_s": d * 0.5, "end_s": d * 0.6, "voices": ["V2"]},
            ],
        }
    ]
    r["swells"] = [{"start_s": d * 0.1, "peak_s": d * 0.2, "end_s": d * 0.3, "strength": 7, "curve": "late",
                    "after": "hit", "voices": ["V1"]}]  # fmt: skip
    r["phrases"] = [{"start_s": float(t), "heard": "x", "leads": ["V2"], "energy": 6, "light": "grow", "heads": "rise"}
                    for t in np.arange(0.0, d - 2, 4.0)]  # fmt: skip
    r["rhythms"] = [
        {"start_s": d * 0.4, "end_s": d * 0.8, "voices": ["V1"], "bpm_start": 90, "bpm_end": 90, "drive": 5}
    ]
    r["moments"] = [{"t_s": d * 0.6, "kind": "hit", "strength": 9, "ring_s": 1.0, "voices": ["V1"]}]
    return r


def test_a_growing_answer_gives_whole_rows_only():
    said = {
        "idea": {"about": 'a "quote" }], \\ end'},
        "looks": [{"id": "A"}],
        "blocks": [{"at": 1.5, "in": [{"x": 1}]}, {"at": 12}],
    }
    text = json.dumps(said)
    for step in (1, 7, 1000):
        g, got = astra.Growing(), []
        for k in range(0, len(text), step):
            got += [x] if (x := g.add(text[k : k + step])) else []
        assert g.text == text and got[-1] == said
        if step == 1:
            assert [len(x.get("blocks", [])) for x in got] == [0, 1, 2] and "looks" in got[0]


@pytest.mark.parametrize("kind", ["club", "calm"])
def test_an_answer_part_by_part_is_the_same_reading(kind):
    a = cinematic_analysis(3)
    said = club(a) if kind == "club" else rich(a)
    got = reading.received(nested(said, kind))
    assert json.dumps(got, sort_keys=True) == json.dumps(json.loads(json.dumps(said)), sort_keys=True)


@pytest.mark.parametrize("kind", ["club", "calm"])
def test_part_of_a_score_plays_the_same_so_far_and_never_goes_dark_after(kind, tmp_path, monkeypatch):
    monkeypatch.setattr(reading, "PART_MIN_S", 0.0)
    whole, ts = show(SETS[0], kind, tmp_path, monkeypatch)
    a, path = whole.a, Path(whole.a.path)
    text = json.dumps(nested(club(a) if kind == "club" else rich(a), kind))
    file, parts = reading.cache_file(path, kind), []
    file.write_text(json.dumps(reading.received(json.loads(text))), encoding="utf-8")
    whole = Engine(a, whole.plan, whole.rig)
    file.unlink()
    g = astra.Growing()
    for k in range(0, len(text), 9):
        if (so_far := g.add(text[k : k + 9])) and (r := reading.so_far(so_far)):
            parts.append(r)
    assert [p["until"] for p in parts] == sorted(p["until"] for p in parts) and len(parts) >= 3
    part = parts[len(parts) // 2]
    before = set((tmp_path / "shows").iterdir())
    reading._write(reading.part_file(path, kind), part)
    assert reading.missing(a) and reading.load(path, kind)["until"] == part["until"]
    e = Engine(a, whole.plan, whole.rig)
    assert set((tmp_path / "shows").iterdir()) == before  # only a whole show is kept
    until = part["until"] - 1.0
    cues = lambda e: [(c["t"], c["lv"], c["lane"]) for c in e.tc_tape["cues"] if c["t"] < until]  # noqa: E731
    if kind == "club":  # (every cue is a block's own; a calm show's lights look a little ahead)
        assert cues(e) == cues(whole) and cues(e)
    light = lambda e, t: sum(s.dimmer for s in e.render(float(t))[1].values())  # noqa: E731
    late = [light(e, t) for t in ts[ts > part["until"] + 1][::20]]
    assert max(late) > 0 and np.mean(np.array(late) > 0) > 0.3
    # a show that was stopped left it behind: not played another day
    monkeypatch.setattr(reading, "PART_OLD_S", -1.0)
    assert reading.load(path, kind) is None


def test_the_part_that_comes_in_is_there_for_the_show(tmp_path, monkeypatch):
    monkeypatch.setattr(reading, "PART_MIN_S", 0.0)
    whole, _ = show(SETS[0], "club", tmp_path, monkeypatch)
    path, text = Path(whole.a.path), json.dumps(nested(club(whole.a), "club"))
    reading.cache_file(path, "club").unlink()
    seen = []

    class Client:
        def __init__(self):
            self.responses = self

        def create(self, **asked):
            assert asked["stream"]
            for k in range(0, len(text), 50):
                yield NS(type="response.output_text.delta", delta=text[k : k + 50])
                if r := reading.load(path, "club"):
                    seen.append(r["until"])
            yield NS(type="response.completed", response=NS(status="completed", usage=None, error=None))

    monkeypatch.setattr(astra, "encode", lambda p: (b"mp3", 60.0))
    got = reading.ask(path, "club", 120.0, Client())
    assert len(set(seen)) >= 3 and "until" not in got and got["asked"]["first_s"] >= 0
    assert reading.kept(path, "club") == json.loads(json.dumps(got)) == reading.load(path, "club")


def test_only_a_song_that_plays_gets_a_part_and_not_every_bit(tmp_path):
    shows = TrackShows({"fixtures": []}, "rules", tmp_path)
    assert not shows._part_plays("f", 500.0)  # (it waits on its deck)
    shows.at["f"] = 60.0
    assert not shows._part_plays("f", 60.0 + PART_AHEAD_S - 1)
    assert shows._part_plays("f", 110.0)
    shows.parts["f"] = 110.0
    assert not shows._part_plays("f", 160.0)
    shows.at["f"] = 90.0
    assert shows._part_plays("f", 160.0) and not shows._part_plays("f", 120.0)


@pytest.mark.parametrize("answers", [True, False])
def test_live_its_show_starts_with_the_part_there_is(answers, live, monkeypatch):  # noqa: F811
    shows, file, _, own = live()
    going = threading.Event()

    def ask(d, a):
        said = answer(d, a)
        for _ in range(200):  # (more of it keeps coming: a build on its way ends first)
            d.partly({**said, "blocks": said["blocks"][:3]}, said["blocks"][2]["start_s"])
            if going.wait(0.1):
                break
        return said if answers else None

    monkeypatch.setattr("amadeus.show.tracks.PART_AHEAD_S", 5.0)
    monkeypatch.setattr(D.AstraDirector, "ask", ask)
    build = shows._install_part
    monkeypatch.setattr(shows, "_install_part", lambda *x: build(*x) or going.set())
    shows.at[file] = 0.0
    got = []
    installed = shows._install
    monkeypatch.setattr(shows, "_install", lambda f, a, p, d: (got.append((d, a, p)), installed(f, a, p, d)))
    shows.get(file)
    _, plan, _, by = settle(shows, file)
    part = next(p for d, a, p in got if d == "astra")
    assert [d.source for d in part][:3] == [D.SOURCE] * 3 and part[-1].end == own.phrases[-1].end
    assert {d.source for d in part[3:]} <= {"rules"}
    assert by == ("astra" if answers else "rules") and file not in shows.parts
    if answers:
        assert [d.section for d in plan] == ["intro", "groove", "drop", "outro"]
        assert [d.start for d in part][:3] == [d.start for d in plan][:3]


def test_a_part_that_can_t_be_saved_never_costs_the_answer(tmp_path, monkeypatch):
    """Windows refuses to replace a file that is being read: the answer is paid for, and kept."""
    whole, _ = show(SETS[0], "club", tmp_path, monkeypatch)
    path, answer = Path(whole.a.path), nested(club(whole.a), "club")
    reading.cache_file(path, "club").unlink()
    write, told = reading._write, []

    def refuses(file, r):
        if file.suffix == ".sofar":
            told.append(r["until"])
            raise PermissionError(5, "Access is denied")
        write(file, r)

    def ask_whole(path, prompt, song, contract, effort, timeout, client, tell):
        tell(answer)
        return answer

    monkeypatch.setattr(reading, "_write", refuses)
    monkeypatch.setattr(reading.astra, "ask_whole", ask_whole)
    assert reading.ask(path, "club")["blocks"] and told
    assert reading.kept(path, "club")
