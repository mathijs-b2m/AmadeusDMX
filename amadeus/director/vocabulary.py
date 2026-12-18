"""The finite answer space the director chooses from.

A look is built from independent layers (what the pars do between hits, what
they do on a hit, what counts as a hit, how the heads light, move and colour,
and the energy curve). Each entry is (value, description); the descriptions
are sent to the Decisions API verbatim, so they double as the model's style guide.
"""

SECTIONS = [
    ("intro", "Sparse start of a track or of the set: thin low end, elements entering one by one."),
    ("groove", "Steady main groove: kick and bass running, no big change in tension."),
    (
        "buildup",
        "Tension rising towards a drop: loudness or brightness climbing, snare rolls, "
        "kick or bass often filtered out or removed.",
    ),
    (
        "drop",
        "The release: full kick and heavy bass come back at high energy, typically right after a buildup or breakdown.",
    ),
    ("breakdown", "Kick and/or bass gone, atmospheric or melodic, clearly lower energy."),
    ("outro", "Elements leaving and energy falling: the track ends or is being mixed out."),
    # the parts of a song (a track with verses and choruses: rock, pop, a singer-songwriter, hip-hop)
    ("verse", "A song's verse: the singer tells the story over the band, the quieter sung part between choruses."),
    ("chorus", "A song's chorus: the hook everybody sings, the big, open part (bigger than a verse, not a drop)."),
    ("bridge", "A song's bridge: the one part unlike the others, late in the song, before the last chorus."),
]
SONG_SECTIONS = ("verse", "chorus", "bridge")

