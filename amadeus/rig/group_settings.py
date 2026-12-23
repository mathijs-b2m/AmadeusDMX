"""What the user sets per group of lights on a rig, by eye: which groups are the main character, and how bright
a group may get.

Kept in the rig (`"groups": {"overhead": {"max": 0.8}, "MAC 700": {"lead": true}}`), not in the set: the same gear
in another venue is lit differently. A group is known by its name, as `light_groups` gives it:
- the head groups (rig/groups.py): a hand-made group's own name, else the one where they stand (overhead, back, …);
- every other light: its hand-made group, else its kind (pars, blinders, strobes, uplighters, lasers).

The main character is one choice per rig (`"main_character": {"model": key}` or `{"group": name}`): the heads of one
model, or one group by its name; heads of the chosen model without a hand-made group are a group of their own,
named after the model (rig/groups.py). The older `lead` flag per group still counts.
`lead` marks a head group as the main character (engine/lead.py tells the show around it); `max` (0.05..1) is a
ceiling on the group's light, like the brightness limiter (dmx/limiter.py) but for one group: it limits, it doesn't
scale, so the group still plays everything under it. A running show follows a change to `max` within a second
(`follow`); a change to `lead` from the next track on (the show is planned around it).
"""

from __future__ import annotations

from amadeus.library import fixtures as fxlib

MIN_MAX = 0.05  # never fully dark: a group at 0 would look like a broken fixture
KIND_GROUPS = {"par": "pars", "blinder": "blinders", "strobe": "strobes", "laser": "lasers", "head": "heads"}
UPLIGHTERS = "uplighters"
DJ_SPOTS = "DJ spot"  # the lights on the DJ (engine/djspot.py GROUP)

_live: dict | None = None  # the rig's groups as last saved, while a show follows the file (show/live.py)
_UNSET = object()
_live_main: object = _UNSET  # …and its main character


def _clamp(v) -> float:
    try:
        v = float(v)
    except (TypeError, ValueError):
        return 1.0
    return 1.0 if v != v else min(max(v, MIN_MAX), 1.0)


def settings(rig: dict) -> dict[str, dict]:
    """{group name: {"lead": bool, "max": 0.05..1}} for the groups set on this rig (others: no lead, 1)."""
    raw = rig.get("groups") if _live is None else _live
    out = {}
    for name, s in (raw or {}).items():
        if isinstance(s, dict):
            out[str(name)] = {"lead": bool(s.get("lead")), "max": _clamp(s.get("max", 1.0))}
    return out


def main_character(rig: dict) -> dict | None:
    """The rig's one main character: {"model": library key} or {"group": name}; None: nobody (or only the older
    per-group flags, lead_names)."""
    raw = rig.get("main_character") if _live_main is _UNSET else _live_main
    if isinstance(raw, dict):
        for k in ("model", "group"):
            if isinstance(raw.get(k), str) and raw[k].strip():
                return {k: raw[k].strip()}
    return None


def lead_model(rig: dict) -> str | None:
    mc = main_character(rig)
    return mc["model"] if mc and "model" in mc else None


def model_name(key: str) -> str:
    """A model as people call it: its library name, else its key's last part."""
    try:
        name = str(fxlib.get(key).get("model") or "").strip()
    except (KeyError, ValueError, OSError):
        name = ""
    return name or key.rsplit("/", 1)[-1].replace("-", " ").title()


def plays_model(f: dict) -> str:
    """The model a fixture plays as (a spare standing in for another: `plays_as`)."""
    return f.get("plays_as") or f["fixture"]


def lead_names(rig: dict) -> set[str]:
    """The head groups the main character is, by name (rig/groups.py adds the chosen model's own group)."""
    names = {n for n, s in settings(rig).items() if s["lead"]}
    mc = main_character(rig)
    if mc and "group" in mc:
        names.add(mc["group"])
    return names


