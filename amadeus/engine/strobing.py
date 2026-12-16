"""Strobing as a lighting operator plays it: on the fixtures' own strobe channels where the music asks for it.

- **The build's ladder.** A build-up into a drop climbs 1/4 → 1/8 → 1/16 → 1/32 notes, the snare roll's own steps
  when the music has one (audio/rolls.py), else by the bars left: the last bar in 1/32s, the bar before in 1/16s
  (a real strobe plays in short stretches), the quarter of the build before in 1/8s, the half before in 1/4s.
  The strobe fixtures and the heads strobing in it play the ladder; on its 1/32 rung every light with a strobe
  channel joins in white (a roll plays them itself: engine/rolls.py), but for the base layer (`strobe_base`: the
  pars on a rig with heads, else every other pair), which keeps the kick: never the whole rig strobing. The 1/4
  and 1/8 rungs flash on the dimmer, exactly on the beat; the 1/16 and 1/32 rungs are a real strobe: a light with
  a strobe channel strobes on it (library/strobe.py CHANNEL_FROM_HZ), its dimmer open, a light without one on its
  dimmer at half the speed (DIMMER_MAX_HZ).
- **The gentle strobe.** A variation for energetic phrases: a part of the rig, dimmed, strobes fast in its own colour
  on the strobe channel, a shimmer under the show instead of a white blast, the last two bars of every eight. Heads
  showing a gobo strobe it (the pattern glitters on the floor: also in a breakdown); otherwise, in the energetic
  parts, the pars or the heads, every other pair.
  Only lights whose strobe channel plays that speed take part: a dimmer chopping that fast would flicker.

The flash limit (dmx/flashlimit.py, opt-in) caps every rung at its rate and leaves the gentle strobe out; strobe-free
leaves all of it out.
"""

from __future__ import annotations

import math

from amadeus.engine.state import State
from amadeus.library import fixtures as fxlib
from amadeus.library import strobe
from amadeus.rig import sections

LADDER = (1, 2, 4, 8)  # notes per beat: 1/4, 1/8, 1/16, 1/32
FLASH_ON_S = 0.05  # a flash on the dimmer: two DMX frames
TOP_LEVEL = (0.7, 1.0)  # the 1/32 rung: every light with a strobe channel, from this bright to full at the drop

SHIMMER_SECTIONS = ("groove", "chorus", "drop", "verse", "bridge", "breakdown")
SHIMMER_EVERY = 3  # one phrase in this many of those that could shimmers
SHIMMER_BLOCK, SHIMMER_BARS = 8, 2  # the last this many bars of every block of that many: short stretches
SHIMMER_LEVEL = 0.45  # the lights' own level times this: dimmed, so it glitters instead of blinding
SHIMMER_NOTES = 8  # 1/32 notes …
SHIMMER_MAX_HZ = 16.0  # … halved until at most this fast
GOBO_ONLY = ("breakdown", "bridge")  # quieter parts: only heads showing a gobo shimmer there
GOBO_FX = ("gobo", "gobo_shake", "gobo_rotate", "gobo_spin")
BUSY_LIGHT = ("strobe", "hammer", "run", "flick")  # the heads flash already: no shimmer on them


