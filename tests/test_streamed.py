"""Streamed tracks: djay's records read, the right YouTube result picked, and YouTube asked gently."""

import os
import sqlite3
import struct
import sys
import time
import types
from pathlib import Path

import pytest

from amadeus.show.sources import streamed
from amadeus.show.sources.streamed import Fetcher, Stream, _fields, djay_streams, score


def s8(text: str) -> bytes:
    return b"\x08" + text.encode() + b"\x00"


def f32(data: bytes, value: float) -> bytes:
    """A float as djay writes it: 0x13, zero padding to a 4-byte boundary, the float."""
    data += b"\x13"
    data += b"\x00" * (-len(data) % 4)
    return data + struct.pack("<f", value)


def f64(data: bytes, value: float) -> bytes:
    """A double as djay Pro 6 for Windows writes it: 0x14, zero padding to an 8-byte boundary, the double."""
    data += b"\x14"
    data += b"\x00" * (-len(data) % 8)
    return data + struct.pack("<d", value)


def location(title, artist, uri, isrc, length, number=f32) -> bytes:
    d = b"TSAF\x03\x00\x03\x00" + s8("ADCMediaItemLocation") + s8("ab12") + s8("uuid") + b"\x05\x02"
    d += s8(title) + s8("title") + s8(artist) + s8("artist")
    d = number(d, length) + s8("duration")
    return d + s8(isrc) + s8("isrc") + s8(uri) + s8("sourceURIs")


def test_a_record():
    f = _fields(location("Toxic", "Britney Spears", "spotify:track:6I9VzX", "USJI10301102", 198.8))
    assert f["title"] == "Toxic" and f["artist"] == "Britney Spears" and f["isrc"] == "USJI10301102"
    assert abs(f["duration"] - 198.8) < 1e-3 and f["uris"] == ["spotify:track:6I9VzX"]


def test_a_windows_record_with_doubles():
    """djay Pro 6 for Windows writes lengths and tempos as doubles (seen: Cirez D – On Off, 547.064 s)."""
    f = _fields(location("On Off", "Cirez D", "spotify:track:abc", "GB6CP0900022", 547.0640258789062, f64))
    assert f["duration"] == 547.0640258789062 and f["isrc"] == "GB6CP0900022"
    for artist in ("Cirez D", "Cirez", "A"):  # whatever the padding comes to, none included
        assert _fields(location("On Off", artist, "spotify:track:abc", "X", 230.163, f64))["duration"] == 230.163
    # as copied from the VM's library: 0x14 straight before the double, no padding
    raw = s8("artist") + b"\x14" + struct.pack("<d", 205.44) + s8("duration")
    assert _fields(raw)["duration"] == 205.44


def test_a_missing_artist_is_not_a_key():
    d = s8("Zebra") + s8("title") + s8("artist") + s8("spotify:track:x") + s8("sourceURIs")
    assert "artist" not in _fields(d)


def test_djay_library(tmp_path):
    db = tmp_path / "MediaLibrary.db"
    with sqlite3.connect(db) as con:
        con.execute("CREATE TABLE database2 (rowid INTEGER PRIMARY KEY, collection, key, data, metadata)")
        rows = [
            ("globalMediaItemLocations", "a", location("Toxic", "Britney Spears", "spotify:track:6I9", "US1", 198.8)),
            ("globalMediaItemLocations", "b", s8("file:///x.mp3") + s8("Local") + s8("title")),  # not streamed
            ("mediaItemAnalyzedData", "a", f32(s8("Toxic") + s8("title"), 143.0) + s8("bpm")),
        ]
        con.executemany("INSERT INTO database2 (collection, key, data) VALUES (?, ?, ?)", rows)
    found = djay_streams(db)
    assert list(found) == [("Toxic", "Britney Spears")]
    s = found[("Toxic", "Britney Spears")]
    assert (s.service, s.id, s.isrc, round(s.length, 1), s.bpm) == ("spotify", "6I9", "US1", 198.8, 143.0)


TOXIC = Stream("spotify", "6I9", "Toxic", "Britney Spears", "US1", 198.8)


