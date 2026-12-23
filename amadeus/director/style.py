"""A house style per genre, and the genre of a set: so tracks that share a genre look like one show.

Every track is directed on its own; without a style two techno tracks in a row could get a sunset palette
and a disco ball. A **style sheet** per genre says what fits: the palettes, what doesn't belong (a fading
wash in hardstyle, a spinning prism in techno), what to use instead, and a few lines for the decision model.

A style is a lean, not a rule: the genre sets the COLOURS, the music of each part decides the moves. A song
is not one genre all the way through (a pop song's piano ballad, then a mainstage drop):

- The rule director uses the genre's palettes everywhere, and swaps a look's misfits only in the grooves, verses
  and choruses (the body of a genre); intros, breakdowns, bridges, buildups and drops follow their own music.
- The decision models get the genre's palettes as the only colour answers, and the rest of the style in the
  prompt as a lean, with every option still open.

Nothing here knows a rig: a style talks about looks (palettes, movement, light), the rig plays them.

The **set's genre** smooths the per-track call in a live set where it is a guess: a genre from the audio
alone (a tempo family) is noisy, and one such track must not flip the style for one song; it is lit in the
set's genre, and a new genre takes over after two tracks in a row. A track whose genre is known (your
choice, the Decisions API from its artist and title, its tag) is lit in its own style: a Coldplay song in a
techno set is still pop. A genre with a program of its own (cinematic) plays that program and leaves the
set's genre alone.

A genre can say more where the usual rules miss it: hardstyle has a form of its own (`form`), a kick on the grid
(`kick_grid`) and a show (`always`), the climax and the isolated break being what the genre is. And a genre can
have two faces, told by the track's sound (`style_for`): hardcore is Thunderdome's red and white, or happy
hardcore's rave colours and piano.

A **named show** is a style sheet of its own within a genre ("Prydz Tomorrow", a techno show): the DJ picks it for
their set, and every track is lit in it, whatever its genre, until it is switched off. Besides its colours and
leans it says what it always does (`always`, per section): the colours of the pars and heads, how the heads light
and move. Those are not leans but the show, in every phrase, for both directors.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass, field, replace

from amadeus.audio import dubstep, hardcore, hardstyle
from amadeus.audio.genre import CLUB
from amadeus.director.vocabulary import DEFAULT_PALETTES, PALETTES

SWITCH_AFTER = 2  # a different genre this many tracks in a row becomes the set's genre
KNOWN = {"you", "ai", "tag", "sound"}  # where a genre is known, not guessed from a tempo: the track keeps its own style


@dataclass(frozen=True)
class Style:
    genre: str
    text: str  # the house style in words, for the decision models
    palettes: tuple[str, ...]  # the colours of the genre, the most typical first
    avoid: dict[str, frozenset] = field(default_factory=dict)  # per layer: options that don't fit
    prefer: dict[str, tuple] = field(default_factory=dict)  # per layer: what to use instead (taken in turn)
    beat: str = ""  # a trigger that IS the genre (reggaeton: boom-tac): not a lean, the beat of its body
    looks: dict[str, dict] = field(default_factory=dict)  # per section: the genre's own look there (disco's
    # mirror ball in the break), every layer it names
    break_kick: float = 0.5  # a phrase with a kick on fewer of its beats than this is a break (hardcore's kick is on
    # all of them: a bass note on every other beat is no kick)
    flavour: str = ""  # the genre's other face (hardcore: "happy"), a plan of its own
    title: str = ""  # a named show: its name (and `of`: the genre it belongs to)
    of: str = ""
    always: dict[str, dict] = field(default_factory=dict)  # a named show: per section ("*": all), per layer,
    # what it always plays (a tuple: taken in turn per phrase of the section)
    form: Callable | None = None  # a genre whose sections the usual rules misjudge: (analysis, i, section) → section
    kick_grid: tuple = ()  # the sections where the kick is every beat, whatever the onsets say (engine: the kick)
    no_arc: bool = False  # its show keeps its size all through: every climax hits, the first as hard as the last
    short_hits: bool = False  # its hits are short shots, not notes held until the next kick (engine: the hits)
    calm_drops: bool = False  # its misfits are swapped in every section: calm music stays calm where it drops
    signature: str = ""  # the genre's own palette (amapiano: jozi): the body of every track (SIGNATURE_SECTIONS) wears
    # it, intros, build-ups, breakdowns and bridges take the others; the night's colour turns leave it alone
    on_grid: bool = False  # simple four-on-the-floor music (disco, pop): every light keeps to the beat, boom-tak,
    # the accent lights hitting the snare now and then instead of following the guitar's or the synth's notes

    def section(self, a, i: int, section: str) -> str:
        """The section of phrase i, by the genre's own form if it has one."""
        return self.form(a, i, section) if self.form else section

    def enforce(self, d, k: int) -> bool:
        """A named show's own layers for decision `d` (k: the phrases of its section so far), after everything else
        the director decided (the groups too). True if changed."""
        changed = False
        for layer, values in {**self.always.get("*", {}), **self.always.get(d.section, {})}.items():
            v = values[k % len(values)] if isinstance(values, tuple) else values
            if getattr(d, layer) != v:
                setattr(d, layer, v)
                changed = True
        return changed

    def keep_beat(self, d) -> bool:
        """The genre's own beat where the music plays a beat: in the body of the track (grooves, verses,
        choruses, drops), instead of any other beat trigger. True if changed."""
        beats = BEAT_TRIGGERS + KIT_ALSO if self.beat == "drums" else BEAT_TRIGGERS
        if not self.beat or d.section not in BEAT_SECTIONS or d.trigger not in beats:
            return False
        before = (d.trigger, d.par_accent)
        d.trigger = self.beat
        if d.par_accent in ("none", "melody", "sparkle") and d.section != "verse":
            d.par_accent = "pulse"  # the pars play it (a verse may stay calm)
        return (d.trigger, d.par_accent) != before

    def own_look(self, d, history=()) -> bool:
        """The genre's own look for this section, if it has one (disco: the mirror ball in the break), for
        OWN_LOOK_RUN phrases in a row at most: a moment, not the whole track. True if changed."""
        look = self.looks.get(d.section, {})
        recent = list(history)[-OWN_LOOK_RUN:]
        if len(recent) == OWN_LOOK_RUN and all(all(getattr(h, k) == v for k, v in look.items()) for h in recent):
            return False
        changed = False
        for layer, value in look.items():
            if getattr(d, layer) != value:
                setattr(d, layer, value)
                changed = True
        return changed

    def own_colours(self, d) -> bool:
        """The genre's signature palette in the body of the track (grooves, verses, choruses, drops). True if
        changed."""
        if not self.signature or d.section not in SIGNATURE_SECTIONS or d.palette == self.signature:
            return False
        d.palette = self.signature
        return True

    def allows(self, layer: str, value: str) -> bool:
        return value not in self.avoid.get(layer, ())

    def adjust(self, d, k: int, history=()) -> bool:
        """The genre's colours for decision `d`, and in a groove its misfits swapped for what fits (k: rotates
        the choice; history: the decisions so far). True if changed."""
        changed = self.keep_beat(d)
        if d.palette not in self.palettes:
            d.palette, changed = self.palettes[k % len(self.palettes)], True
        changed = self.own_colours(d) or changed
        changed = self.own_look(d, history) or changed
        if d.section not in ("groove", "verse", "chorus") and not self.calm_drops:
            return changed  # intros, breakdowns, bridges, buildups and drops: their own music decides
        for layer, bad in self.avoid.items():
            if getattr(d, layer, None) in bad:
                fits = [v for v in self.prefer.get(layer, ()) if v not in bad]
                if fits:
                    setattr(d, layer, fits[(k + d.phrase) % len(fits)])
                    changed = True
        return changed


