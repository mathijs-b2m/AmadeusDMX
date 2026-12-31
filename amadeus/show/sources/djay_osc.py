"""djay Pro 6's OSC output: what djay itself sends about its decks, over UDP. No packages needed.

djay Pro 6 (a Pro feature, macOS and Windows) sends its state as OSC to an IP address and port the DJ sets
(macOS: djay Pro ▸ Settings ▸ Advanced; Windows: the menu at the top left ▸ Advanced, at the bottom: a
switch, Enable OSC on macOS, and a Start button for when its status says Stopped). It sends everything, unasked:

- about 50 times a second per deck (also empty ones): `playback/time` (seconds into the track), `bar`, `beat`,
  `phase`, `barPhase`, and the deck's level (`/djay/mixer/turntableN/meter`);
- when it changes: the track (`song/title`, `artist`, `album`, `duration` exact, `bpm`, `key`, `loaded`),
  `playback/playing`, `playback/bpm` (streams while the pitch moves), djay's song sections
  (`playback/segment/type`, `upcomingType`: Intro, Verse, Buildup, Drop, …), the crossfader, line faders, EQs,
  Neural Mix stems, loops and FX.

So whatever is sent only on change is unknown until it next changes when we start listening mid-set. djay
answers `/djay/request/dumpAll` (at most once a second) on its listen port by sending all of it again.

A message travels a few milliseconds and arrives late, never early: as with djay's window clock (djay.Playhead),
over the last half second of `playback/time` the one predicting the furthest position is the least late.
"""

from __future__ import annotations

import re
import socket
import struct
import threading
import time
from collections import deque
from dataclasses import dataclass, field

PORT = 10000  # where djay sends to: djay's own default, so the DJ only switches OSC on
REPLY_PORT = 10001  # where djay listens for requests, if the DJ typed one in (djay has none by default)
FRESH_S = 0.5  # djay sends time 50 times a second: this long without a message, it stopped sending
KEEP_S = 0.5  # time messages kept to find the least late
JUMP_S = 0.1  # a time this far from where the deck should be: the DJ moved the playhead (seek, loop, nudge)
MOVED_S = 0.12  # the time stood still for this long (6 messages): the deck doesn't play
SILENT_S = 1.0  # no time message at all for this long: the deck doesn't play either (else a late read isn't a stop)
DUMP_EVERY_S = 1.0  # djay ignores dumpAll more often than this


def _s(data: bytes, i: int) -> tuple[str, int]:
    end = data.index(b"\0", i)
    return data[i:end].decode("latin-1"), (end + 4) & ~3


def parse(data: bytes):
    """One OSC packet → (address, [arguments]) for each message in it (bundles opened). Bad packets give nothing."""
    try:
        addr, i = _s(data, 0)
        if addr == "#bundle":
            i = 16
            while i + 4 <= len(data):
                (n,) = struct.unpack(">i", data[i : i + 4])
                yield from parse(data[i + 4 : i + 4 + n])
                i += 4 + n
            return
        tags, i = _s(data, i) if i < len(data) else (",", i)
        args: list = []
        for t in tags[1:]:
            if t in "if":
                args.append(struct.unpack(">" + t, data[i : i + 4])[0])
                i += 4
            elif t in "dh":
                args.append(struct.unpack(">" + ("d" if t == "d" else "q"), data[i : i + 8])[0])
                i += 8
            elif t == "s":
                v, i = _s(data, i)
                args.append(v)
            elif t in "TF":
                args.append(t == "T")
            elif t == "b":
                (n,) = struct.unpack(">i", data[i : i + 4])
                args.append(data[i + 4 : i + 4 + n])
                i = (i + 4 + n + 3) & ~3
            else:
                return  # a type we don't know: the rest can't be read
    except (ValueError, struct.error):
        return
    yield addr, args


def _pad(b: bytes) -> bytes:
    return b + b"\0" * (4 - len(b) % 4)


def message(addr: str, *args) -> bytes:
    """An OSC message: ints, floats and strings."""
    tags, body = ",", b""
    for a in args:
        if isinstance(a, bool | int):
            tags, body = tags + "i", body + struct.pack(">i", int(a))
        elif isinstance(a, float):
            tags, body = tags + "f", body + struct.pack(">f", a)
        else:
            tags, body = tags + "s", body + _pad(str(a).encode("utf-8"))
    return _pad(addr.encode()) + _pad(tags.encode()) + body


