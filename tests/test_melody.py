"""Where the melody leads (amadeus/timecode/melody.py), and the show around it: the heads play it while it sounds and
the beat while it doesn't, the other lights carry the rest."""

from types import SimpleNamespace

import numpy as np

from amadeus.timecode import hard, melody, steps, turns

BEAT = 60 / 146
BAR = 4 * BEAT
RIFF = (0, 2, 4, 12, 16, 18, 20, 24, 28)  # Showtek's FTS, in thirty-seconds
N = 16
LINES = [(b * BAR, (b + 1) * BAR) for b in range(N)]


def notes(bar_of):
    t = np.array([(b + p / 32) * BAR for b in range(N) for p in bar_of(b)])
    one = np.ones(len(t))
    return steps.Steps(t, 0.05 * one, 0.5 * one, one)


def riff(b):
    return RIFF if 4 <= b < 12 else ()


def level(bar_of):
    return np.array([-20.0 if bar_of(b) else -70.0 for b in range(N)])


def test_a_riff_that_comes_back_leads_and_loose_notes_do_not():
    _, leads = melody.read(notes(riff), level(riff), LINES)
    assert len(leads) == 1 and np.allclose(leads[0], (4 * BAR, 12 * BAR))
    rng = np.random.default_rng(2)
    loose = [tuple(sorted(rng.choice(32, 9, False))) for _ in range(N)]
    assert not melody.read(notes(lambda b: loose[b]), np.full(N, -20.0), LINES)[1]
    assert not melody.read(notes(lambda b: tuple(range(32))), np.full(N, -20.0), LINES)[1]


def test_a_bar_that_varies_belongs_to_it_and_a_quiet_leak_does_not():
    other = lambda b: (0, 8, 14, 22, 30) if b == 8 else riff(b)  # noqa: E731
    assert len(melody.read(notes(other), level(other), LINES)[1]) == 1
    loud = level(riff)
    loud[4:8] = -45.0
    assert np.allclose(melody.read(notes(riff), loud, LINES)[1], [(8 * BAR, 12 * BAR)])


def test_the_last_bar_of_a_line_belongs_to_it_when_its_own_notes_go_on():
    """MORTEN's "London", 0:52: the stabs go on, one or two of them missing."""
    ending = lambda b: (12, 18, 24) if b == 12 else riff(b)  # noqa: E731
    assert np.allclose(melody.read(notes(ending), level(ending), LINES)[1], [(4 * BAR, 13 * BAR)])
    another = lambda b: (6, 14, 22) if b == 12 else riff(b)  # noqa: E731
    assert np.allclose(melody.read(notes(another), level(another), LINES)[1], [(4 * BAR, 12 * BAR)])


def test_a_note_the_kick_hides_comes_from_the_whole_recording():
    hidden = lambda b: tuple(p for p in riff(b) if p or b < 8)  # noqa: E731
    got, _ = melody.read(notes(hidden), level(hidden), LINES, notes(riff))
    assert np.min(np.abs(got.t - 10 * BAR)) < 0.01


def show(heads="answer", role="drop", groups=(("a",), ("b",), ("c",), ("d",)), wash=("w",), beat=True, star=()):
    m, leads = melody.read(notes(riff), level(riff), LINES)
    block = {"role": role, "heard": "", "colour": "blue", "accent": "cyan", "heads": heads, "washes": "hook",
             "strobes": "off", "move": "still"}  # fmt: skip
    r = {"story": "", "held_back": "", "hook": {"heard": "", "plays": "lead"}, "shots": [],
         "blocks": [{**block, "t": 0.0, "end": N * BAR}]}  # fmt: skip
    roles = SimpleNamespace(groups=[list(g) for g in groups], featured=list(star), wash=[0] if wash else [])
    beats = np.arange(0, 4 * N + 1) * BEAT
    lanes = {"kick": SimpleNamespace(t=beats if beat else np.zeros(0))}
    w = hard.Writer(r, roles, [{"units": [[x] for x in wash]}], [], lanes, beats, beats[::4], N * BAR, 0.0,
                    melody=m, leads=leads)  # fmt: skip
    return w.write()["cues"]


def on(cues, ids, a, b):
    return sorted({round(c["t"], 3) for c in cues if a - 0.02 <= c["t"] < b - 0.02 and set(ids) & set(c["ids"])})