def follow(groups: dict | None, main=_UNSET) -> None:
    """A running show's rig was saved: its group settings (and main character) from now on (None: back to the rig
    as loaded)."""
    global _live, _live_main
    _live = dict(groups or {}) if groups is not None else None
    _live_main = _UNSET if groups is None and main is _UNSET else main


def current() -> tuple:
    """What `follow` was told last, for a helper process (show/helper.py) that builds a show for this one."""
    return _live, _live_main is not _UNSET, None if _live_main is _UNSET else _live_main


def restore(now: tuple) -> None:
    """`current()` of another process, here."""
    global _live, _live_main
    _live, has_main, main = now
    _live_main = main if has_main else _UNSET


def light_groups(rig: dict, heads: list[dict] | None = None) -> list[dict]:
    """Every group of lights on the rig: [{name, heads (a head group), cls, ids (fixture ids), auto (formed by where
    they stand or what they are, not by hand), how (why, in words), lead, max}], the head
    groups first in their order (rig/groups.py), then the other lights. Fixtures not mounted on the rig are left out,
    and so is smoke (it isn't light)."""
    from amadeus.rig.groups import head_groups
    from amadeus.rig.uplights import is_uplight

    heads = head_groups(rig) if heads is None else heads
    fixture_of = {e["id"]: e["fixture"] for e in rig.get("elements", [])}
    if not fixture_of:  # (a rig dict straight from the store, not through the loader)
        fixture_of = {e["id"]: f["id"] for f in rig["fixtures"] for e in fxlib.expand(f)}
    out: list[dict] = []
    taken: set[str] = set()
    for g in heads:
        ids = list(dict.fromkeys(fixture_of.get(e, e) for e in g["ids"]))
        taken |= set(ids)
        out.append(
            {
                "name": g["name"],
                "heads": True,
                "cls": g["cls"],
                "ids": ids,
                "auto": g.get("auto", True),
                "how": g.get("how", ""),
            }
        )
    rest: dict[str, list[str]] = {}
    how_of: dict[str, str] = {}
    for f in rig["fixtures"]:
        if f["id"] in taken or f.get("_unplaced"):
            continue
        defn = fxlib.get(f["fixture"])
        if fxlib.inert(defn):
            continue
        kind = fxlib.ELEMENT_KIND.get(defn["kind"], "par")
        if kind == "smoke":
            continue
        auto = DJ_SPOTS if f.get("dj_spot") else UPLIGHTERS if is_uplight(rig, f) else KIND_GROUPS.get(kind, "pars")
        name = f.get("group") or auto
        rest.setdefault(name, []).append(f["id"])
        how_of.setdefault(
            name,
            "Grouped by hand"
            if f.get("group")
            else {DJ_SPOTS: "Lighting the DJ", UPLIGHTERS: "Bars lighting a wall from beside it"}.get(
                name, f"All {name} not grouped by hand"
            ),
        )
    names = {g["name"] for g in out}
    for name, ids in rest.items():
        hand = how_of[name] == "Grouped by hand"
        out.append(
            {
                "name": name if name not in names else f"{name} (other)",
                "heads": False,
                "cls": "",
                "ids": ids,
                "auto": not hand,
                "how": how_of[name],
            }
        )
    s = settings(rig)
    for g in out:
        g["lead"] = bool(g["heads"] and (s.get(g["name"], {}).get("lead") or g["cls"] == "lead"))
        g["max"] = s.get(g["name"], {}).get("max", 1.0)
    return out


def element_groups(rig: dict, heads: list[dict] | None = None) -> dict[str, str]:
    """{element id: its group's name} for every light in a group."""
    group_of = {fid: g["name"] for g in light_groups(rig, heads) for fid in g["ids"]}
    return {e["id"]: group_of[e["fixture"]] for e in rig.get("elements", []) if e["fixture"] in group_of}