ESCAPE = re.compile(r"(?:\\\d{3})+")
UNICODE = re.compile(r"(?:\\u[0-9a-fA-F]{4})+")


def text(s: str) -> str:
    """djay's text: ASCII, other characters as '\\123' escapes. Read as octal bytes of UTF-8 ('\\303\\251' → 'é');
    a run that isn't UTF-8 as Latin-1, and decimal code points ('\\233' → 'é') when octal can't be. Characters past
    Latin-1 come as '\\u015e' (UTF-16, emoji as surrogate pairs): 'Tarkan - \\u015e\\u0131mar\\u0131k' → 'Şımarık'."""

    def utf16(m: re.Match) -> str:
        units = b"".join(int(m.group(0)[i + 2 : i + 6], 16).to_bytes(2, "big") for i in range(0, len(m.group(0)), 6))
        return units.decode("utf-16-be", errors="replace")

    def one(m: re.Match) -> str:
        codes = [m.group(0)[i + 1 : i + 4] for i in range(0, len(m.group(0)), 4)]
        if all(set(c) <= set("01234567") for c in codes):
            raw = bytes(int(c, 8) & 0xFF for c in codes)
            try:
                return raw.decode("utf-8")
            except UnicodeDecodeError:
                return raw.decode("latin-1")
        return "".join(chr(int(c)) for c in codes)

    if "\\" not in s:
        return s
    return ESCAPE.sub(one, UNICODE.sub(utf16, s))


class Clock:
    """A deck's position from djay's `playback/time` messages: each arrives late by a few ms, never early."""

    def __init__(self):
        self.seen: deque[tuple[float, float]] = deque()  # (arrived, time then)
        self.last: float | None = None
        self.moved = -1e9  # when the time last changed
        self.heard = -1e9  # when its last message arrived
        self.speed = 1.0

    def add(self, pos: float, t: float):
        if self.last is not None and abs(pos - self.last) > 1e-5:
            self.moved = t
        playing = t - self.moved < MOVED_S
        self.heard = t
        if self.seen and abs(pos - self.at(t, playing)) > JUMP_S:
            self.seen.clear()  # the DJ moved the playhead, or it stopped / started: start over from here
        self.last = pos
        self.seen.append((t, pos))
        while self.seen and t - self.seen[0][0] > KEEP_S:
            self.seen.popleft()

    def set_speed(self, speed: float, t: float):
        if speed > 0 and abs(speed - self.speed) > 1e-4:
            if self.seen:
                p = self.at(t, True)
                self.seen.clear()
                self.seen.append((t, p))
            self.speed = speed

    def at(self, t: float, playing: bool) -> float:
        if not self.seen:
            return self.last or 0.0
        if not playing:
            return self.seen[-1][1]
        return max(p + (t - at) * self.speed for at, p in self.seen)


@dataclass
class OscDeck:
    """One djay deck as its OSC messages say. None: not heard yet."""

    n: int
    title: str | None = None
    artist: str | None = None
    loaded: bool | None = None
    duration: float = 0.0
    song_bpm: float = 0.0  # the track's own tempo
    bpm: float = 0.0  # as it plays now
    playing: bool | None = None
    started: float = -1e9  # when `playing` last turned on
    line: float = 1.0
    external: float = 1.0  # an external mixer's line fader (djay hears it over MIDI)
    section: str = ""
    upcoming: str = ""
    bar_phase: tuple[float, float] | None = None  # (when, djay's barPhase then)
    level: tuple[float, float] | None = None  # (position, dB): the deck's meter as it last came
    bar_phase_max: float = 0.0  # the largest barPhase seen: above 1, it counts beats (0..4), else bars (0..1)
    clock: Clock = field(default_factory=Clock)

    def bar_beat(self, t: float) -> float | None:
        """Beats into the bar at t, by djay's beat grid (None: djay hasn't said)."""
        if self.bar_phase is None:
            return None
        at, v = self.bar_phase
        beats = v if self.bar_phase_max > 1.0 else 4.0 * v
        tempo = self.bpm or self.song_bpm
        return (beats + ((t - at) * tempo / 60.0 if self.play(t) and tempo else 0.0)) % 4.0

    def play(self, t: float) -> bool:
        """Playing: djay says so (or hasn't said) and its time moves (or just started). Stood still only when
        djay's own messages say so: a busy computer that reads them late hasn't heard the deck stop, and must
        not fade out a track that still plays."""
        if self.playing is False:
            return False
        since = max(self.clock.moved, self.started if self.playing else -1e9)
        if t - since < MOVED_S:
            return True
        return self.clock.heard - since < MOVED_S and t - since < SILENT_S

    def pos(self, t: float) -> float:
        return self.clock.at(t, self.play(t))

    @property
    def speed(self) -> float:
        return self.bpm / self.song_bpm if self.bpm > 1 and self.song_bpm > 1 else 1.0


