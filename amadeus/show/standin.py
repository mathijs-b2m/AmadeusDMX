"""A stand-in show for a track that plays before it is prepared: a steady groove on the deck's tempo.

A track loaded late (a streamed track whose copy is on its way, or none was found) can start playing before even
its first analysis is done. Instead of dark lights, the deck plays a simple show built from what the DJ software
already knows: the tempo (else the one the night last played at). No audio is read. It is a plain groove (kick on
every beat, 8-bar phrases, no drops), planned by the rule director for the rig like any other show, so the lights
land on the beat and the heads move. As soon as the track's own show is ready, the deck switches to it (live.py
crossfades).
"""

from __future__ import annotations

import dataclasses
import math
import threading
import time
from pathlib import Path

import numpy as np

from amadeus.audio.model import Analysis, Phrase
from amadeus.show import prefs

NAME = "tempo"  # the "director" the deck status reports while the stand-in plays
FPS = 46.875
BARS = 8  # per phrase
DEFAULT_BPM = 120.0  # the DJ software doesn't say the tempo (rare)
LOOP_PHRASES = 4  # the groove repeats after this many phrases
SETTLE_S = 1.0  # a tempo that moved this recently still glides: the stand-in that plays is kept until it settles
GLIDE_BPM = 1.0  # a bigger step than this at once is another track or a jump, not a glide
KEEP = 6  # stand-ins kept per deck (a tempo glide asks for a new one every 0.1 BPM)

# What the groove plays as, when the DJ software says which part of the track plays (djay Pro 6's OSC: its own
# sections). A song part makes the rule director pick that section's looks (rules.PART_SECTION); the rest is how
# loud, how much low end and kick, so the engine's triggers feel it too. "groove": nothing said.
KINDS = {  # kind: (part, loudness %, low end %, kick strength, snares per beat, snare trend, drop score)
    "groove": ("", 60, 65, 1.0, 0.5, 0.0, 0.0),
    "intro": ("intro", 35, 40, 0.6, 0.3, 0.0, 0.0),
    "verse": ("verse", 50, 55, 0.9, 0.5, 0.0, 0.0),
    "buildup": ("prechorus", 65, 50, 0.7, 2.0, 0.8, 0.0),
    "chorus": ("chorus", 75, 70, 1.0, 0.5, 0.0, 0.0),
    "drop": ("drop", 88, 88, 1.0, 0.5, 0.0, 1.0),
    "breakdown": ("", 45, 15, 0.0, 0.0, 0.0, 0.0),  # no kick: the rule director hears a breakdown
    "outro": ("outro", 40, 45, 0.6, 0.3, 0.0, 0.0),
}
DJAY_KINDS = {  # djay's section names (lower case, no dash or space) → kind
    "trim": "intro", "intro": "intro", "verse": "verse", "prechorus": "buildup", "buildup": "buildup",
    "chorus": "chorus", "drop": "drop", "breakdown": "breakdown", "groove": "groove", "outro": "outro",
}  # fmt: skip


def kind_of(section: str) -> str:
    """The groove's kind for a section as the DJ software names it ("Pre-Chorus", "Drop"); unknown: "groove"."""
    return DJAY_KINDS.get("".join(c for c in (section or "").lower() if c.isalpha()), "groove")


def track_bpm(deck, last: float = 0.0) -> float:
    """The track's own tempo (positions are in track seconds, so the grid uses the unpitched tempo). Not known
    (the DJ software doesn't say, no copy of a streamed track): the tempo the night last played at, as a DJ mixes
    in near it."""
    if deck.bpm0 > 1:
        return deck.bpm0
    if deck.bpm > 1:
        return deck.bpm / (deck.speed or 1.0)
    return last if last > 1 else DEFAULT_BPM


