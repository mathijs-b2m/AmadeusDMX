"""Favourites: colours and gobos the user marks on a model, which the show prefers without being limited to them."""

from functools import cache
from types import SimpleNamespace

import pytest

from amadeus.engine.looks import LooksMixin
from amadeus.library import favorites, gobos
from amadeus.library import fixtures as fxlib

KEY = "beamz/fuze75b-beam"  # a colour wheel (red, blues, yellow, purple, orange, green) and 17 gobos
PURPLE, BLUE, GREEN = 5, 2, 9  # slot indices on its wheel


@pytest.fixture
def mine(monkeypatch, tmp_path):
    """Your fixtures in a folder of their own: favourites are saved there, the shipped library stays."""
    monkeypatch.setattr(fxlib, "USER_DIR", tmp_path)
    monkeypatch.setattr(fxlib, "library", cache(fxlib.library.__wrapped__))
    yield tmp_path


def test_favourites_are_saved_into_your_copy_and_cleared_again(mine):
    assert fxlib.set_favorites(KEY, "color", [PURPLE, GREEN]) == []
    assert fxlib.set_favorites(KEY, "gobo", [4]) == []
    assert (mine / f"{KEY}.json").exists()
    defn = fxlib.get(KEY)
    assert fxlib.favorites(defn, "color") == [PURPLE, GREEN] and fxlib.favorites(defn, "gobo") == [4]
    shown = favorites.describe(KEY)
    assert [c["index"] for c in shown["colors"] if c["favorite"]] == [PURPLE, GREEN]
    assert shown["colors"][0]["index"] == 1  # the open slot is no colour to prefer
    assert [g["number"] for g in shown["gobos"] if g["favorite"]] == [4]
    assert shown["gobos"][3]["picture"] and shown["gobos"][3]["name"] == "circles"
    assert fxlib.set_favorites(KEY, "color", []) == [] and fxlib.set_favorites(KEY, "gobo", []) == []
    assert "favorites" not in fxlib.get(KEY)


def test_favourites_outside_the_wheel_are_refused(mine):
    assert fxlib.set_favorites(KEY, "color", [0])  # the open slot
    assert fxlib.set_favorites(KEY, "gobo", [18])
    assert fxlib.set_favorites(KEY, "prism", [1])
    assert "favorites" not in fxlib.get(KEY)


def test_a_wheel_takes_a_favourite_colour_near_the_one_wanted_never_a_far_one(mine):
    between = (0.22, 0.12, 1.0)  # a blue leaning to violet: blue is a little nearer
    assert fxlib.nearest_slot(fxlib.get(KEY), between)["rgb"] == [0.0, 0.2, 1.0]
    fxlib.set_favorites(KEY, "color", [PURPLE])
    assert fxlib.nearest_slot(fxlib.get(KEY), between)["rgb"] == [0.5, 0.0, 1.0]  # the favourite wins
    assert fxlib.nearest_slot(fxlib.get(KEY), (0.0, 0.2, 1.0))["rgb"] == [0.0, 0.2, 1.0]  # a real blue stays blue
    fxlib.set_favorites(KEY, "color", [GREEN])
    assert fxlib.nearest_slot(fxlib.get(KEY), (1.0, 0.0, 0.0))["rgb"] == [1.0, 0.0, 0.0]  # red never turns green


def test_a_gobo_look_turns_up_favourites_more_often_but_not_only():
    assert gobos.rotation([1, 3, 7], []) == [1, 3, 7]
    turn = gobos.rotation([1, 3, 7], [3])
    assert sorted(turn) == [1, 3, 3, 3, 7]
    assert all(a != b for a, b in zip(turn, turn[1:]))  # spread out, never twice in a row
    other = gobos.rotation([1, 3], [9])  # a favourite of another style joins the look
    assert other.count(9) == 3 and {1, 3} <= set(other)
    assert gobos.calm_pick([4, 5, 9], [9]) == 9 and gobos.calm_pick([4, 5], [9]) == 4


