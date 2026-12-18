"""The show arc: a whole night (a DJ set, a wedding, a birthday, a Latin night; one hour or ten) as one
curve, with the operator's knobs on it.

A night moves through moods, the stages: a warm-up while the room fills, building the floor, peaks, deeper
breathers in between against fatigue, a finale and an outro. Their order is the DJ's: one goes up and down in
waves, another peaks early and twice, a wedding has dinner first and slow dances in between. So the stages
are detected from the music, not read off a timetable: how hot the mix runs (the tracks' energy per phrase,
and the tempo against the night's own warm-up tempo, half and double time folded together, so a salsa after a
reggaeton is not "twice as hot") is followed quickly and slowly, and each stage is scored by how well the
music fits it (its heat, and whether it is rising or falling). The clock only nudges: a warm-up belongs to the
start, a finale and an outro to the end; in between any stage may come in any order. The event type sets those
nudges, the stages' names and the knobs' character (a wedding has fewer lasers and less smoke than a club).
Every time constant is a share of the show's length, so a one-hour set has the same shape as a ten-hour one.

Each stage shapes the knobs (all 0..1): how many light groups play, special effects (lasers, strobes,
blinders), responsiveness, head movement, look changes, smoke, colour variety, intensity, flashes and the LED
wall. The music on top lifts or lowers intensity and responsiveness a little. The operator can take over any
knob at any moment (and give it back to the arc), force a stage, hold it, pick the event type and change the
show's length.

The night does not start by itself: until the operator starts it (the night card's Start Night) the arc stands
by in one stage (STANDBY_STAGE, or the one the operator picks), a festival's headliner by default, with no clock
and no stage detection, so a show that is just switched on plays in full. Starting the night puts it in its
first stage, starts the clock, and from there the music decides.

The knobs work on the mixed frame after the engines (`apply`), except colour variety, which the engines read
themselves (engine/looks.py), head movement and look changes, which reshape each track's plan (`shape_plan`,
the track is rebuilt in the background: head paths are worked out ahead), and the LED wall, which the
visualisers draw. The drop moment is never touched: it keeps its full response.

The operator's **Lightshow** switch plays every track as a show piece (the lightshow program, engine/
lightshow.py): the tracks are rebuilt with it in the background, and while it is on the arc leaves the frame
as the program plays it (every group, the specials, full response); only the intensity and flashes knobs the
operator holds still apply. It stays on until switched off (an engine restart keeps it for the night).
"""

from __future__ import annotations

import json
import math
import time
from pathlib import Path

import numpy as np

from amadeus import paths, system
from amadeus.director.arc import song_arc
from amadeus.director.style import NAMED, named_shows
from amadeus.director.vocabulary import VOICED
from amadeus.engine.ambience import NAME as AMBIENCE
from amadeus.engine.fog import DEFAULT_CLEAR_S, MIN_GAP_S, OUTDOOR_CLEAR_S, machine
from amadeus.engine.looks import envelope_release
from amadeus.engine.state import State
from amadeus.engine.timing import strike_scale
from amadeus.engine.uplights import JOE_LEVEL
from amadeus.library import fixtures as fxlib
from amadeus.library import strobe
from amadeus.rig import geometry
from amadeus.rig.groups import head_groups
from amadeus.show import prefs as show_prefs

FILE = "show-arc.json"
DEFAULT_LENGTH_S = 4 * 3600.0
MIN_LENGTH_S, MAX_LENGTH_S = 30 * 60.0, 12 * 3600.0
NEW_NIGHT_AFTER_S = 2 * 3600.0  # no music for this long (the engine stopped, the next day): the night is over

# The LED wall's 3-2-1 DROP! countdown is a once-or-twice-a-night moment: only in a peak (or the finale), into a
# track's main drop after a build, at most this many tracks a night, and this far apart (share of the night).
COUNTDOWNS_PER_NIGHT = 2
COUNTDOWN_GAP = 0.2, 30 * 60.0  # at least a fifth of the night, and at least half an hour
COUNTDOWN_STAGES = ("peak", "finale")
COUNTDOWN_AFTER_S = 5 * 60.0  # the peak has run a few minutes: the floor is up before the wall shouts at it

# Uncle Joe (the night card): the uplighters' least light, and their colour before they played one
JOE_WARM = (1.0, 0.55, 0.2)

# The operator's haze push (a set with hazers): its level for its seconds, then the room held that hazy.
HAZE_PUSH_S = 5.0, 600.0  # the operator's haze push: this long at least and at most
HAZE_HOLD_BURST_S = 3.0, 10.0  # … then held with bursts at its level: a tenth of the push, between these
HAZE_EVERY_S = 10.0, 600.0  # … this often (the operator's choice; else as fast as the room is said to clear)

KNOBS = (
    "groups", "specials", "screen", "smoke",  # in play
    "movement", "changes", "colour",  # character
    "response", "drops", "flashes",  # reaction
    "intensity",  # level
)  # fmt: skip
STAGE_KEYS = ["warmup", "build", "peak", "deep", "finale", "outro"]

# Each stage's knobs as it begins → as it ends (a peak ends in a breather, the finale climbs to the climax).
# Special effects and intensity come from the event (EVENTS[...]["specials"], ["calm"]), the other knobs from here:
# a night runs at full intensity (a quiet stage plays fewer lights, not dimmer ones), only the event's calm stages
# (a wedding's dinner) are dimmed.
# fmt: off
PROFILES = {  # per stage, per knob: (as the stage begins, as it ends)
    #         groups       response     movement    smoke        colour      flashes     LED wall     changes      drops  # noqa: E501
    "warmup": ((0.4, 0.55), (0.3, 0.45), (0.2, 0.3), (0.2, 0.35), (0.2, 0.3), (0.0, 0.1), (0.0, 0.2),  (0.15, 0.3), (0.2, 0.3)),  # noqa: E501
    "build":  ((0.5, 0.75), (0.5, 0.7),  (0.5, 0.7), (0.4, 0.55), (0.4, 0.55), (0.2, 0.5), (0.35, 0.6), (0.4, 0.6), (0.5, 0.7)),  # noqa: E501
    "peak":   ((1.0, 0.9),  (0.95, 0.8), (1.0, 0.9), (0.75, 0.65), (0.8, 0.6),  (1.0, 0.7), (1.0, 0.9),  (0.9, 0.8), (1.0, 0.9)),  # noqa: E501
    "deep":   ((0.6, 0.6),  (0.5, 0.55), (0.5, 0.5), (0.7, 0.7),  (0.3, 0.35), (0.2, 0.3), (0.4, 0.45), (0.35, 0.4), (0.5, 0.5)),  # noqa: E501
    "finale": ((0.85, 1.0), (0.85, 1.0), (0.85, 1.0), (0.7, 0.9), (0.7, 0.9),  (0.7, 1.0), (0.85, 1.0), (0.8, 1.0), (0.9, 1.0)),  # noqa: E501
    "outro":  ((0.5, 0.35), (0.3, 0.2),  (0.3, 0.2), (0.6, 0.4),  (0.2, 0.2),  (0.0, 0.0), (0.3, 0.1),  (0.2, 0.1), (0.2, 0.1)),  # noqa: E501
}
PROFILE_KNOBS = ("groups", "response", "movement", "smoke", "colour", "flashes", "screen", "changes", "drops")
# fmt: on
# The LED wall is drawn by the visualisers (the app, web/js/screen.js): they read the "screen" knob from the feed,
# dim the wall by it, and below SCREEN_CALM show only calm colour (no characters, words or psychedelics).
SCREEN_CALM = 0.5

# Movement: the heads' paths are worked out per track ahead of time, so the knob works in three levels, each a
# calmer version of the director's plan (the track is planned again in the background when the level changes).
MOVE_LEVELS = (0.4, 0.75)  # below the first: calm; below the second: moderate; above: as the director planned
LEVEL_HYSTERESIS = 0.05  # a level changes only this far past its edge (a gliding knob doesn't rebuild twice)
# Look changes: how many phrases one look is held for (a warm-up song gets a few looks, not one per part). Like
# movement, in levels: below 0.25 eight phrases, below 0.5 four, below 0.75 two, above that every phrase.
CHANGE_LEVELS = (0.25, 0.5, 0.75)
HOLD_PHRASES = (8, 4, 2, 1)
# What a held phrase keeps of its own: when it is, its section and energy (a buildup still rises, a drop still
# lands exactly), smoke (long arcs anyway) and the director's notes. Everything else is the held look.
OWN_FIELDS = (
    "phrase",
    "start",
    "end",
    "section",
    "dynamics",
    "intensity",
    "drop_score",
    "fog",
    "source",
    "confidence",
    "probabilities",
    "prompt",
    "brightness",
)
CALM_PATH = {  # per-beat and wild paths → smooth ones
    "step_on_beat": "sweep",
    "bounce": "nod",
    "swing": "sweep",
    "sway": "sweep",
    "ballyhoo": "circle",
    "tilt_wave": "sweep",
    "twister": "circle",
    "pour": "nod",
    "interleave": "scissor",  # (the halves still cross, without the switching)
    "zigzag": "sweep",
    "follow_lead": "sweep",
}
MODERATE_PATH = {"ballyhoo": "circle", "bounce": "nod", "swing": "sweep", "zigzag": "pendulum"}
CALM_LIGHT = {
    "hammer": "pulse",
    "run": "pulse",
    "flick": "steady",
    "beat": "breathe",
    "alternate": "breathe",
    "random": "breathe",
    "pulse": "breathe",
}
# The groups playing are the show arc's (Light Groups): calmer plans don't feature one group over the others
# (it may be resting), nor light one group per beat.
CALM_GROUPING = {"chase": "unison", "solo": "unison", "split": "unison"}
MODERATE_GROUPING = {"chase": "per_group", "solo": "per_group"}
CALM_BEAM = {"prism": "open", "prism_spin": "open", "gobo_shake": "gobo", "gobo_spin": "gobo"}
# The warm-up with calm heads (dinner and drinks, an empty floor): a static wash of cozy colour as the base, the
# heads very slow, projecting gobos onto the floor (on an empty floor people actually look at them).
# Its colours follow the song: the director's palette turned into its calm cousin (AMBIENT_OF), cozy or cool, and
# every other eight phrases the other way round, so a warm-up isn't yellow and orange all night, nor blue
COZY = ("warm", "gold", "sunset", "rose")  # the warm-up's cozy side
COLD = ("cool", "ocean", "ultraviolet")  # and its cool one
AMBIENT_PALETTES = COZY + COLD
AMBIENT_OF = {  # the rest made calm: reds and oranges warm, golds and glitter gold, blues and greens cool or ocean
    **dict.fromkeys(("fire", "prydz", "tungsten"), "warm"),
    **dict.fromkeys(("stage", "disco", "fiesta", "rave", "citrus", "royal", "lagos", "jozi"), "gold"),
    **dict.fromkeys(("crimson", "candy"), "rose"),
    "miami": "sunset",
    **dict.fromkeys(("ice", "neon", "toxic", "contrast", "prydz_blue"), "cool"),
    **dict.fromkeys(("tropical", "emerald", "aurora", "prydz_green"), "ocean"),
}
AMBIENT_TURN = 8  # phrases before the other side (cozy / cool) takes over
AMBIENT_PATH = {  # (after CALM_PATH) the slowest, longest paths
    "nod": "sweep",
    "figure8": "circle",
    "rose": "circle",
    "knot": "circle",
    "spiral": "circle",
    "scissor": "sweep",
}

