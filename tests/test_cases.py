"""Flight cases: a road case on the floor as a riser for one or two fixtures standing on its lid."""

from amadeus.rig import automount, hangsheet
from amadeus.rig import trusses as T


def test_case_kind():
    c = T.case("case1", 1.5, -0.5)
    assert T.is_case(c) and not T.is_stand(c) and not T.is_loop(c) and not T.is_scaffold(c)
    assert not T.is_case({"id": "t", "type": "quatro", "length_m": 2, "x_m": 1, "y_m": 0, "z_m": 3})
    assert T.light_aim(T.case("c", 3.0, 2.0)) is None  # in front of the stage: still no aim down


def test_fixture_stands_on_the_lid():
    c = T.case("case1", 2.0, -0.5, length=1.0, height=0.7)
    f = T.place({"id": "h"}, c, 0.0, 4.0, "under")  # any side asked: on top
    assert f["truss_side"] == "top" and f["mount"] == "stand" and f["truss"] == "case1"
    assert f["z_m"] == 1.0 and f["x"] == 0.5 and f["y_m"] == -0.5
    f = T.place({"id": "h"}, c, 3.0, 4.0)  # never off its end
    assert abs(f["truss_pos_m"]) <= 0.5


def test_case_spots():
    c = T.case("c", 2.0, 0.0, length=1.0)
    assert T.case_spot(c, 0.05) == 0.0
    assert T.case_spot(c, 0.4) == 0.25
    assert T.case_spot(c, 0.1, [0.25]) == -0.25
    assert T.case_spot(c, -0.3, [0.0]) == -0.25


def _merged(fixtures, trusses):
    return {"stage": {"width_m": 6.0, "ceiling_m": 4.0, "room_depth_m": 8.0}, "trusses": trusses, "fixtures": fixtures}


def _head(model: str, k: int) -> dict:
    return {"id": f"h{k}", "fixture": model, "mode": "", "universe": 0, "address": 1 + 20 * k}


def test_automount_two_on_each_case():
    model = "claypaky/sharpy"
    cases = [T.case("caseL", 1.0, -0.5), T.case("caseR", 5.0, -0.5)]
    out = automount.automount(_merged([_head(model, k) for k in range(4)], cases))
    on = {}
    for p in out.values():
        on.setdefault(p.get("truss"), []).append(p["truss_pos_m"])
    assert sorted(on) == ["caseL", "caseR"]
    assert all(sorted(v) == [-0.25, 0.25] for v in on.values())


def test_hang_sheet_names_it():
    merged = _merged(
        [
            {
                "id": "h1",
                "fixture": "cameo/flat-pro-18",
                "truss": "case1",
                "truss_pos_m": 0,
                "truss_side": "top",
                "x": 0.25,
                "y_m": -0.5,
                "z_m": 1.0,
                "mount": "stand",
            }
        ],
        [T.case("case1", 1.5, -0.5)],
    )
    page = hangsheet.html(merged)
    assert "flight case 1.0 × 0.6 m" in page and "<polygon" in page
