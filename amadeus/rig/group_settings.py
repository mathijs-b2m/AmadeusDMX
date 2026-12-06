"""What the user sets per group of lights on a rig, by eye: which groups are the main character, and how bright
a group may get.

Kept in the rig (`"groups": {"overhead": {"max": 0.8}, "MAC 700": {"lead": true}}`), not in the set: the same gear
in another venue is lit differently. A group is known by its name, as `light_groups` gives it:
- the head groups (rig/groups.py): a hand-made group's own name, else the one where they stand (overhead, back, …);
- every other light: its hand-made group, else its kind (pars, blinders, strobes, uplighters, lasers).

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

_live: dict | None = None  # the rig's groups as last saved, while a show follows the file (show/live.py)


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


def lead_names(rig: dict) -> set[str]:
    return {n for n, s in settings(rig).items() if s["lead"]}


def follow(groups: dict | None) -> None:
    """A running show's rig was saved: its group settings from now on (None: back to the rig as loaded)."""
    global _live
    _live = dict(groups or {}) if groups is not None else None


def light_groups(rig: dict, heads: list[dict] | None = None) -> list[dict]:
    """Every group of lights on the rig: [{name, heads (a head group), cls, ids (fixture ids), lead, max}], the head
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
        out.append({"name": g["name"], "heads": True, "cls": g["cls"], "ids": ids})
    rest: dict[str, list[str]] = {}
    for f in rig["fixtures"]:
        if f["id"] in taken or f.get("_unplaced"):
            continue
        defn = fxlib.get(f["fixture"])
        if fxlib.inert(defn):
            continue
        kind = fxlib.ELEMENT_KIND.get(defn["kind"], "par")
        if kind == "smoke":
            continue
        name = f.get("group") or (UPLIGHTERS if is_uplight(rig, f) else KIND_GROUPS.get(kind, "pars"))
        rest.setdefault(name, []).append(f["id"])
    names = {g["name"] for g in out}
    for name, ids in rest.items():
        out.append({"name": name if name not in names else f"{name} (other)", "heads": False, "cls": "", "ids": ids})
    s = settings(rig)
    for g in out:
        g["lead"] = bool(g["heads"] and s.get(g["name"], {}).get("lead"))
        g["max"] = s.get(g["name"], {}).get("max", 1.0)
    return out


def element_groups(rig: dict, heads: list[dict] | None = None) -> dict[str, str]:
    """{element id: its group's name} for every light in a group."""
    group_of = {fid: g["name"] for g in light_groups(rig, heads) for fid in g["ids"]}
    return {e["id"]: group_of[e["fixture"]] for e in rig.get("elements", []) if e["fixture"] in group_of}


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