# How each stage sounds: (its heat, the trend it likes: +1 rising, -1 falling, 0 either)
MOODS = {
    "warmup": (0.45, 0),
    "build": (0.63, 1),
    "peak": (0.82, 0),
    "deep": (0.55, -1),
    "finale": (0.82, 1),
    "outro": (0.55, -1),
}
HEAT_WIDTH = 0.1  # a stage fits the heat within about this much
TREND_WEIGHT = 15.0  # a rising or falling mix counts this much (the trend is a few hundredths)
STICK = 0.6  # the stage the night is in counts this much extra: no flapping between two close ones
# The operator's pick moves the night forward: the arc believes it (its heat starts where the picked stage
# sits) and does not go back. The stages before the pick in the night's order stay closed for this share of the
# night (within lo..hi seconds), the warm-up for the rest of the night once a pick has moved past it.
PICK_SETTLE = (0.2, 900, 3600)
PULL = 1.0  # a stage in its own part of the night (the warm-up early, the finale late) counts this much extra

# The event types: the stages' names, where in the night a stage may come (share from, to) and where it is
# pulled to, which stages have special effects, which are calm (intensity as the stage begins, as it ends;
# the others run at full), and the character of the knobs (smoke and flashes scaled,
# colour variety and responsiveness lifted, any knob lifted by `lift`). The tempo counts for less where the genres
# change tempo a lot. `heat` lifts the music's heat: a crowd that is up from the start (a festival) peaks sooner.
_ANYWHERE = (0.04, 9.0)
EVENTS = {
    "club": {
        "title": "DJ Set / Club Night",
        "names": ("Warm-Up", "Building the Floor", "Peak", "Deep Middle", "Grand Finale", "Outro"),
        "allowed": {"warmup": (0, 0.35), "finale": (0.7, 9), "outro": (0.92, 9)},
        "pull": {"warmup": (0, 0.15), "finale": (0.8, 9), "outro": (0.96, 9)},
        "specials": {"peak": 0.5, "deep": 0.5, "finale": 1.0, "outro": 0.5},
        "calm": {},
        "smoke": 1.0,
        "flashes": 1.0,
        "colour": 0.0,
        "response": 0.0,
        "bpm": 0.3,
    },
    "festival": {  # a main stage: much harder and more varied than a club night (each song still in its own style)
        "title": "Festival",
        "names": ("Gates Open", "Heating Up", "Main Stage", "Breather", "Headliner", "Closing"),
        "allowed": {"warmup": (0, 0.15), "finale": (0.7, 9), "outro": (0.94, 9)},
        "pull": {"warmup": (0, 0.05), "finale": (0.8, 9), "outro": (0.97, 9)},
        "specials": {"warmup": 0.25, "build": 0.5, "peak": 1.0, "deep": 0.5, "finale": 1.0, "outro": 0.5},
        "calm": {},
        "smoke": 1.0,
        "flashes": 1.0,
        "colour": 0.25,
        "response": 0.15,
        "lift": {"groups": 0.25, "movement": 0.25, "changes": 0.3, "screen": 0.2, "drops": 0.15, "flashes": 0.15},
        "heat": 0.06,
        "bpm": 0.2,
    },
    "wedding": {
        "title": "Wedding",
        "names": ("Dinner & Drinks", "Opening the Floor", "Party", "Slow Dances", "Last Dances", "Goodnight"),
        "allowed": {"warmup": (0, 0.45), "finale": (0.75, 9), "outro": (0.93, 9)},
        "pull": {"warmup": (0, 0.3), "finale": (0.85, 9), "outro": (0.97, 9)},
        "specials": {"peak": 0.5, "finale": 0.5},
        "calm": {"warmup": (0.65, 0.75), "deep": (0.85, 0.85), "outro": (0.8, 0.65)},
        "smoke": 0.5,
        "flashes": 0.6,
        "colour": 0.0,
        "response": 0.0,
        "bpm": 0.2,
    },
    "party": {
        "title": "Birthday / House Party",
        "names": ("Arrivals", "Getting Going", "Party Peak", "Breather", "Last Rounds", "Wind-Down"),
        "allowed": {"warmup": (0, 0.25), "finale": (0.7, 9), "outro": (0.92, 9)},
        "pull": {"warmup": (0, 0.1), "finale": (0.8, 9), "outro": (0.96, 9)},
        "specials": {"peak": 0.5, "finale": 1.0},
        "calm": {"warmup": (0.8, 0.9), "outro": (0.9, 0.8)},
        "smoke": 0.6,
        "flashes": 0.8,
        "colour": 0.1,
        "response": 0.0,
        "bpm": 0.2,
    },
    "latin": {
        "title": "Latin (Salsa, Reggaeton, Cumbia…)",
        "names": ("Warm-Up", "Heating Up", "Fuego", "Romantic Break", "Grand Finale", "Outro"),
        "allowed": {"warmup": (0, 0.2), "finale": (0.7, 9), "outro": (0.93, 9)},
        "pull": {"warmup": (0, 0.08), "finale": (0.8, 9), "outro": (0.97, 9)},
        "specials": {"peak": 0.5, "finale": 1.0},
        "calm": {},
        "smoke": 0.6,
        "flashes": 0.7,
        "colour": 0.2,
        "response": 0.05,
        "bpm": 0.1,
    },
    "afro": {
        "title": "Afro Night (Afrobeats, Amapiano…)",
        "names": ("Warm-Up", "Vibes", "Peak Time", "Slow Wine", "Grand Finale", "Outro"),
        "allowed": {"warmup": (0, 0.2), "finale": (0.7, 9), "outro": (0.93, 9)},
        "pull": {"warmup": (0, 0.08), "finale": (0.8, 9), "outro": (0.97, 9)},
        "specials": {"peak": 0.5, "finale": 1.0},
        "calm": {},
        "smoke": 0.6,
        "flashes": 0.5,
        "colour": 0.2,
        "response": 0.05,
        "bpm": 0.1,
    },
}
DEFAULT_EVENT = "festival"
STANDBY_STAGE = "finale"  # until the night is started: the show in full (a festival's Headliner)

LIFT = 0.3  # intensity (calm stages) and responsiveness follow the music's heat this much (against the stage) …
LIFT_MAX = 0.12  # … at most this far
SECTION_HEAT = {"drop": 1.0, "buildup": 0.8, "groove": 0.65, "breakdown": 0.3, "intro": 0.3, "outro": 0.3,
                "verse": 0.5, "chorus": 0.85, "bridge": 0.45}  # fmt: skip
SPECIALS_MOMENTS, SPECIALS_FREE = 0.25, 0.75  # specials knob: in the box below, big moments only, free above
REVEAL_WAIT_PHRASES = 4  # a group new tonight waits for a drop to be revealed, but at most this many phrases
GLIDE_S = 8.0  # the knobs follow a stage the music brings this quickly (1/e)
DROP_FLASH = 0.6  # flashes turned down: a big drop still flashes at least this much
HEAD_STROBE_FROM = 0.35  # the flashes knob from here: strobing heads strobe; below it they hold a steady beam
BIG_DROP = 0.5  # drops at least this big keep their full response and flash (the moment the lights hit)

