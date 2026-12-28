"""The heavy work of preparing a track happens in a process of its own (show/helper.py), and once."""

import json
import re
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pytest

from amadeus import aikey, paths, pipeline, system
from amadeus.director import rules
from amadeus.engine import Engine
from amadeus.rig import group_settings
from amadeus.rig.loader import load_rig
from amadeus.show import helper, standin, tracks


@pytest.fixture
def helpers(tmp_path, monkeypatch):
    """Helpers that keep their caches apart from everyone's, as this process does."""
    monkeypatch.setenv("AMADEUS_DATA", str(tmp_path))
    h = helper.Helpers()
    yield h
    h.close()


def groove(rig):
    from amadeus.director import RuleDirector, direct
    from amadeus.rig.groups import head_groups

    a = standin.groove_analysis(124.0, 20.0)
    return a, direct(a, RuleDirector(head_groups(rig), [], False, None, None, False, False), verbose=False)


def lights(engine, times) -> list:
    return [{k: vars(v) for k, v in engine.render(t)[1].items()} for t in times]


@pytest.mark.parametrize("rig", ["small", "showcase"])
def test_the_helper_hands_over_the_same_show(helpers, rig):
    rig = load_rig(f"tests/sets/{rig}.json")
    a, plan = groove(rig)
    options = {"fog_carry": True, "level": 3}
    here, there = Engine(a, plan, rig, **options), helpers.write(a, plan, rig, options)
    times = np.arange(0.0, 20.0, 0.21)
    assert lights(there, times) == lights(here, times)
    # what it shares with the show is the show's own, not a copy
    assert there.a is a and there.plan is plan and there.full_rig is rig
    assert all(x is y for x, y in zip(there.rig["elements"], here.rig["elements"], strict=True))
    assert there.wheels.keys() == here.wheels.keys() and all(there.wheels[e] is d for e, d in here.wheels.items())


def test_the_helper_makes_a_stand_in(helpers, monkeypatch):
    monkeypatch.setattr(rules, "TRACK_OFFSETS", True)  # (as in the helper: conftest.py switches it off here)
    rig = load_rig("tests/sets/small.json")
    a, plan, engine, name = helpers.groove(rig, 124.0, 30.0, "techno", False, "groove")
    assert name == standin.NAME and engine.a is a and engine.plan is plan and engine.wheel_gaps is False
    here = standin.build(rig, 124.0, 30.0, "techno", False, "groove")[2]
    assert lights(engine, np.arange(0, 20, 0.5)) == lights(here, np.arange(0, 20, 0.5))


def test_a_job_that_fails_there_is_done_here(helpers, capsys):
    assert helpers.listen("/no/such/track.wav") is None
    assert "helper: listen failed" in capsys.readouterr().out
    assert not helpers.idle and not helpers.busy  # a helper that listened goes, with its memory
    assert helpers.run("write", 1, 2) is None  # (any job that fails)
    assert len(helpers.idle) == 1  # the others stay for the next job
    helpers.listen("/no/such/track.wav")
    assert len(helpers.idle) == 1


def test_a_helper_that_left_is_replaced(helpers):
    helpers.run("write")
    gone = helpers.idle[0]
    gone.proc.kill()
    gone.proc.wait()
    helpers.run("write")
    assert helpers.idle and helpers.idle[0] is not gone and not helpers.complained


def test_without_a_helper_process_the_show_does_the_work(monkeypatch, capsys):
    def no(hurry=False):
        raise OSError("no more processes")

    monkeypatch.setattr(helper, "Helper", no)
    h = helper.Helpers()
    assert h.listen("x") is None and h.listen("x") is None
    assert capsys.readouterr().out.count("no helper process") == 1 and h.starting == 0


def test_stopping_the_show_stops_its_helpers(helpers):
    helpers.run("write")
    proc = helpers.idle[0].proc
    helpers.close()
    assert proc.wait(timeout=10) is not None
    assert helpers.listen("x") is None  # and no new one starts


