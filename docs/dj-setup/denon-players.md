# Denon DJ players (Engine DJ OS)

⚠️ **Experimental.** Tested on a Prime 4 (Engine DJ OS 5.4.0) with Amadeus DMX on Windows: all four decks, their
position, play and stop, hot cues, loops, the pitch fader, the channel faders, the crossfader, copying tracks and
pulling the network cable. Not tested yet: other models, several players at once, a whole night. Try it before a gig,
not for the first time at one.

**For:** players and all-in-ones that run Engine DJ OS and have a network connection: SC5000, SC6000, Prime 4, Prime 2,
Prime Go, SC Live. It follows the player itself, not the Engine DJ program on a computer.

## Set up

1. Connect the player (or the network switch your players share) to the lighting computer with a **network cable**.
   A cable is better than Wi-Fi: tracks are copied over it.
2. Close SoundSwitch and other programs that follow the players on this computer.
3. If the computer's firewall asks, allow Amadeus DMX (or Python) on private networks.
4. Watch it first: `amadeus probe stagelinq`. Load and play a track: you should see its title, position and tempo, and
   `copied from …`. Move the faders: `vol` should follow.
5. Start the show: **▶ Start › Start Live Show (Engine DJ (Denon players))**, or `amadeus live --source stagelinq --dmx`.

## Good to know

- The music's file is needed to write a track's show. It is looked for in this computer's music folder first, else
  copied from the player's USB stick, once. Load a track a minute before you mix it in; until its own show is ready a
  groove on its tempo plays.
- Streamed tracks (TIDAL, Beatport, …) have no file, so they get no show of their own: a groove on their tempo plays.
- **Secure the network cable.** When the network drops, the lights play on for about 5 seconds, then go dark until the
  player is connected again. That took 6 to 12 seconds after the cable was back in. The show then goes on by itself,
  at the right place in the track.
- **Crossfader:** the lights follow it, like the channel faders.
- Lights a little early or late? `--opt latency=20` (milliseconds; negative is possible).
