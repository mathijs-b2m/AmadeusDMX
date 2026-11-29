"""A fixture's own strobe: which values of a channel make it strobe, and how fast.

A channel that can strobe says so with "strobe_range": [slowest value, fastest value] (the two can be either way
round) and, when its source gives the speeds, "strobe_hz": [slowest, fastest]. A real strobe plays on it (faster
than CHANNEL_FROM_HZ: the 1/16 and 1/32 notes at the top of a build, a gentle colour strobe): then the dimmer stays
open at the light's level and this channel flashes it on the fixture's own clock. Everything slower, the shows'
flashes on the beat grid (the kick, 1/4 and 1/8 notes), flashes on the dimmer, gated exactly on the beat: a channel
free-running on its own clock drifts off the beat and does not flash at all on many fixtures at these slow rates.
A light without a strobe channel plays a fast strobe on its dimmer, at most DIMMER_MAX_HZ (the look halves it).
Everywhere else the channel keeps its quiet "default". Only the steady strobe counts: random strobes, pulses and
ramps are not what the show asks for.

Without known speeds the range is taken to run over ASSUMED_HZ, on the high side: a fixture that really tops out
lower plays slower than asked, not faster, so the set's flash limit holds.
"""

from __future__ import annotations

import re

ASSUMED_HZ = (1.0, 25.0)
CHANNEL_FROM_HZ = 6.0  # faster than this a light with a strobe channel strobes on it (1/16 notes from 90 BPM, 1/32
# always; 1/8 notes stay on the dimmer, on the beat, up to 180 BPM)
DIMMER_MAX_HZ = 10.0  # the fastest a dimmer flashes (40 fps: two frames on, two off): a light without a strobe
# channel plays a faster strobe at half its speed (or a quarter), still on the grid
CHANNEL = re.compile(r"shutter|strobe|flash|^rate$", re.I)  # what a channel that can strobe is called
STROBE = re.compile(r"strob|flash rate|flashes|^\s*[\d.]+\s*(hz)?\s*(to|-|–|→)\s*[\d./]+\s*hz", re.I)
NOT_STROBE = re.compile(
    r"random|rnd|puls|ramp|burst|sync|lightning|duration|\bopen|\bclos|sound|music|audio|macro|program"
    r"|\bauto|\bms\b|thunder|sparkle|double|triple|group|\bno\b|\boff\b|\bstop",
    re.I,
)
FAST_FIRST = re.compile(r"fast\w*\s*(to|-|–|→|->|>)\s*slow|fast\s*-\s*slow", re.I)
SPEEDS = re.compile(
    r"([\d.]+)\s*(?:hz|flash\w*(?:\s*/\s*\w+)?)?\s*(?:to|-|–|→|->|…)\s*(?:fast\s*)?([\d.]+)\s*(?:/[\d.]+\s*)?(?:hz|flash)",
    re.I,
)
PERIODS = re.compile(r"([\d.,]+)\s*s(?:ec\w*)?\s*(?:to|-|–|→|->)\s*([\d.,]+)\s*ms", re.I)  # "from 3,27 s to 30 ms"
NARROWEST = 8  # a range of unknown speeds this wide at least: a few values are a setting, not a slow-to-fast


def _number(v) -> float | None:
    try:
        n = float(v)
    except (TypeError, ValueError):
        return None
    return n if n > 0 else None


def _speeds(text: str, a, b) -> tuple[float | None, float | None]:
    """The speeds at a range's two ends: from the source's own fields, else from its words."""
    a, b = _number(a), _number(b)
    if a is None and (m := SPEEDS.search(text)):
        a, b = _number(m[1]), _number(m[2])
    return a, b