DECK = re.compile(r"/djay/(?:mixer/)?turntable(\d+)/(.+)")


class Osc:
    """Listens for djay's OSC on a UDP port (any network: a DJ laptop can send to this computer's address)."""

    def __init__(self, port: int = PORT, reply_port: int = REPLY_PORT, listen: bool = True):
        self.port, self.reply_port = port, reply_port
        self.decks: dict[int, OscDeck] = {}
        self.crossfader: float | None = None
        self.last = -1e9  # when djay last sent anything
        self.count = 0
        self.sender: str | None = None  # djay's address: requests go there
        self.asked = -1e9
        self.running = True
        self.sock = None
        if listen:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self.sock.bind(("0.0.0.0", port))  # OSError when the port is taken: the caller says so
            self.sock.settimeout(0.5)
            threading.Thread(target=self._listen, daemon=True, name="djay-osc").start()

    def _listen(self):
        while self.running:
            try:
                data, src = self.sock.recvfrom(65536)
            except TimeoutError:
                continue
            except OSError:
                if self.running:
                    time.sleep(0.1)
                continue
            self.sender = src[0]
            self.packet(data, time.monotonic())

    def packet(self, data: bytes, t: float):
        for addr, args in parse(data):
            self.handle(addr, args, t)

    def handle(self, addr: str, args: list, t: float):
        self.last = t
        self.count += 1
        if not args:
            return
        v = args[0]
        if addr == "/djay/mixer/crossfader":
            self.crossfader = float(v)
            return
        m = DECK.fullmatch(addr)
        if not m:
            return
        n, what = int(m.group(1)), m.group(2)
        d = self.decks.get(n)
        if d is None:
            d = self.decks[n] = OscDeck(n)
        if what == "playback/time":
            d.clock.add(float(v), t)
        elif what == "playback/bpm":
            d.bpm = float(v)
            d.clock.set_speed(d.speed, t)
        elif what == "playback/playing":
            on = bool(v)
            if on and not d.playing:
                d.started = t
            d.playing = on
        elif what == "song/title":
            d.title = text(str(v))
        elif what == "song/artist":
            d.artist = text(str(v))
        elif what == "song/loaded":
            d.loaded = bool(v)
            if not d.loaded:  # ejected, or a new track coming (its title follows in a few ms)
                d.title = d.artist = None
                d.duration = d.song_bpm = 0.0
                d.section = d.upcoming = ""
        elif what == "song/duration":
            d.duration = float(v)
        elif what == "song/bpm":
            d.song_bpm = float(v)
            d.clock.set_speed(d.speed, t)
        elif what == "meter":  # (dB: 0 full, -300 nothing)
            if d.play(t):
                d.level = (d.pos(t), float(v))
        elif what == "lineFader":
            d.line = float(v)
        elif what == "externalLineFader":
            d.external = float(v)
        elif what == "playback/barPhase":
            d.bar_phase, d.bar_phase_max = (t, float(v)), max(d.bar_phase_max, float(v))
        elif what == "playback/segment/type":
            d.section = text(str(v))
        elif what == "playback/segment/upcomingType":
            d.upcoming = text(str(v))

    def fresh(self, t: float | None = None) -> bool:
        return (time.monotonic() if t is None else t) - self.last < FRESH_S

    def ask_all(self, t: float | None = None) -> bool:
        """Ask djay to send everything again (titles, play state, faders), at most once a second."""
        t = time.monotonic() if t is None else t
        if self.sock is None or not self.sender or t - self.asked < DUMP_EVERY_S:
            return False
        self.asked = t
        try:
            self.sock.sendto(message("/djay/request/dumpAll"), (self.sender, self.reply_port))
        except OSError:
            return False
        return True

    def close(self):
        self.running = False
        if self.sock is not None:
            self.sock.close()
