"""The look counter: every phrase the live show plays is written down (which track, which director, and the look it
played), so `amadeus looks` can count how often each movement, head light, formation… came up over the night,
weighted by how long it played, and list what never came up at all.

One JSON line per phrase in .cache/played-looks.jsonl. A phrase is counted once it has played (the next one starts,
or the show stops): its seconds are the time it was on, not its length in the plan, so a skipped track counts little.
"""

from __future__ import annotations

import json
import time
from collections import Counter
from pathlib import Path

from amadeus import paths

LOG = "played-looks.jsonl"
FIELDS = (  # the look: what the director picks per phrase
    "movement", "head_light", "formation", "aim", "head_color", "beam_fx", "gobo_style", "grouping", "movement2",
    "layer_split", "par_base", "par_accent", "trigger", "dynamics", "palette", "laser_look", "screen",
)  # fmt: skip
MIN_SECONDS = 1.0  # a phrase played shorter than this (scrubbing, a cue jump) is not counted


def log_path() -> Path:
    return paths.CACHE / LOG


class LookLog:
    """Writes down the phrases the live show plays (one at a time: the deck the heads follow)."""

    def __init__(self, path: Path | None = None, listener=None):
        self.path = path or log_path()
        self.listener = listener  # told every phrase written down (show/repertoire.py counts the night)
        self.current: dict | None = None
        self.key = None

    def playing(self, key, title, director: str, d, now: float | None = None):
        """The heads follow phrase `d` of a track now (`key`: what tells a phrase from the next: deck, file, plan,
        phrase index; `title`: the track's name, or a function giving it). A new key closes the phrase before."""
        if key == self.key:
            return
        now = time.time() if now is None else now
        self.close(now)
        self.key = key
        if d is None:
            return
        self.current = {
            "at": round(now, 1),
            "track": title() if callable(title) else title,
            "director": director,
            "source": getattr(d, "source", ""),
            "section": d.section,
            "intensity": d.intensity,
            **{f: getattr(d, f, "") for f in FIELDS},
        }

    def close(self, now: float | None = None):
        """The phrase that was playing is over: write it down."""
        if self.current is None:
            return
        now = time.time() if now is None else now
        entry, self.current, self.key = self.current, None, None
        entry["seconds"] = round(now - entry["at"], 1)
        if entry["seconds"] < MIN_SECONDS:
            return
        if self.listener:
            try:
                self.listener(entry)
            except Exception as e:  # noqa: BLE001 - the count is a help, never a reason for the show to stop
                print(f"  ⚠ look counter: {e}")
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(entry) + "\n")
        except OSError:
            pass  # (the count is a help, never a reason for the show to stop)


def read(path: Path | None = None, since: float | None = None) -> list[dict]:
    path = path or log_path()
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if since is None or e.get("at", 0) >= since:
            out.append(e)
    return out


def options(field: str) -> list[str]:
    """Everything the director could pick for a field (from its vocabulary), for the 'never played' list."""
    from amadeus.director import vocabulary as v

    lists = {
        "movement": getattr(v, "MOVEMENTS", []),
        "head_light": getattr(v, "HEAD_LIGHT", []),
        "formation": getattr(v, "FORMATIONS", []),
        "aim": getattr(v, "AIMS", []),
        "head_color": getattr(v, "HEAD_COLOR", []),
        "beam_fx": getattr(v, "BEAM_FX", []),
        "grouping": getattr(v, "GROUPINGS", []),
        "layer_split": getattr(v, "LAYER_SPLITS", []),
        "par_base": getattr(v, "PAR_BASE", []),
        "par_accent": getattr(v, "PAR_ACCENT", []),
    }
    return [o[0] if isinstance(o, tuple) else o for o in lists.get(field, [])]


def summary(entries: list[dict], fields=("movement", "head_light", "formation", "aim", "beam_fx")) -> str:
    """The count, as text: per field each pick's share of the time played (and of the phrases), then what never
    came up."""
    if not entries:
        return "Nothing counted yet: play some tracks in the live show, then ask again."
    total = sum(e.get("seconds", 0) for e in entries) or 1.0
    tracks = {e.get("track") for e in entries}
    dirs = Counter(e.get("director", "") for e in entries)
    lines = [
        f"{len(entries)} phrases from {len(tracks)} tracks, {total / 60:.0f} min played "
        f"(directors: {', '.join(f'{k or "?"} {v}' for k, v in dirs.most_common())})",
    ]
    for f in fields:
        secs, count = Counter(), Counter()
        for e in entries:
            secs[e.get(f, "")] += e.get("seconds", 0)
            count[e.get(f, "")] += 1
        lines.append(f"\n{f}:")
        for k, s in secs.most_common():
            bar = "█" * max(1, round(40 * s / total))
            lines.append(f"  {k or '-':<14} {100 * s / total:5.1f}%  {count[k]:4d} phrases  {bar}")
        never = [o for o in options(f) if o not in secs]
        if never:
            lines.append(f"  never: {', '.join(never)}")
    return "\n".join(lines)