def test_scores():
    topic = {"id": "a", "title": "Toxic", "channel": "Britney Spears - Topic", "duration": 199}
    video = {
        "id": "b",
        "title": "Britney Spears - Toxic (Official HD Video)",
        "channel": "Britney Spears",
        "duration": 211,
    }
    live = {"id": "c", "title": "Toxic (Live)", "channel": "Fan", "duration": 199}
    other = {"id": "d", "title": "Womanizer", "channel": "Britney Spears - Topic", "duration": 199}
    assert score(TOXIC, topic) > 1.5
    assert score(TOXIC, video) is None  # an intro: 12 s longer
    assert score(TOXIC, live) is None and score(TOXIC, other) is None


@pytest.fixture
def fetcher(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "yt_dlp", types.ModuleType("yt_dlp"))
    monkeypatch.setattr(streamed, "GAP_S", 0.0)
    return Fetcher(tmp_path)


def fake(fetcher, lengths: dict, calls: list):
    """YouTube: every search finds these ids; a download writes a file of the given length."""

    def search(s):
        calls.append(("search", s.id))
        return [{"id": k, "channel": "x"} for k in lengths]

    def download(s, hit):
        calls.append(("download", hit["id"]))
        f = fetcher.folder / f"{fetcher._stem(s)}.{hit['id']}.webm"
        f.write_bytes(b"x")
        return f, lengths[hit["id"]]

    fetcher._search, fetcher._download = search, download


def wait(fetcher, s, until=2.0):
    t = time.monotonic() + until
    while fetcher.state.get(s.id) in ("waiting", "running") and time.monotonic() < t:
        time.sleep(0.01)


def test_the_same_length_is_taken_and_kept(fetcher):
    calls = []
    fake(fetcher, {"near": 198.5, "same": 198.82, "third": 198.8}, calls)
    assert fetcher.file(TOXIC) == ""  # queued
    wait(fetcher, TOXIC)
    f = fetcher.file(TOXIC)
    assert f.endswith("Britney Spears - Toxic [spotify-6I9].webm")
    assert [c for c in calls if c[0] == "download"] == [("download", "near"), ("download", "same")]  # at most 2
    assert sorted(p.name for p in fetcher.folder.iterdir()) == [
        "Britney Spears - Toxic [spotify-6I9].json", "Britney Spears - Toxic [spotify-6I9].webm",
    ]  # fmt: skip


def test_another_version_is_not_taken(fetcher):
    fake(fetcher, {"edit": 185.0, "extended": 260.0}, [])
    fetcher.file(TOXIC)
    wait(fetcher, TOXIC)
    assert fetcher.state[TOXIC.id] == "failed" and fetcher.file(TOXIC) == ""
    assert not list(fetcher.folder.iterdir())


def test_a_track_no_longer_on_a_deck_is_skipped(fetcher):
    calls, gate = [], []
    fake(fetcher, {"same": 198.8}, calls)
    search = fetcher._search

    def slow(s):  # the first fetch takes a while: meanwhile the DJ loads two more and unloads one
        while not gate:
            time.sleep(0.01)
        return search(s)

    fetcher._search = slow
    a, b = Stream("spotify", "a", "A", "x", "", 198.8), Stream("spotify", "b", "B", "x", "", 198.8)
    fetcher.file(TOXIC)
    fetcher.file(a)
    fetcher.file(b)
    fetcher.asked["a"] = time.monotonic() - streamed.WANTED_S - 1  # deck 2 moved on from it
    gate.append(1)
    wait(fetcher, TOXIC)
    wait(fetcher, b)
    assert [c for c in calls if c[0] == "search"] == [("search", "6I9"), ("search", "b")]  # one by one, not "a"
    assert "a" not in fetcher.state  # asked for again later, it is queued again


def test_the_playing_track_is_fetched_first_and_a_fetch_under_way_gives_way(fetcher):
    calls, gate = [], []
    fake(fetcher, {"same": 198.8}, calls)
    search = fetcher._search

    def polite(s):  # as the real search: it asks for its turn before every request
        while not gate:
            time.sleep(0.01)
        fetcher._polite(s)
        return search(s)

    fetcher._search = polite
    a, b = Stream("spotify", "a", "A", "x", "", 198.8), Stream("spotify", "b", "B", "x", "", 198.8)
    for s in (TOXIC, a, b):  # three decks loaded; the last one starts to play
        fetcher.file(s)
    fetcher.prefer(["B"])
    gate.append(1)
    for s in (b, TOXIC, a):
        wait(fetcher, s)
    assert [c[1] for c in calls if c[0] == "search"] == ["b", "6I9", "a"] or [
        c[1] for c in calls if c[0] == "search"
    ] == ["b", "a", "6I9"]
    assert all(fetcher.state[s.id] == "done" for s in (TOXIC, a, b))  # nobody is forgotten


