# Mixxx on macOS

> ✅ **Tested** with Mixxx 2.5.6 on macOS: Amadeus DMX reads 51 positions a second, at most 13 ms from Mixxx's
> own playhead.

[All DJ software guides](README.md)

## What you need

- Mixxx 2.5 on the same Mac as Amadeus DMX.
- Your tracks in Mixxx's library: Amadeus DMX finds a deck's file there.

## How it connects

Mixxx can't send to other programs over the network, but its controller scripts can speak MIDI. When the live
show starts, Amadeus DMX makes a virtual MIDI device called **Amadeus DMX** and copies a controller mapping of the
same name into Mixxx's controllers folder. With that mapping enabled, Mixxx sends every deck's position, length,
tempo, volume and the crossfader 50 times a second. Nothing leaves the computer.

## Install

1. Start Mixxx **once** and quit it, so it has made its settings folder. (Skip this if you have used Mixxx on
   this Mac before.)
2. In Amadeus DMX: **▶ Start › Start Live Show (Mixxx)**. This makes the MIDI device and copies the mapping.
3. **Now** start Mixxx. (Mixxx looks for MIDI devices only when it starts: if it was already running, quit and
   start it again.)
4. In Mixxx: **Preferences › Controllers**, choose **Amadeus DMX** in the list on the left.
5. Load the mapping **Amadeus DMX**, tick **Enabled**, click **OK**. Mixxx remembers it, so this is once.

## Play

Every time, in this order:

1. In Amadeus DMX: **▶ Start › Start Live Show (Mixxx)**.
2. Start Mixxx.
3. Load and play tracks. The first time a track is seen it is analysed (a quick plan lights it within seconds,
   the full show follows); after that it is instant.

**Want to start Mixxx first?** Switch on macOS's own MIDI bus once: open **Audio MIDI Setup**, **Window › Show
MIDI Studio**, double-click **IAC Driver**, tick **Device is online**. Then start the show from a terminal with
`amadeus live --source mixxx --opt port="IAC Driver Bus 1" --dmx`, and pick the IAC bus as the controller in
Mixxx. The order no longer matters.

## Check it works

The toolbar changes from *Waiting for Mixxx* to the track's title once a deck plays. If it keeps waiting:

- Was Mixxx started **after** the show? If not, quit Mixxx and start it again.
- Is the **Amadeus DMX** controller **Enabled** in Mixxx's Preferences, with the Amadeus DMX mapping?
- Is the track in Mixxx's library? A Mixxx script can't read a track's title or file, so Amadeus DMX finds it in
  the library by its exact length.
- From a terminal in the engine folder, `amadeus probe mixxx` shows what arrives.

## Fine-tuning

What you hear comes slightly after Mixxx's playhead (its audio buffer, about 10–25 ms). If the lights feel a
hair early, start with `--opt latency=15` (milliseconds) from the command line.

More detail: [DJ software › Mixxx](../dj-software.md#mixxx).
