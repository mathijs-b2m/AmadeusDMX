"""The look counter: phrases the live show played, written down and counted."""

from amadeus.director.decision import Decision
from amadeus.show import looklog


def _d(movement, head_light="pulse", phrase=0):
    return Decision(phrase, 0.0, 10.0, "drop", "cool", "off", "pulse", "kick", head_light, movement, "sync",
                    "crowd", "white", "impact", "open", "dots", 3, "rules")  # fmt: skip


def test_counts_what_played_by_time(tmp_path):
    log = looklog.LookLog(tmp_path / "looks.jsonl")
    log.playing(("A", "a.mp3", 1, 0), lambda: "Track A", "openai", _d("still"), now=0.0)
    log.playing(("A", "a.mp3", 1, 0), lambda: "Track A", "openai", _d("still"), now=5.0)  # the same phrase
    log.playing(("A", "a.mp3", 1, 1), "Track A", "openai", _d("interleave", "steady", 1), now=30.0)
    log.playing(("A", "a.mp3", 1, 2), "Track A", "openai", _d("tilt_wave", phrase=2), now=40.0)
    log.playing(("A", "a.mp3", 1, 3), "Track A", "openai", _d("sweep", phrase=3), now=50.0)  # skipped past
    log.playing(None, "", "", None, now=50.4)
    entries = looklog.read(tmp_path / "looks.jsonl")
    assert [e["movement"] for e in entries] == ["still", "interleave", "tilt_wave"]  # (the 0.5 s one not counted)
    assert [e["seconds"] for e in entries] == [30.0, 10.0, 10.0]  # the time each was on
    assert entries[0]["track"] == "Track A" and entries[0]["director"] == "openai"
    text = looklog.summary(entries)
    assert "still" in text and "interleave" in text
    assert "never:" in text and "circle" in text.split("never:")[1]  # what never came up is listed


def test_close_writes_the_last_phrase(tmp_path):
    log = looklog.LookLog(tmp_path / "looks.jsonl")
    log.playing("k", "T", "rules", _d("circle"), now=0.0)
    log.close(now=12.0)
    assert looklog.read(tmp_path / "looks.jsonl")[0]["seconds"] == 12.0


def test_empty():
    assert "Nothing counted yet" in looklog.summary([])
