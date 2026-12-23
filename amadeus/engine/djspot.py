"""DJ spots: lights the rig gives the job of lighting the DJ (`"dj_spot": true` on a fixture's place on a rig).

A DJ spot takes part in no look. Whatever plays (a drop's blackout, a strobe build, between tracks, no music at all),
it shines on the DJ, steady, in a soft warm white, with no strobe, gobo or prism:
- a moving head aims at the DJ's face and opens its zoom just wide enough to frame them (DJ_FRAME_M across);
  a fixture without motors shines where it is aimed on the rig;
- its level is worked out, not set by hand: the light it throws on the DJ from its output (`physical.lumens`, else
  from its watts), its beam and its distance to them, so a big spot close by plays low and a small par far away
  plays high. Together the DJ spots give the DJ DJ_LUX: the low end when the stage is dark (the DJ is seen, never
  blinded), up to the high end when the stage around them is bright (they don't disappear in front of it). The stage's
  light is followed slowly (DJ_RISE_S up, DJ_FALL_S down), so a flash or a drop's blackout doesn't make it jump.
- the safety master dims it like every light, and a group ceiling set by eye (rig/group_settings.py) still holds.

The DJ stands where the apps draw the booth (geometry.dj_head). The engine leaves the DJ spots out of the rig it
plays (`without`) and lights them last (`DjSpots.light`); a live show lights them again after the night's own work
(show/live.py)."""

from __future__ import annotations

import math

import numpy as np

from amadeus.engine.state import State
from amadeus.library import fixtures as fxlib
from amadeus.rig import geometry
from amadeus.rig.group_settings import settings

KEY = "dj_spot"  # on a fixture's place on a rig (rig/store.py PLACEMENT_KEYS)
GROUP = "DJ spot"  # the group the DJ spots are in the Groups panel
DJ_LUX = (90.0, 320.0)  # the light on the DJ: stage dark .. stage bright (a club DJ booth's key light)
DJ_FRAME_M = 1.6  # a head's beam opens to this across at the DJ (head and shoulders, hands on the decks)
DJ_FACE_DROP_M = 0.25  # where a head aims: this far under the top of the DJ's head (the face)
DJ_RISE_S = 2.0  # the stage's light followed up this slowly…
DJ_FALL_S = 6.0  # …and down this slowly
DJ_MIN = 0.01  # a DJ spot that is lit is at least this (about 3 of 255: lower, an LED flickers or stays dark)
WARM = (1.0, 0.86, 0.7)  # the colour on an LED: a soft warm white (a wheel plays its white)
LM_PER_W = 25.0  # a fixture's output when its definition gives only its watts (an LED fixture, lens and all)
LM_DEFAULT = 1500.0  # … when it gives neither
BEAM_DEFAULT_DEG = 25.0
STAGE_KINDS = ("head", "par", "blinder", "strobe")  # the lights whose glow says how bright the stage is


def is_dj_spot(fx: dict) -> bool:
    return bool(fx.get(KEY))


def without(rig: dict) -> dict:
    """The rig as the show plays it: the DJ spots (fixtures and their elements) left out."""
    spots = {f["id"] for f in rig.get("fixtures", []) if is_dj_spot(f)}
    if not spots:
        return rig
    out = dict(rig)
    out["fixtures"] = [f for f in rig["fixtures"] if f["id"] not in spots]
    if "elements" in rig:
        out["elements"] = [e for e in rig["elements"] if e["fixture"] not in spots]
    return out


def lumens(defn: dict, beams: int = 1) -> float:
    """One beam's light output: the definition's lumens, else from its watts, else a guess."""
    phys = defn.get("physical", {}) or {}
    lm = float(phys.get("lumens") or 0) or float(phys.get("watts") or 0) * LM_PER_W or LM_DEFAULT
    return lm / max(beams, 1)


def lux_at(lm: float, beam_deg: float, dist_m: float) -> float:
    """The light a beam of `lm` lumens, `beam_deg` wide, throws on a face `dist_m` away (at full)."""
    half = math.radians(min(max(beam_deg, 1.0), 170.0)) / 2
    candela = lm / (2 * math.pi * (1 - math.cos(half)))
    return candela / max(dist_m, 0.5) ** 2


