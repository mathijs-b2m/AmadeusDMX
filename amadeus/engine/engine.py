"""Scene engine: turns (time, decisions, analysis) into fixture states and DMX.

The engine is stateless with respect to time: `render(t)` only reads
precomputed arrays, so seeking and real-time playback behave identically
(but for the colour wheels, whose plan is made a few seconds ahead: `wheels`).
All white flashes and strobe hits go through one precomputed, rate-limited
flash timeline (see dmx/flashlimit.py).

The work is split by concern: `timing` (beats, bars, phrases), `looks` (colours,
levels, hits), `motion` (where heads point and how their motors get there) and
`lasers` (shapes and the laser guard). `Engine` ties them together.
"""

from __future__ import annotations

import dataclasses

import numpy as np

from amadeus.audio import afro, cumbia, drums, hardstyle, kickruns
from amadeus.audio.dembow import boom, breathers, tac
from amadeus.audio.model import DROP_THRESHOLD, Analysis
from amadeus.director import Decision
from amadeus.director.style import style_for
from amadeus.engine import zones
from amadeus.engine.ambience import NAME as AMBIENCE
from amadeus.engine.ambience import AmbienceMixin
from amadeus.engine.barrow import BarRowMixin
from amadeus.engine.blinders import BlindersMixin
from amadeus.engine.cinematic import CinematicMixin
from amadeus.engine.djspot import DjSpots, without
from amadeus.engine.fog import FogMixin
from amadeus.engine.growl import GrowlMixin
from amadeus.engine.interleave import InterleaveMixin
from amadeus.engine.lasers import LasersMixin
from amadeus.engine.lead import LeadMixin
from amadeus.engine.looks import DROP_DARK_FROM, XFADE, LooksMixin
from amadeus.engine.motion import DMX_LEAD_S, MOTION_FPS, MotionMixin, camera_heads
from amadeus.engine.party_lasers import PartyLasersMixin
from amadeus.engine.rings import RingsMixin
from amadeus.engine.rolls import RollsMixin
from amadeus.engine.sequence import SequenceMixin
from amadeus.engine.state import State
from amadeus.engine.strobing import StrobingMixin
from amadeus.engine.timecode import TimecodeMixin
from amadeus.engine.timing import TimingMixin, _ease, note_env, pick_stabs
from amadeus.engine.tubes import TubesMixin
from amadeus.engine.uplights import UplightsMixin
from amadeus.engine.wheels import WheelsMixin
from amadeus.engine.zoom import ZoomMixin
from amadeus.library import fixtures as fxlib
from amadeus.library import gobos, strobe
from amadeus.rig import geometry
from amadeus.rig.group_settings import CapsMixin

PICKUP_LEAD = 0.65  # a section that leads in early: how far its look has come in by the downbeat (which lands it)


def program_of(analysis: Analysis, plan: list[Decision]) -> str:
    """The program a track plays, if one of its own: "timecode" for a show written for the song ahead of time,
    "lightshow" for a plan the lightshow director made (both switched on by hand), "cinematic" for a film score;
    "ambience" for the operator's slow light (show/prefs.py); "" for the show of looks."""
    if plan and plan[0].ambience:
        return AMBIENCE
    if getattr(analysis, "hits", None) is None:
        return ""
    if plan and plan[0].source.startswith("timecode"):
        return "timecode"
    if plan and plan[0].source.startswith("lightshow"):
        return "lightshow"
    return "cinematic" if getattr(analysis, "genre", "") == "cinematic" else ""


