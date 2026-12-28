"""The visualiser feed: a WebSocket that sends the rig once (`hello`) and then a frame per tick.

Two kinds of client:
- full (the 3D stage, the web visualiser): every fixture's colour, level and beam direction, every tick;
- lite (the Mac app in Perform mode): a small status frame a few times a second (time, phrase, decks), and the
  lights in short ("glow", GLOW_HZ a second: stage left's and stage right's colour and level), which the track
  card's picture glows with.

Full frames are only built while a full client is connected, so a show without a visualiser costs nothing.
Clients may also talk back: each JSON message they send goes to `on_message` (the show arc's knobs).
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path

import numpy as np

from amadeus.audio.model import Analysis
from amadeus.director import Decision
from amadeus.dmx import flashlimit, limiter
from amadeus.engine import party_lasers
from amadeus.engine.engine import program_of
from amadeus.library import fixtures as fxlib
from amadeus.library import strobe
from amadeus.rig import geometry
from amadeus.rig.trusses import screen_pixels
from amadeus.timecode import reading

LITE_HZ = 5  # status frames per second for lite clients
GLOW_HZ = 20  # the lights in short for lite clients: fast enough to follow a kick


def is_lite(ws) -> bool:
    req = getattr(ws, "request", None)
    return bool(req and "lite" in req.path)


def element_info(rig: dict, e: dict, real=None) -> dict:
    """One fixture element as the visualiser draws it."""
    fx = next(f for f in rig["fixtures"] if f["id"] == e["fixture"])
    defn = fxlib.get(fx["fixture"])
    info = {
        "id": e["id"],
        "kind": e["kind"],
        "x": e["x"],
        "label": e["label"],
        "pos": [round(v, 3) for v in geometry.position(rig, e, fx)],
        "mount": fx.get("mount", "stand"),
        "beam_deg": defn["physical"].get("beam_deg", 25),
        # how to draw it: the fixture it belongs to, its housing, how it is turned, where a static one shines
        "fixture": fx["id"],
        # cells tilting on their own; a party effect light (a box with a dome lens, not a par can)
        "body": (
            "curve_bar"
            if fxlib.cell_motors(defn, fx["mode"])
            else "effect"
            if fxlib.effect_light(defn)
            else "tube"  # an LED tube: a stick that glows all round (upright when standing)
            if fxlib.tube(defn)
            else defn["kind"]
        ),
        "rot": fx.get("rot_deg", 0.0),
        "truss": fx.get("truss"),
        "size": [round(v / 1000, 3) for v in defn["physical"].get("size_mm", [])] or None,
    }
    if e.get("part_of"):  # one light of a fixture made of several (a GigBAR's par, derby, mover…)
        info["part_of"] = e["part_of"]
    elif "offset_m" in e:
        info["cells"] = len(fxlib.heads(defn, fx["mode"]))
        info["length"] = round(fxlib.bar_length_m(fx, defn), 3)
    if e.get("upright"):  # a standing tube: its cells stacked from its base (geometry.position)
        info["upright"], info["length"] = True, e["length_m"]
    if e["kind"] == "head":
        info["up"] = [round(float(v), 3) for v in geometry.mount_up(fx)]
        if lenses := fxlib.bee_eye(defn):  # a honeycomb of lenses, a beam each
            info["lenses"] = lenses
    if e["kind"] in ("par", "blinder", "strobe", "smoke"):  # a smoke machine: where its nozzle blows
        info["dir"] = [round(float(v), 3) for v in geometry.static_dir(fx, e["kind"])]
    if real is not None:  # real lens, zoom range and beam strength
        info.update(real.hello_info(e["id"]))
    return info


def energy_curve(a: Analysis, n: int = 400) -> list[float]:
    """Loudness over the whole track, 0..1, for the timeline."""
    x = a.rms_db
    edges = np.linspace(0, len(x), n + 1).astype(int)
    v = np.array([x[edges[i] : max(edges[i + 1], edges[i] + 1)].mean() for i in range(n)])
    lo, hi = np.percentile(v, [5, 99])
    return [round(float(y), 3) for y in np.clip((v - lo) / max(hi - lo, 1e-6), 0, 1)]


def hello(
    a: Analysis,
    plan: list[Decision],
    rig: dict,
    real,
    *,
    title: str,
    director: str,
    countdown: int | None = None,
    read: dict | None = None,
) -> str:
    """The rig and the track: sent once to every client, and again when the track changes. `countdown`: the
    phrase of the drop the LED wall counts into (3-2-1 DROP!), a rare moment (show/arc.py); None: none. `read`: the
    reading a timecode show was written from (timecode/reading.py): its own phrases go along, for the operator."""
    return json.dumps(
        {
            "type": "hello",
            "track": title,
            "duration": a.duration,
            "bpm": round(a.bpm, 1),
            "director": director,
            "fixtures": [element_info(rig, e, real) for e in rig["elements"]],
            "stage": geometry.stage(rig),
            "trusses": rig.get("trusses", []),
            "zones": [z for z in rig.get("zones", []) if z.get("enabled", True)],
            "plan": [asdict(d) for d in plan],
            "written": reading.shown(read) if read else [],  # the phrases Astra cut itself, shown in place of ours
            "max_flash_hz": flashlimit.limit(rig["safety"]) or strobe.DIMMER_MAX_HZ,
            "energy": energy_curve(a),
            "screen": bool(rig.get("screen")),
            "screen_px": list(px) if (px := screen_pixels(rig)) else None,  # the wall's pixels: its shape
            "countdown": countdown,
            # what kind of music, where that came from, and the program it gets (if any: cinematic, lightshow)
            "genre": getattr(a, "genre", ""),
            "genre_source": getattr(a, "genre_source", ""),
            "style": getattr(a, "style", ""),  # the genre whose house style the plan follows
            "program": program_of(a, plan),
            # the pictures on the heads' gobo wheels (base64 PNG, JPEG for glass): frames point into this list
            "gobos": real.gobo_pictures() if real is not None else [],
        }
    )


def guard_notes(engine) -> dict[str, str]:
    """What the laser guard did this frame (laser id → note), for the operator."""
    return {k: v for k, v in getattr(engine, "guard_notes", {}).items() if v}


class Feed:
    """The clients and what they get. `send` once per tick; `set_hello` when the rig or the track changes."""

    def __init__(self, rig: dict, real, period: float):
        self.rig, self.real, self.period = rig, real, period
        self.full: set = set()
        self.lite: set = set()
        self.hello: str | None = None
        self.songs: list | None = None  # the songs that play as a timecode show, as sent last (show/tracks.py)
        self.compared: str | None = None  # the listening experiment's last word (audio/astra.py), None: off
        self.ids = [e["id"] for e in rig["elements"]]
        self.smokes = [e["id"] for e in rig["elements"] if e["kind"] == "smoke"]
        self.dark = {e["id"] for e in rig["elements"] if e["kind"] in ("smoke", "inert")}  # no light of their own
        by_id = {f["id"]: f for f in rig["fixtures"]}
        self.head_fk = {
            e["id"]: (by_id[e["fixture"]], fxlib.get(by_id[e["fixture"]]["fixture"]))
            for e in rig["elements"]
            if e["kind"] == "head"
        }
        self.aims: geometry.Aims | None = None  # (their directions, all at once: made with the first frame)
        # heads with an LED ring round the lens (a ring_color channel): its colour is drawn round the lens
        self.rings = {
            e: (fx["id"], defn)
            for e, (fx, defn) in self.head_fk.items()
            if "ring_color" in defn and any(c["attr"] == "ring_color" for c in fxlib.channels(defn, fx["mode"]))
        }
        # bee eyes: which of their lenses are lit and how fast the front turns
        self.bees = {e: n for e, (_, defn) in self.head_fk.items() if (n := fxlib.bee_eye(defn))}
        # effect lights with a party laser the show plays: where they shine and their lasers' colours (drawn as a
        # laser's beams while the show lights them, engine/party_lasers.py)
        self.party = {}
        for n, e in enumerate(rig["elements"]):
            f = by_id[e["fixture"]]
            defn = fxlib.get(f["fixture"])
            if fxlib.party_laser(defn) and (cols := party_lasers.colours(defn, f["mode"])):
                self.party[e["id"]] = (party_lasers.aim(f, e["kind"]), cols, n)
        self.lite_every = max(1, round(1.0 / (period * LITE_HZ)))
        self.glow_every = max(1, round(1.0 / (period * GLOW_HZ)))
        lit = [e for e in self.ids if e not in self.dark]
        self.halves = (lit[: max(1, len(lit) // 2)], lit[len(lit) // 2 :])  # stage left's elements, stage right's
        self.tick = 0
        self.on_message: Callable[[dict], None] | None = None  # what a client asks for (the operator's controls)

    async def handler(self, ws):
        group = self.lite if is_lite(ws) else self.full
        group.add(ws)
        try:
            if self.hello:
                await ws.send(self.hello)
            if self.compared:
                await ws.send(self.compared)
            if self.songs is not None:
                await ws.send(json.dumps({"type": "timecode_songs", "songs": self.songs}))
            async for raw in ws:  # until it closes
                try:
                    msg = json.loads(raw)
                except ValueError:
                    continue
                if isinstance(msg, dict) and self.on_message:
                    try:
                        self.on_message(msg)
                    except (TypeError, ValueError, KeyError) as e:
                        print(f"  feed: ignored a message ({e})", flush=True)
        except Exception as e:  # noqa: BLE001 (a client that goes away mid-message is not the show's problem)
            if type(e).__name__ not in ("ConnectionClosedError", "ConnectionClosedOK"):
                raise
        finally:
            group.discard(ws)

    @property
    def watched(self) -> bool:
        return bool(self.full or self.lite)

    def set_hello(self, msg: str):
        from websockets.asyncio.server import broadcast

        self.hello = msg
        broadcast(self.full | self.lite, msg)

    def set_compared(self, found: dict | None):
        """The listening experiment beside our analysis (audio/astra.py, `Listener.take`); None: nothing new."""
        if found is None:
            return
        from websockets.asyncio.server import broadcast

        msg = json.dumps({"type": "compared", **found})
        self.compared = None if found["state"] == "off" else msg
        broadcast(self.full | self.lite, msg)

    def set_songs(self, songs: list):
        """The songs that play as a timecode show (timecode/songs.py), sent when they are another list."""
        if songs is self.songs:
            return
        from websockets.asyncio.server import broadcast

        self.songs = songs
        broadcast(self.full | self.lite, json.dumps({"type": "timecode_songs", "songs": songs}))

    def glow(self, states: dict) -> list[list[float]]:
        """The lights in short: per half of the rig [level, r, g, b], the colour the lit elements shine weighted by
        how bright each is (at full colour), the level their mean brightness. The track card's glow (CardGlow)."""
        out = []
        for half in self.halves:
            r = g = b = w = 0.0
            for e in half:
                s = states[e]
                lit = s.lit * max(s.r, s.g, s.b)
                if lit > 0.02:
                    r, g, b, w = r + s.r * lit, g + s.g * lit, b + s.b * lit, w + lit
            m = max(r, g, b) / w if w else 1.0
            colour = [round(c / w / m, 3) for c in (r, g, b)] if w else [0, 0, 0]
            out.append([round(w / max(1, len(half)), 3), *colour])
        return out

    def send(self, status: dict, fixtures: Callable[[], dict], states: dict | None = None):
        """`status`: t, phrase, bp and whatever else both kinds of client get (decks, link, guard; `limit` is added
        while the brightness limiter is on).
        `fixtures()`: the full frame's extra fields, only called when a full client is connected.
        `states`: the elements' states, for the lite clients' glow."""
        from websockets.asyncio.server import broadcast

        self.tick += 1
        if limiter.level() < 1.0:  # the brightness limiter is on: every client shows it
            status = {**status, "limit": round(limiter.level(), 3)}
        if not self.hello:  # no track yet: only the status (the show arc can be set up before the music)
            if "arc" in status and self.tick % self.lite_every == 0:
                broadcast(self.full | self.lite, json.dumps({"type": "frame", "lite": True, **status}))
            return
        if self.lite and self.tick % self.lite_every == 0:
            broadcast(self.lite, json.dumps({"type": "frame", "lite": True, **status}))
        if self.lite and states is not None and self.tick % self.glow_every == 0:
            broadcast(self.lite, json.dumps({"type": "glow", "fx": self.glow(states)}))
        if self.full:
            broadcast(self.full, json.dumps({"type": "frame", **status, **fixtures()}))

    def fixture_fields(self, states: dict, lasers: dict | None = None) -> dict:
        """Every element's colour and level as the fixtures really show it, each head's beam effect (what it
        really plays), gobo, zoom and direction (computed back from its DMX pan/tilt), the colour of its LED ring, a
        bee eye's lit lenses and turning front, and the beams each laser draws."""
        shown = self.real.step(states, self.period)
        beams = self.real.beams(states, self.period)
        fx = []
        for e in self.ids:
            s = states[e]
            dim, r, g, b, w = shown.get(e, (s.lit, s.r, s.g, s.b, s.white))
            if e in self.dark:
                dim = w = 0.0
            fx += (dim, r, g, b, w, s.pan, s.tilt)
        if self.aims is None:
            self.aims = geometry.Aims(list(self.head_fk.values()))
        aims = np.round(self.aims([states[e].pan for e in self.head_fk], [states[e].tilt for e in self.head_fk]), 3)
        dirs = dict(zip(self.head_fk, aims.tolist(), strict=True))
        out = {
            "fx": np.round(np.array(fx, dtype=float).reshape(-1, 7), 3).tolist(),  # (at once: 7 numbers per light)
            "beam": [beams[e][0] if e in beams else None for e in self.ids],
            "dirs": [dirs.get(e) for e in self.ids],
        }
        # the lights strobe: how much of the rig does, and its flash on the beat grid now (0 dark .. 1 lit). The LED
        # wall flashes with it: whatever holds a strobe back (the flash limit, a strobe-free set, the arc) holds this
        gates = [
            states[e].gate
            for e in self.ids
            if e not in self.dark and states[e].strobe_hz > 0 and states[e].dimmer > 0.05
        ]
        if gates:
            lights = max(1, len(self.ids) - len(self.dark))
            out["strobe"] = [round(len(gates) / lights, 2), round(sum(gates) / len(gates), 2)]
        # a gobo in a beam: [picture, next, wheel turn, rotation, shake, prism, the second wheel's picture, its
        # scroll, animation wheel 0/1, its turn] (realism.beams)
        if any(b[1] for b in beams.values()):
            out["gobo"] = [beams[e][1] if e in beams else None for e in self.ids]
        if any(b[2] is not None for b in beams.values()):  # zoom 0 (tightest) .. 1 (widest), lights that have one
            out["zoom"] = [round(beams[e][2], 3) if e in beams and beams[e][2] is not None else None for e in self.ids]
        party = {
            e: party_lasers.beams(d, cols, self.tick * self.period, seed)
            for e, (d, cols, seed) in self.party.items()
            if e in states and states[e].laser >= 0.5
        }
        if lasers or party:  # a laser's beams; an effect light's party laser drawn the same way
            out["lz"] = [party.get(e) or (lasers or {}).get(e) for e in self.ids]
        if self.rings:  # each head's LED ring: its colour [r, g, b] (None: off, or no ring)
            slots = {e: fxlib.ring_slot(defn, fid, states[e]) for e, (fid, defn) in self.rings.items()}
            out["ring"] = [[round(v, 3) for v in slots[e]["rgb"]] if slots.get(e) else None for e in self.ids]
        if self.bees:  # each bee eye: [turns per second, then each lens 0 dark / 1 lit] (None: not a bee eye)
            looks = {e: fxlib.bee_look(n, states[e]) for e, n in self.bees.items() if e in states}
            out["bee"] = [[round(looks[e][1], 3), *(round(v, 2) for v in looks[e][0])] if e in looks else None
                          for e in self.ids]  # fmt: skip
        if self.smokes:  # each smoke machine's output now, 0..1
            out["fog"] = {e: round(states[e].dimmer, 2) for e in self.smokes}
        return out


COPY_ID = re.compile(r" \[(?:streamed-[0-9a-f]{12}|spotify-[0-9A-Za-z]{22}|[a-z]+-[0-9]{5,})\](?=(?:\.\w+)?$)")


def shown(name: str) -> str:
    """A track's file name as people read it: a streamed track's copy without the id at its end."""
    return COPY_ID.sub("", name)


def track_title(file: str | Path, deck: int | None = None) -> str:
    name = shown(Path(file).name)
    return f"Deck {deck}: {name}" if deck is not None else name
