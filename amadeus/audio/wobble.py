"""Dubstep's wobble: a bass whose filter opens and closes on the beat, "wub wub wub", each opening at its own time.

What makes it a wobble and not a row of notes (measured on Bassnectar's "Bass Head", 2026-12-28; eighths at 1:20,
1:30 and 3:52, sixteenths at 3:49 and 4:30):

- above 250 Hz the sound comes and goes by DIP_DB or more, two to eight times a second;
- it **sweeps** open: 50–150 ms from closed to open, where a struck or chopped note is there at once (RISE_S);
- open, it **fills** the range with overtones, where a beep is a few thin lines (BEEP: the
  song's clean notes, 70–99 % in their strongest lines, made the heads wobble too);
- the sub under it sounds on while the filter is closed (SUB_DROP_DB, SUB_SHARE).

It is read from the separated bass and "other" stems, as the growl is (audio/growl.py), and only in dubstep: over 177
other songs a few filtered basses pass the same test (about 1 % of the time), and those aren't what the word means.
No stems: no wobble.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

VERSION = 2  # (2: not on beeps)
GENRES = ("dubstep",)
NFFT, HOP = 1024, 110  # 46 ms, ~5 ms at the stems' 22 kHz
BITE = (250.0, 8000.0)  # Hz: where the filter is heard opening
SUB = (30.0, 130.0)
DIP_DB = 7.0  # between two openings the sound closes at least this much
OPEN_DB = 3.0  # it is open this close to its loudest
CLOSED_DB = 2.0  # …and starts opening this far over its quietest
FLOOR_DB = 45.0  # further than this under the song's loudest moment is silence
QUIET_DB = 16.0  # an opening this far under the song's loud ones is no wobble (a pad breathing)
RISE_S = 0.035  # the middle one of an opening and its neighbours takes at least this long to open
LINES, LINES_NFFT, LINES_BAND = 6, 2048, (250.0, 4000.0)  # a sound's strongest lines (11 Hz wide each) hold…
BEEP = 0.60  # …this much of it or more, for the middle one of an opening and its neighbours: a clean note, no wobble
BEEP_ALONE = 0.75  # …and a wobble doesn't start or end on one as clean as this
SUB_DROP_DB = 20.0  # the sub goes on: while closed it is at most this far down…
SUB_SHARE = 0.6  # …at this share of the openings around
AROUND = 2  # openings either side that say whether one is part of a wobble
GAP_S = 0.6  # openings further apart than this aren't one wobble
MIN_RUN = 4  # a wobble is at least this many openings


def _bands(x: np.ndarray, sr: int) -> tuple[np.ndarray, np.ndarray, float]:
    from scipy.signal import stft

    f, _, z = stft(x.astype(np.float32), sr, nperseg=NFFT, noverlap=NFFT - HOP, boundary=None, padded=False)
    p = np.abs(z) ** 2

    def level(lo, hi):
        db = 10 * np.log10(p[(f >= lo) & (f < hi)].sum(0) + 1e-9)
        return np.convolve(db, np.full(3, 1 / 3), "same")

    return level(*BITE), level(*SUB), sr / HOP


def _clean(x: np.ndarray, sr: int, t: float) -> float:
    """How much of the sound just after `t` is in its strongest lines: a beep nearly all, an open filter little."""
    first = max(int((t + 0.02) * sr) - LINES_NFFT // 2, 0)
    frames = [x[k : k + LINES_NFFT] for k in range(first, first + 8 * HOP, HOP) if k + LINES_NFFT <= len(x)]
    if not frames:
        return 1.0
    f = np.fft.rfftfreq(LINES_NFFT, 1 / sr)
    p = (np.abs(np.fft.rfft(np.array(frames) * np.hanning(LINES_NFFT), axis=1)) ** 2).mean(0)
    p = np.sort(p[(f >= LINES_BAND[0]) & (f < LINES_BAND[1])])
    return float(p[-LINES:].sum() / max(p.sum(), 1e-12))


def _swings(b: np.ndarray, dip: float) -> list[tuple[int, int]]:
    """Every (lowest, highest) frame of a level that goes up and down by at least `dip` each time."""
    out = []
    lo = hi = 0
    up = True
    for i, v in enumerate(b.tolist()):
        if up:
            if v > b[hi]:
                hi = i
            elif b[hi] - v >= dip:
                out.append((lo, hi))
                up, lo = False, i
        elif v < b[lo]:
            lo = i
        elif v - b[lo] >= dip:
            up, hi = True, i
    if up and b[hi] - b[lo] >= dip:
        out.append((lo, hi))
    return out


def runs(x: np.ndarray, sr: int) -> list[list[float]]:
    """The wobbles in a bass (mono): per wobble the times its filter is open, in seconds."""
    if len(x) < 2 * sr:
        return []
    bite, sub, fps = _bands(x, sr)
    bite = np.maximum(bite, bite.max() - FLOOR_DB)
    swings = _swings(bite, DIP_DB)
    if len(swings) < MIN_RUN:
        return []
    t0 = 0.5 * NFFT / sr  # (a frame's time is its middle)
    top = float(np.percentile([bite[p] for _, p in swings], 95))
    t, rise, stays, clean = [], [], [], []
    for v, p in swings:
        if bite[p] < top - QUIET_DB:
            continue
        seg = bite[v : p + 1]
        opens = int(np.argmax(seg >= bite[p] - OPEN_DB))
        starts = int(np.flatnonzero(seg[: opens + 1] <= bite[v] + CLOSED_DB)[-1])
        t.append(t0 + (v + opens) / fps)
        rise.append((opens - starts) / fps)
        clean.append(_clean(x, sr, t[-1]))
        stays.append(float(sub[max(v - 2, 0) : v + 3].mean()) > float(sub[p]) - SUB_DROP_DB)
    out: list[list[float]] = []
    k = 0
    while k < len(t):  # stretches of openings close together, then the part of each that wobbles
        e = k + 1
        while e < len(t) and t[e] - t[e - 1] <= GAP_S:
            e += 1
        run: list[int] = []
        for i in range(k, e + 1):
            if i < e:
                near = slice(max(k, i - AROUND), min(e, i + AROUND + 1))
                sweeps = np.median(rise[near]) >= RISE_S and np.median(clean[near]) < BEEP
                if sweeps and np.mean(stays[near]) >= SUB_SHARE:
                    run.append(i)
                    continue
            while run and clean[run[0]] >= BEEP_ALONE:
                run.pop(0)
            while run and clean[run[-1]] >= BEEP_ALONE:
                run.pop()
            if len(run) >= MIN_RUN:
                out.append([t[q] for q in run])
            run = []
        k = e
    return out


def wobbles(a) -> list[list[float]]:
    """The track's wobbles (`runs`), from its separated bass and synths; none in other music, or not separated yet."""
    from amadeus.audio import stems

    if getattr(a, "genre", "") not in GENRES or not getattr(a, "path", ""):
        return []
    path = Path(a.path)
    if not path.is_file():
        return []
    try:
        bass, other = stems.cached_part(path, "bass"), stems.cached_part(path, "other")
    except (OSError, ValueError):
        return []
    if bass is None or other is None:
        return []
    n = min(len(bass), len(other))
    return runs(bass[:n] + other[:n], stems.STEM_SR)
