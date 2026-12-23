"""The Mixxx mapping's script (run in Node with a stand-in for Mixxx) against our decoder and source."""

import json
import random
import shutil
import sqlite3
import subprocess

import pytest

from amadeus import paths
from amadeus.show.sources import mixxx
from amadeus.show.sources.base import Deck, DeckBook

HARNESS = """
const fs = require("fs");
const values = %s;
const sent = [];
global.engine = {
  getValue: (g, k) => (values[g] || {})[k] || 0,
  makeConnection: () => ({disconnect() {}}),
  beginTimer: () => 1, stopTimer: () => {},
};
global.midi = {sendSysexMsg: (m, n) => sent.push(m.slice(0, n))};
eval(fs.readFileSync(%s, "utf8") + "; global.AmadeusDMX = AmadeusDMX;");
AmadeusDMX.init();
AmadeusDMX.tick();
console.log(JSON.stringify(sent));
"""


def script_output(values: dict) -> list[list[int]]:
    js = paths.ROOT / "mixxx" / "Amadeus-DMX-scripts.js"
    out = subprocess.run(
        ["node", "-e", HARNESS % (json.dumps(values), json.dumps(str(js)))], capture_output=True, text=True, check=True
    )
    return json.loads(out.stdout)


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js to run the Mixxx script")
def test_script_sysex_decodes():
    ch2 = {"track_loaded": 1, "play": 1, "loop_enabled": 1, "orientation": 2, "playposition": 0.25, "duration": 200.5,
           "track_samples": 2 * 44100 * 200.5, "track_samplerate": 44100, "rate_ratio": 1.08, "bpm": 138.24,
           "volume": 0.5}  # fmt: skip
    sent = script_output({"[App]": {"num_decks": 2}, "[Channel2]": ch2, "[Master]": {"crossfader": -0.5}})
    assert all(0 <= b < 128 for m in sent for b in m[1:-1])  # SysEx data bytes are 7-bit
    msgs = [mixxx.decode(m) for m in sent]
    deck = next(m for m in msgs if m and "deck" in m)
    assert deck["deck"] == 2 and deck["play"] and deck["loop"] and deck["orientation"] == 2
    assert abs(deck["pos"] - 50.125) < 0.001 and deck["samples"] == 2 * 44100 * 200.5 and deck["rate"] == 44100
    assert abs(deck["ratio"] - 1.08) < 1e-6 and abs(deck["bpm"] - 138.24) < 1e-3 and abs(deck["vol"] - 0.5) < 1e-3
    assert not any(m and m.get("deck") == 1 for m in msgs)  # nothing loaded on deck 1
    assert abs(next(m for m in msgs if m and "xfader" in m)["xfader"] + 0.5) < 1e-3


def test_crossfader_gain():
    assert mixxx.xfade_gain(-1.0, 0) == 1.0 and mixxx.xfade_gain(1.0, 0) == 0.0
    assert mixxx.xfade_gain(0.5, 2) == 1.0 and mixxx.xfade_gain(-0.5, 2) == 0.5 and mixxx.xfade_gain(1.0, 1) == 1.0


def test_library_finds_the_track_by_its_length(tmp_path):
    db = tmp_path / "mixxxdb.sqlite"
    with sqlite3.connect(db) as c:
        c.execute("CREATE TABLE track_locations (id INTEGER PRIMARY KEY, location TEXT)")
        c.execute("CREATE TABLE library (id INTEGER PRIMARY KEY, location INTEGER, artist TEXT, title TEXT, "
                  "duration REAL, samplerate INTEGER, bpm REAL, mixxx_deleted INTEGER)")  # fmt: skip
        c.executemany("INSERT INTO track_locations VALUES (?, ?)", [(1, "/m/a.mp3"), (2, "/m/b.mp3")])
        c.executemany(
            "INSERT INTO library VALUES (?, ?, ?, ?, ?, ?, ?, 0)",
            [(1, 1, "A", "Song A", 200.5, 44100, 128.0), (2, 2, "B", "Song B", 201.5, 44100, 128.0)],
        )
    lib = mixxx.Library(db)
    assert lib.find(int(2 * 44100 * 200.5), 44100, 128.0) == ("/m/a.mp3", "A", "Song A")
    assert lib.find(int(2 * 48000 * 200.5), 48000, 128.0) == ("", "", "")


def _u7(v, n):
    return [(int(v) >> (7 * i)) & 127 for i in reversed(range(n))]


