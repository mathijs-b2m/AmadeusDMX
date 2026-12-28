"""The steps of a riff (amadeus/timecode/steps.py): every note and stutter where it sounds, only real riffs are played
note for note, and the lights are dark between the steps."""

import numpy as np

from amadeus.timecode import steps

BEAT = 60 / 128
BAR = 4 * BEAT
RIFF = (0, 8, 9, 10, 12, 14, 16, 18, 20, 22, 24, 28)  # in thirty-seconds: a boom, a stutter, sixteenths


def song(pattern, bars=8, tone=700.0, noise=0.0):
    n = int((bars * BAR + 0.5) * steps.SR)
    y = np.random.default_rng(1).normal(0, 1e-3 + noise, n)
    at = [b * BAR + p * BAR / 32 for b in range(bars) for p in (pattern(b) if callable(pattern) else pattern)]
    for t in at:
        k = np.arange(int(0.04 * steps.SR)) / steps.SR
        i = int(t * steps.SR)
        y[i : i + len(k)] += 0.5 * np.sin(2 * np.pi * tone * k) * np.exp(-k / 0.02)
    beats = np.arange(0, (bars + 1) * 4) * BEAT
    lines = [(b * BAR, (b + 1) * BAR) for b in range(bars)]
    return steps.measure(y.astype(np.float32), 0.0, beats), np.array(at), lines


def test_every_step_is_found_where_it_sounds():
    got, at, _ = song(RIFF)
    for t in at[1:]:
        assert np.min(np.abs(got.t - t)) < 0.012, t
    assert len(got.t) <= len(at) + 2


def test_a_repeating_stutter_is_a_riff_and_other_drops_are_not():
    got, _, bars = song(RIFF)
    assert len(steps.riff_bars(got, bars)) == len(bars)
    for other in ((0, 8, 16, 24), tuple(range(0, 32, 2)), tuple(range(32))):  # a kick, sixteenths, a roll
        got, _, bars = song(other)
        assert not steps.riff_bars(got, bars)
    fill = lambda b: RIFF if b == 3 else (0, 8, 16, 24)  # noqa: E731
    got, _, bars = song(fill)
    assert not steps.riff_bars(got, bars)


def test_the_lights_play_each_step_and_are_dark_between():
    got, at, _ = song(RIFF)
    groups = [["a"], ["b"], ["c"], ["d"]]
    for way in steps.WAYS:
        hits = steps.play(got, BAR, 3 * BAR, groups, BEAT, way)
        assert len(hits) == 2 * len(RIFF)
        for q, nxt in zip(hits, hits[1:]):
            assert q["t"] + q["hold"] + q["rel"] < nxt["t"] - 0.02
        assert hits[0]["what"] == "boom" and set(hits[0]["who"]) == set("abcd")
        stutter = [q for q in hits[: len(RIFF)] if q["what"] == "stutter"]
        assert len(stutter) == 3 and not set(stutter[0]["who"]) & set(stutter[1]["who"])
