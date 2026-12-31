"""The timecode program: a song played from a show written for it ahead of time, every cue at its own time.

`amadeus timecode build` (or `--director timecode`) writes the show once for one song on one set and rig: the
score (amadeus/timecode/score.py: every part's notes), the choreography (amadeus/timecode/choreo.py: which lights
play which part, and when) and, from those, the **cues**: per light its hits (time, level, how long it is held,
how long it is let go over, colour) and the heads' pictures. The cues are saved (amadeus/timecode/tape.py); a
show that is played again, or edited, plays from that file, so it is the same to the frame every time.

It is written in layers, as a show is programmed on a desk (amadeus/timecode/choreo.py says who plays what):

- **the base**: the wash families glow in the section's colour, as bright and as many as each bar's energy asks
  for, fading from bar to bar (snapping on at a landing, dipping away under a riser, out at the end of the song);
  it is saved as key points per family (`fades`) and sampled every 10 ms;
- **bumps**: the kick lifts the glowing washes above their base and lets go (a pump, not a flash);
- **the rhythm**: a chase across the hit lights' groups (mirrored pairs, outside in), there and back, on the
  beat grid; in the bars that build into a landing it speeds up (quarters, eighths, sixteenths);
- **hits**, on groups, never on one light: a landing's downbeat on the whole rig (white, with the strobes and
  the lasers), a riser of white flashes on the bar before it, the snare white on the beams when it's loud, and
  the melody where it is what you hear (its pitch picks the group: low outside, high in the middle; held as long as
  the note rings, let go slowly in the quiet parts);
- the hits are placed in that order and a light is hit at most as often as the flash limit allows (NOTE_HZ
  without one; the same part again too soon holds the light on instead); the pause before a drop is dark;
- the heads hold a **picture per kind of section** and a new one at every landing (moved to in the dark), swap
  between two every four bars while it's loud, on the drummer's kick, and sway gently so they never freeze;
- now and then **one wave** runs through the whole rig, every light by where it hangs (timecode/rigwave.py).

**Calm** music (a film score, classical or ambient, or any track that hardly grooves) gets no landings, stabs,
risers, drums or strobes: the base builds very gently, the colours change slowly (over a few bars), the hit lights'
groups swell one after another in slow waves, the heads hold one picture and wave slowly, mirrored.

The show is **symmetric**: a light and its mirror image (the same family, the other side of the stage) are hit
together or not at all, and the heads sway mirrored.

Everything else (the room's guards for the heads, the flash limits, the laser guard, what a colour wheel can show)
is the cinematic program's (amadeus/engine/cinematic.py), which this is mixed over.
"""

from __future__ import annotations

import bisect
import hashlib
import json
import threading
from pathlib import Path

import numpy as np

from amadeus.audio import chops as choplib
from amadeus.audio import form as formlib
from amadeus.audio import notes as notelib
from amadeus.audio import speedup as speeduplib
from amadeus.audio import stems as stemlib
from amadeus.audio import wobble as wobblelib
from amadeus.audio.genre import BEATLESS, CINEMATIC_GROOVE
from amadeus.director.lightshow import ranks
from amadeus.director.style import NAMED, style_for
from amadeus.dmx import flashlimit
from amadeus.engine.cinematic import GRID_HZ, VERSION, WHITE
from amadeus.engine.lightshow import NOTE_HZ, LightshowMixin
from amadeus.engine.motion import DEFAULT_MOTION, LOW_HEAD_M, MOTION_FPS
from amadeus.engine.state import State
from amadeus.engine.strobing import FLASH_ON_S
from amadeus.engine.timing import STRIKE
from amadeus.engine.uplights import JOE_LEVEL
from amadeus.engine.wheels import mixing_fixtures, wheel_fixtures
from amadeus.library import fixtures as fxlib
from amadeus.library import gobos, strobe
from amadeus.rig import geometry
from amadeus.timecode import choreo, hard, lamplight, pads, projection, reading, rigwave, risers, scored, struck, tape
from amadeus.timecode import groove as grooves
from amadeus.timecode import melody as melodies
from amadeus.timecode import score as scorelib
from amadeus.timecode import steps as steplib
from amadeus.timecode import wobble as wobbling

NAME = "timecode"
STEPS = 4  # what writing a show says it is doing, step by step (`progress`)
progress = threading.local()  # .report(step, text): who wants to know (a live show's deck status), per thread
RIFF_EARLY_BARS = 2
QUIET_DB, QUIET_NEAR_S = 3.5, 8.0  # the music leaves a gap: this much softer than the seconds around it
PROGRAM_VERSION = 34  # bump when the written shows change: shows saved by an older version are written again
ROW_M = 0.8  # heads of one model this close in depth and height hang in one row
# A rattle played by that row against itself: its odd and even heads' fan (degrees at the ends of the row; below 0 they
# cross), their height, and a slow steady drift over so many beats. They come and go in DUEL_IN_S, and stay for a gap
# up to DUEL_STAY_S
DUEL_FAN, DUEL_EL = (44.0, -32.0), (-9.0, -20.0)
DUEL_DRIFT, DUEL_BEATS = (8.0, 3.0), 16
DUEL_IN_S, DUEL_STAY_S = 1.0, 8.0
# A riser (timecode/risers.py): some of the moving lights climb with it, lit all the way, from as low to as high as they
# may point. RISER_EL: a hanging light, within the room's limits; RISER_LOW_EL: one on the floor, up past the ceiling's
# limit (degrees). Their fan at the start and the top, the light at the start, how fast they come and go, and which
# share of the rig's moving lights at least
RISER_EL, RISER_LOW_EL, RISER_FAN, RISER_LV = (-45.0, 48.0), (6.0, 72.0), (4.0, 22.0), 0.3
RISER_IN_S, RISER_OUT_S, RISER_SHARE = 0.8, 0.6, 0.25
KICK = (0.08, 0.3)  # a kick's bump on the base: held, let go over
KICK_BUMP = 0.3  # how far above the base it bumps
SNARE_HOLD = (0.1, 0.25)
SNARE_RELEASE = 0.25
MELODY_LEVEL = (0.6, 0.95)
CHASE_LEVEL = (0.35, 0.95)  # a chase's steps: at the start of a build, at its top (a groove: half way)
RISER_DIP = 0.3  # the base under a riser: down to this share of itself by the drop
DROP_HIT = (0.2, 0.9)  # the drop's hit on the whole rig: held, let go over (back to the base)
STAB_STRENGTH = 0.7  # a hit of the mix this strong…
STAB_DB = 8.0  # …within this many dB of the song's loud level is a stab (the orchestra, the band at full force)
STAB_GAP = 0.2  # stabs at least this far apart
STAB_HOLD = (0.08, 0.25)  # a stab on the whole rig: held as long as it rings, within this…
STAB_RELEASE = (0.25, 0.8)  # …and let go over this (a boom longer than a stab)
STAB_RECOVER = 1.2  # the washes go dark under a stab and fade back over this: the stab stands out
LEGATO_GAP = 0.15  # melody notes closer than this are one bowed / sung line…
MIN_SWELL = 0.45  # …which moves to another group only after this long on one
SWELL_IN = (0.35, 0.06)  # a melody swell fades in over this: soft, loud
SWELL_OUT = (1.0, 0.4)  # …and out over this
DIP_S = 0.05  # a light has let go this long before it's hit again: every hit is seen
MIN_NOTE = (0.05, 0.06)
DARK_MOVE_S = 0.4  # heads move to a landing's picture this long before it, dark (the drop moment)
GLIDE_BARS = 2.0  # any other new section: the heads glide, lit, into its picture over this many bars before it
SWAP_BARS = 4  # at a climax the heads swap pictures every this many bars…
SNAP_S = 0.3  # …on the drummer's kick this close to the bar line
SWAY_DEG = (5.0, 12.0)  # how far the heads sway: the quietest section, the loudest
SWAY_BEATS = 8  # once per this many beats
ASTRA_KINDS = {"break": "breakdown", "build": "buildup"}  # Astra's names for a song's parts, as ours
WAVE_FROM = 0.5  # a wave at full power only in bars with at least this much energy (0..1)
WAVE_WHEEL_BARS = 4  # a head with a colour wheel plays a wave in the colour it has first in the bars after it
LIFT_WAYS = (1.0, -1.0, 0.5, -0.5)  # how the heads ride a wave through the rig: the first that fits (up, down, half)
CALM_TURN_S = 12.0  # calm music: one group leads this long, then the next takes over (more join as it swells)
CALM_UP_S = 6.0  # a group lights up from dark to full over this long…
CALM_DOWN_S = 8.0  # …and fades from full to dark over this long: nothing switches, nothing blinks
CALM_JOIN = (0.55, 0.8, 0.93)  # from these shares of the song's bars (by energy) a second, third, fourth group joins
CALM_LEVEL = (0.65, 1.0)  # how bright the lit groups glow (the quietest turn, the loudest)
CALM_COLOUR_BARS = 8  # calm music: a new colour takes this many bars to fade in (the washes)
CALM_BED = (0.2, 0.45)  # calm music: every hit light glows this much under the leading groups (quietest, loudest)
# the colours of the named shows (director/style.py): a calm part in one of them takes its colours, not a calm mood
NAMED_PALETTES = frozenset(p for s in NAMED.values() for p in s.palettes)
CALM_MOODS = (  # calm music's moods, cold to warm (a section takes one by how big it is): the washes' colour, the hit
    # lights' one colour, and the gobo style the heads project (None: open shafts, for the big moments)
    ((0.0, 0.33, 0.72), (0.75, 0.9, 1.0), "curves"),  # sea: teal, cold white beams through waves
    ((0.04, 0.07, 0.7), (1.0, 0.82, 0.55), "dots"),  # night: deep blue, warm white stars
    ((0.38, 0.0, 0.85), (1.0, 0.6, 0.2), "rings"),  # dusk: violet, amber
    ((1.0, 0.42, 0.05), (1.0, 0.9, 0.75), None),  # dawn: amber, warm white shafts
    ((0.8, 0.06, 0.0), (1.0, 0.7, 0.3), None),  # ember: deep red, gold
)
CALM_MOOD_S = 30.0  # calm music: a mood holds at least this long (whole sections)
CALM_GOBO_SPEED = 0.12
CALM_PROJECT_ZOOM = 0.55  # calm music: how wide the featured profile heads open, to show what they project
DARK = 0.03  # at or below this level nobody sees a wheel turn
CALM_WALL = (0.15, 0.45)  # calm music: the wall uplighters glow this much (the song's quietest bars, its biggest),
# in the mood's wash colour, fading like the groups (CALM_UP_S, CALM_DOWN_S): no run on the beat, under the heads
CALM_WALL_STEP = 0.25
# the feel (0 tranquil … 1 epic): a film score that drives (Pirates, a live Lion King) plays the same moods bigger.
# The constants above are the tranquil end; these the epic end, the feel goes between them
CALM_EPIC = {"up": 1.5, "down": 3.0, "turn": 4.0, "join": (0.25, 0.5, 0.75), "bed": (0.35, 0.65), "sway_s": 7.0,
             "sway": (22.0, 40.0), "lift": 14.0, "mood": 20.0}  # fmt: skip
CALM_HIT_FEEL = 0.5  # from this feel the orchestra's big hits lift the lit groups to full, and let go slowly
FEEL_GAP_DB = (9.0, 4.0)  # auto feel: how far the song's middle stays under its loud parts (tranquil, epic)…
FEEL_KICKS = (1.1, 1.6)
# music with a groove, auto feel: a club track (its genre, or produced copies / synth-led) plays epic; anything else
# by its tempo, from the first feel at the first BPM to the second at the second (a 90 BPM ballad steps on the beat)
GROOVE_FEEL = (0.35, 0.85)
GROOVE_FEEL_BPM = (90.0, 130.0)
SONG_FEEL_TOP = 0.6  # …and a sung song (verses and choruses) no higher: its chase steps on the beat, not the eighths
STAB_FEEL = (0.95, 2.0)  # a tranquil groove: only stabs this strong, at least this many bars apart (epic: as written)
# expressive pads (timecode/pads.py): the user's taps, read into an expression, played with the rig there is
PAD_ATTACK = (0.03, 0.4)  # an accent comes up this quickly (a hit, a swell)…
PAD_RELEASE = (0.35, 1.4)  # …and lets go over this
CALM_DRIVE_FEEL = 0.5  # calm music: the feel past this drives the heads in the song's big parts (to Epic: +0.5)…
CALM_DRIVE_LEVEL = {1: -0.3, 2: 0.0, 3: 0.2, 4: 0.45, 5: 0.7}  # …and the operator's intensity level…
CALM_DRIVE_SMALL = ((4, 0.2), (8, 0.1))  # …and a small set (up to this many heads: this much more), to look as big
CALM_DRIVE_SWING_DEG = 42.0  # driven, the heads swing this far out and back across, landing on the beat…
CALM_DRIVE_BEATS = 2  # …every this many beats…
CALM_DRIVE_TRAVEL = 0.6  # …travelling this share of the step, then held (the beam lands, it doesn't drift)
CALM_DRIVE_LIFT_DEG = 10.0  # …and up this far on the way out
CALM_PULSE = (0.15, 0.9)  # calm music: a tapped (not held) pad's pulse comes up over this and lets go over this…
CALM_PULSE_DIP = 0.4  # …a lit group around the taps sits this much lower between them (the punchier, the deeper)…
CALM_PULSE_TOP = 0.6  # …and a dim one comes up to this on a tap
CALM_PULSE_STEP = 0.05
PAD_GRID_HZ = 40.0  # the accents are drawn on this grid before they become fades
CALM_FAN_DEG = 22.0  # calm music: the heads open in a fan over the crowd, this far out at the sides…
LOW_EL = ((-30.0, -10.0, 45.0), (8.0, 11.0, 45.0))  # Astra's heights for heads in a truss → for heads on the floor
CALM_EL_DEG = 4.0  # …just over the crowd's heads…
CALM_SWAY_DEG = (16.0, 28.0)  # …and waver this far across (the quietest, the loudest; the room squeezes it)…
CALM_LIFT_DEG = 9.0  # …and this far up and down…
CALM_SWAY_S = 20.0  # …once per this many seconds
MIRROR_TOL = choreo.MIRROR_TOL
# the picture a kind of section holds (index into the pictures that fit the room)
PICTURE_OF = {"intro": 0, "groove": 1, "buildup": 2, "drop": 3, "breakdown": 4, "outro": 0, "verse": 1, "chorus": 3,
              "bridge": 4}  # fmt: skip


def _plain(v):
    """A value as JSON has it (numpy's numbers and flags as Python's)."""
    if isinstance(v, (list, tuple)):
        return [_plain(x) for x in v]
    return v.item() if isinstance(v, np.generic) else v


def _carve(keys: list[list[float]], stabs) -> list[list[float]]:
    """The base under the stabs: dark at each stab (the stab lights it), back over STAB_RECOVER; stabs close
    together keep it dark between them."""
    if not keys or not len(stabs):
        return keys
    k = np.array(keys, float)

    def at(t):
        return [round(t, 4), *(round(float(np.interp(t, k[:, 0], k[:, j])), 3) for j in range(1, 5))]

    spans: list[list[float]] = []
    for t, _, _ in stabs:
        if spans and t <= spans[-1][1]:
            spans[-1][1] = t + STAB_RECOVER
        else:
            spans.append([t, t + STAB_RECOVER])
    out = list(keys)
    for a, b in spans:
        last = b - STAB_RECOVER
        lo, hi = at(a - 0.01), at(b)
        dark0, dark1 = at(a + 0.02), at(last + 0.05)
        dark0[1] = dark1[1] = 0.0
        out = [q for q in out if not (a - 0.01 <= q[0] <= b)] + [lo, dark0, dark1, hi]
    out.sort(key=lambda q: q[0])
    return out


def _hush(keys: list[list[float]], a: float, b: float) -> list[list[float]]:
    """A fade kept dark from `a` to `b`."""
    if not keys:
        return keys
    k = np.array(keys, float)

    def at(t, lv=None):
        v = [round(float(np.interp(t, k[:, 0], k[:, j])), 3) for j in range(1, 5)]
        return [round(t, 4), *([lv] if lv is not None else v[:1]), *v[1:]]

    dark = [at(a - 0.05), at(a - 0.02, 0.0), at(b - 0.02, 0.0), at(b + 0.02)]
    return sorted([q for q in keys if not a - 0.05 <= q[0] <= b + 0.02] + dark, key=lambda q: q[0])


def _clear_of(cues: list[dict], who: set[str], spans: list[tuple[float, float]]) -> list[dict]:
    """The cues without these lights in the spans; one still ringing as a span starts lets go before it."""
    out = []
    for c in cues:
        t, end = c["t"], c["t"] + c["hold"] + c["rel"]
        hit = [i for i in c["ids"] if i in who]
        span = next(((a, b) for a, b in spans if t < b and end > a), None) if hit else None
        if span is None:
            out.append(c)
            continue
        if rest := [i for i in c["ids"] if i not in who]:
            out.append({**c, "ids": rest})
        left = span[0] - t - 0.02
        if left > 0.05:
            hold = min(c["hold"], left)
            out.append({**c, "ids": hit, "hold": round(hold, 4), "rel": round(min(c["rel"], left - hold), 4)})
    return out


