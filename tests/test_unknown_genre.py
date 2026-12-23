"""A track Amadeus can't tell the genre of (no AI, no tag, no style model): unknown, never a guess from its tempo."""

import numpy as np
import pytest

from amadeus.audio import form, genre, styles
from amadeus.director.style import SetGenre, style_for
from tests.synthetic import synthetic_analysis


@pytest.fixture(autouse=True)
def nothing_known(monkeypatch):
    monkeypatch.setattr(genre, "overrides", lambda: {})
    monkeypatch.setattr(genre, "from_model", lambda artist, title: None)
    monkeypatch.setattr(genre, "tags", lambda path: {})


@pytest.mark.parametrize("bpm", [92.0, 124.0, 145.0, 150.0, 174.0])
def test_a_tempo_names_no_genre(bpm):
    call = genre.detect(synthetic_analysis(bpm=bpm))
    assert (call.genre, call.source, call.program) == ("", "unknown", None)


def test_little_groove_is_not_a_film_score(monkeypatch):
    """A hardstyle track whose groove was hard to find got the cinematic program."""
    a = synthetic_analysis(bpm=150.0)
    loose = {**genre.facts(a), "groove": 0.1, "pump_db": 8.0, "tonal": 0.85, "dynamics_db": 14.0}
    monkeypatch.setattr(genre, "facts", lambda a: loose)
    assert genre.detect(a).program is None


def test_what_it_hears_still_counts(monkeypatch):
    a = synthetic_analysis()
    base = genre.facts(a)
    assert genre.detect(a, song={"song": True}).genre == "pop"  # a voice sings through it
    for facts, out in (
        ({"reads_as": "techno", "reads_lead": 2.4}, "techno"),  # its whole sound
        ({"reads_as": "techno", "reads_lead": 1.1}, ""),  # as much like something else
        ({"reads_as": "ambient", "reads_lead": 3.0}, ""),  # not on a beat like this
        ({"reads_as": "", "reads_lead": 3.0}, ""),
    ):  # polka: no show of its own
        monkeypatch.setattr(genre, "facts", lambda a, f=facts: {**base, **f})
        assert genre.detect(a).genre == out


def test_the_styles_add_up_to_our_genres():
    names = ["Electronic---House", "Electronic---Deep House", "Pop---Ballad", "Rock---Heavy Metal", "Reggae---Dub"]
    of = lambda *p: styles.facts(np.array([p, p]), names)  # noqa: E731
    assert of(0.3, 0.3, 0.2, 0.0, 0.0) == {"reads_as": "house", "reads_lead": 3.0}
    assert of(0.1, 0.0, 0.0, 0.5, 0.0)["reads_as"] == "metal"
    assert of(0.1, 0.0, 0.0, 0.0, 0.5)["reads_as"] == ""
    assert {styles.genre_of(n) or "house" for n in names} <= set(genre.GENRES)


def test_an_unknown_track_has_no_style_and_asks_again():
    s = SetGenre()
    assert s.genre_for("a.mp3", "", "unknown") == "" and style_for("") is None
    assert s.current is None and not s.recent  # it says nothing about the set
    assert s.genre_for("a.mp3", "hardstyle", "sound") == "hardstyle"  # the pack was installed meanwhile


def test_the_form_still_comes_from_the_audio():
    call = genre.GenreCall("", "unknown")
    assert form.decide(call, {"song": False}) == "club" and form.decide(call, {"song": None}) == ""


def test_a_clearly_heard_genre_keeps_its_own_style_in_a_set(monkeypatch):
    """Macy Gray's "I Try" on a computer with the genre pack only: heard as rock (1.7 times the next genre), and lit
    as techno, because a techno track came first."""
    a = synthetic_analysis()
    base = genre.facts(a)

    def heard(reads, lead, **more):
        monkeypatch.setattr(genre, "facts", lambda a: {**base, "reads_as": reads, "reads_lead": lead, **more})
        call = genre.detect(a)
        return call.genre, call.source

    s = SetGenre()
    assert s.genre_for("adagio", *heard("techno", 2.4)) == "techno"
    assert heard("rock", 1.7) == ("rock", "sound")
    assert s.genre_for("macy", *heard("rock", 1.7)) == "rock"
    assert s.genre_for("house", *heard("house", 3.0)) == "techno"  # a neighbour: one show with the set
    song = heard("rock", 1.7, song=True)  # its instruments separated: a song, by what leads it
    assert song == ("pop", "sound") and s.genre_for("song", *song) == "pop"
    assert heard("house", 1.7, song=True) == ("pop", "audio")  # sung house: the form alone is a guess
