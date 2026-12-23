"""Whether OpenAI still takes the key. A key that expired, or ran out of credit, never stops a show (the rules take
over), so without this nobody would know: the refusal is kept here and the apps show `problem()` as a warning.
Credit can be added while the engine runs, with the same key: a refusal is tried again after RETRY_S, and the first
answer OpenAI gives clears it."""

from __future__ import annotations

import os
import time

REJECTED = (
    "OpenAI no longer accepts your API key: it expired, was revoked or is wrong. Tracks without an AI plan get the "
    "rule-based show. Enter a new key in Settings › Director."
)
NO_CREDIT = (
    "Your OpenAI API key is out of credit. Tracks without an AI plan get the rule-based show. Add credit at OpenAI, "
    "or enter another key in Settings › Director."
)

NO_KEY = (
    "This set's decision model is OpenAI, but there is no API key on this computer: the rule-based director lights "
    "the tracks. Enter a key, or choose the rule-based director, in Settings › Director."
)

RETRY_S = 120.0  # a refused key is asked again this much later: credit added, or the key fixed at OpenAI
CREDIT_WORDS = ("quota", "credit", "billing")

_problem: str | None = None
_refused_at = 0.0  # time.monotonic() of the last refusal
_checked = False


def classify(e: BaseException) -> str | None:
    """The warning for this error from OpenAI, None when it says nothing about the key (a timeout, an outage)."""
    status = getattr(e, "status_code", None)
    if status == 401:
        return REJECTED
    if status == 402:
        return NO_CREDIT
    if status in (400, 403, 429):  # out of credit, whichever way an endpoint words it; a plain rate limit isn't
        said = " ".join(str(getattr(e, k, None) or "") for k in ("code", "type", "message")).lower()
        if any(w in said for w in CREDIT_WORDS):
            return NO_CREDIT
    return None


def note(e: BaseException) -> bool:
    """Keep what this error says about the key. True if it was about the key."""
    global _problem, _refused_at
    found = classify(e)
    if found:
        _refused_at = time.monotonic()
        if found != _problem:
            _problem = found
            print(f"  ⚠ {found}", flush=True)
    return found is not None


def missing() -> bool:
    """Is there no key at all? (An empty one is none.)"""
    return not os.environ.get("OPENAI_API_KEY", "").strip()


def note_missing():
    """OpenAI is chosen, without a key: the apps say so (once in the log), and the rules light the tracks."""
    global _problem
    if _problem != NO_KEY:
        _problem = NO_KEY
        print(f"  ⚠ {NO_KEY}", flush=True)


def not_needed():
    """Another decision model was chosen: no key isn't a problem any more."""
    global _problem
    if _problem == NO_KEY:
        _problem = None


def answered():
    """OpenAI answered: the key works (again), the warning goes."""
    global _problem
    if _problem is not None:
        _problem = None
        print("  ✓ OpenAI takes the key again: the AI plans the tracks", flush=True)


def may_ask() -> bool:
    """Ask OpenAI? Not without a key, nor while a refusal is fresh (not once more for every phrase); after RETRY_S
    once more."""
    if missing():
        return False
    return _problem in (None, NO_KEY) or time.monotonic() - _refused_at >= RETRY_S


def problem() -> str | None:
    return _problem


def stood_in(plan: list, director: str = "openai") -> bool:
    """Did the rules decide phrases of this model's plan? Only when the model failed to answer (the key refused,
    no network, an outage): such a plan is never kept, or played, as the model's."""
    model = director.split(":", 1)[0]  # "openai", "ollama:nimble" → "ollama"
    return any(not d.source.startswith(model) for d in plan)


def check() -> str | None:
    """Ask OpenAI once per process whether it takes the key (lists the models, nothing more), so the warning comes
    before the show needs the key. Not reachable: no warning, the key may be fine."""
    global _checked
    if not _checked and _problem is None and os.environ.get("OPENAI_API_KEY"):
        from openai import OpenAI

        try:
            OpenAI(timeout=10, max_retries=0).models.list()
            _checked = True
        except Exception as e:  # noqa: BLE001 - only what it says about the key counts
            _checked = note(e)
    return _problem
