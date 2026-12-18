"""The show arc: the night's stages are found from the music (at any length), and the knobs shape the frame."""

from types import SimpleNamespace

import numpy as np
import pytest

from amadeus.engine import State
from amadeus.rig.loader import load_rig
from amadeus.show.arc import STAGE_KEYS, ShowArc, fold_tempo

RIG = "tests/sets/showcase.json"

# how a typical night runs, as shares of its length: (until, intensity, section, bpm)
NIGHT = [
    (0.2, 1, "groove", 120),
    (0.4, 2, "groove", 124),
    (0.6, 3, "drop", 128),
    (0.8, 1, "breakdown", 124),
    (0.95, 3, "drop", 130),
    (1.0, 0, "outro", 122),
]


def run_night(arc: ShowArc, hours: float, night=NIGHT, step: float = 10.0) -> list[tuple[float, str]]:
    """Play a night of this length through the arc; (share, stage) every time the stage changes."""
    length = hours * 3600
    arc.control({"event": "club", "level": 2, "length_s": length, "start": True}, now=0.0)
    seen, t = [], 0.0
    while t < length:
        share = t / length
        _, intensity, section, bpm = next(p for p in night if share < p[0])
        arc.observe(t, SimpleNamespace(intensity=intensity, section=section), bpm)
        stage = STAGE_KEYS[arc.stage]
        if not seen or seen[-1][1] != stage:
            seen.append((share, stage))
        t += step
    return seen


@pytest.mark.parametrize("hours", [1, 5, 10])
def test_the_same_night_at_any_length(tmp_path, hours):
    """The classic wave is found at the same places in a one-hour set as in a ten-hour one (a little after the
    music changes: the music has to say so for a while)."""
    arc = ShowArc(load_rig(RIG), tmp_path / "arc.json", now=0.0)
    seen = run_night(arc, hours, NIGHT)
    assert [s for _, s in seen] == STAGE_KEYS
    for (share, _), changed in zip(seen[1:], (0.2, 0.4, 0.6, 0.8, 0.95)):
        assert changed < share <= changed + 0.06, (hours, seen)


def test_the_dj_picks_the_path(tmp_path):
    """No fixed order: a DJ who goes straight for the peak, dips, and peaks again gets exactly that."""
    path = [
        (0.1, 1, "groove", 122),
        (0.3, 3, "drop", 128),
        (0.45, 1, "breakdown", 122),
        (0.7, 3, "drop", 128),
        (1.0, 2, "groove", 124),
    ]
    arc = ShowArc(load_rig(RIG), tmp_path / "arc.json", now=0.0)
    seen = run_night(arc, 4, path)
    moods = [s for _, s in seen if s != "build"]  # (rising into a peak passes through building the floor)
    assert moods[:4] == ["warmup", "peak", "deep", "peak"]
    assert next(share for share, s in seen if s == "peak") < 0.25  # long before the classic wave's peak
    assert "finale" not in moods  # this DJ never went for a finale: none is made up


def test_a_picked_stage_stays_outside_its_part_of_the_night(tmp_path):
    """The operator picks the finale early in the night (its place is late): it is played, not undone at once;
    the stages before it stay closed a while (a pick moves the night forward), then the music moves on from it
    in its own time, and the night's own detection takes over from there."""
    arc = ShowArc(load_rig(RIG), tmp_path / "arc.json", now=0.0)
    arc.control({"event": "club", "length_s": 4 * 3600, "start": True}, now=0.0)
    playing = SimpleNamespace(intensity=2, section="groove")
    for t in range(0, 9000, 10):  # 2.5 h in: building the floor
        arc.observe(float(t), playing, 126)
    assert STAGE_KEYS[arc.stage] != "finale"
    arc.control({"stage": "finale"}, now=9000.0)
    for t in range(9000, 9060, 10):
        arc.observe(float(t), playing, 126)
    assert STAGE_KEYS[arc.stage] == "finale" and arc.picked
    assert ShowArc(load_rig(RIG), tmp_path / "arc.json", now=9060.0).picked  # (a restart keeps the pick)
    for t in range(9060, 9060 + 1800, 10):  # half an hour of the same music later: no going back yet
        arc.observe(float(t), playing, 126)
    assert STAGE_KEYS[arc.stage] == "finale"
    for t in range(9060 + 1800, 9060 + 3600, 10):  # the pick has settled: the music leads again
        arc.observe(float(t), playing, 126)
    assert STAGE_KEYS[arc.stage] != "finale" and not arc.picked


def test_a_pick_moves_the_night_forward(tmp_path):
    """Twenty minutes of warm-up, the operator picks building the floor while the same music plays on: the arc
    believes the pick and never goes back to the warm-up, though the music alone would still say warm-up."""
    arc = ShowArc(load_rig(RIG), tmp_path / "arc.json", now=0.0)
    arc.control({"event": "club", "level": 2, "length_s": 4 * 3600, "start": True}, now=0.0)
    warm = SimpleNamespace(intensity=1, section="groove")
    for t in range(0, 1200, 10):
        arc.observe(float(t), warm, 120)
    assert STAGE_KEYS[arc.stage] == "warmup"
    arc.control({"stage": "build"}, now=1200.0)
    assert arc.heat() == pytest.approx(0.63, abs=0.01)  # (it starts out agreeing with the pick)
    snap = arc.snapshot(1200.0)
    assert snap["picked"] and snap["closed"] == ["warmup"]
    seen = set()
    for t in range(1200, 1200 + 2 * 3600, 10):  # two hours of the same warm-up music
        arc.observe(float(t), warm, 120)
        seen.add(STAGE_KEYS[arc.stage])
    assert "warmup" not in seen
    assert ShowArc(load_rig(RIG), tmp_path / "arc.json", now=float(t)).warmup_done  # (a restart keeps it)


