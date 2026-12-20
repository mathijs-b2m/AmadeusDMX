"""The live show's log: `.cache/live.log` holds this run, `.cache/logs/` the runs before it.

Everything the show prints goes to the log, each line with its clock time (to the millisecond), and so do its
errors (stderr: a thread that died, a traceback), so a show can be looked back on after it ended. A new run never
wipes the last one: when the show starts again, the previous run's log moves to `.cache/logs/live-<when it
ended>.log` first (a DJ restarts the show when something goes wrong: that log is the one to keep). The last
KEEP runs are kept.

When the light loop stops for STALL_S seconds (a hang, not a slow frame), Python's faulthandler writes every
thread's stack into the log from its own thread, which needs no Python lock: where the show was stuck. A crash
in native code (a segfault in a library) writes its stack there too.
"""

from __future__ import annotations

import ctypes
import faulthandler
import os
import shutil
import time
from pathlib import Path

KEEP = 20  # previous runs kept in .cache/logs
STALL_S = 10.0  # the light loop stopped this long: every thread's stack goes into the log
REARM_S = 1.0  # how often the loop moves the stall alarm on (not every frame: arming it starts a thread)


def keep_previous(cache: Path, keep: int = KEEP) -> Path | None:
    """Move the last run's live.log into cache/logs (named by when it was last written), keeping the newest
    `keep` there. The moved file, or None (no last run, or it couldn't be moved)."""
    log = cache / "live.log"
    try:
        if not log.exists() or log.stat().st_size == 0:
            return None
        logs = cache / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y-%m-%d_%H-%M-%S", time.localtime(log.stat().st_mtime))
        dest = logs / f"live-{stamp}.log"
        n = 1
        while dest.exists():
            n += 1
            dest = logs / f"live-{stamp}-{n}.log"
        try:
            log.replace(dest)
        except OSError:  # held open (Windows: another engine still runs): keep a copy, it's then started over
            shutil.copyfile(log, dest)
        for old in sorted(logs.glob("live-*.log"), key=lambda p: p.stat().st_mtime)[:-keep]:
            old.unlink(missing_ok=True)
        return dest
    except OSError:  # a full disk or no permission: the show plays on, only the old log is lost
        return None


class Tee:
    """A stream (stdout or stderr) that also writes to the run's log file, each line with its clock time."""

    def __init__(self, out, file):
        self.out, self.file, self.fresh = out, file, True

    def write(self, text: str) -> int:
        try:  # the log first: when the app is gone, writing to its pipe fails and stops the show, as it should
            for line in text.splitlines(keepends=True):
                if self.fresh:
                    now = time.time()
                    self.file.write(time.strftime("%H:%M:%S", time.localtime(now)) + f".{int(now % 1 * 1000):03d} ")
                self.file.write(line)
                self.fresh = line.endswith("\n")
        except (OSError, ValueError):  # a full disk: the show plays on
            pass
        self.out.write(text)
        return len(text)

    def flush(self):
        try:
            self.file.flush()
        except (OSError, ValueError):
            pass
        self.out.flush()

    def __getattr__(self, name):
        return getattr(self.out, name)


class RunLog:
    """This run's log: stdout and stderr through it, native crashes and loop stalls written to it."""

    def __init__(self, cache: Path, keep: int = KEEP, stall_s: float = STALL_S):
        import sys

        self.previous = keep_previous(cache, keep)
        cache.mkdir(parents=True, exist_ok=True)
        self.file = open(cache / "live.log", "w", buffering=1, encoding="utf-8")  # noqa: SIM115 (open for the run)
        sys.stdout = Tee(sys.stdout, self.file)
        sys.stderr = Tee(sys.stderr, self.file)
        self.stall_s, self.armed = stall_s, -1e9
        try:
            faulthandler.enable(self.file, all_threads=True)
        except (OSError, ValueError, RuntimeError):
            pass

    def alive(self, now: float):
        """The light loop is running (call it every frame): moves the stall alarm on, once a second."""
        if now - self.armed < min(REARM_S, self.stall_s / 4):
            return
        self.armed = now
        try:
            self.file.flush()
            faulthandler.dump_traceback_later(self.stall_s, repeat=False, file=self.file)
        except (OSError, ValueError, RuntimeError):
            pass

    def close(self):
        try:
            faulthandler.cancel_dump_traceback_later()
        except RuntimeError:
            pass


def memory_mb() -> float:
    """This process's memory now (MB): resident set; 0 when it can't be read. Read straight from the system, never by
    starting a program: the light loop asks."""
    from amadeus.system import MACOS, WINDOWS, process_stats

    try:
        if WINDOWS:
            return process_stats(os.getpid()).get("mem_mb", 0.0)
        if MACOS:
            info = (ctypes.c_uint64 * 64)()  # rusage_info_v0: a uuid (2 words), then …, the resident size (word 8)
            ok = ctypes.CDLL("/usr/lib/libproc.dylib").proc_pid_rusage(os.getpid(), 0, ctypes.byref(info)) == 0
            return info[8] / 2**20 if ok else 0.0
        return int(Path("/proc/self/statm").read_text().split()[1]) * os.sysconf("SC_PAGE_SIZE") / 2**20
    except (OSError, ValueError, AttributeError):
        return 0.0
