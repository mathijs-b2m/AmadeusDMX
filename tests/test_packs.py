"""The light genre pack, and downloads that work on a PC that never met the server's certificate authority."""

import io
import ssl
import sys

import pytest

from amadeus import net
from amadeus.audio import instruments
from amadeus.cli import packs


def test_the_genre_pack_is_only_the_models(monkeypatch, tmp_path):
    monkeypatch.setattr(instruments, "MODELS", tmp_path)
    monkeypatch.setattr(packs.importlib.util, "find_spec", lambda name: object())
    monkeypatch.setattr(packs, "_pip", lambda *a: pytest.fail("onnxruntime comes with the apps: nothing for pip to do"))
    got = []
    monkeypatch.setattr(net, "download", lambda url, dest, timeout=60: (got.append(url), dest.write_bytes(b"x")))
    packs.install("genre")
    assert len(got) == 4 and all(u.startswith("https://") for u in got)


def test_a_failed_download_says_why(monkeypatch, tmp_path):
    monkeypatch.setattr(instruments, "MODELS", tmp_path)
    monkeypatch.setattr(packs, "_pip", lambda *a: None)

    def refuse(url, dest, timeout=60):
        raise OSError("certificate verify failed")

    monkeypatch.setattr(net, "download", refuse)
    with pytest.raises(SystemExit, match="Could not download the models: certificate verify failed"):
        packs.install("instruments")


class Answer(io.BytesIO):
    headers = {"Content-Length": "10"}


def test_half_a_download_leaves_nothing(monkeypatch, tmp_path):
    monkeypatch.setattr(net, "urlopen", lambda url, timeout=60: Answer(b"12345"))
    with pytest.raises(OSError, match="halfway"):
        net.download("https://x/m.onnx", tmp_path / "m.onnx")
    assert not list(tmp_path.iterdir())
    monkeypatch.setattr(net, "urlopen", lambda url, timeout=60: Answer(b"1234567890"))
    net.download("https://x/m.onnx", tmp_path / "m.onnx")
    assert (tmp_path / "m.onnx").read_bytes() == b"1234567890"


def test_the_system_judges_certificates(monkeypatch):
    truststore = pytest.importorskip("truststore")
    c = net.context()
    assert isinstance(c, truststore.SSLContext) and c.verify_mode == ssl.CERT_REQUIRED and c.check_hostname
    monkeypatch.setitem(sys.modules, "truststore", None)
    assert net.context().verify_mode == ssl.CERT_REQUIRED  # never without a check
