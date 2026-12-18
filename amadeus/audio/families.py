"""Sound families: which Discogs styles a genre's sound is, and which ones it is mistaken for. EffNet-Discogs judges
about two seconds of the mix at a time against 400 styles (amadeus/audio/instruments.py); a family's facts are

- **<name>**: the family's probability, on average over the track;
- **<name>_lead**: the share of the judgements where the family outweighs its rivals together.

A genre heard by its sound is an entry in SOUNDS (and a rule in its own module or genre.py that says how much of
it, at which tempo, makes the genre). The model knows far more than the club genres: about 110 of its styles are
from Africa, Latin America, the Caribbean, Asia and Europe's folk and pop (Highlife, Soukous, Bollywood, K-pop,
Schlager, Forró, Norteño …), so a new world genre often needs no new model, only its family.
"""

from __future__ import annotations

import numpy as np


def judge(styles: np.ndarray, names: list[str], name: str, family: tuple[str, ...], rivals: tuple[str, ...]) -> dict:
    """From the style probabilities per judgement ((n, 400)): {name, name_lead}. Styles the model doesn't know are
    left out."""
    mass = styles[:, [names.index(c) for c in family if c in names]].sum(1)
    rival = styles[:, [names.index(c) for c in rivals if c in names]].sum(1)
    return {name: round(float(mass.mean()), 2), f"{name}_lead": round(float((mass > rival).mean()), 2)}


# What Afrobeats and amapiano are mistaken for: Latin and Caribbean grooves, hip-hop and R&B, house
AFRO_RIVALS = ("Latin---Reggaeton", "Latin---Cumbia", "Latin---Salsa", "Latin---Merengue", "Latin---Afro-Cuban",
               "Latin---Samba", "Reggae---Dancehall", "Reggae---Reggae", "Reggae---Ragga", "Reggae---Soca",
               "Electronic---Moombahton", "Electronic---Tropical House", "Hip Hop---Trap", "Hip Hop---Pop Rap",
               "Funk / Soul---Contemporary R&B", "Funk / Soul---Neo Soul", "Electronic---Deep House",
               "Electronic---House", "Electronic---Tech House")  # fmt: skip

SOUNDS: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    # West and Central Africa's sound: highlife's guitars, soukous, afrobeat's band, "African" (most Afropop)
    "afro": (("Folk, World, & Country---African", "Folk, World, & Country---Highlife",
              "Folk, World, & Country---Soukous", "Funk / Soul---Afrobeat", "Jazz---Afrobeat"), AFRO_RIVALS),
}  # fmt: skip


def facts(styles: np.ndarray, names: list[str]) -> dict:
    """Every family in SOUNDS, judged."""
    out: dict = {}
    for name, (family, rivals) in SOUNDS.items():
        out.update(judge(styles, names, name, family, rivals))
    return out
