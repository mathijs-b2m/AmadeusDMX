"""The risers of a song: the tones that glide up into a drop or a landing, from where they start to where they end.

A riser is a line that climbs in the spectrum of the separated melodic part ("other"): seen in octaves it goes up
steadily, where a note stands still and a melody jumps. Every slope is tried at every place (`_lines`), and the same
for lines that fall: noise and busy chords make as many of the one as of the other, so a riser has to stand out from
the falling ones too. From where one is clear it is followed both ways, as long as it goes on."""

from __future__ import annotations

from pathlib import Path

import numpy as np

SR, HOP, WIN = 22050, 2205, 4096  # ten times a second
FPS = SR / HOP
LOW, HIGH, PER_OCTAVE = 150.0, 9500.0, 36
SLOPES = np.arange(0.06, 0.9, 0.03)  # octaves a second
SPAN_S = 2.0  # a line is judged over this long
CLEAR, OVER = 6.5, 2.0  # it is clear at this many dB out of its surroundings, so much more than any falling line
HOLDS = 2.8  # …and goes on as long as it is still this many
GAP_S = 0.8  # it may be hidden this long
MIN_S, MIN_OCTAVES = 2.5, 0.3  # shorter or flatter is no riser
PAUSE_S = 2.5  # (over a longer silence they don't: the last breath before a drop is shorter)
HOLD_S = 3.0  # at the top the lights wait for a drop that comes this soon
JOIN_S = 3.0  # the next line this soon after goes on with the same riser (a loud part hid it)


