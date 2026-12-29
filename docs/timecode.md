# Timecode shows

A timecode show is a light show written for one song on one set and rig, ahead of time: every part of the song
you can hear (the kick, the snare, the riff, the voice, the bass) has lights of its own for the whole song, and
every note of it is a cue at its own time. It is saved, so it plays the same to the frame every time, and it can
be edited (the editor is still to come; the file is plain JSON).

It replaced the Lightshow in the apps (the engine's `--director lightshow` still exists): **Play a Track as Timecode
Show…** (⌥⌘O) or the now-playing card's switch for a track on its own, and in a live show the **Timecode Show** switch on
the track's deck.

It is a setting of the song, off by default: switched on, that song plays as a timecode show from then on, also on
another night, set or rig, and every other song plays as usual. A second copy of the same recording is the same song.
The songs are in `config/timecode-songs.json` (`amadeus/timecode/songs.py`), and in the night card's **Timecode Songs**.
A deck's song is written in the background the first time it is loaded, once its instruments are separated; its usual
show plays meanwhile, and the timecode show takes over as a phrase begins. Beside the switch the deck says how far it is.

```bash
.venv/bin/amadeus timecode "track.mp3"                  # write the show for the active set and rig, and save it
.venv/bin/amadeus timecode "track.mp3" --bake           # … and every frame's DMX beside it (.dmx.npz)
.venv/bin/amadeus play "track.mp3" --director timecode  # play it (written first if there is none yet)
```

`--set` and `--rig` pick another set and rig, `--rebuild` writes the show again even if one is saved. The
command prints which lights play which part, how many of each part's notes are played, and who plays in each
section.

## How it is written

1. **The score** (`amadeus/timecode/score.py`). The track's instruments are separated (Demucs, as for the
   rest of the analysis) and every melodic part is transcribed into notes, each with its start, how long it
   rings and its pitch (`amadeus/audio/notes.py`: Spotify's basic-pitch model, Apache-2.0, shipped in
   `amadeus/audio/models/`). That gives the **lanes**: `kick` and `snare` (the separated drums), `bass`, `lead`
   (the top line of the guitars/synths/keys), `chord` (three notes or more struck at once), `vocal` (only where a
   voice really sings the lead), `impact` (the biggest hits of the mix), and `hat` (kept, not lit). Bars that
   play alike share a **motif** number, so a riff is found again when it comes back.
2. **The roles** (`amadeus/timecode/choreo.py`), once for the whole song. The rig is played in families (one
   fixture model each, in a few blocks left to right, as the Lightshow does). The washes (PARs, bars, wash
   heads: everything but the narrowest heads) carry the **base**; the narrowest heads (beams, spots) play the
   **rhythm and the hits**, in **groups**: mirrored pairs from the outside in, at most four, so a hit always
   lights both sides of the stage and never one fixture alone. A rig of beams only gives its biggest family the
   base.
