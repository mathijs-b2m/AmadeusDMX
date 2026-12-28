"""The choreography: how a song is lit, in layers, the way a timecode show is programmed on a desk (the rules;
an AI choreographer comes later and answers the same questions).

A desk programmer doesn't hit every note. They set a **base look** (which groups glow, how bright, in what colour,
fading in and out), run a **rhythm** on top (a chase across groups, in time with the tempo, faster as it builds),
and keep **hits** for what matters: the hook, the snare when it's loud, the drop. Groups play together, never one
fixture on its own. Here:

- **roles**, once for the whole song: the washes (PARs, bars, wash heads) carry the base; the narrowest heads
  (beams, spots) play the rhythm and the hits. A rig of beams only gives its biggest family the base; a rig of
  washes only plays the hits over its own base. The hit lights are split into **groups**: mirrored pairs from the
  outside in (each group lights both sides of the stage at once), at most four;
- **bar by bar, from the music**: each bar's energy (`bar_energy`: how loud it is against the song's loud level,
  how many parts play in it, a little of its rank) sets how bright
  the washes are (the first glows while music sounds, the others fade in one by one as it grows: quiet music is
  nearly dark), and the base fades slowly, over phrases, never with the kick. The section the bar is in
  (amadeus/director/lightshow.py names them) only nudges it: a drop a little brighter, a breakdown a little
  darker, a build rising through itself;
- **landings**: where the energy jumps (a drop arriving, whatever the section is called), the whole rig hits white
  on the downbeat and the base snaps on. The four bars before it **build**: the chase speeds up (quarters,
  eighths, sixteenths) and the last bar is a riser of white flashes while the base dips away under it, so the
  landing has contrast;
- **the melody** plays on the groups in the bars where it is what you hear: a riff or hook that fills the bar,
  or a line with no steady kick under it, or any melody once the music is loud; soft (held, let go slowly) when
  it's quiet. Otherwise the beams **chase** across the groups in time (half notes when it's quiet, quarters,
  eighths when it's loud): while music sounds, the hit lights never stand still;
- **the drums**: the kick bumps the washes only at the climax (elsewhere they fade, never pump); once it's loud
  the snare flashes the beams white.

**The feel** (0 tranquil … 1 epic, the song's dial or heard: engine/timecode.py) paces music with a groove: tranquil,
the chase steps every half bar (a step a bar when quiet), the drums stay off the rig, builds have no riser and the
sections' names (a drop, a build) are ignored; at the middle the chase steps on the beat and the drums play in the
biggest bars only; epic is everything above, as written for the club.

Decisions that would flip from bar to bar (the melody or the chase) follow the majority of the bars around them.

The melody gets its lights only where it is **obvious**: one instrument (or the voice) clearly carries a line that
fills the bar and comes back (a motif), well ahead of the other parts, for at least two bars. Everywhere else the
rig plays together.

**Calm** music (a film score, classical, ambient: no groove to play) is lit differently: no landings, risers,
stabs, snare or kick, no strobes. The base builds very gently (over many bars), the colours change slowly (over a
few bars), and instead of a chase and the melody's accents the hit lights' mirrored groups **take over** from each
other: one leads, lit up slowly and dimmed slowly, its neighbours joining as the music swells (all at its peak).
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from amadeus.timecode.score import Score

DB_RANGE = 18.0  # a bar this many dB under the song's loud level has no loudness energy left
AUDIBLE_DB = 40.0  # …and this far under it, no music to play
WEIGHTS = (0.75, 0.1, 0.15)  # the energy: loudness, how many parts play, rank among the bars
PART_LANES = {"kick": 2, "snare": 1, "bass": 2, "lead": 3, "vocal": 2}  # a part plays in a bar with this many notes
WASH_TOP = 0.85  # a wash family at its fullest (under full: a landing's hit stands out)
GLOW = 0.1  # while music sounds the first wash family glows at least this much; the quiet is otherwise dark
JOIN = 0.85  # the wash families join one by one as the energy rises: the last at this energy…
JOIN_SPAN = 0.35  # …each fading from dark to full over this much more energy
RISE_PER_BAR = 0.25  # the base fades slowly, over phrases: up at most this much a bar (dark to full in ~4 bars)…
FALL_PER_BAR = 0.2  # …and down at most this much (a landing snaps on)
JUMP = 0.2  # a bar this much more energetic than the one before it (and at least LAND_FROM) is a landing
LAND_FROM = 0.55
SECTION_JUMP = 0.12  # (at the start of a section named a drop, a smaller jump will do)
LAND_GAP_BARS = 8  # landings at least this far apart
BUILD_BARS = 4  # the bars before a landing build into it
BUILD_STEPS = {4: 1.0, 3: 1.0, 2: 0.5, 1: 0.25}  # the chase's step (beats) by bars to the landing
BIAS = {
    "drop": 0.08,
    "breakdown": -0.08,
    "intro": -0.05,
    "outro": -0.05,
    "chorus": 0.05,
    "verse": -0.03,
    "bridge": -0.05,
}  # what the section's name adds
BUILD_RISE = 0.15  # a section named a build rises through itself by this
QUIET = 0.3  # below this energy: no chase
LOUD = 0.6  # from this: the chase in eighths
SNARE_FROM = 0.65  # from this: the snare flashes the beams white
TUTTI = 0.75  # from this: the heads swap pictures, the strobes play
SOFT = 0.45  # below this the melody is soft
MELODY_COVER = 0.12  # a melody that fills this much of a bar can be played (when nothing steady runs under it)…
MELODY_FILLS = 0.25  # …and one that fills this much is played anyway (a riff, the hook)
STEADY_KICK = 2  # kicks in a bar that make a steady beat under the melody
MAX_GROUPS = 4
LEAD_GROUPS = 2  # the main character plays in at most this many groups of its own
MIRROR_TOL = 0.06  # a light's mirror image stands within this (share of the stage) of the mirrored place
NARROW_DEG = 8.0  # heads this narrow (their tightest beam) play the hits…
NARROW_SPAN = 1.5  # …and any within this much of the narrowest head's; wider ones carry the base
VOICE_WEIGHT = 1.3
OBVIOUS_LEAD = 1.5  # an obvious melody fills its bar at least this many times more than the next part…
MOTIF_SHARE = 0.5  # …with at least this share of its notes in a motif (a line that comes back)…
MIN_MELODY_BARS = 2  # …for at least this many bars in a row
CALM_RISE_PER_BAR = 0.06  # calm music: the base builds very gently (dark to full in ~14 bars)…
CALM_FALL_PER_BAR = 0.08  # …and falls as gently
# the feel (0 tranquil … 1 epic) of music with a groove: a sung ballad at 90 BPM is not a club track at full force.
# Under each feel the chase steps this many times slower (tranquil: the beams step every half bar, not every eighth)
FEEL_SLOWER = ((1 / 3, 4.0), (2 / 3, 2.0))
MAX_STEP = 4.0  # (no chase slower than a step a bar)
DRUMS_FEEL = (0.25, 1.0)  # the kick pumps the washes and the snare flashes the beams in the song's biggest bars: in
# none of them at the first feel, a growing share up to all of them at the second (as written for the club)
RISER_FEEL = 1 / 3  # a riser of eighths into a landing from this feel
NAMES_FEEL = 2 / 3  # under this feel the sections' names (a drop, a build) don't nudge the energy: a song's parts
# were named by a director that may have read it as a club track
QUIET_LAND_GAP = 16  # under NAMES_FEEL landings at least this many bars apart (the big moments only)
KINDS = ("intro", "groove", "buildup", "drop", "breakdown", "outro", "verse", "chorus", "bridge")  # (the last: a
# song's parts, amadeus/director/timecode.py)


@dataclass
class Roles:
    wash: list[int]  # families that carry the base
    beams: list[int]  # families that play the rhythm and the hits
    groups: list[list[str]]  # the hit lights in groups: mirrored pairs from the outside in, element ids
    pitch_range: tuple[float, float] = (0.0, 1.0)  # the melody's notes (5th..95th percentile)
    white: list[int] = field(default_factory=list)  # wash families that can only show white (they join last)
    lead: list[int] = field(default_factory=list)  # the main character's groups (indices into groups), first
    featured: list[str] = field(default_factory=list)  # the lights the show features: the main character's, else the
    # wide profile heads' (they project: timecode/projection.py)


@dataclass
class Part:
    """One bar's layers."""

    start: float
    end: float
    rank: float  # the bar's energy (0..1)
    name: str  # the section it is in, as the plan names it
    kind: str = ""  # …as one of KINDS
    level: float = 0.5  # the base's level (its brightest family's)
    base: list[int] = field(default_factory=list)  # wash families that glow
    levels: list[float] = field(default_factory=list)  # each wash family's level at the bar's end (Roles.wash order)
    fade_s: float = 0.0  # how long the base takes to come in (0: snaps, a drop)
    layers: bool = False  # the base's families join one by one (a build)
    fade_out: bool = False  # the base fades out over the section (an outro)
    chase: list[float] = field(default_factory=list)  # the chase's step in beats, per quarter of the section
    wave: bool = False  # calm music: the hit lights' groups swell one after another, slowly
    melody: str = ""  # the lane played on the groups
    soft: bool = False  # the melody held and let go slowly
    kick: bool = False  # the kick bumps the base (at the climax only)
    snare: bool = False  # the snare flashes the beams white
    riser: bool = False  # the last bar flashes into the drop
    hit_start: bool = False  # the whole rig hits on its first beat
    tutti: bool = False  # a climax (the heads swap pictures, the strobes play)


