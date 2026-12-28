"""The night's repertoire: which head movements the show plays tonight, so the night unfolds instead of every song
running through the whole list.

The directors (AI or rules) say per phrase what KIND of movement fits: calm, flowing or beat-locked (their
movement's kind). The night keeps a few of each kind in play (its active set) and lets them go round slowly: every
so many minutes of music the one that played most tonight makes way for the fitting one played least, by the genre's
taste (its preferred moves first, what it avoids never). A techno or hardstyle set turns slowly (an hour or two of
the "same" music: a gentle build-up), a wedding (song after song of another genre) quickly: a new genre brings its own
moves at once.

A track takes the set as it is when it comes in and keeps it (rebuilds of its engine change nothing), so a song
keeps a few looks and two songs in a row look alike; the night changes across a few songs. Within the set a phrase
takes the AI's favourite (its probabilities) or, for the rules, one in turn every couple of phrases.

Colours go the same way: the night keeps one palette of each family in play (warm, cool, mixed: director/
vocabulary.py's FAMILY), from the genre's palettes, and turns twice as often as the moves, a family at a time in
turn (its palette makes way for the one of the family played least tonight). A phrase's palette becomes the set's
one of its family: a cool breakdown stays cool, a warm groove warm, but tonight's cool and warm, not always the
genre's first.

Memory lasts one night: from Start Night (the show arc's start), counted from the look counter (show/looklog.py),
so an engine restarted in the middle of the night remembers what it played.
"""

from __future__ import annotations

import threading
import zlib
from collections import Counter
from dataclasses import replace
from pathlib import Path

from amadeus.director.vocabulary import FAMILY

FAMILIES = ("warm", "cool", "mixed")

KINDS = {  # a movement's kind: the energy it plays (director/prompt.py's map, the same split)
    "calm": ("still", "nod", "sweep", "pendulum", "bed"),
    "flow": ("circle", "figure8", "rose", "knot", "spiral", "twister", "scissor"),
    "beat": ("step_on_beat", "bounce", "swing", "sway", "tilt_wave", "zigzag", "interleave", "pour", "ballyhoo"),
}
KIND_OF = {m: k for k, ms in KINDS.items() for m in ms}
ACTIVE = {"calm": 2, "flow": 2, "beat": 2}  # how many of each kind are in play at once
ROTATE_MIN = {  # minutes of music between two turns of the set, per genre (default: DEFAULT_ROTATE_MIN)
    "techno": 15, "hardstyle": 15, "hardcore": 15, "trance": 14, "psytrance": 14, "dnb": 12, "ambient": 20,
    "house": 10, "edm": 10, "dubstep": 10, "disco": 8, "chill": 15, "amapiano": 15,
}  # fmt: skip
DEFAULT_ROTATE_MIN = 6  # songs: pop, latin, reggaeton, rock… (a wedding night)
# Per genre the moves that suit it, in the order a night brings them in (after the style's own preferred moves,
# director/style.py): the first are tonight's opening looks, the last come in late. Moves not named here play only
# where the genre names too few of a kind to fill the set; what the style avoids, never (2026-12-07: after an hour of
# house the never-played "still" outranked the well-worn house moves, and Flush stood still through its grooves).
TASTE = {
    "techno": ("sweep", "step_on_beat", "tilt_wave", "scissor", "pendulum", "knot", "zigzag", "interleave", "bed",
               "pour", "twister", "spiral"),
    "hardstyle": ("twister", "swing", "tilt_wave", "bounce", "sweep", "scissor", "interleave", "pour", "zigzag",
                  "ballyhoo", "spiral", "pendulum"),
    "hardcore": ("swing", "step_on_beat", "tilt_wave", "bounce", "sweep", "zigzag", "interleave", "pour", "scissor"),
    "house": ("swing", "figure8", "circle", "sway", "pendulum", "sweep", "scissor", "rose", "tilt_wave", "interleave",
              "knot", "bed"),
    "edm": ("circle", "bounce", "sweep", "tilt_wave", "spiral", "interleave", "pour", "zigzag", "scissor", "ballyhoo",
            "twister"),
    "trance": ("sweep", "bed", "circle", "figure8", "pendulum", "spiral", "knot", "tilt_wave", "pour", "interleave",
               "twister"),
    "psytrance": ("circle", "figure8", "sweep", "spiral", "knot", "tilt_wave", "zigzag", "twister", "interleave"),
    "dnb": ("step_on_beat", "bounce", "sweep", "zigzag", "tilt_wave", "interleave", "scissor", "pendulum"),
    "dubstep": ("bounce", "swing", "step_on_beat", "sweep", "tilt_wave", "pour", "zigzag", "interleave"),
    "disco": ("circle", "swing", "sweep", "figure8", "sway", "rose", "pendulum", "scissor"),
    "funk": ("swing", "circle", "bounce", "sway", "sweep", "figure8", "rose", "scissor"),
    "reggaeton": ("swing", "bounce", "figure8", "sway", "sweep", "pendulum", "rose", "scissor", "tilt_wave"),
    "latin": ("swing", "figure8", "circle", "sway", "sweep", "pendulum", "rose", "scissor"),
    "cumbia": ("sway", "swing", "tilt_wave", "bounce", "step_on_beat", "pendulum", "circle", "rose"),
    "afrobeats": ("sway", "swing", "figure8", "pendulum", "circle", "rose", "sweep", "tilt_wave", "bounce"),
    "amapiano": ("sweep", "circle", "sway", "bed", "pendulum", "figure8", "rose", "knot", "spiral", "tilt_wave"),
    "pop": ("sweep", "circle", "swing", "pendulum", "figure8", "bounce", "scissor", "tilt_wave", "rose", "sway",
            "interleave", "pour", "spiral", "knot"),
    "rock": ("sweep", "nod", "still", "pendulum", "bounce", "step_on_beat", "scissor", "tilt_wave"),
    "metal": ("bounce", "nod", "step_on_beat", "sweep", "tilt_wave", "zigzag", "scissor"),
    "hiphop": ("nod", "bounce", "sweep", "swing", "pendulum", "step_on_beat", "scissor"),
    "rnb": ("sweep", "swing", "pendulum", "circle", "rose", "sway", "bed"),
    "chill": ("sweep", "still", "circle", "pendulum", "bed", "rose", "spiral", "knot"),
}  # fmt: skip
SAME_FOR = 2  # the rules' plans: a movement plays this many phrases of its kind before the next of the set
PEAK_ONLY = {"ballyhoo"}  # only in drops
PALETTE_TURN = 0.5  # palettes turn this often against the moves (half their minutes)
PALETTE_ACTIVE = 1  # palettes of each family in play
PROGRAMMED = ("lightshow", "cinematic", "timecode", "standin", "astra")  # their own shows: never touched


