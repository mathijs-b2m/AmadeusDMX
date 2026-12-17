"""QLC+ fixture library (https://github.com/mcallegari/qlcplus, Apache-2.0): search and convert.

QLC+ ships ~1,800 fixture definitions (.qxf XML) — more than the Open Fixture Library for many DJ
brands (e.g. beamZ, Ayra, Showtec). The fixture folder is fetched once with a sparse git checkout
(~18 MB, a few seconds) into .cache/qlcplus, only to rebuild fixtures/catalog/ (tools/build_catalog.py) or
for a fixture newer than it. Conversion follows the same safety rules as
the OFL converter: driven channels get an attribute, everything else a quiet default (shutter open,
programs and macros off).
"""

from __future__ import annotations

import functools
import json
import re
import urllib.request
import xml.etree.ElementTree as ET
from functools import cache
from pathlib import Path

from amadeus import paths
from amadeus.dmx import lamps
from amadeus.library import beam_ranges, parts, strobe
from amadeus.library import fixtures as fxlib

QLC_DIR = paths.CACHE / "qlc"
REPO_DIR = paths.CACHE / "qlcplus"
FIXTURES_DIR = REPO_DIR / "resources" / "fixtures"
REPO_URL = "https://github.com/mcallegari/qlcplus.git"
RAW_URL = "https://raw.githubusercontent.com/mcallegari/qlcplus/master/resources/fixtures/{path}"
NS = {"q": "http://www.qlcplus.org/FixtureDefinition"}
CONVERTER_VERSION = 15  # 15: animation wheels and a second gobo wheel scrolling (_animation)

PRESET_ATTR = {
    "IntensityMasterDimmer": "dimmer",
    "IntensityDimmer": "dimmer",
    "IntensityRed": "red",
    "IntensityGreen": "green",
    "IntensityBlue": "blue",
    "IntensityWhite": "white",
    "PositionPan": "pan",
    "PositionPanFine": "pan_fine",
    "PositionTilt": "tilt",
    "PositionTiltFine": "tilt_fine",
    "IntensityDimmerFine": "dimmer_fine",
    "IntensityMasterDimmerFine": "dimmer_fine",
    "IntensityCyan": "cyan",
    "IntensityMagenta": "magenta",
    "IntensityYellow": "yellow",
}
# Colour emitters the show does not drive (yet): kept dark.
QUIET_INTENSITY = {
    "IntensityAmber",
    "IntensityUV",
    "IntensityLime",
    "IntensityIndigo",
    "IntensityRedFine",
    "IntensityGreenFine",
    "IntensityBlueFine",
    "IntensityWhiteFine",
    "IntensityAmberFine",
    "IntensityUVFine",
    "IntensityCyanFine",
    "IntensityMagentaFine",
    "IntensityYellowFine",
}
QUIET_PRESETS = ("ShutterOpen",)


TYPES = {  # QLC+ <Type> → our fixture types (also used to narrow photo recognition)
    "Moving Head": "moving head",
    "Scanner": "scanner",
    "Color Changer": "par",
    "Dimmer": "par",
    "LED Bar (Beams)": "led bar",
    "LED Bar (Pixels)": "led bar",
    "Strobe": "strobe",
    "Laser": "laser",
    "Flower": "effect",
    "Effect": "effect",
    "Smoke": "smoke",
    "Hazer": "smoke",
    "Fan": "other",
    "Other": "other",
}
LOOKS = ("beam", "spot", "wash", "hybrid", "profile")


def _tag(xml: str, tag: str) -> str:
    """The text of the first <tag>…</tag> in a QLC+ definition ('' if absent)."""
    m = re.search(f"<{tag}>(.*?)</{tag}>", xml, re.S)
    return m[1].strip() if m else ""


def ensure_downloaded() -> Path:
    if not FIXTURES_DIR.exists():
        import subprocess

        REPO_DIR.parent.mkdir(parents=True, exist_ok=True)
        print("Fetching the QLC+ fixture library (once, ~18 MB)…", flush=True)
        subprocess.run(
            ["git", "clone", "-q", "--depth", "1", "--filter=blob:none", "--sparse", REPO_URL, str(REPO_DIR)],
            check=True,
        )
        subprocess.run(["git", "-C", str(REPO_DIR), "sparse-checkout", "set", "resources/fixtures"], check=True)
    return FIXTURES_DIR


def _look(model: str, xml: str) -> str:
    """beam / spot / wash / hybrid for moving heads, from the name or else the channels."""
    words = model.lower()
    for look in LOOKS:
        if look in words:
            return "hybrid" if look == "profile" else look
    if '<Group Byte="0">Gobo</Group>' in xml:
        return "spot"
    return "wash" if "Zoom" in xml or "Intensity" in xml else ""


@cache
def index() -> list[dict]:
    """All QLC+ fixtures with brand, model and type (read from the files), cached on disk."""
    path = QLC_DIR / "index.json"
    if path.exists():
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("version") == CONVERTER_VERSION:
            return data["fixtures"]
    base = ensure_downloaded()
    items = []
    for f in sorted(base.glob("*/*.qxf")):
        xml = f.read_text(errors="replace", encoding="utf-8")
        get = functools.partial(_tag, xml)
        ftype = TYPES.get(get("Type"), "other")
        item = {
            "key": f"qlc:{f.parent.name}/{f.name}",
            "manufacturer": get("Manufacturer") or f.parent.name,
            "model": get("Model") or f.stem,
            "type": ftype,
        }
        if ftype == "moving head":
            item["look"] = _look(item["model"], xml)
        items.append(item)
    QLC_DIR.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"version": CONVERTER_VERSION, "fixtures": items}), encoding="utf-8")
    return items


