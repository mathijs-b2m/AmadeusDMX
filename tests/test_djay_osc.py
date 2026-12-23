"""djay Pro 6's OSC output: parsing, the position from late messages, and the djay source following it."""

import random
import socket
import struct
import threading
import time

import pytest

from amadeus.show.sources.djay_osc import MOVED_S, SILENT_S, Clock, Osc, message, parse, text


def test_messages_parse_back():
    assert list(parse(message("/djay/turntable1/playback/time", 19.5))) == [("/djay/turntable1/playback/time", [19.5])]
    assert list(parse(message("/djay/turntable1/song/title", "MATADORA"))) == [
        ("/djay/turntable1/song/title", ["MATADORA"])
    ]
    assert list(parse(message("/djay/request/dumpAll"))) == [("/djay/request/dumpAll", [])]
    inner = message("/djay/mixer/crossfader", 0.25)
    bundle = b"#bundle\0" + b"\0" * 8 + struct.pack(">i", len(inner)) + inner
    assert list(parse(bundle)) == [("/djay/mixer/crossfader", [0.25])]
    assert list(parse(b"\xff garbage")) == [] and list(parse(b"/a\0\0,s\0\0abc")) == []


def test_text_escapes():
    assert text("Beyonc\\303\\251") == "Beyoncé"  # octal UTF-8 bytes
    assert text("Beyonc\\351") == "Beyoncé"  # octal Latin-1
    assert text("Sigur R\\243s") == "Sigur R£s"
    assert text("caf\\289") == "caf" + chr(289)  # not octal: a decimal code point
    assert text("plain - Radio Edit") == "plain - Radio Edit"
    assert text("\\u015e\\u0131mar\\u0131k") == "Şımarık"  # past Latin-1: UTF-16 \u escapes
    assert text("Beyonc\\303\\251 \\u015e") == "Beyoncé Ş"  # both kinds in one title
    assert text("party \\ud83c\\udf89") == "party 🎉"  # a surrogate pair


def test_late_messages_give_the_position_within_milliseconds():
    """Each message is late by 0..15 ms: the least late of the last half second pins the playhead."""
    rnd = random.Random(1)
    c = Clock()
    for i in range(200):  # 4 s at 50 a second, playing at speed 1
        real = 10.0 + i * 0.02
        c.add(real, real - 10.0 + rnd.uniform(0.0, 0.015))
    t = 4.0
    assert abs(c.at(t, True) - (10.0 + t)) < 0.004


def test_a_jump_starts_over_and_a_pause_holds():
    c = Clock()
    for i in range(50):
        c.add(i * 0.02, i * 0.02)
    c.add(60.0, 1.0)  # a seek
    assert abs(c.at(1.0, True) - 60.0) < 1e-6 and len(c.seen) == 1
    for i in range(1, 20):
        c.add(60.0, 1.0 + i * 0.02)  # paused: the time stands still
    assert c.at(2.0, False) == 60.0


