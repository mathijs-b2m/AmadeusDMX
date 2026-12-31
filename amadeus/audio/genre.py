"""A track's genre, in one word, so the show can be chosen by it ("cinematic" gets a program of its own).

From strong to weak:
1. your choice (`amadeus genre TRACK GENRE`, or the Mac app), kept in config/genres.json;
2. the Decisions API: given the artist and the title, it picks one of GENRES (it knows Boris Brejcha plays
   techno and Hans Zimmer writes film scores). Used when there is an OPENAI_API_KEY and it is confident
   (more so with a title alone), and a beat-less genre only when the audio has no groove either;
3. a genre tag in the file, when it maps onto a word we know (a calm or beat-less genre only when the audio agrees:
   a club track tagged "Blues" is lit as a club track);
4. the audio, as the fallback. Cumbia first, by its sound (amadeus/audio/cumbia.py): its tempo is hip-hop's
   and it is sung, so neither its beat nor its form tells it. Then amapiano, by its sound at its tempo
   (amadeus/audio/afro.py): deep house's sound at 110–116 BPM, where house never goes. Then reggaeton,
   by its rhythm whatever its form:
   the dembow, a snare (or rim) on the 16th before the second beat and on the "and" of it, every two beats
   (3+3+2), where house and pop put theirs on the beat. Then disco, by its sound (amadeus/audio/disco.py): its
   beat is house's, but EffNet-Discogs hears the band, the strings and the bass guitar's octaves. Then hardcore,
   by its sound too (amadeus/audio/hardcore.py), song or not. Then hardstyle, by its sound as well
   (amadeus/audio/hardstyle.py): the distorted kick, at psytrance's tempo. Then dubstep, by its growl
   (amadeus/audio/dubstep.py): its tempo is anything from 110 to 150 and its drops groove too loosely. None of
   these sounds is a guess, nor what the whole sound clearly reads as (amadeus/audio/styles.py), so the track
   keeps its own style in a set (source "sound"). Then its form
   (amadeus/audio/form.py): a song, with a voice singing through its loud parts, is rock when guitars lead it,
   hip-hop when it is slow and they don't,
   else pop; never a beat-less genre, however loose its groove. Otherwise how much of the track grooves (the
   same rhythm pattern bar after bar, in the low end or the highs) tells music made for a pulse from music that
   isn't (cinematic, ambient); for music with a groove the tempo gives the club family: at drum and bass's
   tempo a kick on (nearly) every beat is hardcore.

A Latin call (from the model or a tag) on a track that sounds a little like cumbia is cumbia, and on a track with
a dembow reggaeton: the model knows Karol G sings Latin music, the audio hears which kind. Likewise a funk or
house call on a track that unmistakably sounds like disco is disco (with no disco to choose, the model called
Klein & M.B.O.'s Italo-Disco "Dirty Talk" house), and a club call on a track that unmistakably sounds like
hardcore is hardcore, and one on a track that sounds like hardstyle (or dubstep) is hardstyle (or dubstep).
And a pop call on a track that is built and sounds like a club track is that club genre (`club_not_pop`).

The music facts behind the call are kept (`GenreCall.facts`) so the choice can be shown and checked.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from amadeus import aikey, paths
from amadeus.audio import afro, cumbia, dubstep, hardcore, hardstyle, rhythm, sound, styles
from amadeus.audio.dembow import dembow
from amadeus.audio.model import Analysis

GENRES = {
    "cinematic": "film and game scores, trailer music, epic orchestral or hybrid: no steady groove, big dynamics",
    "classical": "classical music, orchestras, chamber music, opera, solo piano",
    "ambient": "atmospheric, beatless or nearly so, calm, chill-out, downtempo",
    "edm": "festival and mainstage EDM: big room, electro house, commercial dance",
    "chill": "future bass, melodic bass, chill electronic, chillstep: Flume, ODESZA, San Holo, Louis The Child; "
    "half-time grooves under lush chords and chopped vocals, calm even where it drops",
    "house": "house, deep house, tech house, progressive house, afro house: Solomun, Fisher, Chris Lake; the kick and "
    "a synth or sampled groove, no band",
    "techno": "techno, minimal, melodic techno, high-tech minimal, industrial techno",
    "trance": "trance, uplifting, progressive trance: euphoric leads and long breakdowns",
    "psytrance": "psytrance, goa, full-on: rolling basslines, psychedelic",
    "hardstyle": "hardstyle, rawstyle, jumpstyle: Headhunterz, Wildstylez, Brennan Heart; distorted kicks at "
    "150 BPM and up, reverse bass, big melodic breaks",
    "hardcore": "hardcore, gabber, happy hardcore, frenchcore, speedcore: Paul Elstak, Thunderdome, Angerfist, Party "
    "Animals; a distorted kick on every beat at 160–200 BPM, with hoovers or piano and a singer",
    "dnb": "drum and bass, jungle, liquid: breakbeats around 170 BPM",
    "dubstep": "dubstep, brostep, riddim, bass music, complextro: Skrillex, Excision, Zomboy, Virtual Riot; half-time "
    "drops of growling, wobbling bass",
    "hiphop": "hip-hop, rap, trap, grime",
    "rnb": "R&B, soul, neo-soul",
    "pop": "pop songs: verses and choruses, vocal-led",
    "rock": "rock, indie, alternative, punk",
    "metal": "metal, heavy metal, metalcore",
    "reggaeton": "reggaeton, latin trap, perreo, dembow: Bad Bunny, Karol G, J Balvin; the 3+3+2 dembow beat",
    "cumbia": "cumbia, cumbia sonidera, cumbia villera, chicha, tropical: Los Ángeles Azules, Grupo Firme, La Sonora "
    "Dinamita, Celso Piña, Rodolfo Aicardi; the bass on the beat and the güiro on its 'and', accordion or organ",
    "afrobeats": "Afrobeats, Afropop, Afro-fusion, Naija pop, alté: Burna Boy, Wizkid, Davido, Rema, Tems, Ayra Starr, "
    "CKay; a laid-back rolling groove around 95–115 BPM, syncopated percussion and shakers, sung",
    "amapiano": "amapiano, private school piano: Kabza De Small, DJ Maphorisa, Uncle Waffles, Focalistic, Young "
    "Stunna, Tyla; South African house around 112 BPM, the log drum's deep plucked bass notes, airy pads and piano, "
    "long builds and few hard drops",
    "latin": "other latin and caribbean: salsa, bachata, merengue, vallenato, dancehall, soca, kizomba",
    "disco": "disco, nu-disco, disco house, french house, italo disco, euro disco, and remixes in that style: Donna "
    "Summer, Chic, Bee Gees, Purple Disco Machine, Dimitri From Paris, Kungs, Daft Punk's disco; four to the floor "
    "with a funky bass line, strings, horns or filtered disco samples",
    "funk": "funk, boogie, afrobeat: James Brown, Parliament, Fela Kuti",
    "jazz": "jazz, swing, blues",
}
MIN_CONFIDENCE = 0.3  # the model less sure than this (with the artist known): the fallbacks decide. Low on
# purpose: what it loses to is a tag or the audio's tempo family, and torn between pop and edm for Coldplay
# (0.39) it is still far better than "house" from 124 BPM
MIN_CONFIDENCE_TITLE_ONLY = 0.85  # no artist known: a title alone ("Symphony") is a weak clue, never asked
# when the sound says hardcore, hardstyle, cumbia or dubstep
BEATLESS = {"cinematic", "classical", "ambient"}  # the model may only say these when the audio agrees
CALM = BEATLESS | {"jazz", "rnb", "chill"}  # genres whose show is calm: never for a track the audio hears as a club
# track (a file tagged "Blues", ID3's genre 0 that some tools write when no genre was set, or "Nu Jazz" on a
# festival track with big drops played it mellow)
CLUB_GROOVE, CLUB_KICK = 0.5, 0.5  # not a song, this share of it grooves and the kick on this share of the beats
# of its loud parts: a club track (measured on 496 cached tracks: 85% of house, techno, trance and hardstyle
# tracks, none of 52 pop songs, 22 rock songs or 18 film scores)
CLUB_SOUNDS = {"house", "techno", "trance", "psytrance", "hardstyle", "hardcore", "dnb", "dubstep"}
POP_KICK = 0.7  # a pop call is a club track after all: the kick on this share of the beats of its loud parts…
POP_CLUB_LEAD = 2.5  # …and a club genre this far ahead of the next one, or clearly ahead (styles.SURE_LEAD) with
# drops the voice steps back for (measured on 48 tracks the model called pop: 7 club tracks, 7.4 and up or 1.6–1.8
# with two such drops; "Sarà perché ti amo" 1.7 with none; "A Sky Full of Stars" 3.6, its kick on 0.63)
HOUSE_BPM = 132  # faster than this what sounds like house is festival EDM, a style the sound model has no name for
# (no cached house track that sounds like house is faster than 130)
OVERRIDES = paths.CONFIG / "genres.json"
CACHE = paths.CACHE / "genres"
GROOVE_BAR_SIM = 0.5  # a bar whose rhythm shape matches the next bar this well grooves
DEMBOW = 0.04  # a track whose snare plays the dembow more clearly than this is reggaeton (measured: reggaeton
# 0.05–0.30, house, techno and pop 0.0; Dutch hip-hop on a dembow-ish beat lands in between, 0.0–0.03)
DEMBOW_BPM = (78, 130)  # reggaeton's tempo (89 for Karol G's Matadora; faster pop-reggaeton up to ~125)
DISCO, DISCO_LEAD = 0.35, 0.5  # a track that sounds like disco this much on average, and more like disco than
# like funk or house for this share of it, is disco (measured: disco 0.39–0.76 leading ≥ 0.64, house ≤ 0.33
# leading ≤ 0.18, afrobeat-funk 0.44 leading 0.14)
CLEARLY_DISCO, CLEARLY_DISCO_LEAD = 0.55, 0.65  # this much: a funk or house call is disco after all
HARDSTYLE_BPM = hardstyle.BPM
CLUB = {"house", "techno", "trance", "psytrance", "edm"}  # close neighbours: a set of them is one show
HARD_CLUB = ("edm", "techno", "trance", "psytrance")  # what a hardstyle track gets called by a tag or the model
DUB_CLUB = ("edm", "house", "techno", "dnb", "hiphop", "pop")  # and a dubstep track (Bangarang: house, Kill
# Everybody: edm, Make It Bun Dem: hip-hop or pop for its toasting)
AMAPIANO_CALLS = ("house", "afrobeats", "latin", "hiphop", "rnb")  # what an amapiano track gets called (a model
# can hear Asake's "Amapiano" as Afrobeats, a tag a South African house track as house; the model called Al Xapo,
# Benzoo & EeQue's rapped "SNOKONOKO" hip-hop at 0.38, its sound 0.6 leading 0.95 at 113 BPM). Hip-hop never sounds
# like deep house: no cached hip-hop track at that tempo came near the family
DISCO_BPM = (95, 136)  # disco's tempo (boogie and Chemise ~100, Chic 110, Donna Summer 120–130, Italo ~130)
CLEARLY_HARDCORE = 0.8  # this much, leading as much: a hard dance call is hardcore after all
HARDCORE_KICK = 0.85  # no sound to go by: a kick on this share of the beats of the loud parts, at drum and bass's
# tempo, is hardcore (measured: Paul Elstak 1.0; drum and bass's broken beat misses at least every other beat)
SUNG_GROOVE_SHARE = 0.5  # (a sung track: under half of that)
CINEMATIC_GROOVE = 0.35  # less of the track grooves than this: not music made for a pulse (cinematic
# scores went to ~0.2, every club track tried ≥ 0.54)
TAG_WORDS = {  # words in a file's genre tag → our word (first match wins: specific words first)
    "amapiano": "amapiano", "afro house": "house", "afro-house": "house", "afro tech": "house",
    "afrobeat": "afrobeats", "afropop": "afrobeats", "afro-pop": "afrobeats", "afro pop": "afrobeats",
    "afrofusion": "afrobeats", "afro-fusion": "afrobeats", "naija": "afrobeats",  # (not "alté": "alternative" holds it)
    "reggaeton": "reggaeton", "reggaetón": "reggaeton", "perreo": "reggaeton", "dembow": "reggaeton",
    "urbano": "reggaeton", "latin trap": "reggaeton", "cumbia": "cumbia", "sonidera": "cumbia", "chicha": "cumbia",
    "dancehall": "latin",
    "disco": "disco", "boogie": "funk",
    "future bass": "chill", "melodic bass": "chill", "chillstep": "chill", "chillwave": "chill",
    "soundtrack": "cinematic", "score": "cinematic", "cinematic": "cinematic", "trailer": "cinematic",
    "epic": "cinematic", "classical": "classical", "orchestra": "classical", "ambient": "ambient",
    "chill": "ambient", "downtempo": "ambient", "psy": "psytrance", "goa": "psytrance", "trance": "trance",
    "hardcore punk": "rock", "hardcore hip": "hiphop", "hardcore rap": "hiphop", "hardcore": "hardcore",
    "gabber": "hardcore", "gabba": "hardcore", "frenchcore": "hardcore", "speedcore": "hardcore",
    "hardstyle": "hardstyle", "hard dance": "hardstyle", "drum": "dnb", "dnb": "dnb",
    "d&b": "dnb", "jungle": "dnb", "dubstep": "dubstep", "bass music": "dubstep", "techno": "techno",
    "minimal": "techno", "big room": "edm", "electro house": "edm", "edm": "edm", "dance": "edm",
    "house": "house", "hip": "hiphop", "rap": "hiphop", "trap": "hiphop", "r&b": "rnb", "rnb": "rnb",
    "soul": "rnb", "metal": "metal", "rock": "rock", "indie": "rock", "punk": "rock",
    "latin": "latin", "salsa": "latin", "afro": "afrobeats", "funk": "funk",
    "jazz": "jazz", "blues": "jazz", "pop": "pop",
}  # fmt: skip


@dataclass
class GenreCall:
    genre: str
    source: str  # "you", "ai", "tag", "sound" (heard for certain), "audio" (a guess), "unknown" (genre "")
    facts: dict = field(default_factory=dict)

    @property
    def program(self) -> str | None:
        """The show that has a program of its own for this genre, if any."""
        return self.genre if self.genre in PROGRAMS else None


PROGRAMS = {"cinematic": "every hit played by its own fixtures, exactly on time; booms on the big lights"}


# ---------------------------------------------------------------- the audio


def _bar_similarity(env: np.ndarray, frames: np.ndarray, beat_len: int) -> np.ndarray:
    """Per beat: how alike its shape is to the same beat one bar (4 beats) later."""
    shapes = np.array([env[s : s + beat_len] for s in frames if s + beat_len <= len(env)])
    if len(shapes) < 6:
        return np.zeros(0)
    shapes = shapes - shapes.mean(axis=1, keepdims=True)
    n = np.linalg.norm(shapes, axis=1) + 1e-9
    return np.sum(shapes[:-4] * shapes[4:], axis=1) / (n[:-4] * n[4:])


def facts(a: Analysis) -> dict:
    """What the genre call rests on: how much of the track grooves, the bass pump, tempo, melody, and how much
    it sounds like disco (with the style model installed)."""
    frames = (a.beats * a.fps).astype(int)
    frames = frames[frames >= 0]  # (the attack shift, or an older analysis, can put the first before 0)
    if len(frames) < 24:
        return {"groove": 0.0, "pump_db": 0.0, "bpm": round(a.bpm, 1), "tonal": 0.0, "hat_density": 0.0, "dembow": 0.0}
    beat_len = int(round(np.median(np.diff(frames))))
    low = np.maximum(a.bands_db["sub"], a.bands_db["bass"])
    sim_low, sim_high = _bar_similarity(low, frames, beat_len), _bar_similarity(a.bands_db["high"], frames, beat_len)
    n = min(len(sim_low), len(sim_high))
    loud = np.array([a.rms_db[s : s + beat_len].mean() for s in frames[:n]])
    pump = np.array([low[s : s + beat_len].max() - low[s : s + beat_len].min() for s in frames[:n]])
    # per 16 beats: does the low end or do the highs repeat bar after bar? (near-silent stretches don't count)
    floor = np.percentile(loud, 20) if n else 0.0
    counted = [
        max(np.median(sim_low[k : k + 16]), np.median(sim_high[k : k + 16])) > GROOVE_BAR_SIM
        for k in range(0, n - 15, 16)
        if np.mean(loud[k : k + 16]) > floor
    ]
    weights = np.array([p.end - p.start for p in a.phrases]) if a.phrases else np.ones(1)
    loud_parts = [p for p in a.phrases if p.loudness_pct >= 50]
    hats = np.array([p.hat_density for p in a.phrases]) if a.phrases else np.zeros(1)
    return {
        "groove": round(float(np.mean(counted)) if counted else 0.0, 2),
        "pump_db": round(float(np.median(pump)), 1),
        "bpm": round(float(a.bpm), 1),
        "tonal": round(float(np.mean(a.lead_tonal)) if a.lead_tonal is not None else 0.0, 2),
        "hat_density": round(float(np.sum(weights * hats) / weights.sum()), 2),
        "dynamics_db": round(float(np.percentile(a.rms_db, 95) - np.percentile(a.rms_db, 10)), 1),
        "dembow": round(dembow(a), 2),
        "kick_share": round(float(np.mean([p.kick_ratio for p in loud_parts])) if loud_parts else 0.0, 2),
        **rhythm.feel(a),  # swing and the beats a bar counts (amadeus/audio/rhythm.py)
        **sound.facts(a.path),
    }


ROCK_GUITAR = 0.7  # a song whose melodic part is a guitar this share of the time is rock
HIPHOP_GUITAR, HIPHOP_BPM = 0.45, 100  # a song slower than this, with less guitar than this: hip-hop


def is_club_track(f: dict) -> bool:
    """Made for a club: not a song, it grooves bar after bar and the kick plays (nearly) every beat."""
    return not f.get("song") and f.get("groove", 0.0) >= CLUB_GROOVE and f.get("kick_share", 0.0) >= CLUB_KICK


def plausible(genre: str, f: dict) -> bool:
    """Can a model's or a tag's genre be right for what the audio hears? A beat-less genre for a track that clearly
    grooves can't (a sung one must hardly groove at all: a film song like Gladiator's "Now We Are Free" is sung,
    with no beat; a pop ballad's slow beat still counts), nor a calm one for a club track."""
    need = CINEMATIC_GROOVE * (SUNG_GROOVE_SHARE if f.get("song") else 1.0)
    if genre in BEATLESS and f.get("groove", 0.0) >= need:
        return False
    return not (genre in CALM and is_club_track(f))