def _load(rel: str) -> ET.Element:
    if Path(rel).is_absolute():  # a file of your own (add_file)
        return ET.parse(rel).getroot()
    local = FIXTURES_DIR / rel
    if not local.exists():
        try:
            ensure_downloaded()
        except Exception:  # noqa: BLE001 - no git: fetch just this file
            local = QLC_DIR / "files" / rel
            if not local.exists():
                local.parent.mkdir(parents=True, exist_ok=True)
                local.write_bytes(
                    urllib.request.urlopen(RAW_URL.format(path=urllib.request.quote(rel)), timeout=30).read()
                )
    return ET.parse(local).getroot()


def _text(el, tag):
    x = el.find(f"q:{tag}", NS)
    return x.text.strip() if x is not None and x.text else ""


def _hex_rgb(h: str) -> list[float]:
    h = h.lstrip("#")
    return [round(int(h[i : i + 2], 16) / 255, 3) for i in (0, 2, 4)] if len(h) >= 6 else [1.0, 1.0, 1.0]


def _caps(ch) -> list[dict]:
    out = []
    for c in ch.findall("q:Capability", NS):
        out.append(
            {
                "min": int(c.get("Min", 0)),
                "max": int(c.get("Max", 255)),
                "preset": c.get("Preset", ""),
                "res": c.get("Res1") or c.get("Res") or "",
                "res2": c.get("Res2") or "",
                "name": (c.text or "").strip(),
            }
        )
    return out


def _ranges(caps: list[dict]) -> list[tuple[int, int, str]]:
    return [(c["min"], c["max"], c["name"]) for c in caps]


# a range that only opens: "Open", "Shutter open", "Max aperture", not "Opening pulse", "Open -> Closed" or
# "Random open pulse"
OPEN_ONLY = re.compile(r"\bopen\b|^\s*max\w*\.?\s+(?:aperture|diameter)\s*$", re.I)  # (an iris's widest)
NOT_OPEN = re.compile(r"clos|puls|strob|random|shake|rotat|scroll|->|→", re.I)
MISTAGGED = re.compile(r"puls|random|sync|(strob|flash).*(slow|fast)|(slow|fast).*(strob|flash)", re.I)
# an iris closing over a range: open at its first value ("Open -> Closed", "Max. to min. diameter")
IRIS_SWEEP = re.compile(
    r"^\s*(?:open\w*|max\w*\.?(?:\s+(?:diameter|aperture))?)\s*(?:->|→|-|–|>|\bto\b)\s*(?:clos|min)", re.I
)
# a range running from open to closed (an iris): open at its first value
OPEN_TO_CLOSED = re.compile(r"^\s*open\w*\s*(?:->|→|-|–|\bto\b)\s*clos", re.I)


def _quiet_default(caps: list[dict], default: int) -> int:
    for c in caps:
        quiet = c["preset"] in QUIET_PRESETS and not MISTAGGED.search(c["name"])  # (a strobe the library calls open)
        if quiet or OPEN_ONLY.search(c["name"]) and not NOT_OPEN.search(c["name"]):
            return (c["min"] + c["max"]) // 2 if c["preset"] == "ShutterOpen" else c["min"]
    for c in caps:
        if OPEN_TO_CLOSED.search(c["name"]):
            return c["min"]
    for c in caps:
        n = c["name"].lower()
        if "no function" in n or n in ("none", "off", "nothing"):
            return c["min"]
    return default


MOTION = re.compile(r"pan|tilt|move|movement|motor|position|\bp/?t\b|vector", re.I)
TRACKING = re.compile(
    r"\s*(?:max\w*\s+speed\s*)?\(?(?:tracking(?:\s+mode)?|(?:effects?\s+|movement\s+)?in\s+real\s+time)\)?\s*", re.I
)
STOPPED = re.compile(r"\bstop\w*|no\s+rotation|no\s+function", re.I)


def _speed_default(name: str, caps: list[dict], default: int) -> int:
    """A speed channel the show doesn't play. One that turns something (a gobo, a barrel, an effect) stops it: a
    turning held channel would spin all night. Else at full speed: plain tracking (the motors follow the DMX as fast
    as they go, the engine times the moves itself) when it has it, else the fast end of its fast/slow range
    ("Fast -> slow", "fast to slow", "slow - fast", …)."""
    turning = re.compile(r"rotat|spin|revers|clockwise|effect", re.I)
    turns = not MOTION.search(name) and (turning.search(name) or any(turning.search(c["name"]) for c in caps))
    stop = next((c for c in caps if STOPPED.fullmatch(c["name"].strip()) or STOPPED.search(c["name"])), None)
    if turns and stop:
        return stop["min"]
    index = next((c for c in caps if re.search(r"index|position|\d\s*-\s*360|°", c["name"], re.I)), None)
    if turns and index:  # no stop, but a still angle
        return index["min"]
    track = next((c for c in caps if TRACKING.fullmatch(c["name"])), None)
    if track:
        return track["min"]
    fast = next((c for c in caps if "fast" in c["name"].lower()), None)
    if fast is None:
        return default
    return fast["min"] if strobe.FAST_FIRST.search(fast["name"]) else fast["max"]


