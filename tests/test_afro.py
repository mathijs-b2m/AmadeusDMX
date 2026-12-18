"""Afrobeats and amapiano: amapiano heard by its sound at its tempo, both named by the model and by tags, each danced
as two voices (Afrobeats: the kick and the percussion's part; amapiano: the log drum and the claps), in their own
colours."""

from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from amadeus.audio import afro, genre
from amadeus.director import RuleDirector, direct
from amadeus.director.style import SIGNATURE_SECTIONS, STYLES, SetGenre, style_for
from amadeus.director.vocabulary import PALETTES, VOICED
from amadeus.engine import Engine
from amadeus.rig.groups import head_groups, laser_list
from amadeus.rig.loader import load_rig
from amadeus.show import repertoire
from amadeus.show.repertoire import TASTE
from tests.synthetic import synthetic_analysis
from tests.test_flicker import FPS, fast_cycles

SETS = sorted((Path(__file__).parent / "sets").glob("*.json"))
# measured 2026-12-18 (amadeus/audio/afro.py)
MDU = {"amapiano": 1.84, "amapiano_lead": 1.0}  # MDU aka TRP, the clearest
PUSHKIN = {"amapiano": 0.46, "amapiano_lead": 0.79}
ASAKE = {"amapiano": 0.31, "amapiano_lead": 0.68}  # Asake & Olamide's amapiano-Afrobeats, the faintest
COLD_HEART = {"amapiano": 0.85, "amapiano_lead": 0.55}  # PNAU's remix at 116: pop, the nearest at that tempo
DEEP_HOUSE = {"amapiano": 1.42, "amapiano_lead": 0.93}  # Tayri at 120: sounds the part, too fast


def _facts(sound: dict, bpm: float = 113.0, **more) -> dict:
    return {**genre.facts(synthetic_analysis(bpm=bpm)), **sound, **more}


def test_amapiano_is_deep_house_sound_at_its_own_tempo():
    assert genre.from_audio(_facts(MDU, 116.0)) == "amapiano"
    assert genre.from_audio(_facts(PUSHKIN, 112.0, song=True)) == "amapiano"  # (sung: it would be pop)
    assert genre.from_audio(_facts(ASAKE, 112.6)) == "amapiano"
    assert genre.from_audio(_facts(MDU, 56.5)) == "amapiano"  # (counted at half)
    assert genre.from_audio(_facts(DEEP_HOUSE, 120.0)) != "amapiano"
    assert genre.from_audio(_facts(COLD_HEART, 116.0, song=True)) == "pop"
    assert genre.from_audio(_facts({}, 113.0)) != "amapiano"  # (no style model: never)


def test_amapiano_heard_keeps_its_style_in_a_set():
    s = SetGenre()
    assert s.genre_for("a", "house", "audio") == "house"
    assert s.genre_for("b", "amapiano", "sound") == "amapiano"


def test_a_house_or_afrobeats_call_that_sounds_like_amapiano_is_amapiano():
    assert genre._kind_of("house", _facts(PUSHKIN, 112.0)) == "amapiano"
    assert genre._kind_of("afrobeats", _facts(ASAKE, 112.6)) == "amapiano"
    assert genre._kind_of("afrobeats", _facts(ASAKE, 104.0)) == "afrobeats"  # (Afrobeats' own tempo)
    assert genre._kind_of("hiphop", _facts({"amapiano": 0.6, "amapiano_lead": 0.95})) == "amapiano"  # (SNOKONOKO)
    assert genre._kind_of("hiphop", _facts(COLD_HEART, 116.0)) == "hiphop"
    assert genre._kind_of("pop", _facts(MDU, 116.0)) == "pop"  # (the model knows the artist)


def test_tags_and_the_models_choices():
    assert genre.from_tag({"genre": "Amapiano"}) == "amapiano"
    assert genre.from_tag({"genre": "Afrobeats"}) == "afrobeats"
    assert genre.from_tag({"genre": "Afro-Pop"}) == "afrobeats"
    assert genre.from_tag({"genre": "Afro House"}) == "house"
    assert genre.from_tag({"genre": "Alternative"}) != "afrobeats"  # (no "alté" in it)
    assert genre.from_tag({"genre": "Dancehall"}) == "latin"
    assert {"afrobeats", "amapiano"} <= set(genre.GENRES)
    assert "afrobeats" not in genre.GENRES["latin"]


