"""The heavy work of preparing a track, in a process of its own.

Python runs one thread at a time, and the light loop needs it 40 times a second: on a modest PC with the 3D stage open
the loop left so little that a track's show, seconds of work, took minutes. So the listening (decoding, analysis)
and the writing (the engine with its heads' paths, a timecode show, a stand-in groove) happen in a helper process, a
little below the show in priority. It hands over the finished thing in one piece: even loading the parts from the
caches took the show many seconds, waiting its turn at every small step. A helper that can't start or dies costs
nothing but time: the show does the work itself, as it always did.

A helper takes one job after another over its stdin and leaves when it has had none for a while (its memory with it),
or when the show that started it is gone. One that analysed a track leaves right away: Python would keep the memory that
took (2 GB for a long track) for as long as it runs.

Messages, pickled: a job (name, arguments) in; ("log", text), ("step", number, text) and at last ("done", what it made,
pickled; None: it failed) out."""

from __future__ import annotations

import io
import os
import pickle
import sys
import threading
from collections.abc import Callable

import numpy as np

from amadeus import paths, system
from amadeus.library import fixtures as fxlib
from amadeus.rig import group_settings

HELPERS = 2  # at a time
SMALL_GB = 12.0  # a computer with less memory than this: one track analysed at a time (2 GB for a long one) …
SMALL_IDLE_S, IDLE_S = 30.0, 1800.0  # … and a helper without a job for this long leaves (else: much later)


def small() -> bool:
    return 0 < system.memory_gb() < SMALL_GB


def idle_s() -> float:
    return SMALL_IDLE_S if small() else IDLE_S


