"""Mirrored lights play alike on every rig: a fixture and its mirror image across the middle of the stage (the same
model, rig/sections.py pairs) show the same colour and the same light in every rule look, except inside a sequence
or a wave, which runs through the rig on purpose.

The "sides" looks once split the rig down the middle (stage left base, stage right accent) and the symmetry test
skipped them; they now go outer pairs against inner pairs, mirrored."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from amadeus.director import RuleDirector, direct
from amadeus.director.rules import RULE_LOOKS
from amadeus.engine import looks as L
from amadeus.engine.engine import Engine
from amadeus.library import fixtures as fxlib
from amadeus.rig import geometry
from amadeus.rig.groups import head_groups, laser_list
from amadeus.rig.loader import load_rig
from amadeus.rig.sections import rig_sections
from tests.synthetic import synthetic_analysis

RIGS = sorted(p.stem for p in Path("tests/sets").glob("*.json"))
LOOK = ("par_base", "par_accent", "trigger", "head_light", "movement", "formation", "aim", "head_color", "dynamics")
PASSES = 3  # each phrase plays the section's rule looks this many rows along: every row comes round
STEP = 0.5
LEVEL, COLOUR = 0.15, 0.15
WHEEL_SETTLE_S = 2.5  # after a sequence or a wave, a wheel may still wait for the dark to turn back (wheels.py)

# sequences and waves: running through the rig on purpose, left and right apart
SEQ_GROUPING = {"chase", "individual"}
SEQ_MOVES = {"tilt_wave", "twister", "interleave", "pour"}
SEQ_PAR_ACCENT = {"chase", "run"}
SEQ_HEAD_LIGHT = {"random", "run"}


def _sequence(e: Engine, d, t: float) -> bool:
    return (
        d.grouping in SEQ_GROUPING
        or d.head_color in ("wave", "wave_accent")
        or d.movement in SEQ_MOVES
        or d.par_accent in SEQ_PAR_ACCENT
        or d.head_light in SEQ_HEAD_LIGHT
        or e._kick_pattern(d, t) == "sides"  # (left and right taking turns on the kick)
    )


def _mirror_pairs(rig: dict, e: Engine) -> list[tuple[str, str]]:
    """Element pairs (left, right) from the rig's mirrored fixture pairs, each cell with its mirror image's. Left out:
    a fixture on the middle (its own mirror image), LED tubes (their patterns run along the tubes) and a kind with
    just one pair (its two lights take turns with each other)."""
    fixtures = {f["id"]: f for f in rig["fixtures"]}
    els = {x["id"]: x for x in rig["elements"]}
    width = geometry.stage(rig)["width_m"]
    pos = {i: np.array(geometry.position(rig, x, fixtures[x["fixture"]])) for i, x in els.items()}
    out = []
    for s in rig_sections(rig):
        for p in s["pairs"]:
            if len({els[i]["fixture"] for i in p}) < 2 or any(i not in e.turn for i in p):
                continue
            if any(fxlib.tube(fxlib.get(fixtures[els[i]["fixture"]]["fixture"])) for i in p):
                continue
            left = [i for i in p if pos[i][0] < width / 2]
            right = [i for i in p if pos[i][0] >= width / 2]
            for i in left:
                m = pos[i].copy()
                m[0] = width - m[0]
                out.append((i, min(right, key=lambda j: float(np.linalg.norm(pos[j] - m)))))
    return out


@pytest.mark.parametrize("name", RIGS)
def test_mirrored_pairs_play_alike_outside_sequences(name):
    rig = load_rig(f"tests/sets/{name}.json")
    a = synthetic_analysis()
    plan = direct(a, RuleDirector(head_groups(rig), laser_list(rig), bool(rig.get("screen"))), verbose=False)
    e0 = Engine(a, plan, rig)
    pairs = _mirror_pairs(rig, e0)
    if not pairs:
        pytest.skip("no mirrored pairs")
    apart = []
    for r in range(PASSES):
        forced = []
        for d in plan:
            rows = RULE_LOOKS.get(d.section) or RULE_LOOKS["groove"]
            forced.append(replace(d, **dict(zip(LOOK, rows[(d.phrase + r) % len(rows)]))))
        e = Engine(a, forced, rig)
        for t in np.arange(1.0, a.duration - 1, STEP):
            i, s = e.render(float(t))
            d = forced[i]
            settle = L.XFADE + 0.2
            if i > 0 and _sequence(e, forced[i - 1], d.start):  # a colour wheel turns out of it in the dark
                settle = WHEEL_SETTLE_S
            if t - d.start < settle or _sequence(e, d, float(t)):
                continue
            for left, right in pairs:
                x, y = s[left], s[right]
                lit = abs(x.lit - y.lit) > LEVEL
                colour = x.lit > 0.1 and y.lit > 0.1 and max(abs(x.r - y.r), abs(x.g - y.g), abs(x.b - y.b)) > COLOUR
                if lit or colour:
                    apart.append((r, round(float(t), 2), left, right, d.section, d.head_color, d.par_base, d.movement))
    assert not apart, apart[:5]


def test_sides_colours_are_outer_against_inner():
    """head_color sides on a row of four mirrored pairs: the outer two pairs in the base colour, the inner in the
    accent, left and right alike."""
    rig = load_rig("tests/sets/concert60.json")
    a = synthetic_analysis()
    plan = direct(a, RuleDirector(head_groups(rig), laser_list(rig), bool(rig.get("screen"))), verbose=False)
    e = Engine(a, plan, rig)
    sec = max((s for s in rig_sections(rig) if all(i in e.outer for i in s["ids"])), key=lambda s: len(s["pairs"]))
    flags = [e.outer[p[0]] for p in sec["pairs"]]
    m = len(flags)
    assert flags == [k * 2 < m for k in range(m)]
    for p in sec["pairs"]:
        assert len({e.outer[i] for i in p}) == 1
