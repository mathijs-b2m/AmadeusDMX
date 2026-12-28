"""An experiment: GPT-6.3 Astra directs a whole song at once, after listening to it (`--director astra`).

The Decisions API director (llm.py) never hears the track: per phrase it reads a summary in words and the last four
looks. This one gets the recording itself and answers once, before the track plays:

- first an idea for the show: what it is about, how its colours travel, and what is held back until when;
- then a few **looks**, whole ones, that come back when the music comes back;
- then the song cut into its own blocks, where the model hears it turn (not our phrases), with per block which look
  plays, what changes in it and how big it is (`energy`).

A cinematic track plays by its own program, hit by hit: for that it only gives the phrases, their section, colours
and energy.

Who decides what: the model says what something is and what to do with it, and never when. Its times are up to about a
second off; the nearest hit we measured is right to 0.1 s. So a block's start is moved to the clearest attack beside
it (`snap`). Our own phrases aren't shown to it: it would only copy them.

The answer becomes ordinary `Decision`s, so the engine, the arc, the flash limits and every guard after the plan are
the same as for the other directors. The variety and hysteresis rules of llm.py aren't applied: they repair answers
made one phrase at a time, and would undo a look that comes back on purpose.

**What it costs** is the length of its answer (output is five times as dear as input): every word asked for is one the
lights or the apps use. What is asked is the same for every song on a rig and comes first, so OpenAI's cache has it
(astra.ask_whole); a song is asked about again only when that changes (`cache_file`).
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import random
from dataclasses import replace
from pathlib import Path

import numpy as np

from amadeus import aikey, paths, system
from amadeus.audio import astra
from amadeus.audio.model import Analysis
from amadeus.audio.phrases import drop_score
from amadeus.director.cinematic import CinematicDirector
from amadeus.director.decision import (
    FOG_NAMES,
    GROUP_NAMES,
    LASER_NAMES,
    LAYER_NAMES,
    SCREEN_NAMES,
    Decision,
)
from amadeus.director.prompt import questions_for
from amadeus.director.rules import RuleDirector
from amadeus.director.vocabulary import PALETTES
from amadeus.rig.groups import signature

NAME = "astra"
SOURCE = "astra-director"  # its decisions' source ("astra" alone: a phrase of the timecode show it wrote)
PLAN_VERSION = 5  # bump when the plan made of an answer changes: made again from the saved answer, not asked again
VERSION = 3  # bump when the prompt or the contract changes: older answers are asked again
EFFORT = "medium"
TIMEOUT_S = 600.0  # (one that is cut off is paid for all the same)
CACHE = paths.CACHE / "astra"
MOST_HITS = 24
NEAR_S = 0.6  # a block starts on an attack this near to where the model heard it
REST_S = 4.0  # part of an answer: our own phrases go on this long after its last block starts, or later
BLACKOUT_S = 4.0  # everything off for longer than this isn't a held breath any more: a little light stays
MIN_BLOCK_S = 1.5  # (a held breath before a drop is a block)


# ------------------------------------------------------------------ what we measured


def strong_hits(a: Analysis) -> list[float]:
    """The strongest hits of the track, a second or more apart."""
    out: list[float] = []
    if a.hits is not None and len(a.hits):
        for i in np.argsort(-a.hits.strength, kind="stable"):
            t = float(a.hits.t[i])
            if all(abs(t - h) > 1.0 for h in out):
                out.append(t)
            if len(out) == MOST_HITS:
                break
    return sorted(out)


def with_hits(a: Analysis) -> Analysis:
    """The track with its hits (only the programs that play them have them), without changing `a`."""
    if a.hits is not None:
        return a
    from amadeus.audio import hits

    b = copy.copy(a)
    b.hits = hits.aligned(hits.load_or_detect(a.path), a.onsets)
    return b


# ------------------------------------------------------------------ its own blocks


def snap(starts: list[float], a: Analysis, strong: list[float]) -> list[float | None]:
    """The exact time of each start: the clearest attack beside it (a strong hit, a drum, a bar line counts for a
    little), else as given. Not simply our bar line: where our beat grid is wrong ("Time": 94.5 for 63 BPM) that
    would move a right cut away. None for one outside the track, and for one the next follows (nearly) at
    once: half a second of held breath gives way to the drop after it, never the drop to the breath."""
    t = [np.array(strong, float)]
    w = [np.ones(len(t[0]))]
    for name in ("kick", "snare", "accent"):
        if name in a.onsets:
            t.append(np.asarray(a.onsets[name][0], float))
            w.append(0.8 * np.clip(np.asarray(a.onsets[name][1], float), 0, 1))
    if len(a.downbeats):
        t.append(np.asarray(a.beats, float)[np.asarray(a.downbeats, int)])
        w.append(np.full(len(t[-1]), 0.3))
    t, w = np.concatenate(t), np.concatenate(w)
    out: list[float | None] = []
    last = None
    for s in map(float, starts):
        at = s
        near = np.flatnonzero(np.abs(t - s) <= NEAR_S)
        if last is None:
            at = float(a.phrases[0].start)  # (the plan starts where ours does)
        elif len(near):  # each attack with what lies within 60 ms of it, the closer to `s` the better
            size = [w[np.abs(t - t[k]) < 0.06].sum() * (1 - 0.7 * abs(t[k] - s) / NEAR_S) for k in near]
            at = float(t[near[int(np.argmax(size))]])
        if last is not None and at > a.phrases[-1].end - 1.0:
            out.append(None)
            continue
        if last is not None and at - last < MIN_BLOCK_S:
            k = next(k for k in range(len(out) - 1, -1, -1) if out[k] is not None)
            at = last if all(x is None for x in out[:k]) else max(at, last)  # (the first one starts the plan)
            out[k] = None
        out.append(at)
        last = at
    return out


def recut(a: Analysis, starts: list[float]) -> None:
    """The track's phrases cut at these times instead, each measured over its own stretch (`a` is the caller's own
    copy). Ours are kept as `a.own_phrases`, for the comparison."""
    old = a.phrases
    ends = [*starts[1:], old[-1].end]
    beats = np.asarray(a.beats, float)
    bars = beats[np.asarray(a.downbeats, int)] if len(a.downbeats) else beats[::4]
    frame = lambda t: int(np.clip(t * a.fps, 0, len(a.rms_db) - 1))  # noqa: E731

    def per_bar(x):
        return np.array([x[frame(s) : frame(e) + 1].mean() for s, e in zip(bars[:-1], bars[1:])])

    levels = {"loudness_pct": np.asarray(a.rms_db), "low_pct": np.asarray(a.bands_db["bass"])}
    ranks = {k: per_bar(x) for k, x in levels.items()}
    out = []
    for i, (s, e) in enumerate(zip(starts, ends)):
        like = max(old, key=lambda p: min(p.end, e) - max(p.start, s))
        inside = beats[(beats >= s) & (beats < e)]
        n = max(len(inside), 1)
        got = {k: float((ranks[k] < x[frame(s) : frame(e) + 1].mean()).mean() * 100) for k, x in levels.items()}
        kicks = a.onsets["kick"][0]
        hit = sum(bool(np.any(np.abs(kicks - b) < 0.08)) for b in inside) if len(kicks) else 0
        edge = min(2.0, (e - s) / 2)
        slope = a.rms_db[frame(e - edge) : frame(e)].mean() - a.rms_db[frame(s) : frame(s + edge) + 1].mean()
        out.append(
            replace(
                like,
                index=i,
                start=float(s),
                end=float(e),
                bars=max(1, round(len(inside) / 4)),
                loudness_pct=round(got["loudness_pct"], 1),
                low_pct=round(got["low_pct"], 1),
                loudness_slope_db=round(float(slope), 1),
                kick_ratio=round(hit / n, 2),
                hat_density=round(float(((a.onsets["hat"][0] >= s) & (a.onsets["hat"][0] < e)).sum()) / n, 2),
                snare_density=round(float(((a.onsets["snare"][0] >= s) & (a.onsets["snare"][0] < e)).sum()) / n, 2),
                pickup_beats=like.pickup_beats if abs(like.start - s) < 0.1 else 0,
                pickup_kind=like.pickup_kind if abs(like.start - s) < 0.1 else "",
                pickup_start=like.pickup_start if abs(like.start - s) < 0.1 else float(s),
                melody_change=like.melody_change and abs(like.start - s) < 0.1,
            )
        )
    for i, p in enumerate(out):
        p.drop_score = drop_score(p, out[i - 1] if i else None)
    a.own_phrases, a.phrases = old, out


# ------------------------------------------------------------------ the contract

PER_BLOCK = ("section", "dynamics", "intensity", *FOG_NAMES)  # said per block; the rest of a look is the look's
FILM = ("section", "palette")  # all a cinematic track's program takes, beside the phrases and their energy
LEANS = {"movement": 8, "formation": 3, "aim": 2, "beam_fx": 2}  # options a song is asked to lean to


def options_of(questions: list[dict]) -> dict[str, list[str]]:
    return {q["name"]: [c["value"] for c in q["choices"]] for q in questions if q["type"] == "choice"}


def contract(questions: list[dict], film: bool = False) -> dict:
    """The answer's form, in short field names: a name is paid for in every row."""
    obj, num, text = astra._obj, {"type": "number"}, {"type": "string"}
    options = {k: {"type": "string", "enum": v} for k, v in options_of(questions).items()}
    idea = obj(about=text, colours=text, held_back=text, biggest_at=num)
    if film:
        block = obj(at=num, heard=text, **{k: options[k] for k in FILM}, energy=num)
        return obj(idea=idea, blocks={"type": "array", "items": block})
    layers = {k: v for k, v in options.items() if k not in PER_BLOCK}
    one = {k: options[k] for k in PER_BLOCK if k in options}
    changes = {"type": "array", "items": text}
    return obj(
        idea=idea,
        looks={"type": "array", "items": obj(id=text, name=text, **layers)},
        blocks={"type": "array", "items": obj(at=num, heard=text, look=text, changes=changes, energy=num, **one)},
    )


