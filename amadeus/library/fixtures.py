"""Fixture library: channel layouts per model/mode, patching and decoding.

A rig fixture (one physical device) expands into one or more *elements*,
the things the scene engine lights: a moving head is one element, a ComPar
bar in 16ch mode is four (one per RGB head). Patching turns element states
into DMX bytes using the library definition; decoding does the reverse and
is used by the simulated node to show what a real fixture would do.
"""

from __future__ import annotations

import copy
import gzip
import json
import math
import re
import time
from functools import cache
from pathlib import Path

from amadeus import paths
from amadeus.dmx import limiter
from amadeus.library import shadow, strobe

LIB_DIR = paths.FIXTURES
# Your fixtures, when they live apart from the shipped library (the Mac app): they win over LIB_DIR, and additions
# and calibrations are saved there. None in a checkout: one folder for both.
USER_DIR = paths.USER_FIXTURES if paths.USER_FIXTURES != paths.FIXTURES else None
PAN_TILT = {"pan", "pan_fine", "tilt", "tilt_fine"}
# definition kind → element kind. A moving bar (DTS Katana, COLORband PiX-M) is a row of cells that share
# one tilt motor: every cell is a "head" element; the engine moves them together. A bar with a tilt channel per
# cell (COLORado PXL Curve) has a motor per cell: its cells move on their own (cell_motors).
ELEMENT_KIND = {
    "moving_head": "head",
    "moving_bar": "head",
    "laser": "laser",
    "blinder": "blinder",
    "strobe": "strobe",
    "smoke": "smoke",  # a smoke machine or hazer: engine/fog.py decides when and how much
}
MOVING = ("moving_head", "moving_bar")
# Colour emitters the show does not mix into its colours (held at 0, lit by the light test). On a bar they still
# belong to their cell: a UV bar's sections are its heads. A fixture with UV and nothing else (a blacklight) is
# played all the same: always UV, at the level the show gives it (uv_only).
DARK_EMITTERS = ("uv", "amber", "lime", "indigo")
UV_RGB = (0.35, 0.0, 1.0)  # how UV looks (setup/colors.py "uv")
# The laser in a party effect light (a "4-in-1" with red/green laser dots): played by the show only when the DMX mapper
# says so (its "Laser" role); a laser channel is otherwise held, off unless someone sets it on (engine/party_lasers.py)
PARTY_LASER = "party_laser"
LASER_WORDS = re.compile(r"\blaser", re.I)


# a party effect light (a magic ball, a derby, a moonflower, a "4-in-1"): the visualisers draw it as a box with a dome
# lens, not as a par can (the same test in mac RigModel.swift and windows RigModel.cs: FixtureDefinition isEffectLight)
EFFECT_WORDS = re.compile(r"magic|derby|moon ?flower|kaleido|mushroom|butterfly|\d[ -]?in[ -]?1|effect|laser", re.I)


def effect_light(defn: dict) -> bool:
    """Is this par an effect light: a laser among its channels, or its name says so?"""
    if defn.get("kind") != "par":
        return False
    if any("laser" in c.get("attr", "") for m in defn.get("modes", {}).values() for c in m):
        return True
    return bool(EFFECT_WORDS.search(f"{defn.get('model', '')} {defn.get('name', '')}"))


# an LED tube (Astera Titan/Helios/Hyperion, Chauvet Freedom Stick, a pixel tube): a slim stick of light that glows all
# round, no beam. Standing (on its base on the floor or a stand) it stands upright, its cells stacked from the bottom
# (head 1) to the top; hung from a truss it lies along it like a batten. The same test in mac RigModel.swift and
# windows RigModel.cs (FixtureDefinition isTube): the apps draw it as a glowing stick.
TUBE_WORDS = re.compile(r"\btubes?\b|\bstick\b|titan|helios|hyperion|pavotube", re.I)
TUBE_SLENDER = 12  # or a pixel fixture at least this many times longer than it is thick


def tube(defn: dict) -> bool:
    """Is this an LED tube: a par or pixel bar its name calls a tube or stick, or a pixel bar that slender?"""
    if defn.get("kind") not in ("par", "par_bar") or effect_light(defn):
        return False
    if TUBE_WORDS.search(f"{defn.get('model', '')} {defn.get('name', '')}"):
        return True
    size = sorted(float(v) for v in defn.get("physical", {}).get("size_mm") or [] if v)
    return defn.get("kind") == "par_bar" and len(size) == 3 and size[2] >= TUBE_SLENDER * size[1]


def upright(fx: dict, defn: dict) -> bool:
    """Does this fixture stand upright: a tube that isn't hung?"""
    return fx.get("mount", "stand") != "hang" and tube(defn)


def party_laser(defn: dict) -> bool:
    """Does the show play a laser in this effect light (the mapper's "Laser" role on one of its channels)?"""
    return any(c["attr"] == PARTY_LASER for m in defn.get("modes", {}).values() for c in m)


# Lasers from the QLC+ / Open Fixture Library come without the hand-made mapping the show needs to drive them
# safely: they are "inert", every channel held at its off value (the visualisers draw them dark). So is a smoke
# machine whose output channel the converter couldn't find.
OFF_WORDS = re.compile(r"\b(off|blackout|no output|closed?|stop|disabled?|no function|nothing)\b", re.I)
AUTO_WORDS = re.compile(r"\b(auto(matic)?|sound|music|programs?|show|demo|random)\b", re.I)
MODE_CHANNEL = re.compile(r"^(?!.*speed).*\b(modes?|control|operation|function)\b", re.I)  # what switches it on


def inert(defn: dict) -> str:
    """Why the show never drives this fixture ('' if it does): it holds every channel at its default."""
    if defn.get("inert"):
        return defn["inert"]
    if defn.get("kind") == "smoke" and not any(c["attr"] == "fog" for m in defn.get("modes", {}).values() for c in m):
        return "a smoke machine whose output channel isn't known: the show never fires it"
    if defn.get("kind") == "laser" and "laser" not in defn:
        return "a laser whose channels aren't mapped by hand yet: it stays dark"
    return ""


def off_value(channel: str, caps: list[tuple[int, str]]) -> tuple[int, bool]:
    """The DMX value that keeps a channel of a laser or smoke machine off: the first range called off,
    blackout, no function…, else 0. False when 0 starts the fixture by itself (a mode channel whose 0 is
    sound or auto) and nothing on the channel says off: DMX can't keep it dark."""
    for lo, name in sorted(caps):
        if OFF_WORDS.search(name) and not re.search(r"\bon\b", name, re.I):
            return lo, True
    first = min(caps)[1] if caps else ""
    return 0, not (AUTO_WORDS.search(first) and MODE_CHANNEL.search(channel))


FOG_OUTPUT = re.compile(r"^(fog|smoke|haze|pump)\b|output|volume|density", re.I)
FOG_NOT = re.compile(r"duration|interval|time|program|colou?r|random|auto|speed|fan|strob|dimmer|macro", re.I)


def smoke_channel(name: str, caps: list[tuple[int, str]], have_output: bool) -> dict | None:
    """A smoke machine's channel the show drives: its output ("fog", from the first value that makes smoke)
    or its fan; None for the rest (timers, colours, programs: held off)."""
    if not have_output and FOG_OUTPUT.search(name) and not FOG_NOT.search(name):
        off = [hi for lo, hi, n in caps if OFF_WORDS.search(n) and not re.search(r"\bon\b", n, re.I) and lo == 0]
        return {"attr": "fog", "on_from": min(max(off, default=0) + 1, 255)}
    if re.search(r"\bfan\b", name, re.I):
        return {"attr": "fog_fan", "default": off_value(name, [(lo, n) for lo, _, n in caps])[0]}
    return None


def mark_smoke(defn: dict, haze: bool):
    """A converted smoke machine with an output channel: what kind, how much (estimated from its power)."""
    for k in ("pan_deg", "tilt_deg", "lumens", "_lumens_note"):
        defn["physical"].pop(k, None)
    defn["physical"]["fog"] = {
        "type": "haze" if haze else "fog",
        "estimated": True,
        "_note": "Output estimated from the power; set m3_min (m³ per minute), max_burst_s and rest_s from "
        "the manual for better timing (engine/fog.py).",
    }


def mark_inert(defn: dict, unsafe: list[str]):
    """A converted laser or smoke machine: inert, and a warning when DMX can't keep it off."""
    defn["inert"] = inert(defn)
    for k in ("pan_deg", "tilt_deg", "lumens", "_lumens_note"):
        defn["physical"].pop(k, None)
    if unsafe:
        defn["warning"] = (
            f"DMX can't keep it off ({', '.join(sorted(set(unsafe)))} at 0 is a sound or auto mode): "
            "power it from a switch you control"
        )


def uv_only(defn: dict) -> bool:
    """A blacklight: UV emitters and no other colour."""
    attrs = {c["attr"] for m in defn.get("modes", {}).values() for c in m}
    return "uv" in attrs and not attrs & {"red", "green", "blue", "white", "cyan", "color_wheel"}