def _mix(c, k: float = 0.5):
    return tuple(float(x * (1 - k) + k) for x in c)


def _turn(show: np.ndarray, pose: np.ndarray, w: np.ndarray, ease: bool = True) -> np.ndarray:
    """Directions on their way from the show's to a pose (w 0 → 1, eased), by azimuth and elevation."""
    w = w * w * (3 - 2 * w) if ease else w
    az, el = np.arctan2(show[:, 0], show[:, 1]), np.arcsin(np.clip(show[:, 2], -1, 1))
    to = np.arctan2(pose[0], pose[1])
    az = az + ((to - az + np.pi) % (2 * np.pi) - np.pi) * w
    el = el + (np.arcsin(np.clip(pose[2], -1, 1)) - el) * w
    return np.stack([np.cos(el) * np.sin(az), np.cos(el) * np.cos(az), np.sin(el)], axis=-1)


def _apart(a: np.ndarray, b: np.ndarray) -> float:
    """How far a pan turns between two directions, in degrees."""
    d = np.degrees(np.arctan2(a[0], a[1]) - np.arctan2(b[0], b[1]))
    return float(abs((d + 180.0) % 360.0 - 180.0))


def is_calm(a) -> bool:
    """`tc_calm`, from the analysis alone."""
    if getattr(a, "genre", "") in BEATLESS:
        return True
    groove = (getattr(a, "genre_facts", None) or {}).get("groove")
    return groove is not None and float(groove) < CINEMATIC_GROOVE


