# djay Pro 5 on Windows

> ⚠️ **Not tested yet on Windows.** The integration reads djay's window through Windows UI Automation (what
> Narrator reads), looking for the same deck labels djay Pro 5 shows on the Mac, where it is tested. Nobody has
> run it with djay Pro 5 for Windows yet, and it only works if djay for Windows labels its decks the way the Mac
> version does. **djay Pro 6 for Windows does not** (it is followed through its OSC output instead,
> [see its guide](windows-djay-pro-6.md)), so be prepared for djay 5 not to either. Try it at home before a gig, and please
> [tell us](https://github.com/mathijs-b2m/AmadeusDMX/issues) what you find, with your djay and Windows versions.

[All DJ software guides](README.md)

## What you need

- djay Pro 5 for Windows on the same PC as Amadeus DMX.
- No permission to give: Windows lets a program read another program's window when both run as the same user.
  (Don't run djay as administrator: then Amadeus DMX can't read it.)

## How it connects

djay Pro has no plugin interface or API. Amadeus DMX **reads** the labels of djay's deck controls (title,
artist, elapsed time, play button, tempo, volume, crossfader) through UI Automation. It never clicks, types or
changes anything in djay, and reads no other window. With **Ableton Link** on in djay and a deck on **SYNC**, the
beat timing comes from Link. Nothing leaves the computer.

## Install

Nothing to install in djay.

1. Start djay Pro.
2. Optional, for the tightest timing: switch on **Ableton Link** in djay's settings and press **SYNC** on the
   decks you play.

## Play

1. In Amadeus DMX: **▶ Start › Start Live Show (djay Pro)**.
2. Load a track in djay. Keep djay's decks visible in its window.
3. Mix as usual.

## Check it works

The status changes from *Waiting for djay Pro* to the track's title once a deck has a track. If Amadeus DMX
says djay's window shows no deck controls it knows, this djay version labels its decks differently from the Mac:
the integration can't follow it (nothing else happens, the show just waits).

- From a terminal in the engine folder, `amadeus probe djay` shows what Amadeus DMX reads from djay's window.

Either way, what you find helps us: please [open an issue](https://github.com/mathijs-b2m/AmadeusDMX/issues) with
your djay version and what `amadeus probe djay` showed.

## If it doesn't work

- Run djay on a Mac, where it is tested, or put the DJ on a Mac laptop with Amadeus Link
  ([DJ on another computer](README.md#dj-on-another-computer)).
- Or use VirtualDJ or Mixxx on this PC.

## Optional

- **Spotify tracks in djay:** see [Streamed tracks](README.md#streamed-tracks-spotify). Off by default.

More detail: [DJ software › djay Pro for Windows](../dj-software.md#djay-pro-for-windows-and-ui-automation).