# A lamp's light can't pulse with a growl: a discharge lamp (HMI, MSD, the 5R and 7R beams) is dimmed and cut by a
# mechanical dimmer and shutter, a tungsten one (PAR 64, Sunstrip) glows up and down with its filament. The
# libraries rarely say which source a fixture has (QLC+'s bulb type isn't kept, OFL's often missing), so the signs are
# what is there: a lamp channel; the source named in its model or notes; a big plain-dimmer light with no colour of
# its own. `physical.lamp` says it outright ("LED", "MSD Platinum 5R", "halogen"). Anything else: an LED.
LAMP_WORDS = re.compile(
    r"\b(halogen|tungsten|incandescent|discharge|xenon|hmi|hri|msd|msr|cdm|hpe|par ?64|sunstrip|\d{1,2}rx?|"
    r"pointe|megapointe|bmfl|mythos|viper|mac ?(?:250|300|500|550|575|600|700|2000|iii))\b",
    re.I,
)
LAMP_WATTS = 300  # a plain dimmer this strong, with no colour mixing: a tungsten lamp


def lamp(defn: dict) -> str:
    """Why a fixture's light comes from a lamp, not an LED ("": an LED, as far as anyone can tell)."""
    said = str(defn.get("physical", {}).get("lamp", "") or "")
    if said:
        return "" if re.search(r"\bled\b", said, re.I) else said
    attrs = {c["attr"] for m in defn.get("modes", {}).values() for c in m}
    if any(a.startswith("lamp") for a in attrs):
        return "a lamp channel"
    words = " ".join(str(defn.get(k, "")) for k in ("manufacturer", "model", "source"))
    if not re.search(r"\bled\b", words, re.I) and (m := LAMP_WORDS.search(words)):
        return m.group(0)
    watts = defn.get("physical", {}).get("watts", 0) or 0
    colour = attrs & {"red", "green", "blue", "cyan", "magenta", "yellow", "white", "amber", "color_wheel"}
    if defn.get("kind") not in MOVING and watts >= LAMP_WATTS and not colour and "dimmer" in attrs:
        return f"a {watts} W plain dimmer"
    return ""


def led_dimmer(defn: dict) -> bool:
    """Can the fixture's light follow fast pulses (an LED, dimmed electronically)?"""
    return not lamp(defn)


def is_moving(defn: dict) -> bool:
    return defn.get("kind") in MOVING


@cache
def library() -> dict[str, dict]:
    """All definitions keyed by 'manufacturer/model-file', e.g. 'beamz/fuze75s-spot'."""
    lib = {}
    for folder in [LIB_DIR] + ([USER_DIR] if USER_DIR else []):  # yours last: it replaces the shipped one
        for path in sorted(folder.glob("*/*.json")):
            d = json.loads(path.read_text(encoding="utf-8"))
            d["key"] = f"{path.parent.name}/{path.stem}"
            _strobes_from_catalogue(d)
            _wheels_from_catalogue(d)
            _holds_from_catalogue(d)
            _turning_from_catalogue(d)
            _textures_from_catalogue(d)
            _beam_fx_from_ranges(d)
            if _parts_from_catalogue(d):
                _keep_parts(path, d)
            lib[d["key"]] = d
    return lib


def _strobes_from_catalogue(d: dict):
    """A fixture added before the converters read strobe ranges gets them from the catalogue, its own calibration
    left alone."""
    for source, at in (("qlc", 10), ("ofl", 6)):
        if source in d and d[source].get("converter", 0) < at:
            fresh = shadow.get(f"{source}:{d[source].get('key', '')}") or {}
            for mode, chans in d.get("modes", {}).items():
                new = fresh.get("modes", {}).get(mode, [])
                if mode in d.get("manual", {}).get("channels", {}):
                    continue  # read from its manual (library/manual.py): the manual's word on the strobe stays
                for c, n in zip(chans, new if len(new) == len(chans) else [], strict=False):
                    if c["attr"] == n["attr"] and "default" in c and "strobe_range" in n:
                        c.update({k: n[k] for k in ("strobe_range", "strobe_hz") if k in n})


WHEELS = ("gobo", "prism", "frost")


def _wheels_from_catalogue(d: dict):
    """A QLC+ fixture added before its converter read gobos, prisms and frost from their names (converter 11)
    gets them from the catalogue: the wheel channels the catalogue now plays, the beam effects it lacks; its own
    values and calibration left alone."""
    if "qlc" not in d or d["qlc"].get("converter", 0) >= 11:
        return
    fresh = shadow.get(f"qlc:{d['qlc'].get('key', '')}") or {}
    table = fresh.get("beam_fx", {})
    if not table:
        return
    for mode, chans in d.get("modes", {}).items():
        new = fresh.get("modes", {}).get(mode, [])
        if len(new) != len(chans) or mode in d.get("manual", {}).get("channels", {}):
            continue  # (a mode read from its manual keeps the manual's channels)
        for c, n in zip(chans, new, strict=False):
            if (
                c["attr"] != n["attr"]
                and n["attr"] in WHEELS
                and "default" in c
                and n["attr"] not in {x["attr"] for x in chans}
            ):
                c["attr"] = n["attr"]  # (a wheel it held open, now played)
    own = d.setdefault("beam_fx", {"open": {}})
    for fx, entry in table.items():
        if fx not in own:
            own[fx] = entry
    if fresh.get("gobo_names") and not d.get("gobo_names"):
        d["gobo_names"] = fresh["gobo_names"]


HOLDS_12 = shadow.CATALOG_DIR / "qlc-holds-12.json.gz"


@cache
def _holds_12() -> dict:
    """The held values QLC+ converter 12 changed: {qlc key: {mode: {channel index: [before, now]}}}."""
    try:
        return json.loads(gzip.decompress(HOLDS_12.read_bytes()))["fixtures"]
    except OSError:
        return {}


def _holds_from_catalogue(d: dict):
    """A QLC+ fixture added before converter 12 holds its unplayed channels where converter 12 does: a speed channel
    at tracking (not its slowest vector speed), an iris, frost or shutter open (not pulsing), a turning effect
    stopped. Only a channel still at converter 11's value changes: one set by hand keeps its own."""
    if "qlc" not in d or d["qlc"].get("converter", 0) >= 12:
        return
    table = _holds_12().get(d["qlc"].get("key", ""), {})
    for mode, changes in table.items():
        chans = d.get("modes", {}).get(mode, [])
        for i, (before, now) in changes.items():
            c = chans[int(i)] if int(i) < len(chans) else {}
            if c.get("default") == before:
                c["default"] = now


PLAYED_13 = ("gobo_rotation", "gobo2", "iris")  # channels QLC+ converter 13 plays that it held before


def _turning_from_catalogue(d: dict):
    """A QLC+ fixture added before converter 13 gets what that converter reads more: its lamp's "lamp on" (struck as
    the show starts, dmx/lamps.py), a gobo rotation channel named
    only in words (gobo_rotate), a second gobo wheel (gobo2, a texture over the first), an iris the show narrows, and
    a wheel that lists each gobo still and turning plays them so. Modes mapped by hand or read from a manual keep
    their channels; its other beam effects stay its own."""
    if "qlc" not in d or d["qlc"].get("converter", 0) >= 13:
        return
    fresh = shadow.get(f"qlc:{d['qlc'].get('key', '')}") or {}
    if not fresh:
        return
    own_modes = set(d.get("mapped", {}).get("modes", [])) | set(d.get("manual", {}).get("channels", {}))
    for mode, chans in d.get("modes", {}).items():
        new = fresh.get("modes", {}).get(mode, [])
        if len(new) != len(chans) or mode in own_modes:
            continue
        for k, (c, n) in enumerate(zip(chans, new, strict=False)):
            fresh_one = all(x["attr"] != n["attr"] for x in chans if x is not c)  # (one of its kind in the mode)
            if n["attr"] in PLAYED_13 and "default" in c and fresh_one and (c["attr"] != n["attr"] or "closed" in n):
                chans[k] = dict(n)
            elif "lamp_on" in n and c["attr"] == n["attr"]:  # a lamp to strike (dmx/lamps.py)
                c["lamp_on"] = n["lamp_on"]
    own = d.setdefault("beam_fx", {"open": {}})
    table = fresh.get("beam_fx", {})
    still = table.get("gobo", {}).get("gobo")
    if "gobo_rotate" in table and "gobo_rotate" not in own and still and own.get("gobo", {}).get("gobo") != still:
        mine = own.get("gobo", {}).get("gobo", [])
        if set(still) <= set(mine) or len(mine) == 2 * len(still):  # (its list held each gobo twice)
            own["gobo"] = dict(table["gobo"])
            if fresh.get("gobo_names"):
                d["gobo_names"] = fresh["gobo_names"]
    for fx in ("gobo_rotate", "gobo2"):
        if fx in table and fx not in own:
            own[fx] = table[fx]
    spin, mine = table.get("prism_spin", {}).get("prism"), own.get("prism_spin", {}).get("prism")
    same = isinstance(spin, dict) and isinstance(mine, dict)
    same = same and all(sorted(spin.get(k, [])) == sorted(mine.get(k, [])) for k in set(spin) | set(mine))
    if same and spin != mine:  # the same ranges, a turn read the wrong way round before
        own["prism_spin"] = {"prism": spin}


