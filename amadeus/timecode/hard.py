"""A timecode show for music with a beat, written from Astra's cue lists (amadeus/timecode/reading.py, the club
contract): blocks of a few bars, each with what the heads, the washes and the strobes play and how the heads move, and
single shots over them. Astra chooses; every cue is placed on what we measured: the beat grid, the kicks, the snares,
the notes of the hook.

What a lighting desk would guard is guarded here: a new block's colour comes in the dark (its first cue hits after a
short gap), a strobe never runs on for bars (half a bar at a time, only a build climbs through), a light and its
mirror image play together, and the flash limit, when one is set, holds for every light (`gap`; the strobes keep it
themselves, engine/strobing.py).

It gives `cues` (hits: engine/timecode.py plays them), `fades` (what is held), `strobes` (who strobes, from when to
when, how many notes per beat), `darks` (blackouts) and `motion`."""

from __future__ import annotations

import numpy as np

from amadeus.engine.timing import STRIKE
from amadeus.timecode import choreo
from amadeus.timecode import groove as groovelib
from amadeus.timecode import steps as steplib
from amadeus.timecode.reading import CLUB_COLOURS
from amadeus.timecode.scored import MOTION_S, smooth, steps

WHITE = (1.0, 1.0, 1.0)
GLOW, WASH_GLOW, PUMP = 0.35, 0.45, (0.12, 0.8)
BED = 0.3  # in a drop every head glows this much under whatever plays: a few lights on the hook's notes, dark between
# them, looked like the show had missed the drop (filmed, 29 December 2026)
HELD = ("solo", "glow", "beams")  # heads that only hold their light
SMALL_ROLES = ("intro", "break", "outro")  # …and here a melody they would hold through is for the featured heads only
TURNS_MORE = 1.25  # two voices take turns where that is this much more than the steps hear: else those play it all
FOLLOWED = 0.7  # a hook whose notes are this share of the melody is left to play as the score wrote it
FULL_ROLES = ("drop", "groove")  # the beat is on: a blackout or a solo here plays only where the music leaves a gap
GAP_BARS = 2.5  # a longer block of a drop is never a gap, however loud what surrounds it
HIT_NEAR, HIT_DB = 4, 5.5  # a written drop's hit is looked for this many beats away; this far under the drop is quiet
PICKUP_DB = 4.0  # …and what sounds before the written beat is the drop itself only when it is at most this far under it
BEAT_BED, BEAT_BEAMS = (0.75, BED), (1.0, 0.45)  # …and where nothing else in it marks the kick, that glow (or the beams
# it holds) does: this bright on every kick, down to this before the next
BEAT_FALL = 0.7  # over this much of a beat
BEAT_SHARE = 0.75  # only a kick on this many of the beats: anything else has a rhythm of its own
KICK_NEAR_S = 0.06
KICK_SHARE = 0.9  # a hard style's distorted kick hides from the detector: with fewer than this found, the grid plays it
# The Feel dial (0 Tranquil … 1 Epic: as written). Lower: a light is hit at most every so many beats, on the strongest
# places of the bar first, and lets go over more of the time to the next
TAME_BEATS = (0.0, 0.25, 0.5, 0.75, 1.0), (4.0, 2.0, 1.0, 0.5, 0.0)
TAME_HOLD, TAME_RELEASE = 0.2, 0.6
TAME_LEVEL = (0.0, 0.5), (0.4, 1.0)  # how bright a light that stays on is, against as written
TAME_QUIET = 0.5  # under this nothing strobes, and no head snaps
TAME_SPEED = 0.35  # the heads' sway at Tranquil, against as written
TAME_MOVES = {"snap": "wave", "cross": "sweep", "split": "wave", "circle": "sweep"}
# A rattle: a bar of the riff with this many notes (triplet pairs always). In a drop, the last two of every four such
# bars the main row of heads plays it against itself: its odd and its even heads in turn, every other light the kick
RATTLE_NOTES, RATTLE_ON, RATTLE_BARS = 10, (2, 3), 3  # (and only where it rattles for at least so many bars)
OPEN_S, OPEN_KICKS = 16.0, 0.3  # a song that opens this long, a kick on fewer beats than this: calm, a film score
LONG_S = 60.0  # drums that come in this late: a long intro, that starts with a glow and grows until they do
LONG_LEVEL, LONG_GROUPS = (0.6, 1.0), 0.3  # its light at first and at the end (of what the opening has); from this
# share of it on the groups join one by one, each swelling with a note of the melody…
LONG_BEATS = (8, 2)  # …this many beats apart at first and at the end
OPEN_FADE_S, OPEN_CLEAR_S = 2.4, 1.2  # its light changes this slowly; a new colour comes after this long going dark
OPEN_LEVELS = {"glow": 0.35, "beams": 0.65, "solo": 0.45}
OPEN_SWAY = (9.0, 4.0, 40.0)  # its heads: degrees across and up, and the beats one round of that takes
OPEN_RISE, OPEN_SINK = 2.0, -22.0  # …and how high and low they drift, a block long
CLEAR_S = 0.12  # a block's last cues are gone this long before the next one when its colour changes: in the dark
SAME_S = 0.001  # a block starts on its bar line, written in four decimals: times this close are the same moment
SNAP_S = 0.28  # the heads snap into a picture over this
LADDER = ((1.0, 8), (2.0, 4), (4.0, 2), (1e9, 1))  # bars left in the build → notes per beat
DROP_BURST_BEATS = 1.0
CHANT_ROLES = ("intro", "break", "groove")  # where a voice in a rhythm leads: a drop has its own sounds for that
BUZZ_FLASH_S = 0.1  # a buzzing stab is a strobe burst: on a dimmer a flash every so long, two DMX frames on, two off
BUZZ_HZ = 14.0  # …and this fast on a light with a strobe of its own
BUZZ_FLASHES = (2, 4)  # …at least, however short it sounds, and at most
BUZZING, BUZZ_STABS = 0.55, 12  # …where this share of the loose stabs in the song's drops buzz, of at least so many
MIN_BLOCK_BARS = 1
SHOT_BEATS = {"blackout": (0.25, 4.0), "white_hit": (0.25, 2.0), "burst": (0.5, 4.0), "solo": (0.5, 4.0)}
STEP_WAYS = {
    "chase": "walk",
    "run": "walk",
    "answer": "sides",
    "alternate": "sides",
    "kicks": "all",
    "bar": "all",
    "offbeats": "all",
    "strobe": "all",
}  # who plays a riff's steps, by the pattern the score chose
# The heads play low and wide over the crowd (degrees, for heads in a truss: the room keeps them out over the floor, and
# heads on the floor aim over the crowd instead); up is for the builds and the hit of a drop, so it means something.
PICTURES = ((46.0, -14.0), (-26.0, -16.0), (8.0, -22.0), (30.0, -12.0), (4.0, -18.0))  # snap: (fan, height)
CLIMB = (-20.0, 42.0)  # a build climbs from here to here, all its blocks as one
DROP_UP = (36.0, 30.0)  # (fan, height) of a drop's first bar, before the beams come down on the crowd
RISE, SINK = (-26.0, 4.0), (16.0, -24.0)  # rising and sinking outside a build


def struck(t: float, beats: np.ndarray, low: np.ndarray, fps: float) -> float:
    """Where the drop written at t really hits: the beat near it where the low end comes in and stays, when that is
    another one (the score names a bar, not a beat, and our bars can be a beat off). `low`: the low end in dB."""
    edges = (np.asarray(beats, float) * fps).astype(int)
    m = int(np.argmin(np.abs(beats - t))) if len(beats) else 0
    if m < HIT_NEAR + 2 or m + 3 * HIT_NEAR >= len(edges) or edges[m + 3 * HIT_NEAR] > len(low):
        return t
    of = {i: float(np.mean(low[edges[i] : max(edges[i + 1], edges[i] + 1)]))
          for i in range(m - HIT_NEAR - 2, m + 3 * HIT_NEAR)}  # fmt: skip
    drop = np.percentile([of[i] for i in range(m + HIT_NEAR, m + 3 * HIT_NEAR)], 75)
    there = drop - HIT_DB  # the drop is on
    comes = lambda i: of[i] >= there and max(of[i - 1], of[i - 2]) < there  # noqa: E731
    if of[m] < there:  # still quiet here: the first beat it stands
        late = next((i for i in range(m + 1, m + HIT_NEAR + 1) if comes(i) and of[i + 1] >= there), m)
        return float(beats[late]) if late != m else t
    if of[m] - of[m - 1] >= HIT_DB:  # this is the hit (what sounds before it is its pickup)
        return t
    early = m
    while early > m - HIT_NEAR and of[early - 1] >= drop - PICKUP_DB:
        early -= 1
    return float(beats[early]) if early < m and comes(early) else t


