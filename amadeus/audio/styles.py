"""The genre the whole sound reads as: EffNet-Discogs' 400 styles (amadeus/audio/instruments.py) added up per genre of
ours. The genres with a sound that nothing else has (hardstyle, disco, cumbia …) have rules of their own, asked first
(genre.py); this names the rest, where only the tempo was left to go by (pop came out as house or cinematic).

- **reads_as**: the genre with the most of the sound, on average over the track ("" for one we have no show for);
- **reads_lead**: how many times as much as the next one.

Measured on 303 tracks with a known genre: 72 of 88 house tracks read as house, 18 of 20 hardstyle, 15 of 42 pop.
Techno mostly reads as house, its neighbour.
"""

from __future__ import annotations

from functools import cache

import numpy as np

SURE_LEAD = 1.5  # less than this ahead of the next genre: can't tell
ELECTRONIC = {
    "house": ("House", "Deep House", "Tech House", "Progressive House", "Electro House", "Garage House", "Acid House",
              "Tribal House", "Euro House", "Italo House", "Hip-House", "Ghetto House", "UK Garage", "Bassline",
              "Speed Garage", "Tropical House"),
    "techno": ("Techno", "Minimal", "Minimal Techno", "Dub Techno", "Hard Techno", "Acid", "Schranz"),
    "trance": ("Trance", "Progressive Trance", "Hard Trance", "Tech Trance"),
    "psytrance": ("Psy-Trance", "Goa Trance"),
    "dnb": ("Drum n Bass", "Jungle", "Breakcore", "Halftime"),
    "dubstep": ("Dubstep",),
    "hardstyle": ("Hardstyle", "Jumpstyle"),
    "hardcore": ("Hardcore", "Gabber", "Happy Hardcore", "Speedcore"),
    "disco": ("Disco", "Italo-Disco", "Nu-Disco", "Hi NRG"),
    "ambient": ("Ambient", "Dark Ambient", "Drone"),
    "chill": ("Downtempo", "Trip Hop", "Chillwave", "Future Jazz"),
    "pop": ("Synth-pop", "Europop", "Eurodance", "Dance-pop"),
}  # fmt: skip
STYLE = {
    "Funk / Soul---Disco": "disco", "Funk / Soul---Contemporary R&B": "rnb", "Funk / Soul---Neo Soul": "rnb",
    "Hip Hop---RnB/Swing": "rnb", "Latin---Reggaeton": "reggaeton", "Latin---Cumbia": "cumbia",
    "Rock---Pop Rock": "pop", "Rock---Soft Rock": "pop",
}  # fmt: skip
FAMILY = {"Hip Hop": "hiphop", "Funk / Soul": "funk", "Jazz": "jazz", "Latin": "latin", "Pop": "pop",
          "Classical": "classical", "Rock": "rock", "Stage & Screen": "cinematic"}  # fmt: skip


def genre_of(style: str) -> str | None:
    """Our genre for a Discogs style; "" for a family we have no show for (reggae, folk, blues …), None for an
    electronic style that says nothing (Experimental, Electro)."""
    if style in STYLE:
        return STYLE[style]
    family, _, name = style.partition("---")
    if family == "Electronic":
        return next((g for g, names in ELECTRONIC.items() if name in names), None)
    if family == "Rock" and "Metal" in name:
        return "metal"
    return FAMILY.get(family, "")


@cache
def _table(names: tuple[str, ...]) -> tuple[list[str], np.ndarray]:
    of = [genre_of(n) for n in names]
    genres = sorted({g for g in of if g is not None})
    return genres, np.array([[g == mine for g in of] for mine in genres], dtype=np.float32)


def facts(styles: np.ndarray, names: list[str]) -> dict:
    """From the style probabilities per judgement ((n, 400))."""
    genres, table = _table(tuple(names))
    mass = table @ styles.mean(axis=0)
    first, second = np.argsort(-mass)[:2]
    return {"reads_as": genres[first], "reads_lead": round(float(mass[first] / max(mass[second], 1e-6)), 2)}