def club_not_pop(f: dict) -> str:
    """The club genre of a track called pop that isn't: its form and its kick are a club track's, and so is its
    sound ("" when it may well be pop). The model only sees the artist and the title, and a singer's name or a
    title it knows as a song says pop (Armin van Buuren's "South West North East (Spijt Komt Later)")."""
    read = reads_as(f)
    if read not in CLUB_SOUNDS or f.get("song") is not False or not is_club_track(f) or f["kick_share"] < POP_KICK:
        return ""
    if f["reads_lead"] < POP_CLUB_LEAD and not f.get("instrumental_drops"):
        return ""
    return "edm" if read == "house" and f["bpm"] > HOUSE_BPM else read


def is_dembow(f: dict) -> bool:
    return f.get("dembow", 0.0) > DEMBOW and DEMBOW_BPM[0] <= f["bpm"] <= DEMBOW_BPM[1]


def is_disco(f: dict, clearly: bool = False) -> bool:
    lo, lead = (CLEARLY_DISCO, CLEARLY_DISCO_LEAD) if clearly else (DISCO, DISCO_LEAD)
    return f.get("disco", 0.0) >= lo and f.get("disco_lead", 0.0) >= lead and DISCO_BPM[0] <= f["bpm"] <= DISCO_BPM[1]