class Helper:
    """One helper process, seen from the show."""

    def __init__(self, hurry: bool = False):
        import subprocess

        self.proc = subprocess.Popen(
            [sys.executable, "-m", "amadeus.show.helper"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            cwd=paths.ROOT,  # the package is importable from the project folder
            **(system.background_flags() if hurry else system.background_flags(low=True)),
        )

    def hurry(self, on: bool):
        system.set_low_priority(self.proc, not on)

    def alive(self) -> bool:
        return self.proc.poll() is None

    def ask(self, job: bytes, step: Callable[[int, str], None] | None) -> bytes | None:
        """What the job made (None: it failed there). Raises OSError or EOFError when the helper is gone."""
        self.proc.stdin.write(job)
        self.proc.stdin.flush()
        while True:
            try:
                kind, *what = pickle.load(self.proc.stdout)
            except pickle.UnpicklingError as e:  # it died halfway through a message
                raise EOFError from e
            if kind == "log":
                print(what[0], flush=True)
            elif kind == "step":
                if step is not None:
                    step(*what)
            else:
                return what[0]

    def stop(self):
        for pipe in (self.proc.stdin, self.proc.stdout):
            try:
                pipe.close()
            except OSError:
                pass
        if self.alive():
            self.proc.terminate()
        self.proc.wait()


class Helpers:
    """The show's helpers: started when there is work, HELPERS at a time."""

    def __init__(self):
        self.idle: list[Helper] = []
        self.busy: set[Helper] = set()
        self.starting = 0
        self.ready = threading.Condition()
        self.closed = False
        self.complained = False
        self.hurried = False
        self.listening = threading.Semaphore(1 if small() else HELPERS)

    def hurry(self, on: bool):
        """A playing track waits for its first show: the helpers get their share of a busy computer as the show does.
        (On Windows a process of lower priority gets next to nothing while the others keep every core busy.)"""
        if on == self.hurried:
            return
        with self.ready:
            self.hurried = on
            helpers = [*self.idle, *self.busy]
        for h in helpers:
            h.hurry(on)

    def listen(self, file: str, piece: bool = False):
        """The track's analysis (`piece`: for a timecode show); None: do it here."""
        with self.listening:
            made = self.run("listen", file, piece)
        return None if made is None else pickle.loads(made)

    def write(self, a, plan: list, rig: dict, options: dict, step: Callable[[int, str], None] | None = None):
        """The track's engine, `Engine(a, plan, rig, **options)`; None: make it here. `step`: how far a timecode
        show is."""
        made = self.run("write", _definitions(rig), group_settings.current(), a, plan, rig, options, step=step)
        return None if made is None else _unpacked(made, _shared(rig, a, plan))

    def groove(self, rig: dict, *args) -> tuple | None:
        """The stand-in show `standin.build(rig, *args)`; None: make it here."""
        made = self.run("groove", _definitions(rig), group_settings.current(), rig, args)
        return None if made is None else _unpacked(made, _shared(rig))

    def run(self, name: str, *args, step: Callable[[int, str], None] | None = None) -> bytes | None:
        """Do a job (one of JOBS) in a helper; None: do it here."""
        job = pickle.dumps((name, args), pickle.HIGHEST_PROTOCOL)
        for _ in range(2):  # (an idle one may leave just as it gets a job: then a new one)
            helper = None
            try:
                helper = self._take(fresh=name in LEAVES)
                if helper is None:
                    return None
                made = helper.ask(job, step)
                if name in LEAVES:
                    helper.stop()
                    self._drop(helper)
                else:
                    self._give_back(helper)
                return made
            except (OSError, EOFError, ValueError) as e:
                if helper is not None:
                    helper.stop()
                    self._drop(helper)
                why = e
        if not self.closed and not self.complained:
            self.complained = True
            print(f"  ⚠ no helper process ({why!r}): the show prepares the tracks itself, more slowly", flush=True)
        return None

    def _take(self, fresh: bool = False) -> Helper | None:
        """An idle helper, else a new one, when there is room (`fresh`: a new one, the idle ones stay for others)."""
        with self.ready:
            while not self.closed:
                while self.idle and not fresh:
                    helper = self.idle.pop()
                    if helper.alive():
                        self.busy.add(helper)
                        return helper
                    helper.stop()
                if len(self.busy) + self.starting < HELPERS:
                    break
                self.ready.wait()
            if self.closed:
                return None
            self.starting += 1
        helper = None
        try:
            helper = Helper(hurry := self.hurried)
            if hurry != self.hurried:  # (meanwhile)
                helper.hurry(self.hurried)
            return helper
        finally:
            with self.ready:
                self.starting -= 1
                if helper is not None:
                    self.busy.add(helper)
                self.ready.notify_all()

    def _give_back(self, helper: Helper):
        with self.ready:
            self.busy.discard(helper)
            self.idle.append(helper)
            self.ready.notify_all()

    def _drop(self, helper: Helper):
        with self.ready:
            self.busy.discard(helper)
            self.ready.notify_all()

    def close(self):
        """The show stops: its helpers too."""
        with self.ready:
            self.closed = True
            helpers = [*self.idle, *self.busy]
            self.idle.clear()
            self.ready.notify_all()
        for h in helpers:
            if h.alive():
                h.proc.terminate()


# ---------------------------------------------------------------- the helper's side


def _shared(rig: dict, a=None, plan: list | None = None) -> dict[tuple, object]:
    """What a show has in common with the process it is for: named, not sent, so that it stays one and the same thing
    there (the rig, the library's definitions, the analysis)."""
    out: dict[tuple, object] = {("rig",): rig}
    for part in ("fixtures", "elements"):
        out |= {(part, n): x for n, x in enumerate(rig.get(part, []))}
    for key in {k for f in rig["fixtures"] for k in (f["fixture"], fxlib.family(f))}:
        out["definition", key] = fxlib.get(key)
    if a is not None:
        out["analysis",] = a
        out |= {("analysis", k): v for k, v in vars(a).items() if isinstance(v, np.ndarray | dict | list)}
    if plan is not None:
        out["plan",] = plan
        out |= {("plan", n): d for n, d in enumerate(plan)}
    return out


def _packed(show, shared: dict[tuple, object]) -> bytes:
    names = {id(x): name for name, x in shared.items()}
    out = io.BytesIO()
    pickler = pickle.Pickler(out, pickle.HIGHEST_PROTOCOL)
    pickler.persistent_id = lambda x: names.get(id(x))
    pickler.dump(show)
    return out.getvalue()


def _unpacked(show: bytes, shared: dict[tuple, object]):
    unpickler = pickle.Unpickler(io.BytesIO(show))
    unpickler.persistent_load = shared.__getitem__
    return unpickler.load()


def _definitions(rig: dict) -> dict[str, dict]:
    """The show's own definitions of the rig's fixtures: one calibrated since it started counts from its next start."""
    lib = fxlib.library()
    return {k: lib[k] for f in rig["fixtures"] for k in (f["fixture"], fxlib.family(f)) if k in lib}


def _listen(file: str, piece: bool) -> bytes:
    """Decode and analyse a track (with its separated instruments, once they are there); `piece`: its hits too, for a
    timecode show."""
    from amadeus.audio import hits
    from amadeus.pipeline import CACHE, analyze

    a = analyze(file, CACHE)
    if piece and a.hits is None:
        a.hits = hits.aligned(hits.load_or_detect(a.path), a.onsets)
    return pickle.dumps(a, pickle.HIGHEST_PROTOCOL)


def _write(definitions: dict, groups: tuple, a, plan: list, rig: dict, options: dict) -> bytes:
    """A track's show: its heads' paths, and a timecode show's cues."""
    from amadeus.engine import Engine

    fxlib.library().update(definitions)
    group_settings.restore(groups)
    return _packed(Engine(a, plan, rig, **options), _shared(rig, a, plan))


def _groove(definitions: dict, groups: tuple, rig: dict, args: tuple) -> bytes:
    """A stand-in show (show/standin.py)."""
    from amadeus.show import standin

    fxlib.library().update(definitions)
    group_settings.restore(groups)
    return _packed(standin.build(rig, *args), _shared(rig))


JOBS = {"listen": _listen, "write": _write, "groove": _groove}
LEAVES = {"listen"}  # after such a job the helper goes, and its memory with it


class _Log:
    """What the job prints, a line at a time, for the show's log."""

    def __init__(self, tell):
        self.tell, self.rest = tell, ""

    def write(self, text: str) -> int:
        *lines, self.rest = (self.rest + text).split("\n")
        for line in lines:
            self.tell("log", line)
        return len(text)

    def flush(self):
        pass

    def isatty(self) -> bool:
        return False


def main():
    from queue import Empty, SimpleQueue

    if not system.WINDOWS:  # (there the show sets it: Helpers.hurry)
        system.lower_priority()
    # the pipes to the show, out of reach of whatever a job (or a decoder it starts) reads or prints
    jobs, out = os.fdopen(os.dup(0), "rb"), os.fdopen(os.dup(1), "wb")
    null = os.open(os.devnull, os.O_RDWR)
    os.dup2(null, 0)
    os.dup2(null, 1)
    lock = threading.Lock()

    def tell(*message):
        data = pickle.dumps(message, pickle.HIGHEST_PROTOCOL)
        try:
            with lock:
                out.write(data)
                out.flush()
        except OSError:
            os._exit(0)  # the show is gone

    sys.stdout = sys.stderr = _Log(tell)
    from amadeus.engine import timecode

    timecode.progress.report = lambda k, text: tell("step", k, text)
    queue: SimpleQueue = SimpleQueue()

    def read():
        try:
            while True:
                queue.put(pickle.load(jobs))
        except (EOFError, OSError, pickle.UnpicklingError):
            os._exit(0)  # the show is gone: whatever is being made, nobody waits for it

    threading.Thread(target=read, daemon=True).start()
    while True:
        try:
            name, args = queue.get(timeout=idle_s())
        except Empty:
            os._exit(0)
        try:
            made = JOBS[name](*args)
        except BaseException as e:  # noqa: BLE001 - the show then does it itself, and says what is wrong
            print(f"  ⚠ helper: {name} failed: {e!r}")
            made = None
        tell("done", made)


if __name__ == "__main__":  # python -m amadeus.show.helper: started by a running show (Helpers)
    main()