OWN_LOOK_RUN = 2  # a genre's own look for this many phrases in a row at most
BEAT_SECTIONS = ("groove", "verse", "chorus", "drop")
SIGNATURE_SECTIONS = BEAT_SECTIONS  # where a genre's signature palette plays (elsewhere: its other palettes)
# the triggers that play a beat (accents, bars, lead and roll don't: they stay)
BEAT_TRIGGERS = ("kick", "backbeat", "hats", "eighths", "sixteenths", "synth")
KIT_ALSO = ("bars",)  # a band: where its drums play, the kit plays them, also where a calm look would only count bars


def _style(genre, text, palettes, avoid=None, prefer=None, beat="", looks=None, **named) -> Style:
    return Style(
        genre,
        text,
        tuple(palettes),
        {k: frozenset(v) for k, v in (avoid or {}).items()},
        {k: tuple(v) for k, v in (prefer or {}).items()},
        beat,
        dict(looks or {}),
        **named,
    )


# Disco's mirror ball: the heads fanned out over the crowd, circling slowly with their dots turning, light steady
# (a rig without a gobo wheel turns open beams). Its break: the strings and the voice carry, the kick rests.
MIRROR_BALL = {"beam_fx": "gobo_rotate", "gobo_style": "dots", "movement": "circle", "formation": "fan",
               "aim": "crowd", "head_light": "steady", "head_color": "white"}  # fmt: skip


# Hardcore's return after a break: the heads strobe on the kick (the flash limit brings them down to one flash a kick),
# swinging left and right in open white over the crowd, everything at once: the rig's one moment as a single block.
HARDCORE_DROP = {"head_light": "strobe", "movement": "swing", "formation": "mirror", "aim": "crowd",
                 "head_color": "white", "beam_fx": "open", "par_base": "off", "par_accent": "pulse"}  # fmt: skip
HAPPY_DROP = {**HARDCORE_DROP, "par_base": "full", "par_accent": "color_pop"}  # …and happy: the colour stays on
# Hardcore's show, per section (the Thunderdome face): loud from its first synth to its last kick, so never soft.
# Every climax as above; between them short white shots run across the rig at 1/8 (1/16 at the top of a build),
# and where the kick is out the shots run on the hard synth's notes, the heads stepping with them.
_HC_SHOT = {
    "par_base": "off",
    "par_accent": "run",
    "head_color": "white",
    "beam_fx": "open",
    "layer_split": "none",
    "aim": "crowd",
    "grouping": "unison",
}  # fmt: skip  (the run is the turns: all groups play it)
HARDCORE_SHOW = {
    "drop": {**HARDCORE_DROP, "dynamics": "impact", "intensity": 3, "layer_split": "none"},
    "groove": {
        **_HC_SHOT,
        "par_base": "dim",
        "trigger": "kick",
        "head_light": ("run", "beat"),
        "movement": ("bounce", "swing", "tilt_wave"),
        "formation": ("mirror", "sync", "wave"),
        "dynamics": "steady",
        "intensity": 2,
    },
    "buildup": {
        **_HC_SHOT,
        "trigger": "kick",
        "head_light": ("run", "pulse"),
        "movement": ("tilt_wave", "swing"),
        "formation": ("wave", "mirror"),
        "dynamics": "rise",
        "intensity": 2,
    },
    "breakdown": {  # the hard synths without the kick: shots on their notes, over a red glow
        **_HC_SHOT,
        "par_base": "dim",
        "trigger": "lead",
        "head_light": ("run", "accents"),
        "movement": ("step_on_beat", "sweep", "step_on_beat"),
        "formation": ("mirror", "fan", "wave"),
        "head_color": ("white", "base", "white"),
        "dynamics": "steady",
        "intensity": 2,
    },
}
HARDCORE_SHOW["intro"] = {**HARDCORE_SHOW["breakdown"], "intensity": 1}

# Happy hardcore's break: the kick rests, and the pars play the piano and the singer note by note under a fan of
# coloured beams turning slowly up in the air.
PIANO_BREAK = {"trigger": "lead", "par_base": "dim", "par_accent": "melody", "head_light": "breathe",
               "movement": "circle", "formation": "fan", "aim": "sky", "head_color": "cycle",
               "beam_fx": "open"}  # fmt: skip

