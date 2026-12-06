"""The song's arc: which drops are the main ones, and how that shapes each phrase's look (lasers, energy)."""

from __future__ import annotations

import re
from pathlib import Path

from amadeus.audio.model import DROP_THRESHOLD, Analysis
from amadeus.director.decision import Decision, fmt_time

MAIN_DROP_SHARE = 0.92  # a drop with at least this share of the song's biggest drop energy is a main drop


SYNTH_LINE = 0.75  # separated synth notes per beat from which a phrase has a clear synth line


EARLY_SHARE = 0.2  # drops in the first 20% of a song hold back when an equally big drop follows later


def song_arc(a: Analysis) -> list[dict]:
    """Where each phrase sits in the song's dramaturgy, so the show saves its biggest weapons for the
    biggest moment: per phrase its energy relative to the song's biggest drop, and a role:
    main_drop, gentle_drop (an early or smaller drop: hold back), into_main (the build into a main drop),
    peak (the high-energy phrases right after a main drop), early (before the first main drop), other.
    A song without a real drop (amadeus/audio/form.py) builds to its last chorus instead: main_chorus, with the
    earlier choruses holding something back (early)."""
    ph = a.phrases
    energy = [0.55 * p.loudness_pct + 0.45 * p.low_pct for p in ph]
    drops = [i for i, p in enumerate(ph) if p.drop_score >= DROP_THRESHOLD]
    last_chorus = _last_chorus(a) if not drops else []
    main_level = max([energy[i] for i in drops or last_chorus] or [max(energy or [1.0])]) or 1.0
    early_end = EARLY_SHARE * a.duration
    mains = [
        i
        for i in drops
        if energy[i] >= MAIN_DROP_SHARE * main_level
        and not any(energy[j] > energy[i] + 8 for j in drops if j > i)
        # a drop early in the song, with an equally big one still to come, is not the moment to go all in
        and not (ph[i].start < early_end and any(energy[j] >= energy[i] - 5 for j in drops if j > i))
    ]
    if drops and not mains:
        mains = [max(drops, key=lambda i: energy[i])]
    mains = mains or last_chorus
    first_main = mains[0] if mains else len(ph)
    laser_song = bool(re.search(r"la[sz]er", Path(str(a.path)).stem, re.I))  # the track is ABOUT lasers
    out = []
    for i, p in enumerate(ph):
        rel = energy[i] / main_level
        if i in last_chorus:
            role = "main_chorus"
        elif i in mains:
            role = "main_drop"
        elif i in drops:
            role = "gentle_drop"
        elif i + 1 in mains:
            role = "into_main"
        elif any(m < i <= m + 2 for m in mains) and rel >= 0.9:
            role = "peak"
        elif i < first_main and (drops or p.start < EARLY_SHARE * a.duration):
            role = "early"  # (a track without drops is only "early" in its first part)
        else:
            role = "other"
        out.append(
            {
                "role": role,
                "energy": round(rel, 2),
                "laser_song": laser_song,
                "synth": round(synth_line(a, p), 2),
                "main_at": ph[first_main].start if first_main < len(ph) else None,
                "main": "last chorus" if last_chorus else "main drop",
            }
        )
    return out


def _last_chorus(a: Analysis) -> list[int]:
    """A song's last chorus: its last run of chorus phrases in a row."""
    ph = a.phrases
    choruses = [i for i, p in enumerate(ph) if p.part == "chorus"]
    if not choruses:
        return []
    k = choruses[-1]
    while k - 1 >= 0 and ph[k - 1].part == "chorus":
        k -= 1
    return list(range(k, choruses[-1] + 1))


def synth_line(a: Analysis, p) -> float:
    """Notes per beat of the separated synth/melody instrument in a phrase (0 without separation)."""
    if a.synth_notes is None:
        return 0.0
    t, s, _ = a.synth_notes
    sel = (t >= p.start) & (t < p.end) & (s > 0.25)
    beats = max((p.end - p.start) / (60.0 / max(a.bpm, 1.0)), 1.0)
    return float(sel.sum()) / beats


def arc_hint(arc: dict) -> str:
    main = arc.get("main", "main drop")
    when = f" (the {main} is at {fmt_time(arc['main_at'])})" if arc.get("main_at") else ""
    if arc.get("laser_song") and arc["role"] in ("early", "gentle_drop", "other"):
        return (
            "Song arc: build the show over the track; the lasers are the star of this track, so use them "
            "wherever the energy is up (not in the quiet edges)."
        )
    return {
        "main_drop": "Song arc: this is a MAIN drop, the song's biggest moment: go all in (the whole rig, big "
        "movement, lasers, maximum intensity).",
        "gentle_drop": f"Song arc: this is a GENTLE drop: only {arc['energy']:.0%} of the energy of the song's "
        f"biggest drop{when}. Hold back: no lasers, moderate movement, not the whole rig at once; "
        "save the full show for the main drop.",
        "main_chorus": "Song arc: the LAST CHORUS, the song's biggest moment (it has no drop): the whole rig, wide "
        "and open, maximum intensity, the light singing along with the band.",
        "into_main": f"Song arc: this phrase builds into the {main.upper()}. Build with flashing, pulsing light "
        "and accelerating rhythm rather than big movement; lasers may come in late in the build.",
        "peak": "Song arc: the peak right after the main drop: full energy is fine.",
        "early": f"Song arc: early in the song, before its first {main}{when}. Keep something in reserve: "
        "no lasers, moderate intensity; buildups use flashing light, not big movement.",
    }.get(arc["role"], "")


