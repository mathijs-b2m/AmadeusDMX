"""Denon DJ players running Engine DJ OS (SC5000/SC6000, Prime 4/2/Go, SC Live, …): StageLinQ, over the network.

Tested on a Prime 4 (it calls itself JC11) with Engine DJ OS 5.4.0.

Written from the community's protocol notes (chrisle/StageLinq and icedream/go-stagelinq, both MIT). Not an official
interface: a firmware update can change it.

- **Discovery:** every device announces itself by UDP broadcast on 51337 with the TCP port it listens on; we announce
  ourselves the same way, as the "now playing" client the players know.
- **Services**, each on a TCP port the device names:
  `StateMap`   on change: the track (title, artist, length, its path on the stick), play, tempo, faders;
  `BeatInfo`   a steady stream per deck: beat, tempo and the playhead in samples, stamped with the device's clock;
  `FileTransfer` the audio file itself, when it isn't on this computer (players.py).

Position: the playhead divided by the track's sample rate. The device's own clock stamps it, so network jitter
cancels out: the smallest `arrival − stamp` of the last seconds is the offset between the two clocks.
"""

from __future__ import annotations

import json
import queue
import re
import socket
import struct
import threading
import time
import traceback
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

from amadeus.show.sources import players
from amadeus.show.sources.base import Deck, Source
from amadeus.show.sources.resolve import Resolver

PORT = 51337
TOKEN = bytes.fromhex("52fdfc072182654f163f5f0f9a621d72")  # the client id the community's libraries use
ANNOUNCE_S = 1.0
CLOCK_KEEP_S = 10.0  # longer than a network drop the show plays through
MOVED_S = 0.15  # the playhead stood still for this long: the deck doesn't play
RATE_S = 0.12  # the playback speed is measured over at least this long
JUMP_S = 0.1  # the playhead this far from where it should be: the DJ jumped
BEATS_S = 0.5  # no beat info from any player for this long: nothing to report, live mode's grace period takes over
QUIET_S = 5.0  # one player silent this long while another one plays: its decks stop (about live mode's grace period)
SETTLED_S = 0.25  # a player just (re)connected lists its decks one state at a time: complete once it pauses this long
SETTLED_MAX_S = 1.5  # ...or after this long (a fader that moves meanwhile sends all the time)
PUBLISH_S = 0.015
CHUNK = 4096
FILE_TIMEOUT_S = 15.0  # nothing of a file for this long: given up
NOT_PLAYERS = {"nowplaying", "soundswitch", "resolume", "offlineanalyzer", "jm08", "sss0", "amadeus"}

DECK_STATES = (
    "Play", "PlayState", "CurrentBPM", "ExternalMixerVolume", "DeckIsMaster",
    "Track/ArtistName", "Track/SongName", "Track/SongLoaded", "Track/TrackLength", "Track/TrackNetworkPath",
    "Track/SampleRate", "Track/TrackBytes",
)  # fmt: skip
STATES = (
    [f"/Engine/Deck{n}/{s}" for n in (1, 2, 3, 4) for s in DECK_STATES]
    + [f"/Mixer/CH{n}faderPosition" for n in (1, 2, 3, 4)]
    + ["/Client/Preferences/Player"]
)
DECK = re.compile(r"/Engine/Deck(\d)/(.+)")


def text(s: str) -> bytes:
    b = s.encode("utf-16-be")
    return struct.pack(">I", len(b)) + b


def read_text(data: bytes, i: int) -> tuple[str, int]:
    (n,) = struct.unpack_from(">I", data, i)
    if i + 4 + n > len(data):
        raise ValueError("text cut short")
    return data[i + 4 : i + 4 + n].decode("utf-16-be"), i + 4 + n


def announcement(action: str = "DISCOVERER_HOWDY_", port: int = 0, token: bytes = TOKEN, source: str = "np2",
                 name: str = "nowplaying", version: str = "2.2.0") -> bytes:  # fmt: skip
    return b"airD" + token + text(source) + text(action) + text(name) + text(version) + struct.pack(">H", port)


