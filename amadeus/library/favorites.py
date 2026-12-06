"""Favourites: the colours and gobos of a model the user likes best, for the apps' Favourites panel (Set ›
selected fixture › Favourites…). What they are and how the show prefers them: fixtures.favorites."""

from __future__ import annotations

from amadeus.library import fixtures as fxlib
from amadeus.library import gobos


def describe(key: str) -> dict:
    """{"key", "model", "colors": [{"index", "name", "rgb", "favorite"}], "gobos": [{"number", "name", "picture"
    (base64 PNG/JPEG), "style", "favorite"}]}: a model's colour-wheel slots (the open slot left out: white is not a
    colour to prefer) and the gobos its "gobo" effect plays, each marked."""
    defn = fxlib.get(key)
    fav_c, fav_g = set(fxlib.favorites(defn, "color")), set(fxlib.favorites(defn, "gobo"))
    slots = defn.get("color_wheel", {}).get("slots", [])
    colors = [
        {"index": k, "name": s.get("name") or f"Colour {k}", "rgb": list(s["rgb"]), "favorite": k in fav_c}
        for k, s in enumerate(slots)
        if k and len(slots) > 1
    ]
    out = []
    if fxlib.bee_eye(defn):
        for i, (style, name, _) in enumerate(fxlib.BEE_PATTERNS):
            out.append({"number": i + 1, "name": name, "picture": "", "style": style, "favorite": i + 1 in fav_g})
    else:
        names = defn.get("gobo_names") or []
        for i, pic in enumerate(gobos.wheel(defn, "gobo")):
            name = names[i] if i < len(names) and names[i] else f"Gobo {i + 1}"
            out.append(
                {
                    "number": i + 1,
                    "name": name,
                    "picture": gobos.picture(pic),
                    "style": gobos.style(pic),
                    "favorite": i + 1 in fav_g,
                }
            )
    return {"key": key, "model": f"{defn.get('manufacturer', '')} {defn.get('model', '')}".strip(),
            "colors": colors, "gobos": out}  # fmt: skip