def test_a_deck_from_its_messages():
    osc = Osc(listen=False)
    t = 0.0

    def send(addr, *args):
        osc.handle(addr, list(args), t)

    for i in range(10):  # mid-set: only the time, all the rest was sent before we listened
        t = i * 0.02
        send("/djay/turntable1/playback/time", 30.0 + t)
    d = osc.decks[1]
    assert d.title is None and d.play(t) and abs(d.pos(t) - 30.18) < 1e-6
    send("/djay/turntable1/playback/playing", 0)
    assert not d.play(t)
    send("/djay/turntable1/song/loaded", 0)  # a new track: everything resets, the title follows
    send("/djay/turntable1/song/title", "Lose My Mind - Radio Edit")
    send("/djay/turntable1/song/artist", "Brennan Heart, Wildstylez")
    assert d.loaded is False
    send("/djay/turntable1/song/duration", 183.2)
    send("/djay/turntable1/song/bpm", 150.0)
    send("/djay/turntable1/song/loaded", 1)
    send("/djay/turntable1/playback/bpm", 147.0)
    send("/djay/turntable1/playback/playing", 1)
    assert d.play(t) and d.play(t + MOVED_S + 0.01)  # started, no time heard since: read late, not stopped
    t0 = t
    for i in range(1, 8):  # its time stands still in djay's own messages: stopped
        t = t0 + i * 0.02
        send("/djay/turntable1/playback/time", 30.18)
    assert not d.play(t)  # started, but its time must move from now on
    t = t0
    assert abs(d.speed - 0.98) < 1e-9 and d.duration == 183.2 and d.title == "Lose My Mind - Radio Edit"
    send("/djay/mixer/turntable1/lineFader", 0.5)
    send("/djay/mixer/crossfader", 1.0)
    assert d.line == 0.5 and osc.crossfader == 1.0
    send("/djay/turntable1/playback/segment/type", "Buildup")
    send("/djay/turntable1/playback/segment/upcomingType", "Drop")
    assert (d.section, d.upcoming) == ("Buildup", "Drop")


def test_listens_and_asks_djay_for_everything():
    """Over real UDP (ports the system picks): djay's messages arrive, dumpAll goes back to where they came from."""
    djay = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    djay.bind(("127.0.0.1", 0))
    djay.settimeout(2.0)
    osc = Osc(port=0, reply_port=djay.getsockname()[1])
    try:
        port = osc.sock.getsockname()[1]
        djay.sendto(message("/djay/turntable2/song/title", "MATADORA"), ("127.0.0.1", port))
        end = time.monotonic() + 2.0
        while 2 not in osc.decks and time.monotonic() < end:
            time.sleep(0.01)
        assert osc.decks[2].title == "MATADORA" and osc.fresh()
        assert osc.ask_all() and not osc.ask_all()  # once a second at most
        data, _ = djay.recvfrom(1024)
        assert list(parse(data)) == [("/djay/request/dumpAll", [])]
    finally:
        osc.close()
        djay.close()


def make_djay(osc):
    from amadeus.show.sources import djay
    from amadeus.show.sources.base import DeckBook

    class Library:
        def find(self, title, artist):
            return "/music/matadora.mp3" if title == "MATADORA" else ""

    class Resolver:
        ready = threading.Event()

        def find(self, path, artist, title):
            return path

    class Streams:
        def find(self, title, artist):
            return None

    d = djay.Djay.__new__(djay.Djay)
    d.osc, d.window = osc, djay.NoWindow()
    d.library, d.resolver, d.streams, d.fetcher = Library(), Resolver(), Streams(), None
    d.streamed, d.info, d.heads, d.xfader, d.link = False, {}, {}, 0.5, None
    d.book, d.latency, d.packets, d.master, d.last = DeckBook(), 0.0, 0, 0, 0.0
    d.via_osc, d.window_name, d.name = False, "window", "window"
    return d


def test_the_djay_source_follows_osc(monkeypatch):
    from amadeus.show.sources import djay as djay_module

    monkeypatch.setattr(djay_module, "length_of", lambda f: 144.0)
    osc = Osc(listen=False)
    d = make_djay(osc)
    t = 100.0
    for addr, v in [
        ("/djay/turntable1/song/loaded", 0), ("/djay/turntable1/song/title", "MATADORA"),
        ("/djay/turntable1/song/artist", "KAROL G"), ("/djay/turntable1/song/duration", 144.65),
        ("/djay/turntable1/song/bpm", 89.0), ("/djay/turntable1/song/loaded", 1),
        ("/djay/turntable1/playback/bpm", 89.0), ("/djay/turntable1/playback/playing", 1),
        ("/djay/mixer/turntable1/lineFader", 0.8), ("/djay/mixer/crossfader", 0.75),
        ("/djay/turntable2/playback/time", 0.0),  # an empty deck
    ]:  # fmt: skip
        osc.handle(addr, [v], t)
    for i in range(10):
        t = 100.0 + i * 0.02
        osc.handle("/djay/turntable1/playback/time", [20.0 + i * 0.02], t)
    assert d._osc_on(t)
    d._switch(True)
    d._osc_slow(t)
    d._osc_reading(t)
    deck = d.decks[1]
    assert set(d.decks) == {1} and deck.file == "/music/matadora.mp3" and deck.title == "MATADORA"
    assert deck.length == 144.65 and deck.play and abs(deck.pos - 20.18) < 1e-6
    assert abs(deck.vol - 0.8 * 0.5) < 1e-9  # crossfader at 3/4: the left deck at half
    assert "OSC" in d.name
    assert not d._osc_on(t + 1.0)  # djay stopped sending: back to the window


