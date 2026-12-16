"""The night's repertoire: a song keeps a few movements, the night brings new ones in slowly, by the genre's taste,
and its memory lasts one night (2026-12-06: "not 20 patterns passing by in every song")."""

import contextlib
import io
from collections import Counter
from dataclasses import replace

from amadeus.director.plan import direct
from amadeus.director.rules import RuleDirector
from amadeus.show.repertoire import ACTIVE, KIND_OF, Repertoire, fits
from tests.synthetic import synthetic_analysis

ALL = list(KIND_OF)


def rules_plan(seed=7):
    with contextlib.redirect_stdout(io.StringIO()):
        return direct(synthetic_analysis(seed=seed), RuleDirector(), verbose=False)


def night(genre, minutes, rep=None):
    """Tracks of `genre` played one after the other: per track the movements it played."""
    rep, t, k, out = rep or Repertoire(), 0.0, 0, []
    while t < minutes * 60:
        with contextlib.redirect_stdout(io.StringIO()):
            played = rep.apply(f"/x/{genre}-{k}.wav", genre, rules_plan(k))
            for d in played:
                rep.played({"movement": d.movement, "seconds": d.end - d.start})
        out.append((t, Counter(d.movement for d in played)))
        t += sum(d.end - d.start for d in played)
        k += 1
    return out


def test_a_song_keeps_a_few_movements():
    plan = rules_plan()
    ai = [replace(d, movement=ALL[k % len(ALL)], probabilities={}) for k, d in enumerate(plan)]
    played = Repertoire().apply("/x/song.wav", "house", ai)
    assert len({d.movement for d in played}) <= sum(ACTIVE.values())
    for d, before in zip(played, ai, strict=True):  # each phrase keeps the energy its director chose
        assert KIND_OF[d.movement] == KIND_OF[before.movement]


def test_the_ai_picks_its_favourite_of_tonights_set():
    plan = rules_plan()
    rep = Repertoire()
    rep.apply("/x/first.wav", "techno", plan)
    beat = rep.active["beat"]
    d = replace(plan[0], movement="pour", probabilities={"movement": {beat[1]: 0.3, beat[0]: 0.1, "pour": 0.6}})
    assert rep.apply("/x/next.wav", "techno", [d])[0].movement == beat[1]


def test_a_track_keeps_its_set_when_rebuilt():
    rep, plan = Repertoire(), rules_plan()
    first = [d.movement for d in rep.apply("/x/a.wav", "techno", plan)]
    rep.active = {k: list(reversed(fits("techno", k)))[:2] for k in ACTIVE}  # the night turned meanwhile
    assert [d.movement for d in rep.apply("/x/a.wav", "techno", plan)] == first


def test_a_techno_night_builds_up_gently():
    tracks = night("techno", 120)
    first_quarter = set().union(*(c for t, c in tracks if t < 15 * 60))
    assert len(first_quarter) <= 7  # the opening looks
    seen_by = {}
    for t, c in tracks:
        for m in c:
            seen_by.setdefault(m, t)
    assert "interleave" in seen_by and seen_by["interleave"] > 15 * 60  # it comes, but not at once
    assert len(seen_by) >= 10  # over two hours the night shows most of its taste


def test_a_wedding_changes_faster_than_a_techno_night():
    def new_per_hour(genres):
        rep, seen, t, k = Repertoire(), set(), 0.0, 0
        while t < 3600:
            g = genres[k % len(genres)]
            with contextlib.redirect_stdout(io.StringIO()):
                played = rep.apply(f"/x/{k}.wav", g, rules_plan(k))
                for d in played:
                    rep.played({"movement": d.movement, "seconds": d.end - d.start})
            seen |= {d.movement for d in played}
            t += sum(d.end - d.start for d in played)
            k += 1
        return len(seen)

    assert new_per_hour(["pop", "latin", "house", "disco", "rock"]) > new_per_hour(["techno"])


def test_the_genre_never_gets_what_it_avoids():
    tracks = night("cumbia", 60)
    played = set().union(*(c for _, c in tracks))
    assert not played & {"figure8", "interleave", "nod", "pour", "still", "sweep", "twister"}


def test_ballyhoo_only_in_drops():
    rep = Repertoire()
    rep.apply("/x/0.wav", "edm", rules_plan())
    rep.active["beat"] = ["ballyhoo", "bounce"]
    rep.tracks.clear()
    for d in rep.apply("/x/1.wav", "edm", rules_plan()):
        assert d.movement != "ballyhoo" or d.section == "drop"


