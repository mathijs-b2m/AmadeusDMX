"""Each track starts at its own place in the rule director's look lists: over a night every look comes up, not the
first few of each list over and over. The same track always gets the same plan."""

from collections import Counter
from dataclasses import replace

from amadeus.director import RuleDirector, direct, rules
from tests.synthetic import synthetic_analysis


def _plans(monkeypatch, names):
    monkeypatch.setattr(rules, "TRACK_OFFSETS", True)
    a = synthetic_analysis()
    return {n: direct(replace(a, path=f"{n}.wav"), RuleDirector(), verbose=False) for n in names}


def test_tracks_start_at_their_own_place_and_keep_it(monkeypatch):
    plans = _plans(monkeypatch, [f"track {k}" for k in range(30)])
    firsts = {tuple(d.movement for d in p) for p in plans.values()}
    assert len(firsts) > 20  # the tracks' plans differ
    again = _plans(monkeypatch, ["track 3"])["track 3"]
    assert [d.movement for d in again] == [d.movement for d in plans["track 3"]]  # the same track, the same plan


def test_a_night_plays_every_drop_and_groove_look(monkeypatch):
    plans = _plans(monkeypatch, [f"track {k}" for k in range(60)])
    seen = Counter(d.movement for p in plans.values() for d in p if d.section in ("drop", "groove"))
    lists = {look[4] for s in ("drop", "groove") for look in rules.RULE_LOOKS[s]}
    missing = {m for m in lists if m not in seen}
    assert not missing - {"bed", "pour", "tilt_wave"}, missing  # (the arc turns some into others in calm grooves)
    assert seen["interleave"] > 0