TEXTURE_CHANNELS = ("anim", "anim_rot")  # channels QLC+ converter 15 plays that it held before


def _textures_from_catalogue(d: dict):
    """A QLC+ fixture added before converter 15 gets its animation wheel (anim, anim_rot: "animation") and its second
    gobo wheel scrolling (gobo2_scroll) from the catalogue. Held channels only: modes mapped by hand or read from a
    manual keep theirs; its own beam effects stay its own."""
    if "qlc" not in d or d["qlc"].get("converter", 0) >= 15:
        return
    fresh = shadow.get(f"qlc:{d['qlc'].get('key', '')}") or {}
    table = fresh.get("beam_fx", {})
    if not ("animation" in table or "gobo2_scroll" in table):
        return
    own_modes = set(d.get("mapped", {}).get("modes", [])) | set(d.get("manual", {}).get("channels", {}))
    took = set()
    for mode, chans in d.get("modes", {}).items():
        new = fresh.get("modes", {}).get(mode, [])
        if len(new) != len(chans) or mode in own_modes:
            continue
        for k, (c, n) in enumerate(zip(chans, new, strict=False)):
            if n["attr"] in TEXTURE_CHANNELS and "default" in c and all(x["attr"] != n["attr"] for x in chans):
                chans[k] = dict(n)
                took.add(n["attr"])
    own = d.setdefault("beam_fx", {"open": {}})
    if "animation" in table and "animation" not in own and took:
        own["animation"] = {k: v for k, v in table["animation"].items() if k in took}
    if "gobo2_scroll" in table and "gobo2_scroll" not in own and "gobo2" in own:
        own["gobo2_scroll"] = table["gobo2_scroll"]


PARTS_FROM = {"qlc": 14, "ofl": 7}  # the converters that read a fixture's lights from its channel names


def _keep_parts(path: Path, d: dict):
    """The parts the catalogue gave a fixture, written into its file: the apps draw a rig from the files (a GigBAR
    still read as one moving head there, its DDF sub-devices not joined). Only those keys change; a file that
    can't be written (a shipped one in the app) keeps playing from memory."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        keys = ("modes", "ddf", "parts") if d.get("ddf", {}).get("joined_from") else ("parts",)
        raw.update({k: d[k] for k in keys})  # (not the other catch-ups: they stay the catalogue's to improve)
        path.write_text(json.dumps(raw, indent=2), encoding="utf-8")
    except (OSError, ValueError):
        pass


def _parts_from_catalogue(d: dict) -> bool:
    """A fixture made of several lights (a GigBAR) added before the converters read its parts gets them from the
    catalogue, for the modes whose channels are still the library's (not mapped by hand, not from a manual).
    True when it got them."""
    if "parts" in d or inert(d):
        return False
    if "ddf" in d and d["ddf"].get("converter", 0) < 4 and len(d.get("modes", {})) > 1:
        # a DDF fixture kept as sub-devices, one light per mode: the one mode they make (ddf._join), unless it is
        # yours by now (mapped, from a manual)
        from amadeus.library import ddf

        fresh = shadow.get(f"ddf:{ddf.slug(d['manufacturer'], d['model'])}") or {}
        own = set(d.get("mapped", {}).get("modes", [])) | set(d.get("manual", {}).get("channels", {}))
        if set(fresh.get("ddf", {}).get("joined_from", [])) == set(d["modes"]) and not own & set(d["modes"]):
            d["modes"], d["ddf"] = copy.deepcopy(fresh["modes"]), {**d["ddf"], **fresh["ddf"]}
            if "parts" in fresh:
                d["parts"] = copy.deepcopy(fresh["parts"])
            return True
        return False
    source = next((s for s in PARTS_FROM if s in d and d[s].get("converter", 0) < PARTS_FROM[s]), None)
    if source is None:
        return False
    fresh = shadow.get(f"{source}:{d[source].get('key', '')}") or {}
    own = set(d.get("mapped", {}).get("modes", [])) | set(d.get("manual", {}).get("channels", {}))
    found = {
        mode: ps
        for mode, ps in fresh.get("parts", {}).items()
        if mode not in own and len(d.get("modes", {}).get(mode, [])) == len(fresh["modes"][mode])
    }
    if found:
        d["parts"] = found
    return bool(found)


def _beam_fx_from_ranges(d: dict):
    """The gobos, prism and frost a fixture made from a chart or mapped by hand has channels for but no values:
    read from the chart's ranges in its file (beam_ranges.py), so its wheels play like a converted fixture's. A
    converted fixture's come from its converter (the same reading, where the library has no preset)."""
    from amadeus.library import beam_ranges

    def chart(d, mode):  # the chart it was made or mapped from
        return d.get("made", {}).get("channels", {}).get(mode) or d.get("manual", {}).get("channels", {}).get(mode)

    beam_ranges.rest_open(d, chart)  # its wheels at rest out of the beam, whatever the file holds them at
    if any(k in d for k in ("qlc", "ofl", "gdtf", "ddf")) and "made" not in d:
        return
    if beam_ranges.missing(d):
        beam_ranges.fill(d, lambda d, mode: d.get("made", {}).get("channels", {}).get(mode))


def path_of(key: str) -> Path:
    """The file a definition comes from: yours if you have one, else the shipped one."""
    mine = (USER_DIR or LIB_DIR) / f"{key}.json"
    return mine if mine.exists() else LIB_DIR / f"{key}.json"


def save(key: str, data: dict) -> Path:
    """Writes a definition to your fixtures (the shipped library stays as it came)."""
    from amadeus.library import beam_ranges

    path = (USER_DIR or LIB_DIR) / f"{key}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(beam_ranges.unfilled(data), indent=2), encoding="utf-8")
    library.cache_clear()
    return path


def set_lens(key: str, beam_deg: float, beam_deg_max: float | None = None, lumens: float | None = None) -> list[str]:
    """A fixture's lens as its manual gives it, into your copy of the definition: the beam angle (with a zoom: its
    tightest), the zoom's widest (0 or None: no zoom range) and the light it puts out (None: as it was). The show's
    zoom and the visualisers' beams follow it. Returns the problems (nothing saved if any)."""
    defn = json.loads(json.dumps(get(key)))
    defn.pop("key", None)
    problems = []
    if not 0.5 <= beam_deg <= 120:
        problems.append('A beam angle is 0.5° to 120° (the manual\'s "beam angle", not the field angle)')
    if beam_deg_max and not beam_deg < beam_deg_max <= 120:
        problems.append("The zoom's widest angle is wider than its tightest, at most 120°")
    if lumens is not None and not 0 < lumens <= 200_000:
        problems.append("Light output is in lumens: more than 0, at most 200,000")
    if problems:
        return problems
    phys = defn.setdefault("physical", {})
    phys["beam_deg"] = round(float(beam_deg), 1)
    if beam_deg_max:
        phys["beam_deg_max"] = round(float(beam_deg_max), 1)
    else:
        phys.pop("beam_deg_max", None)
    if lumens is not None:
        phys["lumens"] = round(float(lumens))
        phys.pop("_lumens_note", None)
    save(key, defn)
    return []


def get(key: str) -> dict:
    lib = library()
    if key not in lib:
        if "#" in key:  # one light of a fixture made of several (library/parts.py)
            return _part(key)
        raise SystemExit(f"Unknown fixture '{key}'. Known: {', '.join(lib)}")
    return lib[key]


_PARTS: dict[str, tuple[dict, dict]] = {}  # part key → (its fixture's definition, the part's): made once per definition


def _part(key: str) -> dict:
    from amadeus.library import parts

    base, mode, part = key.split("#", 2)
    whole = get(base)
    known = _PARTS.get(key)
    if known is not None and known[0] is whole:  # (patch keys its plans by the definition: the same one every frame)
        return known[1]
    found = parts.parts_of(whole, mode)
    named = next((p for p in found if parts.slug(p["name"]) == part), None)
    named = named or next((p for p in found if parts.family(p["name"]) == part), None)  # (a family: its first light)
    if named is None:
        raise SystemExit(f"Unknown fixture '{key}': {base} has no part '{part}' in mode '{mode}'")
    d = parts.definition(whole, mode, parts.slug(named["name"]))
    _PARTS[key] = (whole, d)
    return d


def family(fx: dict) -> str:
    """The model a fixture plays as: its own (`fixture`), or `plays_as` when it stands in for another model (a spare
    for a broken one). The show groups, pairs and sections it with that model's fixtures; its DMX stays its own."""
    if fx.get("part_family"):  # a GigBAR's light: with the like lights of its bar and your other bars (parts.split)
        return fx["part_family"]
    stand_in = fx.get("plays_as")
    return stand_in if stand_in and stand_in in library() else fx["fixture"]


