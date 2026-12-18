"""Rhythm: a drum's pattern over the slots of a cell (the dembow as a template), the hits on a pattern, swing, and the
beats a bar counts."""

import numpy as np

from amadeus.audio import dembow, families, rhythm
from tests.synthetic import synthetic_analysis


def _hits(times):
    times = np.sort(np.asarray(times, float))
    return times, np.full(len(times), 0.8, np.float32)


def test_the_dembow_is_a_template():
    a = synthetic_analysis(bpm=95.0)
    beat = 60 / 95.0
    cells = a.beats[::2]
    a.onsets["snare"] = _hits(np.concatenate([cells + 0.75 * beat, cells + 1.5 * beat]))  # 3+3+2
    assert dembow.dembow(a) == rhythm.pattern(a, "dembow") > 0.4
    a.onsets["snare"] = _hits(a.beats[1::2])  # a backbeat
    assert rhythm.pattern(a, "dembow") == 0.0


def test_a_new_template_is_one_entry():
    tpl = rhythm.Template(("snare",), on=(4, 12), against=((0, 1.0), (8, 1.0)), cell_beats=4, steps=16)
    h = np.zeros(16)
    h[[4, 12]] = 0.5
    assert tpl.score(h) == 0.5
    h[0] = 0.5
    assert tpl.score(h) == 0.0


def test_pattern_hits_keep_the_part_and_drop_the_ghost_notes():
    a = synthetic_analysis(bpm=112.0)
    beat = 60 / 112.0
    bars = a.beats[::4]
    part = np.concatenate([bars + 0.75 * beat, bars + 2.5 * beat])  # the 4th and the 11th 16th of the bar
    rng = np.random.default_rng(1)
    ghosts = rng.choice(a.beats, 20) + rng.choice([0.25, 1.25], 20) * beat  # here and there, nowhere twice
    a.onsets["snare"] = _hits(np.concatenate([part, ghosts]))
    t, s = rhythm.pattern_hits(a, ("snare",), 4, 16, 0.1)
    assert len(t) >= 0.95 * len(part)
    assert all(np.min(np.abs(part - x)) < 0.01 for x in t)  # only the part
    assert np.min(np.diff(t)) >= 0.5 * beat - 1e-6


def test_swing_is_where_the_and_lands():
    a = synthetic_analysis(bpm=100.0)
    beat = 60 / 100.0
    b = a.beats[:-1]
    a.onsets["hat"] = _hits(np.concatenate([b, b + 0.5 * beat]))
    assert abs(rhythm.swing(a)["swing8"] - 0.5) < 0.02
    a.onsets["hat"] = _hits(np.concatenate([b, b + (2 / 3) * beat]))
    f = rhythm.swing(a)
    assert abs(f["swing8"] - 0.667) < 0.02 and f["triplets"] > 0.9
    late = 0.03  # a grid this much before the hits is no swing
    a.onsets["hat"] = _hits(np.concatenate([b + late, b + 0.5 * beat + late]))
    assert abs(rhythm.swing(a)["swing8"] - 0.5) < 0.02


def _bars_of(period: int) -> dict:
    """A track whose low end accents one beat in `period` and whose highs repeat every `period` beats."""
    a = synthetic_analysis(bpm=120.0)
    n = len(a.bands_db["sub"])
    t = np.arange(n) / a.fps
    beat = 60 / 120.0
    k = np.clip(((t - 0.5) / beat).astype(int), 0, None)
    phase = ((t - 0.5) % beat) / beat
    accent = np.where(k % period == 0, 12.0, 0.0)
    low = -40 + accent * np.exp(-phase / 0.15) + 4 * np.exp(-phase / 0.1)
    a.bands_db["sub"] = a.bands_db["bass"] = low.astype(np.float32)
    bump = 0.2 + 0.6 * (k % period) / period  # a hat on another 16th on each beat of the bar
    a.bands_db["high"] = (-40 + 10 * np.exp(-(((phase - bump) / 0.04) ** 2))).astype(np.float32)
    return rhythm.bars(a)


def test_bars_of_three_and_of_four():
    assert _bars_of(3)["bar_beats"] == 3
    assert _bars_of(4)["bar_beats"] == 4
    assert rhythm.bars(synthetic_analysis())["bar_beats"] == 4


def test_families_count_a_family_against_its_rivals():
    names = ["A---x", "A---y", "B---z"]
    styles = np.array([[0.6, 0.1, 0.2], [0.1, 0.0, 0.8]])
    family = ("A---x", "A---y", "A---missing")  # (a style the model doesn't know is left out)
    assert families.judge(styles, names, "a", family, ("B---z",)) == {"a": 0.4, "a_lead": 0.5}
    assert set(families.facts(np.zeros((2, 3)), names)) == {"afro", "afro_lead"}
