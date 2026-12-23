# djay Pro 6 on macOS

> ✅ **Tested** with djay Pro 6.0 and 6.0.1 on macOS. Two ways to connect:
> - **OSC output** (djay Pro, recommended): djay sends its own playhead, 50 times a second. Tested on 6.0.1.
> - **Reading djay's window** (any djay 6): works, but djay 6 rounds its on-screen clock, so tracks can be
>   placed up to about half a second off (measured 0.15–0.63 s). Use OSC when you can.

[All DJ software guides](README.md) · Using djay Pro 5? [See its guide](mac-djay-pro-5.md).

## What you need

- djay Pro 6 for Mac, on the same Mac as Amadeus DMX (or another computer in the network, with OSC).
- For OSC: a djay **Pro** subscription (OSC output is a Pro feature).
- For reading the window: the **Accessibility** permission for Amadeus DMX.

You can set up both: while djay sends OSC, Amadeus DMX follows OSC alone; when it stops, it reads the window.

## Way 1: OSC output (recommended)

djay Pro 6 sends its decks out as OSC (Open Sound Control): per deck the position in the track, bar and beat 50
times a second, and the track's title, artist, exact length, tempo, play state and the faders whenever they
change. Amadeus DMX listens on UDP port **10000**, djay's own default target. Nothing in djay is changed.

1. In djay: **djay Pro › Settings › Advanced**.
2. Under OSC, switch on **Enable OSC**. Leave **IP address** (127.0.0.1, this computer) and **Port** (**10000**)
   as they are.
3. Look at **Status**: it should have a green dot and say *Sending to 127.0.0.1:10000 at … messages/second*. Does
   it say *Stopped*? Click **Start** next to it. djay
   remembers it and starts sending again by itself every time it starts.

**Started the show in the middle of a set?** djay sends a track's title only when it changes. With the
Accessibility permission (way 2) Amadeus DMX reads the titles from djay's window meanwhile; without it, a deck
that was already playing is picked up with its next track. Or type **10001** as djay's OSC *listen* port: then
Amadeus DMX asks djay to send everything again.

**djay on another computer?** Either install **Amadeus Link** there, choose *djay Pro* and leave djay's OSC target
as it is (Link follows it, and sends the lighting computer the tracks it doesn't have), or type the lighting Mac's
address in **IP address** under djay's OSC (port 10000), without Link.

## Way 2: reading djay's window

djay's deck controls are labelled for VoiceOver: per deck the title, artist, time (elapsed or remaining) and
length, play button, tempo and volume, plus the crossfader. Amadeus DMX **reads** those labels through macOS
Accessibility. It never clicks, types or changes anything in djay, reads no other app, and takes no screenshots.

1. In Amadeus DMX: **▶ Start › Start Live Show (djay Pro)**.
2. macOS asks:
   > "Amadeus DMX.app" would like to control this computer using accessibility features.

   Click **Open System Settings** and switch on **Amadeus DMX** under **Privacy & Security › Accessibility**.
   (macOS uses this same wording for every app that asks; Amadeus DMX only *reads* djay's deck labels with it.
   What exactly it does and doesn't do: [the Accessibility permission](../dj-software.md#the-accessibility-permission).)
3. Stop the show and start it again, so it runs with the permission.
4. Keep djay's decks visible in its window. djay 6's clock can show elapsed or remaining (click it): either works.

Started the show from a terminal instead of the app? Then macOS asks the permission for your terminal app
(Terminal, iTerm, …), not for Amadeus DMX.

## Play

1. In Amadeus DMX: **▶ Start › Start Live Show (djay Pro)**. The app remembers it: next time ▶ alone is enough.
2. Load a track in djay. The first time a track is seen it is analysed (a quick plan lights it within seconds,
   the full show follows); after that it is instant. Loading the next track on the other deck gives Amadeus DMX
   time to prepare it before you mix it in.
3. Mix as usual.

## Check it works

The toolbar changes from *Waiting for djay Pro* to the track's title once a deck has a track. From a terminal in
the engine folder, `amadeus probe djay` shows what arrives and which way: *its OSC output, UDP 10000*, or djay's
window. If it keeps waiting:

- OSC: in djay's Advanced settings, is **Enable OSC** on, and does **Status** say *Sending to 127.0.0.1:10000*?
  If it says *Stopped*, click **Start**.
- Is **Amadeus Link** running on this same computer? It holds UDP port 10000, so Amadeus DMX can't listen there.
  Quit Link (it is for the DJ's own laptop), then start the show again.
- Is another program using port 10000? (Amadeus DMX says so when the show starts; then set another port in djay
  and use `--opt osc=PORT`.)
- Window: is **Amadeus DMX** switched on in **System Settings › Privacy & Security › Accessibility**? After an
  update or rebuild macOS may see it as a new app: switch it off and on again there.
- Does the track's file exist on this Mac? A track djay loaded for the first time is looked up by its title in
  the folders of tracks djay already knows and in your Music folder.

## Optional

- **Spotify tracks in djay:** see [Streamed tracks](README.md#streamed-tracks-spotify). Off by default.
- **DJ on a separate laptop** without OSC: install Amadeus Link there; it reads djay's window the same way (and
  then Amadeus Link needs the Accessibility permission on that laptop). See
  [DJ on another computer](README.md#dj-on-another-computer).

More detail: [DJ software › djay Pro](../dj-software.md#djay-pro).
