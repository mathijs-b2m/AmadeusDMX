"""The shadow catalogue (fixtures/catalog/): every converted QLC+, Open Fixture Library and DMXControl DDF fixture
is safe to add and patch, and adding one works offline."""

import pytest

from amadeus.engine.state import State
from amadeus.library import catalog, ddf, ofl, qlc, shadow
from amadeus.library import fixtures as fxlib

KINDS = {"moving_head", "moving_bar", "par", "par_bar", "strobe", "blinder", "laser", "smoke"}


def entries():
    for source in shadow.FILES:
        for key, f in shadow.load(source)["fixtures"].items():
            yield key, f["index"], f["defn"]


def test_built_with_the_current_converters():
    """A converter changed: run `python tools/build_catalog.py` so every fixture gets the change."""
    assert shadow.load("qlc")["converter"] == qlc.CONVERTER_VERSION
    assert shadow.load("ofl")["converter"] == ofl.CONVERTER_VERSION
    assert shadow.load("ddf")["converter"] == ddf.CONVERTER_VERSION
    assert len(shadow.load("qlc")["fixtures"]) > 1500 and len(shadow.load("ofl")["fixtures"]) > 500
    assert len(shadow.load("ddf")["fixtures"]) > 500


def test_lasers_stay_dark_and_smoke_machines_only_fire_their_output():
    """A converted laser is never driven. A smoke machine is either inert (no output channel found) or plays
    only its output and its fan (engine/fog.py); everything else on it (timers, programs, LEDs) stays off."""
    seen = {"laser": 0, "smoke": 0, "driven smoke": 0}
    for key, idx, d in entries():
        cats = set(idx.get("categories", [])) | {idx.get("type", ""), idx.get("kind", "")}  # DDF: no categories
        if cats & {"laser", "Laser"} and d.get("parts"):  # a laser among other lights (a GigBAR): its laser held off
            for mode, chans in d["modes"].items():
                found = d["parts"].get(mode)
                if not found:  # a mode that didn't split: dark
                    assert all("default" in c for c in chans), (key, mode)
                for p in found or []:
                    if p["kind"] == "laser":
                        assert set(p["channels"]) <= {o for o, _ in p.get("hold", [])}, (key, mode)
        elif cats & {"laser", "Laser"}:
            assert d["kind"] == "laser" and fxlib.inert(d), key
            seen["laser"] += 1
        elif cats & {"smoke", "Smoke", "Hazer"}:
            assert d["kind"] == "smoke", key
            seen["smoke"] += 1
            if fxlib.inert(d):
                continue
            seen["driven smoke"] += 1
            assert d["physical"]["fog"]["type"] in ("fog", "haze"), key
            for chans in d["modes"].values():
                assert all(c["attr"] in ("fog", "fog_fan") or "default" in c for c in chans), key
    assert seen["laser"] > 50 and seen["smoke"] > 50 and seen["driven smoke"] > 60


def test_every_fixture_patches(monkeypatch):
    """Every mode of every fixture patches without errors; an inert one only ever sends its off values."""
    current = {}
    monkeypatch.setattr(fxlib, "get", lambda key: current["defn"])
    for key, _, d in entries():
        assert d["kind"] in KINDS, key
        assert d["modes"] and all(d["modes"].values()), key
        if d["kind"] in fxlib.MOVING:
            assert "tilt_deg" in d["physical"] and "motion" in d, key
        for c in (c for chans in d["modes"].values() for c in chans):
            assert all(0 <= v <= 255 for k, v in c.items() if k != "head" and type(v) is int), (key, c)
        current["defn"] = d
        for mode, chans in d["modes"].items():
            fx = {"id": "f", "fixture": key, "mode": mode, "universe": 1, "address": 1, "x": 0.5}
            states = {e["id"]: State(dimmer=1.0, r=1.0, g=0.5, b=0.2, pan=0.3, tilt=0.7) for e in fxlib.expand(fx)}
            for effect in d.get("beam_fx", {"open": {}}):  # every beam effect (gobos, prisms…) too
                for s in states.values():
                    s.fx, s.gobo = effect, 3
                buf = bytearray(512)
                fxlib.patch(buf, fx, states)
                if fxlib.inert(d):
                    assert list(buf[: len(chans)]) == [c.get("default", 0) for c in chans], key


