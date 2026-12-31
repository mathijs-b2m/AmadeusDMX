"""Denon players (StageLinQ): a simulated player on this computer, built from the protocol's notes: it announces
itself, lists its services, streams its decks and serves a track. What a real one
sent (a Prime 4, Engine DJ OS 5.4.0) agrees with it."""

import json
import socket
import struct
import threading
import time

import pytest

from amadeus.show.sources import stagelinq as sl
from amadeus.show.sources.resolve import Resolver

NET = "net://12345678-1234-1234-1234-123456789abc/USB 1/Contents/Artist/A Track.wav"


def free_udp() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class FakePlayer:
    """One Denon player: deck 1 plays at `speed` from `start` seconds."""

    TOKEN = bytes(range(16))

    def __init__(self, port: int, audio: bytes, chunk: int = 8192, clock_ahead: float = 1000.0):
        self.port, self.audio, self.chunk, self.ahead = port, audio, chunk, clock_ahead
        self.t0, self.start, self.speed, self.playing = time.monotonic(), 30.0, 1.05, True
        self.running, self.asked, self.subscribed = True, [], set()
        self.mute = False  # sends no beat info, the connection stays open
        names = ("main", "StateMap", "BeatInfo", "FileTransfer")
        self.servers = {n: socket.create_server(("127.0.0.1", 0)) for n in names}
        for n, s in self.servers.items():
            threading.Thread(target=self._accept, args=(s, getattr(self, n)), daemon=True).start()
        threading.Thread(target=self._announce, daemon=True).start()

    def pos(self, t: float) -> float:
        return self.start + (t - self.t0) * self.speed if self.playing else self.start

    def _announce(self):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            while self.running:
                p = self.servers["main"].getsockname()[1]
                s.sendto(
                    sl.announcement(port=p, token=self.TOKEN, source="PRIME4", name="JC11"), ("127.0.0.1", self.port)
                )
                time.sleep(0.1)

    def _accept(self, server, handler):
        while self.running:
            try:
                c, _ = server.accept()
            except OSError:
                return
            threading.Thread(target=self._quiet, args=(handler, c), daemon=True).start()

    def _quiet(self, handler, c):
        try:
            handler(c)
        except (OSError, ConnectionError):
            pass

    def main(self, c):
        assert sl.recv_exact(c, 20) == struct.pack(">I", 2) + sl.TOKEN
        c.sendall(struct.pack(">I", 2) + self.TOKEN)
        for n in ("StateMap", "BeatInfo", "FileTransfer"):
            port = self.servers[n].getsockname()[1]
            c.sendall(struct.pack(">I", 0) + self.TOKEN + sl.text(n) + struct.pack(">H", port))
        while self.running:
            c.sendall(struct.pack(">I", 1) + self.TOKEN + bytes(16) + bytes(8))
            time.sleep(0.2)

    def _hello(self, c, name):
        kind, n = struct.unpack(">I16xI", sl.recv_exact(c, 24))
        assert kind == 0 and sl.recv_exact(c, n).decode("utf-16-be") == name
        sl.recv_exact(c, 2)

    def StateMap(self, c):
        self._hello(c, "StateMap")
        values = {
            "Track/TrackNetworkPath": {"string": NET, "type": 8}, "Track/SongName": {"string": "A Track", "type": 8},
            "Track/ArtistName": {"string": "Artist", "type": 8}, "Track/SongLoaded": {"state": True, "type": 1},
            "Track/TrackLength": {"value": 200, "type": 10}, "Track/SampleRate": {"value": 48000, "type": 0},
            "Track/TrackBytes": {"value": len(self.audio), "type": 0}, "PlayState": {"state": True, "type": 1},
            "ExternalMixerVolume": {"value": 0.75, "type": 0}, "DeckIsMaster": {"state": True, "type": 1},
        }  # fmt: skip
        self.states = c
        while self.running:
            m = sl.recv_message(c)
            assert m[:8] == b"smaa\0\0\x07\xd2"
            name, _ = sl.read_text(m, 8)
            self.subscribed.add(name)
            v = values.get(name.removeprefix("/Engine/Deck1/"))
            if v:
                self.say(name, v)

    def say(self, name, value):
        self.states.sendall(sl.framed(b"smaa" + bytes(4) + sl.text(name) + sl.text(json.dumps(value))))

    def BeatInfo(self, c):
        self._hello(c, "BeatInfo")
        assert sl.recv_message(c) == bytes(4)
        while self.running:
            if self.mute:
                time.sleep(0.02)
                continue
            t = time.monotonic()
            pos = self.pos(t)
            decks = [(pos * 2, 400.0, 120.0 * self.speed), (0.0, 0.0, 0.0)]
            body = struct.pack(">IQI", 2, int((t + self.ahead) * 1e9), 2) + b"".join(
                struct.pack(">3d", *d) for d in decks
            )
            c.sendall(sl.framed(body + struct.pack(">2d", pos * 48000, 0.0)))
            time.sleep(0.02)

    def FileTransfer(self, c):
        self._hello(c, "FileTransfer")
        while self.running:
            m = sl.recv_message(c)
            kind = struct.unpack_from(">I", m, 8)[0]
            if kind == 0x7D4:
                self.asked.append(sl.read_text(m, 12)[0])
                c.sendall(sl.framed(b"fltx" + struct.pack(">II", 0, 4) + struct.pack(">III", 0, len(self.audio), 9)))
            elif kind == 0x7D5:
                assert struct.unpack_from(">4I", m, 12) == (0, 9, 0, 0)
                for i in range(0, len(self.audio), self.chunk):
                    b = self.audio[i : i + self.chunk]
                    c.sendall(sl.framed(b"fltx" + struct.pack(">IIIII", 0, 5, 0, i, len(b)) + b))

    def close(self):
        self.running = False
        for s in self.servers.values():
            s.close()


