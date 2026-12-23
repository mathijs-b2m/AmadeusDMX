"""The 3D stage gets every head's direction worked out at once (geometry.Aims): the same as one by one."""

import numpy as np

from amadeus.library import fixtures as fxlib
from amadeus.rig import geometry


def test_all_heads_at_once_aim_as_one_by_one():
    head = fxlib.get("beamz/fuze75s-spot")
    heads = [
        (
            {"mount": mount, "rot_deg": rot, "pan_invert": inv, "tilt_invert": not inv, "mount_roll_deg": roll, **home},
            head,
        )
        for mount in ("stand", "hang")
        for rot in (0.0, 35.0, 180.0)
        for inv in (False, True)
        for roll in (0.0, 90.0, 270.0)
        for home in ({}, {"pan_home_deg": 100.0, "tilt_home_deg": 90.0})
    ]
    rng = np.random.default_rng(1)
    pan, tilt = rng.random(len(heads)), rng.random(len(heads))
    want = [geometry.fk(fx, d, p, t) for (fx, d), p, t in zip(heads, pan, tilt, strict=True)]
    assert np.allclose(geometry.Aims(heads)(pan, tilt), want, atol=1e-12)
    assert geometry.Aims([])([], []).shape == (0, 3)
