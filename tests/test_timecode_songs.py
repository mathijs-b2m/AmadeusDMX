"""Timecode is a setting of the song: remembered, and off for every other one (timecode/songs.py, show/tracks.py)."""

import copy
import json
import time
from pathlib import Path

import pytest
import soundfile as sf

from amadeus import paths, pipeline
from amadeus.rig.loader import load_rig
from amadeus.show.tracks import SHOW_PIECE, TrackShows
from amadeus.timecode import reading, songs, tape
from tests.test_cinematic import cinematic_analysis
from tests.test_timecode import SR, tones

RIG = Path(__file__).parent / "sets" / "small.json"


@pytest.fixture(autouse=True)
def own_config(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "CONFIG", tmp_path / "config")
    monkeypatch.setattr(tape, "DIR", tmp_path / "config" / "shows")
    monkeypatch.setattr(reading, "chosen", lambda: False)


def song(folder: Path, name: str, hz: float = 60) -> Path:
    folder.mkdir(exist_ok=True)
    sf.write(folder / name, tones([(0.5, 0.4, hz)], 2), SR)
    return folder / name


def test_only_the_song_switched_on(tmp_path):
    a, b = song(tmp_path, "A - One.wav"), song(tmp_path, "B - Two.wav", 90)
    assert not songs.on(a) and songs.listed() == []
    songs.put(a, True)
    assert songs.on(a) and songs.known(a) and not songs.on(b) and not songs.known(b)
    assert [s["title"] for s in songs.listed()] == ["A - One"]
    songs.put(a, True)
    assert len(songs.listed()) == 1
    songs.put(a, False)
    assert not songs.on(a) and songs.listed() == []


def test_another_copy_is_the_same_song(tmp_path):
    a = song(tmp_path / "x", "A - One [streamed-0123456789ab].wav")
    songs.put(a, True)
    assert songs.on(song(tmp_path / "y", "renamed.wav"))  # the same sound
    assert songs.on(song(tmp_path / "z", "A - One [streamed-ba9876543210].wav", 61))  # a streamed copy, by its name
    assert not songs.on(song(tmp_path / "z", "A - One (Remix).wav", 90))
    assert len(songs.listed()) == 1
    songs.drop(songs.listed()[0]["id"])
    assert not songs.on(a)


def test_two_files_of_one_name_are_two_songs(tmp_path):
    songs.put(song(tmp_path / "x", "Track 01.wav"), True)
    assert not songs.on(song(tmp_path / "y", "Track 01.wav", 90))


def test_a_song_whose_file_is_gone(tmp_path):
    songs.put(song(tmp_path, "A - One.wav"), True)
    assert not songs.on(tmp_path / "B - Gone.wav")


def test_a_broken_file_is_no_songs(tmp_path):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / songs.FILE).write_text("{", encoding="utf-8")
    assert songs.listed() == [] and not songs.known("x.mp3")


@pytest.fixture
def live(tmp_path, monkeypatch):
    own = cinematic_analysis(3)
    own.genre, own.genre_facts, own.genre_source = "edm", {"groove": 0.9}, "audio"

    def analyze(file, *x, **k):
        a = copy.copy(own)
        a.path = str(file)
        return a

    monkeypatch.setattr(pipeline, "analyze", analyze)
    monkeypatch.setattr(pipeline, "CACHE", tmp_path)
    monkeypatch.setattr(pipeline, "readable_audio", lambda wav, cache: Path(wav))
    monkeypatch.setattr(
        pipeline, "cache_paths", lambda src, c, tempo: [tmp_path / f"{Path(src).stem}.analysis.npz"]
    )

    def make():
        shows = TrackShows(load_rig(RIG), "rules", tmp_path)
        monkeypatch.setattr(shows, "_separate", lambda f: False)
        return shows

    return make


def settle(shows, file, by):
    end = time.monotonic() + 40
    while time.monotonic() < end:
        with shows.lock:
            show, busy = shows.shows.get(file), file in shows.pending
        if show and not busy and show[3] == by:
            return show
        time.sleep(0.02)
    raise AssertionError(f"never {by}: {shows.status.get(file)}")


def test_a_deck_switched_on_is_written_and_remembered(tmp_path, live):
    a, b = str(song(tmp_path, "A - One.wav")), str(song(tmp_path, "B - Two.wav", 90))
    shows = live()
    for f in (a, b):
        shows.get(f)
        settle(shows, f, "rules")
    other = shows.shows[b]
    shows.set_timecode(a, True)
    assert shows.shows[a][3] in ("rules", SHOW_PIECE)  # (its usual show plays until the other is ready)
    settle(shows, a, SHOW_PIECE)
    assert shows.shows[b] is other and shows.progress(a)["timecode"] == "done"
    end = time.monotonic() + 5
    while not (shows.songs and shows.songs[0]["saved"]) and time.monotonic() < end:
        time.sleep(0.02)
    assert [(s["title"], s["saved"]) for s in shows.songs] == [("A - One", True)]
    shows.set_shape((0, 2, True, False, 5))  # the night's knobs plan the other songs again, not this one
    mine = shows.shows[a]
    time.sleep(0.2)
    assert shows.shows[a] is mine

    later = live()  # another night: the song says it, the next one plays as usual
    for f, by in ((a, SHOW_PIECE), (b, "rules")):
        later.get(f)
        settle(later, f, by)
    assert later.progress(a)["timecode_from"] == "saved"
    later.drop_song(songs.listed()[0]["id"])
    settle(later, a, "rules")
    assert not songs.on(a) and later.songs == []


def test_when_it_fails_the_usual_show_stays(tmp_path, live, monkeypatch):
    a = str(song(tmp_path, "A - One.wav"))
    songs.put(a, True)
    shows = live()
    real, broken = shows._made, [True]

    def made(an, played, options, step=None):
        if broken[0] and step is not None:
            raise ValueError("no")
        return real(an, played, options, step)

    monkeypatch.setattr(shows, "_made", made)
    shows.get(a)
    settle(shows, a, "rules")
    assert shows.progress(a)["timecode"] == "failed" and shows.timecoded[a]
    broken[0] = False
    shows.set_timecode(a, True)  # (try again)
    settle(shows, a, SHOW_PIECE)


def test_the_list_goes_to_the_apps_once():
    from amadeus.show.feed import Feed

    feed = Feed.__new__(Feed)
    feed.full, feed.lite, feed.songs = set(), set(), None
    one = [{"id": "1", "title": "A", "saved": True}]
    feed.set_songs(one)
    assert feed.songs is one and json.dumps(feed.songs)
