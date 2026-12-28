"""A cinematic track is lit by its own program whichever model is chosen: the model is never asked, so the deck card
must not say the AI failed (it did, for Hans Zimmer's "One Day" with OpenAI on), nor ask it again every two minutes."""

import threading
from types import SimpleNamespace

import pytest

from amadeus import pipeline
from amadeus.show import tracks


def shows_with(tmp_path, monkeypatch, genre, source):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    song = tmp_path / "one-day.m4a"
    song.write_bytes(b"")
    a = SimpleNamespace(genre=genre, style="")
    plan = [SimpleNamespace(source=source)]
    monkeypatch.setattr(pipeline, "get_plan", lambda *args, **kw: (a, plan))
    ts = tracks.TrackShows.__new__(tracks.TrackShows)  # no engine: only what the deck card is told
    ts.lock, ts.pending, ts.failed, ts.stood_in = threading.Lock(), set(), {}, {}
    ts.director, ts.timecoded, ts.named, ts.rig = "openai", {}, None, None
    ts.asked, ts.heard = {}, set()
    ts.status = {str(song): {}}
    ts.shows = {str(song): (a, plan, None, "rules")}
    installed = []
    ts._install = lambda f, a, p, d: installed.append(d)
    ts._step = lambda f, **kw: ts.status[f].update(kw)
    ts._style_genre = lambda f, director="": None
    return ts, str(song), installed


def test_a_cinematic_track_does_not_fail_the_ai(tmp_path, monkeypatch):
    ts, song, installed = shows_with(tmp_path, monkeypatch, "cinematic", "cinematic")
    ts._build(song, first=False)
    assert installed == ["cinematic"]  # the deck card says "cinematic", not "quick plan"
    assert ts.status[song]["ai"] == "n/a"
    assert song not in ts.stood_in  # not asked again later


@pytest.mark.parametrize("source, lights, ai", [("rules", "rules", "failed"), ("openai", "openai", "done")])
def test_other_tracks_still_tell_a_refused_model(tmp_path, monkeypatch, source, lights, ai):
    ts, song, installed = shows_with(tmp_path, monkeypatch, "techno", source)
    ts._build(song, first=False)
    assert installed == [lights]
    assert ts.status[song]["ai"] == ai
    assert (song in ts.stood_in) == (ai == "failed")
