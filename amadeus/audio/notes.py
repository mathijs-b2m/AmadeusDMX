"""Notes with their length and pitch: what a timecode show plays (amadeus/timecode).

The onsets the analysis finds say *when* something sounds; a timecode show also needs *which note* and *how long
it rings*, so a held note can hold its light and a melody can climb across the rig. This is Spotify's
basic-pitch (Apache-2.0, `models/basic_pitch_nmp.onnx`, licence in `licenses/basic-pitch-LICENSE.txt`), run on a
separated instrument (amadeus/audio/stems.py) or on the whole mix, with its own note-making step redone in numpy
(the basic_pitch package needs TensorFlow, which doesn't install on the engine's Python).

The model hears 2 s windows at 22050 Hz and gives, per frame of 256 samples (~11.6 ms) and per piano key, how
sure it is that a note starts and that a note sounds. Notes are made from that as basic-pitch does: a note starts
at a peak of the onsets, lasts while its key keeps sounding (with a little tolerance), and the energy that is
left over (notes without a clear onset: a legato line) makes notes of its own ("melodia trick").
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from scipy import signal

from amadeus import paths, system

VERSION = 1
MODEL = Path(__file__).with_name("models") / "basic_pitch_nmp.onnx"
SR = 22050
HOP = 256
WINDOW = 43844  # samples per model window (2 s less a hop)
OVERLAP_FRAMES = 30  # windows overlap by this many frames; half of it is cut from either side
OVERLAP = OVERLAP_FRAMES * HOP
STEP = WINDOW - OVERLAP
MIDI_OFFSET = 21  # key 0 = A0
KEYS = 88
LATENCY_S = 0.0  # the model's own offset, measured with tones (tests/test_notes.py)

ONSET_THRESH = 0.5
FRAME_THRESH = 0.3
MIN_NOTE_S = 0.127
ENERGY_TOL = 11  # frames a note may dip below FRAME_THRESH and still go on


@dataclass
class Notes:
    t: np.ndarray  # start, seconds
    dur: np.ndarray  # seconds
    pitch: np.ndarray  # MIDI note number
    vel: np.ndarray  # 0..1: how loud/sure

    def __len__(self) -> int:
        return len(self.t)

    @staticmethod
    def empty() -> Notes:
        z = np.zeros(0)
        return Notes(z, z.copy(), z.copy(), z.copy())

    def sorted(self) -> Notes:
        k = np.argsort(self.t, kind="stable")
        return Notes(self.t[k], self.dur[k], self.pitch[k], self.vel[k])


_session = None


def available() -> bool:
    """Whether notes can be transcribed here (onnxruntime installed: the apps ship it, a bare engine may not)."""
    try:
        import onnxruntime  # noqa: F401
    except ImportError:
        return False
    return True


def _model():
    global _session
    if _session is None:
        import onnxruntime as ort

        opts = ort.SessionOptions()
        opts.intra_op_num_threads = max(1, system.physical_cores() - 1)
        _session = ort.InferenceSession(str(MODEL), opts, providers=["CPUExecutionProvider"])
    return _session


def activations(audio: np.ndarray, sr: int = SR) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Per frame: its time (s), the note activations (frames × 88) and the onset activations (frames × 88)."""
    x = np.asarray(audio, np.float32)
    if x.ndim > 1:
        x = x.mean(axis=1 if x.shape[1] <= 2 else 0)
    if sr != SR:
        g = np.gcd(int(sr), SR)
        x = signal.resample_poly(x, SR // g, int(sr) // g).astype(np.float32)
    n = len(x)
    x = np.concatenate([np.zeros(OVERLAP // 2, np.float32), x])
    starts = list(range(0, max(len(x) - OVERLAP, 1), STEP))
    wins = np.zeros((len(starts), WINDOW, 1), np.float32)
    for k, s in enumerate(starts):
        seg = x[s : s + WINDOW]
        wins[k, : len(seg), 0] = seg
    sess = _model()
    name = sess.get_inputs()[0].name
    outs = {o.name: o for o in sess.get_outputs()}
    order = [o.name for o in sess.get_outputs()]
    notes_l, onsets_l, times_l = [], [], []
    cut = OVERLAP_FRAMES // 2
    for b in range(0, len(wins), 16):
        res = dict(zip(order, sess.run(None, {name: wins[b : b + 16]})))
        note, onset = _which(res, outs)
        for k in range(note.shape[0]):
            w = b + k
            keep = slice(cut, note.shape[1] - cut)
            notes_l.append(note[k, keep])
            onsets_l.append(onset[k, keep])
            frames = np.arange(cut, note.shape[1] - cut)
            times_l.append((starts[w] + frames * HOP - OVERLAP // 2) / SR)
    times = np.concatenate(times_l) - LATENCY_S
    note, onset = np.concatenate(notes_l), np.concatenate(onsets_l)
    keep = times < n / SR
    return times[keep], note[keep], onset[keep]


def _which(res: dict, outs: dict) -> tuple[np.ndarray, np.ndarray]:
    """The model's two 88-key outputs: the onsets are the spiky one (short peaks), the notes the held one."""
    pair = [v for v in res.values() if v.shape[-1] == KEYS]
    a, b = pair
    # basic-pitch's ONNX export: StatefulPartitionedCall:1 = note, :2 = onset (checked: the onsets are sparser)
    names = [n for n, v in res.items() if v.shape[-1] == KEYS]
    if names == ["StatefulPartitionedCall:2", "StatefulPartitionedCall:1"]:
        return b, a
    if names == ["StatefulPartitionedCall:1", "StatefulPartitionedCall:2"]:
        return a, b
    return (a, b) if a.mean() > b.mean() else (b, a)


def _inferred_onsets(onsets: np.ndarray, frames: np.ndarray, n_diff: int = 2) -> np.ndarray:
    """Onsets where the note activations jump up, too (a note the onset head missed)."""
    diffs = []
    for n in range(1, n_diff + 1):
        padded = np.concatenate([np.zeros((n, frames.shape[1])), frames])
        diffs.append(padded[n:] - padded[:-n])
    d = np.min(diffs, axis=0)
    d[d < 0] = 0
    d[:n_diff] = 0
    if d.max() > 0:
        d = onsets.max() * d / d.max()
    return np.maximum(onsets, d)


def _make(times, frames, onsets, onset_thresh=ONSET_THRESH, frame_thresh=FRAME_THRESH) -> Notes:
    n = frames.shape[0]
    if n < 3:
        return Notes.empty()
    fps = 1.0 / max(float(np.median(np.diff(times))), 1e-6)
    min_len = int(round(MIN_NOTE_S * fps))
    onsets = _inferred_onsets(onsets, frames)
    peaks = np.zeros_like(onsets)
    pk = signal.argrelmax(onsets, axis=0)
    peaks[pk] = onsets[pk]
    ti, fi = np.where(peaks >= onset_thresh)
    order = np.argsort(-ti, kind="stable")  # from the end, as basic-pitch does
    ti, fi = ti[order], fi[order]
    left = frames.copy()
    out = []
    for start, f in zip(ti, fi):
        if start >= n - 1:
            continue
        i, k = start + 1, 0
        while i < n - 1 and k < ENERGY_TOL:
            k = k + 1 if left[i, f] < frame_thresh else 0
            i += 1
        i -= k
        if i - start <= min_len:
            continue
        left[start:i, max(f - 1, 0) : f + 2] = 0
        out.append((start, i, f, float(frames[start:i, f].mean())))
    # the melodia trick: what's left over that still clearly sounds makes notes too
    while True:
        m = int(np.argmax(left))
        mid, f = divmod(m, KEYS)
        if left[mid, f] <= frame_thresh:
            break
        left[mid, f] = 0
        i, k = mid + 1, 0
        while i < n - 1 and k < ENERGY_TOL:
            k = k + 1 if left[i, f] < frame_thresh else 0
            left[i, max(f - 1, 0) : f + 2] = 0
            i += 1
        end = i - 1 - k
        i, k = mid - 1, 0
        while i > 0 and k < ENERGY_TOL:
            k = k + 1 if left[i, f] < frame_thresh else 0
            left[i, max(f - 1, 0) : f + 2] = 0
            i -= 1
        start = i + 1 + k
        if end - start <= min_len:
            continue
        out.append((start, end, f, float(frames[start:end, f].mean())))
    if not out:
        return Notes.empty()
    a = np.array(out, float)
    s, e = a[:, 0].astype(int), a[:, 1].astype(int)
    t0 = times[s]
    t1 = times[np.minimum(e, n - 1)]
    return Notes(t0, np.maximum(t1 - t0, 1.0 / fps), a[:, 2] + MIDI_OFFSET, np.clip(a[:, 3], 0, 1)).sorted()


def transcribe(audio: np.ndarray, sr: int = SR, onset_thresh: float = ONSET_THRESH) -> Notes:
    times, frames, onsets = activations(audio, sr)
    return _make(times, frames, onsets, onset_thresh=onset_thresh)


def monophonic(notes: Notes, prefer: str = "high") -> Notes:
    """One note at a time (the line a listener follows): of notes starting together the highest (a lead, a
    voice) or the lowest (the bass); a note is cut where the next one starts."""
    if not len(notes):
        return notes
    n = notes.sorted()
    keep: list[int] = []
    k = 0
    while k < len(n):
        j = k
        while j + 1 < len(n) and n.t[j + 1] - n.t[k] < 0.03:
            j += 1
        grp = range(k, j + 1)
        pick = max(grp, key=lambda q: (n.pitch[q] if prefer == "high" else -n.pitch[q], n.vel[q]))
        keep.append(pick)
        k = j + 1
    idx = np.array(keep)
    t, d, p, v = n.t[idx], n.dur[idx].copy(), n.pitch[idx], n.vel[idx]
    if len(t) > 1:
        d[:-1] = np.minimum(d[:-1], np.diff(t))
    return Notes(t, d, p, v)


# ---------------------------------------------------------------- cache


def _key(path: Path, part: str) -> str:
    st = path.stat()
    return hashlib.sha1(f"{path.resolve()}|{st.st_size}|{st.st_mtime}|{part}|v{VERSION}".encode()).hexdigest()[:12]


def load_or_transcribe(path: str | Path, part: str, audio: np.ndarray, sr: int, cache_dir: Path = paths.CACHE) -> Notes:
    """A part's notes, cached per track and part ("other", "bass", "vocals", "mix")."""
    path = Path(path)
    f = system.fit(Path(cache_dir) / "notes", path.stem, f".{part}.{_key(path, part)}.npz")
    if f.exists():
        z = np.load(f)
        return Notes(z["t"], z["dur"], z["pitch"], z["vel"])
    got = transcribe(audio, sr)
    f.parent.mkdir(parents=True, exist_ok=True)
    system.save_npz(f, t=got.t, dur=got.dur, pitch=got.pitch, vel=got.vel)
    return got
