"""Loading a show's rig: a set placed on a rig (or an old combined file), defaults filled in, and its fixtures
expanded into elements (pars, heads, cells…)."""

from __future__ import annotations

import json
from pathlib import Path

from amadeus.library import fixtures as fxlib
from amadeus.rig import geometry, uplights
from amadeus.rig.store import UNPLACED


def load_rig(source, parts: bool = True) -> dict:
    """`source`: a store.Selection (a set on a rig), or the path of a combined file."""
    if hasattr(source, "load"):
        return load_rig_dict(source.load(), parts=parts)
    return load_rig_dict(json.loads(Path(source).read_text(encoding="utf-8")), parts=parts)


def load_rig_dict(rig: dict, keep_unplaced: bool = False, parts: bool = True) -> dict:
    """A set on a rig as the show reads it. A fixture not mounted on the rig never plays and is left out, unless
    `keep_unplaced` (the light test and Identify: one waiting on the floor is still tried and named by hand).
    A fixture made of several lights (a GigBAR: pars, derbies, a laser, a strobe, moving heads) plays as one fixture
    per light, `part_of` it (library/parts.py); `parts=False` keeps it whole, for what works on the set's fixture
    by its own id (the light test, the mapper, Identify, the calibrations)."""
    rig = json.loads(json.dumps(rig))  # private copy
    rig.setdefault("safety", {"max_flash_hz": 4.0, "master": 1.0})
    rig.setdefault("artnet", {"ip": "127.0.0.1", "port": 6454, "fps": 40})
    for f in rig["fixtures"]:
        f.setdefault("mode", fxlib.default_mode(fxlib.get(f["fixture"])))
        f["mode"] = fxlib.joined_mode(fxlib.get(f["fixture"]), f["mode"])
        f.setdefault("universe", 1)  # one waiting for its address may not say (Import from Documents)
    for f in rig["fixtures"]:
        if fxlib.get(f["fixture"]).get("warning"):
            print(f"⚠ {f['id']}: {fxlib.get(f['fixture'])['warning']}")
    for problem in fxlib.validate(rig) + fxlib.overlaps(rig):
        print(f"⚠ patch problem: {problem}")
    if unpatched := [f["id"] for f in rig["fixtures"] if not fxlib.patched(f)]:
        print(f"⚠ no start address yet (visualiser only): {', '.join(unpatched)}")
    waiting = [] if keep_unplaced else [f["id"] for f in rig["fixtures"] if f.get(UNPLACED)]
    if waiting:  # not mounted on this rig: never plays
        print(f"  ⇢ not mounted on this rig, left out of the show: {', '.join(waiting)}")
        rig["fixtures"] = [f for f in rig["fixtures"] if not f.get(UNPLACED)]
    if parts:
        rig["fixtures"] = [p for f in rig["fixtures"] for p in fxlib.split(f)]
    w = geometry.stage(rig)["width_m"]
    rig["elements"] = [e for f in rig["fixtures"] for e in fxlib.expand(f, w)]
    up = uplights.uplight_fixtures(rig)  # tilting bars and pars on the floor by a wall: they light it up, apart
    for e in rig["elements"]:
        if e["fixture"] in up and e["kind"] in ("head", "par"):
            e["uplight"] = True
    return rig
