"""A local decision model (nimble, director/llm.py): an unsure phrase is still the model's, and a section it only
guesses is the one the analysis hears."""

import pytest

from amadeus import aikey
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