# The operator's intensity level (the night card, 1..5): how hard the show plays, whatever the knobs say. 2 is the
# show as designed; 1 a step gentler; 3, 4 and 5 ever harder, 5 with a lot of strobing and very fast waves. The
# level reshapes the plans (push_plan: rebuilt in the background like movement) and plays on the frame at once
# (floors under some knobs, the waves). The flash limit (dmx/flashlimit.py, when it is on) and strobe_free hold at
# every level.
LEVELS = (1, 2, 3, 4, 5)
PLAIN_LEVEL = 2  # the show as designed
DEFAULT_LEVEL = 3  # until the operator picks one
LEVEL_FLOORS = {  # per level: knob → at least this, for the knobs the arc turns (one the operator holds stays put)
    3: {"response": 0.8, "flashes": 0.5, "movement": 0.4},
    4: {"response": 0.9, "flashes": 0.75, "groups": 0.75, "specials": SPECIALS_MOMENTS, "movement": 0.75},
    5: {"response": 1.0, "flashes": 1.0, "groups": 1.0, "specials": SPECIALS_FREE, "drops": 1.0, "movement": 1.0},
}
LEVEL_CEILINGS = {1: {"flashes": 0.5, "response": 0.75}}  # … and at most this
GENTLE_LIGHT = {"strobe": "beat", "hammer": "pulse", "run": "pulse", "flick": "beat", "random": "pulse"}
GENTLE_PARS = {"run": "chase", "sparkle": "color_pop"}
PUSH3_LIGHT = {"steady": "beat", "pulse": "beat", "breathe": "pulse", "accents": "beat"}
PUSH_PARS = {"none": "pulse", "pulse": "chase", "color_pop": "chase", "sparkle": "chase", "melody": "chase"}
SNAP_PATH = {"sweep": "swing", "nod": "bounce", "pendulum": "swing", "figure8": "circle", "still": "sweep"}
WILD_PATH = {**SNAP_PATH, "circle": "ballyhoo", "figure8": "ballyhoo", "rose": "ballyhoo", "knot": "ballyhoo"}
# Level 5 keeps the show's variety, played harder: a head light that already hits keeps its own way of hitting,
# a softer one takes the next hard one in turn (phrase by phrase, so the drops don't all look alike); the same for
# the pars and the formations.
LEVEL_PACE = {4: 1.5, 5: 2.0}  # the heads this many times as fast in the energetic phrases (Decision.pace)
HOT_LIGHT = ("strobe", "hammer", "run", "flick", "random", "alternate")
HARD_LIGHT = {
    "drop": ("strobe", "hammer", "flick", "strobe", "random", "hammer"),  # (strobing the most: it's level 5)
    "chorus": ("hammer", "flick", "strobe", "random", "alternate"),
    "groove": ("run", "flick", "random", "alternate"),
    "buildup": ("flick", "run", "random"),
}
HOT_PARS = ("chase", "alternate", "run", "sparkle")
HARD_PARS = ("run", "chase", "alternate", "sparkle")
HARD_FORMATIONS = ("wave", "mirror", "cross", "fan")
# The waves (levels 4 and 5): the rig's lights, stage left to right (by rank, so a bar's cells play in turn too),
# as one sequence a short shot runs through, very fast: across the whole rig in this many beats.
WAVE_SWEEP_BEATS = {4: 0.5, 5: 0.25}
WAVE_HOLD_S, WAVE_RELEASE_S = 0.04, 0.12  # each light: hit, held a moment, let go (no blip)
# The soft waves, a variation: one wave passage in WAVE_SOFT_EVERY plays them (a strobe-free set only them), one a
# bar on the one, slower across the rig, each light swelling up and dissolving into the next instead of a cut.
WAVE_SOFT_EVERY = 3
WAVE_PASSAGE_BARS = 2  # level 5 waves in passages of this many bars, one in WAVE_PASSAGE_EVERY (its third): a variation
WAVE_PASSAGE_EVERY = 3
WAVE_SOFT_SWEEP_BEATS = {4: 1.5, 5: 1.0}
WAVE_SOFT_S = 0.12, 0.08, 0.5  # rise, hold, release
WAVE_GLOW = 0.3  # while a wave runs, the lights' own glow at most this (their hits wait)
WAVE_WHITE = 0.6  # a wave shot runs this much towards white (a dark light shoots white)
# One after the other: across the stage (from stage left, from stage right), front to back (the row nearest the
# audience first), back again, from the middle out and to it. Front-back waves only on rigs with depth to them.
WAVE_DIRECTIONS = ("right", "back", "left", "front", "out", "in")
WAVE_DEPTH_M = 1.5  # the lights stand at least this far apart front to back: the waves go front to back too
DROPS_OWN_LOOK = 0.25  # drops at least this big bring their own look, also when looks are held


def calm_plan(plan: list, level: int, ambient: bool = False) -> list:
    """The director's plan at a movement level: 2 as it is, 1 without the wildest paths and at most "high"
    intensity, 0 smooth slow paths, beams that stay on (no flicks or kick on/off), no prism, no flash accents.
    The lights keep the director's brightness (only the intensity knob dims). `ambient` (at level 0): the
    warm-up's look (`ambient_look`)."""
    from dataclasses import replace

    if level >= 2:
        return plan
    out = []
    for d in plan:
        bright = d.intensity if d.brightness < 0 else d.brightness
        if level == 1:
            out.append(
                replace(
                    d,
                    movement=MODERATE_PATH.get(d.movement, d.movement),
                    movement2=MODERATE_PATH.get(d.movement2, d.movement2),
                    grouping=MODERATE_GROUPING.get(d.grouping, d.grouping),
                    intensity=min(d.intensity, 2),
                    brightness=bright,
                    pace=1.0,  # (a calm movement knob: the heads at their own speed, whatever the level)
                )
            )
        else:
            d = replace(
                d,
                movement=CALM_PATH.get(d.movement, d.movement),
                movement2=CALM_PATH.get(d.movement2, d.movement2),
                pace=1.0,
                head_light=CALM_LIGHT.get(d.head_light, d.head_light),
                beam_fx=CALM_BEAM.get(d.beam_fx, d.beam_fx),
                dynamics="steady" if d.dynamics == "impact" else d.dynamics,
                grouping=CALM_GROUPING.get(d.grouping, d.grouping),
                layer_split="none",  # (an accent layer plays the hits: on, off, on)
                sequence=show_prefs.calm(d.sequence),  # (its colours turning, no lights going out)
                intensity=min(d.intensity, 1),
                brightness=bright,
            )
            out.append(ambient_look(d) if ambient else d)
    return out