# Cumbia's fiesta: the whole rig dancing the basic step over the crowd in all the palette's colours at once (each
# section its own, the next on every bar), the pars dancing the boom and the cha with them.
FIESTA = {"movement": "sway", "formation": "mirror", "aim": "crowd", "head_color": "cycle", "par_base": "dim",
          "par_accent": "pulse", "beam_fx": "open", "layer_split": "none"}  # fmt: skip
CUMBIA_BREAK_KICK = 0.15  # cumbia's kick is light (an old recording's barely registers): its percussion carries the
# beat, so only a phrase almost without one is a break

# Calm genres share their restraint: no strobing light, no per-beat head moves.
_CALM_AVOID = {"head_light": {"flick", "beat", "random", "strobe", "hammer"},
               "movement": {"bounce", "ballyhoo", "step_on_beat", "tilt_wave", "pour", "zigzag", "sway",
                            "interleave"},
               "par_accent": {"chase"}, "beam_fx": {"prism_spin", "gobo_spin", "gobo_shake"}}  # fmt: skip
_CALM_PREFER = {"head_light": ("breathe", "steady"), "movement": ("sweep", "still", "circle", "pendulum", "bed"),
                "par_accent": ("none", "pulse"), "beam_fx": ("open", "gobo_rotate")}  # fmt: skip

# Hardstyle's show, per section. A climax hits with everything; a break is everything else switched off, so one
# effect can play alone: the looks of the break are taken in turn, and each is whole (the tuples go together).
_HARD_HIT = {"par_base": "off", "par_accent": "pulse", "head_color": "white", "beam_fx": "open", "layer_split": "none"}
HARD_SHOW = {
    "drop": {
        **_HARD_HIT,
        "palette": ("fire", "fire", "ice", "fire"),
        "head_light": "hammer",
        "movement": ("twister", "ballyhoo", "twister", "swing"),
        "formation": ("mirror", "fan", "sync", "mirror"),
        "grouping": ("unison", "split", "per_group", "unison"),
        "aim": "crowd",
        "dynamics": "impact",
        "intensity": 3,
    },
    "groove": {  # the reverse bass under the kick: hard and snapping, the strobe saved for the climax
        **_HARD_HIT,
        "palette": "fire",
        "head_light": ("beat", "flick", "alternate", "beat"),
        "movement": ("swing", "bounce", "twister", "tilt_wave"),
        "formation": ("mirror", "sync", "mirror", "wave"),
        "aim": "crowd",
    },
    "buildup": {  # spirals up (the rise lifts the twister into the air), strobing at the top
        "par_base": "off",
        "head_color": "white",
        "beam_fx": "open",
        "head_light": ("pulse", "hammer"),
        "movement": "twister",
        "formation": ("sync", "mirror"),
        "dynamics": "rise",
        "intensity": 2,
    },
    "breakdown": {
        "palette": ("ice", "cool", "ice"),
        "par_base": "off",
        "par_accent": "none",
        "trigger": "bars",
        "head_light": "steady",
        "layer_split": "none",
        "dynamics": "steady",
        "screen": "off",
        "intensity": 1,
        "movement": ("twister", "sweep", "twister"),
        "formation": ("sync", "fan", "mirror"),
        "grouping": ("unison", "solo", "unison"),
        "aim": ("sky", "sky", "crowd"),
        "head_color": ("white", "base", "white"),
        "beam_fx": ("open", "open", "prism_spin"),
    },
}

# Dubstep's show, per section. A drop is the growl (the dubstep trigger: the main heads on it, the other groups
# on the kick and the snare), the pars dark between their hits, open beams that hit their spots with the drums.
# A breakdown is dark and slow, one effect alone, so the next drop hits.
_DUB_HIT = {"par_base": "off", "par_accent": "pulse", "beam_fx": "open", "layer_split": "none", "aim": "crowd"}
DUB_SHOW = {
    "drop": {
        **_DUB_HIT,
        "trigger": "dubstep",
        "palette": ("toxic", "fire", "toxic", "neon"),
        "head_light": "beat",
        "head_color": "base",
        "movement": ("bounce", "ballyhoo", "step_on_beat", "swing"),
        "formation": ("mirror", "fan", "sync", "mirror"),
        "grouping": ("unison", "per_group", "unison", "per_group"),
        "dynamics": "impact",
        "intensity": 3,
    },
    "groove": {
        **_DUB_HIT,
        "head_light": "beat",
        "movement": ("step_on_beat", "swing", "bounce"),
        "formation": ("mirror", "sync", "mirror"),
    },
    "buildup": {  # rises, the snare roll strobing into the drop (engine/rolls.py)
        "par_base": "off",
        "head_color": "white",
        "beam_fx": "open",
        "head_light": ("pulse", "strobe"),
        "movement": ("tilt_wave", "swing"),
        "formation": ("sync", "mirror"),
        "dynamics": "rise",
        "intensity": 2,
    },
    "breakdown": {
        "palette": ("cool", "toxic"),
        "par_base": "off",
        "par_accent": "none",
        "trigger": "bars",
        "head_light": "steady",
        "layer_split": "none",
        "dynamics": "steady",
        "intensity": 1,
        "movement": ("sweep", "circle"),
        "formation": ("fan", "mirror"),
        "grouping": ("solo", "unison"),
        "aim": ("sky", "crowd"),
        "head_color": ("base", "white"),
        "beam_fx": ("prism_spin", "open"),
    },
}