def _spectrum(y: np.ndarray) -> np.ndarray:
    """dB per tenth of a second and thirty-sixth of an octave."""
    n = max((len(y) - WIN) // HOP, 0)
    bins = int(np.log2(HIGH / LOW) * PER_OCTAVE)
    f = LOW * 2 ** (np.arange(bins) / PER_OCTAVE) * WIN / SR
    i, q, w = f.astype(int), (f % 1).astype(np.float32), np.hanning(WIN).astype(np.float32)
    out = np.zeros((n, bins), np.float32)
    for k in range(0, n, 512):
        at = np.arange(WIN)[None] + HOP * np.arange(k, min(k + 512, n))[:, None]
        m = np.abs(np.fft.rfft(y[at] * w, axis=1))
        out[k : k + 512] = m[:, i] * (1 - q) + m[:, i + 1] * q
    return 20 * np.log10(out + 1e-4)


def _moving(db: np.ndarray) -> np.ndarray:
    """What stands out among its neighbours, without the tones that stand still."""
    from scipy.ndimage import uniform_filter1d

    peaks = db - uniform_filter1d(db, PER_OCTAVE * 2 // 3 + 1, axis=1)
    still = uniform_filter1d(peaks, int(1.6 * FPS) | 1, axis=0)
    return np.clip(peaks - np.maximum(still, 0), -6, 12)


def _lines(x: np.ndarray, way: int) -> tuple[np.ndarray, np.ndarray]:
    """The best straight line through every place that climbs (way 1) or falls (-1): how clear, and its slope."""
    m = int(SPAN_S * FPS)
    off = np.arange(m) - m // 2
    side = int(SLOPES[-1] * SPAN_S / 2 * PER_OCTAVE) + 2
    pad = np.pad(x, ((m, m), (side, side)), constant_values=-3)
    best, slope = np.full(x.shape, -9.0, np.float32), np.zeros(x.shape, np.float32)
    for s in SLOPES:
        acc = np.zeros_like(x)
        for k, d in zip(off, np.round(way * s * off / FPS * PER_OCTAVE).astype(int)):
            acc += pad[m + k : m + k + x.shape[0], side + d : side + d + x.shape[1]]
        acc /= m
        up = acc > best
        best[up], slope[up] = acc[up], s
    return best, slope


def _follow(best: np.ndarray, slope: np.ndarray, k: int, j: int, way: int) -> list[tuple[int, float]]:
    """The line from frame k, bin j on, forwards or back: its (frame, bin)s."""
    out, at, s, lost = [], float(j), float(slope[k, j]), 0
    last = 0
    while 0 <= (k := k + way) < len(best) and lost <= GAP_S * FPS:
        at += way * s / FPS * PER_OCTAVE
        a = int(round(at)) - 1
        if a < 0 or a + 3 > best.shape[1]:
            break
        q = a + int(best[k, a : a + 3].argmax())
        if best[k, q] >= HOLDS and abs(slope[k, q] - s) <= 0.1:
            at, s, lost = 0.5 * at + 0.5 * q, 0.8 * s + 0.2 * float(slope[k, q]), 0
            last = len(out) + 1
        else:
            lost += 1
        out.append((k, at))
    return out[:last]


def measure(y: np.ndarray) -> list[tuple[float, float]]:
    """The risers in the melodic part `y` (mono at SR): (start, end) in seconds."""
    if len(y) < 10 * WIN:
        return []
    x = _moving(_spectrum(y))
    best, slope = _lines(x, 1)
    falls = _lines(x, -1)[0].max(1)
    around = max(int(SPAN_S * FPS / 2), 1)
    falls = np.array([falls[max(k - around, 0) : k + around + 1].max() for k in range(len(falls))])
    clear = np.where(best >= np.maximum(CLEAR, falls[:, None] + OVER), best, 0.0)
    found: list[tuple[float, float]] = []
    for _ in range(400):
        k, j = np.unravel_index(int(clear.argmax()), clear.shape)
        if clear[k, j] <= 0:
            break
        path = [*_follow(best, slope, k, j, -1)[::-1], (int(k), float(j)), *_follow(best, slope, k, j, 1)]
        for q, at in path:
            clear[q, max(int(at) - 4, 0) : int(at) + 5] = 0
        a, b = ((q * HOP + WIN / 2) / SR for q in (path[0][0], path[-1][0]))
        if b - a >= MIN_S and path[-1][1] - path[0][1] >= MIN_OCTAVES * PER_OCTAVE:
            found.append((a, b))
    out: list[tuple[float, float]] = []
    for a, b in sorted(found):  # (its overtones climb along with it: one riser)
        if out and a - out[-1][1] <= JOIN_S:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def load(path: str | Path | None) -> list[tuple[float, float]]:
    """A song's risers, when its parts were separated."""
    from amadeus.audio import stems

    try:
        y = stems.cached_part(path, "other") if path else None
    except (OSError, ValueError):
        y = None
    return measure(np.asarray(y, np.float32)) if y is not None and len(y) else []


def place(found: list[tuple[float, float]], blocks: list[dict], beats, taken=(), quiet=None) -> list[dict]:
    """The risers the lights climb with: outside the drops, their top on a beat and held until the drop when that comes
    right after: {t, end, until, accent}. `taken`: stretches that have the heads already;
    `quiet(a, b)`: whether the music drops out there (then nothing is held)."""
    beats = np.asarray(beats, float)
    out = []
    for a, end in found:
        if len(beats) < 2:
            break
        for b in blocks:  # (what starts in a drop, or just before it: the drop has its own to do)
            if b["role"] == "drop" and b["t"] - MIN_S < a < b["end"]:
                a = b["end"]
        drop = next((b["t"] for b in blocks if b["role"] == "drop" and b["t"] >= a - 0.05), None)
        end = float(beats[int(np.abs(beats - end - 0.1).argmin())])
        until = end
        if drop is not None and drop <= end + HOLD_S:
            end, until = min(end, drop), drop
            if quiet is not None and until - end > PAUSE_S and quiet(end, until):
                until = end
        a = max([a, *(y for x, y in taken if x < end and y > a)])
        if end - a < MIN_S or any(x < until and y > a for x, y in taken):
            continue
        block = next((b for b in reversed(blocks) if b["t"] <= end - 0.1), None)
        if block is not None:
            out.append({"t": round(a, 3), "end": round(end, 3), "until": round(until, 3), "accent": block["accent"]})
    for r, after in zip(out, out[1:]):  # (the next one starts low again)
        r["until"] = max(min(r["until"], after["t"] - 1.0), r["end"])
        after["t"] = max(after["t"], r["until"])
    return [r for r in out if r["end"] - r["t"] >= MIN_S]