def received(answer: dict) -> dict:
    """An answer in our own field names; a change "layer=value" taken apart."""
    out = {**answer, "looks": answer.get("looks", []), "blocks": []}
    for b in answer["blocks"]:
        said = [c.partition("=") for c in b.get("changes", [])]
        changes = [{"layer": k.strip(), "value": v.strip()} for k, _, v in said]
        out["blocks"].append({**{k: v for k, v in b.items() if k != "at"}, "start_s": b["at"], "changes": changes})
    return out


HEAD = """You are the lighting designer of a show with moving heads and LED PARs. The recording is one complete \
track. You hear all of it before the show, so design the whole song at once, the way a designer programs a song they \
know: with one idea, with looks that come back when the music comes back, and with something held back for the moment \
that needs it. A program plays your answer exactly.

WHO DOES WHAT. You decide where the song turns and what each part is and means. Software then moves each start you \
give to the exact attack beside it, so be musically right first and close in time. It doesn't understand music: a \
tempo it counts can be a half, double or two thirds of the real one. Trust your ears. If you recognise the track, \
judge what you hear, not what you remember.

Answer in as few words as asked: nobody reads more.

IDEA, first:
- about: what this show is about, in at most 20 words: what the listener feels change from the start to the end.
- colours: how the colours travel through the song, in at most 15 words.
- held_back: what the audience doesn't get to see until when, in at most 15 words. The biggest moment is only big if \
something was saved for it.
- biggest_at: when the moment everything leads to begins, in seconds. Not simply the loudest.
"""