def parse_announcement(data: bytes) -> dict | None:
    if data[:4] != b"airD" or len(data) < 24:
        return None
    try:
        source, i = read_text(data, 20)
        action, i = read_text(data, i)
        name, i = read_text(data, i)
        version, i = read_text(data, i)
        (port,) = struct.unpack_from(">H", data, i)
    except (ValueError, struct.error):
        return None
    return {"token": data[4:20], "source": source, "action": action, "name": name, "version": version, "port": port}


def parse_state(msg: bytes) -> tuple[str, object] | None:
    """A StateMap message → (state, value); None for the others (e.g. the answer to a subscription)."""
    if msg[:8] != b"smaa\0\0\0\0":
        return None
    try:
        name, i = read_text(msg, 8)
        v = json.loads(read_text(msg, i)[0])
    except (ValueError, struct.error):
        return None
    if not isinstance(v, dict):
        return None
    return name, next((v[k] for k in ("string", "state", "value") if k in v), None)


def parse_beats(msg: bytes) -> tuple[int, list[tuple[float, float, float, float]]] | None:
    """A BeatInfo message → (the device's clock in ns, per deck: beat, beats in all, tempo, playhead (samples))."""
    if len(msg) < 16:
        return None
    _, clock, n = struct.unpack_from(">IQI", msg)
    if n > 8 or len(msg) < 16 + 32 * n:
        return None
    return clock, [
        (*struct.unpack_from(">3d", msg, 16 + 24 * i), struct.unpack_from(">d", msg, 16 + 24 * n + 8 * i)[0])
        for i in range(n)
    ]


class ClockOffset:
    """This computer's clock minus the device's: messages arrive late, never early, so the smallest is right."""

    def __init__(self):
        self.seen: deque[tuple[float, float]] = deque()
        self.stamp = 0

    def local(self, clock_ns: int, arrived: float) -> float:
        diff = arrived - clock_ns / 1e9
        if clock_ns < self.stamp:
            self.seen.clear()  # its clock was set back. (Late messages, held up by the network, still count up)
        self.stamp = clock_ns
        self.seen.append((arrived, diff))
        while arrived - self.seen[0][0] > CLOCK_KEEP_S:
            self.seen.popleft()
        return clock_ns / 1e9 + min(d for _, d in self.seen)


