"""Interleave: a row of heads split into its odd and even heads (1-3-5-7 and 2-4-6-8), the two halves taking turns
fast on the beat grid: one half lit, then the other, ping-pong. The halves' beams cross each other (the odd heads
turned one way, the even ones the other), and the figure keeps changing behind the light: at the end of every two
bars one half sits out two beats in the dark, its heads travel to a new place meanwhile, and they come back in
somewhere else. In turn the odd and the even half move, so the picture goes crossed, parallel, crossed the other
way, parallel the other way, and round again.

The movement plays its own light (like the pour): its head light is the switching. The kick leads: the first
half lights on the one of the phrase, each slot is hit at once, held, and let go gently before the other half's.
Fast slots (1/8 notes) in drops and peaks, a beat each elsewhere; within the flash limit, on the beat when the set
is strobe-free.
"""

from __future__ import annotations

import math

import numpy as np

from amadeus.director.decision import Decision
from amadeus.engine.motion import plan_motion

INTERLEAVE_CYCLE_BEATS = 8  # a figure per two bars: …
INTERLEAVE_GAP_BEATS = 2  # …whose last two beats one half sits out, dark, moving to its next place
INTERLEAVE_RELEASE = 0.3  # share of a slot at its end the light lets go over (a note: hit, hold, release)
INTERLEAVE_CROSS_DEG = 35.0  # how far each half turns from the aim, one half each way: the beams cross
INTERLEAVE_MIN_DEG = 12.0  # (a slow motor: never less than this, or the beams no longer read as crossed)
INTERLEAVE_SLIDE_DEG = 10.0  # the whole figure slides slowly sideways, over…
INTERLEAVE_SLIDE_BEATS = 16  # …four bars: the lit beams never freeze
INTERLEAVE_LEVELS = (0.0, 0.5, -0.4, 0.3)  # each new place also a new height (of the aim's tilt swing)
FAST_SECTIONS = ("drop",)  # 1/8 notes here and at intensity 3; a beat per slot elsewhere


class InterleaveMixin:
    """The interleave movement and its light (see the module's description)."""

    def interleave_slot(self, d: Decision) -> float:
        """Beats per slot: 1/8 notes in a drop or a peak, else a beat; slower until each head flashes within the
        flash limit (a head is lit every other slot); strobe-free: on the beat."""
        slot = 0.5 if d.section in FAST_SECTIONS or d.intensity >= 3 else 1.0
        cap = getattr(self, "strobe_cap", 0.0)
        if cap <= 0:
            return 1.0
        beat = self._beat_s()
        while slot < 2.0 and 1.0 / (2 * slot * beat) > cap + 1e-6:
            slot *= 2
        return slot

    def _interleave_start(self, d: Decision) -> float:
        """The phrase's first beat (the cycles count from it: the first half lights on the one)."""
        i, phase, _ = self.beat_info(d.start)
        return float(round(i + phase))

    @staticmethod
    def _interleave_half(role: dict) -> int:
        """0: the odd heads of the row (1, 3, 5…, counted from stage left), 1: the even ones."""
        return int(role["idx"]) % 2

    def interleave_light(self, d: Decision, t: float, j: int, role: dict) -> float:
        """Head j's level at t: lit in its half's slots (hit, held, let go), dark in the other half's, and dark
        through the gap in which its half travels."""
        beat, phase, _ = self.beat_info(t)
        pos = beat + phase - self._interleave_start(d)
        if pos < 0:
            return 0.0
        half = self._interleave_half(role)
        q = pos % INTERLEAVE_CYCLE_BEATS
        cycle = int(pos // INTERLEAVE_CYCLE_BEATS)
        if cycle % 2 == half and q >= INTERLEAVE_CYCLE_BEATS - INTERLEAVE_GAP_BEATS:
            return 0.0  # its half is moving to the next place
        slot = self.interleave_slot(d)
        k = int(pos // slot)
        if k % 2 != half:
            return 0.0
        frac = (pos % slot) / slot
        if frac < 1 - INTERLEAVE_RELEASE:
            return 1.0
        x = (frac - (1 - INTERLEAVE_RELEASE)) / INTERLEAVE_RELEASE
        return 0.5 + 0.5 * math.cos(math.pi * x)

    def _interleave_turn_deg(self, j: int) -> float:
        """How far head j's half turns from the aim: the cross, as far as the head travels in its gap (both
        halves' places are mirror images, so a move is twice this)."""
        cache = getattr(self, "_interleave_turns", None)
        if cache is None:
            cache = self._interleave_turns = {}
        if j not in cache:
            fx, defn = self.head_fx[j]
            motion = plan_motion(fx, defn)
            vmax, acc = motion["pan_speed_dps"], motion.get("pan_accel_dps2", motion["accel_dps2"])
            t = 0.9 * self._beat_s() * INTERLEAVE_GAP_BEATS
            reach = min(acc * t * t / 4, vmax * t * 0.75)
            cache[j] = max(INTERLEAVE_MIN_DEG, min(INTERLEAVE_CROSS_DEG, reach / 2))
        return cache[j]

    def _interleave_dir_v(self, d: Decision, pos: np.ndarray, j: int, role: dict, aim_name: str) -> np.ndarray:
        """Head j's direction at musical positions `pos` (beats): its half's current place, which changes at the
        start of each gap its half sits out (the target jumps; the motor travels in the dark)."""
        rel = np.asarray(pos, dtype=float) - self._interleave_start(d)
        half = self._interleave_half(role)
        # the gaps so far: one at beat 6 of every cycle, the first cycle's for half 0, the next for half 1, …
        gaps = np.maximum(np.floor((rel + INTERLEAVE_GAP_BEATS) / INTERLEAVE_CYCLE_BEATS), 0).astype(np.int64)
        moves = (gaps + 1 - half) // 2  # how many times this half has moved
        sign = np.where(moves % 2 == 0, 1.0, -1.0) * (1.0 if half == 0 else -1.0)
        aim = self._fit_aim(aim_name, self.head_pos[j])
        turn = self._interleave_turn_deg(j)
        slide = INTERLEAVE_SLIDE_DEG * np.sin(2 * math.pi * rel / INTERLEAVE_SLIDE_BEATS)
        levels = np.asarray(INTERLEAVE_LEVELS)
        v = levels[np.mod(moves + half, len(levels))]
        az = aim["az"] + sign * turn + slide
        el = aim["el"] + v * aim["el_amp"]
        return self._direction_v(az, el)