def test_the_heads_play_the_melody_and_the_other_lights_the_kick():
    cues, a = show(), 6 * BAR
    assert np.allclose(on(cues, "abcd", a, a + BAR), [a + p / 32 * BAR for p in RIFF], atol=0.002)
    assert np.allclose(on(cues, "w", a, a + BAR), [a + k * BEAT for k in range(4)], atol=0.002)
    assert {i for c in cues if a <= c["t"] < a + BAR for i in c["ids"]} == set("abcdw")


def test_without_a_melody_the_heads_play_the_beat():
    for heads in ("hook", "solo"):
        a = 13 * BAR
        assert np.allclose(on(show(heads), "abcd", a, a + BAR), [a + k * BEAT for k in range(4)], atol=0.002)


def test_small_rigs_and_quiet_parts():
    a = 6 * BAR
    want = [a + p / 32 * BAR for p in RIFF]
    cues = show(groups=(("a",), ("b",)), wash=())  # two groups, nothing else: one the melody, one the beat
    assert np.allclose(on(cues, "a", a, a + BAR), want, atol=0.002)
    assert np.allclose(on(cues, "b", a, a + BAR), [a + k * BEAT for k in range(4)], atol=0.002)
    assert np.allclose(on(show(groups=(("a",),), wash=()), "a", a, a + BAR), want, atol=0.002)
    assert np.allclose(on(show(groups=()), "w", a, a + BAR), want, atol=0.002)
    cues = show("solo", "break", star=("b",), beat=False)  # (a solo that holds, holds)
    assert len(on(cues, "abcd", a, a + BAR)) <= 1


def synth(at, bars=8, sr=8000, soft=()):
    """A separated part with a pluck on these triplet places (24 to the bar) of every bar, and quieter ones."""
    y = np.zeros(int((bars + 1) * BAR * sr), np.float32)
    t = []
    for b in range(bars):
        for p, amp in [*((p, 0.5) for p in at), *((p, 0.02) for p in soft)]:
            x = (b + p / 24) * BAR
            t.append(x)
            i = int(x * sr)
            y[i : i + int(0.08 * sr)] += amp * np.sin(np.arange(int(0.08 * sr)) * 2 * np.pi * 415 / sr)
    t = np.sort(np.array(t))
    one = np.ones(len(t))
    return melody.Synth(y, sr, steps.Steps(t, 0.05 * one, 0.5 * one, one))


PLUCK = (2, 4, 8, 10, 14, 16, 22)  # Shot Me Down: kick, da-da, kick, da-da


def test_a_riff_in_triplets_leaves_out_the_kick_that_leaks_into_it():
    got = synth(PLUCK, soft=(0, 6, 12, 18)).triplets(LINES[:8])
    assert np.allclose(got.t[:7], [p / 24 * BAR for p in PLUCK], atol=0.003) and (got.vel == 1).all()
    assert synth((2,)).triplets(LINES[:8]) is None  # hardly plays: the whole recording's steps, as before


def test_a_pluck_whose_attack_is_hidden_still_plays():
    s = synth(PLUCK)
    keep = np.abs(s.steps.t - (3 + 8 / 24) * BAR) > 0.01
    s.steps = steps.Steps(s.steps.t[keep], s.steps.dur[keep], s.steps.high[keep], s.steps.vel[keep])
    assert np.min(np.abs(s.triplets(LINES[:8]).t - (3 + 8 / 24) * BAR)) < 0.005


def test_the_pairs_of_a_pluck_go_from_side_to_side_and_the_kick_to_the_others():
    own = synth(PLUCK).triplets(LINES[:8])
    roles = SimpleNamespace(groups=[["a"], ["b"]], featured=[], wash=[0])
    beats = np.arange(0, 33) * BEAT
    r = {"story": "", "held_back": "", "hook": {"heard": "", "plays": "lead"}, "shots": [], "blocks": []}
    w = hard.Writer(
        r, roles, [{"units": [["w"]]}], [], {"kick": SimpleNamespace(t=beats)}, beats, beats[::4], 8 * BAR, 0.0
    )
    b = {"t": 0.0, "end": BAR, "role": "drop", "colour": "blue", "accent": "cyan", "heads": "hook", "washes": "kicks",
         "strobes": "off"}  # fmt: skip
    w.pluck(b, 0.0, BAR, own)
    heads = sorted((round(c["t"] / BAR * 24), c["ids"][0]) for c in w.cues if c["ids"] != ["w"])
    assert [h[0] for h in heads] == list(PLUCK)
    for x, y in ((0, 1), (2, 3), (4, 5)):
        assert heads[x][1] != heads[y][1]
    assert np.allclose(sorted(c["t"] for c in w.cues if c["ids"] == ["w"]), beats[:4], atol=0.002)


