"""A key OpenAI refuses: the show goes on with the rules, the apps get a warning, and no rule plan passes as an AI
plan."""

from pathlib import Path
from types import SimpleNamespace

import httpx2 as httpx
import openai
import pytest

from amadeus import aikey
from amadeus.director.llm import KeyRefused, OpenAIDirector


def error(cls, status, code):
    response = httpx.Response(status, request=httpx.Request("POST", "https://api.openai.com/v1/x"))
    return cls("refused", response=response, body={"code": code})


EXPIRED = error(openai.AuthenticationError, 401, "invalid_api_key")
NO_CREDIT = error(openai.RateLimitError, 429, "insufficient_quota")
BUSY = error(openai.RateLimitError, 429, "rate_limit_exceeded")


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.setattr(aikey, "_problem", None)
    monkeypatch.setattr(aikey, "_checked", False)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")


def test_only_errors_about_the_key_count():
    assert aikey.classify(EXPIRED) == aikey.REJECTED
    assert aikey.classify(NO_CREDIT) == aikey.NO_CREDIT
    assert aikey.classify(BUSY) is None
    assert aikey.classify(TimeoutError()) is None


def test_note_keeps_the_warning_for_the_feed():
    assert not aikey.note(BUSY) and aikey.problem() is None
    assert aikey.note(EXPIRED) and aikey.problem() == aikey.REJECTED


def models(monkeypatch, result):
    calls = []

    def listing():
        calls.append(1)
        if isinstance(result, Exception):
            raise result

    monkeypatch.setattr(openai, "OpenAI", lambda **kw: SimpleNamespace(models=SimpleNamespace(list=listing)))
    return calls


def test_check_finds_a_refused_key_and_asks_once(monkeypatch):
    calls = models(monkeypatch, EXPIRED)
    assert aikey.check() == aikey.REJECTED
    assert aikey.check() == aikey.REJECTED
    assert len(calls) == 1


def test_check_without_a_network_warns_of_nothing_and_asks_again(monkeypatch):
    calls = models(monkeypatch, ConnectionError())
    assert aikey.check() is None
    assert aikey.check() is None
    assert len(calls) == 2


