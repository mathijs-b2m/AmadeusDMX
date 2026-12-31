"""A hit that speeds up like a bouncing ball: once a second, twice, ten times, until it is a blur.

Adam Sellouk's remix of "Syren" does it from 1:21 to 1:48 (2026-12-28): one stab, 1.4 s to the next at first, 0.075 s
at the end, each gap a little shorter than the last and none of them on the beat. The beat grid knows nothing of it, and
the chase the show played on the grid ran past it. (`ramps.py` finds a *tempo* that speeds up and makes it the beat, for
the whole analysis; this is one sound over a beat that stays what it was, and the timecode show plays it hit by hit.)

What makes it one, against a snare roll and a groove:

- every gap is at most as long as the one before, a few percent shorter each time: a roll on the grid keeps its gap and
  then halves it;
- the hits are alike in strength, and stand out over what sounds between them (echoes, hats);
- from first to last the gap shrinks to a third or less, over MIN_HITS hits and MIN_S seconds.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

VERSION = 2
NFFT, HOP = 512, 110  # 23 ms, 5 ms at the stems' 22 kHz
FIRST_GAP = (0.3, 1.8)  # s: how far apart its first two hits are
LAST_GAP = 0.07  # closer together than this nothing tells the hits apart
SHORTER = (0.72, 1.04)  # a gap against the one its pace predicts, at first…
CLOSE = 0.2  # …and once the pace is known, within this share of it
ALIKE = 0.45  # a hit is at least this strong against the median of the last ones (they may fade)
FIRST_SOFT = 2.6  # its first hit may be this much softer than the second
STANDS_OUT = 1.6  # …and this many times the strongest sound between it and the hit before
MIN_HITS, MIN_S = 16, 5.0
MAX_S = 60.0  # longer than this it is the song itself that speeds up (Opus takes three minutes): no single moment
SHRINKS = 3.0  # first gap against last
SPREAD = 0.09  # the log gaps' spread around their curve
BLUR_DB = 12.0  # after its last hit the blur goes on while the music stays within this of it…
BLUR_SHARE = 0.25  # …for at most this share of its length


def onsets(x: np.ndarray, sr: int) -> tuple[np.ndarray, np.ndarray]:
    """The hits in a sound: (times, strengths)."""
    from scipy.signal import find_peaks, medfilt, stft

    _, _, z = stft(x.astype(np.float32), sr, nperseg=NFFT, noverlap=NFFT - HOP, boundary=None, padded=False)
    a = np.abs(z)
    a = np.log1p(a * 1000 / max(float(a.max()), 1e-9))
    flux = np.maximum(a[:, 2:] - a[:, :-2], 0).sum(0)
    flux = flux - medfilt(flux, 101)
    p, _ = find_peaks(flux, distance=5, prominence=0.02 * float(np.percentile(flux, 99.9)))
    return (0.5 * NFFT + (p + 1) * HOP) / sr, np.maximum(flux[p], 0.0)


def _follow(t: np.ndarray, s: np.ndarray, i: int, j: int) -> list[int]:
    """The hits that follow on hits i and j, each gap a little shorter than the last (indices)."""
    chain = [i, j]
    while True:
        g = np.diff(t[chain[-7:]])
        now = t[chain[-1]]
        if len(g) >= 4:  # its pace is known: how much shorter each gap gets
            trend = float(np.clip(np.polyfit(np.arange(len(g)), np.log(g), 1)[0], -0.2, 0.0))
            want = float(np.exp(np.log(g).mean() + trend * (len(g) + 1) / 2))
            lo, hi = want * (1 - CLOSE), want * (1 + CLOSE)
        else:
            want = float(g[-1]) * 0.93
            lo, hi = float(g[-1]) * SHORTER[0], float(g[-1]) * SHORTER[1]
        if want < LAST_GAP:
            break
        a, b = np.searchsorted(t, [now + lo, now + hi])
        if a >= b:
            break
        like = float(np.median(s[chain[-5:]]))
        off = np.abs(t[a:b] - now - want) / want
        k = a + int(np.argmax(s[a:b] * (1 - off)))
        between = s[chain[-1] + 1 : k]
        between = between[t[chain[-1] + 1 : k] > now + 0.035]  # (not the hit's own second peak)
        if s[k] < ALIKE * like or (len(between) and s[k] < STANDS_OUT * between.max()):
            break
        chain.append(k)
    return chain


def _is_one(hits: np.ndarray) -> bool:
    if len(hits) < MIN_HITS or hits[-1] - hits[0] < MIN_S:
        return False
    gaps = np.log(np.diff(hits))
    x = np.linspace(-1, 1, len(gaps))
    fit = np.polyval(np.polyfit(x, gaps, 3), x)
    if np.std(gaps - fit) > SPREAD or fit[0] - fit[-1] < np.log(SHRINKS):
        return False
    return bool(np.diff(fit).max() < 0.02)  # (it never slows down)


def find(x: np.ndarray, sr: int) -> list[dict]:
    """The speed-ups in a sound (mono), in time order: {"at": its hits, "end": where its blur stops}, in seconds."""
    if len(x) < MIN_S * sr:
        return []
    t, s = onsets(x, sr)
    found: list[list[int]] = []
    for i in range(len(t)):
        a, b = np.searchsorted(t, [t[i] + FIRST_GAP[0], t[i] + FIRST_GAP[1]])
        for j in range(a, b):
            if not 0.5 < s[j] / max(s[i], 1e-9) < FIRST_SOFT or s[i + 1 : j].max(initial=0.0) * STANDS_OUT > s[j]:
                continue
            chain = _follow(t, s, i, j)
            if _is_one(t[chain]):
                found.append(chain)
    slow = [t[c] for c in found if t[c[-1]] - t[c[0]] > MAX_S]  # …nor is the last stretch of it one
    found = [c for c in found if not any(t[c[0]] < h[-1] and t[c[-1]] > h[0] for h in slow)]
    out: list[dict] = []
    for chain in sorted(found, key=lambda c: -(t[c[-1]] - t[c[0]])):  # the longest of those that overlap
        hits = t[chain]
        if all(hits[-1] < o["at"][0] or hits[0] > o["end"] for o in out):
            out.append({"at": [round(float(h), 4) for h in hits], "end": round(_blur(x, sr, hits), 4)})
    return sorted(out, key=lambda o: o["at"][0])


def _blur(x: np.ndarray, sr: int, hits: np.ndarray) -> float:
    """Where the blur it ends in stops: it goes on as long as the sound stays about as loud."""

    def db(a, b):
        seg = x[int(a * sr) : int(b * sr)]
        return 10 * np.log10(float(np.mean(seg**2)) + 1e-10) if len(seg) else -100.0

    end = float(hits[-1])
    loud = db(end - 1.0, end)
    until = min(end + BLUR_SHARE * (end - float(hits[0])), len(x) / sr)
    while end + 0.05 <= until and db(end, end + 0.05) > loud - BLUR_DB:
        end += 0.05
    return end


def speedups(a) -> list[dict]:
    """The track's speed-ups (`find`), from its separated parts without the voice; none when not separated yet."""
    from amadeus.audio import stems

    if not getattr(a, "path", "") or not Path(a.path).is_file():
        return []
    try:
        parts = [stems.cached_part(Path(a.path), n) for n in ("drums", "bass", "other")]
    except (OSError, ValueError):
        return []
    if any(p is None for p in parts):
        return []
    n = min(map(len, parts))
    return find(sum(p[:n] for p in parts), stems.STEM_SR)