def _looks(plan: list[str], drops=()) -> SimpleNamespace:
    looks = SimpleNamespace(
        plan=[SimpleNamespace(palette=p) for p in plan], drop_idx=set(drops), wheels={"h1": fxlib.get(KEY)}
    )
    looks._palettes_with_favourites = lambda: LooksMixin._palettes_with_favourites(looks)
    return looks


def _palettes(looks) -> list[str]:
    return [LooksMixin._favourite_palette(looks, i, p.palette) for i, p in enumerate(looks.plan)]


def test_a_phrase_leans_to_a_palette_of_this_track_that_shows_a_favourite(mine):
    fxlib.set_favorites(KEY, "color", [GREEN])
    plan = ["warm", "warm", "neon", "warm", "warm", "warm", "fire"]  # neon's lime turns the wheel green
    looks = _looks(plan, drops=[6])
    assert looks._palettes_with_favourites() == {"neon"}
    got = _palettes(looks)
    assert got[0] == got[1] == got[3] == "neon"  # two phrases in three lean
    assert got[5] == "warm"  # the third keeps the director's palette: preferred, not only
    assert got[6] == "fire"  # a drop brings its own
    fxlib.set_favorites(KEY, "color", [])
    assert _palettes(_looks(plan)) == plan  # no favourites: as planned


def test_a_track_whose_palettes_show_no_favourite_plays_as_planned(mine):
    fxlib.set_favorites(KEY, "color", [GREEN])
    plan = ["warm", "fire", "warm"]
    assert _palettes(_looks(plan)) == plan


def test_the_apps_read_and_mark_favourites(mine, monkeypatch):
    from amadeus.web import library as web

    monkeypatch.setattr(web, "event", lambda *_: None)
    post = SimpleNamespace(client="test", body=lambda: {"key": KEY, "colors": [GREEN], "gobos": [2, 4]})
    assert web.save_favorites(post) == {"saved": True, "problems": []}
    got = web.get_favorites(SimpleNamespace(query={"key": KEY}))
    assert [c["index"] for c in got["colors"] if c["favorite"]] == [GREEN]
    assert [g["number"] for g in got["gobos"] if g["favorite"]] == [2, 4]
    only_gobos = SimpleNamespace(client="test", body=lambda: {"key": KEY, "gobos": []})  # colours left as they are
    assert web.save_favorites(only_gobos)["saved"]
    assert fxlib.favorites(fxlib.get(KEY), "color") == [GREEN] and fxlib.favorites(fxlib.get(KEY), "gobo") == []
    bad = SimpleNamespace(client="test", body=lambda: {"key": KEY, "gobos": [99]})
    assert not web.save_favorites(bad)["saved"]


def test_a_show_puts_favourite_gobos_in_the_beam_more_often(mine):
    from dataclasses import replace

    import numpy as np

    from amadeus.director import RuleDirector, direct
    from amadeus.engine import Engine
    from amadeus.rig.loader import load_rig
    from tests.synthetic import synthetic_analysis

    a = synthetic_analysis()
    plan = list(direct(a, RuleDirector(), verbose=False))
    k = next(i for i, d in enumerate(plan) if d.section == "groove")
    plan[k] = replace(plan[k], beam_fx="gobo", gobo_style="dots", head_light="steady", dynamics="steady")
    d = plan[k]

    def gobos_played():
        e = Engine(a, plan, load_rig("tests/sets/small.json"), real_output=False)
        heads = {h["id"] for h in e.heads}
        seen = []
        for t in np.arange(d.start + 0.5, d.end - 0.5, 0.5):
            _, states = e.render(float(t))
            seen += [s.gobo + 1 for eid, s in states.items() if eid in heads and s.fx == "gobo"]
        return seen

    before = gobos_played()
    assert before and 4 not in before  # circles are rings, not dots
    fxlib.set_favorites(KEY, "gobo", [4])
    after = gobos_played()
    assert after.count(4) > len(after) / 3  # the favourite turns up most
    assert set(after) - {4}  # …but the look's own dots still play