PALETTES = {  # value: (description, RGB colours 0..1). Colour 0 = base, colour 2 = accent.
    "warm": (
        "Amber, orange and deep red. Groovy, house, sunset.",
        [(1.0, 0.45, 0.0), (1.0, 0.15, 0.0), (0.9, 0.0, 0.05), (1.0, 0.7, 0.2)],
    ),
    "cool": (
        "Blue, cyan and violet. Deep, hypnotic, techno.",
        [(0.0, 0.3, 1.0), (0.0, 0.8, 1.0), (0.45, 0.0, 1.0), (0.1, 0.1, 0.9)],
    ),
    "neon": (
        "Magenta, lime and cyan. Playful, high-energy, euphoric.",
        [(1.0, 0.0, 0.8), (0.4, 1.0, 0.0), (0.0, 1.0, 0.9), (0.8, 0.0, 1.0)],
    ),
    "fire": (
        "Red, orange and white. Aggressive, hard, peak-time.",
        [(1.0, 0.0, 0.0), (1.0, 0.35, 0.0), (1.0, 0.9, 0.7), (0.8, 0.05, 0.0)],
    ),
    "ice": (
        "White, pale cyan and blue. Clean, minimal, cold.",
        [(0.85, 0.95, 1.0), (0.3, 0.8, 1.0), (0.1, 0.35, 1.0), (1.0, 1.0, 1.0)],
    ),
    # more colours for the night (2026-12-07): the genres' lists take them in, the night's repertoire turns through
    # them (show/repertoire.py), so a night isn't warm and gold from start to end
    "sunset": (
        "Hot pink, orange and violet: a sunset over the sea. Deep house, afro, balearic.",
        [(1.0, 0.1, 0.45), (1.0, 0.4, 0.0), (0.5, 0.0, 0.9), (1.0, 0.6, 0.1)],
    ),
    "ocean": (
        "Teal, aqua and deep blue: under water. Deep, melodic, rolling.",
        [(0.0, 0.7, 0.65), (0.0, 0.25, 0.9), (0.0, 1.0, 0.85), (0.3, 0.9, 1.0)],
    ),
    "ultraviolet": (
        "UV violet, magenta and deep blue: dark and late, a warehouse at 4 am.",
        [(0.45, 0.0, 1.0), (0.9, 0.0, 0.7), (0.1, 0.0, 0.85), (0.7, 0.2, 1.0)],
    ),
    "emerald": (
        "Emerald, jade and white: fresh and hypnotic, a forest.",
        [(0.0, 0.85, 0.3), (0.0, 0.7, 0.6), (0.85, 1.0, 0.9), (0.2, 1.0, 0.2)],
    ),
    "aurora": (
        "Green, cyan, violet and magenta: northern lights. Euphoric, melodic, trance.",
        [(0.1, 1.0, 0.5), (0.0, 0.75, 1.0), (0.55, 0.0, 1.0), (0.9, 0.0, 0.6)],
    ),
    "crimson": (
        "Crimson, magenta and blush white: dark, sexy, intense.",
        [(0.85, 0.0, 0.1), (1.0, 0.0, 0.5), (1.0, 0.8, 0.85), (0.55, 0.0, 0.2)],
    ),
    "citrus": (
        "Lemon, lime and orange: sunny, summer, a beach party.",
        [(1.0, 0.85, 0.0), (0.5, 1.0, 0.0), (1.0, 0.45, 0.0), (1.0, 1.0, 0.4)],
    ),
    "candy": (
        "Bubblegum pink, sky blue and lilac: sweet and playful, pop.",
        [(1.0, 0.3, 0.7), (0.3, 0.7, 1.0), (0.75, 0.45, 1.0), (1.0, 0.6, 0.85)],
    ),
    "miami": (
        "Hot pink, cyan and violet: the 80s, Miami, synthwave and nu-disco.",
        [(1.0, 0.0, 0.6), (0.0, 0.85, 1.0), (0.6, 0.0, 1.0), (1.0, 0.3, 0.8)],
    ),
    "royal": (
        "Royal blue and gold: classy and grand, a gala.",
        [(0.05, 0.15, 0.9), (1.0, 0.7, 0.1), (0.3, 0.0, 0.8), (1.0, 0.85, 0.4)],
    ),
    "rose": (
        "Rose, red and blush: romantic, love songs, a first dance.",
        [(1.0, 0.25, 0.45), (0.9, 0.0, 0.15), (1.0, 0.75, 0.7), (1.0, 0.45, 0.6)],
    ),
    "tungsten": (
        "Amber, sodium orange and warm white: old lamps, industrial, raw.",
        [(1.0, 0.5, 0.05), (1.0, 0.7, 0.3), (1.0, 0.95, 0.8), (0.85, 0.35, 0.0)],
    ),
    "contrast": (
        "Red against deep blue, with white: hard contrast, techno, rock.",
        [(1.0, 0.0, 0.05), (0.05, 0.15, 1.0), (1.0, 1.0, 1.0), (0.6, 0.0, 0.9)],
    ),
    # only offered when a genre's style asks for them (amadeus/director/style.py)
    "gold": (
        "Gold, amber and deep purple. Classy, warm, hip-hop, soul, funk.",
        [(1.0, 0.65, 0.1), (0.55, 0.0, 0.9), (1.0, 0.85, 0.45), (0.9, 0.3, 0.6)],
    ),
    "disco": (
        "Hot pink, violet, gold and turquoise. Glitter: a lit-up dance floor, disco.",
        [(1.0, 0.0, 0.55), (0.55, 0.0, 1.0), (1.0, 0.7, 0.05), (0.0, 0.85, 0.8)],
    ),
    "rave": (
        "Hot pink, azure, sunshine yellow and lime: a 90s rave flyer, happy hardcore.",
        [(1.0, 0.0, 0.5), (0.0, 0.55, 1.0), (1.0, 0.85, 0.0), (0.3, 1.0, 0.0)],
    ),
    "fiesta": (
        "Papel picado: rosa mexicano, turquoise, sunshine yellow, lime green, orange and violet, all at once: a "
        "Mexican fiesta, cumbia.",
        [(1.0, 0.0, 0.45), (0.0, 0.8, 0.75), (1.0, 0.8, 0.0), (0.2, 0.9, 0.0), (1.0, 0.35, 0.0), (0.55, 0.0, 1.0)],
    ),
    "tropical": (
        "Turquoise, coral, mango, lime and hot pink: a beach party on the Caribbean coast, cumbia and tropical.",
        [(0.0, 0.75, 0.8), (1.0, 0.3, 0.25), (1.0, 0.6, 0.0), (0.45, 1.0, 0.1), (1.0, 0.0, 0.5)],
    ),
    "lagos": (
        "Sunset orange, palm green, gold and magenta: a warm night out in Lagos, Afrobeats.",
        [(1.0, 0.42, 0.0), (0.1, 0.75, 0.3), (1.0, 0.78, 0.15), (0.9, 0.0, 0.55)],
    ),
    "jozi": (
        "Deep violet, warm amber, soft rose and midnight blue: an amapiano night in Johannesburg, the log drum in the "
        "dark.",
        [(0.45, 0.0, 0.9), (1.0, 0.55, 0.1), (1.0, 0.4, 0.6), (0.1, 0.25, 1.0)],
    ),
    "toxic": (
        "Acid green, violet, cyan and hot magenta: a bass-music rave, dubstep's growls.",
        [(0.35, 1.0, 0.0), (0.55, 0.0, 1.0), (0.0, 0.9, 1.0), (1.0, 0.0, 0.6)],
    ),
    "stage": (
        "Warm white, amber and deep blue. A concert stage: rock, live bands.",
        [(1.0, 0.85, 0.65), (1.0, 0.55, 0.1), (0.1, 0.2, 0.9), (1.0, 1.0, 1.0)],
    ),
    # a named show's own (director/style.py, NAMED): Prydz Tomorrow's red and white, now and then dark blue or green
    "prydz": (
        "Deep red and white: red washes, white beams.",
        [(1.0, 0.0, 0.0), (0.75, 0.0, 0.02), (1.0, 1.0, 1.0), (1.0, 0.05, 0.05)],
    ),
    "prydz_blue": (
        "Dark blue with red and white: a cold moment in a red show.",
        [(0.0, 0.06, 0.55), (1.0, 0.0, 0.0), (1.0, 1.0, 1.0), (0.0, 0.1, 0.8)],
    ),
    "prydz_green": (
        "Deep green with red and white: a rare moment in a red show.",
        [(0.0, 0.55, 0.12), (1.0, 0.0, 0.0), (1.0, 1.0, 1.0), (0.0, 0.7, 0.2)],
    ),
}
DEFAULT_PALETTES = [  # without a style
    "warm", "cool", "neon", "fire", "ice", "sunset", "ocean", "ultraviolet", "emerald", "aurora", "crimson", "citrus",
    "candy", "miami", "royal", "rose", "tungsten", "contrast",
]  # fmt: skip
# A palette's family, for the night's repertoire (show/repertoire.py) and the warm-up's calm colours (show/arc.py):
# warm (reds, ambers, golds, pinks), cool (blues, greens, violets) or mixed (many hues at once, two that fight)
FAMILY = {
    **dict.fromkeys(("warm", "fire", "gold", "sunset", "crimson", "citrus", "rose", "tungsten", "stage", "prydz"),
                    "warm"),
    **dict.fromkeys(("cool", "ice", "ocean", "ultraviolet", "emerald", "aurora", "prydz_blue", "prydz_green"), "cool"),
    **dict.fromkeys(("neon", "disco", "rave", "fiesta", "tropical", "toxic", "candy", "miami", "royal", "contrast",
                     "lagos", "jozi"), "mixed"),
}  # fmt: skip

