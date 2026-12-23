"""A track with a very long title (a classical recording naming every performer) still gets its plan cached: the
cache's file names fit the disk."""

from pathlib import Path

from amadeus import pipeline, system


def test_a_long_title_still_fits_the_disk(tmp_path, monkeypatch):
    title = "Wolfgang Amadeus Mozart, Michael Finnissy, Academy of Ancient Music, Stephen Cleobury, Choir of King's " \
            "College, Cambridge - Requiem, K. 626_ Lacrimosa [streamed-c63affd9b32e]"  # fmt: skip
    wav = tmp_path / f"{title}.wav"
    wav.write_bytes(b"RIFF")
    monkeypatch.setattr(pipeline, "CACHE", tmp_path)
    monkeypatch.setattr(pipeline, "readable_audio", lambda p, c: Path(p))
    long = pipeline.plan_path(wav, "ollama:nimble", layout="g4-l2-s1-fog")
    assert len(long.name.encode()) <= system.NAME_MAX
    base = long.name.split(".ollama-nimble.")[0]
    assert len(f"{base}.ollama-nimble.decisions-cache.json".encode()) <= system.NAME_MAX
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


SUITE = "Hans Zimmer, Eliane Correa, ORF Radio-Symphonieorchester Wien, Martin Gellner - Pirates of The Caribbean " \
        "Orchestra Suite: Part 1, I Don't Think Now Is The Best Time / At Wit's End - Live"  # fmt: skip


def deep(tmp_path, length: int):
    """A folder as deep as a long Windows user name makes it."""
    folder = tmp_path / ("u" * max(1, length - len(str(tmp_path)) - 1))
    folder.mkdir()
    return folder


def test_every_cached_file_fits_a_windows_path(tmp_path, monkeypatch):
    """Windows takes 259 characters for a whole path, folders included: a streamed track with a very long name
    never got prepared (its download, its analysis and its plan could not be written)."""
    from amadeus.audio import analysis, growl, notes, sound, stems
    from amadeus.show.sources import streamed

    base = max(100, len(str(tmp_path)) + 3)
    monkeypatch.setattr(system, "PATH_MAX", base + 159)  # as much room as under a 100-character folder
    cache = deep(tmp_path, base)
    for where, name in ((pipeline, "CACHE"), (sound, "CACHE")):
        monkeypatch.setattr(where, name, cache)
    monkeypatch.setattr(stems, "STEMS_DIR", cache / "stems")
    monkeypatch.setattr(pipeline, "readable_audio", lambda p, c: Path(p))
    fetcher = object.__new__(streamed.Fetcher)
    fetcher.folder = cache / "streamed"
    artist, title = SUITE.split(" - ", 1)
    s = streamed.Stream("spotify", "6SStk4CHslASlHdTXXURKt", title, artist)
    stem = fetcher._stem(s)
    assert stem.startswith("Hans Zimmer") and "Pirates" in stem and stem.endswith("[spotify-6SStk4CHslASlHdTXXURKt]")

    long = cache / f"{'x' * 90} [spotify-6SStk4CHslASlHdTXXURKt].m4a"  # a file that just fits, its own files longer
    long.write_bytes(b"RIFF")
    files = [
        fetcher.folder / f"{stem}.8x6etaDZk_s.m4a.part",
        *analysis.cache_paths(long, cache),
        pipeline.plan_path(long, "ollama:nimble", layout="g4-l2-scr-fog-out-shiphop-p8c9a9f"),
        growl._cache_file(long, cache),
        sound._cached(long),
        stems._dir(long) / "vocal_presence.npz",
        stems._dir(long) / system._temporary(Path("vocal_presence.npz")),
        stems._lock(long),
        system.fit(cache / "notes", long.stem, f".other.{notes._key(long, 'other')}.npz"),
    ]
    for f in files:
        assert len(str(f)) <= system.PATH_MAX, f
        assert len(str(system._temporary(f))) <= system.PATH_MAX, f
    assert len(set(files)) == len(files)


def test_a_name_that_fits_is_left_alone(tmp_path, monkeypatch):
    monkeypatch.setattr(system, "PATH_MAX", len(str(tmp_path)) + 1 + 20)
    assert system.fit(tmp_path, "a" * 16, ".npz") == tmp_path / f"{'a' * 16}.npz"
    cut = system.fit(tmp_path, "a" * 17, ".npz")
    assert len(cut.name) == 20 and cut.name.startswith("aaaaaaa~") and cut.suffix == ".npz"
    assert cut != system.fit(tmp_path, "a" * 18, ".npz")  # (cut alike, still its own)
    monkeypatch.setattr(system, "PATH_MAX", 0)  # not Windows: only the name counts
    assert system.fit(tmp_path, "a" * 200, ".npz").name == "a" * 200 + ".npz"


def test_a_long_name_is_written_in_one_step(tmp_path):
    f = tmp_path / ("é" * 120 + ".json")  # 245 bytes: no room for a longer temporary name
    system.write_text(f, "{}")
    assert f.read_text() == "{}" and [p.name for p in tmp_path.iterdir()] == [f.name]


def test_a_copy_kept_under_its_old_long_name_is_found(tmp_path):
    from amadeus.show.sources import streamed

    fetcher = object.__new__(streamed.Fetcher)
    fetcher.folder = tmp_path
    artist, title = SUITE.split(" - ", 1)
    s = streamed.Stream("spotify", "6SStk4CHslASlHdTXXURKt", title, artist)
    old = tmp_path / f"{s.name.replace('/', '_').replace(':', '_')[:150]} [spotify-6SStk4CHslASlHdTXXURKt].m4a"
    (tmp_path / f"{old.stem}.8x6etaDZk_s.m4a.part").write_bytes(b"x")  # (a download that never finished)
    assert fetcher.cached(s) == ""
    old.write_bytes(b"x")
    assert fetcher.cached(s) == str(old)
