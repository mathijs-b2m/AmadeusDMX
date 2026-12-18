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
