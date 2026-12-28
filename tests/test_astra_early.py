"""GPT-6.3 Astra listens to a track while its instruments are still being separated (show/tracks.py): its show is made
when both are there, of everything measured by then, and a track is asked about once."""

import json
import threading
import time
from types import SimpleNamespace

import pytest

from amadeus import aikey
from amadeus.audio import stems
from amadeus.director import astra as D
from amadeus.show import tracks
from amadeus.timecode import reading
from tests.test_astra_live import answer, live, settle  # noqa: F401
from tests.test_astra_shows import club


@pytest.fixture
def early(live, tmp_path, monkeypatch):  # noqa: F811
    """The track's separation and Astra's answer, each finished by hand: (shows, file, asked, parted, answered, a)."""

    def make(source="ai", answers=True, genre="house"):
        shows, file, asked, a = live(genre=genre)
        a.genre_source = source
        never = threading.Event()
        parted, answered, listening = threading.Event(), threading.Event(), threading.Event()
        monkeypatch.setattr(D, "CACHE", tmp_path)
        monkeypatch.setattr(D.astra, "sound_key", lambda path: "song")

        def ask(d, a):
            saved = d.cache_file(a.path)
            if saved.exists():
                return json.loads(saved.read_text())
            asked.append(d)
            listening.set()
            assert answered.wait(20)
            if not answers:
                return None
            saved.write_text(json.dumps(answer(d, a)))
            return answer(d, a)

        class Separation:
            stderr = None

            def poll(self):
                return 0 if parted.wait(0.02) else None

        monkeypatch.setattr(D.AstraDirector, "ask", ask)
        monkeypatch.delattr(shows, "_separate")
        monkeypatch.setattr(stems, "available", lambda: True)
        monkeypatch.setattr(stems, "running", lambda p: None)
        monkeypatch.setattr(stems, "load_notes", lambda p: () if parted.is_set() else None)
        monkeypatch.setattr(stems, "start_background", lambda p, beside_show=False: Separation())
        monkeypatch.setattr(tracks.time, "sleep", lambda s: never.wait(min(s, 0.02)) and None)
        monkeypatch.setattr("amadeus.audio.analysis.readable_audio", lambda p, cache=None: p)
        installed = []
        install = shows._install
        monkeypatch.setattr(shows, "_install", lambda f, a, plan, by: installed.append(by) or install(f, a, plan, by))
        return SimpleNamespace(shows=shows, file=file, asked=asked, parted=parted, answered=answered,
                               listening=listening, installed=installed, a=a)  # fmt: skip

    return make


@pytest.mark.parametrize("first", ["instruments", "astra"])
def test_it_listens_beside_the_separation(first, early):
    e = early()
    e.shows.get(e.file)
    assert e.listening.wait(20) and not e.parted.is_set()
    assert e.shows.progress(e.file)["ai_model"] == "astra"
    (e.parted if first == "instruments" else e.answered).set()
    threading.Event().wait(0.3)
    assert e.shows.shows[e.file][3] != "astra"  # (not of half of what there is to measure)
    e.parted.set(), e.answered.set()
    assert settle(e.shows, e.file)[3] == "astra"
    assert len(e.asked) == 1 and e.installed.count("astra") == 1


@pytest.mark.parametrize("source,genre", [("sound", "pop"), ("unknown", ""), ("audio", "house")])
def test_a_genre_the_instruments_may_change_waits_for_them(source, genre, early):
    e = early(source, genre=genre)
    e.shows.get(e.file)
    assert not e.listening.wait(0.5)
    e.parted.set(), e.answered.set()
    assert settle(e.shows, e.file)[3] == "astra" and len(e.asked) == 1


def test_another_genre_after_all_is_asked_once_more(early, monkeypatch):
    e = early()
    e.shows.get(e.file)
    assert e.listening.wait(20)
    quick = e.shows._quick

    def later(file):
        e.a.genre = "trance"
        return quick(file)

    monkeypatch.setattr(e.shows, "_quick", later)
    e.answered.set(), e.parted.set()
    assert settle(e.shows, e.file)[3] == "astra" and len(e.asked) == 2


def test_refused_the_own_show_stays_and_isn_t_made_again(early):
    e = early(answers=False)
    e.shows.get(e.file)
    assert e.listening.wait(20)
    e.answered.set(), e.parted.set()
    assert settle(e.shows, e.file)[3] == "rules"
    assert len(e.asked) == 1 and e.installed == ["rules", "rules"]  # (before and after the separation)