def test_after_a_pick_the_music_still_leads_forward_and_later_back(tmp_path):
    """A pick of the peak: the music may take the night on (a breather is later in the night's order) but not back
    to building the floor until the pick has settled; after that a new build-up is the DJ's path again."""
    arc = ShowArc(load_rig(RIG), tmp_path / "arc.json", now=0.0)
    arc.control({"event": "club", "level": 2, "length_s": 4 * 3600, "start": True}, now=0.0)
    mid = SimpleNamespace(intensity=2, section="groove")
    for t in range(0, 3600, 10):
        arc.observe(float(t), mid, 124)
    arc.control({"stage": "peak"}, now=3600.0)
    assert arc.snapshot(3600.0)["closed"] == ["warmup", "build"]
    for t in range(3600, 3600 + 1800, 10):  # half an hour of mid music: not back to building the floor
        arc.observe(float(t), mid, 124)
        assert STAGE_KEYS[arc.stage] != "build"
    assert arc.snapshot(3600.0 + 2880)["closed"] == ["warmup"]  # (settled: only the warm-up stays closed)
    calm = SimpleNamespace(intensity=1, section="breakdown")
    for t in range(5400, 5400 + 1800, 10):
        arc.observe(float(t), calm, 122)
    assert STAGE_KEYS[arc.stage] == "deep"  # the music moved on to a breather


def test_events_have_their_own_character(tmp_path):
    """A wedding: dinner first and for longer, its own names, fewer specials and less smoke than a club."""
    arc = ShowArc(load_rig(RIG), tmp_path / "arc.json", now=0.0)
    arc.control({"event": "wedding", "stage": "deep"}, now=0.0)
    snap = arc.snapshot(0.0)
    assert snap["event"] == "wedding" and dict(snap["stages"])["deep"] == "Slow Dances"
    assert arc._targets(0.6, 0.0)["specials"] == 0.0
    arc.control({"event": "club"}, now=0.0)
    club = arc._targets(0.6, 0.0)
    arc.control({"event": "wedding"}, now=0.0)
    assert arc._targets(0.6, 0.0)["smoke"] < club["smoke"] and club["specials"] == 0.5  # big moments only
    # a warm-up mood a quarter into the night: still dinner at a wedding, no longer a warm-up at a club
    assert "warmup" in arc.scores(0.25)
    arc.control({"event": "club"}, now=0.0)
    assert "warmup" in arc.scores(0.25) and "warmup" not in arc.scores(0.4)


def test_half_and_double_time_are_not_hotter():
    assert fold_tempo(190, 95) == pytest.approx(1.0)  # a salsa after a reggaeton
    assert fold_tempo(128, 124) == pytest.approx(128 / 124)


def test_operator_takes_over_and_gives_back(tmp_path):
    arc = ShowArc(load_rig(RIG), tmp_path / "arc.json", now=0.0)
    arc.control({"start": True}, now=0.0)
    arc.observe(0.0, SimpleNamespace(intensity=1, section="groove"), 120)
    arc.control({"knob": {"intensity": 0.2}, "stage": "peak", "lock": True}, now=1.0)
    assert arc.values["intensity"] == 0.2 and STAGE_KEYS[arc.stage] == "peak" and arc.locked
    arc.save(1.0)
    again = ShowArc(load_rig(RIG), tmp_path / "arc.json", now=2.0)  # remembered over an engine restart
    assert again.manual == {"intensity": 0.2} and STAGE_KEYS[again.stage] == "peak"
    again.control({"auto": "all"}, now=3.0)
    assert not again.manual


def test_groups_specials_and_off(tmp_path):
    rig = load_rig(RIG)
    arc = ShowArc(rig, tmp_path / "arc.json", now=0.0)
    lit = lambda: {e["id"]: State(dimmer=1.0, white=1.0) for e in rig["elements"]}  # noqa: E731
    arc.control({"knob": {"groups": 0.1, "specials": 0.0, "intensity": 1.0, "response": 1.0, "movement": 1.0}}, now=0.0)
    states = lit()
    for _ in range(400):  # ten seconds: every fade done
        states = lit()
        arc.apply(states, None, 0.0, 0.025)
    playing = [g for g in arc.groups if states[g[0]].dimmer > 0]
    assert len(playing) == 1 and playing[0] == arc.groups[0]
    assert all(states[e].dimmer == 0 for e in arc.specials)

    arc.control({"enabled": False}, now=1.0)
    states = lit()
    arc.apply(states, None, 0.0, 0.025)
    assert all(s.dimmer == 1.0 for s in states.values())  # off: the show as the engine plays it


