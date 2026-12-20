"""A whole night of the live show, unattended: does it still keep time and memory after hours?

Builds a two-deck DJ night from analysed tracks in the cache (each played a few minutes, mixed with an overlap),
runs `amadeus live --source replay` on a sandbox copy of the data folder (your own night memory, look counter and
logs stay untouched; no .env, so no AI calls), starts the night, turns the intensity knob now and then like an
operator (each turn re-plans every track loaded so far), stays connected to the visualiser feed like the app, and
every SAMPLE_S seconds writes one CSV line: elapsed time, the engine's memory and CPU, its threads, the longest
gap between two feed frames. The engine's own log (with its health lines) is the sandbox's .cache/live.log.

    python tools/soak_night.py --hours 3 --set concert60 --rig concert60 --out /tmp/soak

Stop it with Ctrl+C; the CSV and the log stay.

`--app PATH` soaks an app instead: the sandbox becomes an engine folder of its own (this checkout's code linked in)
and the app starts on it with launch options that last that one run (`-engineRoot`, `-djSource replay`,
`-startLive YES`; nothing it saves changes), playing the night from AMADEUS_REPLAY. The CSV then has the app's
memory, CPU and threads next to the engine's.

    python tools/soak_night.py --hours 3 --out /tmp/soak-app --app ~/Applications/"Amadeus DMX (dev).app"
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import os
import random
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))  # (amadeus from this checkout)
SAMPLE_S = 30.0
PLAY_S = 200.0  # how long a track plays before the next one is mixed in, at most
OVERLAP_S = 16.0
READ_HZ = 20  # readings a second in the recording (djay sends 50; the show interpolates between them)
TRACK_FILES = re.compile(r"\.(wav|npz|json)$")
CODE = ("amadeus", "web", "examples", "pyproject.toml", ".venv")  # what an engine folder needs (--app)
SUBDIRS = ("stems", "streamed", "genres", "labels", "notes", "styles", "trajectories")


def link(target: Path, at: Path):
    """A symlink; on Windows without the right to make one, a junction for a folder and a copy for a file."""
    try:
        at.symlink_to(target)
    except OSError:
        if target.is_dir():
            subprocess.run(["cmd", "/c", "mklink", "/J", str(at), str(target)], check=True, capture_output=True)
        else:
            shutil.copy2(target, at)


def sandbox(data: Path, out: Path, engine: bool = False, tracks: bool = True) -> Path:
    """out/data: the config copied, the cache's track files and track caches linked (read, and new files land in
    the sandbox); no logs, no look counter, no night memory, no .env."""
    box = out / "data"
    if box.exists():
        shutil.rmtree(box)
    shutil.copytree(data / "config", box / "config", symlinks=True)
    (box / "config" / "show-arc.json").unlink(missing_ok=True)  # a night of its own
    cache = box / ".cache"
    cache.mkdir(parents=True)
    for p in (data / ".cache").iterdir() if tracks else ():
        if p.is_dir() and p.name in SUBDIRS or p.is_file() and TRACK_FILES.search(p.name) and "plan" not in p.name:
            link(p, cache / p.name)
    fixtures = data / "fixtures"
    if engine or fixtures.is_dir() and fixtures.resolve() != (ROOT / "fixtures").resolve():
        link(fixtures, box / "fixtures")
    if engine:  # an engine folder: this checkout's code (its .venv may be a link to the main checkout's)
        for name in CODE:
            src = (ROOT / name) if (ROOT / name).exists() else (data / name)
            if src.exists():
                link(src.resolve(), box / name)
    return box


TEMPOS = (None, "half")  # an analysis per tempo (a half-time track has both)


def export(cache: Path, n: int, seed: int, dest: Path):
    """For a soak on another computer (the Windows VM): n tracks with their analyses, which are keyed by the file's
    own path there, so they go as `<track>.<tempo>.analysis.npz/json`; --tracks-from puts them in place."""
    from amadeus.audio.analysis import cache_paths

    dest.mkdir(parents=True, exist_ok=True)
    done = 0
    for f in pick_tracks(cache, 10 * n, seed):
        found = [(t, *cache_paths(f, cache, t)) for t in TEMPOS]
        found = [x for x in found if x[1].exists() and x[2].exists()]
        if not found or done >= n:
            continue
        shutil.copy2(f, dest / f.name)
        for t, npz, js in found:
            shutil.copy2(npz, dest / f"{f.name}.{t or 'full'}.analysis.npz")
            shutil.copy2(js, dest / f"{f.name}.{t or 'full'}.analysis.json")
        done += 1
    print(f"{done} tracks with their analyses → {dest}")


def prime(src: Path, cache: Path):
    """The tracks an export holds, in this sandbox's cache, with their analyses under this computer's keys."""
    from amadeus.audio.analysis import cache_paths

    for f in sorted(src.glob("*.decoded.wav")):
        dest = cache / f.name
        if dest.is_symlink() or dest.exists():
            dest.unlink()
        shutil.copy2(f, dest)
        for t in TEMPOS:
            npz, js = src / f"{f.name}.{t or 'full'}.analysis.npz", src / f"{f.name}.{t or 'full'}.analysis.json"
            if npz.exists() and js.exists():
                to_npz, to_js = cache_paths(dest, cache, t)
                shutil.copy2(npz, to_npz)
                meta = json.loads(js.read_text(encoding="utf-8"))
                meta["path"] = str(dest)
                to_js.write_text(json.dumps(meta), encoding="utf-8")


def pick_tracks(cache: Path, n: int, seed: int) -> list[Path]:
    """n different tracks (by title) among the decoded copies in the cache."""
    seen, tracks = set(), []
    for p in sorted(cache.glob("*.decoded.wav")):
        title = re.sub(r"\s*\[(spotify|streamed)-[^\]]*\]|\.wav$|\.[0-9a-f]{8}\.decoded$", "", p.name.split(".wav")[0])
        if title.lower() not in seen:
            seen.add(title.lower())
            tracks.append(p)
    random.Random(seed).shuffle(tracks)
    return tracks[:n]


def recording(tracks: list[Path], hours: float, path: Path) -> list[dict]:
    """A two-deck night as JSON lines for the replay source: each track from its start, the next one mixed in
    OVERLAP_S before it ends, the faders crossed. Tracks repeat if the night is longer than they last."""
    import soundfile as sf

    plays, t, i = [], 0.0, 0
    while t < hours * 3600:
        f = tracks[i % len(tracks)]
        length = sf.info(str(f)).duration
        play = max(60.0, min(PLAY_S, length - 5))
        plays.append({"deck": 1 + i % 2, "file": str(f), "len": length, "start": t, "end": t + play})
        t += play - OVERLAP_S
        i += 1
    with path.open("w", encoding="utf-8") as out:
        step, t = 1.0 / READ_HZ, 0.0
        while t < hours * 3600:
            decks = []
            for d in (1, 2):
                p = next((p for p in plays if p["deck"] == d and p["start"] <= t < p["end"] + 4), None)
                if p is None:
                    continue
                on = t < p["end"]
                fade = min(1.0, (t - p["start"]) / OVERLAP_S, max(0.0, (p["end"] - t) / OVERLAP_S))
                title = Path(p["file"]).name.split(".wav")[0]
                pos = round(min(t - p["start"], p["end"] - p["start"]), 3)
                vol = round(fade if on else 0.0, 3)
                decks.append(
                    {"deck": d, "file": p["file"], "pos": pos, "len": p["len"], "play": on, "vol": vol, "title": title}
                )
            master = max(decks, key=lambda d: d["vol"])["deck"] if decks else 0
            out.write(json.dumps({"t": round(t, 3), "master": master, "decks": decks}) + "\n")
            t += step
    return plays


_cpu_seen: dict[int, tuple[float, float]] = {}


def proc_stats(pid: int) -> tuple[float, float, int]:
    """(memory MB, CPU %, threads) of a process: ps on a Mac or Linux, the process's counters on Windows."""
    if sys.platform == "win32":
        from amadeus.system import process_stats

        st = process_stats(pid)
        now, cpu_s = time.monotonic(), st.get("cpu_s", 0.0)
        t0, c0 = _cpu_seen.get(pid, (now, cpu_s))
        _cpu_seen[pid] = (now, cpu_s)
        return st.get("mem_mb", 0.0), round(100 * (cpu_s - c0) / max(now - t0, 1e-9), 1), st.get("threads", 0)
    try:
        r = subprocess.run(["ps", "-o", "rss=,%cpu=", "-p", str(pid)], capture_output=True, text=True, timeout=5)
        rss, cpu = r.stdout.split()
        th = subprocess.run(["ps", "-M", "-p", str(pid)], capture_output=True, text=True, timeout=5)
        return int(rss) / 1024, float(cpu), max(0, len(th.stdout.splitlines()) - 1)
    except (ValueError, OSError, subprocess.SubprocessError):
        return 0.0, 0.0, 0