def groove_analysis(bpm: float, duration: float, kind: str = "groove") -> Analysis:
    """An analysis of a steady groove: beats from 0 at `bpm`, a kick on every beat, every phrase alike; `kind`
    (KINDS) makes every phrase that part of a track."""
    part, loud, low, kick, snares, trend, drop = KINDS.get(kind, KINDS["groove"])
    gain = (loud - 60) / 10  # dB louder or softer than the plain groove
    beat = 60.0 / bpm
    n_beats = max(round(duration / beat), BARS * 4)
    duration = n_beats * beat
    n = int(duration * FPS) + 1
    t = np.arange(n) / FPS
    beats = np.arange(n_beats) * beat
    downbeats = np.arange(0, n_beats, 4)
    pulse = np.exp(-(t % beat) / 0.08)  # the kick: band energy jumps on the beat and decays
    bands = {
        "sub": -30 + gain + (low - 65) / 5 + 8 * kick * pulse + 0.5 * np.sin(1.3 * t),
        "bass": -28 + gain + (low - 65) / 5 + 7 * kick * pulse + 0.5 * np.cos(1.1 * t),
        "mid": np.full(n, -24.0 + gain) + 0.5 * np.sin(t),  # a little life, so band_norm isn't flat
        "high": -30 + gain + 2 * ((t % (beat / 2)) < 0.03),
        "air": np.full(n, -40.0 + gain) + 0.5 * np.cos(t),
    }
    bands = {k: v.astype(np.float32) for k, v in bands.items()}
    eighths = np.sort(np.concatenate([beats, beats + beat / 2]))

    def events(times, strength):
        return np.asarray(times, float), np.full(len(times), strength, np.float32)

    rolls = np.sort(np.concatenate([eighths, eighths + beat / 4]))  # a buildup's snare roll: sixteenths
    snare_times = {0.0: [], 0.3: beats[3::4], 0.5: beats[1::2], 2.0: rolls}
    onsets = {
        "kick": events(beats if kick else [], kick),
        "snare": events(snare_times.get(snares, beats[1::2]), 0.6),
        "hat": events(eighths, 0.4),
        "accent": events(beats[downbeats], 0.7),
        "lead": events([], 0.0),
    }
    step = BARS * 4 * beat
    phrases = [
        Phrase(
            index=i,
            start=round(i * step, 3),
            end=round(min((i + 1) * step, duration), 3),
            bars=BARS,
            bpm=bpm,
            loudness_pct=loud,
            loudness_slope_db=3.0 if trend else 0.0,
            low_pct=low,
            mid_pct=55,
            high_pct=50,
            kick_ratio=1.0 if kick else 0.1,
            hat_density=2.0,
            snare_density=snares,
            snare_trend=trend,
            brightness_trend=0.0,
            drop_score=drop if i == 0 else 0.0,  # a drop hits once, then carries on (rules: after a drop)
            part=part,
        )
        for i in range(int(np.ceil(n_beats / (BARS * 4))))
    ]
    return Analysis(
        path=f"{NAME}.wav",
        duration=duration,
        sr=24000,
        fps=FPS,
        bpm=bpm,
        bands_db=bands,
        rms_db=(bands["bass"] + 3).astype(np.float32),
        onsets=onsets,
        beats=beats,
        downbeats=downbeats,
        phrases=phrases,
    )


def build(
    rig: dict, bpm: float, duration: float, style_genre: str = "", real_output: bool = False, kind: str = "groove"
) -> tuple:
    """(analysis, plan, engine, NAME): the stand-in show, in the same form as TrackShows' shows. `kind` AMBIENCE: the
    operator's slow light (engine/ambience.py), in one mood: the loop goes round without a seam."""
    from amadeus.director import RuleDirector, direct
    from amadeus.director.style import style_for
    from amadeus.engine import Engine
    from amadeus.rig.groups import has_smoke, head_groups, laser_list

    a = groove_analysis(bpm, duration, kind)
    style = style_for(style_genre) if style_genre else None
    a.style = style.genre if style else ""
    d = RuleDirector(
        head_groups(rig),
        laser_list(rig),
        bool(rig.get("screen")),
        style,
        None,
        has_smoke(rig),
        bool(rig.get("stage", {}).get("outdoor")),
    )
    plan = direct(a, d, verbose=False)
    if kind == prefs.AMBIENCE:
        plan = [dataclasses.replace(p, palette=plan[0].palette) for p in prefs.ambience(plan, "on")]
    engine = Engine(a, plan, rig, real_output=real_output, fog_carry=True)
    engine.wheel_gaps = False  # never dark: its wheels wait for a gap of the groove's own
    return a, plan, engine, NAME


