"""Risers (timecode/risers.py): heard where a tone glides up, and what the moving lights do with them."""

import numpy as np

from amadeus.timecode import risers

SR = risers.SR


def glide(low: float, high: float, a: float, end: float, total: float) -> np.ndarray:
    """A tone that glides from low to high Hz between two times, over a chord that stands still."""
    t = np.arange(int(total * SR)) / SR
    u = np.clip((t - a) / (end - a), 0, 1)
    f = low * (high / low) ** u
    tone = np.sin(2 * np.pi * np.cumsum(f) / SR) * ((t >= a) & (t < end))
    chord = sum(np.sin(2 * np.pi * q * t) for q in (220.0, 277.2, 329.6))
    noise = np.random.default_rng(1).normal(0, 0.02, len(t))
    return (0.3 * tone + 0.1 * chord + noise).astype(np.float32)


def test_a_rising_tone_is_a_riser_from_start_to_end():
    got = risers.measure(glide(300, 1500, 8.0, 16.0, 24.0))
    assert len(got) == 1
    assert abs(got[0][0] - 8.0) < 1.0 and abs(got[0][1] - 16.0) < 1.0


def test_a_falling_or_standing_tone_is_none():
    assert risers.measure(glide(1500, 300, 8.0, 16.0, 24.0)) == []
    assert risers.measure(glide(700, 700, 8.0, 16.0, 24.0)) == []
    assert risers.measure(np.zeros(1000, np.float32)) == []


def test_a_melody_that_steps_up_is_none():
    t = np.arange(24 * SR) / SR
    scale = 300 * 2 ** (np.array([0, 4, 7, 12, 7, 4]) / 12)
    y = 0.3 * np.sin(2 * np.pi * np.cumsum(scale[(t * 2).astype(int) % 6]) / SR)
    assert risers.measure(y.astype(np.float32)) == []


BLOCKS = [
    {"t": 0.0, "end": 16.0, "role": "break", "accent": "cyan"},
    {"t": 16.0, "end": 32.0, "role": "build", "accent": "magenta"},
    {"t": 32.0, "end": 48.0, "role": "drop", "accent": "white"},
    {"t": 48.0, "end": 64.0, "role": "break", "accent": "cyan"},
]
BEATS = np.arange(0, 64, 0.5)


def test_the_top_is_on_a_beat_and_held_until_the_drop():
    (r,) = risers.place([(18.0, 29.8)], BLOCKS, BEATS)
    assert (r["t"], r["end"], r["until"], r["accent"]) == (18.0, 30.0, 32.0, "magenta")
    (r,) = risers.place([(18.0, 32.6)], BLOCKS, BEATS)  # (never on into the drop)
    assert r["end"] == r["until"] == 32.0
    (r,) = risers.place([(2.0, 9.9)], BLOCKS, BEATS)  # (no drop follows: over at its top)
    assert r["end"] == r["until"] == 10.0


def test_a_drop_and_what_has_the_heads_already_keep_them():
    assert risers.place([(36.0, 44.0)], BLOCKS, BEATS) == []
    assert risers.place([(18.0, 30.0)], BLOCKS, BEATS, [(26.0, 31.0)]) == []
    (r,) = risers.place([(18.0, 30.0)], BLOCKS, BEATS, [(16.0, 22.0)])
    assert r["t"] == 22.0


def test_nothing_is_held_over_a_silence_nor_into_the_next_riser():
    (r,) = risers.place([(18.0, 26.0)], BLOCKS, BEATS, quiet=lambda a, b: True)
    assert r["end"] == r["until"] == 26.0
    a, b = risers.place([(17.0, 22.0), (25.5, 31.9)], BLOCKS, BEATS)
    assert a["until"] <= b["t"] and b["until"] == 32.0
