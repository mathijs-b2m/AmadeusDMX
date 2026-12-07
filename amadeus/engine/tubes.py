"""LED tubes (library/fixtures.py tube): a stick of pixels, standing or hung. The look lights a tube as one par (every
cell of an upright tube stands at the same place across the stage: the par looks, which go by that place, give them
one light); this layer plays its cells.

- **level**: the look's. The tube hits with the kick, dims in a breakdown and goes dark when the look darkens it,
  as a par would: its brightest cell is the tube's level, and the pattern only shapes the light along it.
- **pattern**: one per phrase, by section, the same on every tube (they are one family), each tube a little further
  along it (a rainbow runs across the tubes too). Calm parts glow (a slow gradient breathing along the tube);
  grooves scroll the palette up the tube on the beat or split it in two colours that swap on the bar; a build-up
  fills the tube from the bottom as it builds; a drop runs a full rainbow up the tubes or sends a bright band up
  them once a bar.
- **no flicker**: the light moves along the tube, smoothly; a cell never blinks on its own. A strobe or a flash on
  the tube (the look's) is left as it is.
"""

from __future__ import annotations

import colorsys
import math

import numpy as np

from amadeus.director.style import BEAT_SECTIONS
from amadeus.library import fixtures as fxlib

CALM = ("glow", "gradient")
GROOVE = ("scroll", "split", "gradient")
BUILD = ("fill",)
DROP = ("rainbow", "rise", "scroll")
SCROLL_BEATS = 8.0  # the palette scrolls one tube length up in this many beats (two bars)
RAINBOW_BEATS = 8.0  # …and the rainbow
RAINBOW_SPAN = 0.75  # how much of the colour circle one tube shows
RAINBOW_ACROSS = 0.12  # each tube this much further round the circle than the one on its left
GLOW_S = 16.0  # a calm glow breathes along the tube over this many seconds
FILL_FLOOR = 0.25  # a build-up: the tube's unfilled part glows this much
RISE = (0.55, 0.18)  # a drop's band: the tube's light around it, the band's width (a share of the tube)
SPLIT_SWAP_BEATS = 0.25  # the halves swap colours over this many beats


def _mix(a, b, k: float):
    return tuple(x + (y - x) * k for x, y in zip(a, b))


def _along(cols, u: float):
    """A colour along a palette: u 0..1 walks through every colour and back to the first."""
    n = len(cols)
    x = (u % 1.0) * n
    i = int(x) % n
    return _mix(cols[i], cols[(i + 1) % n], x - int(x))


class TubesMixin:
    """The cells of the rig's LED tubes, worked out once per track."""

    def _init_tubes(self, rig: dict, fixtures: dict):
        self.tube_cells: dict[str, list[tuple[str, float]]] = {}  # tube → [(cell, its place 0 bottom .. 1 top)]
        self.tube_rank: dict[str, float] = {}  # tube → its place across the stage (0 left .. 1 right)
        els: dict[str, list[dict]] = {}
        for e in rig["elements"]:
            if e["kind"] == "par" and not e.get("uplight") and e["fixture"] in fixtures:
                els.setdefault(e["fixture"], []).append(e)
        tubes = []
        for fid, cells in els.items():
            if len(cells) < 2 or not fxlib.tube(fxlib.get(fixtures[fid]["fixture"])):
                continue
            cells = sorted(cells, key=lambda e: e.get("offset_m", 0.0))
            n = len(cells)
            self.tube_cells[fid] = [(e["id"], k / (n - 1)) for k, e in enumerate(cells)]
            tubes.append((float(fixtures[fid].get("x", 0.5)), fid))
        tubes.sort()
        for k, (_, fid) in enumerate(tubes):
            self.tube_rank[fid] = k / max(len(tubes) - 1, 1)

    def _tube_pattern(self, d) -> str:
        if d.section == "buildup":
            return BUILD[0]
        if d.section == "drop":
            options = DROP
        elif d.section in BEAT_SECTIONS:
            options = GROOVE
        else:
            options = CALM
        same = sum(1 for p in self.plan[: max(d.phrase, 0)] if p.section == d.section)  # (each next one another)
        return options[same % len(options)]

    def _tubes(self, d, t: float, states: dict) -> None:
        """Spread the look's light along each tube's cells, by the phrase's pattern."""
        if not self.tube_cells:
            return
        cols = [tuple(c) for c in self._colours(d)]
        base, accent = cols[0], cols[2 % len(cols)]
        pattern = self._tube_pattern(d)
        k, ph, period = self.beat_info(t)
        beats = k + ph
        bar = self.bar_info(t)
        db = self.downbeat_times
        bar_ph = 0.0
        if 0 <= bar < len(db) - 1:
            bar_ph = min(max((t - db[bar]) / max(db[bar + 1] - db[bar], 1e-3), 0.0), 1.0)
        # (the fill grows a step a beat, landing with the beat: crept up between, the cell at its edge came on just
        # before a build's off-beat dark and again on the beat after it)
        t_beat = t - ph * period if period > 0 else t
        progress = min(max((t_beat - d.start) / max(d.end - d.start, 1e-3), 0.0), 1.0)
        for fid, cells in self.tube_cells.items():
            look = [states[c] for c, _ in cells if c in states]
            if not look:
                continue
            level = max(s.dimmer for s in look)
            white = max(s.white for s in look)
            if level <= 0.0 and white <= 0.0:
                continue
            # a strobe or a flash on the beat grid plays the whole tube as one light (left to the cells, a roll
            # stepping through them lit a cell the pattern had just lit: on, off and on again)
            hz = max(s.strobe_hz for s in look)
            gate = max(s.dimmer * s.gate for s in look) / level if level > 0 else 1.0
            across = self.tube_rank.get(fid, 0.0)
            for cid, u in cells:
                shape, col = 1.0, base
                if pattern == "glow":
                    col = _mix(base, cols[1 % len(cols)], 0.5 + 0.5 * math.sin(2 * math.pi * (u * 0.5 - t / GLOW_S)))
                elif pattern == "gradient":
                    col = _along(cols, u * 0.5 + across * 0.25 + beats / 64)
                elif pattern == "scroll":
                    col = _along(cols, u * 0.5 - beats / SCROLL_BEATS * 0.5 + across * 0.25)
                elif pattern == "split":
                    swap = bar % 2 == 1
                    lo, hi = (accent, base) if swap else (base, accent)
                    k_swap = min(bar_ph * 4 / SPLIT_SWAP_BEATS, 1.0) if bar > 0 else 1.0
                    lo_was, hi_was = (base, accent) if swap else (accent, base)
                    col = _mix(lo_was, lo, k_swap) if u < 0.5 else _mix(hi_was, hi, k_swap)
                elif pattern == "fill":
                    col = _mix(base, accent, u)
                    edge = progress * 1.1
                    shape = 1.0 if u <= edge else FILL_FLOOR
                elif pattern == "rainbow":
                    hue = (u * RAINBOW_SPAN + across * RAINBOW_ACROSS - beats / RAINBOW_BEATS) % 1.0
                    col = colorsys.hsv_to_rgb(hue, 1.0, 1.0)
                elif pattern == "rise":
                    col = _mix(base, accent, u)
                    floor, width = RISE
                    centre = bar_ph * (1 + 2 * width) - width
                    shape = floor + (1 - floor) * math.exp(-(((u - centre) / width) ** 2))
                s = states[cid]
                s.dimmer = level * shape
                s.white = white * shape
                s.strobe_hz, s.gate = hz, gate
                s.r, s.g, s.b = (float(np.clip(v, 0.0, 1.0)) for v in col)