def test_notes_that_fall_anywhere_are_no_riff_in_triplets():
    rng = np.random.default_rng(3)
    assert synth(tuple(np.sort(rng.uniform(0, 23, 8)))).triplets(LINES[:8]) is None


def test_a_high_and_a_low_voice_that_answers_take_turns_on_the_two_sides():
    sr, bars = 11025, LINES[:4]  # Syren's drop: a yelp that falls away, a sixteenth later a low note under it
    y = np.zeros(int(5 * BAR * sr))
    calls = [(b + p / 16) * BAR for b in range(4) for p in (1, 4, 7, 10, 13)]
    answers = [t + BAR / 16 for t in calls]
    for at, hz, amp in ((calls, 1200, 0.5), (answers, 170, 0.5)):
        x = np.arange(int(0.12 * sr)) / sr
        for t in at:
            i = int(t * sr)
            y[i : i + len(x)] += amp * np.sin(2 * np.pi * hz * x) * np.exp(-25 * x) * np.minimum(x / 0.004, 1)
    got = turns.measure(y, sr, bars)
    assert np.allclose(got.spans, [(0, 4 * BAR)]) and [h for _, h in got.within(BAR, 2 * BAR)] == [True, False] * 5
    assert np.allclose([t for t, h in got.within(BAR, 2 * BAR) if h], calls[5:10], atol=0.025)
    assert not turns.measure(np.where(y != 0, 0.3 * np.sin(np.arange(len(y)) * 0.6), 0), sr, bars).spans
    m = melody.Synth(y, sr, notes(lambda b: ()))
    roles = SimpleNamespace(groups=[["a"], ["b"]], featured=[], wash=[0])
    block = {"t": 0.0, "end": 4 * BAR, "role": "drop", "heard": "", "colour": "blue", "accent": "cyan",
             "heads": "kicks", "washes": "kicks", "strobes": "off", "move": "still"}  # fmt: skip
    r = {"story": "", "held_back": "", "hook": {"heard": "", "plays": "lead"}, "shots": []}
    r["blocks"] = [block]
    beats = np.arange(0, 21) * BEAT
    lanes = {"kick": SimpleNamespace(t=beats)}
    w = hard.Writer(r, roles, [{"units": [["w"]]}], [], lanes, beats, beats[::4], 4 * BAR, 0.0,
                    melody=notes(lambda b: ()), synth=m)  # fmt: skip
    cues = w.write()["cues"]
    assert len(on(cues, "a", BAR, 2 * BAR)) == 5 == len(on(cues, "b", BAR, 2 * BAR))
    assert not set(on(cues, "a", BAR, 2 * BAR)) & set(on(cues, "b", BAR, 2 * BAR))


def test_a_bar_comes_back_with_a_note_one_place_off():
    row = lambda *p: np.isin(np.arange(32), p)  # noqa: E731
    one, two = row(4, 10, 16, 22, 26, 28, 30), row(4, 10, 16, 22, 26, 27)  # Syren, 2:20
    assert melody.returns([one, two], np.ones(2, bool)) == [0, 1]
    assert not melody.returns([one, row(0, 6, 7, 12, 13, 19)], np.ones(2, bool))
    full = np.ones(32, bool)
    assert melody.again(one, full) <= 0.5  # (a full bar has a note near everything: that says nothing)


def written(feel=1.0, drums_in=0.0, roles_=("intro", "groove", "build", "drop"), washes="kicks", row=()):
    """Forty bars, a quarter of them to each part, a riff all the way through."""
    lines = [(b * BAR, (b + 1) * BAR) for b in range(80)]
    t = np.array([(b + p / 32) * BAR for b in range(80) for p in RIFF])
    one = np.ones(len(t))
    s = steps.Steps(t, 0.05 * one, 0.5 * one, one)
    look = {"heard": "", "colour": "blue", "accent": "cyan", "heads": "hook", "washes": washes, "strobes": "bar"}
    blocks = [{**look, "move": "snap", "role": x, "t": k * 20 * BAR, "end": (k + 1) * 20 * BAR}
              for k, x in enumerate(roles_)]  # fmt: skip
    r = {"story": "", "held_back": "", "hook": {"heard": "", "plays": "lead"}, "shots": [], "blocks": blocks}
    roles = SimpleNamespace(groups=[["a"], ["b"], ["c"]], featured=[], wash=[0])
    beats = np.arange(0, 321) * BEAT
    lanes = {"kick": SimpleNamespace(t=beats[beats > drums_in])}
    w = hard.Writer(r, roles, [{"units": [["w"]]}], ["w"], lanes, beats, beats[::4], 80 * BAR, 0.0, melody=s,
                    leads=[(0, lines[-1][1])], drums_in=drums_in, feel=feel, row=row)  # fmt: skip
    return w.write(), blocks


