"""The rule director: hand-written thresholds. Predictable, offline, and a baseline to compare the AI against."""

from __future__ import annotations

import zlib
from pathlib import Path

from amadeus.audio import ramps
from amadeus.audio.model import DROP_THRESHOLD, Analysis
from amadeus.director.arc import apply_arc, laser_star, song_arc
from amadeus.director.decision import Decision, default_clock
from amadeus.director.style import Style
from amadeus.director.vocabulary import DEFAULT_PALETTES

# Looks per section, used round-robin so consecutive phrases of a section differ:
# (par_base, par_accent, trigger, head_light, movement, head_color, dynamics)
RULE_LOOKS = {
    # (par_base, par_accent, trigger, head_light, movement, formation, aim, head_color, dynamics)
    "intro": [
        ("dim", "sparkle", "accents", "breathe", "sweep", "mirror", "sky", "base", "steady"),
        ("fade", "none", "bars", "steady", "nod", "sync", "sky", "base", "steady"),
        ("dim", "none", "bars", "steady", "bed", "mirror", "crowd", "base", "steady"),
        ("dim", "sparkle", "accents", "accents", "sweep", "mirror", "sky", "white", "steady"),
        ("dim", "none", "bars", "breathe", "pendulum", "mirror", "sky", "base", "steady"),
    ],
    "groove": [
        ("dim", "pulse", "kick", "steady", "figure8", "mirror", "crowd", "wave", "steady"),
        ("full", "color_pop", "kick", "steady", "step_on_beat", "sync", "crowd", "white", "steady"),
        ("off", "chase", "hats", "steady", "circle", "focus", "crowd", "base", "steady"),
        ("off", "pulse", "kick", "steady", "bed", "fan", "crowd", "wave_accent", "steady"),
        ("dim", "alternate", "backbeat", "pulse", "sweep", "wave", "stage", "sides", "steady"),
        ("full", "none", "kick", "pulse", "step_on_beat", "fan", "crowd", "cycle", "steady"),
        ("dim", "color_pop", "backbeat", "steady", "sweep", "cross", "crowd", "white", "steady"),
        ("full", "none", "kick", "flick", "bounce", "sync", "crowd", "white", "steady"),
        ("dim", "pulse", "kick", "alternate", "swing", "mirror", "crowd", "accent", "steady"),
        ("off", "chase", "eighths", "steady", "sweep", "mirror", "crowd", "base", "steady"),
        ("dim", "chase", "synth", "pulse", "step_on_beat", "mirror", "crowd", "white", "steady"),
        ("off", "pulse", "kick", "steady", "tilt_wave", "wave", "crowd", "wave_accent", "steady"),
        ("dim", "chase", "hats", "random", "tilt_wave", "mirror", "crowd", "accent", "steady"),
        ("off", "pulse", "kick", "steady", "pour", "wave", "crowd", "white", "steady"),
        ("dim", "pulse", "kick", "steady", "scissor", "sync", "crowd", "accent", "steady"),
        ("off", "chase", "hats", "steady", "knot", "mirror", "crowd", "base", "steady"),
        ("full", "none", "kick", "flick", "zigzag", "mirror", "crowd", "white", "steady"),
        ("dim", "alternate", "backbeat", "steady", "pendulum", "mirror", "crowd", "sides", "steady"),
        ("off", "pulse", "synth", "pulse", "rose", "fan", "crowd", "white", "steady"),
        ("dim", "pulse", "kick", "steady", "interleave", "sync", "crowd", "accent", "steady"),
    ],
    "buildup": [
        ("dim", "pulse", "roll", "pulse", "nod", "fan", "sky", "white", "rise"),
        # the heads wait dark and the pars build alone: the beams come in at the drop (rigs without pars: engine)
        ("full", "chase", "kick", "off", "still", "fan", "sky", "white", "rise"),
        ("off", "chase", "hats", "steady", "circle", "focus", "sky", "white", "rise"),
        ("dim", "pulse", "roll", "pulse", "spiral", "fan", "sky", "white", "rise"),
    ],
    "drop": [
        ("off", "pulse", "kick", "steady", "ballyhoo", "mirror", "crowd", "white", "impact"),
        ("sides", "color_pop", "kick", "pulse", "step_on_beat", "cross", "crowd", "sides", "impact"),
        # the pars hold a steady colour wash, the white beams play the kick over it
        ("full", "none", "kick", "pulse", "swing", "fan", "crowd", "white", "impact"),
        ("off", "pulse", "kick", "flick", "bounce", "mirror", "crowd", "white", "impact"),
        ("off", "pulse", "kick", "random", "tilt_wave", "wave", "crowd", "white", "impact"),
        ("full", "color_pop", "kick", "steady", "tilt_wave", "mirror", "sky", "wave", "impact"),
        ("off", "pulse", "kick", "steady", "pour", "sync", "crowd", "white", "impact"),
        ("off", "pulse", "kick", "strobe", "swing", "mirror", "crowd", "white", "impact"),
        ("off", "pulse", "kick", "flick", "zigzag", "wave", "crowd", "white", "impact"),
        ("full", "color_pop", "kick", "pulse", "scissor", "mirror", "crowd", "sides", "impact"),
        ("off", "pulse", "kick", "steady", "interleave", "sync", "crowd", "white", "impact"),
    ],
    "breakdown": [
        ("dim", "none", "accents", "breathe", "circle", "wave", "sky", "base", "steady"),
        ("fade", "sparkle", "accents", "accents", "sweep", "wave", "sky", "white", "steady"),
        ("dim", "none", "accents", "steady", "bed", "sync", "crowd", "wave", "steady"),
        ("dim", "none", "bars", "steady", "circle", "focus", "stage", "base", "steady"),
        ("dim", "none", "accents", "breathe", "spiral", "sync", "sky", "base", "steady"),
        ("fade", "sparkle", "accents", "steady", "rose", "fan", "sky", "white", "steady"),
        ("dim", "none", "bars", "breathe", "pendulum", "mirror", "sky", "accent", "steady"),
    ],
    "outro": [("fade", "none", "bars", "steady", "sweep", "mirror", "sky", "base", "steady")],
    # a song: the verse lights the band and leaves room, the chorus opens everything up, the bridge turns the page
    "verse": [
        ("dim", "pulse", "backbeat", "steady", "sweep", "mirror", "stage", "base", "steady"),
        ("dim", "none", "bars", "breathe", "circle", "fan", "stage", "accent", "steady"),
        ("dim", "alternate", "backbeat", "steady", "nod", "sync", "stage", "base", "steady"),
        ("fade", "pulse", "kick", "steady", "sweep", "wave", "stage", "white", "steady"),
        ("dim", "pulse", "backbeat", "steady", "pendulum", "mirror", "stage", "accent", "steady"),
        ("dim", "none", "bars", "breathe", "knot", "fan", "stage", "base", "steady"),
    ],
    "chorus": [
        ("full", "color_pop", "backbeat", "steady", "swing", "fan", "crowd", "white", "steady"),
        ("sides", "pulse", "kick", "pulse", "sweep", "mirror", "crowd", "sides", "steady"),
        ("full", "color_pop", "kick", "steady", "circle", "cross", "sky", "white", "steady"),
        ("full", "alternate", "backbeat", "pulse", "step_on_beat", "fan", "crowd", "accent", "steady"),
        ("full", "pulse", "kick", "steady", "scissor", "sync", "crowd", "white", "steady"),
        ("full", "color_pop", "backbeat", "pulse", "rose", "mirror", "sky", "accent", "steady"),
        ("full", "pulse", "kick", "steady", "interleave", "sync", "crowd", "white", "steady"),
    ],
    "bridge": [
        ("dim", "none", "bars", "breathe", "circle", "focus", "sky", "accent", "steady"),
        ("fade", "sparkle", "accents", "steady", "sweep", "wave", "sky", "white", "steady"),
        ("dim", "none", "bars", "breathe", "spiral", "focus", "sky", "base", "steady"),
    ],
}

