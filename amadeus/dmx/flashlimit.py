"""The flash limit: an opt-in ceiling on how often any light may flash, for an audience that needs one (the stage
guideline for flashing light is 4 Hz, the stricter photosensitive-epilepsy one 3 Hz).

Off by default: the show strobes as a lighting operator would, 1/16 and 1/32 notes at the top of a build on the
fixtures' own strobe channels, gentle colour strobes as a variation. Switched on, no light flashes faster than
`max_flash_hz`. One setting for the whole app, kept in config/flash-limit.json ({"on": true, "max_flash_hz": 4});
the Mac and Windows apps' Settings › General write it. A set may say so itself (`safety.limit_flashes`, with its
`max_flash_hz`): that wins. `safety.strobe_free` (no flashing at all) is the set's own and always holds.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from amadeus import paths

FILE = paths.CONFIG / "flash-limit.json"
DEFAULT_HZ = 4.0
RECHECK_S = 1.0

_cached: dict = {"at": -1e9, "on": False, "hz": DEFAULT_HZ}


def use(path) -> None:
    """Keep the setting in another file (the tests: never the one set in the app)."""
    global FILE
    FILE = Path(path)
    _cached["at"] = -1e9


def _hz(v) -> float:
    try:
        v = float(v)
    except (TypeError, ValueError):
        return DEFAULT_HZ
    return min(max(v, 1.0), 10.0) if v == v else DEFAULT_HZ


def read() -> tuple[bool, float]:
    """(on, Hz) from the file; no file: off."""
    now = time.monotonic()
    if now - _cached["at"] >= RECHECK_S:
        try:
            d = json.loads(FILE.read_text(encoding="utf-8"))
            _cached["on"], _cached["hz"] = bool(d.get("on")), _hz(d.get("max_flash_hz", DEFAULT_HZ))
        except (OSError, ValueError, AttributeError):
            _cached["on"], _cached["hz"] = False, DEFAULT_HZ
        _cached["at"] = now
    return _cached["on"], _cached["hz"]


def save(on: bool, hz: float = DEFAULT_HZ) -> None:
    FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps({"on": bool(on), "max_flash_hz": _hz(hz)}), encoding="utf-8")
    tmp.replace(FILE)
    _cached["at"] = -1e9


def limit(safety: dict) -> float | None:
    """The flash limit for a set's safety, Hz (None: no limit). The set's own `limit_flashes` wins over the app's."""
    if "limit_flashes" in safety:
        return _hz(safety.get("max_flash_hz", DEFAULT_HZ)) if safety["limit_flashes"] else None
    on, hz = read()
    return hz if on else None
