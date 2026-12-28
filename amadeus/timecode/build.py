"""`amadeus timecode TRACK`: write a song's timecode show for the set on the rig, save it, say what it plays."""

from __future__ import annotations

import contextlib
import io
from pathlib import Path

from amadeus import pipeline
from amadeus.timecode import reading, tape


def run(wav: Path, show, tempo: str | None = None, rebuild: bool = False, bake: bool = False, quiet: bool = False,
        by: str | None = None):  # fmt: skip
    """Write (or load) the show and save it; with `bake` also every frame's DMX. `by`: "astra" or "amadeus"
    writes it (None: as the setting says). Returns the show's path."""
    from amadeus.engine import timecode as program
    from amadeus.engine.engine import Engine
    from amadeus.rig.loader import load_rig

    rig = load_rig(show)
    pipeline.separate_now(wav)  # (the parts: their notes are the score)
    with contextlib.redirect_stdout(io.StringIO()) if quiet else contextlib.nullcontext():
        a, plan = pipeline.get_plan(wav, program.NAME, False, tempo, rig=rig)
    before, reading.only = reading.only, by or reading.only
    program.TimecodeMixin.tc_rebuild = rebuild
    try:
        if reading.missing(a):
            print(f"  ⧗ timecode show (1/{program.STEPS}): GPT-6.3 Astra listens to the song (a minute or three)",
                  flush=True)  # fmt: skip
            try:
                reading.get(a)
            except Exception as err:  # noqa: BLE001 - Amadeus' own show plays then
                print(f"  ⚠ GPT-6.3 Astra wrote no show ({err}): Amadeus writes it", flush=True)
        e = Engine(a, plan, rig)
    finally:
        program.TimecodeMixin.tc_rebuild = False
        reading.only = before
    s = e.tc_tape
    path = tape.path_for(a.path, rig, s.get("by", ""))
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
    if s.get("read"):
        r = s["read"]
        print(f"Written from GPT-6.3 Astra's score: {r['story']}")
        for m in r.get("movements") or r.get("blocks") or []:
            look = [m[k] for k in ("pose", "beams") if k in m] or [m["accent"], m["heads"], m["washes"], m["strobes"]]
            print(f"  {int(m['t'] // 60)}:{int(m['t'] % 60):02d}  {m['role']:11} {', '.join([m['colour'], *look])}")
        return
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
