"""The genres' pictures behind the track card (artwork/genres, added with tools/artwork.py): every folder is a genre
the engine calls, every picture a small JPEG the apps read alike."""

import struct
from pathlib import Path

from amadeus.audio.genre import GENRES

ART = Path(__file__).resolve().parents[1] / "artwork" / "genres"


def _jpeg_size(path: Path) -> tuple[int, int]:
    data = path.read_bytes()
    assert data[:2] == b"\xff\xd8", f"{path.name}: not a JPEG"
    i = 2
    while i < len(data):
        marker, length = data[i + 1], struct.unpack(">H", data[i + 2 : i + 4])[0]
        if marker in (0xC0, 0xC1, 0xC2):
            h, w = struct.unpack(">HH", data[i + 5 : i + 9])
            return w, h
        i += 2 + length
    raise AssertionError(f"{path.name}: no size")


def test_every_folder_is_a_genre():
    folders = [p.name for p in ART.iterdir() if p.is_dir()]
    assert "amapiano" in folders
    assert set(folders) <= set(GENRES)


def test_every_picture_is_a_small_jpeg():
    for p in ART.rglob("*"):
        if p.is_file():
            assert p.suffix == ".jpg" and p.stem.isdigit(), f"{p}: name it NN.jpg (tools/artwork.py does)"
            w, h = _jpeg_size(p)
            assert w <= 960 and p.stat().st_size < 400_000, p


def test_perform_only_gets_the_lights_in_short():
    """The track card's picture glows with the lights; in Perform Only the app gets no fixture frames, so the feed
    sends stage left's and stage right's colour and level instead (Feed.glow)."""
    from amadeus.engine.realism import Realism
    from amadeus.engine.state import State
    from amadeus.rig.loader import load_rig
    from amadeus.show import feed as feedlib

    rig = load_rig(Path(__file__).parent / "sets" / "small.json")
    feed = feedlib.Feed(rig, Realism(rig), 0.025)
    left, right = feed.halves
    states = {e: State(dimmer=1.0, r=1.0, g=0.0, b=0.0) for e in left}
    states |= {e: State(dimmer=0.5, r=0.0, g=0.0, b=0.5) for e in right}
    states |= {e: State() for e in feed.ids if e not in states}
    (ld, *lc), (rd, *rc) = feed.glow(states)
    assert lc == [1, 0, 0] and rc == [0, 0, 1]  # (at full colour: the level says how bright)
    assert ld > rd > 0
    dark = feed.glow({e: State() for e in feed.ids})
    assert dark == [[0, 0, 0, 0], [0, 0, 0, 0]]
    assert feed.glow_every == 2  # 20 a second at 40 frames a second
