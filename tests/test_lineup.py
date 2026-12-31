"""A copy of a streamed track lined up with what djay plays, from the level djay sends (show/lineup.py)."""

import json
import time
from types import SimpleNamespace

import numpy as np
import pytest
import soundfile as sf

from amadeus.show import lineup
from amadeus.show.sources.djay_osc import Osc, message

SR = 8000


def music(seconds: float, start: float = 0.0, repeat: float = 0.0):
    """Hits of all sizes at uneven moments; the same ones `start` s later for the copy."""
    rng = np.random.default_rng(5)
    t = np.cumsum(rng.uniform(0.12, 0.7, 600))
    loud = rng.uniform(0.08, 0.9, len(t))
    if repeat:
        t, loud = np.arange(0.2, 200, repeat), np.full(int(np.ceil((200 - 0.2) / repeat)), 0.8)
    y = np.zeros(int((seconds + 3) * SR))
    for x, v in zip(t, loud):
        x = x + start
        if 0 <= x < seconds:
            n = np.arange(int(0.5 * SR))
            y[int(x * SR) : int(x * SR) + len(n)] += v * np.exp(-n / SR / 0.08) * np.sin(2 * np.pi * 200 * n / SR)
    return y[: int(seconds * SR)]


def song(tmp_path, **kw):
    """The copy on disk, and the level djay sends of the stream."""
    f = tmp_path / "T [streamed-x].wav"
    sf.write(f, music(120, **kw), SR)
    f.with_suffix(".json").write_text(json.dumps({"length": 120.0}))
    own = tmp_path / "stream.wav"
    sf.write(own, music(120, repeat=kw.get("repeat", 0.0)), SR)
    return f, lineup.envelope(str(own))[0]


def play(f, env, a, b, lines=None):
    lines = lines or lineup.Lineup()
    for k in range(int(a * 50), int(b * 50)):
        deck = SimpleNamespace(file=str(f), play=True, level=(k / 50, float(env[k * 2])))
        lines.at(deck, SimpleNamespace(path=str(f)), k / 50)
        c = lines.copies[str(f)]
        while c.busy:
            time.sleep(0.002)
    return lines


def at(lines, f, pos):
    return lines.copies[str(f)].at(pos)


def test_a_copy_that_starts_later_is_lined_up_and_remembered(tmp_path, capsys):
    f, env = song(tmp_path, start=0.98)
    lines = play(f, env, 5, 100)
    for pos in (0.0, 50.0, 110.0):
        assert at(lines, f, pos) == pytest.approx(pos + 0.98, abs=0.03)
    assert "lined up" in capsys.readouterr().out
    meta = json.loads(f.with_suffix(".json").read_text())
    assert meta["length"] == 120.0 and meta["lineup"] == pytest.approx(0.98, abs=0.03)
    again = lineup.Copy(str(f), str(f))
    assert again.at(60.0) == pytest.approx(60.98, abs=0.03)  # (the next time, from the first second)


def test_a_jump_in_the_song_is_no_problem(tmp_path):
    f, env = song(tmp_path, start=-0.6)
    lines = play(f, env, 3, 14)
    lines = play(f, env, 60, 71, lines)
    lines = play(f, env, 30, 41, lines)
    assert at(lines, f, 40.0) == pytest.approx(39.4, abs=0.05)


def test_a_copy_that_is_in_place_stays_so(tmp_path):
    f, env = song(tmp_path)
    assert at(play(f, env, 3, 60), f, 50.0) == 50.0


def test_the_same_kick_over_and_over_says_nothing(tmp_path):
    """Every beat fits as well as the next: no guess, the copy plays as it was."""
    f, env = song(tmp_path, start=1.0, repeat=0.47)
    assert at(play(f, env, 3, 60), f, 50.0) == 50.0


def test_silence_and_another_song_say_nothing(tmp_path):
    f, env = song(tmp_path, start=1.0)
    assert at(play(f, np.full(len(env), -300.0), 3, 40), f, 50.0) == 50.0
    noise = np.random.default_rng(1).uniform(-30, -5, len(env))
    assert at(play(f, noise, 3, 60), f, 50.0) == 50.0


def test_djays_meter_is_read_with_its_position():
    osc = Osc(listen=False)
    for k in range(20):
        t = 100 + k / 50
        osc.packet(message("/djay/turntable2/playback/time", 30 + k / 50), t)
        osc.packet(message("/djay/mixer/turntable2/meter", -12.5), t)
    pos, level = osc.decks[2].level
    assert level == -12.5 and pos == pytest.approx(30 + 19 / 50, abs=0.01)
