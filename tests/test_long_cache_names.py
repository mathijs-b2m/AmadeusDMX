"""A track with a very long title (a classical recording naming every performer) still gets its plan cached: the
cache's file names fit the disk."""

from pathlib import Path

from amadeus import pipeline


def test_a_long_title_still_fits_the_disk(tmp_path, monkeypatch):
    title = "Wolfgang Amadeus Mozart, Michael Finnissy, Academy of Ancient Music, Stephen Cleobury, Choir of King's " \
            "College, Cambridge - Requiem, K. 626_ Lacrimosa [streamed-c63affd9b32e]"  # fmt: skip
    wav = tmp_path / f"{title}.wav"
    wav.write_bytes(b"RIFF")
    monkeypatch.setattr(pipeline, "CACHE", tmp_path)
    monkeypatch.setattr(pipeline, "readable_audio", lambda p, c: Path(p))
    long = pipeline.plan_path(wav, "ollama:nimble", layout="g4-l2-s1-fog")
    assert len(long.name.encode()) <= pipeline.NAME_MAX
    base = long.name.split(".ollama-nimble.")[0]
    assert len(f"{base}.ollama-nimble.decisions-cache.json".encode()) <= pipeline.NAME_MAX
    long.write_text("{}")  # the disk takes it
    twin = tmp_path / f"{title[:-5]}X].wav"  # (the same long start: cut alike, still its own)
    twin.write_bytes(b"RIFF")
    assert pipeline.plan_path(twin, "ollama:nimble", layout="g4-l2-s1-fog") != long


def test_a_short_title_keeps_its_name(tmp_path, monkeypatch):
    wav = tmp_path / "Song.wav"
    wav.write_bytes(b"RIFF")
    monkeypatch.setattr(pipeline, "CACHE", tmp_path)
    monkeypatch.setattr(pipeline, "readable_audio", lambda p, c: Path(p))
    assert pipeline.plan_path(wav, "rules").name.startswith("Song.")
