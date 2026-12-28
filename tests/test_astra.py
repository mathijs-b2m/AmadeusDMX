"""The listening experiment (audio/astra.py): the contract, the answer while it streams, and what the feed is told."""

import json
import threading
import time
from types import SimpleNamespace as NS

import numpy as np
import pytest
import soundfile as sf

from amadeus.audio import astra

ANSWER = {
    "genre": {
        "name": "house",
        "subgenre": "tech house",
        "confidence": 0.8,
        "heard": "shuffled hats, {braces}, [and] \"quotes\"",
        "alternatives": [{"name": "house", "confidence": 0.5}, {"name": "techno", "confidence": 0.2}],
    },
    "bpm": 126.5,
    "sections": [
        {"start_s": 0.4, "label": "intro", "confidence": 0.9, "heard": "drums"},
        {"start_s": 4.0, "label": "groove", "confidence": 0.8, "heard": "bass in"},
        {"start_s": 6.0, "label": "groove", "confidence": 0.8, "heard": "hats"},
        {"start_s": 8.0, "label": "drop", "confidence": 1.4, "heard": "all in"},
        {"start_s": 99.0, "label": "outro", "confidence": 0.5, "heard": "past the end"},
    ],
}  # fmt: skip


def strict(schema: dict):
    """What strict structured outputs ask of every object."""
    if schema["type"] == "object":
        assert schema["additionalProperties"] is False and schema["required"] == list(schema["properties"])
        for p in schema["properties"].values():
            strict(p)
    elif schema["type"] == "array":
        strict(schema["items"])


def test_the_contract_is_strict_and_what_a_song_starts_with_comes_first():
    strict(astra.SCHEMA)
    assert list(astra.SCHEMA["properties"]) == ["genre", "bpm", "sections"]
    said = astra.prompt(212.34)
    assert said.index("STEP 1: the genre") < said.index("STEP 2: the tempo") < said.index("STEP 3: the sections")
    assert "212.3 seconds" in said and "{" not in said


def test_a_growing_answer_gives_only_whole_pieces():
    text = json.dumps(ANSWER)
    had = {}
    for n in range(len(text) + 1):
        got = astra.partial(text[:n])
        assert got.get("genre", ANSWER["genre"]) == ANSWER["genre"]
        assert got.get("bpm", 126.5) == 126.5  # never 12, nor 126
        assert got.get("sections", []) == ANSWER["sections"][: len(got.get("sections", []))]
        assert len(got) >= len(had)
        had = got
    assert had == ANSWER


def test_the_answer_is_made_whole():
    c = astra.clean(ANSWER, 12.0)
    assert [(s["start"], s["end"], s["label"]) for s in c["sections"]] == [
        (0.0, 4.0, "intro"),
        (4.0, 8.0, "groove"),
        (8.0, 12.0, "drop"),
    ]
    assert c["sections"][-1]["confidence"] == 1.0
    assert [g["name"] for g in c["genre"]["alternatives"]] == ["techno"]
    with pytest.raises(ValueError):
        astra.clean({**ANSWER, "sections": []}, 12.0)
    assert astra.clean({"genre": ANSWER["genre"]}, 12.0, whole=False)["sections"] == []


class Client:
    """OpenAI's side: the answer in small bits."""

    def __init__(self, status="completed", answer=ANSWER):
        self.responses, self.status, self.text = self, status, json.dumps(answer)

    def create(self, **asked):
        self.asked = asked
        for k in range(0, len(self.text), 7):
            yield NS(type="response.output_text.delta", delta=self.text[k : k + 7])
        usage = NS(input_tokens=10_000, output_tokens=1_000)
        yield NS(type=f"response.{self.status}", response=NS(status=self.status, usage=usage, error=None))


@pytest.fixture
def track(tmp_path, monkeypatch):
    monkeypatch.setattr(astra, "CACHE", tmp_path / "astra")
    f = tmp_path / "Artist - Secret Title.wav"
    sf.write(f, np.random.default_rng(1).normal(0, 0.1, (12 * 44100, 2)), 44100)
    return f