def test_each_has_its_beat_colours_and_moves():
    for name, beat, palette in (("afrobeats", "afro", "lagos"), ("amapiano", "log", "jozi")):
        s = STYLES[name]
        assert s.beat == beat and beat in VOICED and s.palettes[0] == palette and palette in PALETTES
        assert "strobe" in s.avoid["head_light"]  # warm and laid back, never hammering
        assert set(TASTE[name]).isdisjoint(s.avoid["movement"])


def _track(bpm=112.0):
    """Afro: the kick on every beat, the percussion on the 4th and 11th 16th of the bar, ghost notes here and there."""
    a = synthetic_analysis(bpm=bpm)
    beat = 60 / bpm
    bars = a.beats[::4]
    part = np.sort(np.concatenate([bars + 0.75 * beat, bars + 2.5 * beat]))
    rng = np.random.default_rng(3)
    ghosts = rng.choice(a.beats, 30) + 0.25 * beat
    t = np.sort(np.concatenate([part, ghosts]))
    a.onsets["snare"] = (t, np.full(len(t), 0.8, np.float32))
    return a, part


@pytest.fixture(scope="module")
def track():
    return _track()


def test_the_percussion_plays_its_part(track):
    a, part = track
    bt, _, pt, _ = afro.afro_voices(a)
    assert len(bt) and len(pt) >= 0.9 * len(part)
    assert all(np.min(np.abs(part - x)) < 0.01 for x in pt)
    lt, _, pt2, _ = afro.log_voices(a)  # (no audio: the log drum is the low end's boom)
    assert len(lt) and np.array_equal(pt, pt2)


def test_the_log_drums_fast_figures_are_thinned():
    t = np.array([0.0, 0.1, 0.2, 0.5, 0.55, 1.2])
    s = np.array([0.5, 0.9, 0.4, 0.6, 0.7, 0.3])
    kt, ks = afro._thinned(t, s, 0.3)
    assert list(kt) == [0.1, 0.55, 1.2] and list(ks) == [0.9, 0.7, 0.3]


def _plan(a, rig, style):
    director = RuleDirector(head_groups(rig), laser_list(rig), bool(rig.get("screen")), style_for(style))
    return direct(a, director, verbose=False)


@pytest.mark.parametrize("style,trigger", [("afrobeats", "afro"), ("amapiano", "log")])
@pytest.mark.parametrize("path", SETS, ids=lambda p: p.stem)
def test_two_voices_and_no_flicker(track, path, style, trigger):
    a, _ = track
    rig = load_rig(path)
    a.style = style
    plans = {s: _plan(a, rig, s) for s in ("latin", style)}
    body = [d for d in plans[style] if d.section in ("groove", "verse", "chorus", "drop") and d.par_accent != "none"]
    assert body and all(d.trigger == trigger for d in body)
    ids = [x["id"] for x in rig["elements"] if x["kind"] in ("head", "par")]

    def flicker(s):
        e = Engine(a, plans[s], rig)
        frames = [e.render(float(t))[1] for t in np.arange(0.1, a.duration - 0.1, 1 / FPS)]
        tr = np.array([[max(st[i].dimmer, st[i].white) for i in ids] for st in frames])
        return sum(fast_cycles(c) for c in tr.T), e

    mine, e = flicker(style)
    assert mine <= flicker("latin")[0]  # two voices, and no more flicker than the old catch-all
    if len(ids) < 4:
        return
    d = max(body, key=lambda d: d.end - d.start)
    assert set(e._voice(d, i) for i in ids) == {"boom", "tac"}  # whole groups each