@pytest.mark.skipif(not system.WINDOWS, reason="elsewhere a helper stays a little below the show")
def test_helpers_get_the_shows_priority_while_a_playing_track_has_no_show(helpers):
    k = system._kernel32()
    helpers.run("write")
    handle = int(helpers.idle[0].proc._handle)
    import ctypes

    ask = ctypes.WinDLL("kernel32").GetPriorityClass
    ask.argtypes = [ctypes.c_void_p]
    assert k and ask(handle) == 0x4000
    helpers.hurry(True)
    assert ask(handle) == 0x20
    helpers.hurry(False)
    assert ask(handle) == 0x4000


def test_the_computers_memory_is_known():
    assert system.memory_gb() > 0.5  # (in a process that asked Windows nothing else yet, too)
    code = "from amadeus import system; assert system.memory_gb() > 0.5"
    assert subprocess.run([sys.executable, "-c", code], cwd=paths.ROOT).returncode == 0


def test_group_settings_travel():
    try:
        group_settings.follow({"pars": {"max": 0.5}}, {"model": "a/b"})
        now = group_settings.current()
        group_settings.follow(None)
        group_settings.restore(now)
        assert group_settings.settings({})["pars"]["max"] == 0.5
        assert group_settings.main_character({}) == {"model": "a/b"}
    finally:
        group_settings.follow(None)
    group_settings.restore(group_settings.current())
    assert group_settings.main_character({"main_character": {"group": "x"}}) == {"group": "x"}


def shows(monkeypatch, director="openai"):
    ts = tracks.TrackShows(load_rig("tests/sets/small.json"), director, Path("."))
    built = []

    def install(f, a, p, d):
        built.append(d)
        ts.shows[f] = (a, p, None, d)

    monkeypatch.setattr(ts, "_install", install)
    return ts, built


@pytest.mark.parametrize("saved", [False, True])
def test_without_a_key_a_track_is_built_once(monkeypatch, saved):
    from types import SimpleNamespace

    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setattr(aikey, "_problem", None)
    a = SimpleNamespace(genre="house", style="")
    ai = [SimpleNamespace(source="openai")]

    def get_plan(file, director, *args, saved_only=False, **kw):
        if director == "rules":
            return a, [SimpleNamespace(source="rules")]
        assert saved_only  # never asked, and the rules never stand in phrase by phrase
        return a, ai if saved else None

    monkeypatch.setattr(pipeline, "get_plan", get_plan)
    ts, built = shows(monkeypatch)
    assert ts._quick(__file__) == "rules"
    ts._direct(__file__, "rules")
    st = ts.progress(__file__)
    assert built == (["rules", "openai"] if saved else ["rules"])
    assert st["ai"] == ("done" if saved else "n/a") and st["lights"] == ("openai" if saved else "rules")
    assert saved or aikey.problem() == aikey.NO_KEY


def test_a_cinematic_track_is_built_once(monkeypatch):
    from types import SimpleNamespace

    from amadeus.director.cinematic import NAME

    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.setattr(pipeline, "get_plan", lambda *a, **kw: (SimpleNamespace(genre=NAME, style=""), ["plan"]))
    ts, built = shows(monkeypatch)
    ts._direct(__file__, ts._quick(__file__))
    assert built == [NAME] and ts.progress(__file__)["ai"] == "n/a"


def test_the_deck_says_when_its_show_is_being_written(monkeypatch, capsys):
    ts = tracks.TrackShows(load_rig("tests/sets/small.json"), "rules", Path("."))
    seen = []

    def engine(*args, **kw):
        seen.append(ts.progress("x").get("writing"))
        time.sleep(0.2)
        seen.append(ts.progress("x").get("writing"))

    monkeypatch.setattr(tracks, "Engine", engine)
    monkeypatch.setattr(tracks, "WRITING_S", 0.05)
    monkeypatch.setattr(tracks, "SLOW_S", 0.1)
    ts._engine("x", None, [], "rules")
    assert seen == [None, True] and "writing" not in ts.progress("x")
    out = capsys.readouterr().out
    assert "writing its show" in out and "still writing" in out and re.search(r"written in \d+\.\d s", out)
    assert json.dumps(ts.progress("x"))
