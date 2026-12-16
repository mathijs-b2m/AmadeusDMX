"""Several decks at once: brightness and colour blend by volume; heads and lasers follow one deck, and so does an
effect light's party laser (on or off, never half: engine/party_lasers.py). When the heads go over to the other deck
they glide there, as the DJ mixes, never jump to the new song's look in one frame."""

from __future__ import annotations

import time

from amadeus.engine import NUMERIC, State
from amadeus.engine.wheels import wheel_fixtures

DOMINANCE_MARGIN = 1.2  # the heads switch decks only when the other deck is clearly louder
GLIDE_S = 4.0  # ...and then glide from the deck they followed to the new one this long (2026-12-07, djay's automix:
# the new song's look came in at once, mid-phrase): positions travel, a gobo or a wheel's colour changes halfway
HEAD_FIELDS = ("pan", "tilt", "dmx_pan", "dmx_tilt", "fx", "gobo", "fx_speed", "fx_reverse", "zoom")
LASER_FIELDS = ("pan", "tilt", "fx", "size", "spin", "lcolor", "phase", "dimmer", "r", "g", "b", "white")


def blend(parts: list[tuple[float, dict[str, State]]]) -> dict[str, State]:
    """Volume-weighted mix of several decks' fixture states (brightness and colour, flashes included)."""
    total = sum(w for w, _ in parts) or 1.0
    out = {}
    for eid in parts[0][1]:
        s = State()
        for f in NUMERIC:
            setattr(s, f, sum(w * getattr(st[eid], f) for w, st in parts) / total)
        s.dimmer = sum(w * st[eid].lit for w, st in parts) / total
        out[eid] = s
    return out


class Mixer:
    """Mixes what the audible decks render. A part is (volume, states, deck, show, t, phrase)."""

    def __init__(self, rig: dict):
        self.heads = [e["id"] for e in rig["elements"] if e["kind"] == "head"]
        self.lasers = [e["id"] for e in rig["elements"] if e["kind"] == "laser"]
        self.strobes = [e["id"] for e in rig["elements"] if e["kind"] == "strobe"]
        self.wheels = list(wheel_fixtures(rig))  # a wheel has no colours in between: it stays with one deck
        self.dominant: int | None = None  # the deck the heads follow
        self.glide: tuple | None = None  # (since, the deck they followed before, its last frame)
        self.last: dict[str, State] = {}  # the last frame the heads, lasers and wheels played

    def mix(self, parts: list[tuple], now: float | None = None) -> tuple[dict[str, State], tuple]:
        """The blended states, and the dominant part (whose position, beam effects and lasers win)."""
        now = time.monotonic() if now is None else now
        cur = next((p for p in parts if p[2].deck == self.dominant), None)
        loudest = max(parts, key=lambda p: p[0])
        dom = cur if cur and loudest[0] < cur[0] * DOMINANCE_MARGIN else loudest
        if self.dominant is not None and dom[2].deck != self.dominant and self.last:
            self.glide = (now, self.dominant, dict(self.last))
        self.dominant = dom[2].deck
        k, was = 1.0, None
        if self.glide is not None:
            since, deck, frozen = self.glide
            if now - since < GLIDE_S and deck != self.dominant:
                x = (now - since) / GLIDE_S
                k = x * x * (3 - 2 * x)  # eased: no step as the glide starts or ends
                old = next((p for p in parts if p[2].deck == deck), None)
                was = old[1] if old is not None else frozen  # the deck gone silent: from where the heads stood
            else:
                self.glide = None
        states = blend([(w, st) for w, st, *_ in parts])
        for ids, fields in ((self.heads, HEAD_FIELDS), (self.lasers, LASER_FIELDS), (self.wheels, ("r", "g", "b"))):
            for eid in ids:
                src = dom[1][eid]
                if was is not None and eid in was:
                    src = was[eid].blend(src, k)
                    if eid in self.wheels:  # a wheel has no colours in between
                        hue = dom[1][eid] if k >= 0.5 else was[eid]
                        src.r, src.g, src.b = hue.r, hue.g, hue.b
                for f in fields:
                    setattr(states[eid], f, getattr(src, f))
                self.last[eid] = src
        for eid, s in states.items():  # a party laser: on or off with the deck the show follows
            s.laser = dom[1][eid].laser
        total = sum(p[0] for p in parts) or 1.0
        for eid in self.heads + self.strobes:  # strobing with the dominant deck: its flash stays one flash
            src, s = dom[1][eid], states[eid]
            if src.strobe_hz > 0:
                s.strobe_hz, s.gate = src.strobe_hz, src.gate
                s.dimmer += dom[0] / total * (src.dimmer - src.lit)
        return states, dom