def test_a_log_drum_note_rings_a_kick_dies():
    fps = 300.0
    db = np.full(3000, -60.0)
    db[300:312] = -10.0  # a kick: gone at once
    db[900:1000] = -10.0  # a log drum note: still sounding a fifth of a second on
    assert afro._ring(db, fps, 1.0) < afro.LOG_RING_DB < afro._ring(db, fps, 3.0)


def test_a_loose_groove_still_gives_the_percussion_a_part():
    a = synthetic_analysis(bpm=112.0)
    rng = np.random.default_rng(5)
    t = np.sort(rng.uniform(1, a.duration - 1, 600))  # hits everywhere: no slot stands out
    a.onsets["snare"] = (t, np.full(len(t), 0.7, np.float32))
    pt, _ = afro.part(a)
    assert len(pt) >= afro.PART_MIN_PER_BAR * len(a.beats) / 4
    assert np.min(np.diff(pt)) >= afro.MIN_GAP_S - 1e-6  # (never faster than a light can breathe)


def test_afrobeats_kick_keeps_clear_of_flicker(track):
    a, _ = track
    bt, _, pt, _ = afro.afro_voices(a)
    assert np.min(np.diff(bt)) >= afro.MIN_GAP_S - 1e-6 and np.min(np.diff(pt)) >= afro.MIN_GAP_S - 1e-6


def test_a_voice_that_let_go_stays_out_until_its_own_hit(track):
    """The tac lets go when the boom takes over, and a second boom doesn't bring it back for a moment (a blip)."""
    a, _ = track
    rig = load_rig(SETS[0])
    e = Engine(a, _plan(a, rig, "afrobeats"), rig)
    e.afro_voices["afro"] = (
        np.array([10.0, 10.5, 11.0]),
        np.ones(3, np.float32),
        np.array([9.8]),
        np.ones(1, np.float32),
    )
    e.breathers, e._brs = [], []
    assert e._boom_tac(10.0 + 0.3, "afro")[1] < 0.05  # let go after the first boom …
    assert e._boom_tac(10.5 + 0.01, "afro")[1] < 0.05  # … and not back on the second


def test_colours_swap_on_a_hit_never_while_a_note_holds(track):
    a, _ = track
    rig = load_rig(SETS[0])
    e = Engine(a, _plan(a, rig, "afrobeats"), rig)
    d = max((d for d in e.plan if d.trigger == "afro"), key=lambda d: d.end - d.start)
    d = replace(d, end=d.start + 40.0)  # (a long phrase: swapped halfway)
    e.colour_variety = None
    half = d.start + 0.5 * (d.end - d.start)
    bt, bs, tt, ts = e._voices_of("afro")
    first = min(x[np.searchsorted(x, half)] for x in (bt, tt) if np.searchsorted(x, half) < len(x))
    assert not e._colour_swap(d, (half + first) / 2, 0.5 + 1e-6) or first - half < 1e-3
    assert e._colour_swap(d, first + 0.01, 0.51)


@pytest.mark.parametrize("genre,signature", [("afrobeats", "lagos"), ("amapiano", "jozi")])
def test_the_body_of_the_track_wears_the_genres_own_colours(track, genre, signature):
    """Its own palette in grooves, verses, choruses and drops; the others in the intro, build-ups and breaks."""
    a, _ = track
    assert STYLES[genre].signature == signature
    plan = _plan(a, load_rig(SETS[0]), genre)
    body = [d for d in plan if d.section in SIGNATURE_SECTIONS]
    assert body and all(d.palette == signature for d in body)
    assert repertoire.palette_forced(genre, "drop") and not repertoire.palette_forced(genre, "breakdown")


def test_a_loud_log_drum_phrase_with_a_skipping_kick_is_no_break(track):
    a, _ = track
    p = a.phrases[len(a.phrases) // 2]
    p.kick_ratio, p.low_pct, p.loudness_pct, p.drop_score = 0.05, 85.0, 85.0, 0.0  # (Sfarzo Rtee's loudest)
    plan = _plan(a, load_rig(SETS[0]), "amapiano")
    assert plan[len(a.phrases) // 2].section != "breakdown"
    assert plan[len(a.phrases) // 2].trigger == "log"