STYLES: dict[str, Style] = {
    s.genre: s
    for s in [
        _style(
            "techno",
            "Techno: dark, minimal and hypnotic. Mostly white and cold colours with few colour changes; straight "
            "beams cutting through the dark, sharp pulses on the kick, repetitive movement that builds tension. "
            "Little decoration: no rotating prisms, no colour cycling.",
            ["cool", "ice", "fire", "ultraviolet", "contrast", "tungsten", "emerald", "crimson"],
            {
                "par_base": {"fade", "full"},
                "par_accent": {"color_pop", "sparkle", "melody"},
                "movement": {"figure8", "swing", "ballyhoo"},
                "head_color": {"cycle"},
                "beam_fx": {"prism_spin", "prism", "frost", "gobo_spin"},
            },
            {
                "par_base": ("off", "dim"),
                "par_accent": ("pulse", "chase"),
                "movement": ("sweep", "step_on_beat", "nod"),
                "head_color": ("white", "base"),
                "beam_fx": ("open", "gobo_shake"),
            },
        ),  # fmt: skip
        _style(
            "house",
            "House: warm, groovy and soulful. Warm colours, swinging, rounded movement on the groove, colour pops "
            "on the hits; it dances rather than hits hard.",
            ["warm", "neon", "gold", "cool", "sunset", "miami", "ocean", "rose", "citrus", "ultraviolet"],
            {"movement": {"ballyhoo", "nod"}, "par_base": {"off"}},
            {
                "movement": ("swing", "figure8", "circle"),
                "head_light": ("pulse", "steady"),
                "par_base": ("dim", "full"),
            },
        ),  # fmt: skip
        _style(
            "edm",
            "Mainstage EDM: big, bright and euphoric. Saturated colours, everything on the drops (ballyhoo, "
            "prisms, the whole rig), clear builds with rising light; rarely still.",
            ["neon", "fire", "cool", "warm", "miami", "aurora", "ultraviolet", "citrus", "candy"],
            {"par_base": {"fade"}, "movement": {"still", "nod"}},
            {"par_base": ("dim", "off"), "movement": ("circle", "bounce", "ballyhoo")},
        ),  # fmt: skip
        _style(
            "chill",
            "Future bass and chill electronic: lush and calm, even where it drops. Warm and soft colours that swell "
            "with the chords, slow sweeping and circling beams, the light breathing on the half-time snare rather "
            "than hitting every beat; no strobing light, no per-beat moves, no fast spinning effects.",
            ["warm", "cool", "gold", "ice", "sunset", "ocean", "aurora", "rose"],
            {**_CALM_AVOID, "par_base": {"off"}},
            {**_CALM_PREFER, "par_base": ("dim", "fade")},
            calm_drops=True,
        ),  # fmt: skip
        _style(
            "trance",
            "Trance: euphoric and wide. Cool and icy colours, wide fans and waves of beams, the sky in the long "
            "breakdowns, flowing movement; lasers and long builds.",
            ["cool", "ice", "neon", "aurora", "ocean", "ultraviolet", "emerald"],
            {"movement": {"bounce", "ballyhoo"}, "par_base": {"off"}},
            {"movement": ("sweep", "bed", "circle", "figure8"), "par_base": ("dim", "fade")},
        ),  # fmt: skip
        _style(
            "psytrance",
            "Psytrance: psychedelic and rolling. Bright colours, rotating patterns and circles, chases that "
            "follow the rolling bassline.",
            ["neon", "cool", "fire", "toxic", "aurora", "ultraviolet", "emerald", "citrus"],
            {"par_base": {"full"}, "movement": {"still", "nod"}},
            {"par_base": ("dim", "off"), "movement": ("circle", "figure8", "sweep")},
        ),  # fmt: skip
        _style(
            "hardstyle",
            "Hardstyle: two worlds. The climax is intense, stroboscopic and aggressive: the distorted kick on every "
            "beat, pars dark between the kicks, heads hammering white while they twist and throw (four bars on the "
            "kick, four bars of strobe), red and white, the whole rig. Between the kicks of the reverse-bass parts "
            "the heads hit and snap. The break is the opposite and the heart of the show: "
            "everything goes dark and ONE beautiful effect plays alone, slowly, "
            "taking its time: a twister of white beams turning in the air, one group of heads in a single cold "
            "colour, a spinning prism. No pulsing, no strobing, nothing competes with it. The build spirals up "
            "into the climax. No soft fades in the climax, no busy looks in the break.",
            ["fire", "ice", "cool", "crimson", "ultraviolet", "contrast"],
            {"par_base": {"fade", "full"}, "movement": {"figure8", "still"}, "head_light": {"breathe"}},
            {
                "par_base": ("off", "dim"),
                "movement": ("twister", "swing", "tilt_wave", "bounce"),
                "head_light": ("beat", "flick", "pulse"),
            },
            beat="kick",
            always=HARD_SHOW,
            form=hardstyle.form,
            kick_grid=("drop", "groove"),
            no_arc=True,
        ),  # fmt: skip
        _style(
            "hardcore",
            "Hardcore: Rotterdam, Thunderdome. Black, red and white, and the kick is everything: 170 BPM, distorted, "
            "on every beat, and the crowd stamps along. Lights on the kick over a red wash that stays on (a dark "
            "room chopped on every kick is flicker), the groups taking turns so no light has to hit every kick. "
            "Big, hard, punchy moves that land with it, straight open beams, no decoration, no soft fades. Where "
            "the kick returns after a break the whole rig goes: the heads strobe on the kick and swing over the "
            "crowd. Never soft in between: the track is loud from its first synth, so short white shots run across "
            "the rig in 1/8 and 1/16, and where the kick is out they follow the hard synths' notes. Hits are short "
            "shots, not held notes. A kick on only some of the beats is a break.",
            ["fire", "ice", "crimson", "contrast"],
            {
                "par_base": {"fade"},
                "par_accent": {"none", "sparkle", "melody"},
                "movement": {"still", "figure8", "circle"},
                "head_light": {"breathe", "flick"},
                "head_color": {"cycle"},
                "beam_fx": {"prism_spin", "prism", "gobo_spin", "gobo_rotate", "frost"},
            },
            {
                "par_base": ("full", "dim"),
                "par_accent": ("alternate", "pulse", "chase"),
                "movement": ("swing", "step_on_beat", "tilt_wave", "bounce"),
                "head_light": ("beat", "alternate", "pulse"),
                "head_color": ("white", "base"),
                "beam_fx": ("open", "gobo_shake"),
            },
            beat="kick",
            looks={"drop": HARDCORE_DROP},
            break_kick=hardcore.BREAK_KICK,
            form=hardcore.form,
            always=HARDCORE_SHOW,
            kick_grid=("drop",),
            no_arc=True,
            short_hits=True,
        ),  # fmt: skip
        _style(
            "dnb",
            "Drum and bass: fast and nervous. Quick chases on the breakbeat, the backbeat hits hard, sharp "
            "short moves; cool and fiery colours.",
            ["cool", "fire", "neon", "toxic", "ultraviolet", "emerald", "contrast"],
            {"movement": {"figure8", "swing"}, "par_base": {"fade"}},
            {"movement": ("step_on_beat", "bounce", "sweep"), "par_base": ("off", "dim")},
        ),  # fmt: skip
        _style(
            "dubstep",
            "Dubstep and brostep (Skrillex, Excision, Zomboy): the drop is a growl, a distorted bass that talks, "
            "wobbles and stabs over half-time drums, a new sound every half bar. The rig plays it in layers, "
            "whole groups each: the main heads on the growl, pulse by pulse, dark between its notes and a new "
            "colour with each new sound; the other groups on the kick and on the snare. Big, hard moves that land "
            "with the drums, open beams, toxic green, violet and fire. The build rises and strobes at its top; the "
            "breakdown is calm and dark, one slow effect, so the drop hits.",
            ["toxic", "fire", "neon", "cool", "ultraviolet", "crimson", "aurora"],
            {"movement": {"figure8", "circle", "still"}, "par_base": {"fade", "full"}, "head_light": {"breathe"}},
            {
                "movement": ("bounce", "swing", "step_on_beat", "ballyhoo"),
                "par_base": ("off", "dim"),
                "head_light": ("beat", "pulse"),
            },
            beat="dubstep",
            always=DUB_SHOW,
            form=dubstep.form,
            break_kick=0.2,  # (half time: the drop's kick is on a third of its beats)
        ),  # fmt: skip
        _style(
            "hiphop",
            "Hip-hop: punchy and cool. Gold and purple, light on the artist (focus on the stage), hits on the "
            "backbeat; the moving heads support, they don't perform.",
            ["gold", "warm", "neon", "royal", "ultraviolet", "crimson", "miami"],
            {"movement": {"ballyhoo", "figure8"}, "beam_fx": {"prism_spin", "gobo_spin", "frost"}},
            {"movement": ("nod", "bounce", "sweep"), "beam_fx": ("open", "gobo")},
        ),  # fmt: skip
        _style(
            "rnb",
            "R&B and soul: smooth and warm. Gold and warm colours, soft fades, slow sweeping movement; nothing harsh.",
            ["gold", "warm", "cool", "rose", "sunset", "ultraviolet", "royal"],
            {
                "head_light": {"flick", "strobe", "hammer"},
                "par_accent": {"sparkle"},
                "movement": {"ballyhoo"},
            },
            {"head_light": ("breathe", "steady"), "par_accent": ("pulse", "color_pop"), "movement": ("sweep", "swing")},
        ),  # fmt: skip
        _style(
            "pop",
            "Pop: bright and colourful, led by the song. Big colour on the choruses, the verses calmer; light "
            "that sings along rather than hammers.",
            ["neon", "warm", "gold", "cool", "candy", "miami", "sunset", "citrus", "rose", "aurora"],
            {"par_base": {"off"}, "head_light": {"random"}},
            {"par_base": ("dim", "full"), "head_light": ("pulse", "steady")},
            on_grid=True,
        ),  # fmt: skip
        _style(
            "rock",
            "Rock: white and amber, like a concert, and the band plays the light: the drums trigger all through "
            "the body of the song, the kick on some groups and the snare on others, ringing out with its reverb, "
            "and a few lights on the guitar's strums. Light on the stage and the band, few colours; no disco "
            "patterns.",
            ["stage", "fire", "ice", "tungsten", "contrast", "crimson", "royal"],
            {
                "par_accent": {"sparkle", "melody"},
                "movement": {"figure8", "ballyhoo", "circle", "twister"},
                "head_color": {"cycle"},
                "beam_fx": {"gobo_spin", "prism_spin", "frost"},
            },
            {
                "par_accent": ("pulse", "alternate"),
                "movement": ("sweep", "nod", "still"),
                "head_color": ("white", "base"),
                "beam_fx": ("open", "gobo"),
            },
            beat="drums",
        ),  # fmt: skip
        _style(
            "metal",
            "Metal: hard white and red. The drums trigger: the kick and the snare as two voices, punches on the "
            "snare; light on the stage; no soft colours, no disco patterns.",
            ["fire", "stage", "ice", "crimson", "tungsten", "contrast"],
            {
                "par_base": {"fade"},
                "par_accent": {"sparkle", "melody"},
                "movement": {"figure8", "swing", "twister"},
                "head_color": {"cycle"},
                "beam_fx": {"gobo_spin", "prism_spin", "frost"},
            },
            {
                "par_base": ("off", "dim"),
                "par_accent": ("pulse", "alternate"),
                "movement": ("bounce", "nod"),
                "head_color": ("white", "base"),
                "beam_fx": ("open",),
            },
            beat="drums",
        ),  # fmt: skip
        _style(
            "reggaeton",
            "Reggaeton: hot and sensual, and always the dembow: boom-tac, boom-tac. The lights play kick and "
            "snare as two voices, whole groups each (the dembow trigger), all through the body of the track; a "
            "breath of darkness where the beat drops out, every light on its return; the kick's runs fall across the "
            "rig like a waterfall. Warm, neon and gold "
            "colours, rounded swinging movement with a bounce; the voice leads, the light dances.",
            ["warm", "neon", "gold", "sunset", "miami", "citrus", "crimson"],
            {"movement": {"nod", "ballyhoo"}, "par_base": {"off"}},
            {"movement": ("swing", "bounce", "figure8"), "par_base": ("dim", "full")},
            beat="dembow",
        ),  # fmt: skip
        _style(
            "cumbia",
            "Cumbia: a Mexican fiesta. The music is light, the dancing is intense: everybody moves, all night, and so "
            "does the light. The rig dances the cumbia's swing as two voices, whole groups each, call and response on "
            "every beat: the bass on the beat, the güiro and the llamador on its 'and' (the cumbia trigger). It never "
            "stands still and never goes dark: the heads dance the basic step (sway), swing, bounce and roll in waves "
            "over the crowd, landing on the beat. Colour is the party: the papel picado's rosa mexicano, turquoise, "
            "yellow, lime, orange and violet, many at once, each section its own, changing with the music, the heads "
            "cycling through them. Bright and joyful, never menacing: no strobing, no cold white looks, no hard fades "
            "to black.",
            ["fiesta", "tropical", "rave", "warm", "neon", "citrus", "sunset"],
            {
                "par_base": {"off"},
                "par_accent": {"none", "melody", "run"},
                "movement": {"still", "nod", "sweep", "figure8", "twister", "pour", "interleave"},
                "head_light": {"strobe", "hammer", "flick", "run", "breathe"},
                "head_color": {"white"},
                "beam_fx": {"gobo_shake", "frost"},
            },
            {
                "par_base": ("dim", "full"),
                "par_accent": ("pulse", "color_pop", "alternate", "chase"),
                "movement": ("sway", "swing", "sway", "tilt_wave", "bounce", "step_on_beat"),
                "head_light": ("pulse", "beat", "alternate"),
                "head_color": ("cycle", "accent", "cycle", "base"),
                "beam_fx": ("open", "prism"),
            },
            beat="cumbia",
            looks={"chorus": FIESTA, "drop": FIESTA},
            break_kick=CUMBIA_BREAK_KICK,
        ),  # fmt: skip
        _style(
            "afrobeats",
            "Afrobeats: warm, sunny and laid back; the groove rolls, it never hammers. The lights play the kick and "
            "the percussion's part (the clap, the rim and the snare on the slots of the bar they keep coming back to) "
            "as two voices, whole groups each, all through the body of the track (the afro trigger). The heads sway, "
            "swing and roll in rounded paths over the crowd, landing on the beat, never nervous. The colours of a "
            "warm night out: sunset orange, gold, palm green, magenta. The voice leads; no strobing, no cold white "
            "looks, no hard fades to black.",
            ["lagos", "sunset", "gold", "warm", "tropical", "citrus", "miami"],
            {
                "par_base": {"off"},
                "par_accent": {"run", "sparkle"},
                "movement": {"nod", "ballyhoo", "twister", "zigzag", "interleave", "step_on_beat"},
                "head_light": {"strobe", "hammer", "flick", "run", "random"},
                "head_color": {"white"},
                "beam_fx": {"gobo_shake"},
            },
            {
                "par_base": ("dim", "full"),
                "par_accent": ("pulse", "color_pop", "alternate"),
                "movement": ("sway", "swing", "figure8", "pendulum", "circle", "rose"),
                "head_light": ("pulse", "beat", "steady"),
                "head_color": ("base", "accent", "cycle"),
                "beam_fx": ("open", "prism"),
            },
            beat="afro",
            signature="lagos",
        ),  # fmt: skip
        _style(
            "amapiano",
            "Amapiano: deep, warm and patient, a long night in Johannesburg. The log drum is the star: the rig plays "
            "its deep plucked notes as one voice and the claps and shakers as the other, whole groups each (the log "
            "trigger). Long builds and few hard drops: the light grows layer by layer and keeps its cool. The heads "
            "glide in long sweeps, circles and slow sways, the beams soft, often through a prism or a slowly turning "
            "gobo. Deep violet, amber, rose and midnight blue. Never a strobe or a nervous flick; when the log drum "
            "comes back after a break, every light lands with it.",
            ["jozi", "ultraviolet", "gold", "royal", "rose", "ocean", "sunset"],
            {
                "par_base": {"off"},
                "par_accent": {"run", "sparkle", "chase"},
                "movement": {"nod", "bounce", "ballyhoo", "twister", "zigzag", "step_on_beat", "scissor", "pour"},
                "head_light": {"strobe", "hammer", "flick", "run", "random"},
                "head_color": {"white"},
                "beam_fx": {"gobo_shake", "gobo_spin", "prism_spin"},
            },
            {
                "par_base": ("dim", "full"),
                "par_accent": ("pulse", "color_pop"),
                "movement": ("sweep", "circle", "sway", "bed", "pendulum", "figure8"),
                "head_light": ("pulse", "steady", "breathe"),
                "head_color": ("base", "accent", "wave"),
                "beam_fx": ("open", "prism", "gobo_rotate"),
            },
            beat="log",
            signature="jozi",
            break_kick=0.0,  # the log drum carries the low end and the kick skips: Sfarzo Rtee's loudest phrases
            # have a kick on 0-12% of their beats. A break is the low end dropping out (low < 25%, quiet), not the kick
        ),  # fmt: skip
        _style(
            "latin",
            "Latin and afro: warm, colourful and swinging. Warm and gold colours, rounded swinging movement, "
            "colour pops on the rhythm.",
            ["warm", "gold", "neon", "sunset", "citrus", "tropical", "rose"],
            {"movement": {"nod", "ballyhoo"}, "par_base": {"off"}},
            {"movement": ("swing", "figure8", "circle"), "par_base": ("dim", "full")},
        ),  # fmt: skip
        _style(
            "disco",
            "Disco: the mirror ball and the lit-up dance floor. Glitter colours (hot pink, violet, gold, "
            "turquoise); the four-to-the-floor kick leads, the pars step through colours on it like a dance "
            "floor (colour pops, chases, ping-pong) and are never dark; the heads turn round, swinging paths, "
            "sweeps and circles, never hard or nervous. In the break the mirror ball turns: dots spinning slowly "
            "over the crowd from fanned, circling heads. Open beams and prisms on the big choruses. It shines "
            "and swings, it never hammers.",
            ["disco", "gold", "neon", "warm", "miami", "candy", "royal", "sunset"],
            {
                "par_base": {"off"},
                "par_accent": {"none", "melody"},
                "movement": {"nod", "bounce", "ballyhoo", "step_on_beat"},
                "head_light": {"flick", "random", "beat", "strobe", "hammer"},
                "beam_fx": {"gobo_shake", "gobo_spin", "frost"},
                "gobo_style": {"shapes", "curves"},
            },
            {
                "par_base": ("dim", "full"),
                "par_accent": ("color_pop", "chase", "alternate", "pulse"),
                "movement": ("circle", "swing", "sweep", "figure8"),
                "head_light": ("steady", "pulse"),
                "beam_fx": ("prism", "gobo_rotate", "open"),
                "gobo_style": ("dots",),
            },
            beat="kick",
            looks={
                "breakdown": MIRROR_BALL,
                "bridge": MIRROR_BALL,
            },
            on_grid=True,
        ),  # fmt: skip
        _style(
            "funk",
            "Funk: groove and swagger. Gold and neon, swinging movement, colour pops and chases on the bass and "
            "the horns, light that dances with the band.",
            ["gold", "neon", "warm", "sunset", "royal", "miami", "citrus"],
            {"movement": {"nod", "still"}, "par_base": {"off"}},
            {"movement": ("swing", "circle", "bounce"), "par_base": ("dim", "full")},
        ),  # fmt: skip
        _style(
            "jazz",
            "Jazz and blues: intimate and warm. Gold and warm colours, light on the stage, slow and calm; no "
            "strobing light, no per-beat moves.",
            ["gold", "warm", "cool", "royal", "tungsten", "rose", "ocean"],
            {**_CALM_AVOID, "dynamics": {"impact"}},
            {**_CALM_PREFER, "dynamics": ("steady",)},
        ),  # fmt: skip
        _style(
            "ambient",
            "Ambient: atmosphere. Cold and soft colours, slow fades, beams to the sky moving slowly; no strobing "
            "light, no per-beat moves.",
            ["ice", "cool", "warm", "ocean", "aurora", "emerald", "ultraviolet"],
            {**_CALM_AVOID, "par_base": {"off"}, "dynamics": {"impact"}},
            {**_CALM_PREFER, "par_base": ("fade", "dim"), "dynamics": ("steady",)},
        ),  # fmt: skip
        _style(
            "classical",
            "Classical: like a concert hall. Warm and gold light on the stage, slow swells with the music, "
            "calm movement; no strobing light, no per-beat moves.",
            ["gold", "warm", "ice", "royal", "tungsten", "rose"],
            {**_CALM_AVOID, "par_base": {"off"}},
            {**_CALM_PREFER, "par_base": ("fade", "dim")},
        ),  # fmt: skip
    ]
}


