"""The songs that play as a timecode show: a setting of the song itself, off for every other one. Switched on at a
deck or for a file played by itself, remembered for every set, rig and night in `config/timecode-songs.json`.

A song is known by its sound (audio/astra.py, `sound_key`), so a second copy of the same recording is the same song.
Before that is worked out (`known`: nothing but the names, quick enough for anywhere), by its file, or by its name
when one of the two is a streamed track's copy, which gets a new id in its name each time.

The shows themselves are saved per song, set and rig (tape.py); switching a song off keeps them."""

from __future__ import annotations

import hashlib
import json
import re
import threading
from pathlib import Path

from amadeus import paths, system
from amadeus.timecode import tape

FILE = "timecode-songs.json"
NAMES = 8  # a song's file names kept
_lock = threading.RLock()


def _path() -> Path:
    return paths.CONFIG / FILE


def _read() -> list[dict]:
    try:
        d = json.loads(_path().read_text(encoding="utf-8"))
        return [s for s in d["songs"] if isinstance(s, dict) and s.get("id")]
    except (OSError, ValueError, KeyError, TypeError):
        return []


def _write(songs: list[dict]):
    p = _path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps({"songs": songs}, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    system.replace(tmp, p)


def _names(name: str) -> tuple[str, bool]:
    """A file's name as people read it, and whether it is a streamed track's copy."""
    from amadeus.show.feed import COPY_ID

    plain = COPY_ID.sub("", name)
    return re.sub(r"\s+", " ", Path(plain).stem if Path(plain).suffix else plain).strip(), plain != name


def _called(s: dict, file: Path) -> bool:
    if str(file) in s.get("files", []):
        return True
    name, copy = _names(file.name)
    return any(q.casefold() == name.casefold() and (copy or c) for q, c in map(_names, _file_names(s)))


def _file_names(s: dict) -> list[str]:
    return [re.split(r"[\\/]", f)[-1] for f in s.get("files", [])]


def _sound(file: Path) -> str:
    from amadeus.audio.astra import sound_key

    try:
        return sound_key(file)
    except (OSError, ValueError):
        return ""


def known(file: str | Path) -> bool:
    """Is this song switched on, by its file and name alone?"""
    with _lock:
        return any(_called(s, Path(file)) for s in _read())


def on(file: str | Path) -> bool:
    """Is this song switched on? Listens to the file when its name doesn't say so (it may be decoded for that: not in
    the light loop)."""
    file = Path(file)
    with _lock:
        songs = _read()
        if any(str(file) in s.get("files", []) for s in songs):
            return True
        if not songs:
            return False
    sound = _sound(file)
    with _lock:
        songs = _read()
        s = next((s for s in songs if sound and s.get("sound") == sound), None)
        s = s or next((s for s in songs if _called(s, file)), None)
        if s is None:
            return False
        s["files"] = [*s.get("files", []), str(file)][-NAMES:]  # (its show is looked for under this name too)
        _write(songs)
    return True


def put(file: str | Path, wanted: bool):
    """Switch a song on or off (it may be decoded: not in the light loop)."""
    file = Path(file)
    sound = _sound(file)
    with _lock:
        songs = _read()
        rest = [s for s in songs if not (sound and s.get("sound") == sound) and not _called(s, file)]
        if wanted:
            mine = next((s for s in songs if s not in rest), None)
            files = [f for f in (mine or {}).get("files", []) if f != str(file)]
            new = {"id": hashlib.sha1((sound or str(file)).encode()).hexdigest()[:12], "title": _names(file.name)[0],
                   "sound": sound, "files": [*files, str(file)][-NAMES:]}  # fmt: skip
            rest.append(new)
        if rest != songs:
            _write(rest)


def drop(song: str) -> list[str]:
    """Switch a song off by its id, for one that may be on no deck; its files."""
    with _lock:
        songs = _read()
        gone = [s for s in songs if s["id"] == song]
        if gone:
            _write([s for s in songs if s["id"] != song])
    return [f for s in gone for f in s.get("files", [])]


def saved(files: list[str], rig: dict) -> bool:
    """Is there a show of this song for this set on this rig? (`files`: the names it is known by.)"""
    names = [n for f in files for n in (f, str(Path(f).with_suffix("")))]  # (a decoded copy has lost its suffix)
    return any(tape.path_for(n, rig, by).exists() for n in names for by in ("", "astra"))


def listed(rig: dict | None = None) -> list[dict]:
    """The songs as the apps list them, by title: `saved` when there is a show of it for this set on this rig."""
    out = []
    for s in _read():
        written = rig is not None and saved(s.get("files", []), rig)
        out.append({"id": s["id"], "title": s.get("title", ""), "saved": written})
    return sorted(out, key=lambda s: s["title"].casefold())