def _style(genre: str):
    from amadeus.director.style import STYLES

    return STYLES.get(genre)


def taste(genre: str) -> list[str]:
    """The moves that suit the genre, in the order a night brings them in: the style's preferred, then TASTE."""
    style = _style(genre)
    own = style.prefer.get("movement", ()) if style else ()
    avoid = style.avoid.get("movement", ()) if style else ()
    return [m for m in dict.fromkeys([*own, *TASTE.get(genre, TASTE["pop"])]) if m not in avoid]


def fits(genre: str, kind: str) -> list[str]:
    """The moves of a kind the genre plays: its taste first (in order), then the rest of the kind it doesn't avoid."""
    style = _style(genre)
    avoid = style.avoid.get("movement", ()) if style else ()
    out = [m for m in taste(genre) if KIND_OF.get(m) == kind]
    return out + [m for m in KINDS[kind] if m not in out and m not in avoid]


def palettes(genre: str) -> list[str]:
    """The palettes the genre plays (its style's; without a style, the everyday ones). None for a named show: it
    keeps its own colours."""
    from amadeus.director.style import NAMED
    from amadeus.director.vocabulary import DEFAULT_PALETTES

    if genre in NAMED:
        return []
    style = _style(genre)
    return list(style.palettes) if style else list(DEFAULT_PALETTES)


def palette_forced(genre: str, section: str) -> bool:
    """The genre's style decides the palette in this section itself (hardstyle's drop, a named show)."""
    style = _style(genre)
    if not style:
        return False
    from amadeus.director.style import SIGNATURE_SECTIONS

    if style.signature and section in SIGNATURE_SECTIONS:  # its signature palette (amapiano: jozi)
        return True
    return any("palette" in style.always.get(s, {}) for s in ("*", section)) or "palette" in style.looks.get(
        section, {}
    )


def preferred(genre: str) -> set[str]:
    return set(taste(genre))


def forced(genre: str, section: str) -> bool:
    """The genre's style decides the movement in this section itself (hardstyle's twister, a named show)."""
    style = _style(genre)
    if not style:
        return False
    return any("movement" in style.always.get(s, {}) for s in ("*", section)) or "movement" in style.looks.get(
        section, {}
    )