def test_mid_set_the_title_comes_from_the_window_and_djay_is_asked(monkeypatch):
    from amadeus.show.sources import djay as djay_module

    monkeypatch.setattr(djay_module, "length_of", lambda f: 144.0)
    osc = Osc(listen=False)
    asked = []
    osc.ask_all = lambda now=None: asked.append(now) or True
    d = make_djay(osc)

    class Window(djay_module.NoWindow):
        def value(self, label):
            return {"Title, Deck 1": "MATADORA", "Artist, Deck 1": "KAROL G"}.get(label)

    d.window = Window()
    d.window.controls = {"Title, Deck 1": [1]}
    for i in range(10):
        osc.handle("/djay/turntable1/playback/time", [50.0 + i * 0.02], i * 0.02)
    d._osc_slow(0.18)
    d._osc_reading(0.18)
    assert asked and d.decks[1].title == "MATADORA" and d.decks[1].play


def test_a_loaded_deck_at_zero_is_named_by_the_window_and_an_empty_one_is_not(monkeypatch):
    """Loaded before we started and not played yet: djay sends 0:00 for it, as for an empty deck. The window says
    which it is, and how long the track is (djay's library doesn't know a stream before it plays)."""
    from amadeus.show.sources import djay as djay_module

    osc = Osc(listen=False)
    osc.ask_all = lambda now=None: True
    d = make_djay(osc)
    guesses = []
    monkeypatch.setattr(d, "_track", lambda n, t, a, guess: guesses.append(guess()) or d.info.update(
        {n: {"title": t, "artist": a, "file": "", "length": guesses[-1].length, "stream": guesses[-1]}}))  # fmt: skip

    class Window(djay_module.NoWindow):
        def value(self, label):
            return {"Title, Deck 1": "Adagio For Strings", "Artist, Deck 1": "Brennan Heart",
                    "Duration, Deck 1": "03:05", "Title, Deck 2": ""}.get(label)  # fmt: skip

    d.window = Window()
    d.window.controls = {"Title, Deck 1": [1]}
    for i in range(10):
        for n in (1, 2):
            osc.handle(f"/djay/turntable{n}/playback/time", [0.0], i * 0.02)
    d._osc_slow(0.18)
    d._osc_reading(0.18)
    assert set(d.decks) == {1}
    deck = d.decks[1]
    assert (deck.title, deck.length, deck.pos, deck.play) == ("Adagio For Strings", 185.0, 0.0, False)


def test_a_new_track_is_lit_while_its_file_is_looked_up(monkeypatch):
    from amadeus.show.sources import djay as djay_module

    monkeypatch.setattr(djay_module, "length_of", lambda f: 144.0)
    osc = Osc(listen=False)
    d = make_djay(osc)
    for addr, v in [
        ("/djay/turntable1/song/title", "MATADORA"), ("/djay/turntable1/song/artist", "KAROL G"),
        ("/djay/turntable1/song/duration", 144.65), ("/djay/turntable1/song/bpm", 89.0),
        ("/djay/turntable1/song/loaded", 1), ("/djay/turntable1/playback/playing", 1),
    ]:  # fmt: skip
        osc.handle(addr, [v], 0.0)
    for i in range(10):
        osc.handle("/djay/turntable1/playback/time", [5.0 + i * 0.02], i * 0.02)
    d._osc_reading(0.18)  # its track not looked up yet (_tracks runs on its own thread)
    deck = d.decks[1]
    assert deck.file == "" and deck.title == "MATADORA" and deck.play and deck.bpm0 == 89.0  # the stand-in's tempo