# The part of a song a phrase is (amadeus/audio/form.py) → the section it is lit as.
PART_SECTION = {
    "intro": "intro",
    "verse": "verse",
    "prechorus": "buildup",
    "chorus": "chorus",
    "bridge": "bridge",
    "instrumental": "groove",
    "drop": "drop",
    "outro": "outro",
}


RULE_BEAM_FX = {  # rotated per section, like RULE_LOOKS; an open beam is the default
    "intro": [("open", "rings"), ("gobo_rotate", "rings")],
    "groove": [
        ("open", "dots"),
        ("open", "dots"),
        ("gobo", "dots"),
        ("open", "shapes"),
        ("gobo_shake", "shapes"),
        ("open", "curves"),
    ],
    "buildup": [("gobo_rotate", "shapes"), ("gobo_shake", "shapes"), ("prism", "dots")],
    "drop": [("prism_spin", "dots"), ("open", "dots")],
    "breakdown": [("gobo_rotate", "rings"), ("open", "curves")],
    "outro": [("open", "rings")],
    "verse": [("open", "dots"), ("open", "curves"), ("gobo", "dots")],
    "chorus": [("open", "dots"), ("open", "shapes"), ("prism", "dots")],
    "bridge": [("gobo_rotate", "rings"), ("open", "curves")],
}


