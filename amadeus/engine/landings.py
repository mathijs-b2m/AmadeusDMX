"""How a drop lands. Always the same trick (dark, blinders, everything) stops being one, so every drop of a song lands
its own way, in regular shows and in timecode shows for music with a beat. What never changes: the hit is on the
downbeat, and the whole rig is in it within half a beat.

- **slam**: a breath of darkness, then everything at once, with a white flash;
- **blinders**: the blinders swell out of the dark and slam with the rest (only a song's heaviest drops, blinders.py);
- **spotlight**: one pair in the middle alone in the dark for the last two beats, then everything;
- **collapse**: the light closes in from the sides to the middle, goes out, then everything;
- **sweep**: the whole rig glows softly for the last bar while all beams sweep across the room together, right into the
  drop's place; a soft crest runs along the lights that don't move. Not over a snare roll: that wants to climb;
- **whiteout**: no dark at all: the washes swell to white, and the drop cuts them to its deep colours;
- **burst**: the hit starts in the middle and shoots out to the sides within half a beat;
- **strobe**: one full white flash with everything in it, then a beat of strobe, then the look stands there.

Which one a drop gets is drawn from the track itself: the same song lands the same way every time, its drops differ
from each other, and the next song starts somewhere else. The last drop takes a big one."""

from __future__ import annotations

import random
from pathlib import Path

import numpy as np

from amadeus.engine.state import State
from amadeus.engine.timing import STRIKE

NAMES = ("slam", "blinders", "spotlight", "collapse", "sweep", "whiteout", "burst", "strobe")
BIG = ("blinders", "burst", "strobe")  # a song's last drop
BEFORE = {"spotlight": 2.0, "collapse": 2.0, "whiteout": 2.0, "sweep": 4.0}  # these play in the last beats before it
SWEEP_LEVEL = 0.35  # gentle: the hit after it is three times as bright
SWEEP_DARK_BEATS = 1.0  # the heads travel to where the sweep starts, dark
SWEEP_DEG = 38.0  # from this far beside the drop's place, into it
SWEEP_CREST = 0.35  # how wide the crest along the still lights is (of the stage's width)
BREATH_BEATS = 0.25  # dark between them and the hit (a wheel turns, the eye opens); not for a whiteout
BURST_BEATS = 0.5  # the hit has reached the sides
FLASH_BEATS = 0.5  # the strobe opens with everything on, white, this long…
STROBE_BEATS, STROBE_DIV = 1.5, 8  # …and strobes on from there to here
FULL_BEATS, FULL_END, FULL_LEFT = 0.5, 1.0, 0.5  # a written show's hit: everything this long, down to this by then
NEAR = 0.02  # places this close (of the stage's width) are one ring
NOT_BEAMS = ("laser", "smoke", "inert", "blinder", "strobe")
SAME_DROP_S = 1.0  # a drop of the plan and of a written show this close are one


def draw(seed: str, options: list[tuple[str, ...]]) -> list[str]:
    """A landing per drop out of what each can have: none twice before all were used, the last one a big one."""
    rng = random.Random(f"landing {seed}")
    order = rng.sample(NAMES, len(NAMES))
    out: list[str] = []
    for k, can in enumerate(options):
        last, before = k == len(options) - 1 and k > 0, out[-1] if out else ""
        ranked = [(out.count(n), n == before, last and n not in BIG, order.index(n), n) for n in can]
        out.append(min(ranked)[-1])
    return out