def test_a_track_just_loaded_is_found_by_title_and_kept_once_the_library_knows_it(fetcher):
    calls = []
    fake(fetcher, {"same": 198.82}, calls)
    guess = streamed.guessed("Toxic", "Britney Spears", 200.0)  # the deck's clocks: 00:00 and -03:20
    assert fetcher.file(guess) == ""  # loaded, not played: fetched now
    wait(fetcher, guess)
    copy = fetcher.file(guess)
    assert copy.endswith(f"Britney Spears - Toxic [streamed-{guess.id}].webm")  # within the clocks' second
    assert fetcher.file(TOXIC) == copy  # played: djay knows it now, and the copy is the same recording
    assert [c for c in calls if c[0] == "search"] == [("search", guess.id)]  # not fetched again
    link = fetcher.folder / "Britney Spears - Toxic [spotify-6I9].webm"
    assert link.read_bytes() == Path(copy).read_bytes()  # found by its own name next time
    assert link.is_symlink() or sys.platform == "win32"  # (Windows without the right: a hard link or a copy)
    assert fetcher.file(TOXIC) == copy  # the path the deck's show was made from: not decoded, analysed, planned again


def test_a_guess_that_is_another_version_is_fetched_again_by_isrc(fetcher):
    calls = []
    fake(fetcher, {"edit": 200.4}, calls)
    guess = streamed.guessed("Toxic", "Britney Spears", 200.0)
    fetcher.file(guess)
    wait(fetcher, guess)
    old = fetcher.file(guess)
    assert old  # taken: the clocks can't tell 200.4 from 200
    gate = []
    search = fetcher._search

    def slow(s):
        while not gate:
            time.sleep(0.01)
        return search(s)

    fake(fetcher, {"same": 198.82}, calls)
    search, fetcher._search = fetcher._search, slow
    assert fetcher.file(TOXIC) == old  # 1.6 s off the exact length: fetched again, the guess's show lights it meanwhile
    assert fetcher.file(TOXIC) == old and fetcher.state[TOXIC.id] in ("waiting", "running")
    gate.append(1)
    wait(fetcher, TOXIC)
    assert fetcher.file(TOXIC).endswith("[spotify-6I9].webm")
    assert not list(fetcher.folder.glob("*streamed-*"))  # the other version is gone once the exact copy is in


def test_a_guess_that_found_no_exact_copy_keeps_its_own(fetcher):
    fake(fetcher, {"edit": 200.4}, [])
    guess = streamed.guessed("Toxic", "Britney Spears", 200.0)
    fetcher.file(guess)
    wait(fetcher, guess)
    old = fetcher.file(guess)
    fake(fetcher, {"extended": 260.0}, [])
    fetcher.file(TOXIC)
    wait(fetcher, TOXIC)
    assert fetcher.state[TOXIC.id] == "failed" and fetcher.file(TOXIC) == old  # better than a dark deck


def test_a_guess_looks_further_than_the_clocks_slack(fetcher):
    """A copy 1.9 s off the deck's clock is within a guess's slack, but too far to be sure: the next candidate
    is tried, and the closer one kept (else djay's exact length throws the first one out once it plays)."""
    calls = []
    fake(fetcher, {"other": 198.1, "label": 199.8}, calls)
    guess = streamed.guessed("Toxic", "Britney Spears", 200.0)
    fetcher.file(guess)
    wait(fetcher, guess)
    assert [c for c in calls if c[0] == "download"] == [("download", "other"), ("download", "label")]
    assert sorted(p.name for p in fetcher.folder.iterdir()) == [
        f"Britney Spears - Toxic [streamed-{guess.id}].json",
        f"Britney Spears - Toxic [streamed-{guess.id}].webm",
    ]