RULE_GROUPING = {  # rotated per section, like RULE_LOOKS (rigs with several head groups only)
    "intro": ["solo", "individual", "solo"],
    "groove": ["per_group", "split", "chase", "individual", "split", "per_group", "unison"],
    "buildup": ["chase", "per_group"],
    "drop": ["unison", "split", "per_group"],
    "breakdown": ["solo", "individual", "per_group"],
    "outro": ["solo"],
    "verse": ["per_group", "solo", "individual"],
    "chorus": ["unison", "split", "per_group"],
    "bridge": ["solo", "individual"],
}


SINGLE_SOLO = {"intro", "breakdown", "bridge"}  # one group of heads: sections where every other phrase is a solo


PER_BEAT = {"step_on_beat", "bounce", "swing", "sway", "ballyhoo", "tilt_wave", "pour", "zigzag", "interleave"}


RULE_LAYERS = {  # (layer_split, base_glow), rotated per section
    "intro": [("alternate", "breathe"), ("high_low", "breathe")],
    "groove": [
        ("alternate", "low"),
        ("none", "low"),
        ("high_low", "medium"),
        ("inner_outer", "low"),
        ("featured", "low"),
    ],
    "buildup": [("high_low", "medium"), ("none", "low")],
    "drop": [("none", "low"), ("alternate", "medium"), ("high_low", "low")],
    "breakdown": [("high_low", "breathe"), ("alternate", "breathe")],
    "outro": [("high_low", "breathe")],
    "verse": [("featured", "low"), ("alternate", "low")],
    "chorus": [("none", "low"), ("alternate", "medium")],
    "bridge": [("high_low", "breathe")],
}


RULE_LASERS = {  # (laser_look, laser_move, laser_color): off for much of the set, so they keep their impact
    "intro": [("off", "still", "base")],
    "groove": [
        ("off", "still", "base"),
        ("beams", "scan", "base"),
        ("off", "still", "base"),
        ("fan", "wave", "accent"),
        ("off", "still", "base"),
    ],
    "buildup": [("fan", "ripple", "multi"), ("tunnel", "rotate", "base"), ("fan", "wave", "white")],
    "drop": [
        ("sheet", "wave", "rainbow"),
        ("fan", "pulse", "multi"),
        ("beams", "chase", "white"),
        ("cone", "rotate", "base"),
    ],
    "breakdown": [("off", "still", "base"), ("tunnel", "rotate", "base"), ("off", "still", "base")],
    "outro": [("off", "still", "base")],
    "verse": [("off", "still", "base")],
    "chorus": [("off", "still", "base"), ("fan", "wave", "base"), ("off", "still", "base")],
    "bridge": [("off", "still", "base"), ("tunnel", "rotate", "base")],
}


