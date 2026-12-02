"""`amadeus timecode TRACK`: write a song's timecode show for the set on the rig, save it, say what it plays."""

from __future__ import annotations

import contextlib
import io
from pathlib import Path

from amadeus import pipeline
from amadeus.timecode import tape


def run(wav: Path, show, tempo: str | None = None, rebuild: bool = False, bake: bool = False, quiet: bool = False):
    """Write (or load) the show and save it; with `bake` also every frame's DMX. Returns the show's path."""
    from amadeus.engine import timecode as program
    from amadeus.engine.engine import Engine
    from amadeus.rig.loader import load_rig

    rig = load_rig(show)
    pipeline.separate_now(wav)  # (the parts: their notes are the score)
    with contextlib.redirect_stdout(io.StringIO()) if quiet else contextlib.nullcontext():
        a, plan = pipeline.get_plan(wav, program.NAME, False, tempo, rig=rig)
    program.TimecodeMixin.tc_rebuild = rebuild
    try:
        e = Engine(a, plan, rig)
    finally:
        program.TimecodeMixin.tc_rebuild = False
    s = e.tc_tape
    path = tape.path_for(a.path, rig)
    tape.save(path, s)
    if not quiet:
        report(s)
        print(f"Saved {path}")
    else:
        print(f"Timecode show: {path.name} ({len(s['cues'])} cues)", flush=True)
    if bake:
        out = tape.bake(e, path, progress=None if quiet else lambda f: print(f"  baking {f:4.0%}", end="\r"))
        print(f"Baked {out}")
    return path


def report(s: dict):
    fams = s["families"]
    names = lambda ks: ", ".join(fams[k]["name"] for k in ks) or "-"  # noqa: E731
    print(f"{len(s['cues'])} cues, {len(s['moves'])} head moves, {s['duration']:.0f} s")
    print(f"Base (washes):  {names(s['roles']['wash'])}")
    print(f"Hits (beams):   {names(s['roles']['beams'])}, in {len(s['roles']['groups'])} groups")
    for lane, st in s["stats"].items():
        print(f"  {lane:7} {st['played']}/{st['notes']} played")
    print("Sections (the music decides bar by bar; the section only nudges it):")
    bars = s["bars"]
    for sec in s["sections"]:
        inside = [b for b in bars if sec["start"] - 1e-3 <= b["start"] < sec["end"] - 1e-3]
        if not inside:
            continue
        m, ss = divmod(int(sec["start"]), 60)
        e = [b["rank"] for b in inside]
        what = [
            f"energy {min(e):.2f}–{max(e):.2f}",
            f"base {min(b['level'] for b in inside):.2f}–{max(b['level'] for b in inside):.2f}",
            f"{max(len(b['base']) for b in inside)} wash families",
            "landing" if any(b["hit_start"] for b in inside) else "",
            "build" if any(b["riser"] for b in inside) else "",
            "melody " + "/".join(sorted({b["melody"] for b in inside if b["melody"]}))
            if any(b["melody"] for b in inside) else "",
            "chase" if any(b["chase"] for b in inside) else "",
            "snare" if any(b["snare"] for b in inside) else "",
        ]  # fmt: skip
        print(f"  {m}:{ss:02d}  {sec['name']:9} " + ", ".join(x for x in what if x))