def test_check_without_a_key_asks_nothing(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY")
    assert aikey.check() is None and models(monkeypatch, EXPIRED) == []


def test_stood_in_is_any_rule_phrase_in_a_model_plan():
    rules, ai = SimpleNamespace(source="rules+guard"), SimpleNamespace(source="openai+hold")
    assert aikey.stood_in([rules])  # a key refused, or no answer at all: either way not the AI's plan
    assert aikey.stood_in([ai, rules])
    assert not aikey.stood_in([ai])  # a cached AI plan keeps playing
    assert not aikey.stood_in([SimpleNamespace(source="ollama-nimble")], "ollama:nimble")
    assert aikey.stood_in([rules], "ollama:nimble")


def test_out_of_credit_however_it_is_worded():
    assert aikey.classify(error(openai.APIStatusError, 402, None)) == aikey.NO_CREDIT
    typed = openai.RateLimitError("x", response=BUSY.response, body={"code": None, "type": "insufficient_quota"})
    assert aikey.classify(typed) == aikey.NO_CREDIT
    billing = openai.BadRequestError("Billing hard limit has been reached", response=BUSY.response, body={})
    assert aikey.classify(billing) == aikey.NO_CREDIT


def test_a_refused_key_is_asked_again_later_and_an_answer_clears_it(monkeypatch):
    now = [100.0]
    monkeypatch.setattr(aikey.time, "monotonic", lambda: now[0])
    assert aikey.may_ask()
    aikey.note(NO_CREDIT)
    assert not aikey.may_ask() and aikey.problem() == aikey.NO_CREDIT
    now[0] += aikey.RETRY_S
    assert aikey.may_ask() and aikey.problem() == aikey.NO_CREDIT  # the warning stays until OpenAI answers
    aikey.answered()
    assert aikey.problem() is None and aikey.may_ask()


def director(tmp_path: Path, answer):
    d = OpenAIDirector.__new__(OpenAIDirector)
    d.client = SimpleNamespace(decisions=SimpleNamespace(create=answer))
    d.model, d.questions, d.timings = "m", [], []
    d.cache, d.cache_file = {}, tmp_path / "cache.json"
    return d


def test_a_refused_key_is_asked_once_not_for_every_phrase(tmp_path):
    calls = []

    def answer(**kw):
        calls.append(kw)
        raise EXPIRED

    d = director(tmp_path, answer)
    with pytest.raises(openai.AuthenticationError):
        d._ask("phrase 1")
    aikey.note(EXPIRED)
    with pytest.raises(KeyRefused):
        d._ask("phrase 2")
    assert len(calls) == 1


def test_credit_added_the_director_asks_again_and_the_warning_goes(tmp_path, monkeypatch):
    now = [100.0]
    monkeypatch.setattr(aikey.time, "monotonic", lambda: now[0])
    aikey.note(NO_CREDIT)
    d = director(tmp_path, lambda **kw: SimpleNamespace(answers=[]))
    with pytest.raises(KeyRefused):
        d._ask("phrase 1")
    now[0] += aikey.RETRY_S
    assert d._ask("phrase 1") == {} and aikey.problem() is None


def plan_with(monkeypatch, tmp_path, decisions, cached=None):
    from amadeus import pipeline

    saved = []
    if cached is not None:
        (tmp_path / "plan.json").write_text("[]")
        monkeypatch.setattr(pipeline, "load_plan", lambda path: cached)
    a = SimpleNamespace(genre="house", style="", phrases=[])
    monkeypatch.setattr(pipeline, "analyze", lambda *args, **kw: a)
    monkeypatch.setattr(pipeline, "theme_of", lambda wav: None)
    monkeypatch.setattr(pipeline, "_sections_key", lambda a: "")
    monkeypatch.setattr(pipeline, "plan_path", lambda *args: tmp_path / "plan.json")
    monkeypatch.setattr(pipeline, "OpenAIDirector", lambda *args, **kw: None)
    monkeypatch.setattr(pipeline, "direct", lambda *args, **kw: decisions)
    monkeypatch.setattr(pipeline, "save_plan", lambda plan, path: saved.append(path))
    assert pipeline.get_plan(Path("x.wav"), "openai", False)[1] == decisions
    return saved


def test_rules_standing_in_are_not_kept_as_the_ai_plan(monkeypatch, tmp_path):
    aikey.note(EXPIRED)
    assert plan_with(monkeypatch, tmp_path, [SimpleNamespace(source="rules")]) == []


def test_rules_standing_in_without_a_word_about_the_key_are_not_kept_either(monkeypatch, tmp_path):
    assert plan_with(monkeypatch, tmp_path, [SimpleNamespace(source="rules")]) == []


def test_a_rule_plan_saved_as_the_ai_plan_is_planned_again(monkeypatch, tmp_path):
    ai = [SimpleNamespace(source="openai")]
    assert plan_with(monkeypatch, tmp_path, ai, cached=[SimpleNamespace(source="rules")]) != []


def test_an_ai_plan_is_kept(monkeypatch, tmp_path):
    assert plan_with(monkeypatch, tmp_path, [SimpleNamespace(source="openai")]) != []


def build(monkeypatch, source):
    from amadeus import pipeline
    from amadeus.rig.loader import load_rig
    from amadeus.show import tracks

    monkeypatch.setattr(pipeline, "get_plan", lambda *args, **kw: ("a", [SimpleNamespace(source=source)]))
    shows = tracks.TrackShows(load_rig("tests/sets/small.json"), "openai", Path("."))
    monkeypatch.setattr(shows, "_install", lambda f, a, p, d: shows.shows.__setitem__(f, (a, p, None, d)))
    shows.shows[__file__] = ("a", [], None, "rules")
    shows._build(__file__, first=False)
    build.last = shows
    return shows.progress(__file__)


def test_a_track_the_rules_stood_in_for_says_so_on_its_deck(monkeypatch):
    aikey.note(EXPIRED)
    st = build(monkeypatch, "rules")
    assert st["lights"] == "rules" and st["ai"] == "failed"


def test_a_cached_ai_plan_stays_an_ai_plan_with_a_refused_key(monkeypatch):
    aikey.note(EXPIRED)
    st = build(monkeypatch, "openai")
    assert st["lights"] == "openai" and st["ai"] == "done"


def test_a_track_the_rules_stood_in_for_is_planned_again_later(monkeypatch):
    from amadeus.show import tracks

    now = [100.0]
    monkeypatch.setattr(aikey.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(tracks.time, "monotonic", lambda: now[0])
    aikey.note(NO_CREDIT)
    build(monkeypatch, "rules")
    shows = build.last
    submitted = []
    monkeypatch.setattr(shows.pool, "submit", lambda *args: submitted.append(args))
    shows.get(__file__)
    assert submitted == []  # not at once: the refusal is fresh
    now[0] += aikey.RETRY_S
    shows.get(__file__)
    assert submitted == [(shows._build, __file__, False)]


def test_without_a_key_the_rules_light_the_track_and_nothing_fails(monkeypatch, tmp_path):
    """OpenAI chosen on a computer without a key: every track failed ("Missing credentials"), its AI icon at work
    for ever. Now the rules decide, the apps say why, and the track counts as prepared."""
    monkeypatch.delenv("OPENAI_API_KEY")
    d = OpenAIDirector(tmp_path / "cache.json")  # (no error)
    with pytest.raises(KeyRefused):
        d._ask("phrase 1")
    assert aikey.problem() == aikey.NO_KEY and not aikey.may_ask()
    st = build(monkeypatch, "rules")
    assert st["lights"] == "rules" and st["ai"] == "n/a"
    assert __file__ not in build.last.stood_in and __file__ not in build.last.failed  # not planned again and again
    build.last.set_director("rules")  # another model chosen: no warning any more
    assert aikey.problem() is None


def test_a_key_entered_later_is_asked(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY")
    aikey.note_missing()
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    assert aikey.may_ask()


def test_the_clock_stops_once_a_track_is_prepared():
    from amadeus.rig.loader import load_rig
    from amadeus.show import tracks

    shows = tracks.TrackShows(load_rig("tests/sets/small.json"), "openai", Path("."))
    shows._step(__file__, stems="running")
    assert shows.progress(__file__)["elapsed"] == 0
    shows._step(__file__, stems="done", ai="running")
    assert "elapsed" in shows.progress(__file__)
    shows._step(__file__, ai="done")
    st = shows.progress(__file__)
    assert "elapsed" not in st and "since" not in st  # (it ticked on all night: the card redrew every second)


@pytest.mark.parametrize("key, ai", [("", "n/a"), ("sk-test", None)])
def test_without_a_key_the_first_show_is_already_the_rules(monkeypatch, key, ai):
    from amadeus.rig.loader import load_rig
    from amadeus.show import tracks

    monkeypatch.setenv("OPENAI_API_KEY", key)
    shows = tracks.TrackShows(load_rig("tests/sets/small.json"), "openai", Path("."))
    monkeypatch.setattr(shows, "_look_up", lambda f: None)
    monkeypatch.setattr(shows, "_quick", lambda f: "rules")
    shows._first_show(__file__)
    assert shows.progress(__file__).get("ai") == ai


def test_ollama_not_running_is_found_out_at_once():
    import socket

    from amadeus.web.rig import _listening

    with socket.create_server(("127.0.0.1", 0)) as s:
        port = s.getsockname()[1]
        assert _listening(f"http://localhost:{port}") and _listening(f"http://127.0.0.1:{port}")
    assert not _listening(f"http://localhost:{port}")
    assert _listening("http://studio-pc:11434")  # another computer: asked itself


def test_a_step_that_crashes_does_not_stay_at_work(monkeypatch):
    from amadeus import pipeline
    from amadeus.rig.loader import load_rig
    from amadeus.show import tracks

    def crash(*args, **kw):
        raise RuntimeError("no such thing")

    monkeypatch.setattr(pipeline, "get_plan", crash)
    shows = tracks.TrackShows(load_rig("tests/sets/small.json"), "openai", Path("."))
    shows.shows[__file__] = (SimpleNamespace(genre="techno", style=""), [], None, "rules")
    shows._build(__file__, first=False)
    st = shows.progress(__file__)
    assert st["ai"] == "failed" and st["lights"] == "rules"


def test_a_copys_id_is_not_part_of_its_title():
    from amadeus.show.feed import shown, track_title

    assert shown("Brennan Heart - Adagio For Strings [streamed-4a00d7334fb5]") == "Brennan Heart - Adagio For Strings"
    assert track_title("/c/A - T [spotify-6SStk4CHslASlHdTXXURKt].m4a", 1) == "Deck 1: A - T.m4a"
    assert shown("Song [Extended Mix]") == "Song [Extended Mix]" and shown("Song [remix-2020]") == "Song [remix-2020]"
