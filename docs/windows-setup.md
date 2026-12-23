# Setting up Amadeus DMX on Windows

Everything from the download to your first show, **with every feature switched on**. Most of it is one-time
work of about 15 minutes, plus the downloads. Out of the box Amadeus DMX already plays a good show. The steps
marked ⭐ are what turns it into the full experience, so please don't skip them.

| | Step | What you get | Time |
|---|---|---|---|
| 1 | [Install the app](#1-install-the-app) | | 2 min |
| 2 | [Turn on updates](#2-turn-on-updates) | New features and fixes by themselves | 1 min |
| 3 | ⭐ [Add your OpenAI key](#3--add-your-openai-key-the-ai-director) | The AI director instead of the rule-based one | 5 min |
| 4 | ⭐ [Install the optional packs](#4--install-the-optional-packs) | Instrument analysis (the two extra models) and streamed tracks | 5–15 min, mostly downloading |
| 5 | ⭐ [Light Spotify tracks](#5--light-spotify-tracks) | Spotify tracks in djay Pro and VirtualDJ light up too | 1 min |
| 6 | [Connect your DJ software](#6-connect-your-dj-software) | The lights follow your mix live | 2–5 min |
| 7 | [Set up your rig](#7-set-up-your-rig-with-the-assistant) | Your fixtures and your venue | 5–10 min |
| 8 | [Connect the lights](#8-connect-the-lights) | DMX to the real fixtures | 5 min |
| 9 | [Run the night](#9-run-the-night-the-show-arc) | The show arc and its live knobs | |

You'll need a PC with **Windows 10 22H2 or Windows 11**, 64-bit (x64), with 16 GB of memory recommended with
instrument analysis (see the [system requirements](system-requirements.md)), and an internet connection for
steps 1–5. On a Mac? Follow the [Mac setup guide](mac-setup.md).

The screens look the same as on the Mac. Where the Mac guide says ⌘, press **Ctrl**; the app's menus (**File**,
**Show**, **View**, **Help**) sit in its title bar.

---

## 1. Install the app

1. Go to the **[latest release](https://github.com/mathijs-b2m/AmadeusDMX/releases/latest)** and download
   **AmadeusDMX-Setup-….exe** (and **AmadeusLink-Setup-….exe** if you DJ on a different laptop, see step 6).
2. Run it. The app isn't signed with a paid certificate yet, so Windows SmartScreen may say it protected your
   PC: click **More info**, then **Run anyway**.
3. Follow the installer and start **Amadeus DMX** from the Start menu.

The installer brings everything along, the engine and its own Python included: nothing else to install. The
first time it opens, it fills your library with two example rigs (a club and a concert stage), so you can
press play straight away and watch the 3D stage, even with no lights connected.

## 2. Turn on updates

On first launch the app asks **Check for updates automatically?** Click **Check Automatically**.

Then open **Settings** (Ctrl+,) **› General › Updates** and switch on both **Check for updates automatically**
and **Download and install updates by themselves**. Updates never happen during a show: no check while the
lights run, and an update waits until the show stops; one downloaded by itself is installed when you quit. The
bottom of the sidebar shows your version; when a newer one is out it says **Update to …**, and one click
installs it.

## 3. ⭐ Add your OpenAI key (the AI director)

The **director** decides the look of every musical phrase. Without a key the rule-based director does that
(instant and offline, but it repeats itself). With an OpenAI key the **AI director** takes over: it reads
each phrase, knows the song's arc, and picks lights, colours and moves like a lighting designer.

1. Get a key at **[platform.openai.com/api-keys](https://platform.openai.com/api-keys)** (log in, *Create new
   secret key*, copy it). The API is paid per use, separately from a ChatGPT subscription: add a little
   credit under *Billing*. A track takes one call per phrase.
2. In Amadeus DMX open **Settings › Director**.
3. Paste the key in the field under **AI Director: OpenAI API key**, click **Save**, then **Check Key**.
4. Under **Who decides the show**, choose **OpenAI**.

Your key is kept in **Windows Credential Manager**. It's handed to the engine when a show starts, never written
to a file, and only sent to OpenAI. The toolbar on the Show page then says **✨ AI**. Without a key a show never
stops: it plays with the rule-based director instead.

> **Rather stay offline?** Choose **Local model**: a free AI director that runs on your own PC with
> [Ollama](https://ollama.com). Install Ollama, run `ollama pull nimble` in a terminal, and click **Refresh**.
> It's slower (about 7 seconds per phrase on a laptop); in a live show the rule-based plan plays until it's ready.

## 4. ⭐ Install the optional packs

Three packs are left out of the download to keep it small. Install them all: **Settings › General › Optional
packs** › **Install** next to each one.

- **Genre recognition** (about 20 MB) hears what kind of music plays, so hardstyle, disco, cumbia and the rest get
  their own show. Without it (and without an OpenAI key or a genre tag in the file) a track's genre is **unknown**
  and it gets the everyday show. The Show page offers it too. Its models are free for **non-commercial use**.
- **Instrument analysis** (about 1 GB) includes Genre recognition, and brings the **two extra models**:
  - **instrument separation** (Demucs) splits every track into drums, bass, vocals and the rest;
  - **instrument recognition** (the MTG-Jamendo models) names what plays: synth, piano, guitar, strings, voice…

  With them, the accents follow the instrument that leads (the piano in a piano intro, the guitar in a
  rock song), rock and metal play the **drum kit** (kick and snare, the snare ringing out with its reverb),
  and songs get proper **verses and choruses**. A track takes about half
  a minute extra to prepare, on your PC. The recognition models are free for **non-commercial use**.
- **Streamed tracks** (about 20 MB) is what step 5 needs.

They download once and then work offline. They take effect at the next show.

## 5. ⭐ Light Spotify tracks

Spotify tracks in **djay Pro** and **VirtualDJ** have no file the app can analyse. With this switched on,
when you load one on a deck, Amadeus DMX fetches a copy of the same recording, analyses it in a few seconds,
and lights it like any other track. Your audience still hears the DJ software's own stream.

1. Install the **Streamed tracks** pack (step 4).
2. Open **Settings › Integrations** and switch on **Light streamed tracks**. Read the note and click
   **Switch On**.

It needs an internet connection during the show. Only use it for music you may copy: the copy comes from
YouTube, which goes against YouTube's terms of service and may not be allowed where you live. Copies stay on
your PC and are only used to analyse the track.

## 6. Connect your DJ software

The show follows your mix live: which deck plays, where in the track, the crossfades, the drops. Start it
from the **▶ Start** menu in the toolbar, **Start Live Show (…)** for your DJ software. The Windows
integrations are built from the same code as the Mac ones, but not all of them have been tried on Windows yet:
try yours at home before a gig. Each one step by step, with what to check when it doesn't connect:
[VirtualDJ](dj-setup/windows-virtualdj.md), [Mixxx](dj-setup/windows-mixxx.md),
[djay Pro 6](dj-setup/windows-djay-pro-6.md), [djay Pro 5](dj-setup/windows-djay-pro-5.md).

**VirtualDJ**
1. Quit VirtualDJ. In Amadeus DMX: **Settings › Integrations › VirtualDJ › Install Plugin**.
2. Start VirtualDJ. In its effects, add **AmadeusLink** as a **master** effect.
3. **Start › Start Live Show (VirtualDJ)**.

**Mixxx**
1. Windows doesn't let a program make a MIDI port, so make one once: install **loopMIDI** (free, from
   tobias-erichsen.de) and add a port called exactly `Amadeus DMX`. **Settings › Integrations › Mixxx** then
   says it's ready.
2. **Start › Start Live Show (Mixxx)** (this copies the mapping into Mixxx), then start or restart Mixxx.
3. In Mixxx: **Preferences › Controllers › Amadeus DMX**, load the mapping **Amadeus DMX**, tick **Enabled**.

**djay Pro 6** (with a Pro subscription)
1. In djay: the menu at the top left › **Advanced** › under OSC, switch it on, and start it if
   its status says it's stopped (leave the target as it is: this computer, port 10000).
2. **Start › Start Live Show (djay Pro)**.

**DJ on another laptop?** Install **Amadeus Link** on the DJ laptop (Windows or Mac). It shows a 4-digit code
(and installs the VirtualDJ plugin there itself). On the lighting PC choose **Start › Start with a DJ Laptop…**
and enter the code. If Windows Firewall asks whether Amadeus DMX may use the network, allow it on **private**
networks.

No DJ software? Press Ctrl+O and play a track from your PC.

## 7. Set up your rig with the assistant

**File › New Set…** (Ctrl+Shift+N) offers an empty set or the set-up assistant. The assistant makes your
**set** (the fixtures you own) and a **rig** (the venue they hang in), and mounts one on the other. On the
Sets page your own sets are listed under **Your Sets**, the shipped ones under **Examples**; the Rigs page does
the same. Put your fixtures in a set of your own, not in an example.

- **DMX Output** (the first step): an Art-Net or sACN node on your network, a USB DMX interface, or the
  visualiser only for now.
- **Your Fixtures:** search about 3,000 fixtures by brand or model, offline, or add one from its manual or a
  maker's GDTF file, and pick the DMX mode set on the fixture.
- **Where Do They Hang:** pick a venue (empty room, stands, a truss over the booth, club, concert stage, round
  truss) and its size.
- **Who Directs:** choose **OpenAI**. It's only available once your key is in (step 3).

Then **Create and Mount**: the assistant hangs every fixture the way a lighting tech would. Fine-tune it on
the **Rigs** page: drag fixtures onto trusses, draw zones that keep beams off walls and lasers out of the
audience, switch **Outdoor** on for an open-air stage, and **DJ on the floor** when there is no riser. Set the
room's size under **Venue** (ceiling, room width, room depth and **Behind the stage**).

**Playing a venue with its own house rig?** Skip the assistant: **Import from Documents…** on the Rigs page
builds the set and the rig from what the venue sends you: an MVR scene or a patch sheet (CSV, Excel) is read on
your PC; PDFs (the rider, patch lists, light plots) are read with AI and need your OpenAI key (step 3). If the
plans sit off, **Line Up…** moves them with two clicks.

Rather have it done for you? Your own AI assistant (Claude or Codex) can make the rig and hang your set on it
from a description: see [Your own AI assistant](ai-assistants.md).

Hanging it for real? The rig editor prints a **hang sheet** for the crew, and after hanging its check lights
the fixtures one by one, so a swapped or turned fixture is fixed with one click.

## 8. Connect the lights

1. **Show › DMX Output** (Ctrl+Shift+D): click **Search** to find your Art-Net or sACN node, or add a node or a
   USB interface (an Enttec Open DMX or DMX USB Pro, and the like). Then pick, per universe of your set, which
   device and output it goes to. If Windows Firewall asks, allow Amadeus DMX on **private** networks, or it
   can't reach a node.
2. On the **Sets** page every fixture has a **Test** button: it lights that one fixture so you can check its
   address and mode. A fixture the show can't drive from its library file is marked there; **Channels…** opens
   the **DMX mapper** to map it by hand while you watch the light.
3. Set **Settings › General › Mode** to **Perform + Visualise** (or **Perform Only** at a gig, to keep the
   PC's graphics free for the lights). In **Visualise Only** nothing goes to the lights.

While you set up, the **☀︎ brightness limiter** in the toolbar caps every light, so testing doesn't blind you.
A striped banner shows whenever it's on. Set it back to 100 % for the show.

### A real LED wall

Connect the LED processor (NovaStar and the like) to the PC over HDMI or DisplayPort, as a second display set
to **Extend these displays**, not Duplicate (**Settings › System › Display** in Windows). Then **Show › LED
Wall Output…** (Ctrl+Shift+L): choose that display, turn on **Play the LED Wall**, turn off **Whole Display**
and type the wall's rectangle in pixels (**From Panels** works it out, **Use the Rig's Wall** takes the rig's).
Check it with the **Test Card**, set the **Brightness**, and set **Ahead of the Lights** (about 20–50 ms) until
the wall and the lights land on the same beat. The [Mac guide](mac-setup.md#a-real-led-wall) has every detail;
it works the same here.

## 9. Run the night: the show arc

Start a live show and open the **night card** at the top of the stage. Until you start the night the show
plays in full, in one stage (a festival's Headliner, unless you pick another). Click **Start Night** and the
**show arc** takes over: it goes to the first stage, the clock starts, and from there it reads your night from
the music: warm-up, building the floor, peak, deep middle, grand finale, outro, in whatever order you play
them. The big effects stay in the box until the moments that earn them.

- Set the **Event** (festival, DJ set / club night, wedding, party, Latin night) and the night's **Length**. One
  hour or ten, it scales.
- Every knob is on **Auto**. Drag one to take it over, and click **Auto** to give it back to the arc.
- Click a stage to force it, or **Hold** to stay in it. **End Night** stops the clock: the show stays in
  one stage until you start a night again.

That's it: press play and enjoy the show. Something not working, or looking wrong on your lights? Please
[send a beta report](https://github.com/mathijs-b2m/AmadeusDMX/issues/new?template=beta-report.yml). That's
how Amadeus DMX gets better on every rig.