# Hardcore's happy face (Paul Elstak, Party Animals, Dune): the same kick, with a piano, a singer and all the colours.
HAPPY_HARDCORE = replace(
    STYLES["hardcore"],
    flavour="happy",
    text="Happy hardcore: a 90s rave, a party at 170 BPM. Bright rave colours, hot pink, azure, yellow and lime, and "
    "they stay on: the kick steps the pars through them, on every beat, the groups taking turns. Big swinging "
    "moves that land on the kick, never dark, never menacing. In the break the kick rests and it turns sweet: the pars "
    "play the piano and the singer note by note, the beams fan out into the sky in slowly changing colours. Then the "
    "kick returns and everything goes: white strobes on the kick over full colour. A kick on only some of the beats "
    "is a break.",
    palettes=("rave", "neon", "candy", "citrus", "miami"),
    avoid={
        "par_base": frozenset({"off"}),
        "par_accent": frozenset({"none", "melody"}),
        "movement": frozenset({"still", "nod"}),
        "head_light": frozenset({"breathe", "flick"}),
        "beam_fx": frozenset({"gobo_spin", "gobo_shake", "frost"}),
    },
    prefer={
        "par_base": ("dim", "full"),
        "par_accent": ("color_pop", "chase", "alternate", "pulse"),
        "movement": ("swing", "tilt_wave", "step_on_beat", "circle"),
        "head_light": ("alternate", "pulse", "beat"),
        "beam_fx": ("open", "prism"),
    },
    looks={"drop": HAPPY_DROP, "breakdown": PIANO_BREAK},
    always={},  # (the party plays its own looks, not Thunderdome's show)
)
HAPPY_SHARE = 0.4  # Happy Hardcore's share of the hardcore the style model hears (measured: Paul Elstak 0.54, Party
# Animals 0.58, Dune 0.76; a hard remix 0.07)