PAR_BASE = [
    ("off", "Pars dark between hits: punchy, high contrast."),
    ("dim", "Pars glow softly in the base colour between hits."),
    ("full", "Pars stay bright in the base colour; hits change the colour rather than the brightness."),
    ("fade", "Pars slowly cross-fade through the palette: calm, no hard edges."),
    (
        "sides",
        "Pars in two colours, mirrored left and right: the outer ones glow in the base colour, the inner ones in "
        "the accent; a hit turns each to the other's colour.",
    ),
]

PAR_ACCENT = [
    ("none", "Pars don't react to hits: a static or fading look."),
    ("pulse", "On with each kick, held, let go: the pars play the kick, all together or taking turns."),
    ("color_pop", "On each hit the pars jump to the accent colour and fade back to the base colour."),
    ("chase", "Each hit lights the next par in the accent colour: light runs across the stage."),
    ("alternate", "Odd and even pars swap on each hit: ping-pong."),
    ("sparkle", "Each hit flashes one random par in the accent colour: sparse, glittery."),
    (
        "run",
        "A short shot runs across the pars from the middle out, pair after pair: 1/8 or 1/16 notes where the kick "
        "runs, a step per synth note where it doesn't. Fast and aggressive: for hard genres (hardcore).",
    ),
    (
        "melody",
        "Pars play the melody: each lead note lights the par matching its pitch (low notes left, high "
        "notes right) in a colour for that note, fading out slowly. Best with the 'lead' trigger in "
        "quiet, beat-less parts.",
    ),
]

# The triggers a genre plays as voices, whole groups each (reggaeton's boom-tac, the kit, cumbia's swing, the growl):
# their own parts, colours and pars, no sequence or accent layer over them (engine/looks.py). A new voiced trigger is
# added here, and everything that leaves them alone follows.
VOICED = ("dembow", "drums", "cumbia", "dubstep", "afro", "log")

