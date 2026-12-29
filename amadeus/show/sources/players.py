"""What a standalone player's integration needs beside its protocol (stagelinq.py): the network it is found on, and
the audio of the tracks on its USB stick.

The show needs a track's audio to analyse it. A player plays from a stick, so the file is usually not on this
computer: it is looked up in the music folders first (the same file name and the same size: the same file), else
copied from the player over the network, once, into `.cache/players/`. Nothing is ever written to a player.
"""

from __future__ import annotations

import hashlib
import re
import socket
import threading
from collections.abc import Callable
from pathlib import Path

from amadeus import paths
from amadeus.show.sources.resolve import Resolver, length_of

FOLDER = paths.CACHE / "players"
SAME_LENGTH_S = 0.5  # a file of the same name whose size isn't known: its length must match this well


def local_addresses() -> list[str]:
    """This computer's IPv4 addresses, one per network (cable, Wi-Fi, self-assigned 169.254.x.x)."""
    found = []
    try:
        found += [a[4][0] for a in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)]
    except OSError:
        pass
    for there in ("192.168.255.254", "10.255.255.254", "172.31.255.254", "169.254.255.254", "8.8.8.8"):
        found.append(address_towards(there))
    return [a for a in dict.fromkeys(found) if a and not a.startswith("127.")]


def address_towards(ip: str) -> str:
    """Which of this computer's addresses talks to `ip` ("" when there is no route). Sends nothing."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect((ip, 9))
            return s.getsockname()[0]
        except OSError:
            return ""


def broadcaster(ip: str = "") -> socket.socket:
    """A socket that broadcasts out of the network `ip` is on (Windows only uses one network otherwise)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    s.bind((ip, 0))
    return s


def local_copy(resolver: Resolver, name: str, size: int = 0, length: float = 0.0) -> str:
    """The same file on this computer: its name, and its size (or, when the player doesn't say, its length)."""
    for f in resolver.by_name.get(name.lower(), []):
        try:
            if size:
                if f.stat().st_size == size:
                    return str(f)
            elif length and abs((length_of(f) or 0.0) - length) < SAME_LENGTH_S:
                return str(f)
        except OSError:
            continue
    return ""


def cache_file(folder: Path, name: str, *identity) -> Path:
    """Where a player's file is kept: its own name (the show names the track by it) and what identifies it."""
    p = Path(name.replace("\\", "/")).name
    stem, suffix = Path(p).stem, Path(p).suffix
    tag = hashlib.sha256("|".join(map(str, (p, *identity))).encode()).hexdigest()[:10]
    return folder / f"{re.sub(r'[^\w .()&+-]', '_', stem)[:80].strip()} [{tag}]{suffix.lower()}"


def fetch_once(dest: Path, fetch: Callable[[], bytes]) -> str:
    """The cached file, fetched when it isn't there yet; whole or not at all."""
    if not dest.is_file():
        data = fetch()
        if not data:
            raise OSError("the player sent an empty file")
        dest.parent.mkdir(parents=True, exist_ok=True)
        part = dest.with_name(dest.name + ".part")
        part.write_bytes(data)
        part.replace(dest)
    return str(dest)


class Said:
    """Messages for the person running the show, each one once."""

    def __init__(self):
        self.keys: set = set()
        self.lock = threading.Lock()

    def __call__(self, key, text: str):
        with self.lock:
            if key in self.keys:
                return
            self.keys.add(key)
        print(f"  {text}", flush=True)