def _open_gobo(c: dict) -> bool:
    """The wheel's open hole (QLC+ draws it as Others/open.svg; some files call it White)."""
    n = c["name"].lower()
    return n.startswith("open") or n in ("white", "no gobo") or c["res"].endswith("Others/open.svg")


def _gobo_image(c: dict) -> str:
    """The gobo's picture in the gobo catalogue (library/gobos.py), "" if the library draws none."""
    return "qlc/" + c["res"].rsplit(".", 1)[0] if c["res"] and "/" in c["res"] else ""


CCW_WORDS = re.compile(r"\bccw\b|counter[\s-]*clockwise|anti[\s-]*clockwise|backward|reverse", re.I)
CW_WORDS = re.compile(r"\bcw\b|clockwise|forward", re.I)
SPEED_WORDS = re.compile(r"slow|fast", re.I)
TURN_WORDS = re.compile(r"rotat|turn|spin", re.I)  # a turn that names no way round: the forward one


def _rotation(caps: list[dict]) -> dict:
    """A rotation's DMX ranges, always [slow, fast]: {range: clockwise, reverse: counter-clockwise}. From the
    library's presets, else from the ranges' names ("CW, slow -> fast", "CCW, fast -> slow")."""
    cw = next((c for c in caps if c["preset"].startswith("RotationClockwise")), None)
    ccw = next((c for c in caps if c["preset"].startswith("RotationCounterClockwise")), None)
    spin = {}
    for key, c in (("range", cw), ("reverse", ccw)):
        if c:
            spin[key] = [c["max"], c["min"]] if "FastToSlow" in c["preset"] else [c["min"], c["max"]]
    if spin:
        return spin
    for c in caps:
        n = c["name"]
        if not SPEED_WORDS.search(n) or c["max"] - c["min"] < 8:
            continue
        key = "reverse" if CCW_WORDS.search(n) else "range" if CW_WORDS.search(n) or TURN_WORDS.search(n) else None
        if key and key not in spin:
            spin[key] = [c["max"], c["min"]] if strobe.FAST_FIRST.search(n) else [c["min"], c["max"]]
    return spin


# an animation wheel (a disc that turns in front of the gobo: flames, water, clouds), from its channels' names
ANIMATION = re.compile(r"animation", re.I)  # ("effect wheel" is a prism, a frost or macros as often)
NOT_ANIMATION = re.compile(r"macro|fine|lsb|library|pattern|laser|mode|time|control|function\s*select", re.I)
ANIM_OUT = re.compile(r"\bout\b|open|clos|^no\b|none|disengage|stop|\boff\b", re.I)  # the wheel out of the beam
ANIM_TURNING = re.compile(r"cont|rotat", re.I)  # in, and turning ("Cont. Rot Horiz", "continuous rotation")
ANIM_ANGLE = re.compile(r"index|angle", re.I)  # only where it stands: held

# words a library leaves to the manual ("See manual"), from that manual: {file: {channel: (its name, [(min, max,
# words)])}}. Only words: the channels are then read like any other library's.
MANUAL_WORDS = {
    "Martin/Martin-MAC-700-Profile.qxf": {  # user manual rev. G, DMX protocol (16-bit basic channels 12 and 13)
        "Gobo animation wheel control 1": (
            "Animation wheel insertion",
            [
                (0, 9, "Open"),
                (10, 19, "Horizontal indexed position"),
                (20, 29, "Vertical indexed position"),
                (30, 39, "Horizontal position, continuous rotation"),
                (40, 49, "Vertical position, continuous rotation"),
                (50, 139, "Indexed angled position, horizontal to vertical"),
                (140, 229, "Angled position, vertical to horizontal, continuous rotation"),
                (230, 255, "Open"),
            ],
        ),
        "Gobo animation wheel control 2": (
            "Animation wheel rotation",
            [
                (0, 2, "No rotation"),
                (3, 127, "CCW, slow -> fast"),
                (128, 252, "CW, fast -> slow"),
                (253, 255, "No rotation"),
            ],
        ),
    },
}