def test_the_sound_goes_out_without_its_name_and_the_answer_comes_in_pieces(track):
    client, told = Client(), []
    heard = astra.listen(track, client, tell=told.append)
    asked = client.asked
    assert asked["model"] == "gpt-6.3-astra" and asked["stream"] and asked["store"] is False
    audio, text = asked["input"][0]["content"]
    assert audio["type"] == "input_audio" and audio["audio_url"].startswith("data:audio/mpeg;base64,")
    assert "Secret" not in json.dumps(asked)
    assert "genre" in told[0] and told[0]["sections"] == []
    assert told[-1]["sections"][-1]["label"] == "drop"
    assert heard["cost"] == 0.12 and all("at" in s for s in heard["sections"])
    client.create = None  # kept: not asked (nor paid) again
    assert astra.listen(track, client) == heard


def test_the_track_is_sent_whole(track):
    import io

    data, duration = astra.encode(track)
    x, sr = sf.read(io.BytesIO(data))
    assert duration == 12.0 and sr == astra.RATE and x.ndim == 1
    assert abs(len(x) / sr - 12.0) < 0.1


def test_an_answer_cut_short_is_not_kept(track):
    with pytest.raises(ValueError):
        astra.listen(track, Client("incomplete"))
    assert astra.load(track) is None


def test_the_score():
    mine = {
        "bpm": 120.0,
        "genre": {"name": "house"},
        "sections": [
            {"start": 0, "end": 5, "label": "intro"},
            {"start": 5, "end": 8, "label": "buildup"},
            {"start": 8, "end": 12, "label": "drop"},
        ],
    }
    heard = astra.clean({**ANSWER, "sections": [{**s, "at": 5.0} for s in ANSWER["sections"]]}, 12.0)
    s = astra.score(mine, heard)
    assert s["same"] == round(8 / 12, 3) and s["genre"]
    assert (s["near"], s["ours"], s["theirs"], s["in_time"]) == (2, 2, 2, 1)


def _wait(listener, state):
    for _ in range(200):
        if (m := listener.take()) and m["state"] == state:
            return m
        time.sleep(0.01)
    raise AssertionError(f"never {state}")


def test_the_feed_hears_each_step_and_only_when_switched_on():
    a = NS(path="a.wav", bpm=126.0, genre="house", genre_source="ai")
    plan = [NS(start=0.0, end=4.0, section="intro"), NS(start=4.0, end=8.0, section="groove"),
            NS(start=8.0, end=12.0, section="groove")]  # fmt: skip
    on, go, asked = [False], threading.Event(), []

    def work(path, tell):
        asked.append(path)
        tell(astra.clean({"genre": ANSWER["genre"]}, 12.0, whole=False))
        go.wait(5)
        return {**astra.clean(ANSWER, 12.0), "answer": ANSWER}

    listener = astra.Listener(lambda: on[0], work)
    listener.playing(a, plan)
    assert listener.take() is None and not asked
    on[0] = True
    listener.playing(a, plan)
    m = _wait(listener, "hearing")
    assert [s["label"] for s in m["ours"]["sections"]] == ["intro", "groove"]
    go.set()
    m = _wait(listener, "done")
    assert "answer" not in m["heard"] and m["score"]["genre"]
    listener.playing(a, plan)  # planned again: our side anew, theirs not asked again
    assert _wait(listener, "done") and len(asked) == 1
    listener.playing(a, None)  # a stand-in plays: the comparison goes
    assert listener.take() == {"state": "off"}


def test_a_failure_is_said_and_never_raised():
    def work(path, tell):
        raise ValueError(astra.NO_KEY)

    listener = astra.Listener(lambda: True, work)
    listener.playing(NS(path="a.wav", bpm=0.0, genre="", genre_source="unknown"), [NS(start=0, end=9, section="intro")])
    assert _wait(listener, "failed")["error"] == astra.NO_KEY