TRIGGERS = [
    ("kick", "Every kick drum (four to the floor): the main pulse, and what leads the lights on and off."),
    ("backbeat", "Snares and claps, usually beats 2 and 4: a looser, bouncier feel."),
    (
        "dembow",
        "Boom-tac, for reggaeton: the rig plays kick and snare as two voices, whole groups each: some on the "
        "kick (boom) in the base colour, the others on the snare's dembow (tac) in the accent colour. Where the "
        "beat drops out for a moment the light pauses, and the beat's return hits on all; where the kick leaves "
        "the dembow for a run (boom boom boom boom) the rig plays it as a waterfall, group by group, and lands "
        "on all.",
    ),
    (
        "cumbia",
        "The cumbia's swing, for cumbia: the rig dances it as two voices, whole groups each, call and response on "
        "every beat: some on the bass on the beat (the boom), the others on the güiro's scrape and the llamador on "
        "its 'and' (the cha). Each section in its own colour of the palette, all of them on to the next every "
        "bar, so the rig dances in all the fiesta's colours at once. Where the beat drops out for a moment the "
        "light pauses, and the beat's return hits on all.",
    ),
    (
        "afro",
        "The Afrobeats groove, for Afrobeats: the rig plays it as two voices, whole groups each, laid back: some on "
        "the kick in the base colour, the others on the percussion's part (the clap, the rim and the snare on the "
        "slots of the bar they keep coming back to) in the accent colour. Rolling, never hard; where the beat drops "
        "out for a moment the light pauses, and the beat's return hits on all.",
    ),
    (
        "log",
        "The log drum, for amapiano: the rig plays it as two voices, whole groups each: some on the log drum's deep "
        "plucked notes (on the beat and off it) in the base colour, the others on the claps and shakers' part in the "
        "accent colour. Where the beat drops out the light pauses, and the log drum's return hits on all.",
    ),
    (
        "drums",
        "The drum kit, for rock and metal: the rig plays kick and snare as two voices, whole groups each: some on "
        "the kick in the base colour, the others on the snare in the accent colour, ringing out with its reverb; "
        "a few lights flash on the guitar's strums.",
    ),
    (
        "dubstep",
        "Dubstep's layers, for dubstep and brostep: the main group of heads plays the drop's growl pulse by pulse, "
        "every wobble, stab and yoy as a note (LED fixtures pulse with it, lamps hold its notes), a new colour with "
        "each new sound; the other groups play the half-time drums, some on the kick in the base colour, the others "
        "on the snare in the accent colour.",
    ),
    ("hats", "Hi-hats: an energetic groove; the lights still switch on the kick (never blinking per hat)."),
    ("accents", "Only big hits and impacts: sparse and dramatic."),
    ("bars", "Only the first beat of each bar: slow and stately."),
    ("eighths", "Driving 1/8 notes in the music; the lights switch on the kick (never faster)."),
    ("sixteenths", "A 1/16 rattle in the music; the lights switch on the kick (never faster)."),
    (
        "roll",
        "A buildup snare roll in the music; the lights switch on the kick (never faster). For buildups.",
    ),
    ("lead", "The notes of the melody / synth lead / vocal: for quiet parts without a beat."),
    (
        "synth",
        "A steady synth riff / arpeggio in the music; the lights switch on the kick (never blinking per note).",
    ),
]

HEAD_LIGHT = [
    ("steady", "Beams stay on: the movement is the show."),
    ("pulse", "Beams pulse with the kick, dimmed to full: all heads together or split into parts taking turns."),
    (
        "flick",
        "Beams are dark while the head moves and snap on when it lands, every beat: move, on, move, "
        "off... Sharp and very rhythmic; best with bounce, swing or step_on_beat.",
    ),
    ("beat", "Beams on with the kick, held, then off: a punchy on/off rhythm, the group split into parts."),
    ("alternate", "Heads take turns per kick (left, right, left...): call and response."),
    (
        "strobe",
        "The heads STROBE: sharp white flashes locked to the beat grid (1/16 notes in a drop, 1/8 in a groove or "
        "build), while they keep moving. Pure energy: for drops, peaks and the top of a build, with swing, "
        "sweep or ballyhoo; never in calm parts, and not for long stretches.",
    ),
    (
        "hammer",
        "Four bars of beams punching on every kick, so the movement shows, then four bars of strobe, in turn: a "
        "long climax played hard. For drops and the top of a build, with a big movement like the twister.",
    ),
    (
        "random",
        "Every head lights on its own random kicks: a restless rig, each head its own rhythm. Great while "
        "the heads do a tilt wave; for energetic parts, not for calm ones.",
    ),
    (
        "run",
        "A short shot runs across the heads from the middle out, pair after pair: 1/8 or 1/16 notes where the "
        "kick runs, a step per synth note where it doesn't. Fast and aggressive: for hard genres (hardcore).",
    ),
    ("accents", "Beams mostly dim, flaring up on big hits."),
    (
        "breathe",
        "Beam brightness follows the loudness of the melody and pads: breathing with the music. "
        "For quiet, melodic parts.",
    ),
    ("off", "Moving heads dark: the pars carry the look."),
]

