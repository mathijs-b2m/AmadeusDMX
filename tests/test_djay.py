"""djay: the playhead from a whole-second label that is late by up to LATE_S, never early."""

import random

import pytest

from amadeus.show.sources.djay import LATE_S, Playhead, clock, decks_in, percent, position


def test_labels():
    assert clock("01:07") == 67 and clock("-01:23") == 83 and clock("1:02:03") == 3723 and clock("x") is None
    assert abs(percent("0.9%") - 0.009) < 1e-12 and percent("100%") == 1.0


def test_djay_6_clock_elapsed_or_remaining():
    """djay 6: one 'Time' clock per deck, elapsed or remaining; the remaining one drops its fraction too."""
    assert decks_in(["Time, Deck 1", "Duration, Deck 1", "Elapsed time, Deck 3", "Time"]) == [1, 3]
    assert position("02:28") == 148.0 and position("x") is None and position(None) is None
    # 200.4 s long, showing -02:28: 148.x s left, so the playhead last crossed 200.4 - 149 = 51.4 s
    assert abs(position("-02:28", 200.4) - 51.4) < 1e-9
    assert position("-02:28", 0.0, "03:20") == 51.5  # no exact length: djay's whole-second Duration + 0.5
    assert position("-02:28") is None and position("-00:00", 0.3) == 0.0


def test_a_remaining_clock_ticks_the_playhead_as_exactly():
    """Remaining whole seconds counting down give ticks at length - k: the playhead as exact as elapsed."""
    length, start, rnd = 187.37, 20.2, random.Random(3)
    head = Playhead()
    head.seen(position(f"-{int(length - start) // 60:02d}:{int(length - start) % 60:02d}", length), 0.0)
    head.set_play(True, 0.0)
    k = int(length - start)  # the remaining clock shows k while length - pos is in [k, k + 1)
    while (cross := (length - k) - start) < 6.0:  # pos crosses length - k: the clock turns to k - 1
        k -= 1
        shown = position(f"-{k // 60:02d}:{k % 60:02d}", length)
        assert head.seen(shown, cross + rnd.uniform(0, LATE_S - 0.05)) == "tick"
    err = head.at(6.0) - (start + 6.0)
    assert -0.06 < err <= 0.001


def run(head, start, until, speed=1.0, t0=0.0, seed=1, late=LATE_S - 0.05):
    """Play from `start` at time t0: every whole second crossed shows up 0..late later."""
    rnd, k = random.Random(seed), int(start) + 1
    while (t0 + (k - start) / speed) < until:
        cross = t0 + (k - start) / speed
        head.seen(k, cross + rnd.uniform(0, late))
        k += 1


def test_ticks_give_the_playhead_within_some_milliseconds():
    head = Playhead()
    head.seen(10, 0.0)  # paused at 10.x: the first label
    head.set_play(True, 0.0)
    head.frozen = head.coarse[1]
    true_start = 10.3
    head.ticks.clear()
    head.coarse = (0.0, true_start)
    run(head, true_start, 12.0)
    err = head.at(12.0) - (true_start + 12.0)
    assert -0.06 < err <= 0.001  # never ahead; the least late of 8 ticks is close


def test_a_tempo_change_keeps_the_position():
    head = Playhead()
    head.seen(0, 0.0)
    head.set_play(True, 0.0)
    head.coarse = (0.0, 0.0)
    run(head, 0.0, 6.0)
    before = head.at(6.0)
    head.set_speed(1.05, 6.0)
    assert abs(head.at(6.0) - before) < 1e-9 and abs(head.at(7.0) - before - 1.05) < 1e-9


def test_a_seek_starts_over_coarse_then_ticks_again():
    head = Playhead()
    head.seen(0, 0.0)
    head.set_play(True, 0.0)
    head.coarse = (0.0, 0.0)
    run(head, 0.0, 5.0)
    assert head.seen(40, 5.0) == "jump" and not head.ticks and head.coarse == (5.0, 40.5)
    # the real position was 40.2: the next tick (41) comes 0.8 s later and puts it right
    assert head.seen(41, 5.8 + 0.03) == "tick"
    assert abs(head.at(6.0) - (40.2 + 1.0)) < 0.05


