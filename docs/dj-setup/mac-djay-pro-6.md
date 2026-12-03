# djay Pro 6 on macOS

> ✅ **Tested** with djay Pro 6.0 on macOS: Amadeus DMX reads djay 6's new deck clock, elapsed or remaining.
> It is read the same way as djay Pro 5, whose timing we measured: within 6 ms of the beat on SYNC with Ableton
> Link, typically 12–17 ms without. djay 6's own timing hasn't been measured separately yet.

[All DJ software guides](README.md) · Using djay Pro 5? [See its guide](mac-djay-pro-5.md).

## What you need

- djay Pro 6 for Mac on the same Mac as Amadeus DMX.
- The **Accessibility** permission for Amadeus DMX (step 3 below).

## How it connects

djay Pro has no plugin interface or API. What it does have is a window whose deck controls are labelled for
VoiceOver: per deck the title, artist, time (elapsed or remaining) and length, play button, tempo and volume, plus the crossfader. Amadeus DMX
**reads** those labels about 200 times a second through macOS Accessibility. It never clicks, types or changes
anything in djay, reads no other app, and takes no screenshots. Nothing leaves the computer.

With **Ableton Link** on in djay and a deck on **SYNC**, the timing gets tighter still: djay's window says which
beat a deck is on, Link says exactly when.

## Install

1. Start djay Pro.
2. In Amadeus DMX: **▶ Start › Start Live Show (djay Pro)**.
3. macOS asks:
   > "Amadeus DMX.app" would like to control this computer using accessibility features.

   Click **Open System Settings** and switch on **Amadeus DMX** under **Privacy & Security › Accessibility**.
   (macOS uses this same wording for every app that asks; Amadeus DMX only *reads* djay's deck labels with it.
   What exactly it does and doesn't do: [the Accessibility permission](../dj-software.md#the-accessibility-permission).)
4. Stop the show and start it again (**▶ Start › Start Live Show (djay Pro)**), so it runs with the permission.
5. For the tightest timing: switch on **Ableton Link** in djay's settings, and press **SYNC** on the decks you
   play. Optional: without it the lights still follow djay, a little looser.

Started the show from a terminal instead of the app? Then macOS asks the permission for your terminal app
(Terminal, iTerm, …), not for Amadeus DMX.

## Play

1. In Amadeus DMX: **▶ Start › Start Live Show (djay Pro)**. The app remembers it: next time ▶ alone is enough.
2. Load a track in djay. The first time a track is seen it is analysed (a quick plan lights it within seconds,
   the full show follows); after that it is instant. Loading the next track on the other deck gives Amadeus DMX
   time to prepare it before you mix it in.
3. Mix as usual.

Keep djay's decks visible in its window (any layout that shows the decks works): Amadeus DMX reads what the
window shows.

## Check it works

The toolbar changes from *Waiting for djay Pro* to the track's title once a deck has a track. If it keeps
waiting:

- Is **Amadeus DMX** switched on in **System Settings › Privacy & Security › Accessibility**? If you updated or
  rebuilt Amadeus DMX, macOS may see it as a new app: switch it off and on again there (or remove it with − and
  start the show again).
- Does the track's file exist on this Mac? A track djay loaded for the first time is looked up by its title in
  the folders of tracks djay already knows and in your Music folder.
- From a terminal in the engine folder, `amadeus probe djay` shows what Amadeus DMX reads from djay's window.

## djay 6's clock

djay 6 has one clock per deck that you switch between elapsed and remaining with a click. Either works:
Amadeus DMX reads both. If you just updated from djay 5 and nothing is read, update Amadeus DMX too: versions
before djay 6 support only read djay 5's clock.

## Optional

- **Spotify tracks in djay:** see [Streamed tracks](README.md#streamed-tracks-spotify). Off by default.
- **DJ on a separate laptop:** install Amadeus Link there; it reads djay the same way (and then Amadeus Link
  needs the Accessibility permission on that laptop). See [DJ on another computer](README.md#dj-on-another-computer).

More detail: [DJ software › djay Pro](../dj-software.md#djay-pro).
