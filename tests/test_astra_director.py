"""The whole-song Astra director: measured moments, the contract, and an answer that becomes a plan (no network)."""

import json
from types import SimpleNamespace

import numpy as np
import pytest

from amadeus.audio.model import Phrase
from amadeus.director import astra as D
from amadeus.director.plan import direct
from amadeus.director.prompt import questions_for

FPS = 50.0


class Hits:
    t = np.array([30.0, 30.4, 45.0])
    strength = np.array([0.9, 0.8, 0.7])

    def __len__(self):
        return len(self.t)


def track(n=3, seconds=60.0):
    """Quiet, a climb of 20 dB from 20 to 30 s, loud, a silence at 40 s."""
    t = np.arange(int(seconds * FPS)) / FPS
    rms = np.interp(t, [0, 20, 30, 60], [-40.0, -40.0, -15.0, -15.0])
    rms[(t >= 40) & (t < 41)] = -90.0
    size = seconds / n
    phrases = [
        Phrase(i, i * size, (i + 1) * size, 8, 120.0, 50.0, 0.0, 50.0, 50.0, 50.0, 0.9, 1.0, 1.0, 0.0, 0.0)
        for i in range(n)
    ]
    hits = Hits()
    beats = np.arange(0, seconds, 0.5)
    onsets = {k: (beats, np.ones(len(beats))) for k in ("kick", "snare", "hat")}
    return SimpleNamespace(
        path="x.wav", duration=seconds, fps=FPS, bpm=120.0, rms_db=rms, phrases=phrases, hits=hits,
        beats=beats, downbeats=np.arange(0, len(beats), 4), onsets=onsets, bands_db={"bass": rms},
    )  # fmt: skip


def strict(node):
    if isinstance(node, dict):
        if node.get("type") == "object":
            assert node["additionalProperties"] is False and node["required"] == list(node["properties"])
        for v in node.values():
            strict(v)


def test_the_contract_is_strict_and_asks_for_nothing_unused():
    qs = questions_for(None)
    c = D.contract(qs)
    strict(c)
    assert list(c["properties"]) == ["idea", "looks", "blocks"]
    assert set(c["properties"]["blocks"]["items"]["properties"]) == {
        "at", "heard", "look", "changes", "energy", "section", "dynamics"}  # fmt: skip
    film = D.contract(qs, film=True)
    strict(film)
    assert set(film["properties"]["blocks"]["items"]["properties"]) == {"at", "heard", "section", "palette", "energy"}
    assert "looks" not in film["properties"]


def test_an_answer_in_short_names_is_read():
    b = {"at": 3.0, "heard": "x", "look": "A", "changes": ["formation=cross", "nonsense"], "energy": 4}
    got = D.received({"idea": {}, "looks": [], "blocks": [b]})["blocks"][0]
    assert got["start_s"] == 3.0 and "at" not in got
    assert got["changes"] == [{"layer": "formation", "value": "cross"}, {"layer": "nonsense", "value": ""}]


def test_what_is_asked_first_is_the_same_for_every_song():
    from amadeus.director.style import style_for

    one, two = (D.AstraDirector(style=style_for(g, None)) for g in ("techno", "disco"))
    assert D.fixed(one.every) == D.fixed(two.every) and D.contract(one.every) == D.contract(two.every)
    song = [D.of_the_song(D.options_of(d.questions), seed, d.style) for d, seed in ((one, "a"), (one, "b"), (two, "a"))]
    assert len(set(song)) == 3 and song[0] == D.of_the_song(D.options_of(one.questions), "a", one.style)
    assert set(one.style.palettes) <= set(D.options_of(one.every)["palette"])


def answer(qs):
    first = {q["name"]: q["choices"][0]["value"] for q in qs if q["type"] == "choice"}
    look = {k: v for k, v in first.items() if k not in D.PER_BLOCK}
    looks = [
        {**look, "id": "A", "name": "a", "plays_for": "", "movement": "pendulum"},
        {**look, "id": "B", "name": "b", "plays_for": "", "movement": "twister"},
    ]

    def block(at, look, energy, changes=()):
        return dict(start_s=at, heard="", section="groove", look=look, changes=list(changes), energy=energy, warmth=5,
                    dynamics="steady", why="because", confidence=0.8)  # fmt: skip

    grown = [{"layer": "formation", "value": "cross"}, {"layer": "aim", "value": "the moon"}]
    return {
        "idea": {"about": "a", "colours": "b", "held_back": "c", "biggest_at_s": 45},
        "looks": looks,
        "blocks": [block(0, "A", 1), block(29.7, "B", 7), block(48.6, "A", 10, grown)],
        "cues": [],
        "moments": [{"id": "m0", "kind": "hit", "t": 30.1, "end": 30.1, "size": 1.0}],
    }


def test_a_look_comes_back_and_grows(monkeypatch, capsys):
    a = track()
    d = D.AstraDirector()
    monkeypatch.setattr(d.fallback, "decide", lambda a, i, h: base(a, i))
    monkeypatch.setattr(d, "ask", lambda a: answer(d.questions))
    d.prepare(a)
    plan = direct(a, d, verbose=False)
    assert [p.start for p in plan] == [0, 30, 48.5]  # its own blocks, on the attack beside each
    assert [p.end for p in plan] == [30, 48.5, 60]
    assert a.phrases[1].loudness_pct > a.phrases[0].loudness_pct
    assert [p.start for p in a.own_phrases] == [0, 20, 40]  # ours are kept, for the comparison
    assert [p.movement for p in plan] == ["pendulum", "twister", "pendulum"]
    assert [p.intensity for p in plan] == [0, 2, 3]
    assert plan[2].formation == "cross"
    assert plan[2].aim != "the moon"  # a value no option has is left out
    assert {p.source for p in plan} == {D.SOURCE}


