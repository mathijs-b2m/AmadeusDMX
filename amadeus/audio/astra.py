"""An experiment: OpenAI's GPT-6.3 Astra listens to the track itself, and what it hears is shown beside our analysis.

For developers: off, and not in the apps. AMADEUS_ASTRA_COMPARE=1 in the engine's environment switches it on, and the
feed then carries it (`compared`, show/feed.py). No light, plan or genre follows it. The playing track's sound goes to
OpenAI (your own key) once, in one request of the Responses API. Nothing else goes along, no title and no artist, so
the answer is what the model hears, not what it knows about the song.

The answer is streamed, and its order is part of the contract: first what a show needs at the start of a song (genre,
tempo), then the sections as they come in the track. Each piece is shown the moment it is complete (`partial`), and
`at` keeps when that was, in seconds after the track was handed over: a section with `at` before its `start` was known
before it played (`score`, "in_time").

The contract (`SCHEMA`; the answer is held to it by strict structured outputs, then checked again by `clean`):

    {"genre": {"name": "house", "subgenre": "tech house", "confidence": 0.8, "heard": "…",
               "alternatives": [{"name": "techno", "confidence": 0.15}]},
     "bpm": 126.0,
     "sections": [{"start_s": 0.0, "label": "intro", "confidence": 0.9, "heard": "filtered kick, no bass"}, …]}

A section ends where the next one starts, so there are no gaps or overlaps to repair. Its labels are the director's
sections and the genres are ours (genre.py), so both sides speak the same words.

The work runs in a process of its own (decoding, encoding and uploading a track never hold up the light loop), and an
answer is kept in the cache: a track is paid for once per model, prompt and contract. By hand:

    python -m amadeus.audio.astra TRACK [--again] [--effort low|medium|high]
"""

from __future__ import annotations

import base64
import copy
import functools
import hashlib
import io
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

from amadeus import aikey, paths, system
from amadeus.audio.genre import GENRES

MODEL = "gpt-6.3-astra"
EFFORT = "low"  # how long it thinks before the first word: medium named the same sections, up to 5 s later
CACHE = paths.CACHE / "astra"
RATE = 24000  # mono at this rate: 20 minutes stay under the 64 MiB of decoded audio a request may hold
MAX_S = 20 * 60  # the longest recording the model takes
TIMEOUT_S = 240.0
PRICE_IN, PRICE_OUT = 8.0, 40.0  # dollars per million tokens (2026-12), for the cost shown
PRICE_CACHED, PRICE_WRITE = 0.4, 10.0  # …for input read from OpenAI's cache, and written to it (kept 30 minutes)

LABELS = {
    "intro": "the opening, before the track is fully going: sparse, or drums alone for the DJ to mix",
    "verse": "songs only: the sung or rapped part that tells the story, calmer than the chorus",
    "buildup": "tension rising into a drop or chorus: rolls, risers, filters opening, the bass often gone",
    "drop": "the release after tension: kick and bass come in together at full energy, the main riff plays",
    "chorus": "songs only: the returning, fullest, most singable part",
    "groove": "the beat simply runs: steady kick and bass, neither the peak nor a break",
    "breakdown": "the beat is taken away or thinned out: pads, melody or voice carry it",
    "bridge": "songs only: a part unlike the verses and the chorus, usually once, late in the song",
    "outro": "the ending: elements leave, or drums alone for the DJ to mix out",
}

LINE = "heard: "  # what starts a line of the background process that carries a piece of the answer
NO_KEY = "It needs your own OpenAI API key (Settings › Director)."
TOO_LONG = "The track is longer than 20 minutes, the most GPT-6.3 Astra takes."


def _obj(**props) -> dict:
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


_NUM, _STR = {"type": "number"}, {"type": "string"}
_GENRE = {"type": "string", "enum": list(GENRES)}
SCHEMA = _obj(  # (strict structured outputs answer in this order)
    genre=_obj(
        name=_GENRE,
        subgenre=_STR,
        confidence=_NUM,
        heard=_STR,
        alternatives={"type": "array", "items": _obj(name=_GENRE, confidence=_NUM)},
    ),
    bpm=_NUM,
    sections={
        "type": "array",
        "items": _obj(start_s=_NUM, label={"type": "string", "enum": list(LABELS)}, confidence=_NUM, heard=_STR),
    },
)