MOVEMENTS = [  # the path; how heads relate to each other is the formation
    ("still", "Hold a position, drifting slowly (heads never freeze)."),
    ("sweep", "Side-to-side sweep; slow in calm parts, faster as the energy rises."),
    ("nod", "Up-and-down movement; slow in calm parts, faster as the energy rises."),
    ("circle", "Smooth circles; one per two bars when calm, one per bar or faster at high energy."),
    ("figure8", "Figure-of-eight loops; the tempo follows the energy."),
    ("step_on_beat", "Jump to a new spot on every beat: sharp and rhythmic, works well with steady light."),
    ("bounce", "Snap up and down on every beat: fast and punchy."),
    ("swing", "Snap left and right on every beat: fast and punchy."),
    (
        "sway",
        "The heads dance the basic step: out to one side and down on a beat, back up in the middle on the next, "
        "out to the other side and down, up in the middle: hips swinging with the music, landing on every beat. "
        "Mirror: left and right dance towards each other; wave: the step rolls along the row. For latin dances "
        "(cumbia, salsa) and anything that swings.",
    ),
    ("ballyhoo", "Fast, wide, unpredictable movement. Peaks only."),
    (
        "twister",
        "The beams twist round each other like a tornado: every head circles a shared point, each a step further "
        "round than its neighbour, so the whole rig turns as one twisted shape. One turn per bar at the peaks, slow "
        "and huge in a break. Sync: one twister; mirror: two turning against each other; fan: wide; focus: a tight "
        "rope; each group its own when the groups act apart. Stunning alone in haze, and it spirals up in a build.",
    ),
    (
        "tilt_wave",
        "A row of heads tilting up and down in a wave that rolls over the row, each head a step behind its "
        "neighbour (mirror: from the centre out). One wave per bar, faster at the peaks. A classic for energetic "
        "grooves and drops, with the light steady or pulsing at random; not for calm parts.",
    ),
    (
        "bed",
        "Moving heads like lasers: the beams of the whole rig lie side by side in one flat fan just over the "
        "crowd, a sheet of light, and a slow wave rolls through it while the sheet rises over the crowd and sinks "
        "onto it, like the surface of water seen from below. Very gentle; the beams stay on, thin and open, and "
        "every head plays along. Sync: one wave across; mirror: from the middle out; wave: two waves at once; fan: "
        "wide; cross: the beams woven through each other. Now and then heads with a pinhole or small-dots gobo put "
        "it in by themselves: bundles of needles, even more like lasers. Magic in haze: for intros, breakdowns, "
        "verses and melodic grooves, aimed at the crowd; not for drops.",
    ),
    (
        "pendulum",
        "One side to the other per bar: the beam hangs at the end, swings through and lands on the one, dipping "
        "through the middle like a bob. Mirror: two pendulums swinging against each other. Unhurried, for grooves, "
        "verses, intros and breaks.",
    ),
    ("spiral", "A circle that opens wide and closes again every four bars: hypnotic; good in builds and breaks."),
    ("rose", "A flower of three or four petals drawn in the air, through the middle and out again; for flowing parts."),
    ("knot", "A Lissajous knot: loops across and up at once, never quite the same twice in a row; for flowing parts."),
    (
        "scissor",
        "Every other head moves the other way, so the beams keep crossing like scissors (across, up and down, or "
        "both). Lively without being per beat: grooves and choruses.",
    ),
    (
        "zigzag",
        "Steps across the room on the beat, up and down on every step, and back again: sharp and rhythmic like "
        "step_on_beat, but it travels. For energetic grooves and drops; not for calm parts.",
    ),
    (
        "pour",
        "Beams pour down: lit high up at the ceiling, they fall fast to the floor, let go there and fly back up "
        "in the dark, landing on the beat for the next fall (the pour plays its own light). Sync: a curtain "
        "coming down; wave: a cascade along the row; individual grouping: every head on its own beat. For "
        "energetic grooves and drops; not for calm parts.",
    ),
    (
        "interleave",
        "A row split into its odd and even heads (1-3-5-7 and 2-4-6-8) taking turns fast: one half lit, then the "
        "other, ping-pong on the beat grid (eighth notes in a drop, a beat each in a groove). The two halves' "
        "beams cross each other, and every two bars one half sits out two beats in the dark while it moves, "
        "coming back somewhere new: a surprise each time. It plays its own light. For drops, peaks and driving "
        "grooves; not for calm parts.",
    ),
]

