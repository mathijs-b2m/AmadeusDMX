"""Fixtures made of several lights: a GigBAR, a party bar, an "FX bar", a "4-in-1" with pars, derbies, a laser, a strobe
and sometimes two small moving heads on one bar, on one DMX address.

The show plays each light as what it is: the pars as pars, the derbies as effect lights, the strobe as a strobe, the
moving heads as moving heads; a laser stays dark (as every converted laser does: fixtures.inert). Nothing is
programmed per model. The libraries name the channels after the light they belong to ("Par 1 Red", "Derby 2 Color",
"Laser Strobe", "Mover 1 Pan", "Right Par: Blue"), so the converters read the parts from the names (`detect`) and
keep them in the definition: `parts` = {mode: [part, …]}, each part

    {"name": "Par 1", "kind": "par" | "effect" | "strobe" | "laser" | "moving_head",
     "channels": [offset, …], "at": -0.5..0.5 (its place along the bar, from the middle),
     "hold": [[offset, value], …], "dim": [[offset, lo, hi], …], "wheel": {"slots": […], "off": [from, to]}}

Every channel of the mode belongs to exactly one part. A mode only gets parts when it holds two or more kinds of
light; a bar of like cells ("Red 1", "Red 2") stays one fixture with cells, as before.

When a show loads (rig/loader.py), such a fixture becomes one fixture per part (`split`), all on the fixture's address:
each writes only its own channels (`OTHER` marks the rest), so the engine plays them like any other fixture. The
apps draw the parts from the same `parts` (RigModel.swift, RigModel.cs).
"""

from __future__ import annotations

import copy
import re

# The lights a channel's name can say it belongs to, the first that matches. "Strobe" names a function too ("Par 1
# Strobe", "Laser Strobe"): it names the part only when nothing else does.
NOUNS = (
    ("mover", re.compile(r"\bmov(?:er|ing\s*heads?)s?\b|\bscanners?\b", re.I)),
    ("laser", re.compile(r"\blasers?\b", re.I)),
    ("derby", re.compile(r"\bderby\b|\bderbies\b|\bmoon\s*flowers?\b|\bflowers?\b", re.I)),
    ("wash", re.compile(r"\bwash(?:es)?\b", re.I)),
    ("spot", re.compile(r"\bspots?\b", re.I)),
    ("par", re.compile(r"\bpars?\b", re.I)),
    ("strobe", re.compile(r"\bstrobes?\b|\bflash(?:\s*lights?)?\b", re.I)),
)
SIDES = re.compile(r"\b(left|right|cent(?:er|re)|middle|inner|outer)\b", re.I)
NUMBER = re.compile(r"(?<![\w.])(\d{1,2})(?![\w%.])")
LIGHT = {"red", "green", "blue", "white", "dimmer", "cyan", "magenta", "yellow"}
COLOUR_MACRO = {"color_wheel", "color_macro"}
UV_WORDS = re.compile(r"\buv\b|ultra\s*violet|black\s*light", re.I)
ROTATION = re.compile(r"rotat|spin|turn|motor|speed", re.I)  # (on a derby: its motor)
# a shutter whose first range is a dimmer: "Dimmer 0-100%", "All 0-100%" (the only level its light has)
DIM_RAMP = re.compile(
    r"^\s*(?:(?:dimmer|intensity|brightness|all|master)\s*)?0\s*%?\s*(?:-|–|~|->|to)\s*100\s*%\s*$", re.I
)
OFF_COLOUR = re.compile(r"\b(off|blackout|black|no\s+colou?r|dark)\b", re.I)
DERBY_TURN = 0.2  # how fast a derby turns: a fifth into its clockwise range, a slow sweep

OTHER = "part_other"  # a channel of another part: never written by this one


def _words(name: str) -> str:
    """The part of a name that says whose channel it is: before a colon ("Derby 1: Red", "Right Par: Control")."""
    return name.split(":", 1)[0] if ":" in name else name


def label(name: str) -> tuple[tuple[str, ...], str, str] | None:
    """Whose channel this is: (its lights' nouns, its number, its side), None if its name names no light."""
    words = _words(name)
    found = sorted((m.start(), n) for n, rx in NOUNS if (m := rx.search(words)))  # (in the name's order)
    nouns = tuple(n for _, n in found)
    if len(nouns) > 1 and "strobe" in nouns:  # "Par 1 Strobe", "Laser Strobe": the strobe is what it does
        nouns = tuple(n for n in nouns if n != "strobe")
    if not nouns:
        return None
    num = NUMBER.search(words)
    side = SIDES.search(words)
    return nouns, num[1] if num else "", side[1].lower() if side else ""