def is_hardcore(f: dict, clearly: bool = False) -> bool:
    lo = CLEARLY_HARDCORE if clearly else hardcore.SOUND
    fast = hardcore.BPM[0] <= f["bpm"] <= hardcore.BPM[1]
    return fast and hardcore.heard(f) and f.get("hardcore", 0.0) >= lo and (not clearly or f["hardcore_lead"] >= lo)


def is_cumbia(f: dict, hint: bool = False) -> bool:
    return cumbia.heard(f, hint)


def is_hardstyle(f: dict) -> bool:
    return hardstyle.heard(f) and HARDSTYLE_BPM[0] <= f["bpm"] <= HARDSTYLE_BPM[1]


def is_dubstep(f: dict) -> bool:
    return dubstep.heard(f)


def is_amapiano(f: dict) -> bool:
    return afro.heard(f)


def reads_as(f: dict) -> str:
    """The genre the whole sound reads as (amadeus/audio/styles.py), when it clearly leads and the audio agrees
    ("" otherwise, and without the style model)."""
    genre = f.get("reads_as") or ""
    return genre if f.get("reads_lead", 0.0) >= styles.SURE_LEAD and plausible(genre, f) else ""


def can_tell(f: dict) -> bool:
    """Is there more to go by than tempo and groove? The sound reads as a genre, a voice sings through it (a song),
    or the snare plays the dembow. Without any of these from_audio only names the genre whose tempo it is, and is
    wrong 7 times in 10 (hardstyle came out as psytrance or cinematic, pop as house): then the genre is unknown, and
    the track gets the show of no genre in particular."""
    return bool(reads_as(f) or f.get("song")) or is_dembow(f) or is_disco(f)


