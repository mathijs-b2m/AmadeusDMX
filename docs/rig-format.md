# Sets, rigs and placements

Two kinds of files describe your lighting, because they change for different reasons:

| | What it is | How many | File |
|---|---|---|---|
| **Set** | Your gear: the fixtures you own, their DMX mode and address, calibration, where the DMX goes, safety, the decision model | usually one (two while you try things) | `config/sets/<name>.json` |
| **Rig** | A venue: the stage's size, trusses and towers, the LED wall, zones, and where each set's fixtures hang on it | one per venue | `config/rigs/<name>.json` |

A show runs with one set placed on one rig. The active ones are named in `config/active-set` and
`config/active-rig`; commands take `--set NAME` and `--rig NAME` to pick others. A fresh checkout starts with
copies of `examples/sets` and `examples/rigs`. `config/` is not in git: it is yours. An example a later
version adds is copied in once; each folder's `.examples` remembers what it was given, so an example you
deleted stays gone. The apps list the examples apart from yours (*Examples* under *Your Sets* and *Your Rigs*).

The usual flow (the Mac app's set-up assistant does exactly this):

1. **Make a set**: add your fixtures (the Set page, `amadeus set NAME --new` + `amadeus patch …`, or the setup page).
2. **Make a rig**: from a template (an empty room, two stands, a truss over the booth, a club, a concert stage,
   a round truss),
   then move and add trusses in the rig editor (`amadeus rig NAME --template club`).
3. **Place the set on the rig**: auto-mount (`amadeus rig --automount`, or *Auto-Mount* in the rig editor), or
   drag fixtures onto the trusses: one by one, or a whole group at once.

Mount the same set on another rig and the first rig keeps its placements: each rig remembers, per set, where
every fixture hangs.

## The set file

```json
{
  "description": "My gear",
  "artnet": {"ip": "2.0.0.10", "port": 6454, "fps": 40},
  "output": {"type": "sacn"},
  "safety": {"max_flash_hz": 4, "master": 1.0},
  "director": "openai",
  "fixtures": [
    {"id": "fuze1", "fixture": "beamz/fuze75b-beam", "mode": "12ch", "universe": 1, "address": 1,
     "pan_invert": true, "pan_home_deg": 360}
  ]
}
```

Per fixture: `id`, `fixture` (the library key, `fixtures/<brand>/<model>.json`), `mode`, `universe`, `address`,
and calibration (`pan_invert`, `tilt_invert`, `pan_home_deg`, `tilt_home_deg`, …). `output` is optional (absent:
Art-Net to `artnet.ip`); see `amadeus/dmx/outputs.py`. There is no flash limit unless one is switched on: in the apps' Settings ›
General for every set (`config/flash-limit.json`), or by a set itself with `safety.limit_flashes: true` (then no light flashes
faster than its `max_flash_hz`; see [safety.md](safety.md)). `safety.strobe_free` leaves out every flash
(`amadeus/engine/rolls.py`). (`allow_fast_strobe`, from before, is no longer read.) `safety.max_fog` (0..1, default 0.7) caps how hazy smoke
machines make the room ([fixture-catalog.md](fixture-catalog.md)).

Discharge lamps ("Lamp on" on one of a fixture's channels) are struck for a few seconds when the show's output
starts (`amadeus/dmx/lamps.py`); the show never switches a lamp off.

## The rig file

```json
{
  "description": "Club Rotterdam",
  "stage": {"width_m": 10, "ceiling_m": 7, "room_depth_m": 15, "eye_safety": false,
            "room_volume_m3": 1800, "fog_clear_s": 300},
  "trusses": [
    {"id": "front", "type": "quatro", "length_m": 8.5, "x_m": 5, "y_m": -1.0, "z_m": 4.5},
    {"id": "towerL", "type": "quatro", "length_m": 4, "x_m": 0.3, "y_m": -1.0, "z_m": 2, "vertical": true}
  ],
  "screen": {"width_m": 5.5, "pixels": [768, 384], "panel_px": 128},
  "zones": [],
  "placements": {
    "my-set": {
      "fuze1": {"truss": "front", "truss_pos_m": -2.4, "truss_side": "under", "mount": "hang",
                "x": 0.26, "y_m": -1.0, "z_m": 4.08}
    }
  }
}
```

`stage.deck_m` is the stage's height above the hall floor (default 0: the stage is the floor). Heights (`z_m`, a
truss's `z_m`, `ceiling_m`) count from the hall floor, so on a 1.5 m stage a fixture standing on it has `z_m` 1.5;
auto-mount puts its floor rows on the deck, beams land on it, and the hang sheet gives a stage truss's height above
the stage as well.

Looks where all the beams meet (focus, cross) pass the DJ's head at least 0.8 m off: the rig's middle is where the DJ
stands, and the meeting point would otherwise land on them. Other looks may sweep over the DJ as they like.

`stage.room_back_m` says how far behind the stage's front edge the room's back wall stands; without it the wall
stands 1.5 m behind the rig. The room's whole length is `room_back_m` plus `room_depth_m`, so a room of 6 × 8.5 m with
a 3.4 m ceiling is `"room_width_m": 6, "room_back_m": 2.5, "room_depth_m": 6, "ceiling_m": 3.4`. The apps' room button
(next to Fly) shows those walls and the ceiling and keeps the camera inside them. Only how it is drawn.

`stage.dj_floor: true` puts the DJ on the floor at a lower, narrower console, with no riser under them (and no low
deck on a big rig; on a raised stage they stand on the stage). It only changes how the stage is drawn.

`stage.outdoor: true` is an open-air stage: there is no ceiling (`ceiling_m` and the ceiling guard are ignored),
the sky aim goes higher and wider, the directors aim at the sky far more often (the AI is told it is an outdoor
show), and smoke clears in about a minute instead of five. Indoors nothing changes: the ceiling guard keeps
beams off the ceiling.

**Light stands.** The cheaper kind of truss: a tube of about 40 mm on tripod stands instead of a 30 cm box truss.
`"type": "bridge"` is a light bridge, a bar with a stand under each end; `"type": "tbar"` a T-bar stand, a short bar
on one stand under its middle. `z_m` is the bar's height and the stands go down to the floor. Fixtures clamp to the
tube on the same four sides as on a box truss, only closer to it. `min_height_m`/`max_height_m` (how low and high
it goes) are the maker's figures and the editor keeps it in that range; `max_kg` is what the maker says it takes,
for your information only. The editor offers a 3 m bridge up to 3 m (60 kg), a 3 m bridge up to 2.65 m
(25 kg), a 1.2 m T-bar stand up to 3.5 m (50 kg) and a 1 m one up to 2.5 m (10 kg), the usual budget ones; any
other size works.

```json
{"id": "bridge", "type": "bridge", "length_m": 3, "x_m": 4, "y_m": -0.8, "z_m": 3, "max_kg": 60, "max_height_m": 3}
```

**Flight cases.** A road case standing on the floor, used as a riser for moving heads, as mobile DJs and small
stages often do: `"type": "case"`, `length_m` across, `depth_m` front to back, `z_m` the height of its lid,
`x_m`/`y_m` its centre and `rot_deg` as on a truss. It carries one or two fixtures standing on its lid: one alone
stands in the middle, two side by side a quarter of the case from each end. The editor offers a 1 × 0.6 m twin-head
case (lid at 0.7 m), a 1.2 × 0.6 m trunk (0.9 m) and a 0.6 m rack case (1 m); any other size works. Auto-mount puts
two heads of a model on each case first.

```json
{"id": "case1", "type": "case", "length_m": 1, "depth_m": 0.6, "x_m": 1.5, "y_m": -0.5, "z_m": 0.7}
```

**Round truss.** A truss with `"shape": "circle"` hangs flat as a full circle, or as an arc of `arc_deg` (180: a
half circle), `diameter_m` across; `x_m`/`y_m` are the circle's centre and the middle of an arc faces the audience
(turned by `rot_deg`). Round truss is sold in a few sizes: the editor offers Ø 2, 3, 4, 5, 6 and 8 m (any other
diameter works). Its `length_m` is the length round the arc and follows the diameter and the arc. A fixture's
`truss_pos_m` is measured round the arc from its middle, to the right seen from the audience; it is turned with the
arc, so its front faces out of the circle, and the truss's `front` face is the outside, `back` the inside.

```json
{"id": "ring", "type": "quatro", "shape": "circle", "diameter_m": 4, "arc_deg": 360, "x_m": 5, "y_m": -2.6, "z_m": 4.5}
```

Moving heads on a ring play it as a circle (`amadeus/engine/rings.py`): they are a group of their own (`ring`),
and the formations take its shape: `fan` is a crown of beams out of the circle, twisting with the movement;
`focus` a cone of beams to one point; `cross` a twisted hourglass; `wave` (and the tilt wave) runs round the ring.
`sync` and `mirror` stay as they are. Pars on a full ring chase round it. Auto-mount spreads fixtures evenly round a
full circle; strobes and blinders stay on a straight truss when there is one.

**Scaffold.** A truss with `"type": "scaffold"` is the wall of tube a festival stage is built against, standing on
the floor: standards about `bay_m` apart (default 2.5), ledgers about `lift_m` above each other (default 1), braced,
in two frames `depth_m` apart (default 1). It moves, turns and stretches like a straight truss: `length_m` is its
width, `x_m`/`y_m` its centre and `z_m` its top; the standards and ledgers share its size evenly.

```json
{"id": "wall", "type": "scaffold", "length_m": 16, "x_m": 8, "y_m": -7.5, "z_m": 9, "depth_m": 1, "bay_m": 2.5, "lift_m": 1}
```

Fixtures clamp to the ledgers of its front frame: `truss_pos_m` along it from its centre, `truss_lift` which ledger
(1 is the lowest; without one the top), `truss_side` as on any truss. 3 or more heads on a ledger are a row of their
own; fewer, stacked up the sides, are columns. Heads on a scaffold play out to the audience unless it has an `aim`.
The rig's LED wall hangs on the front of the widest scaffold that faces the audience (auto-mount keeps clear of it).
`stage.deck_scaffold: true` draws a raised stage on open tube; the `festival` template has all of this.

**LED wall.** `screen` puts an LED wall behind the DJ (`true`, or a dict). `pixels: [w, h]` is its resolution, as
its LED processor maps it (6 × 3 panels of 128 px: `[768, 384]`): it sets the wall's shape, in the apps and for
auto-mount, and the animations lay themselves out for it (a long ribbon or a tall pillar as well as 16:9). A wall
taller than 16:9 stays under the ceiling. `panel_px` is one panel's size in pixels, for the hang sheet. Without
pixels the wall is 16:9. Where the picture goes on the computer's video output is not the rig's business: that is
the app's LED Wall Output (the display, and the wall's rectangle on it).

**Carré.** A truss with `"shape": "carre"` is a rectangle of box truss standing on its own four legs (a tower in
each corner, down to the floor), as round a DJ booth on the dance floor or at a trade-fair stand: `width_m` across
the stage and `depth_m` up and down it (before `rot_deg` turns it), `x_m`/`y_m` its centre and `z_m` the frame's
height. The editor offers 3 × 3, 4 × 3, 4 × 4 and 6 × 4 m with 3 m legs (any other size works). Its `length_m` is
the frame's perimeter. Like a full round truss it has no ends: a fixture's `truss_pos_m` is measured round the
frame from the middle of its front side, towards stage right first; its `front` face is the outside, `back` the
inside, and fixtures keep 25 cm clear of the corners. Fixtures clamp to the frame (put a tower next to it for
fixtures on a leg).

```json
{"id": "carre", "type": "quatro", "shape": "carre", "width_m": 3, "depth_m": 3, "x_m": 4, "y_m": -0.5, "z_m": 3}
```

Moving heads on a carré play it like a ring (below): a group of their own, crowns of beams out of it, cones and
twisters, waves running round it. Auto-mount spreads fixtures mirrored along its sides.

**Where a truss's heads play.** A horizontal truss can say where the moving heads on it aim: `"aim": "audience"`
(out towards the crowd, never back at the stage: a director's aim at the stage becomes the crowd, and a ring's crown
stays in front of it) or `"aim": "down"` (onto the crowd under it: the director's crowd and stage aims become
straight down, a ring's crown hangs down all round it; an aim at the sky still goes up). Without `aim` it is
automatic: a truss whose centre is at least 1 m in front of the stage edge hangs over the crowd and plays down, any
other plays wherever the director aims. The rig editor sets it per truss (Lights › Aim).

Coordinates are metres: `x` across the stage (a fixture's `x` is a fraction of `stage.width_m`, a truss's `x_m`
is metres), `y` towards the audience (0 = the stage's front edge, the back is negative), `z` height.

**Rows of tilting bars.** Tilting bars (one tilt motor for the whole bar) of one model, side by side across the
room at one depth and height, are one row: a group of heads of its own, played as one line of cells with tilt
figures bar by bar. None of a row of three or more (or of a row that reaches away from the side walls) is a wall
uplighter. A standing row points low over the floor into the room or up over the stage: `"bar_aim": "audience"` or
`"up"` on a bar (the row takes its first bar's). Without it the row's place decides: in front of a DJ on the floor
(`dj_floor`) it plays into the room, else up.

**DJ spots.** `"dj_spot": true` on a fixture's placement makes it a light on the DJ (engine/djspot.py): it plays in
no look and no group of heads, and lights the DJ all show long (blackouts, strobes, between tracks), steady, in a
soft warm white. Its level is worked out from its output (`physical.lumens`, else its watts), its beam and its
distance to the DJ, so that together the DJ spots give the DJ about 90 lux on a dark stage up to 320 lux on a bright
one. A moving head aims at the DJ (where the apps draw the booth) and zooms to frame them; a fixture without motors
shines where its `aim` points. The safety master and a ceiling on its group (`DJ spot`) still hold.

A placement's fields: `x`, `y_m`, `z_m`, `mount` (`hang`, `stand`, `floor`), `rot_deg` (turned counter-clockwise
seen from above), `aim` (`[azimuth°, elevation°]`, fixtures without motors), and on a truss `truss`,
`truss_pos_m` (from its centre along it; from its base for a tower), `truss_side` (`under`, `top`, `front`,
`back`) and `mount_roll_deg` (90 on the front face, 270 on the back). A tower has four faces, `front`, `back`,
`left` and `right`: a fixture there hangs off the face (`mount: hang`, `mount_roll_deg: 90`, `rot_deg` turning it
to that face), its base against the truss and its head pointing out; only on `top` of a tower does a fixture
stand. Tower fixtures from before tower faces stood in front of it; they are moved onto the front face when the
rig is loaded. `reverse`, `width` and `group` are
placement fields too. Fixtures on a truss are positioned by `amadeus/rig/trusses.py`; the Mac editor uses the
same rules.

`"groups"` in a rig (optional) is what the user set per group of lights by eye, in the apps' Groups panel
(`amadeus/rig/group_settings.py`): `{"overhead": {"max": 0.7}, "MAC 700": {"lead": true}}`. A group is known by the
name the panel shows: a head group's (a hand-made `group`, else where they stand: overhead, back, …), else the other
lights' hand-made group or their kind (pars, blinders, strobes, uplighters, lasers). `max` (0.05..1) is a ceiling on
the group's light: it limits, it doesn't scale, and a running show follows a change within a second. `lead` makes a
head group the main character: the calm parts are theirs alone, build-ups and grooves are led by them, drops keep the
whole rig going with them in front, they always play towards the camera, and the rest keeps its own brightness (only
a fixture brighter than them, by the library's lumens, comes down to their light; `amadeus/engine/lead.py`); it
takes effect from the next track. It is kept in the rig, not the set: the same gear in another venue can play
differently. Saving a rig from an editor leaves it as it is (`/api/groups` changes it).

**DMX output.** A set says where its universes go with `"dmx"`: per universe a device from `config/devices.json`
and which of its outputs (`{"1": {"device": "pocket", "output": 1}}`); the devices themselves (`type` artnet,
sacn or enttec_pro, `ip`, `udp_port`, `first_universe`, `outputs`, `priority`, USB `port`/`serial`) are kept apart
from the sets, see `amadeus/dmx/devices.py`. Without `"dmx"` a set uses its own `"output"`/`"artnet"` blocks
(`amadeus/dmx/outputs.py`; an Art-Net output may have a `universe_offset`).

`"artnet": {"lead_ms": 50}`: how far ahead of the music the lights are rendered (default 50 ms), for the time
your lights take to show what they are sent and the DJ software's audio buffer. The beat grid is where the music
is heard; this is the only place the rig's own delay goes.

Zones (`avoid`, `keep_in`, `laser_out`) are explained in `mac/README.md` and `amadeus/engine/zones.py`.

## The combined view

The engine reads one dict: the set's keys, the rig's `stage`, `trusses`, `zones` and `screen`, and each fixture
with its placement fields merged in (`amadeus/rig/store.py`, `compose`). This is also what `GET /api/rig`
returns and `POST /api/rig` takes; saving splits it back into the two files (`split`), keeping the rig's
placements for other sets.

A fixture the rig has no placement for **waits**: it stands in a row on the floor along the front of the stage,
and carries `"_unplaced": {…its waiting spot…}`. If it is saved still standing exactly there, it stays
unmounted; moved anywhere else, that becomes its placement. The engine runs a show with waiting fixtures too
(they light from where they stand).

An old-style file that holds both (fixtures with positions *and* the stage, as sets were before rigs) is
still accepted as `--rig path/to/file.json`; files like that in `config/sets` are split into a set and a rig
of the same name the first time the engine or the Mac app runs.

## Auto-mount

`amadeus/rig/automount.py` hangs a set the way a lighting tech would start. It reads the rig first: which
trusses mirror each other left and right of the stage (two bridges, two towers, two side trusses: **twins**,
also when they are turned in or stand a little out of line), and which hang over the stage or over the crowd.

1. **Lasers** on top of the back-most high truss over the stage, in the middle; else high on the towers (never
   below 2 m); else on stands at the back.
2. **Moving heads** under the overhead trusses (on top of a low one), each truss filled as far as the others
   by its length (a truss over the crowd half as far). A head takes the width of its housing plus 45 cm
   (75 cm at least; 50 cm on a T-bar), so a 3 m bridge carries four small heads, not seven. A model stays
   together on one truss when it fits there: beams at the back, washes at the front. Pairs go on the towers:
   one head on top (a short totem carries only that), more down its front face, never below 1.2 m. A set of 16
   heads or more keeps a quarter (beams) for the stage floor, and what the trusses have no room for stands there
   too: a row at the back of the stage, then one at its front edge. Only when the floor is full as well do the
   heads on the trusses move closer together (their housing plus 20 cm).
3. **Tilting bars** in a room whose side walls are within a metre of the stage: on the floor along those walls,
   the same number left and right (wall uplighters); anywhere else they hang with the heads.
4. **Strobes** on the front face of the front truss over the stage, in the middle; **blinders** spread over the
   rest of it.
5. **Pars** on the light stands that have room for them (a T-bar of pars; between the heads only where they
   clear them), else on the floor at the back, uplighting. **Bars** on the floor along the front edge. **Smoke
   machines** on the floor at the sides of the stage, near the back.

Everything is mirrored. Twins carry the same fixtures at mirrored places, every row is even and symmetric, and
each model sits in mirrored pairs round the middle of the stage (an odd one out in the middle); a pair is never
split over two trusses. Rows on the floor stay clear of the DJ's booth and in front of the back wall
(`room_back_m`). Each model's fixtures take its spots in name
order along the rig, the hang sheet's order (top1 at the first place from stage left, top2 at the next), so names
count along a truss like the places do; *Auto-Mount › Put in Name Order* does the same for a rig mounted before,
on the spots its fixtures already take. Fixtures that are already mounted keep
their place, and new ones go between them, clear of their housings.

## Import from a venue's documents

`amadeus rig NAME --import FILE…` builds a set and a rig `NAME` from what a venue sends (`amadeus/rig/importer/`):

- **MVR** (Vectorworks, Capture, grandMA3, Depence): every fixture with its position, the way it hangs and
  points, its GDTF type and mode, and its patch; the drawn trusses. Read as drawn with the audience at the
  bottom of the plan (+Y upstage), the origin at downstage centre on the stage floor.
- **Patch sheets** (CSV, Excel): a header row naming at least the fixture type and its address; mode, universe,
  id, position, quantity and x/y/z columns are used when they are there. "1.141", "1/141", "U1 141" and dimmer
  ranges ("1.013 > 1.019": one conventional light per channel) are understood.

Each type is found in the fixture catalogue (ours, QLC+, the Open Fixture Library, the DMXControl DDF library);
a match must name the same model
numbers, and its mode is the one as long as the document's footprint (or the spacing of the patch). Nothing
close: a conventional light plays on one dimmer channel, anything else is made from a generic template.
Hanging fixtures go on the drawn trusses, else on trusses found from their rows; fixtures without a position
are auto-mounted. The report says what was assumed (the frame, the stage size), what is a guess to check (a
near match, a mode the documents don't name, fixed lights pointing at a wall or the ceiling) and what is
missing (no patch).

- **PDFs** (patch lists, the technical rider, light plots) are read with AI and need **your own OpenAI API key**
  (Settings › Director in the app, the same key the AI director uses, or `OPENAI_API_KEY` in `.env`); without
  one nothing is sent and the report
  says so. Every page of every PDF is read: the text pages together (every patched fixture, the modes the notes
  name, the stage's size and heights, house lights left out), each drawing on its own (its plans, the audience
  side, the stage's edges or the hall's walls for the scale, every fixture symbol and its label, the trusses).
  The patch says what the fixtures are; a plan places them, matched by number or address. The scale of a plan
  comes from the sizes the rider gives (the median of what agrees); a plan that doesn't show the stage, like a
  hall plot, gets a rough scale and the report asks to check it. Answers are cached (`.cache/import`), so
  importing the same files again costs nothing.

Heights are measured from the hall floor: a raised stage gets its height (`stage.deck_m`), and what stands on
the floor stands on the deck or the hall floor (a head's tilt axis 0.3 m over it, as auto-mount puts it).
A fixture the documents don't patch waits for its address in universe 1.

**In the apps** (Mac and Windows), *Import from Documents…* on the Rigs page and in the rig editor does the same
as a job with progress (Close lets it run on, *Cancel Import* saves nothing) and shows the report. Each plan
fixtures were placed from stays with the rig as a **drawing under the rig** (`"underlays"`,
`amadeus/rig/importer/underlay.py`): shown on the stage floor in the rig editor, with show/hide, opacity and
remove. When the AI's scale was off, **Line Up…** takes two clicks on the page, the stage's front edge at stage
left and at stage right, and moves the plan's fixtures and trusses with it. The API is in
[import-ui.md](import-ui.md).

## Hang sheet

A set designed in the app still has to be hung for real. The hang sheet (`amadeus/rig/hangsheet.py`) is the paperwork for
the crew, one printable HTML page: a plan of the stage from above (the audience at the bottom), per truss and tower a
drawing and a table (which fixture goes where, measured from a named end, on which side, which way round), the
fixtures on the floor and on stands, the DMX patch to set on each fixture, and labels to stick on them. A fixture's
label is where it goes: its truss and its place counted from the stage-left end (`front 3`). Stage left is the
performer's left (x = 0); distances are to the clamp, and being 10–20 cm off doesn't matter: the order along the
truss, the way round and the address do. In the Mac app: the printer button in the rig editor (it prints the layout
as it is, saved or not); on the command line: `amadeus rig --hang-sheet [FILE]`.

**The check after hanging** (the checklist button in the rig editor) lights the fixtures one by one in the sheet's
order and selects each in the view. A moving head points its beam a known way: out in front of it and a little to
its left, down when it hangs (`hangsheet.check_dir`). What the crew sees wrong is put right in the app instead of on
the ladder: the light at another fixture's place swaps the two (their placements trade, their patch and calibration
stay), a beam elsewhere says the head pans the other way (`pan_invert`) or is turned round (its `pan_home_deg` half a
turn on; a head whose tilt is the wrong way round gives the same beam, and the same fix). Undo and Save as usual.

## Setup API

The setup pages and the Mac app use these (all JSON; `?rig=…&set=…` picks a pair other than the active one):

| Request | Does |
|---|---|
| `GET /api/sets` (or `/api/rigs`) | the sets, the rigs, the active ones, the rig templates |
| `POST /api/sets` | `{"active"}` switch · `{"name", "copy"\|"grid"}` create · `{"rename", "to"}` · `{"delete"}` |
| `POST /api/rigs` | `{"active"}` switch · `{"name", "template", "width", "height", "depth", "screen"\|"copy"}` create · `{"rename", "to"}` · `{"delete"}` |
| `GET /api/rig`, `POST /api/rig` | the set on the rig, combined (see above) |
| `GET /api/hangsheet`, `POST /api/hangsheet` | the hang sheet (HTML) of the pair; posted `{"rig": <combined dict>, "names": [set, rig]}`: of that layout |
| `POST /api/hangcheck`, `POST /api/hangcheck/fix` | the check after hanging for `{"rig": <combined dict>}`, step by step; the calibration that puts a head right (`"fixture"`, `"fix"`: `mirrored`, `turned`, `both`) |
| `POST /api/automount` | `{"ids"?, "all"?}` mount and save; with `"rig": <combined dict>` only compute the placements |
