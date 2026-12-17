"""Ambience: a show of slow light, for heads that shine when their gobos, prisms and colours are mixed gently.

Switched on by the operator (show/prefs.py); a program of its own, like the cinematic one, in place of the looks.
Nothing in it plays a beat, a hit or a drop. The music only sets the atmosphere:

- **how full it feels** (`amb_full`, 0..1): the loudness and the parts playing, followed over many seconds. Full
  music: more light, more heads at once, a prism or a second gobo on top, a slightly wider drift. Quiet: fewer heads,
  one soft gobo opened wide.
- **moods**: the track in stretches of half a minute or more, changing where the music changes (a phrase line). A mood
  has the colours the director chose for that part and a picture of its own for the heads; one mood melts into the
  next over MOOD_FADE_S.

Within that everything drifts by itself, each at a pace of its own so the picture never repeats:

- **the heads** glide: a slow wander round the mood's picture, left and right mirrored, never faster than SPEED_DPS;
- **take turns**: mirrored pairs in a few groups fade up, shine for half a minute and fade out, the groups in turn, so
  some are always lit. What can't change gently in a lit beam (a gobo wheel, a prism, a colour wheel) changes while
  its head is dark;
- **colours** melt from one of the mood's colours to the next in fixtures that mix (CMY, RGB); a colour wheel holds
  one per turn. The zoom breathes;
- **washes, tubes and wall lights** glow under it, their level and colour in slow waves across the rig.

Strobes, blinders and lasers stay dark. Every cycle fits a whole number of times in the track, so a stand-in groove
(a short loop) goes round without a seam.
"""

from __future__ import annotations

import math
import zlib

import numpy as np

from amadeus.engine.state import State
from amadeus.library import fixtures as fxlib
from amadeus.library import gobos
from amadeus.rig import geometry

NAME = "ambience"
MOTION_FPS = 50  # (motion.py's paths)
GRID_HZ = 10  # the atmosphere is worked out this often

# the atmosphere
FULL_SMOOTH_S = 8.0  # the music is followed this slowly (a drop swells in, it doesn't hit)
QUIET_DB = 24.0  # this far under the track's loud passages counts as empty
MOOD_MIN_S, MOOD_MAX_S = 30.0, 75.0
MOOD_STEP = 0.18  # the music this much fuller or emptier: another mood
MOOD_FADE_S = 12.0

# the heads' light
CYCLE_S = 46.0  # one turn of a group: up, shining, out, a moment dark
FADE_S = 6.0
DARK_S = 1.2  # dark at least this long at the start of a turn: the wheels change
LIT = (0.62, 0.86)  # the share of its turn a group is lit, quiet .. full (two groups: never both dark)
LIT_FEW = (0.74, 0.92)  # … a rig of only two groups: both lit most of the time
LEVEL = (0.6, 1.0)
BREATH = 0.12  # the lit beam breathes this much
BREATH_S = 17.0

# the heads' movement
WANDER_AZ = ((17.0, 37.0, 0.0), (9.0, 61.0, 1.3))  # (degrees, seconds, phase): two slow waves make the wander
WANDER_EL = ((0.3, 29.0, 0.8), (0.18, 47.0, 2.1))  # (… share of the head's range)
PICTURES = (  # per mood: (how far out the outer heads turn, how high in the range, how much the pairs differ)
    (30.0, 0.5, 0.15),
    (-18.0, 0.35, -0.2),  # crossed, lower
    (46.0, 0.6, 0.0),  # wide
    (8.0, 0.7, 0.25),  # nearly parallel, high
    (-30.0, 0.6, 0.1),
    (20.0, 0.25, 0.0),
)
MOTION_SMOOTH_S = 1.2  # the room's limits bend a path; this takes the corners out
SPEED_DPS = 14.0  # no beam ever moves faster
HIDE_FROM_DPS = 18.0  # a head that must hurry all the same (past a keep-out zone) does it dark…
HIDE_FADE_S = 2.5  # …its light melting away before and back after
DOWN_DEG = -50.0  # hung heads aim no steeper
UP_DEG = 55.0  # standing heads no higher