def joined_mode(defn: dict, mode: str) -> str:
    """A set's mode that was one sub-device of a fixture the DDF library splits up (a GigBAR's "52ch(06SPOT1-2)"):
    the one real mode the converter joins them into now (library/ddf.py _join)."""
    if mode not in defn["modes"] and mode in defn.get("ddf", {}).get("joined_from", []):
        return next(iter(defn["modes"]))
    return mode


def channels(defn: dict, mode: str) -> list[dict]:
    if mode not in defn["modes"]:
        raise SystemExit(f"{defn['key']} has no mode '{mode}'. Modes: {', '.join(defn['modes'])}")
    return defn["modes"][mode]


def default_mode(defn: dict) -> str:
    """The richest mode: most channels (16-bit movement, per-head colour)."""
    return max(defn["modes"], key=lambda m: len(defn["modes"][m]))


def mode_for_footprint(defn: dict, footprint: int) -> str | None:
    return next((m for m, ch in defn["modes"].items() if len(ch) == footprint), None)


def heads(defn: dict, mode: str) -> list[int]:
    hs = sorted({c["head"] for c in channels(defn, mode) if "head" in c})
    return hs or [0]  # 0 = the whole fixture is one element


def cell_motors(defn: dict, mode: str) -> bool:
    """A bar whose cells tilt on their own (a tilt channel per cell, COLORado PXL Curve), not on one shared motor."""
    return any(c["attr"] == "tilt" and "head" in c for c in channels(defn, mode))


# A bee eye (Clay Paky B-EYE, a "big bee eye" wash): a head whose front is a honeycomb of small lenses, each its own
# narrow beam, the beams opening with the zoom. The visualisers draw its lenses and their beams.
BEE_EYE = re.compile(r"bee[\s-]?eyes?|(?<![a-z])b-eye", re.I)
HONEYCOMB = (7, 19, 37, 61)  # lenses in full rings round the middle one


def bee_eye(defn: dict) -> int:
    """How many lenses a bee eye has (0: not a bee eye): the definition's `physical.lenses`, else the model's
    "19x40W", else its pixels (a red channel each), else a K10's 19."""
    if defn.get("kind") != "moving_head":
        return 0
    if defn.get("physical", {}).get("lenses"):
        return int(defn["physical"]["lenses"])
    if not BEE_EYE.search(defn.get("model", "")):
        return 0
    if m := re.search(r"(\d{1,2})\s*x\s*\d+\s*w", defn["model"], re.I):
        return int(m.group(1))
    if re.search(r"\bk(15|20|25)\b", defn["model"], re.I):  # the bigger B-EYEs
        return 37
    reds = max((sum(c["attr"] == "red" for c in ch) for ch in defn.get("modes", {}).values()), default=0)
    return min(HONEYCOMB, key=lambda n: abs(n - reds)) if reds >= 7 else 19


def honeycomb(n: int) -> list[tuple[int, int, float]]:
    """A bee eye's lenses in the order its pixels are numbered: the middle one, then ring by ring, each from the top
    clockwise as you face it. Per lens: (ring, place on the ring, angle in turns from the top). The visualisers lay
    them out the same way (FixtureModels)."""
    out = [(0, 0, 0.0)]
    r = 1
    while len(out) < n:
        out += [(r, k, k / (6 * r)) for k in range(6 * r)][: n - len(out)]
        r += 1
    return out


# A bee eye plays the head's beam effect with its own channels: an open beam (or frost) lights every lens; a gobo is
# a pattern of lit and dark lenses, of the gobo's style (the show picks one as it picks a gobo); a prism is the
# flower (three petals round the middle); rotation and spin turn the front (its barrel roll), slow when calm and
# fast in a drop, mirrored heads the other way.
BEE_PATTERNS = (  # (style, name, lit(ring, place, angle, outer ring))
    ("rings", "outer ring", lambda r, k, a, R: r == R),
    ("rings", "inner rings", lambda r, k, a, R: r < R),
    ("rings", "bullseye", lambda r, k, a, R: r % 2 == 0),
    ("dots", "every other", lambda r, k, a, R: r == 0 or k % 2 == 0),
    ("dots", "corners", lambda r, k, a, R: r > 0 and k % r == 0 and r == R),
    ("shapes", "star", lambda r, k, a, R: r == 0 or k % r == 0),
    ("shapes", "halves", lambda r, k, a, R: r == 0 or a < 0.5),
    ("curves", "spiral", lambda r, k, a, R: r == 0 or int((a + r / 9) * 6) % 2 == 0),
    ("curves", "crescent", lambda r, k, a, R: r > 0 and (a + 1 / 12) % 1 < 0.42),
)
BEE_FLOWER = lambda r, k, a, R: r == 0 or int(a * 6) % 2 == 0  # noqa: E731  the prism: three petals
ROLL_FX = ("gobo_rotate", "gobo_spin", "prism_spin")  # effects that turn the front
ROLL_TURNS_S = 0.5  # how fast the front turns at the roll's fastest (estimated: no maker says)


def bee_gobo_groups() -> dict[str, list[int]]:
    """A bee eye's lens patterns by style, as a wheel's gobos (1-based into BEE_PATTERNS)."""
    out: dict[str, list[int]] = {}
    for i, (style, _, _) in enumerate(BEE_PATTERNS):
        out.setdefault(style, []).append(i + 1)
    return out


def bee_look(n: int, s) -> tuple[list[float], float]:
    """What a bee eye with `n` lenses plays for state `s`: each lens's share of the light (0 dark .. 1 lit) and how its
    front turns (turns per second, negative the other way; 0 still)."""
    fx = getattr(s, "fx", "open")
    cells = honeycomb(n)
    outer = cells[-1][0]
    if fx.startswith("prism"):
        lit = BEE_FLOWER
    elif fx.startswith("gobo"):
        lit = BEE_PATTERNS[getattr(s, "gobo", 0) % len(BEE_PATTERNS)][2]
    else:
        lit = None
    shares = [1.0 if lit is None or lit(r, k, a, outer) else 0.0 for r, k, a in cells]
    turns = 0.0
    if fx in ROLL_FX:
        turns = ROLL_TURNS_S * (0.15 + 0.85 * min(max(getattr(s, "fx_speed", 0.5), 0.0), 1.0))
        turns = -turns if getattr(s, "fx_reverse", False) else turns
    return shares, turns


def roll_value(c: dict, turns: float) -> int:
    """A bee eye's barrel roll channel for a front turning `turns` per second: its still position when 0, else the
    speed in the clockwise (or counter-clockwise) range, both [slow, fast]."""
    rng = c.get("cw") if turns > 0 else c.get("ccw") if turns < 0 else None
    if turns == 0 or not rng:
        return int(c.get("default", 0))
    k = min(abs(turns) / ROLL_TURNS_S, 1.0)
    return round(rng[0] + (rng[1] - rng[0]) * k)


def pixels(defn: dict, chans: list[dict]) -> list[int]:
    """Per channel: the bee eye lens (pixel) its colour belongs to, -1 for the rest. A channel's own `pixel`
    (0-based) wins; else the colour channels that repeat are the pixels in order, after any master colour
    channels before them (a mode with 20 reds for 19 lenses: the first is the master)."""
    n = bee_eye(defn)
    out = [-1] * len(chans)
    if not n:
        return out
    if any("pixel" in c for c in chans):
        return [int(c["pixel"]) if "pixel" in c else -1 for c in chans]
    for colour in ("red", "green", "blue", "white", *DARK_EMITTERS):
        idx = [i for i, c in enumerate(chans) if c["attr"] == colour]
        if len(idx) < n:
            continue
        for k, i in enumerate(idx[len(idx) - n :]):
            out[i] = k
    return out


# Fixtures that can hurt eyes: risk group 2 and 3 (IEC 62471, `physical.risk_group` from the manual or label).
# This is alpha software: those stay dark with real lights. Without a rating we estimate it from the light
# packed into each beam: a Sharpy or a Pointe counts, a Fuze, a Katana or a wash doesn't.
POWERFUL_LUMENS = 5000  # per beam
POWERFUL_LM_PER_DEG2 = 200  # lumens per square degree of beam


def high_risk(defn: dict) -> bool:
    """Risk group 2 or 3, or (unrated) a narrow beam with real power."""
    phys = defn.get("physical", {})
    if phys.get("risk_group") is not None:
        return int(phys["risk_group"]) >= 2
    lumens, beam = phys.get("lumens"), phys.get("beam_deg")
    if not lumens or not beam or defn.get("kind") not in MOVING:
        return False
    per_beam = lumens / len(heads(defn, default_mode(defn)))
    return per_beam >= POWERFUL_LUMENS and per_beam / float(beam) ** 2 >= POWERFUL_LM_PER_DEG2