def until(check, seconds=8.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.01)
    return False


@pytest.fixture
def linked(tmp_path):
    port = free_udp()
    audio = bytes(i * 7 % 251 for i in range(50_000))
    player = FakePlayer(port, audio)
    src = sl.StageLinq(
        port=port, broadcast="127.0.0.1", cache=tmp_path / "cache", resolver=Resolver([tmp_path / "music"])
    )
    yield player, src, tmp_path
    src.close()
    player.close()


def test_a_player_is_found_followed_and_its_track_copied(linked):
    player, src, _ = linked
    assert until(lambda: 1 in src.decks and src.decks[1].file and src.decks[1].rate)
    time.sleep(0.4)
    d, now = src.decks[1], time.monotonic()
    assert (d.title, d.artist, d.length, d.vol, src.master) == ("A Track", "Artist", 200, 0.75, 1)
    assert d.play and abs(d.now(now) - player.pos(now)) < 0.03
    assert abs(d.speed - 1.05) < 0.02 and abs(d.bpm0 - 120) < 2.5
    with open(d.file, "rb") as f:
        assert f.read() == player.audio
    assert player.asked == ["/USB 1/Contents/Artist/A Track.wav"]  # once
    assert list(src.decks) == [1]  # an empty deck isn't listed


def test_it_stops_jumps_and_starts_again(linked):
    player, src, _ = linked
    assert until(lambda: 1 in src.decks and src.decks[1].play)
    player.start, player.t0 = 100.0, time.monotonic()  # a hot cue
    assert until(lambda: src.decks[1].pos > 99, 1.0)
    time.sleep(0.1)
    now = time.monotonic()
    assert abs(src.decks[1].now(now) - player.pos(now)) < 0.03
    player.start, player.playing = player.pos(time.monotonic()), False
    assert until(lambda: not src.decks[1].play, 1.0)
    assert abs(src.decks[1].pos - player.start) < 0.03
    assert {"seek", "playback_stopped"} <= {e.kind for e in src.events}


def test_the_same_file_on_this_computer_is_used(tmp_path):
    port = free_udp()
    (tmp_path / "music").mkdir()
    audio = b"x" * 5000
    (tmp_path / "music" / "A Track.wav").write_bytes(audio)
    player = FakePlayer(port, audio)
    src = sl.StageLinq(port=port, broadcast="127.0.0.1", cache=tmp_path / "c", resolver=Resolver([tmp_path / "music"]))
    try:
        assert until(lambda: 1 in src.decks and src.decks[1].file)
        assert src.decks[1].file == str(tmp_path / "music" / "A Track.wav") and not player.asked
    finally:
        src.close()
        player.close()


def test_a_lost_player_goes_dark_and_comes_back(linked):
    player, src, _ = linked
    assert until(lambda: 1 in src.decks)
    for d in src.devices.values():
        d.close()
    assert until(lambda: not src.alive(), 3.0)
    kept = []  # live mode plays the last decks on: they mustn't vanish while the player lists its own again
    assert until(lambda: kept.append(1 in src.decks and src.decks[1].play) or src.alive(), 8.0)
    end = time.monotonic() + 1.0
    while time.monotonic() < end:
        kept.append(1 in src.decks and src.decks[1].play and src.decks[1].vol == 0.75)
        time.sleep(0.002)
    assert all(kept)