RULE_SCREEN = {  # rotated per section; a real wall is often dark
    "intro": ["off", "ambient"],
    "groove": ["off", "figure", "equalizer", "off", "figure", "words"],
    "buildup": ["words", "figure"],
    "drop": ["psychedelic", "figure", "equalizer"],
    "breakdown": ["ambient", "off", "figure"],
    "outro": ["ambient", "off"],
    "verse": ["off", "ambient", "words"],
    "chorus": ["figure", "equalizer", "words"],
    "bridge": ["ambient", "off"],
}


RULE_FOG = {  # smoke lingers: long arcs. Clear air at the edges, a burst only as a drop lands
    "intro": "none",
    "groove": "light",
    "buildup": "medium",
    "drop": "heavy",
    "breakdown": "light",
    "outro": "none",
    "verse": "light",
    "chorus": "medium",
    "bridge": "light",
}


# Wall uplighters' cells (engine/uplights.py): how the cells of a bar play the run along the walls. Calm phrases
# play a bar as one light; phrases that drive pick a pattern, rotated so the wall keeps changing. Heavy phrases
# (intensity 2+) get the travelling ones, lighter phrases the quieter ones.
# "dark": the wall gives the heads the room. When the heads strobe or hammer, and on the second phrase in a row of
# the heads playing hard, the uplighters black out (the phrase after, they come back).
WALL_CELLS = ["whole", "fall", "rise", "bounce", "out", "in", "split", "halves", "comet", "scatter", "dark"]
HEAVY_HEAD_LIGHT = {"strobe", "hammer", "flick", "random", "beat", "run"}
HEAVY_MOVES = {"ballyhoo", "twister", "pour", "tilt_wave", "step_on_beat", "bounce", "swing", "zigzag", "interleave"}
RULE_WALL_CELLS = {
    "groove": ["whole", "halves", "fall", "split"],
    "verse": ["whole", "halves", "whole", "fall"],
    "buildup": ["in", "comet", "fall"],
    "chorus": ["fall", "split", "out", "bounce"],
    "drop": ["fall", "out", "bounce", "comet", "split", "rise", "scatter", "in"],
}
GENTLE_WALL_CELLS = ["whole", "halves", "fall", "whole", "split"]


def heads_heavy(d: Decision) -> bool:
    """The moving heads play hard this phrase: a peak (a drop, or intensity 3) with a hard light or a big move."""
    if d.head_light == "off" or not (d.section == "drop" or d.intensity >= 3):
        return False
    return d.head_light in HEAVY_HEAD_LIGHT or d.movement in HEAVY_MOVES


def wall_cells_for(d: Decision, n_before: int, last: Decision | None = None) -> str:
    """The wall uplighters' cell pattern for a phrase: dark to make room for the heads on a heavy streak, whole in
    calm sections, one of the section's patterns (round-robin) where the music drives; gentler ones under
    intensity 2. `last`: the phrase before (with its own pick)."""
    if heads_heavy(d):
        if d.head_light in ("strobe", "hammer"):
            return "dark"
        if last is not None and heads_heavy(last) and last.wall_cells != "dark":
            return "dark"
    options = RULE_WALL_CELLS.get(d.section)
    if not options:
        return "whole"
    if d.intensity < 2 and d.section != "buildup":
        options = GENTLE_WALL_CELLS
    return options[n_before % len(options)]  # the section's phrases so far: each one the next pattern


def apply_open_sky(d: Decision, n_before: int):
    """Outdoors the sky is the canvas: calm and building parts always aim up, grooves and drops every other time
    (the others still come down over the crowd, for contrast)."""
    if d.section in ("intro", "breakdown", "buildup", "outro", "bridge") or n_before % 2 == 0:
        d.aim = "sky"


