"""The release notes: release-notes/whats-new.md, shown by the apps' What's New window and on the GitHub release.

    python tools/release_notes.py prepare 1.12.0      # gives 1.12.0 its part in whats-new.md (the build bundles it)
    python tools/release_notes.py body 1.12.0 [extra]  # the GitHub release text: that part, then `extra` (a file)

A version gets the `## Unreleased` part when it has none of its own; with neither, a part is made from the merge
commits since the previous release (`Merge feature/x: what it does` → `What it does`), so a release made without
writing notes still says what changed. `prepare` writes the file in the checkout (CI): the repository keeps
`## Unreleased` until someone renames it.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NOTES = ROOT / "release-notes" / "whats-new.md"
UNRELEASED = "Unreleased"
_HEADING = re.compile(r"^## +(.+?) *$")


def parts(text: str) -> list[tuple[str, str]]:
    """The file's `## …` parts in order: (heading, the text under it)."""
    out: list[tuple[str, list[str]]] = []
    for line in text.splitlines():
        m = _HEADING.match(line)
        if m:
            out.append((m.group(1), []))
        elif out:
            out[-1][1].append(line)
    return [(h, "\n".join(body).strip("\n")) for h, body in out]


def part(text: str, version: str) -> str | None:
    """The text under `## version`, None when the file has no such part."""
    return next((body for h, body in parts(text) if h == version), None)


def merged_changes(repo: Path = ROOT) -> list[str]:
    """What the merges since the previous release did, newest first, from their commit subjects."""

    def git(*args: str) -> str:
        return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=False).stdout

    previous = next(iter(git("tag", "--merged", "HEAD^", "--sort=-v:refname", "--list", "v*").split()), None)
    span = f"{previous}..HEAD" if previous else "HEAD"
    return changes_from_subjects(git("log", "--first-parent", "--format=%s", span).splitlines())


def changes_from_subjects(subjects: list[str]) -> list[str]:
    """`Merge feature/x: what it does` → `What it does`; merges without a description and other commits are left out."""
    out = []
    for s in subjects:
        m = re.match(r"^Merge (?:branch )?'?[\w./-]+'?(?: into [\w./-]+)?: *(.+)$", s.strip())
        if m:
            what = m.group(1).rstrip(".")
            out.append(what[0].upper() + what[1:])
    return out


def prepare(text: str, version: str, made: list[str] | None = None) -> str:
    """The file with a part for `version`: its own, the Unreleased part renamed, or one made from `made`."""
    if part(text, version) is not None:
        return text
    if part(text, UNRELEASED) is not None:
        return re.sub(rf"^## +{UNRELEASED} *$", f"## {version}", text, count=1, flags=re.M)
    lines = "\n".join(f"- {c}" for c in (made or [])) or "- Small fixes and improvements."
    new = f"## {version}\n\n{lines}\n\n"
    first = re.search(r"^## ", text, flags=re.M)
    return text[: first.start()] + new + text[first.start() :] if first else text.rstrip("\n") + "\n\n" + new


def body(text: str, version: str) -> str:
    """The GitHub release's notes for `version`: its English part as "What's new", its Spanish one after."""
    p = part(text, version) or ""
    english, _, spanish = p.partition("### Español")
    out = f"## What's new in {version}\n\n{english.strip()}\n"
    if spanish.strip():
        out += f"\n### Novedades en {version}\n\n{spanish.strip()}\n"
    return out


def main(argv: list[str]) -> int:
    if len(argv) < 2 or argv[0] not in ("prepare", "body"):
        print(__doc__, file=sys.stderr)
        return 2
    command, version = argv[0], argv[1].removeprefix("v")
    text = NOTES.read_text(encoding="utf-8")
    made = None if part(text, version) is not None or part(text, UNRELEASED) is not None else merged_changes()
    text = prepare(text, version, made)
    if command == "prepare":
        NOTES.write_text(text, encoding="utf-8")
        if made is not None:
            print(
                f"::warning::No release notes for {version} in release-notes/whats-new.md: made from {len(made)} merges"
            )
        return 0
    out = body(text, version)
    if len(argv) > 2:
        out += "\n" + Path(argv[2]).read_text(encoding="utf-8")
    sys.stdout.write(out)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