def bar_length_m(fx: dict, defn: dict) -> float:
    """Length of a multi-cell fixture (LED bar, moving bar): the rig's `length_m`, else its housing."""
    if fx.get("length_m"):
        return float(fx["length_m"])
    size = defn.get("physical", {}).get("size_mm")
    if size and tube(defn):  # a tube's length is its longest side, whichever axis the file put it on
        return max(size) / 1000
    return size[0] / 1000 if size and size[0] else 1.0


def expand(fx: dict, stage_w: float | None = None) -> list[dict]:
    """Rig fixture → elements. Cells of a bar sit along the bar (`offset_m` from its centre, along its own
    axis, which `rot_deg` turns); `x` is the element's stage position as a fraction of the stage width
    (exact when `stage_w` is given, for ordering otherwise). The cells of an upright tube are stacked above its
    base (`offset_m` from its middle, upwards): they share its `x`."""
    defn = get(fx["fixture"])
    kind = "inert" if inert(defn) else ELEMENT_KIND.get(defn["kind"], "par")
    hs = heads(defn, fx["mode"])
    n = len(hs)
    length = bar_length_m(fx, defn)
    rot = math.radians(fx.get("rot_deg", 0.0))
    standing = upright(fx, defn)
    out = []
    part_at = fx.get("part_at_m")  # one light of a fixture made of several: its place along the bar (parts.split)
    for i, h in enumerate(hs):
        k = n - 1 - i if fx.get("reverse") else i  # "reverse": head 1 is on the audience's right (a tube's top)
        off = 0.0 if n == 1 else -length / 2 + length * (k + 0.5) / n
        if part_at is not None and n == 1:
            off = -part_at if fx.get("reverse") else part_at
            x = fx["x"] + off * math.cos(rot) / stage_w if stage_w else fx["x"] + off * 0.01
        elif n == 1 or standing:
            x = fx["x"]
        elif stage_w:
            x = fx["x"] + off * math.cos(rot) / stage_w
        else:  # old sets (no stage width at hand): the historic spacing, for ordering only
            width = fx.get("width", 0.08 * (n - 1))
            x = fx["x"] - width / 2 + width * k / (n - 1)
        e = {
            "id": fx["id"] if h == 0 else f"{fx['id']}.{h}",
            "fixture": fx["id"],
            "head": h,
            "kind": kind,
            "x": round(x, 4),
            "label": f"{defn['manufacturer']} {defn['model']}",
        }
        if n > 1 or part_at is not None:
            e["offset_m"] = round(off, 4)
        if part_at is not None:
            e["part_of"] = fx["part_of"]
        if standing:  # (geometry.position stacks it above the tube's base)
            e["upright"], e["length_m"] = True, round(length, 4)
        out.append(e)
    return out


# ---------------------------------------------------------------- colour wheels


def _chroma(rgb):
    m = max(rgb)
    return tuple(v / m for v in rgb) if m > 1e-6 else (0.0, 0.0, 0.0)


# ---------------------------------------------------------------- favourites

# The colours and gobos the user likes best on a model, marked in the apps (Fixtures › Favourites) and kept in
# their copy of its definition: {"favorites": {"color": [colour-wheel slot index, 0 = open], "gobo": [gobo number,
# 1-based like gobo_groups]}}. The show prefers them, it isn't limited to them: a wheel takes a favourite colour
# when it is near enough the colour wanted (FAVORITE_PULL), a gobo look turns up a favourite more often
# (gobos.rotation), and a phrase's palette leans to one with a favourite colour in it (engine/looks.py).
FAVORITE_KINDS = ("color", "gobo")
# a favourite slot's distance to the wanted colour counts this much (squared): it wins while it is within about
# 1.4× the nearest slot's distance, so blue may become a favourite cyan, never a favourite red
FAVORITE_PULL = 0.5


def favorites(defn: dict, kind: str) -> list[int]:
    """The favourite colour-wheel slots (kind "color", 0-based) or gobos (kind "gobo", 1-based) of a model."""
    out = defn.get("favorites", {}).get(kind, [])
    return [int(v) for v in out if isinstance(v, (int, float)) and not isinstance(v, bool)]


def gobo_count(defn: dict) -> int:
    """How many gobos the "gobo" effect can put in the beam (a bee eye: its lens patterns)."""
    if bee_eye(defn):
        return len(BEE_PATTERNS)
    vals = next((v for v in defn.get("beam_fx", {}).get("gobo", {}).values() if isinstance(v, list)), [])
    return len(vals)


def set_favorites(key: str, kind: str, values: list[int]) -> list[str]:
    """Mark a model's favourite colours (wheel slots, 0-based) or gobos (1-based), into your copy of its
    definition; an empty list clears them. Every fixture of that model, in every set, prefers them. Returns the
    problems (nothing saved if any)."""
    if kind not in FAVORITE_KINDS:
        return [f"Favourites are for {' or '.join(FAVORITE_KINDS)}, not {kind!r}"]
    defn = json.loads(json.dumps(get(key)))
    defn.pop("key", None)
    if kind == "color":
        n = len(defn.get("color_wheel", {}).get("slots", []))
        if n < 2:
            return ["This fixture has no colour wheel"]
        lo, hi, what = 1, n - 1, "a colour-wheel slot"
    else:
        n = gobo_count(defn)
        if n < 1:
            return ["This fixture has no gobos the show plays"]
        lo, hi, what = 1, n, "a gobo"
    bad = [v for v in values if not lo <= int(v) <= hi]
    if bad:
        return [f"{bad[0]} is not {what} of this fixture ({lo}–{hi})"]
    fav = defn.setdefault("favorites", {})
    fav[kind] = sorted({int(v) for v in values})
    if not fav[kind]:
        fav.pop(kind)
    if not fav:
        defn.pop("favorites")
    save(key, defn)
    return []


# Per wheel (its slots list): the slots' colours and favourites as they were read, their chromas with the weight
# their distance counts, and the answers given so far. nearest_slot runs for every wheel head every frame, mostly
# for the same few palette colours.
_WHEELS: dict[int, tuple[list, tuple, list, dict]] = {}


def _wheel(slots: list, fav: tuple = ()) -> tuple[list, dict]:
    rgbs = (tuple(tuple(s["rgb"]) for s in slots), fav)
    w = _WHEELS.get(id(slots))
    if w is None or w[0] is not slots or w[1] != rgbs:  # new, or the wheel was edited: read it again
        if len(_WHEELS) > 256:
            _WHEELS.clear()
        chromas = [(s, _chroma(s["rgb"]), FAVORITE_PULL if k in fav else 1.0) for k, s in enumerate(slots) if k]
        w = _WHEELS[id(slots)] = (slots, rgbs, chromas, {})
    return w[2], w[3]


def nearest_slot(defn: dict, rgb, white: float = 0.0) -> dict:
    """Pick the colour-wheel slot closest to the wanted colour (white flash → open); a favourite slot near enough
    wins over a slightly closer one (FAVORITE_PULL)."""
    slots = defn["color_wheel"]["slots"]
    if white > 0.5 or max(rgb) - min(rgb) < 0.2 or len(slots) < 2:  # unsaturated (or only open) → open/white
        return slots[0]
    chromas, seen = _wheel(slots, tuple(favorites(defn, "color")) if "favorites" in defn else ())
    want = _chroma(rgb)
    best = seen.get(want)
    if best is None:
        best = min(chromas, key=lambda sc: sc[2] * sum((a - b) ** 2 for a, b in zip(sc[1], want)))[0]
        if len(seen) > 4096:  # (a long crossfade passes many colours)
            seen.clear()
        seen[want] = best
    return best


def has_wheel(defn: dict) -> bool:
    return "color_wheel" in defn


# ---------------------------------------------------------------- LED rings

# An LED ring or strip round a head's lens, on one channel of colour macros (named in the mapper). It wears the
# beam's colour while the head plays and goes off when it rests, but it plays the phrase, not the notes: it stays
# lit a while after the beam went dark and takes a new colour only once that colour has lasted (no blips).
RING_REST_S = 3.0  # dark this long: the head rests, the ring goes off
RING_SETTLE_S = 1.0  # a colour lasts this long before the ring takes it (a white flash doesn't change it)
_rings: dict[str, dict] = {}  # fixture id → {"lit": when its beam last shone, "slot", "want", "since"}


def _ring_off(slot: dict) -> bool:
    return max(slot["rgb"]) <= 0.0 or bool(OFF_WORDS.search(slot["name"]))


def ring_colour(slots: list[dict], rgb, white: float = 0.0) -> dict | None:
    """The ring's colour nearest the beam's (an unsaturated beam: its white, if it has one); None: none fits."""
    lit = [s for s in slots if not _ring_off(s)]
    if white > 0.5 or max(rgb) - min(rgb) < 0.2:
        return min(lit, key=lambda s: max(s["rgb"]) - min(s["rgb"]), default=None) if lit else None
    want = _chroma(rgb)
    coloured = [s for s in lit if max(s["rgb"]) - min(s["rgb"]) >= 0.2]
    return min(coloured, key=lambda s: sum((a - b) ** 2 for a, b in zip(_chroma(s["rgb"]), want)), default=None)