class TimecodeMixin(LightshowMixin):
    """Mixed into the Engine before the lightshow program; active when the plan comes from the timecode
    director. For any other program every method is the lightshow/cinematic one."""

    tc_wobbles: list = []  # where the bass wobbles, as the heads will play it (timecode/wobble.py)…
    tc_wob: list = []  # …and as the show that plays has it
    tc_waves: list = []  # the waves through the whole rig (timecode/rigwave.py), in the show that plays
    tc_struck: dict | None = None  # the hits off the beat grid it plays one by one (timecode/struck.py)
    tc_rebuild = False  # write the show again, even when one written for this is saved (`amadeus timecode --rebuild`)

    def _init_cinematic(self, rig: dict):
        if self.program != NAME:
            return super()._init_cinematic(rig)
        safety = rig["safety"]
        self.tc_hz = strobe.flash_hz(safety)  # the strobes
        slow = flashlimit.limit(safety) or NOTE_HZ  # a light is hit at most this many times a second
        self.tc_gap = 1.0 / slow if slow > 0 else 0.5
        self.tc_ranks = ranks(self.a)
        self.tc_tape = None
        super()._init_cinematic(rig)

    @property
    def CINE_VERSION(self):  # (the heads' cached trajectories follow the show's pictures)
        if getattr(self, "program", "") != NAME:
            return LightshowMixin.CINE_VERSION.fget(self)
        return [VERSION, NAME, PROGRAM_VERSION, getattr(self, "tc_moves_key", "")]

    # ---------------------------------------------------------------- the score per phrase (for the scene)

    def _orchestrate(self, i: int) -> dict:
        if self.program != NAME:
            return super()._orchestrate(i)
        rank = float(self.tc_ranks[min(i, len(self.tc_ranks) - 1)]) if len(self.tc_ranks) else 0.5
        return {"pad": None, "melody": None, "rank": rank, "active": list(range(len(self.cine_sections)))}

    def _floor_now(self, score: dict) -> set:
        return set() if self.program == NAME else super()._floor_now(score)

    def _cine_room(self):
        if self.program != NAME:
            return super()._cine_room()
        self.cine_room = np.zeros(len(self._grid()))  # (no ducking: the show places every light itself)

    def _cine_glow(self):
        if self.program != NAME:
            return super()._cine_glow()
        self.cine_lowglow = np.zeros(len(self._grid()))

    def _cine_melody(self):
        if self.program != NAME:
            return super()._cine_melody()
        n = len(self._grid())
        self.cine_fill, self.cine_contour = np.zeros(n), np.full(n, 0.5)

    # ---------------------------------------------------------------- the show: load, else write it

    def tc_key(self) -> str:
        """What the show was written for: the track's sections and beats, the rig's lights and the program."""
        rig = self.rig
        parts = [
            PROGRAM_VERSION,
            scorelib.VERSION,
            str(self.a.path),
            # (a track played from a DJ deck is written first from the whole mix, again once it is separated)
            bool(self.a.path and Path(self.a.path).exists() and stemlib.separated(self.a.path)),
            notelib.available(),  # written without the note model: again once it is there
            self.tc_calm,
            self.tc_feel,
            self.tc_drive,  # (the operator's level and the set's size, in calm music)
            pads.key(self.a.path) if self.a.path else "",  # (trained again: written again)
            [round(d.start, 2) for d in self.plan],
            [d.section for d in self.plan],
            [d.palette for d in self.plan],
            [(e["id"], e["kind"], e["fixture"], round(float(e.get("x", 0)), 3)) for e in rig["elements"]],
            [round(float(p), 3) for pos in self.head_pos for p in pos],
            self.tc_reading and [reading.VERSION, scored.VERSION, self.tc_reading],  # (Astra's: its own show)
            round(self.tc_hz, 3),  # (the flash limits as the set and the app have them now)
            round(self.tc_gap, 4),
            sorted(getattr(self, "lead_ids", ())),  # (the rig's main character: cast around it)
        ]
        if self.tc_wobbles:  # (only a song that wobbles: every other saved show stays as it is)
            parts.append(["wobble", wobblelib.VERSION, wobbling.VERSION])
        if self.tc_struck:  # (…or that has a hit speeding up, or a chopped synth)
            parts.append(["struck", speeduplib.VERSION, choplib.VERSION, struck.VERSION, wobbling.VERSION])
        return hashlib.sha1(json.dumps(parts, default=str).encode()).hexdigest()[:12]

    @property
    def tc_calm(self) -> bool:
        """Music without a groove to play: a film score, classical, ambient, or any track that hardly grooves (a
        sung film song is called a song by its voice, but has no beat to play)."""
        return is_calm(self.a)

    @property
    def tc_drive(self) -> float:
        """Calm music: how hard its big parts drive the heads (0: they only waver; 1: from the song's middle up they
        swing on the beat). From the feel past Epic's half, the operator's intensity level and how small the set is."""
        if not self.tc_calm:
            return 0.0
        n = len(self.heads)
        small = next((v for most, v in CALM_DRIVE_SMALL if n <= most), 0.0) if n else 0.0
        level = CALM_DRIVE_LEVEL.get(getattr(self, "op_level", None) or 2, 0.0)
        return round(float(np.clip(self.tc_feel - CALM_DRIVE_FEEL + level + small, 0.0, 1.0)), 2)

    def _tc_mirror(self) -> dict[str, str]:
        """Each light's mirror image: in its own family, the light standing where it would stand mirrored about the
        family's middle (none for a light in the middle, or with no light there)."""
        x_of = {e["id"]: float(e.get("x", 0.0)) for e in self.rig["elements"]}
        out: dict[str, str] = {}
        for f in self.cine_sections:
            ids = [eid for u in f["units"] for eid in u if eid in x_of]
            if len(ids) < 2:
                continue
            xs = np.array([x_of[i] for i in ids])
            mid = (xs.min() + xs.max()) / 2
            for i, x in zip(ids, xs):
                k = int(np.argmin(np.abs(xs - (2 * mid - x))))
                if ids[k] != i and abs(xs[k] - (2 * mid - x)) <= MIRROR_TOL:
                    out[i] = ids[k]
        return out

    def _tc_say(self, step: int, text: str):
        print(f"  ⧗ timecode show ({step}/{STEPS}): {text}", flush=True)
        report = getattr(progress, "report", None)
        if report is not None:
            report(step, text)

    def _cine_events(self):
        if self.program != NAME:
            return super()._cine_events()
        self._cine_pictures()  # (the moves name them: made before the cinematic program would)
        self.tc_reading = (
            reading.load(self.a.path, reading.kind_of(self.a)) if self.a.path and reading.chosen() else None
        )
        quiet = self.tc_calm or self.tc_dial < hard.TAME_QUIET
        self.tc_wobbles = [] if quiet else wobbling.plan(wobblelib.wobbles(self.a), self.downbeat_times)
        self.tc_struck = None if self.tc_calm else self._tc_find_struck()
        key = self.tc_key()
        path = tape.path_for(self.a.path, self.rig, "astra" if self.tc_reading else "")
        saved = None if self.tc_rebuild else tape.load(path, key)
        self.tc_from = "saved" if saved is not None else "written"
        if saved is None:
            saved = self.tc_write_read(key) if self.tc_reading else self.tc_write(key)
            self._tc_wobble(saved)
            self._tc_strike(saved)
            self._tc_risers(saved)
            saved["waves"] = self._tc_rig_waves(saved) if self.tc_calm or self.tc_dial >= hard.TAME_QUIET else []
            if "until" in (self.tc_reading or ()):
                print(f"  ✓ timecode show: written as far as GPT-6.3 Astra is ({self.tc_reading['until']:.0f} s)")
            elif self.a.path and Path(self.a.path).exists():  # stored: played from it the next time
                tape.save(path, saved)
                print(f"  ✓ timecode show written and saved: {path.name} (played from it next time)", flush=True)
        else:
            print(f"  ✓ timecode show: playing the saved show {path.name}", flush=True)
        self.tc_tape = saved
        events: dict[str, list[tuple]] = {}
        for c in saved["cues"]:
            for eid in c["ids"]:
                events.setdefault(eid, []).append(
                    (c["t"], c["lv"], c["hold"], c["rel"], tuple(c["c"]), c["lane"] == "impact")
                )
        self.cine_events = {}
        lamps = self._tc_lamps()
        for eid, ev in events.items():
            ev.sort(key=lambda e: e[0])
            ev = lamplight.played(ev) if eid in lamps else ev
            self.cine_events[eid] = (np.array([e[0] for e in ev]), ev)
        self.cine_played = sorted((c["t"], c["lv"]) for c in saved["cues"])
        moves = saved["moves"]
        self.cine_moves = np.array([m["t"] for m in moves])
        self.tc_pics = [int(m["pic"]) for m in moves]
        self.tc_glide = np.array([float(m.get("glide", 0.0)) for m in moves])
        self.tc_rises = saved.get("risers", [])
        self.tc_wob = sorted(saved.get("wobble", []) + saved.get("snaps", []), key=lambda s: s["t"])
        held = wobbling.stretches(self.tc_wob)  # (wobbling heads are in a place of their own: no move to hide)
        self.tc_dark = np.array([m["t"] for m in moves if m.get("dark") and not any(a < m["t"] <= b for a, b in held)])
        self.tc_waves = sorted(saved.get("waves", []), key=lambda w: w["t"])
        self.wheel_whole = [(w["t"], w["end"]) for w in self.tc_waves if not w.get("calm")]
        self.tc_places = rigwave.places(self._tc_spots())
        self.tc_lifts: dict[int, dict[int, float]] = {}
        self.tc_moves_key = hashlib.sha1(
            json.dumps([moves, saved.get("motion"), self.tc_wob and [wobbling.VERSION, self.tc_wob],
                        self.tc_waves and [rigwave.VERSION, self.tc_waves],
                        (saved.get("read") or {}).get("duels"), self.tc_rises]).encode()
        ).hexdigest()[:10]  # fmt: skip
        grid = self._grid()
        self.tc_base = []  # per wash family: its lights, and its level and colour on the grid
        for f in saved.get("fades", []):
            k = np.array(f["keys"], float).reshape(-1, 5)
            if not len(k):
                continue
            lv = np.interp(grid, k[:, 0], k[:, 1], left=0.0, right=0.0)
            rgb = np.stack([np.interp(grid, k[:, 0], k[:, j]) for j in (2, 3, 4)])
            self.tc_base.append((f["ids"], lv, rgb))
        self.tc_wall = self._tc_wall_glow(saved) if saved.get("calm") and self.uplight_ids else None
        self.tc_strobes = sorted(saved.get("strobes", []), key=lambda s: s["t"])
        self.tc_solos = saved.get("solos", [])
        self.tc_darks = [(float(a), float(b)) for a, b in saved.get("darks", [])]
        self.tc_table = [(None, None, look[2]) for look in saved.get("table") or []] or CALM_MOODS
        m = saved.get("motion")
        self.tc_motion = {k: v if k == "step" else np.array(v, float) for k, v in m.items()} if m else None
        self.tc_duel = self._tc_duel(saved)
        self.tc_pauses = [(float(a), float(b)) for a, b in (self.a.pauses if self.a.pauses is not None else [])]
        self.tc_look_of = {}  # calm: per head, its mood over the song (its gobo), as (times, moods)
        head_j = {e["id"]: j for j, e in enumerate(self.heads)}
        for lk in saved.get("looks", []):
            k = np.array(lk["keys"], float).reshape(-1, 2)
            for eid in lk["ids"]:
                if eid in head_j and len(k):
                    self.tc_look_of[eid] = (head_j[eid], k[:, 0], k[:, 1].astype(int))
        self._tc_projection(saved, head_j)

    def _tc_row(self) -> list[str]:
        """The rig's main row, from one side of the stage to the other: the most moving heads of one model that hang
        together (no lamps: too slow for a rattle), else of one model anywhere, else the pars. Empty: fewer than four
        of any."""
        lamps, rows, models = self._tc_lamps(), {}, {}
        cells = [e["fixture"] for e in self.heads]
        for j, e in enumerate(self.heads):
            if e["id"] in lamps or cells.count(e["fixture"]) > 1:
                continue  # (a bar's cells are no heads of their own)
            _, y, z = self.head_pos[j]
            mine = [k for k in rows if k[0] == self.head_fx[j][0]["fixture"]]
            near = next((k for k in mine if abs(k[1] - y) < ROW_M and abs(k[2] - z) < ROW_M), None)
            rows.setdefault(near or (self.head_fx[j][0]["fixture"], y, z), []).append(e["id"])
            models.setdefault(self.head_fx[j][0]["fixture"], []).append(e["id"])
        row = max(rows.values(), key=len, default=[])
        if len(row) < 4:
            row = max(models.values(), key=len, default=[])
        if len(row) < 4:
            heads = {e["id"] for e in self.heads}
            row = [i for f in self.cine_sections for u in f["units"] for i in u if i not in heads and i not in lamps]
            row = [i for i in dict.fromkeys(row) if i not in set(self.cine_strobes)]
        x = {e["id"]: float(e.get("x", 0.0)) for e in self.rig["elements"]}
        return sorted(row, key=x.get) if len(row) >= 4 else []

    def _tc_duel(self, saved: dict) -> dict | None:
        """Where the row plays a rattle against itself its beams each go their own way: when, and each head's place."""
        spans: list[list[float]] = []
        for a, b in (saved.get("read") or {}).get("duels") or []:
            if spans and a - spans[-1][1] < DUEL_STAY_S:  # (back again in a moment: they stay)
                spans[-1][1] = float(b)
            else:
                spans.append([float(a), float(b)])
        row = self._tc_row() if spans else []
        return {"spans": spans, "at": {i: (k, 2 * k / (len(row) - 1) - 1) for k, i in enumerate(row)}} if row else None

    def _tc_lamps(self) -> set[str]:
        """The lights whose light is a lamp's: a mechanical dimmer or a filament, too slow for quick notes."""
        kinds = {}
        for f in self.rig["fixtures"]:
            try:
                kinds[f["id"]] = bool(fxlib.lamp(fxlib.get(f["fixture"])))
            except (KeyError, ValueError, FileNotFoundError):
                kinds[f.get("id")] = False
        return {e["id"] for e in self.rig["elements"] if kinds.get(e["fixture"])}

    def _tc_projection(self, saved: dict, head_j: dict[str, int]) -> None:
        """The featured heads' gobos, prisms and textures over the song (timecode/projection.py), each look set where
        the head is dark; and which of them mix with filters (their colours are opened)."""
        ids = [i for i in saved["roles"].get("featured", []) if i in head_j]
        mixing = set(mixing_fixtures(self.rig))
        self.tc_open = [i for i in ids if i in mixing]
        beam = lambda i: float(self.head_fx[head_j[i]][1].get("physical", {}).get("beam_deg") or 25.0)  # noqa: E731
        self.tc_projects = {i for i in ids if self.head_textures[head_j[i]] and beam(i) > choreo.NARROW_DEG}
        self.tc_beam_of: dict[str, tuple[int, list[float], list[tuple[int, projection.Look]]]] = {}
        if saved.get("calm") or not self.tc_projects:  # (calm: the mood says, see _cinematic_scene)
            return
        looks = projection.parts(saved["sections"], self._tc_bar())
        for eid in self.tc_projects:
            lit = self._tc_lit(eid)
            on = projection.in_the_dark([a for a, _, _ in looks], lit, GRID_HZ)
            if on:
                self.tc_beam_of[eid] = (head_j[eid], [t for t, _ in on], [looks[k][1:] for _, k in on])

    def _tc_lit(self, eid: str) -> np.ndarray:
        """Whether a light of the show that plays is lit, on the grid."""
        grid = self._grid()
        lit = np.zeros(len(grid), bool)
        for ids, lv, _ in self.tc_base:
            if eid in ids:
                lit |= lv > DARK
        for t0, lv, hold, rel, _, _ in self.cine_events.get(eid, (None, []))[1]:
            if lv > DARK:
                lit[(grid >= t0 - 1 / GRID_HZ) & (grid <= t0 + hold + rel)] = True
        for t in self.tc_dark:  # (moving to a landing's picture)
            lit[(grid >= t - DARK_MOVE_S) & (grid < t - 1 / GRID_HZ)] = False
        for a, b in self.tc_darks:
            lit[(grid >= a) & (grid < b)] = False
        for q in [*self.tc_strobes, *self.tc_solos]:
            if eid in q["ids"]:
                lit[(grid >= q["t"] - 1 / GRID_HZ) & (grid <= q["end"])] = True
        for w in self.tc_waves:
            lit[(grid >= w["t"] - 1 / GRID_HZ) & (grid <= w["end"])] = True
        return lit

    def _tc_project(self, t: float, out: dict) -> None:
        """What the featured heads have in their beam at t, and their colours opened."""
        wobbles = any(a <= t < b for a, b in wobbling.stretches(self.tc_wob))
        for eid, (j, times, looks) in self.tc_beam_of.items():
            s = out.get(eid)
            if s is None:
                continue
            n, look = looks[max(bisect.bisect_right(times, t) - 1, 0)]
            turns = self._gobo_turn(j, look.style)
            if not turns:
                continue
            s.fx, s.gobo, s.fx_speed = "gobo_rotate", turns[n % len(turns)] - 1, look.speed
            s.fx_reverse = float(self.heads[j].get("x", 0.5)) > 0.5  # (mirror images turn opposite ways)
            s.layer, s.layer_gobo = projection.layer_of(look, self.head_textures[j]), n
            s.layer_speed, s.zoom = look.layer_speed, 0.0 if wobbles else look.zoom
        for eid in self.tc_open:
            if (s := out.get(eid)) is not None:
                s.r, s.g, s.b = projection.lift(s.r, s.g, s.b)

    def _cinematic_scene(self, t: float):
        out = super()._cinematic_scene(t)
        if self.program != NAME or any(a <= t < b - 0.01 for a, b in self.tc_pauses):
            return out  # (the pause before a drop: the base is dark too)
        k = min(max(int(t * GRID_HZ), 0), len(self.tc_base[0][1]) - 1) if self.tc_base else 0
        moving = self._pre_move(t)
        heads = set(self.cine_heads)
        if any(a <= t < b for a, b in wobbling.stretches(self.tc_wob)):  # a wobble: tight beams
            for eid in heads:
                out[eid].zoom = 0.0
            s = next(s for s in reversed(self.tc_wob) if s["t"] <= t)
            for j, e in enumerate(self.heads):  # (dark until the light jumps back: its colour stays, no wheel turns)
                if e["id"] in out and s.get("how", {}).get(self._motor_owner(j), [""])[0] == "jump":
                    out[e["id"]].r, out[e["id"]].g, out[e["id"]].b = s["c"]
        for ids, lv, rgb in self.tc_base:
            v = float(lv[k])
            if v <= 0.005:
                continue
            for eid in ids:
                s = out.get(eid)
                if s is None or (moving and eid in heads):
                    continue
                if s.dimmer < v:  # the base glows under the hits
                    s.dimmer, s.r, s.g, s.b = v, float(rgb[0, k]), float(rgb[1, k]), float(rgb[2, k])
        for eid, (j, times, moods) in self.tc_look_of.items():  # calm: the mood's gobo, set in the dark, turning slowly
            s = out.get(eid)
            mood = int(moods[max(bisect.bisect_right(times, t) - 1, 0)])
            style = self.tc_table[mood % len(self.tc_table)][2]
            group = (self.gobo_groups[j].get(style) or []) if style else []
            if s is None:
                continue
            if eid in self.tc_projects:  # (a featured profile head: a texture over its gobo; a big moment's open
                # shaft through its prism, turning slowly)
                s.zoom = CALM_PROJECT_ZOOM
                if not group and "prism_spin" in self.head_textures[j]:
                    s.fx, s.fx_speed = "prism_spin", CALM_GOBO_SPEED
                elif group:
                    look = projection.QUIET[mood % len(projection.QUIET)]
                    s.layer, s.layer_gobo = projection.layer_of(look, self.head_textures[j]), mood
                    s.layer_speed = look.layer_speed
            if not group:
                continue
            favs = self.gobo_favs[j] if getattr(self, "gobo_favs", None) else []
            s.fx, s.gobo, s.fx_speed = "gobo_rotate", gobos.calm_pick(group, favs) - 1, CALM_GOBO_SPEED
            s.fx_reverse = float(self.heads[j].get("x", 0.5)) > 0.5  # (mirror images turn opposite ways)
        self._tc_effects(t, out)
        self._land_written(t, out)
        self._tc_wave(t, out, set(out) - set(self.uplight_ids or ()))
        self._tc_project(t, out)
        return out

    def _tc_effects(self, t: float, out: dict) -> None:
        """A read show's strobes, solos and blackouts, over its cues (timecode/hard.py)."""
        for q in self.tc_strobes:
            if q["t"] > t:
                break
            if t >= q["end"]:
                continue
            gate, hz = self._tc_blur(t, q["hz"], q.get("own")) if "hz" in q else self.grid_flash(t, q["div"])
            if hz <= 0:  # (strobe-free: the cues play on)
                continue
            for eid in q["ids"]:
                if (s := out.get(eid)) is not None:
                    s.dimmer, s.gate, s.strobe_hz = STRIKE, gate, hz
                    s.r, s.g, s.b = q["c"]
                    if eid in self.cine_strobes:
                        s.white = STRIKE
        for q in self.tc_solos:
            if q["t"] <= t < q["end"]:
                climbs = next((r["ids"] for r in self.tc_rises if r["t"] <= t < r["until"]), ())
                for eid, s in out.items():
                    if eid in climbs:
                        continue
                    s.dimmer = STRIKE if eid in q["ids"] else 0.0
                    s.white, s.gate, s.strobe_hz = 0.0, 1.0, 0.0
                    if eid in q["ids"]:
                        s.r, s.g, s.b = q["c"]
        if any(a <= t < b for a, b in self.tc_darks):
            for s in out.values():
                s.dimmer = s.white = s.strobe_hz = 0.0

    def _tc_blur(self, t: float, speeds: list, own=False) -> tuple[float, float]:
        """A strobe that gets faster (timecode/struck.py) at t: (gate, strobe_hz), as `grid_flash` gives them.
        `own`: a burst that starts with its own hit, so no flash is ahead of it by half a frame."""
        if self.strobe_cap <= 0:
            return 1.0, 0.0
        half = 0.0 if own else 0.5 / float(self.rig["artnet"].get("fps", 40))
        since, _ = struck.flashes(speeds, t + half, min(self.strobe_cap, strobe.DIMMER_MAX_HZ))
        top = struck.MAX_HZ if self.strobe_fast else self.strobe_cap
        return (1.0 if since < FLASH_ON_S else 0.0), struck.flashes(speeds, t, top)[1]

    def tc_write_read(self, key: str) -> dict:
        """Write the show from Astra's reading of the track (timecode/reading.py), on what we measured."""
        self._tc_say(1, "listening to every part's notes")
        sc = scorelib.build(self.a)
        self._tc_say(2, "casting the rig")
        fams = self._tc_beams(self.cine_sections)
        x_of = {e["id"]: float(e.get("x", 0.0)) for e in self.rig["elements"]}
        roles = choreo.roles(sc, fams, x_of, lead=set(getattr(self, "lead_ids", ())))
        self._tc_say(3, "putting GPT-6.3 Astra's score on the measured hits")
        end = float(self.a.duration)
        said = reading.carried_on(self.tc_reading, [(d.start, d.end, d.section) for d in self.plan])
        if self.tc_calm:
            read = reading.align(said, self.a)
            read["movements"] = read["movements"] or [
                {"t": 0.0, "end": end, "role": "theme", "colour": "night", "beams": "open", "pose": "open", "leads": [],
                 "tension": 0.5, "density": 0.5, "motion": 0.3, "heard": "", "why": ""}]  # fmt: skip
            read["phrases"] = read["phrases"] or [
                {"t": 0.0, "end": end, "of": 0, "heard": "", "leads": [], "energy": 0.5, "light": "hold",
                 "heads": "stay"}]  # fmt: skip
        else:
            pauses = [(float(a), float(b)) for a, b in (self.a.pauses if self.a.pauses is not None else [])]
            down = np.asarray(self.downbeat_times, float)
            low = np.logaddexp(*(np.asarray(self.a.bands_db[n], float) * np.log(10) / 10 for n in ("sub", "bass")))
            read = hard.align(said, np.asarray(self.beats, float), down, end, pauses, low * 10 / np.log(10),
                              float(self.a.fps))  # fmt: skip
        self._tc_say(4, "writing the cues")
        if self.tc_calm:
            dial = getattr(self, "tc_feel_dial", None)
            dial = pads.feel(self.a.path) if dial is None else dial
            level = CALM_DRIVE_LEVEL.get(getattr(self, "op_level", None) or 2, 0.0)
            pal = self.decision_at(0.0)[1]
            own = None
            if getattr(pal, "palette", "") in NAMED_PALETTES:  # (a named show keeps its own colours)
                cs = self._colours(pal)
                own = [tuple(map(float, cs[0])), tuple(map(float, cs[2 % len(cs)]))]
            push = float(np.clip((max(0.5, self.tc_feel) if dial is None else dial) + level, 0, 1))  # (none: as heard)
            show = scored.write(read, roles, fams, end, push, own, getattr(self.a, "hits", None))
        else:
            gap = self.tc_gap if self.tc_hz <= 0 or flashlimit.limit(self.rig["safety"]) else 0.0
            steps_, drums = self._tc_steps(), self._tc_drums()
            down_ = [float(t) for t in self.downbeat_times]
            bars = list(zip(down_, down_[1:]))
            melody = (None, [], None) if drums is not None else melodies.load(self.a.path, self.beats, bars, steps_)
            show = hard.Writer(read, roles, fams, self.cine_strobes, sc.lanes, self.beats, self.downbeat_times,
                               end, gap, steps_, self._tc_quiet, self._tc_grid(),
                               drums, *melody, drums_in=self._tc_drums_in(), feel=self.tc_dial,
                               row=self._tc_row()).write()  # fmt: skip
        parts = read["movements"] if self.tc_calm else read["blocks"]
        return {
            "version": tape.VERSION,
            "program": PROGRAM_VERSION,
            "key": key,
            "by": "astra",
            "track": str(self.a.path),
            "duration": end,
            "families": [{"name": f["name"], "units": f["units"], "kind": f["kind"]} for f in fams],
            "roles": {"wash": roles.wash, "beams": roles.beams, "groups": roles.groups, "featured": roles.featured},
            "score": sc.summary(),
            "sections": [{"start": m["t"], "end": m["end"], "name": m["role"], "kind": choreo.kind_of(m["role"])}
                         for m in parts],
            "bars": [],
            "cues": [],
            "moves": [{"t": 0.0, "pic": 0, "dark": True}],
            "pictures": [],
            "heads": [e["id"] for e in self.heads],
            "stats": {},
            "calm": self.tc_calm,
            "feel": self.tc_feel,
            "drive": 0.0,
            "expression": [],
            "read": read,
            **show,
        }  # fmt: skip

    def tc_write(self, key: str) -> dict:
        """Write the show: the score, the roles and each bar's layers (the choreography), then the cues."""
        self._tc_say(1, "listening to every part's notes")
        sc = scorelib.build(self.a)
        self._tc_say(2, "casting the rig")
        fams = self._tc_beams(self.cine_sections)
        x_of = {e["id"]: float(e.get("x", 0.0)) for e in self.rig["elements"]}
        roles = choreo.roles(sc, fams, x_of, lead=set(getattr(self, "lead_ids", ())))
        sections = [(d.start, d.end, d.section) for d in self.plan]
        edges = self._tc_edges()
        loud = np.maximum(self.a.bands_db["mid"], self.a.bands_db["bass"])
        self._tc_say(3, "planning bar by bar")
        energy, audible = choreo.bar_energy(loud, self.a.fps, edges, sc)
        bars = choreo.parts(sc, roles, sections, edges, energy, audible, calm=self.tc_calm, feel=self.tc_feel)
        self._tc_say(4, "writing the cues")
        self.tc_moods = self._tc_moods(bars, sections) if self.tc_calm else [(0.0, 0)]
        self.tc_lanes = {n: np.asarray(ln.t, float) for n, ln in sc.lanes.items()}
        self.tc_expr = self._tc_expression(sections)
        self.tc_cols = self._tc_palette(bars)
        stabs = [] if self.tc_calm else self._tc_stabs(loud)
        fades = self._tc_fades(roles, bars, stabs)
        cues, stats, swells = self._tc_cues(sc, roles, bars, stabs)
        if self.tc_calm:  # (calm: no quick swells on the melody, the slow waves carry it)
            swells = []
        hits = self._tc_stabs(loud) if self.tc_calm and self.tc_feel >= CALM_HIT_FEEL else []
        fades += swells + self._tc_waves(roles, bars, hits)
        if not self.tc_calm:  # (calm: the taps lead the takeovers, in _tc_waves)
            fades += self._tc_accents(roles, bars)
            self._tc_riffs(sc, sections, roles, cues, fades)
        moves = self._tc_moves(sc, sections, bars)
        keep = ("start", "end", "rank", "kind", "level", "levels", "base", "chase", "wave", "melody", "soft", "kick",
                "snare", "riser", "hit_start", "tutti")  # fmt: skip
        return {
            "version": tape.VERSION,
            "program": PROGRAM_VERSION,
            "key": key,
            "track": str(self.a.path),
            "duration": float(self.a.duration),
            "families": [{"name": f["name"], "units": f["units"], "kind": f["kind"]} for f in fams],
            "roles": {"wash": roles.wash, "beams": roles.beams, "groups": roles.groups, "featured": roles.featured},
            "score": sc.summary(),
            "sections": [{"start": a, "end": b, "name": n, "kind": choreo.kind_of(n)} for a, b, n in sections],
            "bars": [{k: _plain(getattr(p_, k)) for k in keep} for p_ in bars],
            "fades": fades,
            "cues": cues,
            "moves": moves,
            "pictures": [[list(map(float, d)) for d in pic] for pic in self.cine_pictures],
            "heads": [e["id"] for e in self.heads],
            "stats": stats,
            "calm": self.tc_calm,
            "feel": self.tc_feel,
            "drive": self.tc_drive,
            "moods": [[round(a, 4), m] for a, m in self.tc_moods],
            "looks": self.tc_looks if self.tc_calm else [],
            "expression": [
                {"start": round(e.start, 3), "end": round(e.end, 3), "says": e.describe(), "borrowed": e.borrowed}
                for e in self.tc_expr
                if e is not None
            ],
        }

    def _tc_wobble(self, show: dict) -> None:
        """Where the bass wobbles the heads play it (timecode/wobble.py): they tilt, lit, or the light jumps between
        them where they are too slow, in one colour, in place of their hits, chases and strobes there. The other lights
        play on. (Changes `show`.)"""
        ups = set(self.uplight_ids or ())
        heads = [e["id"] for e in self.heads if e["id"] not in ups]
        if not self.tc_wobbles or not heads:
            return
        self._tc_cast_wobble(set(heads))
        show["wobble"] = self.tc_wobbles
        wheels = set(wheel_fixtures(self.rig))
        spans = wobbling.stretches(self.tc_wobbles)
        seen: dict[tuple, dict[tuple, int]] = {}  # per stretch: the colours the heads had there
        # a head with a colour wheel is dark for a moment on either side: the wheel turns there, not in the wobble
        for mine, room in ((set(heads) - wheels, 0.0), (set(heads) & wheels, wobbling.WHEEL_S)):
            if not mine:
                continue
            cues = []
            for c in show["cues"]:
                t, end = c["t"], c["t"] + c["hold"] + c["rel"]
                hit = [i for i in c["ids"] if i in mine]
                span = next(((a, b) for a, b in spans if t < b + room and end > a - room), None) if hit else None
                if span is None:
                    cues.append(c)
                    continue
                if min(c["c"]) < 0.5:  # (not the white hits)
                    had = seen.setdefault(span, {})
                    had[tuple(c["c"])] = had.get(tuple(c["c"]), 0) + len(hit)
                if rest := [i for i in c["ids"] if i not in mine]:
                    cues.append({**c, "ids": rest})
                left = span[0] - room - t
                if left > 0.05:  # (still ringing as the wobble starts: only up to there)
                    hold = min(c["hold"], left)
                    rel = min(c["rel"], left - hold)
                    cues.append({**c, "ids": hit, "hold": round(hold, 4), "rel": round(rel, 4)})
            show["cues"] = cues
            # (the glow under the hits too: a head whose turn it isn't is dark)
            if "fades" not in show:
                continue
            fades = []
            for f in show["fades"]:
                hit = [i for i in f["ids"] if i in mine]
                if not hit:
                    fades.append(f)
                    continue
                if rest := [i for i in f["ids"] if i not in mine]:
                    fades.append({**f, "ids": rest})
                keys = f["keys"]
                for a, b in spans:
                    keys = _hush(keys, max(a - room, 0.06), b + room)
                fades.append({**f, "ids": hit, "keys": keys})
            show["fades"] = fades
        cues, mine = show["cues"], set(heads)
        for a, b in spans:
            cols = self._colours(self.decision_at(a + 0.05)[1])
            had = seen.get((a, b))
            colour = [round(float(x), 3) for x in (max(had, key=had.get) if had else cols[1 % len(cols)])]
            for s in self.tc_wobbles:
                if a - 1e-3 <= s["t"] < b:
                    s["c"] = colour
            for ids, t, end, rel in self._tc_wobble_light(heads, a, b):
                cues.append({"t": round(t, 4), "ids": ids, "lv": 1.0, "hold": round(end - t, 4), "rel": rel,
                             "c": colour, "lane": "wobble"})  # fmt: skip
        show["cues"] = sorted(cues, key=lambda c: c["t"])
        strobes = []
        for q in show.get("strobes", []):
            hit = [i for i in q["ids"] if i in mine]
            if not hit or not any(q["t"] < b and q["end"] > a for a, b in spans):
                strobes.append(q)
            elif rest := [i for i in q["ids"] if i not in mine]:
                strobes.append({**q, "ids": rest})
        if "strobes" in show:
            show["strobes"] = strobes

    def _tc_climbers(self) -> list[str]:
        """Some of the lights that can tilt, for the risers: every other one of a row (from the outside in, so the left
        mirrors the right), the biggest rows first; two or three are all of them, when other lights play on."""
        ups, rows = set(self.uplight_ids or ()), {}
        units: dict[str, list[int]] = {}
        for j, e in enumerate(self.heads):
            if e["id"] not in ups:
                units.setdefault(self._motor_owner(j), []).append(j)  # (the cells of a bar move as one)
        for js in units.values():
            y, z = (float(np.mean([self.head_pos[j][k] for j in js])) for k in (1, 2))
            model = self.head_fx[js[0]][0]["fixture"]
            near = next((k for k in rows if k[0] == model and abs(k[1] - y) < ROW_M and abs(k[2] - z) < ROW_M), None)
            rows.setdefault(near or (model, y, z), []).append(js)
        x = lambda js: float(np.mean([self.head_pos[j][0] for j in js]))  # noqa: E731
        order = [sorted(r, key=x) for r in sorted(rows.values(), key=lambda r: (-len(r), sum(map(len, r))))]
        out: list[int] = []
        got = 0
        for row in order:
            if got and got >= RISER_SHARE * len(units):
                break
            n = len(row)
            some = [js for k, js in enumerate(row) if min(k, n - 1 - k) % 2 == 0] if n > 3 else row
            out += [j for js in some for j in js]
            got += len(some)
        ids = [self.heads[j]["id"] for j in out]
        others = {i for f in self.cine_sections for u in f["units"] for i in u} - set(ids)
        if not others:  # (nothing else would play)
            ids = [i for js in order[0][::2] for i in (self.heads[j]["id"] for j in js)] if len(units) > 1 else []
        return ids

    def _tc_risers(self, show: dict) -> None:
        """Where a riser climbs, some of the moving lights climb with it, lit and growing, in place of what else they
        would play there (`_tc_pose` moves them). The others play on. (Changes `show`.)"""
        show["risers"] = []
        blocks = (show.get("read") or {}).get("blocks")
        if show.get("calm") or not blocks:
            return
        # (the wobbles and the hits that are played one by one have the heads: a riser takes over after them)
        taken = wobbling.stretches(show.get("wobble", []) + show.get("snaps", []))
        taken += struck.spans(show["struck"]) if show.get("struck") else []
        found = risers.place(risers.load(self.a.path), blocks, self.beats, taken, self._tc_quiet)
        ids = self._tc_climbers() if found else []
        if not ids:
            return
        mine = set(ids)
        spans = [(r["t"], r["until"]) for r in found]
        show["cues"] = _clear_of(show["cues"], mine, spans)
        fades = []
        for f in show["fades"]:
            hit = [i for i in f["ids"] if i in mine]
            if rest := [i for i in f["ids"] if i not in mine]:
                fades.append({**f, "ids": rest})
            if hit:
                keys = f["keys"]
                for a, b in spans:
                    keys = _hush(keys, max(a, 0.06), b)
                fades.append({**f, "ids": hit, "keys": keys})
        for r in found:
            a, end, until = r["t"], r["end"], r["until"]
            c = [round(float(x), 3) for x in reading.CLUB_COLOURS[r["accent"]]]
            out = until + 0.02 if until > end else end + RISER_OUT_S  # (a drop takes over at once)
            fades.append({"ids": ids, "keys": [[a, 0.0, *c], [a + 0.3, RISER_LV, *c], [end, 1.0, *c],
                                               [max(until, end + 0.01), 1.0, *c], [out + 0.01, 0.0, *c]]})  # fmt: skip
        show["fades"] = fades
        strobes = []
        for q in show.get("strobes", []):
            if any(q["t"] < b and q["end"] > a for a, b in spans):
                q = {**q, "ids": [i for i in q["ids"] if i not in mine]}
            strobes += [q] if q["ids"] else []
        show["strobes"] = strobes
        show["risers"] = [{**r, "ids": ids} for r in found]

    def _tc_spots(self) -> dict[str, tuple[float, float, float]]:
        """The lights a wave runs through, with where they hang: all but the lasers and the blinders."""
        ids = {i for f in self.cine_sections for u in f["units"] for i in u}
        ids |= {*(self.uplight_ids or ()), *self.cine_strobes}
        fixtures = {f["id"]: f for f in self.rig["fixtures"]}
        return {e["id"]: geometry.position(self.rig, e, fixtures[e["fixture"]])
                for e in self.rig["elements"] if e["id"] in ids}  # fmt: skip

    def _tc_rig_waves(self, show: dict) -> list[dict]:
        """Where one wave runs through the whole rig (timecode/rigwave.py), clear of what is written for a moment of
        its own, each with its colours."""
        spots = self._tc_spots()
        if len(spots) < 2:
            return []
        edges, bar = self._tc_edges(), self._tc_bar()
        taken = [(float(a), float(b)) for a, b in (self.a.pauses if self.a.pauses is not None else [])]
        taken += [(float(a), float(b)) for a, b in show.get("darks", [])]
        taken += [(q["t"], q["end"]) for q in show.get("solos", [])]
        if show.get("calm"):  # (the lights and the heads' gobos change in the dark there)
            room = self._calm_down(show)
            changes = [float(a) for a, _ in show.get("moods", [])[1:]]
            changes += [float(k[0]) for lk in show.get("looks", []) for k in lk["keys"][1:]]
            taken += [(t - room, t + room) for t in changes]
            loud = np.maximum(self.a.bands_db["mid"], self.a.bands_db["bass"])
            fps = self.a.fps
            how = lambda a, b: float(np.mean(loud[int(a * fps) : max(int(b * fps), int(a * fps) + 1)]))  # noqa: E731
            return rigwave.plan_calm(show["sections"], edges, taken, how, rigwave.high(spots))
        taken += [(b["start"], b["end"]) for b in show.get("bars", []) if b["riser"] or b["hit_start"]]
        slow = [(s["start"], s["end"]) for s in show["sections"] if s["kind"] in rigwave.SLOW]
        taken += [(b["start"], b["end"]) for b in show.get("bars", [])  # (a quiet verse isn't swept at full power)
                  if b["rank"] < WAVE_FROM and not any(x - 0.1 <= b["start"] < y - 0.1 for x, y in slow)]  # fmt: skip
        taken += [(m["t"] - DARK_MOVE_S, m["t"] + 0.01) for m in show["moves"] if m.get("dark") and m["t"] > bar]
        taken += wobbling.stretches(show.get("wobble", []) + show.get("snaps", []))
        taken += struck.spans(show["struck"]) if show.get("struck") else []
        taken += [(c["t"], c["t"] + c["hold"] + c["rel"]) for c in show["cues"] if c["lane"] == "steps"]
        taken += [(r["t"], r["until"]) for r in show.get("risers", [])]
        sections = [(s["start"], s["end"], ASTRA_KINDS.get(s["name"], s["kind"])) for s in show["sections"]]
        waves = rigwave.plan(sections, edges, taken, float(show.get("feel", 1.0)), rigwave.high(spots))
        opened = float((show.get("read") or {}).get("opening") or 0.0)
        waves = [w for w in waves if w["t"] >= opened - 0.05]  # (a song that opens without a beat opens calm)
        blocks = (show.get("read") or {}).get("blocks") or []
        wheels = wheel_fixtures(self.rig)
        for w in waves:
            block = next((b for b in reversed(blocks) if b["t"] <= w["t"] + 0.05), None)
            w["lamps"] = block is None or block["strobes"] != "off"  # (what Astra holds back isn't given away)
            w["over"] = bool(block and block["role"] == "drop" and hard.held_back(show["read"], w["t"] + 0.05))
            if block is not None:  # (Astra's colours there)
                a, b = (reading.CLUB_COLOURS[block[k]] for k in ("colour", "accent"))
                cols = [a, tuple((x + y) / 2 for x, y in zip(a, b)), b]
            else:
                cols = self._colours(self.decision_at(w["t"] + 0.05)[1])
            w["colours"] = [[round(float(x), 3) for x in c] for c in rigwave.spectrum(cols)]
            # (a colour wheel has no colours in between, and is dark while it turns: those heads play the colour they
            # have right after the wave, so their wheels turn ahead of the first crest and not under the last one)
            after = (c["c"] for c in show["cues"] if w["end"] - 0.05 <= c["t"] < w["end"] + WAVE_WHEEL_BARS * bar
                     and min(c["c"]) < 0.5 and any(i in wheels for i in c["ids"]))  # fmt: skip
            w["wheel"] = list(next(after, w["colours"][1]))
        return waves

    def _calm_down(self, show: dict) -> float:
        """How long calm music's lights take to breathe out at this show's feel, in seconds."""
        f = float(show.get("feel", 0.0))
        return CALM_DOWN_S + (CALM_EPIC["down"] - CALM_DOWN_S) * f

    def _tc_wave(self, t: float, out: dict, ids: set[str]) -> None:
        """The wave that runs through the rig at t, over whatever these lights play: its crest wipes that away."""
        w = rigwave.now(self.tc_waves, t)
        if w is None:
            return
        place = self.tc_places[w["way"]]
        if w.get("calm"):  # a swell in the light that is there, in its own colour
            walls = set(self.uplight_ids or ())
            for eid in (ids & place.keys()) - walls:  # (those breathe slower, a glow under the heads: _tc_wall_glow)
                s = out[eid]
                if s.dimmer <= DARK or eid in self.cine_strobes:
                    continue
                dip, up = rigwave.swell(w, t, place[eid])
                s.dimmer = s.dimmer * (1 - dip) * (1 - up) + up * min(1.0, 2.0 * s.dimmer)
            return
        heads, strobes, wheels = set(self.cine_heads), set(self.cine_strobes), self.wheel_heads
        first = w["at"][1] if len(w["at"]) > 1 else w["end"]
        fps = float(self.rig["artnet"].get("fps", 40))
        for eid in ids & place.keys():
            s, at = out[eid], place[eid]
            if (t - w["t"]) / (first - w["t"]) < at - rigwave.FRONT:  # (not there yet: the show plays on)
                continue
            d = float(rigwave.behind(w, t, at))
            own = s.dimmer * s.gate
            s.gate, s.strobe_hz, s.white = 1.0, 0.0, 0.0
            if eid in strobes:  # one flash as it passes
                ends = [*w["at"][1:], w["end"]]
                flash = any(0 <= t - (a + at * (b - a)) < max(FLASH_ON_S, 1 / fps) for a, b in zip(w["at"], ends))
                s.dimmer = s.white = STRIKE if flash and w["lamps"] and self.tc_hz > 0 else 0.0
                s.r, s.g, s.b = WHITE
                continue
            v = rigwave.level(w, t, at)
            if w.get("over") and eid in heads:  # (a drop with nothing but its kick: the wave runs over it)
                v = max(v, own)
            s.dimmer = v if eid in heads else max(v, rigwave.FLOOR)
            s.r, s.g, s.b = w["wheel"] if eid in wheels else rigwave.colour(max(d, 0.0), w["colours"])

    def _tc_cast_wobble(self, heads: set[str]) -> None:
        """Which head plays the wobbles how: by its motor and its light (`wobbling.cast`)."""
        motors: dict[str, list[int]] = {}
        for j, e in enumerate(self.heads):
            if e["id"] in heads:  # (the cells of one bar share its motor: the bar's middle says what they all play)
                motors.setdefault(self._motor_owner(j), []).append(j)
        flashes = self.tc_hz > 0  # (a strobe-free set: no light goes on and off, they tilt in turn)
        wobbling.cast(
            self.tc_wobbles,
            [
                (
                    owner,
                    float(np.mean([float(self.heads[j].get("x", 0.5)) for j in js])),
                    self.head_fx[js[0]][1].get("motion", DEFAULT_MOTION),
                    not flashes or bool(fxlib.lamp(self.head_fx[js[0]][1])),
                )
                for owner, js in motors.items()
            ],
            1.0 / (flashlimit.limit(self.rig["safety"]) or min(self.tc_hz, strobe.DIMMER_MAX_HZ)) if flashes else 0.0,
        )

    def _tc_wobble_light(self, heads: list[str], a: float, b: float) -> list[tuple[list[str], float, float, float]]:
        """The heads' light over a stretch of wobbles: (who, from, to, release), each lit on without a gap while its
        next light follows at once."""
        owner = {e["id"]: self._motor_owner(j) for j, e in enumerate(self.heads)}
        spans: dict[str, list[list[float]]] = {}
        for s in self.tc_wobbles:
            if not a - 1e-3 <= s["t"] < b:
                continue
            lit = [(t, end, set(who)) for t, end, who in s["lit"]]
            lit.append((s["t"], s["end"], {o for o, h in s["how"].items() if h[0] != "jump"}))
            for t, end, who in sorted(lit, key=lambda q: q[0]):
                for i in heads:
                    if owner[i] in who:
                        mine = spans.setdefault(i, [])
                        if mine and t - mine[-1][1] < 1e-3:
                            mine[-1][1] = end
                        else:
                            mine.append([t, end])
        same: dict[tuple[float, float], list[str]] = {}
        for i, on in spans.items():
            for t, end in on:
                same.setdefault((t, end), []).append(i)
        return [(ids, t, end, 0.15 if end >= b - 1e-3 else wobbling.JUMP_REL_S) for (t, end), ids in same.items()]

    def _tc_find_struck(self) -> dict | None:
        """The hits off the beat grid this track has (timecode/struck.py): a speed-up in any music with a groove, a
        chopped synth in club music only (a guitar picking triplets is no stutter)."""
        if self.tc_dial < hard.TAME_QUIET:
            return None  # (the dial says calm: no strobing blur)
        chops = choplib.chops(self.a) if self._tc_groove_feel() >= 1.0 else []
        return struck.found(speeduplib.speedups(self.a), chops, wobbling.stretches(self.tc_wobbles))

    def _tc_strike(self, show: dict) -> None:
        """The hits off the beat grid, one by one, in place of everything else there (timecode/struck.py). The wall
        uplighters play on. (Changes `show`.)"""
        if not self.tc_struck:
            return
        ups = set(self.uplight_ids or ())
        beams = [[i for i in g if i not in ups] for g in show["roles"]["groups"]]
        beams = [g for g in beams if g]
        lit = {i for g in beams for i in g}
        members = [[i for u in f["units"] for i in u] for f in show["families"]]
        wash = [i for f in members for i in f if i not in lit and i not in ups]
        mine, wheels = lit | set(wash), set(wheel_fixtures(self.rig))
        if not mine:
            return
        spans = struck.spans(self.tc_struck)
        for who, room in ((mine - wheels, 0.0), (mine & wheels, wobbling.WHEEL_S)):
            if not who:
                continue
            show["cues"] = _clear_of(show["cues"], who, [(a - room, b) for a, b in spans])
            fades = []
            for f in show.get("fades", []):
                hit = [i for i in f["ids"] if i in who]
                if rest := [i for i in f["ids"] if i not in who]:
                    fades.append({**f, "ids": rest})
                if hit:
                    keys = f["keys"]
                    for a, b in spans:
                        keys = _hush(keys, max(a - room, 0.06), b)
                    fades.append({**f, "ids": hit, "keys": keys})
            show["fades"] = fades

        def cut(items):  # (Astra's strobes, solos and blackouts give way too)
            out = []
            for q in items:
                parts = [(q["t"], q["end"]) if isinstance(q, dict) else tuple(q)]
                for s, e in spans:
                    parts = [p for a, b in parts for p in ((a, min(b, s)), (max(a, e), b)) if p[1] - p[0] > 0.05]
                out += [{**q, "t": a, "end": b} if isinstance(q, dict) else [a, b] for a, b in parts]
            return out

        for lane in ("strobes", "solos", "darks"):
            if lane in show:
                show[lane] = cut(show[lane])
        gap = self.tc_gap if self.tc_hz <= 0 or flashlimit.limit(self.rig["safety"]) else 0.0
        colours = {}
        for a, b in spans:  # (one colour for the heads all along: no wheel turns)
            cols = self._colours(self.decision_at(a + 0.05)[1])
            colours[a, b] = [[round(float(x), 3) for x in cols[k % len(cols)]] for k in (1, 0)]
        intro = next((d.end for d in self.plan if d.section == "intro" and d.start < 1.0), 0.0)
        last: dict[str, float] = {}
        for q in struck.hits(self.tc_struck, beams, wash, intro):
            pair = next(c for (a, b), c in colours.items() if a <= q["t"] <= b)
            for ids, c in ((q["heads"], pair[0]), (q["wash"], pair[1])):
                free = [i for i in ids if q["t"] - last.get(i, -9.0) >= gap - 1e-6]
                if free:
                    last.update(dict.fromkeys(free, q["t"]))
                    show["cues"].append({"t": round(q["t"], 4), "ids": free, "lv": 1.0, "hold": round(q["hold"], 4),
                                         "rel": round(q["rel"], 4), "c": c, "lane": "struck"})  # fmt: skip
        show["cues"].sort(key=lambda c: c["t"])
        lamps = [i for i in self.cine_strobes if i not in ups]
        for q in struck.blurs(self.tc_struck):
            pair = next(c for (a, b), c in colours.items() if a <= q["t"] <= b)
            for ids, c in ((sorted(lit), pair[0]), (sorted(set(wash) - set(lamps)), pair[1]), (lamps, list(WHITE))):
                if ids:
                    show.setdefault("strobes", []).append({**q, "ids": ids, "c": c, "div": 4})
        show["snaps"] = struck.moves(self.tc_struck, self.downbeat_times)
        show["struck"] = self.tc_struck

    def _tc_wobble_dirs(self, ts: np.ndarray, j: int, out: np.ndarray) -> np.ndarray:
        """Head j's directions with its wobbles in them: turned to their place in time for the first wub, up and down
        with the wubs (or standing high or low, for the light to jump to: `wobbling.cast`), and back into the show's
        picture. `out`: where the show has it otherwise."""
        segments = self.tc_wob
        if not segments or self.heads[j]["id"] in (self.uplight_ids or ()):
            return out
        xs = [float(e.get("x", 0.5)) for e in self.heads]
        # (the cells of one bar share its motor: the bar's middle says what they all play)
        owners = [self._motor_owner(k) for k in range(len(xs))]
        middle = {o: float(np.mean([x for x, q in zip(xs, owners) if q == o])) for o in set(owners)}
        places = wobbling.places([middle[o] for o in owners])
        side, outward, ring = places[j]
        rings = 1 + max(p[2] for p in places)
        motion = self.head_fx[j][1].get("motion", DEFAULT_MOTION)
        vmax, acc = wobbling.motor(motion, self._tc_is_bar(j))
        out = out.copy()
        ends: dict[tuple, np.ndarray] = {}
        for n, s in enumerate(segments):
            how, az, level = s.get("how", {}).get(owners[j]) or (
                "snap",
                *wobbling.part(s["move"], side, outward, ring, rings),
            )  # (struck.py's snaps are cast by nobody)
            if how == "jump":  # in its place, rising a little all the while
                k = np.linspace(0.0, 1.0, 1 + max(int((s["end"] - s["t"]) * MOTION_FPS), 1))
                rise = level * (1 - wobbling.JUMP_DRIFT) + wobbling.JUMP_DRIFT * k
                goals = list(zip(s["t"] + k * (s["end"] - s["t"]), 2 * rise - 1))
                deg = wobbling.JUMP_DEG
            else:
                at = wobbling.in_turn(s["at"], int(level)) if how == "turns" else s["at"]
                snap = 1.0 if self._tc_is_bar(j) else wobbling.SNAP
                goals, deg = wobbling.keys(at, int(level), vmax, acc, snap)
            deg = round(deg)
            if (az, deg) not in ends:
                ends[az, deg] = self._tc_wobble_ends(j, az, deg)
            poses = ends[az, deg]  # (down, up)
            waits = n > 0 and s["t"] - segments[n - 1]["at"][-1] < wobbling.REST_S
            top = np.array([(g[1] + 1) / 2 for g in goals])  # (0 the bottom of the swing, 1 its top)
            spots = _turn(np.repeat(poses[:1], len(top), 0), poses[1], top, ease=False)
            if how == "jump":  # it stands there, lit: where the room and the zones let it
                spots = self._tc_safe(spots, j)
                if np.einsum("ij,ij->i", spots[1:], spots[:-1]).min() < np.cos(np.radians(1.0)):
                    spots = np.repeat(spots[:1], len(spots), 0)  # (the rise would jump round a zone)
            first, last = spots[0], spots[-1]
            if waits:  # on from the wobble before: the pan turns between the two
                before = segments[n - 1]
                leaves = before["at"][-1] + 0.05
                if before.get("how", {}).get(owners[j], [""])[0] == "jump":  # (as its light there goes out)
                    lit = [b for _, b, who in before["lit"] if owners[j] in who]
                    leaves = min(max(lit, default=before["t"]) + wobbling.JUMP_REL_S, s["t"])
                out[(ts >= leaves) & (ts < s["t"])] = first
            else:  # turn in from the picture
                turn = _apart(out[min(int(np.searchsorted(ts, s["t"])), len(ts) - 1)], first)
                a = s["t"] - float(np.clip(turn / (wobbling.LEAD_PACE * motion["pan_speed_dps"]), *wobbling.LEAD_IN_S))
                sel = (ts >= a) & (ts < s["t"])
                w = np.clip((ts[sel] - a) / (0.7 * (s["t"] - a)), 0.0, 1.0)
                out[sel] = first if turn > wobbling.ABOUT_DEG else self._tc_clear(_turn(out[sel], first, w), j)
            t = np.array([g[0] for g in goals])
            sel = (ts >= s["t"]) & (ts < s["end"])
            out[sel] = spots[np.maximum(np.searchsorted(t, ts[sel], side="right") - 1, 0)]
            sel = (ts >= s["end"]) & (ts < s["end"] + wobbling.LEAD_OUT_S)
            if sel.any() and _apart(out[sel][-1], last) <= wobbling.ABOUT_DEG:  # …and back into it
                w = 1.0 - (ts[sel] - s["end"]) / wobbling.LEAD_OUT_S
                out[sel] = self._tc_clear(_turn(out[sel], last, w), j)
        return out

    def _tc_is_bar(self, j: int) -> bool:
        """Head j rides on a moving bar (tilt only)."""
        return geometry._ranges(*self.head_fx[j])[0] == 0

    def _motor_push(self, ts: np.ndarray) -> tuple[np.ndarray, np.ndarray] | None:
        """For the predicted path (motion.py): while the heads wobble their tilt goes flat out: (times, heads). The bars
        too, in a swing sized by their own careful figures: they are there a little early rather than trailing."""
        if self.program != NAME or not self.tc_wob:
            return None
        on = np.zeros(len(ts), bool)
        for a, b in wobbling.stretches(self.tc_wob):
            on |= (ts >= a - 0.1) & (ts < b)
        return on, np.ones(len(self.heads), bool)

    def _tc_wobble_ends(self, j: int, az: float, deg: float) -> np.ndarray:
        """Head j's lowest and highest direction for a wobble of `deg` at azimuth `az`: around the height where the room
        leaves the swing as it is, or as much of it as anywhere, straight up and down."""
        low = geometry.over_ground(self.head_pos[j], self.stage) < LOW_HEAD_M
        best, most = None, -1e9
        for n, centre in enumerate(wobbling.LOW_CENTRES if low else wobbling.CENTRES):
            want = self._direction_v(np.array([az, az]), np.array([centre - deg / 2, centre + deg / 2]))
            got = self._tc_safe(want, j)
            el = np.degrees(np.arcsin(np.clip(got[:, 2], -1, 1)))
            pan = np.degrees(np.arctan2(got[:, 0], got[:, 1]))
            aside = np.abs((pan - az + 180) % 360 - 180)
            turn = abs((pan[1] - pan[0] + 180) % 360 - 180)
            score = min(el[1] - el[0], deg) - 2.0 * turn - 0.3 * float(aside.max()) - 0.2 * n
            if score > most:
                best, most = got, score
        return best

    def _tc_safe(self, out: np.ndarray, j: int) -> np.ndarray:
        """The room's and the zones' limits for head j's beams."""
        if self.zones.heads:
            out = self.zones.filter(self.head_pos[j], out)
        return self._room_safe_v(out, j)

    def _tc_clear(self, out: np.ndarray, j: int) -> np.ndarray:
        """Only what a beam may never cross, for a turn between two directions that are safe themselves."""
        if self.zones.heads:
            out = self.zones.filter(self.head_pos[j], out)
        return out

    @property
    def tc_read(self) -> dict | None:
        """The reading the show that plays was written from (timecode/reading.py); None: Amadeus' own, or no show."""
        return (getattr(self, "tc_tape", None) or {}).get("read") if self.program == NAME else None

    def _tc_grid(self) -> bool:
        """Is this a style with a kick on every beat of its drops? (By the song's genre: a show piece has no style.)"""
        style = style_for(self.a.genre, getattr(self.a, "genre_facts", None))
        return bool(style and style.kick_grid)

    def _tc_quiet(self, a: float, b: float) -> bool:
        """Does the music drop out between two times (against the bars around them)?"""
        db, fps = np.asarray(self.a.rms_db, float), float(self.a.fps)
        if not len(db):
            return False
        at = lambda x, y: db[max(int(x * fps), 0) : max(int(y * fps), int(x * fps) + 1, 1)]  # noqa: E731
        edge = min(0.03, (b - a) / 4)  # (the last kick still rings, the next one is coming)
        inside, around = at(a + edge, b - edge), at(a - QUIET_NEAR_S, b + QUIET_NEAR_S)
        return bool(len(inside) and len(around) and np.median(inside) < np.percentile(around, 70) - QUIET_DB)

    def _tc_drums(self):
        """The drums, in a song that is about them (timecode/groove.py): hip-hop, reggaeton."""
        down = [float(t) for t in self.downbeat_times]
        got = grooves.load(self.a.path, list(zip(down, [*down[1:], float(self.a.duration)])))
        return got if grooves.leads(got, getattr(self.a, "genre", "")) else None

    @property
    def tc_dial(self) -> float:
        """The song's Feel dial as the user set it; Auto: 1, the show as it is written."""
        dial = getattr(self, "tc_feel_dial", None)
        if dial is None and self.a.path:
            dial = pads.feel(self.a.path)
        return 1.0 if dial is None else float(np.clip(dial, 0.0, 1.0))

    def _tc_drums_in(self) -> float:
        """When the drums start to play, from the separated drums: 0 from the start, or where that isn't known."""
        from amadeus.audio import stems

        try:
            y = stems.cached_part(self.a.path, "drums") if self.a.path else None
        except (OSError, ValueError):
            y = None
        return grooves.starts(y, stems.STEM_SR) if y is not None else 0.0

    def _tc_steps(self):
        """Every step of the synths, as measured on the whole recording (timecode/steps.py)."""
        return steplib.load(self.a.path, 0.0, float(self.a.duration), self.beats)

    def _tc_riffs(self, sc, sections, roles, cues: list[dict], fades: list[dict]) -> None:
        """A drop that is a programmed riff with stutters: its bars play the notes themselves, in place of the
        kick, snare and chase patterns there (changes `cues` and `fades`)."""
        down = np.asarray(self.downbeat_times, float)
        runs: list[list[float]] = []
        for a, b, name in sections:
            if name == "drop":
                if runs and a - runs[-1][1] < 0.05:
                    runs[-1][1] = b
                else:
                    runs.append([a, b])
        steps = self._tc_steps() if runs else None
        groups = roles.groups
        if steps is None or not groups:
            return
        fams = self.cine_sections
        heads = {i for g in groups for i in g}
        wash = [i for f in roles.wash for u in fams[f]["units"] for i in u if i not in heads]
        beat = float(np.median(np.diff(self.beats)))
        steps = steps.with_kicks(sc.lanes["kick"].t, beat) if "kick" in sc.lanes else steps
        gap = self.tc_gap if self.tc_hz <= 0 or flashlimit.limit(self.rig["safety"]) else 0.0
        for a, b in runs:
            early = RIFF_EARLY_BARS * self._tc_bar()  # (our section can start a bar after the riff does)
            ds = [float(d) for d in down if a - early - 0.05 <= d < b - 0.3]
            stretches: list[list[float]] = []
            steps, got = steplib.riffs(steps, list(zip(ds, [*ds[1:], b])))
            for x, y in got:
                if stretches and x - stretches[-1][1] < 0.05:
                    stretches[-1][1] = y
                else:
                    stretches.append([x, y])
            for x, y in stretches:
                cues[:] = [c for c in cues if not x - 0.03 <= c["t"] < y - 0.03]
                for c in cues:  # (what still rings from before is gone when the riff starts)
                    if c["t"] < x < c["t"] + c["hold"] + c["rel"] + 0.03:
                        c["hold"] = round(min(c["hold"], max(x - c["t"] - 0.06, 0.03)), 4)
                        c["rel"] = round(max(min(c["rel"], x - c["t"] - c["hold"] - 0.03), 0.0), 4)
                cols = self._colours(self.decision_at(x + 0.1)[1])
                lit, base = (tuple(map(float, cols[k % len(cols)])) for k in (1, 0))
                last: dict[str, float] = {}
                hits = steplib.play(steps, x, y, groups, beat)
                if hits and hits[0]["t"] - x > 0.5 * beat:  # (a drop lands on its one, also with a bare sub bass)
                    ring = hits[0]["t"] - x - 0.06
                    who = [i for g in groups for i in g]
                    hits.insert(0, {"t": x, "who": who, "hold": 0.6 * ring, "rel": 0.4 * ring, "what": "boom"})
                for q in hits:
                    loud = q["what"] != "step"
                    for ids, c, lane in (
                        (q["who"], lit, "steps"),
                        (wash if loud else [], base, "steps"),
                        (self.cine_strobes if loud and self.tc_hz > 0 else [], WHITE, "impact"),
                    ):
                        free = [i for i in ids if q["t"] - last.get(i, -9.0) >= gap - 1e-6]
                        if not free:
                            continue
                        last.update(dict.fromkeys(free, q["t"]))
                        cue = {"t": round(q["t"], 4), "ids": free, "lv": 1.0, "hold": round(q["hold"], 4)}
                        cues.append({**cue, "rel": round(q["rel"], 4), "c": [round(v, 3) for v in c], "lane": lane})
                for f in fades:
                    f["keys"] = _hush(f["keys"], x, y)
        cues.sort(key=lambda c: c["t"])

    def _tc_palette(self, bars) -> dict[float, list[tuple]]:
        """Each bar's colours (by its start), as the plan's palette has them; calm music fades from one palette to
        the next over CALM_COLOUR_BARS bars."""
        out: dict[float, list[tuple]] = {}
        cur = None
        for p in bars:
            pal = self.decision_at(p.start + 1e-3)[1]
            if self.tc_calm and getattr(pal, "palette", "") not in NAMED_PALETTES:  # (calm: the section's mood)
                want = [tuple(map(float, c)) for c in CALM_MOODS[self._tc_mood_at(p.start + 1e-3)][:2]]
            elif self.tc_calm:  # (calm in a named show: its colours, the base and the accent)
                cs = self._colours(pal)
                want = [tuple(float(x) for x in c) for c in (cs[0], cs[2 % len(cs)])]
            else:
                want = [tuple(float(x) for x in c) for c in self._colours(self.decision_at(p.start + 1e-3)[1])]
            if self.tc_calm and cur is not None:
                step = 1.0 / CALM_COLOUR_BARS
                n = max(len(want), len(cur))
                cur = [
                    tuple(
                        c + float(np.clip(w - c, -step, step)) for c, w in zip(cur[q % len(cur)], want[q % len(want)])
                    )
                    for q in range(n)
                ]
            else:
                cur = want
            out[round(p.start, 4)] = cur
        return out

    def _tc_cols(self, p) -> list[tuple]:
        cols = getattr(self, "tc_cols", {}).get(round(p.start, 4))
        return cols if cols else self._colours(self.decision_at(p.start + 1e-3)[1])

    @property
    def tc_feel(self) -> float:
        """How the show plays, 0 tranquil … 1 epic: the song's own dial when the user set one, else heard. Calm
        music: a song that stays near its loud parts with a lot of low hits drives (an energetic film score). Music
        with a groove: a club track is epic; anything else by its tempo (a ballad tranquil, a stomper epic)."""
        dial = getattr(self, "tc_feel_dial", None)
        if dial is None and self.a.path:
            dial = pads.feel(self.a.path)  # (the song's own dial, set in the app)
        if dial is not None:
            return float(np.clip(dial, 0.0, 1.0))
        if not self.tc_calm:
            return self._tc_groove_feel()
        b = self.a.bands_db
        loud = np.maximum(b["mid"], b["bass"])
        gap = float(np.percentile(loud, 90) - np.percentile(loud, 50))
        on = getattr(self.a, "onsets", None) or {}
        kicks = len(on["kick"][0]) / max(float(self.a.duration), 1.0) if "kick" in on else 0.0
        a = (FEEL_GAP_DB[0] - gap) / (FEEL_GAP_DB[0] - FEEL_GAP_DB[1])
        k = (kicks - FEEL_KICKS[0]) / (FEEL_KICKS[1] - FEEL_KICKS[0])
        return round(float(np.clip((np.clip(a, 0, 1) + np.clip(k, 0, 1)) / 2, 0.0, 1.0)), 2)

    def _tc_groove_feel(self) -> float:
        """Music with a groove, heard: a club track (its genre says so, or the audio: produced copies, synth-led)
        plays epic, as written for the club; a song, or anything it can't tell, by its tempo."""
        a = self.a
        facts = getattr(a, "form_facts", None) or {}
        club = (
            getattr(a, "genre", "") in formlib.CLUB_GENRES
            or facts.get("copies", 1.0) <= formlib.COPIES
            or facts.get("synth_led", 0.0) >= formlib.SYNTH_LED
        )
        if club:
            return 1.0
        x = (float(a.bpm) - GROOVE_FEEL_BPM[0]) / (GROOVE_FEEL_BPM[1] - GROOVE_FEEL_BPM[0])
        f = GROOVE_FEEL[0] + (GROOVE_FEEL[1] - GROOVE_FEEL[0]) * float(np.clip(x, 0.0, 1.0))
        if getattr(a, "form", "") == "song":
            f = min(f, SONG_FEEL_TOP)
        return round(f, 2)

    def _calm(self, name: str):
        """A calm knob at this show's feel, between the tranquil constant and CALM_EPIC's."""
        tape = getattr(self, "tc_tape", None)
        f = float(tape.get("feel", 0.0)) if tape else self.tc_feel
        lo = {
            "up": CALM_UP_S, "down": CALM_DOWN_S, "turn": CALM_TURN_S, "join": CALM_JOIN, "bed": CALM_BED,
            "sway_s": CALM_SWAY_S, "sway": CALM_SWAY_DEG, "lift": CALM_LIFT_DEG, "mood": CALM_MOOD_S,
        }[name]  # fmt: skip
        hi = CALM_EPIC[name]
        if isinstance(lo, tuple):
            return tuple(a + (b - a) * f for a, b in zip(lo, hi))
        return lo + (hi - lo) * f

    def _tc_expression(self, sections) -> list:
        """Per section, what the user's taps on the pads say (timecode/pads.py); None where nothing was trained."""
        if not self.a.path:
            return [None] * len(sections)
        t = pads.load(self.a.path)
        if not t["taps"]:
            return [None] * len(sections)
        return pads.express(t["taps"], t["spans"], sections, np.asarray(self.beats, float),
                            self._tc_edges(), self.tc_lanes, choreo.kind_of)  # fmt: skip

    def _tc_pad_hits(self, n: int) -> list[tuple[float, list[int], float, float, float]]:
        """The expression's accents over the whole song, on this rig's n groups: (time, groups, level, hold, punch).
        A voice is a place from the rig's outside (0) in (1); one played alone means everything together."""
        out = []
        for e in getattr(self, "tc_expr", None) or []:
            if e is None:
                continue
            for t, v, lv, hold in pads.hits(e, self._tc_edges(), self.tc_lanes):
                gs = list(range(n)) if v is None or n <= 1 else [int(round(v * (n - 1)))]
                out.append((t, gs, lv, hold, e.punch))
        return sorted(out)

    def _tc_pad_turns(self, n: int, beds) -> list[tuple[float, float, set[int], float, float]]:
        """Calm music: where the user trained, their taps lead the takeovers: each accent lights the place it played
        (more groups join, and brighter, the busier and harder they played), until the next. Added to the music's
        own takeovers, never in their place: tapping never makes a part darker. Space adds nothing."""
        out = []
        hits = self._tc_pad_hits(n)
        for e in getattr(self, "tc_expr", None) or []:
            if e is None:
                continue
            bed = beds[0] + (beds[1] - beds[0]) * e.energy
            if e.space:
                out.append((e.start, e.end, set(), 0.0, 0.5 * bed))
                continue
            mine = [h for h in hits if e.start <= h[0] < e.end]
            join = 1 + int(round(e.energy * max(n - 1, 0) * 0.6))
            for k, (t0, gs, lv, _, _) in enumerate(mine):
                t1 = mine[k + 1][0] if k + 1 < len(mine) else e.end
                lit = set(gs)
                if len(lit) == 1 and join > 1:
                    g0 = next(iter(lit))
                    lit = set(sorted(range(n), key=lambda g: (abs(g - g0), g))[: min(join, n)])
                level = CALM_LEVEL[0] + (CALM_LEVEL[1] - CALM_LEVEL[0]) * float(np.clip(max(lv, e.energy), 0.0, 1.0))
                out.append((t0, t1, lit, level, bed))
        return out

    def _tc_spaces(self) -> list[tuple[float, float]]:
        return [(e.start, e.end) for e in getattr(self, "tc_expr", None) or [] if e is not None and e.space]

    def _tc_accents(self, roles, bars) -> list[dict]:
        """The user's expression as accents on the groups (any program but calm): hits where they hit, swells where
        they held, in the bar's accent colour, over the show (as fades: they glow under its own hits)."""
        groups = roles.groups
        if not groups:
            return []
        hits = self._tc_pad_hits(len(groups))
        if not hits:
            return []
        step = 1.0 / PAD_GRID_HZ
        ts = np.arange(0.0, float(self.a.duration) + step, step)
        out = []
        starts = [p.start for p in bars]
        for g, ids in enumerate(groups):
            env = np.zeros(len(ts))
            col = np.zeros((len(ts), 3))
            for t0, gs, lv, hold, _punch in hits:
                if g not in gs:
                    continue
                swell = hold >= pads.HOLD_S
                up, rel = PAD_ATTACK[swell], PAD_RELEASE[swell]
                top = t0 + up
                end = top + (hold if swell else 0.0)
                i0, i1 = int(t0 / step), min(int((end + rel) / step) + 1, len(ts))
                x = ts[i0:i1]
                v = lv * np.where(x < top, (x - t0) / up, np.where(x < end, 1.0, 1.0 - (x - end) / rel))
                v = np.clip(v, 0.0, 1.0)
                p = bars[max(bisect.bisect_right(starts, t0) - 1, 0)]
                cols = self._tc_cols(p)
                c = np.array(cols[2 % len(cols)], float)
                more = v > env[i0:i1]
                env[i0:i1] = np.where(more, v, env[i0:i1])
                col[i0:i1][more] = c
            nz = np.flatnonzero(env > 0)
            if not len(nz):
                continue
            lit = env > 0  # (dark frames take the colour of the accent next to them: no fade through black)
            idx = np.where(lit, np.arange(len(ts)), -1)
            idx = np.maximum.accumulate(idx)
            first = int(nz[0])
            idx[idx < 0] = first
            col = col[idx]
            keep = np.unique(np.clip(np.concatenate([nz - 1, nz, nz + 1]), 0, len(ts) - 1))
            keys: list[list[float]] = []
            for j in keep:
                key = [round(float(ts[j]), 4), round(float(env[j]), 3), *(round(float(q), 3) for q in col[j])]
                if len(keys) >= 2 and keys[-1][2:] == key[2:] == keys[-2][2:] and key[0] - keys[-1][0] < 1.5 * step:
                    s0 = (keys[-1][1] - keys[-2][1]) / max(keys[-1][0] - keys[-2][0], 1e-6)
                    s1 = (key[1] - keys[-1][1]) / max(key[0] - keys[-1][0], 1e-6)
                    if abs(s0 - s1) < 1e-3:  # (a straight stretch: one key at each end)
                        keys[-1] = key
                        continue
                keys.append(key)
            if keys:
                out.append({"ids": list(ids), "keys": keys})
        return out

    def _tc_moods(self, bars, sections) -> list[tuple[float, int]]:
        """Calm music: the song in stretches of whole sections, each at least CALM_MOOD_S long, each with a mood
        (CALM_MOODS) by how big it is against the song's other stretches: the quietest cold, the biggest warm. As
        (start, mood) where it changes."""
        blocks: list[list[float]] = []  # [start, end]
        for a, b, _ in sections:
            if blocks and blocks[-1][1] - blocks[-1][0] < self._calm("mood"):
                blocks[-1][1] = b
            else:
                blocks.append([a, b])
        if len(blocks) > 1 and blocks[-1][1] - blocks[-1][0] < self._calm(
            "mood"
        ):  # (a short ending joins the one before)
            blocks[-2][1] = blocks.pop()[1]
        ranks = []
        for a, b in blocks:
            r = [p.rank for p in bars if a <= p.start < b and p.wave]
            ranks.append(float(np.mean(r)) if r else None)
        known = sorted(r for r in ranks if r is not None)
        out: list[tuple[float, int]] = []
        for (a, _), r in zip(blocks, ranks):
            if r is None:
                m = out[-1][1] if out else 0
            else:
                share = (float(np.searchsorted(known, r, side="right")) - 1) / max(len(known) - 1, 1)
                m = int(round(share * (len(CALM_MOODS) - 1)))
            if not out or out[-1][1] != m:
                out.append((0.0 if not out else float(a), m))
        return out or [(0.0, 0)]

    def _tc_wall_glow(self, saved: dict) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Calm music: the wall uplighters' glow over the song, as (times, level, colour per time). Their own run
        steps on the beat (engine/uplights.py), which blinks against a tranquil show; here they breathe instead:
        brighter in the song's bigger bars, up over CALM_UP_S and down over CALM_DOWN_S, out to dark where the mood
        changes and back in its new wash colour."""
        if saved.get("wall"):  # (a read show says it itself)
            k = np.array(saved["wall"], float)
            ts = np.arange(0.0, float(self.a.duration) + CALM_WALL_STEP, CALM_WALL_STEP)
            lv, *rgb = (np.interp(ts, k[:, 0], k[:, j]) for j in (1, 2, 3, 4))
            return ts, lv, np.stack(rgb, 1)
        bars = [b for b in saved.get("bars", []) if b.get("wave")]
        moods = [(float(a), int(m)) for a, m in saved.get("moods") or [[0.0, 0]]]
        mood_at = lambda t: moods[max(bisect.bisect_right([a for a, _ in moods], t) - 1, 0)][1]  # noqa: E731
        changes = [a for a, _ in moods[1:]]
        up_s, down_s = self._calm("up"), self._calm("down")
        step = CALM_WALL_STEP
        ts = np.arange(0.0, float(self.a.duration) + down_s + step, step)
        want = np.zeros(len(ts))
        song = np.sort([float(b["rank"]) for b in bars])
        for b in bars:
            big = float(np.searchsorted(song, float(b["rank"]), side="right")) / max(len(song), 1)
            want[(ts >= b["start"]) & (ts < b["end"])] = CALM_WALL[0] + (CALM_WALL[1] - CALM_WALL[0]) * big
        env = np.zeros(len(ts))
        cur = np.zeros(len(ts), int)
        m = cur[0] = mood_at(0.0)
        for i in range(1, len(ts)):
            t, w = float(ts[i]), want[i]
            nxt = next((c for c in changes if c > t - 0.5), None)
            if nxt is not None and m != mood_at(nxt + 1e-3) and nxt - t <= down_s * env[i - 1] + step:
                w = 0.0  # (breathe out: dark right when the mood changes)
            if mood_at(t) != m:
                if env[i - 1] <= 1e-6:
                    m = mood_at(t)  # (the new colour only in the dark)
                else:
                    w = 0.0
            cur[i] = m
            env[i] = env[i - 1] + float(np.clip(w - env[i - 1], -step / down_s, step / up_s))
        rgb = np.array([CALM_MOODS[k % len(CALM_MOODS)][0] for k in cur], float)
        return ts, env, rgb

    def _uplight_states(self, d, t: float, out: dict) -> None:
        if self.program != NAME:
            return super()._uplight_states(d, t, out)
        self._tc_wall_states(d, t, out)
        ups = set(self.uplight_ids or ())
        self._tc_wave(t, out, ups)
        if self.uncle_joe:
            for eid in ups:
                out[eid].dimmer = max(out[eid].dimmer, JOE_LEVEL)

    def _tc_wall_states(self, d, t: float, out: dict) -> None:
        wall = getattr(self, "tc_wall", None)
        if wall is None:
            return super()._uplight_states(d, t, out)
        ts, env, rgb = wall
        i = min(max(int(t / CALM_WALL_STEP), 0), len(ts) - 1)
        v = float(np.interp(t, ts, env))
        if self.uncle_joe:  # (the uplighting never dark: engine/uplights.py)
            v = max(v, JOE_LEVEL)
        for eid in self.uplight_ids:  # (straight up all song: no lean, no run)
            pan, up, _, _ = self.up_aim[eid]
            out[eid] = State(
                dimmer=v, r=rgb[i, 0], g=rgb[i, 1], b=rgb[i, 2], pan=pan, tilt=up, dmx_pan=pan, dmx_tilt=up
            )

    def _tc_mood_at(self, t: float) -> int:
        moods = getattr(self, "tc_moods", None) or [(0.0, 0)]
        return moods[max(bisect.bisect_right([a for a, _ in moods], t) - 1, 0)][1]

    def _tc_waves(self, roles, bars, hits=()) -> list[dict]:
        """Calm music: every hit light glows softly in the mood's one colour (CALM_BED), and over it the groups
        (mirrored pairs) take over from each other, one leading for CALM_TURN_S, its neighbours joining as the
        music swells (all of them at its peak). Everything lights up and dims slowly (CALM_UP_S, CALM_DOWN_S).
        Where the mood changes the lights breathe out to dark right on time, take the new colour (and the heads
        their gobo: self.tc_looks) in the dark, and breathe in again: a lit beam never changes. As fades."""
        groups = roles.groups
        self.tc_looks = []
        up_s, down_s, turn_s = self._calm("up"), self._calm("down"), self._calm("turn")
        joins, beds = self._calm("join"), self._calm("bed")
        if not groups or not any(p.wave for p in bars):
            return []
        n = len(groups)
        mine = [g for g in roles.lead if g < n]  # (a main character: lit in every turn, the others join beside it)
        rest = [g for g in range(n) if g not in mine] or list(range(n))
        walk = rest + rest[-2:0:-1] or [0]  # the lead moves across and back
        turns: list[tuple[float, float, set[int], float, float]] = []  # (start, end, lit groups, level, bed)
        song = np.sort([p.rank for p in bars if p.wave])  # (how big a moment is: against the song itself)

        def share(r: float) -> float:
            return float(np.searchsorted(song, r, side="right")) / max(len(song), 1)

        k, q = 0, 0
        while k < len(bars):
            if not bars[k].wave:
                k += 1
                continue
            a = bars[k].start
            run = []
            while k < len(bars) and bars[k].wave and (not run or bars[k].end - a <= turn_s + 1e-6):
                run.append(bars[k])
                k += 1
            big = share(float(np.mean([p.rank for p in run])))
            join = 1 + sum(big >= j for j in joins)
            lead = walk[q % len(walk)]
            if mine:  # the main character alone in the quietest turns; the others join it as the music swells
                lit = set(mine) | set(sorted(rest, key=lambda g: (abs(g - lead), g))[: join - 1])
            else:
                lit = set(sorted(range(n), key=lambda g: (abs(g - lead), g))[: min(join, n)])
            lv = CALM_LEVEL[0] + (CALM_LEVEL[1] - CALM_LEVEL[0]) * big
            bed = beds[0] + (beds[1] - beds[0]) * big
            turns.append((a, run[-1].end, lit, lv, bed))
            q += 1
        taps = [t for t in self._tc_pad_turns(n, beds) if t[2]]  # (the user's taps: on top of the music's own)
        step = 0.25
        end = max(t[1] for t in turns + taps) + down_s
        pulses = [h for h in self._tc_pad_hits(n) if h[3] < pads.HOLD_S  # (tapped, not held: held ones swell)
                  and not any(0.0 <= c - h[0] < down_s + 1.0 for c in [a for a, _ in self.tc_moods[1:]])]  # fmt: skip
        ts = np.arange(0.0, end + step, step)
        changes = [a for a, _ in self.tc_moods[1:]]
        mood = np.array([self._tc_mood_at(float(t)) for t in ts])
        out = []
        grid = ts
        for g, ids in enumerate(groups):
            ts = grid
            want = np.zeros(len(ts))
            for a, b, lit, lv, bed in turns:
                want[(ts >= a) & (ts < b)] = lv if g in lit else bed
            played = np.zeros(len(ts))
            for a, b, lit, lv, bed in taps:  # (a tap adds: where it played lights up, the music's own stays)
                played[(ts >= a) & (ts < b)] = lv if g in lit else bed
            want = np.maximum(want, played)
            env = np.zeros(len(ts))
            cur = np.zeros(len(ts), int)
            m = int(mood[0])
            for i in range(1, len(ts)):  # slew-limited: up over CALM_UP_S, down over CALM_DOWN_S
                t, w = float(ts[i]), want[i]
                nxt = next((c for c in changes if c > t - 0.5), None)
                if nxt is not None and m != self._tc_mood_at(nxt + 1e-3) and nxt - t <= down_s * env[i - 1] + step:
                    w = 0.0  # (breathe out: dark right when the mood changes)
                if int(mood[i]) != m and env[i - 1] <= 1e-6:
                    m = int(mood[i])  # (the new mood only in the dark)
                if int(mood[i]) != m:
                    w = 0.0
                cur[i] = m
                env[i] = env[i - 1] + float(np.clip(w - env[i - 1], -step / down_s, step / up_s))
            cur[0] = int(mood[0])
            if len(hits):  # (epic: a big hit lifts a lit group to full at once, and it lets go slowly)
                lift = np.zeros(len(ts))
                for t0, _, _ in hits:
                    if any(0.0 <= c - t0 < down_s + 1.0 for c in changes):
                        continue  # (none just before a mood changes: the beam is dark by then, as it breathes)
                    i0 = int(np.ceil(t0 / step))
                    if i0 < len(ts):
                        span = np.arange(len(ts) - i0)
                        lift[i0:] = np.maximum(lift[i0:], STRIKE - span * step / down_s)
                raw = np.where(env > 0.1, np.maximum(env, lift), env)
                env = raw.copy()
                for i in range(1, len(ts)):  # (and it lets go no quicker than a fade)
                    env[i] = max(raw[i], env[i - 1] - step / down_s)
            beat = [h for h in pulses if g in h[1]]
            if beat:  # (the user's tapped rhythm: the group breathes on each tap, on a finer grid)
                fine = np.arange(0.0, float(ts[-1]) + 1e-9, CALM_PULSE_STEP)
                cur = cur[np.minimum((fine / step).astype(int), len(cur) - 1)]
                env = np.interp(fine, ts, env)
                on = np.zeros(len(fine))  # each tap's pulse: up quickly, down like a struck note
                depth = np.zeros(len(fine))
                for t0, _, lv, _, punch in beat:
                    i0 = int(np.ceil(t0 / CALM_PULSE_STEP))
                    x = fine[i0:] - t0
                    x = x[x < CALM_PULSE[0] + CALM_PULSE[1]]
                    v = np.where(x < CALM_PULSE[0], x / CALM_PULSE[0], 1.0 - (x - CALM_PULSE[0]) / CALM_PULSE[1])
                    on[i0 : i0 + len(x)] = np.maximum(on[i0 : i0 + len(x)], lv * v)
                    a, b = max(i0 - int(CALM_PULSE[1] / CALM_PULSE_STEP), 0), i0 + len(x)
                    depth[a:b] = np.maximum(depth[a:b], CALM_PULSE_DIP * (0.5 + 0.5 * punch))
                lit = env > 0.05  # (never into the breath to dark at a mood change)
                env = np.where(lit, np.maximum(env * (1.0 - depth + depth * on), CALM_PULSE_TOP * on), env)
                ts = fine
            keys: list[list[float]] = []
            looks: list[list[float]] = []
            for i, t in enumerate(ts):
                c = CALM_MOODS[cur[i]][1]
                if keys and tuple(keys[-1][2:]) != tuple(round(x, 3) for x in c):  # (dark in the old one up to it)
                    keys.append([round(float(t) - 0.001, 4), 0.0, *keys[-1][2:]])
                if not looks or looks[-1][1] != cur[i]:
                    looks.append([round(float(t), 4), int(cur[i])])
                key = [round(float(t), 4), round(float(env[i]), 3), *(round(x, 3) for x in c)]
                if len(keys) >= 2 and keys[-1][2:] == key[2:] == keys[-2][2:]:
                    s0, s1 = keys[-1][1] - keys[-2][1], key[1] - keys[-1][1]
                    if abs(s0 - s1) < 1e-4:  # (a straight stretch: one key at each end)
                        keys[-1] = key
                        continue
                keys.append(key)
            out.append({"ids": list(ids), "keys": keys})
            self.tc_looks.append({"ids": list(ids), "keys": looks})
        return out

    def _tc_edges(self) -> np.ndarray:
        """The bars' edges: the downbeats, from the start of the track to its end."""
        b = np.asarray(self.downbeat_times, float)
        b = b[(b > 0.05) & (b < self.a.duration - 0.05)]
        return np.concatenate([[0.0], b, [float(self.a.duration)]])

    def _tc_beams(self, fams: list[dict]) -> list[dict]:
        """The families, each with its tightest beam (the fixture's narrowest zoom; 25° when it doesn't say) and
        whether it can only show white, and whether it projects (gobos, with a prism or a texture to lay over them)."""
        fixtures = {f["id"]: f for f in self.rig["fixtures"]}
        el = {e["id"]: e for e in self.rig["elements"]}
        out = []
        for f in fams:
            first = el[f["units"][0][0]]
            fx = fixtures[first["fixture"]]
            defn = fxlib.get(fx["fixture"])
            phys = defn.get("physical", {})
            projects = f["kind"] == "head" and bool(fxlib.textures(defn, fxlib.channels(defn, fx["mode"])))
            white = not any(self._has_colour(el[i]) for u in f["units"] for i in u)  # (tungsten, white LEDs)
            out.append({**f, "beam_min": float(phys.get("beam_deg") or 25.0), "white": white,
                        "projects": projects})  # fmt: skip
        return out

    def _tc_bar(self) -> float:
        b = np.asarray(self.downbeat_times, float)
        return float(np.median(np.diff(b))) if len(b) > 1 else 2.0

    def _tc_stabs(self, loud) -> list[tuple[float, float, float]]:
        """The stabs: the mix's strongest hits while it's loud (an orchestra's hits, a band's slam): (time, how
        long it rings, strength). The whole rig plays them."""
        h = getattr(self.a, "hits", None)
        if h is None or not len(h):
            return []
        top = float(np.percentile(loud, 95))
        fps = self.a.fps
        # a groove at a tranquil feel: only the strongest, far apart (the drums' share of the rig, choreo.drum_share)
        s = 1.0 if self.tc_calm else choreo.drum_share(self.tc_feel)
        strength = STAB_FEEL[0] + (STAB_STRENGTH - STAB_FEEL[0]) * s
        gap = max(STAB_GAP, (1.0 - s) * STAB_FEEL[1] * self._tc_bar())
        out: list[tuple[float, float, float]] = []
        for t, s_, d in zip(h.t, h.strength, h.decay):
            k = int(t * fps)
            if s_ < strength or k >= len(loud) or float(np.max(loud[k : k + 5])) < top - STAB_DB:
                continue
            if out and t - out[-1][0] < gap:
                continue
            out.append((float(t), float(d), float(s_)))
        return out

    def _tc_fades(self, roles, bars, stabs=()) -> list[dict]:
        """The base: per wash family, its level and colour over the song as key points, faded from bar to bar (a
        landing snaps on; the bar before it dips away; the song's last bar fades to dark)."""
        fams = self.cine_sections
        bar = self._tc_bar()
        spaces = [] if self.tc_calm else self._tc_spaces()  # (calm: in _tc_pad_turns)
        out = []
        for j, f in enumerate(roles.wash):
            keys: list[list[float]] = []

            def key(t, lv, col, keys=keys):
                keys.append([round(float(t), 4), round(float(lv), 3), *(round(x, 3) for x in col)])

            cur, was = 0.0, None
            for p in bars:
                c = tuple(float(x) for x in self._tc_cols(p)[0])
                target = p.levels[j] if j < len(p.levels) else 0.0
                if any(a <= p.start < b for a, b in spaces):  # (left alone on the pads: space, half as bright)
                    target *= 0.5
                key(p.start, cur, was or c)
                if p.hit_start:
                    key(p.start + 0.02, target, c)
                if p.riser:  # up by the middle of the bar, then away under the riser
                    key((p.start + p.end) / 2, target, c)
                    key(p.end - 0.02, RISER_DIP * target, c)
                    cur = RISER_DIP * target
                else:
                    key(p.end - 0.001, target, c)
                    cur = target
                was = c
            if keys and keys[-1][1] > 0:  # the song's last bar fades to dark with it
                end = keys.pop()
                keys.append([round(max(end[0] - bar, keys[-1][0] + 0.01 if keys else 0.0), 4), *end[1:]])
                keys.append([end[0], 0.0, *end[2:]])
            out.append({"ids": [eid for u in fams[f]["units"] for eid in u], "keys": _carve(keys, stabs)})
        return out

    def _tc_cues(self, sc, roles, plan, stabs=()) -> tuple[list[dict], dict, list[dict]]:
        fams = self.cine_sections
        members = {k: [eid for u in fams[k]["units"] for eid in u] for k in range(len(fams))}
        everything = [eid for k in members for eid in members[k]]
        beams = [eid for k in roles.beams for eid in members[k]]
        groups = roles.groups or [beams]
        busy: dict[str, list[tuple[float, str, int]]] = {}  # element → (time, lane, cue index), in time order
        mirror = self._tc_mirror()
        cues: list[dict] = []
        played: dict[str, list[int]] = {}  # lane → [notes it had to play, notes it played]
        gap = self.tc_gap - 1e-6
        pauses = [(float(a), float(b)) for a, b in (self.a.pauses if self.a.pauses is not None else [])]
        beats = np.asarray(self.beats, float)
        beat = float(np.median(np.diff(beats))) if len(beats) > 1 else 0.5
        downbeats = np.asarray(self.downbeat_times, float)
        grid = {
            4.0: downbeats if len(downbeats) else beats[::4],
            2.0: beats[::2],
            1.0: beats,
            0.5: np.asarray(self.eighth_t),
            0.25: np.asarray(self.sixteenth_t),
        }

        def dark(t):
            return any(a <= t < b - 0.01 for a, b in pauses)

        def place(ids, t, lv, hold, rel, colour, lane) -> bool:
            """Hit these lights; the same part again too soon on a light holds it on instead."""
            free, held = [], []
            for eid in ids:
                b = busy.get(eid, [])
                k = bisect.bisect_left(b, (t,))
                before = b[k - 1] if k else None
                after = b[k] if k < len(b) else None
                if after is not None and after[0] - t < gap:
                    continue
                if before is not None and t - before[0] < gap:
                    if before[1] == lane:
                        held.append(before[2])
                    continue
                free.append(eid)
            # symmetric: a light whose mirror image is in the hit but can't be hit now waits with it
            asked = set(ids)
            ok = set(free)
            free = [e for e in free if mirror.get(e) not in asked or mirror[e] in ok]
            for q in set(held):
                c = cues[q]
                c["hold"] = round(max(c["hold"], t + hold - c["t"]), 4)
                c["rel"] = max(c["rel"], rel)
            if free:
                cues.append({"t": round(t, 4), "ids": free, "lv": round(min(lv, 1.0), 3), "hold": round(hold, 4),
                             "rel": round(rel, 4), "c": [round(x, 3) for x in colour], "lane": lane})  # fmt: skip
                for eid in free:
                    bisect.insort(busy.setdefault(eid, []), (t, lane, len(cues) - 1))
            return bool(free or held)

        def count(lane, ok):
            n = played.setdefault(lane, [0, 0])
            n[0] += 1
            n[1] += int(ok)

        strobed: list[float] = []

        def strobe(t):
            if self.tc_hz <= 0 or not self.cine_strobes or self.tc_calm:
                return
            k = bisect.bisect_left(strobed, t)
            period = 1.0 / self.tc_hz - 1e-6
            if (k == 0 or t - strobed[k - 1] >= period) and (k == len(strobed) or strobed[k] - t >= period):
                strobed.insert(k, t)
                cues.append({"t": round(t, 4), "ids": list(self.cine_strobes), "lv": 1.0, "hold": 0.05, "rel": 0.0,
                             "c": list(WHITE), "lane": "impact"})  # fmt: skip

        def cols_of(p):
            return self._tc_cols(p)

        kicks = sc.lanes["kick"].t if "kick" in sc.lanes else np.zeros(0)
        # 1. the drops land: the whole rig, white, on the downbeat (on the kick there); the impacts inside a drop
        for p in plan:
            cols = cols_of(p)
            if p.hit_start:
                t = p.start
                if len(kicks):
                    k = float(kicks[int(np.argmin(np.abs(kicks - t)))])
                    t = k if abs(k - t) <= 0.15 else t
                count("impact", place(everything, t, 1.0, *DROP_HIT, WHITE, "impact"))
                strobe(t)
                if self.cine_lasers:
                    place(list(self.cine_lasers), t, 1.0, 0.6, 0.0, cols[0], "impact")
        # …and the stabs: the whole rig (the washes dark under it, see _carve)
        for t, ring, strength in stabs:
            if dark(t):
                continue
            p = plan[max(0, bisect.bisect_right([q.start for q in plan], t) - 1)] if plan else None
            colour = WHITE if strength >= 0.9 or p is None else _mix(cols_of(p)[0], 0.6)
            hold, rel = float(np.clip(ring, *STAB_HOLD)), float(np.clip(2 * ring, *STAB_RELEASE))
            count("stab", place(everything, t, 1.0, hold, rel, colour, "impact"))
            if strength >= 0.95:
                strobe(t)
        # 2. the risers into the landings: white flashes on every group, on the eighths of the bar, growing
        for p in plan:
            if not p.riser:
                continue
            ts = grid[0.5][(grid[0.5] >= p.start - 1e-3) & (grid[0.5] < p.end - 0.02)]
            for q, t in enumerate(ts):
                if not dark(float(t)):
                    lv = 0.6 + 0.4 * (q + 1) / max(len(ts), 1)
                    count("riser", place(beams, float(t), lv, 0.06, 0.12, WHITE, "riser"))
        # 3. the snare in the drops: the beams, white
        for p in plan:
            if not p.snare or "snare" not in sc.lanes:
                continue
            L = sc.lanes["snare"]
            for k in L.between(p.start, p.end):
                t = float(L.t[k])
                if dark(t):
                    continue
                count("snare", place(beams, t, 1.0, float(np.clip(L.dur[k], *SNARE_HOLD)), SNARE_RELEASE, WHITE,
                                     "snare"))  # fmt: skip
                if p.tutti and L.vel[k] >= 0.5:
                    strobe(t)
        # 4. the melody, on the groups, as swells: a bowed or sung line is one light that fades in, holds while
        # it sounds and fades out, never a flash per note; its pitch picks the group (low outside, high in the
        # middle), and it moves to another group only once it has held on one a while
        # (a main character on the rig: the melody is theirs, on their own groups)
        sing = [groups[k] for k in roles.lead] or groups
        swells = self._tc_swells(sc, plan, sing, roles.pitch_range, dark, cols_of, count)
        # 5. the chases: across the groups, there and back, in time; a build runs faster each quarter
        order = list(range(len(groups))) + list(range(len(groups) - 2, 0, -1))
        for p in plan:
            if not p.chase:
                continue
            cols = cols_of(p)
            span = (p.end - p.start) / len(p.chase)
            step_no = 0
            for q, div in enumerate(p.chase):
                a, b = p.start + q * span, p.start + (q + 1) * span
                ts = grid[div][(grid[div] >= a - 1e-3) & (grid[div] < b - 1e-3)]
                step_s = div * beat
                for t in ts:
                    t = float(t)
                    if dark(t) or p.riser:  # (the riser plays that bar)
                        continue
                    lv = CHASE_LEVEL[0] + (CHASE_LEVEL[1] - CHASE_LEVEL[0]) * p.rank
                    g = groups[order[step_no % len(order)]]
                    step_no += 1
                    place(g, t, lv, 0.4 * step_s, min(1.2 * step_s, 0.6), cols[1 % len(cols)], "chase")
        # 6. the kick bumps the base
        for p in plan:
            if not p.kick or "kick" not in sc.lanes or not p.base:
                continue
            L = sc.lanes["kick"]
            cols = cols_of(p)
            ids = [eid for f in p.base for eid in members[f]]
            for k in L.between(p.start, p.end):
                t = float(L.t[k])
                if dark(t):
                    continue
                count("kick", place(ids, t, min(1.0, p.level + KICK_BUMP), *KICK, _mix(cols[0], 0.25), "kick"))
        cues = sorted(choreo.own_cues(cues, roles.featured), key=lambda c: c["t"])
        last: dict[str, dict] = {}  # let go before the next hit on the same light: every hit is seen
        for c in cues:
            for eid in c["ids"]:
                prev = last.get(eid)
                if prev is not None and prev is not c:
                    room = c["t"] - prev["t"] - DIP_S
                    if prev["hold"] + prev["rel"] > room > 0:
                        rel = min(prev["rel"], max(MIN_NOTE[1], 0.4 * room)) if prev["rel"] > 0 else 0.0
                        prev["rel"] = round(rel, 4)
                        prev["hold"] = round(max(MIN_NOTE[0], min(prev["hold"], room - rel)), 4)
                last[eid] = c
        stats = {lane: {"notes": a, "played": b, "share": round(b / a, 3) if a else None}
                 for lane, (a, b) in played.items() if a}  # fmt: skip
        return cues, stats, swells

    def _tc_swells(self, sc, plan, groups, pitch_range, dark, cols_of, count) -> list[dict]:
        """The melody's swells, as fades per group (they glow under the hits, as the base does)."""
        lo, hi = pitch_range
        segs: list[list] = []  # [group, start, end, level, soft, colour]
        for p in plan:
            if not p.melody or p.melody not in sc.lanes:
                continue
            L = sc.lanes[p.melody]
            cols = cols_of(p)
            colour = cols[1 % len(cols)] if p.soft else _mix(cols[1 % len(cols)], 0.45)
            lv = MELODY_LEVEL[0] if p.soft else MELODY_LEVEL[1]
            for k in L.between(p.start, p.end):
                t, end = float(L.t[k]), float(L.t[k] + L.dur[k])
                count(p.melody, not dark(t))
                if dark(t):
                    continue
                g = int(round(np.clip((L.pitch[k] - lo) / max(hi - lo, 1e-6), 0, 1) * (len(groups) - 1)))
                v = lv * (0.8 + 0.2 * float(L.vel[k]))
                last = segs[-1] if segs else None
                if last is not None and t - last[2] < LEGATO_GAP and (g == last[0] or t - last[1] < MIN_SWELL):
                    last[2], last[3] = max(last[2], end), max(last[3], v)  # (the same line goes on)
                else:
                    segs.append([g, t, end, v, p.soft, colour])
        out = []
        for g, ids in enumerate(groups):
            keys: list[list[float]] = []
            for _, a, b, v, soft, c in (q for q in segs if q[0] == g):
                fade_in, fade_out = SWELL_IN[0 if soft else 1], SWELL_OUT[0 if soft else 1]
                top = a + min(fade_in, max(b - a, 0.05))
                b = max(b, top + 0.05)
                if keys and keys[-2][0] >= a:  # (overlapping notes: after the last one's hold)
                    a = keys[-2][0] + 0.01
                    top, b = max(top, a + 0.01), max(b, a + 0.06)
                if keys and keys[-1][0] > a:  # the last one's fade out is cut by this one
                    prev = keys.pop()
                    k0 = keys[-1]
                    w = (a - k0[0]) / max(prev[0] - k0[0], 1e-6)
                    keys.append([round(a, 4), round(k0[1] + (prev[1] - k0[1]) * max(w, 0.0), 3), *prev[2:]])
                    c = list(prev[2:])  # (still glowing: the line keeps its colour, a new one comes in the dark)
                else:
                    keys.append([round(a, 4), 0.0, *c])
                keys += [[round(top, 4), round(v, 3), *c], [round(b, 4), round(v, 3), *c],
                         [round(b + fade_out, 4), 0.0, *c]]  # fmt: skip
            if keys:
                out.append({"ids": list(ids), "keys": [[q[0], q[1], *map(float, q[2:5])] for q in keys]})
        return out

    def _tc_moves(self, sc, sections, bars) -> list[dict]:
        """The heads' pictures: one per kind of section, moved to in the dark; a new one at every landing (moved to
        under the riser); and while it's loud, a swap every few bars on the drummer's kick."""
        n = max(len(self.cine_pictures), 1)
        if self.tc_calm:  # one picture, the heads waving slowly in it (no moves in the dark: no blips)
            return [{"t": 0.0, "pic": PICTURE_OF["intro"] % n, "dark": True}]
        kicks = sc.lanes["kick"].t if "kick" in sc.lanes else np.zeros(0)
        moves: list[dict] = []
        glide = round(GLIDE_BARS * self._tc_bar(), 3)
        for a, _, name in sections:  # (a new section: the heads glide into its picture, lit; a blackout would blink)
            moves.append({"t": round(a, 4), "pic": PICTURE_OF.get(choreo.kind_of(name), 1) % n, "dark": not moves,
                          "glide": 0.0 if not moves else glide})  # fmt: skip
        loud_run = 0
        for p in bars:
            if p.hit_start:
                moves.append({"t": round(p.start, 4), "pic": PICTURE_OF["drop"] % n, "dark": True})
                loud_run = 0
            loud_run = loud_run + 1 if p.tutti else 0
            if p.tutti and n > 1 and loud_run > 1 and loud_run % SWAP_BARS == 1:
                t = p.start
                if len(kicks):
                    k = float(kicks[int(np.argmin(np.abs(kicks - t)))])
                    t = k if abs(k - t) <= SNAP_S else t
                swap = (loud_run // SWAP_BARS) % 2
                moves.append({"t": round(float(t), 4), "pic": (PICTURE_OF["drop"] + swap) % n, "dark": False})
        moves.sort(key=lambda m: (m["t"], not m["dark"]))
        out: list[dict] = []
        for m in moves:  # (no two moves on top of each other: the dark one wins)
            if out and m["t"] - out[-1]["t"] < 1.0:
                if m["dark"] and not out[-1]["dark"]:
                    out[-1] = m
                continue
            out.append(m)
        kept: list[dict] = []
        for m in out:  # (a move to the picture the heads are in: none at all, unless it lands a drop in the dark)
            if kept and m["pic"] == kept[-1]["pic"] and not m["dark"]:
                continue
            kept.append(m)
        return kept

    # ---------------------------------------------------------------- the heads

    def _pre_move(self, t: float) -> bool:
        if self.program != NAME:
            return super()._pre_move(t)
        q = bisect.bisect_right(self.tc_dark, t)
        return q < len(self.tc_dark) and self.tc_dark[q] - t < DARK_MOVE_S

    def _cinematic_head_dirs(self, ts: np.ndarray, j: int) -> np.ndarray:
        if self.program != NAME:
            return super()._cinematic_head_dirs(ts, j)
        az, el = self._tc_pose(ts, j)
        for k, w in enumerate(self.tc_waves):  # (a wave through the rig: the beam lifts as the crest passes)
            on = (ts >= w["t"] - 1.0) & (ts < w["end"] + 1.0)
            if on.any() and (way := self._tc_lift_ways(k).get(j)):
                el = np.array(el, float)
                el[on] += way * rigwave.lift(w, ts[on], self.tc_places[w["way"]][self.heads[j]["id"]])
        out = self._tc_safe(self._direction_v(az, el), j)
        if self.tc_wob:
            out = self._tc_wobble_dirs(ts, j, out)
        if any(name == "sweep" for _, name in self.landings):  # (into the picture the drop snaps to)
            there = lambda t: self._tc_safe(self._direction_v(*self._tc_pose(np.array([t + SNAP_S]), j)), j)  # noqa: E731
            out = self._land_dirs(ts, out, j, there)
        return self._tc_climb(ts, out, j)

    def _tc_climb(self, ts: np.ndarray, out: np.ndarray, j: int) -> np.ndarray:
        """Head j's directions with the risers it climbs with in them: from its lowest to its highest place, there at
        the riser's very end, and held until the drop."""
        mine = [r for r in getattr(self, "tc_rises", ()) if self.heads[j]["id"] in r["ids"]]
        on = np.zeros(len(ts), bool)
        for r in mine:
            on |= (ts > r["t"] - RISER_IN_S) & (ts < r["until"] + RISER_OUT_S)
        if not on.any():
            return out
        low = geometry.over_ground(self.head_pos[j], self.stage) < LOW_HEAD_M
        limit = self._tc_clear if low else self._tc_safe
        xs = [float(e.get("x", 0.5)) for e in self.heads]
        off = xs[j] - (min(xs) + max(xs)) / 2
        across = off / max((max(xs) - min(xs)) / 2, 1e-3)  # (-1 one side .. 1 the other)
        # the way up as its limits leave it: without the parts at either end where they hold it still, and without the
        # leap from the stage floor out over the crowd
        k = np.linspace(0, 1, 61)
        lo, hi = RISER_LOW_EL if low else RISER_EL
        fan = across * (RISER_FAN[0] + (RISER_FAN[1] - RISER_FAN[0]) * k)
        way = limit(self._direction_v(fan, lo + (hi - lo) * k), j)
        el = np.degrees(np.arcsin(np.clip(way[:, 2], -1, 1)))
        a = int(np.flatnonzero(el <= el.min() + 0.5)[-1])
        b = int(np.flatnonzero(el >= el.max() - 0.5)[0])
        if b <= a:
            return out
        out = np.array(out, float)
        for r in mine:
            q = (ts > r["t"] - RISER_IN_S) & (ts < r["until"] + RISER_OUT_S)
            to = np.interp(ts[q], [r["t"], r["end"]], [el[a], el[b]])  # (as many degrees every second)
            u = np.interp(to, np.maximum.accumulate(el[a : b + 1]) + 1e-6 * np.arange(b - a + 1), k[a : b + 1])
            goal = np.stack([np.interp(u, k, way[:, c]) for c in range(3)], axis=-1)
            w = np.clip(np.minimum((ts[q] - r["t"]) / RISER_IN_S + 1, (r["until"] - ts[q]) / RISER_OUT_S + 1), 0, 1)
            w = (w * w * (3 - 2 * w))[:, None]
            v = out[q] * (1 - w) + goal * w
            out[q] = v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-6)
        return out

    def _tc_lift_ways(self, k: int) -> dict[int, float]:
        """How the heads ride wave k: per head, up (1) or down (-1), all of the way or a part of it. A beam that would
        jump round a no-beam zone, or to somewhere else in the room, breaks the wave: the heads at one height go the way
        that fits most of them, and one that it doesn't fit stays where it is."""
        if k in self.tc_lifts:
            return self.tc_lifts[k]
        w = self.tc_waves[k]
        out: dict[int, float] = {}
        if not w.get("calm"):
            ts = np.arange(w["t"] - 1.0, w["end"] + 1.0, 1.0 / GRID_HZ)
            rows: dict[bool, list[int]] = {}
            for j, e in enumerate(self.heads):
                if e["id"] in self.tc_places[w["way"]]:
                    low = geometry.over_ground(self.head_pos[j], self.stage) < LOW_HEAD_M
                    rows.setdefault(bool(low), []).append(j)
            for low, row in rows.items():
                poses = {j: self._tc_pose(ts, j) for j in row}
                best: list[int] = []
                for way in (v for v in LIFT_WAYS if v > 0 or not low):  # (from the floor: never down into it)
                    fits = [j for j in row if self._tc_lift_fits(w, ts, j, *poses[j], way)]
                    if len(fits) > len(best):
                        best = fits
                        for j in row:
                            out[j] = way if j in fits else 0.0
        self.tc_lifts[k] = out
        return out

    def _tc_lift_fits(self, w: dict, ts: np.ndarray, j: int, az, el, way: float) -> bool:
        """Whether head j can ride the wave this way: the room and the zones leave its beam about where it goes."""
        up = way * rigwave.lift(w, ts, self.tc_places[w["way"]][self.heads[j]["id"]])
        high = lambda x: np.degrees(np.arcsin(np.clip(self._tc_safe(self._direction_v(az, x), j)[:, 2], -1, 1)))  # noqa: E731
        plain, lifted = high(el), high(el + up)
        return bool(np.abs(lifted - plain).max() <= 1.5 * np.abs(up).max() + 1.0)

    def _tc_pose(self, ts: np.ndarray, j: int) -> tuple[np.ndarray, np.ndarray]:
        """Head j's azimuth and elevation in the show's pictures, before the room's limits."""
        pics = self.cine_pictures
        moves = np.asarray(self.cine_moves, float)
        glide = getattr(self, "tc_glide", np.zeros(len(moves)))
        q = np.searchsorted(moves, ts + DARK_MOVE_S, side="right") - 1
        reached = np.searchsorted(moves, ts, side="right") - 1
        if len(moves):  # (a glide isn't moved to early: the heads travel into it, below)
            early = (q > reached) & (glide[np.clip(q, 0, len(moves) - 1)] > 0)
            q = np.where(early, reached, q)

        def at(qs):
            idx = [self.tc_pics[k] if k >= 0 else self.tc_pics[0] if self.tc_pics else 0 for k in qs]
            return (np.array([pics[k % len(pics)][j][0] for k in idx], float),
                    np.array([pics[k % len(pics)][j][1] for k in idx], float))  # fmt: skip

        az, el = at(q)
        nx = reached + 1
        if len(moves) and (nx < len(moves)).any():  # gliding into the next section's picture, lit
            k = np.clip(nx, 0, len(moves) - 1)
            span = np.where(nx < len(moves), glide[k], 0.0)
            w = np.where(span > 0, np.clip((ts - (moves[k] - span)) / np.maximum(span, 1e-6), 0.0, 1.0), 0.0)
            w = w * w * (3 - 2 * w)
            if (w > 0).any():
                az2, el2 = at(k)
                az, el = az + (az2 - az) * w, el + (el2 - el) * w
        starts = np.array(self.starts)
        ph = np.clip(np.searchsorted(starts, ts, side="right") - 1, 0, max(len(self.tc_ranks) - 1, 0))
        rank = np.asarray(self.tc_ranks, float)[ph] if len(self.tc_ranks) else np.full(len(ts), 0.5)
        beat = float(np.median(np.diff(self.beats))) if len(self.beats) > 1 else 0.5
        calm = bool(getattr(self, "tc_tape", None) and self.tc_tape.get("calm"))
        # mirrored: a head and its mirror image sway the same way seen from the middle (pan opposite), the wave
        # rolling from the middle out
        xs = [float(e.get("x", 0.5)) for e in self.heads]
        mid = (min(xs) + max(xs)) / 2 if xs else 0.5
        off = xs[j] - mid if j < len(xs) else 0.0
        side = 0.0 if abs(off) < 1e-3 else float(np.sign(off))
        out_ = abs(off) / max(max(xs) - mid, 1e-3) if xs else 0.0  # (0 in the middle, 1 at the sides)
        if getattr(self, "tc_motion", None):  # a read show: how the heads hang and wave is written out
            m = self.tc_motion
            at = np.arange(len(m["fan"])) * m["step"]
            of = lambda k: np.interp(ts, at, m[k])  # noqa: E731
            phase = of("phase") - 1.2 * out_
            az = side * (of("fan") * out_ + of("sway") * np.sin(phase))
            el = of("el") + of("lift") * np.sin(phase * (0.5 if calm else 1.0) + (0.8 * out_ if calm else np.pi / 2))
            if "split" in m:  # (pairs from the outside in, one up and the next down: mirror images together)
                el = el + of("split") * (1.0 if int(round(out_ * 7)) % 2 else -1.0)
            duel = getattr(self, "tc_duel", None)
            if duel and self.heads[j]["id"] in duel["at"]:  # (odd heads fan out, even ones cross them; all drift along)
                k, x = duel["at"][self.heads[j]["id"]]
                w = np.zeros(len(ts))
                for a, b in duel["spans"]:
                    w = np.maximum(w, np.clip(np.minimum(ts - a + DUEL_IN_S, b + DUEL_IN_S - ts) / DUEL_IN_S, 0, 1))
                w = w * w * (3 - 2 * w)
                drift = np.sin(2 * np.pi * ts / (DUEL_BEATS * beat))
                az = az + (DUEL_FAN[k % 2] * x + DUEL_DRIFT[0] * drift - az) * w
                el = el + (DUEL_EL[k % 2] + DUEL_DRIFT[1] * drift * (-1) ** k - el) * w
            if geometry.over_ground(self.head_pos[j], self.stage) < LOW_HEAD_M:  # (on the floor: up over the crowd)
                el = np.interp(el, *LOW_EL)
        elif calm:  # a fan over the crowd, wavering slowly and wide: the room squeezes it, never stills it
            if len(self.tc_ranks) > 1:  # (the swell glides from phrase to phrase: a step would jerk the beams)
                ends = list(starts[1 : len(self.tc_ranks)]) + [float(self.a.duration)]
                mids = (starts[: len(self.tc_ranks)] + np.asarray(ends)) / 2
                rank = np.interp(ts, mids, np.asarray(self.tc_ranks, float))
            sway = self._calm("sway")
            amp = sway[0] + (sway[1] - sway[0]) * rank
            phase = 2 * np.pi * ts / self._calm("sway_s") - 1.2 * out_
            az = side * (CALM_FAN_DEG * out_ + amp * np.sin(phase))
            el = CALM_EL_DEG + self._calm("lift") * np.sin(phase * 0.5 + 0.8 * out_)
            drive = float((getattr(self, "tc_tape", None) or {}).get("drive", 0.0))
            if drive > 0 and len(self.beats) > 3:  # the big parts: swinging out and back, landing on the beat
                order = np.sort(np.asarray(self.tc_ranks, float))  # (how big a part is: against the song itself)
                share = np.searchsorted(order, rank, side="right") / max(len(order), 1)
                w = np.clip((share - (1.0 - 0.5 * drive)) / 0.15, 0.0, 1.0)
                w = w * w * (3 - 2 * w)
                if (w > 0).any():
                    b = np.asarray(self.beats, float)
                    k = np.clip(np.searchsorted(b, ts, side="right") - 1, 0, len(b) - 2)
                    step = k // CALM_DRIVE_BEATS
                    t0 = b[np.clip(step * CALM_DRIVE_BEATS, 0, len(b) - 1)]
                    span = beat * CALM_DRIVE_BEATS
                    x = np.clip((ts - t0) / (span * CALM_DRIVE_TRAVEL), 0.0, 1.0)
                    x = x * x * (3 - 2 * x)
                    sgn = np.where(step % 2 == 0, 1.0, -1.0)
                    pos = sgn * (2 * x - 1)  # (-1 → +1 or back: one swing per step, held at its end)
                    way = side if side else 1.0
                    swing = CALM_DRIVE_SWING_DEG * (0.6 + 0.4 * drive)
                    az_d = way * (CALM_FAN_DEG * out_ + swing * pos)
                    el_d = CALM_EL_DEG + CALM_DRIVE_LIFT_DEG * (pos + 1) / 2
                    az, el = az + (az_d - az) * w, el + (el_d - el) * w
        else:
            amp = SWAY_DEG[0] + (SWAY_DEG[1] - SWAY_DEG[0]) * rank
            phase = 2 * np.pi * ts / (SWAY_BEATS * beat) - 0.9 * out_
            az = az + side * amp * np.sin(phase)
            el = el + 0.4 * amp * np.sin(phase / 2)
        return np.broadcast_to(az, ts.shape), np.broadcast_to(el, ts.shape)


__all__ = ["NAME", "TimecodeMixin", "GRID_HZ"]