@pytest.mark.parametrize("rig_path", sorted(__import__("glob").glob("tests/sets/*.json")))
def test_groups_share_counts_fixtures_not_cells(tmp_path, rig_path):
    """A bar of ten cells is one light to the groups knob: cells once outweighed the heads (four 10-cell wall bars
    against 12 heads), and at a peak the biggest group of heads stayed in the box all night."""
    rig = load_rig(rig_path)
    arc = ShowArc(rig, tmp_path / "arc.json", now=0.0)
    fixture_of = {e["id"]: e["fixture"] for e in rig["elements"]}
    sizes = [len({fixture_of[eid] for eid in g}) for g in arc.groups]
    assert arc.cumulative == [sum(sizes[: k + 1]) for k in range(len(sizes))]
    lit = lambda: {e["id"]: State(dimmer=1.0, white=1.0) for e in rig["elements"]}  # noqa: E731
    arc.control({"knob": {"groups": 0.9, "intensity": 1.0, "response": 1.0}}, now=0.0)
    for _ in range(400):
        states = lit()
        arc.apply(states, None, 0.0, 0.025)
    dark = [n for g, n in zip(arc.groups, sizes) if states[g[0]].dimmer == 0]
    assert sum(dark) <= 0.1 * sum(sizes) + 0.5  # at 0.9 at most a tenth of the fixtures wait


def test_smoke_goes_out_in_a_share_of_the_bursts(tmp_path):
    rig = load_rig(RIG)
    arc = ShowArc(rig, tmp_path / "arc.json", now=0.0)
    arc.foggers, arc.hazers = {"fog"}, set()
    arc.fog_credit, arc.fog_open, arc.fog_was = {"fog": 0.0}, {"fog": False}, {"fog": 0.0}
    arc.control({"knob": {"smoke": 0.5}}, now=0.0)
    out = []
    for _ in range(8):
        for v in (0.6, 0.6, 0.0):
            states = {"fog": State(dimmer=v)}
            arc._smoke(states)
            if v:
                out.append(states["fog"].dimmer)
    fired = sum(1 for k in range(0, len(out), 2) if out[k] > 0)
    assert fired == 4 and all(out[k] == out[k + 1] for k in range(0, len(out), 2))  # whole bursts, half of them


def test_outdoor_opens_the_sky():
    """Outdoors: no ceiling guard, a higher sky aim, and the rules director aims at the sky far more often."""
    from amadeus.director.plan import direct
    from amadeus.director.rules import RuleDirector
    from amadeus.rig import geometry
    from tests.synthetic import synthetic_analysis

    assert geometry.ceiling_top_deg([0, 0, 2.0], {"ceiling_m": 4.0}) is not None
    assert geometry.ceiling_top_deg([0, 0, 2.0], {"ceiling_m": 4.0, "outdoor": True}) is None
    a = synthetic_analysis()
    indoor = direct(a, RuleDirector(), verbose=False)
    outdoor = direct(a, RuleDirector(outdoor=True), verbose=False)
    sky = lambda plan: sum(d.aim == "sky" for d in plan) / len(plan)  # noqa: E731
    assert sky(outdoor) > sky(indoor) and sky(outdoor) >= 0.6


def test_movement_calms_the_plan():
    """Calm: no beat-locked jumps, flicks, prisms or flash accents, slow tempo; moderate: no wild paths."""
    from amadeus.director.plan import direct
    from amadeus.director.rules import RuleDirector
    from amadeus.show.arc import CALM_PATH, calm_plan
    from tests.synthetic import synthetic_analysis

    plan = direct(synthetic_analysis(), RuleDirector(), verbose=False)
    assert calm_plan(plan, 2) is plan
    calm = calm_plan(plan, 0)
    assert all(d.movement not in CALM_PATH and d.intensity <= 1 and d.dynamics != "impact" for d in calm)
    assert all(d.head_light not in ("flick", "beat", "pulse") and "prism" not in d.beam_fx for d in calm)
    assert all(d.movement not in ("ballyhoo", "bounce", "swing") for d in calm_plan(plan, 1))
    assert [d.start for d in calm] == [d.start for d in plan]


def test_knobs_go_all_the_way_down(tmp_path):
    rig = load_rig(RIG)
    arc = ShowArc(rig, tmp_path / "arc.json", now=0.0)
    arc.control({"knob": {"groups": 0.0, "intensity": 0.0, "movement": 0.0}}, now=0.0)
    for _ in range(400):
        states = {e["id"]: State(dimmer=1.0) for e in rig["elements"]}
        arc.apply(states, None, 0.0, 0.025)
    assert all(states[e].dimmer == 0 for e in arc.lights)
    assert arc.movement_level() == 0
    arc.control({"knob": {"movement": 0.42}}, now=1.0)
    assert arc.movement_level() == 0  # just past the edge: stays (no rebuild for a gliding knob)
    arc.control({"knob": {"movement": 0.6}}, now=2.0)
    assert arc.movement_level() == 1


