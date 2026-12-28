"""The show's background work, the track that plays first.

Two songs loaded, one of them playing: the lights need the playing one's show now, the other's in a few minutes. So
the jobs aren't done in the order they came in: a playing track's go first, and what is heavy for another track waits
until the playing one is through that step (the steps, in order: its first show, its separated instruments, the
model's plan). The model's plan is no work for this computer: nobody waits for another's.

Tracks come and go faster than a slow computer separates them (minutes each): one separation at a time, and one for
a track that left the decks gives way (`gives_way`), or two songs nobody plays keep the playing one in the dark.
"""

from __future__ import annotations

import threading
import traceback
from itertools import count

SHOW, STEMS, PLAN = 0, 1, 2  # the steps of preparing a track
WORKERS = 2  # jobs at a time (more, and the light loop feels it); a playing track may be one more


class Jobs:
    def __init__(self):
        self.playing: tuple[str, ...] = ()  # the tracks heard now, loudest first
        self.loaded: frozenset[str] = frozenset()  # and every track on a deck
        self.waiting: list[tuple] = []  # (step, number, file, fn, args)
        self.running: dict[int, tuple[int, str]] = {}  # number → (step, file)
        self.ready = threading.Condition()
        self.number = count()
        for k in range(WORKERS + 1):
            threading.Thread(target=self._work, daemon=True, name=f"tracks-{k}").start()

    def submit(self, fn, file: str, *args):
        """A job for a track that has its show already (planned again, reshaped): it holds up nobody's first show."""
        self.add(PLAN, fn, file, *args)

    def add(self, step: int, fn, file: str, *args):
        with self.ready:
            self.waiting.append((step, next(self.number), file, fn, args))
            self.ready.notify_all()

    def prefer(self, playing, loaded=()):
        """The tracks heard now, loudest first, and all that are on a deck (every frame: cheap when nothing
        changed)."""
        playing, loaded = tuple(playing), frozenset(loaded)
        if (playing, loaded) != (self.playing, self.loaded):
            with self.ready:
                self.playing, self.loaded = playing, loaded
                self.ready.notify_all()

    def _place(self, file: str) -> int:
        """0: it plays, 1: it is on a deck, 2: it isn't (any more)."""
        return 0 if file in self.playing else 1 if file in self.loaded else 2

    def first_show_waits(self) -> bool:
        """Does a playing track still wait for its first show? Then its work has the computer first."""
        with self.ready:
            jobs = [(j[0], j[2]) for j in self.waiting] + list(self.running.values())
            return any(step == SHOW and file in self.playing for step, file in jobs)

    def gives_way(self, step: int, file: str) -> bool:
        """Should this track's step, under way, stop for one that matters more now? (Then it goes back in the queue.)"""
        with self.ready:
            return any(j[0] == step and self._place(j[2]) < self._place(file) for j in self.waiting)

    def _next(self) -> tuple | None:
        """The job to do now: the playing tracks' first, then the loaded ones', by step, in the order they came."""
        busy = [(j[0], j[2]) for j in self.waiting] + list(self.running.values())
        ahead = min((step for step, file in busy if file in self.playing), default=PLAN)
        separating = any(step == STEMS for step, _ in self.running.values())
        best = None
        for job in self.waiting:
            step, number, file = job[:3]
            plays = file in self.playing
            if len(self.running) >= WORKERS + plays or (not plays and ahead <= step < PLAN):
                continue
            if step == STEMS and separating:
                continue
            rank = (self._place(file), self.playing.index(file) if plays else 0, step, number)
            if best is None or rank < best[0]:
                best = (rank, job)
        return best[1] if best else None

    def _work(self):
        while True:
            with self.ready:
                while (job := self._next()) is None:
                    self.ready.wait()
                self.waiting.remove(job)
                step, number, file, fn, args = job
                self.running[number] = (step, file)
            try:
                fn(file, *args)
            except BaseException:  # noqa: BLE001 - a bad track must never stop the others
                traceback.print_exc()
            finally:
                with self.ready:
                    del self.running[number]
                    self.ready.notify_all()