# The heads steal the show: every head plays the light (no glowing base layer), all groups at once.
_HEADS_LEAD = {"layer_split": "none", "grouping": ("unison", "per_group")}

# Named shows: a fixed style for a DJ's whole set, picked in the night card. Their key is the style's "genre" (the
# plan cache tells them apart by it); `of` is the genre they belong to, `title` what the app shows.
NAMED: dict[str, Style] = {
    s.genre: s
    for s in [
        _style(
            "prydz-tomorrow",
            "Prydz Tomorrow: red and white. The pars wash the stage in deep red, the beam heads are open white and "
            "steal the show: swinging, sweeping, and strobing hard on the drops and the peaks. Now and then, in "
            "the breaks, the red gives way to a dark blue or green, then back.",
            ["prydz", "prydz_blue", "prydz_green"],
            title="Prydz Tomorrow",
            of="techno",
            always={
                "*": {
                    "palette": "prydz",
                    "head_color": "white",
                    "beam_fx": "open",
                    "par_base": "full",
                    "par_accent": "none",
                },
                "groove": {
                    "head_light": ("strobe", "beat", "strobe", "flick"),
                    "movement": ("swing", "sweep"),
                    "formation": ("mirror", "wave", "fan"),
                    "par_accent": "pulse",
                    **_HEADS_LEAD,
                },
                "drop": {
                    "head_light": "strobe",
                    "movement": ("swing", "ballyhoo", "swing", "sweep"),
                    "formation": ("mirror", "fan", "cross"),
                    "aim": "crowd",
                    "par_accent": "pulse",
                    "dynamics": "impact",
                    **_HEADS_LEAD,
                },
                "buildup": {"head_light": ("pulse", "strobe"), "movement": ("sweep", "nod"), **_HEADS_LEAD},
                "chorus": {"head_light": ("strobe", "beat"), "movement": ("swing", "sweep"), **_HEADS_LEAD},
                "breakdown": {
                    "palette": ("prydz", "prydz_blue", "prydz", "prydz_green"),
                    "head_light": "steady",
                    "movement": ("sweep", "still"),
                    "par_base": "dim",
                },
                "bridge": {
                    "palette": ("prydz_blue", "prydz_green"),
                    "head_light": "steady",
                    "movement": "sweep",
                    "par_base": "dim",
                },
                "intro": {"head_light": "steady", "movement": "sweep", "par_base": "dim"},
                "outro": {"head_light": "steady", "movement": "sweep", "par_base": "dim"},
            },
        ),  # fmt: skip
    ]
}


