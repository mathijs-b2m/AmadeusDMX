"""The operator's show preferences: their taste for the whole night, whatever the stage.

The show arc (show/arc.py) says where the night is, the intensity level how hard it plays; the preferences say what
the operator likes and doesn't. Each is a few steps, the first the show as it plays without it, and each reshapes
the director's plan (`shape`: after the intensity level's push, before the arc's calming knobs, so a preference
holds at every level and the arc still turns the night within it). They're remembered night after night.

A new preference is one entry in PREFS: its steps and its plan step. The app's night card draws a row of buttons per
preference from the feed (`snapshot`), in this order.

- **Sequencing** (engine/sequence.py): how much of the music's rhythm runs through the lights as neighbours taking
  turns. Auto: now and then one, in a groove or a build (at intensity levels 1 and 2 gentler: fewer, colours only,
  a beat a step). Boost: every energetic phrase plays one, from a menu per
  section (each section's next in turn, so the drops don't all look alike): more steps, smaller groups, faster
  clocks, on more lines. (No "less": 2026-12-10 the user found a Low step made no sense; the show's own amount is
  the least.)
- **Movement** (engine/motion.py `flows`): the heads' clock. Auto: smooth paths at a steady pace of their own, in
  seconds whatever the tempo, the lights carrying the rhythm; only the peak drops land the heads on the beat (and moves
  that are steps by nature: swing, bounce, sway, …). Flowing: never on the beat, the steps turned into their smooth
  path (a swing into a sweep). On the beat: every path landing on the beat, the show as it was before 2026-12-17.
- **Ambience** (engine/ambience.py), off or on: in place of the show of looks, slow light. The heads glide, gobos,
  prisms and colours mix gently, nothing plays a beat or a drop: the music only sets the atmosphere. The intensity
  level, the sequencing and the arc's knobs have nothing to do in it (show/arc.py, `plan_shape` and `apply`).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace

from amadeus.director.decision import clock_of

AUTO = "auto"
VOICED = ("dembow", "drums", "cumbia", "dubstep")  # (engine/looks.py TWO_VOICES: their own parts, no sequence)

# Sequencing. Auto: one groove in AUTO_GROOVE_EVERY and every other build-up into a drop; their menus.
AUTO_GROOVE_EVERY = 3
# Auto at the intensity levels up to the show as designed (1, 2: 2026-12-10 the user found Auto too intense at 2):
# one groove in four, colours turning a beat a group, build-ups climbing in colour: no lights going out.
GENTLE_LEVEL = 2
GENTLE_GROOVE_EVERY = 4
GENTLE_MENU = {
    "groove": ("2x2 colour 1/4 auto", "4x1 colour 1/4 auto"),
    "buildup": ("4x1 colour build auto",),
}
AUTO_MENU = {
    "groove": ("2x2 colour 1/4 auto", "4x1 colour 1/8 auto", "2x1 onoff 1/4 auto"),
    "buildup": ("4x1 onoff build auto", "8x1 onoff build auto"),
}
BOOST_MENU = {
    "drop": ("4x1 onoff 1/8 all", "8x1 onoff 1/16 pars", "2x2 onoff 1/4 all", "4x2 colour 1/8 all",
             "6x1 onoff 1/16 all", "8x2 onoff 1/8 all"),
    "chorus": ("4x2 colour 1/8 all", "2x1 onoff 1/4 all", "4x1 onoff 1/8 pars", "6x1 colour 1/8 all"),
    "groove": ("2x2 colour 1/4 all", "4x1 onoff 1/8 auto", "8x1 colour 1/8 pars", "2x1 onoff 1/4 heads",
               "4x2 onoff 1/8 all"),
    "buildup": ("8x1 onoff build all", "4x2 onoff build all", "4x1 colour build pars"),
    "verse": ("2x2 colour 1/4 pars", "4x1 colour 1/4 pars"),
    "bridge": ("2x2 colour 1/4 pars",),
}  # fmt: skip


def _into_drop(plan: list, k: int) -> bool:
    return k + 1 < len(plan) and plan[k + 1].section == "drop" and plan[k].section != "drop"


def _free(d) -> bool:
    """A phrase a sequence may play in: no genre's voices, no run of its own (the run is a sequence already)."""
    return d.trigger not in VOICED and "run" not in (d.par_accent, d.head_light) and d.movement not in ("pour",)