def ring_slot(defn: dict, fx_id: str, s, now: float | None = None) -> dict | None:
    """The colour a head's ring wears in state `s` (None: off, or it has no named colours). The DMX and the
    visualiser both ask; asked again at the same moment it answers the same."""
    slots = defn.get("ring_color", {}).get("slots", [])
    if not slots:
        return None
    now = time.monotonic() if now is None else now
    r = _rings.setdefault(fx_id, {"lit": -1e9, "slot": None, "want": None, "since": now})
    if s.dimmer > 0.02 and max(s.r, s.g, s.b, s.white) > 0.02:
        r["lit"] = now
        want = ring_colour(slots, (s.r, s.g, s.b), s.white)
        if want is not None and want != r["want"]:
            r["want"], r["since"] = want, now
        if r["want"] is not None and (r["slot"] is None or now - r["since"] >= RING_SETTLE_S):
            r["slot"] = r["want"]
    if r["slot"] is not None and now - r["lit"] > RING_REST_S:
        r["slot"] = None
    return r["slot"]


def ring_value(defn: dict, fx_id: str, s, now: float | None = None) -> int:
    """The ring colour channel's value for a head in state `s` (the middle of its slot; off when it rests)."""
    slot = ring_slot(defn, fx_id, s, now)
    if slot is None:
        slots = defn.get("ring_color", {}).get("slots", [])
        slot = next((x for x in slots if _ring_off(x)), None)
    return (slot["from"] + slot["to"]) // 2 if slot else 0


# ---------------------------------------------------------------- patching


# a beam effect a fixture (or its mode) can't play, played as the nearest one it can: a rotating gobo as a still one
FX_FALLBACK = {"gobo_rotate": "gobo", "gobo_shake": "gobo", "gobo_spin": "gobo", "prism_spin": "prism"}


def beam_effect(defn: dict, chans: list[dict], fx: str) -> str:
    """The beam effect the fixture really plays for `fx`: the one asked for when this mode has its channels, else
    the nearest it has, else an open beam."""
    table = defn.get("beam_fx", {})
    attrs = {c["attr"] for c in chans}
    while fx:
        entry = table.get(fx)
        if isinstance(entry, dict) and set(entry) <= attrs:
            return fx
        fx = FX_FALLBACK.get(fx, "")
    return "open"


def _turning(val: dict, speed: float, back: bool) -> int:
    """A rotation channel's value for a speed (0..1), the one way or the other (where the fixture has both; one
    that turns only one way, that way)."""
    lo, hi = val["reverse"] if (back or "range" not in val) and "reverse" in val else val["range"]
    return round(lo + (hi - lo) * min(max(speed, 0.0), 1.0))


def _layers(defn: dict, chans: list[dict], shown: str, layer: str) -> list[tuple]:
    """The (channel, value) pairs that lay `layer` (State.layer) over the effect `shown`: only what this mode has, on
    channels the effect doesn't use itself (a prism on the gobo wheel's channel can't join a gobo)."""
    table = defn.get("beam_fx", {})
    used, out = set(table.get(shown, {})), []
    for name in layer.split("+"):
        entry = table.get(beam_effect(defn, chans, name), {})
        if entry and not used & set(entry):
            used |= set(entry)
            out += entry.items()
    return out


TEXTURES = ("gobo2", "gobo2_scroll", "animation", "prism", "prism_spin")  # what can lie over a gobo (State.layer)


def textures(defn: dict, chans: list[dict]) -> set[str]:
    """The textures this fixture, in this mode, can lay over its gobo: a second wheel's gobo (still or scrolling), an
    animation wheel turning in front of it, a prism. Each on channels of its own."""
    shown = next((fx for fx in ("gobo_rotate", "gobo") if beam_effect(defn, chans, fx) == fx), "")
    if not shown:
        return set()
    table = defn.get("beam_fx", {})
    return {t for t in TEXTURES if t in table and beam_effect(defn, chans, t) == t and _layers(defn, chans, shown, t)}


def zoom_of(s) -> float:
    """How wide the zoom opens for a state: 0 tightest .. 1 widest (a frost wash always wide)."""
    return 1.0 if getattr(s, "fx", "open") == "frost" else min(max(getattr(s, "zoom", 0.0), 0.0), 1.0)


def patched(fx: dict) -> bool:
    """Has a start address. A fixture added without one plays in the visualiser only until it gets one."""
    return isinstance(fx.get("address"), int) and not isinstance(fx.get("address"), bool)


def white_share(s) -> float:
    """What a white emitter plays for a state: its flash white, plus the white inside its colour. A white look
    lights the emitter fully next to R, G and B; a tint (warm white, ice) lights it less the more tinted it is
    (min²/max of the colour), and a saturated colour (one emitter near zero) leaves it dark, so colours never pale."""
    r, g, b = max(s.r, 0.0), max(s.g, 0.0), max(s.b, 0.0)
    mx = max(r, g, b)
    inner = min(r, g, b) ** 2 / mx if mx > 1e-6 else 0.0
    return max(s.white, 0.0) + inner


def _strobing(chans: list[dict], els: dict) -> dict:
    """Which strobe channels flash this frame: {"values": {channel offset: DMX value}, "held": the states they
    flash, whose dimmers stay open}. Only a real fast strobe (strobe.on_channel) plays on the channel: a flash on
    the beat grid gates the dimmer, exactly on the beat. A channel shared by the cells flashes only when every lit
    cell strobes; one that can't strobe that slowly stays quiet. The lights it doesn't reach flash on their dimmer."""
    values, held = {}, set()
    for off, c in enumerate(chans):
        if "strobe_range" not in c:
            continue
        cells = [els[c["head"]]] if c.get("head") in els else list(els.values())
        lit = [s for s in cells if s.dimmer > 0]
        hz = min((getattr(s, "strobe_hz", 0.0) for s in lit), default=0.0)
        v = strobe.value(c, hz) if strobe.on_channel(hz) else None
        if v is not None:
            values[off] = v
            held.update(id(s) for s in lit)
    return {"values": values, "held": held}


# What patch() reads from a fixture's definition and mode that never changes during a show, worked out once per
# definition and mode (a 60-head rig spent most of its frame on it). Edits make new channel lists (the mapper) or new
# definitions (saving clears the library), so the lists themselves are the key, kept here so their ids stay theirs.
_PLANS: dict[tuple[int, int], tuple] = {}

# what a channel plays, decided once from its definition (in patch's order of precedence, after the live strobe
# and beam-effect values)
(_ROLL, _FOG, _FAN, _UV, _DEFAULT, _PAN, _PAN_F, _CELL_TILT, _TILT, _TILT_F, _CELL_DIM, _DIM, _DIM_F, _CMY, _RGB,
 _WHITE, _WHEEL, _RING, _ZOOM, _LASER, _PARTY_LASER, _ZERO, _IRIS, _OTHER) = range(24)  # fmt: skip
DARK_LEVEL = 0.05  # below this a light with no dimmer (only an off colour) goes off
IRIS_TIGHTEST = 0.75  # the most the show closes an iris (State.iris 1): a narrow beam, never a closed one


def _op(c: dict, defn: dict, blacklight: bool) -> int:
    a = c["attr"]
    if a == "part_other":  # another light's channel on a fixture made of several (library/parts.py)
        return _OTHER
    if a == "lens_roll":
        return _ROLL
    if a == "fog":
        return _FOG
    if a == "fog_fan":
        return _FAN
    if a == "uv" and blacklight:
        return _UV
    if "default" in c:
        return _DEFAULT
    if a == "pan":
        return _PAN
    if a == "pan_fine":
        return _PAN_F
    if a in ("tilt", "tilt_fine") and "head" in c:
        return _CELL_TILT
    if a == "tilt":
        return _TILT
    if a == "tilt_fine":
        return _TILT_F
    if a == "dimmer" and "head" in c:
        return _CELL_DIM
    if a == "dimmer":
        return _DIM
    if a == "dimmer_fine":
        return _DIM_F
    if a in ("cyan", "magenta", "yellow"):
        return _CMY
    if a in ("red", "green", "blue"):
        return _RGB
    if a == "white":
        return _WHITE
    if a == "color_wheel":
        return _WHEEL
    if a == "ring_color":
        return _RING
    if a == "zoom" and "tight" in c:
        return _ZOOM
    if a == "iris" and "closed" in c:
        return _IRIS
    if a.startswith("laser_") and "laser" in defn:
        return _LASER
    if a == PARTY_LASER:
        return _PARTY_LASER
    return _ZERO