def test_a_slow_lookup_never_holds_up_the_playhead(monkeypatch):
    """A library read that hangs (a busy computer, djay's window not answering) must not stop the readings: the
    show would take djay for silent and go dark."""
    import time

    from amadeus.show.sources import djay as djay_module

    monkeypatch.setattr(djay_module, "length_of", lambda f: 144.0)
    osc = Osc(listen=False)
    d = make_djay(osc)
    hang = threading.Event()

    class SlowLibrary:
        def find(self, title, artist):
            hang.wait(5.0)
            return ""

    d.library, d.running, d.period = SlowLibrary(), True, 0.005
    for addr, v in [("/djay/turntable1/song/title", "MATADORA"), ("/djay/turntable1/song/loaded", 1),
                    ("/djay/turntable1/playback/playing", 1)]:  # fmt: skip
        osc.handle(addr, [v], time.monotonic())

    def feed():
        while d.running:
            osc.handle("/djay/turntable1/playback/time", [time.monotonic()], time.monotonic())
            time.sleep(0.02)

    threads = [threading.Thread(target=f, daemon=True) for f in (feed, d._tracks, d._run)]
    try:
        for th in threads:
            th.start()
        time.sleep(0.6)  # the lookup hangs all this while
        assert d.alive() and d.decks[1].play and d.decks[1].title == "MATADORA"
    finally:
        d.running = False
        hang.set()


def test_djays_section_and_bar_reach_the_deck(monkeypatch):
    from amadeus.show.sources import djay as djay_module

    monkeypatch.setattr(djay_module, "length_of", lambda f: 144.0)
    osc = Osc(listen=False)
    d = make_djay(osc)
    for addr, v in [
        ("/djay/turntable1/song/title", "MATADORA"), ("/djay/turntable1/song/bpm", 120.0),
        ("/djay/turntable1/playback/bpm", 120.0), ("/djay/turntable1/song/loaded", 1),
        ("/djay/turntable1/playback/playing", 1), ("/djay/turntable1/playback/segment/type", "Buildup"),
        ("/djay/turntable1/playback/segment/upcomingType", "Drop"),
    ]:  # fmt: skip
        osc.handle(addr, [v], 0.0)
    for i in range(10):
        osc.handle("/djay/turntable1/playback/time", [5.0 + i * 0.02], i * 0.02)
    osc.handle("/djay/turntable1/playback/barPhase", [2.5], 0.18)  # beats into the bar
    d._osc_slow(0.18)
    d._osc_reading(0.18)
    deck = d.decks[1]
    assert (deck.section, deck.upcoming) == ("Buildup", "Drop") and deck.bar_beat == pytest.approx(2.5)
    assert deck.bar_beat_at(0.18 + 0.5) == pytest.approx(3.5)  # 120 BPM: a beat on, half a second later


def test_a_late_read_is_not_a_stop():
    """The listener thread held up (a busy computer) reads nothing for a while: the deck plays on, its position
    runs on, until djay's messages say otherwise or nothing comes at all for a second."""
    osc = Osc(listen=False)
    for i in range(10):
        osc.handle("/djay/turntable1/playback/time", [30.0 + i * 0.02], i * 0.02)
    d, t = osc.decks[1], 0.18
    assert d.play(t + 0.4) and abs(d.pos(t + 0.4) - 30.58) < 1e-6  # 400 ms unread: still playing, on time
    assert not d.play(t + SILENT_S + 0.01)
    for i in range(1, 8):  # then its messages come in, the time standing still: paused
        osc.handle("/djay/turntable1/playback/time", [30.18], t + i * 0.02)
    assert not d.play(t + 0.14)
