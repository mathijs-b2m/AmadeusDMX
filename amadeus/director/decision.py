"""One decision per phrase: the section and the layered look, and plan files (a list of them)."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from amadeus.director.vocabulary import (
    LAYERS,
)

LAYER_NAMES = [name for name, _, _ in LAYERS]


GROUP_NAMES = [
    "grouping",
    "featured",
    "movement2",
    "formation2",  # only for rigs with several head groups
    "layer_split",
    "base_glow",
]


LASER_NAMES = ["laser_look", "laser_move", "laser_color"]  # only for rigs with lasers


SCREEN_NAMES = ["screen"]  # only for rigs with an LED wall


FOG_NAMES = ["fog"]  # only for rigs with a smoke machine


SPECIAL_NAMES = ["special"]  # only for tracks with a theme in their title (director/themes.py)


@dataclass
class Decision:
    phrase: int
    start: float
    end: float
    section: str
    palette: str
    par_base: str
    par_accent: str
    trigger: str
    head_light: str
    movement: str
    formation: str
    aim: str
    head_color: str
    dynamics: str
    beam_fx: str
    gobo_style: str
    intensity: int  # 0..3
    source: str  # "openai", "rules", "ollama-nimble"…, and "+hold" or "+guard" behind it
    confidence: dict[str, float] = field(default_factory=dict)
    probabilities: dict[str, dict[str, float]] = field(default_factory=dict)
    prompt: str = ""
    drop_score: float = 0.0  # from the analysis: how much this phrase starts like a drop (0..1)
    head_trigger: str = "same"  # what the heads' light pulses on ("same" = the pars' trigger)
    # Rigs with several groups of heads (overhead, back, front, towers): how the groups relate.
    grouping: str = "unison"  # unison | per_group | split | solo | chase | individual
    featured: str = ""  # group class (or group) that leads in split / solo
    movement2: str = "still"  # the other groups' movement in split
    formation2: str = "sync"  # ... and formation
    layer_split: str = "none"  # layering: which heads hold a dim base layer, which play the accents
    base_glow: str = "low"  # how the base layer shines
    # Lasers (always above the audience)
    laser_look: str = "off"  # off | beams | fan | tunnel | cone | wave
    laser_move: str = "still"  # still | scan | rotate | wave | chase
    laser_color: str = "base"  # base | accent | white | cycle (palette colours)
    screen: str = "off"  # LED wall: off | ambient | figure | words | equalizer | psychedelic
    special: str = "off"  # a theme's own look, switched on at key moments: off | stars
    wall_cells: str = "auto"  # wall uplighters' cells (engine/uplights.py PATTERNS); auto: the rule's pick
    fog: str = "none"  # smoke machines: none | light | medium | heavy | burst (engine/fog.py plays it)
    # The show arc calms a plan's effects by lowering its intensity; the brightness stays the director's (0..3,
    # -1: the intensity's own). The arc's intensity knob dims the lights, nothing else.
    brightness: int = -1
    # The operator's intensity level speeds the heads up (show/arc.py push_plan): their paths this many times as
    # fast as the intensity's own tempo (1: as designed). Beat-landed moves keep landing on a beat.
    pace: float = 1.0
    # The heads' clock (engine/motion.py flows): "flow" runs a smooth path at a steady pace of its own, in seconds,
    # whatever the tempo (the lights carry the rhythm); "flow_fast" the same at twice the pace; "beat" lands it on
    # the beat. The director chooses it per
    # phrase; "auto" (a plan made before it chose, other programs): default_clock. The operator's Movement
    # preference can set it for the whole night (show/prefs.py).
    move_clock: str = "auto"
    # Sequencing (engine/sequence.py): neighbouring lights taking turns, "<steps>x<size> <mode> <clock> <lines>",
    # e.g. "4x2 onoff 1/8 pars"; empty: none. Set by the show's sequencing preference (show/prefs.py).
    sequence: str = ""
    # The operator's Ambience (show/prefs.py): the track plays the ambience program (engine/ambience.py), slow light
    # that takes only the atmosphere from the music. On every phrase of a plan, or none.
    ambience: bool = False

    def look(self) -> tuple:
        return tuple(getattr(self, n) for n in LAYER_NAMES)

    def summary(self) -> str:
        pars = f"pars {self.par_base}" + ("" if self.par_accent == "none" else f"+{self.par_accent}@{self.trigger}")
        heads = f"heads {self.head_light}/{self.movement}/{self.formation}/{self.aim}/{self.head_color}/{self.beam_fx}"
        if self.beam_fx in ("gobo", "gobo_shake", "gobo_rotate"):
            heads += f":{self.gobo_style}"
        dyn = "" if self.dynamics == "steady" else f" {self.dynamics}"
        grp = ""
        if self.layer_split != "none":
            grp += f" layers:{self.layer_split}/{self.base_glow}"
        if self.laser_look != "off":
            grp += f" laser:{self.laser_look}/{self.laser_move}/{self.laser_color}"
        if self.screen != "off":
            grp += f" wall:{self.screen}"
        if self.special != "off":
            grp += f" ✦{self.special}"
        if self.wall_cells not in ("auto", "whole"):
            grp += f" uplights:{self.wall_cells}"
        if self.grouping != "unison":
            grp = (
                f" [{self.grouping}"
                + (f": {self.featured}" if self.grouping in ("split", "solo") else "")
                + (f" / rest {self.movement2}+{self.formation2}" if self.grouping == "split" else "")
                + "]"
            )
        return f"{pars:<28} {heads:<56} {self.palette:<5}{dyn}{grp}"


DRIVEN = ("groove", "chorus", "buildup", "drop")


def default_clock(section: str, intensity: int, turn: int = 0) -> str:
    """The heads' clock when no one chose it (the rules, a plan from before): on the beat only at the peak of a
    drop; every other energetic phrase (`turn`: odd) glides twice as fast; else gliding."""
    if section == "drop" and intensity >= 3:
        return "beat"
    return "flow_fast" if section in DRIVEN and intensity >= 2 and turn % 2 else "flow"


def clock_of(d: Decision) -> str:
    """A phrase's heads' clock: the director's, or the default for a plan that has none."""
    if d.move_clock in ("flow", "flow_fast", "beat"):
        return d.move_clock
    return default_clock(d.section, d.intensity, d.phrase)


def save_plan(decisions: list[Decision], path: Path):
    path.write_text(json.dumps([asdict(d) for d in decisions], indent=1), encoding="utf-8")


LAYER_DEFAULTS = {
    "par_base": "dim",
    "par_accent": "pulse",
    "trigger": "kick",
    "head_light": "steady",
    "movement": "sweep",
    "formation": "mirror",
    "aim": "crowd",
    "head_color": "base",
    "dynamics": "steady",
    "beam_fx": "open",
    "gobo_style": "dots",
}


def load_plan(path: Path) -> list[Decision]:
    """Load a saved plan; fields added in later versions get neutral defaults."""
    names = {f.name for f in fields(Decision)}
    return [
        Decision(**{**LAYER_DEFAULTS, **{k: v for k, v in d.items() if k in names}})
        for d in json.loads(path.read_text(encoding="utf-8"))
    ]


def fmt_time(t: float) -> str:
    """Seconds as m:ss."""
    return f"{int(t // 60)}:{int(t % 60):02d}"