def test_saved_settings_and_the_command_line(tmp_path):
    from amadeus.show.sources import settings

    f = tmp_path / "integrations.json"
    assert settings("djay", f) == {}  # no file: everything at its default (streamed tracks off)
    f.write_text('{"djay": {"streamed": true, "poll": 100}, "mixxx": {"port": "IAC"}}', encoding="utf-8")
    assert settings("djay", f) == {"streamed": 1, "poll": 100}
    f.write_text("not json", encoding="utf-8")
    assert settings("djay", f) == {}


def test_streamed_tracks_are_off_by_default():
    import inspect

    from amadeus.show.sources.djay import Djay

    assert inspect.signature(Djay).parameters["streamed"].default == 0


def test_offline_is_tried_again_later(fetcher, monkeypatch):
    def search(s):
        raise OSError("<urlopen error [Errno 8] nodename nor servname provided, or not known>")

    fetcher._search = search
    fetcher.file(TOXIC)
    wait(fetcher, TOXIC)
    assert fetcher.state[TOXIC.id] == "failed" and TOXIC.id in fetcher.offline_at
    fetcher.file(TOXIC)
    assert fetcher.state[TOXIC.id] == "failed"  # not at once
    fetcher.offline_at[TOXIC.id] -= streamed.OFFLINE_RETRY_S + 1
    fake(fetcher, {"same": 198.8}, [])  # back online
    fetcher.file(TOXIC)
    wait(fetcher, TOXIC)
    assert fetcher.file(TOXIC).endswith("[spotify-6I9].webm")


def test_stream_from_a_link_packet():
    d = {"file": "", "title": "Greyhound", "artist": "Swedish House Mafia", "len": 411.1,
         "stream": {"service": "spotify", "id": "4ZWTmS", "isrc": "GBUM71203217"}}  # fmt: skip
    s = streamed.from_packet(d)
    assert (s.service, s.id, s.isrc, s.title, s.artist, s.length) == (
        "spotify", "4ZWTmS", "GBUM71203217", "Greyhound", "Swedish House Mafia", 411.1)  # fmt: skip
    assert not s.guess
    g = streamed.guessed("Şımarık", "Tarkan", 235.2)  # loaded, not played yet: Link guesses it with the same key
    assert g.id == "bdba57d98f79"  # as in Link's own tests (DjayOscTests)
    d = {
        "file": "",
        "title": g.title,
        "artist": g.artist,
        "len": g.length,
        "stream": {"service": "streamed", "id": g.id},
    }
    assert streamed.from_packet(d) == g
    assert streamed.from_packet({"file": "/x.mp3"}) is None and streamed.from_packet({"stream": {}}) is None


def test_one_switch_for_streamed_tracks(tmp_path, monkeypatch):
    from amadeus.show import sources

    f = tmp_path / "integrations.json"
    monkeypatch.setattr(sources, "SETTINGS", f)
    assert not streamed.enabled()  # off unless switched on
    f.write_text('{"streamed": {"on": true}}', encoding="utf-8")
    assert streamed.enabled()
    f.write_text('{"djay": {"streamed": true}}', encoding="utf-8")  # the switch as djay's own, from before
    assert streamed.enabled()


VDJ_DB = """<?xml version="1.0" encoding="UTF-8"?>
<VirtualDJ_Database Version="2025">
 <Song FilePath="netsearch://sp1fI4E7jeOiyfa3LmwNnD0o" Flag="256">
  <Tags Author="Paul Kalkbrenner" Title="DIE TROMPETEN VON BERLIN" Album="THE ESSENCE" Year="2025" />
  <Infos SongLength="330.022109" Bitrate="320" />
 </Song>
 <Song FilePath="netsearch://sp4eE4vEaakr3ZnSt1UNfOhz" Flag="256">
  <Tags Author="Emrod" Title="Tango" />
  <Infos SongLength="240.0" />
 </Song>
 <Song FilePath="/Music/local.mp3"><Tags Author="A" Title="Local" /><Infos SongLength="200.5" /></Song>
</VirtualDJ_Database>
"""


