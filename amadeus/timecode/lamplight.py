"""A lamp's hits. A discharge lamp (MAC 700, the 5R and 7R beams) burns all the time: a mechanical dimmer opens and
closes in front of it, and a tungsten one glows up and down with its filament. Neither follows the quick notes an LED
plays: the next hit comes before the light has gone, and what is left is a flicker, out of time.

So a lamp plays fewer hits and each of them in full: of notes that come closer together than GAP_S the first, held over
the ones it skips, with a moment of dark before the next. A fast strobe isn't touched by this: that plays on the
fixture's own strobe channel (library/strobe.py).
"""

from __future__ import annotations

GAP_S = 0.25  # a lamp is hit at most this often…
ON_S = 0.12  # …stays on at least this long…
OFF_S = 0.09  # …and gets this long to close before the next


def played(events: list[tuple]) -> list[tuple]:
    """The hits of one light, (when, level, hold, release, colour, is it an impact) in time, as a lamp plays them."""
    kept: list[list] = []
    for e in events:
        if kept and e[0] - kept[-1][0] < GAP_S - 1e-6:
            last = kept[-1]
            if e[5] and not last[5]:  # an impact goes before a note
                before = kept[-2][0] if len(kept) > 1 else -GAP_S
                if e[0] - before >= GAP_S - 1e-6:
                    kept[-1] = list(e)
                    continue
            last[2] = max(last[2], e[0] + e[2] - last[0])
            last[3] = max(last[3], e[3])
            continue
        kept.append(list(e))
    for k, e in enumerate(kept):
        e[2] = max(e[2], ON_S)
        if k + 1 < len(kept):
            room = kept[k + 1][0] - e[0] - OFF_S
            e[2] = min(e[2], room)
            e[3] = min(e[3], room - e[2])
    return [tuple(e) for e in kept]
