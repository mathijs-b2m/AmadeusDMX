"""Afrobeats and amapiano, heard: amapiano's sound for the genre call, and the two voices each genre's lights dance to.

**Amapiano's sound.** EffNet-Discogs has no amapiano among its 400 styles: it hears the deep house it grew from (Deep
House, House, Tropical House, Downtempo) with a share of the Caribbean grooves its log drum and percussion recall
(Reggaeton, Dancehall), at a tempo house never takes: amapiano sits at 110–116 BPM, house at 120–128. FAMILY against
RIVALS (the faster, harder house and techno styles, pop and the Latin genres themselves), in BPM: the tempo does
most of the telling, the sound keeps a pop song or a slow house track at that tempo out.

**Afrobeats' voices** (the afro trigger): the kick, on every beat it plays and its runs (reggaeton's boom, read from
the low end), and the percussion's part (the snare, the clap and the rim on the slots of the bar they keep coming back
to: amadeus/audio/rhythm.py). Laid back where reggaeton is hot: the style plays them softer and rounder.

**Amapiano's voices** (the log trigger): the log drum, the deep plucked bass notes that carry the track, on and off
the beat. They share the kick band with the kick (amadeus/audio/kickruns.py) and are told from it by their ring: a
log drum note still sounds a fifth of a second on, a kick is gone. At least LOG_GAP_BEATS apart so a fast figure
never flickers; where the log drum rests, the kick. The other voice: the claps and shakers' part.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from amadeus import paths
from amadeus.audio import families, kickruns, rhythm
from amadeus.audio.dembow import boom
from amadeus.audio.model import Analysis

FAMILY = ("Electronic---Deep House", "Electronic---House", "Electronic---Tropical House", "Electronic---Downtempo",
          "Latin---Reggaeton", "Reggae---Dancehall", "Electronic---Bassline")  # fmt: skip
RIVALS = ("Electronic---Tech House", "Electronic---Progressive House", "Electronic---Electro House",
          "Electronic---Techno", "Electronic---Minimal", "Electronic---Trance", "Electronic---Euro House",
          "Electronic---Big Beat", "Electronic---Dance-pop", "Pop---Dance-pop", "Electronic---Nu-Disco",
          "Electronic---Disco", "Electronic---Synth-pop", "Hip Hop---Trap", "Latin---Cumbia", "Latin---Salsa",
          "Funk / Soul---Contemporary R&B", "Pop---Ballad", "Rock---Pop Rock")  # fmt: skip
BPM = (108.0, 118.0)  # amapiano's tempo (house is faster, Afrobeats and reggaeton mostly slower)
SOUND, LEAD = 0.3, 0.65  # this much in the family, leading its rivals this share of the time, in BPM: amapiano.
# Measured 2026-12-18: eight amapiano tracks (Royal MusiQ, Pushkin RSA, Sfarzo Rtee, MDU aka TRP, Cooper SA, Shakes &
# Les, Xduppy, Asake's amapiano-Afrobeats "Amapiano") 0.31–1.84 leading 0.68–1.0; of the 27 other cached tracks at
# that tempo the nearest were PNAU's "Cold Heart" remix 0.85 at 0.55, Frsh 0.81 at 0.61, and one miss, De Jeugd Van
# Tegenwoordig's electro "Bewuste Sabotage" 0.5 at 0.81. Deep and tech house score higher still, at 120–125 BPM.

PART_SHARE = 0.1  # a 16th of the bar with this share of the percussion's hits is part of its pattern
PART_MIN_PER_BAR = 0.5  # fewer pattern hits than this a bar (a loose, shaker-led groove): the snare's hits, thinned
LOG_GAP_BEATS = 0.5  # the log drum's notes, at least this far apart (its 16th figures: the strongest of each 8th)
MIN_GAP_S = 0.32  # and every voice's hits at least this far apart: a light hit faster flickers (at 112 BPM half a beat
# is 268 ms; Asake's loose percussion, thinned to half beats, made 30–200 fast cycles a rig)
LOG_RING_DB = -12.0  # a hit in the kick band whose level 150–250 ms on is within this of its peak rings: the log drum
# (measured on six amapiano tracks: off-beat hits, the log drum's, -4 to -12 dB, the kicks on the beat -13 to -52)
LOG_RING_S = (0.15, 0.25)
LOG_FILL_BEATS = 4  # a kick with no log drum note this near plays the voice (an intro, a stretch without it)


def judge(styles: np.ndarray, names: list[str]) -> dict:
    """From the Discogs style probabilities per judgement ((n, 400)): {"amapiano", "amapiano_lead"}."""
    return families.judge(styles, names, "amapiano", FAMILY, RIVALS)


def heard(f: dict) -> bool:
    """Does the track sound like amapiano: deep house's sound at amapiano's tempo?"""
    bpm = f.get("bpm", 0.0)
    bpm = bpm * 2 if bpm < BPM[0] / 1.5 else bpm  # (counted at half)
    return BPM[0] <= bpm <= BPM[1] and f.get("amapiano", 0.0) >= SOUND and f.get("amapiano_lead", 0.0) >= LEAD


def part(a: Analysis) -> tuple[np.ndarray, np.ndarray]:
    """The percussion's part: the snare, the clap and the rim on the slots of the bar they keep coming back to; with
    no such pattern (a loose, shaker-led groove: Asake's "Amapiano"), the snare's hits half a beat apart at least."""
    bars = max(len(a.beats) / 4, 1.0)
    beat = float(np.median(np.diff(a.beats))) if len(a.beats) > 1 else 0.5
    gap = _gap(beat, 0.5)
    t, s = rhythm.pattern_hits(a, ("snare",), 4, 16, PART_SHARE, gap / beat)
    if len(t) >= PART_MIN_PER_BAR * bars:
        return t, s
    st, ss = a.onsets.get("snare", (np.zeros(0), np.zeros(0)))
    t, s = _thinned(np.asarray(st, float), np.asarray(ss, float), gap)
    return t, np.clip(s, 0, 1).astype(np.float32)


def afro_voices(a: Analysis) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Afrobeats' two voices: (kick times, strengths, percussion times, strengths). The kick is reggaeton's boom
    without its fast runs (at Afrobeats' tempo an 8th is under MIN_GAP_S: a waterfall is reggaeton's alone)."""
    bt, bs = boom(a)
    beat = float(np.median(np.diff(a.beats))) if len(a.beats) > 1 else 0.5
    bt, bs = _thinned(bt, bs, _gap(beat, 0.5))
    return bt, bs.astype(np.float32), *part(a)


def _gap(beat: float, beats: float) -> float:
    """At least this far apart (seconds): `beats` of the beat, never under MIN_GAP_S."""
    return max(beats * beat, MIN_GAP_S)


def _thinned(t: np.ndarray, s: np.ndarray, gap: float) -> tuple[np.ndarray, np.ndarray]:
    """The hits at least `gap` apart: of hits closer than that, the strongest."""
    keep: list[int] = []
    for k in range(len(t)):
        if keep and t[k] - t[keep[-1]] < gap:
            if s[k] > s[keep[-1]]:
                keep[-1] = k
            continue
        keep.append(k)
    return t[keep], s[keep]


def log_drum(a: Analysis, cache_dir: Path = paths.CACHE) -> tuple[np.ndarray, np.ndarray]:
    """The log drum's notes (and the kick's, where it plays: they share the band), from the audio's kick band; at
    least LOG_GAP_BEATS apart. Without the audio: the boom."""
    path = Path(getattr(a, "path", "") or "")
    if len(a.beats) < 8:
        return np.zeros(0), np.zeros(0, np.float32)
    try:
        db, fps = kickruns._cached_envelope(path, cache_dir)
    except Exception:  # noqa: BLE001 - no audio: the low end's beats will do
        return boom(a)
    t, s = kickruns.kicks(db, fps, a.beats)
    beat = float(np.median(np.diff(a.beats)))
    rings = np.array([_ring(db, fps, x) >= LOG_RING_DB for x in t], bool)
    near = np.array([np.any(np.abs(t[rings] - x) <= LOG_FILL_BEATS * beat) for x in t], bool)
    keep = rings | ~near  # the log drum's notes, and the kick where it has none
    t, s = _thinned(t[keep], s[keep], _gap(beat, LOG_GAP_BEATS))
    return t, s.astype(np.float32)


def _ring(db: np.ndarray, fps: float, t: float) -> float:
    """How far (dB) the kick band's level 150–250 ms after a hit lies below its peak: a log drum rings, a kick dies."""
    f = int(t * fps)
    a, b = f + int(LOG_RING_S[0] * fps), f + int(LOG_RING_S[1] * fps)
    if b >= len(db):
        return -99.0
    return float(db[a:b].mean() - db[f : f + max(1, int(0.04 * fps))].max())


def log_voices(a: Analysis) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Amapiano's two voices: (log drum times, strengths, percussion times, strengths)."""
    return (*log_drum(a), *part(a))