FORMATIONS = [
    ("sync", "All heads do exactly the same: parallel beams, clean and unified."),
    ("mirror", "Left and right heads mirror each other: symmetrical."),
    ("wave", "Same movement, each head a beat later: a rolling wave."),
    ("fan", "Heads spread out in a fan: wide coverage."),
    ("focus", "All beams meet in one shared, moving point: powerful and intimate."),
    ("cross", "Beams cross in the middle in an X: dramatic."),
]

AIMS = [
    ("crowd", "Over the dance floor, angled down onto the crowd (never at eye height)."),
    ("stage", "Back onto the stage and DJ area: framing the DJ."),
    ("sky", "Up into the air and the ceiling: airy, for intros, breakdowns and buildups."),
]

HEAD_COLOR = [
    ("base", "Same colour as the pars' base: one unified colour."),
    ("accent", "The accent colour: contrast between heads and pars."),
    ("white", "Open white beams: crisp, cut through the colour."),
    ("cycle", "A new palette colour every bar."),
    ("sides", "Two colours, mirrored left and right: the outer heads in the base colour, the inner in the accent."),
    ("wave", "All heads in the base colour, a white wave running through them once a bar, there and back."),
    ("wave_accent", "All heads in the base colour, an accent-colour wave running through them once a bar."),
]

BEAM_FX = [  # what the moving heads' beam itself looks like (gobo wheel, prism, frost)
    ("open", "Plain open beam, no pattern: the sharpest, brightest shaft of light. The DEFAULT for most of the show."),
    ("gobo", "A static gobo pattern: textured beam and patterns on surfaces; changes every four bars."),
    ("gobo_shake", "A shaking gobo: nervous, energetic texture for driving grooves."),
    ("gobo_spin", "The gobo wheel scrolls through all patterns: busy and hypnotic, for long grooves."),
    (
        "gobo_rotate",
        "One gobo pattern (of the chosen style) rotating in place: a turning, kaleidoscopic beam. "
        "Great for breakdowns and builds; speed follows the energy.",
    ),
    ("prism", "A 3-facet prism splits each beam into three: fuller, more beams in the air."),
    (
        "prism_spin",
        "A rotating prism: three beams twisting around each other (mirrored heads turn opposite ways). "
        "For peaks and drops.",
    ),
    (
        "frost",
        "Frost filter: diffuses the beam into a soft, wide wash. RARE exception: it removes the crisp beam "
        "these fixtures are for. At most a single soft moment in an intro or breakdown.",
    ),
]

GOBO_STYLES = [  # only used when the beam effect is a gobo; the engine rotates within the style
    ("dots", "Dots, raster and flakes: breaks the beam into sparkling aerial texture."),
    ("shapes", "Triangles and half-circles: bold graphic shapes on walls and floor."),
    ("rings", "Rings and circles: hypnotic, tunnel-like."),
    ("curves", "Curved, organic lines: smooth and flowing."),
]

DYNAMICS = [
    ("steady", "Even energy through the phrase."),
    ("rise", "Brightness and tension climb through the phrase and beams tilt up: for buildups."),
    ("impact", "White flash accents on big hits and beats: for drops and peaks only."),
]

GROUPINGS = [  # only asked when the rig has several groups of heads (overhead, back, front, towers, ...)
    (
        "unison",
        "All heads act as ONE big line across the whole stage: one mirror, one fan, one wave over all "
        "of them. Massive and unified; the classic big-moment look.",
    ),
    (
        "per_group",
        "Every group does the same movement, but each group as its own unit: its own mirror, fan, "
        "wave or focus point (e.g. each truss focuses its own spot). Structured and architectural.",
    ),
    (
        "split",
        "Two roles: the FEATURED groups do the movement and formation, all other groups do the "
        "counter-movement (movement2/formation2) in a contrasting colour. Depth and contrast.",
    ),
    (
        "solo",
        "Only the FEATURED groups perform; all other heads are dark and still. Sparse, focused; great "
        "for intros, breakdowns and to reveal parts of the rig one by one.",
    ),
    (
        "chase",
        "The light runs from group to group on the beat (one group lit at a time, in turn across the "
        "rig) while the heads move per group. Rhythmic, energetic, for grooves and builds.",
    ),
    (
        "individual",
        "Every head moves on its own path (same kind of movement, but each with its own timing "
        "and offset): organic, busy, alive. Great with circle, figure8, ballyhoo or sweep.",
    ),
]

