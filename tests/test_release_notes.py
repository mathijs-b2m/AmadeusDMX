"""tools/release_notes.py: a release always has a What's New part, from the file or from its merges."""

import importlib.util
from pathlib import Path

_TOOL = Path(__file__).parent.parent / "tools" / "release_notes.py"
_spec = importlib.util.spec_from_file_location("release_notes", _TOOL)
rn = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rn)

FILE = """# What's new

<!-- how -->

## Unreleased

- New thing

### Español

- Cosa nueva

## 1.11.0

- Old thing
"""


def test_unreleased_takes_the_version():
    out = rn.prepare(FILE, "1.12.0")
    assert rn.part(out, "1.12.0").startswith("- New thing")
    assert rn.part(out, "Unreleased") is None
    assert rn.part(out, "1.11.0") == "- Old thing"


def test_a_version_with_its_own_part_is_left_alone():
    assert rn.prepare(FILE, "1.11.0") == FILE


def test_no_notes_are_made_from_merges():
    text = FILE.replace("## Unreleased", "## 1.11.5")
    out = rn.prepare(text, "1.12.0", ["Quit guard asks first", "Show Cam"])
    assert rn.parts(out)[0] == ("1.12.0", "- Quit guard asks first\n- Show Cam")
    assert rn.part(out, "1.11.5").startswith("- New thing")


def test_merge_subjects():
    assert rn.changes_from_subjects(
        [
            "Merge feature/quit-guard: ask before quitting during a show (Mac + Windows)",
            "Merge branch 'fix/x' into main: the wall no longer flickers.",
            "Merge fix/no-words",
            "Lint",
        ]
    ) == ["Ask before quitting during a show (Mac + Windows)", "The wall no longer flickers"]


def test_body_has_both_languages():
    out = rn.body(rn.prepare(FILE, "1.12.0"), "1.12.0")
    assert out.startswith("## What's new in 1.12.0\n\n- New thing\n")
    assert "### Novedades en 1.12.0\n\n- Cosa nueva" in out


def test_the_real_file_parses():
    text = rn.NOTES.read_text(encoding="utf-8")
    assert rn.parts(text), "release-notes/whats-new.md has no ## parts"
    for heading, body in rn.parts(text):
        assert heading == rn.UNRELEASED or all(p.isdigit() for p in heading.split(".")), heading
        assert any(line.startswith("- ") for line in body.splitlines()), heading