def _kind(nouns: tuple[str, ...], attrs: set[str]) -> str:
    if {"pan", "tilt"} <= attrs:
        return "moving_head"
    if "laser" in nouns:
        return "laser"
    if nouns == ("strobe",):
        return "strobe"
    if "derby" in nouns and not {"par", "wash", "spot"} & set(nouns):
        return "effect"
    return "par"


def _name(nouns: tuple[str, ...], num: str, side: str) -> str:
    words = " + ".join(n.capitalize() for n in nouns)
    return " ".join(w for w in (side.capitalize(), words, num) if w)


COLOUR_WORDS = {
    "red": (1, 0, 0), "green": (0, 1, 0), "blue": (0, 0, 1), "white": (1, 1, 1), "yellow": (1, 1, 0),
    "cyan": (0, 1, 1), "magenta": (1, 0, 1), "purple": (0.6, 0, 1), "pink": (1, 0.4, 0.7), "amber": (1, 0.6, 0),
    "orange": (1, 0.5, 0),
}  # fmt: skip
COLOUR_NAME = re.compile(
    rf"^\s*(?:{'|'.join(COLOUR_WORDS)})(?:\s*(?:\+|&|/|,|and)\s*(?:{'|'.join(COLOUR_WORDS)}))*\s*$", re.I
)


