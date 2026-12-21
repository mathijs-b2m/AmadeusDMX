# Contributing

Thanks for helping. You don't need to write code to help: testing on a real rig is the most valuable
contribution right now. See [Beta testing and feedback](README.md#beta-testing-and-feedback) for how to send a
beta report, a bug or an idea through GitHub Issues.

For code, a few things make reviews quick.

## License

Amadeus DMX is under the PolyForm Shield License 1.0.0 (`LICENSE`). By sending a contribution you agree that it
is licensed under those terms, and that the maintainer may also license it under other terms. Don't add GPL or
other copyleft code or packages to what the apps ship: it can't be combined with this license.

## Set up

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev,openai]"
.venv/bin/pytest -q -n auto    # one worker per core (pytest-xdist): a few minutes; without -n, a lot longer
.venv/bin/ruff check amadeus tests && .venv/bin/ruff format amadeus tests
```

The Mac app: `cd mac && swift build` (Xcode 26, macOS 26). See `mac/README.md`.

The Windows app: `cd windows && ./build.ps1` (Windows 10 22H2 or 11, .NET 10 SDK). Its views are built in C#
without XAML, so it also compiles on a Mac; see `windows/README.md` and `windows/PORTING.md`. The Swift code is
the spec: a change to what an app shows belongs in both.

## How the code is laid out

`docs/architecture.md` has the map, and `docs/how-it-works.md` the musical and technical story behind it: which package does what, and which way the dependencies go
(`cli → show → engine → rig/library`, never back). Put new code where its neighbours are; a module
that grows past a few hundred lines usually wants to be split by concern.

## The golden test

`tests/test_golden.py` renders every set in `tests/sets/` against a synthetic track and compares a hash
of all the DMX it would send. It must stay green for refactors. If you change what the lights do on
purpose, check the difference is what you meant (which fixtures, which frames), then record it:

```bash
.venv/bin/python tests/golden_tool.py            # which sets differ
.venv/bin/python tests/golden_tool.py --update   # after a deliberate change
```

and say so in the pull request.

## Safety-related changes

Anything touching flashes and strobes (`engine/looks.py`, `safety.max_flash_hz`), lasers
(`engine/lasers.py`, the laser guard) or eye safety needs a test that shows the limit still holds
(see `tests/test_laser_guard.py`). The software guards are a second line of defence, never the only one.

## Style

- Code that reads like its neighbours: small functions, names that say what things are, comments that
  explain *why* (the musical or physical reason), not what the next line does.
- Python: ruff (config in `pyproject.toml`), type hints on public functions.
- Swift: one view per file, grouped by feature. C# on Windows: the same files and names as the Swift it ports.
- Fixture definitions: say where the DMX table came from in `"source"`, and mark guessed values as
  unverified.