LOOKS = """
LOOKS: 3 to 7 whole looks for this song, with a short id ("A", "B") and a name of one or two words. Music that comes \
back gets its look back: that is how an audience feels a song's form. Every option below is finished and tested; the \
order they are listed in means nothing.
"""

BLOCKS = """
BLOCKS: cut the song the way you would to light it, in order, from 0 to the end. A new block starts where a listener \
feels the music turn: another part, a voice or layer that comes or goes, a step up or down in energy, a build \
starting, the break before a drop. Blocks can be very unequal: 4 seconds of held breath and 45 seconds of verse are \
both right. Don't cut by a fixed number of bars, and don't cut where nothing changes.
- at: seconds from the start of the recording, with decimals (83.4, never "1:23"). The downbeat of the new part, not \
the fill or pickup into it. The first is 0, all are before its end.
- heard: what is musically going on, in at most 7 words.
- energy: 0 to 10 for this song, the whole range used: 10 only in the biggest block, and quiet music really low. \
0-2 plays as subtle, 3-5 medium, 6-8 high, 9-10 maximum.
"""

IN_LOOKS = """- section, and the look that plays. Two blocks with the same music may share a look.
- changes: the layers that differ from the look in this block, each as "layer=value" with a value from that layer's \
options ("formation=cross"). A chorus that returns can grow: a layer more, another movement. Empty when the look \
plays as designed. Long stretches on one look need a change now and then.

THE CRAFT
- The heads' default is a plain open beam. Gobo, prism and frost are for a part that asks for them.
- Heads glide (move_clock flow) most of the time; on the beat only where the music lands hard.
- The impact curve is for a real drop or an entrance as big as one; rise is for a build.
- Without a beat, nothing pulses on a kick: use accents, breathing light and slow paths.
- Darkness is a tool: not every light plays all the time.
"""

