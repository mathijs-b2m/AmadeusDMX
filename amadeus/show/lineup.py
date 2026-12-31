"""Lining a streamed track's copy up with what the DJ software really plays.

The copy a show is made from (sources/streamed.py) is the same recording, but another upload: it can start with a
second of silence the stream doesn't have (Shot Me Down: the whole show 0.98 s late). Its length says nothing about
that. djay sends each deck's sound level with its position, 50 times a second
(djay_osc.py): the rises and falls of that level, laid over the copy's own, say where in the copy the music is.

Every WINDOW_S of music heard gives one reading: how much later the same moment comes in the copy, taken only when it
fits well and clearly better than any other place. Readings that agree move the show. What is found is kept beside
the copy: the next time the show is right from the first second."""

from __future__ import annotations

import json
import threading
from collections import deque
from pathlib import Path

import numpy as np

RATE = 100  # the levels compared, per second (about: whole samples each)
WINDOW_S = 8.0
REACH_S = 2.5  # how far off a copy can be (its length is within a second or so of the stream's)
FALL_DB_S = 64.0  # a level meter falls back this fast
FLOOR_DB = -50.0  # quieter than this says nothing
MATCH, CLEAR = 0.7, 0.08  # a reading's correlation at least, and this much above any place NEAR_S or more away
NEAR_S = 0.15
FEW, AGREE_S = 2, 0.08  # at least this many readings that agree this well before the show moves
IGNORE_S = 0.04  # closer than this is in place: the meter itself is no more exact
KEEP = 40


def envelope(path: str) -> tuple[np.ndarray, float]:
    """The copy's level as a meter shows it (dB), and how many of them a second."""
    import soundfile as sf

    out = []
    with sf.SoundFile(path) as f:
        hop = f.samplerate // RATE
        for block in f.blocks(blocksize=hop * RATE * 10, dtype="float32", always_2d=True):
            n = len(block) // hop
            out.append(np.abs(block[: n * hop]).max(1).reshape(n, hop).max(1))
        rate = f.samplerate / hop
    db = 20 * np.log10(np.concatenate(out) + 1e-6) if out else np.zeros(0)
    ramp = FALL_DB_S / rate * np.arange(len(db))  # (peak held, falling at a steady rate)
    return np.maximum.accumulate(db + ramp) - ramp, rate


def reading(pos: np.ndarray, level: np.ndarray, env: np.ndarray, rate: float) -> float | None:
    """How much later in the copy the music at `pos` comes (s), or None when that isn't clear."""
    if np.std(level) < 0.5 or np.mean(level > FLOOR_DB) < 0.8:
        return None
    x = (level - level.mean()) / np.std(level)
    lags = np.arange(-REACH_S, REACH_S + 0.005, 0.01)
    at = np.arange(len(env)) / rate
    fit = np.full(len(lags), -1.0)
    for k, lag in enumerate(lags):
        y = np.interp(pos + lag, at, env)
        s = np.std(y)
        if s > 0.3:
            fit[k] = float(np.mean(x * (y - y.mean())) / s)
    best = int(np.argmax(fit))
    others = fit[np.abs(lags - lags[best]) > NEAR_S]
    if fit[best] < MATCH or fit[best] - others.max() < CLEAR or best in (0, len(lags) - 1):
        return None
    return float(lags[best])


def agreed(lags) -> float | None:
    """The offset the readings agree on, or None."""
    if len(lags) < FEW:
        return None
    mid = float(np.median(lags))
    near = sum(abs(x - mid) <= AGREE_S for x in lags)
    return mid if near >= max(FEW, 0.6 * len(lags)) else None


class Copy:
    """One copy: what djay's level said about it, and where to play it."""

    def __init__(self, file: str, audio: str):
        self.file, self.audio = file, audio
        self.beside = Path(file).with_suffix(".json")  # (the copy's own: where it came from)
        self.readings: deque[float] = deque(maxlen=KEEP)
        self.heard: list[tuple[float, float]] = []
        self.env: tuple[np.ndarray, float] | None = None
        self.busy = False
        self.offset = 0.0
        try:
            self.offset = float(json.loads(self.beside.read_text(encoding="utf-8")).get("lineup") or 0.0)
        except (OSError, ValueError, TypeError, AttributeError):
            pass

    def at(self, pos: float) -> float:
        """Where in the copy the stream's position is."""
        return pos + self.offset

    def hear(self, pos: float, level: float):
        """The deck's level at a position. A jump starts a new stretch: only music in one piece is compared."""
        if self.heard and not 0.0 < pos - self.heard[-1][0] < 0.5:
            if pos == self.heard[-1][0]:
                return
            self.heard = []
        self.heard.append((pos, level))
        if pos - self.heard[0][0] >= WINDOW_S and not self.busy:
            heard, self.heard, self.busy = self.heard, [], True
            threading.Thread(target=self._compare, args=(np.array(heard),), daemon=True, name="lineup").start()

    def _compare(self, heard: np.ndarray):
        try:
            if self.env is None:
                self.env = envelope(self.audio)
            lag = reading(heard[:, 0], heard[:, 1], *self.env)
            if lag is not None:
                self.readings.append(lag)
                self.settle()
        except Exception as e:  # (never the show's problem: the copy plays on as it was)
            print(f"  ⚠ lining up {Path(self.file).stem}: {e}", flush=True)
        finally:
            self.busy = False

    def settle(self):
        new = agreed(self.readings)
        if new is None:
            return
        new = 0.0 if abs(new) < IGNORE_S else round(new, 3)
        if abs(new - self.offset) < IGNORE_S / 2:
            return
        self.offset = new
        print(f"  ⇥ {Path(self.file).stem}: the copy runs {abs(new) * 1000:.0f} ms "
              f"{'behind' if new >= 0 else 'ahead of'} what plays: lined up", flush=True)  # fmt: skip
        try:
            meta = json.loads(self.beside.read_text(encoding="utf-8"))
            meta["lineup"] = new
            self.beside.write_text(json.dumps(meta, indent=1), encoding="utf-8")
        except (OSError, ValueError):
            pass  # (measured again next time)


class Lineup:
    """The copies on the decks."""

    def __init__(self):
        self.copies: dict[str, Copy] = {}

    def at(self, deck, a, pos: float) -> float:
        """Where in its copy `deck` plays. Learns from the level it sends, when it sends one."""
        c = self.copies.get(deck.file)
        if c is None:
            c = self.copies[deck.file] = Copy(deck.file, str(a.path))
        if deck.play and deck.level is not None:
            c.hear(*deck.level)
        return c.at(pos)
