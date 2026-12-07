"""Two decks mixing: the heads go over to the new song as the DJ mixes, never in one frame (2026-12-07: djay's
automix brought the new song's look in at once, in the middle of a phrase)."""

from pathlib import Path
from types import SimpleNamespace

from amadeus.engine.state import State
from amadeus.engine.wheels import wheel_fixtures
from amadeus.rig.loader import load_rig
from amadeus.show.mixer import GLIDE_S, Mixer

RIG = load_rig(Path(__file__).parent / "sets" / "ring.json")
HEAD = next(e["id"] for e in RIG["elements"] if e["kind"] == "head")
WHEEL = next(iter(wheel_fixtures(RIG)))


def frame(pan, tilt, gobo=0, red=1.0):
    return {e["id"]: State(dimmer=1.0, pan=pan, tilt=tilt, gobo=gobo, r=red, b=1 - red) for e in RIG["elements"]}


def deck(n):
    return SimpleNamespace(deck=n)


def play(mixer, w1, w2, now):
    one, two = frame(0.3, 0.4, 1, red=1.0), frame(0.4, 0.6, 2, red=0.0)
    states, dom = mixer.mix([(w1, one, deck(1), None, 0, 0), (w2, two, deck(2), None, 0, 0)], now)
    return states[HEAD], dom[2].deck, states[WHEEL]


def test_the_heads_glide_to_the_new_deck():
    m = Mixer(RIG)
    assert play(m, 1.0, 0.2, 0.0)[0].pan == 0.3
    head, dom, _ = play(m, 0.2, 1.0, 1.0)  # the DJ's fader crossed: the heads follow deck 2...
    assert dom == 2 and abs(head.pan - 0.3) < 1e-9  # ...starting from where they stood
    steps = [play(m, 0.2, 1.0, 1.0 + GLIDE_S * k / 20)[0] for k in range(21)]
    pans = [s.pan for s in steps]
    assert pans == sorted(pans) and abs(pans[-1] - 0.4) < 1e-9
    assert max(b - a for a, b in zip(pans, pans[1:], strict=False)) < 0.1 * 0.2  # no jump on the way
    assert steps[5].gobo == 1 and steps[15].gobo == 2  # a gobo changes once, halfway
    assert play(m, 0.2, 1.0, 1.0 + GLIDE_S + 1)[0].pan == 0.4


def test_a_wheel_changes_colour_once_halfway():
    m = Mixer(RIG)
    play(m, 1.0, 0.2, 0.0)
    wheel = [play(m, 0.2, 1.0, GLIDE_S * k / 4)[2] for k in (1, 3)]
    assert (wheel[0].r, wheel[0].b, wheel[1].r, wheel[1].b) == (1.0, 0.0, 0.0, 1.0)


def test_a_deck_gone_silent_glides_from_where_the_heads_stood():
    m = Mixer(RIG)
    m.mix([(1.0, frame(0.2, 0.5), deck(1), None, 0, 0)], 0.0)
    states, _ = m.mix([(1.0, frame(0.35, 0.5), deck(2), None, 0, 0)], 0.0)
    assert abs(states[HEAD].pan - 0.2) < 1e-9
    states, _ = m.mix([(1.0, frame(0.35, 0.5), deck(2), None, 0, 0)], GLIDE_S / 2)
    assert 0.2 < states[HEAD].pan < 0.35