IN_FILM = """- section and palette: the part it plays in the story, and its colours. This is film music: a program \
strikes every hit and swell itself, exactly on time. You give it the phrases, the colours and how big each one is. Few \
colours, that come back when their music does, and one kept for the climax alone.
"""


def fixed(questions: list[dict], groups=None, outdoor: bool = False, film: bool = False) -> str:
    """What is asked: the same for every song on a rig, so OpenAI's cache has it for the next one."""
    lines = []
    for q in questions:
        if q["type"] == "choice" and (not film or q["name"] in FILM):
            lines.append(f"{q['name']}: {q['instructions']}")
            lines += [f"  - {c['value']}: {c['description']}" for c in q["choices"]]
    rig = ""
    if groups and len(groups) > 1 and not film:
        from amadeus.rig.groups import describe as describe_groups

        rig += "\nTHE RIG: groups of moving heads, as the audience sees them:\n" + describe_groups(groups) + "\n"
    if outdoor and not film:
        rig += "\nIt is an outdoor show: beams into the night sky are a big part of the look.\n"
    parts = [HEAD, BLOCKS, IN_FILM] if film else [HEAD, LOOKS, BLOCKS, IN_LOOKS]
    return "".join(parts) + rig + "\nTHE OPTIONS\n" + "\n".join(lines)


def of_the_song(options: dict[str, list[str]], seed: str, style=None, film: bool = False) -> str:
    """What is this song's own: its genre's style and palettes, and options to lean to, or the songs of a night would
    all pick what stands first in the lists."""
    rng = random.Random(seed)
    palettes = list(options["palette"])
    rng.shuffle(palettes)
    out = [f"Palettes for this song, no others: {', '.join(palettes)}."]
    if style:
        out.append(f"House style for {style.genre}, a lean and not a rule: {style.text}")
    if not film:
        leans = {k: rng.sample(options[k], min(n, len(options[k]))) for k, n in LEANS.items() if k in options}
        out.append(
            "So that the songs of a night don't look alike, lean to these where they fit the music: "
            + "; ".join(f"{k}: {', '.join(v)}" for k, v in leans.items())
            + "."
        )
    return "\n".join(out)


# ------------------------------------------------------------------ asking