3. **Bar by bar, from the music**, in layers, the way a show is programmed on a desk. The section names (intro,
   groove, buildup, drop, breakdown, outro) are an indicator, not a rule: they only nudge a bar's energy (a drop a
   little brighter, a breakdown a little darker, a build rising through itself).
   - *the base*: each bar's energy (mostly how loud it is against the song's loud level) sets how bright the
     washes glow. The families that can show colour come first and white-only lights (tungsten PARs, white
     LEDs) last, near the peaks, so the quiet parts are coloured and leave room for the heads. The first family
     glows as soon as music sounds, the others fade in one by one as it grows and
     out as it calms; quiet music leaves the stage nearly dark. The base fades slowly, over phrases (dark to full
     in about four bars, back down in five), never bar by bar and never with the kick;
   - *landings*: where the energy jumps (a drop arriving, whatever its section is called), the whole rig hits
     white on the downbeat and the base snaps on. The four bars before it build: the chase on the beams speeds up (quarters, eighths, sixteenths) and the last bar is a riser of white flashes
     while the base dips away under it;
   - *stabs*: the mix's strongest hits while it's loud (an orchestra hitting at full force, a band's slam) hit
     the whole rig, held as long as they ring; the washes go dark under each stab and fade back over a second,
     so it stands out, and stabs close together keep the stage dark between them;
   - *the melody* is never a flash per note: a bowed or sung line swells on one group (fades in, holds while it
     sounds, fades out), moving to another group by pitch only once it has held a while. It plays on the groups in the bars where it is what you hear (it fills the bar and no steady kick
     runs under it, or the music is loud), soft when it's quiet; otherwise the beams chase across the groups in
     time (eighths when it's louder), and not at all when it's very quiet;
   - *a dubstep wobble* (`amadeus/audio/wobble.py`, heard in the separated bass; `amadeus/timecode/wobble.py`): the
     heads stop hitting, stay lit and tilt up on one "wub" and down on the next, their pan still. Every wub is
     a snap at full motor speed, and clean notes (beeps) are no wobble. Four variations take
     turns: two groups against each other, crossed halves, all together, and two by two in directions of their own.
     Also in a show written by Astra;
   - *what the profile heads project* (`amadeus/timecode/projection.py`): wide heads with gobos and a prism (a MAC 700)
     are no wash. Their mirrored pairs play along with the hit lights' groups, they take the solos, and they turn a gobo
     all song, with a second gobo wheel, an animation wheel or a prism over it by the part: slow and wide in the quiet
     parts, faster in a build, tight and split in a drop. A look changes only while the head is dark. The colours of a
     featured CMY head are opened, because its filters swallow most of the lamp in a deep blue or red;
   - *a hit that speeds up* into a blur (`amadeus/audio/speedup.py`), and *a synth chopped into triplets* once the
     drums are out (`amadeus/audio/chops.py`): both are off the beat grid, so the lights play them hit by hit, with
     the rest dark (`amadeus/timecode/struck.py`). The speed-up starts on one group a hit, more join, and it ends in
     a strobe at the speed of the hits; the chops walk over the groups, everything on one that follows a rest;
   - *a wave through the whole rig* (`amadeus/timecode/rigwave.py`), a few times a song: every light, whatever its
     kind, plays one crest that crosses the rig by where the lights hang, left to right, from the middle out, right to
     left or from the floor up in turn, with the colours along it like a spectrum. In the loud parts it fills the last
     two bars of eight (once through, then twice, into the next downbeat), in a breakdown four bars, and calm music
     gets a slow swell in its biggest moments. Also in a show written by Astra;
   - *the drums*: the kick bumps the washes only at the climax; once it's loud the snare flashes the beams white;
   - decisions that would flip from bar to bar follow the majority of the bars around them, and the song's last
     bar fades to dark.
4. **The cues** (`amadeus/engine/timecode.py`). The base is saved as key points per family and faded between
   them; everything else is a cue: hit at once, held, let go gently. The hits are placed in order (the drop,
   the riser, the snare, the melody, the chase, the kick's bumps); a light is hit at most `max_flash_hz` times a
   second, and the same part again too soon holds the light on instead. The pause before a drop is dark. The
   room's guards, the flash limits, the laser guard and what a colour wheel can show are the engine's, as for
   every show.

## The file

`config/shows/<track>.<set-on-rig>.timecode.json` (`amadeus/timecode/tape.py`): what the show was written from
(`score`, `roles`, the plan's `sections`, and every bar's layers in `bars`), the base's `fades` (per wash family: its lights and key
points `[time, level, r, g, b]`), the `cues` (each: `t` seconds, `ids` the lights, `lv` level, `hold`, `rel`
release, `c` colour, `lane`), the heads' `moves` (time, picture, moved to in the dark or not), the
`waves` through the whole rig (from when to when, which way, when each crossing starts, the colours) and the `pictures`. Its `key` covers what it was written for (the track's sections, the rig's lights and where they
hang, the flash limits): when that changes the show is written again. With `--bake`, the `.dmx.npz` beside it has
every frame's DMX per universe (`u1`, `u2`, …) at the rig's Art-Net rate (`fps`).

## Measuring it

The command prints how many of each part's notes are played and, per section, the range of its bars' energy and
what played. What a viewer sees is checked by rendering every frame: per few seconds the music's loudness against
how bright the rig is, how much of it is lit and how much changes. On AC/DC's Thunderstruck on `melkweg-max`
(2026-11-28, 112 wash lights, 30 hit lights): the riff intro at 0.1–0.2 with the hit lights playing the riff,
rising through the first minute, the loud body at 0.4–0.5 with 70 % of the rig lit, no stretch of four seconds
where nothing moves while the music plays.

History: a first version that played every note on its own light was rated 3/10 ("all lights behave the same,
trying to hit musical notes"); a second followed the section names too strictly; a third ranked each bar's
loudness against the song, which turned a compressed rock song's loud parts "average" and left whole parts dim
and the intro standing still. The energy is now mostly absolute loudness and how many parts play.

## Still to come

The AI choreographer (the same questions as the rules, answered per section), correcting the beat grid and the
drops by hand, the timeline editor (nudge, lock, regenerate a
section) and timecode in (LTC/MTC) are the next phases.