def test_adding_works_offline(monkeypatch, tmp_path):
    def offline(*a, **k):
        raise OSError("offline")

    monkeypatch.setattr(qlc, "ensure_downloaded", offline)
    monkeypatch.setattr(ofl, "ensure_downloaded", offline)
    monkeypatch.setattr(qlc, "FIXTURES_DIR", tmp_path / "no-qlc")
    monkeypatch.setattr(ofl, "OFL_DIR", tmp_path / "no-ofl")
    monkeypatch.setattr(fxlib, "LIB_DIR", tmp_path / "fixtures")
    catalog._candidates_cached.cache_clear()
    fxlib.library.cache_clear()
    try:
        hits = catalog.search("stairville mh x50")
        assert hits and hits[0]["source"] in ("qlc", "ofl")
        key = catalog.add(hits[0]["key"])
        assert (tmp_path / "fixtures" / f"{key}.json").exists()
        assert fxlib.get(key)["kind"] == "moving_head"
        laser = catalog.details("qlc:beamZ/beamZ-LS-3DRG.qxf")
        assert laser["inert"] and "switch" in laser["warning"]
    finally:
        catalog._candidates_cached.cache_clear()
        fxlib.library.cache_clear()


@pytest.mark.parametrize("key", ["qlc:beamZ/beamZ-LS-3DRG.qxf"])
def test_a_laser_dmx_cant_keep_off_says_so(key):
    assert "power it from a switch" in shadow.get(key)["warning"]


def test_a_ddf_fixture_keeps_its_licence_and_authors(monkeypatch, tmp_path):
    """CC BY-SA 4.0: a DDF fixture copied into your library still says where it came from, by whom, under what."""
    monkeypatch.setattr(fxlib, "LIB_DIR", tmp_path)
    monkeypatch.setattr(fxlib, "USER_DIR", None)
    catalog._candidates_cached.cache_clear()
    fxlib.library.cache_clear()
    try:
        hits = [c for c in catalog.search("eurolite", 200) if c["source"] == "ddf"]
        assert hits, "the DDF library fills in Eurolite"
        key = catalog.add(hits[0]["key"])
        d = fxlib.get(key)
        assert d["ddf"]["license"] == "CC-BY-SA-4.0" and d["ddf"]["ids"] and "CC BY-SA 4.0" in d["source"]
    finally:
        catalog._candidates_cached.cache_clear()
        fxlib.library.cache_clear()


def _qlc_channel(name: str, group: str, caps: list[tuple[int, int, str]], preset: str = ""):
    import xml.etree.ElementTree as ET

    ns = qlc.NS["q"]
    ch = ET.Element(f"{{{ns}}}Channel", {"Name": name, **({"Preset": preset} if preset else {})})
    ET.SubElement(ch, f"{{{ns}}}Group", {"Byte": "0"}).text = group
    for lo, hi, text in caps:
        ET.SubElement(ch, f"{{{ns}}}Capability", {"Min": str(lo), "Max": str(hi)}).text = text
    return ch