def test_a_style_that_owns_its_moves_keeps_them():
    plan = rules_plan()
    hard = [replace(d, movement="twister") if d.section == "drop" else d for d in plan]
    played = Repertoire().apply("/x/hs.wav", "hardstyle", hard)
    assert all(d.movement == "twister" for d in played if d.section == "drop")


def test_the_memory_lasts_one_night():
    log = [{"at": 100.0, "movement": "interleave", "seconds": 600.0}, {"at": 5.0, "movement": "pour", "seconds": 9.0}]
    rep = Repertoire(lambda since: [e for e in log if e["at"] >= since])
    rep.set_night(50.0)  # Start Night (after an engine restart: what tonight played is read back)
    assert rep.seconds == Counter({"interleave": 600.0})
    rep.set_night(9999.0)  # the next night
    assert rep.seconds == Counter()


def test_programs_are_left_alone():
    plan = rules_plan()
    assert Repertoire().apply("/x/t.wav", "techno", plan, "lightshow") is plan


def test_the_second_layer_plays_from_the_set_too():
    """A split's other groups (movement2) dance tonight's moves too, and not the main one where the set has another
    (2026-12-07: pendulum played on in the second layer after the night had turned it out)."""
    plan = rules_plan()
    ai = [replace(d, grouping="split", movement=ALL[k % len(ALL)], movement2=ALL[(k + 7) % len(ALL)],
                  probabilities={}) for k, d in enumerate(plan)]  # fmt: skip
    rep = Repertoire()
    played = rep.apply("/x/song.wav", "house", ai)
    tonight = {m for v in rep.tracks["/x/song.wav"].values() for m in v}
    assert {d.movement2 for d in played} <= tonight | {"still"}
    assert all(d.movement2 != d.movement for d in played)


def test_after_an_hour_the_genre_still_plays_its_own_moves():
    """An hour of house wore its moves; the never-played "still" must not take over a calm phrase for that
    (2026-12-07: Flush held its heads still through whole grooves after a restart)."""
    from amadeus.show.repertoire import preferred

    rep = Repertoire()
    for m in preferred("house"):
        rep.played({"movement": m, "seconds": 3600.0})
    rep.apply("/x/flush.wav", "house", rules_plan())
    took = {m for v in rep.tracks["/x/flush.wav"].values() for m in v}
    assert took <= preferred("house") and "still" not in took


def colour_night(genre, minutes, rep=None):
    """Tracks of `genre` one after the other, the rules director's palettes: per track the palettes it played."""
    rep, t, k, out = rep or Repertoire(), 0.0, 0, []
    while t < minutes * 60:
        with contextlib.redirect_stdout(io.StringIO()):
            played = rep.apply(f"/x/{genre}-{k}.wav", genre, rules_plan(k))
            for d in played:
                rep.played({"movement": d.movement, "palette": d.palette, "seconds": d.end - d.start})
        out.append(Counter(d.palette for d in played))
        t += sum(d.end - d.start for d in played)
        k += 1
    return out


def test_a_house_night_isnt_warm_and_gold_all_night():
    """2026-12-07: a house night played warm and gold 86% of the time. Over a few hours the night turns through
    the genre's colours, a song keeps a few, and no palette holds the night."""
    from amadeus.director.style import STYLES

    songs = colour_night("house", 180)
    total = sum(songs, Counter())
    assert set(total) <= set(STYLES["house"].palettes)
    assert len(total) >= 7, total  # most of house's ten colours came by
    assert max(total.values()) / sum(total.values()) < 0.3, total
    assert all(len(s) <= 3 for s in songs)  # a song: at most one of each family


def test_a_phrase_keeps_its_family_and_a_drop_brings_another_colour():
    from amadeus.director.vocabulary import FAMILY
    from amadeus.show.repertoire import colour

    lit = {"warm": ["sunset"], "cool": ["ocean"], "mixed": ["miami"]}
    d = replace(rules_plan()[0], palette="ice", section="breakdown", probabilities={})
    assert colour(d, lit) == "ocean" and FAMILY[colour(replace(d, palette="fire"), lit)] == "warm"
    before = replace(d, palette="ocean", section="groove")
    assert colour(d, lit, before) != "ocean"  # the breakdown comes in: not the groove's colour


def test_named_shows_and_programmed_colours_stay():
    rep, plan = Repertoire(), rules_plan()
    hard = rep.apply("/x/hs.wav", "hardstyle", [replace(d, section="drop", palette="fire") for d in plan[:3]])
    assert [d.palette for d in hard] == ["fire"] * 3  # hardstyle's drop is the style's own
    from amadeus.director.style import NAMED

    named = next(iter(NAMED))
    assert [d.palette for d in rep.apply("/x/n.wav", named, plan)] == [d.palette for d in plan]