def _animation(name: str, caps: list[dict], default: int) -> dict | None:
    """An animation wheel's channel: its rotation ("anim_rot", the speeds each way) or its insertion ("anim", the
    values that bring it into the beam, turning ones first). Where one channel does both, the turning brings it in.
    Its rest value: the wheel out, or stopped. None: not one the show can play (an index angle on its own)."""
    out = next((c for c in caps if ANIM_OUT.search(c["name"])), None)
    rest = out["min"] if out else default
    if rot := _rotation(caps):
        return {"attr": "anim_rot", "default": rest, "_rot": rot}
    if ANIM_ANGLE.search(name):
        return None
    inn = [c for c in caps if not ANIM_OUT.search(c["name"])]
    pick = ([c for c in inn if ANIM_TURNING.search(c["name"])] or inn)[:3]
    return {"attr": "anim", "default": rest, "_in": [(c["min"] + c["max"]) // 2 for c in pick]} if pick else None


def _roll(caps: list[dict]) -> dict | None:
    """A bee eye's barrel roll (its front turning): a still position (its first value) and the speeds each way,
    [slow, fast], from the presets or the names ("Clockwise Barrel Roll", "Anti-clockwise …"). None: no turning."""
    out = {"attr": "lens_roll", "default": caps[0]["min"] if caps else 0}
    for c in caps:
        n, pre = c["name"].lower(), c["preset"]
        ccw = pre.startswith("RotationCounterClockwise") or re.search(r"anti|counter", n)
        if not (pre.startswith("Rotation") and "Stop" not in pre) and "clockwise" not in n:
            continue
        fast_first = "FastToSlow" in pre or "fast to slow" in n
        out.setdefault("ccw" if ccw else "cw", [c["max"], c["min"]] if fast_first else [c["min"], c["max"]])
    return out if "cw" in out or "ccw" in out else None


def _strobe_ranges(ch) -> list[tuple]:
    """A channel's value ranges for strobe.pick, in its words: the preset says as much as the name, and on a
    channel called Strobe a plain "Slow - fast" is its speed."""
    name = ch.get("Name", "")
    caps = _caps(ch)
    if not caps and "strobe" in name.lower():  # (a QLC+ channel preset: all of it)
        return [(1, 255, f"{name} {ch.get('Preset', '')}")]
    out = []
    for c in caps:
        if c["preset"].startswith(("Pulse", "Ramp", "Shutter")):
            continue  # (a ramp in a strobe's words; open and closed, even when a file names a strobe that)
        preset = c["preset"].replace("Random", "")  # (often a file's plain strobe: its name says if it is random)
        words = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", preset).replace("Freq Range", "").replace("Frequency", "")
        hz = (c["res"], c["res2"]) if "Freq" in c["preset"] else (None, None)
        speed = re.search(r"slow|fast|hz", c["name"], re.I) and re.search(r"strobe|\brate\b", name, re.I)
        out.append((c["min"], c["max"], f"{words} {c['name']} {'strobe' if speed else ''}", *hz))
    return out


def _classify(ch, words: tuple | None = None) -> dict:
    """A channel's part in the show. `words`: its name and ranges from the manual (MANUAL_WORDS)."""
    name = words[0] if words else ch.get("Name", "")
    preset = ch.get("Preset", "")
    if preset in PRESET_ATTR:
        return {"attr": PRESET_ATTR[preset]}
    group = (ch.find("q:Group", NS).text or "").strip() if ch.find("q:Group", NS) is not None else ""
    caps = _caps(ch)
    if words:
        caps = [{"min": a, "max": b, "preset": "", "res": "", "res2": "", "name": w} for a, b, w in words[1]]
    default = int(ch.get("Default", 0))
    if ANIMATION.search(name) and not NOT_ANIMATION.search(name) and (anim := _animation(name, caps, default)):
        return anim
    if preset in ("BeamZoomBigSmall", "BeamZoomSmallBig"):
        big_first = preset == "BeamZoomBigSmall"  # DMX 0 = widest
        return {"attr": "zoom", "tight": 255 if big_first else 0, "wide": 0 if big_first else 255}
    if preset == "BeamZoomFine":
        return {"attr": "zoom_fine", "default": 0}
    if preset in QUIET_INTENSITY:
        words = re.sub(r"(?<=[a-z])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", "_", preset.removeprefix("Intensity"))
        return {"attr": words.lower(), "default": 0}  # IntensityUV → uv, IntensityRedFine → red_fine
    if group == "Intensity" or preset.startswith("Intensity"):
        colour = ch.find("q:Colour", NS)
        c = (colour.text or "").strip().lower() if colour is not None else ""
        if c in ("red", "green", "blue", "white", "cyan", "magenta", "yellow"):
            return {"attr": c}
        if c:
            return {"attr": c, "default": 0}
        if "dimmer" in name.lower() or "intensity" in name.lower():
            return {"attr": "dimmer_fine" if "fine" in name.lower() else "dimmer"}
        # an "Intensity" group channel that is not a dimmer (e.g. an effect setting): quiet
        return {
            "attr": re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "channel",
            "default": _quiet_default(caps, default),
        }
    if group == "Pan":
        return {"attr": "pan_fine" if ch.find("q:Group", NS).get("Byte") == "1" else "pan"}
    if group == "Tilt":
        return {"attr": "tilt_fine" if ch.find("q:Group", NS).get("Byte") == "1" else "tilt"}
    if group == "Colour" and any(c["preset"] == "ColorMacro" for c in caps):
        open_c = next((c for c in caps if c["name"].lower().startswith("open") or c["name"].lower() == "white"), None)
        slots = [
            {
                "name": "open",
                "from": open_c["min"] if open_c else 0,
                "to": open_c["max"] if open_c else 0,
                "rgb": [1.0, 1.0, 1.0],
            }
        ]
        for c in caps:
            if c["preset"] == "ColorMacro" and c is not open_c and c["res"].startswith("#"):
                slots.append({"name": c["name"].lower(), "from": c["min"], "to": c["max"], "rgb": _hex_rgb(c["res"])})
        return {"attr": "color_wheel", "_slots": slots}
    if group == "Gobo":
        gobos = [c for c in caps if c["preset"] == "GoboMacro" and not _open_gobo(c)]
        open_c = next((c for c in caps if _open_gobo(c)), None)
        rot = [c for c in caps if "Rotation" in c["preset"]]
        if (
            not gobos
            and not rot
            and re.search(r"rotat|index", name, re.I)
            and not re.search(r"gobo\s*\d", name, re.I)
            and len(beam_ranges.gobo_words(_ranges(caps)).get("gobo", {}).get("gobo", [])) <= 1  # (no gobos named)
        ):
            rot = [c for c in caps if CW_WORDS.search(c["name"]) and SPEED_WORDS.search(c["name"])]  # by its words
        if not gobos and rot:  # turns the gobo in its slot (a rotating gobo wheel)
            stop = next((c for c in caps if c["preset"] in ("RotationStop", "RotationIndexed")), None) or next(
                (c for c in caps if STOPPED.search(c["name"])), None
            )
            return {
                "attr": "gobo_rotation",
                "default": stop["min"] if stop else _quiet_default(caps, default),
                "_rot": _rotation(caps),
            }
        words = beam_ranges.gobo_words(_ranges(caps)) if not gobos else {}
        if not gobos and words.get("gobo"):  # gobos named without the preset ("Gobo 1"): read from the names
            return {
                "attr": "gobo",
                "default": open_c["min"] if open_c else 0,
                "_gobos": words["gobo"]["gobo"],
                "_gobo_names": [],
                "_gobo_images": [],
                "_shake": words.get("gobo_shake", {}).get("gobo", []),
                "_shake_images": [],
                "_spin": [words["gobo_spin"]["gobo"]["range"]] if "gobo_spin" in words else [],
                "_rotating": "rot" in name.lower(),
                "_words": True,
            }
        if not gobos:  # a wheel the library names no gobos for: left open
            return {"attr": "gobo_wheel", "default": open_c["min"] if open_c else _quiet_default(caps, default)}
        spin = [c for c in caps if "Rotation" in c["preset"] and "Stop" not in c["preset"]]
        shakes = [c for c in caps if c["preset"] == "GoboShakeMacro"]
        return {
            "attr": "gobo",
            "default": open_c["min"] if open_c else 0,
            "_gobos": [(c["min"] + c["max"]) // 2 for c in gobos],
            "_gobo_names": [c["name"] for c in gobos],
            "_gobo_images": [_gobo_image(c) for c in gobos],
            "_shake": [(c["min"] + c["max"]) // 2 for c in shakes],
            "_shake_images": [_gobo_image(c) for c in shakes],
            "_spin": [[c["min"], c["max"]] for c in spin[:1]],
            "_rotating": "rot" in name.lower(),
            "_scroll": _rotation([c for c in caps if c["preset"] != "GoboMacro"]),  # (a second wheel scrolling)
        }
    if group == "Prism":
        on = next((c for c in caps if c["preset"] == "PrismEffectOn"), None)
        off = next((c for c in caps if c["preset"] == "PrismEffectOff"), None)
        spin = _rotation(caps)
        words = beam_ranges.prism_words(_ranges(caps)) if on is None else {}  # no preset: the ranges' names
        return {
            "attr": "prism",
            "default": (off["min"] + off["max"]) // 2 if off else _quiet_default(caps, default),
            "_on": (on["min"] + on["max"]) // 2 if on else words.get("prism", {}).get("prism"),
            "_spin": spin or words.get("prism_spin", {}).get("prism") or {},
            "_words": on is None,
        }
    if group == "Speed":  # pan/tilt speed: run the motors at full speed, the engine times the moves itself
        v = _speed_default(name, caps, default)
        return {"attr": re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "speed", "default": v}
    if (
        group in ("Beam", "Effect")
        and "frost" in name.lower()
        and not re.search(r"time|fine|speed|priority|mode|audio|focus|zoom|correct|macro|uv|lsb|bit", name, re.I)
    ):  # a frost of its own, not a timing or fine channel or one it shares with something else
        inn = [c for c in caps if "in" in c["name"].lower().split()]
        words = beam_ranges.frost_words(_ranges(caps)) if not inn else {}  # no "in": the ranges' names
        return {
            "attr": "frost",
            "default": _quiet_default(caps, default),
            "_on": (inn[-1]["min"] + inn[-1]["max"]) // 2 if inn else words.get("frost", {}).get("frost"),
            "_words": not inn,
        }
    if group == "Shutter":
        return {"attr": "shutter", "default": _quiet_default(caps, default)}
    if re.search(r"\biris\b", name, re.I) and not re.search(r"fine|lsb|macro|speed|time|function", name, re.I):
        sweep = next((c for c in caps if IRIS_SWEEP.search(c["name"])), None)
        if sweep and sweep["max"] - sweep["min"] >= 16:  # open at its first value, closing towards its last
            return {"attr": "iris", "open": sweep["min"], "closed": sweep["max"]}
    if group in ("Beam", "Effect") and re.search(r"barrel|roll|^rotat", name, re.I) and (roll := _roll(caps)):
        return roll
    attr = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "channel"
    return {"attr": attr, "default": _quiet_default(caps, default)}


def _gobo_wheels(specs: list[dict]) -> dict | None:
    """The gobo wheel the show drives, of a mode's channels: the rotating one when the gobos can be turned (a
    gobo rotation channel), else the first. The others stay open."""
    wheels = [s for s in specs if s["attr"] == "gobo" and s.get("_gobos")]
    wheels = [s for s in wheels if not s.get("_words")] or wheels  # a wheel the library presets wins over names
    if any(s["attr"] == "gobo_rotation" and s.get("_rot") for s in specs):
        return next((w for w in wheels if w["_rotating"]), wheels[0] if wheels else None)
    return wheels[0] if wheels else None


TURNING_GOBO = re.compile(r"continuous|rotat|rotating|turning|spin", re.I)


def _split_turning(spec: dict) -> tuple[list[int], list[int]]:
    """A wheel's gobos as (still, set to turn): a wheel that lists each gobo twice, once indexed and once set to turn
    ("Gobo 1 - Indexed", "Gobo 1 - Continuous Rotation"), plays the first as a still gobo and the second rotating.
    Any other: all still, none set apart."""
    names = spec.get("_gobo_names") or []
    if len(names) != len(spec["_gobos"]):
        return list(range(len(spec["_gobos"]))), []
    turning = [k for k, n in enumerate(names) if TURNING_GOBO.search(n)]
    still = [k for k in range(len(names)) if k not in turning]
    if not turning or len(turning) != len(still):
        return list(range(len(names))), []
    return still, turning


def _rot_fx(rot: dict) -> dict:
    """A gobo rotation as a beam effect: clockwise, or the other way round if that is all there is."""
    return rot if "range" in rot else {"range": rot["reverse"]}


def convert(rel: str) -> dict:
    root = _load(rel)
    channels = {ch.get("Name"): ch for ch in root.findall("q:Channel", NS)}
    ftype = _text(root, "Type")
    kind = {"Moving Head": "moving_head", "Scanner": "moving_head", "Laser": "laser", "Smoke": "smoke"}.get(
        "Smoke" if ftype == "Hazer" else ftype, "par"
    )
    dark = kind in ("laser", "smoke")  # never driven: every channel off (fixtures.inert)
    unsafe: list[str] = []
    out = {
        "manufacturer": _text(root, "Manufacturer"),
        "model": _text(root, "Model"),
        "kind": kind,
        "source": f"QLC+ fixture library ({rel}), converted automatically: check it once with `amadeus test`",
        "qlc": {"key": rel, "type": ftype, "converter": CONVERTER_VERSION},
        "physical": {"pan_deg": 540, "tilt_deg": 270, "beam_deg": 25},
        "modes": {},
    }
    wheel_slots, beam_fx, gobo_names, images = None, {"open": {}}, None, {}
    for mode in root.findall("q:Mode", NS):
        phys = mode.find("q:Physical", NS)
        phys = phys if phys is not None else root.find("q:Physical", NS)
        if phys is not None and phys.find("q:Focus", NS) is not None:
            f = phys.find("q:Focus", NS)
            out["physical"]["pan_deg"] = int(f.get("PanMax", 540)) or 540
            out["physical"]["tilt_deg"] = int(f.get("TiltMax", 270)) or 270
        if phys is not None and phys.find("q:Dimensions", NS) is not None:
            dm = phys.find("q:Dimensions", NS)
            size = [int(float(dm.get(k, 0))) for k in ("Width", "Height", "Depth")]
            if all(size):
                out["physical"]["size_mm"] = size
        if phys is not None and phys.find("q:Lens", NS) is not None:
            lens = phys.find("q:Lens", NS)
            lo, hi = float(lens.get("DegreesMin", 25) or 25), float(lens.get("DegreesMax", 0) or 0)
            out["physical"]["beam_deg"] = lo
            if hi > lo:
                out["physical"]["beam_deg_max"] = hi  # zoom range
        if phys is not None:
            bulb, tech = phys.find("q:Bulb", NS), phys.find("q:Technical", NS)
            lumens = int(float(bulb.get("Lumens", 0) or 0)) if bulb is not None else 0
            watts = int(float(tech.get("PowerConsumption", 0) or 0)) if tech is not None else 0
            if watts:
                out["physical"]["watts"] = watts
            if lumens >= 100:  # some library files have nonsense like "2"
                out["physical"]["lumens"] = lumens
            elif watts and ftype != "Laser":  # estimate: LED fixtures make roughly 20 lm per watt
                out["physical"]["lumens"] = watts * 20
                out["physical"]["_lumens_note"] = "estimated from the power (20 lm/W)"
        order = {int(c.get("Number")): c.text.strip() for c in mode.findall("q:Channel", NS)}
        heads = [[int(x.text) for x in h.findall("q:Channel", NS)] for h in mode.findall("q:Head", NS)]
        head_of = {n: i + 1 for i, h in enumerate(heads) for n in h} if len(heads) > 1 else {}
        specs = []
        for n in range(len(order)):
            ch = channels.get(order.get(n))
            words = MANUAL_WORDS.get(rel, {}).get(ch.get("Name", "")) if ch is not None else None
            spec = _classify(ch, words) if ch is not None else {"attr": "unused", "default": 0}
            if ch is not None:
                strobe.mark(spec, _strobe_ranges(ch))
                strike = lamps.lamp_on_value(_ranges(_caps(ch))) if not dark else None
                if strike is not None and "default" in spec:  # a discharge lamp: struck as the show starts
                    spec["lamp_on"] = strike
            if dark and ch is not None:
                caps = [(c["min"], c["name"]) for c in _caps(ch)]
                spec = {"attr": spec["attr"]}  # held at its off value
                spec["default"], safe = fxlib.off_value(ch.get("Name", ""), caps)
                if not safe:
                    unsafe.append(ch.get("Name", ""))
                if kind == "smoke":  # the output and the fan are played (engine/fog.py)
                    have = any(c["attr"] == "fog" for c in specs)
                    full = [(c["min"], c["max"], c["name"]) for c in _caps(ch)]
                    spec = fxlib.smoke_channel(ch.get("Name", ""), full, have) or spec
            specs.append(spec)
        wheel = _gobo_wheels(specs)
        chans = []
        for n, spec in enumerate(specs):
            if spec.get("_slots"):
                wheel_slots = wheel_slots or spec["_slots"]
            if spec is wheel:
                still, turning = _split_turning(spec)
                beam_fx["gobo"] = {"gobo": [spec["_gobos"][k] for k in still]}
                gobo_names = gobo_names or [spec["_gobo_names"][k] for k in still if k < len(spec["_gobo_names"])]
                images.setdefault("gobo", [spec["_gobo_images"][k] for k in still if k < len(spec["_gobo_images"])])
                if spec.get("_shake"):
                    beam_fx["gobo_shake"] = {"gobo": spec["_shake"]}
                    images.setdefault("gobo_shake", spec["_shake_images"])
                if spec.get("_spin"):
                    beam_fx["gobo_spin"] = {"gobo": {"range": spec["_spin"][0]}}
                rot = next((r for r in specs if r["attr"] == "gobo_rotation" and r.get("_rot")), None)
                if rot and (spec["_rotating"] or turning or sum(1 for r in specs if r["attr"] == "gobo") == 1):
                    pick = turning or still  # (a gobo the wheel sets to turn, when it says so)
                    beam_fx["gobo_rotate"] = {
                        "gobo": [spec["_gobos"][k] for k in pick],
                        "gobo_rotation": _rot_fx(rot["_rot"]),
                    }
                    images.setdefault(
                        "gobo_rotate", [spec["_gobo_images"][k] for k in pick if k < len(spec["_gobo_images"])]
                    )
            elif (
                spec["attr"] == "gobo" and wheel and not spec.get("_words") and all(c["attr"] != "gobo2" for c in chans)
            ):
                # a second wheel of named gobos: a texture the show lays over the first wheel's gobo (State.layer)
                firsts = list(dict.fromkeys(spec["_gobo_names"]))
                values = [spec["_gobos"][spec["_gobo_names"].index(n)] for n in firsts]
                if len(values) >= 2:
                    beam_fx["gobo2"] = {"gobo2": values}
                    pics = [spec["_gobo_images"][spec["_gobo_names"].index(n)] for n in firsts]
                    if len(spec["_gobo_images"]) == len(spec["_gobo_names"]) and any(pics):
                        images.setdefault("gobo2", pics)
                    if spec.get("_scroll"):  # the whole wheel turning: its gobos slide through the beam
                        beam_fx["gobo2_scroll"] = {"gobo2": spec["_scroll"]}
                    spec = {"attr": "gobo2", "default": spec["default"]}
                else:
                    spec = {"attr": "gobo_wheel", "default": spec["default"]}
            elif spec["attr"] == "gobo":  # another wheel: left open
                spec = {"attr": "gobo_wheel", "default": spec["default"]}
            if spec["attr"] in ("anim", "anim_rot"):
                if any(c["attr"] == spec["attr"] for c in chans):  # a second animation wheel: left out
                    spec = {"attr": "animation_wheel", "default": spec["default"]}
                else:  # turning in front of the gobo (State.layer "animation")
                    entry = beam_fx.setdefault("animation", {})
                    entry[spec["attr"]] = spec["_in"] if spec["attr"] == "anim" else spec["_rot"]
            if spec["attr"] == "prism" and spec.get("_on") is not None and not (spec["_words"] and "prism" in beam_fx):
                beam_fx["prism"] = {"prism": spec["_on"]}
                if spec.get("_spin"):
                    beam_fx["prism_spin"] = {
                        "prism": spec["_spin"] if "range" in spec["_spin"] else {"range": spec["_spin"]["reverse"]}
                    }
            if spec["attr"] == "frost" and spec.get("_on") is not None and not (spec["_words"] and "frost" in beam_fx):
                beam_fx["frost"] = {"frost": spec["_on"]}
            spec = {k: v for k, v in spec.items() if not k.startswith("_")}
            if n in head_of and spec["attr"] in ("red", "green", "blue", "white", "dimmer", *fxlib.DARK_EMITTERS):
                spec["head"] = head_of[n]
            chans.append(spec)
        mode_name = re.sub(r"\s*channels?\b", "ch", mode.get("Name", f"{len(chans)}ch"), flags=re.I).replace(" ", "")
        out["modes"][mode_name] = chans
        names = [order.get(n, "") for n in range(len(order))]
        found = parts.detect(names, chans, [_caps(channels[nm]) if nm in channels else [] for nm in names])
        if found and not dark:  # a GigBAR, a party bar: several lights on one address (library/parts.py)
            out.setdefault("parts", {})[mode_name] = found
    if wheel_slots:
        out["color_wheel"] = {"verified": True, "_note": "Slot colours from the QLC+ library.", "slots": wheel_slots}
    if len(beam_fx) > 1:
        out["beam_fx"] = beam_fx
    if gobo_names:
        out["gobo_names"] = gobo_names
    if any(any(v) for v in images.values()):
        out["gobo_images"] = images
    if dark:
        for k in ("beam_fx", "color_wheel", "gobo_names", "gobo_images"):
            out.pop(k, None)
        if kind == "smoke" and any(c["attr"] == "fog" for m in out["modes"].values() for c in m):
            fxlib.mark_smoke(out, haze=ftype == "Hazer" or "haz" in out["model"].lower())
        else:
            fxlib.mark_inert(out, unsafe)
        return out
    _refine(out, ftype)
    if out["kind"] in ("moving_head", "moving_bar"):
        out["motion"] = {
            "estimated": True,
            "pan_speed_dps": 200,
            "tilt_speed_dps": 160,
            "accel_dps2": 800,
            "_note": "Estimated; measure with `amadeus motion`.",
        }
    return out


def _refine(out: dict, ftype: str):
    """What kind of fixture this really is, from its channels (QLC+ types are loose: a DTS Katana is an
    "LED Bar (Beams)", a MAC Aura's beam and backlight are two "heads"), and lens and colour fix-ups."""
    attrs = {c["attr"] for m in out["modes"].values() for c in m}
    multi = any(len({c.get("head") for c in m if c.get("head")}) > 1 for m in out["modes"].values())
    phys = out["physical"]
    if "pan" in attrs and "tilt" in attrs:
        out["kind"] = "moving_head"
        for m in out["modes"].values():  # one beam: cells of a moving head (beam + aura) light together
            for c in m:  # (a bee eye's lenses keep their number: the show lights them in patterns)
                if (h := c.pop("head", None)) and fxlib.BEE_EYE.search(out["model"]):
                    c["pixel"] = h - 1
    elif "tilt" in attrs:
        out["kind"] = "moving_bar"  # cells on one tilting bar (DTS Katana, COLORband PiX-M)
        phys["pan_deg"] = 0
    elif ftype == "Strobe":
        out["kind"] = "strobe"
    elif multi:
        out["kind"] = "par_bar"
    if out["kind"] not in ("moving_head", "moving_bar"):
        phys.pop("pan_deg", None)
        phys.pop("tilt_deg", None)
    # lenses: QLC+ often says 0° (a beam light's "0–3.8°", or no lens data for a strobe)
    lo, hi = float(phys.get("beam_deg", 0) or 0), float(phys.get("beam_deg_max", 0) or 0)
    if lo < 1.0:
        phys["beam_deg"] = 110.0 if out["kind"] == "strobe" else max(1.5, hi * 0.5) if hi else 25.0
        if hi and hi <= phys["beam_deg"]:
            phys.pop("beam_deg_max", None)
    # RGB(W) fixtures: the "colour wheel" channel is a macro that would override the mix: keep it off
    if {"red", "green", "blue"} <= attrs:
        for m in out["modes"].values():
            for c in m:
                if c["attr"] == "color_wheel":
                    c["attr"], c["default"] = "color_macro", 0
        out.pop("color_wheel", None)


def details(rel: str) -> dict:
    """Modes with channel counts (needs the definition file)."""
    d = convert(rel)
    return {
        "manufacturer": d["manufacturer"],
        "model": d["model"],
        "kind": d["kind"],
        "modes": {m: len(c) for m, c in d["modes"].items()},
    }


def add_file(path: str | Path) -> str:
    """A .qxf you have (from the maker, the QLC+ fixture editor, or exported from the Open Fixture Library) into
    your fixtures; returns its library key (a model the library has already gets a key of its own: "-2")."""
    path = Path(path).expanduser().resolve()
    d = convert(str(path))
    d["source"] = f"QLC+ fixture file {path.name}, converted: check it once with `amadeus test`"
    d["qlc"]["key"] = path.name
    from amadeus.library import generic

    brand = re.sub(r"[^a-z0-9]+", "", d["manufacturer"].lower()) or "other"
    key = generic._free_key(brand, re.sub(r"[^a-z0-9]+", "-", d["model"].lower()).strip("-") or "fixture")
    fxlib.save(key, d)
    return key


def add_to_library(qlc_key: str) -> str:
    from amadeus.library import shadow

    rel = qlc_key.removeprefix("qlc:")
    d = shadow.get(f"qlc:{rel}") or convert(rel)
    brand = re.sub(r"[^a-z0-9]+", "", d["manufacturer"].lower()) or "other"
    model = re.sub(r"[^a-z0-9]+", "-", d["model"].lower()).strip("-")
    key = f"{brand}/{model}"
    if key not in fxlib.library():
        fxlib.save(key, d)
    return key