def test_held_channels_rest_quiet():
    """The values a converted fixture holds its unplayed channels at: never a pulse, a running effect or the
    motors' slowest speed (the MAC 700 Profile held its iris pulsing and its heads at their slowest)."""
    held = lambda *a, **k: qlc._classify(_qlc_channel(*a, **k))["default"]  # noqa: E731
    pt = [
        (0, 2, "Tracking"),
        (3, 242, "Fast->slow (vector control)"),
        (243, 245, "Tracking, PTSP = SLOW (menu override)"),
        (252, 255, "Blackout while moving"),
    ]
    assert held("Pan/tilt speed", "Speed", pt) == 0
    delayed = [(0, 3, "Movement in real time"), (4, 255, "Movement delayed (fast - slow)")]
    assert held("Pan/Tilt Speed", "Speed", delayed) == 0
    assert held("Speed", "Speed", [(0, 255, "Speed pan/tilt fast-slow")]) == 0  # no tracking: the fast end
    assert held("Speed", "Speed", [(0, 255, "Speed, slow -> fast")]) == 255
    turning = [(0, 126, "Effect reversed, fast to slow"), (127, 129, "Effect stops"), (130, 255, "Effect forward")]
    assert held("FX1 Speed", "Speed", turning) == 127
    indexed = [(0, 127, "Rotation 0-360"), (128, 191, "Rotation Forward Fast -> Slow")]
    assert held("Gobo Rotation", "Speed", indexed) == 0
    iris = [(0, 199, "Open -> Closed"), (200, 215, "Closed"), (216, 229, "Opening pulse, fast->slow")]
    assert qlc._classify(_qlc_channel("Iris (MSB)", "Beam", iris)) == {
        "attr": "iris",
        "open": 0,
        "closed": 199,
    }  # played
    aperture = [(0, 127, "Minimum aperture"), (128, 131, "Maximum aperture"), (132, 171, "pulse")]
    assert held("Iris", "Beam", aperture) == 128
    frost = [(0, 99, "No frost->frost (linear)"), (100, 124, "Pulse opening effect (fast->slow)")]
    assert held("Frost", "Beam", frost) == 0
    shutter = [
        (0, 4, "closed"),
        (40, 69, "Pulse opening slow → fast"),
        (200, 250, "Strobe sync all pixels slow → fast"),
        (251, 255, "open"),
    ]
    caps = qlc._caps(_qlc_channel("Shutter", "Shutter", shutter))
    caps[2]["preset"] = caps[3]["preset"] = "ShutterOpen"  # (the library calls the strobe range open too)
    assert qlc._quiet_default(caps, 0) == 253
    assert held("Strobe", "Shutter", [(0, 5, "Strobe open"), (6, 255, "Strobe slow -> fast")]) == 0


def test_a_library_copy_from_before_gets_the_quiet_holds(monkeypatch):
    monkeypatch.setattr(fxlib, "_holds_12", lambda: {"a/b.qxf": {"m": {"1": [216, 0], "2": [242, 0]}}})
    chans = [{"attr": "dimmer"}, {"attr": "iris", "default": 216}, {"attr": "pan_tilt_speed", "default": 242}]
    old = {"qlc": {"key": "a/b.qxf", "converter": 11}, "modes": {"m": chans}}
    fxlib._holds_from_catalogue(old)
    assert [c.get("default") for c in chans] == [None, 0, 0]
    own = [{"attr": "dimmer"}, {"attr": "iris", "default": 216}, {"attr": "pan_tilt_speed", "default": 100}]
    fxlib._holds_from_catalogue({"qlc": {"key": "a/b.qxf", "converter": 11}, "modes": {"m": own}})
    assert [c.get("default") for c in own] == [None, 0, 100]  # set by hand: its own value stays


def test_the_mac_700_profile_on_file_plays_its_iris_open_and_moves_at_full_speed():
    old = {"qlc": {"key": "Martin/Martin-MAC-700-Profile.qxf", "converter": 11}, "modes": {}}
    fresh = shadow.get("qlc:Martin/Martin-MAC-700-Profile.qxf")
    for mode, chans in fresh["modes"].items():  # as converter 11 saved it
        old["modes"][mode] = [
            {"attr": "iris_msb", "default": 216}
            if c["attr"] == "iris"
            else {**c, "default": 242}
            if c["attr"] == "pan_tilt_speed"
            else dict(c)
            for c in chans
        ]
    fxlib._holds_from_catalogue(old)
    for chans in old["modes"].values():  # converter 12: held open, at full speed
        assert {c["attr"]: c["default"] for c in chans if c["attr"] in ("iris_msb", "pan_tilt_speed")} == {
            "iris_msb": 0,
            "pan_tilt_speed": 0,
        }
    fxlib._turning_from_catalogue(old)
    for chans in old["modes"].values():  # converter 13: the iris is played, open at rest
        iris = next(c for c in chans if c["attr"] == "iris")
        assert (iris["open"], iris["closed"]) == (0, 199)