@dataclass
class PlayerDeck:
    states: dict = field(default_factory=dict)
    points: deque = field(default_factory=lambda: deque(maxlen=64))  # (time, playhead in samples): for its speed
    at: tuple[float, float] | None = None  # the last of them (its own field: another thread reads it)
    bpm: float = 0.0
    moved: float = -1e9
    heard: float = -1e9
    rate: float = 0.0  # its speed now
    rates: deque = field(default_factory=lambda: deque(maxlen=15))  # the last half second of them
    stood: bool = True  # the playhead didn't move in the last reading

    def beat(self, t: float, bpm: float, samples: float):
        if self.points and t <= self.points[-1][0]:
            return  # the clocks' offset got better: this one is as old as the last
        moves = bool(self.points) and abs(samples - self.points[-1][1]) > 0.5
        if moves:
            self.moved = t
        if not moves or self.stood:
            self.points.clear()  # it stands, or just started: a standstill is no part of its speed
        self.stood = not moves
        if self.points:
            t0, was = self.points[-1]
            if abs((samples - was) / self.sample_rate - (t - t0) * self.rate) > JUMP_S + (t - t0):
                self.points.clear()  # a jump is no speed: measured again from here
        self.bpm, self.heard = bpm, t
        self.at = (t, samples)
        self.points.append(self.at)
        old = next((p for p in reversed(self.points) if t - p[0] >= RATE_S), None)
        if old is not None:
            rate = (samples - old[1]) / self.sample_rate / (t - old[0])
            if 0.05 < abs(rate) < 4.0:
                self.rate = rate
                self.rates.append(rate)

    @property
    def steady_rate(self) -> float:
        """Its speed without the odd reading (the moment it stops): what the track's own tempo is worked out with."""
        rates = sorted(self.rates)  # (one copy: the beats' thread adds to it meanwhile)
        return rates[len(rates) // 2] if rates else 1.0

    @property
    def sample_rate(self) -> float:
        r = _number(self.states.get("Track/SampleRate"))
        return r if r >= 8000 else 44100.0

    @property
    def path(self) -> str:
        return str(self.states.get("Track/TrackNetworkPath") or "")

    @property
    def playing(self) -> bool:
        if self.states.get("PlayState", self.states.get("Play")) is False:
            return False
        return self.heard - self.moved < MOVED_S


def _number(v) -> float:
    return float(v) if isinstance(v, int | float) else 0.0


def device_path(network_path: str) -> str:
    """The path FileTransfer wants: net://<device>/USB 1/Contents/a.mp3 → /USB 1/Contents/a.mp3 ("": a stream)."""
    m = re.fullmatch(r"net://[^/]+(/([^/]+)/.+)", network_path)
    return m.group(1) if m and "unknown" not in m.group(2).lower() else ""


def recv_exact(sock: socket.socket, n: int) -> bytes:
    out = bytearray()
    while len(out) < n:
        data = sock.recv(min(65536, n - len(out)))
        if not data:
            raise ConnectionError("the player closed the connection")
        out += data
    return bytes(out)


def recv_message(sock: socket.socket) -> bytes:
    (n,) = struct.unpack(">I", recv_exact(sock, 4))
    if n > 32 << 20:
        raise ConnectionError("not a StageLinQ message")
    return recv_exact(sock, n)


def framed(body: bytes) -> bytes:
    return struct.pack(">I", len(body)) + body


class Device:
    """One player: its connections, and its decks as it reports them."""

    def __init__(self, source: StageLinq, ip: str, info: dict):
        self.source, self.ip, self.info = source, ip, info
        self.name = f"{info['name']} at {ip}"
        self.decks: dict[int, PlayerDeck] = {}
        self.mixer: dict[int, float] = {}
        self.player = 0  # the player number set on the device
        self.ports: dict[str, int] = {}
        self.offset = ClockOffset()
        self.beats_at = -1e9  # when its last beat info came in
        self.first_state = self.last_state = 0.0
        self.settled = False
        self.seen = time.monotonic()
        self.up = True
        self.socks: list[socket.socket] = []
        threading.Thread(target=self._run, daemon=True, name=f"stagelinq-{ip}").start()

    def _connect(self, port: int) -> socket.socket:
        s = socket.create_connection((self.ip, port), timeout=5)
        s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.socks.append(s)
        return s

    def reports(self, now: float) -> bool:
        """It says where its decks are, and all of them are known."""
        if not self.settled and self.first_state:
            self.settled = now - self.last_state > SETTLED_S or now - self.first_state > SETTLED_MAX_S
        return self.up and self.settled and now - self.beats_at < BEATS_S

    def service(self, name: str) -> socket.socket:
        s = self._connect(self.ports[name])
        s.sendall(struct.pack(">I", 0) + TOKEN + text(name) + struct.pack(">H", s.getsockname()[1]))
        return s

    def _run(self):
        try:
            main = self._connect(self.info["port"])
            main.sendall(struct.pack(">I", 2) + TOKEN)
            self._read_services(main)
            for name, reader in (("StateMap", self._states), ("BeatInfo", self._beats)):
                if name in self.ports:
                    threading.Thread(target=self._guard, args=(reader,), daemon=True).start()
                else:
                    self.source.say((self.ip, name), f"{self.name} offers no {name}: its decks can't be followed")
            main.settimeout(0.25)
            while self.up and self.source.running:  # keeps the connection alive, as the known clients do
                main.sendall(struct.pack(">I", 1) + TOKEN + self.info["token"] + bytes(8))
                try:
                    if not main.recv(4096):
                        break
                except TimeoutError:
                    pass
        except Exception as e:  # (the same)
            if self.source.running:
                print(f"  {self.name}: {e!r}", flush=True)
        self.close()

    def _read_services(self, main: socket.socket):
        """The device lists its services after we ask; it ends the list with its next time stamp."""
        end = time.monotonic() + 5
        main.settimeout(5)
        while time.monotonic() < end:
            try:
                (kind,) = struct.unpack(">I", recv_exact(main, 4))
            except TimeoutError:
                break  # it listed what it has
            recv_exact(main, 16)
            if kind == 0:
                (n,) = struct.unpack(">I", recv_exact(main, 4))
                if n > 1024:
                    raise ValueError("not a StageLinQ service list")
                name = recv_exact(main, n).decode("utf-16-be")
                (self.ports[name],) = struct.unpack(">H", recv_exact(main, 2))
            elif kind == 1:
                recv_exact(main, 24)
                if {"StateMap", "BeatInfo", "FileTransfer"} <= set(self.ports):
                    return
            elif kind != 2:
                raise ValueError(f"unknown StageLinQ message {kind}")
        if "StateMap" not in self.ports:
            raise ValueError("no answer to our request for its services")

    def _guard(self, reader):
        try:
            reader()
        except Exception as e:  # whatever it is: closed below, so the player is connected to again
            if self.up and self.source.running:
                print(f"  {self.name}: connection lost ({e!r}), trying again", flush=True)
        self.close()

    def _states(self):
        s = self.service("StateMap")
        for name in STATES:
            s.sendall(framed(b"smaa" + struct.pack(">I", 0x7D2) + text(name) + struct.pack(">I", 0)))
        s.settimeout(None)
        while self.up:
            got = parse_state(recv_message(s))
            if got:
                self.state(*got)

    def state(self, name: str, value):
        self.last_state = time.monotonic()
        self.first_state = self.first_state or self.last_state
        m = DECK.fullmatch(name)
        if m:
            n = int(m.group(1))
            d = self.decks.setdefault(n, PlayerDeck())
            if m.group(2) == "Track/TrackNetworkPath" and value != d.states.get(m.group(2)):
                # another track: its speed and position start over, on a new deck: the beats' thread may be busy
                # with the old one
                self.decks[n] = d = PlayerDeck({**d.states, m.group(2): value}, bpm=d.bpm)
            d.states[m.group(2)] = value
        elif name.startswith("/Mixer/CH"):
            self.mixer[int(name[9])] = _number(value)
        elif name == "/Client/Preferences/Player":
            self.player = int(value) if str(value).isdigit() else 0
        self.source.wake.set()

    def _beats(self):
        s = self.service("BeatInfo")
        s.sendall(framed(bytes(4)))
        s.settimeout(None)
        while self.up:
            msg = parse_beats(recv_message(s))
            if msg is None:
                continue
            now = time.monotonic()
            t = self.offset.local(msg[0], now)
            for i, (_, _, bpm, samples) in enumerate(msg[1], start=1):
                self.decks.setdefault(i, PlayerDeck()).beat(t, bpm, samples)
            self.beats_at = now
            self.source.wake.set()

    def fetch(self, path: str) -> bytes:
        """A file from the player's stick, in one go."""

        def ask(kind: int, body: bytes = b""):
            s.sendall(framed(b"fltx" + struct.pack(">II", 0, kind) + body))

        s = self.service("FileTransfer")
        try:
            s.settimeout(FILE_TIMEOUT_S)
            ask(0x7D4, text(path) + bytes(4))
            out, size = bytearray(), None
            while size is None or len(out) < size:
                m = recv_message(s)
                if m[:4] != b"fltx" or len(m) < 12 or m[4:8] != bytes(4):
                    continue
                (kind,) = struct.unpack_from(">I", m, 8)
                if kind == 4 and size is None:
                    _, size, transfer = struct.unpack_from(">III", m, 12)
                    if not size:
                        raise OSError(f"{path} isn't there")
                    # the device picks its chunk size (4096 or more): asking past the end is harmless
                    ask(0x7D5, struct.pack(">6I", 0, transfer, 0, 0, 0, (size - 1) // CHUNK))
                elif kind == 5 and size is not None:
                    out += m[24:]
                elif kind == 9:
                    raise OSError("the player stopped the transfer")
            ask(0x7D6)
            return bytes(out[:size])
        finally:
            s.close()
            if s in self.socks:
                self.socks.remove(s)

    def close(self):
        self.up = False
        for s in list(self.socks):
            try:
                s.close()
            except OSError:
                pass


class StageLinq(Source):
    """Follows every Denon player on the network. Options: port, broadcast (an address instead of everyone),
    fetch=0 (don't copy tracks from the players)."""

    label = "Engine DJ (Denon)"

    def __init__(self, port: int = PORT, broadcast: str = "", fetch: int = 1, cache: Path | None = None,
                 resolver: Resolver | None = None):  # fmt: skip
        super().__init__()
        self.port, self.broadcast, self.may_fetch = port, broadcast, bool(fetch)
        self.cache = cache or players.FOLDER
        self.resolver = resolver or Resolver()
        self.say = players.Said()
        self.devices: dict[bytes, Device] = {}
        self.files: dict[str, str] = {}  # track's network path → its file here ("" while it is being looked up)
        self.wanted: queue.Queue = queue.Queue()
        self.wake = threading.Event()
        self.running = True
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)  # SoundSwitch, Resolume, … listen here too
        if hasattr(socket, "SO_REUSEPORT"):
            self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
        self.sock.bind(("", port))
        self.sock.settimeout(0.5)
        for loop in (self._listen, self._announce, self._publish, self._files):
            threading.Thread(target=loop, daemon=True, name=f"stagelinq{loop.__name__}").start()

    def _send(self, action: str):
        packet = announcement(action)
        for ip in [""] if self.broadcast else (players.local_addresses() or [""]):
            try:
                with players.broadcaster(ip) as s:
                    s.sendto(packet, (self.broadcast or "255.255.255.255", self.port))
            except OSError:
                pass  # (a network that just went away)

    def _announce(self):
        while self.running:
            self._send("DISCOVERER_HOWDY_")
            time.sleep(ANNOUNCE_S)

    def _listen(self):
        while self.running:
            try:
                data, (ip, _) = self.sock.recvfrom(4096)
            except TimeoutError:
                continue
            except OSError:
                if self.running:
                    time.sleep(0.1)
                continue
            info = parse_announcement(data)
            if info:
                self.announced(ip, info)

    def announced(self, ip: str, info: dict):
        token = info["token"]
        if token == TOKEN or info["name"].lower() in NOT_PLAYERS:
            return
        d = self.devices.get(token)
        if "EXIT" in info["action"]:
            if d:
                d.close()
                self.devices = {k: v for k, v in self.devices.items() if k != token}
            return
        if not info["port"]:
            return
        if d is None or (not d.up and time.monotonic() - d.seen > 2.0):  # new, or its connection was lost
            print(f"  StageLinQ: {info['name']} {info['version']} at {ip}", flush=True)
            self.devices = {**self.devices, token: Device(self, ip, info)}
        elif d.up:
            d.seen = time.monotonic()

    def numbered(self) -> list[tuple[int, Device, int]]:
        """(deck number in the show, device, its own deck): an all-in-one's decks 1–4 as they are; with more
        players, two decks (layers) each, in the order of their player numbers."""
        devices = sorted((d for d in self.devices.values() if d.up), key=lambda d: (d.player or 99, d.ip))
        if len(devices) == 1:
            return [(n, devices[0], n) for n in sorted(devices[0].decks)]
        return [(2 * i + n, d, n) for i, d in enumerate(devices) for n in sorted(d.decks) if n <= 2]

    def readings(self, now: float) -> tuple[list[Deck], int]:
        out, master = [], 0
        for number, device, n in self.numbered():
            p = device.decks[n]
            s = p.states
            if s.get("Track/SongLoaded") is False or not (p.path or s.get("Track/SongName")):
                continue
            t, samples = p.at or (now, 0.0)
            play = p.playing and now - p.heard < QUIET_S
            bpm = p.bpm or _number(s.get("CurrentBPM"))
            volume = s.get("ExternalMixerVolume", device.mixer.get(n, 1.0))
            out.append(
                Deck(
                    number, self._file(device, p), max(0.0, samples / p.sample_rate), self._length(p), play,
                    bpm, bpm / p.steady_rate if p.steady_rate > 0 else bpm, min(1.0, max(0.0, _number(volume))),
                    t if play else now, title=str(s.get("Track/SongName") or ""),
                    artist=str(s.get("Track/ArtistName") or ""), track_id=p.path, rate=p.rate if play else 0.0,
                )
            )  # fmt: skip
            if s.get("DeckIsMaster") is True and play:
                master = number
        return out, master

    @staticmethod
    def _length(p: PlayerDeck) -> float:
        """TrackLength in seconds; a value no track is long enough for is in samples."""
        n = _number(p.states.get("Track/TrackLength"))
        return n / p.sample_rate if n > 36000 else n

    def _publish(self):
        shown = 0.0
        while self.running:
            self.wake.wait(0.2)
            self.wake.clear()
            now = time.monotonic()
            if now - shown < PUBLISH_S:
                time.sleep(PUBLISH_S)
                now = time.monotonic()
            shown = now
            try:
                # no beat info from any player (a short network drop): no reading, so live mode plays on for its
                # grace period instead of being told that the decks stopped
                if any(d.reports(now) for d in self.devices.values()):
                    self.received(*self.readings(now), now)
            except Exception as e:  # whatever it is, the show goes on with the next reading
                self.say(("publish", repr(e)), f"StageLinQ: a reading failed, going on\n{traceback.format_exc()}")

    # --- the audio ---

    def _file(self, device: Device, p: PlayerDeck) -> str:
        if not p.path:
            return ""
        if p.path not in self.files:
            self.files[p.path] = ""
            self.wanted.put((device, p.path))
        return self.files[p.path]

    def _files(self):
        self.resolver.ready.wait(10)
        while self.running:
            try:
                device, path = self.wanted.get(timeout=0.5)
            except queue.Empty:
                continue
            name = path.rsplit("/", 1)[-1]
            time.sleep(0.3)  # the track's other states (size, length) follow its path
            p = next((d for d in list(device.decks.values()) if d.path == path), None)
            if p is None:
                self.files.pop(path, None)  # no longer on a deck: looked up when it comes back
                continue
            try:
                self.files[path] = self._find(device, p, path, name)
            except Exception as e:  # one track fails, the next ones are still looked up
                print(f"  {name}: couldn't copy it from {device.name} ({e})", flush=True)
                threading.Timer(10, self.files.pop, (path, None)).start()  # asked for again while it is on a deck

    def _find(self, device: Device, p: PlayerDeck, path: str, name: str) -> str:
        size = int(_number(p.states.get("Track/TrackBytes")))
        there = device_path(path)
        found = players.local_copy(self.resolver, name, size, self._length(p))
        if found:
            return found
        if not there:
            self.say(path, f"{name}: a streamed track without a file: it plays a groove on its tempo")
            return ""
        if not self.may_fetch:
            self.say(path, f"{name} isn't in the music folders of this computer")
            return ""
        t0 = time.monotonic()
        file = players.fetch_once(players.cache_file(self.cache, name, there, size), lambda: device.fetch(there))
        print(f"  {name}: copied from {device.name} in {time.monotonic() - t0:.1f} s", flush=True)
        return file

    def hint(self) -> str | None:
        return "silent" if any(d.up for d in self.devices.values()) and not self.decks else None

    def close(self):
        if not self.running:
            return
        self.running = False
        self._send("DISCOVERER_EXIT_")
        for d in self.devices.values():
            d.close()
        self.sock.close()