# gobos, prism, zoom
TURN = (0.0, 0.08)  # how fast a gobo or a prism turns (State.fx_speed), quiet .. full: the slow end of the fixture's
ZOOM, ZOOM_WAVE, ZOOM_S = (0.6, 0.4), 0.2, 41.0  # a gobo's zoom quiet .. full, and its breathing
# over the turning gobo, a turn of a group each, of what the head has (fixtures.textures): the second gobo wheel
# (still or scrolling slowly, its gobos sliding through each other), an animation wheel turning in front, a prism
QUIET_LAYERS = ("", "animation", "gobo2", "gobo2_scroll", "animation+gobo2", "prism_spin")
FULL_LAYERS = ("prism_spin", "animation+gobo2", "gobo2_scroll+prism_spin", "animation", "gobo2+prism_spin")
ANIM_TURN = (0.04, 0.18)  # how fast an animation wheel turns (State.layer_speed), quiet .. full
SCROLL = (0.0, 0.05)  # how fast the second wheel scrolls
FULL_FROM = 0.45

# the rest of the rig
WASH = (0.16, 0.5)
WASH_WAVE, WASH_S = 0.4, 31.0
WHITE_SHARE = 0.35  # a light that can't colour stays low: it would wash the colours out
WALL = (0.3, 0.6)
COLOUR_S = 53.0  # once through the mood's colours


def ease(x):
    x = np.clip(x, 0.0, 1.0)
    return x * x * (3 - 2 * x)


def lerp(a: float, b: float, k: float) -> float:
    return a + (b - a) * k


def melt(a, b, k: float) -> tuple[float, float, float]:
    """From one colour to another as light mixes: as bright on the way as at its ends (a plain mix of two saturated
    colours goes dim and grey in the middle)."""
    m = [x + (y - x) * k for x, y in zip(a, b)]
    want, top = lerp(max(a), max(b), k), max(m)
    return tuple(x * want / top for x in m) if top > 1e-6 else (0.0, 0.0, 0.0)


def smooth(x: np.ndarray, sigma: float, loop: bool = False) -> np.ndarray:
    """A gaussian blur along the first axis (`sigma` in samples), the ends held (`loop`: going round)."""
    r = min(int(3 * sigma), max(len(x) - 1, 0))
    if r < 1:
        return x
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma) ** 2)
    k /= k.sum()
    flat = x.reshape(len(x), -1)
    out = [np.convolve(np.pad(c, r, mode="wrap" if loop else "edge"), k, mode="valid") for c in flat.T]
    return np.stack(out, axis=1).reshape(x.shape)


def moods(plan: list, full) -> list[tuple[float, int]]:
    """[(start, the phrase whose colours it takes)]: a new mood on a phrase line where the palette or how full the
    music feels changes, at least MOOD_MIN_S and (as phrases allow) at most MOOD_MAX_S long. `full`: phrase → 0..1."""
    out: list[tuple[float, int]] = []
    for i, d in enumerate(plan):
        if not out:
            out.append((0.0, i))
            continue
        start, k = out[-1]
        changed = d.palette != plan[k].palette or abs(full(i) - full(k)) >= MOOD_STEP
        lasted = d.start - start
        left = plan[-1].end - d.start  # (no scrap of a mood at the end)
        if left >= MOOD_MIN_S and ((lasted >= MOOD_MIN_S and changed) or lasted >= MOOD_MAX_S):
            out.append((float(d.start), i))
    return out


