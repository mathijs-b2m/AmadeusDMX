"""The main character: a show about one group of heads, marked on the rig (`"groups": {name: {"lead": true}}`,
rig/group_settings.py; class "lead" in rig/groups.py). Whatever the director planned, the show is told around them:
- the calm parts (intro, breakdown, bridge, outro, a quiet verse) are theirs alone: a solo, the rest of the heads dark;
- a build-up and a groove let them lead (a split: they play the look, the others a counter-movement under it);
- a drop or a chorus keeps the whole rig going, and whenever one group leads, it is them;
- the rest of the rig plays at its own brightness, always: the main character never dims anyone. How bright a group
  looks next to another is set by eye, per group, with its ceiling (rig/group_settings.py `max`, the Groups panel),
  a setting of its own;
- they always play towards the camera.

It shapes the plan as the engine starts, so it works for every director and for plans made before (and changing the
lead needs no new plan). A rig whose heads are all the lead has no one to support it in the heads: only its other
lights play under it.
"""

from __future__ import annotations

import dataclasses

from amadeus.director.decision import Decision

LEAD = "lead"  # the lead group's class (rig/groups.py)
CALM = ("intro", "breakdown", "bridge", "outro")
QUIET_VERSE = 1  # a verse this quiet or quieter is the lead's alone too
LEADS = ("buildup", "groove", "verse")  # sections the lead leads in a split
WHOLE = ("drop", "chorus")  # sections the whole rig plays: the lead leads when one group does
PER_BEAT = {
    "step_on_beat",
    "bounce",
    "swing",
    "sway",
    "ballyhoo",
    "tilt_wave",
    "pour",
    "zigzag",
    "interleave",
}  # (rules.py)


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
            return
        self.plan = shape_plan(self.plan, self.groups)
        if self.camera is not None:  # the lead always plays to the camera
            self.camera_heads = set(self.camera_heads) | self.lead_heads
