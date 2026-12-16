"""Lamps that need striking: a discharge lamp (the MSD of a MAC 700, the 5R/7R of a beam head) comes on when the
fixture is told to ("Lamp on" on one of its channels), and stays dark until then, whatever the show plays.

A channel with a "lamp_on" value (the converters read it from the range names) gets it for STRIKE_S when an output
starts sending, once: the lamps come up while the show begins, and every track after finds them burning. The show
never sends lamp off: switching lamps off (they need minutes to cool before they strike again) is the operator's call.
"""

from __future__ import annotations

import re
import time

from amadeus.library import fixtures as fxlib

STRIKE_S = 6.0  # held this long: fixtures want the command for a few seconds before they act on it
LAMP_ON = re.compile(r"^\s*lamp\s*(?:on|strike|ignit\w*|power\s*on)\b", re.I)


def lamp_on_value(ranges: list[tuple[int, int, str]]) -> int | None:
    """The value that strikes the lamp, from a channel's ranges (lo, hi, name): the middle of its "Lamp on"."""
    for lo, hi, name in ranges:
        if LAMP_ON.search(name) and not re.search(r"\boff\b", name, re.I):
            return (lo + hi) // 2
    return None


def strike_values(rig: dict) -> dict[int, dict[int, int]]:
    """{universe: {channel index 0..511: value}} for every patched fixture with a lamp to strike."""
    out: dict[int, dict[int, int]] = {}
    for f in rig.get("fixtures", []):
        if not fxlib.patched(f):
            continue
        try:
            chans = fxlib.channels(fxlib.get(f["fixture"]), f["mode"])
        except (KeyError, ValueError):
            continue
        for off, c in enumerate(chans):
            if "lamp_on" in c and 0 <= f["address"] - 1 + off < 512:
                out.setdefault(int(f.get("universe", 1)), {})[f["address"] - 1 + off] = int(c["lamp_on"])
    return out


class Strike:
    """The strike for one output: `apply(universes)` while it runs, from the first frame sent."""

    def __init__(self, rig: dict):
        self.values = strike_values(rig)
        self.since: float | None = None

    @property
    def done(self) -> bool:
        return not self.values or (self.since is not None and time.monotonic() - self.since > STRIKE_S)

    def apply(self, universes: dict[int, bytes]) -> dict[int, bytes]:
        if self.done:
            return universes
        if self.since is None:
            self.since = time.monotonic()
            print(f"  💡 striking the lamps ({sum(len(v) for v in self.values.values())} lamp channels)")
        out = dict(universes)
        for u, vals in self.values.items():
            if u in out:
                buf = bytearray(out[u])
                for i, v in vals.items():
                    buf[i] = v
                out[u] = bytes(buf) if isinstance(universes[u], bytes) else buf
        return out
