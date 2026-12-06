"""The AI director's assignment: the whole repertoire, not a few favourites (2026-12-06 count: the model never picked
the movements listed last, and pendulum/sway filled whole songs)."""

import dataclasses
from collections import Counter
from types import SimpleNamespace

from amadeus.director.llm import FRESH, OpenAIDirector
from amadeus.director.prompt import ASSIGNMENT, build_prompt, questions_for, shuffled_for_track, so_far
from amadeus.director.rules import RuleDirector
from amadeus.director.vocabulary import MOVEMENTS
from tests.synthetic import synthetic_analysis

NAMES = [m for m, _ in MOVEMENTS]


def movement_order(qs):
    return [c["value"] for c in next(q for q in qs if q["name"] == "movement")["choices"]]


def test_every_movement_is_named_in_the_assignment():
    for m in NAMES:
        assert m in ASSIGNMENT, m


def test_options_come_in_an_order_of_the_tracks_own():
    qs = questions_for(None)
    a = shuffled_for_track(qs, "/x/One.wav")
    assert sorted(movement_order(a)) == sorted(NAMES)
    assert movement_order(a) == movement_order(shuffled_for_track(qs, "/z/One.wav"))  # same track, same order
    lasts = {movement_order(shuffled_for_track(qs, f"t{n}.wav"))[-1] for n in range(30)}
    assert len(lasts) > 5  # no movement is always read last
    assert movement_order(qs) == NAMES  # (the director's own list stays as it is)


def test_every_look_question_is_shuffled_but_the_section():
    qs = questions_for(None)
    order = {q["name"]: [c["value"] for c in q.get("choices", [])] for q in qs}
    moved = set()
    for n in range(10):
        for q in shuffled_for_track(qs, f"t{n}.wav"):
            if [c["value"] for c in q.get("choices", [])] != order[q["name"]]:
                moved.add(q["name"])
    assert {"movement", "formation", "head_light", "head_color", "par_base", "trigger"} <= moved
    assert "section" not in moved


def test_the_prompt_says_what_the_track_played_and_what_not_yet():
    a = synthetic_analysis()
    rules, hist = RuleDirector(), []
    for i in range(3):
        hist.append(dataclasses.replace(rules.decide(a, i, hist), movement="pendulum"))
    text = build_prompt(a, 3, hist)
    assert "This track so far (3 phrases)" in text and "pendulum ×3" in text
    moves = next(line for line in so_far(hist).splitlines() if line.startswith("movement:"))
    assert "interleave" in moves.split("not used yet")[1] and "pendulum" not in moves.split("not used yet")[1]
    lights = next(line for line in so_far(hist).splitlines() if line.startswith("head_light:"))
    assert "not used yet" in lights  # (every layer, not only the movement)


def fake(movement="pendulum"):
    """A director whose model always prefers `movement`, the rest in the vocabulary's order."""
    d = OpenAIDirector.__new__(OpenAIDirector)
    d.model, d.timings, d.cache, d.cache_file = "m", [], {}, None
    d.groups = d.lasers = d.style = d.theme = None
    d.screen = d.fog = d.outdoor = False
    d.questions = questions_for(None)
    d.fallback = RuleDirector()
    probs = [{"value": movement, "probability": 0.5}] + [
        {"value": m, "probability": 0.4 / len(NAMES)} for m in NAMES if m != movement
    ]
    answers = {"movement": {"type": "choice", "choice": movement, "probabilities": probs, "confidence": 0.9}}
    d._ask = lambda prompt: answers
    d.client = SimpleNamespace()
    return d


def test_a_favourite_gives_way_once_it_played_a_few_phrases():
    a = synthetic_analysis()
    director, hist = fake("pendulum"), []
    for i in range(len(a.phrases)):
        hist.append(director.decide(a, i, hist))
    played = Counter(h.movement for h in hist)
    assert played["pendulum"] <= FRESH["movement"] + 1, played
    assert len(played) >= min(len(a.phrases) // 2, 6), played
