"""A GigBAR in a whole show: two of them beside moving heads play a synthetic track through, every light of the bar
taking part as what it is (its pars and derbies lit, its movers moving), its laser dark throughout."""

import numpy as np

from amadeus.director import RuleDirector, direct
from amadeus.engine import Engine
from amadeus.library import fixtures as fxlib
from amadeus.library import shadow
from amadeus.rig.groups import head_groups, laser_list
from amadeus.rig.loader import load_rig_dict
from tests.synthetic import synthetic_analysis


def test_two_gigbars_play_a_track(monkeypatch):
    d = shadow.get("qlc:Chauvet/Chauvet-GigBAR-Move.qxf")
    d["key"] = "chauvet/gigbar-move"
    lib = {**fxlib.library(), d["key"]: d}
    monkeypatch.setattr(fxlib, "library", lambda: lib)
    fxlib._PARTS.clear()
    gig = {"fixture": "chauvet/gigbar-move", "mode": "35-ch", "universe": 1, "y_m": -0.5, "z_m": 1.8, "mount": "stand"}
    rig = load_rig_dict(
        {
            "stage": {"width_m": 8, "ceiling_m": 4},
            "fixtures": [
                {**gig, "id": "gigL", "x": 0.25, "address": 1},
                {**gig, "id": "gigR", "x": 0.75, "address": 41},
            ],
        }
    )
    a = synthetic_analysis()
    plan = direct(a, RuleDirector(head_groups(rig), laser_list(rig), False), verbose=False)
    e = Engine(a, plan, rig, real_output=False)
    lit: dict[str, float] = {}
    pans: dict[str, list[float]] = {}
    for t in np.arange(0.5, a.duration - 1, 0.1):
        _, states = e.render(float(t))
        for k, s in states.items():
            lit[k] = max(lit.get(k, 0.0), s.dimmer)
            pans.setdefault(k, []).append(s.pan)
        buf = bytearray(512)
        for f in rig["fixtures"]:
            fxlib.patch(buf, f, states)
        assert buf[16:19] == bytes(3) and buf[56:59] == bytes(3)  # both lasers off, every frame
    for side in ("gigL", "gigR"):
        for part in ("par-1", "par-2", "derby-1", "derby-2", "mover-1", "mover-2"):
            assert lit[f"{side}/{part}"] > 0.3, (side, part)
        assert np.ptp(pans[f"{side}/mover-1"]) > 0.05  # the movers move