def test_fewer_look_changes_keep_the_drops():
    """A look held for several phrases, but a drop always gets its own, exactly on its phrase."""
    from amadeus.director.plan import direct
    from amadeus.director.rules import RuleDirector
    from amadeus.show.arc import hold_looks
    from tests.synthetic import synthetic_analysis

    plan = direct(synthetic_analysis(), RuleDirector(), verbose=False)
    held = hold_looks(plan, 8)
    looks = lambda p: sum(1 for k in range(1, len(p)) if p[k].look() != p[k - 1].look())  # noqa: E731
    assert looks(held) < looks(plan)
    assert [(d.start, d.section, d.dynamics, d.drop_score) for d in held] == [
        (d.start, d.section, d.dynamics, d.drop_score) for d in plan
    ]
    for k, d in enumerate(plan):
        if d.section == "drop" and (k == 0 or plan[k - 1].section != "drop"):
            assert held[k].look() == d.look()  # the drop's own look


def test_plan_shape_follows_the_knobs(tmp_path):
    arc = ShowArc(load_rig(RIG), tmp_path / "arc.json", now=0.0)
    arc.control({"knob": {"movement": 0.1, "changes": 0.1}}, now=0.0)
    assert arc.plan_shape()[:2] == (0, 8)
    arc.control({"knob": {"movement": 1.0, "changes": 1.0}}, now=0.0)
    assert arc.plan_shape()[:2] == (2, 1)
    arc.control({"enabled": False}, now=0.0)
    assert arc.plan_shape()[:2] == (2, 1)


def test_drop_size():
    """Full: the approved drop (dark the last half beat, then the hit). Small: no darkness and no flash, a lift."""
    from amadeus.director.plan import direct
    from amadeus.director.rules import RuleDirector
    from amadeus.engine import Engine
    from tests.synthetic import synthetic_analysis

    a = synthetic_analysis()
    rig = load_rig(RIG)
    e = Engine(a, direct(a, RuleDirector(), verbose=False), rig)
    drop = e.drops[0]
    _, _, period = e.beat_info(drop)
    before, after = drop - period * 0.25, drop + 0.02
    lit = lambda t: sum(s.dimmer for s in e.render(t)[1].values())  # noqa: E731
    white = lambda t: sum(s.white for s in e.render(t)[1].values())  # noqa: E731
    full = (lit(before), white(after))
    e.drop_strength = 1.0
    assert (lit(before), white(after)) == full and full[0] == 0  # the knob at full: exactly as approved
    e.drop_strength = 0.0
    own = white(after)  # the drop's own look (its flash accents are the "flashes" knob's)
    e.drop_strength = 0.1
    assert lit(before) > 0 and white(after) - own < (full[1] - own) * 0.2


