"""A local decision model (nimble, director/llm.py): an unsure phrase is still the model's, and a section it only
guesses is the one the analysis hears."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from amadeus import aikey, paths
from amadeus.director import OllamaDirector, RuleDirector, direct
from amadeus.director.decision import LAYER_NAMES
from tests.synthetic import synthetic_analysis


class Answers(OllamaDirector):
    """Nimble, with the same answer for every phrase."""

    sure, section_sure = 0.8, 0.8

    def _ask(self, prompt):
        def choice(name, value, sure):
            return {"type": "choice", "name": name, "choice": value, "confidence": sure,
                    "probabilities": [{"value": value, "probability": sure}]}  # fmt: skip

        layers = {q["name"]: q["choices"][0]["value"] for q in self.questions if q["name"] in LAYER_NAMES}
        said = {n: choice(n, v, self.sure) for n, v in layers.items()}
        return {**said, "section": choice("section", "groove", self.section_sure)}


@pytest.fixture
def analysis():
    return synthetic_analysis()


@pytest.fixture
def director(tmp_path):
    return Answers(tmp_path / "answers.json")


def test_a_phrase_it_is_unsure_about_is_still_its_own(analysis, director):
    """It was named "openai+hold": the whole plan counted as the rules standing in, and was never kept."""
    director.sure = 0.2
    plan = direct(analysis, director, verbose=False)
    assert any("+hold" in d.source for d in plan)
    assert all(d.source.startswith("ollama-nimble") for d in plan)
    assert not aikey.stood_in(plan, "ollama:nimble")


def test_a_guessed_section_is_the_one_the_analysis_hears(analysis, director):
    heard = [d.section for d in direct(analysis, RuleDirector(), verbose=False)]
    assert set(heard) != {"groove"}
    director.section_sure = 0.2  # (measured: nimble's groove at 0.29, its confidence 0.20)
    assert [d.section for d in direct(analysis, director, verbose=False)] == heard


def test_a_section_it_is_sure_of_is_its_own(analysis, director):
    assert direct(analysis, director, verbose=False)[0].section == "groove"


class Ollama(BaseHTTPRequestHandler):
    """Ollama's /v1/systemone with room for `room` questions beside the prompt."""

    room, asked = 8, []
    refusal = (400, "request (8483 tokens) exceeds the available context size (8448 tokens), try increasing it")

    def log_message(self, *args):
        pass

    def do_POST(self):
        questions = json.loads(self.rfile.read(int(self.headers["Content-Length"])))["questions"]
        Ollama.asked.append(len(questions))
        fits = len(questions) <= self.room
        said = {"answers": {n: self.answer(q) for n, q in questions.items()}}
        code, why = self.refusal
        body = json.dumps(said if fits else {"error": why}).encode()
        self.send_response(200 if fits else code)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def answer(self, q):
        if q["type"] == "score":
            return {"type": "score", "score": 1.0, "confidence": 0.8}
        first = next(iter(q["criteria"]))
        return {"type": "choice", "choice": first, "confidence": 0.8, "probabilities": {first: 0.8}}


@pytest.fixture
def ollama(monkeypatch):
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setattr(Ollama, "asked", [])
    server = ThreadingHTTPServer(("127.0.0.1", 0), Ollama)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    server.server_close()


@pytest.mark.parametrize("refusal", [Ollama.refusal, (500, "Context size has been exceeded.")], ids=["400", "500"])
def test_questions_that_do_not_fit_are_asked_in_parts(analysis, ollama, tmp_path, monkeypatch, refusal):
    """A 16 GB card: 27 of 29 phrases were refused, and the rules lit the track. One that only just doesn't fit is
    refused in other words."""
    monkeypatch.setattr(Ollama, "refusal", refusal)
    d = OllamaDirector(tmp_path / "answers.json", host=ollama)
    n = len(d.questions)
    plan = direct(analysis, d, verbose=False)
    assert all(x.source.startswith("ollama-nimble") for x in plan)
    assert all("intensity" in x.confidence and "section" in x.confidence for x in plan)  # the first and the last one
    assert Ollama.asked.count(n) == 1  # (learnt from the first phrase, not tried again for each)
    assert sum(k for k in Ollama.asked if k <= Ollama.room) == n * len(plan)


def test_a_prompt_that_never_fits_is_the_rules(analysis, ollama, tmp_path, monkeypatch):
    monkeypatch.setattr(Ollama, "room", 0)
    plan = direct(analysis, OllamaDirector(tmp_path / "answers.json", host=ollama), verbose=False)
    assert aikey.stood_in(plan, "ollama:nimble")


@pytest.mark.parametrize(
    "said, asked",
    [
        ("", "http://127.0.0.1:11434"),
        ("localhost", "http://127.0.0.1:11434"),
        ("localhost:1234", "http://127.0.0.1:1234"),
        ("http://localhost:11434/", "http://127.0.0.1:11434"),
        ("0.0.0.0", "http://127.0.0.1:11434"),
        ("studio-pc", "http://studio-pc:11434"),
        ("localhost.studio:1234", "http://localhost.studio:1234"),
        ("https://ollama.example.com", "https://ollama.example.com"),
    ],
)
def test_ollama_on_this_computer_is_asked_without_a_detour(monkeypatch, said, asked):
    """Windows waits 2 s on ::1 before it asks 127.0.0.1, for every request."""
    monkeypatch.setenv("OLLAMA_HOST", said)
    assert paths.ollama_host() == asked


def test_another_error_is_not_asked_again(analysis, ollama, tmp_path, monkeypatch):
    monkeypatch.setattr(Ollama, "room", 0)
    monkeypatch.setattr(Ollama, "refusal", (500, "model loading failed"))
    plan = direct(analysis, OllamaDirector(tmp_path / "answers.json", host=ollama), verbose=False)
    assert len(Ollama.asked) == len(plan) and aikey.stood_in(plan, "ollama:nimble")