def _plan(defn: dict, chans: list[dict]) -> tuple:
    key = (id(defn), id(chans))
    p = _PLANS.get(key)
    if p is not None and p[0] is defn and p[1] is chans:
        return p
    if len(_PLANS) > 1024:
        _PLANS.clear()
    hs = sorted({c["head"] for c in chans if "head" in c}) or [0]  # (heads(), from the list at hand)
    blacklight = uv_only(defn)
    has_dimmer = any(c["attr"] == "dimmer" for c in chans)
    head_dimmers = any(c["attr"] == "dimmer" and "head" in c for c in chans)
    per_head_colour = len(hs) > 1
    px = pixels(defn, chans)
    ops = tuple((off, _op(c, defn, blacklight), c, c["attr"], c.get("head", 0), px[off]) for off, c in enumerate(chans))
    p = _PLANS[key] = (
        defn,
        chans,
        bool(inert(defn)),
        hs,
        per_head_colour,
        blacklight,
        (per_head_colour and not head_dimmers) or not has_dimmer,  # the RGB carries the level, not a dimmer
        any("strobe_range" in c for c in chans),
        any(c["attr"] == "cyan" for c in chans),
        has_wheel(defn),
        bee_eye(defn),
        ops,
        {},  # beam effect asked for → the one played (beam_effect)
        {},  # fixture id → its elements' ids, per head
    )
    return p


def patch(buf: bytearray, fx: dict, states: dict, limit: float | None = None) -> None:
    """Write one rig fixture's channels into a 512-byte universe buffer (nothing without a start address).

    `states` maps element id → engine State (dimmer, r, g, b, white, pan, tilt, all 0..1). `limit`: the
    brightness limiter's ceiling (dmx/limiter.py; None: its saved level), applied here, last, to the light only.
    """
    if not patched(fx):
        return
    ceiling = limiter.level() if limit is None else min(max(limit, 0.0), 1.0)
    defn = get(fx["fixture"])
    chans = channels(defn, fx["mode"])
    (_, _, is_inert, hs, per_head_colour, blacklight, rgb_level, strobes, has_cmy, wheel, bees, ops, shown_of,
     ids_of) = _plan(defn, chans)  # fmt: skip
    base = fx["address"] - 1
    if is_inert:  # never driven: every channel at its off value
        for off, c in enumerate(chans):
            if 0 <= base + off < 512 and c["attr"] != "part_other":
                buf[base + off] = int(c.get("default", 0))
        return
    fid = fx["id"]
    ids = ids_of.get(fid)
    if ids is None:  # (its elements' ids follow from its id and its heads)
        ids = ids_of[fid] = [(e["head"], e["id"]) for e in expand(fx)]
    els = {h: states[i] for h, i in ids}
    first = els[ids[0][0]]
    strobing = _strobing(chans, els) if strobes else None
    held = strobing["held"] if strobing else ()
    strobe_values = strobing["values"] if strobing else {}

    # per element: its light's level (open while its strobe channel flashes it, else with the flash), a dimmer
    # channel's level under the limiter, and how much the limiter turns its emitters down (the same for all of them,
    # so the colour keeps its hue; only where they carry the level: a dimmer channel is limited on its own)
    looks = {}
    for h, s in els.items():
        dim = s.dimmer if id(s) in held else s.dimmer * getattr(s, "gate", 1.0)
        level = min(max(max(dim, s.white), 0), 1, ceiling)
        ceil = 1.0
        if ceiling < 1.0 and rgb_level:
            peak = min((max(s.r, s.g, s.b, 0.0) + max(s.white, 0.0)) * dim, 1.0)
            if peak > ceiling:
                ceil = ceiling / peak
        looks[h] = (s, dim, level, ceil)
    look0 = looks[ids[0][0]]

    pan_l, tilt_l = fx.get("pan_limits", [0, 1]), fx.get("tilt_limits", [0, 1])  # optional hard limits
    want_pan = first.pan if getattr(first, "dmx_pan", None) is None else first.dmx_pan
    want_tilt = first.tilt if getattr(first, "dmx_tilt", None) is None else first.dmx_tilt
    pan = min(max(want_pan, pan_l[0]), pan_l[1])
    tilt = min(max(want_tilt, tilt_l[0]), tilt_l[1])
    p16, t16 = int(min(max(pan, 0), 1) * 65535), int(min(max(tilt, 0), 1) * 65535)
    # CMY fixtures mix the colour; their wheel (if any) stays open
    wheel_off = defn["color_wheel"].get("off") if wheel and rgb_level else None  # (no dimmer of its own)
    slot = (
        (defn["color_wheel"]["slots"][0] if has_cmy else nearest_slot(defn, (first.r, first.g, first.b), first.white))
        if wheel
        else None
    )
    shares, turns = bee_look(bees, first) if bees else ([], 0.0)  # a bee eye's lenses: lit in its pattern, turning
    overrides = {}
    want_fx = getattr(first, "fx", "open")
    shown = shown_of.get(want_fx)
    if shown is None:
        shown = shown_of[want_fx] = beam_effect(defn, chans, want_fx)
    for attr, val in defn.get("beam_fx", {}).get(shown, {}).items():
        if isinstance(val, list):  # one value per gobo
            overrides[attr] = val[getattr(first, "gobo", 0) % len(val)]
        elif isinstance(val, dict):  # rotation: [slow, fast] range, optionally the other direction
            overrides[attr] = _turning(val, getattr(first, "fx_speed", 0.5), getattr(first, "fx_reverse", False))
        else:
            overrides[attr] = val
    layer = getattr(first, "layer", "")  # over the effect, from wheels of their own (State.layer)
    if layer and shown != "open":
        second = getattr(first, "layer_gobo", -1)
        speed = getattr(first, "layer_speed", -1.0)
        speed = speed if speed >= 0 else getattr(first, "fx_speed", 0.5)
        for attr, val in _layers(defn, chans, shown, layer):
            if isinstance(val, list):
                overrides[attr] = val[(second if second >= 0 else getattr(first, "gobo", 0)) % len(val)]
            elif isinstance(val, dict):  # turning, against the gobo under it
                overrides[attr] = _turning(val, speed, not getattr(first, "fx_reverse", False))
            else:
                overrides[attr] = val

    for off, op, c, a, head, lens in ops:
        addr = base + off
        if op == _OTHER or not 0 <= addr < 512:
            continue
        s, dim, level, ceil = looks.get(head, look0)
        if off in strobe_values:  # the fixture's own strobe, at the rate the show asks
            v = strobe_values[off]
        elif a in overrides:
            v = overrides[a]
        elif op == _DEFAULT:
            v = c["default"]
        elif op == _RGB:
            scale = dim if rgb_level else 1.0
            if 0 <= lens < len(shares):  # a bee eye's lens: its share of the pattern
                scale *= shares[lens]
            v = round(
                min(max(((s.r if a == "red" else s.g if a == "green" else s.b) + s.white) * scale, 0), 1) * ceil * 255
            )
        elif op == _WHITE:
            scale = dim if rgb_level else 1.0
            if 0 <= lens < len(shares):
                scale *= shares[lens]
            v = round(min(max(white_share(s) * scale, 0), 1) * ceil * 255)
        elif op == _CELL_DIM:  # this cell's own dimmer
            v = round(level * 255)
        elif op == _DIM:
            v = 255 if per_head_colour else round(level * 255)
            if "dim_range" in c:  # a dimmer on part of its channel's values (a shutter's "Dimmer 0-100%")
                lo, hi = c["dim_range"]
                v = round(lo + (hi - lo) * v / 255)
        elif op == _DIM_F:  # low byte of a 16-bit dimmer
            v = 255 if per_head_colour else round(level * 65535) & 255
        elif op == _PAN:
            v = p16 >> 8
        elif op == _PAN_F:
            v = p16 & 255
        elif op == _TILT:
            v = t16 >> 8
        elif op == _TILT_F:
            v = t16 & 255
        elif op == _CELL_TILT:  # this cell's own motor
            tc = s.tilt if getattr(s, "dmx_tilt", None) is None else s.dmx_tilt
            tc16 = int(min(max(tc, tilt_l[0], 0), tilt_l[1], 1) * 65535)
            v = tc16 >> 8 if a == "tilt" else tc16 & 255
        elif op == _WHEEL:
            if getattr(first, "lcolor", "") in defn.get("laser", {}).get("color_modes", {}):
                v = defn["laser"]["color_modes"][first.lcolor]  # laser multicolour modes
            elif wheel_off and level <= DARK_LEVEL:  # a light whose only dark is its colour macro's (a derby)
                v = (wheel_off[0] + wheel_off[1]) // 2
            else:
                v = (slot["from"] + slot["to"]) // 2
        elif op == _CMY:  # subtractive: filter out what the colour lacks
            mx = max(s.r, s.g, s.b) + s.white
            base_c = (s.r if a == "cyan" else s.g if a == "magenta" else s.b) + s.white
            v = 0 if mx < 1e-6 else round(min(max(1 - base_c / mx, 0), 1) * 255)
        elif op == _IRIS:  # open, closing towards IRIS_TIGHTEST as the show narrows the beam
            shut = min(max(getattr(s, "iris", 0.0), 0.0), 1.0) * IRIS_TIGHTEST
            v = round(c["open"] + (c["closed"] - c["open"]) * shut)
        elif op == _ZOOM:  # the show's zoom between the lens's tightest and widest
            v = round(c["tight"] + (c["wide"] - c["tight"]) * zoom_of(s))
        elif op == _ROLL:  # a bee eye's barrel roll
            v = roll_value(c, turns)
        elif op == _FOG:  # smoke output: the element's level (engine/fog.py), above the value where smoke starts
            on = c.get("on_from", 1)
            v = 0 if s.dimmer <= 0 else on + round(min(s.dimmer, 1.0) * (255 - on))
        elif op == _FAN:  # a hazer's fan: spreads what it makes; resting when it makes nothing
            v = round((0.4 + 0.6 * min(s.dimmer, 1.0)) * 255) if s.dimmer > 0 else c.get("default", 0)
        elif op == _UV:  # its only colour: the level, as a dimmer-only lamp shows it
            lvl = max(dim, s.white) if rgb_level else 1.0
            v = round(min(max(lvl, 0), 1, ceiling) * 255)
        elif op == _RING:
            v = ring_value(defn, fid, first)
        elif op == _LASER:
            v = _laser_value(a, defn["laser"], s)
        elif op == _PARTY_LASER:  # on or off, as the show says (engine/party_lasers.py): never in between
            v = 255 if getattr(s, "laser", 0.0) >= 0.5 else 0
        else:
            v = 0
        buf[addr] = min(max(int(v), 0), 255)  # a bad value in a definition must never stop the show