def sequencing(plan: list, step: str, level: int | None = None) -> list:
    """The plan at a sequencing step (see the module's doc), at the operator's intensity level (None: as at 3)."""
    gentle = step != "boost" and level is not None and level <= GENTLE_LEVEL
    menu = BOOST_MENU if step == "boost" else GENTLE_MENU if gentle else AUTO_MENU
    every = GENTLE_GROOVE_EVERY if gentle else AUTO_GROOVE_EVERY
    out, turns = [], {}
    for k, d in enumerate(plan):
        sec = d.section
        if d.sequence or not _free(d) or sec not in menu or (sec == "buildup" and not _into_drop(plan, k)):
            out.append(d)
            continue
        n = turns[sec] = turns.get(sec, -1) + 1
        if step != "boost":  # auto: a little
            if sec == "groove" and n % every != 1 or sec == "buildup" and n % 2 or d.intensity < 1:
                out.append(d)
                continue
            n //= every if sec == "groove" else 2
        options = menu[sec]
        out.append(replace(d, sequence=options[(n + d.phrase // 7) % len(options)]))
    return out


MOVEMENT = "movement"
# Flowing: a step that lands by nature turns into the smooth path closest to it.
SMOOTH_OF = {"swing": "sweep", "bounce": "nod", "step_on_beat": "circle", "sway": "figure8", "zigzag": "sweep",
             "pour": "nod", "interleave": "scissor"}  # fmt: skip


def movement(plan: list, step: str, level: int | None = None) -> list:
    """The plan at a Movement step (see the module's doc). Auto leaves the clock to the engine."""
    if step == "flowing":  # (the director's faster glides stay fast; its beats glide twice as fast)
        return [replace(d, move_clock="flow" if clock_of(d) == "flow" else "flow_fast",
                        movement=SMOOTH_OF.get(d.movement, d.movement),
                        movement2=SMOOTH_OF.get(d.movement2, d.movement2)) for d in plan]  # fmt: skip
    if step == "beat":
        return [replace(d, move_clock="beat") for d in plan]
    return plan


AMBIENCE = "ambience"


def ambience(plan: list, step: str, level: int | None = None) -> list:
    """The plan handed to the ambience program: it keeps the director's colours and parts, the rest says what is
    played (the apps show it). A steady haze, so the beams and their gobos are seen."""
    if step != "on":
        return plan
    return [
        replace(d, ambience=True, sequence="", par_base="fade", par_accent="none", head_light="steady",
                movement="sweep", formation="mirror", grouping="unison", layer_split="none", dynamics="steady",
                beam_fx="gobo_rotate", laser_look="off", special="off", fog="medium", pace=1.0,
                screen="off" if d.screen == "off" else "ambient")
        for d in plan
    ]  # fmt: skip


def ambient(prefs) -> bool:
    """Is the operator's Ambience on? (`prefs`: a dict, or `key`'s tuple)"""
    return clean(dict(prefs))[AMBIENCE] == "on"


@dataclass(frozen=True)
class Pref:
    name: str
    steps: tuple[str, ...]  # the first one: the show's own way
    plan: Callable[[list, str, int | None], list]


PREFS = (
    Pref(MOVEMENT, (AUTO, "flowing", "beat"), movement),
    Pref("sequencing", (AUTO, "boost"), sequencing),
    Pref(AMBIENCE, ("off", "on"), ambience),
)
RENAMED = {"sequencing": {"high": "boost"}}  # (steps saved under an earlier name)
BY_NAME = {p.name: p for p in PREFS}
DEFAULT = {p.name: p.steps[0] for p in PREFS}


def clean(d: dict | None) -> dict[str, str]:
    """Known preferences at known steps, the rest at the show's own (auto, off)."""
    d = {k: RENAMED.get(k, {}).get(v, v) for k, v in (d or {}).items()}
    return {p.name: d[p.name] if d.get(p.name) in p.steps else p.steps[0] for p in PREFS}


def key(prefs: dict[str, str]) -> tuple[tuple[str, str], ...]:
    """The preferences as a part of the arc's plan shape (hashable, in PREFS's order)."""
    c = clean(prefs)
    return tuple((p.name, c[p.name]) for p in PREFS)


def shape(plan: list, prefs, level: int | None = None) -> list:
    """The plan at the preferences (a dict, or `key`'s tuple). Every preference's plan step runs, auto too: auto is
    the show's own way (sequencing's auto plays a sequence now and then)."""
    c = clean(dict(prefs))
    for p in PREFS:
        plan = p.plan(plan, c[p.name], level)
    return plan


def calm(seq: str) -> str:
    """A sequence in the arc's calmest looks (the warm-up's): its colours turning a beat a group, no lights going
    out (engine/sequence.py)."""
    parts = seq.split()
    if len(parts) < 3:
        return seq
    return " ".join([parts[0], "colour", "1/4", *parts[3:]])


def snapshot(prefs: dict[str, str]) -> list[dict]:
    """For the feed: every preference in order, its steps and where it stands."""
    c = clean(prefs)
    return [{"name": p.name, "steps": list(p.steps), "value": c[p.name]} for p in PREFS]
