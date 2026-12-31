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


THREES = (0, 2, 4, 6, 8, 10, 12, 14, 16, 18, 22)  # in sixteenth triplets: three to two beats, as in Shot Me Down


def in_threes(pattern, late=0.0):
    """That riff in triplets, all of it `late` seconds beside the beat grid."""
    return song(lambda b: [32 * (p / 24 + late / BAR) for p in (pattern(b) if callable(pattern) else pattern)])


def test_a_riff_in_triplets_is_one_too_and_stays_where_it_was_heard():
    for late in (0.0, 0.02):  # (on the grid, and as far beside it as that record is)
        got, at, bars = in_threes(THREES, late)
        assert not steps.riff_bars(got, bars)
        played, spans = steps.riffs(got, bars)
        assert len(spans) == len(bars)
        for t in at[1:]:
            assert np.min(np.abs(played.t - t)) < 0.012, t


def test_the_riff_goes_on_under_a_roll():
    roll = lambda b: (*THREES, 18.75, 19.5) if b in (2, 5) else THREES  # noqa: E731
    got, _, bars = in_threes(roll)
    assert len(steps.riffs(got, bars)[1]) == len(bars)


def test_straight_drops_and_a_single_triplet_fill_are_no_triplet_riff():
    for other in (RIFF, (0, 8, 16, 24), tuple(range(0, 32, 2)), tuple(range(32)), (0, 6, 12, 16, 22, 28)):
        got, _, bars = song(other)
        assert not steps.triplet_bars(got, bars)
    got, _, bars = in_threes(lambda b: THREES if b == 3 else (0, 6, 12, 18))
    assert not steps.triplet_bars(got, bars)


def test_a_straight_riff_is_played_as_before():
    got, _, bars = song(RIFF)
    played, spans = steps.riffs(got, bars)
    assert played is got and spans == steps.riff_bars(got, bars)


def test_a_triplet_riff_on_one_note_uses_all_the_heads():
    got, _, bars = in_threes(THREES)
    played, _ = steps.riffs(got, bars)
    for groups in ([["a"], ["b"]], [["a"], ["b"], ["c"]], [["a"], ["b"], ["c"], ["d"]], [["a"]], []):
        hits = [q for q in steps.play(played, BAR, 5 * BAR, groups, BEAT) if q["what"] == "step"]
        assert hits
        if len(groups) == 4:
            assert all(set(x["who"]) != set(y["who"]) for x, y in zip(hits, hits[1:]))
            assert {i for q in hits for i in q["who"]} == set("abcd")
