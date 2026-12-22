# djay Pro 6 on Windows

> ⚠️ **Not tested yet on Windows.** Amadeus DMX follows djay Pro 6 through djay's own **OSC output**: djay sends
> where each deck is, 50 times a second. That output is tested on macOS (djay Pro 6.0.1), and djay for Windows
> has the same setting, but nobody has run it with djay Pro for Windows yet (it needs a djay Pro subscription
> on the test PC). Try it at home before a gig, and please
> [tell us](https://github.com/mathijs-b2m/AmadeusDMX/issues) how it went, with your djay and Windows versions.

[All DJ software guides](README.md) · Using djay Pro 5? [See its guide](windows-djay-pro-5.md).

## What you need

- **djay Pro 6 for Windows with a Pro subscription.** OSC output is a Pro feature. Without it djay can't be
  followed on Windows: its window gives Windows nothing to read (see [Without OSC](#without-osc)).
- djay on the same PC as Amadeus DMX, or on another computer in the same network (see
  [djay on another computer](#djay-on-another-computer)).

## How it connects

djay Pro 6 can send its decks out over the network as OSC (Open Sound Control): per deck the position in the
track, bar and beat 50 times a second, and the track's title, artist, exact length, tempo, play state and the
faders whenever they change. Amadeus DMX listens for it on UDP port **10000**, which is djay's own default
target, so you don't type in anything. Nothing in djay is changed; Amadeus DMX only listens.

## Install (once)

1. Start djay Pro.
2. Open the menu at the **top left** and choose **Advanced** (at the bottom).
3. Under OSC, leave the target as it is (this computer, port **10000**) and click **Start Sending**.
   djay remembers it and starts sending again by itself every time it starts.

## Play

1. In Amadeus DMX: **▶ Start › Start Live Show (djay Pro)**.
2. Load a track in djay. The first time a track is seen it is analysed (a quick plan lights it within seconds,
   the full show follows); after that it is instant. Loading the next track on the other deck gives Amadeus DMX
   time to prepare it before you mix it in.
3. Mix as usual.

**Started the show in the middle of a set?** djay sends a track's title only when it changes, so a deck that was
already playing is picked up with its next track. To pick it up straight away, type **10001** as djay's OSC
*listen* port in the same Advanced settings: Amadeus DMX then asks djay to send everything again.

## Check it works

The status changes from *Waiting for djay Pro* to the track's title once a deck has a track. If it keeps
waiting:

- Does djay's Advanced menu say it is **sending**, to port **10000**?
- Is something else using port 10000? Amadeus DMX says so when the show starts. Then set another port in djay
  and start the show from a terminal with `--opt osc=PORT`.
- From a terminal in the engine folder, `amadeus probe djay` shows what arrives; it should say
  *its OSC output, UDP 10000*.

What you find helps us mark this tested: please [open an issue](https://github.com/mathijs-b2m/AmadeusDMX/issues).

## djay on another computer

With **Amadeus Link** on the DJ's laptop: choose *djay Pro* and leave djay's OSC target as it is. Link follows it,
and sends the lighting computer the tracks it doesn't have.

Without Link, djay can send straight to the lighting PC. In djay's Advanced settings type the lighting PC's IP address as the OSC target (port 10000). The first time, Windows Firewall may ask whether
Amadeus DMX may receive from the network: allow it on **private** networks.

## Without OSC

Without a Pro subscription, or with **Start Sending** off, Amadeus DMX falls back to reading djay's window. On
djay Pro 6 for Windows that doesn't work: we checked djay Pro 6.0 (Microsoft Store) on 1 December 2026, and its
window gives Windows no deck numbers, titles or times to read. The show then waits. Use OSC, or
[VirtualDJ](windows-virtualdj.md) or [Mixxx](windows-mixxx.md) on this PC.

## Optional

- **Spotify tracks in djay:** see [Streamed tracks](README.md#streamed-tracks-spotify). Off by default.

More detail: [DJ software › djay Pro 6: its OSC output](../dj-software.md#djay-pro-6-its-osc-output-first-choice).
