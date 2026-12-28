"""What the profile heads project in a timecode show: gobos turning, a second wheel or an animation wheel over them, a
prism, wider or tighter, by the part of the song. The heads the show features play it (choreo.Roles.lead: the wide
heads with gobos and a prism, or the rig's main character); every other head keeps its plain shaft of light.

A look changes only while the head is dark, so no lit beam shows a wheel turning: at the part's start when it is dark
there, else in the first dark gap after it (a beam that never goes dark keeps the look it has). It also opens the
colours a CMY head shows (`lift`): its filters take light away, and a deep blue leaves a tenth of the lamp."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

TURN_S = 0.3  # a wheel needs this long in the dark to get to another gobo
HOLD_BARS = 16  # a part longer than this gets its next look
MIN_BARS = 4  # a part shorter than this (one of a score's small blocks) goes on in the look before it
LEVEL = 0.42  # a CMY head's colours let at least this share of the lamp's light through
LUMA = (0.30, 0.59, 0.11)


@dataclass(frozen=True)
class Look:
    style: str  # which of the head's gobos (library/gobos.py STYLES)
    speed: float  # how fast it turns, 0..1
    layers: tuple[str, ...] = ()  # over it: the first of these (State.layer) the head has
    layer_speed: float = 0.1
    zoom: float = 0.4  # 0 tight … 1 wide


QUIET = (
    Look("curves", 0.12, ("animation", "gobo2"), 0.08, 0.6),
    Look("dots", 0.12, ("prism_spin", "prism"), 0.06, 0.5),
    Look("rings", 0.15, ("gobo2", "gobo2_scroll"), 0.08, 0.6),
)
STEADY = (
    Look("shapes", 0.3, (), 0.1, 0.35),
    Look("rings", 0.35, ("prism_spin", "prism"), 0.2, 0.3),
    Look("dots", 0.3, ("gobo2",), 0.1, 0.45),
)
BUILD = (
    Look("shapes", 0.5, ("prism_spin", "prism"), 0.5, 0.5),
    Look("curves", 0.5, ("animation", "prism_spin"), 0.5, 0.45),
)
BIG = (
    Look("shapes", 0.65, ("prism_spin", "prism"), 0.6, 0.2),
    Look("dots", 0.6, ("prism_spin", "prism"), 0.45, 0.35),
    Look("rings", 0.7, ("prism_spin", "prism"), 0.7, 0.25),
)
OF = {"intro": QUIET, "breakdown": QUIET, "bridge": QUIET, "outro": QUIET, "verse": STEADY, "groove": STEADY,
      "buildup": BUILD, "drop": BIG, "chorus": BIG}  # fmt: skip


def layer_of(look: Look, has: set[str]) -> str:
    return next((x for x in look.layers if x in has), "")


def parts(sections: list[dict], bar_s: float) -> list[tuple[float, int, Look]]:
    """The looks in order: (from when, how many of them came before, the look). Each kind of part steps through its
    own; neighbours of one kind are one part, and a long one steps on every HOLD_BARS."""
    runs: list[list] = []  # [start, end, looks]
    for s in sections:
        looks = OF.get(s["kind"], STEADY)
        short = s["end"] - s["start"] < (MIN_BARS - 0.5) * bar_s and looks is not BIG
        if runs and (runs[-1][2] is looks or short):
            runs[-1][1] = s["end"]
        else:
            runs.append([s["start"], s["end"], looks])
    out: list[tuple[float, int, Look]] = []
    turn: dict[int, int] = {}
    for a, b, looks in runs:
        for k in range(max(int(round((b - a) / (HOLD_BARS * bar_s))), 1)):
            n = turn[id(looks)] = turn.get(id(looks), -1) + 1
            out.append((float(a + k * HOLD_BARS * bar_s), n, looks[n % len(looks)]))
    return out


def in_the_dark(at: list[float], lit: np.ndarray, hz: float) -> list[tuple[float, int]]:
    """When each look (its wanted time in `at`) goes in: (time, its index), in the dark. `lit`: per grid step, whether
    the head is. One that finds no dark before the next is due is left out."""
    need = max(int(np.ceil(TURN_S * hz)), 1)
    edge = np.flatnonzero(np.diff(np.r_[1, lit.astype(int), 1]))  # dark stretches: [from, to)
    gaps = [(int(a), int(b)) for a, b in zip(edge[::2], edge[1::2]) if b - a >= need]
    out: list[tuple[float, int]] = [(0.0, 0)] if at else []
    for k in range(1, len(at)):
        due = at[k + 1] if k + 1 < len(at) else len(lit) / hz
        # the gap that ends at (or is still going on at) its time, else the first one after it
        gap = next(((a, b) for a, b in gaps if b / hz >= at[k] - 0.1), None)
        if gap is None or gap[0] / hz >= due:
            continue
        # (as late in the dark as still leaves the wheel its time: what rang before is long gone)
        t = min(max(at[k] - TURN_S, gap[0] / hz), gap[1] / hz - TURN_S)
        if t > out[-1][0]:
            out.append((t, k))
    return out


def lift(r: float, g: float, b: float, level: float = LEVEL) -> tuple[float, float, float]:
    """The colour opened towards white until it lets `level` of the lamp through; its hue stays."""
    top = max(r, g, b)
    if top < 1e-6:
        return r, g, b
    c = (r / top, g / top, b / top)
    y = sum(w * x for w, x in zip(LUMA, c))
    if y >= level:
        return r, g, b
    k = (level - y) / (1.0 - y)
    return tuple(top * (x + (1.0 - x) * k) for x in c)
