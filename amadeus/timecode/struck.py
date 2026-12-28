"""Two sounds the beat grid knows nothing of, played hit by hit: a hit that speeds up into a blur (audio/speedup.py) and
a synth chopped into triplets on its own (audio/chops.py). Both are in "Syren", Adam Sellouk's remix: 1:21 and 1:52.

While one plays the rest of the rig is dark, so every hit is seen:

- **the speed-up** starts on one group of heads per hit, each hit the next group. As the hits come closer together
  more join: two groups and the washes, then everything. Closer together than a flash can follow (STROBE_GAP_S) it all
  strobes, at the speed of the hits, faster and faster, until the sound breaks off. Between two hits the heads snap to
  a new height in the dark, further when there is time for it.
- **the chops** walk over the groups, each chop as long as it sounds; one that comes after a rest hits everything.
- the silence between the two, or after one, is dark.
"""

from __future__ import annotations

import numpy as np

from amadeus.timecode import wobble as wobbling

VERSION = 1
STROBE_GAP_S = 1 / 6  # hits closer than this strobe (strobe.CHANNEL_FROM_HZ), on the strobe channels where there are
JOIN_S = (0.6, 0.32)  # hits closer than this: two groups and the washes, then the whole rig
HOLD, RELEASE = 0.3, 0.45  # a hit of the speed-up holds and lets go over these shares of the time to the next…
HOLD_S, RELEASE_S = 0.16, 0.5  # …at most
MAX_HZ = 14.0  # the blur strobes at most this fast
MOVE_GAP_S = 0.2  # the heads move on hits at least this far apart
REST_S = 0.28  # a chop after a gap this long hits the whole rig
CHOP_S = (0.05, 0.3)  # a chop is lit as long as it sounds, within this
CHOP_RELEASE_S = 0.08
SILENCE_S = 3.0  # the speed-up and a chopped part this close together: dark in between


def spans(show: dict) -> list[tuple[float, float]]:
    """From when to when the lights play nothing but these hits (the silence between two is part of it)."""
    out: list[list[float]] = []
    for a, b in sorted([(u["at"][0], u["end"]) for u in show["speedups"]] + [(c["at"][0], c["off"][-1])
                                                                          for c in show["chops"]]):  # fmt: skip
        if out and a - out[-1][1] <= SILENCE_S:
            out[-1][1] = max(b, out[-1][1])
        else:
            out.append([a, b])
    return [(a, b) for a, b in out]


def found(speedups: list[dict], chops: list[dict], taken: list[tuple[float, float]]) -> dict | None:
    """What a show plays of them: not over a stretch that is `taken` already, nor over each other."""

    def free(a, b, others):
        return all(b < x or a > y for x, y in others)

    ups = [u for u in speedups if free(u["at"][0], u["end"], taken)]
    busy = taken + [(u["at"][0], u["end"]) for u in ups]
    cut = [c for c in chops if free(c["at"][0], c["off"][-1], busy)]
    return {"speedups": ups, "chops": cut} if ups or cut else None


def hits(show: dict, groups: list[list[str]], wash: list[str], intro: float = 0.0) -> list[dict]:
    """Every hit and who plays it: {"t", "heads", "wash", "hold", "rel"}; before `intro` never the whole rig."""
    everyone = [i for g in groups for i in g]
    n = len(groups)
    out = []
    for u in show["speedups"]:
        gaps = np.diff(u["at"])
        for k, (t, gap) in enumerate(zip(u["at"], gaps)):
            if gap < STROBE_GAP_S:
                break
            if gap >= JOIN_S[0] and n > 1:
                heads, w = groups[k % n], []
            elif gap >= JOIN_S[1] and n > 2:
                heads, w = groups[k % n] + groups[(k + n // 2) % n], wash
            else:
                heads, w = everyone, wash
            hold, rel = min(HOLD * gap, HOLD_S), min(RELEASE * gap, RELEASE_S)
            out.append({"t": t, "heads": heads, "wash": w or ([] if heads else wash), "hold": hold, "rel": rel})
    for c in show["chops"]:
        step = 0
        for k, (t, off) in enumerate(zip(c["at"], c["off"])):
            fresh = k == 0 or t - c["at"][k - 1] >= REST_S
            following = c["at"][k + 1] - t if k + 1 < len(c["at"]) else 1.0
            hold = float(np.clip(off - t, *CHOP_S))
            hold = min(hold, max(following - CHOP_RELEASE_S - 0.03, CHOP_S[0]))
            if (fresh and t >= intro) or n < 2:
                heads, w = everyone, wash
            else:
                heads, w = groups[step % n], []
                step += 1
            out.append({"t": t, "heads": heads, "wash": w or ([] if heads else wash), "hold": hold,
                        "rel": CHOP_RELEASE_S})  # fmt: skip
    return sorted(out, key=lambda q: q["t"])


def blurs(show: dict) -> list[dict]:
    """Where a speed-up is too fast for single hits: {"t", "end", "hz": [[from when, how fast], …]}, a flash per hit."""
    out = []
    for u in show["speedups"]:
        at = u["at"]
        gaps = np.diff(at)
        fast = np.flatnonzero(gaps < STROBE_GAP_S)
        if not len(fast):
            continue
        k = int(fast[0])
        hz = [[t, round(min(1.0 / g, MAX_HZ), 2)] for t, g in zip(at[k:-1], gaps[k:])]
        out.append({"t": at[k], "end": u["end"], "hz": hz})
    return out


def flashes(hz: list[list[float]], t: float, top: float) -> tuple[float, float]:
    """A strobe of changing speed at `t`: (the time since its last flash, how fast it goes), at most `top` a second."""
    phase = 0.0
    for k, (a, f) in enumerate(hz):
        f = min(f, top)
        b = hz[k + 1][0] if k + 1 < len(hz) else np.inf
        if t < b:
            phase += max(t - a, 0.0) * f
            return (phase + 1e-6) % 1.0 / f, f
        phase += (b - a) * f
    return 0.0, 0.0


def moves(show: dict, downbeats) -> list[dict]:
    """The heads' tilts on these hits, as the wobble's segments (timecode/wobble.py)."""
    out = []
    for u in show["speedups"]:
        at = [t for t, g in zip(u["at"], np.diff(u["at"])) if g >= MOVE_GAP_S]
        if len(at) >= wobbling.MIN_WUBS:
            out.append({"move": "groups", "at": at, "t": at[0], "end": u["end"]})
    out += wobbling.plan([c["at"] for c in show["chops"]], downbeats)
    return sorted(out, key=lambda s: s["t"])
