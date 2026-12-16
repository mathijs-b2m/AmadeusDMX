"""A new plan for the playing track waits for the next phrase, and the night card hears it's coming."""

import math
from types import SimpleNamespace

from amadeus.show.live import SWITCH_AHEAD_S, next_phrase, replan_status

PLAN = [SimpleNamespace(start=s) for s in (0.0, 15.0, 30.0, 45.0)]


def test_the_next_phrase():
    assert next_phrase(PLAN, 3.0) == 15.0
    assert next_phrase(PLAN, 15.0 - SWITCH_AHEAD_S / 2) == 30.0  # (too close: the one after)
    assert math.isinf(next_phrase(PLAN, 46.0))  # the last phrase: the next track brings it


def test_the_night_card_hears_it():
    idle = SimpleNamespace(replanning=lambda: False)
    busy = SimpleNamespace(replanning=lambda: True)
    assert replan_status(idle, {}, 1, 3.0) == {}
    assert replan_status(busy, {}, 1, 3.0) == {"replan": {"state": "planning"}}
    new = object()
    assert replan_status(idle, {1: (new, None, None)}, 1, 3.0) == {"replan": {"state": "planning"}}
    assert replan_status(idle, {1: (new, 15.0, 3.0)}, 1, 3.0) == {"replan": {"state": "waiting", "in": 12.0}}
    assert replan_status(busy, {1: (new, math.inf, 46.0)}, 1, 46.0) == {"replan": {"state": "waiting", "in": None}}
    assert replan_status(idle, {1: (new, 15.0, 3.0)}, None, 3.0) == {}  # (nothing playing)