def from_audio(f: dict) -> str:
    if is_cumbia(f):  # the sound says cumbia, song or not (it is sung, at hip-hop's tempo)
        return "cumbia"
    if is_amapiano(f):  # deep house's sound at amapiano's tempo, sung or not (its vocals made it pop)
        return "amapiano"
    if is_dembow(f):  # the rhythm says reggaeton, song or not (it is sung, and slow: it would be hip-hop)
        return "reggaeton"
    if is_disco(f):  # the sound says disco, song or club track (Donna Summer sings, Italo is synth-led)
        return "disco"
    if is_hardcore(f):  # the sound says hardcore, sung or not ("Rainbow in the Sky" has a singer and a piano);
        return "hardcore"  # before hardstyle, whose family counts gabber's sound too
    if is_hardstyle(f):  # the sound says hardstyle, sung or not (Headhunterz with a vocal isn't pop)
        return "hardstyle"
    if is_dubstep(f):  # the sound says dubstep, whatever its tempo and however loosely its drops groove
        return "dubstep"
    if f.get("song"):  # a song: by what leads it, never by its tempo (Olivia Rodrigo at 144 BPM isn't psytrance)
        if f.get("guitar_led", 0.0) >= ROCK_GUITAR:
            return "rock"
        if f["bpm"] < HIPHOP_BPM and f.get("guitar_led", 0.0) < HIPHOP_GUITAR:
            return "hiphop"
        return "pop"
    if read := reads_as(f):  # a club track, or one whose form it can't tell: what its whole sound is like
        return read
    if f["groove"] < CINEMATIC_GROOVE:
        if f["pump_db"] < 15 and f["tonal"] >= 0.6:
            return "cinematic" if f["dynamics_db"] >= 10 or f["hat_density"] >= 0.5 else "ambient"
        return "pop"
    bpm = f["bpm"]
    if bpm < 100:
        return "hiphop"
    if bpm < 128:
        return "house"
    if bpm < 136:
        return "techno"
    if bpm < 142:
        return "trance"
    if bpm < 151:
        return "psytrance"
    if bpm < 162:
        return "hardstyle"
    return "hardcore" if f.get("kick_share", 0.0) >= HARDCORE_KICK else "dnb"