def child_engine(app_pid: int) -> int | None:
    """The engine an app started: its child running `amadeus live`."""
    try:
        r = subprocess.run(["ps", "-axo", "pid=,ppid=,command="], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return None
    for line in r.stdout.splitlines():
        pid, ppid, cmd = line.strip().split(None, 2)
        if int(ppid) == app_pid and "amadeus" in cmd and " live" in cmd:
            return int(pid)
    return None


async def watch(proc, ws_port: int, hours: float, out: Path, level_every: float, app: bool = False):
    from websockets.asyncio.client import connect

    gaps = {"worst": 0.0, "frames": 0, "last": None}
    t0 = time.monotonic()
    rows = out / "soak.csv"
    with rows.open("w", newline="") as fh:
        w = csv.writer(fh)
        head = ["elapsed_min", "mem_mb", "cpu_pct", "threads", "frames", "worst_gap_ms"]
        w.writerow(head + (["app_mem_mb", "app_cpu_pct", "app_threads"] if app else []))
        for _ in range(240):  # the engine starts its feed
            try:
                ws = await connect(f"ws://127.0.0.1:{ws_port}", max_size=None)
                break
            except OSError:
                await asyncio.sleep(1)
        else:
            raise SystemExit("the engine's feed never came up: see the sandbox's .cache/live.log")
        await ws.send(json.dumps({"type": "arc", "start": True, "length_s": max(hours, 1) * 3600}))
        levels, next_level, next_sample = [3, 4, 2, 5, 3], t0 + level_every, t0 + SAMPLE_S
        k = 0
        while time.monotonic() - t0 < hours * 3600 and proc.returncode is None:
            try:
                await asyncio.wait_for(ws.recv(), timeout=1.0)
                now = time.monotonic()
                if gaps["last"] is not None:
                    gaps["worst"] = max(gaps["worst"], now - gaps["last"])
                gaps["last"], gaps["frames"] = now, gaps["frames"] + 1
            except TimeoutError:
                pass
            now = time.monotonic()
            if now >= next_level:
                k += 1
                await ws.send(json.dumps({"type": "arc", "level": levels[k % len(levels)]}))
                next_level += level_every
            if now >= next_sample:
                engine = child_engine(proc.pid) if app else proc.pid
                mem, cpu, th = proc_stats(engine) if engine else (0.0, 0.0, 0)
                worst = round(gaps["worst"] * 1000)
                row = [round((now - t0) / 60, 1), round(mem), cpu, th, gaps["frames"], worst]
                if app:
                    amem, acpu, ath = proc_stats(proc.pid)
                    row += [round(amem), acpu, ath]
                w.writerow(row)
                fh.flush()
                gaps.update(worst=0.0, frames=0)
                next_sample += SAMPLE_S
        await ws.close()


def main():
    from amadeus.system import utf8_output

    utf8_output()  # (a Windows console's code page has no arrows)
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--hours", type=float, default=3.0)
    ap.add_argument("--set", default="concert60")
    ap.add_argument("--rig", default="concert60")
    ap.add_argument("--tracks", type=int, default=60)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--data", type=Path, default=ROOT, help="the data folder to copy (default: this checkout)")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--dmx", default="127.0.0.1", help="Art-Net goes here (default: this computer, no lights)")
    ap.add_argument("--port", type=int, default=18080)
    ap.add_argument("--ws-port", type=int, default=18765)
    ap.add_argument("--level-every", type=float, default=900.0, help="seconds between intensity changes")
    ap.add_argument("--app", type=Path, help="soak this app (Amadeus DMX.app, or AmadeusDMX.exe) instead")
    ap.add_argument(
        "--export", type=Path, metavar="DIR", help="only write --tracks tracks + analyses here, for --tracks-from"
    )
    ap.add_argument(
        "--tracks-from", type=Path, metavar="DIR", help="play the tracks an --export wrote (another computer)"
    )
    a = ap.parse_args()
    if a.export:
        export(a.data.resolve() / ".cache", a.tracks, a.seed, a.export)
        return
    a.out.mkdir(parents=True, exist_ok=True)
    box = sandbox(a.data.resolve(), a.out, engine=bool(a.app), tracks=not a.tracks_from)
    if a.tracks_from:  # only the exported tracks play
        prime(a.tracks_from, box / ".cache")
    tracks = pick_tracks(box / ".cache", a.tracks, a.seed)
    if not tracks:
        raise SystemExit("no decoded tracks in the cache to play")
    plays = recording(tracks, a.hours, a.out / "night.jsonl")
    print(f"{len(plays)} plays of {len(tracks)} tracks over {a.hours} h → {a.out / 'night.jsonl'}")
    env = {**os.environ, "AMADEUS_DATA": str(box), "OPENAI_API_KEY": ""}
    cmd = [sys.executable, "-m", "amadeus", "live", "--set", a.set, "--rig", a.rig, "--director", "rules",
           "--source", "replay", "--opt", f"file={a.out / 'night.jsonl'}", "--dmx", a.dmx,
           "--port", str(a.port), "--ws-port", str(a.ws_port), "--health", "30"]  # fmt: skip

    if a.app:  # the app starts the engine itself, on its own ports, with the set and rig made active here
        (box / "config" / "active-set").write_text(a.set, encoding="utf-8")
        (box / "config" / "active-rig").write_text(a.rig, encoding="utf-8")
        exe = a.app / "Contents" / "MacOS" / "AmadeusDMX" if a.app.suffix == ".app" else a.app
        cmd = [str(exe), "-engineRoot", str(box), "-djSource", "replay", "-startLive", "YES"]
        env = {**env, "AMADEUS_REPLAY": str(a.out / "night.jsonl")}
        env.pop("AMADEUS_DATA")
        a.ws_port = 8765

    async def run():
        proc = await asyncio.create_subprocess_exec(
            *cmd, cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        try:
            await watch(proc, a.ws_port, a.hours, a.out, a.level_every, app=bool(a.app))
        finally:
            engine = child_engine(proc.pid) if a.app and sys.platform != "win32" else None
            if engine:  # stop the show first: the app asks before quitting while one plays
                os.kill(engine, 2)
                await asyncio.sleep(5)
            if proc.returncode is None and a.app:
                proc.kill()
            elif proc.returncode is None:
                if sys.platform == "win32":
                    proc.terminate()
                else:
                    proc.send_signal(2)
                try:
                    await asyncio.wait_for(proc.wait(), 10)
                except TimeoutError:
                    proc.kill()
        print(f"engine exit {proc.returncode}; CSV {a.out / 'soak.csv'}, log {box / '.cache' / 'live.log'}")

    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