def style_for(genre: str | None, facts: dict | None = None) -> Style | None:
    """The style sheet of a genre or a named show (None: no genre, or a genre with a program of its own). `facts`:
    what the track sounds like (Analysis.genre_facts), for a genre with two faces."""
    if genre == "hardcore" and (facts or {}).get("happy", 0.0) >= HAPPY_SHARE:
        return HAPPY_HARDCORE
    return STYLES.get(genre or "") or NAMED.get(genre or "")


def named_palette(key: str, section: str, phrase: int) -> str | None:
    """The palette named show `key` gives a phrase of this section (its `always`, else its "*"; a tuple in turn by
    phrase). For the programs that write their own show (the timecode show): they keep their cues, take its colours."""
    s = NAMED.get(key)
    if s is None:
        return None
    v = s.always.get(section, {}).get("palette") or s.always.get("*", {}).get("palette")
    if isinstance(v, tuple):
        return v[phrase % len(v)] if v else None
    return v or (s.palettes[0] if s.palettes else None)


def named_shows() -> list[dict]:
    """The named shows, for the apps: [{key, title, genre}], per genre in the order of the genres."""
    order = list(STYLES)
    shows = sorted(NAMED.values(), key=lambda s: (order.index(s.of) if s.of in order else len(order), s.title))
    return [{"key": s.genre, "title": s.title, "genre": s.of} for s in shows]


