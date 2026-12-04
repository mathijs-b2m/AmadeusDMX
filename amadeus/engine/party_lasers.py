"""Party lasers: the red/green laser dots in a cheap effect light (a "4-in-1" magic ball, a derby with lasers).

Such a light has no scan safety, no masking plate and no aim the show controls: the laser just throws its dots
wherever the fixture points. So it never plays by itself. Its channel is held (off) until the DMX mapper gives it the
"Laser" role, a choice the user makes for that model, warned (library/mapper.py). Then the show lights it:

- **when**: through a drop (intensity 2 or more) and in the song's heaviest phrases (the blinders' moments,
  engine/blinders.py), so it means something; dark everywhere else.
- **how**: on for the whole phrase and off at its end, a held note: never chopped with the beat.
- **never**: with the rig's eye safety on (beams kept out of eye height: a party laser can't be kept out), with the
  master down, or in a timecode show for calm music.
"""

from __future__ import annotations

import math
import re

import numpy as np

from amadeus.director import Decision
from amadeus.engine.blinders import heavy_phrases
from amadeus.engine.state import State
from amadeus.library import fixtures as fxlib
from amadeus.rig import geometry

DROP_INTENSITY = 2  # a drop at least this intense lights them

# how the visualisers draw one (show/feed.py, as a laser's beams): a fan of dots in its colour round where the
# fixture shines, turning slowly as the laser motor turns them
DOTS = 9  # dots per laser
SPREAD_DEG = 38.0  # how far from the fixture's direction they reach
TURN_HZ = 0.12  # turns a second
HUNG_ELEVATION = -40.0  # hung: the dots fly this far down (degrees), towards the audience
COLOURS = [  # the laser's colour from its channel's name ("Red laser dimmer"); green when it doesn't say
    (re.compile(r"red|rojo", re.I), (1.0, 0.05, 0.05)),
    (re.compile(r"green|verde", re.I), (0.1, 1.0, 0.15)),
    (re.compile(r"blue|azul", re.I), (0.15, 0.35, 1.0)),
    (re.compile(r"violet|purple|morado", re.I), (0.6, 0.1, 1.0)),
    (re.compile(r"white|blanco", re.I), (1.0, 1.0, 1.0)),
]


def colours(defn: dict, mode: str) -> list[tuple[float, float, float]]:
    """The colour of each of the fixture's played lasers, from its channel's name (the manual's or the library's)."""
    from amadeus.library import mapper

    names = mapper.source_channels(defn, mode) or []
    out = []
    for n, c in enumerate(fxlib.channels(defn, mode)):
        if c["attr"] != fxlib.PARTY_LASER:
            continue
        name = (names[n] or {}).get("name", "") if n < len(names) else ""
        out.append(next((rgb for words, rgb in COLOURS if words.search(name)), COLOURS[1][1]))
    return out


def aim(fx: dict, kind: str):
    """Where its dots fly: its own `aim` when it has one; hung from a truss, down over the floor in front (as a magic
    ball hangs), else where the fixture shines (a par on the floor: up)."""
    if fx.get("aim") or fx.get("mount") != "hang":
        return geometry.static_dir(fx, kind)
    return geometry.direction(-fx.get("rot_deg", 0.0), HUNG_ELEVATION)


def beams(direction, cols: list, t: float, seed: int = 0) -> list[list[float]]:
    """A party laser's dots as the visualisers draw a laser's beams: [dx, dy, dz, r, g, b, brightness] each."""
    d = np.asarray(direction, float)
    d = d / (np.linalg.norm(d) or 1.0)
    u = np.cross(d, [0.0, 0.0, 1.0]) if abs(d[2]) < 0.9 else np.cross(d, [1.0, 0.0, 0.0])
    u /= np.linalg.norm(u)
    v = np.cross(d, u)
    out = []
    for k, rgb in enumerate(cols):
        turn = 2 * math.pi * TURN_HZ * t * (1 if k % 2 == 0 else -1)  # two lasers turn against each other
        for j in range(DOTS):
            golden = (j + 0.5 + 0.37 * k + 0.11 * seed) * 2.39996  # spread evenly over the cone (a sunflower)
            off = math.radians(SPREAD_DEG) * math.sqrt((j + 0.5) / DOTS)
            a = golden + turn
            b = d * math.cos(off) + (u * math.cos(a) + v * math.sin(a)) * math.sin(off)
            out.append([round(float(x), 3) for x in b] + list(rgb) + [1.0])
    return out


class PartyLasersMixin:
    def _init_party_lasers(self, rig: dict):
        """The elements whose fixture has a played party laser, and the song's heaviest phrases."""
        self.party_laser_ids = [
            e["id"] for f in rig["fixtures"] if fxlib.party_laser(fxlib.get(f["fixture"])) for e in fxlib.expand(f)
        ]
        self.party_heavy = {i for i in heavy_phrases(self.a.phrases) if i < len(self.plan)} if self.party_laser_ids else set()

    def party_laser_on(self, i: int, d: Decision) -> bool:
        """Does the show light its party lasers in this phrase?"""
        if self.stage.get("eye_safety") or self.rig["safety"].get("master", 1.0) <= 0:
            return False
        if getattr(self, "program", "") == "timecode" and getattr(self, "tc_calm", False):
            return False
        return (d.section == "drop" and d.intensity >= DROP_INTENSITY) or i in self.party_heavy

    def _party_lasers(self, i: int, d: Decision, states: dict[str, State]) -> None:
        if not self.party_laser_ids:
            return
        on = 1.0 if self.party_laser_on(i, d) else 0.0
        for eid in self.party_laser_ids:
            if eid in states:
                states[eid].laser = on
