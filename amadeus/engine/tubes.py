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
- **on the beat**: grooves and drops also step on the beat, a note at a time: zigzag (top and bottom halves taking
  turns, every other tube the other way round: a checkerboard), hop (a band jumping up and down the tube, each tube
  elsewhere), turns (the tubes taking turns in 2, 3 or all-apart groups, the rest glowing) and stack (the tube
  building up in four steps a bar, the colours of the palette stacked, every other tube from the top). Never all
  the tubes flashing as one.
- **no flicker**: the light moves along the tube, smoothly; a cell never blinks on its own. A strobe or a flash on
  the tube (the look's) is left as it is.
"""

from __future__ import annotations

import bisect
import colorsys
import math

import numpy as np

from amadeus.director.style import BEAT_SECTIONS
from amadeus.engine.looks import TWO_VOICES
from amadeus.engine.timing import _release
from amadeus.library import fixtures as fxlib

CALM = ("glow", "gradient")
GROOVE = ("zigzag", "scroll", "hop", "turns", "split", "stack", "gradient")
BUILD = ("fill",)
DROP = ("stack", "rainbow", "turns", "hop", "rise", "zigzag")
BEAT_PATTERNS = ("zigzag", "hop", "turns", "stack")  # stepping on the beat (engine/tubes.py _beat_shape)
NOTE_FLOOR = 0.3  # a beat pattern: a cell between its notes glows this much
NOTE_HOLD, NOTE_RELEASE = 0.3, 0.9  # … a note held this share of a beat, let go over this many beats
FAST_BEAT_S = 0.36  # a beat quicker than this: the patterns step every other beat (never a flicker)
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
        if d.trigger in TWO_VOICES:  # the look already plays two voices on the tubes: they flow, no third rhythm
            options = tuple(p for p in options if p not in BEAT_PATTERNS) or CALM
        same = sum(1 for p in self.plan[: max(d.phrase, 0)] if p.section == d.section)  # (each next one another)
        return options[same % len(options)]

    def _beat_shape(self, pattern: str, u: float, ti: int, nt: int, t: float, cols, d) -> tuple[float, tuple]:
        """A beat pattern's light on a cell (0..1, before the look's level) and its colour: cell at `u` (0 bottom ..
        1 top) of tube `ti` of `nt` (left to right), notes on the beat over NOTE_FLOOR."""
        b = self.beats
        k = bisect.bisect_right(b, t) - 1
        nc = len(cols)
        if k < 0:
            return NOTE_FLOOR, cols[0]
        k0 = min(bisect.bisect_left(b, d.start - 0.02), k)
        length = float(b[k + 1] - b[k]) if k + 1 < len(b) else self.beat_info(t)[2]
        every = 2 if length < FAST_BEAT_S else 1
        flip = ti % 2 == 1
        v, col = NOTE_FLOOR, cols[(ti + (k - k0) // 4) % nc]
        if pattern == "stack":  # building up a step a beat through the bar, the palette stacked, every other tube
            step = int(min(1.0 - u if flip else u, 0.999) * 4)  # from the top; let go at the next downbeat
            bib = self._beat_in_bar(k)
            col = cols[(step + ti) % nc]
            if step <= bib:
                return 1.0, col
            dt = t - float(b[max(k - bib, 0)])  # (lit through the bar before: let go gently from its downbeat)
            return NOTE_FLOOR + (1 - NOTE_FLOOR) * _release(dt, 1.0, 0.0, 0.5 * length), col
        for j in range(max(k0, k - 2), k + 1):
            q = j - k0
            if q % every:
                continue
            q //= every
            if pattern == "zigzag":  # top and bottom halves taking turns, every other tube the other way round
                hit = (u >= 0.5) == ((q + flip) % 2 == 0)
                cj = cols[(q // 2 + (u >= 0.5)) % nc]
            elif pattern == "hop":  # a band a quarter of the tube jumping place each beat, each tube elsewhere
                place = (0, 2, 1, 3)[(q + ti) % 4]
                hit = int(min(u, 0.999) * 4) == place
                cj = cols[(place + ti) % nc]
            elif pattern == "turns":  # the tubes taking turns, in 2, 3 or all-apart groups by the phrase
                g = min((2, 3, nt)[d.phrase % 3], nt) or 1
                hit = ti % g == q % g
                cj = cols[(ti + q // g) % nc]
            else:
                return 1.0, cols[0]
            if not hit:
                continue
            dt = t - float(b[j])
            e = NOTE_FLOOR + (1 - NOTE_FLOOR) * _release(dt, 1.0, NOTE_HOLD * length, NOTE_RELEASE * length)
            if dt >= 0 and e > v:
                v, col = e, cj
        return v, col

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
            nt = len(self.tube_cells)
            ti = round(across * (nt - 1))
            for cid, u in cells:
                shape, col = 1.0, base
                if pattern in BEAT_PATTERNS:
                    shape, col = self._beat_shape(pattern, u, ti, nt, t, cols, d)
                elif pattern == "glow":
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