class DjSpots:
    """The rig's DJ spots and how each lights the DJ."""

    def master(self) -> float:
        return float(self.rig.get("safety", {}).get("master", 1.0))

    def __init__(self, rig: dict):
        fixtures = {f["id"]: f for f in rig.get("fixtures", [])}
        els = [e for e in rig.get("elements", []) if is_dj_spot(fixtures.get(e["fixture"], {}))]
        self.ids = [e["id"] for e in els]
        self.rig = rig
        self.stage_ids = [
            e["id"] for e in rig.get("elements", []) if e["kind"] in STAGE_KINDS and e["id"] not in set(self.ids)
        ]
        self._level: float | None = None  # the stage's light, followed slowly
        self._t: float | None = None
        self.spots: dict[str, dict] = {}
        if not els:
            return
        ys = [geometry.position(rig, e, fixtures[e["fixture"]])[1] for e in rig["elements"]]
        heads = sum(1 for e in rig["elements"] if e["kind"] == "head" and not e.get("uplight"))
        dj = geometry.dj_head(rig, ys, heads) - np.array([0.0, 0.0, DJ_FACE_DROP_M])
        self.dj = dj
        beams: dict[str, int] = {}
        for e in els:
            beams[e["fixture"]] = beams.get(e["fixture"], 0) + 1
        for e in els:
            fx = fixtures[e["fixture"]]
            defn = fxlib.get(fx["fixture"])
            pos = np.array(geometry.position(rig, e, fx), dtype=float)
            to = dj - pos
            dist = float(np.linalg.norm(to))
            phys = defn.get("physical", {}) or {}
            tight = float(phys.get("beam_deg") or BEAM_DEFAULT_DEG)
            wide = float(phys.get("beam_deg_max") or tight)
            zooms = any(c["attr"] == "zoom" for c in fxlib.channels(defn, fx["mode"]))
            spot = {"zoom": 0.0, "pan": None, "tilt": None, "wheel": fxlib.has_wheel(defn)}
            spot["group"] = fx.get("group") or GROUP  # (a hand-made group's name, else the DJ spots' own)
            beam = tight
            if e["kind"] == "head":
                d = to / max(dist, 1e-6)
                phi, theta = geometry.ik(fx, defn, d, None)
                spot["pan"], spot["tilt"] = geometry.to_dmx(fx, defn, phi, theta)
                if zooms and wide > tight:
                    need = 2 * math.degrees(math.atan(DJ_FRAME_M / 2 / max(dist, 0.5)))
                    spot["zoom"] = min(max((need - tight) / (wide - tight), 0.0), 1.0)
                    beam = tight + spot["zoom"] * (wide - tight)
            elif zooms:  # a fixed light with a zoom: as wide as it goes (it isn't aimed by the show)
                spot["zoom"], beam = 1.0, wide
            spot["lux"] = lux_at(lumens(defn, beams[e["fixture"]]), beam, dist)  # at full
            spot["dist"] = dist
            self.spots[e["id"]] = spot

    def __bool__(self) -> bool:
        return bool(self.ids)

    def _follow(self, states: dict[str, State], t: float | None, update: bool) -> float:
        """How bright the stage is (0..1), followed slowly over time `t` (seconds; a jump starts it afresh)."""
        lit = [states[i].lit * max(states[i].r, states[i].g, states[i].b, states[i].white, 0.0)
               for i in self.stage_ids if i in states]  # fmt: skip
        now = min(float(np.mean(lit)) * 1.6, 1.0) if lit else 0.0  # (a stage half lit looks bright: most rest dark)
        if not update:
            return self._level if self._level is not None else now
        if self._level is None or t is None or self._t is None or not 0 <= t - self._t <= 1.0:
            self._level = now
        else:
            dt = t - self._t
            tau = DJ_RISE_S if now > self._level else DJ_FALL_S
            self._level += (now - self._level) * (1 - math.exp(-dt / tau))
        self._t = t
        return self._level

    def levels(self, stage: float) -> dict[str, float]:
        """Each DJ spot's dimmer for a stage this bright (0..1): together they give the DJ its light."""
        lo, hi = DJ_LUX
        want = (lo + (hi - lo) * math.sqrt(min(max(stage, 0.0), 1.0))) / max(len(self.spots), 1)
        return {eid: min(max(want / max(s["lux"], 1e-6), DJ_MIN), 1.0) for eid, s in self.spots.items()}

    def light(self, states: dict[str, State], t: float | None = None, update: bool = True) -> None:
        """Every DJ spot in `states`, lighting the DJ (whatever the show did with it)."""
        if not self.spots:
            return
        master = self.master()
        caps = settings(self.rig)
        for eid, dim in self.levels(self._follow(states, t, update)).items():
            spot = self.spots[eid]
            s = State(dimmer=dim * master, zoom=spot["zoom"])
            s.r, s.g, s.b = (1.0, 1.0, 1.0) if spot["wheel"] else WARM
            if spot["pan"] is not None:
                s.pan = s.dmx_pan = float(spot["pan"])
                s.tilt = s.dmx_tilt = float(spot["tilt"])
            m = caps.get(spot["group"], {}).get("max", 1.0)  # (a ceiling set by eye in the Groups panel)
            s.dimmer = min(s.dimmer, m)
            states[eid] = s