PROMPT = """You are the ears of a lighting designer. The recording is one complete music track, {duration:.1f} seconds \
long. Lights will be cued on your answer while it is still being written, so where a section starts matters as much \
as what it is, and nothing can be taken back later: genre and tempo first, then the sections strictly in time. \
Judge only what you hear: if you recognise the track, don't answer from memory.

STEP 1: the genre, from the sound of the whole track.
- name: the one that fits best, from exactly these:
{genres}
- subgenre: a more precise name in your own words, or "" when you have none.
- confidence is 0 to 1. alternatives: up to 3 other genres from the list it could be, the likeliest first, each \
with its own confidence; empty when there is no doubt.
- heard: the sounds that decided it, in at most 20 words.

STEP 2: the tempo.
- bpm: the beat a dancer steps to, not half or double of it. 0 when there is no steady beat.

STEP 3: the sections, in the order they play, from the first second to the last.
- The first section starts at 0. Each one lasts until the next one starts; the last one ends with the recording.
- start_s is in seconds from the start of the recording, with decimals (83.4, never "1:23"). Give the downbeat on \
which the new section begins: not the fill, riser or sung pickup that leads into it.
- Start a new section only where the music really changes: its energy, its drums or bass, or who carries the melody. \
Most dance music changes in blocks of 8, 16 or 32 bars; use that to check yourself, not to invent changes. Two \
neighbouring sections never have the same label.
- Every start_s lies before {duration:.1f}, and the sections cover all of the track, its quiet end included.
- Use exactly these labels:
{labels}
- A club track, built around drops, has no verse, chorus or bridge. A song has them, and has a drop only when the \
beat really lands after a build-up. A loud part is not a drop by being loud: without tension before it, it is a \
groove (club track) or a chorus (song).
- confidence is 0 to 1 for the label and its start together. Be honest: 0.5 means you could well be wrong.
- heard: what you heard that decided it, in at most 12 words."""


def prompt(duration: float) -> str:
    def rows(d: dict) -> str:
        return "\n".join(f"  - {k}: {v}" for k, v in d.items())

    return PROMPT.format(duration=duration, labels=rows(LABELS), genres=rows(GENRES))


def enabled() -> bool:
    """Is the comparison switched on? (A saved setting of the time it was in the apps does nothing: it costs money.)"""
    return os.environ.get("AMADEUS_ASTRA_COMPARE") == "1"


# ------------------------------------------------------------------ asking