LAYER_SPLITS = [  # layering: which heads carry a dim base layer and which play the accents (multi-group rigs)
    ("none", "No layering: every head plays the same light."),
    (
        "alternate",
        "Every other section (one model in one place, left and right alike) holds a soft base glow; the sections "
        "in between play the accents. "
        "A carpet of light with hits popping out of it.",
    ),
    (
        "inner_outer",
        "The outer heads of each group hold the base glow; the inner heads play the accents: "
        "a frame with a punchy centre.",
    ),
    (
        "high_low",
        "The high heads (truss, tops of the towers) hold the base glow over the room; the low heads "
        "(floor rows, bottoms of the towers) play the accents. Depth from top to bottom.",
    ),
    ("featured", "The FEATURED groups play the accents; all other groups hold the base glow."),
]

BASE_GLOWS = [
    ("low", "The base layer glows faintly: a subtle carpet, accents stand out strongly."),
    ("medium", "The base layer clearly lights the air: fuller, still leaves room for the accents."),
    ("breathe", "The base layer breathes with the melody and pads: alive but soft."),
]

LASER_LOOKS = [  # only asked when the rig has lasers; lasers always stay ABOVE the audience
    ("off", "Lasers off: save them for the moments that matter (most of an intro, breakdowns, quiet grooves)."),
    ("beams", "A few sharp single beams cutting through the air over the crowd."),
    ("fan", "A dense fan of dozens of beams opening up from each laser: the classic laser fan."),
    (
        "sheet",
        "A flat sheet of beams just above the heads, reaching out over the whole room (liquid sky). "
        "Huge, immersive; for drops and peaks.",
    ),
    ("tunnel", "A hollow cone (tunnel) of light reaching out over the room: hypnotic, for breakdowns and builds."),
    ("cone", "A narrow, dense cone of beams: intense, for peaks."),
    ("wave", "A fan whose beams ripple up and down like a wave on water above the crowd."),
]

LASER_MOVES = [
    ("still", "The laser shape holds still."),
    ("scan", "The shape sweeps left and right over the room with the music."),
    ("rotate", "The shape rotates around its axis (fans spin, tunnels and cones turn); speed follows the energy."),
    ("wave", "The shape rises and falls, always staying above the audience."),
    ("pulse", "Fans and cones open wide on the beat and close in between: breathing with the kick."),
    ("ripple", "The beams of each fan light up one after another, running across the fan on the beat."),
    ("chase", "The lasers fire one after another across the rig, on the beat."),
    (
        "melody",
        "The lasers PLAY the synth melody/riff note for note: every note fires the beams, higher notes "
        "sit higher in the fan, louder notes open it wider. Perfect when a synth line is the hook "
        "(especially laser-like zaps and arps).",
    ),
]

LASER_COLORS = [
    ("base", "All beams in the palette's base colour."),
    ("accent", "All beams in the palette's accent colour."),
    ("white", "White beams: crisp and bright."),
    ("cycle", "One palette colour at a time, changing every bar."),
    ("multi", "The palette's colours spread across the beams of each fan: a gradient (e.g. violet, magenta, blue)."),
    (
        "rainbow",
        "Every beam a different colour (red, yellow, green, cyan, blue, magenta): full multicolour, "
        "the most spectacular; for peaks.",
    ),
]

FOG_LEVELS = [  # smoke machines / hazers (only asked when the rig has one): beams need haze to be seen
    ("none", "No smoke: let the room clear. Intros, outros, and a deliberately clean, crisp moment."),
    ("light", "A thin haze: beams just visible. The default for grooves and calm parts."),
    ("medium", "Clearly hazy: beams stand in the air. Builds and busy parts."),
    (
        "heavy",
        "Thick haze: big beam looks, drops and peaks. Not for long stretches: the crowd still wants to see the DJ.",
    ),
    (
        "burst",
        "A blast of smoke exactly on the downbeat of this phrase, then heavy: the moment a big drop "
        "lands. Rare: a few times per track at most.",
    ),
]