class StrobingMixin:
    """The build's strobe ladder and the gentle strobe (see the module's description)."""

    def _init_strobing(self, rig: dict, fixtures: dict) -> None:
        safety = rig["safety"]
        self.strobe_fast = strobe.fast(safety)  # 1/16, 1/32 and the shimmer: unless limited or strobe-free
        self.strobe_cap = strobe.flash_hz(safety)  # how often a light may flash (0: strobe-free)
        self.strobe_reach: dict[str, tuple[float, float]] = {}  # light → the speeds its strobe channel plays
        for e in rig["elements"]:
            fx = fixtures.get(e["fixture"])
            if fx is None or e["kind"] not in ("par", "head", "strobe"):  # (blinders: only the heaviest moments)
                continue
            try:
                chans = fxlib.channels(fxlib.get(fx["fixture"]), fx["mode"])
            except (KeyError, ValueError, FileNotFoundError):
                continue
            for c in chans:
                if "strobe_range" in c and c.get("head", e.get("head")) == e.get("head"):
                    self.strobe_reach[e["id"]] = tuple(c.get("strobe_hz", strobe.ASSUMED_HZ))
                    break
        self.shimmer_units = {}  # kind → the lights that shimmer (every other pair of those with a strobe channel)
        for kind, els in (("head", self.heads), ("par", self.pars)):
            ids = [e["id"] for e in els if e["id"] in self.strobe_reach and not e.get("uplight")]
            pairs = sections.parts(self.sections, math.inf, ids) if ids else []
            self.shimmer_units[kind] = {eid for k, u in enumerate(pairs) if k % 2 == 0 or len(pairs) < 3 for eid in u}
        self.strobe_base = self._base_layer()

    def _base_layer(self) -> set[str]:
        """The lights that keep the kick while the rest strobes: the pars on a rig with heads, else every other pair
        (none with fewer than two pairs: then all of it strobes)."""
        pars = [e["id"] for e in self.pars if not e.get("uplight")]
        heads = [e["id"] for e in self.heads if not e.get("uplight")]
        if pars and heads:
            return set(pars)
        pairs = sections.parts(self.sections, math.inf, pars or heads) if pars or heads else []
        return {eid for k, u in enumerate(pairs) if k % 2 == 1 for eid in u} if len(pairs) >= 2 else set()

    # ------------------------------------------------------------ the ladder

    def _into_drop(self, d) -> bool:
        i = d.phrase
        nxt = self.plan[i + 1] if i + 1 < len(self.plan) else None
        return nxt is not None and nxt.section == "drop" and d.section != "drop"

    def build_notes(self, d, t: float) -> int:
        """The build's strobe at t, notes per beat (1, 2, 4, 8; 0: none): the roll's own step while one plays, else
        the rung for the bars left (a build-up only; another phrase into a drop climbs only with a roll)."""
        if not self._into_drop(d) or not d.start <= t < d.end:
            return 0
        if self.roll_div is not None and self._roll_at(t) is not None:
            j = min(self.beat_info(t + 0.03)[0], len(self.roll_div) - 1)
            div = int(self.roll_div[j])
            if div in LADDER:
                return div
        if d.section != "buildup" and getattr(d, "dynamics", "") != "rise":
            return 0
        bar = 4 * self._beat_s()
        n = max(1.0, round((d.end - d.start) / bar))
        left = (d.end - t) / bar
        t32 = 1.0  # the real strobe, a bar each at most: short, or it wears out
        t16 = 2.0
        t8 = max(n / 4, t16 + 1)
        t4 = max(n / 2, t8 + 1)
        for top, div in ((t32, 8), (t16, 4), (t8, 2), (t4, 1)):
            if left <= top + 1e-6:
                return div
        return 0

    def grid_flash(self, t: float, div: float, on_s: float = FLASH_ON_S) -> tuple[float, float]:
        """A strobe of `div` notes per beat at t: (gate, strobe_hz). Within the flash limit when it's on (the notes
        halved until they keep it); the gate flashes the dimmer on the grid, at most DIMMER_MAX_HZ, the rate is the
        real one for a strobe channel. (0, 0) strobe-free."""
        if self.strobe_cap <= 0 or div <= 0:
            return 1.0, 0.0
        beat, phase, period = self.beat_info(t)
        if not self.strobe_fast:
            while div > 0.25 and div / max(period, 1e-3) > self.strobe_cap + 1e-6:
                div /= 2
        hz = div / self._beat_s()
        on_dimmer = strobe.dimmer_div(div, period)
        half = 0.5 / float(self.rig["artnet"].get("fps", 40))  # the frame nearest the grid line is the first lit
        since = ((beat + phase + half / period) * on_dimmer % 1.0) / on_dimmer * period
        return (1.0 if since < on_s else 0.0), hz

    def _build_top(self, d, t: float, states: dict[str, State], skip=frozenset()) -> None:
        """The ladder's 1/32 rung without a roll: every light with a strobe channel strobes white with it, brighter
        towards the drop (a light without one keeps its look)."""
        if not self.strobe_fast or self.build_notes(d, t) != LADDER[-1] or self._roll_at(t) is not None:
            return
        gate, hz = self.grid_flash(t, LADDER[-1])
        bar = 4 * self._beat_s()
        k = min(max(1 - (d.end - t) / max(bar, 1e-3), 0.0), 1.0)
        level = (TOP_LEVEL[0] + (TOP_LEVEL[1] - TOP_LEVEL[0]) * k) * float(self.rig["safety"]["master"])
        for eid in self.strobe_reach:
            s = states.get(eid)
            if s is None or eid in skip or eid in self.uplight_ids or eid in self.strobe_base:
                continue
            s.dimmer, s.white, s.r, s.g, s.b = level, level, 1.0, 1.0, 1.0
            s.strobe_hz, s.gate = hz, gate

    # ------------------------------------------------------------ the gentle strobe

    def _shimmer_fits(self, d) -> bool:
        """Could this look shimmer? An energetic phrase that isn't a build into a drop nor a drop's own hit."""
        if not self.strobe_fast or self.program or d.section not in SHIMMER_SECTIONS or d.intensity < 1:
            return False
        return not (self._into_drop(d) or d.phrase in self.drop_idx or getattr(d, "special", "off") != "off")

    def shimmer_kind(self, d) -> str | None:
        """Which lights shimmer in this look ("head", "par"; None: no shimmer). One phrase in SHIMMER_EVERY of those
        that could, spread over the track (the first one a little way in)."""
        if getattr(self, "_shimmer_at", None) is None:
            fits = [x.phrase for x in self.plan if self._shimmer_fits(x)]
            self._shimmer_at = set(fits[SHIMMER_EVERY // 2 :: SHIMMER_EVERY])
        if d.phrase not in self._shimmer_at or not self._shimmer_fits(d):
            return None
        heads_free = d.head_light not in BUSY_LIGHT and d.head_light != "off" and self.shimmer_units["head"]
        if heads_free and d.beam_fx in GOBO_FX:
            return "head"  # the gobo's pattern glitters
        if d.section in GOBO_ONLY:
            return None  # a quiet part: only a gobo glitters there
        if self.shimmer_units["par"] and d.par_base != "off":
            return "par"
        return "head" if heads_free else None

    def _shimmer(self, d, t: float, states: dict[str, State], skip=frozenset()) -> None:
        kind = self.shimmer_kind(d)
        if kind is None:
            return
        bar = 4 * self._beat_s()
        if int((t - d.start) / bar) % SHIMMER_BLOCK < SHIMMER_BLOCK - SHIMMER_BARS:
            return
        div = SHIMMER_NOTES
        while div > 1 and div / self._beat_s() > SHIMMER_MAX_HZ:
            div //= 2
        gate, hz = self.grid_flash(t, div, on_s=0.025)
        for eid in self.shimmer_units[kind]:
            s = states.get(eid)
            lo, hi = self.strobe_reach[eid]
            if s is None or eid in skip or s.strobe_hz > 0 or not lo - 1e-6 <= hz:
                continue  # (a channel that can't strobe that slowly would leave it to the dimmer: flicker)
            s.dimmer *= SHIMMER_LEVEL
            s.white = 0.0  # its colour, not a white flash
            s.strobe_hz, s.gate = hz, gate
