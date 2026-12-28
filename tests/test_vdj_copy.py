"""A streamed track on VirtualDJ's decks says why no copy of it is coming (the apps' copy icon)."""

import pytest

from amadeus.show import vdj
from amadeus.show.sources import streamed
from amadeus.show.sources.base import Deck


@pytest.mark.parametrize(("on", "copy"), [(False, "off"), (True, "missing")])
def test_no_copy_says_why(monkeypatch, on, copy):
    class NoYtDlp:
        def __init__(self):
            raise ImportError("yt_dlp")

    monkeypatch.setattr(streamed, "enabled", lambda: on)
    monkeypatch.setattr(vdj, "enabled", lambda: on)
    monkeypatch.setattr(vdj, "Fetcher", NoYtDlp)
    s = streamed.Stream("spotify", "abc", "T", "A", "", 200.0)
    ls = vdj.Listener(port=0)
    try:
        ls.streams.named["netsearch://x"] = s
        monkeypatch.setattr(ls.streams, "name", lambda *a: s)
        for _ in range(2):  # every packet, not only the first
            d = Deck(1, "netsearch://x", 1.0, 200.0, True, 120.0, 120.0, 1.0, 0.0)
            ls._streamed(d)
            assert (d.copy, d.stream, d.file) == (copy, "spotify", "")
    finally:
        ls.close()