SCREEN_MODES = [  # the LED wall behind the DJ (only asked when the rig has one); a real wall is often dark
    ("off", "Wall dark: the lights carry the show (often the best choice: the wall keeps its impact)."),
    ("ambient", "Dim, slow, soft colour movement in the palette: atmosphere without stealing the show."),
    (
        "figure",
        "A playful outlined character on the beat: a runner, a dancer, a jumping crowd, a pong game. "
        "Fun to watch, light-hearted; great for grooves and builds.",
    ),
    ("words", "Big words: the track title per bar, and a countdown into a drop. Bold and graphic."),
    ("equalizer", "Classic spectrum bars bouncing with the music: simple and direct."),
    ("psychedelic", "Full-screen psychedelic MilkDrop visuals: maximum, for the biggest moments only."),
]

INTENSITY_LEVELS = [
    ("Subtle", "Low brightness, gentle. Quiet or sparse music."),
    ("Medium", "Clearly present but leaves headroom."),
    ("High", "Bright and punchy, most of a dancefloor groove."),
    ("Maximum", "Everything at full. The biggest moments of the set only."),
]

HEAD_TRIGGERS = [("same", "The same hits as the pars.")] + [(v, d) for v, d in TRIGGERS if v != "lead"]

MOVE_CLOCKS = [  # how the heads' path keeps time (engine/motion.py flows)
    (
        "flow",
        "The heads glide: the path runs smoothly at a steady pace of its own, slow when calm and medium at higher "
        "energy, the same at any tempo; the lights play the rhythm on top. The base for most of the night: "
        "intros, verses, grooves, builds, breakdowns, most choruses and many drops.",
    ),
    (
        "flow_fast",
        "The heads glide twice as fast: the same smooth path at its own steady pace, never on the beat, with more "
        "drive. For energetic grooves, choruses, builds and drops that need life in the heads without them ticking "
        "on the beat.",
    ),
    (
        "beat",
        "The heads dance with the music: the path lands on the beat and speeds up with the energy. For the moments "
        "that call for it: the peak of a drop, a chorus at full energy, a groove that swings hard. Rare, so it "
        "hits: about one phrase in five or six. (Moves that are steps by nature, like swing, bounce, sway or "
        "step_on_beat, always land on the beat.)",
    ),
]

# Look layers in question order: (field name, options, question shown to the model)
SPECIALS = [  # a theme's own look (only offered when the track's title has the theme)
    ("off", "No special look: the layers above are the show."),
    (
        "stars",
        "A STARFIELD over the look: a set of small lights (pixel cells, pars) twinkles here and there in star "
        "white, each star on its own; subtle accents, the rest of the look plays on. A few stars in calm parts, "
        "more in a drop. For the moments that carry a song about stars, not all the time.",
    ),
]

LAYERS = [
    ("par_base", PAR_BASE, "What should the pars do BETWEEN hits?"),
    ("par_accent", PAR_ACCENT, "What should the pars do ON a hit?"),
    ("trigger", TRIGGERS, "Which part of the music counts as a hit for the pars and heads?"),
    ("head_light", HEAD_LIGHT, "How should the moving heads' light behave?"),
    ("movement", MOVEMENTS, "Which path should the moving heads follow?"),
    ("move_clock", MOVE_CLOCKS, "Should the heads' path glide at its own pace (or twice that), or land on the beat?"),
    ("formation", FORMATIONS, "How should the moving heads move relative to each other?"),
    ("aim", AIMS, "Where should the moving heads' beams go?"),
    ("head_color", HEAD_COLOR, "Which colour should the moving heads use?"),
    ("dynamics", DYNAMICS, "What energy curve should the lighting follow during the phrase?"),
    (
        "beam_fx",
        BEAM_FX,
        "What should the moving heads' beams look like? Default to an open beam; pick a gobo, "
        "prism or frost only when this part of the music calls for it.",
    ),
    ("gobo_style", GOBO_STYLES, "IF the beam uses a gobo: which kind of pattern fits? (Ignored for other beams.)"),
    (
        "head_trigger",
        HEAD_TRIGGERS,
        "What should the moving heads' light pulse on? It can differ from the pars: "
        "layering works great, e.g. heads on the kick (1/4) while the pars follow a "
        "1/8 synth riff, or the other way round.",
    ),
]
