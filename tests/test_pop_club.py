"""A track the model (or a tag) calls pop that is built and sounds like a club track: the sound wins."""

import pytest

from amadeus.audio import form, genre
from tests.synthetic import synthetic_analysis

ARMIN = {"song": False, "instrumental_drops": 2, "kick_share": 0.93, "groove": 0.61, "bpm": 135.9,
         "reads_as": "house", "reads_lead": 1.75}  # fmt: skip


@pytest.fixture
def call(monkeypatch):
    a = synthetic_analysis()
    base = genre.facts(a)
    monkeypatch.setattr(genre, "overrides", lambda: {})

    def run(model=("pop", 0.79), tag="", **facts):
        monkeypatch.setattr(genre, "from_model", lambda artist, title: model)
        monkeypatch.setattr(genre, "tags", lambda path: {"artist": "A", "title": "T", "genre": tag})
        monkeypatch.setattr(genre, "facts", lambda a: {**base, **ARMIN, **facts})
        return genre.detect(a)

    return run


def test_a_club_track_called_pop_is_a_club_track(call):
    """Armin van Buuren's "South West North East (Spijt Komt Later)": pop to the model, for its title."""
    got = call()
    assert (got.genre, got.source) == ("edm", "sound")
    assert form.decide(got, {"song": False}) == "club"
    assert call(bpm=127.0).genre == "house"
    assert call(reads_as="techno").genre == "techno"
    assert call(instrumental_drops=0, reads_lead=7.4).genre == "edm"  # its sound alone is clear enough
    assert call(model=None, tag="Pop").genre == "edm"


@pytest.mark.parametrize(
    "facts",
    [
        {"instrumental_drops": 0, "reads_lead": 1.67},  # Ricchi e Poveri, Sarà perché ti amo
        {"song": True, "reads_lead": 4.1},  # sung through its loud parts
        {"song": None, "reads_lead": 4.1},  # not separated yet: can't tell
        {"kick_share": 0.63, "reads_lead": 3.55},  # Coldplay, A Sky Full of Stars
        {"reads_lead": 1.4},  # P!nk, Get the Party Started
        {"reads_as": "pop"},
        {"reads_as": "disco", "reads_lead": 3.0},
    ],
)
def test_pop_stays_pop(call, facts):
    got = call(**facts)
    assert (got.genre, got.source) == ("pop", "ai")


def test_only_a_pop_call_loses_to_it(call):
    assert call(model=("techno", 0.9)).genre == "techno"