def ambient_palette(d) -> str:
    """The warm-up's palette for a phrase: the song's own one made calm (warm, gold or cool), and every other eight
    phrases the other side: cool after cozy, cozy after cool (each side's colours in turn)."""
    block = d.phrase // AMBIENT_TURN
    own = d.palette if d.palette in AMBIENT_PALETTES else AMBIENT_OF.get(d.palette, ("warm", "gold", "cool")[block % 3])
    if block % 2 == 0:
        return own
    other = COZY if own in COLD else COLD
    return other[block // 2 % len(other)]


def ambient_look(d):
    """The warm-up's look: the pars a static wash in a cozy palette (no hits), the heads steady beams in its
    colour, very slow (the calmest pace, the longest paths), a gobo (turning, where the director turned one)
    projected onto the floor."""
    from dataclasses import replace

    return replace(
        d,
        palette=ambient_palette(d),
        par_base="full",
        par_accent="none",
        head_light="steady" if d.head_light != "off" else "off",
        head_color="base" if d.head_color in ("white", "cycle") else d.head_color,
        movement=AMBIENT_PATH.get(d.movement, d.movement),
        movement2=AMBIENT_PATH.get(d.movement2, d.movement2),
        aim="crowd",
        beam_fx="gobo_rotate" if d.beam_fx == "gobo_rotate" else "gobo",
        dynamics="steady",
        intensity=0,  # the slowest paths, the slowest gobo turn, no accents
    )


def hold_looks(plan: list, hold: int, at_drops: bool = True) -> list:
    """Fewer look changes: one look held for `hold` phrases, but (`at_drops`) always a new one where a drop
    starts or ends (the drop lands with its own look). Each phrase keeps its own section and energy."""
    from dataclasses import fields, replace

    from amadeus.audio.model import DROP_THRESHOLD

    if hold <= 1:
        return plan
    look = [f.name for f in fields(plan[0]) if f.name not in OWN_FIELDS] if plan else []
    out, anchor = [], None
    for k, d in enumerate(plan):
        drop = d.drop_score >= DROP_THRESHOLD or d.section == "drop"
        was = k > 0 and (plan[k - 1].drop_score >= DROP_THRESHOLD or plan[k - 1].section == "drop")
        if anchor is None or k - anchor >= hold or (at_drops and drop != was):
            anchor = k
            out.append(d)
            continue
        out.append(replace(d, **{n: getattr(plan[anchor], n) for n in look}))
    return out


def _energetic(d) -> bool:
    """A phrase the intensity level pushes: a drop or a chorus, or a groove or build with energy."""
    return d.section in ("drop", "chorus") or (d.section in ("groove", "buildup") and d.intensity >= 2)


def push_plan(plan: list, level: int) -> list:
    """The director's plan at the operator's intensity level (1..5; PLAIN_LEVEL plays it as it is). 1: gentler,
    no head strobes, no hammer or run, flash accents only in the drops, the paths a step calmer (the brightness
    stays). 3: the energetic phrases hit harder: the heads on the kick, drops with flash accents and a step more
    energy. 4: the drops hammer (beams punching, then strobing), the pars chase, the top of a build strobes, the
    paths snap on the beat, the heads half as fast again (LEVEL_PACE), everything a step faster. 5: every
    energetic phrase at full energy and hitting hard, but each its own way: a head light that hits keeps its own,
    a softer one takes the next of the hard ones in turn (strobe, hammer, flick, random, run...), the top of a
    build strobes, the pars and formations likewise; the heads twice as fast. Calm parts (an intro, a breakdown,
    a verse) never strobe; the voiced triggers (dembow, cumbia, drums, dubstep) keep their own pars, a pour and an
    interleave keep their own light. The waves of levels 4 and 5 are played on the frame (ShowArc._waves)."""
    from dataclasses import replace

    if level == PLAIN_LEVEL or not plan:
        return plan
    out, turns = [], {}  # (how many of each section so far: each the next hard one)
    for k, d in enumerate(plan):
        bright = d.intensity if d.brightness < 0 else d.brightness
        own_pars = d.trigger in VOICED
        own_light = d.movement in ("pour", "interleave") or d.head_light == "off"
        if level < PLAIN_LEVEL:
            out.append(
                replace(
                    d,
                    head_light=d.head_light if own_light else GENTLE_LIGHT.get(d.head_light, d.head_light),
                    par_accent=GENTLE_PARS.get(d.par_accent, d.par_accent),
                    dynamics="steady" if d.dynamics == "impact" and d.section != "drop" else d.dynamics,
                    movement=MODERATE_PATH.get(d.movement, d.movement),
                    movement2=MODERATE_PATH.get(d.movement2, d.movement2),
                    intensity=min(d.intensity, 2),
                    brightness=bright,  # (gentler, not dimmer)
                )
            )
            continue
        nxt = plan[k + 1] if k + 1 < len(plan) else None
        into_drop = d.section == "buildup" and nxt is not None and nxt.section == "drop"
        change: dict = {}
        if not _energetic(d):  # calm parts: a little livelier from level 4, never strobing
            if level >= 4 and d.section not in ("intro", "outro"):
                change["intensity"] = min(d.intensity + 1, 3)
            out.append(replace(d, **change))
            continue
        drop = d.section == "drop"
        n = turns[d.section] = turns.get(d.section, -1) + 1
        lift = 1 if level == 3 else 2 if level == 4 else 3
        change["intensity"] = min(d.intensity + lift, 3) if drop or level >= 4 else d.intensity
        light = d.head_light
        if level == 3:
            light = PUSH3_LIGHT.get(light, light) if drop or d.section == "chorus" else light
        elif level == 4:
            light = "hammer" if drop else "strobe" if into_drop else PUSH3_LIGHT.get(light, light)
        elif into_drop:
            light = "strobe"
        elif light not in HOT_LIGHT or light == "alternate" and drop:
            hard = HARD_LIGHT.get(d.section, HARD_LIGHT["groove"])
            light = hard[n % len(hard)]
        if not own_light:
            change["head_light"] = light
        if not own_pars and level >= 4:
            if level == 5 and d.par_accent not in HOT_PARS:
                change["par_accent"] = HARD_PARS[(n + k) % len(HARD_PARS)]
            else:
                change["par_accent"] = PUSH_PARS.get(d.par_accent, d.par_accent)
        if level >= 4 and d.movement not in ("pour", "interleave"):
            change["pace"] = LEVEL_PACE[level]  # (the heads pan and tilt faster)
            wild = WILD_PATH if level == 5 and drop and n % 2 else SNAP_PATH  # (not every drop a ballyhoo)
            change["movement"] = wild.get(d.movement, d.movement)
            change["movement2"] = wild.get(d.movement2, d.movement2)
        runs = "run" in (change.get("head_light", d.head_light), change.get("par_accent", d.par_accent))
        if (drop and d.intensity >= 2 or level >= 4 and d.section in ("drop", "chorus")) and not runs:
            change["dynamics"] = "impact"  # white flashes on the big hits (a run is its own fast sequence: none)
        if level == 5 and d.formation == "sync" and d.movement not in ("twister", "pour"):
            change["formation"] = HARD_FORMATIONS[(n + k) % len(HARD_FORMATIONS)]  # (the beams apart, crossing)
        out.append(replace(d, **change))
    return out


def shape_plan(plan: list, shape: tuple) -> list:
    """The director's plan in the show arc's shape: (movement level, phrases a look is held, new look at drops,
    the warm-up's ambient look, the operator's intensity level, the operator's preferences: show/prefs.py key).
    The level pushes the director's plan first, the preferences follow; the knobs calm it after (a calm movement
    knob still calms a pushed plan)."""
    level = shape[4] if len(shape) > 4 else PLAIN_LEVEL
    pushed = push_plan(plan, level)
    if len(shape) > 5:  # the operator's preferences: after the level (they hold at every level), before the knobs
        pushed = show_prefs.shape(pushed, shape[5], level)
    return hold_looks(calm_plan(pushed, shape[0], len(shape) > 3 and shape[3]), shape[1], shape[2])


def _ramp(share: float, lo: float, hi: float) -> float:
    return min(max(share, lo), hi)


def fold_tempo(bpm: float, base: float) -> float:
    """The tempo against the base, half and double time folded together: 0.75..1.5."""
    r = bpm / base
    while r >= 1.5:
        r /= 2
    while r < 0.75:
        r *= 2
    return r


class ShowArc:
    """The night's clock, its detected stage and the knobs. `observe` once per frame with what plays (cheap),
    `apply` to the mixed states, `control` with the operator's messages, `snapshot` for the feed."""

    def __init__(self, rig: dict, path: Path | None = None, now: float | None = None):
        self.path = path or paths.CONFIG / FILE
        self.enabled = True
        self.event = DEFAULT_EVENT
        self.length = DEFAULT_LENGTH_S
        self.started: float | None = None  # wall clock (time.time) when the operator started the night (None: not yet)
        self.seen = 0.0  # wall clock of the last music heard (the night is over after a long silence)
        self.stage = STAGE_KEYS.index(STANDBY_STAGE)
        self.stage_since = 0.0  # night time the stage began
        self.locked = False  # the operator holds the stage
        self.picked = False  # the operator picked this stage: it stays, even outside its part of the night
        self.floor, self.floor_until = 0, 0.0  # after a pick: no stage before `floor` until night time `floor_until`
        self.warmup_done = False  # a pick moved the night past its warm-up: it does not come back tonight
        self.manual: dict[str, float] = {}
        self.lightshow = False  # the operator's show piece: every track played by the lightshow program
        self.named = ""  # the DJ's named show (director/style.py, NAMED): every track lit in it ("": none)
        self.level = DEFAULT_LEVEL  # the operator's intensity level (LEVELS): how hard the show plays
        self.uncle_joe = False  # the uplighting never goes dark (engine/uplights.py; joe() here, whatever plays)
        self.prefs = dict(show_prefs.DEFAULT)  # the operator's taste for the whole night (show/prefs.py)
        self.joe_colour: dict[str, tuple[float, float, float]] = {}  # each uplighter's last colour
        self.fast = self.slow = None  # heat, followed quickly and slowly
        self.bpm_fast = self.bpm_slow = None
        self.bpm_base: float | None = None  # the warm-up's tempo
        self.candidate, self.evidence = 0, 0.0  # the stage the music says, and for how long it has said so
        self.values = self._targets(0.5)
        self._revealed_saved: list[int] = []  # the groups tonight has already shown (_load)
        self.countdowns: list[float] = []  # night time of each countdown tonight
        self.countdown_for: dict[str, int | None] = {}  # per track tonight: the drop it counts into (None: none)
        self._load(now if now is not None else time.time())
        self._last_obs: float | None = None
        self._last_save = 0.0
        self._dirty = False
        self._levels: dict[str, int] = {}
        self._init_rig(rig)
        st = rig.get("stage", {})
        self.clear_s = float(st.get("fog_clear_s", OUTDOOR_CLEAR_S if st.get("outdoor") else DEFAULT_CLEAR_S))
        self.push: dict | None = None  # the operator's haze: {level, seconds}, pushing for `left` s, then held
        self.push_left = self.burst_left = self.burst_wait = 0.0

    # ------------------------------------------------------------ the rig: groups, specials, smoke

    def _init_rig(self, rig: dict):
        els = rig["elements"]
        by_fixture = {f["id"]: f for f in rig["fixtures"]}
        groups: list[list[str]] = []
        washes: dict[str, list[str]] = {}
        for e in els:  # pars, bars and other washes: per the rig's group, else per kind of fixture
            if e["kind"] not in ("head", "laser", "strobe", "blinder", "smoke", "inert") or e.get("uplight"):
                fx = by_fixture[e["fixture"]]
                washes.setdefault(fx.get("group") or fxlib.family(fx), []).append(e["id"])
        groups += sorted(washes.values(), key=len, reverse=True)  # the washes light the room first
        heads = [g["ids"] for g in head_groups(rig)]
        groups += sorted(heads, key=len)  # the biggest group of heads last: the night's reveal
        self.groups = [g for g in groups if g]
        self.member_of = {eid: k for k, g in enumerate(self.groups) for eid in g}
        model = {e["id"]: fxlib.get(by_fixture[e["fixture"]]["fixture"]) for e in els if e["kind"] == "head"}
        gobos = [
            k for k, g in enumerate(self.groups) if all("gobo" in model.get(eid, {}).get("beam_fx", {}) for eid in g)
        ]
        heads = [k for k, g in enumerate(self.groups) if all(eid in model for eid in g)]
        # the warm-up's heads: the smallest group with gobos (their patterns on the floor), else the smallest
        self.ambient_group = gobos[0] if gobos else heads[0] if heads else None
        # the share counts fixtures, not their cells: a bar of ten cells is one light (four 10-cell wall bars once
        # weighed 40 against 12 heads, and the biggest group of heads never came out of the box at a peak)
        fixture_of = {e["id"]: e["fixture"] for e in els}
        sizes = [len({fixture_of.get(eid, eid) for eid in g}) for g in self.groups]
        self.cumulative = [sum(sizes[: k + 1]) for k in range(len(sizes))]
        self.gain = [1.0] * len(self.groups)
        self.playing_groups = len(self.groups)
        self.bar, self.phrase_at, self.waited, self.reveal_now = -1, None, 0, False
        self.revealed: set[int] = set(self._revealed_saved) if self.started is not None else set()
        self.specials = {e["id"] for e in els if e["kind"] in ("laser", "strobe", "blinder")}
        self.strobes = {e["id"] for e in els if e["kind"] == "strobe"}
        self.special_gain = 1.0
        self.heads = {e["id"] for e in els if e["kind"] == "head"}
        self.lights = [e["id"] for e in els if e["kind"] not in ("smoke", "inert")]
        # the waves' sequences: every light but the specials, across the stage by rank (stage left to right, a
        # bar's cells in their order) and front to back by distance (a row of lights at once)
        lights = set(self.lights) - self.specials
        where = {e["id"]: geometry.position(rig, e, by_fixture[e["fixture"]]) for e in els if e["id"] in lights}
        wave = sorted((where[e["id"]][0], k, e["id"]) for k, e in enumerate(els) if e["id"] in lights)
        n = len(wave)
        self.wave_pos = {eid: (r / (n - 1) if n > 1 else 0.0) for r, (_, _, eid) in enumerate(wave)}
        ys = [p[1] for p in where.values()]
        front, back = (max(ys), min(ys)) if ys else (0.0, 0.0)
        deep = front - back >= WAVE_DEPTH_M
        self.wave_depth = {eid: (front - p[1]) / (front - back) for eid, p in where.items()} if deep else {}
        self.wave_ways = WAVE_DIRECTIONS if deep else tuple(w for w in WAVE_DIRECTIONS if w not in ("back", "front"))
        safety = rig.get("safety", {})
        self.strobe_free = bool(safety.get("strobe_free"))
        self.flash_hz = strobe.flash_hz(safety) or strobe.DIMMER_MAX_HZ  # (strobe-free: the waves go soft instead)
        self.hazers, self.foggers = set(), set()
        for e in els:
            if e["kind"] == "smoke":
                m = machine(e["id"], fxlib.get(by_fixture[e["fixture"]]["fixture"]))
                (self.hazers if m.haze else self.foggers).add(e["id"])
        self.uplighters = [e["id"] for e in els if e.get("uplight")]
        self.fog_credit = {eid: 0.0 for eid in self.foggers}
        self.fog_open = {eid: False for eid in self.foggers}
        self.fog_was = {eid: 0.0 for eid in self.foggers}
        self.smooth: dict[str, list[float]] = {}

    # ------------------------------------------------------------ the night's clock

    def elapsed(self, now: float) -> float:
        return 0.0 if self.started is None else max(0.0, now - self.started)

    def share(self, now: float) -> float:
        return self.elapsed(now) / self.length

    def _scaled(self, share: float, lo: float, hi: float) -> float:
        """A time constant: this share of the night, within lo..hi seconds."""
        return _ramp(self.length * share, lo, hi)

    # ------------------------------------------------------------ listening

    def observe(self, now: float, decision=None, bpm: float | None = None):
        """What plays now: the dominant deck's phrase (its intensity and section) and tempo; None: silence."""
        dt = 0.0 if self._last_obs is None else min(now - self._last_obs, 5.0)
        self._last_obs = now
        if decision is not None:
            if self.started is not None and now - self.seen > NEW_NIGHT_AFTER_S:
                self._end_night()  # (last night's: this one waits for the operator)
            self.seen = now
            heat = 0.6 * max(0, min(3, decision.intensity)) / 3 + 0.4 * SECTION_HEAT.get(decision.section, 0.6)
            self._listen(heat, bpm, dt)
            if self.started is not None:  # (standing by: the stage stays)
                self._detect(now, dt)
        self.values = self._glide(self._targets(self.heat(), now), dt)
        if now - self._last_save > (2 if self._dirty else 60):  # the operator's changes soon, the rest now and then
            self.save(now)

    def _listen(self, heat: float, bpm: float | None, dt: float):
        tf = self._scaled(0.012, 45, 600)  # the mix's heat over a few minutes …
        ts = self._scaled(0.07, 240, 2400)  # … and over a longer stretch: the trend is the difference
        kf, ks = 1 - math.exp(-dt / tf), 1 - math.exp(-dt / ts)
        self.fast = heat if self.fast is None else self.fast + (heat - self.fast) * kf
        self.slow = heat if self.slow is None else self.slow + (heat - self.slow) * ks
        if bpm and 40 < bpm < 250:
            self.bpm_fast = bpm if self.bpm_fast is None else self.bpm_fast + (bpm - self.bpm_fast) * kf
            self.bpm_slow = bpm if self.bpm_slow is None else self.bpm_slow + (bpm - self.bpm_slow) * ks
            if STAGE_KEYS[self.stage] == "warmup" or self.bpm_base is None:
                self.bpm_base = self.bpm_slow  # the warm-up's tempo: what "faster" means tonight

    def heat(self) -> float:
        """How hot the mix runs, 0..1: the tracks' energy, and the tempo against the warm-up's."""
        if self.fast is None:
            return MOODS[STAGE_KEYS[self.stage]][0]
        rel = 0.0
        if self.bpm_fast and self.bpm_base:
            rel = min(max((fold_tempo(self.bpm_fast, self.bpm_base) - 1.0) * 12.0, -0.5), 1.0)  # +8%: hot
        ev = EVENTS[self.event]
        w = ev["bpm"]
        return min(max((1 - w) * self.fast + w * (0.5 + 0.5 * rel) + ev.get("heat", 0.0), 0.0), 1.0)

    def trend(self) -> float:
        return 0.0 if self.fast is None or self.slow is None else self.fast - self.slow

    def scores(self, share: float) -> dict[str, float]:
        """How well each stage fits the music now (higher is better), with the event's nudges from the clock."""
        ev = EVENTS[self.event]
        h, tr = self.heat(), self.trend()
        out, closed = {}, self.closed(share * self.length)
        for k, key in enumerate(STAGE_KEYS):
            lo, hi = ev["allowed"].get(key, _ANYWHERE)
            if not lo <= share < hi and not (self.picked and k == self.stage):
                continue  # (a picked stage stays in the running: the music moves on from it in its own time)
            if k in closed:
                continue  # (the operator moved the night on: it does not go back)
            centre, likes = MOODS[key]
            v = -(((h - centre) / HEAT_WIDTH) ** 2) + TREND_WEIGHT * tr * likes
            plo, phi = ev["pull"].get(key, (9.0, 9.0))
            v += PULL if plo <= share < phi else 0.0
            v += STICK if k == self.stage else 0.0
            out[key] = v
        return out

    def closed(self, t: float) -> set[int]:
        """The stages the arc may not go to at night time `t`: the ones before the operator's pick, for a while (the
        warm-up for the rest of the night once a pick passed it). The picked stage itself is never closed."""
        out = set()
        if self.warmup_done:
            out.add(0)
        if t < self.floor_until:
            out.update(range(self.floor))
        out.discard(self.stage)
        return out

    def _pick(self, stage: int, now: float):
        """The operator moves the night to `stage`: the arc believes it and carries on from there. Its heat starts
        where the stage sits (it then follows the music again), and the stages before it stay closed a while."""
        self._enter(stage, now)
        self.picked = True
        self.floor = stage
        lo_share, lo, hi = PICK_SETTLE
        self.floor_until = self.elapsed(now) + self._scaled(lo_share, lo, hi)
        if stage > 0:
            self.warmup_done = True
        ev = EVENTS[self.event]
        w = ev["bpm"]
        rel = 0.0
        if self.bpm_fast and self.bpm_base:
            rel = min(max((fold_tempo(self.bpm_fast, self.bpm_base) - 1.0) * 12.0, -0.5), 1.0)
        fast = (MOODS[STAGE_KEYS[stage]][0] - w * (0.5 + 0.5 * rel) - ev.get("heat", 0.0)) / max(1 - w, 1e-6)
        self.fast = self.slow = min(max(fast, 0.0), 1.0)  # (heat() comes out at the stage's centre, no trend)

    def _detect(self, now: float, dt: float):
        """The stage the music fits best, once it has fitted best for a while (any order: the DJ's path)."""
        if self.locked:
            return
        sc = self.scores(self.share(now))
        if not sc:
            return
        best = STAGE_KEYS.index(max(sc, key=sc.get))
        if best == self.stage:
            self.candidate, self.evidence = best, 0.0
            return
        if best != self.candidate:
            self.candidate, self.evidence = best, 0.0
        self.evidence += dt
        if self.evidence >= self._scaled(0.015, 45, 480) or STAGE_KEYS[self.stage] not in sc:
            self._enter(best, now)
            self.picked = False  # (or at once: the night has passed the stage's place, e.g. the warm-up)

    def title(self, stage: int | None = None) -> str:
        return EVENTS[self.event]["names"][self.stage if stage is None else stage]

    def _enter(self, stage: int, now: float):
        self.stage, self.stage_since = stage, self.elapsed(now)
        self.candidate, self.evidence = stage, 0.0
        when = f"{_hm(self.elapsed(now))} of {_hm(self.length)}" if self.started is not None else "standing by"
        print(f"  ☾ show arc: {self.title()} ({when})", flush=True)
        self.save(now)

    def _new_night(self, now: float):
        self.started, self.stage, self.stage_since, self.candidate, self.evidence = now, 0, 0.0, 0, 0.0
        self.seen = now  # (the music may come a while after the start)
        self.picked = self.locked = self.warmup_done = False
        self.floor, self.floor_until = 0, 0.0
        self.fast = self.slow = self.bpm_fast = self.bpm_slow = self.bpm_base = None
        self.revealed = set()  # every surprise back in the box
        self.countdowns, self.countdown_for = [], {}
        print(
            f"  ☾ show arc: the night ({EVENTS[self.event]['title']}, {_hm(self.length)}) starts in {self.title()}",
            flush=True,
        )

    def _end_night(self, stage: str = STANDBY_STAGE):
        """Back to standing by: no clock, the stage held (the show in full) until the operator starts a night."""
        self.started, self.stage, self.stage_since = None, STAGE_KEYS.index(stage), 0.0
        self.candidate, self.evidence = self.stage, 0.0
        self.locked = self.picked = self.warmup_done = False
        self.floor, self.floor_until = 0, 0.0
        self.revealed = set()
        self.countdowns, self.countdown_for = [], {}
        self.fast = self.slow = self.bpm_fast = self.bpm_slow = self.bpm_base = None

    # ------------------------------------------------------------ the knobs

    def stage_progress(self, now: float) -> float:
        """How far into its stage the night is, 0..1: a stage runs its course over a fifth of the night (the
        outro over the last few percent)."""
        span = (0.05 if STAGE_KEYS[self.stage] == "outro" else 0.2) * self.length
        return min(max((self.elapsed(now) - self.stage_since) / span, 0.0), 1.0)

    def _targets(self, heat: float, now: float | None = None) -> dict[str, float]:
        key, ev = STAGE_KEYS[self.stage], EVENTS[self.event]
        q = self.stage_progress(now if now is not None else time.time())
        out = {k: a + (b - a) * q for k, (a, b) in zip(PROFILE_KNOBS, PROFILES[key])}
        out["specials"] = ev["specials"].get(key, 0.0)
        calm = ev["calm"].get(key)
        out["intensity"] = 1.0 if calm is None else calm[0] + (calm[1] - calm[0]) * q
        out["smoke"] *= ev["smoke"]
        out["flashes"] *= ev["flashes"]
        out["colour"] += ev["colour"]
        for k, v in ev.get("lift", {}).items():
            out[k] += v
        lift = min(max(LIFT * (heat - MOODS[key][0]), -LIFT_MAX), LIFT_MAX)
        if calm is not None:  # (a stage at full intensity stays at full)
            out["intensity"] += lift
        out["response"] += lift + ev["response"]
        return {k: min(max(v, 0.0), 1.0) for k, v in out.items()}

    def _glide(self, target: dict[str, float], dt: float, snap: bool = False) -> dict[str, float]:
        """The arc's values follow the stage within seconds (a stage the music brings: a crossfade, not a jump);
        a stage, event or knob the operator picks applies at once (`snap`)."""
        k = 1.0 if snap else 1 - math.exp(-dt / GLIDE_S) if dt else 0.0
        target = self._at_level(target)
        out = {}
        for name in KNOBS:
            if name in self.manual:
                out[name] = self.manual[name]
            else:
                cur = self.values.get(name, target[name])
                out[name] = cur + (target[name] - cur) * k
        return out

    def _at_level(self, target: dict[str, float]) -> dict[str, float]:
        """The arc's knobs under the operator's intensity level: floors (levels 3..5) and ceilings (level 1)."""
        lo, hi = LEVEL_FLOORS.get(self.level, {}), LEVEL_CEILINGS.get(self.level, {})
        if not lo and not hi:
            return target
        return {k: min(max(v, lo.get(k, 0.0)), hi.get(k, 1.0)) for k, v in target.items()}

    def value(self, name: str) -> float:
        return 1.0 if not self.enabled else self.values[name]

    def _level(self, name: str, edges: tuple[float, ...]) -> int:
        """A knob in levels (0 .. len(edges)), with hysteresis: a gliding knob doesn't flip back and forth."""
        v = self.values[name]
        cur = self._levels.get(name, len(edges))
        want = sum(v >= e for e in edges)
        if want != cur:
            edge = edges[min(want, cur)]
            if abs(v - edge) >= LEVEL_HYSTERESIS or abs(want - cur) > 1:
                cur = want
        self._levels[name] = cur
        return cur

    def movement_level(self) -> int:
        """The heads' movement level for the plans: 0 calm, 1 moderate, 2 as directed."""
        return self._level("movement", MOVE_LEVELS) if self.enabled else 2

    def hold(self) -> int:
        """How many phrases a look is held for (1: every phrase as directed)."""
        return HOLD_PHRASES[self._level("changes", CHANGE_LEVELS)] if self.enabled else 1

    def plan_shape(self) -> tuple:
        """What the plans are shaped to (show/tracks.py rebuilds a track's engine when it changes): the movement
        level, how many phrases a look is held, whether a drop still brings its own look (not for small drops),
        the warm-up's ambient look (in the warm-up while the heads are calm), the intensity level and the
        preferences (not in the lightshow: it plays the plan as its director made it)."""
        if self.lightshow:  # the program plays the plan as its director made it
            return 2, 1, True, False, PLAIN_LEVEL
        if show_prefs.ambient(self.prefs):  # slow light all night: no knob or level has the tracks planned again
            return 2, 1, True, False, PLAIN_LEVEL, show_prefs.key(self.prefs)
        move = self.movement_level()
        drops = self._level("drops", (DROPS_OWN_LOOK,)) == 1 if self.enabled else True
        return move, self.hold(), drops, self.ambient(), self.level, show_prefs.key(self.prefs)

    def ambient(self) -> bool:
        """The warm-up's ambient look (shape_plan): in the warm-up while the heads are calm. A rig without heads (a
        few pars and an effect light) has no head movement to turn up: there the reaction knob decides, as the
        look's static wash is what it gives up (low: the cozy wash; up: the lights hit with the music)."""
        if not (self.enabled and STAGE_KEYS[self.stage] == "warmup"):
            return False
        if self.heads:
            return self.movement_level() == 0
        return self._level("response", MOVE_LEVELS) == 0

    def drop_strength(self) -> float | None:
        """For the engines (looks.py, the drop moment): None lands drops in full."""
        return self.values["drops"] if self.enabled else None

    def colour_variety(self) -> float | None:
        """For the engines (looks.py): None leaves the colours as designed."""
        return self.values["colour"] if self.enabled else None

    def countdown(self, track: str, a, plan: list, now: float) -> int | None:
        """The phrase of this track's drop the LED wall counts into (3-2-1 DROP!), or None. Decided once per track
        as it takes over: a peak's moment (COUNTDOWN_STAGES), once or twice a night, well apart."""
        if track in self.countdown_for:
            return self.countdown_for[track]
        at, el = None, self.elapsed(now)
        gap = max(COUNTDOWN_GAP[0] * self.length, COUNTDOWN_GAP[1])
        if (
            self.started is not None
            and STAGE_KEYS[self.stage] in COUNTDOWN_STAGES
            and el - self.stage_since >= COUNTDOWN_AFTER_S
            and len(self.countdowns) < COUNTDOWNS_PER_NIGHT
            and all(el - c >= gap for c in self.countdowns)
        ):
            at = countdown_drop(a, plan)
        self.countdown_for[track] = at
        if at is not None:
            self.countdowns.append(el)
            print(f"  ☾ show arc: the wall counts into this track's drop ({len(self.countdowns)} tonight)", flush=True)
            self.save(now)
        return at

    # ------------------------------------------------------------ the frame

    def apply(self, states: dict, engine, t: float, dt: float):
        """Shape the mixed frame (in place): responsiveness, the groups that play, specials, intensity, flashes
        and smoke. `engine`: the dominant deck's (its bars and drops), `t` its position."""
        if getattr(engine, "program", "") == AMBIENCE:  # slow light: as it plays (no waves, no hits to follow)
            if self.enabled:
                self._as_programmed(states)
            return
        if not self.enabled:
            self._waves(states, engine, t)
            return
        if self.lightshow:
            self._waves(states, engine, t)
            self._as_programmed(states)
            return
        self._respond(states, engine, t, dt)
        self._waves(states, engine, t)  # (on the hits as played; the groups that rest stay dark)
        self._group_gains(engine, t, dt)
        sp = self.value("specials")  # in the box, out for the big moments only, or free (as directed)
        moment = engine is not None and engine.big_moment(t)
        on = sp >= SPECIALS_FREE or (sp >= SPECIALS_MOMENTS and moment)
        self.special_gain = _towards(self.special_gain, 1.0 if on else 0.0, dt, 0.25 if on and moment else 1.5)
        level = self.value("intensity")
        by_hand = "intensity" in self.manual
        flashes = self.value("flashes")
        if engine is not None and self.value("drops") >= BIG_DROP and engine.in_drop_moment(t):
            flashes = max(flashes, DROP_FLASH)  # the drop's white hit stays (softer when flashes are down)
        for eid in self.lights:
            s = states.get(eid)
            if s is None:
                continue
            g = self.gain[self.member_of[eid]] if eid in self.member_of else 1.0
            if s.strobe_hz > 0 and flashes < HEAD_STROBE_FROM:  # a strobing head: its flashes held as a steady beam
                s.strobe_hz = 0.0  # (a strobe light keeps its flash, on the dimmer: it is never a steady light)
                s.gate = 1.0 if eid in self.heads else s.gate
            if eid in self.specials:
                g = self.special_gain if self.special_gain > 0.02 else 0.0  # (a laser off is off)
                if eid in self.strobes:
                    g *= flashes
            if by_hand:  # the operator's Brightness: a dimmer, like a group's ceiling (0 is dark)
                s.dimmer *= g * level
                s.white *= g * level * flashes
            else:  # the night's own calm: a lower glow, a strike stays full
                s.dimmer = strike_scale(s.dimmer, level) * g
                s.white = strike_scale(s.white, level) * g * flashes
        self._smoke(states)

    def _as_programmed(self, states: dict):
        """The lightshow (and the ambience program) plays the frame as it is: every group and the
        specials; only the intensity and the flashes the operator holds dim it."""
        level, flashes = self.manual.get("intensity", 1.0), self.manual.get("flashes", 1.0)
        self.special_gain = 1.0
        for eid in self.lights:
            s = states.get(eid)
            if s is None:
                continue
            s.dimmer *= level
            s.white *= level * (flashes if eid in self.strobes else 1.0)
        self._smoke(states)

    def wave_starts(self, engine, t: float) -> list[tuple[float, float, str, bool]]:
        """The waves running at t, or about to (levels 4 and 5): (start, sweep seconds, direction, soft), in order.
        Level 4: a wave on the one of every other bar in the drops and choruses; level 5: in one 2-bar passage
        in three of a phrase (bars 5-6, 11-12...; the phrase's own look in between), one on every beat of the drops
        and choruses (every other beat where that would flash a light faster than the set allows) and on the one of
        every bar in the energetic grooves and builds. Not over a timecode show. One wave passage in
        WAVE_SOFT_EVERY plays soft waves, one a bar (a strobe-free set only those). Never in the drop moment (its
        timing is the director's), never in calm parts."""
        if self.level < 4 or engine is None or not len(engine.beats) or not len(engine.downbeat_times):
            return []
        if getattr(engine, "program", "") == "timecode":  # (a timecode show places every light itself)
            return []
        beats, downs = engine.beats, engine.downbeat_times
        guard = 1.0 / max(self.flash_hz, 1.0)  # (a wave has the lights from this long before it: _waves)
        i = int(np.searchsorted(beats, t, "right")) - 1
        out = []
        for b in range(max(i - 1, 0), i + 3):
            if b + 1 >= len(beats):
                break
            start = float(beats[b])
            if start > t + guard:
                break
            period = float(beats[b + 1] - beats[b])
            bar = int(np.searchsorted(downs, start + 1e-3, "right")) - 1
            if bar < 0:
                continue
            beat = b - int(np.searchsorted(beats, downs[bar] - 1e-3))
            k, d = engine.decision_at(start)
            if not _energetic(d) or engine.in_drop_moment(start) or engine.in_drop_moment(start - guard):
                continue
            big = d.section in ("drop", "chorus")
            sweep = WAVE_SWEEP_BEATS[self.level] * period
            # a light flashes once a wave; the next wave may come the other way (the last light of this one is the
            # first of the next): every other beat where that would come faster than the set's flash limit
            every = 1 if (period - sweep) * self.flash_hz >= 1.0 else 2
            # the phrase in 2-bar passages from its start: level 5 waves in one in three (the phrase's own look,
            # pushed, in the others); one wave passage in WAVE_SOFT_EVERY soft
            passage = (bar - int(np.searchsorted(downs, d.start - 1e-3))) // WAVE_PASSAGE_BARS
            soft = self.strobe_free or (passage // WAVE_PASSAGE_EVERY + k) % WAVE_SOFT_EVERY == WAVE_SOFT_EVERY - 1
            if self.level == 4:
                on, spacing = big and beat == 0 and bar % 2 == 1, 8
            elif passage % WAVE_PASSAGE_EVERY != WAVE_PASSAGE_EVERY - 1:
                on, spacing = False, 4
            elif big and not soft:
                on, spacing = beat % every == 0, every
            else:
                on, spacing = beat == 0, 4
            if on:  # each wave the next way (counted in waves, so every way comes round, whatever the spacing)
                way = self.wave_ways[(bar * 4 + beat) // spacing % len(self.wave_ways)]
                out.append((start, WAVE_SOFT_SWEEP_BEATS[self.level] * period if soft else sweep, way, soft))
        return out

    def _waves(self, states: dict, engine, t: float):
        """Levels 4 and 5: a short shot runs through the rig's lights in sequence, very fast (wave_starts): each
        light hit, held a moment, let go, towards white. While a wave runs it has the lights to itself, from one
        flash period before it to one after (the set's flash limit): their own hits wait, their glow stays low, so
        no light is hit twice too fast. A head strobing keeps its strobe; the groups resting stay dark (their gain
        is applied after)."""
        runs = self.wave_starts(engine, t)
        if not runs:
            return
        guard = 1.0 / max(self.flash_hz, 1.0)
        for eid, pos in self.wave_pos.items():
            env, owned = 0.0, False
            mid = abs(2 * pos - 1)  # (from the middle: 0, at the sides: 1)
            depth = self.wave_depth.get(eid, 0.0)  # (the front row: 0, the back: 1)
            ways = {"right": pos, "left": 1 - pos, "out": mid, "in": 1 - mid, "back": depth, "front": 1 - depth}
            for start, sweep, way, soft in runs:
                at = start + ways[way] * sweep
                rise, hold, release = WAVE_SOFT_S if soft else (0.0, WAVE_HOLD_S, WAVE_RELEASE_S)
                if start - guard <= t <= start + sweep + rise + hold + release + guard:
                    owned = True
                if t >= at:
                    env = max(env, _swell(t - at, rise, hold, release))
            if not owned:
                continue
            s = states.get(eid)
            if s is None:
                s = states[eid] = State()
            if s.strobe_hz > 0:
                continue
            glow = min(s.dimmer * s.gate, WAVE_GLOW)
            if env > glow:
                w = WAVE_WHITE if max(s.r, s.g, s.b) > 0.05 else 1.0
                s.r, s.g, s.b = (c + (1.0 - c) * w * env for c in (s.r, s.g, s.b))
            s.dimmer, s.gate = max(glow, env), 1.0
            s.white = min(s.white, s.dimmer)

    def _respond(self, states: dict, engine, t: float, dt: float):
        """Low responsiveness: the lights follow the music's hits less and glow more (a slow follower, mixed in);
        full responsiveness: as the engine plays it. The drop moment always gets its full response."""
        r = self.value("response")
        drop = engine is not None and self.value("drops") >= BIG_DROP and engine.in_drop_moment(t)
        tau = 0.35 + 1.2 * (1.0 - r)
        k = 1 - math.exp(-dt / tau) if dt else 1.0
        for eid in self.lights:
            s = states.get(eid)
            if s is None or eid in self.specials or s.strobe_hz > 0:  # (a strobe stays crisp, or holds steady)
                self.smooth.pop(eid, None)
                continue
            fields = ("dimmer", "white") if eid in self.heads else ("dimmer", "white", "r", "g", "b")
            raw = [getattr(s, f) for f in fields]
            sm = self.smooth.get(eid)
            if sm is None or drop or r >= 0.999:
                self.smooth[eid] = raw
                continue
            sm = [a + (b - a) * k for a, b in zip(sm, raw)]
            self.smooth[eid] = sm
            for f, a, b in zip(fields, sm, raw):
                setattr(s, f, a + (b - a) * r)

    def _group_gains(self, engine, t: float, dt: float):
        """How many groups play: the first ones in the list (washes, then heads, the smaller groups first: the big
        ones are kept for later). The arc changes them on a phrase line; a group that hasn't played yet tonight is
        a surprise kept in the box until a drop reveals it (or a few phrases at most). When the operator holds the
        knob, the change comes on the next bar. Groups fade in over two seconds (at once on a drop), out over four.
        The warm-up's ambient look plays the smallest group of heads with gobos as well (its gobos on the floor;
        without gobos the smallest group of heads): slow beams over the static wash, never a frozen picture."""
        n = len(self.groups)
        if not n:
            return
        v = self.value("groups")  # the share of the rig's lights, in whole groups
        want = (
            0
            if v < 0.05
            else next((k + 1 for k, c in enumerate(self.cumulative) if c >= v * self.cumulative[-1] - 0.5), n)
        )
        if engine is None:
            self.playing_groups, self.bar, self.phrase_at = min(self.playing_groups, want), -1, None
        else:
            bar, phrase = engine.bar_info(t), (id(engine), engine.decision_at(t)[0])
            new_bar, new_phrase = bar != self.bar, phrase != self.phrase_at
            drop = new_phrase and phrase[1] in engine.drop_idx
            if want <= self.playing_groups:
                self.waited = 0  # (counts the phrases more lights have been wanted)
            elif new_phrase:
                self.waited += 1
            if self.phrase_at is None:  # music (again): the night's groups at once, but no surprise out of the box
                shown = next((k for k in range(n) if k not in self.revealed), n)
                self.playing_groups = want if not self.revealed else min(want, shown)
            elif want < self.playing_groups and (new_phrase or ("groups" in self.manual and new_bar)):
                self.playing_groups = want
            elif want > self.playing_groups:
                ready = new_phrase or ("groups" in self.manual and new_bar)
                surprise = self.playing_groups not in self.revealed
                big = drop and self.value("drops") >= BIG_DROP  # a big drop: the moment a surprise comes out
                if ready and (not surprise or big or self.waited >= REVEAL_WAIT_PHRASES or "groups" in self.manual):
                    self.playing_groups = want if big or not surprise else self.playing_groups + 1
                    self.waited = 0
                    self.reveal_now = big  # at once on a big drop; otherwise a gentle fade on the phrase line
            self.bar, self.phrase_at = bar, phrase
        gobos = self.ambient_group if want and self.ambient() else None
        for k in range(n):
            on = k < self.playing_groups or k == gobos
            if on and engine is not None:
                self.revealed.add(k)
            fade = 0.05 if on and self.reveal_now else 3.0 if on else 4.0
            self.gain[k] = _towards(self.gain[k], 1.0 if on else 0.0, dt, fade)

    def _smoke(self, states: dict):
        """Hazers: their output scaled. Foggers fire in bursts: a share of the bursts goes out (every other one
        at half), never a cut-off burst."""
        amount = self.value("smoke")
        for eid in self.hazers:
            s = states.get(eid)
            if s is not None:
                v = s.dimmer * amount
                s.dimmer = v if v >= 0.05 else 0.0
        for eid in self.foggers:
            s = states.get(eid)
            if s is None:
                continue
            if s.dimmer > 0 and self.fog_was[eid] <= 0:  # a burst begins: does this one go out?
                self.fog_credit[eid] += amount
                self.fog_open[eid] = self.fog_credit[eid] >= 1.0 - 1e-6
                if self.fog_open[eid]:
                    self.fog_credit[eid] -= 1.0
            self.fog_was[eid] = s.dimmer
            if not self.fog_open[eid] or amount <= 0.0:
                s.dimmer = 0.0

    def haze(self, states: dict, engine, t: float, dt: float):
        """The operator's haze push (with the hazers' own levels, whatever the arc does): the hazers at the push's
        level for its seconds, then the room kept as hazy as the push made it, with bursts at that level (a level
        the operator has seen make haze), on the beat, as often as the room loses it (fog.py's clearing). The
        bursts don't depend on what the machine makes: the push and the hold scale with it alike."""
        if self.push is None or not self.hazers:
            return
        level = self.push["level"]
        on = False
        if self.push_left > 0:
            self.push_left -= dt
            on = True
        elif self.burst_left > 0:
            self.burst_left -= dt
            self.burst_wait -= dt
            on = True
        else:
            burst, every = self._hold_bursts()
            self.burst_wait -= dt
            beat = engine is None or bool(((engine.beats > t - dt) & (engine.beats <= t)).any())
            if self.burst_wait <= 0 and beat:  # due: the next beat starts the burst
                self.burst_left, self.burst_wait = burst - dt, every
                on = True
        for eid in self.hazers:
            s = states.get(eid)
            if s is None:
                s = states[eid] = State()
            s.dimmer = level if on else 0.0

    def _hold_bursts(self) -> tuple[float, float]:
        """(a hold burst's length, the time from one to the next): as often as the operator says (`every`: they
        see the haze go), else what the room loses meanwhile, the haze of `seconds` clearing in `clear_s`."""
        seconds = self.push["seconds"]
        burst = min(max(seconds / 10, HAZE_HOLD_BURST_S[0]), HAZE_HOLD_BURST_S[1])
        every = self.push.get("every") or burst * self.clear_s / seconds
        return burst, max(every, burst + MIN_GAP_S)

    def joe(self, states: dict) -> None:
        """Uncle Joe: whatever plays (a drop's blackout, between tracks, no music at all), every uplighter stays lit
        at least at JOE_LEVEL, steady, in the last colour it played (warm white before it played one)."""
        if not self.uncle_joe:
            return
        for eid in self.uplighters:
            s = states.get(eid)
            if s is None:
                continue
            rgb = (s.r, s.g, s.b)
            if s.lit > 0.05 and max(rgb) > 0.05:
                self.joe_colour[eid] = rgb
            if s.lit < JOE_LEVEL or s.strobe_hz > 0:
                s.strobe_hz, s.gate = 0.0, 1.0
                s.dimmer = max(s.dimmer, JOE_LEVEL)
                if max(rgb) <= 0.05:
                    s.r, s.g, s.b = self.joe_colour.get(eid, JOE_WARM)

    def haze_status(self) -> dict | None:
        if self.push is None:
            return None
        mode = "push" if self.push_left > 0 else "hold"
        every = round(self._hold_bursts()[1])  # (as it plays: said, or from the room)
        return {**self.push, "every": every, "mode": mode, "left": round(max(self.push_left, 0.0), 1)}

    # ------------------------------------------------------------ the operator

    def control(self, msg: dict, now: float | None = None):
        """A message from the app: {"type": "arc", …} with any of
        knob: {name: value} (the operator takes it over), auto: name | "all" (back to the arc),
        stage: key (force it; before the night starts: the stage it stands by in), lock: bool, length_s: seconds,
        event: type, start: true (start the night: its first stage, the clock runs, the music decides from there),
        reset: true (end the night: stand by again), enabled: bool,
        haze: {level: 0..1, seconds, every} (push the hazers, then keep the room that hazy: a burst every `every` s)
        | "auto" (back to the show), lightshow: bool (every track played as a show piece), named: a named show's key
        | "" (the DJ's fixed style for the set, or none), level: the operator's intensity level (LEVELS),
        uncle_joe: bool (the uplighting never goes dark), prefs: {name: step} (the operator's preferences,
        show/prefs.py)."""
        now = time.time() if now is None else now
        haze = msg.get("haze")
        if isinstance(haze, dict):
            level = min(max(float(haze.get("level", 0.5)), 0.05), 1.0)
            seconds = min(max(float(haze.get("seconds", 30)), HAZE_PUSH_S[0]), HAZE_PUSH_S[1])
            self.push = {"level": round(level, 2), "seconds": round(seconds)}
            if haze.get("every"):
                self.push["every"] = round(min(max(float(haze["every"]), HAZE_EVERY_S[0]), HAZE_EVERY_S[1]))
            self.push_left, self.burst_left, self.burst_wait = seconds, 0.0, self._hold_bursts()[1]
        elif haze == "auto":
            self.push = None
        for name, v in (msg.get("knob") or {}).items():
            if name in KNOBS:
                self.manual[name] = min(max(float(v), 0.0), 1.0)
        auto = msg.get("auto")
        if auto == "all":
            self.manual.clear()
        elif auto in KNOBS:
            self.manual.pop(auto, None)
        if msg.get("start") and self.started is None:
            self._new_night(now)
        if msg.get("stage") in STAGE_KEYS:
            if self.started is not None:
                self._pick(STAGE_KEYS.index(msg["stage"]), now)
            else:
                self._enter(STAGE_KEYS.index(msg["stage"]), now)  # (standing by: it stays there anyway)
        if "lock" in msg and self.started is not None:  # (standing by, the stage stays anyway)
            self.locked = bool(msg["lock"])
        if msg.get("event") in EVENTS:
            self.event = msg["event"]
        if "length_s" in msg:
            self.length = _ramp(float(msg["length_s"]), MIN_LENGTH_S, MAX_LENGTH_S)
        if msg.get("reset"):
            self._end_night()
            print(f"  ☾ show arc: the night is over, standing by in {self.title()}", flush=True)
        if "enabled" in msg:
            self.enabled = bool(msg["enabled"])
        if "lightshow" in msg:
            self.lightshow = bool(msg["lightshow"])
            print(f"  ☾ show arc: lightshow {'on' if self.lightshow else 'off'}", flush=True)
        if "named" in msg and (msg["named"] or "") in (*NAMED, ""):
            self.named = msg["named"] or ""
            print(f"  ☾ show arc: named show {NAMED[self.named].title if self.named else 'off'}", flush=True)
        if "uncle_joe" in msg:
            self.uncle_joe = bool(msg["uncle_joe"])
            print(f"  ☾ show arc: Uncle Joe {'on: the uplighting stays lit' if self.uncle_joe else 'off'}", flush=True)
        if isinstance(msg.get("prefs"), dict):
            was = self.prefs
            self.prefs = show_prefs.clean({**self.prefs, **msg["prefs"]})
            if self.prefs != was:
                changed = ", ".join(f"{k} {v}" for k, v in self.prefs.items() if was.get(k) != v)
                print(f"  ☾ show arc: preferences: {changed}", flush=True)
        if "level" in msg:
            try:
                level = int(msg["level"])
            except (TypeError, ValueError):
                level = self.level
            if level in LEVELS and level != self.level:
                self.level = level
                print(f"  ☾ show arc: intensity level {level}", flush=True)
        snap = any(k in msg for k in ("stage", "event", "start", "reset", "enabled", "auto", "length_s", "level"))
        self.values = self._glide(self._targets(self.heat(), now), 0.0, snap)
        self._dirty = True  # saved within a few seconds (a slider sends many of these)

    def snapshot(self, now: float) -> dict:
        """For the feed: the clock, the stage, the music's heat and every knob (and which the operator holds)."""
        return {
            "on": self.enabled,
            "running": self.started is not None,
            "length": round(self.length),
            "elapsed": None if self.started is None else round(self.elapsed(now), 1),
            "stage": STAGE_KEYS[self.stage],
            "stages": [[k, n] for k, n in zip(STAGE_KEYS, EVENTS[self.event]["names"])],
            "event": self.event,
            "events": [[k, e["title"]] for k, e in EVENTS.items()],
            "locked": self.locked,
            "picked": self.picked,
            "closed": [STAGE_KEYS[k] for k in sorted(self.closed(self.elapsed(now)))],
            "heat": round(self.heat(), 3),
            "trend": round(self.trend(), 3),
            "bpm": round(self.bpm_fast, 1) if self.bpm_fast else None,
            "base_bpm": round(self.bpm_base, 1) if self.bpm_base else None,
            "values": {k: round(v, 3) for k, v in self.values.items()},
            "manual": sorted(self.manual),
            "groups": len(self.groups),
            "playing": self.playing_groups,
            "movement_level": self.movement_level(),
            "hold": self.hold(),
            "drop_look": self.plan_shape()[2],
            "ambient": self.plan_shape()[3],
            "hazers": len(self.hazers),
            "haze": self.haze_status(),
            "lightshow": self.lightshow,
            "named": self.named,
            "named_shows": named_shows(),
            "level": self.level,
            "levels": len(LEVELS),
            "uncle_joe": self.uncle_joe,
            "uplighters": len(self.uplighters),
            "prefs": show_prefs.snapshot(self.prefs),
        }

    # ------------------------------------------------------------ remembered between engine starts

    def save(self, now: float):
        self._last_save, self._dirty = now, False
        data = {
            "enabled": self.enabled,
            "event": self.event,
            "length_s": self.length,
            "started": self.started,
            "seen": self.seen,
            "stage": STAGE_KEYS[self.stage],
            "stage_since": self.stage_since,
            "locked": self.locked,
            "picked": self.picked,
            "floor": [self.floor, self.floor_until],
            "warmup_done": self.warmup_done,
            "standby": None if self.started is not None else STAGE_KEYS[self.stage],
            "manual": self.manual,
            "lightshow": self.lightshow,
            "named": self.named,
            "level": self.level,
            "uncle_joe": self.uncle_joe,
            "prefs": self.prefs,
            "revealed": sorted(getattr(self, "revealed", ())),
            "countdowns": self.countdowns,
            "heat": [self.fast, self.slow],
            "bpm": [self.bpm_fast, self.bpm_slow, self.bpm_base],
        }
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
            system.replace(tmp, self.path)
        except OSError:
            pass

    def _load(self, now: float):
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        self.enabled = bool(d.get("enabled", True))
        self.event = d.get("event") if d.get("event") in EVENTS else DEFAULT_EVENT
        self.length = _ramp(float(d.get("length_s", DEFAULT_LENGTH_S)), MIN_LENGTH_S, MAX_LENGTH_S)
        self.manual = {k: float(v) for k, v in (d.get("manual") or {}).items() if k in KNOBS}
        self.locked = bool(d.get("locked", False))
        self.level = d.get("level") if d.get("level") in LEVELS else DEFAULT_LEVEL  # (the operator's: it stays)
        self.uncle_joe = bool(d.get("uncle_joe", False))  # (a safety setting: it stays, night after night)
        self.prefs = show_prefs.clean(d.get("prefs"))  # (the operator's taste: it stays, night after night)
        recent = now - float(d.get("seen") or 0) <= NEW_NIGHT_AFTER_S
        if recent:
            self.seen = float(d["seen"])
            self.lightshow = bool(d.get("lightshow", False))  # (on for this night only)
            self.named = d.get("named") if d.get("named") in NAMED else ""  # (the DJ's set: this night only)
        if d.get("started") is None or not recent:
            if d.get("standby") in STAGE_KEYS:  # (the stage the operator stands by in)
                self.stage = STAGE_KEYS.index(d["standby"])
            return  # the knobs and the length stay; the night itself waits for the operator to start it
        self.started = float(d["started"])
        self._revealed_saved = [int(k) for k in d.get("revealed") or []]
        self.countdowns = [float(c) for c in d.get("countdowns") or []]
        self.stage = STAGE_KEYS.index(d["stage"]) if d.get("stage") in STAGE_KEYS else 0
        self.stage_since = float(d.get("stage_since", 0.0))
        self.picked = bool(d.get("picked", False))
        self.floor, self.floor_until = (d.get("floor") or [0, 0.0])[:2]
        self.warmup_done = bool(d.get("warmup_done", False))
        self.fast, self.slow = (d.get("heat") or [None, None])[:2]
        self.bpm_fast, self.bpm_slow, self.bpm_base = (d.get("bpm") or [None, None, None])[:3]


def countdown_drop(a, plan: list) -> int | None:
    """The drop a countdown fits: the song's first main drop (director/arc.py), straight after a build or a
    breakdown (a countdown needs the tension before it)."""
    roles = song_arc(a)
    for i, d in enumerate(plan):
        if i == 0 or i >= len(roles) or roles[i]["role"] != "main_drop" or d.section != "drop":
            continue
        if plan[i - 1].section in ("buildup", "breakdown"):
            return i
    return None


def _swell(dt: float, rise: float, hold: float, release: float) -> float:
    """A light in a wave: up over `rise` (at once without one), held, let go gently."""
    if dt < rise:
        return 0.5 * (1 - math.cos(math.pi * dt / rise))
    return envelope_release(dt - rise, 1.0, hold, release)


def _towards(v: float, target: float, dt: float, seconds: float) -> float:
    step = dt / seconds if dt else 1.0
    return min(v + step, target) if target > v else max(v - step, target)


def _hm(s: float) -> str:
    return f"{int(s // 3600)}:{int(s % 3600 // 60):02d}"
