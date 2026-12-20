"""A groove that runs on past the 4-bar grid: the calm phrase starts where the beat falls away, not bars before
("Everything Is Connected": the lights went mellow at 1:58 while the beat ran on to 2:02)."""

import numpy as np

from amadeus.audio.phrases import _bar_energy, _falls, _land_on_falls, build_phrases

FPS = 50
BEAT = 25  # frames: 120 BPM, a bar is 2 s


def bars_of(levels: list[tuple[int, float]], n: int) -> np.ndarray:
    """The energy per bar: (from this bar on, this level)."""
    e = np.zeros(n)
    for start, level in levels:
        e[start:] = level
    return e


def test_a_fall_is_where_the_energy_drops_and_stays_down():
    e = bars_of([(0, 0.2), (8, 0.9), (26, 0.2), (40, 0.9)], 56)
    assert _falls(e) == [26]


def test_a_breath_or_a_fill_is_no_fall():
    e = bars_of([(0, 0.9), (15, 0.2), (16, 0.9), (30, 0.3), (32, 0.9)], 48)  # one bar and two bars out
    assert _falls(e) == []


def test_a_slow_fade_is_no_fall():
    e = np.concatenate([np.full(16, 0.9), np.linspace(0.9, 0.1, 16), np.full(16, 0.1)])
    assert _falls(e) == []


def test_the_nearest_boundary_moves_onto_the_fall():
    e = bars_of([(0, 0.2), (8, 0.9), (26, 0.2)], 48)
    got = _land_on_falls([(0, 8), (8, 24), (24, 40), (40, 48)], [26], e, set())
    assert got == [(0, 8), (8, 26), (26, 40), (40, 48)]


def test_a_drop_boundary_stays_where_it_is():
    e = bars_of([(0, 0.2), (8, 0.9), (26, 0.2)], 48)
    got = _land_on_falls([(0, 8), (8, 24), (24, 40), (40, 48)], [26], e, {24})
    assert got == [(0, 8), (8, 24), (24, 40), (40, 48)]  # and two bars is too short to split off


def test_a_fall_far_from_any_boundary_splits_its_phrase():
    e = bars_of([(0, 0.9), (24, 0.2)], 48)
    got = _land_on_falls([(0, 16), (16, 32), (32, 48)], [24], e, set())
    assert got == [(0, 16), (16, 24), (24, 32), (32, 48)]


def track(bars: int, levels: list[tuple[int, float]]):
    """A four-on-the-floor track at 120 BPM: the low end and loudness per bar as given, a kick on every loud beat."""
    n = bars * 4 * BEAT
    level = np.zeros(n)
    for start, v in levels:
        level[start * 4 * BEAT :] = v
    beat_times = np.arange(bars * 4 + 1) * BEAT / FPS
    on = level[(np.arange(bars * 4) * BEAT)] > 0.5
    kicks = beat_times[:-1][on]
    feats = {
        "rms": level * 20 - 10,
        "sub": level * 30 - 10,
        "bass": level * 30 - 10,
        "mid": np.full(n, 5.0),
        "high": np.full(n, -10.0),
        "air": np.full(n, -20.0),
        "centroid": np.full(n, 2000.0),
    }
    empty = (np.zeros(0), np.zeros(0))
    onsets = {"kick": (kicks, np.ones(len(kicks))), "snare": empty, "hat": empty, "accent": empty, "lead": empty}
    return feats, beat_times, onsets


def test_the_calm_phrase_starts_when_the_beat_stops():
    # quiet intro 8 bars, a groove of 18 bars (two past the grid's 16), a 16-bar breakdown, the groove again
    feats, beat_times, onsets = track(64, [(0, 0.15), (8, 0.9), (26, 0.15), (42, 0.9)])
    assert list(_bar_energy(feats, FPS, beat_times[::4])[24:28].round(1)) == [1.0, 1.0, 0.0, 0.0]
    phrases = build_phrases(feats, FPS, beat_times, np.arange(0, len(beat_times), 4), onsets)
    starts = [round(p.start, 2) for p in phrases]
    assert 52.0 in starts  # bar 26
    assert 48.0 not in starts  # not on the grid's bar 24, with two bars of groove left