def check() -> list[str]:
    """Problems in the style sheets (unknown palettes or options): for the tests."""
    from amadeus.director.decision import Decision
    from amadeus.director.vocabulary import LAYERS

    options = {name: {v for v, _ in opts} for name, opts, _ in LAYERS}
    known = {f.name for f in Decision.__dataclass_fields__.values()}
    out = []
    for s in [*STYLES.values(), HAPPY_HARDCORE, *NAMED.values()]:
        if s.title and s.of not in STYLES:
            out.append(f"{s.genre}: genre {s.of}")
        for section, layers in s.always.items():
            for layer, v in layers.items():
                values = v if isinstance(v, tuple) else (v,)
                if layer not in known:
                    out.append(f"{s.genre}: always {layer}")
                elif layer == "palette":
                    out += [f"{s.genre}: palette {p}" for p in values if p not in PALETTES]
                elif layer in options:
                    out += [f"{s.genre}: {section} {layer}={x}" for x in values if x not in options[layer]]
        out += [f"{s.genre}: palette {p}" for p in s.palettes if p not in PALETTES]
        for table in (s.avoid, s.prefer):
            for layer, values in table.items():
                if layer not in known:
                    out.append(f"{s.genre}: layer {layer}")
                out += [f"{s.genre}: {layer}={v}" for v in values if layer in options and v not in options[layer]]
        for layer, bad in s.avoid.items():
            if layer in options and not options[layer] - bad:
                out.append(f"{s.genre}: nothing left for {layer}")
        for section, look in s.looks.items():
            for layer, v in look.items():
                if layer not in known:
                    out.append(f"{s.genre}: {section} layer {layer}")
                elif layer in options and v not in options[layer]:
                    out.append(f"{s.genre}: {section} {layer}={v}")
    return out


class SetGenre:
    """The genre a live set is in, from the tracks as they come: a new genre takes over only after
    SWITCH_AFTER tracks in a row. A known genre (you, the Decisions API, a tag, a clear sound) is the track's own
    style; only a guess from the audio follows the set, and one club genre heard in a set of another (techno mostly
    sounds like house to the model)."""

    def __init__(self):
        self.current: str | None = None
        self.recent: list[str] = []  # the genres of the tracks so far, in order
        self.decided: dict[str, str] = {}  # file → the genre its style follows
        self.lock = threading.Lock()

    def genre_for(self, file: str, genre: str, source: str = "") -> str:
        """The genre whose style track `file` gets (decided once per track)."""
        with self.lock:
            if file in self.decided:
                return self.decided[file]
            if not genre:  # unknown so far: the everyday show, and asked again once it is (the pack, a key)
                return ""
            if genre not in STYLES:  # a program of its own: the set's genre stays
                self.decided[file] = genre
                return genre
            self.recent.append(genre)
            if self.current is None or self.recent[-SWITCH_AFTER:] == [genre] * SWITCH_AFTER:
                if self.current not in (None, genre):
                    print(f"  ⇄ the set is {genre} now (was {self.current})")
                self.current = genre
            neighbours = source == "sound" and genre in CLUB and self.current in CLUB
            out = genre if source in KNOWN and not neighbours else self.current
            if out != genre:
                print(f"  ♫ {file.rsplit('/', 1)[-1]}: {genre}, played in the set's {out} style")
            self.decided[file] = out
            return out


__all__ = [
    "DEFAULT_PALETTES",
    "NAMED",
    "STYLES",
    "SetGenre",
    "Style",
    "check",
    "named_palette",
    "named_shows",
    "style_for",
]
