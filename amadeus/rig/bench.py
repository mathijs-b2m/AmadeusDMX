"""The test bench: a few lights of a set next to each other, set by hand, to try values and to compare them (a MAC 700
beside a new LED profile).

Each light has a look in the words of any light (dimmer, colour, zoom, beam, pan and tilt in degrees from the middle of
its travel), which the engine plays on its channels as in a show: the same look on two models is the same order to both.
On top of that any channel can be set by hand. A hand-set channel gives way as soon as the look itself changes what
goes out on it: set the dimmer channel to 100, then move the dimmer, and the dimmer has it again.
A light can follow another one, as its clone or its mirror: of the same model and mode it gets that light's own DMX
values, as if both had one address (a mirror turns its pan the other way); another model gets the same look.
A hazer stands on it too, with an output of its own that starts at nothing, so the beams can be seen."""

from __future__ import annotations

from amadeus.dmx import lamps, limiter
from amadeus.engine.state import State
from amadeus.library import fixtures as fxlib

MAX_LIGHTS = 12


def refusal(fx: dict) -> str:
    """Why this fixture can't be on the bench ('' if it can)."""
    defn = fxlib.get(fx["fixture"])
    if fxlib.inert(defn):
        return f"Not tested: {fxlib.inert(defn)}."
    if defn["kind"] == "laser":
        return "Lasers aren't driven by hand."
    return "" if fxlib.patched(fx) else f"{fx['id']} has no start address yet: give it one first"


def _num(look: dict, key: str, default: float, lo: float = 0.0, hi: float = 1.0) -> float:
    v = look.get(key)
    return min(max(float(v), lo), hi) if isinstance(v, (int, float)) and not isinstance(v, bool) else default


def _smoke(defn: dict) -> dict | None:
    """A hazer or fog machine the show can drive: {"type", "min" (the output it needs to make any)}."""
    if defn["kind"] != "smoke":
        return None
    fog = defn["physical"].get("fog", {})
    return {"type": fog.get("type", "fog"), "min": float(fog.get("min_level") or 0.0)}


def _state(fx: dict, look: dict, dark: bool) -> State:
    if _smoke(fxlib.get(fx["fixture"])):  # its own control, at nothing until asked: never the lights' dimmer
        return State(dimmer=0.0 if dark else _num(look, "smoke", 0.0))
    phys = fxlib.get(fx["fixture"]).get("physical", {})

    def motor(axis: str) -> float:
        span = float(phys.get(f"{axis}_deg") or (540 if axis == "pan" else 270))
        deg = _num(look, axis, 0.0, -span / 2, span / 2) * (-1 if fx.get(f"{axis}_invert") else 1)
        return 0.5 + deg / span

    rgb = look.get("rgb") if isinstance(look.get("rgb"), list) and len(look["rgb"]) == 3 else [1.0, 1.0, 1.0]
    r, g, b = (min(max(float(v), 0.0), 1.0) for v in rgb)
    return State(
        dimmer=0.0 if dark else _num(look, "dimmer", 0.0), r=r, g=g, b=b, pan=motor("pan"), tilt=motor("tilt"),
        zoom=_num(look, "zoom", 0.0), iris=_num(look, "iris", 0.0), fx=str(look.get("beam") or "open"),
        gobo=int(_num(look, "gobo", 0, 0, 255)),
    )  # fmt: skip


def _played(fx: dict, look: dict, dark: bool = False) -> list[int]:
    buf = bytearray(512)
    state = _state(fx, look, dark)
    fxlib.patch(buf, fx, {e["id"]: state for e in fxlib.expand(fx)})
    start = fx["address"] - 1
    return list(buf[start : start + fxlib.footprint(fx)])


