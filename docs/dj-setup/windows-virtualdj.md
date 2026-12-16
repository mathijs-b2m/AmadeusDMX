# VirtualDJ on Windows

> ⚠️ **Not tested yet on Windows.** The plugin is built for Windows from the same code as the Mac plugin, which
> is tested live on a real rig. Nobody has run it in VirtualDJ for Windows yet. Try it at home before a gig, and
> please [tell us](https://github.com/mathijs-b2m/AmadeusDMX/issues) how it went, with your VirtualDJ and
> Windows versions.

[All DJ software guides](README.md)

## What you need

- VirtualDJ 8, 64-bit, on the same PC as Amadeus DMX.
- Windows 10 or 11, 64-bit.

## How it connects

A small plugin, **AmadeusLink**, runs inside VirtualDJ as a master effect. It doesn't change the sound: it sends
every deck's track, position, tempo and volume to Amadeus DMX on this PC (UDP port 9123 on 127.0.0.1, never
leaves the computer).

## Install

1. **Quit VirtualDJ.**
2. In Amadeus DMX open **Settings** (Ctrl+,) **› Integrations › VirtualDJ** and click **Install Plugin**.
   The status turns to *Installed*. (It copies `AmadeusLink.dll` into
   `Documents\VirtualDJ\Plugins64\SoundEffect`.)
3. Start VirtualDJ.
4. In VirtualDJ's effects, find **AmadeusLink** and put it on the **master** (the master effect slot, not a
   deck's). Switch it on. VirtualDJ remembers it, so this is once.

After an Amadeus DMX update the status may say *Outdated*: click **Update Plugin** and restart VirtualDJ.

## Play

1. In Amadeus DMX: **▶ Start › Start Live Show (VirtualDJ)**.
2. Load a track in VirtualDJ. The first time a track is seen it is analysed (a quick plan lights it within
   seconds, the full show follows); after that it is instant.
3. Mix as usual.

## Check it works

The status changes from *Waiting for VirtualDJ* to the track's title as soon as a deck has a track. If it keeps
waiting:

- Is AmadeusLink on the **master**, and switched on? Restarted VirtualDJ after installing?
- Does VirtualDJ keep its files somewhere other than `Documents\VirtualDJ`? Check that `AmadeusLink.dll` is in
  `Plugins64\SoundEffect` inside VirtualDJ's own folder; if not, copy it there from Amadeus DMX's program folder
  (`engine\vdj\build\AmadeusLink.dll`, or `vdj\AmadeusLink.dll`).
- From a terminal in the engine folder, `amadeus probe vdj` shows what arrives from the plugin.

What you find helps us mark this tested: please [open an issue](https://github.com/mathijs-b2m/AmadeusDMX/issues).

## Optional

- **Streamed tracks** (Spotify and other services in VirtualDJ): see
  [Streamed tracks](README.md#streamed-tracks-spotify). Off by default.
- **DJ on a separate laptop:** install Amadeus Link there; its **Install** button puts this plugin into
  VirtualDJ there. See [DJ on another computer](README.md#dj-on-another-computer).

More detail: [DJ software › On Windows](../dj-software.md#on-windows).