class Repertoire:
    def __init__(self, log=None):
        self.lock = threading.Lock()
        self.log = log  # () → the look counter's entries since a time (show/looklog.read); None: start empty
        self.night: float | None = None
        self.tracks: dict[str, dict[str, tuple]] = {}  # file → the set it took (kept: a song never changes mid-way)
        self.track_colours: dict[str, dict[str, tuple]] = {}  # file → the palettes it took
        self.reset(None)

    def reset(self, night: float | None):
        """A new night (`night`: when it started; None: standing by, since the engine started)."""
        self.night = night
        self.seconds: Counter = Counter()  # tonight, per movement
        self.total = 0.0  # seconds of music tonight
        self.turned_at = 0.0  # self.total at the last turn
        self.genre = ""
        self.active: dict[str, list[str]] = {}
        self.colours: Counter = Counter()  # tonight, per palette
        self.coloured_at = 0.0  # self.total at the palettes' last turn
        self.colour_turns = 0  # which family turns next
        self.lit: dict[str, list[str]] = {}  # the palettes in play, per family
        if night is not None and self.log:
            for e in self.log(night):
                self._count(e.get("movement", ""), e.get("seconds", 0.0), e.get("palette", ""))

    def set_night(self, night: float | None):
        """The show arc's night (its start); a new one starts the memory again."""
        with self.lock:
            if night != self.night:
                self.reset(night)

    def _count(self, movement: str, seconds: float, palette: str = ""):
        self.seconds[movement] += seconds
        self.colours[palette] += seconds
        self.total += seconds

    def played(self, entry: dict):
        """A phrase played (the look counter's entry): counted, and the set turns when it is time."""
        with self.lock:
            self._count(entry.get("movement", ""), entry.get("seconds", 0.0), entry.get("palette", ""))
            minutes = 60.0 * ROTATE_MIN.get(self.genre, DEFAULT_ROTATE_MIN)
            if self.genre and self.total - self.turned_at >= minutes:
                self._turn()
            if self.genre and self.total - self.coloured_at >= minutes * PALETTE_TURN:
                self._turn_colour()

    # ------------------------------------------------------------ the set

    def _score(self, m: str, genre: str) -> tuple:
        """The genre's own moves first, however long they played tonight; among them, the least played."""
        return m not in preferred(genre), self.seconds.get(m, 0.0)

    def _best(self, kind: str, genre: str, n: int, keep=()) -> list[str]:
        """The n moves of a kind for the genre: those played least tonight (preferred ones first), keeping `keep`
        where they still fit."""
        cands = fits(genre, kind)
        order = {m: k for k, m in enumerate(cands)}
        kept = [m for m in keep if m in order][:n]
        rest = sorted((m for m in cands if m not in kept), key=lambda m: (self._score(m, genre), order[m]))
        return kept + rest[: n - len(kept)]

    def _set_genre(self, genre: str):
        """The night's genre: its moves come in at once (those of the set that still fit stay)."""
        if genre == self.genre and self.active:
            return
        first = not self.active
        self.genre = genre
        for kind, n in ACTIVE.items():
            keep = [m for m in self.active.get(kind, []) if m in preferred(genre)] if not first else []
            self.active[kind] = self._best(kind, genre, n, keep)
        own = palettes(genre)
        for fam in FAMILIES:
            keep = [p for p in self.lit.get(fam, []) if p in own] if not first else []
            self.lit[fam] = self._colours(fam, own, keep)
        if first:
            self.turned_at = self.coloured_at = self.total  # (a new genre doesn't wait for the clock, nor set it back)

    def _turn(self):
        """One kind of the set turns: its move played most tonight makes way for the fitting one played least."""
        # the kind worn most: whose moves in play played longest tonight (a techno night's beat moves turn most)
        kind = max(ACTIVE, key=lambda k: sum(self.seconds.get(m, 0.0) for m in self.active.get(k, [])))
        self.turned_at = self.total
        now = self.active.get(kind, [])
        out = max(now, key=lambda m: self.seconds.get(m, 0.0), default=None)
        cands = [m for m in self._best(kind, self.genre, len(fits(self.genre, kind))) if m not in now]
        if out is None or not cands:
            return
        self.active[kind] = [cands[0] if m == out else m for m in now]
        print(f"  ♺ repertoire ({self.genre}): {kind} {out} → {cands[0]}", flush=True)

    def _colours(self, family: str, own: list[str], keep=(), n: int = PALETTE_ACTIVE) -> list[str]:
        """The n palettes of a family for tonight: those played least (a night of its own decides among the
        unplayed: not every night opens in the genre's first colours), keeping `keep`."""
        cands = [p for p in own if FAMILY.get(p) == family]
        kept = [p for p in keep if p in cands][:n]
        seed = int(self.night or 0)
        rest = sorted((p for p in cands if p not in kept),
                      key=lambda p: (self.colours.get(p, 0.0), zlib.crc32(f"{seed}:{p}".encode())))  # fmt: skip
        return kept + rest[: n - len(kept)]

    def _turn_colour(self):
        """The families turn in turn (warm, cool, mixed): the next one with another colour to give swaps its palette
        played most tonight for the least played of its family."""
        self.coloured_at = self.total
        own = palettes(self.genre)
        for step in range(len(FAMILIES)):
            fam = FAMILIES[(self.colour_turns + step) % len(FAMILIES)]
            now = self.lit.get(fam, [])
            cands = [p for p in self._colours(fam, own, n=len(own)) if p not in now]
            if now and cands:
                break
        else:
            return
        self.colour_turns += step + 1
        out = max(now, key=lambda p: self.colours.get(p, 0.0))
        self.lit[fam] = [cands[0] if p == out else p for p in now]
        print(f"  ♺ repertoire ({self.genre}): {fam} colour {out} → {cands[0]}", flush=True)

    def snapshot(self) -> dict:
        with self.lock:
            return {"genre": self.genre, "active": {k: list(v) for k, v in self.active.items()},
                    "palettes": {k: list(v) for k, v in self.lit.items()},
                    "minutes": round(self.total / 60, 1)}  # fmt: skip

    # ------------------------------------------------------------ a track

    def apply(self, file: str, genre: str, plan: list, director: str = "") -> list:
        """The plan with its movements from tonight's set (the set as the track first came in)."""
        if not plan or any(director.startswith(p) for p in PROGRAMMED):
            return plan
        with self.lock:
            if file not in self.tracks:
                self._set_genre(genre or self.genre or "pop")
                self.tracks[file] = {k: tuple(v) for k, v in self.active.items()}
                self.track_colours[file] = {k: tuple(v) for k, v in self.lit.items()}
            took = self.tracks[file]
            lit = self.track_colours.get(file, {})
        seed = zlib.crc32(Path(str(file)).stem.encode())
        seen: Counter = Counter()
        out = []
        last = None  # the previous phrase (as played)
        for d in plan:
            if d.source.startswith(PROGRAMMED):
                out.append(d)
                continue
            change = {}
            if not palette_forced(genre, d.section) and lit:
                change["palette"] = colour(d, lit, last)
            if forced(genre, d.section):
                out.append(replace(d, **change) if change else d)
                last = out[-1]
                continue
            for field in ("movement", "movement2"):  # the second: the other groups' movement in a split
                kind = KIND_OF.get(getattr(d, field))
                if kind is None or not took.get(kind):
                    continue
                options = tuple(m for m in took[kind] if m not in PEAK_ONLY or d.section == "drop")
                if field == "movement2":  # a counter-movement: not the main one where the set has another
                    options = tuple(m for m in options if m != change.get("movement", d.movement)) or options
                if not options:
                    continue
                n, seen[field, kind] = seen[field, kind], seen[field, kind] + 1
                change[field] = pick(d, options, seed + (field == "movement2"), n, field)
            out.append(replace(d, **change) if change else d)
            last = out[-1]
        return out