class StandIns:
    """Stand-in shows per deck and tempo, built in a thread of their own (the pool may be busy preparing tracks).

    A stand-in is a short groove (LOOP_PHRASES phrases) played round and round: the loop is a whole number of
    phrases on the beat grid, so wrapping keeps the beat, and it builds in a fraction of a second whatever the
    track's length. When the DJ software says which part of the track plays (djay: Buildup, Drop, Breakdown …), the
    groove plays as that part (KINDS); the part it says comes next is built ahead."""

    def __init__(self, rig: dict, real_output: bool = False, style_genre=lambda: "", ambient=lambda: False,
                 helpers=None):  # fmt: skip
        self.helpers = helpers  # processes for the building, beside a running light loop (show/helper.py)
        self.rig, self.real_output, self.style_genre, self.ambient = rig, real_output, style_genre, ambient
        self.shows: dict[tuple, tuple] = {}  # (deck, bpm, style, kind) → show (an engine per deck: it keeps state)
        self.playing: dict[int, tuple] = {}  # deck → (kind, show) it last got: kept while the next kind builds
        self.wanted: dict[int, list] = {}  # deck → the stand-ins it asked for last, most needed first
        self.builders: set[int] = set()  # decks with a build running: one at a time each, never a thread per ask
        self.tempo: dict[int, tuple] = {}  # deck → (its tempo at the last ask, when it last moved a little)
        self.said: set[tuple] = set()  # (deck, file, bpm) already logged
        self.last_bpm = 0.0  # the tempo the night last played at: for a track whose own tempo nobody knows
        self.lock = threading.Lock()

    def get(self, deck):
        """The stand-in show for this deck's tempo; while that one is being built, the one it played last or the
        nearest in tempo (None only before the deck's first). Ask early, as soon as an unprepared track is on a
        deck, so it is there when the DJ presses play."""
        bpm, style = round(track_bpm(deck, self.last_bpm), 1), self.style_genre()
        kind, after = kind_of(getattr(deck, "section", "")), kind_of(getattr(deck, "upcoming", ""))
        slow = self.ambient()  # the operator's Ambience: the same slow light whatever part plays
        plain = prefs.AMBIENCE if slow else "groove"
        if slow:
            kind = after = plain
        with self.lock:  # its part; a plain groove first-aid; the next part
            now, was = time.monotonic(), self.playing.get(deck.deck)
            before, moved = self.tempo.get(deck.deck, (bpm, -math.inf))
            if bpm != before:
                moved = now if abs(bpm - before) <= GLIDE_BPM else -math.inf
            self.tempo[deck.deck] = (bpm, moved)
            if was and now - moved < SETTLE_S:  # a glide (a mix on sync): no build, and no fade, for every step of it
                bpm = was[1][0].bpm
            wanted = [(deck.deck, bpm, style, k) for k in dict.fromkeys((kind, plain, after))]
            self.wanted[deck.deck] = wanted
            if deck.deck not in self.builders and any(k not in self.shows for k in wanted):
                self.builders.add(deck.deck)
                threading.Thread(target=self._builder, args=(deck.deck,), daemon=True).start()
            show = self.shows.get((deck.deck, bpm, style, kind))
            if show is None and was and was[1][0].bpm == bpm:
                show = was[1]  # the part before plays on while this one builds
            elif show is None:
                show = self.shows.get((deck.deck, bpm, style, plain))
            if show is None and was:  # the new tempo's is being built: waiting for it would be dark
                show = was[1]
            elif show is None:  # a deck that comes in while it glides: the nearest one that is ready
                ready = [v for k, v in self.shows.items() if k[0] == deck.deck]
                show = min(ready, key=lambda v: abs(v[0].bpm - bpm), default=None)
            if show is not None:
                if was and was[1] is not show and kind != plain and deck.play:
                    print(f"  ♩ deck {deck.deck}: {deck.section} by the DJ software: the groove plays a {kind}")
                self.playing[deck.deck] = (kind, show)
        if show is not None:
            bpm = round(show[0].bpm, 1)  # (the one that plays: not a line for every step of a glide)
        if show is not None and deck.play and (deck.deck, deck.file, bpm) not in self.said:
            self.said.add((deck.deck, deck.file, bpm))
            title = f"{deck.artist} – {deck.title}".strip(" –")
            name = Path(deck.file).name if deck.file else title or f"deck {deck.deck}"
            why = "no copy to light it from" if deck.copy == "failed" else "not prepared yet"
            print(f"  ♩ {name}: {why}, a groove on its {bpm:.1f} BPM meanwhile", flush=True)
        return show

    @staticmethod
    def position(show, pos: float, bar_beat: float | None = None) -> float:
        """Where in the looped groove a track position falls. `bar_beat`: how many beats into its bar the track is
        (0..4), when the DJ software says (djay's beat grid): the groove's bars then fall on the track's."""
        if bar_beat is not None:
            beat = 60.0 / show[0].bpm
            b = max(pos, 0.0) / beat
            pos = (round((b - bar_beat) / 4) * 4 + bar_beat) * beat
        return min(max(pos, 0.0) % show[0].duration, show[0].duration - 0.05)

    def _builder(self, n: int):
        """Deck n's stand-ins, one after another, always the one it asks for now: a tempo glide (an automix, a
        pitch ride with no track tempo known) asks for a new tempo every frame, and a thread for each once piled
        up hundreds, starving the analysis of the very track it stood in for."""
        while True:
            with self.lock:
                key = next((k for k in self.wanted.get(n, ()) if k not in self.shows), None)
                if key is None:
                    self.builders.discard(n)
                    return
            self._build(key)

    def _build(self, key: tuple):
        n, bpm, style, kind = key
        try:
            what = (bpm, LOOP_PHRASES * BARS * 4 * 60.0 / bpm, style, self.real_output, kind)
            show = self.helpers.groove(self.rig, *what) if self.helpers is not None else None
            show = show or build(self.rig, *what)
        except BaseException as e:  # noqa: BLE001 - a stand-in must never stop the show
            print(f"  ⚠ no stand-in show at {bpm:.1f} BPM: {e}")
            show = None
        with self.lock:
            if show is None:  # not asked again until it is wanted anew
                self.wanted[n] = [k for k in self.wanted.get(n, ()) if k != key]
                return
            self.shows[key] = show
            keep = set(self.wanted.get(n, ()))
            playing = self.playing.get(n)
            mine = [k for k in self.shows if k[0] == n]
            spare = [k for k in mine if k not in keep and not (playing and self.shows[k] is playing[1])]
            for k in spare[: max(0, len(mine) - KEEP)]:  # the oldest go, never one asked for or playing
                del self.shows[k]
