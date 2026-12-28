import json
import threading
import time

from amadeus.show import link


def test_pairing_proof_depends_on_the_code():
    assert link.proof("1234", "s", "c") == link.proof("1234", "s", "c")
    assert link.proof("1234", "s", "c") != link.proof("1235", "s", "c")


def test_session_key_and_signature():
    key = link.session_key("1234", "s", "c")
    assert len(key) == 32
    sig = link.sign(key, b'{"s":1}')
    assert len(sig) == 32 and sig == link.sign(key, b'{"s":1}')
    assert sig != link.sign(link.session_key("9999", "s", "c"), b'{"s":1}')


class FakeAbleton:
    peers, tempo = 1, 125.0

    def phase(self):
        return 0.5


def test_synced_deck_takes_its_phase_from_ableton_link_here():
    rl = link.RemoteListener.__new__(link.RemoteListener)  # no network: only the phase logic
    rl.ableton = FakeAbleton()
    deck = {"sync": 1, "play": 1, "bpm": 125.0}
    # the packet is 48 ms old (0.1 beat at 125 BPM): its phase was 0.1 beat before Link's phase now
    assert abs(rl._link_phase(deck, now=10.048, at=10.0) - 0.4) < 1e-9
    assert rl._link_phase({**deck, "sync": 0}, 10.0, 10.0) is None  # not synced
    assert rl._link_phase({**deck, "bpm": 128.0}, 10.0, 10.0) is None  # another tempo: not this session
    rl.ableton = False  # no aalink here
    assert rl._link_phase(deck, 10.0, 10.0) is None


def test_streamed_deck_stays_dark_unless_switched_on(monkeypatch):
    from amadeus.show.sources import streamed

    rl = link.RemoteListener.__new__(link.RemoteListener)
    rl.fetcher, rl.dark = None, set()
    s = streamed.Stream("spotify", "abc", "T", "A", "", 200.0)
    monkeypatch.setattr(streamed, "enabled", lambda: False)
    assert rl._stream_copy(s) is None and rl.fetcher is False and "abc" in rl.dark
    assert rl._copy_status(s, False) == "off" and rl._copy_status(None, False) == ""  # the apps say so

    class FakeFetcher:
        def file(self, s):
            return "/cache/streamed/A - T [spotify-abc].opus"

    rl.fetcher = FakeFetcher()
    assert rl._stream_copy(s).endswith("[spotify-abc].opus")


def test_zeroconf_lookup_works_from_inside_the_event_loop(monkeypatch):
    # live mode looks for a DJ laptop by name from inside its event loop; zeroconf's blocking calls refuse to run
    # there (Windows, where there's no dns-sd)
    import asyncio
    import sys
    import types

    class Info:
        port = 7123

        def parsed_addresses(self, version=None):
            return ["10.0.0.7"]

    class Zeroconf:
        def get_service_info(self, kind, full, timeout):
            try:
                asyncio.get_running_loop()
            except RuntimeError:
                return Info()
            raise RuntimeError("Use AsyncServiceInfo.async_request from the event loop")

        def close(self):
            pass

    fake = types.SimpleNamespace(Zeroconf=Zeroconf, ServiceBrowser=None, IPVersion=types.SimpleNamespace(V4Only=1))
    monkeypatch.setitem(sys.modules, "zeroconf", fake)
    monkeypatch.setattr(link.shutil, "which", lambda name: None)

    async def look():
        return link.resolve("DJ laptop")

    assert asyncio.run(look()) == ("10.0.0.7", 7123)


def test_an_unreachable_dj_laptop_says_what_to_check(tmp_path):
    import socket

    import pytest

    with socket.socket() as s:  # a port nobody listens on
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    with pytest.raises(SystemExit, match="Windows Firewall"):
        link.RemoteListener("127.0.0.1", port, "1234", tmp_path)


class FakeUdp:
    """Packets as they arrive; then the thread waits for good."""

    def __init__(self, packets):
        self.packets = list(packets)

    def recvfrom(self, _):
        if not self.packets:
            threading.Event().wait()
        return self.packets.pop(0), ("dj", 1)


def receiver(packets, fetcher):
    from collections import deque

    rl = link.RemoteListener.__new__(link.RemoteListener)  # no network: only what becomes of the packets
    rl.key, rl.seq, rl.offset, rl.lost, rl.packets, rl.last = b"k" * 32, -1, None, 0, 0, 0.0
    rl.delays, rl.moved, rl.local, rl.transfers, rl.decks = deque(), {}, {}, {}, {}
    rl.dark, rl.failed, rl.fetcher, rl.ableton, rl.connected = set(), set(), fetcher, None, True
    rl.udp = FakeUdp(packets)
    threading.Thread(target=rl._receive, daemon=True).start()
    return rl


def packet(seq, *decks):
    d = {"t": 0, "app": "djay Pro", "master": 0, "decks": list(decks)}
    payload = json.dumps({"s": seq, "ts": time.monotonic_ns(), "d": d}).encode()
    return payload + b"|" + link.sign(b"k" * 32, payload).encode()


def streams(n, title, pos):
    return {"deck": n, "file": "", "pos": pos, "len": 200.0, "play": 1, "bpm": 125.0, "bpm0": 125.0, "vol": 1.0,
            "title": title, "artist": "A", "stream": {"service": "spotify", "id": title, "isrc": ""}}  # fmt: skip


def wait_for(ok):
    end = time.monotonic() + 3.0
    while not ok() and time.monotonic() < end:
        time.sleep(0.01)
    assert ok()


class Copies:
    """The first deck's copy is here; the second's file is locked (Windows), or still being fetched."""

    def __init__(self, second):
        self.second = second

    def file(self, s):
        if s.title == "One":
            return "/cache/one.opus"
        if isinstance(self.second, Exception):
            raise self.second
        return self.second

    def status(self, s):
        return "done" if s.title == "One" else "running"


def test_a_streamed_deck_is_there_while_its_copy_is_fetched():
    rl = receiver([packet(1, streams(1, "One", 60.0), streams(2, "Two", 1.0))], Copies(""))
    wait_for(lambda: rl.packets == 1 and len(rl.decks) == 2)
    assert rl.label == "djay Pro"  # what the log calls it, as the DJ laptop's packets do
    two = rl.decks[2]
    assert (
        two.file == ""
        and two.play
        and (two.title, two.stream, two.copy, two.bpm) == ("Two", "spotify", "running", 125.0)
    )


def test_a_locked_file_or_a_bad_packet_never_ends_the_link(capsys):
    broken = {"deck": 1, "file": ""}  # no position: a packet that can't be used
    rl = receiver(
        [packet(i, streams(1, "One", 60.0 + i), streams(2, "Two", 1.0 + i)) for i in (1, 2)]
        + [packet(3, broken), packet(4, streams(1, "New", 5.0))],
        Copies(PermissionError(13, "in use by another process")),
    )
    wait_for(lambda: rl.packets == 4 and rl.decks[1].title == "New")
    assert rl.alive() and rl.decks[1].file == ""
    out = capsys.readouterr().out
    assert out.count("can't be opened yet") == 2 and out.count("couldn't be used") == 1  # deck 2, then the new track


def test_a_copy_link_is_fetching_is_not_looked_for_here_too():
    deck = streams(1, "One", 60.0)
    deck["stream"]["copy"] = "running"
    rl = receiver([packet(1, deck)], None)  # no fetcher yet: it isn't made for this deck either
    wait_for(lambda: len(rl.decks) == 1)
    assert (rl.decks[1].file, rl.decks[1].copy, rl.decks[1].title) == ("", "running", "One")
    assert rl.fetcher is None and not rl.dark