class LandingsMixin:
    landings: list[tuple[float, str]] = []  # (the drop, how it lands), in time order
    land_ring: dict[str, float] = {}  # per light: 0 the innermost … 1 the outermost

    def _init_landings(self):
        calm = self.program == "timecode" and self.tc_calm
        if self.program not in ("", None, "timecode") or calm:
            return
        out = set(self.uplight_ids) | set(self.blinder_ids)
        far = {e["id"]: abs(float(e.get("x", 0.5)) - 0.5) for e in self.rig["elements"]
               if e["id"] not in out and e["kind"] not in NOT_BEAMS}  # fmt: skip
        heads = {e["id"] for e in self.heads}
        self.land_x = {e["id"]: float(e.get("x", 0.5)) for e in self.rig["elements"]}
        self.land_heads = set(far) & heads
        # a regular show's heads are dark before a drop, on their way to its place and colour: the others play it
        self.land_before = set(far) if self.program else set(far) - heads
        self.land_washes = set(far) - heads
        self.land_ring = self._land_rings(far)
        self.land_ring_before = self._land_rings({i: far[i] for i in self.land_before})
        self.land_colour: dict[str, tuple] = {}
        drops, bright = self._land_drops()
        options = [self._land_options(t, b) for t, b in zip(drops, bright)]
        seed = Path(str(self.a.path)).name if self.a.path else f"{float(self.a.duration):.2f}"
        self.landings = list(zip(drops, draw(seed, options)))

    @staticmethod
    def _land_rings(far: dict[str, float]) -> dict[str, float]:
        rings: list[float] = []
        for x in sorted(far.values()):
            if not rings or x - rings[-1] > NEAR:
                rings.append(x)
        n = max(len(rings) - 1, 1)
        return {i: int(np.searchsorted(rings, x + 1e-9, side="right") - 1) / n for i, x in far.items()}

    def _land_drops(self) -> tuple[list[float], list[bool]]:
        """Where the drops are, and whether each may have white and strobes (a written show can hold them back)."""
        if self.program != "timecode":
            return list(self.drops), [True] * len(self.drops)
        sections = self.tc_tape["sections"]
        drops = [s["kind"] == "drop" for s in sections]
        first = [s for s, now, before in zip(sections, drops, [False, *drops]) if now and not before]
        blocks = (self.tc_tape.get("read") or {}).get("blocks")
        if not blocks:
            return [float(s["start"]) for s in first], [True] * len(first)
        of = {round(b["t"], 3): b for b in blocks}
        free = lambda b: b is None or b["strobes"] != "off" or "white" in (b["colour"], b["accent"])  # noqa: E731
        return [float(s["start"]) for s in first], [free(of.get(round(s["start"], 3))) for s in first]

    def _land_options(self, drop: float, bright: bool) -> tuple[str, ...]:
        can = ["slam"]
        if any(abs(self.plan[i].start - drop) < SAME_DROP_S for i in self.blinder_heavy & self.drop_idx):
            can.append("blinders")
        paused = any(abs(d - drop) < SAME_DROP_S for d in self.pause_before)
        if not paused:  # (the music's own silence before a drop is dark, as it sounds)
            if len(set(self.land_ring_before.values())) > 2:
                can += ["spotlight", "collapse"]
            if bright and self.land_washes:
                can.append("whiteout")
            if len(self.land_heads) >= 2 and not self._land_climbs(drop):
                can.append("sweep")
        if len(set(self.land_ring.values())) > 2:
            can.append("burst")
        if bright and self.strobe_fast:
            can.append("strobe")
        return tuple(can)

    def _land_climbs(self, drop: float) -> bool:
        """Does a snare roll or a strobe climb through the last bar before this drop?"""
        beat = self._beat_s()
        a, b = drop - BEFORE["sweep"] * beat, drop
        if self.program:
            on = [(max(q["t"], a), min(q["end"], b)) for q in self.tc_tape.get("strobes", [])]
            return any(y - x > beat / 2 for x, y in on)
        return any(self._roll_at(t) is not None for t in np.arange(a, b, beat / 2))

    def land_lead_beats(self, drop: float, usual: float) -> float:
        """How long before this drop the heads are on their way to it (`usual`: without a figure of their own)."""
        return BEFORE["sweep"] if self.landing(drop) == "sweep" else usual

    def _land_dirs(self, ts: np.ndarray, out: np.ndarray, j: int, at) -> np.ndarray:
        """Head j's directions with the sweeps in them: from beside the drop's place into it, there as the light goes
        out for the hit. `at(t)`: its direction then. All beams turn the same way, the next sweep the other way."""
        beat = self._beat_s()
        for k, drop in enumerate(t for t, name in self.landings if name == "sweep"):
            on = (ts >= drop - BEFORE["sweep"] * beat) & (ts < drop)
            if not on.any() or self.heads[j]["id"] not in self.land_heads:
                continue
            x = (ts[on] - drop) / beat + BEFORE["sweep"] - SWEEP_DARK_BEATS
            x = np.clip(x / (BEFORE["sweep"] - SWEEP_DARK_BEATS - BREATH_BEATS), 0, 1)
            turn = np.radians(SWEEP_DEG * (-1) ** k * (1 - x * x * (3 - 2 * x)))
            d = np.asarray(at(drop), float).reshape(3)
            c, s = np.cos(turn), np.sin(turn)
            out[on] = self._tc_safe(np.stack([d[0] * c - d[1] * s, d[0] * s + d[1] * c, np.full(len(c), d[2])], 1), j)
        return out

    def _land_sweep_level(self, eid: str, drop: float, left: float) -> float:
        """How bright a light is in the sweep: the beams steady, the others as the crest passes them."""
        if left <= BREATH_BEATS:
            return 0.0
        gone = BEFORE["sweep"] - left
        if eid in self.land_heads:
            return SWEEP_LEVEL * min(max((gone - SWEEP_DARK_BEATS) / 0.5, 0.0), 1.0)
        k = sum(name == "sweep" and t < drop - SAME_DROP_S for t, name in self.landings)  # (which way: as the beams)
        crest = gone / (BEFORE["sweep"] - BREATH_BEATS) * (1 + SWEEP_CREST) - SWEEP_CREST / 2
        x = self.land_x[eid] if k % 2 else 1 - self.land_x[eid]
        return SWEEP_LEVEL * (0.3 + 0.7 * max(1 - abs(x - crest) / SWEEP_CREST, 0.0))

    def landing(self, drop: float) -> str:
        """How the drop at this time lands (none known there: the slam)."""
        return next((n for t, n in self.landings if abs(t - drop) < SAME_DROP_S), "slam")

    def lands_with_blinders(self, start: float) -> bool:
        """May the blinders slam at this phrase? A drop that lands another way leaves them out."""
        near = next((n for t, n in self.landings if abs(t - start) < SAME_DROP_S), None)
        return near in (None, "blinders")

    def _land_before(self, drop: float, t: float, period: float, states: dict[str, State], level: float = 1.0) -> bool:
        """The last beats before a drop that has a figure there. False: this landing has none now."""
        name, left = self.landing(drop), (drop - t) / period
        if not 0 < left <= BEFORE.get(name, 0.0):
            return False
        dim = STRIKE * level * float(self.rig["safety"]["master"])
        x = 1 - max(left - BREATH_BEATS, 0) / (BEFORE[name] - BREATH_BEATS)  # 0 → 1 at the breath
        for eid, s in states.items():
            if eid in self.uplight_ids:
                continue
            v = 0.0
            if name == "whiteout":
                if eid in self.land_washes:
                    v = dim * (0.15 + 0.85 * (1 - left / BEFORE[name]) ** 2)
            elif name == "sweep":
                v = dim * self._land_sweep_level(eid, drop, left) if eid in self.land_ring else 0.0
            elif eid in self.land_ring_before and left > BREATH_BEATS:
                ring = self.land_ring_before[eid]
                v = dim if ring <= (0.0 if name == "spotlight" else max(1 - x, 0.0)) else 0.0
            s.dimmer, s.white, s.gate, s.strobe_hz = v, v if name == "whiteout" else 0.0, 1.0, 0.0
            if v and name == "whiteout":
                s.r, s.g, s.b = 1.0, 1.0, 1.0
            elif v:
                s.r, s.g, s.b = self._land_colour_of(eid, drop, s)
        return True

    def _land_colour_of(self, eid: str, drop: float, s: State) -> tuple[float, float, float]:
        """The drop's own colour in a written show (a wheel is there already when the drop hits), else what the light
        has on; white when it has none."""
        got = getattr(self, "cine_events", {}).get(eid) if self.program else None
        if got is not None:
            k = int(np.searchsorted(got[0], drop - 0.02))
            if k < len(got[1]) and got[1][k][0] - drop < 0.05:
                return got[1][k][4]
        return (s.r, s.g, s.b) if max(s.r, s.g, s.b) > 0.05 else (1.0, 1.0, 1.0)

    def _land_after(self, drop: float, t: float, period: float, states: dict[str, State], white: bool = True,
                    level: float = 1.0) -> None:  # fmt: skip
        """The drop's first beats, over its look at full. `white`: the strobe is white (else in the look's colours);
        the flash before it always is. But a colour wheel or colour filters can't get there and back in the light:
        those heads play both in the drop's own colour."""
        name, since = self.landing(drop), (t - drop) / period
        if name == "burst" and since < BURST_BEATS:
            for eid, ring in self.land_ring.items():
                if since < ring * BURST_BEATS and (s := states.get(eid)) is not None:
                    s.dimmer = s.white = s.strobe_hz = 0.0
        elif name == "strobe" and since < STROBE_BEATS:
            flash = since < FLASH_BEATS
            gate, hz = (1.0, 0.0) if flash else self.grid_flash(t, STROBE_DIV)
            if hz <= 0 and not flash:
                return
            dim = STRIKE * level * float(self.rig["safety"]["master"])
            for eid in self.land_ring:
                if (s := states.get(eid)) is not None:
                    s.dimmer, s.gate, s.strobe_hz = max(s.dimmer, dim), gate, hz
                    if eid in self.wheel_heads or eid in self.mix_heads:
                        s.r, s.g, s.b = self._land_colour_of(eid, drop, s)
                    elif white or flash:
                        s.r = s.g = s.b = 1.0
                        s.white = s.dimmer

    def _land_written(self, t: float, states: dict[str, State]) -> None:
        """A written (timecode) show's drops. Its own cues are the hit, the landing goes over them; whatever they
        play there, a breath before it is dark (not in a whiteout) and the first beat has the whole rig in it."""
        _, _, period = self.beat_info(t)
        dim = STRIKE * float(self.rig["safety"]["master"])
        for drop, _ in self.landings:
            left, since = (drop - t) / period, (t - drop) / period
            if 0 < left <= max(BEFORE.values()):
                if not self._land_before(drop, t, period, states) and left <= BREATH_BEATS:
                    for eid in self.land_ring:
                        if (s := states.get(eid)) is not None:
                            s.dimmer = s.white = s.strobe_hz = 0.0
            elif 0 <= since < max(FULL_END, STROBE_BEATS):
                fall = max(since - FULL_BEATS, 0.0) / (FULL_END - FULL_BEATS)
                floor = dim * (1 - (1 - FULL_LEFT) * fall) if since < FULL_END else 0.0
                for eid in self.land_ring:
                    s = states.get(eid)
                    if s is not None and s.dimmer < floor and s.strobe_hz <= 0:
                        s.r, s.g, s.b = self._land_colour_of(eid, drop, s)
                        s.dimmer, s.gate = floor, 1.0
                self._land_after(drop, t, period, states, white=False)