def apply_fog(d: Decision, fog: bool, last: Decision | None, final: bool):
    """`final`: the track's last phrase: stop firing (the haze lingers into whatever comes next)."""
    if fog:
        d.fog = "none" if final else RULE_FOG.get(d.section, "light")
        if d.section == "drop" and not (last and last.section == "drop"):
            d.fog = "burst"  # the moment it lands (the arc keeps bursts for the big drops)


def apply_screen(d: Decision, screen: bool, n_before: int):
    if screen:
        options = RULE_SCREEN.get(d.section, ["off"])
        d.screen = options[(n_before + d.phrase) % len(options)]


def apply_lasers(d: Decision, lasers: list | None, n_before: int):
    if not lasers:
        return
    options = RULE_LASERS.get(d.section, [("off", "still", "base")])
    d.laser_look, d.laser_move, d.laser_color = options[(n_before + d.phrase) % len(options)]


def apply_groups(d: Decision, groups: list[dict] | None, n_before: int):
    """Rule-based grouping for multi-group rigs (also the fallback for refused group answers). A rig with one
    group of heads gets a solo now and then in the calm parts: one mirrored pair lit, the rest dark (the engine
    picks the pair; with fewer than two pairs it plays as one)."""
    if not groups:
        return
    if len(groups) == 1:
        if d.section in SINGLE_SOLO and (n_before + d.phrase) % 2 == 0:
            d.grouping = "solo"
        return
    from amadeus.rig.groups import classes

    cls = classes(groups)
    names = cls if len(cls) >= 2 else [g["name"] for g in groups]
    options = RULE_GROUPING.get(d.section, ["per_group"])
    d.grouping = options[(n_before + d.phrase) % len(options)]
    d.featured = names[(d.phrase + n_before) % len(names)]
    if d.movement in PER_BEAT:
        d.movement2, d.formation2 = "sweep", "mirror"
    else:
        d.movement2, d.formation2 = ("step_on_beat" if d.intensity >= 2 else "circle"), "sync"
    layers = RULE_LAYERS.get(d.section, [("none", "low")])
    d.layer_split, d.base_glow = layers[(n_before * 2 + d.phrase) % len(layers)]


TRACK_OFFSETS = True  # (the tests switch it off: their synthetic track's phrases were picked for the lists' order)


def track_offset(a: Analysis, key: str) -> int:
    """Where a track starts in a section's list of looks: its own place, from its name (the same track, the same
    plan). Every track starting at the top, a night played the first few looks of each list over and over and never
    reached the ones further down."""
    if not TRACK_OFFSETS:
        return 0
    return zlib.crc32(f"{Path(str(a.path)).stem}:{key}".encode())