def pick(ranges: list) -> dict:
    """{"strobe_range", "strobe_hz"} for a channel from its value ranges: (from, to, what it does in words, speed
    at from, speed at to), the speeds optional (None). A row of steps at one speed each ("Strobe 1 Hz", "Strobe
    2 Hz", …) counts as one range. {} when none of them is a steady strobe."""
    found = []
    for lo, hi, text, *hz in ranges:
        text = str(text or "")
        if m := PERIODS.search(text):  # a flash every so long: its speeds, and no flash's duration
            hz = [1 / _number(m[1].replace(",", ".")), 1000 / _number(m[2].replace(",", "."))]
            text = PERIODS.sub("", text)
        if not STROBE.search(text) or NOT_STROBE.search(text):
            continue
        a, b = _speeds(text, *(list(hz) + [None, None])[:2])
        a, b = (round(v, 2) if v else v for v in (a, b))
        if a is not None or hi - lo >= NARROWEST:
            found.append((int(lo), int(hi), text, a, b))
    if not found:
        return {}
    steps = sorted(f for f in found if f[3] is not None and f[4] is None)
    if len(steps) >= 2:
        first, last = steps[0], steps[-1]
        a, b = first[3], last[3]
        return {"strobe_range": [first[0], last[1]] if a <= b else [last[1], first[0]], "strobe_hz": sorted((a, b))}
    lo, hi, text, a, b = max(found, key=lambda f: f[1] - f[0])
    if b is None:  # one speed only: a fixed strobe
        b = a
    if a is not None and a != b:
        fast_first = a > b
    else:
        fast_first = bool(FAST_FIRST.search(text))
    out = {"strobe_range": [hi, lo] if fast_first else [lo, hi]}
    if a is not None:
        out["strobe_hz"] = sorted((a, b))
    return out


def mark(spec: dict, ranges: list) -> dict:
    """Add what `pick` finds to a channel the show holds at a default (a driven channel is no strobe channel)."""
    if "default" in spec and CHANNEL.search(spec["attr"]) and "duration" not in spec["attr"]:
        spec.update(pick(ranges))
        slow, fast = spec.get("strobe_range", (0, 0))
        if slow != fast and min(slow, fast) <= spec["default"] <= max(slow, fast):  # the quiet value is no strobe
            end = 0 if abs(spec["default"] - slow) <= abs(spec["default"] - fast) else 1  # the end it's nearest
            spec["strobe_range"][end] = spec["default"] + (1 if (fast > slow) == (end == 0) else -1)
    return spec


def on_channel(hz: float) -> bool:
    """Does a strobe this fast play on a strobe channel? Only a real fast strobe; a beat flash plays on the dimmer."""
    return hz > CHANNEL_FROM_HZ + 1e-6


def flash_hz(safety: dict) -> float:
    """How often a light may flash: the flash limit when it is on (dmx/flashlimit.py), else as fast as a dimmer
    flashes (a strobe channel goes faster: `fast`); 0 strobe-free."""
    from amadeus.dmx import flashlimit

    if safety.get("strobe_free"):
        return 0.0
    hz = flashlimit.limit(safety)
    return DIMMER_MAX_HZ if hz is None else hz


def fast(safety: dict) -> bool:
    """May the show strobe fast (1/16 and 1/32 notes, on the strobe channels)? Unless the flash limit is on or the
    set is strobe-free."""
    from amadeus.dmx import flashlimit

    return not safety.get("strobe_free") and flashlimit.limit(safety) is None


def dimmer_div(div: float, period: float) -> float:
    """Notes per beat a dimmer plays for a strobe of `div` notes per beat: halved until it keeps DIMMER_MAX_HZ."""
    while div > 1 and div / max(period, 1e-3) > DIMMER_MAX_HZ + 1e-6:
        div /= 2
    return div


def value(c: dict, hz: float) -> int | None:
    """The DMX value that strobes this channel at about `hz`, never faster. None when it can't go that slowly:
    its slowest strobe is known to be faster than asked."""
    slow, fast = c["strobe_range"]
    known = "strobe_hz" in c
    a, b = c["strobe_hz"] if known else ASSUMED_HZ
    if known and hz < a - 1e-6:
        return None
    share = min(max((hz - a) / (b - a), 0.0), 1.0) if b > a else 0.0
    return slow + int(share * (fast - slow)) if fast >= slow else slow - int(share * (slow - fast))
