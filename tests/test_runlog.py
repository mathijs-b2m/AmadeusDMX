"""The live show's log survives a restart, and holds errors and loop stalls too (amadeus/show/runlog.py)."""

import io
import os
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest

from amadeus.show import runlog


def test_restart_keeps_the_last_run(tmp_path):
    (tmp_path / "live.log").write_text("12:00:00.000 the freeze\n", encoding="utf-8")
    moved = runlog.keep_previous(tmp_path)
    assert moved is not None and moved.parent == tmp_path / "logs"
    assert moved.read_text(encoding="utf-8") == "12:00:00.000 the freeze\n"
    assert not (tmp_path / "live.log").exists()


def test_no_last_run_moves_nothing(tmp_path):
    assert runlog.keep_previous(tmp_path) is None
    (tmp_path / "live.log").write_text("", encoding="utf-8")
    assert runlog.keep_previous(tmp_path) is None


def test_keeps_only_the_newest_runs(tmp_path):
    logs = tmp_path / "logs"
    logs.mkdir()
    for i in range(5):
        p = logs / f"live-old-{i}.log"
        p.write_text(str(i), encoding="utf-8")
        os.utime(p, (1000 + i, 1000 + i))
    (tmp_path / "live.log").write_text("newest", encoding="utf-8")
    runlog.keep_previous(tmp_path, keep=3)
    kept = sorted(p.read_text(encoding="utf-8") for p in logs.glob("live-*.log"))
    assert kept == ["3", "4", "newest"]


def test_two_restarts_in_one_second_keep_both(tmp_path):
    for text in ("first", "second"):
        p = tmp_path / "live.log"
        p.write_text(text, encoding="utf-8")
        os.utime(p, (2000, 2000))
        runlog.keep_previous(tmp_path)
    assert sorted(p.read_text(encoding="utf-8") for p in (tmp_path / "logs").glob("live-*.log")) == ["first", "second"]


def test_tee_stamps_lines_and_logs_before_a_closed_pipe_stops_the_show():
    out, file = io.StringIO(), io.StringIO()
    t = runlog.Tee(out, file)
    t.write("one\ntw")
    t.write("o\n")
    assert out.getvalue() == "one\ntwo\n"
    lines = file.getvalue().splitlines()
    assert [ln[13:] for ln in lines] == ["one", "two"] and lines[0][2] == ":" and lines[0][8] == "."
    out.close()  # the app went away: the show stops, as before, but the log still gets the line
    with pytest.raises(ValueError):
        t.write("three\n")
    assert file.getvalue().endswith("three\n")


def _run(tmp_path, body: str) -> str:
    script = textwrap.dedent(f"""
        import sys, time, threading
        from pathlib import Path
        from amadeus.show import runlog
        log = runlog.RunLog(Path({str(tmp_path)!r}), stall_s=0.5)
        {textwrap.indent(textwrap.dedent(body), "        ").strip()}
    """)
    subprocess.run(
        [sys.executable, "-c", script], cwd=Path(__file__).resolve().parents[1], timeout=60, capture_output=True
    )
    return (tmp_path / "live.log").read_text(encoding="utf-8")


def test_errors_go_into_the_log(tmp_path):
    text = _run(
        tmp_path,
        """
        print("show started")
        def die():
            raise RuntimeError("a thread died")
        t = threading.Thread(target=die)
        t.start(); t.join()
        log.close()
        """,
    )
    assert "show started" in text
    assert "RuntimeError: a thread died" in text


def test_a_stalled_loop_writes_every_threads_stack(tmp_path):
    text = _run(
        tmp_path,
        """
        log.alive(time.monotonic())
        def stuck_in_the_loop():
            time.sleep(1.5)
        stuck_in_the_loop()
        log.close()
        """,
    )
    assert "stuck_in_the_loop" in text


def test_a_running_loop_writes_no_stack(tmp_path):
    text = _run(
        tmp_path,
        """
        t0 = time.monotonic()
        while time.monotonic() - t0 < 1.5:
            log.alive(time.monotonic())
            time.sleep(0.02)
        log.close()
        print("done")
        """,
    )
    assert "Thread 0x" not in text and "done" in text


def test_memory_is_read():
    assert 5 < runlog.memory_mb() < 100_000


def test_restart_in_one_process_order(tmp_path):
    (tmp_path / "live.log").write_text("before\n", encoding="utf-8")
    time.sleep(0.01)
    text = _run(tmp_path, 'print("after")\nlog.close()')
    assert "after" in text and "before" not in text
    assert [p.read_text(encoding="utf-8") for p in (tmp_path / "logs").glob("live-*.log")] == ["before\n"]