class RuleDirector:
    """Hand-written thresholds. Predictable, offline, and a baseline to compare the AI against."""

    name = "rules"

    def __init__(
        self,
        groups: list[dict] | None = None,
        lasers: list[dict] | None = None,
        screen: bool = False,
        style: Style | None = None,
        theme: str | None = None,
        fog: bool = False,
        outdoor: bool = False,
    ):
        self.groups = groups
        self.outdoor = outdoor  # an open-air stage: no ceiling, so the sky is used much more
        self.fog = fog  # the rig has a smoke machine
        self.lasers = lasers
        self.screen = screen
        self.style = style  # the genre's house style, if any
        self.theme = theme  # what the title is about (director/themes.py), if anything

    def decide(self, a: Analysis, i: int, history: list[Decision]) -> Decision:
        p = a.phrases[i]
        prev = a.phrases[i - 1] if i > 0 else None
        nxt = a.phrases[i + 1] if i + 1 < len(a.phrases) else None
        last = history[-1] if history else None
        pos = p.start / a.duration

        low_jump = p.low_pct - prev.low_pct if prev else 0
        if p.part:  # a song: its form says which part this is (a real drop inside a song is still a drop)
            section = PART_SECTION.get(p.part, "groove")
            if nxt and nxt.drop_score >= DROP_THRESHOLD and section != "drop":
                section = "buildup"
        elif p.drop_score >= DROP_THRESHOLD:
            section = "drop"
        elif nxt and nxt.drop_score >= DROP_THRESHOLD:
            section = "buildup"
        elif pos < 0.04 and p.loudness_pct < 40:
            section = "intro"
        elif pos > 0.95 and p.loudness_slope_db < 0:
            section = "outro"
        elif p.kick_ratio < (self.style.break_kick if self.style else 0.5) or (p.low_pct < 25 and p.loudness_pct < 30):
            section = "breakdown"
        elif p.drop_score >= DROP_THRESHOLD or (
            p.low_pct > 70 and p.loudness_pct > 65 and (low_jump > 20 or (last and last.section == "drop"))
        ):
            section = "drop"
        elif nxt and (
            nxt.drop_score >= DROP_THRESHOLD
            or (nxt.low_pct - p.low_pct > 25 and (p.snare_trend > 0.3 or p.loudness_slope_db > 1.5))
        ):
            section = "buildup"
        else:
            section = "groove"
        if self.style:
            section = self.style.section(a, i, section)
        section = ramps.section(p, section)  # a tempo ramp builds (or winds down), however loud it is

        palettes = list(self.style.palettes) if self.style else DEFAULT_PALETTES
        palette = last.palette if last and last.palette in palettes else palettes[0 if self.style else 1]
        if section in ("drop", "breakdown", "chorus", "bridge") and last and last.section != section:
            palette = palettes[(palettes.index(palette) + 1) % len(palettes)]

        variants = RULE_LOOKS[section]
        n_before = sum(1 for d in history if d.section == section)
        look = variants[(n_before + track_offset(a, section)) % len(variants)]
        intensity = 3 if section == "drop" else min(3, int(p.loudness_pct / 25))
        if section == "chorus":  # the song opens up, without a drop's impact (the arc saves 3 for the last chorus)
            intensity = 2
        elif section == "verse":
            intensity = min(intensity, 2)
        fxs = RULE_BEAM_FX[section]
        fx, style = fxs[(n_before + track_offset(a, f"{section}:fx")) % len(fxs)]
        head_trigger = "kick" if look[2] in ("synth", "eighths") else "same"  # layer: heads hold the pulse
        d = Decision(
            i,
            p.start,
            p.end,
            section,
            palette,
            *look,
            beam_fx=fx,
            gobo_style=style,
            intensity=intensity,
            source=self.name,
            head_trigger=head_trigger,
        )
        d.move_clock = default_clock(section, intensity, n_before)
        if self.style:
            self.style.adjust(d, n_before, history)
        if self.outdoor:
            apply_open_sky(d, n_before)
        if self.theme == "stars":  # a starfield in the calm parts and as each drop lands
            first_drop = section == "drop" and not (last and last.section == "drop")
            twice = len(history) >= 2 and all(h.special == "stars" for h in history[-2:])
            if (section == "breakdown" or first_drop) and not twice:  # key moments: two phrases at most
                d.special = "stars"
        apply_groups(d, self.groups, n_before)
        apply_lasers(d, self.lasers, n_before)
        apply_screen(d, self.screen, n_before)
        apply_fog(d, self.fog, last, i == len(a.phrases) - 1)
        if self.style:
            self.style.enforce(d, n_before)  # a named show's own layers, after the groups
        arc = song_arc(a)[i]
        laser_star(d, arc, self.lasers)
        apply_arc(d, arc, self.lasers, self.groups)
        if self.style and self.style.no_arc:
            self.style.enforce(d, n_before)
        d.wall_cells = wall_cells_for(d, n_before, last)  # after the arc: it sets the intensity
        return d