def test_an_intro_without_drums_stays_calm_and_grows():
    out, blocks = written(drums_in=40 * BAR)
    assert [b["role"] for b in blocks] == ["intro", "intro", "build", "drop"]
    end = 40 * BAR
    assert not [c for c in out["cues"] if c["t"] < end - 0.1] and not [s for s in out["strobes"] if s["t"] < end - 0.1]
    top = lambda a, b: max((k[1] for f in out["fades"] for k in f["keys"] if a <= k[0] < b), default=0)  # noqa: E731
    assert 0 < top(0, 0.25 * end) < top(0.4 * end, 0.6 * end) < top(0.8 * end, end)
    out, blocks = written(drums_in=0.0)
    assert blocks[1]["role"] == "groove" and [c for c in out["cues"] if c["t"] < end]


def pumped(feel):
    return written(feel=feel, washes="pump")[0]


def test_the_feel_dial_tames_a_show():
    per_light = lambda out: np.diff(on(out["cues"], "a", 0, 80 * BAR))  # noqa: E731
    epic, half, calm = (written(feel=f)[0] for f in (1.0, 0.5, 0.1))
    assert len(epic["cues"]) > 1.5 * len(half["cues"]) > 1.5 * len(calm["cues"]) > 0
    assert per_light(half).min() >= 0.9 * BEAT and per_light(calm).min() >= 2.5 * BEAT
    assert epic["strobes"] and not calm["strobes"]
    swells = lambda out: sum(b[1] - a[1] > 0.2 for f in out["fades"] for a, b in zip(f["keys"], f["keys"][1:]))  # noqa: E731
    assert swells(pumped(1.0)) > 2.5 * swells(pumped(0.1)) > 0
    assert np.mean([c["rel"] for c in calm["cues"]]) > 3 * np.mean([c["rel"] for c in epic["cues"]])


def test_a_build_that_holds_back_does_so_though_there_is_a_melody():
    a = 6 * BAR
    riff_ = [a + p / 32 * BAR for p in RIFF]
    for role in ("build", "groove", "intro"):
        for heads in ("beams", "alternate"):
            assert len(on(show(heads, role), "abcd", a, a + BAR)) < len(riff_)
        assert np.allclose(on(show("hook", role), "abcd", a, a + BAR), riff_, atol=0.002)


def test_a_rattle_is_played_by_the_row_against_itself():
    """1, 3 against 2, 4 in the last two of every four bars that rattle, and the rest of the rig is the kick."""
    rattle = np.arange(16) * 2 + 0.0
    global RIFF
    was, RIFF = RIFF, rattle
    try:
        roles_ = ("intro", "groove", "build", "drop")
        out, _ = written(roles_=roles_, row=["a", "b", "c", "d"])
        plain, _ = written(roles_=roles_)
        few, _ = written(roles_=roles_, row=["a", "b", "c"])
        calm, _ = written(roles_=roles_, row=["a", "b", "c", "d"], feel=0.2)
    finally:
        RIFF = was
    first = 60 * BAR
    x = first + 6 * BAR
    odd, even = on(out["cues"], "a", x, x + BAR), on(out["cues"], "b", x, x + BAR)
    assert np.allclose(odd, on(out["cues"], "c", x, x + BAR)) and np.allclose(even, on(out["cues"], "d", x, x + BAR))
    assert np.allclose(sorted([*odd, *even]), x + rattle / 32 * BAR, atol=0.002) and not set(odd) & set(even)
    assert len(on(out["cues"], "w", x, x + BAR)) == 4  # (the kick, on the others)
    y = first + 4 * BAR  # (the first two of the four are the groups', as before)
    assert np.allclose(on(out["cues"], "abc", y, y + BAR), on(plain["cues"], "abc", y, y + BAR))
    assert few["cues"] == plain["cues"]
    assert not any(k["lane"] == "steps" and set(k["ids"]) == {"a", "c"} for k in calm["cues"])


