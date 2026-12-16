"""From a track to a show: analysis, the director's plan (cached), and the instrument separation."""

from __future__ import annotations

import os
import threading
import time
from pathlib import Path

from amadeus import aikey, paths
from amadeus.audio.analysis import analyze, cache_paths, readable_audio
from amadeus.director import (
    MODEL,
    PROMPT_VERSION,
    OllamaDirector,
    OpenAIDirector,
    RuleDirector,
    direct,
    load_plan,
    save_plan,
)
from amadeus.director.cinematic import NAME as CINEMATIC
from amadeus.director.cinematic import CinematicDirector
from amadeus.director.lightshow import NAME as LIGHTSHOW
from amadeus.director.lightshow import LightshowDirector
from amadeus.director.style import style_for
from amadeus.director.themes import theme_of
from amadeus.director.timecode import NAME as TIMECODE
from amadeus.director.timecode import VERSION as TIMECODE_VERSION
from amadeus.director.timecode import TimecodeDirector
from amadeus.rig.groups import has_smoke, head_groups, laser_list, signature

CACHE = paths.CACHE

# Ollama answers one request at a time: two tracks directed at once would each take twice as long. One track at a
# time, so the first one asked for (the one playing) is ready soonest.
LOCAL_MODEL = threading.Lock()


def pick_director(name: str, wav: Path | None = None, redo: bool = False, tempo: str | None = None) -> str:
    """The director to use: 'auto' is the Decisions API with a key, else the rules."""
    if name == "openai" and not os.environ.get("OPENAI_API_KEY"):
        if wav is not None and not redo and plan_path(wav, "openai", tempo).exists():
            return name  # an AI plan is already cached: no API calls needed
        raise SystemExit(
            "--director openai needs OPENAI_API_KEY: export it in this shell, or put "
            "OPENAI_API_KEY=sk-... in a .env file in the project folder"
        )
    if name == "auto":
        if os.environ.get("OPENAI_API_KEY"):
            return "openai"
        print(
            "OPENAI_API_KEY not set → using the rule-based director. "
            "Set the key (or pass --director openai) to let the Decisions API decide."
        )
        return "rules"
    return name


def normalize_director(director: str) -> str:
    """'ollama' is short for the default local decision model."""
    return "ollama:nimble" if director == "ollama" else director


def _file_tag(director: str) -> str:
    if director == TIMECODE:  # (its own version: a timecode plan names a song's parts since 2)
        return f"{TIMECODE}{TIMECODE_VERSION}"
    return director.replace(":", "-").replace("/", "-")


def plan_path(wav: Path, director: str, tempo: str | None = None, layout: str | None = None) -> Path:
    """Where a track's plan is cached. `layout`: the rig's group/laser/screen signature (None: a plain rig)."""
    director = normalize_director(director)
    base = cache_paths(readable_audio(wav, CACHE), CACHE, tempo)[0].name.removesuffix(".analysis.npz")
    suffix = f".{layout}" if layout else ""
    tail = f".{_file_tag(director)}.v{PROMPT_VERSION}{suffix}.plan.json"
    return CACHE / f"{_fit(base, len(tail.encode()) + DECISIONS_ROOM)}{tail}"


NAME_MAX = 255  # a file name's bytes on macOS (APFS), Linux and Windows
DECISIONS_ROOM = 40  # (the model's decisions cache sits next to the plan with a longer tail)


def _fit(base: str, tail: int) -> str:
    """A cache name's base, short enough that base + a tail of `tail` bytes is a file name the disk takes: a long
    title (a classical recording naming every performer) is cut, with a hash of the whole so it stays its own."""
    import hashlib

    room = NAME_MAX - tail
    data = base.encode()
    if len(data) <= room:
        return base
    tag = "~" + hashlib.sha1(data).hexdigest()[:8]
    return data[: room - len(tag)].decode(errors="ignore") + tag


def _sections_key(a) -> str:
    """The track's sections (they can change once its instruments are separated: vocal lead-ins), for the plan
    cache: a plan always fits the sections it was made for."""
    import hashlib

    starts = ",".join(f"{p.start:.2f}" for p in a.phrases)
    return "p" + hashlib.sha1(starts.encode()).hexdigest()[:6]