class AmbienceMixin:
    # ---------------------------------------------------------------- set up

    def _init_ambience(self, rig: dict) -> None:
        self.amb_dur = max(float(self.a.duration), 1.0)
        # every phrase alike: a stand-in's groove, which goes round and round. One mood, one fullness, no seam
        alike = {(p.loudness_pct, p.low_pct, p.kick_ratio) for p in self.a.phrases}
        self.amb_loop = len(alike) == 1 and len({d.palette for d in self.plan}) == 1
        self._amb_atmosphere()
        self.amb_moods = moods(self.plan, lambda i: self._amb_full((self.plan[i].start + self.plan[i].end) / 2))
        if self.amb_loop:
            self.amb_moods = self.amb_moods[:1]
        self.amb_starts = np.array([s for s, _ in self.amb_moods])
        self.amb_colours = [self._colours(self.plan[i]) for _, i in self.amb_moods]
        fixtures = {f["id"]: f for f in rig["fixtures"]}
        attrs = {
            f["id"]: {c["attr"] for c in fxlib.channels(fxlib.get(f["fixture"]), f["mode"])} for f in rig["fixtures"]
        }
        # mixing fixtures show the colour as it melts, whatever wheel they also have (engine.py _finish)
        self.amb_mixers = {e["id"] for e in rig["elements"] if attrs[e["fixture"]] & {"cyan", "red"}}
        self.amb_plain = {
            e["id"]
            for e in rig["elements"]
            if e["id"] not in self.amb_mixers and not fxlib.has_wheel(fxlib.get(fixtures[e["fixture"]]["fixture"]))
        }
        self.amb_first = zlib.crc32(str(self.a.path).encode()) % len(PICTURES)  # each track starts in another picture
        self._amb_groups()
        self._amb_washes()
        self._amb_ranges = [self._amb_range(j) for j in range(len(self.heads))]

    def _amb_atmosphere(self) -> None:
        """How full the music feels, 0..1 on a slow grid."""
        a, n = self.a, int(self.amb_dur * GRID_HZ) + 2
        ts = np.arange(n) / GRID_HZ
        db = np.asarray(a.rms_db, float)
        loud = np.interp(ts, np.arange(len(db)) / a.fps, db) if len(db) else np.zeros(n)
        loud = np.clip(1 + (loud - np.percentile(loud, 92)) / QUIET_DB, 0.0, 1.0)
        share = np.full(n, 0.5)
        for p in a.phrases:
            parts = (p.loudness_pct / 100 + min(p.kick_ratio, 1.0) + p.low_pct / 100) / 3
            share[(ts >= p.start) & (ts < p.end)] = parts
        self.amb_full = np.clip(smooth(0.4 * loud + 0.6 * share, FULL_SMOOTH_S * GRID_HZ), 0.0, 1.0)
        if self.amb_loop:
            self.amb_full[:] = np.median(self.amb_full)

    def _amb_full(self, t: float) -> float:
        return float(np.interp(t * GRID_HZ, np.arange(len(self.amb_full)), self.amb_full))

    def _amb_groups(self) -> None:
        """The heads' turns: mirrored pairs (a fixture's cells together) dealt out over two to four groups. A single
        pair takes turns with itself."""
        unit_of: dict[str, int] = {}  # fixture → unit
        fixture = {e["id"]: e["fixture"] for e in self.heads}
        for u, ids in enumerate(self.head_pairs):
            for eid in ids:
                unit_of.setdefault(fixture[eid], u)
        for fid in fixture.values():
            unit_of.setdefault(fid, max(unit_of.values(), default=-1) + 1)
        if len(set(unit_of.values())) == 1:
            unit_of = {fid: k for k, fid in enumerate(unit_of)}
        units = sorted(set(unit_of.values()))
        place = {u: k for k, u in enumerate(units)}
        self.amb_unit = {e["id"]: place[unit_of[e["fixture"]]] for e in self.heads}
        self.amb_units = max(len(units), 1)
        self.amb_turns = min(self.amb_units, 2 if self.amb_units <= 3 else 3 if self.amb_units <= 8 else 4)
        self.amb_cycle = self.amb_dur / max(round(self.amb_dur / CYCLE_S), 1)

    def _amb_washes(self) -> None:
        """Every other light's place in the slow waves, 0..1: by its mirrored pair; along a tube or a wall bar."""
        pairs = max((n for _, n in self.par_pair.values()), default=1)
        self.amb_place = {}
        for e in self.rig["elements"]:
            k = self.par_pair.get(e["id"], (None, 1))[0]
            x = abs(2 * float(e.get("x", 0.5)) - 1)  # (from the middle out: left and right alike)
            self.amb_place[e["id"]] = (k / pairs if k is not None else x) + 0.25 * float(e.get("offset_m", 0.0))

    # ---------------------------------------------------------------- the atmosphere at a moment

    def _amb_period(self, s: float) -> float:
        """A period of about `s` seconds that fits the track a whole number of times."""
        return self.amb_dur / max(round(self.amb_dur / s), 1)

    def _amb_wave(self, t, s: float, phase: float = 0.0):
        """A slow sine, -1..1, with a period of about `s` seconds."""
        return np.sin(2 * math.pi * (t / self._amb_period(s)) + phase)

    def _amb_mood(self, t: float) -> tuple[int, int, float]:
        """(the mood before, the mood now, how far it has melted over: 1 done). A mood starts melting in as its music
        starts."""
        m = max(int(np.searchsorted(self.amb_starts, t, side="right")) - 1, 0)
        if m == 0:
            return 0, 0, 1.0
        return m - 1, m, float(ease((t - self.amb_starts[m]) / MOOD_FADE_S))

    def _amb_colour(self, t: float, phase: float) -> tuple[float, float, float]:
        """The mood's colours, melting into one another round and round; `phase` (0..1): where on the round."""
        x = (t / self._amb_period(COLOUR_S) + phase) % 1.0

        def of(m: int):
            cols = self.amb_colours[m][:3]
            q = x * len(cols)
            k = int(q) % len(cols)
            return melt(cols[k], cols[(k + 1) % len(cols)], float(ease(q - int(q))))

        was, now, k = self._amb_mood(t)
        return of(now) if k >= 1.0 else melt(of(was), of(now), k)

    # ---------------------------------------------------------------- the light

    def _ambience_scene(self, t: float) -> dict[str, State]:
        full, master = self._amb_full(t), self.rig["safety"]["master"]
        out: dict[str, State] = {}
        heads = {e["id"]: j for j, e in enumerate(self.heads)}
        walls = set(self.uplight_ids)
        for e in self.rig["elements"]:
            eid = e["id"]
            if eid in heads:
                s = self._amb_head(t, heads[eid], full)
            elif eid in walls:
                s = self._amb_wash(t, eid, WALL, full)
                pan, up, _, _ = self.up_aim[eid]
                s.pan = s.dmx_pan = pan
                s.tilt = s.dmx_tilt = up
            elif e["kind"] == "par":
                s = self._amb_wash(t, eid, WASH, full)
                s.zoom = self.zoom_wide.get(eid, 0.0)
            else:  # strobes, blinders, lasers
                s = State(fx="off") if e["kind"] == "laser" else State()
            s.dimmer *= master * self._amb_shown(eid, t)
            out[eid] = s
        return out

    def _amb_wash(self, t: float, eid: str, levels: tuple, full: float) -> State:
        place = self.amb_place[eid]
        level = lerp(*levels, full) * (1 + WASH_WAVE * float(self._amb_wave(t, WASH_S, -2 * math.pi * place)))
        if eid in self.amb_plain:
            level *= WHITE_SHARE
        r, g, b = self._amb_colour(t, 0.33 * place)
        return State(dimmer=level, r=r, g=g, b=b, fx_speed=0.0)

    def _amb_turn(self, t: float, unit: int) -> tuple[int, float]:
        """(which of its turns a unit is in, how many seconds into it). The groups are spread evenly over a cycle."""
        q = t / self.amb_cycle + (unit % self.amb_turns) / self.amb_turns
        return int(math.floor(q)), (q - math.floor(q)) * self.amb_cycle

    def _amb_head(self, t: float, j: int, full: float) -> State:
        eid = self.heads[j]["id"]
        unit = self.amb_unit[eid]
        n, s = self._amb_turn(t, unit)
        began = t - s + DARK_S  # this turn's light starts: what it plays is decided on the music there
        then = self._amb_full(min(max(began + FADE_S, 0.0), self.amb_dur))
        lit = max(lerp(*(LIT if self.amb_turns > 2 else LIT_FEW), then) * self.amb_cycle, 2 * FADE_S)
        if self.amb_turns == 1:
            lit = self.amb_cycle - 2 * DARK_S
        end = min(DARK_S + lit, self.amb_cycle - 0.4)
        level = float(ease((s - DARK_S) / FADE_S) * ease((end - s) / FADE_S))
        level *= lerp(*LEVEL, full) * (1 - BREATH * (0.5 + 0.5 * float(self._amb_wave(t, BREATH_S, 1.7 * unit))))

        # colour: melting in a fixture that mixes; a wheel keeps the one its turn began with
        phase = 0.5 * (unit % 2) + 0.21 * (unit // 2)
        mixes = eid in self.amb_mixers
        at = t if mixes else min(max(began + FADE_S, 0.0), self.amb_dur)
        r, g, b = self._amb_colour(at, phase + (0.0 if mixes else 0.37 * n))
        st = State(dimmer=level, r=r, g=g, b=b)

        # the beam: a slowly turning gobo, another each turn until all have been; a prism or a second gobo over it
        _, defn = self.head_fx[j]
        st.fx_speed = lerp(*TURN, then)
        st.fx_reverse = (float(self.heads[j].get("x", 0.5)) > 0.5) != bool(n % 2)  # left and right mirrored
        if gobos.wheel(defn, "gobo") or fxlib.bee_eye(defn):
            order = self._amb_gobo_order(j)
            st.fx = "gobo_rotate"
            st.gobo = order[(self.amb_first + n + unit * 2) % len(order)] - 1
            st.layer = self._amb_layer(j, n, unit, then)
            st.layer_gobo = n * 2 + unit
            if "animation" in st.layer:
                st.layer_speed = lerp(*ANIM_TURN, then)
            elif "gobo2_scroll" in st.layer:
                st.layer_speed = lerp(*SCROLL, then)
            st.zoom = lerp(*ZOOM, full) + ZOOM_WAVE * float(self._amb_wave(t, ZOOM_S, 2.2 * unit))
        else:  # no gobos: a prism now and then, else its beam as it is, a wash wide
            st.fx = "prism_spin" if (n + unit) % 2 else "open"
            st.zoom = self.zoom_wide.get(eid, 0.5) * (0.85 + 0.15 * float(self._amb_wave(t, ZOOM_S, 2.2 * unit)))
        return st

    def _amb_layer(self, j: int, n: int, unit: int, then: float) -> str:
        """What lies over head j's gobo in its turn n: of the layers for how full the music is, those it has."""
        has = self.head_textures[j]
        layers = [x for x in (FULL_LAYERS if then >= FULL_FROM else QUIET_LAYERS) if set(x.split("+")) <= has | {""}]
        return layers[(self.amb_first + n + unit) % len(layers)] if layers else ""

    def _amb_gobo_order(self, j: int) -> list[int]:
        """Every gobo of head j's wheel (no pictures or words), the user's favourites more often."""
        turns = self.__dict__.setdefault("_amb_gobos", {})
        if j not in turns:
            turns[j] = gobos.rotation(self.gobo_all[j], self.gobo_favs[j])
        return turns[j]

    # ---------------------------------------------------------------- the movement

    def _amb_range(self, j: int) -> tuple[float, float]:
        """The elevations head j wanders in: over the crowd and onto the floor from a truss, up and over it from the
        floor, under the ceiling, and on one side of the audience's eyes (a path across them would go dark)."""
        pos, st = self.head_pos[j], self.stage
        mode = self.truss_aim[j] if self.truss_aim else None
        if mode == "down":
            return -82.0, -58.0
        top = geometry.ceiling_top_deg(pos, st)
        top = UP_DEG if top is None else min(top, UP_DEG)
        low = geometry.over_ground(pos, st) < 1.0  # (motion.LOW_HEAD_M)
        lo = 4.0 if low else max(float(geometry.throw_lowest_deg(pos, st, 0.0)) + 2.0, DOWN_DEG)
        hi = max(top - 1.0, lo + 4.0) if low else min(top - 1.0, 12.0)
        if st["eye_safety"]:
            band = -st["audience_min_down_deg"] - 4.0, (10.0 if pos[2] >= 2.5 else st["audience_min_up_deg"]) + 4.0
            if low or (pos[2] < 2.5 and top >= band[1] + 8.0):
                lo, hi = max(lo, band[1]), max(top - 1.0, band[1] + 4.0)
            else:
                hi = min(hi, band[0])
                lo = min(lo, hi - 14.0)
        return (lo, hi) if hi > lo else (hi - 6.0, hi)

    def _amb_hide(self) -> None:
        """Where a head's light melts away (once the paths are known): it hurries past a keep-out zone, or its beam
        crosses the audience's eyes (dark there anyway: engine.py _finish; this makes it a fade)."""
        self.amb_hidden: dict[str, np.ndarray] = {}
        every = max(int(MOTION_FPS / GRID_HZ), 1)
        for j, e in enumerate(self.heads):
            fx, defn = self.head_fx[j]
            pan, tilt = (x[::every] for x in self.traj[e["id"]])
            dirs = np.array([geometry.fk(fx, defn, float(p), float(q)) for p, q in zip(pan, tilt)])
            speed = np.degrees(np.linalg.norm(np.diff(dirs, axis=0), axis=1)) * GRID_HZ
            bad = np.r_[speed > HIDE_FROM_DPS, False] | np.r_[False, speed > HIDE_FROM_DPS]
            if self.stage["eye_safety"]:
                bad |= np.array([geometry.in_eye_band(d, self.head_pos[j][2], self.stage) for d in dirs])
            if not bad.any():
                continue
            at = np.flatnonzero(bad)
            ks = np.arange(len(bad))
            q = np.searchsorted(at, ks)
            near = np.minimum(
                np.abs(at[np.clip(q, 0, len(at) - 1)] - ks), np.abs(at[np.clip(q - 1, 0, len(at) - 1)] - ks)
            )
            self.amb_hidden[e["id"]] = ease((near / GRID_HZ - 0.3) / HIDE_FADE_S)

    def _amb_shown(self, eid: str, t: float) -> float:
        h = self.amb_hidden.get(eid)
        return 1.0 if h is None else float(np.interp(t * GRID_HZ, np.arange(len(h)), h))

    def _ambience_head_dirs(self, ts: np.ndarray, j: int) -> np.ndarray:
        """Head j's path: the moods' pictures melting into one another, a slow wander round them."""
        e, pos = self.heads[j], self.head_pos[j]
        unit = self.amb_unit[e["id"]]
        xs = [p[0] for p in self.head_pos]
        mid = float(self.stage["width_m"]) / 2
        side = float(np.clip((pos[0] - mid) / max(max(abs(x - mid) for x in xs), 0.5), -1, 1))
        sign = -1.0 if side < -0.02 else 1.0
        spread = min(abs(side), 1.0) if abs(side) > 0.02 else 0.0
        lo, hi = self._amb_ranges[j]
        far = unit / max(self.amb_units - 1, 1)  # each pair a little behind the next: the picture ripples

        def picture(m: int):
            out, height, differ = PICTURES[(self.amb_first + m) % len(PICTURES)]
            return out * (0.35 + 0.65 * spread), height + differ * (2 * far - 1)

        az = np.zeros(len(ts))
        el = np.zeros(len(ts))
        for m in range(len(self.amb_moods)):
            a, h = picture(m)
            if m == 0:
                az += a
                el += h
                continue
            was_a, was_h = picture(m - 1)
            k = ease((ts - self.amb_starts[m]) / (1.5 * MOOD_FADE_S))
            az += (a - was_a) * k
            el += (h - was_h) * k
        full = np.interp(ts * GRID_HZ, np.arange(len(self.amb_full)), self.amb_full)
        size = 0.75 + 0.35 * full
        for deg, s, phase in WANDER_AZ:
            az = az + size * deg * self._amb_wave(ts, s, phase + 2.4 * far)
        for share, s, phase in WANDER_EL:
            el = el + size * share * self._amb_wave(ts, s, phase + 2.4 * far)
        # (the soft end of the range: a wander past it slows down, it doesn't stop dead)
        el = lo + (hi - lo) * (0.5 + 0.5 * np.tanh(2.2 * (el - 0.5)))
        out = self._direction_v(sign * az, el)
        if self.zones.heads:
            out = self.zones.filter(pos, out)
        out = self._room_safe_v(out, j)
        dt = float(ts[1] - ts[0]) if len(ts) > 1 else 0.02
        out = smooth(out, MOTION_SMOOTH_S / dt, self.amb_loop)
        out = out / (np.linalg.norm(out, axis=1, keepdims=True) + 1e-9)
        return self._eye_safe_v(self._amb_slow(out, math.radians(SPEED_DPS) * dt), pos[2])

    @staticmethod
    def _amb_slow(out: np.ndarray, step: float) -> np.ndarray:
        """The path, never turning more than `step` radians per frame (a zone's edge can make it jump)."""
        turn = np.linalg.norm(np.diff(out, axis=0), axis=1)
        if not len(turn) or turn.max() <= step:
            return out
        at = out[0].copy()
        slow = out.copy()
        for k in range(1, len(out)):
            d = out[k] - at
            far = float(np.linalg.norm(d))
            at = out[k].copy() if far <= step else at + d * (step / far)
            at /= np.linalg.norm(at) + 1e-9
            slow[k] = at
        return slow