def _on_the_hit(blocks: list[dict], duration: float, beats: np.ndarray, low: np.ndarray, fps: float) -> None:
    """Every drop's first block to where the drop hits; a block that is over before it began goes."""
    for b in [b for a, b in zip(blocks, blocks[1:]) if b["role"] == "drop" and a["role"] != "drop"]:
        k = next(k for k, x in enumerate(blocks) if x is b)
        t = struck(b["t"], beats, low, fps)
        if t == b["t"] or t > (blocks[k + 1]["t"] if k + 1 < len(blocks) else duration) - 0.5:
            continue
        while k > 1 and blocks[k - 1]["t"] > t - 0.5 and blocks[k - 1]["role"] != "drop":
            blocks.pop(k - 1)
            k -= 1
        if blocks[k - 1]["t"] < t - 0.5:
            b["t"] = round(t, 4)


def align(r: dict, beats: np.ndarray, downbeats: np.ndarray, duration: float, pauses=(), low=None, fps=0.0) -> dict:
    """The blocks on our bar lines and the shots on our half beats, in order; a blackout beside a measured silence
    is that silence. A drop starts where the low end comes in (`low`, in dB at `fps`; None: on its bar line)."""
    blocks: list[dict] = []
    for b in sorted(r["blocks"], key=lambda b: b["start_s"]):
        t = float(downbeats[int(np.argmin(np.abs(downbeats - b["start_s"])))]) if len(downbeats) else b["start_s"]
        t = 0.0 if not blocks else t
        if blocks and t <= blocks[-1]["t"] + 0.1:  # two on one bar: the later one said
            t = blocks.pop()["t"]
        if t < duration - 0.5:
            blocks.append({**{k: v for k, v in b.items() if k != "start_s"}, "t": round(t, 4)})
    if low is not None and len(low):
        _on_the_hit(blocks, duration, np.asarray(beats, float), np.asarray(low, float), fps)
    for b, nxt in zip(blocks, [*blocks[1:], {"t": duration}]):
        b["end"] = nxt["t"]
    half = np.sort(np.concatenate([beats, (beats[:-1] + beats[1:]) / 2])) if len(beats) > 1 else beats
    shots: list[dict] = []
    for s in sorted(r["shots"], key=lambda s: s["t_s"]):
        if not 0 <= s["t_s"] < duration or not len(half):
            continue
        k = int(np.argmin(np.abs(half - s["t_s"])))
        t = float(half[k])
        beat = float(np.median(np.diff(beats)))
        lo, hi = SHOT_BEATS[s["do"]]
        end = t + float(np.clip(s["beats"], lo, hi)) * beat
        if s["do"] == "blackout":
            quiet = next(((a, b) for a, b in pauses if abs(a - s["t_s"]) < beat), None)
            if quiet:
                t, end = float(quiet[0]), float(quiet[1])
            drop = next((b["t"] for b in blocks if b["role"] == "drop" and t < b["t"] <= end + 0.6 * beat), None)
            end = drop if drop is not None else end  # (right up to the drop)
        if shots and t < shots[-1]["end"] - 0.02:
            shots[-1]["end"] = round(t, 4)
        shots.append({"t": round(t, 4), "end": round(min(end, duration), 4), "do": s["do"]})
    return {**{k: r[k] for k in ("story", "held_back", "hook")}, "blocks": blocks,
            "shots": [s for s in shots if s["end"] - s["t"] > 0.05]}  # fmt: skip


def held_back(r: dict, t: float) -> bool:
    """Is t in a drop the score plays without any strobes?"""
    blocks = r["blocks"]
    i = j = next((k for k in range(len(blocks) - 1, -1, -1) if blocks[k]["t"] <= t + SAME_S), 0)
    while i and blocks[i - 1]["role"] == "drop":
        i -= 1
    while j + 1 < len(blocks) and blocks[j + 1]["role"] == "drop":
        j += 1
    return blocks[i]["role"] == "drop" and all(x["strobes"] == "off" for x in blocks[i : j + 1])