class Engine(
    TimingMixin,
    LooksMixin,
    StrobingMixin,
    GrowlMixin,
    BlindersMixin,
    MotionMixin,
    RingsMixin,
    InterleaveMixin,
    LasersMixin,
    PartyLasersMixin,
    TimecodeMixin,
    CinematicMixin,
    FogMixin,
    RollsMixin,
    ZoomMixin,
    WheelsMixin,
    UplightsMixin,
    TubesMixin,
    BarRowMixin,
    LeadMixin,
    SequenceMixin,
    AmbienceMixin,
    CapsMixin,
):
    def __init__(
        self,
        analysis: Analysis,
        plan: list[Decision],
        rig: dict,
        real_output: bool = False,
        fog_carry: bool = False,
        level: int | None = None,
    ):
        """`real_output`: the DMX goes to real lights, so the laser guard insists on laser zones. `fog_carry`: a
        track in a live set: the room is already hazy from the one before (engine/fog.py). `level`: the operator's
        intensity level, for the programs that write their own show (the timecode show)."""
        # the DJ spots light the DJ, whatever plays: in no look, lit last (engine/djspot.py)
        self.full_rig = rig
        self.dj_spots = DjSpots(rig)
        rig = without(rig)
        self.a = analysis
        self.op_level = level  # the operator's intensity level (show/arc.py, 1..5; None: as designed)
        self.real_output = real_output
        self.fog_carry = fog_carry
        self.colour_variety: float | None = None  # the show arc's knob, set live (looks.py); None: as designed
        self.drop_strength: float | None = None  # … how big drops land (looks.py, _drop_moment); None: full
        self.plan = plan
        self.rig = rig
        self.starts = [d.start for d in plan]
        # (a par on the floor by a wall is a wall uplighter too: engine/uplights.py plays it)
        self.pars = sorted(
            [e for e in rig["elements"] if e["kind"] == "par" and not e.get("uplight")], key=lambda e: e["x"]
        )
        # (a tilting bar on the floor by a wall is no head: it lights up the wall, engine/uplights.py)
        self.heads = sorted(
            [e for e in rig["elements"] if e["kind"] == "head" and not e.get("uplight")], key=lambda e: e["x"]
        )
        defs = {f["id"]: fxlib.get(f["fixture"]) for f in rig["fixtures"]}
        self.wheels = {e["id"]: defs[e["fixture"]] for e in rig["elements"] if fxlib.has_wheel(defs[e["fixture"]])}
        # a stand-in (`plays_as`) shows the colour the model it replaces would: that wheel's slot, then its own nearest
        stand_ins = {f["id"]: fxlib.get(fxlib.family(f)) for f in rig["fixtures"] if fxlib.family(f) != f["fixture"]}
        self.wheel_as = {
            e["id"]: stand_ins[e["fixture"]]
            for e in rig["elements"]
            if e["fixture"] in stand_ins and fxlib.has_wheel(stand_ins[e["fixture"]])
        }
        self.order = {f["id"]: i for i, f in enumerate(self.pars)}
        self.beats = analysis.beats
        self.downbeat_times = analysis.beats[analysis.downbeats] if len(analysis.downbeats) else analysis.beats[::4]
        self.downbeat_s = np.ones(len(self.downbeat_times), dtype=np.float32)
        # subdivisions of the beat grid: exact 1/8 and 1/16 notes (accent slightly on the beat itself)
        b = analysis.beats
        if len(b) > 1:
            steps = np.diff(b)
            self.eighth_t = np.sort(np.concatenate([b, b[:-1] + steps / 2]))
            self.sixteenth_t = np.sort(np.concatenate([b, *(b[:-1] + steps * q / 4 for q in (1, 2, 3))]))
        else:
            self.eighth_t = self.sixteenth_t = b
        on_beat = lambda ts: np.where(np.isin(ts, b), 1.0, 0.75).astype(np.float32)  # noqa: E731
        self.eighth_s, self.sixteenth_s = on_beat(self.eighth_t), on_beat(self.sixteenth_t)
        # synth riff: melodic onsets snapped onto the 1/16 grid; off-grid notes (vocals, loose notes) dropped
        lt, ls = analysis.onsets.get("lead", (np.zeros(0), np.zeros(0)))
        if len(lt) and len(self.sixteenth_t):
            k = np.clip(np.searchsorted(self.sixteenth_t, lt), 1, len(self.sixteenth_t) - 1)
            near = np.where(np.abs(self.sixteenth_t[k - 1] - lt) < np.abs(self.sixteenth_t[k] - lt), k - 1, k)
            ok = np.abs(self.sixteenth_t[near] - lt) < 0.02  # only notes that really sit on the grid
            snapped, idx = np.unique(self.sixteenth_t[near[ok]], return_index=True)
            self.synth_t, self.synth_s = snapped, np.asarray(ls)[ok][idx].astype(np.float32)
        else:
            self.synth_t, self.synth_s = np.zeros(0), np.zeros(0, np.float32)
        self.kick_t, self.kick_s = analysis.onsets["kick"]
        style = style_for(getattr(analysis, "style", ""))
        self.short_hits = bool(style and style.short_hits)  # a hard style: hits are short shots
        self.on_grid = bool(style and style.on_grid)  # simple four-on-the-floor music: every light on the beat
        if style and style.kick_grid:  # a kick the onsets lose (hardstyle's distorted tail): the grid plays it
            self.kick_t, self.kick_s = hardstyle.grid_kicks(analysis, plan, style.kick_grid)
        self.snare_t, self.snare_s = analysis.onsets["snare"]
        # boom-tac (the dembow trigger): the snare on its pattern, the kick with its 1/8 runs, and the breathers
        self.tac_t, self.tac_s = tac(analysis)
        self.boom_t, self.boom_s = boom(analysis)
        self.breathers = breathers(analysis)
        # the kick's runs out of the dembow ("boom boom boom boom"): a waterfall over the rig (looks.py)
        dembow = any(d.trigger == "dembow" for d in plan)
        self.kick_runs = kickruns.kick_runs(analysis) if dembow else kickruns.KickRuns()
        # cumbia's swing (the cumbia trigger): the bass on the beat, and the güiro and the llamador on its "and"
        if any(d.trigger == "cumbia" for d in plan):
            bt, bs, ct, cs = cumbia.voices(analysis)
            self.dance_boom, self.dance_cha = (bt, bs), (ct, cs)
        else:
            self.dance_boom = self.dance_cha = (np.zeros(0), np.zeros(0, np.float32))
        # Afrobeats' groove (afro: the kick and the percussion's part) and amapiano's log drum (log: its notes and
        # the claps' part), each two voices (amadeus/audio/afro.py)
        used = {d.trigger for d in plan}
        self.afro_voices = {
            name: voices(analysis)
            for name, voices in (("afro", afro.afro_voices), ("log", afro.log_voices))
            if name in used
        }
        # the drum kit (the drums trigger, rock): kick and snare from the separated drums when there are some
        self.kit = drums.kit(analysis) if any(d.trigger == "drums" for d in plan) else drums.Kit.empty()
        # dubstep (the dubstep trigger): the growl for the main group, the half-time kick and snare for the others
        self._init_growl(analysis, plan)
        self.hat_t, self.hat_s = analysis.onsets["hat"]
        self.acc_t, self.acc_s = analysis.onsets["accent"]
        self.lead_t, self.lead_s = analysis.onsets.get("lead", (np.zeros(0), np.zeros(0)))
        n = len(analysis.rms_db)
        self.lead_pitch = analysis.lead_pitch if analysis.lead_pitch is not None else np.full(n, 0.5, np.float32)
        self.lead_pc = analysis.lead_pc if analysis.lead_pc is not None else np.full(n, -1, np.int8)
        self.stut_gate = analysis.stutter_gate if analysis.stutter_gate is not None else np.zeros(n, np.float32)
        self.stut_str = analysis.stutter_strength if analysis.stutter_strength is not None else np.zeros(n, np.float32)
        self.lead_env = self._local_envelope(
            np.maximum(analysis.bands_db["mid"], analysis.bands_db["high"]), analysis.fps
        )
        # Light doesn't follow the volume syllable by syllable: an operator rides the fader per bar, in
        # straight lines. breath: the loudness per bar, ramped linearly from bar to bar.
        self.breath = self._bar_ramp(
            np.maximum(analysis.bands_db["mid"], analysis.bands_db["high"]), deadband=0.08, relative_bars=8
        )
        self.kick_breaks = self._kick_breaks()  # where the kick drops out: hold, build, hit on its return
        self.low = np.maximum(analysis.band_norm("sub"), analysis.band_norm("bass"))
        self.level = analysis.band_norm("mid") * 0.5 + self.low * 0.5
        self.flash_t, self.flash_s = self._flash_timeline(strobe.flash_hz(rig["safety"]) or 1.0)
        if rig["safety"].get("strobe_free"):  # no flashes on the big hits either
            self.flash_t, self.flash_s = np.zeros(0), np.zeros(0)
        self.stage = geometry.stage(rig)
        fixtures = {f["id"]: f for f in rig["fixtures"]}
        self.head_pos = [np.array(geometry.position(rig, e, fixtures[e["fixture"]])) for e in self.heads]
        rows = [geometry.position(rig, e, fixtures[e["fixture"]])[1] for e in rig["elements"]]
        self.dj_head = geometry.dj_head(rig, rows, len(self.heads))
        self._init_sections(rig)
        self.camera, self.camera_heads = camera_heads(self.stage, len(self.heads), self.camera_parts)
        self.zones = zones.Zones(rig)  # where beams may (not) go: drawn in the rig editor
        self.head_fx = [(fixtures[e["fixture"]], fxlib.get(fixtures[e["fixture"]]["fixture"])) for e in self.heads]
        self._init_high_risk(rig, fixtures)
        self._init_truss_aims(rig, fixtures)
        self._init_rings(rig, fixtures)
        self._init_groups(rig)
        self._init_barrows(rig, fixtures)  # rows of tilting bars: one line of light, tilt figures (barrow.py)
        self._init_lasers(rig, fixtures)
        self._init_fog(rig, fixtures)
        self._init_zoom(rig, fixtures)  # (before the cinematic program: it plays the washes' zoom too)
        self._init_wheels(rig)
        # synth/melody notes for the lasers to play: from the separated synth instrument when available
        if analysis.synth_notes is not None and len(analysis.synth_notes[0]):
            self.syn_t, self.syn_s, self.syn_p = (np.asarray(x, float) for x in analysis.synth_notes)
        else:  # fallback: the band-based melody onsets, pitch from the lead contour
            lt, ls = analysis.onsets.get("lead", (np.zeros(0), np.zeros(0)))
            self.syn_t, self.syn_s = np.asarray(lt, float), np.asarray(ls, float)
            lp = analysis.lead_pitch if analysis.lead_pitch is not None else np.zeros(1)
            self.syn_p = np.array([float(lp[min(int(x * analysis.fps), len(lp) - 1)]) for x in lt])
        self.stab_t, self.stab_s = pick_stabs(self.syn_t, self.syn_s)  # the synth's key hits, for accent lights
        self.accent_family: list[str] = [""] * len(plan)  # per phrase: the instrument the accent lights follow
        self._stabs_per_instrument(analysis)
        if self.on_grid:  # disco, pop: every light keeps to the beat, the accent lights hit the snare
            self._init_on_grid(analysis)
        self.gobo_groups = [gobos.groups(defn) for _, defn in self.head_fx]  # hand-made, else from the pictures
        self.gobo_needles = [gobos.needles(defn) for _, defn in self.head_fx]  # the ones that look like lasers
        self.gobo_all = [gobos.usable(defn) for _, defn in self.head_fx]  # a style the fixture hasn't: any of these
        # what each head can lay over its gobo: a second wheel (still, scrolling), an animation wheel, a prism
        self.head_textures = [fxlib.textures(defn, fxlib.channels(defn, f["mode"])) for f, defn in self.head_fx]
        n_gobos = [fxlib.gobo_count(defn) for _, defn in self.head_fx]
        self.gobo_favs = [  # the user's favourite gobos of each head's model (fxlib.favorites): preferred
            [g for g in fxlib.favorites(defn, "gobo") if 1 <= g <= n] for (_, defn), n in zip(self.head_fx, n_gobos)
        ]
        self._gobo_turns: dict[tuple[int, str], list[int]] = {}
        self.drop_idx = {i for i, d in enumerate(plan) if getattr(d, "drop_score", 0) >= DROP_THRESHOLD}
        on = analysis.onsets
        self.fill_t = np.sort(np.concatenate([on["snare"][0], on["accent"][0]])) if on else np.zeros(0)  # fill hits
        self.drops = [plan[i].start for i in sorted(self.drop_idx)]
        self._init_rolls(rig)  # the snare roll into a drop, and the pause before it
        self._init_strobing(rig, fixtures)  # the build's strobe ladder, the gentle strobe
        self.goals: dict[str, tuple[np.ndarray, np.ndarray]] = {}
        self._reach_uv = (1.0, 1.0)
        self.move_beats: dict[int, tuple[int, int]] = {}
        self.move_travel: dict[int, tuple[float, float]] = {}
        self.reach_uv = [self._reach(j) for j in range(len(self.heads))]
        self._move_beats = (1, 1)
        self._move_travel = (0.9, 0.9)
        # a program of its own: for the genre (cinematic: every hit played by its own fixtures), or switched on by
        # hand (lightshow: the cinematic program as a show piece, building up layer by layer)
        self._init_blinders(rig)
        self._init_party_lasers(rig)
        self._init_uplights(rig, fixtures)
        self._init_tubes(rig, fixtures)
        self._init_lead(rig)  # the rig's main character: the plan told around its heads (lead.py)
        self._init_sequence(rig)  # lines of neighbours for the phrases' sequences (sequence.py)
        self._init_caps(rig)  # each group's ceiling, set by eye (rig/group_settings.py)
        self.program = program_of(analysis, plan)
        if self.program == AMBIENCE:
            self._init_ambience(rig)
        elif self.program:
            self._init_cinematic(rig)
        self.traj = self._cached_trajectories()
        self._share_motors()
        if self.program == AMBIENCE:
            self._amb_hide()
        self.traj_n = len(next(iter(self.traj.values()))[0]) if self.traj else 2

    def _init_groups(self, rig: dict):
        """Each head's place: its group (overhead, back, front, tower ...), index and count in the group."""
        from amadeus.rig.groups import head_groups

        self.groups = head_groups(rig)
        self.multi = len(self.groups) > 1
        self._z_median = float(np.median([p[2] for p in self.head_pos])) if self.head_pos else 0.0
        idx = {e["id"]: j for j, e in enumerate(self.heads)}
        n = len(self.heads)
        self.hgroup = [
            {"g": 0, "k": j, "m": n, "cls": "all", "name": "all", "kind": "row", "gside": 0.0} for j in range(n)
        ]
        self.group_centre, self.group_width = [], []
        for gi, g in enumerate(self.groups):
            P = np.array([self.head_pos[idx[h]] for h in g["ids"] if h in idx]) if g["ids"] else np.zeros((1, 3))
            self.group_centre.append(P.mean(0))
            self.group_width.append(float(np.ptp(P[:, 0])) if len(P) > 1 else 0.0)
            for k, hid in enumerate(g["ids"]):
                if hid in idx:
                    self.hgroup[idx[hid]] = {
                        "g": gi,
                        "k": k,
                        "m": len(g["ids"]),
                        "cls": g["cls"],
                        "name": g["name"],
                        "kind": g["kind"],
                        "gside": g["side"],
                    }

    # ------------------------------------------------------------ public

    def render(self, t: float) -> tuple[int, dict[str, State]]:
        i, states = self._look(t)
        self._wheels_play(t, states)
        return i, states

    def _xfade_held(self, i: int, d: Decision) -> dict[str, tuple[float, float]]:
        """The light of phrase i's look before it as phrase i starts (dimmer, white), per fixture: where the old look
        is held while it fades out."""
        if getattr(self, "_held_for", None) != i:
            before = self._scene(self.plan[i - 1], max(d.start - 1e-3, 0.0))
            self._held = {fid: (s.dimmer, s.white) for fid, s in before.items()}
            self._held_for = i
        return self._held

    def _look(self, t: float, peek: bool = False) -> tuple[int, dict[str, State]]:
        """The look at time t, as the show wants it. `peek`: only to see what's coming (wheels.py), not played."""
        i, d = self.decision_at(t)
        if self.program == AMBIENCE:
            states = self._ambience_scene(t)
            self._caps(states)
            return i, self._finish(states, t, peek)
        if self.program:
            states = self._cinematic_scene(t)
            self._blinders(t, states)
            self._uplight_states(d, t, states)
            for eid in (*self.blinder_ids, *self.uplight_ids):
                states[eid].dimmer *= self.rig["safety"]["master"]
            self._party_lasers(i, d, states)
            self._caps(states)
            return i, self._finish(states, t, peek)
        states = self._scene(d, t)
        big = self.drop_strength is None or self.drop_strength >= DROP_DARK_FROM  # (small drops: no moving in black)
        ahead = self._drop_ahead(i, t) if big else None
        if ahead is not None:  # heads take the drop's colour/gobo/prism while dark, so the wheels are ready
            drop_look = self._scene(self.plan[ahead], t)
            for e in self.heads:
                s = drop_look[e["id"]]
                s.dimmer, s.white = 0.0, 0.0
                states[e["id"]] = s
        states = self._pickup(i, t, states)
        runs = i > 0 and "run" in {x for p in (self.plan[i - 1], d) for x in (p.par_accent, p.head_light)}
        # drops: a hard cut; and a run's shots (two runs blended play two rhythms on a light: flicker)
        if i > 0 and t - d.start < XFADE and i not in self.drop_idx and not self._led_in(i) and not runs:
            prev = self._scene(self.plan[i - 1], t)
            # the light as notes: the new look hits on time, the old one only lets go, held where it was as the phrase
            # changed and fading out under it (colours and aims still blend). Played on under a blend, the old look's
            # next hit came up as a ghost blip and a light switching on and off (flick, random) dipped out and back
            # in, and the new look's first hit, faded in, peaked late, just before its second: flicker at the change
            held = self._xfade_held(i, d)
            k = _ease((t - d.start) / XFADE)
            lines = self._row_lines_cut(self.plan[i - 1], d)  # (as a run: two lines blended are two rhythms)
            mixed = {  # (a strobe cuts: blended, its last flashes would land just before the new look's first hit)
                fid: s if s.strobe_hz > 0 or prev[fid].strobe_hz > 0 or fid in lines else prev[fid].blend(s, k)
                for fid, s in states.items()
            }
            for fid, m in mixed.items():
                if m is not states[fid]:
                    was_dim, was_white = held.get(fid, (0.0, 0.0))
                    m.dimmer = max(states[fid].dimmer, (1 - k) * was_dim)
                    m.white = max(states[fid].white, (1 - k) * was_white)
            states = self._wheel_colours(mixed, states)
        up = {eid: dataclasses.replace(states[eid]) for eid in self.uplight_ids}
        dark = self._dark_heads(d)  # heads the look keeps dark wait for their moment through rolls and returns
        moving = {e["id"] for e in self.heads} if ahead is not None else dark
        self._shimmer(d, t, states, skip=dark | set(self.uplight_ids))
        self._build_top(d, t, states, skip=moving)
        self._roll(t, states, skip=moving)
        self._kick_return(t, states, skip=dark)
        self._drop_moment(t, states)
        states.update(up)  # the wall uplighters keep to their run: no roll, kick return or drop flash lights them
        self._tubes(d, t, states)  # LED tubes: the look's light spread along their cells (engine/tubes.py)
        self._party_lasers(i, d, states)
        self._caps(states)  # each group under the ceiling set for it on the rig
        return i, self._finish(states, t, peek)

    def _pickup_of(self, i: int):
        """Phrase i's anacrusis (it starts before its downbeat), if it has one the lights act on: not into a
        drop (the drop moment has its own timing)."""
        if not 0 < i < len(self.plan) or i in self.drop_idx or i >= len(self.a.phrases):
            return None
        p = self.a.phrases[i]
        return p if getattr(p, "pickup_beats", 0) and p.pickup_start < self.plan[i].start else None

    def _led_in(self, i: int) -> bool:
        p = self._pickup_of(i)
        return p is not None and p.pickup_kind == "early"

    def _pickup(self, i: int, t: float, states: dict[str, State]) -> dict[str, State]:
        """The next section starts before its downbeat: a vocal or melody leading in brings its look in early
        (about two thirds there by the downbeat, which lands it); a fill is played by the lights, beat by beat,
        in the next section's accent colour, growing into the downbeat."""
        p = self._pickup_of(i + 1)
        if p is None or not p.pickup_start <= t < self.plan[i + 1].start:
            return states
        nxt = self.plan[i + 1]
        progress = (t - p.pickup_start) / max(nxt.start - p.pickup_start, 1e-6)
        if p.pickup_kind == "early":
            ahead = self._scene(nxt, t)
            k = PICKUP_LEAD * _ease(progress)
            return self._wheel_colours({fid: s.blend(ahead[fid], k) for fid, s in states.items()}, states)
        hits = self.fill_t[(self.fill_t >= p.pickup_start - 0.02) & (self.fill_t <= t)]
        if not len(hits):
            return states
        beats = self.beats[self.beats >= p.pickup_start - 0.02]  # the fill on the beats (not snare by snare)
        v = note_env(beats, np.ones(len(beats)), t)[0] * (0.55 + 0.45 * progress)
        cols = self._colours(nxt)
        accent = cols[2 % len(cols)]
        for e in self.pars + self.heads:
            s = states[e["id"]]
            if v > s.dimmer:
                s.dimmer = v
                s.r, s.g, s.b = accent
        return states

    def _init_high_risk(self, rig: dict, fixtures: dict):
        """Risk group 2 and 3 fixtures (fixtures.high_risk) stay dark when the DMX goes to real lights: this is
        alpha software, not for a powerful rig in front of an audience. The visualiser still shows them."""
        risky = sorted({f["id"] for f in fixtures.values() if fxlib.high_risk(fxlib.get(f["fixture"]))})
        self.dark_high_risk = [e["id"] for e in rig["elements"] if e["fixture"] in risky] if self.real_output else []
        if self.dark_high_risk:
            notes = self.__dict__.setdefault("guard_notes", {})
            for eid in self.dark_high_risk:
                notes[eid] = "dark: risk group 2/3 fixture (not driven by this alpha version)"
            print(
                f"  ⚠ {', '.join(risky)}: risk group 2/3, stays dark with real lights in this alpha version", flush=True
            )

    def _finish(self, states: dict[str, State], t: float, peek: bool = False) -> dict[str, State]:
        """What every look gets last: the heads' real and target positions, dark while crossing the eye band,
        colours the wheels can make, the smoke machines, and the laser guard."""
        self._fog(states, t)
        f = t * MOTION_FPS
        i0 = int(min(max(f, 0), self.traj_n - 2))
        k = min(max(f - i0, 0.0), 1.0)
        fl = (t + DMX_LEAD_S) * MOTION_FPS
        g0 = int(min(max(fl, 0), self.traj_n - 2))
        gk = min(max(fl - g0, 0.0), 1.0)
        for j, (eid, (pan, tilt)) in enumerate(self.traj.items()):
            s = states[eid]
            s.pan = float(pan[i0] + (pan[i0 + 1] - pan[i0]) * k)  # where the head actually is (predicted)
            s.tilt = float(tilt[i0] + (tilt[i0 + 1] - tilt[i0]) * k)
            gp, gt = self.goals[eid]  # where we tell it to go, a little early
            s.dmx_pan = float(gp[g0] + (gp[g0 + 1] - gp[g0]) * gk)
            s.dmx_tilt = float(gt[g0] + (gt[g0 + 1] - gt[g0]) * gk)
            # Targets are eye-safe, but the path between them may cross the audience's eye band
            # (e.g. sky → crowd). Like "blackout by movement" on real heads: dark while crossing.
            fx, defn = self.head_fx[j]
            if geometry.in_eye_band(geometry.fk(fx, defn, s.pan, s.tilt), self.head_pos[j][2], self.stage):
                s.dimmer, s.white = 0.0, 0.0
        for eid in self.dark_high_risk:  # risk group 2/3 with real lights: dark (alpha software)
            states[eid].dimmer, states[eid].white = 0.0, 0.0
        for eid, like in self.wheel_as.items():  # a stand-in: the colour the fixture it replaces can make
            s = states[eid]
            s.r, s.g, s.b = fxlib.nearest_slot(like, (s.r, s.g, s.b))["rgb"]
        for eid, defn in self.wheels.items():  # show only colours the wheel can actually make
            s = states[eid]
            if self.program == AMBIENCE and eid in self.amb_mixers:  # (CMY next to its wheel: the colour as it melts)
                continue
            # A mechanical wheel can't follow 70 ms white flashes: those become a dimmer bump instead.
            slot = fxlib.nearest_slot(defn, (s.r, s.g, s.b))
            s.r, s.g, s.b = slot["rgb"]
            s.dimmer, s.white = max(s.dimmer, s.white), 0.0
        if self.lasers and not peek:  # the very last word: nothing after this may light a laser again
            self._laser_guard(states, t)
        if self.dj_spots:
            self.dj_spots.light(states, t, update=not peek)
        return states

    def dmx(self, states: dict[str, State]) -> dict[int, bytearray]:
        """Patch element states into one 512-byte buffer per universe."""
        unis: dict[int, bytearray] = {}
        for f in self.full_rig["fixtures"]:
            fxlib.patch(unis.setdefault(f["universe"], bytearray(512)), f, states)
        return unis