def test_a_saved_answer_isn_t_asked_for_nor_planned_too_soon(early):
    e = early()
    e.shows.get(e.file)
    assert e.listening.wait(20)
    e.answered.set(), e.parted.set()
    settle(e.shows, e.file)
    e.parted.clear()
    e.shows.shows.clear(), e.shows.heard.clear(), e.shows.asked.clear(), e.installed.clear()
    e.shows.get(e.file)
    threading.Event().wait(0.4)
    assert "astra" not in e.installed
    e.parted.set()
    assert settle(e.shows, e.file)[3] == "astra" and len(e.asked) == 1


def test_no_key_nobody_listens(early, monkeypatch):
    e = early()
    monkeypatch.setattr(aikey, "may_ask", lambda: False)
    e.parted.set()
    e.shows.get(e.file)
    assert settle(e.shows, e.file)[3] == "rules" and not e.asked


# ---------------------------------------------------------------- the timecode show


@pytest.fixture
def scored(early, tmp_path, monkeypatch):
    """The same for a song that plays as a timecode show; `e.part(until)` puts part of Astra's score there."""

    def make(answers=True):
        e = early()
        monkeypatch.setattr(reading.astra, "CACHE", tmp_path)
        monkeypatch.setattr(reading.astra, "sound_key", lambda path: "song")
        monkeypatch.setattr("amadeus.timecode.tape.DIR", tmp_path / "shows")
        monkeypatch.setattr("amadeus.timecode.songs.on", lambda f: True)
        monkeypatch.setattr("amadeus.timecode.songs.saved", lambda files, rig: False)
        monkeypatch.setattr("amadeus.timecode.songs.listed", lambda rig: [])
        e.a.beats = e.a.beats if len(e.a.beats) else [0.5 * k for k in range(8)]
        e.a.genre_facts = {"groove": 0.9}
        whole, kind = club(e.a), reading.kind_of(e.a)
        assert kind == "club"

        def get(a, tell=None):
            e.asked.append(a)
            e.listening.set()
            assert e.answered.wait(20)
            reading.part_file(a.path, kind).unlink(missing_ok=True)
            if not answers:
                raise ValueError("no credits remaining")
            reading._write(reading.cache_file(a.path, kind), whole)

        monkeypatch.setattr(reading, "get", get)
        e.part = lambda until: reading._write(reading.part_file(e.a.path, kind), {**whole, "until": until})
        e.by = lambda: (getattr(e.shows.shows[e.file][2], "tc_reading", None) or {}).get("until", "whole") if getattr(
            e.shows.shows[e.file][2], "tc_reading", None) else "own"  # fmt: skip
        e.shows.at[e.file] = 0.0
        return e

    return make


def calm_down(e):
    """Until nothing is being made or asked any more."""
    end = time.monotonic() + 40
    while time.monotonic() < end:
        if e.file not in e.shows.pending and not any(t.name == "astra-score" for t in threading.enumerate()):
            return
        threading.Event().wait(0.02)
    raise AssertionError("never ready")


def until(true):
    end = time.monotonic() + 30
    while not true():
        assert time.monotonic() < end
        threading.Event().wait(0.02)


@pytest.mark.parametrize("first", ["instruments", "astra"])
def test_its_timecode_show_is_asked_for_beside_the_separation(first, scored):
    e = scored()
    e.shows.get(e.file)
    assert e.listening.wait(20) and not e.parted.is_set()
    if first == "instruments":  # our own plays meanwhile
        e.parted.set()
        until(lambda: e.shows.shows[e.file][3] == "timecode" and e.file not in e.shows.pending)
        assert e.by() == "own" and e.shows.progress(e.file)["timecode_by"] == "listening"
        e.answered.set()
    else:
        e.answered.set()
        until(lambda: not e.shows.scoring[e.file])
        e.parted.set()
    calm_down(e)
    assert e.by() == "whole" and e.shows.progress(e.file)["timecode_by"] == "astra" and len(e.asked) == 1
    assert e.installed.count("timecode") == 1  # (no second time when it was there in time)


@pytest.mark.parametrize("answers", [True, False])
def test_a_show_written_of_a_part_is_written_again(answers, scored):
    e = scored(answers)
    e.shows.get(e.file)
    assert e.listening.wait(20)
    e.part(50.0)
    e.parted.set()
    until(lambda: e.shows.shows[e.file][3] == "timecode" and e.file not in e.shows.pending)
    assert e.by() == 50.0 and e.shows.parts[e.file] == 50.0
    e.answered.set()
    calm_down(e)
    assert e.by() == ("whole" if answers else "own")
    assert e.shows.progress(e.file)["timecode_by"] == ("astra" if answers else "amadeus")


def test_too_little_of_it_isn_t_played(scored):
    e = scored()
    e.part(reading.PART_MIN_S - 1)
    assert reading.load(e.a.path, "club") is None