class AstraDirector:
    """One answer for the whole song (`prepare`, which cuts the track into its blocks); then a block at a time."""

    name = NAME

    def __init__(self, groups=None, lasers=None, screen=False, style=None, theme=None, fog=False, outdoor=False,
                 film=False):  # fmt: skip
        """`film`: a cinematic track. Its program plays every hit itself (engine/cinematic.py); the model gives it the
        phrases, and in each the section, the colours and the intensity."""
        self.groups, self.style, self.outdoor, self.film = groups, style, outdoor, film
        self.questions = questions_for(groups, lasers, screen, style, None, fog)  # what its plan may play…
        self.every = [  # …and what is asked, the same for all: every palette (a song gets its own in `of_the_song`)
            {**q, "choices": [{"value": k, "description": p[0]} for k, p in PALETTES.items()]}
            if q["name"] == "palette"
            else q
            for q in questions_for(groups, lasers, screen, None, None, fog)
        ]
        self.fallback = RuleDirector(groups, lasers, screen, style, theme, fog, outdoor)
        if film:
            self.fallback = CinematicDirector()
        self.answer: dict | None = None
        self.blocks: list[dict] = []
        self.partly = None  # called with (the answer so far, how far into the song it says enough) while it comes in

    def cache_file(self, path: Path) -> Path:
        """Where the answer is kept: by the recording, the style and the rig's groups. Not by what we measured (the
        tempo, the hits), where the file is, or a lamp moved by a hand: none of that is worth paying again for."""
        what = fixed(self.every, None, self.outdoor, self.film)
        style = []
        if self.style and not self.film:
            style = [self.style.genre, self.style.text, options_of(self.questions)["palette"]]
        rig = signature(self.groups or []) if not self.film else ""
        words = [VERSION, astra.MODEL, EFFORT, what, contract(self.every, self.film), style, rig]
        key = f"{astra.sound_key(path)}|{json.dumps(words, sort_keys=True)}"
        return CACHE / f"director-{hashlib.sha1(key.encode()).hexdigest()}.json"

    def ask(self, a: Analysis) -> dict | None:
        """The whole song's answer (kept: a track is paid for once per kind of rig and style), or None."""
        path = Path(a.path)
        file = self.cache_file(path)
        if file.exists():
            return received(json.loads(file.read_text(encoding="utf-8")))
        if aikey.missing():
            aikey.note_missing()
            return None
        if not aikey.may_ask():
            return None
        try:
            answer = astra.ask_whole(
                path,
                fixed(self.every, self.groups, self.outdoor, self.film),
                of_the_song(options_of(self.questions), astra.sound_key(path), self.style, self.film),
                contract(self.every, self.film),
                EFFORT,
                TIMEOUT_S,
                tell=self._so_far if self.partly else None,
            )
        except Exception as e:  # nothing here may ever stop a show
            if not aikey.note(e):
                print(f"  Astra didn't answer ({e.__class__.__name__}: {str(e)[:200]}); using rules")
            return None
        aikey.answered()
        file.parent.mkdir(parents=True, exist_ok=True)
        part = file.with_suffix(f".{os.getpid()}.part")
        part.write_text(json.dumps(answer, indent=1, ensure_ascii=False), encoding="utf-8")
        system.replace(part, file)
        return received(answer)

    def _so_far(self, answer: dict) -> None:
        if len(answer.get("blocks", [])) > 1:
            said = received(answer)
            self.partly(said, said["blocks"][-1]["start_s"])  # (its last block: until when isn't said yet)

    def part(self, a: Analysis, answer: dict) -> AstraDirector:
        """A director for an answer still coming in: it cuts `a` (the caller's own copy) into the blocks there are,
        and after them our own phrases, by the rules: they only play when the rest is late."""
        d = copy.copy(self)
        d.answer = answer
        d._cut(a, answer["blocks"], rest=True)
        return d

    def _cut(self, a: Analysis, said: list[dict], rest: bool = False) -> None:
        at = snap([b["start_s"] for b in said], a, strong_hits(with_hits(a)))
        self.blocks = [b for b, t in zip(said, at) if t is not None]
        starts = [t for t in at if t is not None]
        recut(a, starts + ([p.start for p in a.phrases if p.start > starts[-1] + REST_S] if rest else []))

    def prepare(self, a: Analysis) -> None:
        """Ask, and cut the track where the model hears it turn (a.phrases). No answer: our phrases, by the rules."""
        self.answer = self.ask(a)
        said = sorted((self.answer or {}).get("blocks", []), key=lambda b: b["start_s"])
        if not said:
            return
        idea = self.answer["idea"]
        print(f"  Idea: {idea['about']}\n  Colours: {idea['colours']}\n  Held back: {idea['held_back']}")
        self._cut(a, said)

    def decide(self, a: Analysis, i: int, history: list[Decision]) -> Decision:
        d = self.fallback.decide(a, i, history)  # supplies whatever is missing
        said = self.blocks[i] if i < len(self.blocks) else None
        if not said:
            return d
        looks = self.answer["looks"]
        look = next((x for x in looks if x["id"] == said["look"]), looks[0] if looks else {})
        options = options_of(self.questions)
        values = {k: v for k, v in look.items() if k in options}
        values |= {c["layer"]: c["value"] for c in said["changes"]}
        values |= {k: said[k] for k in (*PER_BLOCK, *FILM) if k in said}
        every = ("section", "palette", *LAYER_NAMES, *GROUP_NAMES, *LASER_NAMES, *SCREEN_NAMES, *FOG_NAMES)
        for name in ("section", "palette") if self.film else every:
            if values.get(name) in options.get(name, ()):  # (a change's value is free text in the contract)
                setattr(d, name, values[name])
        energy = min(10.0, max(0.0, float(said["energy"])))
        d.intensity = 0 if energy < 2.5 else 1 if energy < 5.5 else 2 if energy < 8.5 else 3
        if self.film:
            d.dynamics = "impact" if d.section == "drop" else "steady"
        dark = (d.head_light, d.par_base, d.par_accent) == ("off", "off", "none")
        if dark and not self.film and a.phrases[i].end - a.phrases[i].start > BLACKOUT_S:
            d.head_light, d.par_base = "breathe", "dim"
        d.prompt = said["heard"]
        d.source = SOURCE
        return d
