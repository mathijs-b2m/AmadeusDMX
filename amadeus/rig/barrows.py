"""Rows of moving bars: tilting bars (one tilt motor for the whole bar) standing or hanging side by side across the
room at one depth and height.

Such a row is one instrument: a long line of cells on a few motors. It is one group of heads to the show
(rig/groups.py), and the engine plays it as a row (engine/barrow.py): tilt figures bar by bar, and its cells as one
line of light from end to end. A bar of such a row is no wall uplighter, however near its last bar stands to the side
wall (rig/uplights.py).
"""

from __future__ import annotations

import numpy as np

from amadeus.library import fixtures as fxlib
from amadeus.rig import geometry

ROW_DEPTH_M, ROW_HEIGHT_M = 0.5, 0.5  # the bars of a row stand within this much depth and height of their neighbour
# (however far apart: a row often leaves room in its middle, for the DJ's booth)


def is_row_bar(fx: dict) -> bool:
    """A tilting bar on one motor (a bar whose cells tilt on their own is a row of heads by itself)."""
    defn = fxlib.get(fx["fixture"])
    if defn.get("kind") != "moving_bar":
        return False
    return not fxlib.cell_motors(defn, fx.get("mode") or fxlib.default_mode(defn))


def _place(rig: dict, fx: dict) -> np.ndarray:
    w = geometry.stage(rig)["width_m"]
    if "mode" not in fx:  # (a rig not loaded yet: automount, the editor)
        fx = {**fx, "mode": fxlib.default_mode(fxlib.get(fx["fixture"]))}
    return np.mean([geometry.position(rig, e, fx) for e in fxlib.expand(fx, w)], axis=0)


def across_rows(rig: dict) -> list[list[dict]]:
    """The rig's rows of tilting bars across the room, by where they stand alone: [[fixture, …] from stage left to
    stage right], two bars or more, the same model on the same mount."""
    kinds: dict[tuple, list[tuple[np.ndarray, float, dict]]] = {}
    for f in rig.get("fixtures", []):
        if is_row_bar(f):
            length = fxlib.bar_length_m(f, fxlib.get(f["fixture"]))
            kinds.setdefault((fxlib.family(f), f.get("mount", "stand")), []).append((_place(rig, f), length, f))
    rows = []
    for bars in kinds.values():
        bars.sort(key=lambda b: float(b[0][0]))
        row = [bars[0]]
        for b in bars[1:]:
            p, q = row[-1][0], b[0]
            if abs(q[1] - p[1]) <= ROW_DEPTH_M and abs(q[2] - p[2]) <= ROW_HEIGHT_M:
                row.append(b)
                continue
            rows.append(row)
            row = [b]
        rows.append(row)
    return [[b[2] for b in row] for row in rows if len(row) >= 2]