def test_pause_holds_the_position():
    head = Playhead()
    head.seen(0, 0.0)
    head.set_play(True, 0.0)
    head.coarse = (0.0, 0.0)
    run(head, 0.0, 3.5)
    head.set_play(False, 3.5)
    assert abs(head.at(10.0) - head.at(3.5)) < 1e-9 and abs(head.at(3.5) - 3.5) < 0.06


class FakeWindow:
    def __init__(self, labels: dict):
        self.labels = labels

    def value(self, label):
        return self.labels.get(label)

    def decks(self):
        return [1]

    def bpm(self, n):
        return 0.0


def test_a_streamed_track_is_fetched_as_soon_as_it_is_loaded(capsys):
    """djay records a Spotify track in its library only once it plays: loaded and paused, it is looked for by
    artist and title (length from the deck's clocks); once djay knows it, its copy is checked and kept."""
    import threading

    from amadeus.show.sources import djay
    from amadeus.show.sources.base import DeckBook
    from amadeus.show.sources.streamed import Stream

    class Library:
        def find(self, title, artist):
            return ""  # djay's library: no file of it

    class Resolver:
        ready = threading.Event()

        def find(self, path, artist, title):
            return ""  # not on this computer

    class Streams:
        known = {}

        def find(self, title, artist):
            return self.known.get((title, artist))

    class Fetcher:
        asked = []

        def file(self, s):
            self.asked.append(s)
            return "/cache/streamed/copy.m4a" if len(self.asked) > 1 else ""

        def status(self, s):
            return "done" if len(self.asked) > 1 else "waiting"

        def standing_in(self, s):
            return False

    d = djay.Djay.__new__(djay.Djay)
    d.window = FakeWindow({"Title, Deck 1": "Toxic", "Artist, Deck 1": "Britney Spears", "Elapsed time, Deck 1":
                           "00:00", "Remaining time, Deck 1": "-03:20", "Play / Pause, Deck 1": None})  # fmt: skip
    d.library, d.resolver, d.streams, d.fetcher = Library(), Resolver(), Streams(), Fetcher()
    d.streamed, d.info, d.heads, d.xfader, d.link = True, {}, {}, 0.5, None
    d.book, d.latency, d.packets = DeckBook(), 0.0, 0
    d.resolver.ready.set()
    d._slow(0.0)
    d._window_tracks()
    guess = d.fetcher.asked[0]
    assert guess.guess and (guess.title, guess.artist, guess.length) == ("Toxic", "Britney Spears", 200.0)
    d._slow(0.2)
    d._window_tracks()  # the copy is in: the deck has its file while still paused
    d._reading(0.2)
    deck = d.decks[1]
    assert deck.file == "/cache/streamed/copy.m4a" and not deck.play and deck.length == 200.0
    real = Stream("spotify", "6I9", "Toxic", "Britney Spears", "US1", 198.8)
    Streams.known[("Toxic", "Britney Spears")] = real
    d._slow(0.4)
    d._window_tracks()  # played: djay's library knows it now
    assert d.fetcher.asked[-1] is real and d.info[1]["stream"] is real and d.info[1]["length"] == 198.8
    assert "looking for a copy by artist and title" in capsys.readouterr().out


