"""A second writer for the timecode shows: GPT-6.3 Astra reads the song by ear, and says how to light it.

Our own analysis measures when every sound starts and how loud it is, not what it means: which line is the theme,
which swell leads somewhere, what the real climax is. Astra hears that (an experiment, off until switched on in the
apps' Settings › Director; config/integrations.json, {"astra": {"shows": true}}). It answers one of two contracts for
the whole song:

- **calm** (a film score, anything without a beat to play): its voices, themes and their returns, the large form with
  a colour and a place for the heads per part, swells, rhythms, and the moments not to miss (timecode/scored.py);
- **club** (music with a beat): the song cut into cue lists of a few bars, each saying what the heads, the washes
  and the strobes play and how the heads move, and the single shots: blackouts, white hits, bursts (timecode/hard.py).

**It says what and why, our measurements say when** (`align`): its times are up to a second or two off, so each is
moved to what was measured beside it. A hit with nothing measured near it isn't struck at all; a silence that
isn't silent becomes a breath; the beat of a rhythm is followed through the onsets themselves, also while it speeds
up (our beat grid isn't used: on free music it is often wrong).

Only the sound goes to OpenAI (your own key), once per track: the answer is kept in the cache. It is written in the
song's own order, so a live show starts with the part there is while the rest still comes in (`load`, `carried_on`).
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

from amadeus import aikey, paths, system
from amadeus.audio import astra

# bump when `align` or a writer (scored.py, hard.py) changes: shows written from a reading are written again
VERSION = 4
EFFORT = "medium"
TIMEOUT_S = 600.0
PART_MIN_S = 45.0  # less of a song than this isn't played yet: our own show, written for all of it, is better
PART_OLD_S = 120.0  # part of a reading not added to for this long: nobody is writing it any more
REST_S = 4.0  # after what there is of it, our own sections start this much later, or more
VOICES = tuple(f"V{i}" for i in range(1, 9))
THEMES = tuple(f"T{i}" for i in range(1, 7))
COLOURS = {
    "sea": "teal, cold white beams",
    "night": "deep blue, warm white beams",
    "moon": "pale silver blue, white beams",
    "forest": "green, pale green beams",
    "dusk": "violet, amber beams",
    "rose": "pink red, soft pink beams",
    "blood": "dark red, red beams",
    "ember": "deep red, gold beams",
    "dawn": "amber, warm white beams",
    "gold": "gold all over",
}
BEAMS = {
    "open": "plain clean shafts",
    "waves": "soft curved pattern in the beam",
    "stars": "many fine points of light",
    "rings": "rings, tunnels of light",
}
POSES = {
    "gathered": "narrow, close together, just over the crowd",
    "open": "a gentle fan over the crowd",
    "wide": "spread as wide as the room",
    "crossed": "the two sides cross in the middle",
    "raised": "high, a cathedral roof of beams",
    "low": "low and still, an empty stage",
}
PHRASE_LIGHT = {
    "hold": "stays at the level of its energy",
    "grow": "grows from the first note to the last",
    "sink": "falls away to the end",
    "solo": "only the leading voice's lights, the rest nearly dark",
    "answer": "the first leading voice's lights, then the second's",
    "all": "everybody joins",
}
PHRASE_HEADS = {
    "stay": "where the part or its theme put them",
    "spread": "open out",
    "gather": "close in",
    "rise": "lift off",
    "sink": "come down",
    "swing": "swing wide and slow",
}
ROLES = ("opening", "theme", "development", "build", "climax", "release", "stillness", "transition", "ending")

_N, _S = {"type": "number"}, {"type": "string"}


def _enum(*v) -> dict:
    return {"type": "string", "enum": list(v)}


def _list(item: dict) -> dict:
    return {"type": "array", "items": item}


_O, _V = astra._obj, _list(_enum(*VOICES))
# In the order it is used: first what a show needs to begin, then the song part by part with all that happens in each.
# So the start of a song is there while the rest is still being written (`ask`).
SCHEMA = _O(
    story=_S,
    held_back=_S,
    voices=_list(_O(id=_enum(*VOICES), instrument=_S, register=_enum("low", "middle", "high"))),
    themes=_list(_O(id=_enum(*THEMES), heard=_S, pose=_enum(*POSES))),
    movements=_list(
        _O(
            start_s=_N,
            role=_enum(*ROLES),
            heard=_S,
            tension=_N,
            density=_N,
            leads=_V,
            colour=_enum(*COLOURS),
            beams=_enum(*BEAMS),
            pose=_enum(*POSES),
            motion=_N,
            returns=_list(_O(id=_enum(*THEMES), start_s=_N, end_s=_N, voices=_V)),
            phrases=_list(
                _O(
                    start_s=_N,
                    heard=_S,
                    leads=_V,
                    energy=_N,
                    light=_enum(*PHRASE_LIGHT),
                    heads=_enum(*PHRASE_HEADS),
                )
            ),
            swells=_list(
                _O(
                    start_s=_N,
                    peak_s=_N,
                    end_s=_N,
                    strength=_N,
                    curve=_enum("even", "late", "early", "waves"),
                    after=_enum("hit", "fades", "cut_to_silence", "stays_up"),
                    voices=_V,
                )
            ),
            rhythms=_list(_O(start_s=_N, end_s=_N, voices=_V, bpm_start=_N, bpm_end=_N, drive=_N)),
            moments=_list(
                _O(
                    t_s=_N,
                    kind=_enum("hit", "entry", "silence", "breath", "last_note"),
                    strength=_N,
                    ring_s=_N,
                    voices=_V,
                )
            ),
        )
    ),
)

PROMPT = """You are the score reader and lighting designer of a show written for this one recording, cue by cue, \
before it is played. Software already measured every onset and the \
loudness; what it can't tell is what the music means: which line is the theme, where a swell is heading, what is the \
real climax, where the music holds its breath. That is your part. Judge only what you hear: if you recognise the \
piece, don't answer from memory.