def test_virtualdj_database(tmp_path):
    db = tmp_path / "database.xml"
    db.write_text(VDJ_DB, encoding="utf-8")
    v = streamed.VdjStreams(db)
    s = v.find("netsearch://sp1fI4E7jeOiyfa3LmwNnD0o")
    assert (s.service, s.id, s.artist, s.title, round(s.length, 3)) == (
        "spotify", "1fI4E7jeOiyfa3LmwNnD0o", "Paul Kalkbrenner", "DIE TROMPETEN VON BERLIN", 330.022)  # fmt: skip
    assert v.find("netsearch://sp4eE4vEaakr3ZnSt1UNfOhz").length == 0.0  # 240.0: VirtualDJ's guess, unknown
    assert v.find("/Music/local.mp3") is None and v.find("netsearch://spUnknown") is None


def test_virtualdj_database_with_trailing_bytes(tmp_path, capsys):
    db = tmp_path / "database.xml"
    db.write_bytes(VDJ_DB.replace("\n", "\r\n").encode() + b"\x00e>\r\n")  # VirtualDJ left the old file's tail
    v = streamed.VdjStreams(db)
    assert v.find("netsearch://sp1fI4E7jeOiyfa3LmwNnD0o").title == "DIE TROMPETEN VON BERLIN"
    db.write_bytes(b"<VirtualDJ_Database>\r\n <Song")  # mid-write: said once, not on every packet
    os.utime(db, (1, 1))
    for _ in range(5):
        v.find("netsearch://spUnknown")
    assert capsys.readouterr().out.count("VirtualDJ database") == 1


def test_virtualdj_deck_names_a_stream_the_database_does_not_know_yet(tmp_path):
    db = tmp_path / "database.xml"
    db.write_text(VDJ_DB, encoding="utf-8")
    v = streamed.VdjStreams(db)
    s = v.name("netsearch://sp6pxjskMHpE4QBmxoOX6O5H", "Pusher", "Justice, Gesaffelstein", 422.701859)
    assert (s.service, s.id, s.title, s.artist, round(s.length, 3)) == (
        "spotify", "6pxjskMHpE4QBmxoOX6O5H", "Pusher", "Justice, Gesaffelstein", 422.702)  # fmt: skip
    assert v.name("netsearch://sp6pxjskMHpE4QBmxoOX6O5H", "Pusher", "Justice", 240.0).length == 0.0  # a guess
    assert v.name("netsearch://spNoTitle") is None  # neither names it: dark
    known = v.name("netsearch://sp1fI4E7jeOiyfa3LmwNnD0o", "deck title", "deck artist", 300.5)
    assert known.title == "DIE TROMPETEN VON BERLIN" and round(known.length, 3) == 330.022  # the database wins
    tango = v.name("netsearch://sp4eE4vEaakr3ZnSt1UNfOhz", "Tango", "Emrod", 240.123)
    assert tango.title == "Tango" and tango.length == 240.123  # the database's guess, the deck's real length


def test_virtualdj_database_read_mid_write_is_tried_again(tmp_path, monkeypatch):
    db = tmp_path / "database.xml"
    db.write_bytes(b"<VirtualDJ_Database>\r\n <Song")  # VirtualDJ writing it
    clock = [100.0]
    monkeypatch.setattr(streamed.time, "monotonic", lambda: clock[0])
    v = streamed.VdjStreams(db)
    assert v.find("netsearch://sp1fI4E7jeOiyfa3LmwNnD0o") is None
    stat = db.stat()
    db.write_text(VDJ_DB, encoding="utf-8")
    os.utime(db, ns=(stat.st_atime_ns, stat.st_mtime_ns))  # finished within the same timestamp
    assert v.find("netsearch://sp1fI4E7jeOiyfa3LmwNnD0o") is None  # not on every packet
    clock[0] += streamed.VdjStreams.RETRY_S
    assert v.find("netsearch://sp1fI4E7jeOiyfa3LmwNnD0o").title == "DIE TROMPETEN VON BERLIN"


