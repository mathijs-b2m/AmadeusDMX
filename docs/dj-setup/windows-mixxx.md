# Mixxx on Windows

> ⚠️ **Not tested yet on Windows.** The Mixxx mapping and script are the same as on the Mac, where they are
> tested (Mixxx 2.5.6). What is new on Windows is the MIDI port in between, and nobody has run Mixxx for Windows
> with it yet. Try it at home before a gig, and please
> [tell us](https://github.com/mathijs-b2m/AmadeusDMX/issues) how it went, with your Mixxx and Windows versions.

[All DJ software guides](README.md)

## What you need

- Mixxx 2.5 on the same PC as Amadeus DMX, with your tracks in its library.
- A MIDI port called **Amadeus DMX** (step 1 below). On the Mac Amadeus DMX makes one itself; Windows doesn't let
  a program do that, so you make it once.

## How it connects

Mixxx can't send to other programs over the network, but its controller scripts can speak MIDI. A controller
mapping called **Amadeus DMX** sends every deck's position, length, tempo, volume and the crossfader 50 times a
second to the MIDI port **Amadeus DMX**, and Amadeus DMX reads it from there. Nothing leaves the computer.

## Install

### 1. Make the MIDI port (once)

Pick one:

- **loopMIDI** (free, by Tobias Erichsen, from tobias-erichsen.de): install it, open it, type `Amadeus DMX` in
  the *New port-name* box and click **+**. The port exists while loopMIDI runs, so keep it running (it can
  start with Windows). This is the simplest choice.
- **Windows MIDI Services** (Windows 11 24H2 and later, with the MIDI Settings app installed): make a
  *loopback* endpoint called `Amadeus DMX` in MIDI Settings. Depending on your Windows build the loopback part may
  need Microsoft's separate *Windows MIDI Services* tools installed first; if MIDI Settings has no loopbacks,
  use loopMIDI.

The name must be exactly **Amadeus DMX** (Windows may add `1` or `group 1` behind it; that's fine). Check: in
Amadeus DMX, **Settings** (Ctrl+,) **› Integrations › Mixxx** says *MIDI port "Amadeus DMX": ready*. Not there?
Click **Look Again**.

### 2. Let Mixxx make its settings folder (once)

Start Mixxx once and quit it. (Skip this if you have used Mixxx on this PC before.)

### 3. Copy the mapping (once)

In Amadeus DMX: **▶ Start › Start Live Show (Mixxx)**. This copies the Amadeus DMX mapping into
`%LOCALAPPDATA%\Mixxx\controllers`.

### 4. Enable it in Mixxx (once)

1. Start Mixxx (after the port exists: Mixxx looks for MIDI devices only when it starts).
2. **Preferences › Controllers**, choose **Amadeus DMX** in the list on the left.
3. Load the mapping **Amadeus DMX**, tick **Enabled**, click **OK**.

## Play

1. Make sure the **Amadeus DMX** port is there (loopMIDI running) **before** Mixxx starts.
2. In Amadeus DMX: **▶ Start › Start Live Show (Mixxx)**. Unlike on the Mac, this may also be after Mixxx.
3. Load and play tracks. The first time a track is seen it is analysed (a quick plan lights it within seconds,
   the full show follows); after that it is instant.

## Check it works

The status changes from *Waiting for Mixxx* to the track's title once a deck plays. If it keeps waiting:

- **Settings › Integrations › Mixxx**: is the port *ready*? If you made it while Mixxx was running, restart Mixxx.
- Is the **Amadeus DMX** controller **Enabled** in Mixxx, with the Amadeus DMX mapping?
- Is the track in Mixxx's library? Amadeus DMX finds a deck's file there by its exact length.
- From a terminal in the engine folder, `amadeus probe mixxx` shows what arrives.

What you find helps us mark this tested: please [open an issue](https://github.com/mathijs-b2m/AmadeusDMX/issues).

## Fine-tuning

What you hear comes slightly after Mixxx's playhead (its audio buffer, about 10–25 ms). If the lights feel a
hair early, start with `--opt latency=15` (milliseconds) from the command line.

More detail: [DJ software › Mixxx's MIDI port](../dj-software.md#mixxxs-midi-port).