# ---------------------------------------------------------------- tags, you, the model


def _key(a: Analysis) -> str:
    return Path(a.path).stem


def overrides() -> dict[str, str]:
    try:
        return json.loads(OVERRIDES.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def set_override(a: Analysis | str, genre: str | None):
    """Your genre for a track (None: back to automatic)."""
    if genre is not None and genre not in GENRES:
        raise SystemExit(f"Unknown genre '{genre}'. One of: {', '.join(GENRES)}")
    o = overrides()
    key = a if isinstance(a, str) else _key(a)
    if genre is None:
        o.pop(key, None)
    else:
        o[key] = genre
    OVERRIDES.parent.mkdir(parents=True, exist_ok=True)
    OVERRIDES.write_text(json.dumps(o, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def tags(path: str | Path) -> dict:
    import soundfile as sf

    try:
        with sf.SoundFile(str(path)) as f:
            return f.copy_metadata()
    except Exception:  # noqa: BLE001 - any file: no tags is fine
        return {}


def from_tag(meta: dict) -> str | None:
    tag = (meta.get("genre") or "").lower()
    return next((ours for word, ours in TAG_WORDS.items() if word in tag), None) if tag else None


def artist_title(a: Analysis, meta: dict) -> tuple[str, str]:
    """The artist and the title: from the file's tags, else from its name ("Artist - Title")."""
    stem = re.sub(r"\.[0-9a-f]{8}\.decoded$", "", Path(a.path).stem)  # a decoded copy: the original's name
    stem = re.sub(r"\s*\[(spotify|streamed)-[0-9A-Za-z]+\]$", "", stem)  # a streamed copy's id: no part of the title
    guess_artist, _, guess_title = stem.partition(" - ")
    if not guess_title:
        guess_artist, guess_title = "", stem
    return meta.get("artist") or guess_artist, meta.get("title") or guess_title


def from_model(artist: str, title: str) -> tuple[str, float] | None:
    """Ask the Decisions API which genre a track is, from its artist and title only (cached per track).
    None without a key or on any failure."""
    if not os.environ.get("OPENAI_API_KEY"):
        return None
    prompt = f"Artist: {artist or 'unknown'}\nTitle: {title}\nWhich genre is this track?"
    key = hashlib.sha1(json.dumps([prompt, GENRES]).encode()).hexdigest()[:16]  # (a new description: asked again)
    cached = CACHE / f"{key}.json"
    if cached.exists():
        c = json.loads(cached.read_text(encoding="utf-8"))
        return c["genre"], c["confidence"]
    if not aikey.may_ask():  # refused a moment ago
        return None
    try:
        from openai import OpenAI

        from amadeus.director.llm import MODEL

        q = {"type": "choice", "name": "genre", "instructions": "The genre of the track, from its artist and title. A "
         "remix is in the remixer's genre, not the original artist's.",
             "choices": [{"value": g, "description": d} for g, d in GENRES.items()]}  # fmt: skip
        r = OpenAI().decisions.create(model=MODEL, input=prompt, questions=[q])
        aikey.answered()
        ans = next((x.model_dump() for x in r.answers if x.name == "genre"), {})
    except Exception as e:  # noqa: BLE001 - no genre from the model: the fallbacks decide
        aikey.note(e)
        print(f"  genre: the Decisions API didn't answer ({e.__class__.__name__}); using the fallback")
        return None
    genre, confidence = ans.get("choice"), float(ans.get("confidence", 0.0))
    if genre not in GENRES:
        return None
    CACHE.mkdir(parents=True, exist_ok=True)
    cached.write_text(
        json.dumps({"genre": genre, "confidence": confidence, "artist": artist, "title": title}), encoding="utf-8"
    )
    return genre, confidence


def detect(a: Analysis, ask_model: bool = True, song: dict | None = None) -> GenreCall:
    """`song`: what the audio says about the track's form (amadeus/audio/form.facts), part of the facts."""
    f = {**facts(a), **(song or {})}
    you = overrides().get(_key(a))
    if you in GENRES:
        return GenreCall(you, "you", f)
    meta = tags(a.path)
    artist, title = artist_title(a, meta)
    heard = is_hardcore(f) or is_hardstyle(f) or is_cumbia(f) or is_dubstep(f) or is_amapiano(f)  # the sound
    # (a title alone loses to it: "The Colors of Christmas", a hardstyle track without tags, was pop to the model)
    named = from_model(artist, title) if ask_model and (artist or not heard) else None
    if named:
        genre, confidence = named
        sure = confidence >= (MIN_CONFIDENCE if artist else MIN_CONFIDENCE_TITLE_ONLY)
        if sure and plausible(genre, f):  # (a wrong guess would change the whole show)
            kind, facts_ = _kind_of(genre, f), {**f, "confidence": round(confidence, 2)}
            if kind == "pop" and (club := club_not_pop(f)):
                return GenreCall(club, "sound", facts_)
            return GenreCall(kind, "ai", facts_)
    tagged = from_tag(meta)
    if tagged and plausible(tagged, f):
        kind = _kind_of(tagged, f)
        if kind == "pop" and (club := club_not_pop(f)):
            return GenreCall(club, "sound", f)
        return GenreCall(kind, "tag", f)
    if heard:  # heard, not guessed from a tempo: the track keeps its own style in any set
        return GenreCall(from_audio(f), "sound", f)
    if not can_tell(f):  # no guess from a tempo: the apps say so, and offer the instrument pack
        return GenreCall("", "unknown", f)
    genre, read = from_audio(f), reads_as(f)
    # what the whole sound clearly reads as is heard too, and a song that reads as no club genre is surely none
    # (Macy Gray, read as rock, was lit as techno in a techno set)
    clear = bool(read) and (read == genre or read not in CLUB)
    return GenreCall(genre, "sound" if clear else "audio", f)


def _kind_of(genre: str, f: dict) -> str:
    """Latin, and the audio hears a little cumbia: cumbia; a dembow: reggaeton. Funk or house that unmistakably
    sounds like disco: disco. A club genre that unmistakably sounds like hardcore: hardcore; one that sounds like
    hardstyle: hardstyle. House, Afrobeats, Latin, hip-hop or R&B that sounds like amapiano: amapiano."""
    if genre == "latin" and is_cumbia(f, hint=True):  # (the sound first: a cumbia urbana can play a dembow)
        return "cumbia"
    if genre == "latin" and is_dembow(f):
        return "reggaeton"
    if genre in ("funk", "house") and is_disco(f, clearly=True):
        return "disco"
    if genre in ("hardstyle", "dnb", *HARD_CLUB) and is_hardcore(f, clearly=True):
        return "hardcore"
    if genre in HARD_CLUB and is_hardstyle(f):
        return "hardstyle"
    if genre in DUB_CLUB and is_dubstep(f):
        return "dubstep"
    if genre in AMAPIANO_CALLS and is_amapiano(f):
        return "amapiano"
    return genre
