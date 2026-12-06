"""The AI director's assignment: every option equal, whatever its place in the list (2026-12-06 count: the model never
picked the movements listed last). The variety over a night is show/repertoire.py's."""

from amadeus.director.prompt import ASSIGNMENT, questions_for, shuffled_for_track
from amadeus.director.vocabulary import MOVEMENTS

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
