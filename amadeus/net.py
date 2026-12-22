"""Downloads over https, checked by the computer's own certificate rules.

Python on Windows only trusts the certificate authorities that happen to be in Windows' store already, and Windows
adds most of them the first time one of its own programs meets one: the instrument models' server (HARICA) failed with
CERTIFICATE_VERIFY_FAILED on a fresh PC. truststore (it comes with the OpenAI package) asks the system itself."""

from __future__ import annotations

import shutil
import ssl
import urllib.request
from pathlib import Path


def context() -> ssl.SSLContext:
    try:
        import truststore
    except ImportError:  # (an engine without the OpenAI package)
        return ssl.create_default_context()
    return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)


def urlopen(url, timeout: float = 60):
    return urllib.request.urlopen(url, timeout=timeout, context=context())


def download(url: str, dest: Path, timeout: float = 60) -> None:
    """A file, whole or not at all: a connection that drops never leaves half of one behind."""
    part = dest.with_name(dest.name + ".part")
    try:
        with urlopen(url, timeout) as r, open(part, "wb") as f:
            shutil.copyfileobj(r, f)
            size = r.headers.get("Content-Length")
        if size and part.stat().st_size != int(size):
            raise OSError(f"{dest.name}: the download stopped halfway")
        part.replace(dest)
    finally:
        part.unlink(missing_ok=True)