def test_an_existing_midi_port_is_used_as_it_is(tmp_path, monkeypatch):
    """Like the IAC bus: a port that is already there (here: a stand-in made by the test) is opened, not created."""
    rtmidi = pytest.importorskip("rtmidi")
    monkeypatch.setattr(mixxx, "SETTINGS", [tmp_path / "Mixxx"])  # (never this computer's own Mixxx)
    (tmp_path / "Mixxx").mkdir()
    import os
    import time

    name = f"DL Test Bus {os.getpid()}"  # its own name: test runs in other worktrees make theirs at the same time
    bus = rtmidi.MidiOut()
    bus.open_virtual_port(name)
    src = mixxx.Mixxx(port=name, library=str(tmp_path / "none.sqlite"))
    try:
        assert src.out is None and "MIDI port" in src.name
        body = [0x01, 1, 1, *_u7(2**30 + 12345, 5), *_u7(2 * 44100 * 60, 5), *_u7(44100, 3)]
        body += [*_u7(2**27 + 10**6, 4), *_u7(128000, 4), *_u7(16383, 2), *_u7(1, 2)]
        bus.send_message([*mixxx.HEADER, *body, 0xF7])
        for _ in range(100):
            if src.state:
                break
            time.sleep(0.01)
        assert src.state[1]["pos"] == 12.345 and src.state[1]["bpm"] == 128.0
    finally:
        src.close()
        bus.close_port()


# ---------------------------------------------------------------- the steady clock


class FakeMixxx:
    """Mixxx's engine: a position set after every 4th audio buffer (over 1/15 s of 1024 frames at 48 kHz), the
    script reading it every 20 ms; both a little late now and then."""

    BUFFER = 1024 / 48000

    def __init__(self, truth, seed=1):
        rnd = random.Random(seed)
        self.truth = truth  # time → the track's position
        self.sets, t = [], 0.0
        while t < 40:
            self.sets.append((t + rnd.uniform(0, 0.004), truth(t)))
            t += 4 * self.BUFFER
        self.reads, t = [], 0.1
        while t < 38:
            self.reads.append(t + rnd.uniform(0, 0.006))
            t += 0.02

    def raw(self, t):
        return round([p for at, p in self.sets if at <= t][-1], 3)  # (the script sends milliseconds)


def follow(fake, speed=lambda t: 1.0, play=lambda t: True, steady=True, until=38.0):
    """What the show's clock says every 16.7 ms: [(time, position, playing)], and the book's events."""
    head, book, out, frame = mixxx.MixxxPlayhead(), DeckBook(), [], 0.11
    for t in fake.reads:
        while frame < t and frame < until:
            if book.decks:
                out.append((frame, book.decks[1].now(frame), book.decks[1].play))
            frame += 1 / 60
        raw = fake.raw(t)
        pos = head.at(raw, t, play(t), speed(t)) if steady else raw
        rate = speed(t) if play(t) else 0.0
        book.update([Deck(1, "a.mp3", pos, 300, play(t), 120, 120, 1.0, t, rate=rate)], now=t)
    return out, [e.kind for e in book.events]


def test_the_clock_is_steady_though_mixxx_moves_in_steps():
    fake = FakeMixxx(lambda t: 10 + t)
    backs = lambda o: sum(b[1] < a[1] - 1e-9 for a, b in zip(o, o[1:]))  # noqa: E731
    rough, _ = follow(fake, steady=False)
    assert backs(rough) > 100  # what it was: the lights' time going back several times a second
    out, events = follow(fake)
    assert backs(out) == 0
    off = [p - (10 + t) for t, p, _ in out if t > 1]
    assert max(off) - min(off) < 0.02 and max(map(abs, off)) < 0.025
    assert all(playing for *_, playing in out) and "seek" not in events


def test_the_clock_follows_a_seek_a_loop_and_a_tempo_change():
    out, events = follow(FakeMixxx(lambda t: 10 + t + (60 if t > 10 else 0)))
    assert events.count("seek") == 1
    assert all(abs(p - (70 + t)) < 0.03 for t, p, _ in out if t > 10.2)
    out, _ = follow(FakeMixxx(lambda t: 10 + t % 2))  # a 4-beat loop: at the next step of Mixxx's position
    assert all(abs(p - (10 + t % 2)) < 0.045 for t, p, _ in out if t > 1 and t % 2 > 0.13)
    tempo = FakeMixxx(lambda t: 10 + t + max(0, t - 10) * 0.08)
    out, events = follow(tempo, speed=lambda t: 1.08 if t > 10 else 1.0)
    assert all(abs(p - tempo.truth(t)) < 0.03 for t, p, _ in out if t > 1) and "seek" not in events


