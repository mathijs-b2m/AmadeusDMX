"""The timecode director: the sections and colours of a song whose show is written ahead of time
(amadeus/engine/timecode.py). A club track's sections are named as the lightshow director names them (intro,
groove, buildup, drop, breakdown, outro, from how loud each phrase is against the rest); a song's by its form
(amadeus/audio/form.py: intro, verse, chorus, bridge…), so a ballad gets verses and choruses, never drops. It warms
the colours with the song; the cues themselves are the timecode program's."""

from __future__ import annotations

import dataclasses

from amadeus.audio.model import DROP_THRESHOLD, Analysis
from amadeus.director.decision import Decision
from amadeus.director.lightshow import CLIMAX, LightshowDirector, ranks
from amadeus.director.rules import PART_SECTION

NAME = "timecode"
VERSION = 2  # bump when the plan changes: cached timecode plans are made again
PART_PALETTE = {  # a song's part: its colours (a chorus at the song's peak burns)
    "intro": "cool", "verse": "cool", "buildup": "warm", "chorus": "warm", "bridge": "ice", "groove": "warm",
    "drop": "fire", "outro": "ice",
}  # fmt: skip


class TimecodeDirector(LightshowDirector):
    name = NAME

    def decide(self, a: Analysis, i: int, history: list[Decision]) -> Decision:
        d = dataclasses.replace(super().decide(a, i, history), source=NAME)
        p = a.phrases[i]
        if not p.part:  # a club track (or a form it couldn't tell): by loudness
            return d
        section = PART_SECTION.get(p.part, "groove")
        nxt = a.phrases[i + 1] if i + 1 < len(a.phrases) else None
        if nxt and nxt.drop_score >= DROP_THRESHOLD and section != "drop":  # (a real drop inside a song)
            section = "buildup"
        palette = PART_PALETTE.get(section, "warm")
        if section == "chorus" and float(ranks(a)[i]) >= CLIMAX:
            palette = "fire"
        return dataclasses.replace(d, section=section, palette=palette,
                                   dynamics="impact" if section == "drop" else "steady")  # fmt: skip