def test_a_short_network_drop_stops_no_deck(linked):
    """No beat info, the connection still open: the source goes silent, so live mode's grace period takes over."""
    player, src, _ = linked
    assert until(lambda: 1 in src.decks and src.decks[1].play and src.decks[1].rate)
    time.sleep(0.3)
    player.mute, end, stopped = True, time.monotonic() + 3.0, False
    while time.monotonic() < end:
        stopped = stopped or not src.decks[1].play
        time.sleep(0.01)
    assert not stopped and not src.alive()
    now = time.monotonic()
    assert abs(src.decks[1].now(now) - player.pos(now)) < 0.1  # (what live mode plays meanwhile)
    player.mute = False
    assert until(src.alive, 1.0)
    now = time.monotonic()
    assert src.decks[1].play and abs(src.decks[1].now(now) - player.pos(now)) < 0.03


def test_an_unexpected_error_stops_no_show(linked, monkeypatch, capsys):
    player, src, _ = linked
    assert until(lambda: 1 in src.decks)
    real, failed = src.readings, []

    def readings(now):
        if len(failed) < 5:
            failed.append(now)
            raise KeyError("unexpected")
        return real(now)

    monkeypatch.setattr(src, "readings", readings)
    assert until(lambda: len(failed) == 5)
    n = src.packets
    assert until(lambda: src.packets > n + 5) and src.alive()
    assert capsys.readouterr().out.count("a reading failed") == 1  # said once, not 30 times a second


@pytest.mark.parametrize("error", [IndexError, RuntimeError])
def test_an_unexpected_error_in_the_beats_connects_again(linked, monkeypatch, error):
    _, src, _ = linked
    assert until(lambda: 1 in src.decks and src.alive())
    real, before, failed = sl.PlayerDeck.beat, next(iter(src.devices.values())), []

    def beat(self, *a):
        if not failed:
            failed.append(1)
            raise error("unexpected")
        return real(self, *a)

    monkeypatch.setattr(sl.PlayerDeck, "beat", beat)
    assert until(lambda: failed and not before.up, 2.0)
    assert until(lambda: next(iter(src.devices.values())) is not before and src.alive() and src.decks[1].play)


def test_another_track_leaves_the_old_decks_readings_alone(linked):
    """The beats' thread may be reading them at that moment."""
    _, src, _ = linked
    assert until(lambda: 1 in src.decks and src.decks[1].rate)
    device = next(iter(src.devices.values()))
    old = device.decks[1]
    device.state("/Engine/Deck1/Track/TrackNetworkPath", NET.replace("A Track", "Another"))
    new = device.decks[1]
    assert new is not old and old.points and old.rates and old.path == NET
    assert new.path.endswith("Another.wav") and new.states["Track/SampleRate"] == 48000
    assert until(lambda: src.decks[1].track_id == new.path and src.decks[1].play and src.decks[1].rate)


def test_messages_and_paths():
    a = sl.parse_announcement(sl.announcement(port=1234))
    assert (a["name"], a["port"], a["token"]) == ("nowplaying", 1234, sl.TOKEN)
    assert sl.parse_announcement(b"airD" + b"\xff" * 40) is None and sl.parse_announcement(b"?") is None
    assert sl.parse_beats(bytes(10)) is None and sl.parse_state(b"smaa\0\0\0\0\0\0\0\x09") is None
    assert sl.device_path(NET) == "/USB 1/Contents/Artist/A Track.wav"
    assert sl.device_path("net://x/(Unknown)/1234") == ""  # a streamed track


def test_the_devices_clock_takes_the_network_out():
    c = sl.ClockOffset()
    late = [0.02, 0.001, 0.03, 0.015]
    got = [c.local(int((5000 + i * 0.02) * 1e9), 10 + i * 0.02 + x) for i, x in enumerate(late)]
    assert abs(got[-1] - (10 + 3 * 0.02 + 0.001)) < 1e-6
    # held up by the network for 3 s, then all at once: each still counts for when it was sent
    held = [c.local(int((5000 + s) * 1e9), 13.1) for s in (0.1, 1.0, 3.0)]
    assert held == pytest.approx([10.101, 11.001, 13.001])
    assert c.local(int(7e9), 20.0) == pytest.approx(20.0)  # its clock was set back: starts over


def test_starting_and_stopping_is_no_change_of_tempo():
    """As recorded from a real player: 30 readings a second, stopping partway between two of them."""
    d, t, speeds = sl.PlayerDeck(), 0.0, []
    for i in range(300):
        t = i * 0.034
        pos = 12.0 + 1.026 * min(max(0.0, t - 2.01), 5.02)  # stands, plays for 5 s, stands
        d.beat(t, 158.04, pos * 44100)
        speeds.append(d.steady_rate)
        if d.playing and d.rate:
            assert d.rate > 0.8
    assert speeds[0] == 1.0 and all(s == 1.0 or abs(s - 1.026) < 0.002 for s in speeds)
    assert not d.playing and abs(158.04 / speeds[-1] - 154.04) < 0.3