def laser_star(d: Decision, arc: dict, lasers, next_best=None) -> bool:
    """A track about lasers: lasers on wherever the energy is up (the model's next-best look, else a fan)."""
    if not (lasers and arc.get("laser_song")):
        return False
    if d.laser_look != "off":  # the laser sound is the star: the lasers play it
        if arc.get("synth", 0) >= SYNTH_LINE and d.laser_move != "melody":
            d.laser_move = "melody"
            return True
        return False
    if d.section in ("groove", "buildup", "drop", "chorus") and arc["energy"] >= 0.6:
        d.laser_look = (next_best("laser_look", {"off"}) if next_best else None) or "fan"
        if arc.get("synth", 0) >= SYNTH_LINE:
            d.laser_move = "melody"
        elif d.laser_move == "still":
            d.laser_move = (next_best("laser_move", {"still"}) if next_best else None) or "scan"
        return True
    return False


def apply_arc(d: Decision, arc: dict, lasers, groups, next_best=None) -> bool:
    """Restraint by the song's arc (safety net for both directors). Returns True if something changed."""
    changed = False
    if lasers and d.laser_move == "melody" and arc.get("synth", 0) < 0.3:  # nothing to play: lasers would be dark
        d.laser_move, changed = (next_best("laser_move", {"melody", "still"}) if next_best else None) or "scan", True
    role = arc["role"]
    laser_ok = role in ("main_drop", "main_chorus", "into_main", "peak")
    if arc.get("laser_song"):  # a track about lasers: they are the star, everywhere but the quiet edges
        laser_ok = d.section not in ("intro", "outro") and arc["energy"] >= 0.3
    if lasers and d.laser_look != "off" and not laser_ok:
        d.laser_look, changed = "off", True  # lasers only where the song really needs them
    if d.screen == "psychedelic" and role not in ("main_drop", "main_chorus", "peak"):
        d.screen, changed = "figure", True  # the full-on visuals are for the biggest moments
    elif role == "main_drop" and d.source == "rules" and d.screen != "off":
        d.screen = "psychedelic"
    if d.fog == "burst" and role not in ("main_drop", "main_chorus"):
        d.fog, changed = "medium" if role in ("gentle_drop", "early") else "heavy", True  # blasts: big drops only
    if d.fog == "heavy" and role in ("gentle_drop", "early"):
        d.fog, changed = "medium", True
    if role in ("gentle_drop", "early"):
        if d.intensity > 2:
            d.intensity, changed = 2, True
        if d.movement == "ballyhoo":
            d.movement, changed = "step_on_beat", True
        multi = groups and len(groups) > 1
        if multi and d.grouping == "unison":
            d.grouping, changed = "split", True
        if multi and role == "gentle_drop" and d.layer_split == "none":
            d.layer_split, changed = "alternate", True
    if d.section == "buildup":  # flashing, pulsing light builds better than big movement
        if d.head_light in ("steady", "breathe"):
            d.head_light, changed = "pulse", True
        if d.movement in ("ballyhoo", "figure8", "circle", "rose", "knot"):
            d.movement, changed = "nod", True
    # the tilt wave, the pour, the zigzag, the interleave and randomly pulsing heads: for medium and intense
    # moments, not calm ones
    calm = d.section in ("intro", "breakdown", "bridge", "outro") or d.intensity < 1
    if calm and d.movement in ("tilt_wave", "pour", "zigzag", "interleave"):
        d.movement, changed = "nod", True
    # the bed (a flat sheet of beams, slowly waving) is gentle: the song's biggest moments and its builds play
    # something livelier (the scissor: not per beat, so a calm genre keeps its calm). Where the bed plays, the whole
    # rig is one sheet of thin, open, steady beams
    big = role in ("main_drop", "main_chorus") or (d.section == "drop" and d.intensity >= 3)
    if d.movement == "bed" and big:
        d.movement, changed = "scissor", True
    elif d.movement == "bed" and d.section == "buildup":
        d.movement, changed = "nod", True
    if d.movement == "bed":
        want = {
            "head_light": d.head_light if d.head_light == "breathe" else "steady",
            "grouping": "unison",
            "layer_split": "none",
            "beam_fx": "open",
        }
        for key, value in want.items():
            if getattr(d, key) != value:
                setattr(d, key, value)
                changed = True
    if calm and d.head_light == "random":
        d.head_light, changed = "breathe", True
    # a strobe is for real energy
    if d.head_light in ("strobe", "hammer") and (calm or role in ("gentle_drop", "early")):
        d.head_light, changed = ("steady" if calm else "beat"), True
    if role in ("main_drop", "main_chorus") and d.intensity < 3:
        d.intensity, changed = 3, True
    return changed
