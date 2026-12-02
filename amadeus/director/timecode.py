"""The timecode director: the sections and colours of a song whose show is written ahead of time
(amadeus/engine/timecode.py). It names the sections as the lightshow director does (intro, groove, buildup, drop,
breakdown, outro) and warms the colours with the song; the cues themselves are the timecode program's."""

from __future__ import annotations

import dataclasses

from amadeus.audio.model import Analysis
from amadeus.director.decision import Decision
from amadeus.director.lightshow import LightshowDirector

NAME = "timecode"


class TimecodeDirector(LightshowDirector):
    name = NAME

    def decide(self, a: Analysis, i: int, history: list[Decision]) -> Decision:
        return dataclasses.replace(super().decide(a, i, history), source=NAME)
