"""The background work on the tracks: the one that plays goes first (amadeus/show/jobs.py)."""

import threading
import time

from amadeus.show import jobs


def until(what, seconds=2.0):
    t = time.monotonic() + seconds
    while not what() and time.monotonic() < t:
        time.sleep(0.005)
    assert what()


class Work:
    """Jobs that say when they started, and go on until they are let go."""

    def __init__(self):
        self.pool, self.started, self.go = jobs.Jobs(), [], {}

    def add(self, file, step):
        self.go[file, step] = threading.Event()
        self.pool.add(step, self._run, file, step)

    def _run(self, file, step):
        self.started.append((file, step))
        self.go[file, step].wait(5)

    def end(self, file, step):
        self.go[file, step].set()


def test_the_playing_track_comes_before_the_ones_that_came_earlier():
    w = Work()
    for f in "abc":
        w.add(f, jobs.SHOW)
    until(lambda: len(w.started) == jobs.WORKERS)  # a and b; c waits
    w.pool.prefer(["d"])
    w.add("d", jobs.SHOW)
    until(lambda: ("d", jobs.SHOW) in w.started)  # at once, though every worker was busy
    assert ("c", jobs.SHOW) not in w.started
    for f in "abd":
        w.end(f, jobs.SHOW)
    until(lambda: ("c", jobs.SHOW) in w.started)
    w.end("c", jobs.SHOW)


def test_another_track_waits_for_the_playing_ones_step_but_not_for_its_plan():
    w = Work()
    w.pool.prefer(["on"])
    w.add("on", jobs.STEMS)
    until(lambda: w.started == [("on", jobs.STEMS)])
    w.add("next", jobs.STEMS)
    w.add("new", jobs.SHOW)  # its first show: the playing track has one already
    until(lambda: ("new", jobs.SHOW) in w.started)
    w.end("new", jobs.SHOW)
    time.sleep(0.05)
    assert ("next", jobs.STEMS) not in w.started  # one separation at a time while a track plays
    w.add("on", jobs.PLAN)
    w.end("on", jobs.STEMS)
    until(lambda: {("on", jobs.PLAN), ("next", jobs.STEMS)} <= set(w.started))
    w.end("on", jobs.PLAN)
    w.end("next", jobs.STEMS)


def test_tracks_that_left_the_decks_never_hold_up_the_ones_on_them():
    w = Work()  # a slow computer still separates two songs of a moment ago, two others are on the decks by now
    for f in ("old", "older"):
        w.add(f, jobs.STEMS)
    until(lambda: w.started == [("old", jobs.STEMS)])
    time.sleep(0.05)
    assert len(w.started) == 1  # one separation at a time
    w.pool.prefer(["on"], ["on", "next"])
    w.add("next", jobs.SHOW)
    w.add("on", jobs.SHOW)
    until(lambda: ("on", jobs.SHOW) in w.started)  # its first show: at once
    w.end("on", jobs.SHOW)
    until(lambda: ("next", jobs.SHOW) in w.started)
    w.end("next", jobs.SHOW)
    assert not w.pool.gives_way(jobs.STEMS, "old")  # nobody on a deck needs its place yet
    w.add("next", jobs.STEMS)
    w.add("on", jobs.STEMS)
    assert w.pool.gives_way(jobs.STEMS, "old")
    w.end("old", jobs.STEMS)
    until(lambda: ("on", jobs.STEMS) in w.started)
    assert not w.pool.gives_way(jobs.STEMS, "on")  # the playing one never gives way
    w.end("on", jobs.STEMS)
    until(lambda: ("next", jobs.STEMS) in w.started)
    assert ("older", jobs.STEMS) not in w.started  # last of all
    w.end("next", jobs.STEMS)
    until(lambda: ("older", jobs.STEMS) in w.started)
    w.end("older", jobs.STEMS)


def test_a_separation_under_way_is_stopped_for_the_playing_track_and_done_later(monkeypatch, tmp_path):
    import subprocess
    import sys

    from amadeus.audio import analysis, stems
    from amadeus.show import tracks

    monkeypatch.setattr(stems, "STEMS_DIR", tmp_path)
    monkeypatch.setattr(stems, "available", lambda: True)
    monkeypatch.setattr(analysis, "readable_audio", lambda path, cache=None: path)
    started, notes = [], set()
    monkeypatch.setattr(stems, "load_notes", lambda p: () if str(p) in notes else None)
    old, new = str(tmp_path / "old.wav"), str(tmp_path / "new.wav")
    for f in (old, new):
        open(f, "w").close()

    def start(path, beside_show=False):  # the first one takes forever, the others are done at once
        slow = not started
        started.append(str(path))
        if not slow:
            notes.add(str(path))
        return subprocess.Popen([sys.executable, "-c", f"import time; time.sleep({60 if slow else 0})"])

    monkeypatch.setattr(stems, "start_background", start)
    ts = tracks.TrackShows({"fixtures": []}, "rules", tmp_path)
    ready = []
    monkeypatch.setattr(ts, "_quick", lambda file: ready.append(file) or "rules")
    monkeypatch.setattr(ts, "_direct", lambda file, done: None)
    ts.get(old)
    until(lambda: started == [old])
    ts.pool.prefer([new], [new])  # the DJ moved on
    ts.get(new)
    until(lambda: not ts.pending, 10)
    assert started == [old, new, old]
    assert ready == [old, new, new, old]  # each its first show, then the one with the instruments


def test_a_job_that_goes_wrong_stops_nobody(capsys):
    pool, done = jobs.Jobs(), []

    def bad(file):
        raise ValueError(file)

    for _ in range(5):
        pool.submit(bad, "x")
    pool.submit(done.append, "y")
    until(lambda: done == ["y"])


def test_a_playing_track_without_a_show_gets_the_helpers_first(tmp_path):
    from amadeus.show import tracks

    hold, asked = threading.Event(), []

    class Helpers:
        def hurry(self, on):
            asked.append(on)

    ts = tracks.TrackShows({"fixtures": []}, "rules", tmp_path, helpers=Helpers())
    ts.pool.add(jobs.SHOW, lambda f: hold.wait(5), "a")
    ts.follow(["b"], ["a", "b"])  # only loaded: nobody waits in the dark
    ts.follow(["a"], ["a", "b"])
    hold.set()
    until(lambda: not ts.pool.first_show_waits())
    ts.follow(["a"], ["a", "b"])
    assert asked == [False, True, False]
