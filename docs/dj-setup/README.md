# Connect your DJ software

Amadeus DMX follows your mix live: which deck plays, where in the track, the crossfades, the drops. For that it
has to read your DJ software. Each DJ software connects in its own way, and Mac and Windows differ, so there is
one guide per combination. Pick yours:

| DJ software | macOS | Windows |
|---|---|---|
| **VirtualDJ** | [Install guide](mac-virtualdj.md) · ✅ tested | [Install guide](windows-virtualdj.md) · ⚠️ not tested yet |
| **Mixxx** | [Install guide](mac-mixxx.md) · ✅ tested | [Install guide](windows-mixxx.md) · ⚠️ not tested yet |
| **djay Pro 5** | [Install guide](mac-djay-pro-5.md) · ✅ tested | [Install guide](windows-djay-pro-5.md) · ⚠️ not tested yet |
| **djay Pro 6** | [Install guide](mac-djay-pro-6.md) · ✅ tested | [Install guide](windows-djay-pro-6.md) · ⚠️ not tested yet (OSC, needs djay Pro) |

Standalone players, on the lighting computer's network, without DJ software:

| Players | |
|---|---|
| **Denon DJ** with Engine DJ OS (SC5000/SC6000, Prime, SC Live) | [Install guide](denon-players.md) · ⚠️ experimental, tested on a Prime 4 |

## What the labels mean

- ✅ **Tested:** we ran it with that DJ software on that system and measured how well the lights keep time.
- ⚠️ **Not tested yet:** the integration is built and the steps in its guide are what it needs, but nobody has run it
  with that DJ software on that system yet. It may work first time; it may not. Try it at home before a gig,
  never for the first time at one. If it works (or doesn't), please tell us in an
  [issue](https://github.com/mathijs-b2m/AmadeusDMX/issues) with your DJ software's version and your Windows version.

Tested on: VirtualDJ 8.5 (live on a real rig), Mixxx 2.5.6, djay Pro 5.6.8 and djay Pro 6.0 / 6.0.1 (its OSC
output too), all on macOS.

## Before you start (every guide)

1. Amadeus DMX is installed and opens, with a **set** (your lights) and a **rig** (your venue) chosen. If not,
   follow the [Mac setup guide](../mac-setup.md) or the [Windows setup guide](../windows-setup.md) first.
2. Your tracks are files on this computer, or (optionally) streamed tracks with
   [Light streamed tracks](#streamed-tracks-spotify) switched on.
3. The DJ software runs **on the same computer** as Amadeus DMX. DJ on a separate laptop? See
   [DJ on another computer](#dj-on-another-computer).

## Start a live show

Every guide ends the same way: in Amadeus DMX's toolbar, open the **▶ Start** menu and choose
**Start Live Show (…)** with your DJ software's name. The app remembers it: next time the ▶ button alone starts
it.

## Streamed tracks (Spotify)

Streamed tracks have no file to analyse. In djay Pro and VirtualDJ, Amadeus DMX can download a copy of the same
recording to analyse it (the audience still hears your DJ software's stream). It is **off** by default, because
it downloads from YouTube, which YouTube's terms don't allow and copyright law may not allow where you are. To
switch it on: **Settings › Integrations › Streamed tracks › Light streamed tracks**. It needs an internet
connection during the show. Details: [DJ software › Streamed tracks](../dj-software.md#djay-pro).

## DJ on another computer

djay Pro 6 with a Pro subscription can send to the lighting computer itself (OSC): see its guide.
For the others, install **Amadeus Link** on the DJ's laptop (Mac or Windows). It reads VirtualDJ, djay Pro and Mixxx there,
installs the VirtualDJ plugin there itself, and shows a 4-digit code. On the lighting computer choose
**▶ Start › Start with a DJ Laptop…** and type the code. The same tested / not tested labels apply to the DJ
laptop's system.

## Something wrong?

- Every integration can be watched on its own from a terminal in the engine folder:
  `amadeus probe` (lists them, with what each was tested on) and `amadeus probe mixxx` (or `vdj`, `djay`)
  shows the decks as Amadeus DMX reads them.
- How each integration works inside, and how exact it is: [DJ software](../dj-software.md).