def get_plan(
    wav: Path,
    director: str,
    redo: bool,
    tempo: str | None = None,
    cancel=None,
    rig: dict | None = None,
    progress=None,
    style_genre=None,
):
    """Analysis + plan for a track. With a rig of several head groups, the director also decides how the
    groups work together (and the plan is cached per group layout).

    The plan follows the house style of the track's genre, or of `style_genre`: a genre, or a function of the
    analysis giving one (a live set's genre, amadeus/director/style.py). The plan is cached per style."""
    director = normalize_director(director)
    a = analyze(wav, CACHE, tempo=tempo)
    if director in (LIGHTSHOW, TIMECODE):  # switched on by hand: a show piece, for any track
        if a.hits is None:
            from amadeus.audio import hits

            a.hits = hits.aligned(hits.load_or_detect(a.path), a.onsets)
    elif a.genre == CINEMATIC:  # a program of its own: the hits are the show, the music decides the arc
        director = CINEMATIC
    programmed = director in (CINEMATIC, LIGHTSHOW, TIMECODE)
    genre = style_genre(a) if callable(style_genre) else (style_genre or a.genre)
    style = style_for(genre, getattr(a, "genre_facts", None)) if not programmed else None
    a.style = style.genre if style else ""
    theme = theme_of(wav) if not programmed else None
    groups = head_groups(rig) if rig else []
    lasers = laser_list(rig) if rig else []
    screen = bool(rig and rig.get("screen"))
    fog = has_smoke(rig) if rig else False
    outdoor = bool(rig and rig.get("stage", {}).get("outdoor"))
    layout = "-".join(
        x
        for x in (
            signature(groups),
            f"l{len(lasers)}" if lasers else None,
            "scr" if screen else None,
            "fog" if fog else None,
            "out" if outdoor else None,
            "-".join(x for x in (f"s{style.genre}", style.flavour, style.beat) if x)
            if style
            else None,  # (new beat: replan)
            f"t{theme}" if theme else None,
            _sections_key(a),
        )
        if x
    )
    path = plan_path(wav, director, tempo, layout or None)
    model_plan = director == "openai" or director.startswith("ollama")
    if path.exists() and not redo:
        plan = load_plan(path)
        if not (model_plan and aikey.stood_in(plan, director)):  # (one saved by an older version, rules inside)
            return a, plan
    model = f" ({MODEL})" if director == "openai" else ""
    print(f"Directing {len(a.phrases)} phrases with the {director} director{model} …")
    base = plan_path(wav, director, tempo).name.split(f".{_file_tag(director)}.")[0]
    if director == CINEMATIC:
        d = CinematicDirector()
    elif director == LIGHTSHOW:
        d = LightshowDirector()
    elif director == TIMECODE:
        d = TimecodeDirector()
    elif director == "openai":
        d = OpenAIDirector(
            CACHE / f"{base}.decisions-cache.json",
            groups=groups,
            lasers=lasers,
            screen=screen,
            style=style,
            theme=theme,
            fog=fog,
            outdoor=outdoor,
        )
    elif director.startswith("ollama"):
        model = director.split(":", 1)[1] if ":" in director else "nimble"
        cache = CACHE / f"{base}.{_file_tag(director)}.decisions-cache.json"
        d = OllamaDirector(
            cache,
            model,
            groups=groups,
            lasers=lasers,
            screen=screen,
            style=style,
            theme=theme,
            fog=fog,
            outdoor=outdoor,
        )
    else:
        d = RuleDirector(groups, lasers, screen, style, theme, fog, outdoor)
    if isinstance(d, OllamaDirector):
        with LOCAL_MODEL:
            plan = direct(a, d, cancel=cancel, progress=progress)
    else:
        plan = direct(a, d, cancel=cancel, progress=progress)
    if model_plan and aikey.stood_in(plan, director):
        return a, plan  # not kept: once the model answers again (credit added, a new key) it plans this track
    save_plan(plan, path)
    print(f"Plan saved to {path}")
    return a, plan


def separate_now(wav: Path):
    """Offline (play/direct): separate the instruments first, in its own process; nothing is playing yet."""
    from amadeus.audio import stems as stemlib

    if not stemlib.available():
        return
    src = readable_audio(wav, CACHE)
    if stemlib.load_notes(src) is not None:
        return
    print(f"Separating instruments of {wav.name} (once) …", flush=True)
    t0 = time.monotonic()
    stemlib.start_background(src).wait()
    print(f"  {'done' if stemlib.load_notes(src) is not None else 'not available'} in {time.monotonic() - t0:.0f} s")