class Writer:
    def __init__(self, r: dict, roles, families: list[dict], strobes: list[str], lanes: dict, beats, downbeats,
                 duration: float, gap: float, steps: steplib.Steps | None = None, quiet=None, grid=False,
                 drums: groovelib.Groove | None = None, melody: steplib.Steps | None = None,
                 leads=(), synth=None, drums_in=0.0, feel=1.0, row=()):  # fmt: skip
        """`quiet(a, b)`: does the music drop out between two times? (None: not measured, every shot plays.) `grid`: a
        style with a kick on every beat of its drops (hardstyle, hardcore). `drums`: the drums of a song that is about
        them (timecode/groove.py): wherever they play, the lights play them. `melody`, `leads`: the notes of the melody
        and where it leads (timecode/melody.py; `synth`: the part it is read from): there the heads play it and the
        other lights carry the beat; where nothing leads, the heads play the beat."""
        self.r, self.duration, self.feel = r, duration, feel
        self.gap = gap  # (with the dial down: longer, below)
        self.quiet, self.grid = quiet, grid
        self.groups = [list(g) for g in roles.groups]
        self.star = list(roles.featured) or (self.groups[-1] if self.groups else [])  # who plays a solo
        self.washes = [[i for u in families[f]["units"] for i in u] for f in roles.wash]
        beams = {i for g in self.groups for i in g}
        self.wash = [i for w in self.washes for i in w if i not in beams]
        self.all_heads = list(dict.fromkeys(i for g in self.groups for i in g))
        self.lamps, self.lanes = list(strobes), lanes
        self.beats, self.downbeats = np.asarray(beats, float), np.asarray(downbeats, float)
        self.beat = float(np.median(np.diff(self.beats))) if len(self.beats) > 1 else 0.5
        self.tame = float(np.interp(feel, *TAME_BEATS)) * self.beat
        self.gap = max(gap, self.tame - 0.06 * self.beat if self.tame else 0.0)
        steps_ = np.diff(self.beats)
        self.eighths = np.sort(np.concatenate([self.beats, self.beats[:-1] + steps_ / 2]))
        self.sixteenths = np.sort(np.concatenate([self.beats, *(self.beats[:-1] + steps_ * q / 4 for q in (1, 2, 3))]))
        self.steps = steps  # the riff as it was measured (timecode/steps.py)
        self.riff: list[tuple[float, float]] = []  # …and the bars where the lights play it note for note
        self.drums, self.melody, self.synth = drums, melody, synth
        self.triplets: list[tuple[float, float, steplib.Steps]] = []  # a riff in triplets: from, to, its notes
        self.row = list(row)  # the main heads (else pars) in one row, from one side of the stage to the other
        self.duels: list[tuple[float, float]] = []  # where its odd and even ones play against each other
        self.drums_in = drums_in  # when the drums start to play (0: from the start, or not measured)
        self.turns = None  # two voices that take turns (timecode/turns.py), and the bars that play them
        self.turn_bars: list[tuple[float, float]] = []
        self.buzz = False  # the hook of the drops is a stab that buzzes
        self.chant_bars: list[tuple[float, float]] = []  # a voice in a rhythm leads there
        self.leads = [(float(x), float(y)) for x, y in leads] if melody is not None and drums is None else []
        self.cues: list[dict] = []
        self.strobes: list[dict] = []
        self.darks: list[tuple[float, float]] = []
        self.holds: list[tuple[list[str], float, float, float, tuple]] = []  # lights, from, to, level, colour
        self.open_fades: list[dict] = []
        self.open_n = 0  # the first blocks, when the song opens without a beat
        self.beds: list[tuple] = []  # held, on the kick: lights, from, to, (on it, before the next), colour, kicks
        self.pumps: list[tuple[list[str], float, float, tuple]] = []

    # ------------------------------------------------------------ small parts

    @staticmethod
    def inside(ts, a: float, b: float) -> list[float]:
        ts = np.asarray(ts, float)
        return [float(t) for t in ts[(ts >= a - 0.02) & (ts < b - 0.03)]]

    def hit(self, ids, t: float, hold: float, rel: float, colour, end: float, lane: str = "club"):
        if not ids:
            return
        hold = max(min(hold, end - t - 0.02), 0.03)
        rel = max(min(rel, end - t - hold), 0.0)
        self.cues.append({"t": round(max(t, 0.0), 4), "ids": list(ids), "lv": STRIKE, "hold": round(hold, 4),
                          "rel": round(rel, 4), "c": [round(float(x), 3) for x in colour], "lane": lane})  # fmt: skip

    def strobe(self, ids, a: float, b: float, div: int, colour):
        if ids and b - a > 0.05:
            self.strobes.append({"ids": list(ids), "t": round(a, 4), "end": round(b, 4), "div": div,
                                 "c": [round(float(x), 3) for x in colour]})  # fmt: skip

    def kicks(self, a, b) -> list[float]:
        lane = self.lanes.get("kick")
        got = self.inside(lane.t, a, b) if lane is not None else []
        beats = self.inside(self.beats, a, b)
        if self.grid and beats and self._role(a) in FULL_ROLES:
            found = sum(any(abs(t - x) < KICK_NEAR_S for x in got) for t in beats)
            if found < KICK_SHARE * len(beats):
                return [t for t in beats if self.quiet is None or not self.quiet(t, t + self.beat)]
        return got if len(got) >= 0.4 * (b - a) / self.beat else beats

    def _role(self, t: float) -> str:
        return next((b["role"] for b in reversed(self.r["blocks"]) if b["t"] <= t + 0.05), "")

    def snares(self, a, b) -> list[float]:
        lane = self.lanes.get("snare")
        got = self.inside(lane.t, a, b) if lane is not None else []
        back = [t for k, t in enumerate(self.beats) if a - 0.02 <= t < b - 0.03 and self._in_bar(t) in (1, 3)]
        return got if len(got) >= 0.15 * (b - a) / self.beat else back

    def _in_bar(self, t: float) -> int:
        k = int(np.searchsorted(self.downbeats, t + 0.05)) - 1
        return int(round((t - self.downbeats[k]) / self.beat)) % 4 if k >= 0 else 0

    def hook(self, a, b) -> list[tuple[float, float, float]]:
        """The hook's notes here: (time, how long, 0..1 how high). None measured: the beat, else eighths."""
        if got := self.hook_notes(a, b):
            return got
        if self.beaten(a, b):
            return [(t, 0.3 * self.beat, (q % 4) / 3) for q, t in enumerate(self.kicks(a, b))]
        return [(t, 0.1, (q % 4) / 3) for q, t in enumerate(self.inside(self.eighths, a, b))]

    def beaten(self, a: float, b: float) -> bool:
        """Does a kick play the beat here?"""
        lane = self.lanes.get("kick")
        return lane is not None and len(self.inside(lane.t, a, b)) >= BEAT_SHARE * (b - a) / self.beat

    def hook_notes(self, a, b) -> list[tuple[float, float, float]]:
        name = self.r["hook"]["plays"]
        lane = self.lanes.get(name) if name != "none" else None
        if lane is None or not len(lane.t):
            lane = self.lanes.get("lead")
        if lane is not None and len(lane.t):
            t = np.asarray(lane.t, float)
            k = np.flatnonzero((t >= a - 0.02) & (t < b - 0.03))
            if len(k) >= (b - a) / self.beat / 4:
                pitch = np.asarray(lane.pitch, float)
                lo, hi = np.percentile(pitch, [5, 95])
                high = np.clip((pitch[k] - lo) / max(hi - lo, 1e-6), 0, 1)
                return [(float(x), float(d), float(h)) for x, d, h in zip(t[k], np.asarray(lane.dur, float)[k], high)]
        return []

    def ladder(self, ids, a: float, b: float, colour):
        """The strobe climbs towards the end of the build, however many blocks that is cut into. White at the top
        only for lights whose block is white: the score may be keeping it for later."""
        bar, at = 4 * self.beat, self.top
        for left, div in LADDER:
            lo = max(self.top - left * bar, a)
            self.strobe(ids, lo, min(at, b), div, colour)
            at = lo
            if lo <= a:
                break

    def bars(self, a, b) -> list[tuple[float, float]]:
        ds = self.inside(self.downbeats, a, b)
        ds = ds if ds and ds[0] - a < 0.1 else [a, *ds]
        return list(zip(ds, [*ds[1:], b]))

    # ------------------------------------------------------------ what each part plays

    def heads(self, b: dict, a: float, end: float):
        n, play, c, beat = len(self.groups), b["heads"], CLUB_COLOURS[b["accent"]], self.beat
        if not n or play == "dark":
            return
        every, walk = self.all_heads, list(range(n)) + list(range(n - 2, 0, -1))
        if self.melody is not None and self.drums is None and self.beaten(a, end):  # nothing leads: they play the beat
            idle = play in HELD and b["role"] in FULL_ROLES or play == "hook" and not self.hook_notes(a, end)
            if idle and (play not in ("beams", "glow") or b["role"] != "drop"):
                play = "kicks"
        if play in ("glow", "beams", "solo"):
            ids = self.star if play == "solo" else every
            if play == "beams" and self.on_the_kick(b, ids, a, end, BEAT_BEAMS, c):
                return
            self.holds.append((ids, a, end, GLOW if play == "glow" else 1.0, c))
        elif play == "bar":
            for x, y in self.bars(a, end):
                self.hit(every, x, 0.5 * beat, y - x - 0.7 * beat, c, end)
        elif play == "kicks":
            for t in self.kicks(a, end):
                self.hit(every, t, 0.25 * beat, 0.45 * beat, c, end)
        elif play == "offbeats":
            for t in self.inside(self.beats[:-1] + np.diff(self.beats) / 2, a, end):
                self.hit(every, t, 0.2 * beat, 0.25 * beat, c, end)
        elif play in ("answer", "alternate"):
            grid = self.beats if play == "answer" else self.eighths
            step = beat if play == "answer" else beat / 2
            half = max(n // 2, 1)
            sides = [self.groups[:half], self.groups[half:] or self.groups[:half]]
            if play == "alternate" or n == 1:
                sides = [self.groups[::2], self.groups[1::2] or self.groups[::2]]
            for k, t in enumerate(self.inside(grid, a, end)):
                if n > 1 or k % 2 == 0:
                    self.hit([i for g in sides[k % 2] for i in g], t, 0.5 * step, 0.35 * step, c, end)
        elif play in ("chase", "run"):
            grid, step = (self.beats, beat) if play == "chase" else (self.sixteenths, beat / 4)
            for k, t in enumerate(self.inside(grid, a, end)):
                if n > 1 or k % 2 == 0:
                    self.hit(self.groups[walk[k % len(walk)]], t, 0.8 * step, 0.8 * step, c, end)
        elif play == "hook":
            for t, dur, high in self.hook(a, end):
                g = self.groups[int(round(high * (n - 1)))]
                self.hit(g, t, float(np.clip(dur, 0.07, beat)), 0.12, c, end)
        elif play == "strobe":
            for x, y in self.bars(a, end):
                mid = min(x + 2 * beat, y)
                self.strobe(every, x, mid, 4, c)
                for t in self.kicks(mid, y):
                    self.hit(every, t, 0.25 * beat, 0.3 * beat, c, end)
        elif play == "ladder":
            self.ladder(every, a, end, c)

    def pars(self, b: dict, a: float, end: float):
        play, c, beat, ids = b["washes"], CLUB_COLOURS[b["colour"]], self.beat, self.wash
        if not ids or play == "dark":
            return
        if play == "glow":
            self.holds.append((ids, a, end, WASH_GLOW, c))
        elif play == "pump":
            self.pumps.append((ids, a, end, c))
        elif play == "kicks":
            for t in self.kicks(a, end):
                self.hit(ids, t, 0.2 * beat, 0.55 * beat, c, end)
        elif play == "offbeats":
            for t in self.inside(self.beats[:-1] + np.diff(self.beats) / 2, a, end):
                self.hit(ids, t, 0.2 * beat, 0.25 * beat, c, end)
        elif play == "snare":
            for t in self.snares(a, end):
                self.hit(ids, t, 0.15 * beat, 0.6 * beat, c, end)
        elif play == "hook":
            for t, dur, _ in self.hook(a, end):
                self.hit(ids, t, float(np.clip(dur, 0.07, beat)), 0.12, c, end)
        elif play == "strobe":
            for x, y in self.bars(a, end):  # (the other half of the bar from the heads')
                self.strobe(ids, min(x + 2 * beat, y), y, 4, c)
                for t in self.kicks(x, min(x + 2 * beat, y)):
                    self.hit(ids, t, 0.2 * beat, 0.4 * beat, c, end)
        elif play == "ladder":
            self.ladder(ids, a, end, c)

    def flashes(self, b: dict, a: float, end: float):
        play = b["strobes"]
        if not self.lamps or play == "off":
            return
        if play == "bar":
            for x, _ in self.bars(a, end):
                self.strobe(self.lamps, x, min(x + self.beat, end), 4, WHITE)
        elif play in ("snare", "hook"):
            for t in self.snares(a, end) if play == "snare" else [q[0] for q in self.hook(a, end)]:
                self.hit(self.lamps, t, 0.06, 0.0, WHITE, end, "impact")
        elif play == "phrase":
            bars = self.bars(a, end)
            for x, y in bars[3::4] or bars[-1:]:  # (a short block: its last bar)
                self.strobe(self.lamps, x, y, 4, WHITE)
        elif play == "ladder":
            self.ladder(self.lamps, a, end, WHITE)

    def bed(self, b: dict, a: float, end: float):
        """A drop stays a drop: under its pattern the whole rig glows, so between two notes it dims, never goes out."""
        ids = self.all_heads or self.wash
        if b["role"] != "drop" or not ids or b["heads"] in ("beams", "glow") and self.all_heads:
            return
        c = CLUB_COLOURS[b["accent" if self.all_heads else "colour"]]
        spans = [(a, end)]
        if self.quiet is not None and end - a < GAP_BARS * 4 * self.beat and self.quiet(a, end):
            # the drums and the bass drop out here: dark with them, and back on every beat they are there (dubstep)
            edges = [a, *(t for t in self.inside(self.beats, a, end) if t > a + 0.1), end]
            spans = [(x, y) for x, y in zip(edges, edges[1:]) if y - x > 0.1 and not self.quiet(x, y)]
        for x, y in spans:
            if not self.on_the_kick(b, ids, x, y, BEAT_BED, c):
                self.holds.append((ids, x, y, BED, c))

    def on_the_kick(self, b: dict, ids: list[str], a: float, end: float, levels: tuple[float, float], c) -> bool:
        """What is held in a drop falls and comes back with every kick, where the block has nothing else that does (its
        heads play the melody) and the score holds the strobes back all through that drop: a drop you can't see the
        beat of looks like it was missed."""
        if b["role"] != "drop" or b["heads"] not in ("hook", "run", "beams", "glow") or not held_back(self.r, b["t"]):
            return False
        kicks, lane = self.kicks(a, end), self.lanes.get("kick")
        heard = kicks if self.grid else self.inside(lane.t, a, end) if lane is not None else []  # (no kick: no pulse)
        if len(heard) < BEAT_SHARE * (end - a) / self.beat:
            return False
        self.beds.append((ids, a, end, levels, c, kicks))
        return True

    def drowned(self, shot: dict) -> bool:
        """A blackout or a solo while the drop pounds on: it would look like the lights failed."""
        if self.quiet is None or shot["do"] not in ("blackout", "solo"):
            return False
        b = next((b for b in self.r["blocks"] if b["t"] - SAME_S <= shot["t"] < b["end"] - SAME_S), None)
        nxt = next((x for x in self.r["blocks"] if b and abs(x["t"] - b["end"]) < SAME_S), None)
        lands = nxt and nxt["role"] == "drop" and b["role"] != "drop" and shot["end"] > b["end"] - self.beat / 2
        return bool(b and b["role"] in FULL_ROLES and not lands and not self.quiet(shot["t"], shot["end"]))

    # ------------------------------------------------------------ the whole show

    def write(self) -> dict:
        blocks = self.r["blocks"]
        if self.feel < TAME_QUIET:
            for b in blocks:
                b["move"], b["strobes"] = TAME_MOVES.get(b["move"], b["move"]), "off"
        if self.steps is not None:
            if "kick" in self.lanes:
                self.steps = self.steps.with_kicks(self.lanes["kick"].t, self.beat)
            if self.drums is None:
                self.find_riff()
        if self.leads or (self.synth is not None and self.synth.more and self.drums is None):
            self.find_melody()
        if self.synth is not None and self.drums is None:
            self.find_turns()
            self.find_chants()
            self.find_buzz()
        self.find_duels()
        if self.drums is not None:
            self.riff = self.drum_runs()
            self.r["drums"] = [[round(x, 3), round(y, 3)] for x, y in self.riff]
            self.r["fills"] = [[round(x, 3), round(y, 3)] for x, y in self.drums.fills]
        self.tops = [b["end"] for b in blocks]  # where a build's strobe is heading: the end of its last block
        for k in range(len(blocks) - 2, -1, -1):
            climbs = [any(x[p] == "ladder" for p in ("heads", "washes", "strobes")) for x in blocks[k : k + 2]]
            if all(climbs):
                self.tops[k] = self.tops[k + 1]
        self.open_n = self.opening()
        opened = blocks[self.open_n - 1]["end"] if self.open_n else 0.0
        self.r["opening"] = round(opened, 4)
        if self.open_n:
            self.open_calm(blocks[: self.open_n])
            if opened >= LONG_S:
                self.open_long(opened)
        every = [*self.all_heads, *self.wash]
        for k, (b, nxt) in enumerate(zip(blocks, [*blocks[1:], None])):
            if k < self.open_n:
                continue
            self.top = self.tops[k]
            a = b["t"]
            end, wash_end = (b["end"] - (CLEAR_S if nxt and nxt[c] != b[c] else 0.0) for c in ("accent", "colour"))
            if b["role"] == "drop" and (k == 0 or blocks[k - 1]["role"] != "drop"):
                # the landing: everything at once, white and with the strobes only where the block has them (what the
                # score holds back for a later drop isn't given away here)
                white = "white" in (b["colour"], b["accent"])
                for ids, name, until in ((self.all_heads, "accent", end), (self.wash, "colour", wash_end)):
                    if ids:
                        c = WHITE if white else CLUB_COLOURS[b[name]]
                        self.hit(ids, a, 0.35 * self.beat, 0.5 * self.beat, c, until, "impact")
                if white or b["strobes"] != "off":
                    self.strobe(self.lamps, a, a + DROP_BURST_BEATS * self.beat, 8, WHITE)
            at = a
            held = self.drums is None and b["heads"] in ("dark", "solo")  # (a solo gives way to the melody only)
            for x, y in [*self._riffs(a, end, only_melody=held), (end, end)]:
                if x - at > 0.1:
                    self.bed(b, at, x)
                    self.heads(b, at, x)
                    self.pars(b, at, wash_end if x == end else x)
                    self.flashes(b, at, x)
                if y > x and self.drums is not None:
                    self.play_drums(k, b, x, y)
                elif y > x:
                    for p, q, plays in self._parts(x, y):
                        for u, v, duel in self._cut(p, q):
                            (self.play_duel if duel else plays)(b, u, v)
                at = y
        solos = []
        for s in self.r["shots"]:
            a, end = s["t"], s["end"]
            if a < opened - self.beat:
                continue  # (nothing blinks in a calm opening)
            if s["do"] in ("blackout", "solo") and any(
                x - 0.05 <= a < y - 0.05 for x, y in [*self.riff, *self.leads]
            ):
                continue  # (either would swallow the riff's notes, and between them it is dark already)
            elif self.drowned(s):
                continue
            elif s["do"] == "blackout":
                self.darks.append((a, end))
            elif s["do"] == "white_hit" and self.drums is not None and self._riffs(a, end):
                continue  # (the drums' own hits are what flashes)
            elif s["do"] == "white_hit":
                self.hit(every, a, 0.3 * self.beat, max(end - a, 0.4), WHITE, end + self.beat, "impact")
                self.strobe(self.lamps, a, a + 0.5 * self.beat, 8, WHITE)
            elif s["do"] == "burst" and self._riffs(a, end):
                continue  # (a strobe over the riff would hide its notes)
            elif s["do"] == "burst":
                self.strobe([*every, *self.lamps], a, end, 8 if end - a <= 2 * self.beat else 4, WHITE)
            elif s["do"] == "solo" and self.groups:
                solos.append((a, end, self.star))
        fades = [*self.open_fades, *self._fades()]
        strobes = self.strobes if self.feel >= TAME_QUIET else []
        lanes = {"cues": self._spaced(), "fades": fades, "strobes": strobes, "solos": [
            {"t": a, "end": b, "ids": ids, "c": list(self._accent(a))} for a, b, ids in solos]}  # fmt: skip
        return {**lanes, "darks": [[a, b] for a, b in self.darks], "motion": self.motion(), "looks": [],
                "table": [], "moods": [[0.0, 0]]}  # fmt: skip

    def opening(self) -> int:
        """How many blocks the song opens with before its beat: a film score's choir and strings, not a club intro."""
        lane, n = self.lanes.get("kick"), 0
        if self.drums_in >= LONG_S:  # no drums for a minute: that is the intro, whatever its parts are called
            for b in self.r["blocks"]:
                if b["role"] == "drop" or b["end"] > self.drums_in + self.beat * 4:
                    break
                b["role"] = "intro"
                n += 1
            if n:
                return n
        for b in self.r["blocks"]:
            if b["role"] not in ("intro", "break"):
                break
            n += 1
        end = self.r["blocks"][n - 1]["end"] if n else 0.0
        if lane is None or n == len(self.r["blocks"]) or end < OPEN_S:
            return 0
        return n if len(self.inside(lane.t, 0.0, end)) < OPEN_KICKS * end / self.beat else 0

    def open_calm(self, blocks: list[dict]):
        """The opening's light: every change a slow fade, a new colour out of the dark, nothing that blinks."""
        rest = [i for i in self.all_heads if i not in set(self.star)]
        parts = (self.star, "heads", "accent"), (rest, "heads", "accent"), (self.wash, "washes", "colour")
        for ids, part, colour in parts:
            keys: list[list[float]] = []
            was, tint = 0.0, None
            for b in blocks if ids else []:
                play, c, a = b[part], CLUB_COLOURS[b[colour]], b["t"]
                lv = 0.0 if play == "dark" or (play == "solo" and ids is rest) else OPEN_LEVELS.get(play, GLOW)
                fade = min(OPEN_FADE_S, 0.6 * (b["end"] - a))
                if tint is not None and tuple(tint) != tuple(c) and was > 0:
                    out = min(OPEN_CLEAR_S, fade / 2)
                    keys += [
                        [a, was, *tint],
                        [a + out, 0.0, *tint],
                        [a + out + 0.02, 0.0, *c],
                        [a + out + fade, lv, *c],
                    ]
                else:
                    keys += [[a, was, *c], [a + fade, lv, *c]]
                was, tint = lv, c
            if keys:
                end = blocks[-1]["end"]
                keys = [k for k in keys if k[0] < end - 1.0]
                keys += [[end - 0.9, was, *tint], [end, 0.0, *tint]]
                rows = [[round(float(x), 4) for x in k] for k in keys]
                self.open_fades.append({"ids": list(ids), "keys": rows})

    def open_long(self, end: float):
        """A long intro grows with the song: its glow starts low and comes up, and further on the groups swell softly
        with a note of the melody, one group after the other, ever more often."""
        for f in self.open_fades:
            f["keys"] = [
                [t, round(lv * float(np.interp(t / end, (0, 1), LONG_LEVEL)), 4), *c] for t, lv, *c in f["keys"]
            ]
        notes = self.melody if self.melody is not None else self.steps
        at = [q[0] for q in notes.within(LONG_GROUPS * end, end - 2 * self.beat)] if notes is not None else []
        free, k = 0.0, 0
        for t in at:
            if t < free or not self.groups:
                continue
            share = (t / end - LONG_GROUPS) / (1 - LONG_GROUPS)
            gap = float(np.interp(share, (0, 1), LONG_BEATS)) * self.beat
            b = next(b for b in reversed(self.r["blocks"]) if b["t"] <= t + 0.02)
            colour = CLUB_COLOURS[b["accent"]]
            keys = [[t - 0.05, 0.0], [t + 0.15 * gap, 0.4 + 0.5 * share], [t + 0.9 * gap, 0.0]]
            rows = [[round(x, 4), round(lv, 4), *(round(float(c), 4) for c in colour)] for x, lv in keys]
            self.open_fades.append({"ids": list(self.groups[k % len(self.groups)]), "keys": rows})
            free, k = t + gap, k + 1

    def find_riff(self):
        """The bars whose drop is a riff of steps and stutters: whatever pattern the score chose there, its lights
        play the notes themselves. Where the score asks for the steps, they play in any bar that has them."""
        run: list[tuple[float, float]] = []
        for b in [*self.r["blocks"], None]:
            if b is not None and b["role"] == "drop":
                run += self.bars(b["t"], b["end"])
            elif run:
                self.steps, got = steplib.riffs(self.steps, run)
                own = self.synth.triplets(got) if self.synth is not None and got and self.steps.moving else None
                if own is not None:
                    self.triplets += [(x, y, own) for x, y in got]
                self.riff += got
                run = []
        self.r["riff"] = [[round(x, 3), round(y, 3)] for x, y in self.riff]  # (the apps say so: reading.shown)

    def _riffs(self, a: float, end: float, only_melody=False) -> list[tuple[float, float]]:
        """The stretches of a block that play the riff (or the drums, in a song that is about them)."""
        out: list[tuple[float, float]] = []
        for x, y in sorted([*(() if only_melody else self.riff), *self.leads]):
            x, y = max(x, a), min(y, end)
            if y - x > 0.1:
                out = [*out[:-1], (out[-1][0], y)] if out and x - out[-1][1] < 0.05 else [*out, (x, y)]
        return out

    def _parts(self, a: float, end: float) -> list[tuple]:
        """Such a stretch, cut where the riff and the melody take over from each other: (from, to, who plays it)."""
        out: list[list] = []
        spans = [(x, y, 0) for x, y in self.riff]
        spans += [(x, y, 2 if (x, y) in self.turn_bars else 3 if (x, y) in self.chant_bars else 1)
                  for x, y in self.leads]  # fmt: skip
        for x, y, how in sorted(spans):
            x, y = max(x, a), min(y, end)
            if y - x > 0.1:
                if out and out[-1][2] == how and x - out[-1][1] < 0.05:
                    out[-1][1] = y
                else:
                    out.append([x, y, how])
        plays = (self.note_for_note, self.play_melody, self.play_turns, self.play_chant)
        return [(x, y, plays[how]) for x, y, how in out]

    def note_for_note(self, b: dict, a: float, end: float):
        """The riff: each step on heads of its own, a stutter jumping between the halves, a boom on everything; the
        washes on the booms and stutters, the strobe lights too when the score has them out."""
        for x, y, own in self.triplets:
            if x < end - 0.1 and y > a + 0.1:
                self.pluck(b, max(a, x), min(end, y), own)
        if any(x < end - 0.1 and y > a + 0.1 for x, y, _ in self.triplets):
            return
        way = STEP_WAYS.get(b["heads"], "pitch")
        heads, washes = (CLUB_COLOURS[b[c]] for c in ("accent", "colour"))
        for q in steplib.play(self.steps, a, end, self.groups or [self.wash], self.beat, way):
            if self.groups:
                self.hit(q["who"], q["t"], q["hold"], q["rel"], heads, end, "steps")
            if self.wash and (q["what"] != "step" or not self.groups):
                self.hit(self.wash, q["t"], q["hold"], q["rel"], washes, end, "steps")
            if self.lamps and b["strobes"] != "off" and q["what"] != "step":
                self.hit(self.lamps, q["t"], min(q["hold"], 0.06), 0.0, WHITE, end, "impact")

    def find_melody(self):
        """Where the melody leads and the score's own pattern doesn't already play it, bar by bar: in the drops, and
        elsewhere where the score gives the heads the riff."""
        t = self.melody.t
        out: list[tuple[float, float]] = []
        more = self.synth.more if self.synth is not None else []
        riff = False  # a build goes on with the riff its break brought in, whatever figure it is given (FTS, 0:56)
        for b in self.r["blocks"]:
            calls = b["heads"] == "hook" or riff and b["role"] == "build" and b["heads"] not in HELD
            riff = calls and b["role"] in ("break", "build")
            if b["heads"] in ("dark", "ladder") or not (calls or b["role"] == "drop"):
                continue  # (what a build holds back, or a groove plays another way, is meant so: Animals)
            for x, y in self.bars(b["t"], b["end"]):
                leads = [*self.leads, *more] if b["role"] == "drop" else self.leads
                if not any(p - 0.05 <= x and y <= q + 0.05 for p, q in leads):
                    continue
                if any(p < y - 0.1 and q > x + 0.1 for p, q in self.riff):
                    continue  # (that plays every note as it is)
                notes = t[(t >= x - 0.03) & (t < y - 0.03)]
                lane = np.array([q[0] for q in self.hook_notes(x, y)]) if b["heads"] == "hook" else np.zeros(0)
                if len(lane) and np.mean([np.abs(lane - q).min() < 0.04 for q in notes] or [0]) >= FOLLOWED:
                    continue
                out.append((x, y))
        self.leads = out
        self.r["melody"] = [[round(x, 3), round(y, 3)] for x, y in out]

    def play_melody(self, b: dict, a: float, end: float):
        """The heads play the melody, note for note; the other lights carry what goes on under it."""
        groups, c = self.groups, CLUB_COLOURS[b["accent"]]
        small = b["role"] in SMALL_ROLES and b["heads"] in HELD
        if small and self.star:
            groups = [self.star]
        under = []
        if not self.wash and not small and len(groups) > 1:  # (no other lights: the last group is the beat)
            under = [i for i in groups[-1] if i not in {x for g in groups[:-1] for x in g}]
            groups = groups[:-1] if under else groups
        way = STEP_WAYS.get(b["heads"], "pitch")
        way = "pitch" if way == "all" and len(groups) > 1 else way
        got = steplib.play(self.melody, a, end, groups or [self.wash], self.beat, way)
        buzzes = self.buzz and self._can_buzz(b)
        for k, q in enumerate(got):
            if buzzes and q["what"] == "boom":
                self.burst(q, (got[k + 1]["t"] if k + 1 < len(got) else end) - q["t"], c, end)
            else:
                self.hit(q["who"], q["t"], q["hold"], q["rel"], c, end, "steps")
        beat = self.beaten(a, end)
        if groups:
            washes = b["washes"]
            if beat and washes in ("hook", "glow", "dark") and b["role"] in (*FULL_ROLES, "build"):
                washes = "kicks"
            self.pars({**b, "washes": "snare" if washes == "hook" else washes}, a, end)
        for t in self.kicks(a, end) if beat and under else ():
            self.hit(under, t, 0.25 * self.beat, 0.45 * self.beat, CLUB_COLOURS[b["colour"]], end)
        self.flashes({**b, "strobes": "snare" if b["strobes"] == "hook" else b["strobes"]}, a, end)

    def find_buzz(self):
        """Is the hook of this song's drops a loose stab that buzzes? Then every one of them is a burst; one here and
        there in another riff doesn't."""
        stabs = []
        for b in self.r["blocks"]:
            for x, y in self._riffs(b["t"], b["end"], only_melody=True) if self._can_buzz(b) else ():
                for p, q, plays in self._parts(x, y):
                    if plays == self.play_melody:
                        got = steplib.play(self.melody, p, q, [[]], self.beat)
                        stabs += [s for s in got if s["what"] == "boom"]
        if len(stabs) >= BUZZ_STABS:
            self.buzz = float(np.mean([self.synth.buzzes(q["t"], q["hold"]) for q in stabs])) >= BUZZING

    def _can_buzz(self, b: dict) -> bool:
        """In a drop, with the dial up and no flash limit that forbids it."""
        return b["role"] == "drop" and self.synth is not None and not self.tame and self.gap <= BUZZ_FLASH_S

    def burst(self, q: dict, room: float, colour, end: float):
        """A stab that buzzes, seen as it sounds: all its lights strobe together from its first moment for as long as
        it sounds, and it is dark until the next one. (On a set without strobes it is one hit.)"""
        n = int(np.clip(round(q["hold"] / BUZZ_FLASH_S), *BUZZ_FLASHES))
        n = max(min(n, int(0.7 * room / BUZZ_FLASH_S)), 1)
        for_s = (n - 0.5) * BUZZ_FLASH_S
        self.hit(q["who"], q["t"], for_s, 0.0, colour, end, "steps")
        self.strobes.append({"ids": list(q["who"]), "t": round(q["t"], 4), "end": round(min(q["t"] + for_s, end), 4),
                             "hz": [[round(q["t"], 4), BUZZ_HZ]], "div": 4, "own": True,
                             "c": [round(float(x), 3) for x in colour]})  # fmt: skip

    def find_chants(self):
        """The bars where a voice in a rhythm is what you would clap along to, and nothing else leads yet."""
        for b in self.r["blocks"]:
            goes_on = b["role"] == "build" and (b["heads"] == "hook" or self.chant_bars
                                                and abs(self.chant_bars[-1][1] - b["t"]) < 0.05)  # fmt: skip
            if b["heads"] in ("dark", "ladder") or not (b["role"] in CHANT_ROLES or goes_on):
                continue
            for x, y in self.bars(b["t"], b["end"]):
                here = any(p - 0.05 <= x and y <= q + 0.05 for p, q in self.synth.chants)
                if here and not any(p < y - 0.1 and q > x + 0.1 for p, q in [*self.riff, *self.leads]):
                    self.chant_bars.append((x, y))
        self.leads = sorted([*self.leads, *self.chant_bars])
        self.r["chants"] = [[round(x, 3), round(y, 3)] for x, y in self.chant_bars]

    def play_chant(self, b: dict, a: float, end: float):
        """Each syllable on one side of the heads, the next on the other, dark between; the other lights the kick."""
        heads, washes = (CLUB_COLOURS[b[c]] for c in ("accent", "colour"))
        _, halves, under = self.sides()
        for k, q in enumerate(steplib.play(self.synth.chant, a, end, [[]], self.beat)):
            self.hit(halves[k % 2], q["t"], q["hold"], q["rel"], heads, end, "steps")
        if self.groups and under:
            for t in self.kicks(a, end) if self.beaten(a, end) else ():
                self.hit(under, t, 0.22 * self.beat, 0.35 * self.beat, washes, end)

    def drum_runs(self) -> list[tuple[float, float]]:
        """The stretches where the drums play, from bar line to bar line."""
        out: list[tuple[float, float]] = []
        for x, y in self.drums.bars if self.drums is not None else ():
            out = [*out[:-1], (out[-1][0], y)] if out and x - out[-1][1] < 0.05 else [*out, (x, y)]
        return out

    def play_drums(self, n: int, b: dict, a: float, end: float):
        """Boom and clap: each has lights of its own, so the pattern is seen as it is heard, and it is dark between.
        In every other block (`n`) the two change places. A fill is for everything there is: each of its hits, the dark
        where the drums stop, and the hit that brings the beat back."""
        beat, white = self.beat, self.lamps and b["strobes"] != "off"
        heads, washes = (CLUB_COLOURS[b[c]] for c in ("accent", "colour"))
        groups = self.groups
        low, high = [i for g in groups[1::2] for i in g], [i for g in groups[::2] for i in g]
        if len(groups) < 2:  # (one group: the washes are the boom, or the same lights play both)
            low, high = [] if self.wash else self.all_heads, self.all_heads
        wash = [[i for i in w if i in set(self.wash)] for w in self.washes]
        under, over = [i for w in wash[::2] for i in w], [i for w in wash[1::2] for i in w]
        if len(groups) > 1 and n % 2:
            low, high, under, over = high, low, over or under, under if over else []
        got = self.drums.within(a, end)
        for k, (t, boom, clap, _) in enumerate(got):
            room = (got[k + 1][0] if k + 1 < len(got) else end) - t
            fill = any(x - 0.03 <= t < y - 0.03 for x, y in self.drums.fills)
            lands = any(abs(t - y) < 0.06 for _, y in self.drums.fills)
            if fill or lands:
                hold = min(0.3 * beat, 0.45 * room)
                rel = min(0.9 * beat if lands else 0.4 * beat, room - hold - 0.03)
                self.hit(self.all_heads, t, hold, rel, heads, end, "impact")
                self.hit(self.wash, t, hold, rel, WHITE, end, "impact")
                self.hit(self.lamps, t, min(hold, 0.08), 0.0, WHITE, end, "impact")
                continue
            if boom:
                for ids, c in ((low, heads), (under, washes)):
                    self.hit(ids, t, 0.28 * beat, 0.4 * beat, c, end, "drums")
            if clap and not (boom and high == low):
                for ids, c in ((high, heads), (over if high else under, washes if high else WHITE)):
                    self.hit(ids, t, 0.14 * beat, 0.3 * beat, c, end, "drums")
                if white and not boom:
                    self.hit(self.lamps, t, 0.05, 0.0, WHITE, end, "drums")

    def find_turns(self):
        """The bars of the drops where two voices take turns, outside what plays note for note already."""
        down = [float(t) for t in self.downbeats]
        self.turns = self.synth.turns(list(zip(down, down[1:])))
        for b in self.r["blocks"]:
            if b["role"] != "drop" or b["heads"] in ("dark", "ladder"):
                continue
            for x, y in self.bars(b["t"], b["end"]):
                here = any(p - 0.05 <= x and y <= q + 0.05 for p, q in self.turns.spans)
                riff = any(p < y - 0.1 and q > x + 0.1 for p, q in self.riff)
                more = len(self.turns.within(x, y)) >= TURNS_MORE * len(self.melody.within(x, y))
                if here and more and not riff:
                    self.turn_bars.append((x, y))
        self.leads = [q for q in self.leads if not any(q[0] < y - 0.1 and q[1] > x + 0.1 for x, y in self.turn_bars)]
        self.leads = sorted([*self.leads, *self.turn_bars])
        self.r["turns"] = [[round(x, 3), round(y, 3)] for x, y in self.turn_bars]

    def _notes(self, a: float, end: float) -> list:
        """The riff's notes there: its triplets, the melody where that leads, else the steps."""
        for x, y, own in self.triplets:
            if x < end - 0.1 and y > a + 0.1:
                return own.within(a, end)
        leads = self.melody is not None and any(x < end - 0.1 and y > a + 0.1 for x, y in self.leads)
        notes = self.melody if leads else self.steps
        return notes.within(a, end) if notes is not None else []

    def find_duels(self):
        """The bars where the row of heads plays a rattle against itself: a change from the groups playing it."""
        if len(self.row) < 4 or self.drums is not None or self.feel < TAME_QUIET:
            return
        run: list[tuple[float, float]] = []
        spans = [*self.riff, *(q for q in self.leads if q not in self.turn_bars and q not in self.chant_bars)]
        for x, y in [*self.bars(0.0, self.duration), (self.duration, self.duration)]:
            mine = any(a - 0.05 <= x and y <= end + 0.05 for a, end in spans) and self._role(x) == "drop"
            three = any(a < y - 0.1 and end > x + 0.1 for a, end, _ in self.triplets)
            if y > x and mine and (three or len(self._notes(x, y)) >= RATTLE_NOTES):
                run.append((x, y))
                continue
            if len(run) >= RATTLE_BARS:
                self.duels += [q for k, q in enumerate(run) if k % 4 in RATTLE_ON]
            run = []
        self.r["duels"] = [[round(x, 3), round(y, 3)] for x, y in self.duels]

    def _cut(self, a: float, end: float) -> list[tuple[float, float, bool]]:
        """A stretch of the riff, cut where the row plays it against itself: (from, to, whether it does)."""
        out, at = [], a
        for x, y in self.duels:
            x, y = max(x, a), min(y, end)
            if y - x > 0.1:
                out += [(at, x, False)] if x - at > 0.1 else []
                out, at = [*out, (x, y, True)], y
        return [*out, (at, end, False)] if end - at > 0.1 else out

    def play_duel(self, b: dict, a: float, end: float):
        """1, 3, 5, 7 against 2, 4, 6, 8: each note on the other half of the row, dark in between; the rest of the
        rig is the kick."""
        heads, washes = (CLUB_COLOURS[b[c]] for c in ("accent", "colour"))
        halves, got = (self.row[::2], self.row[1::2]), self._notes(a, end)
        for k, (t, *_) in enumerate(got):
            room = (got[k + 1][0] if k + 1 < len(got) else end) - t
            hold = min(0.55 * room, 0.2 * self.beat)
            self.hit(halves[k % 2], t, hold, min(0.35 * room, 0.12 * self.beat), heads, end, "steps")
        mine = set(self.row)
        rest = [i for i in dict.fromkeys([*self.all_heads, *self.wash]) if i not in mine]
        for t in self.kicks(a, end) if rest else ():
            self.hit(rest, t, 0.22 * self.beat, 0.35 * self.beat, washes, end)
        self.flashes({**b, "strobes": "snare" if b["strobes"] == "hook" else b["strobes"]}, a, end)

    def sides(self) -> tuple[list[list[str]], list[list[str]], list[str]]:
        """The groups that play a figure, the same lights as two sides, and the others, that carry the kick."""
        groups, under = self.groups, self.wash
        if not under and len(groups) > 1:
            under = [i for i in groups[-1] if i not in {x for g in groups[:-1] for x in g}]
            groups = groups[:-1] if under else groups
        groups = groups or [self.wash]
        halves: list[list[str]] = [[], []]  # as many lights on either side; a light in two groups goes with the first
        for g in sorted(groups, key=len, reverse=True):
            side = min(halves, key=len)
            side += [i for i in g if i not in halves[0] and i not in halves[1]]
        return groups, halves if halves[1] else [halves[0], halves[0]], under

    def play_turns(self, b: dict, a: float, end: float):
        """The high voice on one side of the heads, the low one that answers on the other, in the other colour: the
        light turns as often as the sound does. The other lights carry the kick."""
        heads, washes = (CLUB_COLOURS[b[c]] for c in ("accent", "colour"))
        _, halves, under = self.sides()
        got = self.turns.within(a, end)
        for k, (t, high) in enumerate(got):
            room = (got[k + 1][0] if k + 1 < len(got) else end) - t
            hold = min(0.45 * room, 0.3 * self.beat)
            rel = max(min(0.45 * room, 0.4 * self.beat), 0.02)
            self.hit(halves[0 if high else 1], t, hold, rel, heads if high else washes, end, "steps")
        if self.groups and under:
            for t in self.kicks(a, end):
                self.hit(under, t, 0.22 * self.beat, 0.35 * self.beat, washes, end)
        self.flashes({**b, "strobes": "snare" if b["strobes"] == "hook" else b["strobes"]}, a, end)

    def pluck(self, b: dict, a: float, end: float, own: steplib.Steps):
        """A riff in triplets lives in the gaps between the kicks (kick, da-da, kick, da-da): the heads play the synth's
        notes only, the first and the second of a pair on different heads, and the other lights the kick. Quick soft
        notes between them run through the groups one by one, small beside the riff's own."""
        beat = self.beat
        heads, washes = (CLUB_COLOURS[b[c]] for c in ("accent", "colour"))
        groups, halves, under = self.sides()
        got = own.within(a, end)
        big = [q[0] for q in got if q[3] >= 1.0]
        last, side, small = -9.0, 0, 0
        for k, (t, _, _, vel) in enumerate(got):
            room = (got[k + 1][0] if k + 1 < len(got) else end) - t
            if vel >= 1.0:
                side = 1 - side if t - last < 0.42 * beat else 0  # (a pause starts the figure again)
                last = t
                after = next((x for x in big if x > t + 0.01), end) - t
                hold = min(0.2 * beat, 0.5 * after)
                self.hit(halves[side], t, hold, min(0.2 * beat, after - hold - 0.03), heads, end, "steps")
            elif len(groups) > 1:
                free = [g for g in groups if not set(g) & set(halves[side])] or groups
                self.hit(free[small % len(free)], t, min(0.03, 0.4 * room), 0.02, heads, end, "steps")
                small += 1
        if self.groups and under:
            for t in self.kicks(a, end):
                self.hit(under, t, 0.22 * beat, 0.35 * beat, washes, end)
        self.flashes({**b, "strobes": "snare" if b["strobes"] == "hook" else b["strobes"]}, a, end)

    def _accent(self, t: float):
        return CLUB_COLOURS[next((b for b in reversed(self.r["blocks"]) if b["t"] <= t), self.r["blocks"][0])["accent"]]

    def _place(self, t: float) -> int:
        """With the dial down: how strong a place in the bar this is, the strongest first (0 for all otherwise)."""
        if not self.tame or not len(self.beats):
            return 0
        for k, ts in enumerate((self.downbeats, self.beats[::2], self.beats, self.eighths)):
            if len(ts) and np.min(np.abs(ts - t)) < 0.05:
                return k
        return 4

    def _spaced(self) -> list[dict]:
        """The cues in time, no light hit again within the flash limit's gap (the impacts go first), and each let go
        before the next on the same light: every hit is seen."""
        taken: dict[str, list[float]] = {}
        out = []
        for c in sorted(self.cues, key=lambda c: (c["lane"] != "impact", self._place(c["t"]), c["t"])):
            free = [i for i in c["ids"] if all(abs(t - c["t"]) >= self.gap - 1e-6 for t in taken.get(i, ())[-400:])]
            if free:
                for i in free:
                    taken.setdefault(i, []).append(c["t"])
                out.append({**c, "ids": free})
        out = sorted(choreo.own_cues(out, self.star), key=lambda c: c["t"])
        for c in out if self.tame else ():
            c["hold"] = round(max(c["hold"], TAME_HOLD * self.tame), 4)
            c["rel"] = round(max(c["rel"], TAME_RELEASE * self.tame), 4)
        last: dict[str, dict] = {}
        for c in out:
            for i in c["ids"]:
                p = last.get(i)
                if p is not None and p["t"] + p["hold"] + p["rel"] > c["t"] - 0.03:
                    room = max(c["t"] - p["t"] - 0.03, 0.03)
                    p["hold"] = round(min(p["hold"], 0.6 * room), 4)
                    p["rel"] = round(max(room - p["hold"], 0.0), 4)
                last[i] = c
        return out

    def _thin(self, times) -> list[float]:
        """With the dial down: only as many of these as a light is hit, the strongest places first."""
        if not self.tame:
            return list(times)
        out: list[float] = []
        for t in sorted(times, key=lambda t: (self._place(t), t)):
            if all(abs(t - x) >= self.tame - 0.06 * self.beat for x in out):
                out.append(t)
        return sorted(out)

    def _fades(self) -> list[dict]:
        """What is held, and the washes that breathe against the kick, per set of lights."""
        by: dict[tuple, list[list[float]]] = {}
        k = float(np.interp(self.feel, *TAME_LEVEL))
        held = [(ids, a, b, (k * lv, k * lv), c, ()) for ids, a, b, lv, c in self.holds]
        beds = [(ids, a, b, (k * top, k * low), c, self._thin(q)) for ids, a, b, (top, low), c, q in self.beds]
        for ids, a, b, (top, low), c, kicks in sorted([*held, *beds], key=lambda h: h[1]):
            keys = by.setdefault(tuple(ids), [])
            if keys and abs(keys[-1][0] - a) < 0.02 and tuple(keys[-1][2:]) == tuple(c):
                keys.pop()  # (the same colour goes on in the next block: from level to level, not through dark)
            else:
                keys.append([a, 0.0, *c])
            if not kicks or kicks[0] - a > 0.05:
                keys.append([a + 0.02, low, *c])
            for t, nxt in zip(kicks, [*kicks[1:], b]):
                t = max(t, a + 0.015)
                fall = min(t + BEAT_FALL * self.beat, nxt - 0.06)
                if fall > t + 0.05:
                    keys += [[t, low, *c], [t + 0.01, top, *c], [t + 0.05, top, *c], [fall, low, *c]]
            keys += [[b - 0.05, low, *c], [b, 0.0, *c]]
        for ids, a, b, c in self.pumps:
            keys = by.setdefault(tuple(ids), [])
            keys.append([a, 0.0, *c])
            kicks = self._thin(self.kicks(a, b))
            for t, nxt in zip(kicks, [*kicks[1:], b]):
                if nxt - t > 0.12:
                    top = min(t + 0.75 * max(self.beat, self.tame), nxt - 0.03)
                    keys += [[t + 0.01, PUMP[0], *c], [top, PUMP[1], *c], [nxt - 0.02, PUMP[1], *c]]
            keys.append([b, 0.0, *c])
        out = []
        for ids, keys in by.items():
            keys.sort(key=lambda k: k[0])
            out.append({"ids": list(ids), "keys": [[round(float(x), 4) for x in k] for k in keys]})
        return out

    def _climbs(self) -> list[tuple[float, float, float, float]]:
        """The builds, each one climb of the heads however many blocks it has: (start, end, from, to)."""
        out: list[tuple[float, float, float, float]] = []
        for b in self.r["blocks"]:
            if b["role"] == "build":
                joined = out and abs(out[-1][1] - b["t"]) < 0.05
                out = [*out[:-1], (out[-1][0], b["end"], *CLIMB)] if joined else [*out, (b["t"], b["end"], *CLIMB)]
        return out

    def motion(self) -> dict:
        ts = np.arange(0.0, self.duration + 1.0, MOTION_S / 2)
        marks: list[tuple[float, float, float, float]] = [(0.0, 20.0, -16.0, 0.0)]  # time, fan, height, split
        sway, speed = np.full(len(ts), 3.0), np.full(len(ts), 0.05)
        lift = np.full(len(ts), 2.0)
        slides: list[tuple[float, float, float, float]] = []
        height = -16.0
        for k, b in enumerate(self.r["blocks"]):
            a, end, move = b["t"], b["end"], b["move"]
            on = (ts >= a) & (ts < end)
            if k < self.open_n:  # (one picture that breathes, and drifts up and down with the music)
                to = {"rise": OPEN_RISE, "sink": OPEN_SINK}.get(move, height)
                slides.append((a, end, height, to))
                height = to
                sway[on], lift[on], speed[on] = *OPEN_SWAY[:2], 1 / (OPEN_SWAY[2] * self.beat)
                continue
            fan, el = PICTURES[k % len(PICTURES)]
            if move == "snap":
                for q, (x, _) in enumerate(self.bars(a, end)):
                    marks.append((x, *PICTURES[(k + q) % len(PICTURES)], 0.0))
            elif move == "cross":
                for q, t in enumerate(self.inside(self.beats, a, end)[::2]):
                    marks.append((t, -28.0 if q % 2 else 42.0, -15.0, 0.0))
            elif move == "split":
                for q, (x, _) in enumerate(self.bars(a, end)):
                    marks.append((x, 24.0, -13.0, 9.0 if q % 2 else -9.0))
            elif move in ("rise", "sink"):
                marks.append((a, 16.0, -16.0, 0.0))
                if b["role"] != "build" or move == "sink":
                    slides.append((a, end, *(RISE if move == "rise" else SINK)))
            else:
                marks.append((a, fan, el, 0.0))
            across, up, period = {"sweep": (32.0, 6.0, 8.0), "wave": (18.0, 14.0, 4.0), "circle": (20.0, 16.0, 4.0),
                                  "still": (0.0, 0.0, 16.0)}.get(move, (3.0, 2.0, 8.0))  # fmt: skip
            slow = TAME_SPEED + (1 - TAME_SPEED) * self.feel
            sway[on], lift[on], speed[on] = across, up, slow / (period * self.beat)
        slides = self._climbs() + slides  # (a sink inside a build comes down all the same)
        for k, b in enumerate(self.r["blocks"]):
            if b["role"] == "drop" and (not k or self.r["blocks"][k - 1]["role"] != "drop"):
                hit = self.bars(b["t"], b["end"])
                down = hit[0][1] if len(hit) > 1 else b["end"]
                after = [m for m in marks if b["t"] - SAME_S <= m[0] <= down + SAME_S][-1]
                marks = [m for m in marks if not b["t"] - SAME_S <= m[0] <= down + SAME_S]
                marks += [(b["t"], *DROP_UP, 0.0), (down, *after[1:])]
                slides = [(max(a, down) if b["t"] <= a < down else a, end, lo, hi) for a, end, lo, hi in slides]
        marks.sort(key=lambda m: m[0])
        at = [m[0] for m in marks]
        fan, el, split = (steps(ts, at, [m[q] for m in marks], SNAP_S / 2, SNAP_S / 2) for q in (1, 2, 3))
        for a, b, lo, hi in slides:
            on = (ts >= a - 0.1) & (ts < b)
            el[on] = lo + (hi - lo) * smooth((ts[on] - a) / (b - a)) if b > a else el[on]
        width = np.ones(9) / 9  # (a new kind of sway comes in over half a second)
        flat = lambda x: np.convolve(np.pad(x, 4, "edge"), width, "valid")  # noqa: E731
        phase = 2 * np.pi * np.cumsum(speed) * (MOTION_S / 2)
        rows = {"fan": fan, "el": el, "sway": flat(sway), "lift": flat(lift), "phase": phase, "split": split}
        return {"step": MOTION_S / 2, **{k: [round(float(x), 3) for x in v] for k, v in rows.items()}}
