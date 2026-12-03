# djay Pro 6 on Windows

> ❌ **Does not work yet.** We tested djay Pro 6.0 for Windows (Microsoft Store) on 1 December 2026: its window
> gives Windows UI Automation almost nothing to read. There are no deck numbers, no title or artist, no clock
> value, no play, tempo or crossfader values, only button names. So Amadeus DMX can't tell where a deck is,
> and the lights can't follow djay Pro 6 on Windows today.

[All DJ software guides](README.md)

## What to use instead, today

- **djay Pro 6 on a Mac**, where it is tested: [djay Pro 6 on macOS](mac-djay-pro-6.md). The DJ can play on a Mac
  laptop with Amadeus Link while the lights run on this PC ([DJ on another computer](README.md#dj-on-another-computer)).
- **VirtualDJ** or **Mixxx** on this PC: [VirtualDJ on Windows](windows-virtualdj.md),
  [Mixxx on Windows](windows-mixxx.md).

## What's coming

djay Pro 6 can send its decks out over **OSC** (in djay's Advanced settings; a Pro feature). We have read that
output on the Mac: the position 50 times a second, the beat, the track's title, artist and length. An
integration that follows djay through OSC is being built; it should work the same on Windows. When it is in a
release, this guide will say how to set it up, and whether it has been tested on Windows.

## If you want to try anyway

If you start **▶ Start › Start Live Show (djay Pro)** with djay Pro 6 for Windows, Amadeus DMX says djay's
window shows no deck controls it knows, and the show waits. Nothing in djay is changed. If your djay 6 for
Windows *does* get followed, we'd love to hear it: please
[open an issue](https://github.com/mathijs-b2m/AmadeusDMX/issues) with your djay version and what
`amadeus probe djay` showed.

More detail: [DJ software › djay Pro for Windows](../dj-software.md#djay-pro-for-windows-and-ui-automation).