def test_a_voice_in_a_rhythm_leads_where_it_is_over_the_synths():
    """MORTEN's "London", 0:18: the same syllables again and again."""
    quiet, loud = np.full(N, -40.0), np.full(N, -20.0)
    _, got = melody.chants(notes(riff), level(riff), quiet, LINES)
    assert np.allclose(got, LINES[4:12])
    assert not melody.chants(notes(riff), level(riff), loud, LINES)[1]  # as loud as the synths: not on top
    short = lambda b: RIFF if 4 <= b < 7 else ()  # noqa: E731
    assert not melody.chants(notes(short), level(short), quiet, LINES)[1]


def test_a_buzzing_sound_is_told_from_a_smooth_one():
    sr = 22050
    t = np.arange(sr) / sr
    tone = 0.3 * np.sin(2 * np.pi * 900 * t)
    none = steps.Steps(*(np.zeros(0) for _ in range(4)))
    assert melody.Synth(tone * (1 + 0.6 * np.sin(2 * np.pi * 80 * t)), sr, none).buzzes(0.2, 0.1)
    assert not melody.Synth(tone, sr, none).buzzes(0.2, 0.1)
    assert not melody.Synth(tone, sr, none).buzzes(5.0, 0.1)  # past the end


def voiced(role, buzzing=True, gap=0.0, chants=(), stabs=(6, 12, 18, 30)):
    """Sixteen bars of loose stabs, or of a voice, on heads a–d in one row and a wash w."""
    r = {"story": "", "held_back": "", "hook": {"heard": "", "plays": "lead"}, "shots": [], "blocks": [
        {"role": role, "heard": "", "colour": "blue", "accent": "cyan", "heads": "answer", "washes": "kicks",
         "strobes": "off", "move": "still", "t": 0.0, "end": N * BAR}]}  # fmt: skip
    silent = SimpleNamespace(spans=[], within=lambda a, b: [])
    synth = SimpleNamespace(buzzes=lambda t, dur: buzzing, more=[], chant=notes(lambda b: (0, 6, 14, 22)),
                            chants=list(chants), turns=lambda bars: silent)  # fmt: skip
    roles = SimpleNamespace(groups=[["a"], ["b"], ["c"], ["d"]], featured=[], wash=[0])
    beats = np.arange(0, 4 * N + 1) * BEAT
    w = hard.Writer(r, roles, [{"units": [["w"]]}], [], {"kick": SimpleNamespace(t=beats)}, beats, beats[::4], N * BAR,
                    gap, melody=notes(lambda b: stabs), leads=[] if chants else [(0.0, N * BAR)], synth=synth,
                    row=["a", "b", "c", "d"])  # fmt: skip
    return w.write()


def test_a_stab_that_buzzes_is_a_strobe_burst_of_all_its_heads():
    show, x = voiced("drop"), 5 * BAR + 12 / 32 * BAR
    [q] = [q for q in show["strobes"] if x - 0.02 <= q["t"] < x + 0.3]
    assert sorted(q["ids"]) == ["a", "b", "c", "d"] and abs(q["t"] - x) < 0.002
    assert q["hz"] == [[q["t"], hard.BUZZ_HZ]] and 0.14 < q["end"] - q["t"] < 0.36
    assert on(show["cues"], "abcd", x, x + 0.3) == [round(q["t"], 3)]  # one hit under it, for a set without strobes
    for smooth in (voiced("drop", buzzing=False), voiced("drop", gap=0.25)):  # no buzz, or a flash limit
        assert not any("hz" in q for q in smooth["strobes"])
        assert len(on(smooth["cues"], "abcd", x, x + 0.3)) == 1


def test_each_syllable_of_a_chant_takes_the_other_side():
    cues, x = voiced("intro", chants=LINES[4:8])["cues"], 5 * BAR
    first, second = on(cues, "a", x, x + BAR), sorted({*on(cues, "abcd", x, x + BAR)} - {*on(cues, "a", x, x + BAR)})
    assert len(first) == len(second) == 2
    assert np.allclose(sorted([*first, *second]), x + np.array([0, 6, 14, 22]) / 32 * BAR, atol=0.002)
    assert len(on(cues, "w", x, x + BAR)) == 4  # the kick