def test_the_clock_stops_with_the_deck():
    stop = FakeMixxx(lambda t: 10 + min(t, 10))
    out, events = follow(stop, play=lambda t: t < 10)
    assert all(abs(p - 20) < 0.09 and not playing for t, p, playing in out if t > 10.1)
    out, _ = follow(stop)  # "playing", the record held still
    assert all(abs(p - 20) < 0.03 for t, p, _ in out if t > 10.3) and all(p < 20.22 for _, p, _ in out)
    assert not any(playing for t, _, playing in out if t > 11)


def test_the_clock_does_not_run_forward_while_the_record_goes_back():
    back = FakeMixxx(lambda t: 100 + t if t < 10 else 120 - t)
    out, _ = follow(back)
    assert all(-0.03 < p - (120 - t) < 0.14 for t, p, _ in out if t > 10.5)


def test_the_clocks_numbers():
    """The same numbers as Amadeus Link's own (ReadersTests.cs and .swift): steps of 85 ms read every 20 ms, a seek,
    backwards, a seek, held still, stopped."""
    head, got = mixxx.MixxxPlayhead(), {}
    for i in range(300):
        k = i * 20 // 85 * 85
        raw = 10000 + k if i < 100 else 40000 + k if i < 150 else 50000 - k if i < 200 else 60000 + min(k, 5000)
        got[i] = head.at(raw / 1000, 5 + i * 0.02, i < 290, 1.02)
    want = {
        0: 10.0,
        3: 10.0612,
        4: 10.0816,
        7: 10.1328,
        30: 10.5970928,
        99: 11.979434811,
        100: 41.955,
        101: 41.9754,
        120: 42.39224,
        149: 42.977263841,
        150: 47.025,
        153: 46.94,
        170: 46.6,
        199: 46.09,
        204: 64.0783,
        230: 64.59711552,
        249: 64.978741077,
        256: 65.117632862,
        270: 65.0,
        289: 65.0,
        295: 65.0,
    }
    assert all(abs(got[i] - pos) < 1e-6 for i, pos in want.items())


def test_the_source_keeps_a_clock_per_deck(monkeypatch, tmp_path):
    """Two decks through the source itself; the script's numbers in, the show's positions out."""
    monkeypatch.setattr(mixxx, "SETTINGS", [tmp_path / "Mixxx"])
    monkeypatch.setattr(mixxx.sys, "platform", "win32")
    monkeypatch.setattr(mixxx.Mixxx, "_open_windows", lambda self, port: None)
    src, fakes = mixxx.Mixxx(), {1: FakeMixxx(lambda t: 10 + t), 2: FakeMixxx(lambda t: 90 + t, seed=2)}
    off = {1: [], 2: []}
    for i, t in enumerate(fakes[1].reads[:500]):
        monkeypatch.setattr(mixxx.time, "monotonic", lambda t=t: t)
        for n, fake in fakes.items():
            body = [0x01, n, 1, *_u7(2**30 + fake.raw(t) * 1000, 5), *_u7(2 * 44100 * (60 + n), 5), *_u7(44100, 3)]
            body += [*_u7(2**27 + 10**6, 4), *_u7(128000, 4), *_u7(16383, 2), *_u7(2 * i + n, 2)]
            src._midi([[*mixxx.HEADER, *body, 0xF7]])
        if t > 1:
            for n in fakes:
                off[n].append(src.decks[n].now(t + 0.01) - fakes[n].truth(t + 0.01))
    assert all(max(o) - min(o) < 0.02 and max(map(abs, o)) < 0.025 for o in off.values())


def test_the_mapping_is_there_before_mixxx_ever_ran_on_windows(tmp_path, monkeypatch):
    monkeypatch.setattr(mixxx, "SETTINGS", [tmp_path / "other", tmp_path / "Local" / "Mixxx"])
    monkeypatch.setattr(mixxx.sys, "platform", "darwin")
    assert mixxx.install_mapping() is None  # (macOS: Mixxx picks its place itself)
    monkeypatch.setattr(mixxx.sys, "platform", "win32")
    dest = mixxx.install_mapping()
    assert dest == tmp_path / "Local" / "Mixxx" / "controllers"
    assert {f.suffix for f in dest.iterdir()} == {".xml", ".js"}
    assert mixxx.settings_dir() == tmp_path / "Local" / "Mixxx"