def test_a_stand_in_copy_gives_way_to_the_exact_one():
    """A copy of another version lights a streamed track while its exact copy is fetched: the deck asks again
    until the exact one is in, instead of lighting the other version all track (it was 5-7 s late)."""
    import threading

    from amadeus.show.sources import djay
    from amadeus.show.sources.streamed import Stream

    real = Stream("spotify", "6EG", "Santa Claus", "DVLM", "BEG1", 163.6)

    class Library:
        def find(self, title, artist):
            return ""

    class Resolver:
        ready = threading.Event()

        def find(self, path, artist, title):
            return ""

    class Streams:
        def find(self, title, artist):
            return real

    class Fetcher:  # as streamed.Fetcher: the stand-in goes once file() hands out the exact copy
        exact_in, standing = False, True

        def file(self, s):
            self.standing = not self.exact_in
            return "/cache/streamed/exact.m4a" if self.exact_in else "/cache/streamed/other-version.m4a"

        def status(self, s):
            return "done"

        def standing_in(self, s):
            return self.standing

    d = djay.Djay.__new__(djay.Djay)
    d.library, d.resolver, d.streams, d.fetcher = Library(), Resolver(), Streams(), Fetcher()
    d.streamed, d.info = True, {}
    assert d._track(1, "Santa Claus", "DVLM", lambda: None)["file"] == "/cache/streamed/other-version.m4a"
    assert d._track(1, "Santa Claus", "DVLM", lambda: None)["file"] == "/cache/streamed/other-version.m4a"
    d.fetcher.exact_in = True
    assert d._track(1, "Santa Claus", "DVLM", lambda: None)["file"] == "/cache/streamed/exact.m4a"


def test_streamed_tracks_switched_on_in_settings_get_their_fetcher(monkeypatch):
    """Settings ▸ Integrations ▸ Streamed tracks is enough: not only --streamed fetches copies of Spotify tracks."""
    from amadeus.show.sources import djay

    made = []
    monkeypatch.setattr(djay, "enabled", lambda: True)
    monkeypatch.setattr(djay, "Fetcher", lambda: made.append(1) or "fetcher")
    from unittest.mock import MagicMock

    for name in ("open_window", "DjayStreams", "Resolver", "Library"):  # no djay here: its window and library
        monkeypatch.setattr(djay, name, MagicMock())
    d = djay.Djay(link=0, streamed=0)
    assert d.streamed and d.fetcher == "fetcher" and made == [1]
    monkeypatch.setattr(djay, "enabled", lambda: False)
    assert djay.Djay(link=0, streamed=0).fetcher is None


@pytest.mark.parametrize("error", [PermissionError(13, "Permission denied"), SystemExit("no"), RuntimeError("COM")])
def test_a_window_that_cannot_be_read_never_stops_the_show(monkeypatch, capsys, error):
    """djay Pro 6 sends its decks itself: whatever is wrong with its window, the show follows those."""
    from unittest.mock import MagicMock

    from amadeus.show.sources import djay

    def broken():
        raise error

    for name in ("DjayStreams", "Resolver", "Library", "Osc"):
        monkeypatch.setattr(djay, name, MagicMock())
    monkeypatch.setattr(djay, "enabled", lambda: False)
    monkeypatch.setattr(djay, "open_window", broken)
    d = djay.Djay(link=0, streamed=0)
    d.running = False
    assert isinstance(d.window, djay.NoWindow) and "OSC output only" in capsys.readouterr().out
    with pytest.raises(type(error)):  # neither its window nor its output: nothing to follow
        djay.Djay(link=0, streamed=0, osc=0)


def test_the_apps_hear_what_djay_does_while_the_show_waits(monkeypatch):
    """djay open without sending (free djay 6, or OSC off): said after a while, and gone as soon as it sends."""
    from amadeus.show.sources import djay

    d = djay.Djay.__new__(djay.Djay)
    d.window, d.open_since, d.looked = djay.NoWindow(), None, -djay.LOOK_S
    sending, running = [False], [[]]
    monkeypatch.setattr(d, "_osc_on", lambda now=None: sending[0], raising=False)
    monkeypatch.setattr(djay.system, "processes", lambda: running[0])
    t = [100.0]
    monkeypatch.setattr(djay.time, "monotonic", lambda: t[0])

    def after(s):
        for _ in range(int(s)):
            t[0] += 1.0
            d._look(t[0])
        return d.hint()

    assert after(30) is None  # djay isn't open: nothing to say but what to load
    running[0] = [(7, r"C:\\Program Files\\WindowsApps\\djay Pro.exe"), (8, "python -m amadeus live --source djay")]
    assert after(5) is None and after(15) == "silent"
    sending[0] = True
    assert after(1) == "sending"
    sending[0] = False
    assert after(1) is None and after(20) == "silent"
    running[0] = running[0][1:]  # djay closed; our own engine isn't djay
    assert after(5) is None