def encode(path: Path) -> tuple[bytes, float]:
    """The track as a mono MP3, and how long it is."""
    import math

    import soundfile as sf
    from scipy.signal import resample_poly

    from amadeus.audio.analysis import readable_audio

    src = readable_audio(path)
    info = sf.info(str(src))
    if info.duration > MAX_S:
        raise ValueError(TOO_LONG)
    x, sr = sf.read(str(src), dtype="float32", always_2d=True)
    mono = x.mean(axis=1)
    if sr != RATE:
        g = math.gcd(sr, RATE)
        mono = resample_poly(mono, RATE // g, sr // g)
    out = io.BytesIO()
    sf.write(out, mono.clip(-1, 1), RATE, format="MP3")
    return out.getvalue(), len(x) / sr


@functools.lru_cache(maxsize=64)
def _digest(path: str, changed: int) -> str:
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha1").hexdigest()


def sound_key(path: Path) -> str:
    """The recording itself, not where it is: a second copy of a song (djay's stream under another id) is known.
    A file and the copy it is decoded to (what the engine plays from) are one recording."""
    from amadeus.audio.analysis import readable_audio

    try:
        src = readable_audio(path)
    except (SystemExit, OSError, subprocess.SubprocessError):  # (nothing here can decode it)
        src = path
    return _digest(str(src), src.stat().st_mtime_ns)


def spent(u) -> dict:
    """What an answer took: its tokens, and its price in dollars."""
    if u is None:
        return {"cost": 0.0}
    of = getattr(u, "input_tokens_details", None)
    cached, written = (getattr(of, k, 0) or 0 for k in ("cached_tokens", "cache_write_tokens"))
    plain = u.input_tokens - cached - written
    cost = plain * PRICE_IN + cached * PRICE_CACHED + written * PRICE_WRITE + u.output_tokens * PRICE_OUT
    return {"cost": round(cost / 1e6, 4), "input": u.input_tokens, "cached": cached, "written": written,
            "output": u.output_tokens}  # fmt: skip


def renamed(node, names: dict):
    """An answer, or its schema, with these field names changed (a field's name is paid for in every row)."""
    if isinstance(node, dict):
        out = {names.get(k, k): renamed(v, names) for k, v in node.items()}
        if isinstance(node.get("required"), list):
            out["required"] = [names.get(k, k) for k in node["required"]]
        return out
    return [renamed(x, names) for x in node] if isinstance(node, list) else node


class Growing:
    """An answer still being written. `add` its next bit: gives all there is so far, whole rows only (the objects in
    its lists), each time another row is complete, else None."""

    def __init__(self):
        self.text, self.open = "", []
        self.quoted = self.escaped = False

    def add(self, more: str) -> dict | None:
        cut = None
        for i, c in enumerate(more, len(self.text)):
            if self.quoted:
                if self.escaped:
                    self.escaped = False
                elif c == "\\":
                    self.escaped = True
                elif c == '"':
                    self.quoted = False
            elif c == '"':
                self.quoted = True
            elif c in "{[":
                self.open.append(c)
            elif c in "}]":
                self.open.pop()
                if self.open == ["{", "["]:
                    cut = i + 1
        self.text += more
        return json.loads(self.text[:cut] + "]}") if cut else None


def _whole(stream, tell):
    """The finished response of a streamed answer; `tell` hears what there is each time a row is complete."""
    said, last = Growing(), None
    for event in stream:
        if event.type == "response.output_text.delta":
            if (so_far := said.add(event.delta)) is not None:
                try:
                    tell(so_far)
                except Exception as e:  # noqa: BLE001 - what is made of a part never costs us the answer
                    print(f"  ⚠ a part of GPT-6.3 Astra's answer wasn't used: {e.__class__.__name__}: {e}", flush=True)
        elif event.type in ("response.completed", "response.incomplete", "response.failed"):
            last = event.response
        elif event.type == "error":
            raise ValueError(event.message)
    return last, said.text


def ask_whole(path: Path, fixed: str, song: str, schema: dict, effort: str, timeout: float, client=None,
              tell=None) -> dict:  # fmt: skip
    """One answer about a whole recording, with what it took in `asked`. `fixed`: what is the same for every song,
    first and marked for OpenAI's cache: for the next song within half an hour it costs a twentieth. Then the sound,
    and `song`: what is this song's own. Raises when there is no whole answer. `tell(answer so far)`: called while it
    is being written, each time another row of it is complete."""
    t0, first = time.monotonic(), []

    def hear(so_far: dict):
        first.append(round(time.monotonic() - t0, 1))
        tell(so_far)

    sound, duration = encode(path)
    if client is None:
        from openai import OpenAI

        client = OpenAI(timeout=timeout, max_retries=1)
    url = "data:audio/mpeg;base64," + base64.b64encode(sound).decode()
    r = client.responses.create(
        model=MODEL,
        store=False,
        reasoning={"effort": effort},
        prompt_cache_key="amadeus-" + hashlib.sha1((fixed + json.dumps(schema)).encode()).hexdigest()[:16],
        prompt_cache_options={"mode": "explicit"},  # (the sound isn't kept: it is asked about once)
        input=[
            {
                "role": "user",
                "content": [
                    {"type": "input_text", "text": fixed, "prompt_cache_breakpoint": {"mode": "explicit"}},
                    {"type": "input_audio", "audio_url": url},
                    {"type": "input_text", "text": f"The recording is {duration:.1f} seconds long.\n{song}".strip()},
                ],
            }
        ],
        text={"format": {"type": "json_schema", "name": "show", "strict": True, "schema": schema}},
        **({"stream": True} if tell else {}),
    )
    r, text = _whole(r, hear) if tell else (r, r.output_text)
    if r is None or r.status != "completed" or not text:
        raise ValueError(getattr(getattr(r, "error", None), "message", None) or "GPT-6.3 Astra gave no whole answer.")
    asked = {"took_s": round(time.monotonic() - t0, 1), "effort": effort, "duration": round(duration, 2)}
    asked |= {"first_s": first[0]} if first else {}
    return {**json.loads(text), "asked": asked | spent(r.usage)}


def cache_file(path: Path) -> Path:
    st = path.stat()
    asked = json.dumps([MODEL, EFFORT, PROMPT, LABELS, GENRES, SCHEMA], sort_keys=True)
    key = f"{path.resolve()}|{st.st_size}|{st.st_mtime}|{asked}"
    return CACHE / f"{hashlib.sha1(key.encode()).hexdigest()}.json"


def _share(v) -> float:
    return round(min(1.0, max(0.0, float(v))), 3)


def partial(text: str) -> dict:
    """What is complete in an answer still being written: {"genre", "bpm", "sections"}, each only once it is there."""
    out: dict = {}
    decode = json.JSONDecoder().raw_decode
    at = 0

    def value(key: str):
        """The value of the next key; raises ValueError while it isn't all there."""
        nonlocal at
        k = text.index(f'"{key}"', at) + len(key) + 2
        k = text.index(":", k) + 1
        while text[k : k + 1].isspace():
            k += 1
        v, end = decode(text, k)
        if text[end:].lstrip()[:1] not in (",", "}") or not text[end:].strip():  # (a number may still get more digits)
            raise ValueError
        at = end
        return v

    try:
        out["genre"] = value("genre")
        out["bpm"] = value("bpm")
        at = text.index("[", text.index('"sections"', at)) + 1
        out["sections"] = []
        while True:
            at = text.index("{", at)
            s, at = decode(text, at)
            out["sections"].append(s)
    except ValueError:
        return out


def clean(answer: dict, duration: float, whole: bool = True) -> dict:
    """The answer as the comparison uses it: sections in order inside the track, each with its end, neighbours with
    one label joined. Raises ValueError when no section is left (times in another unit, an empty answer).
    Not `whole`: an answer still coming in (`partial`); its last section has no end yet (its own start)."""
    found = sorted(
        (s for s in answer.get("sections", []) if 0 <= s["start_s"] < duration and s["label"] in LABELS),
        key=lambda s: s["start_s"],
    )
    sections: list[dict] = []
    for s in found:
        if sections and sections[-1]["label"] == s["label"]:
            continue
        if sections and s["start_s"] - sections[-1]["start"] < 0.05:  # two at one moment: the later one said
            sections.pop()
        sections.append(
            {
                "start": round(float(s["start_s"]), 2),
                "label": s["label"],
                "confidence": _share(s["confidence"]),
                "heard": s["heard"].strip(),
                **({"at": s["at"]} if "at" in s else {}),
            }
        )
    if whole and not sections:
        raise ValueError("GPT-6.3 Astra named no section inside the track.")
    if sections:
        sections[0]["start"] = 0.0
        for s, nxt in zip(sections, sections[1:]):
            s["end"] = nxt["start"]
        sections[-1]["end"] = round(duration, 2) if whole else sections[-1]["start"]
    out = {"sections": sections}
    if "bpm" in answer:
        out["bpm"] = round(max(0.0, float(answer["bpm"])), 1)
    if g := answer.get("genre"):
        out["genre"] = {
            "name": g["name"],
            "subgenre": g["subgenre"].strip(),
            "confidence": _share(g["confidence"]),
            "heard": g["heard"].strip(),
            "alternatives": [
                {"name": x["name"], "confidence": _share(x["confidence"])}
                for x in g["alternatives"]
                if x["name"] != g["name"]
            ][:3],
        }
    return out


def ask(path: Path, client=None, tell=None) -> dict:
    """Send the track and give what the model heard, with what it took (`took_s`, `genre_s`, `cost`, the raw
    `answer`). `tell(heard)` gets what there is so far, each time another piece is complete."""
    t0 = time.monotonic()
    audio, duration = encode(path)
    if client is None:
        from openai import OpenAI

        client = OpenAI(timeout=TIMEOUT_S, max_retries=1)
    stream = client.responses.create(
        model=MODEL,
        reasoning={"effort": EFFORT},
        input=[
            {
                "role": "user",
                "content": [
                    {"type": "input_audio", "audio_url": "data:audio/mpeg;base64," + base64.b64encode(audio).decode()},
                    {"type": "input_text", "text": prompt(duration)},
                ],
            }
        ],
        text={"format": {"type": "json_schema", "name": "track_heard", "strict": True, "schema": SCHEMA}},
        store=False,
        stream=True,
    )
    text, last, seen, ats, genre_s = "", None, (0, 0), [], None
    for event in stream:
        if event.type == "response.output_text.delta":
            text += event.delta
            if not any(c in event.delta for c in "},"):  # only these complete a piece
                continue
            got = partial(text)
            now = round(time.monotonic() - t0, 1)
            n = (len(got), len(got.get("sections", [])))
            if n == seen:
                continue
            seen = n
            if genre_s is None and "genre" in got:
                genre_s = now
            ats += [now] * (n[1] - len(ats))
            if tell:
                tell(clean(_stamped(got, ats), duration, whole=False))
        elif event.type in ("response.completed", "response.incomplete", "response.failed"):
            last = event.response
        elif event.type == "error":
            raise ValueError(event.message)
    if last is None or last.status != "completed" or not text:
        why = getattr(getattr(last, "error", None), "message", None)
        raise ValueError(why or "GPT-6.3 Astra gave no complete answer.")
    answer = json.loads(text)
    u = last.usage
    return {
        **clean(_stamped(answer, ats), duration),
        "model": MODEL,
        "genre_s": genre_s,
        "took_s": round(time.monotonic() - t0, 1),
        "cost": spent(u)["cost"],
        "answer": answer,
    }


def _stamped(answer: dict, ats: list[float]) -> dict:
    """The answer with when each of its sections came in."""
    return {**answer, "sections": [{**s, "at": t} for s, t in zip(answer.get("sections", []), ats)]}


def load(path: Path) -> dict | None:
    try:
        return json.loads(cache_file(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def listen(path: Path, client=None, again: bool = False, tell=None) -> dict:
    """What the model heard in this track: the kept answer, else asked now and kept."""
    if not again and (kept := load(path)):
        return kept
    heard = ask(path, client, tell)
    out = cache_file(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    part = out.with_suffix(f".{os.getpid()}.part")
    part.write_text(json.dumps(heard, indent=1), encoding="utf-8")
    system.replace(part, out)
    return heard


# ------------------------------------------------------------------ beside ours


def ours(a, plan: list) -> dict:
    """Our side in the same form: the sections the lights play (phrases with one section joined), tempo, genre. When
    Astra directs (director/astra.py), the lights play its blocks: then ours are our own phrases, by the rules."""
    own = getattr(a, "own_phrases", None)
    if own:
        from amadeus.director.rules import RuleDirector

        a = copy.copy(a)
        a.phrases = own
        rules, plan = RuleDirector(), []
        for i in range(len(own)):
            plan.append(rules.decide(a, i, plan))
    sections: list[dict] = []
    for d in plan:
        if sections and sections[-1]["label"] == d.section:
            sections[-1]["end"] = round(float(d.end), 2)
        else:
            sections.append({"start": round(float(d.start), 2), "end": round(float(d.end), 2), "label": d.section})
    return {
        "sections": sections,
        "bpm": round(float(a.bpm), 1),
        "genre": {"name": a.genre, "source": getattr(a, "genre_source", "")},
    }


def score(mine: dict, heard: dict) -> dict:
    """How far the two agree. `same`: share of the time with the same label. `changes`: of our section changes and
    theirs, how many lie within a bar of each other (`near` pairs, `ours` and `theirs` in all). `in_time`: how many of
    their sections were known before they played, had the track started when it was handed over. Neither side is the
    truth: a low number says where to listen, not who is right."""
    end = min(mine["sections"][-1]["end"], heard["sections"][-1]["end"]) if mine["sections"] else 0.0
    same = sum(
        max(0.0, min(m["end"], h["end"], end) - max(m["start"], h["start"]))
        for m in mine["sections"]
        for h in heard["sections"]
        if m["label"] == h["label"]
    )
    bar = 240.0 / mine["bpm"] if mine["bpm"] > 0 else 2.0
    left = [s["start"] for s in heard["sections"][1:]]
    cuts = [s["start"] for s in mine["sections"][1:]]
    theirs, near = len(left), 0
    for gap, m, h in sorted((abs(m - h), m, h) for m in cuts for h in left):  # the closest pairs first, each once
        if gap <= bar and m in cuts and h in left:
            cuts.remove(m)
            left.remove(h)
            near += 1
    return {
        "same": round(same / end, 3) if end > 0 else 0.0,
        "near": near,
        "ours": len(mine["sections"][1:]),
        "theirs": theirs,
        "in_time": sum(1 for s in heard["sections"][1:] if s.get("at", 0.0) <= s["start"]),
        "genre": bool(mine["genre"]["name"]) and mine["genre"]["name"] == heard["genre"]["name"],
    }


class Listener:
    """The playing track's comparison, for the feed. `playing` is told which track plays, `take` gives the message to
    send when there is a new one (None: nothing new). Never waits: the asking runs in its own process."""

    def __init__(self, enabled=enabled, work=None):
        self.enabled, self.work = enabled, work or in_process
        self.lock = threading.Lock()
        self.message: dict | None = None  # to be sent
        self.track: str | None = None  # the file shown now
        self.shown = False  # do the apps show a comparison?
        self.busy: set[str] = set()
        self.done: dict[str, dict] = {}  # file → what was heard, or {"error"}
        self.coming: dict[str, dict] = {}  # file → what came in so far
        self.mine: dict = {}

    def playing(self, a, plan: list | None):
        """This track plays now, with this plan (None: nothing to compare, e.g. a stand-in)."""
        on = plan and self.enabled()
        with self.lock:
            if not on:
                self.track = None
                if self.shown:
                    self.shown, self.message = False, {"state": "off"}
                return
            file = str(a.path)
            fresh = file != self.track  # (the same track with a new plan: only our side changed)
            self.track, self.mine = file, ours(a, plan)
            if fresh and "error" in self.done.get(file, {}):  # played again: a failure may be over
                del self.done[file]
            if file not in self.done and file not in self.busy:
                self.busy.add(file)
                threading.Thread(target=self._ask, args=(file,), daemon=True).start()
            self._tell()

    def _ask(self, file: str):
        try:
            found = self.work(Path(file), lambda heard: self._more(file, heard))
        except Exception as e:  # noqa: BLE001 - an experiment never stops the show
            found = {"error": str(e) or e.__class__.__name__}
        with self.lock:
            self.busy.discard(file)
            self.coming.pop(file, None)
            self.done[file] = found
            if file == self.track:
                self._tell()

    def _more(self, file: str, heard: dict):
        with self.lock:
            self.coming[file] = heard
            if file == self.track:
                self._tell()

    def _tell(self):
        found = self.done.get(self.track)
        msg = {"state": "asking", "ours": self.mine}
        if found and "error" in found:
            msg = {"state": "failed", "error": found["error"], "ours": self.mine}
        elif found:
            heard = {k: v for k, v in found.items() if k != "answer"}
            msg = {"state": "done", "ours": self.mine, "heard": heard, "score": score(self.mine, heard)}
        elif coming := self.coming.get(self.track):
            msg = {"state": "hearing", "ours": self.mine, "heard": coming}
        self.shown, self.message = True, msg

    def take(self) -> dict | None:
        if self.message is None:  # (every tick of the light loop: no lock when there is nothing)
            return None
        with self.lock:
            msg, self.message = self.message, None
        return msg


def in_process(path: Path, tell=None) -> dict:
    """`listen` in a process of its own, which says what comes in line by line."""
    if kept := load(path):
        return kept
    if aikey.missing():
        raise ValueError(NO_KEY)
    p = subprocess.Popen(
        [sys.executable, "-m", "amadeus.audio.astra", str(path), "--stream"],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        cwd=paths.ROOT,
        env={**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1"},
        **system.background_flags(),
    )
    limit = threading.Timer(2 * TIMEOUT_S + 120, p.kill)
    limit.daemon = True
    limit.start()
    why = "no answer"
    try:
        for raw in p.stdout:
            line = raw.decode("utf-8", errors="replace").strip()
            if line.startswith(LINE):
                if tell:
                    tell(json.loads(line[len(LINE) :]))
            elif line:
                why = line
        p.wait()
    finally:
        limit.cancel()
    if p.returncode == 0 and (kept := load(path)):
        return kept
    print(f"  ⚠ GPT-6.3 Astra, {path.name}: {why}", flush=True)
    raise ValueError(why)


def _report(path: Path, heard: dict):
    from amadeus.pipeline import get_plan

    def clock(t: float) -> str:
        return f"{int(t // 60)}:{t % 60:04.1f}"

    a, plan = get_plan(path, "rules", False)
    mine = ours(a, plan)
    s = score(mine, heard)
    for name, side in (("OURS", mine), ("ASTRA", heard)):
        print(f"\n{name}: {side['genre']['name'] or 'unknown'}, {side['bpm']} BPM")
        for x in side["sections"]:
            sure = f"  {x['confidence']:.0%}  {x['heard']}" if "heard" in x else ""
            print(f"  {clock(x['start']):>7}  {x['label']:<10}{sure}")
    g = heard["genre"]
    print(f"\ngenre: {g['subgenre'] or '-'} ({g['confidence']:.0%}): {g['heard']}")
    print(f"same section {s['same']:.0%} of the time; {s['near']} changes within a bar (ours {s['ours']}, "
          f"Astra {s['theirs']}); {s['in_time']} of {s['theirs']} known before they play; genre after "
          f"{heard['genre_s']} s, all after {heard['took_s']} s, ${heard['cost']:.3f}")  # fmt: skip


def main():
    args = sys.argv[1:]
    if "--effort" in args:  # (kept apart in the cache: the efforts can be compared)
        global EFFORT
        k = args.index("--effort")
        EFFORT = args[k + 1]
        del args[k : k + 2]
    path = Path(next(x for x in args if not x.startswith("--")))
    stream = "--stream" in args  # started by a show (in_process)
    if stream:
        system.lower_priority()
    paths.load_dotenv()

    def tell(heard: dict):
        if stream:
            print(LINE + json.dumps(heard), flush=True)
        elif heard["sections"]:
            s = heard["sections"][-1]
            print(f"  +{s['at']:.1f} s: {s['label']} at {s['start']:.1f} s", flush=True)
        elif "bpm" not in heard:
            print(f"  genre: {heard['genre']['name']} ({heard['genre']['subgenre']})", flush=True)

    try:
        from amadeus.audio.analysis import readable_audio

        path = readable_audio(path)  # as a show names it: one kept answer for both
        heard = listen(path, again="--again" in args, tell=tell)
    except (Exception, SystemExit) as e:  # noqa: BLE001 - said in one line, the app shows it
        body = getattr(e, "message", None) or str(e) or e.__class__.__name__
        raise SystemExit(" ".join((aikey.classify(e) or body).split())[:300]) from None
    if not stream:
        _report(path, heard)


if __name__ == "__main__":
    main()
