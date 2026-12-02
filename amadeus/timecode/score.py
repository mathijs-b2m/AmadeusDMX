"""The score: a track written out part by part, every note at its time, how long it rings and how high it is.

A timecode show is played from this, not from the mix's onsets: each part (a **lane**) gets lights of its own
for the whole song, so a listener sees the riff they hear, every time it comes back. The lanes:

- `kick`, `snare`: the drummer, from the separated drums (amadeus/audio/drums.py), else the mix's onsets;
- `hat`: the hats (the analysis' onsets), kept for the editor; the rules don't light them;
- `bass`: the bass line, one note at a time, from the separated bass (amadeus/audio/notes.py);
- `lead`: the melody of the separated melodic part ("other": synths, guitars, keys), its top line;
- `chord`: where that part strikes three notes or more at once (stabs, power chords);
- `vocal`: the sung line, only where a voice really sings the lead (amadeus/audio/stems.py, vocal_presence);
- `impact`: the very biggest hits of the whole mix (amadeus/audio/hits.py).

Without separated parts the melody comes from the whole mix (its top line), and there are no bass or vocal lanes;
without the audio at all, from the analysis' melody onsets.

**Motifs:** a lane's bars are compared by their rhythm (on a 1/16 grid) and their shape (the steps between the
notes); bars that match share a motif number. A riff that comes back gets its number back, and the show plays it
the same way again.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from amadeus.audio import drums, stems
from amadeus.audio import notes as notelib

VERSION = 1
LANES = ("impact", "kick", "snare", "hat", "bass", "lead", "chord", "vocal")
MELODIC = ("bass", "lead", "chord", "vocal")
MIN_VEL = 0.3  # notes the model is less sure of than this aren't played
CHORD_NOTES = 3  # this many notes starting together (within CHORD_S) are a chord
CHORD_S = 0.035
MOTIF_MATCH = 0.6  # bars this alike (their notes, by place and step) play the same motif
GRID = 16  # a bar's places


@dataclass
class Lane:
    name: str
    t: np.ndarray
    dur: np.ndarray
    pitch: np.ndarray  # MIDI note (drums: 0)
    vel: np.ndarray  # 0..1
    motif: np.ndarray = field(default_factory=lambda: np.zeros(0, int))  # per note; -1: none
    source: str = ""  # "stem", "mix"

    def __len__(self) -> int:
        return len(self.t)

    def between(self, a: float, b: float) -> np.ndarray:
        return np.flatnonzero((self.t >= a) & (self.t < b))


@dataclass
class Score:
    lanes: dict[str, Lane]
    bars: np.ndarray  # downbeat times
    duration: float

    def summary(self) -> dict:
        return {n: {"notes": len(ln), "source": ln.source, "motifs": int(ln.motif.max() + 1) if len(ln.motif) else 0}
                for n, ln in self.lanes.items()}  # fmt: skip


def _lane(name, t, dur, pitch, vel, source) -> Lane:
    t = np.asarray(t, float)
    k = np.argsort(t, kind="stable")
    as_ = lambda x: np.asarray(x, float)[k] if len(np.asarray(x)) else np.zeros(0)  # noqa: E731
    return Lane(name, t[k], as_(dur), as_(pitch), as_(vel), source=source)


def _from_notes(name: str, n: notelib.Notes, source: str) -> Lane:
    return _lane(name, n.t, n.dur, n.pitch, n.vel, source)


def _chords(n: notelib.Notes) -> notelib.Notes:
    """The moments the part strikes CHORD_NOTES notes or more at once: one chord each, as long as they ring
    together, at their mean pitch."""
    if not len(n):
        return n
    n = n.sorted()
    out = []
    k = 0
    while k < len(n):
        j = k
        while j + 1 < len(n) and n.t[j + 1] - n.t[k] < CHORD_S:
            j += 1
        if j - k + 1 >= CHORD_NOTES:
            g = slice(k, j + 1)
            out.append((n.t[k], float(np.median(n.dur[g])), float(np.mean(n.pitch[g])), float(np.max(n.vel[g]))))
        k = j + 1
    if not out:
        return notelib.Notes.empty()
    a = np.array(out)
    return notelib.Notes(a[:, 0], a[:, 1], a[:, 2], a[:, 3])


def _strong(n: notelib.Notes) -> notelib.Notes:
    k = n.vel >= MIN_VEL
    return notelib.Notes(n.t[k], n.dur[k], n.pitch[k], n.vel[k])


def _sung(n: notelib.Notes, path) -> notelib.Notes:
    """Only the notes where a voice really sings the lead (a song's separated vocals are its loudest part; an
    instrumental track's are leftovers)."""
    got = stems.vocal_presence(path)
    if got is None or not len(n):
        return n
    sung, _alive, fps = got
    f = np.clip((n.t * fps).astype(int), 0, len(sung) - 1)
    k = np.asarray(sung, bool)[f]
    return notelib.Notes(n.t[k], n.dur[k], n.pitch[k], n.vel[k])


def motifs(lane: Lane, bars: np.ndarray) -> np.ndarray:
    """Per note, the number of the motif its bar plays (bars alike by rhythm and steps share one); -1 for notes
    outside the bars or in a bar with a single note."""
    out = np.full(len(lane), -1, int)
    if len(lane) < 2 or len(bars) < 2:
        return out
    protos: list[set] = []
    for b in range(len(bars) - 1):
        a, z = bars[b], bars[b + 1]
        idx = lane.between(a, z)
        if len(idx) < 2:
            continue
        place = np.clip(np.round((lane.t[idx] - a) / (z - a) * GRID).astype(int), 0, GRID - 1)
        p = lane.pitch[idx]
        step = np.round(p - p[0]).astype(int) if np.any(p) else np.zeros(len(idx), int)
        sig = set(zip(place.tolist(), step.tolist()))
        best, best_sim = -1, 0.0
        for m, proto in enumerate(protos):
            sim = len(sig & proto) / max(len(sig | proto), 1)
            if sim > best_sim:
                best, best_sim = m, sim
        if best_sim < MOTIF_MATCH:
            protos.append(sig)
            best = len(protos) - 1
        out[idx] = best
    return out


def build(a) -> Score:
    """The score of an analysed track (its parts transcribed once, cached in .cache/notes)."""
    lanes: dict[str, Lane] = {}
    bars = np.asarray(a.beats[a.downbeats] if len(a.downbeats) else a.beats[::4], float)
    h = getattr(a, "hits", None)
    if h is not None and len(h):
        k = np.flatnonzero(np.asarray(h.impact, bool))
        lanes["impact"] = _lane("impact", h.t[k], np.full(len(k), 0.25), np.zeros(len(k)), h.strength[k], "mix")
    kit = drums.kit(a)
    beat = float(np.median(np.diff(a.beats))) if len(a.beats) > 1 else 0.5
    lanes["kick"] = _lane("kick", kit.kick_t, np.full(len(kit.kick_t), 0.5 * beat), np.zeros(len(kit.kick_t)),
                          kit.kick_s, kit.source)  # fmt: skip
    lanes["snare"] = _lane("snare", kit.snare_t, kit.snare_ring, np.zeros(len(kit.snare_t)), kit.snare_s, kit.source)
    ht, hs = a.onsets.get("hat", (np.zeros(0), np.zeros(0)))
    lanes["hat"] = _lane("hat", ht, np.full(len(ht), 0.05), np.zeros(len(ht)), hs, "mix")
    path = a.path if a.path and Path(a.path).exists() else None
    if path and not notelib.available():
        path = None  # no note model to hear it with: the analysis' melody onsets below
    other = stems.cached_part(path, "other") if path else None
    if other is not None:
        poly = _strong(notelib.load_or_transcribe(path, "other", other, stems.STEM_SR))
        lanes["lead"] = _from_notes("lead", notelib.monophonic(poly, "high"), "stem")
        lanes["chord"] = _from_notes("chord", _chords(poly), "stem")
        bass = stems.cached_part(path, "bass")
        if bass is not None:
            bn = _strong(notelib.load_or_transcribe(path, "bass", bass, stems.STEM_SR))
            bn = notelib.Notes(*(x[bn.pitch < 64] for x in (bn.t, bn.dur, bn.pitch, bn.vel)))
            lanes["bass"] = _from_notes("bass", notelib.monophonic(bn, "low"), "stem")
        voc = stems.cached_part(path, "vocals")
        if voc is not None:
            vn = _sung(_strong(notelib.load_or_transcribe(path, "vocals", voc, stems.STEM_SR)), path)
            lanes["vocal"] = _from_notes("vocal", notelib.monophonic(vn, "high"), "stem")
    elif path:
        import soundfile as sf

        x, sr = sf.read(path, dtype="float32", always_2d=True)
        poly = _strong(notelib.load_or_transcribe(path, "mix", x.mean(axis=1), sr))
        high = notelib.Notes(*(v[poly.pitch >= 55] for v in (poly.t, poly.dur, poly.pitch, poly.vel)))
        lanes["lead"] = _from_notes("lead", notelib.monophonic(high, "high"), "mix")
        lanes["chord"] = _from_notes("chord", _chords(poly), "mix")
    elif a.synth_notes is not None and len(a.synth_notes[0]):  # no audio to hear: the analysis' melody onsets
        t, v, p = (np.asarray(x, float) for x in a.synth_notes)
        dur = np.clip(np.r_[np.diff(t), 0.5], 0.05, 0.5)
        lanes["lead"] = _lane("lead", t, dur, 48 + 24 * np.clip(p, 0, 1), np.clip(v, 0, 1), "onsets")
    for lane in lanes.values():
        lane.motif = motifs(lane, bars) if lane.name in MELODIC + ("kick", "snare") else np.full(len(lane), -1)
    return Score(lanes, bars, float(a.duration))