def base(a, i):
    from amadeus.director.decision import Decision

    p = a.phrases[i]
    return Decision(i, p.start, p.end, "groove", "cool", "dim", "pulse", "kick", "steady", "sweep", "sync", "crowd",
                    "base", "steady", "open", "dots", 1, "rules")  # fmt: skip


def test_without_an_answer_the_rules_light_our_own_phrases(monkeypatch):
    a, d = track(), D.AstraDirector()
    monkeypatch.setattr(d.fallback, "decide", lambda a, i, h: base(a, i))
    monkeypatch.setattr(d, "ask", lambda a: None)
    d.prepare(a)
    plan = direct(a, d, verbose=False)
    assert len(plan) == 3 and {p.source for p in plan} == {"rules"}


def test_a_block_the_next_follows_at_once_gives_way_and_one_past_the_end_is_left_out():
    a = track()
    assert D.snap([0, 10.1, 11.1, 31.0, 59.8], a, D.strong_hits(a)) == [0, None, 11, 31, None]
    assert D.snap([0, 0.8, 20.0], a, []) == [None, 0, 20]  # (the plan starts where the track does)


@pytest.mark.parametrize("gap", [0.5, 3.0, 9.0])
def test_a_held_breath_never_swallows_the_drop(gap, monkeypatch):
    """Greyhound: "Sudden vacuum" half a second before the drop left the rig dark for the whole drop."""
    a = track()
    a.synth_notes = None
    said = answer(questions_for(None))
    off = [{"layer": k, "value": v} for k, v in (("head_light", "off"), ("par_base", "off"), ("par_accent", "none"))]
    lit = [{"layer": "head_light", "value": "beat"}, {"layer": "par_base", "value": "dim"}]
    b = said["blocks"][0]
    said["blocks"] = [{**b, "start_s": t, "section": sec, "energy": e, "changes": c} for t, sec, e, c in (
        (0.0, "buildup", 6, lit), (20.0, "breakdown", 0, off), (20.0 + gap, "drop", 9, lit))]  # fmt: skip
    monkeypatch.setattr(D.AstraDirector, "ask", lambda d, a: said)
    d = D.AstraDirector()
    d.prepare(a)
    plan = direct(a, d, verbose=False)
    assert plan[-1].section == "drop" and plan[-1].head_light == "beat" and abs(plan[-1].start - 20.0 - gap) < 0.7
    dark = [p for p in plan if (p.head_light, p.par_base, p.par_accent) == ("off", "off", "none")]
    assert len(dark) == (gap == 3.0) and all(p.end - p.start <= D.BLACKOUT_S for p in dark)


def test_a_cut_isn_t_moved_to_a_bar_line_far_away():
    a = track()
    a.onsets = {}
    a.hits.t = a.hits.t + 100
    assert D.snap([0, 20.9], a, []) == [0, 20.9]  # (the bar lines are at 20 and 22)


def test_an_answer_is_kept_and_no_name_is_sent(monkeypatch, tmp_path):
    import openai

    from amadeus.audio import astra

    sent = []
    read = SimpleNamespace(cached_tokens=10000, cache_write_tokens=0)

    class Client:
        def __init__(self, **kw):
            self.responses = self

        def create(self, **kw):
            sent.append(kw)
            said = answer(questions_for(None))
            for b in said["blocks"]:
                b["at"], b["changes"] = b.pop("start_s"), ["formation=cross"]
            text = json.dumps(said)
            took = SimpleNamespace(input_tokens=11000, output_tokens=1000, input_tokens_details=read)
            return SimpleNamespace(status="completed", output_text=text, usage=took)

    monkeypatch.setenv("OPENAI_API_KEY", "test")
    monkeypatch.setattr(D.aikey, "may_ask", lambda: True)
    monkeypatch.setattr(openai, "OpenAI", Client)
    monkeypatch.setattr(astra, "encode", lambda p: (b"mp3", 60.0))
    monkeypatch.setattr(D, "CACHE", tmp_path)
    a = track()
    a.path = str(tmp_path / "Secret Artist - Secret Title.wav")
    (tmp_path / "Secret Artist - Secret Title.wav").write_bytes(b"sound")
    one = D.AstraDirector().ask(a)
    # measured again, another tempo, another name: the same recording isn't paid for twice
    a.bpm, a.hits = 87.0, None
    a.path = str(tmp_path / "copy.wav")
    (tmp_path / "copy.wav").write_bytes(b"sound")
    two = D.AstraDirector().ask(a)
    assert len(sent) == 1 and one == two
    assert one["asked"]["cost"] == pytest.approx(0.052) and one["asked"]["cached"] == 10000
    assert one["blocks"][0]["start_s"] == 0 and one["blocks"][0]["changes"][0]["value"] == "cross"
    assert "Secret" not in json.dumps(sent[0]["input"])
    first, sound, song = sent[0]["input"][0]["content"]  # what is the same for every song comes first, for the cache
    assert first["prompt_cache_breakpoint"] and sound["type"] == "input_audio" and "60.0 seconds" in song["text"]
    assert "60.0" not in first["text"]
    (tmp_path / "copy.wav").write_bytes(b"another sound entirely")
    D.AstraDirector().ask(a)
    assert len(sent) == 2
