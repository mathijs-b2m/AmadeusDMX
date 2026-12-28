"""CMY heads take their next colour in the dark: the filters don't travel to a colour nobody sees between two flashes,
and a flash doesn't open on filters still on their way."""

from pathlib import Path

import numpy as np
import pytest

from amadeus.director import RuleDirector, direct
from amadeus.engine import Engine
from amadeus.engine import wheels as W
from amadeus.engine.realism import CMY_PER_S, Realism
from amadeus.engine.state import State
from amadeus.rig.groups import head_groups, laser_list
from amadeus.rig.loader import load_rig
from tests.synthetic import synthetic_analysis

FPS = 40
RIG = Path(__file__).parent / "sets" / "concert60.json"  # (MAC Encores: CMY)
BLUE, RED, ORANGE = (0.0, 0.0, 1.0), (1.0, 0.0, 0.0), (1.0, 0.6, 0.0)


@pytest.fixture(scope="module")
def engine():
    a, rig = synthetic_analysis(), load_rig(RIG)
    plan = direct(a, RuleDirector(head_groups(rig), laser_list(rig), bool(rig.get("screen"))), verbose=False)
    return Engine(a, plan, rig)


def flashes(engine, monkeypatch, colour_at, length=6.0):
    """The CMY heads as played over a look that flashes them every half second, orange in the dark between."""

    def look(t, peek=False):
        on = 0.1 <= t % 0.5 < 0.3
        c = colour_at(t) if on else ORANGE
        return 0, {e["id"]: State(dimmer=float(on), r=c[0], g=c[1], b=c[2]) for e in engine.rig["elements"]}

    monkeypatch.setattr(engine, "_look", look)
    engine.wheel_t, engine.wheel_seen = None, -1
    eid = next(iter(engine.mix_heads))
    return [engine.render(k / FPS)[1][eid] for k in range(int(length * FPS))]


def colours(frames):
    return [tuple(round(x, 3) for x in (s.r, s.g, s.b)) for s in frames]


def test_the_filters_rest_between_flashes_of_one_colour(engine, monkeypatch):
    assert set(colours(flashes(engine, monkeypatch, lambda t: BLUE))[FPS:]) == {BLUE}


def test_a_new_colour_is_ready_before_its_flash(engine, monkeypatch):
    frames = flashes(engine, monkeypatch, lambda t: BLUE if t < 3.0 else RED)
    cs = colours(frames)
    moves = [k for k in range(FPS, len(cs)) if cs[k] != cs[k - 1]]
    assert len(moves) == 1  # one move for the one change…
    assert 2.8 <= moves[0] / FPS <= 2.9 and cs[-1] == RED  # …as soon as the last blue flash is out


def test_the_look_ahead_starts_again_after_a_seek(engine, monkeypatch):
    flashes(engine, monkeypatch, lambda t: BLUE if t < 3.0 else RED)
    eid = next(iter(engine.mix_heads))
    for k in range(FPS):  # back to the start of the song
        s = engine.render(k / FPS)[1][eid]
    assert (s.r, s.g, s.b) == BLUE


def test_a_show_keeps_its_light_and_its_lit_colours(engine):
    """Only what a dark CMY head does changes: played over the whole show, against the look as asked."""
    engine.wheel_t = None
    for k in range(0, int((engine.a.duration - 0.1) * FPS), 2):
        t = k / FPS
        played, asked = engine.render(t)[1], engine._look(t, peek=True)[1]
        for eid in engine.mix_heads:
            p, a = played[eid], asked[eid]
            assert max(p.dimmer, p.white) == max(a.dimmer, a.white)
            if max(a.dimmer, a.white) > W.DARK:
                assert (p.r, p.g, p.b, p.white) == (a.r, a.g, a.b, a.white)


def test_the_visualiser_shows_the_filters_travel():
    rig = load_rig(RIG)
    real = Realism(rig)
    eid = W.mixing_fixtures(rig)[0]

    def shown(c, **kw):
        return real.step({eid: State(dimmer=1.0, r=c[0], g=c[1], b=c[2], **kw)}, 1 / FPS)[eid]

    assert shown(ORANGE)[1:] == (*ORANGE, 0.0)  # there from the start
    first = shown(BLUE)
    assert first[1:4] != BLUE and first[1] > first[3]  # still mostly the old colour
    n = int(np.ceil(FPS / CMY_PER_S))
    assert [shown(BLUE) for _ in range(n)][-1][1:4] == BLUE
