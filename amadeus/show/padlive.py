"""The expressive pads, live: the app sends each pad as it goes down and comes up (a MIDI pad or a key), the taps
are stamped with where the song playing is, as heard, and at the next section the song's show is written again
from the song and the taps together (timecode/pads.py reads them). Lights never answer a tap directly.

The app's messages (over the feed's websocket):
- `{"type": "pad", "pad": 0..3, "down": true|false, "vel": 0..1}`: a pad down or up;
- `{"type": "pad", "forget": true}`: forget what was trained on the song playing;
- `{"type": "feel", "value": 0..1 | null}`: the song's feel dial (null: Auto, heard from the song).
"""

from __future__ import annotations

import time
from pathlib import Path

from amadeus.timecode import pads

MAX_HOLD_S = 8.0  # a pad left down longer than this (a key stuck, the window lost focus) counts as this long


class PadTaps:
    def __init__(self, shows):
        self.shows = shows
        self.now: tuple[str, float, float, float] | None = None  # (file, song time as heard, when, speed)
        self.down: dict[int, tuple[str, float, float]] = {}  # pad → (file, when in the song, velocity)
        self.fresh: dict[str, list[pads.Tap]] = {}  # file → taps since the last training
        self.phrase: dict[str, int] = {}
        self.trained: dict[str, int] = {}  # file → taps trained (for the app)

    # ------------------------------------------------------------ from the light loop

    def playing(self, file: str | None, t_heard: float, speed: float, i: int, now: float | None = None):
        """The song the heads follow, where it is as heard, and its phrase: a new phrase trains what was tapped."""
        now = time.monotonic() if now is None else now
        if not file:
            self.now = None
            return
        self.now = (file, t_heard, now, speed or 1.0)
        if self.phrase.get(file) != i:
            self.phrase[file] = i
            self.train(file)

    def train(self, file: str) -> bool:
        taps = self.fresh.pop(file, [])
        if not taps:
            return False
        d = pads.add(file, taps)
        self.trained[file] = len(d["taps"])
        print(f"  ✋ {Path(file).name}: {len(taps)} taps on the pads, the show is written again with them", flush=True)
        self.shows.retrain(file)
        return True

    # ------------------------------------------------------------ from the app

    def song_time(self, now: float | None = None) -> tuple[str, float] | None:
        if self.now is None:
            return None
        file, t, when, speed = self.now
        now = time.monotonic() if now is None else now
        return file, t + (now - when) * speed

    def message(self, m: dict, now: float | None = None) -> bool:
        kind = m.get("type")
        if kind == "feel":
            at = self.song_time(now)
            if at is None:
                return False
            value = m.get("value")
            pads.set_feel(at[0], None if value is None else float(value))
            print(f"  ◐ {Path(at[0]).name}: feel {'Auto' if value is None else f'{float(value):.2f}'}", flush=True)
            self.shows.retrain(at[0])
            return True
        if kind != "pad":
            return False
        at = self.song_time(now)
        if at is None:
            return False
        file, t = at
        if m.get("forget"):
            self.fresh.pop(file, None)
            self.down.clear()
            if pads.forget(file):
                self.trained[file] = 0
                print(f"  ✋ {Path(file).name}: training forgotten", flush=True)
                self.shows.retrain(file)
            return True
        pad = int(m.get("pad", 0)) % pads.PADS
        vel = float(min(max(m.get("vel", 0.8), 0.0), 1.0))
        if m.get("down", True):
            self.down[pad] = (file, t, vel)
            return True
        started = self.down.pop(pad, None)
        if started is None or started[0] != file:  # (came up on another song: nothing to keep)
            return True
        hold = min(max(t - started[1], 0.0), MAX_HOLD_S)
        self.fresh.setdefault(file, []).append(pads.Tap(started[1], pad, started[2], hold))
        return True

    def status(self, file: str | None, engine=None) -> dict:
        """For the app: how many taps the song has trained, what the engine read in the section playing, its feel."""
        if not file:
            return {}
        tape = getattr(engine, "tc_tape", None) or {}
        at = self.song_time()
        says = ""
        if at is not None and at[0] == file:
            says = next((e["says"] for e in tape.get("expression", []) if e["start"] <= at[1] < e["end"]), "")
        if file not in self.trained:
            self.trained[file] = len(pads.load(file)["taps"])
        return {
            "trained": self.trained[file],
            "fresh": len(self.fresh.get(file, [])),
            "says": says,
            "feel": pads.feel(file),  # the dial, None: Auto
            "heard": tape.get("feel"),  # what the show plays at (the dial, or heard)
            "calm": bool(tape.get("calm")),
        }
