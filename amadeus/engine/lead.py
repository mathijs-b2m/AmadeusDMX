"""The main character: a show about one group of heads, marked on the rig (`"groups": {name: {"lead": true}}`,
rig/group_settings.py; class "lead" in rig/groups.py). Whatever the director planned, the show is told around them:
- the calm parts (intro, breakdown, bridge, outro, a quiet verse) are theirs alone: a solo, the rest of the heads dark;
- a build-up and a groove let them lead (a split: they play the look, the others a counter-movement under it);
- a drop or a chorus keeps the whole rig going, and whenever one group leads, it is them;
- the rest of the rig plays at its own brightness: a lead model is chosen for being the strongest light, so its
  output already puts it in front. Only a fixture brighter than a lead head (its lumens, when the library knows
  them) comes down to the lead's light while the lead is lit in the phrase (decided per phrase, so it never pumps
  with the lead's hits); the blinders keep their own rare moments;
- they always play towards the camera.

It shapes the plan as the engine starts, so it works for every director and for plans made before (and changing the
lead needs no new plan). A rig whose heads are all the lead has no one to support it in the heads: only its other
lights play under it.
"""

from __future__ import annotations

import dataclasses

from amadeus.director.decision import Decision

LEAD = "lead"  # the lead group's class (rig/groups.py)
SUPPORT_FLOOR = 0.25  # a fixture brighter than the lead comes down to its light, never below this
CALM = ("intro", "breakdown", "bridge", "outro")
QUIET_VERSE = 1  # a verse this quiet or quieter is the lead's alone too
LEADS = ("buildup", "groove", "verse")  # sections the lead leads in a split
WHOLE = ("drop", "chorus")  # sections the whole rig plays: the lead leads when one group does
PER_BEAT = {"step_on_beat", "bounce", "swing", "sway", "ballyhoo", "tilt_wave", "pour", "zigzag"}  # (rules.py)


def has_lead(groups: list[dict]) -> bool:
    """A lead group with others beside it: someone to support it."""
    return len(groups) > 1 and any(g["cls"] == LEAD for g in groups)


def _counter(d: Decision) -> tuple[str, str]:
    """A movement for the others under the lead's: a real counter-movement, never the lead's own."""
    if d.movement2 not in ("", "still") and (d.movement2, d.formation2) != (d.movement, d.formation):
        return d.movement2, d.formation2
    if d.movement in PER_BEAT:
        return "sweep", "mirror"
    return ("step_on_beat" if d.intensity >= 2 else "circle"), "sync"


def shape(d: Decision) -> Decision:
    """Phrase d as the lead's show tells it (a copy; d itself is left as planned)."""
    d = dataclasses.replace(d)
    if d.movement == "bed":  # one sheet of light over the whole rig: the lead is in it
        return d
    calm = d.section in CALM or (d.section == "verse" and d.intensity <= QUIET_VERSE)
    if calm:
        d.grouping, d.featured = "solo", LEAD
    elif d.section in LEADS:
        d.grouping, d.featured = "split", LEAD
    elif d.section in WHOLE:
        if d.grouping == "solo":  # a drop needs the whole rig going
            d.grouping = "split"
        if d.grouping == "split":
            d.featured = LEAD
    elif d.grouping in ("split", "solo"):
        d.featured = LEAD
    if d.grouping == "split":
        d.movement2, d.formation2 = _counter(d)
    return d


def shape_plan(plan: list[Decision], groups: list[dict]) -> list[Decision]:
    return [shape(d) for d in plan] if has_lead(groups) else plan


def _lumens(f: dict) -> float:
    """A fixture's light output, when its library entry knows it (0: unknown)."""
    from amadeus.library import fixtures as fxlib

    try:
        return float(fxlib.get(f["fixture"]).get("physical", {}).get("lumens") or 0.0)
    except (TypeError, ValueError):
        return 0.0


def lead_ids(rig: dict, groups: list[dict]) -> set[str]:
    """The lead's elements (heads, and the cells of a lead fixture)."""
    heads = {e for g in groups if g["cls"] == LEAD for e in g["ids"]}
    ids = {e["fixture"] for e in rig["elements"] if e["id"] in heads}
    return {e["id"] for e in rig["elements"] if e["fixture"] in ids}


class LeadMixin:
    def _init_lead(self, rig: dict):
        self.lead_ids = lead_ids(rig, self.groups)
        self.lead_heads = {j for j, e in enumerate(self.heads) if e["id"] in self.lead_ids}
        if not self.lead_ids:
            self.support_ids: dict[str, float] = {}
            return
        self.plan = shape_plan(self.plan, self.groups)
        if self.camera is not None:  # the lead always plays to the camera
            self.camera_heads = set(self.camera_heads) | self.lead_heads
        keep = set(getattr(self, "blinder_ids", ()))  # (blinders keep their own rare moments)
        model = {f["id"]: f for f in rig["fixtures"]}
        light = {f["id"]: _lumens(f) for f in rig["fixtures"]}
        cells = {f: sum(1 for e in rig["elements"] if e["fixture"] == f) or 1 for f in model}
        own = {e["id"]: light[e["fixture"]] / cells[e["fixture"]] for e in rig["elements"]}  # (a cell's share)
        leads = [own[e] for e in self.lead_ids if own[e] > 0]
        lead_light = min(leads) if leads else 0.0
        self.support_ids = {}  # only the fixtures brighter than the lead: {element: how far down}
        for e in rig["elements"]:
            if e["kind"] not in ("par", "head") or e["id"] in self.lead_ids or e["id"] in keep:
                continue
            if lead_light > 0 and own[e["id"]] > lead_light:
                self.support_ids[e["id"]] = max(lead_light / own[e["id"]], SUPPORT_FLOOR)
        self._lead_lit: dict[int, bool] = {}

    def _lead_on(self, i: int, d: Decision) -> bool:
        """Is the lead lit in phrase i (not kept dark by its look)? Per phrase, so the support holds its level."""
        on = self._lead_lit.get(i)
        if on is None:
            dark = self._dark_heads(d)
            lit = any(self.heads[j]["id"] not in dark for j in self.lead_heads)
            on = self._lead_lit[i] = lit or not self.lead_heads
        return on

    def _support(self, i: int, d: Decision | None, states: dict) -> None:
        """A fixture brighter than the lead down to its light while the lead is lit."""
        if not self.support_ids or (d is not None and not self._lead_on(i, d)):
            return
        for eid, k in self.support_ids.items():
            s = states.get(eid)
            if s is not None:
                s.dimmer *= k
                s.white *= k
