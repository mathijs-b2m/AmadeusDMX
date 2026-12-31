"""Songs whose drums are the show (amadeus/timecode/groove.py): boom and clap told apart, a fill found where the drummer
breaks the pattern, and the lights playing both."""

from types import SimpleNamespace

import numpy as np

from amadeus.timecode import groove, hard

SR = 22050
BEAT = 0.48
BAR = 4 * BEAT
BOOMS, CLAPS = (0, 4, 8, 12), (3, 6, 11, 14)  # reggaeton: boom on the beat, the claps 3+3+2 around it
N = 16


def drums(bar_of, bars=N):
    y = np.random.default_rng(3).normal(0, 1e-4, int((bars * BAR + 1) * SR))
    k = np.arange(int(0.09 * SR)) / SR
    boom = np.sin(2 * np.pi * 60 * k) * np.exp(-k / 0.04)
    noise = np.random.default_rng(4).normal(0, 1, len(k))
    clap = 0.5 * noise * np.exp(-k / 0.02)
    for b in range(bars):
        for slots, sound in zip(bar_of(b), (boom, clap)):
            for s in slots:
                i = int((b + s / 16) * BAR * SR)
                y[i : i + len(k)] += 0.7 * sound
    return y.astype(np.float32), [(b * BAR, (b + 1) * BAR) for b in range(bars)]


def heard(bar_of, bars=N):
    y, lines = drums(bar_of, bars)
    return groove.read(groove.hits(y, SR), lines)


def beat(b):
    return BOOMS, CLAPS


def filled(b):  # bar 9: the drums stop halfway, three hits in triplets bring them back
    return ((0, 4, 12, 13.33, 14.67), (3, 6)) if b == 9 else beat(b)


def test_boom_and_clap_are_told_apart():
    g = heard(beat)
    assert len(g.bars) == N and not g.fills
    for a, _ in g.bars[1:]:
        got = {round((t - a) / BAR * 16): (boom, clap) for t, boom, clap, _ in g.within(a, a + BAR)}
        assert {s for s, (boom, _) in got.items() if boom} == set(BOOMS)
        assert set(CLAPS) <= {s for s, (_, clap) in got.items() if clap}


def test_a_fill_runs_from_where_the_drums_stop_to_the_bar_line():
    g = heard(filled)
    assert len(g.fills) == 1
    a, b = g.fills[0]
    assert abs(b - 10 * BAR) < 0.01 and 9 * BAR + 6 / 16 * BAR < a < 9 * BAR + 0.75 * BAR
    assert len(g.within(a, b)) == 3


def test_bars_without_drums_are_left_alone_and_a_song_without_a_pattern_has_none():
    g = heard(lambda b: ((), ()) if b < 6 else beat(b))
    assert len(g.bars) == N - 6
    assert heard(lambda b: ((), ())) is None
    rng = np.random.default_rng(5)
    loose = [(tuple(rng.choice(16, 2, False)), tuple(rng.choice(16, 2, False))) for _ in range(N)]
    assert heard(lambda b: loose[b]) is None


def test_only_songs_about_their_drums_are_led_by_them():
    g = heard(beat)
    assert groove.leads(g, "reggaeton") and groove.leads(g, "hiphop") and groove.leads(g, "pop")
    assert not groove.leads(g, "house") and not groove.leads(None, "reggaeton")
    straight = heard(lambda b: (BOOMS, (4, 12)))
    assert groove.leads(straight, "hiphop") and not groove.leads(straight, "pop")


def show(g, groups, wash=("w1", "w2"), lamps=("s",)):
    block = {"role": "groove", "heard": "", "colour": "blue", "accent": "cyan", "heads": "solo", "washes": "glow",
             "strobes": "off", "move": "still"}  # fmt: skip
    r = {"story": "", "held_back": "", "hook": {"heard": "", "plays": "lead"}, "shots": [],
         "blocks": [{**block, "t": 0.0, "end": N * BAR}]}  # fmt: skip
    roles = SimpleNamespace(groups=groups, featured=[], wash=[0] if wash else [])
    fams = [{"units": [[w] for w in wash]}]
    beats = np.arange(0, 4 * N + 1) * BEAT
    kicks = SimpleNamespace(t=beats)
    return hard.Writer(r, roles, fams, list(lamps), {"kick": kicks}, beats, beats[::4], N * BAR, 0.0,
                       drums=g).write()  # fmt: skip


def test_every_rig_plays_the_fill_with_everything_and_is_dark_where_the_drums_stop():
    g = heard(filled)
    a, b = g.fills[0]
    for groups, wash in (([["a"], ["b"], ["c"], ["d"]], ("w1", "w2")), ([["a"], ["b"]], ()), ([["a"]], ("w1",)),
                         ([["a"]], ()), ([], ("w1",))):  # fmt: skip
        cues = show(g, groups, wash)["cues"]
        every = {i for q in groups for i in q} | set(wash)
        for t in [x for x, *_ in g.within(a, b)] + [b]:
            lit = {i for c in cues if abs(c["t"] - t) < 0.03 for i in c["ids"]}
            assert every <= lit and "s" in lit
        first = g.within(a, b)[0][0]
        before = [c["t"] + c["hold"] + c["rel"] for c in cues if c["t"] < first - 0.03]
        assert max(before) < first - 0.05
        for t, *_ in g.within(BAR, 9 * BAR):  # every hit of the pattern is seen
            assert any(abs(c["t"] - t) < 0.03 for c in cues)


def test_boom_and_clap_have_lights_of_their_own():
    g = heard(beat)
    cues = show(g, [["a"], ["b"], ["c"], ["d"]])["cues"]
    on = lambda t: {i for c in cues if abs(c["t"] - t) < 0.03 for i in c["ids"]}  # noqa: E731
    boom, clap = on(4 * BAR + BAR / 4), on(4 * BAR + 3 * BAR / 16)
    assert boom and clap and not boom & clap