class FakeEngine:
    """Just what the arc asks an engine: phrases of 8 s, bars of 2 s, a drop at phrase 5."""

    drop_idx = {5}

    def decision_at(self, t):
        return int(t // 8), None

    def bar_info(self, t):
        return int(t // 2)

    def in_drop_moment(self, t):
        return 40 <= t < 42

    def big_moment(self, t):
        return 40 <= t < 48


def test_surprises_stay_in_the_box_until_a_moment(tmp_path):
    """More groups are wanted at 10 s: the ones already shown tonight come back on the next phrase line, a group
    new tonight waits for the drop (40 s) and comes in at once there. Specials at "moments": the drop only."""
    rig = load_rig(RIG)
    arc = ShowArc(rig, tmp_path / "arc.json", now=0.0)
    n = len(arc.groups)
    arc.control({"knob": {"groups": 1.5 / n, "specials": 0.5, "flashes": 1.0, "intensity": 1.0, "drops": 1.0}}, now=0.0)
    e, dt = FakeEngine(), 0.025
    lit = {}
    for k in range(int(50 / dt)):
        t = k * dt
        if abs(t - 10) < dt / 2:
            arc.manual.pop("groups")  # the arc wants all of them now
            arc.values["groups"] = 1.0
        states = {x["id"]: State(dimmer=1.0) for x in rig["elements"]}
        arc.apply(states, e, t, dt)
        lit[round(t, 3)] = (arc.playing_groups, max(states[x].dimmer for x in arc.specials) if arc.specials else 0)
    assert lit[20.0][0] == lit[5.0][0] < n  # nothing new before the drop (a phrase passed at 16 s)
    assert lit[40.5][0] == n  # the drop reveals them all
    assert lit[39.0][1] == 0 and lit[41.0][1] > 0.9  # specials out on the drop only


def test_a_stage_you_pick_applies_at_once_and_small_drops_reveal_nothing(tmp_path):
    rig = load_rig(RIG)
    arc = ShowArc(rig, tmp_path / "arc.json", now=0.0)
    arc.control({"event": "wedding", "level": 2, "start": True, "stage": "peak"}, now=0.0)
    arc.control({"stage": "warmup"}, now=1.0)
    assert arc.values == pytest.approx(arc._targets(arc.heat(), 1.0))  # no minutes-long crossfade from the peak
    n = len(arc.groups)
    arc.control({"knob": {"groups": 1.5 / n}}, now=1.0)
    e, dt = FakeEngine(), 0.025
    for k in range(int(10 / dt)):  # the warm-up's groups are out
        arc.apply({x["id"]: State(dimmer=1.0) for x in rig["elements"]}, e, k * dt, dt)
    arc.manual.pop("groups")
    arc.values["groups"] = 1.0
    for k in range(int(10 / dt), int(41 / dt)):
        arc.apply({x["id"]: State(dimmer=1.0) for x in rig["elements"]}, e, k * dt, dt)
    assert arc.playing_groups < n  # a warm-up's small drop at 40 s is no moment for the surprises


@pytest.mark.parametrize("event", ["club", "festival", "latin", "afro", "wedding", "party"])
def test_intensity_is_full_but_in_calm_stages(tmp_path, event):
    """A night runs at full intensity (a quiet stage plays fewer lights); only the calm stages (a wedding's
    dinner) are dimmed, whatever the music does."""
    arc = ShowArc(load_rig(RIG), tmp_path / "arc.json", now=0.0)
    arc.control({"event": event}, now=0.0)
    for stage in STAGE_KEYS:
        arc.control({"stage": stage, "lock": True}, now=1.0)
        for heat in (0.0, 1.0):
            target = arc._targets(heat, now=1.0)["intensity"]
            calm = {"wedding": {"warmup", "deep", "outro"}, "party": {"warmup", "outro"}}.get(event, set())
            if stage in calm:
                assert target < 1.0 or heat > 0.5  # (hot music lifts a calm stage, up to full)
            else:
                assert target == 1.0, (stage, heat)


def test_a_festival_plays_harder_than_a_club(tmp_path):
    """A festival: in every stage at least as much as a club night on every knob, and clearly more all together (at
    the peak: the specials free, full response, busier colours); its warm-up is short and never the empty floor's
    ambient look."""
    from amadeus.show.arc import EVENTS, KNOBS

    club, fest = (ShowArc(load_rig(RIG), tmp_path / f"{e}.json", now=0.0) for e in ("club", "festival"))
    club.control({"event": "club", "start": True}, now=0.0)
    fest.control({"event": "festival", "start": True}, now=0.0)
    for stage in STAGE_KEYS:
        for arc in (club, fest):
            arc.control({"stage": stage, "lock": True}, now=1.0)
        c, f = club._targets(0.6, now=1.0), fest._targets(0.6, now=1.0)
        assert all(f[k] >= c[k] for k in KNOBS), stage
        assert sum(f[k] - c[k] for k in KNOBS) > 0.8, stage
        assert fest.movement_level() >= 1 and not fest.ambient(), stage
    assert EVENTS["festival"]["allowed"]["warmup"][1] < EVENTS["club"]["allowed"]["warmup"][1]


def test_a_festival_keeps_each_song_in_its_style(tmp_path):
    """Festival's variety (a new look every phrase, busy colours) varies the looks within the song's own style:
    every phrase keeps to the genre's palettes, and the engine's colour swaps stay in the phrase's palette."""
    from amadeus.director.plan import direct
    from amadeus.director.rules import RuleDirector
    from amadeus.director.style import STYLES
    from amadeus.engine.looks import COLOUR_BUSY
    from amadeus.show.arc import shape_plan
    from tests.synthetic import synthetic_analysis

    arc = ShowArc(load_rig(RIG), tmp_path / "arc.json", now=0.0)
    arc.control({"event": "festival", "stage": "peak", "lock": True}, now=0.0)
    assert arc.plan_shape()[:2] == (2, 1) and arc.colour_variety() >= COLOUR_BUSY
    a = synthetic_analysis()
    for genre in ("techno", "rock", "house"):
        style = STYLES[genre]
        plan = shape_plan(direct(a, RuleDirector(style=style), verbose=False), arc.plan_shape())
        assert {d.palette for d in plan} <= set(style.palettes), genre
        assert len({d.look() for d in plan}) > 1  # (and the looks still change with the music)


def test_calm_heads_keep_their_brightness():
    """Calmer heads lower a plan's intensity (slower paths, fewer effects), not its brightness."""
    from amadeus.director.plan import direct
    from amadeus.director.rules import RuleDirector
    from amadeus.show.arc import calm_plan
    from tests.synthetic import synthetic_analysis

    plan = direct(synthetic_analysis(), RuleDirector(), verbose=False)
    for level in (0, 1):
        assert [d.brightness for d in calm_plan(plan, level)] == [d.intensity for d in plan]
        assert [d.brightness for d in calm_plan(calm_plan(plan, level), 0)] == [d.intensity for d in plan]


def test_warmup_ambience(tmp_path):
    """The warm-up with calm heads: a static cozy wash, very slow heads projecting gobos onto the floor."""
    from amadeus.director.plan import direct
    from amadeus.director.rules import RuleDirector
    from amadeus.show.arc import AMBIENT_PALETTES, shape_plan
    from tests.synthetic import synthetic_analysis

    arc = ShowArc(load_rig(RIG), tmp_path / "arc.json", now=0.0)
    arc.control({"event": "wedding", "stage": "warmup", "lock": True, "knob": {"movement": 0.1}}, now=0.0)
    assert arc.plan_shape()[3]
    arc.control({"knob": {"movement": 0.6}}, now=1.0)
    assert not arc.plan_shape()[3]  # livelier heads: the director's looks
    arc.control({"stage": "build", "knob": {"movement": 0.1}}, now=2.0)
    assert not arc.plan_shape()[3]

    plan = direct(synthetic_analysis(), RuleDirector(), verbose=False)
    ambient = shape_plan(plan, (0, 4, False, True))
    assert all(d.palette in AMBIENT_PALETTES and d.par_accent == "none" and d.par_base == "full" for d in ambient)
    assert all(d.beam_fx in ("gobo", "gobo_rotate") and d.aim == "crowd" and d.intensity == 0 for d in ambient)
    assert all(d.movement in ("still", "sweep", "circle") for d in ambient)
    assert [d.brightness for d in ambient] == [d.intensity for d in plan]  # each phrase its own energy


def test_warmup_ambience_plays_gobo_heads(tmp_path):
    """Few lights in the warm-up (the washes), but a group of heads with gobos plays: the gobos on the floor."""
    rig = load_rig(RIG)
    arc = ShowArc(rig, tmp_path / "arc.json", now=0.0)
    arc.control({"stage": "warmup", "lock": True, "knob": {"movement": 0.1, "groups": 0.2}}, now=0.0)  # the washes
    gobo = set(arc.groups[arc.ambient_group])
    assert arc.ambient_group >= 2 and arc.ambient()  # (past the groups the knob plays)

    def lit():
        for _ in range(400):
            states = {e["id"]: State(dimmer=1.0) for e in rig["elements"]}
            arc.apply(states, None, 0.0, 0.025)
        return {e for e in arc.heads if states[e].dimmer > 0}

    assert lit() == gobo
    arc.control({"knob": {"movement": 0.9}}, now=1.0)
    assert not lit()  # livelier heads: no ambient look, the knob's groups only


def test_the_wall_counts_down_once_or_twice_a_night(tmp_path, monkeypatch):
    import amadeus.show.arc as arclib

    monkeypatch.setattr(arclib, "countdown_drop", lambda a, plan: 5)
    arc = ShowArc(load_rig(RIG), tmp_path / "arc.json", now=0.0)
    arc.started, arc.stage, arc.stage_since = 0.0, STAGE_KEYS.index("warmup"), 0.0
    assert arc.countdown("warm.wav", None, [], 600.0) is None  # the warm-up: no countdown
    arc.stage, arc.stage_since = STAGE_KEYS.index("peak"), 3600.0
    assert arc.countdown("early.wav", None, [], 3660.0) is None  # the peak has only just begun
    assert arc.countdown("big.wav", None, [], 4000.0) == 5
    assert arc.countdown("big.wav", None, [], 4100.0) == 5  # the same track (a new plan): still that drop
    assert arc.countdown("next.wav", None, [], 4400.0) is None  # too soon after the last one
    assert arc.countdown("later.wav", None, [], 4000.0 + 0.2 * arc.length) == 5
    assert arc.countdown("last.wav", None, [], 4000.0 + 0.5 * arc.length) is None  # twice a night is enough
    arc.seen = 4000.0 + 0.5 * arc.length
    arc.save(arc.seen)
    again = ShowArc(load_rig(RIG), tmp_path / "arc.json", now=arc.seen + 60)  # an engine restart: still tonight
    assert len(again.countdowns) == 2


def test_a_countdown_needs_a_build_into_the_main_drop(monkeypatch):
    import amadeus.show.arc as arclib

    roles = ["early", "gentle_drop", "early", "into_main", "main_drop", "peak"]
    monkeypatch.setattr(arclib, "song_arc", lambda a: [{"role": r} for r in roles])
    plan = [SimpleNamespace(section=s) for s in ("intro", "drop", "groove", "buildup", "drop", "drop")]
    assert arclib.countdown_drop(None, plan) == 4
    plan[3].section = "groove"  # no tension before it: no countdown
    assert arclib.countdown_drop(None, plan) is None


def haze_run(arc: ShowArc, seconds: float, engine=None, dt: float = 0.05) -> list[float]:
    """The hazer's output frame by frame (the show's own output 0.2 under it)."""
    out = []
    for k in range(int(seconds / dt)):
        states = {"haze": State(dimmer=0.2)}
        arc.haze(states, engine, k * dt, dt)
        out.append(states["haze"].dimmer)
    return out


def test_the_operator_pushes_haze_and_the_room_stays_hazy(tmp_path):
    arc = ShowArc(load_rig(RIG), tmp_path / "arc.json", now=0.0)
    arc.hazers = {"haze"}
    assert arc.snapshot(0.0)["hazers"] == 1 and arc.snapshot(0.0)["haze"] is None
    assert haze_run(arc, 2.0)[0] == 0.2  # no push: the show's own haze

    arc.control({"haze": {"level": 0.5, "seconds": 60}}, now=0.0)
    assert arc.snapshot(0.0)["haze"]["mode"] == "push"
    beats = SimpleNamespace(beats=np.arange(0.0, 2000.0, 0.48))
    out = haze_run(arc, 60 + 600, beats)
    push = out[: int(60 / 0.05) - 1]
    assert all(v == 0.5 for v in push)  # its level for its seconds
    assert arc.snapshot(0.0)["haze"]["mode"] == "hold"
    hold = out[int(60 / 0.05) :]
    on = [i for i in range(1, len(hold)) if hold[i] and not hold[i - 1]]
    lengths = [next((j for j in range(i, len(hold)) if not hold[j]), len(hold)) - i for i in on]
    # held: 6 s bursts (a tenth of the push) every 30 s (the room clears in 300 s: 6 × 300 / 60)
    assert 18 <= len(on) <= 21 and all(abs(n * 0.05 - 6.0) < 0.1 for n in lengths[:-1])
    assert all(v in (0.0, 0.5) for v in hold)  # never the show's own level in between
    assert abs(on[0] * 0.05 - 30) < 0.6  # the first one when the room has lost a burst's worth
    for i in on:  # on the beat
        t = 60 + i * 0.05
        assert min(abs(beats.beats - t)) <= 0.051

    arc.control({"haze": "auto"}, now=0.0)
    assert arc.snapshot(0.0)["haze"] is None and haze_run(arc, 1.0)[0] == 0.2  # back to the show


def test_the_operator_says_how_often_the_haze_is_topped_up(tmp_path):
    """A small room that loses its haze fast: a burst as often as the operator asks."""
    arc = ShowArc(load_rig(RIG), tmp_path / "arc.json", now=0.0)
    arc.hazers = {"haze"}
    arc.control({"haze": {"level": 0.6, "seconds": 30, "every": 15}}, now=0.0)
    assert arc.snapshot(0.0)["haze"]["every"] == 15
    hold = haze_run(arc, 30 + 300)[int(30 / 0.05) :]
    on = [i for i in range(1, len(hold)) if hold[i] and not hold[i - 1]]
    assert abs(on[0] * 0.05 - 15) < 0.1 and all(abs((b - a) * 0.05 - 15) < 0.1 for a, b in zip(on, on[1:]))
    arc.control({"haze": {"level": 0.6, "seconds": 30, "every": 1}}, now=0.0)
    assert arc.push["every"] == 10  # at least 10 s


def test_no_hazers_no_push(tmp_path):
    arc = ShowArc(load_rig(RIG), tmp_path / "arc.json", now=0.0)
    arc.hazers = set()
    arc.control({"haze": {"level": 2.0, "seconds": 1}}, now=0.0)
    assert arc.push == {"level": 1.0, "seconds": 5}  # kept within bounds
    states = {}
    arc.haze(states, None, 0.0, 0.05)
    assert states == {} and arc.snapshot(0.0)["hazers"] == 0


def test_the_dj_picks_a_named_show_for_the_night(tmp_path):
    arc = ShowArc(load_rig(RIG), tmp_path / "arc.json", now=0.0)
    snap = arc.snapshot(0.0)
    assert snap["named"] == "" and any(s["key"] == "prydz-tomorrow" for s in snap["named_shows"])
    arc.control({"named": "prydz-tomorrow"}, now=0.0)
    arc.control({"named": "no-such-show"}, now=0.0)  # (an unknown one is ignored)
    assert arc.snapshot(0.0)["named"] == "prydz-tomorrow"
    arc.observe(1.0, SimpleNamespace(section="groove", intensity=2), 128.0)
    arc.save(1.0)
    assert ShowArc(load_rig(RIG), tmp_path / "arc.json", now=2.0).named == "prydz-tomorrow"  # an engine restart
    arc.control({"named": ""}, now=3.0)
    assert arc.named == ""


def test_a_strobing_head_is_never_smoothed_and_holds_steady_without_flashes(tmp_path):
    rig = load_rig(RIG)
    arc = ShowArc(rig, tmp_path / "arc.json", now=0.0)
    head = next(e["id"] for e in rig["elements"] if e["kind"] == "head")
    arc.control({"knob": {"response": 0.0, "flashes": 1.0, "intensity": 1.0, "groups": 1.0}}, now=0.0)
    for on in (1, 0, 1, 0):
        states = {head: State(dimmer=1.0, strobe_hz=4.0, gate=float(on))}
        arc.apply(states, None, 0.0, 0.025)
        assert states[head].lit == pytest.approx(float(on) * arc.gain[arc.member_of[head]], abs=1e-6)
    arc.control({"knob": {"flashes": 0.0}}, now=0.0)
    states = {head: State(dimmer=1.0, strobe_hz=4.0, gate=0.0)}
    arc.apply(states, None, 0.0, 0.025)
    assert states[head].lit > 0 and states[head].strobe_hz == 0  # flashes down: a steady beam instead of the strobe


def test_the_night_waits_for_the_operator_to_start_it(tmp_path, capsys):
    """Switched on, the arc stands by: a festival's headliner at level 3, no clock, and the music moves it
    nowhere. Start Night puts it in the first stage with the clock running; from there the music decides."""
    rig = load_rig(RIG)
    arc = ShowArc(rig, tmp_path / "arc.json", now=0.0)
    snap = arc.snapshot(0.0)
    assert (snap["event"], snap["stage"], snap["level"]) == ("festival", "finale", 3)
    assert dict(snap["stages"])["finale"] == "Headliner"
    assert not snap["running"] and snap["elapsed"] is None
    quiet = SimpleNamespace(intensity=0, section="intro")
    for t in range(0, 3 * 3600, 10):  # hours of the calmest music: still the headliner, still no clock
        arc.observe(float(t), quiet, 118)
    assert STAGE_KEYS[arc.stage] == "finale" and arc.started is None
    assert arc.values["groups"] == 1.0 and arc.values["movement"] == 1.0  # the show in full

    arc.control({"stage": "peak", "lock": True}, now=11000.0)  # another stage to stand by in: no night starts
    assert STAGE_KEYS[arc.stage] == "peak" and arc.started is None and not arc.locked and not arc.picked
    arc.save(11000.0)
    again = ShowArc(rig, tmp_path / "arc.json", now=11001.0)  # (an engine restart stands by in it too)
    assert STAGE_KEYS[again.stage] == "peak" and again.started is None

    capsys.readouterr()
    arc.control({"start": True}, now=12000.0)
    snap = arc.snapshot(12060.0)
    assert snap["running"] and snap["stage"] == "warmup" and snap["elapsed"] == 60.0
    assert "starts in Gates Open" in capsys.readouterr().out  # (said in the engine's log)
    arc.control({"start": True}, now=12500.0)  # (a second Start is not a new night)
    assert arc.started == 12000.0
    hot = SimpleNamespace(intensity=3, section="drop")
    for t in range(12000, 12000 + 3600, 10):
        arc.observe(float(t), hot, 130)
    assert STAGE_KEYS[arc.stage] != "warmup"  # the music decides again

    arc.control({"reset": True}, now=16000.0)  # the night ended: standing by in the headliner again
    snap = arc.snapshot(16000.0)
    assert not snap["running"] and snap["stage"] == "finale" and snap["elapsed"] is None


def test_last_nights_night_is_over(tmp_path):
    """A started night the music left hours ago is not carried on: the arc stands by again."""
    rig = load_rig(RIG)
    arc = ShowArc(rig, tmp_path / "arc.json", now=0.0)
    arc.control({"start": True}, now=0.0)
    playing = SimpleNamespace(intensity=2, section="groove")
    arc.observe(10.0, playing, 126)
    arc.observe(10.0 + 3 * 3600, playing, 126)
    assert arc.started is None and STAGE_KEYS[arc.stage] == "finale"


def test_warmup_ambience_isnt_yellow_and_orange_all_night():
    """The warm-up's colours follow the song made calm, and turn between cozy and cool every eight phrases: Jorge's
    beta report (blues, turquoise and violet next to the yellows and oranges)."""
    from types import SimpleNamespace

    from amadeus.show.arc import AMBIENT_PALETTES, ambient_palette

    phrase = lambda palette, i: SimpleNamespace(palette=palette, phrase=i)  # noqa: E731
    assert ambient_palette(phrase("ice", 0)) == "cool" and ambient_palette(phrase("fire", 0)) == "warm"
    assert ambient_palette(phrase("disco", 0)) == "gold" and ambient_palette(phrase("cool", 3)) == "cool"
    assert ambient_palette(phrase("warm", 8)) == "cool"  # the other side, eight phrases on
    assert ambient_palette(phrase("cool", 8)) in ("warm", "gold")
    for palette in ("warm", "fire", "gold", "neon", "unknown"):
        seen = {ambient_palette(phrase(palette, i)) for i in range(32)}
        assert seen <= set(AMBIENT_PALETTES) and "cool" in seen and seen & {"warm", "gold"}, palette
    # the night's newer colours reach the warm-up too, made calm
    assert ambient_palette(phrase("sunset", 0)) == "sunset" and ambient_palette(phrase("aurora", 0)) == "ocean"
    assert ambient_palette(phrase("miami", 0)) == "sunset" and ambient_palette(phrase("crimson", 0)) == "rose"
    assert len({ambient_palette(phrase("cool", i)) for i in range(64)}) >= 4


def test_a_rig_without_heads_leaves_the_warmup_ambience_by_its_reaction(tmp_path):
    """Two pars and a magic ball have no heads to move: the head movement knob would do nothing but switch the
    warm-up's static wash. There the reaction knob decides."""
    from amadeus.rig.loader import load_rig_dict

    fixtures = [
        {"id": f"p{n}", "fixture": "generic/par-64", "universe": 1, "address": 1 + 10 * n, "x": 0.3 + 0.4 * n}
        for n in range(2)
    ]
    rig = load_rig_dict({"stage": {"width_m": 5}, "fixtures": fixtures})
    arc = ShowArc(rig, tmp_path / "arc.json", now=0.0)
    arc.control({"stage": "warmup", "lock": True, "knob": {"response": 0.1, "movement": 0.9}}, now=0.0)
    assert arc.ambient()  # head movement up: nothing to move, still the calm wash
    arc.control({"knob": {"response": 0.6, "movement": 0.1}}, now=1.0)
    assert not arc.ambient()  # the lights react: the director's looks and colours

    heads = ShowArc(load_rig(RIG), tmp_path / "heads.json", now=0.0)  # with heads, the movement knob as before
    heads.control({"stage": "warmup", "lock": True, "knob": {"response": 0.9, "movement": 0.1}}, now=0.0)
    assert heads.ambient()