def colour(d, lit: dict, last=None) -> str:
    """Phrase `d`'s palette from tonight's: the one of its own family (a cool breakdown stays cool), else the AI's
    favourite of tonight's, else the first of them. A drop or a breakdown that comes in brings another colour than
    the phrase before it (when tonight has another)."""
    every = [p for ps in lit.values() for p in ps]
    if not every:
        return d.palette
    if d.palette in every:
        own = d.palette
    elif lit.get(FAMILY.get(d.palette, "")):
        own = lit[FAMILY[d.palette]][d.phrase % len(lit[FAMILY[d.palette]])]
    else:
        probs = getattr(d, "probabilities", {}).get("palette", {})
        own = max(every, key=lambda p: (probs.get(p, 0.0), -every.index(p)))
    fresh = d.section in ("drop", "breakdown") and last is not None and last.section != d.section
    if fresh and own == last.palette and len(every) > 1:
        probs = getattr(d, "probabilities", {}).get("palette", {})
        others = [p for p in every if p != own]
        own = max(others, key=lambda p: (probs.get(p, 0.0), -others.index(p)))
    return own


def pick(d, options: tuple, seed: int, n: int, field: str = "movement") -> str:
    """The move of the set for phrase `d`'s `field`: its own if in the set, else the AI's favourite of the set, else
    (the rules) one in turn every SAME_FOR phrases of its kind."""
    if getattr(d, field) in options:
        return getattr(d, field)
    probs = getattr(d, "probabilities", {}).get(field, {})
    if probs:
        return max(options, key=lambda m: (probs.get(m, 0.0), -options.index(m)))
    return options[(seed + n // SAME_FOR) % len(options)]
