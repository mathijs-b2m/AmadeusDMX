# Notes for coding agents (Claude Code, Codex, …)

CLAUDE.md points here: this file is for every agent working in this repository.

## Release notes: every release has them

The apps show `release-notes/whats-new.md` in their What's New window the first time they start after an
update, and the release puts the same text on the GitHub release (`tools/release_notes.py`). People read it:
keep it right.

**When you merge a change people will notice** (a feature, a fix, a changed look or wording), add a line to the
`## Unreleased` part, in English and under `### Español` in Latin American Spanish (tú). Leave out what users
never see (tests, refactoring, CI, docs for developers).

**Before you tag a release** (`git tag vX.Y.Z`):

1. Read the merges since the previous tag (`git log --first-parent --format=%s <previous-tag>..HEAD`) and check
   that `## Unreleased` covers every one people will notice. Add what is missing, in both languages.
2. Rename `## Unreleased` to `## X.Y.Z` (the tag without the `v`). Leave no empty `## Unreleased` behind (every
   part needs a `- ` line, a test checks it): the next merge worth a line adds a new one at the top.
3. Commit that ("Release notes for X.Y.Z"), then tag that commit and push it with the tag.

A tag without notes still releases: CI then makes them from the merge commit messages, which read like a
changelog for developers. Don't rely on it.

How to write the lines (also at the top of the file):

- One line per change, `- `, written for the people who use the app: what they see or can do now, not how it
  was built. Name things as the app names them (*Clean Stage*, *Test Bench*). `**Bold**` a feature's name,
  `*italic*` a button or menu item.
- Start a line with `**Mac:**` or `**Windows:**` when it is true on that system only: the other app leaves it out.
- The Spanish uses the words the Windows app uses (`windows/AmadeusKit/Strings/es-419.json`).