def _rgb(c: dict) -> list[float] | None:
    """A range's colour: its library colour (#rrggbb), else its name's ("Red + Green"), black when it is off."""
    res, name = c.get("res", ""), c.get("name", "")
    if isinstance(res, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", res):
        return [round(int(res[i : i + 2], 16) / 255, 3) for i in (1, 3, 5)]
    if re.fullmatch(r"\s*(?:blackout|off|no\s+colou?r)\s*", name, re.I):
        return [0.0, 0.0, 0.0]
    if COLOUR_NAME.match(name):
        mix = [COLOUR_WORDS[w.lower()] for w in re.findall(r"[a-z]+", name, re.I) if w.lower() in COLOUR_WORDS]
        return [round(max(m[k] for m in mix), 3) for k in range(3)]
    return None


def _slots(caps: list[dict]) -> dict | None:
    """A colour macro's colours as a wheel: the lit ones (the whitest first: the open slot), and the off one."""
    lit, off = [], None
    for c in caps:
        rgb = _rgb(c)
        if rgb is None:
            continue
        if max(rgb) <= 0.0 or OFF_COLOUR.search(c.get("name", "")):
            off = off or [c["min"], c["max"]]
            continue
        lit.append(
            {"name": c.get("name", "").lower() or f"slot {len(lit) + 1}", "from": c["min"], "to": c["max"], "rgb": rgb}
        )
    if len(lit) < 2:
        return None
    lit.sort(key=lambda s: (max(s["rgb"]) - min(s["rgb"]), -sum(s["rgb"])))  # (white, then the colours)
    first, rest = lit[0], sorted(lit[1:], key=lambda s: s["from"])
    out = {"slots": [first, *rest]}
    if off:
        out["off"] = off
    return out


ON_WORDS = re.compile(r"^(?!.*(?:slow|fast|speed|puls|random|sound|auto|program|effect)).*\b(on|open)\b", re.I)
OFF_WORDS = re.compile(r"^\s*(?:\w+\s+)*(?:off|blackout|closed?)\s*$", re.I)


def _switch(caps: list[dict]) -> list[int] | None:
    """A light's only level: a channel that switches it off and on (and strobes): [off, on] (a strobe LED's "off",
    "on", "slow → fast"; a flash light's "Blackout", "Strobe open")."""
    off = next((c for c in caps if c.get("preset") == "ShutterClose" or OFF_WORDS.match(c.get("name", ""))), None)
    on = next(
        (c for c in caps if c is not off and (c.get("preset") == "ShutterOpen" or ON_WORDS.search(c.get("name", "")))),
        None,
    )
    if off is None or on is None:
        return None
    return [(off["min"] + off["max"]) // 2, (on["min"] + on["max"]) // 2]


def _dims(caps: list[dict]) -> bool:
    return bool(caps) and (bool(DIM_RAMP.match(caps[0].get("name", ""))) or _switch(caps) is not None)


def _turn(caps: list[dict]) -> int | None:
    """A slow clockwise turn on a rotation channel ("Rotate CW Slow-Fast"), None if it names none."""
    for c in caps:
        n = c.get("name", "")
        if re.search(r"\bccw\b|counter|anti|reverse|back", n, re.I) or c["max"] - c["min"] < 8:
            continue
        if re.search(r"slow|fast|rotat|\bcw\b|clockwise", n, re.I) and not re.search(r"stop|no\s+rot", n, re.I):
            lo, hi = c["min"], c["max"]
            if re.search(r"fast\s*(?:-|–|->|to)\s*slow", n, re.I):
                lo, hi = hi, lo
            return round(lo + (hi - lo) * DERBY_TURN)
    return None


def _offsets(parts: list[dict]) -> None:
    """Where each light sits along the bar: the lights there are several of spread out (the first kind outermost,
    "left" on the left), single ones round the middle. Drawing only: the libraries don't say where they sit."""
    groups: dict[tuple, list[dict]] = {}
    for p in parts:
        groups.setdefault(p["_nouns"], []).append(p)
    singles = [g[0] for g in groups.values() if len(g) == 1]
    reach = 0.42
    for members in sorted(groups.values(), key=lambda g: "mover" not in g[0]["_nouns"]):  # (heads at the ends)
        if len(members) == 1:
            continue
        left = [m for m in members if m["_side"] == "left"]
        right = [m for m in members if m["_side"] == "right"]
        mid = [m for m in members if m not in left and m not in right]
        row = left + sorted(mid, key=lambda m: int(m["_num"] or 0)) + right
        n = len(row)
        for k, m in enumerate(row):
            m["at"] = round(-reach + 2 * reach * k / (n - 1), 3)
        reach = max(reach - 0.13, 0.12)
    for k, m in enumerate(singles):
        m["at"] = round((k - (len(singles) - 1) / 2) * 0.1, 3)


def detect(
    names: list[str], chans: list[dict], caps: list[list[dict]] | None = None, like: bool = False
) -> list[dict] | None:
    """A mode's parts from its channels' names (`chans`: the converted channels; `caps`: each channel's ranges as
    {min, max, name, res}, for the colours, the off values and the turns), None when it is one light. `like`:
    lights of one kind are parts too (moving heads said by hand, each with its own pan and tilt)."""
    caps = caps or [[] for _ in names]
    by_key: dict[tuple, dict] = {}
    rest: list[int] = []
    for off, name in enumerate(names):
        lab = label(name or "")
        if lab is None:
            rest.append(off)
            continue
        p = by_key.setdefault(lab, {"_nouns": lab[0], "_num": lab[1], "_side": lab[2], "channels": []})
        p["channels"].append(off)

    def _macro(c: dict, p: dict) -> bool:  # a colour macro that is the light's colour: no RGB of its own beside it
        if c["attr"] in COLOUR_MACRO:
            return True
        rgb = any(chans[o]["attr"] in ("red", "green", "blue") for o in p["channels"])
        return "default" in c and not rgb and c["attr"] not in ("shutter", "pan", "tilt")

    def lit(p: dict) -> bool:
        if "laser" in p["_nouns"]:
            return True
        if "mover" in p["_nouns"]:  # a moving head moves: without pan and tilt here it is a program or a sound mode
            return any(chans[o]["attr"] in ("pan", "tilt") for o in p["channels"])
        for off in p["channels"]:
            c = chans[off]
            if c["attr"] in LIGHT and "default" not in c and not UV_WORDS.search(names[off]):
                return True
            if c["attr"] in ("pan", "tilt") or (_macro(c, p) and _slots(caps[off])):
                return True
            if any(DIM_RAMP.match(x.get("name", "")) for x in caps[off][:1]) or _switch(caps[off]):
                return True
        return False

    parts = [p for p in by_key.values() if lit(p)]
    for p in by_key.values():  # lights with nothing to light ("Derby Rotation" next to "Pars / Derby Red"): joined
        if p in parts:
            continue
        home = next(
            (
                q
                for q in parts
                if set(p["_nouns"]) <= set(q["_nouns"])
                and p["_num"] in ("", q["_num"])
                and p["_side"] in ("", q["_side"])
            ),
            None,
        )
        if home is None:
            rest.extend(p["channels"])
        else:
            home["channels"].extend(p["channels"])
    if len(parts) < 2:
        return None
    for p in parts:
        attrs = {chans[o]["attr"] for o in p["channels"]}
        p["kind"] = _kind(p["_nouns"], attrs)
    if len({p["kind"] for p in parts}) < 2 and not like:
        return None  # like cells (a par bar's "Par 1".."Par 4"): one fixture with cells, as before
    holds: dict[int, list] = {id(p): [] for p in parts}
    for off in rest:  # programs, macros, a master: the first part holds them
        c = chans[off]
        if c["attr"] in ("pan", "tilt") or (c["attr"] in LIGHT - {"dimmer"} and "default" not in c):
            return None  # a light whose channel names no part: we can't tell whose it is
        if c["attr"] == "dimmer" and "default" not in c:
            holds[id(parts[0])].append([off, 255])  # a master dimmer: open, the parts set their own level
        parts[0]["channels"].append(off)
    _offsets(parts)
    out = []
    for p in parts:
        p["channels"].sort()
        q = {"name": _name(p["_nouns"], p["_num"], p["_side"]), "kind": p["kind"], "channels": p["channels"]}
        q["at"] = p.get("at", 0.0)
        hold, dim = holds[id(p)], []
        has_dimmer = any(chans[o]["attr"] == "dimmer" and "default" not in chans[o] for o in p["channels"])
        for o in p["channels"]:
            c, rng = chans[o], caps[o]
            if p["kind"] == "laser":  # held off: a converted laser is never driven
                from amadeus.library import fixtures as fxlib

                value, _ = fxlib.off_value(names[o], [(x["min"], x.get("name", "")) for x in rng])
                hold.append([o, value if rng else int(c.get("default", 0))])
            elif o in rest:  # (a program or macro channel: held where the converter holds it)
                continue
            elif UV_WORDS.search(names[o]) and (c["attr"] in LIGHT or _dims(rng)):  # UV on a dimmer of its own: dark
                hold.append([o, rng[0]["min"] if _dims(rng) else 0])
            elif rng and DIM_RAMP.match(rng[0].get("name", "")) and c["attr"] not in LIGHT:
                if has_dimmer:  # a shutter that dims: open, the dimmer sets the level
                    hold.append([o, rng[0]["max"]])
                else:  # the light's only dimmer
                    dim.append([o, rng[0]["min"], rng[0]["max"]])
                    has_dimmer = True
            elif p["kind"] == "effect" and ROTATION.search(names[o]) and "default" in c:
                turn = _turn(rng)
                if turn is not None:
                    hold.append([o, turn])
            elif _macro(c, p) and "wheel" not in q and (w := _slots(rng)):
                q["wheel"] = w
                q["wheel_channel"] = o
            elif not has_dimmer and c["attr"] not in LIGHT and (sw := _switch(rng)):  # off / on / strobe: its dimmer
                dim.append([o, *sw])
                has_dimmer = True
        if hold:
            q["hold"] = sorted(hold)
        if dim:
            q["dim"] = dim
        out.append(q)
    return out


# ------------------------------------------------------------------ the lights said by hand or by a manual

# The kinds of light a person (the DMX mapper) or a manual's AI read can say a channel belongs to, as the mapper
# offers them, and the noun `detect` reads each from
LIGHT_KINDS = {
    "moving_head": "Moving head",
    "par": "Par",
    "effect": "Derby / effect",
    "strobe": "Strobe",
    "laser": "Laser",
}
_NOUN_OF = {"moving_head": "Mover", "par": "Par", "effect": "Derby", "strobe": "Strobe", "laser": "Laser"}


def from_lights(
    names: list[str], chans: list[dict], caps: list[list[dict]], lights: list[dict], light_of: list[int]
) -> tuple[list[dict] | None, list[str]]:
    """The parts of a mode whose lights were said rather than read from the channel names (a cheap bar's manual
    numbers its heads "X1 Axis", "Red 1", "Dimming 1": nothing names a head): `lights` [{"name", "kind"}] and, per
    channel, which light it belongs to (`light_of`: 1, 2, … into `lights`; 0 the whole fixture: a program, a
    master). Read as `detect` reads a library's names, each channel named after its light. (parts or None, the
    problems): None when it is one light, or lights of one kind other than moving heads (a par bar's cells)."""
    problems = []
    kinds = [str(x.get("kind", "")) for x in lights]
    for k, kind in enumerate(kinds, 1):
        if kind not in LIGHT_KINDS:
            problems.append(f"Light {k}: unknown kind '{kind}'")
    used = set(light_of)
    for n, k in enumerate(light_of):
        if not 0 <= k <= len(lights):
            problems.append(f"Channel {n + 1}: there is no light {k}")
    for k in range(1, len(lights) + 1):
        if k not in used:
            problems.append(f"{lights[k - 1].get('name') or f'Light {k}'} has no channels")
    if problems or len(lights) < 2:
        return None, problems
    count: dict[str, int] = {}
    said: dict[str, str] = {}  # the name detect gives a light → the name it was given
    tags = []
    for k, kind in enumerate(kinds, 1):
        count[kind] = count.get(kind, 0) + 1
        tag = f"{_NOUN_OF[kind]} {count[kind]}"
        tags.append(tag)
        said[tag] = str(lights[k - 1].get("name") or "").strip() or tag
    for n, k in enumerate(light_of):  # a light's own pan and tilt, a whole fixture has none
        if k == 0 and (chans[n]["attr"] in ("pan", "tilt") or (chans[n]["attr"] in LIGHT - {"dimmer"}
                                                                and "default" not in chans[n])):  # fmt: skip
            problems.append(f"Channel {n + 1} ({names[n] or chans[n]['attr']}): say which light it belongs to")
    for k, kind in enumerate(kinds, 1):
        attrs = {chans[n]["attr"] for n, j in enumerate(light_of) if j == k and "default" not in chans[n]}
        if kind == "moving_head" and not {"pan", "tilt"} <= attrs:
            problems.append(f"{said[tags[k - 1]]}: a moving head needs its own pan and tilt")
    if problems:
        return None, problems
    if len(set(kinds)) < 2 and kinds[0] != "moving_head":
        return None, []  # like lights: the cells of a bar (the mapper numbers them)
    named = [f"{tags[k - 1]}: {nm}" if k else f"Whole: {nm}" for nm, k in zip(names, light_of, strict=True)]
    found = detect(named, chans, caps, like=True)
    if found is None:
        return None, ["These lights can't be played apart: every one needs a channel that lights it"]
    seen: dict[str, int] = {}
    for p in found:
        name = said.get(p["name"], p["name"])
        seen[name] = seen.get(name, 0) + 1
        p["name"] = name if seen[name] == 1 else f"{name} {seen[name]}"
    return found, []


NOUN_WORDS = {"par": ("par", "pars"), "effect": ("derby", "derbies"), "strobe": ("strobe", "strobes"),
              "laser": ("laser", "lasers"), "moving_head": ("moving head", "moving heads")}  # fmt: skip


def summary(defn: dict) -> str:
    """What's on it, for the fixture lists: "2 pars, 2 derbies, laser, strobe, 2 moving heads" (its richest mode)."""
    modes = defn.get("parts") or {}
    if not modes:
        return ""
    found = max(modes.values(), key=len)
    counts: dict[str, int] = {}
    for p in found:
        counts[p["kind"]] = counts.get(p["kind"], 0) + 1
    words = []
    for kind, (one, many) in NOUN_WORDS.items():
        n = counts.get(kind, 0)
        if n:
            words.append(one if n == 1 else f"{n} {many}")
    return ", ".join(words)


# ---------------------------------------------------------------- the show's side


def parts_of(defn: dict, mode: str) -> list[dict]:
    return defn.get("parts", {}).get(mode) or []


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "part"


def family(name: str) -> str:
    """The kind of light a part's name says, without its number or side: "par" for Par 1, Par 2, Right Par."""
    words = SIDES.sub(" ", NUMBER.sub(" ", name))
    return slug(words)


def key(base: str, mode: str, part: dict) -> str:
    """A part's own definition key: '<fixture>#<mode>#<part>' (fixtures.get makes it)."""
    return f"{base}#{mode}#{slug(part['name'])}"


PART_KIND = {"effect": "par"}  # an effect light is a par the visualisers draw as one (fixtures.effect_light)
WHEEL_FX = ("gobo", "gobo_shake", "gobo_spin", "gobo_rotate", "gobo2", "prism", "prism_spin", "frost")


def definition(defn: dict, mode: str, part_slug: str) -> dict:
    """One part of a multi-part fixture as a fixture definition of its own: its channels as they are, the other
    parts' marked OTHER (never written)."""
    part = next(p for p in parts_of(defn, mode) if slug(p["name"]) == part_slug)
    mine = set(part["channels"])
    hold = {o: v for o, v in part.get("hold", [])}
    dim = {o: (lo, hi) for o, lo, hi in part.get("dim", [])}
    chans = []
    for o, c in enumerate(defn["modes"][mode]):
        if o not in mine:
            chans.append({"attr": OTHER})
            continue
        c = {k: v for k, v in c.items() if k not in ("head", "pixel")}  # one part: one light
        if o in hold:
            c = {"attr": c["attr"], "default": int(hold[o]), **({"lamp_on": c["lamp_on"]} if "lamp_on" in c else {})}
        elif o in dim:
            c = {
                "attr": "dimmer",
                "dim_range": list(dim[o]),
                **{k: c[k] for k in ("strobe_range", "strobe_hz") if k in c},
            }
        elif o == part.get("wheel_channel"):
            c = {"attr": "color_wheel"}
        elif c["attr"] == "gobo_wheel" and part["kind"] == "moving_head":
            pass  # (another wheel of the same kind: left open, as in the whole fixture)
        chans.append(c)
    kind = PART_KIND.get(part["kind"], part["kind"])
    out = {
        k: copy.deepcopy(v)
        for k, v in defn.items()
        if k not in ("modes", "parts", "color_wheel", "beam_fx", "gobo_names", "gobo_images", "motion", "favorites")
    }
    out["key"] = key(defn["key"], mode, part)
    out["model"] = f"{defn.get('model', '')} {part['name']}".strip()
    out["kind"] = kind
    out["part"] = {"of": defn["key"], "name": part["name"], "kind": part["kind"]}
    out["modes"] = {mode: chans}
    phys = out.setdefault("physical", {})
    phys.pop("size_mm", None)  # (a small light on the bar, not the whole bar)
    lit = [p for p in parts_of(defn, mode) if p["kind"] != "laser"]
    if phys.get("lumens") and lit:
        phys["lumens"] = round(phys["lumens"] / len(lit))
    if kind == "moving_head":
        attrs = {c["attr"] for c in chans}
        out["motion"] = copy.deepcopy(defn.get("motion") or {"estimated": True, "pan_speed_dps": 200,
                                                              "tilt_speed_dps": 160, "accel_dps2": 800})  # fmt: skip
        table = {fx: e for fx, e in defn.get("beam_fx", {}).items() if isinstance(e, dict) and set(e) <= attrs}
        out["beam_fx"] = {"open": {}, **table}
        for k in ("gobo_names", "gobo_images", "favorites"):
            if k in defn and "gobo" in out["beam_fx"]:
                out[k] = copy.deepcopy(defn[k])
        phys.setdefault("pan_deg", 540)
        phys.setdefault("tilt_deg", 270)
    else:
        phys.pop("pan_deg", None)
        phys.pop("tilt_deg", None)
    if "wheel" in part:
        out["color_wheel"] = {"verified": False, "_note": "Colours from the library's colour macros.",
                              **copy.deepcopy(part["wheel"])}  # fmt: skip
    if part["kind"] == "effect":
        phys["beam_deg"] = max(float(phys.get("beam_deg", 25) or 25), 40.0)  # a derby's beams fan out
    return out


def split(fx: dict, defn: dict) -> list[dict]:
    """A set fixture as the show plays it: one fixture per part, on the same address, each `part_of` the set's
    fixture and `part_at_m` along it from its middle; the fixture itself when it is one light."""
    parts = parts_of(defn, fx["mode"])
    if not parts:
        return [fx]
    from amadeus.library import fixtures as fxlib

    length = fxlib.bar_length_m(fx, defn)
    out = []
    for p in parts:
        q = dict(fx)
        q.update(
            {
                "id": f"{fx['id']}/{slug(p['name'])}",
                "fixture": key(fx["fixture"], fx["mode"], p),
                "part_of": fx["id"],
                "part": p["name"],
                "part_at_m": round(p.get("at", 0.0) * length, 4),
                # its like lights (Par 1 and Par 2, Left and Right Derby) are one model to the show: they pair
                "part_family": f"{fx['fixture']}#{fx['mode']}#{family(p['name'])}",
            }
        )
        q.pop("plays_as", None)  # (a stand-in plays as one model; its parts are its own)
        out.append(q)
    return out