def values(fx: dict, light: dict) -> dict:
    """{"look": {...}, "on": bool, "hand": [[channel from 0, value, what the look played there then], …]} as DMX:
    "values" what goes out, "played" what the look alone gives, "hand" the hand-set channels that still hold."""
    look = light.get("look") or {}
    chans = fxlib.channels(fxlib.get(fx["fixture"]), fx["mode"])
    played = _played(fx, look)
    on = bool(light.get("on", True))
    out = played[:] if on else _played(fx, look, dark=True)  # off: dark, its head and its lamp as they are
    ceiling = round(limiter.level() * 255)
    hand = []
    for ch, value, then in light.get("hand") or []:
        if not 0 <= ch < len(played) or played[ch] != then:
            continue
        hand.append([ch, value, then])
        lit = chans[ch]["attr"] in fxlib.LIGHT_ATTRS
        if on or not (lit or chans[ch]["attr"] == "fog"):
            out[ch] = min(max(int(value), 0), ceiling if lit else 255)
    return {"values": out, "played": played, "hand": hand}


def _mirrored(chans: list[dict], values: list[int]) -> list[int]:
    """The values with the pan turned the other way round the middle of its travel."""
    out = values[:]
    for n, c in enumerate(chans):
        if c["attr"] != "pan" or "default" in c:
            continue
        fine = next(
            (m for m, f in enumerate(chans) if f["attr"] == "pan_fine" and f.get("head") == c.get("head")), None
        )
        if fine is None:
            out[n] = 255 - values[n]
        else:
            out[n], out[fine] = 255 - values[n], 255 - values[fine]  # 65535 - v, a byte each
    return out


def following(fx: dict, light: dict, lead_fx: dict, lead: dict) -> dict:
    """What a light gets that follows another one ("follows": {"fixture": id, "mirror": bool}); `lead`: that light's own
    order. Its own "on" says whether it is lit: the light it follows may be dark for the moment."""
    mirror = bool(light["follows"].get("mirror"))
    order = lead | {"on": bool(light.get("on", True))}
    if (fx["fixture"], fx["mode"]) == (lead_fx["fixture"], lead_fx["mode"]):
        out = values(lead_fx, order)["values"]
        if mirror:
            out = _mirrored(fxlib.channels(fxlib.get(fx["fixture"]), fx["mode"]), out)
    else:  # its channels mean something else: the look, not the channels set by hand
        look = dict(lead.get("look") or {})
        if mirror:
            look["pan"] = -_num(look, "pan", 0.0, -1e4, 1e4)
        out = values(fx, {"look": look, "on": order["on"]})["values"]
    return {"values": out, "played": out, "hand": []}


def describe(fx: dict) -> dict:
    """What a light can do on the bench: the controls that do something on it, and its channels by name."""
    from amadeus.library import mapper

    defn = fxlib.get(fx["fixture"])
    chans = fxlib.channels(defn, fx["mode"])
    attrs = {c["attr"] for c in chans if "default" not in c}
    known = mapper.describe(fx["fixture"], fx["mode"])
    phys = defn.get("physical", {})
    beams = [b for b in defn.get("beam_fx", {}) if b != "open" and fxlib.beam_effect(defn, chans, b) == b]
    return {
        "fixture": fx["id"],
        "smoke": _smoke(defn),
        "name": known["name"],
        "mode": fx["mode"],
        "universe": fx["universe"],
        "address": fx.get("address"),
        "refusal": refusal(fx),
        "moves": fxlib.is_moving(defn) and bool(attrs & {"pan", "tilt"}),
        "pan_deg": phys.get("pan_deg") or 540,
        "tilt_deg": phys.get("tilt_deg") or 270,
        "colour": bool(attrs & {"red", "cyan"}) or fxlib.has_wheel(defn),
        "zoom": any(c["attr"] == "zoom" and "wide" in c for c in chans),
        "iris": any(c["attr"] == "iris" and "closed" in c for c in chans),
        "beams": beams,
        "gobos": fxlib.gobo_count(defn),
        "lamp": bool(lamps.strike_values({"fixtures": [fx]})),
        "channels": [
            {k: c[k] for k in ("n", "name", "ranges")} | {"laser": "laser" in f"{c['attr']} {c['name']}".lower()}
            for c in known["channels"]
        ],
    }
