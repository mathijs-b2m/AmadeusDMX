"""A lamp behind a mechanical dimmer plays fewer hits, each in full (amadeus/timecode/lamplight.py)."""

import numpy as np

from amadeus.timecode import lamplight

RED = (1.0, 0.0, 0.0)


def hits(ts, impacts=()):
    return [(float(t), 1.0, 0.05, 0.05, RED, k in impacts) for k, t in enumerate(ts)]


def test_quick_notes_become_fewer_and_longer_ones():
    got = lamplight.played(hits(np.arange(40) * 0.1))
    at = np.array([e[0] for e in got])
    assert np.diff(at).min() >= lamplight.GAP_S - 1e-6 and len(at) >= 13
    for e, nxt in zip(got, got[1:]):
        assert e[2] >= lamplight.ON_S and e[0] + e[2] + e[3] <= nxt[0] - lamplight.OFF_S + 1e-6


def test_slow_hits_stay_where_they_are():
    ts = [0.0, 0.5, 1.0, 1.3, 2.0]
    got = lamplight.played(hits(ts))
    assert [e[0] for e in got] == ts and all(e[2] == lamplight.ON_S and e[3] == 0.05 for e in got)
    assert lamplight.played([]) == []


def test_an_impact_goes_before_the_note_just_ahead_of_it():
    assert [e[0] for e in lamplight.played(hits([0.0, 1.0, 1.1], impacts={2}))] == [0.0, 1.1]
    assert [e[0] for e in lamplight.played(hits([0.0, 0.3, 0.4], impacts={2}))] == [0.0, 0.4]
