"""Disco and pop keep to the beat: boom-tak, every light switching on on a beat, the accent lights hitting the
snare on 2 and 4 now and then instead of following a syncopated guitar or synth."""

from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from amadeus.director import RuleDirector, direct
from amadeus.director.style import style_for
from amadeus.engine import Engine, landings
from amadeus.engine.timing import GRID_SNAP, on_beats
from amadeus.rig.groups import head_groups, laser_list
from amadeus.rig.loader import load_rig
from tests.synthetic import synthetic_analysis

SETS = sorted((Path(__file__).parent / "sets").glob("*.json"))
FPS = 40


def _engine(genre: str, rig: dict, accents: bool = True):
    a = replace(synthetic_analysis(bpm=118), style=genre)
    style = style_for(genre)
    plan = direct(a, RuleDirector(head_groups(rig), laser_list(rig), bool(rig.get("screen")), style), verbose=False)
    if accents:  # a syncopated guitar over the groove: the lead's notes a sixteenth after the beat
        plan = [replace(d, trigger="backbeat", intensity=2) if d.section == "groove" else d for d in plan]
    return a, plan, Engine(a, plan, rig)


def _switch_ons(e, a, rig) -> np.ndarray:
    ids = [x["id"] for x in rig["elements"] if x["kind"] in ("head", "par")]
    ts = np.arange(0.05, a.duration - 0.1, 1 / FPS)
    lv = np.array([[max(s[i].dimmer, s[i].white) for i in ids] for s in (e.render(float(t))[1] for t in ts)])
    rise = np.diff(lv, axis=0) >= 0.25
    first = rise & ~np.vstack([np.zeros((1, rise.shape[1]), bool), rise[:-1]])
    return ts[1:][first.any(axis=1)]


def test_on_beats_moves_hits_onto_the_beat_and_drops_the_ones_between():
    beats = np.arange(8) * 0.5
    t = np.array([0.02, 0.24, 0.49, 0.52, 1.13, 1.5])
    s = np.array([0.5, 0.9, 0.4, 0.8, 0.7, 0.6], np.float32)
    bt, bs = on_beats(t, s, beats)
    assert list(bt) == [0.0, 0.5, 1.5]  # 0.24 (an eighth) and 1.13 (a sixteenth) are dropped
    assert list(bs) == pytest.approx([0.5, 0.8, 0.6])  # one per beat, the strongest
    assert GRID_SNAP * 0.5 < 0.13


@pytest.mark.parametrize("genre", ["disco", "pop"])
@pytest.mark.parametrize("path", SETS, ids=lambda p: p.stem)
def test_disco_and_pop_lights_switch_on_on_the_beat(genre, path):
    rig = load_rig(path)
    a, plan, e = _engine(genre, rig)
    assert e.on_grid
    ons = _switch_ons(e, a, rig)
    beats, tol = np.asarray(a.beats), 1.5 / FPS + 0.01
    eighths = np.sort(np.concatenate([beats, (beats[1:] + beats[:-1]) / 2]))
    off = np.abs(ons[:, None] - beats[None, :]).min(axis=1) > tol
    off8 = np.abs(ons[:, None] - eighths[None, :]).min(axis=1) > tol
    strobe = np.array([next(d for d in plan if d.start <= t < d.end).head_light == "strobe" for t in ons])
    roll = np.array([e._roll_at(float(t)) is not None for t in ons])  # (a snare roll into a drop: its own hits)
    out = landings.BURST_BEATS * np.median(np.diff(beats)) + tol
    bursts = [drop for drop, name in e.landings if name == "burst"]
    burst = np.array([any(0 <= t - drop < out for drop in bursts) for t in ons])  # (a drop's hit shooting outwards)
    bad = np.where(strobe, off8, off) & ~roll & ~burst  # (the heads' strobe: on the beat grid's eighths)
    assert bad.sum() == 0, ons[bad][:10]


def test_house_still_follows_the_synth():
    rig = load_rig(SETS[0])
    _, _, e = _engine("house", rig)
    assert not e.on_grid and len(e.lead_t) and not np.isin(e.lead_t, e.beats).all()


def test_the_accent_lights_hit_the_snare_on_two_and_four_now_and_then():
    rig = load_rig(SETS[0])
    a, plan, e = _engine("pop", rig)
    pos = np.searchsorted(a.beats, e.stab_t) % 4  # (the synthetic track's bars start on beat 0)
    assert len(e.stab_t) and set(pos.tolist()) <= {1, 3}
    assert set(e.snare_t) >= set(e.stab_t)
    with_tak = [i for i, d in enumerate(plan) if ((e.stab_t >= d.start) & (e.stab_t < d.end)).any()]
    grooves = [i for i, d in enumerate(plan) if d.section in ("groove", "verse")]
    assert all(i % 2 == 1 for i in with_tak if i in grooves)  # every other groove: now and then, not all along
    assert all(f == "snare" for f in e.accent_family)
