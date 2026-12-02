"""POST /api/rig without the set's fixtures (a client that never read the set) is refused, not a KeyError."""

from types import SimpleNamespace

from amadeus.web import rig as web_rig


class _Show:
    def save(self, rig):  # never reached: nothing is saved
        raise AssertionError("saved a set without fixtures")


def _req(body, **query):
    return SimpleNamespace(body=lambda: body, query=query, show=_Show())


def test_dmx_block_alone_is_refused():
    out = web_rig.save_rig(_req({"dmx": {"1": {"device": "usb", "output": 1}}}, rig="home", set="mine"))
    assert out["saved"] is False
    assert out["problems"]


def test_set_only_without_fixtures_is_refused():
    out = web_rig.save_rig(_req({"dmx": {}}, set="mine", setonly="1"))
    assert out["saved"] is False
    assert out["problems"]
