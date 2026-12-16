# VirtualDJ on macOS

> ✅ **Tested** with VirtualDJ 8.5 on macOS, live on a real rig. The position comes straight from VirtualDJ, so
> it is exact.

[All DJ software guides](README.md)

## What you need

- VirtualDJ 8 on the same Mac as Amadeus DMX.
- A Mac with Apple silicon (M1 or later): the plugin is built for it.

## How it connects

A small plugin, **AmadeusLink**, runs inside VirtualDJ as a master effect. It doesn't change the sound: it sends
every deck's track, position, tempo and volume to Amadeus DMX on this Mac (UDP port 9123, never leaves the
computer).

## Install

1. **Quit VirtualDJ.**
2. In Amadeus DMX open **Settings › Integrations › VirtualDJ** and click **Install Plugin**.
   The status turns to *Installed*. (It copies `AmadeusLink.bundle` into
   `~/Library/Application Support/VirtualDJ/PluginsMacArm/SoundEffect/`.)
3. Start VirtualDJ.
4. In VirtualDJ's effects, find **AmadeusLink** and put it on the **master** (the master effect slot, not a
   deck's). Switch it on. VirtualDJ remembers it, so this is once.

After an Amadeus DMX update the status may say *Outdated*: click **Update Plugin** and restart VirtualDJ.

## Play

1. In Amadeus DMX: **▶ Start › Start Live Show (VirtualDJ)**.
2. Load a track in VirtualDJ. The first time a track is seen it is analysed (a quick plan lights it within
   seconds, the full show follows); after that it is instant. Loading the next track on the cue deck gives
   Amadeus DMX time to prepare it before you mix it in.
3. Mix as usual. The lights follow the deck you can hear, crossfades and all.

## Check it works

The status in the toolbar changes from *Waiting for VirtualDJ* to the track's title as soon as a deck has a
track. If it keeps waiting:

- Is AmadeusLink on the **master**, and switched on? A deck effect only sees that deck.
- Restarted VirtualDJ after installing? It reads its plugins only when it starts.
- From a terminal in the engine folder, `amadeus probe vdj` shows what arrives from the plugin.

## Optional

- **Streamed tracks** (Spotify and other services in VirtualDJ): see
  [Streamed tracks](README.md#streamed-tracks-spotify). Off by default.
- **DJ on a separate laptop:** install Amadeus Link there instead; it installs this plugin itself. See
  [DJ on another computer](README.md#dj-on-another-computer).

More detail: [DJ software › VirtualDJ](../dj-software.md#virtualdj), [protocols](../protocols.md).