def _cover(score: Score, lane: str, a: float, b: float) -> float:
    """How much of the section a lane fills: the time its notes ring (each until the next one), by how loud."""
    l_ = score.lanes.get(lane)
    if l_ is None:
        return 0.0
    k = l_.between(a, b)
    if not len(k):
        return 0.0
    t = l_.t[k]
    ring = np.minimum(l_.dur[k], np.r_[np.diff(t), b - t[-1]])
    return float(np.sum(ring * l_.vel[k])) / max(b - a, 1e-6)


def mirrored_groups(
    units: list[list[str]],
    most: int = MAX_GROUPS,
    x_of: dict[str, float] | None = None,
    families: list[list[list[str]]] | None = None,
) -> list[list[str]]:
    """Blocks → groups of mirrored pairs from the outside in, merged neighbour by neighbour down to `most`.

    With `x_of` and `families` (each family's blocks), a block is paired with the block of its own family that
    stands where it would stand mirrored about that family's middle: a light and its mirror image always play
    together, however the families line up; a block with no mirror image (the middle one, a stray) is alone.
    Without them, blocks left to right are paired by count, outside in."""
    if x_of is None or families is None:
        n = len(units)
        pairs = [units[k] + (units[n - 1 - k] if n - 1 - k != k else []) for k in range((n + 1) // 2)]
    else:

        def at(u):
            return float(np.mean([x_of[i] for i in u]))

        found: list[tuple[float, list[str]]] = []
        for fam in families:
            fam = [u for u in fam if u]
            if not fam:
                continue
            xs = [at(u) for u in fam]
            mid = (min(xs) + max(xs)) / 2
            free = set(range(len(fam)))
            for k in sorted(free, key=lambda k: -abs(xs[k] - mid)):
                if k not in free:
                    continue
                free.discard(k)
                want = 2 * mid - xs[k]
                mate = min(free, key=lambda j: abs(xs[j] - want), default=None)
                if mate is not None and abs(xs[mate] - want) <= MIRROR_TOL and (xs[mate] - mid) * (xs[k] - mid) <= 0:
                    free.discard(mate)
                    found.append((abs(xs[k] - mid), sorted(fam[k] + fam[mate], key=lambda i: x_of[i])))
                else:
                    found.append((abs(xs[k] - mid), list(fam[k])))
        found.sort(key=lambda p: -p[0])  # from the outside in
        pairs = [p for _, p in found]
    if len(pairs) <= most:
        return pairs
    cut = np.linspace(0, len(pairs), most + 1).round().astype(int)
    return [[eid for pair in pairs[a:b] for eid in pair] for a, b in zip(cut, cut[1:])]


def roles(score: Score, families: list[dict], x_of: dict[str, float], lead: set[str] = frozenset()) -> Roles:
    """Who carries the base and who plays: for the whole song. `lead`: the main character's lights (the rig marks a
    group of heads, rig/group_settings.py): they always play, never only carry the base, in groups of their own
    that come first: the melody is theirs and calm music's waves are led by them. A rig that marks nobody features its
    wide profile heads (gobos, a prism: `projects`), which the base would waste on a plain glow: their mirrored pairs
    play along with the other hit lights' groups, which keep every turn they had."""
    real = [k for k, f in enumerate(families) if not f.get("line")]
    if not real:
        return Roles([], [], [])
    size = {k: sum(len(u) for u in families[k]["units"]) for k in real}
    heads = [k for k in real if families[k]["kind"] == "head"]
    leads = [k for k in heads if any(i in lead for u in families[k]["units"] for i in u)]
    narrowest = min((families[k].get("beam_min", 25.0) for k in heads), default=25.0)
    # the hit lights: the narrowest heads (beams, spots); the wider heads and everything else carry the base
    beams = [k for k in heads if families[k].get("beam_min", 25.0) <= max(NARROW_DEG, NARROW_SPAN * narrowest)]
    profiles = [k for k in heads if families[k].get("projects") and k not in beams]
    marked = bool(leads)
    if marked:  # (somebody else is the main character: the profiles play beside them)
        beams += [k for k in profiles if k not in leads]
        featured = leads
    else:
        leads = featured = profiles
    wash = [k for k in real if k not in beams and k not in leads]
    if not wash and any(k not in beams for k in leads):  # (only the main character was wide: it carries the base
        wash = [k for k in leads if k not in beams]  # too, and plays over it; the beams stay beams)
    beams += [k for k in leads if k not in beams]
    if not wash:  # beams only: the biggest family carries the base
        wash = [max(beams, key=lambda k: size[k])]
        beams = [k for k in beams if k not in wash or k in leads] or list(wash)
    if not beams:  # no heads: the washes play the hits over their own base
        beams = list(wash)
    # the order they join in: colour first (the quiet parts are coloured, with room left for the heads), white-only
    # lights (tungsten PARs, white LEDs) last, near the peaks (and in every stab and landing); then the floor first
    wash.sort(key=lambda k: (bool(families[k].get("white")), not families[k]["floor"], families[k]["kind"] == "head",
                             -size[k]))  # fmt: skip

    def line(fams):
        return sorted((u for k in fams for u in families[k]["units"]), key=lambda u: np.mean([x_of[i] for i in u]))

    units, playing = line(beams), beams
    if sum(len(u) for u in units) < 4:  # too few to make groups of: the whole rig
        units, playing = line(real), real
    p = np.zeros(0)
    for lane in ("lead", "vocal", "bass"):
        if lane in score.lanes and len(score.lanes[lane]):
            p = np.concatenate([p, score.lanes[lane].pitch])
    rng = (float(np.percentile(p, 5)), float(np.percentile(p, 95))) if len(p) else (0.0, 1.0)
    white = [k for k in wash if families[k].get("white")]
    fam_units = [[u for u in families[k]["units"] if all(i in x_of for i in u)] for k in playing]
    leading = [k for k in playing if k in leads]
    stars = [i for k in featured for u in families[k]["units"] for i in u if i in x_of]
    others = [k for k in playing if k not in leads]
    if not leading or not others or (not marked and sum(len(u) for u in line(others)) < 4):
        return Roles(wash, beams, mirrored_groups(units, x_of=x_of, families=fam_units), rng, white, featured=stars)
    if not marked:  # the profiles join the others' groups, a mirrored pair in each in turn
        mine = [fam_units[playing.index(k)] for k in leading]
        pairs = mirrored_groups(line(leading), most=LEAD_GROUPS, x_of=x_of, families=mine)
        rest = [fam_units[playing.index(k)] for k in others]
        groups = mirrored_groups(line(others), x_of=x_of, families=rest)
        n = max(len(groups), len(pairs))
        groups = [
            list(dict.fromkeys(g + [i for q in range(k, n, len(groups)) for i in pairs[q % len(pairs)]]))
            for k, g in enumerate(groups)
        ]
        return Roles(wash, beams, groups, rng, white, featured=stars)
    # the main character in its own groups (mirrored pairs), first; the others as ever
    mine = [fam_units[playing.index(k)] for k in leading]
    rest = [fam_units[playing.index(k)] for k in playing if k not in leads]
    lead_groups = mirrored_groups(line(leading), most=LEAD_GROUPS, x_of=x_of, families=mine)
    others = mirrored_groups(line([k for k in playing if k not in leads]), x_of=x_of, families=rest)
    return Roles(wash, beams, lead_groups + others, rng, white, list(range(len(lead_groups))), stars)


def own_cues(cues: list[dict], featured: list[str]) -> list[dict]:
    """The featured lights' share of every cue as a cue of its own: they play in more groups than the others, and a
    cue cut short for their next hit must not cut the others short."""
    mine = set(featured)
    out = []
    for c in cues:
        a, b = [i for i in c["ids"] if i in mine], [i for i in c["ids"] if i not in mine]
        out += [{**c, "ids": ids} for ids in (b, a)] if a and b else [c]
    return out


def kind_of(name: str) -> str:
    return name if name in KINDS else "groove"


def bar_energy(
    bands_db: np.ndarray, fps: float, edges: np.ndarray, score: Score | None = None
) -> tuple[np.ndarray, np.ndarray]:
    """Per bar (between `edges`): its energy 0..1, and whether music sounds in it at all.

    The energy is mostly **how loud** the bar is against the song's loud level (in dB: a compressed rock song that
    is loud from start to end reads as loud, not as "average"), then **how many parts play** in it (the drums, the
    bass, the melody, a voice: the structure, where the loudness hardly changes), and a little of its rank among
    the song's bars (which of two near-equal bars is the bigger)."""
    loud = np.array([
        float(np.mean(bands_db[int(a * fps) : max(int(b * fps), int(a * fps) + 1)])) if int(a * fps) < len(bands_db)
        else -120.0
        for a, b in zip(edges, edges[1:])
    ])  # fmt: skip
    if not len(loud):
        return loud, loud.astype(bool)
    top = float(np.percentile(loud, 95))
    absolute = np.clip(1 + (loud - top) / DB_RANGE, 0, 1)
    rank = np.array([float(np.mean(loud <= v)) for v in loud])
    parts = np.zeros(len(loud))
    if score is not None:
        for lane, need in PART_LANES.items():
            L = score.lanes.get(lane)
            if L is None:
                continue
            parts += np.array([len(L.between(a, b)) >= need for a, b in zip(edges, edges[1:])], float)
        parts /= len(PART_LANES)
    energy = WEIGHTS[0] * absolute + WEIGHTS[1] * parts + WEIGHTS[2] * rank
    return np.clip(energy, 0, 1), loud > top - AUDIBLE_DB


def wash_level(e: float, j: int, n: int, audible: bool = True) -> float:
    """Wash family `j` of `n` at energy `e`: the first glows as soon as music sounds, the others join one by one
    as it rises and fade from dark to full over JOIN_SPAN; quiet music leaves the washes nearly dark."""
    at = 0.1 + (JOIN - 0.1) * j / max(n - 1, 1) if n > 1 else 0.1
    x = float(np.clip((e - at) / JOIN_SPAN, 0, 1))
    lv = WASH_TOP * x * x * (3 - 2 * x)  # (eased: a fade, not a ramp)
    return max(lv, GLOW) if j == 0 and audible else lv


def _motif_share(score: Score, lane: str, a: float, b: float) -> float:
    l_ = score.lanes.get(lane)
    if l_ is None or not len(l_.motif):
        return 0.0
    k = l_.between(a, b)
    return float(np.mean(l_.motif[k] >= 0)) if len(k) else 0.0


def _runs_at_least(xs: list, n: int) -> list:
    """Runs of the same non-empty value shorter than `n` emptied."""
    out = list(xs)
    k = 0
    while k < len(xs):
        j = k
        while j < len(xs) and xs[j] == xs[k]:
            j += 1
        if xs[k] and j - k < n:
            out[k:j] = [""] * (j - k)
        k = j
    return out


def _majority(xs: list, w: int = 1) -> list:
    out = []
    for k in range(len(xs)):
        window = xs[max(0, k - w) : k + w + 1]
        out.append(max(set(window), key=lambda v: (window.count(v), v == xs[k])))
    return out


def slower(feel: float | None) -> float:
    """How many times slower the chase steps at this feel (None: as written for the club)."""
    if feel is None:
        return 1.0
    return next((x for top, x in FEEL_SLOWER if feel < top), 1.0)


def drum_share(feel: float | None) -> float:
    """The share of the song's bars (its biggest) where the drums play on the rig, at this feel."""
    if feel is None:
        return 1.0
    return float(np.clip((feel - DRUMS_FEEL[0]) / (DRUMS_FEEL[1] - DRUMS_FEEL[0]), 0.0, 1.0))


def parts(
    score: Score,
    r: Roles,
    sections: list[tuple[float, float, str]],
    edges: np.ndarray,
    energy: np.ndarray,
    audible: np.ndarray | None = None,
    calm: bool = False,
    feel: float | None = None,
) -> list[Part]:
    """Per bar (between `edges`, `energy` each): its layers. `sections` (start, end, name): the plan's, a nudge.
    `audible`: whether music sounds in the bar (while it does, the hit lights always play something). `calm`:
    music without a groove (a film score): gentle builds, slow waves, no hits. `feel` (music with a groove, 0
    tranquil … 1 epic; None: epic): how fast the chase steps, in how many of the biggest bars the drums play on
    the rig, whether builds end in a riser."""
    slow = slower(None if calm else feel)
    named = calm or feel is None or feel >= NAMES_FEEL
    audible = np.ones(len(edges) - 1, bool) if audible is None else np.asarray(audible, bool)
    n = len(edges) - 1
    starts = [a for a, _, _ in sections]

    def section_of(t):
        k = max(0, int(np.searchsorted(starts, t + 1e-3, side="right")) - 1)
        return sections[k] if sections else (0.0, float(edges[-1]), "groove")

    e = np.zeros(n)
    names = []
    first_of_section = []
    for b in range(n):
        a_, z_, name = section_of(edges[b])
        kind = kind_of(name)
        names.append(name)
        first_of_section.append(abs(edges[b] - a_) < 1e-3 or b == 0)
        rise = BUILD_RISE * (edges[b] - a_) / max(z_ - a_, 1e-6) if kind == "buildup" else 0.0
        e[b] = float(np.clip(energy[b] + (BIAS.get(kind, 0.0) + rise if named and not calm else 0.0), 0, 1))
    # landings: where the energy jumps; the biggest jumps first, kept apart (a stop-start passage's small jumps
    # don't take the place of the slam after its silence)
    jumps = []
    for b in range(1, n):
        before = min(e[b - 1], float(np.mean(e[max(b - 2, 0) : b])))  # (a single quiet bar before it will do)
        need = SECTION_JUMP if named and first_of_section[b] and kind_of(names[b]) == "drop" else JUMP
        if e[b] - before >= need and e[b] >= LAND_FROM:
            jumps.append((e[b] - before, b))
    hits: list[int] = []
    land_gap = LAND_GAP_BARS if named else QUIET_LAND_GAP
    for _, b in sorted(jumps, reverse=True) if not calm else ():
        if all(abs(b - h) >= land_gap for h in hits):
            hits.append(b)
    hits.sort()
    to_land = {}
    for h in hits:
        for k in range(1, BUILD_BARS + 1):
            if h - k >= 0 and h - k not in hits:
                to_land.setdefault(h - k, k)
    nw = max(len(r.wash), 1)
    # the melody per bar: the one that fills it most (a voice a little more, the bass only when nothing else), and
    # only where it is obvious
    melody = []
    for b in range(n):
        a_, z_ = edges[b], edges[b + 1]

        def fills(x, a_=a_, z_=z_):
            return (x != "bass", _cover(score, x, a_, z_) * (VOICE_WEIGHT if x == "vocal" else 1.0))

        ranked = sorted(("vocal", "lead", "bass"), key=fills, reverse=True)
        best = ranked[0]
        cover = _cover(score, best, a_, z_)
        nxt = max((_cover(score, x, a_, z_) for x in ranked[1:]), default=0.0)
        kicks = len(score.lanes["kick"].between(a_, z_)) if "kick" in score.lanes else 0
        exposed = kicks < STEADY_KICK or e[b] >= LOUD + 0.05
        plays = cover >= MELODY_FILLS or (cover >= MELODY_COVER and exposed and not calm)
        L = score.lanes.get(best)
        obvious = L is not None and cover >= OBVIOUS_LEAD * nxt and _motif_share(score, best, a_, z_) >= MOTIF_SHARE
        melody.append(best if plays and obvious and b not in to_land else "")
    melody = _runs_at_least(_majority(melody), MIN_MELODY_BARS)
    # the drums play in the song's biggest bars only, as many as the feel asks for
    drums_from = 1.0 - drum_share(None if calm else feel)
    big = np.array([float(np.mean(e <= x)) for x in e]) if n else e
    out = []
    was = [0.0] * len(r.wash)
    for b in range(n):
        a_, z_ = float(edges[b]), float(edges[b + 1])
        p = Part(a_, z_, float(e[b]), names[b], kind_of(names[b]))
        k = to_land.get(b)
        target = [wash_level(e[b], j, nw, bool(audible[b])) for j in range(len(r.wash))]
        if b in hits:  # a landing snaps the colour on (the white ones only as far as the music asks: the stab on
            # the downbeat lights them all)
            p.hit_start, p.fade_s = True, 0.0
            now = [x if f in r.white else max(x, WASH_TOP * min(1.0, e[b] + 0.2)) for f, x in zip(r.wash, target)]
        else:  # slow fades: towards the music, a phrase at a time
            p.fade_s = z_ - a_
            up, down = (CALM_RISE_PER_BAR, CALM_FALL_PER_BAR) if calm else (RISE_PER_BAR, FALL_PER_BAR)
            now = [min(w + up, x) if x > w else max(w - down, x) for w, x in zip(was, target)]
        was = now
        p.levels = [round(float(x), 3) for x in now]
        p.base = [f for f, x in zip(r.wash, now) if x > 0.01]
        p.level = max(now, default=0.0)
        if calm:  # calm music: whenever it plays, melody or not, the groups take over from each other slowly
            p.wave = bool(audible[b])
        elif k is not None:  # building into a landing: the beams' chase speeds up (the base follows the music)
            # (quiet music builds slowly: no faster than the beat, and no riser)
            step = min(BUILD_STEPS[k] * slow, MAX_STEP)
            p.chase = [step if e[b] >= QUIET else max(step, 1.0)]
            p.riser = k == 1 and e[b] >= QUIET and (feel is None or feel >= RISER_FEEL)
        elif not melody[b] and audible[b]:  # music plays: the hit lights never stand still
            p.chase = [min((0.5 if e[b] >= LOUD else 1.0 if e[b] >= QUIET else 2.0) * slow, MAX_STEP)]
        p.melody = melody[b]
        p.soft = calm or e[b] < SOFT
        if calm:
            out.append(p)
            continue
        kicks = score.lanes["kick"].between(a_, z_) if "kick" in score.lanes else []
        drums = drums_from <= 0.0 or (drums_from < 1.0 and big[b] > drums_from)
        p.kick = drums and len(kicks) > 0 and e[b] >= TUTTI  # (only at the climax: elsewhere the washes fade)
        p.snare = (
            drums and e[b] >= SNARE_FROM and "snare" in score.lanes and len(score.lanes["snare"].between(a_, z_)) > 0
        )
        p.tutti = drums and e[b] >= TUTTI
        out.append(p)
    return out
