"""A timecode show on disk: `config/shows/<track>.<rig>.timecode.json`, the cues of one song on one set and rig.

The file holds what the show was written from (the score's lanes, the casting, the sections and who plays in
each) and the cues themselves: per cue its time, its lights, level, hold, release, colour and the lane it plays;
the heads' moves and the pictures they move between. It carries a `key` of everything it was written for (the
track's sections, the rig's lights and where they hang, the flash limits): a show whose key no longer matches is
written again. `bake` renders the show frame by frame into the DMX it sends (an `.dmx.npz` beside it), for
checking and for playing it without the engine.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import numpy as np

from amadeus import paths, system

VERSION = 1
DIR = paths.CONFIG / "shows"


def rig_id(rig: dict) -> str:
    """The set on the rig, by its lights (not by where they hang: moving one rewrites the show, under the same
    name)."""
    ids = sorted((f["id"], f["fixture"], f.get("mode", "")) for f in rig["fixtures"])
    return hashlib.sha1(json.dumps(ids).encode()).hexdigest()[:8]


def path_for(track: str | Path, rig: dict, by: str = "") -> Path:
    """`by`: who wrote it, when that isn't Amadeus itself ("astra", timecode/reading.py): each keeps its own file."""
    stem = Path(track).name.split(".decoded")[0].removesuffix(".wav")
    stem = re.sub(r"\.[0-9a-f]{8}$", "", stem)  # (a decoded copy's name carries its source's hash)
    return system.fit(
        DIR, stem, f".{rig_id(rig)}{'.' + by if by else ''}.timecode.json", name_room=5, path_room=5
    )  # (.dmx.npz)


def load(path: Path, key: str | None = None) -> dict | None:
    """The saved show, if there is one written for this (`key`) by this version."""
    if not path.exists():
        return None
    try:
        show = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if show.get("version") != VERSION or (key is not None and show.get("key") != key):
        return None
    return show


def save(path: Path, show: dict) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(show, separators=(",", ":")) + "\n", encoding="utf-8")
    system.replace(tmp, path)
    return path


def bake(engine, path: Path, fps: float | None = None, progress=None) -> Path:
    """Every frame's DMX, per universe (frames × 512 bytes), at the rig's Art-Net rate."""
    fps = float(fps or engine.rig.get("artnet", {}).get("fps", 40))
    n = int(engine.a.duration * fps) + 1
    unis: dict[int, np.ndarray] = {}
    for k in range(n):
        _, states = engine.render(k / fps)
        for u, buf in engine.dmx(states).items():
            unis.setdefault(u, np.zeros((n, 512), np.uint8))[k] = np.frombuffer(bytes(buf), np.uint8)
        if progress and k % 400 == 0:
            progress(k / n)
    out = path.with_name(path.name.removesuffix(".json") + ".dmx.npz")
    system.save_npz(out, fps=np.float32(fps), **{f"u{u}": a for u, a in unis.items()})
    return out