def test_virtualdj_streamed_deck(tmp_path, monkeypatch):
    from amadeus.show import vdj
    from amadeus.show.sources.base import Deck

    db = tmp_path / "database.xml"
    db.write_text(VDJ_DB, encoding="utf-8")
    lst = vdj.Listener.__new__(vdj.Listener)  # no socket: only the stream handling
    lst.streams, lst.fetcher, lst.said, lst.copies = streamed.VdjStreams(db), None, set(), {}
    monkeypatch.setattr(vdj, "enabled", lambda: False)
    d = Deck(2, "netsearch://sp1fI4E7jeOiyfa3LmwNnD0o", 34.4, 330.0, True, 125.4, 137.4, 1.0, 0.0)
    lst._streamed(d)
    assert d.file == "" and d.title == "DIE TROMPETEN VON BERLIN" and d.stream == "spotify"  # switched off: dark
    deck = {"deck": 1, "file": "netsearch://sp6pxjskMHpE4QBmxoOX6O5H", "pos": 1.0, "len": 422.7, "play": 1}
    packet = {"decks": [deck | {"bpm": 113.4, "bpm0": 113.4, "vol": 1.0, "title": "Pusher", "artist": "Justice"}]}
    (d,) = vdj.plugin_decks(packet, 0.0)
    lst._streamed(d)
    assert (d.title, d.artist, d.stream) == ("Pusher", "Justice", "spotify")  # named by the deck itself

    class FakeFetcher:
        def file(self, s):
            return f"/cache/streamed/{s.name} [spotify-{s.id}].opus"

        def standing_in(self, s):
            return False

        def status(self, s):
            return "done"

    lst.fetcher = FakeFetcher()
    d = Deck(2, "netsearch://sp1fI4E7jeOiyfa3LmwNnD0o", 34.4, 330.0, True, 125.4, 137.4, 1.0, 0.0)
    lst._streamed(d)
    assert d.file.endswith("[spotify-1fI4E7jeOiyfa3LmwNnD0o].opus") and d.copy == "done"


def _copy(offset: float, n: int = 200, period: float = 60 / 100, jitter: float = 0.004):
    """A copy's beats: the stream's (a beat at 1.0 s), `offset` later, a little loose like any analysis."""
    import numpy as np

    rng = np.random.default_rng(3)
    return 1.0 + offset + np.arange(n) * period + rng.normal(0, jitter, n)


def test_a_copy_is_lined_up_with_the_streams_beat_grid():
    s = Stream("spotify", "x", "T", "A", length=180.0, grid=(1.0 + 7 * 0.6, 0.6))
    assert abs(streamed.copy_offset(_copy(0.056), 180.231, s) - 0.056) < 0.005  # 56 ms more at the start
    assert abs(streamed.copy_offset(_copy(-0.26), 179.52, s) + 0.26) < 0.005  # a copy that starts early
    assert abs(streamed.copy_offset(_copy(0.0), 180.0, s)) < 0.005  # the master itself: nothing to do


def test_an_offset_the_lengths_dont_allow_is_not_trusted():
    s = Stream("spotify", "x", "T", "A", length=180.0, grid=(1.0, 0.6))
    assert streamed.copy_offset(_copy(0.3), 180.01, s) is None  # the same length, half a beat off: the grid's error


def test_an_unclear_grid_is_not_trusted():
    s = Stream("spotify", "x", "T", "A", length=180.0, grid=(1.0, 60 / 127))  # the grid at another tempo
    assert streamed.copy_offset(_copy(0.05), 180.05, s) is None
    s = Stream("spotify", "x", "T", "A", length=180.0, grid=(1.0, 0.6))
    assert streamed.copy_offset(_copy(0.05, jitter=0.08), 180.05, s) is None  # beats all over the grid
    assert streamed.copy_offset(_copy(0.05), 180.05, Stream("spotify", "x", "T", "A", length=180.0)) is None


def test_the_grid_at_half_our_tempo_counts():
    s = Stream("spotify", "x", "T", "A", length=180.0, grid=(1.0, 1.2))  # it counts every other beat
    assert abs(streamed.copy_offset(_copy(0.04), 180.04, s) - 0.04) < 0.005


def test_virtualdj_database_beat_grid(tmp_path):
    db = tmp_path / "database.xml"
    db.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<VirtualDJ_Database Version="2026">\n'
        ' <Song FilePath="netsearch://sp3k3NWokhRRkEPhCzPmV8TW" Flag="256">\n'
        '  <Tags Author="Bad Bunny" Title="Ojitos Lindos" />\n  <Infos SongLength="258.2980" />\n'
        '  <Scan Version="801" Bpm="0.75" Phase="12.345" />\n </Song>\n</VirtualDJ_Database>\n',
        encoding="utf-8",
    )
    s = streamed.vdj_streams(db)["netsearch://sp3k3NWokhRRkEPhCzPmV8TW"]
    assert s.grid == (12.345, 0.75)