The show is calm and wide: moving heads and washes that breathe with the music. Each voice gets lights of its own, a \
swell makes the lights of its voices grow, a theme that returns brings its picture back, a hit strikes.

Times are seconds from the start of the recording, with decimals (83.4, never "1:23"), before its end, and in \
order. Name at most 3 voices at a time. \
Every strength, tension, density, motion and drive is 0 to 10 against THIS piece: 10 is used once or twice.

story: the emotional arc, in at most 40 words. held_back: what the audience doesn't get to see until the climax.
voices: the instruments or groups that carry something, at most 8. register: where it sounds.
themes: every melody or motif that comes back. pose: where the \
heads point whenever it plays, so the audience knows it again:
{poses}
movements: the large form, the first at 0, each lasting until the next. Only where the story really turns, not one \
for every phrase, never by counting bars: a part can last 10 seconds or 70. Mark one climax (two only when the piece \
truly has two): the moment everything leads to, not simply the loudest. density: how many layers play. leads: the \
voices you listen to, the first one first. motion: how much the heads move, 0 still.
- colour: one per movement, for the feeling. Few colours, and one that comes back when its music does; keep one for \
the climax alone. Neighbours may share a colour: the lights dim out for a moment to change it.
{colours}
- beams: open for the big moments and wherever nothing asks for a pattern.
{beams}
- pose: when no theme plays. heard: in at most 6 words.
Then, in each movement, everything that starts in it, in the five lists below. Finish a movement before you go on to \
the next; the last ones deserve as much care as the first.
returns: each time a theme plays (id), and by whom.
phrases: the fine cut, inside the movements: every musical sentence, every answer, every change of who speaks or \
how. The first where the movement starts, each lasting until the next. Follow the melody's own breaths, not a \
grid: one may last 2 \
seconds, the next 9. Expect several in every movement, many in a busy one; a held chord is one phrase, however long. \
heard: in at most 6 words, what is new here compared with the phrase before; if you can't say it, there is no cut. \
leads: who speaks, the first one first.
- light, what the lights do during it:
{light}
- heads, how the beams move into it:
{heads}
swells: every clear crescendo, also one inside the music that doesn't make the whole louder (strings growing while \
the bass sinks). Up to 60 in the whole piece: the ones a listener leans into, 1.5 seconds or longer, never one \
inside \
another. start_s where it begins to grow, peak_s at its very top, end_s where it has sunk back or the next thing takes \
over. curve: even, late (most of the growth just before the top), early, or waves. after: what the top does.
rhythms: every stretch where a repeating figure or beat really drives the music (an ostinato, a drum pattern): \
drive 3 or more, one row for as long as it goes on; one that goes on in the next movement gets a row there too. bpm: \
the pulse a listener would tap, at its start and at its end: they differ only when the tempo itself moves; 0 for a \
tremolo or anything without a pulse.
moments: single points a designer must not miss: hit (the ensemble strikes together), entry (a voice or theme \
arrives), silence (the music stops), breath (a held rest before something), last_note. At most 40 in the \
whole piece, the ones that matter: keep some for its end. t_s is the very start of the sound (for a silence: \
where it falls silent). ring_s: how long it \
rings or lasts."""


def _rows(d: dict) -> str:
    return "\n".join(f"  - {k}: {v}" for k, v in d.items())


# the fields as they are asked for: a name is paid for in every row
NAMES = {"start_s": "at", "end_s": "to", "peak_s": "top", "t_s": "at", "ring_s": "ring", "bpm_start": "bpm0",
         "bpm_end": "bpm1"}  # fmt: skip
SENT_AT = {"moments": "t_s", "shots": "t_s"}  # (every other "at" is a start_s)


def prompt(kind: str) -> str:
    """What is asked, the same for every song."""
    if kind == "calm":
        text = PROMPT.format(poses=_rows(POSES), colours=_rows(COLOURS), beams=_rows(BEAMS),
                             light=_rows(PHRASE_LIGHT), heads=_rows(PHRASE_HEADS))  # fmt: skip
    else:
        text = CLUB_PROMPT.format(heads=_rows(HEAD_PLAYS), washes=_rows(WASH_PLAYS), strobes=_rows(STROBE_PLAYS),
                                  moves=_rows(MOVES), shots=_rows(SHOTS))  # fmt: skip
    for name, sent in NAMES.items():
        text = re.sub(rf"\b{name}\b", f'"{sent}"', text)
    return text


def contract(kind: str) -> dict:
    return astra.renamed(SCHEMA if kind == "calm" else CLUB_SCHEMA, NAMES)


INSIDE = {"movements": ("returns", "phrases", "swells", "rhythms", "moments"), "blocks": ("shots",)}


def flat(answer: dict) -> dict:
    """What a part of the song holds, as lists of the whole song (a theme's returns: with the theme)."""
    out = dict(answer)
    for parts, lists in INSIDE.items():
        if not any(k in p for p in answer.get(parts, []) for k in lists):
            continue
        out[parts] = [{k: v for k, v in p.items() if k not in lists} for p in answer[parts]]
        for name in lists:
            out[name] = [x for p in answer[parts] for x in p.get(name, [])]
    if "returns" in out:
        plays = out.pop("returns")
        out["themes"] = [
            {**th, "returns": [{k: v for k, v in x.items() if k != "id"} for x in plays if x["id"] == th["id"]]}
            for th in out["themes"]
        ]
    return out


def received(answer: dict) -> dict:
    """An answer with our own field names again."""
    answer = flat(answer)
    back = {sent: name for name, sent in NAMES.items() if name != "t_s"}
    return {k: astra.renamed(v, back | ({"at": SENT_AT[k]} if k in SENT_AT else {})) for k, v in answer.items()}


# ------------------------------------------------------------------ music with a beat

CLUB_COLOURS = {
    "white": (1.0, 1.0, 1.0), "ice": (0.55, 0.85, 1.0), "cyan": (0.0, 0.9, 1.0), "blue": (0.0, 0.1, 1.0),
    "uv": (0.4, 0.0, 1.0), "magenta": (1.0, 0.0, 0.7), "red": (1.0, 0.0, 0.0), "orange": (1.0, 0.35, 0.0),
    "gold": (1.0, 0.65, 0.1), "acid": (0.35, 1.0, 0.0), "green": (0.0, 1.0, 0.15),
}  # fmt: skip
HEAD_PLAYS = {
    "dark": "off: the others have the stage",
    "glow": "all lit softly, held",
    "solo": "one pair lit, the rest dark",
    "beams": "all lit full, held: the movement is the show",
    "bar": "one hit on the first beat of every bar, ringing",
    "kicks": "all of them on every kick",
    "offbeats": "all of them between the kicks",
    "answer": "the inner and the outer heads answer each other, beat by beat",
    "alternate": "odd against even on the eighths",
    "chase": "a pair at a time, on the beat",
    "run": "a pair at a time in sixteenths",
    "hook": "every note of the hook, its pitch says which pair",
    "strobe": "strobing half of every bar, hitting the kicks in the other half",
    "ladder": "a build's strobe: quarters, eighths, sixteenths, thirty-seconds towards the end",
}
WASH_PLAYS = {
    "dark": "off", "glow": "a colour held", "pump": "breathing against the kick", "kicks": "on every kick",
    "offbeats": "between the kicks", "snare": "on the snare or clap", "hook": "on every note of the hook",
    "strobe": "colour strobe, half of every bar", "ladder": "the build's strobe, with the heads",
}  # fmt: skip
STROBE_PLAYS = {
    "off": "none", "bar": "a burst on the first beat of every bar", "snare": "a flash on every snare or clap",
    "hook": "a flash on every note of the hook", "phrase": "a bar of strobe at the end of every four",
    "ladder": "the build's strobe",
}  # fmt: skip
MOVES = {
    "still": "held in one picture", "sweep": "slow, wide and together", "wave": "rolling from the middle out",
    "circle": "circling, mirrored", "rise": "from the floor up to the ceiling over the whole block",
    "sink": "from high down to the floor", "snap": "a new picture on every bar", "cross": "crossed and wide by turns, "
    "every second beat", "split": "odd up, even down, changing places every bar",
}  # fmt: skip
SHOTS = {
    "blackout": "everything off", "white_hit": "the whole rig hits white", "burst": "the whole rig strobes white",
    "solo": "one pair alone in the dark",
}  # fmt: skip
CLUB_ROLES = ("intro", "groove", "break", "build", "drop", "outro")
CLUB_SCHEMA = _O(
    story=_S,
    held_back=_S,
    hook=_O(heard=_S, plays=_enum("lead", "bass", "vocal", "kick", "none")),
    blocks=_list(
        _O(
            start_s=_N,
            role=_enum(*CLUB_ROLES),
            heard=_S,
            colour=_enum(*CLUB_COLOURS),
            accent=_enum(*CLUB_COLOURS),
            heads=_enum(*HEAD_PLAYS),
            washes=_enum(*WASH_PLAYS),
            strobes=_enum(*STROBE_PLAYS),
            move=_enum(*MOVES),
            shots=_list(_O(t_s=_N, do=_enum(*SHOTS), beats=_N)),
        )
    ),
)

CLUB_PROMPT = """You are the lighting designer of a festival main stage, writing the timecode show of this one \
track: every cue placed ahead of time, the kind of show people film. Judge \
only what you hear: if you recognise the track, don't answer from memory.

It must be extreme and it must be musical. Extreme is contrast: a blackout before the hit, one pair of beams \
before the whole rig, stillness before the strobe. If everything flashes all the time, nothing hits. The second \
drop must beat the first one: keep something for it.

Software counts the beat and places every cue exactly on the beat, the kick, the snare or the notes it \
measured. Give times in seconds from the start of the recording, with decimals (83.4, never "1:23"), before \
its end.

story: the show's idea, in at most 30 words. held_back: what the audience doesn't get before the last drop.
hook: the riff people know this track by, and which part plays it ("none": there isn't one).
blocks: the show as cue lists, in order, the first at 0, each until the next. start_s is a downbeat. Cut finely, as \
a programmer does who has weeks for this one track: 1, 2 or 4 bars, wherever the music gives a reason: a fill, a \
changed riff, an answer, a sound that comes in or drops out. Not a grid: 4 bars, then 2, then a single bar before the \
turn. 8 bars only where truly nothing changes. The same music may get its block back, changed. heard: in at most 6 \
words, what is new here compared with the block before; if you can't say it, there is no cut.
- colour: the washes; accent: the heads. Few colours at a time: a drop can be two colours only, over many \
blocks, and a hard change where the music turns. White is the strongest one: save it.
- heads:
{heads}
(In a drop, a riff of steps and stutters is measured and played note for note by software, whatever you choose: \
your choice says who plays the notes.)
- washes:
{washes}
- strobes, the strobe lights:
{strobes}
- move, how the heads move:
{moves}
- shots: single cues over this block, up to 80 in the whole song: wherever the music \
stops, slams, stutters or leaves a gap. t_s is \
where it starts, beats how long it lasts (0.5 to 4). A blackout right before a drop is the oldest trick there \
is, and it works:
{shots}"""


# ------------------------------------------------------------------ choosing, asking, keeping

only: str | None = None  # "astra" / "amadeus": who writes, whatever the setting says (`amadeus timecode --by`)


def chosen() -> bool:
    """Does Astra write the shows it can? (Read again for every show.)"""
    if only is not None:
        return only == "astra"
    from amadeus.show.sources import settings

    return bool(settings("astra").get("shows"))


def kind_of(a) -> str:
    """Which contract this track answers: "calm" without a beat to play, else "club"."""
    from amadeus.engine.timecode import is_calm

    return "calm" if is_calm(a) else "club"


def get(a, tell=None) -> dict:
    """The reading of an analysed track: the kept one, else asked now, in a process of its own (minutes). While it
    comes in, `load` gives as much as there is; `tell(until)` hears how far into the song that says enough."""
    return in_process(Path(a.path), kind_of(a), float(a.bpm), tell)


def missing(a) -> bool:
    """Would Astra write this track's show, had it been asked?"""
    return bool(a.path) and chosen() and kept(a.path, kind_of(a)) is None


def cache_file(path: Path, kind: str) -> Path:
    asked = json.dumps([astra.MODEL, EFFORT, prompt(kind), contract(kind)], sort_keys=True)
    key = f"{astra.sound_key(path)}|{asked}"
    return astra.CACHE / f"reading-{hashlib.sha1(key.encode()).hexdigest()}.json"


def part_file(path: Path, kind: str) -> Path:
    return cache_file(path, kind).with_suffix(".sofar")


def kept(path: str | Path | None, kind: str) -> dict | None:
    """The whole reading, when there is one."""
    try:
        return json.loads(cache_file(Path(path), kind).read_text(encoding="utf-8")) if path else None
    except (OSError, ValueError):
        return None


def load(path: str | Path | None, kind: str) -> dict | None:
    """The reading; while it still comes in, what there is of it, with `until`: how far into the song it says enough."""
    if (whole := kept(path, kind)) or not path:
        return whole
    try:
        file = part_file(Path(path), kind)
        if time.time() - file.stat().st_mtime > PART_OLD_S:  # (left behind by a show that was stopped)
            return None
        part = json.loads(file.read_text(encoding="utf-8"))
        return part if part["until"] >= PART_MIN_S else None
    except (OSError, ValueError):
        return None


def _write(file: Path, r: dict):
    file.parent.mkdir(parents=True, exist_ok=True)
    new = file.with_suffix(f".{os.getpid()}.part")
    new.write_text(json.dumps(r, indent=1, ensure_ascii=False), encoding="utf-8")
    system.replace(new, file)  # (a show may be reading it: Windows refuses at first)


def so_far(answer: dict) -> dict | None:
    """An answer still being written as a reading with `until`; None: it says nothing about the song's parts yet."""
    r = received(answer)
    if len(r.get("blocks", [])) > 1:
        return {**r, "until": float(r["blocks"][-1]["start_s"])}
    if r.get("movements"):
        last = [r["movements"][-1], *r.get("phrases", [])]
        return {**r, "until": max(float(x["start_s"]) for x in last)}
    return None


# after the part there is, when the rest is late: our own sections, in the way the score lit one like it
CLUB_ROLE = {"intro": "intro", "buildup": "build", "drop": "drop", "breakdown": "break", "outro": "outro"}
CALM_ROLE = {"intro": "opening", "buildup": "build", "breakdown": "release", "outro": "ending"}
PLAIN = {  # heads, washes, strobes, move
    "intro": ("glow", "glow", "off", "sweep"), "groove": ("chase", "pump", "off", "wave"),
    "break": ("beams", "glow", "off", "circle"), "build": ("ladder", "snare", "off", "rise"),
    "drop": ("kicks", "kicks", "off", "snap"), "outro": ("glow", "glow", "off", "sink"),
}  # fmt: skip


def carried_on(r: dict, sections: list[tuple]) -> dict:
    """A reading that isn't whole yet, with our own `sections` (start, end, name) after what there is of it."""
    if "until" not in r:
        return r
    club = "blocks" in r
    parts = list(r["blocks" if club else "movements"])
    for start, _, name in sections:
        if start <= r["until"] + REST_S:
            continue
        role = CLUB_ROLE.get(name, "groove") if club else CALM_ROLE.get(name, "development")
        like = next((p for p in reversed(parts) if p["role"] == role), None)
        if like is None:
            plain = dict(zip(("heads", "washes", "strobes", "move"), PLAIN[role])) if club else {}
            like = {**parts[-1], **plain}
        parts.append({**like, "start_s": float(start), "role": role, "heard": ""})
    return {**r, "blocks" if club else "movements": parts}


def ask(path: Path, kind: str, bpm: float = 0.0, client=None) -> dict:
    """The track's reading: the kept one, else asked now and kept. Raises when there is no answer. As it comes in,
    what there is of it is in `part_file`."""
    if whole := kept(path, kind):
        return whole
    file, part = cache_file(path, kind), part_file(path, kind)

    def tell(answer: dict):
        if r := so_far(answer):
            with contextlib.suppress(OSError):  # (only a part: the answer itself, paid for, goes on)
                _write(part, r)

    song = f"Software counts {bpm:.1f} BPM." if bpm > 0 and kind != "calm" else ""
    out = received(astra.ask_whole(path, prompt(kind), song, contract(kind), EFFORT, TIMEOUT_S, client, tell))
    if not out["movements" if kind == "calm" else "blocks"]:
        raise ValueError("GPT-6.3 Astra named no part of the song.")
    _write(file, out)
    return out


def in_process(path: Path, kind: str, bpm: float = 0.0, tell=None) -> dict:
    """`ask`, in a process of its own: a live show's light loop never waits for the encoding and the upload."""
    if whole := kept(path, kind):
        return whole
    if aikey.missing():
        raise ValueError(astra.NO_KEY)
    part, seen, ends = part_file(path, kind), None, time.monotonic() + 2 * TIMEOUT_S + 60
    with contextlib.suppress(OSError):
        part.unlink(missing_ok=True)
    r = subprocess.Popen(
        [sys.executable, "-m", "amadeus.timecode.reading", str(path), kind, str(bpm)],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        cwd=paths.ROOT,
        env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        **system.background_flags(),
    )
    out = b""
    try:
        while True:
            try:
                out, _ = r.communicate(timeout=0.5)
                break
            except subprocess.TimeoutExpired:
                if time.monotonic() > ends:
                    raise
            changed = part.stat().st_mtime_ns if part.exists() else None
            if tell and changed != seen and (r_ := load(path, kind)) and "until" in r_:
                seen = changed
                tell(r_["until"])
    finally:
        if r.poll() is None:
            r.kill()
            r.wait()
        with contextlib.suppress(OSError):  # (being read, on Windows: too old to play soon)
            part.unlink(missing_ok=True)
    if found := kept(path, kind):
        return found
    said = out.decode("utf-8", errors="replace").strip().splitlines()
    raise ValueError(said[-1] if said else "no answer")


# ------------------------------------------------------------------ on our own measurements

HIT_NEAR_S = 1.2  # a hit is looked for this far from where it was heard…
HIT_MIN = 0.35  # …among the measured hits at least this strong
PHRASE_MIN_S = 1.0  # a phrase is at least this long
START_NEAR_S = 0.8  # a movement or theme starts on an attack this near, else where it was heard
PEAK_WINDOW = (-0.7, 2.5)  # a swell's top is heard early: the measured top in this window…
PEAK_DB = 1.0  # …when it is this much louder than where it was heard
QUIET_DB = 14.0  # a silence is this far under the music just before it
PULSE_S = (0.42, 1.1)  # the lights pulse no quicker than this, and look for a beat no slower
NOVELTY_HZ = 100


def _db(a) -> np.ndarray:
    return np.asarray(a.rms_db, float)


def _attacks(a) -> tuple[np.ndarray, np.ndarray]:
    """Every measured attack and how strong it is: the mix's hits, the drums and accents."""
    t, w = [np.zeros(0)], [np.zeros(0)]
    if a.hits is not None and len(a.hits):
        t.append(np.asarray(a.hits.t, float))
        w.append(np.asarray(a.hits.strength, float))
    for name in ("kick", "snare", "accent"):
        if name in a.onsets:
            t.append(np.asarray(a.onsets[name][0], float))
            w.append(0.6 * np.clip(np.asarray(a.onsets[name][1], float), 0, 1))
    t, w = np.concatenate(t), np.concatenate(w)
    order = np.argsort(t)
    return t[order], w[order]


def nearest(t: float, at: np.ndarray, w: np.ndarray, within: float) -> int | None:
    """The attack beside `t`: the strong and the near one wins."""
    k = np.flatnonzero(np.abs(at - t) <= within)
    if not len(k):
        return None
    return int(k[np.argmax(w[k] * (1 - 0.8 * np.abs(at[k] - t) / within))])


def pulse(a, start: float, end: float, bpm0: float, bpm1: float) -> list[float]:
    """The beat of a stretch, on the onsets themselves: from a tempo to another, the times that best fit both the
    attacks and the steady spacing (Ellis' beat tracker, with a period that may move)."""
    if bpm0 <= 0 or bpm1 <= 0 or end - start < 3 * PULSE_S[0]:
        return []
    at, w = _attacks(a)
    n = int((end - start) * NOVELTY_HZ)
    nov = np.zeros(n)
    for t, s in zip(at, w):
        k = int((t - start) * NOVELTY_HZ)
        if 0 <= k < n:
            nov[k] = max(nov[k], s)
    kernel = np.exp(-0.5 * (np.arange(-6, 7) / 2.5) ** 2)
    nov = np.convolve(nov, kernel, "same")
    if nov.max() <= 0:
        return []
    nov /= nov.max()
    p0, p1 = 60 / bpm0, 60 / bpm1
    while min(p0, p1) < PULSE_S[0]:
        p0, p1 = 2 * p0, 2 * p1
    while min(p0, p1) / 2 >= PULSE_S[0] and max(p0, p1) > PULSE_S[1]:
        p0, p1 = p0 / 2, p1 / 2
    period = np.linspace(p0, p1, n) * NOVELTY_HZ
    best, back = nov.copy(), np.full(n, -1)
    for i in range(n):
        lo, hi = i - int(1.4 * period[i]), i - int(0.7 * period[i])
        if hi < 0:
            continue
        j = np.arange(max(lo, 0), hi + 1)
        s = best[j] - 6.0 * np.log((i - j) / period[i]) ** 2
        k = int(np.argmax(s))
        if s[k] > 0:
            best[i], back[i] = nov[i] + s[k], j[k]
    last = max(n - int(1.2 * period[-1]), 0)
    i = last + int(np.argmax(best[last:]))
    out = []
    while i >= 0:
        out.append(round(start + i / NOVELTY_HZ, 3))
        i = int(back[i])
    return out[::-1]


def align(r: dict, a) -> dict:
    """The reading on our measurements, cleaned up: in order, inside the track, every time where the sound is.
    Strengths, tensions and the like become 0..1."""
    end = float(a.duration)
    at, w = _attacks(a)
    db, fps = _db(a), float(a.fps)
    soft = np.convolve(db, np.ones(max(int(0.4 * fps), 1)) / max(int(0.4 * fps), 1), "same")
    level = lambda t: float(soft[int(np.clip(t * fps, 0, len(soft) - 1))])  # noqa: E731
    share = lambda x: float(np.clip(x / 10, 0, 1))  # noqa: E731
    known = {v["id"] for v in r["voices"]}
    voices = lambda vs: [v for v in dict.fromkeys(vs) if v in known]  # noqa: E731

    def begin(t):
        k = nearest(t, at, w, START_NEAR_S)
        return float(at[k]) if k is not None else t

    out = {k: r[k] for k in ("story", "held_back")}
    out["voices"] = [dict(v) for v in {v["id"]: v for v in r["voices"]}.values()]
    movements: list[dict] = []
    for m in sorted(r["movements"], key=lambda m: m["start_s"]):
        t = begin(float(m["start_s"])) if movements else 0.0
        if t >= end - 1:
            continue
        if movements and t - movements[-1]["t"] < 2.0:  # (a breath gives way to what comes after it)
            movements.pop()
            t = t if movements else 0.0
        movements.append(
            {**{k: m[k] for k in ("role", "heard", "colour", "beams", "pose")}, "t": round(t, 3),
             **{k: share(m[k]) for k in ("tension", "density", "motion")}, "leads": voices(m["leads"])}
        )  # fmt: skip
    for m, nxt in zip(movements, [*movements[1:], {"t": end}]):
        m["end"] = nxt["t"]
    out["movements"] = movements
    out["phrases"] = _phrases(r, movements, begin, share, voices, end)
    themes = []
    for th in r["themes"]:
        plays = []
        for p in sorted(th["returns"], key=lambda p: p["start_s"]):
            t0 = begin(float(p["start_s"]))
            t1 = min(float(p["end_s"]), end)
            if t1 - t0 >= 1.0:
                plays.append({"t": round(t0, 3), "end": round(t1, 3), "voices": voices(p["voices"])})
        if plays:
            themes.append({"id": th["id"], "heard": th["heard"], "pose": th["pose"], "plays": plays})
    out["themes"] = themes

    # the moments
    strikes, silences, last = [], [], None
    hits = at[w >= HIT_MIN], w[w >= HIT_MIN]
    for m in sorted(r["moments"], key=lambda m: m["t_s"]):
        t, s, ring = float(m["t_s"]), share(m["strength"]), float(np.clip(m["ring_s"], 0.2, 12.0))
        if not 0 <= t < end:
            continue
        if m["kind"] in ("hit", "last_note"):
            k = nearest(t, *hits, HIT_NEAR_S)
            if m["kind"] == "last_note":
                last = {"t": float(hits[0][k]) if k is not None else t, "ring": ring}
            if k is not None and not any(abs(x["t"] - hits[0][k]) < 0.15 for x in strikes):
                strikes.append({"t": round(float(hits[0][k]), 3), "strength": s, "ring": ring,
                                "voices": voices(m["voices"])})  # fmt: skip
        elif m["kind"] in ("silence", "breath"):
            silences.append(_silence(db, fps, t, ring, m["kind"], end))
    strikes.sort(key=lambda x: x["t"])
    out["strikes"], out["silences"] = strikes, sorted((s for s in silences if s), key=lambda s: s["t"])
    out["last"] = last

    # the swells
    swells = []
    for s in sorted(r["swells"], key=lambda s: s["start_s"]):
        t0, top, t1 = float(s["start_s"]), float(s["peak_s"]), float(s["end_s"])
        if not (0 <= t0 < top <= end) or top - t0 < 0.8:
            continue
        if s["after"] == "hit":
            k = nearest(top, *hits, PEAK_WINDOW[1])
            top = float(hits[0][k]) if k is not None and hits[0][k] > t0 + 0.5 else top
        else:
            span = np.arange(max(top + PEAK_WINDOW[0], t0 + 0.5), min(top + PEAK_WINDOW[1], end), 0.05)
            if len(span):
                lv = np.array([level(x) for x in span])
                if lv.max() - level(top) >= PEAK_DB:
                    top = float(span[int(np.argmax(lv))])
        swells.append(
            {"t": round(t0, 3), "peak": round(top, 3), "end": round(min(max(t1, top + 0.3), end), 3),
             "strength": share(s["strength"]), "curve": s["curve"], "after": s["after"], "voices": voices(s["voices"])}
        )  # fmt: skip
    out["swells"] = swells
    out["rhythms"] = [
        {"t": float(q["start_s"]), "end": min(float(q["end_s"]), end), "drive": share(q["drive"]),
         "voices": voices(q["voices"]),
         "beats": pulse(a, float(q["start_s"]), min(float(q["end_s"]), end), q["bpm_start"], q["bpm_end"])}
        for q in sorted(r["rhythms"], key=lambda q: q["start_s"])
    ]  # fmt: skip
    return out


def _phrases(r: dict, movements: list[dict], begin, share, voices, end: float) -> list[dict]:
    """The fine cut: every phrase inside its movement (a movement always starts one). None read: the movements."""
    out: list[dict] = []
    for p in sorted(r.get("phrases", []), key=lambda p: p["start_s"]):
        t = begin(float(p["start_s"])) if out else 0.0
        near = next((m["t"] for m in movements if abs(m["t"] - t) < PHRASE_MIN_S), None)
        t = near if near is not None else t
        if t >= end - 0.5 or (out and t - out[-1]["t"] < PHRASE_MIN_S):
            continue
        out.append({"t": round(t, 3), "heard": p["heard"], "leads": voices(p["leads"]), "energy": share(p["energy"]),
                    "light": p["light"], "heads": p["heads"]})  # fmt: skip
    for m in movements:
        if not any(abs(p["t"] - m["t"]) < 0.01 for p in out):
            out.append({"t": m["t"], "heard": m["heard"], "leads": m["leads"], "energy": m["tension"],
                        "light": "hold", "heads": "stay"})  # fmt: skip
    out.sort(key=lambda p: p["t"])
    for p, nxt in zip(out, [*out[1:], {"t": end}]):
        p["end"] = nxt["t"]
        p["of"] = max(k for k, m in enumerate(movements) if m["t"] <= p["t"] + 0.01) if movements else 0
    return out


def shown(r: dict) -> list[dict]:
    """The phrases of a show written from a reading, as the apps list them beside our own (feed.py): the fields every
    decision has, and in `rows` what plays, in the reading's own words."""
    out: list[dict] = []
    if "blocks" in r:
        for k, b in enumerate(r["blocks"]):
            rows = [("Washes", b["washes"]), ("Heads", b["heads"]), ("Strobes", b["strobes"]), ("Movement", b["move"])]
            shots = [s["do"].replace("_", " ") for s in r["shots"] if b["t"] - 0.01 <= s["t"] < b["end"] - 0.01]
            rows += [("Single cues", ", ".join(shots))] if shots else []
            if any(x < b["end"] - 0.1 and y > b["t"] + 0.1 for x, y in r.get("riff", [])):
                rows.append(("Riff", "note for note"))
            hard = 3 if b["role"] == "drop" else 2 if b["role"] in ("build", "groove") else 1
            colours = [CLUB_COLOURS[b["colour"]], CLUB_COLOURS[b["accent"]]]
            out.append(_shown(k, b, b["role"], b["heard"], hard, colours, [b["colour"], b["accent"]], rows))
        return _marked(out)
    from amadeus.timecode.scored import COLOURS as LIT

    names = {v["id"]: v["instrument"] for v in r["voices"]}
    for k, p in enumerate(r["phrases"]):
        m = r["movements"][p["of"]]
        rows = [("Leads", ", ".join(names[v] for v in p["leads"] or m["leads"])), ("Light", p["light"]),
                ("Heads", p["heads"]), ("Place", m["pose"]), ("Beam", m["beams"]), ("Part", m["heard"])]  # fmt: skip
        hard = int(round(3 * p["energy"]))
        out.append(_shown(k, p, m["role"], p["heard"], hard, LIT[m["colour"]], [m["colour"]], rows))
    return _marked(out)


def _marked(phrases: list[dict]) -> list[dict]:
    """Where a drop (or the climax) starts, as the timelines mark it."""
    for was, p in zip([{"section": ""}, *phrases], phrases):
        p["drop_score"] = 1.0 if p["section"] == "drop" and was["section"] != "drop" else 0.0
    return phrases


SECTIONS = {  # a reading's roles in the words (and colours) of our own sections
    "opening": "intro", "theme": "groove", "development": "groove", "build": "buildup", "climax": "drop",
    "release": "breakdown", "stillness": "breakdown", "transition": "bridge", "ending": "outro", "break": "breakdown",
}  # fmt: skip


def _shown(k: int, p: dict, role: str, heard: str, hard: int, colours, names, rows) -> dict:
    return {"phrase": k, "start": p["t"], "end": p["end"], "section": SECTIONS.get(role, role), "role": role,
            "intensity": hard, "drop_score": 0.0, "source": "astra", "heard": heard,
            "palette": " / ".join(dict.fromkeys(names)),
            "colours": [list(c) for c in colours],
            "rows": [[a, b.replace("_", " ")] for a, b in rows if b]}  # fmt: skip


def _silence(db: np.ndarray, fps: float, t: float, ring: float, kind: str, end: float) -> dict | None:
    """Where the music really falls silent near `t` and comes back; not silent at all: a breath, as it was heard."""
    lo, hi = int(max(t - 1.5, 0) * fps), int(min(t + 2.0, end) * fps)
    before = db[max(lo - int(2 * fps), 0) : max(lo, 1)]
    if hi > lo and len(before):
        quiet = db[lo:hi] < float(np.percentile(before, 70)) - QUIET_DB
        run = int(0.25 * fps)
        for k in range(len(quiet) - run):
            if quiet[k : k + run].all():
                floor = float(np.percentile(before, 70)) - QUIET_DB
                back = np.flatnonzero(db[lo + k :] > floor + 3)
                stop = (lo + k + int(back[0])) / fps if len(back) else end
                return {"t": round((lo + k) / fps, 3), "end": round(min(stop, end), 3), "dark": True}
    return {"t": round(t, 3), "end": round(min(t + min(ring, 2.5), end), 3), "dark": False}


if __name__ == "__main__":
    print(ask(Path(sys.argv[1]), sys.argv[2], float(sys.argv[3]))["asked"])