def test_light(
    buf: bytearray,
    fx: dict,
    level: float = 0.6,
    aim: tuple[float, float] | None = None,
    colors: dict[str, tuple[float, float, float]] | None = None,
) -> None:
    """Light one fixture for the light test (is it patched and connected?): every cell white at `level`, its
    emitters the show keeps dark (UV, amber…) lit too, heads centred (or at `aim`: pan and tilt, 0..1). `colors`
    (element id → rgb) gives cells a colour of their own instead (the calibration's cell order), the dark emitters
    then left dark. Not for lasers and smoke machines."""
    defn = get(fx["fixture"])
    if inert(defn) or defn["kind"] == "smoke":
        raise ValueError(test_refusal(defn))
    if not patched(fx):
        return
    from amadeus.engine.state import State

    pan, tilt = aim or (0.5, 0.5)
    white = (1.0, 1.0, 1.0)
    looks = {e["id"]: (colors or {}).get(e["id"], white) for e in expand(fx)}
    patch(buf, fx, {i: State(dimmer=level, r=c[0], g=c[1], b=c[2], pan=pan, tilt=tilt) for i, c in looks.items()})
    if colors:
        return
    chans = channels(defn, fx["mode"])
    has_dimmer = any(c["attr"] == "dimmer" for c in chans)
    cells_mixed = len(heads(defn, fx["mode"])) > 1 and not any(c["attr"] == "dimmer" and "head" in c for c in chans)
    # as patch scales the RGB (the dimmer sets the level), under the brightness limiter where the emitter carries it
    scale = min(level, limiter.level()) if cells_mixed or not has_dimmer else 1.0
    for off, c in enumerate(chans):
        if c["attr"] in DARK_EMITTERS and 0 <= fx["address"] - 1 + off < 512:
            buf[fx["address"] - 1 + off] = round(scale * 255)


LIGHT_ATTRS = ("dimmer", "red", "green", "blue", "white", "uv", "amber", "lime", "indigo")


def test_raw(buf: bytearray, fx: dict, raw: list[int], light: set[int] = frozenset()) -> None:
    """The DMX mapper's values, as they are, on one fixture's channels; the ones that carry light (the definition's
    and `light`, the channels the mapper gives a light role) kept under the brightness limiter."""
    if not patched(fx):
        return
    chans = channels(get(fx["fixture"]), fx["mode"])
    ceiling = round(limiter.level() * 255)
    for off, v in enumerate(raw[: len(chans)]):
        if 0 <= fx["address"] - 1 + off < 512:
            lit = off in light or chans[off]["attr"] in LIGHT_ATTRS
            buf[fx["address"] - 1 + off] = min(v, ceiling) if lit else v


def test_refusal(defn: dict) -> str:
    """Why the light test leaves this fixture alone ('' if it lights it)."""
    if inert(defn):
        return f"Not tested: {inert(defn)}."
    if defn.get("kind") == "smoke":
        return "Not tested: a smoke machine fires only in the show or the hardware test (amadeus test)."
    return ""


def _laser_value(a: str, laser: dict, s) -> int:
    """DMX for a laser channel from the element state: fx = shape, pan/tilt = offset, size, spin."""
    if a == "laser_mode":  # fail-safe: an "off" look is off whatever the dimmer says (e.g. mid-crossfade)
        return laser["on"] if s.dimmer > 0.05 and getattr(s, "fx", "") not in ("off", "open") else laser["off"]
    if a == "laser_pattern":
        pats = laser["patterns"]
        return pats.get(getattr(s, "fx", "beams"), next(iter(pats.values())))
    if a == "laser_x":
        return round(min(max(s.pan, 0.0), 1.0) * 127)
    if a == "laser_y":
        return round(min(max(s.tilt, 0.0), 1.0) * 127)
    if a in ("laser_size_x", "laser_size_y"):  # big to small
        return round((1.0 - min(max(getattr(s, "size", 0.5), 0.0), 1.0)) * 255)
    if a == "laser_rot_z":
        spin = getattr(s, "spin", 0.0)
        if abs(spin) < 0.02:
            return laser.get("sheet_rot_z", 64) if getattr(s, "fx", "") == "sheet" else 64
        return 192 + round(min(spin, 1.0) * 63) if spin > 0 else 128 + round(min(-spin, 1.0) * 63)
    return 0


def footprint(fx: dict) -> int:
    return len(channels(get(fx["fixture"]), fx["mode"]))


def split(fx: dict) -> list[dict]:
    """A set fixture as the show plays it: one per light when it is made of several (a GigBAR: library/parts.py)."""
    from amadeus.library import parts

    return parts.split(fx, get(fx["fixture"]))


def validate(rig: dict) -> list[str]:
    """Out-of-range addresses: what a set can't be saved with. Overlaps are allowed while you patch (overlaps)."""
    problems = []
    for fx in rig["fixtures"]:
        if not patched(fx):
            continue
        n = footprint(fx)
        if fx["address"] < 1 or fx["address"] + n - 1 > 512:
            problems.append(f"{fx['id']}: channels {fx['address']}–{fx['address'] + n - 1} don't fit in a universe")
    return problems


def overlaps(rig: dict) -> list[str]:
    """Fixtures whose channels overlap: a warning, not a reason to refuse a save (moving fixtures around passes
    through overlaps). Fixtures without a start address overlap nothing."""
    problems, used = [], {}
    for fx in rig["fixtures"]:
        if not patched(fx):
            continue
        whole = fx.get("part_of", fx["id"])  # (the lights of one fixture share its channels: parts.split)
        for ch in range(fx["address"], fx["address"] + footprint(fx)):
            other = used.get((fx["universe"], ch))
            if other and other != whole:
                problems.append(f"{fx['id']} overlaps {other} at universe {fx['universe']} channel {ch}")
                break
            used[(fx["universe"], ch)] = whole
    return problems


# ---------------------------------------------------------------- decoding (simulator)


def decode(defn: dict, mode: str, data: bytes) -> str:
    """Human-readable summary of what a fixture does with these DMX bytes."""
    chans = channels(defn, mode)
    vals = {}
    for c, v in zip(chans, data):
        vals[(c["attr"], c.get("head", 0))] = v
    parts = []
    if ("pan", 0) in vals:
        p = (vals[("pan", 0)] << 8 | vals.get(("pan_fine", 0), 0)) / 65535
        t = (vals[("tilt", 0)] << 8 | vals.get(("tilt_fine", 0), 0)) / 65535
        parts.append(f"pan {p * defn['physical']['pan_deg']:5.1f}° tilt {t * defn['physical']['tilt_deg']:5.1f}°")
    if ("color_wheel", 0) in vals:
        v = vals[("color_wheel", 0)]
        slot = next((s["name"] for s in defn["color_wheel"]["slots"] if s["from"] <= v <= s["to"]), f"raw {v}")
        parts.append(f"wheel {slot:<9}")
    if ("dimmer", 0) in vals:
        parts.append(f"dim {vals[('dimmer', 0)] * 100 // 255:3d}%")
    fx = {a: vals[(a, 0)] for a in ("gobo", "prism", "frost") if (a, 0) in vals}
    if fx:
        parts.append(" ".join(f"{a} {v:3d}" for a, v in fx.items()))
    if ("shutter", 0) in vals:
        parts.append("open" if 32 <= vals[("shutter", 0)] <= 63 else f"shutter {vals[('shutter', 0)]}")
    for h in sorted({h for (_, h) in vals if h}):
        r, g, b = (vals.get((a, h), 0) for a in ("red", "green", "blue"))
        parts.append(f"#{r:02x}{g:02x}{b:02x}")
    return "  ".join(parts)
