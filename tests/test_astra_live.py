"""GPT-6.3 Astra directs the normal shows live, when it is switched on (show/tracks.py): the chosen director's show
plays while it listens, then its own, in its own phrases; without an answer nothing changes."""

import copy
import threading
import time
from pathlib import Path

import pytest
import soundfile as sf

from amadeus import aikey, pipeline
from amadeus.director import astra as D
from amadeus.rig.loader import load_rig
from amadeus.show.tracks import TrackShows
from amadeus.timecode import reading
from tests.test_cinematic import cinematic_analysis
from tests.test_timecode import SR, tones

RIG = sorted((Path(__file__).parent / "sets").glob("*.json"))[0]


def answer(d, a):
    first = {q["name"]: q["choices"][0]["value"] for q in d.questions if q["type"] == "choice"}
    look = {k: v for k, v in first.items() if k not in D.PER_BLOCK} | {"id": "A", "name": "", "plays_for": ""}
    block = lambda t, section, energy: {  # noqa: E731
        "start_s": t, "heard": "strings", "section": section, "look": "A", "changes": [], "energy": energy,
        "warmth": 5, "dynamics": "steady", "why": "it turns", "confidence": 0.9,
    }  # fmt: skip
    cuts = [0.0, a.duration * 0.21, a.duration * 0.47, a.duration * 0.83]
    return {
        "idea": {"about": "", "colours": "", "held_back": "", "biggest_at_s": 1.0}, "looks": [look], "cues": [],
        "blocks": [block(t, s, e) for t, s, e in zip(cuts, ("intro", "groove", "drop", "outro"), (1, 4, 10, 1))],
        "moments": [],
    }  # fmt: skip


@pytest.fixture
def live(tmp_path, monkeypatch):
    """(shows, file, asked, run): `run()` prepares the track up to and with Astra's part."""

    def make(genre="edm", answers=True, on=True):
        a = cinematic_analysis(3)
        a.genre, a.genre_facts, a.genre_source = genre, {"groove": 0.9 if genre == "edm" else 0.1}, "audio"
        file = tmp_path / "song.wav"
        sf.write(file, tones([(0.5, 0.4, 60)], 2), SR)
        a.path = str(file)
        asked = []
        monkeypatch.setattr(pipeline, "analyze", lambda *x, **k: copy.copy(a))
        monkeypatch.setattr(pipeline, "CACHE", tmp_path)
        monkeypatch.setattr(pipeline, "readable_audio", lambda wav, cache: Path(wav))
        monkeypatch.setattr(pipeline, "cache_paths", lambda src, cache, tempo: [tmp_path / "song.analysis.npz"])
        monkeypatch.setattr(reading, "chosen", lambda: on)
        monkeypatch.setattr(aikey, "may_ask", lambda: True)
        monkeypatch.setattr(aikey, "problem", lambda: None)
        monkeypatch.setattr(D.AstraDirector, "ask", lambda d, a: asked.append(1) or (answer(d, a) if answers else None))
        shows = TrackShows(load_rig(RIG), "rules", tmp_path)
        monkeypatch.setattr(shows, "_separate", lambda f: False)
        return shows, str(file), asked, a

    return make


def settle(shows, file):
    end = time.monotonic() + 30
    while time.monotonic() < end:
        busy = any(t.name == "astra-direct" for t in threading.enumerate())
        if not busy and file not in shows.pending and file in shows.shows:
            return shows.shows[file]
        time.sleep(0.01)
    raise AssertionError("never ready")


@pytest.mark.parametrize("genre", ["edm", "cinematic"])
def test_its_phrases_play_once_it_has_heard_the_track(genre, live):
    shows, file, asked, own = live(genre)
    ours = [p.start for p in own.phrases]
    shows.get(file)
    a, plan, engine, by = settle(shows, file)
    assert by == "astra" and asked == [1]
    assert {d.source for d in plan} == {D.SOURCE}
    assert [d.section for d in plan] == ["intro", "groove", "drop", "outro"]
    assert [p.start for p in a.phrases] == [d.start for d in plan] != ours
    assert [p.start for p in own.phrases] == ours  # the analysis everybody else reads keeps ours
    assert engine.program == ("cinematic" if genre == "cinematic" else engine.program)
    assert shows.progress(file)["ai"] == "done" and shows.progress(file)["lights"] == "astra"
    # another director again starts from our phrases, and its saved plan comes back without asking
    shows.heard.clear()
    assert [p.start for p in pipeline.get_plan(Path(file), "rules", False, analysis=a)[0].phrases] == ours
    again = TrackShows(shows.rig, "rules", shows.cache)
    again._separate = lambda f: False
    again.get(file)
    assert settle(again, file)[3] == "astra" and asked == [1]


def test_without_an_answer_the_own_show_stays(live, capsys):
    shows, file, asked, _ = live(answers=False)
    shows.get(file)
    assert settle(shows, file)[3] == "rules" and asked == [1]
    assert "the rules show stays" in capsys.readouterr().out
    shows._build(file, False)  # planned again: not asked again
    assert settle(shows, file)[3] == "rules" and asked == [1]


def test_switched_off_nobody_asks(live):
    shows, file, asked, _ = live(on=False)
    shows.get(file)
    assert settle(shows, file)[3] == "rules" and not asked


def test_the_timecode_show_goes_before_it(live):
    shows, file, _, _ = live()
    shows.heard.add(file)
    assert shows.wanted(file) == "astra" and shows.wanted() == "rules"
    shows.timecoded[file] = True
    assert shows.wanted(file) == "timecode" and shows.wanted("another.mp3") == "rules"


@pytest.mark.parametrize("answers", [True, False])
def test_a_file_played_by_itself(answers, live, monkeypatch, tmp_path):
    from types import SimpleNamespace

    from amadeus.cli import show as cli
    from amadeus.show import player

    _, file, asked, _ = live(answers=answers)
    played = []

    async def play(a, plan, rig, director, **k):
        played.append((director, {d.source for d in plan}, len(a.phrases) == len(plan)))

    monkeypatch.setattr(player, "play", play)
    monkeypatch.setattr(pipeline, "separate_now", lambda wav: None)
    doc = load_rig(RIG)
    monkeypatch.setattr("amadeus.rig.loader.load_rig", lambda s: doc)
    args = SimpleNamespace(cmd="play", director="auto", wav=Path(file), timecode=None, redo=False, tempo=None,
                           style=None, mute=True, artnet=None, start=0, port=0, ws_port=0,
                           show=SimpleNamespace(load=lambda: {"director": "rules"}))  # fmt: skip
    cli.direct_or_play(args)
    assert asked == [1]
    assert played == [("astra", {D.SOURCE}, True) if answers else ("rules", {"rules"}, True)]
