"""Add a picture to a genre's artwork: the backdrop of the track card while a track of that genre plays.

    python tools/artwork.py amapiano ~/Downloads/party.webp     → artwork/genres/amapiano/02.jpg (the next number)

Any picture Pillow (pip install pillow) or, on a Mac, sips reads (JPEG, PNG, WebP, HEIC): saved as a JPEG at most
WIDTH wide, so the app stays small. A genre holds as many pictures as you like; the apps give each track one of
them (the same one every time it plays). The genre names are amadeus/audio/genre.py's GENRES.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from amadeus.audio.genre import GENRES  # noqa: E402

ART = ROOT / "artwork" / "genres"
WIDTH = 960  # the card is 330 points wide: twice that, and some room for a larger window
QUALITY = 82


def next_path(genre: str) -> Path:
    folder = ART / genre
    taken = [int(p.stem) for p in folder.glob("*.jpg") if p.stem.isdigit()]
    return folder / f"{max(taken, default=0) + 1:02d}.jpg"


def save(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        from PIL import Image
    except ImportError:
        if not shutil.which("sips"):
            sys.exit("needs Pillow: pip install pillow")
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "art.jpg"
            subprocess.run(["sips", "-s", "format", "jpeg", "-s", "formatOptions", str(QUALITY), "--resampleWidth",
                            str(WIDTH), str(src), "--out", str(out)], check=True, capture_output=True)  # fmt: skip
            shutil.copyfile(out, dst)
        return
    img = Image.open(src).convert("RGB")
    if img.width > WIDTH:
        img = img.resize((WIDTH, round(img.height * WIDTH / img.width)), Image.LANCZOS)
    img.save(dst, "JPEG", quality=QUALITY, optimize=True, progressive=True)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("genre", choices=sorted(GENRES))
    ap.add_argument("pictures", nargs="+", type=Path)
    args = ap.parse_args()
    for src in args.pictures:
        dst = next_path(args.genre)
        save(src, dst)
        print(f"{src.name} → {dst.relative_to(ROOT)} ({dst.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