def current_choice(rig: dict) -> str:
    """The picker's value: "model:<key>", "group:<name>", or "" for nobody."""
    mc = main_character(rig)
    if mc:
        return f"model:{mc['model']}" if "model" in mc else f"group:{mc['group']}"
    legacy = sorted(n for n, s in settings(rig).items() if s["lead"])
    if len(legacy) > 1 and rig.get("fixtures"):  # several stars from before: the first that names a group of heads
        heads = {g["name"] for g in light_groups(rig) if g["heads"]}
        legacy.sort(key=lambda n: n not in heads)
    return f"group:{legacy[0]}" if legacy else ""


def choices(rig: dict) -> list[dict]:
    """What the show can be built around on this rig: [{id, label, kind, ids (fixture ids)}], the models of the
    mounted moving heads first (most heads first), then the hand-made head groups."""
    from amadeus.rig.uplights import is_uplight

    models: dict[str, list[str]] = {}
    hand: dict[str, list[str]] = {}
    for f in rig["fixtures"]:
        if f.get("_unplaced"):
            continue
        try:
            defn = fxlib.get(f["fixture"])
        except (KeyError, ValueError, OSError):
            continue
        if not fxlib.is_moving(defn) or is_uplight(rig, f) or f.get("dj_spot"):
            continue
        models.setdefault(plays_model(f), []).append(f["id"])
        if f.get("group"):
            hand.setdefault(str(f["group"]), []).append(f["id"])
    out = [{"id": f"model:{k}", "label": model_name(k), "kind": "model", "ids": ids}
           for k, ids in sorted(models.items(), key=lambda kv: (-len(kv[1]), model_name(kv[0])))]  # fmt: skip
    out += [{"id": f"group:{n}", "label": n, "kind": "group", "ids": ids} for n, ids in sorted(hand.items())]
    cur = current_choice(rig)
    if cur.startswith("group:") and not any(c["id"] == cur for c in out):  # (an automatic group marked before)
        name = cur[6:]
        g = next((g for g in light_groups(rig) if g["heads"] and g["name"] == name), None)
        if g:
            out.append({"id": cur, "label": name, "kind": "group", "ids": g["ids"]})
    return out


def set_main(rig_doc: dict, choice: str) -> dict | None:
    """The rig's one main character from the picker ("model:<key>", "group:<name>", "": nobody), in a rig document
    (as the store keeps it). The older per-group flags go: one main character per rig."""
    kind, _, value = (choice or "").partition(":")
    for s in (rig_doc.get("groups") or {}).values():
        if isinstance(s, dict):
            s.pop("lead", None)
    if rig_doc.get("groups"):
        rig_doc["groups"] = {n: s for n, s in rig_doc["groups"].items() if s}
        if not rig_doc["groups"]:
            rig_doc.pop("groups")
    if kind in ("model", "group") and value.strip():
        rig_doc["main_character"] = {kind: value.strip()}
    else:
        rig_doc.pop("main_character", None)
    return rig_doc.get("main_character")


def change(rig_doc: dict, name: str, lead: bool | None = None, max_level: float | None = None) -> dict:
    """Set one group's settings in a rig document (as the store keeps it); a group back at no lead and 1 is
    dropped. Returns the rig's groups."""
    groups = rig_doc.setdefault("groups", {})
    s = dict(groups.get(name) or {})
    if lead is not None:
        s["lead"] = bool(lead)
    if max_level is not None:
        s["max"] = round(_clamp(max_level), 3)
    s = {k: v for k, v in s.items() if (k == "lead" and v) or (k == "max" and v < 1.0)}
    if s:
        groups[name] = s
    else:
        groups.pop(name, None)
    if not groups:
        rig_doc.pop("groups")
    return rig_doc.get("groups", {})


class CapsMixin:
    """The engine's side: every frame, each group's light under its ceiling."""

    def _init_caps(self, rig: dict):
        self.group_of = element_groups(rig, self.groups)

    def _caps(self, states: dict) -> None:
        s = settings(self.rig)
        if not s:
            return
        for eid, name in self.group_of.items():
            m = s.get(name, {}).get("max", 1.0)
            st = states.get(eid)
            if m < 1.0 and st is not None:
                st.dimmer = min(st.dimmer, m)
                st.white = min(st.white, m)
