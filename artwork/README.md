# Genre artwork

The picture behind the track card while a track plays: `genres/<genre>/01.jpg`, `02.jpg`, … A genre holds as many
pictures as you like; each track always gets the same one of its genre's, and different tracks spread over them.
Genres without pictures keep the plain card.

Add one with

    python tools/artwork.py amapiano ~/Downloads/rooftop.png

or a whole folder of genre-named subfolders with `python tools/artwork.py --from ~/Downloads/amadeus-art`.
To have an image generator make them, give it [AGENT-BRIEF.md](AGENT-BRIEF.md).

It shrinks the picture to 960 pixels wide as a JPEG and gives it the next number. Commit only pictures we may
publish: this repository is open source and the apps ship them.

Genre folders (`amadeus/audio/genre.py`): cinematic, classical, ambient, edm, chill, house, techno, trance,
psytrance, hardstyle, hardcore, dnb, dubstep, hiphop, rnb, pop, rock, metal, reggaeton, cumbia, afrobeats,
amapiano, latin, disco, funk, jazz.

## How the card shows it

- The playing track sits on a banner across the top of the card: 330 × 124 points (about 2.7 : 1), and 480 × 210
  (about 2.3 : 1) in *Perform Only*. A 16:9 picture fills its width and is cropped top and bottom: the middle 67% of
  its height shows, 78% in Perform Only.
- The artist and title sit along the bottom left in large white type over a dark fade (the bottom quarter); the
  genre chip sits in the top-right corner.
- The picture takes on the colours the lights play and glows with them: keep it natural in colour, the show tints it.

So a good picture:

- **16:9 landscape**, at least 1920 × 1080.
- **The subject in the middle band:** between about 15% and 85% of the height, best right of centre. Nothing
  that matters at the top or bottom edges.
- **A calm, darker bottom left** for the title, and a quiet top-right corner for the genre chip.
- **No text, titles or logos** in the picture. The chip already names the genre; words get cut off and fight with
  the track titles.
- **Low-key, rich light:** night, dusk, stage light, glowing colour against dark. Bright white skies or white walls
  turn grey under the wash.
- **The genre's mood** in the light (see each genre below); the show's own colours glow over it.
- **Atmosphere, not detail:** a crowd, hands, a dancer, light, a place. Fine detail disappears at this size.
- **No brands, no real or famous people, no copied artwork**, nothing that looks like a known event, venue or
  festival's branding.

## The prompt

Fill in the scene and colours from the list below:

> Cinematic wide 16:9 photograph, night-time music scene: **[SCENE]**. Main subject centred in the middle band of
> the frame, calm empty areas at the top and bottom edges. Low-key lighting, deep shadows, rich glowing colour in
> **[COLOURS]**, shallow depth of field, soft film grain, authentic and joyful, people seen candidly, no posing. No
> text, no letters, no logos, no brand names, no watermarks, no recognisable celebrities.

For a set that belongs together, keep the same style words for every picture of one genre, and vary the scene.

## Scenes and colours per genre

| Genre | Scene ideas | Colours |
|---|---|---|
| amapiano | rooftop party at dusk above a city skyline; a dancer in a bucket hat mid-step; hands on keys under warm light; a township street party under string lights | deep violet, amber, gold, rose, midnight blue |
| afrobeats | an open-air party at golden hour, colourful prints in motion; a crowd with raised hands under warm lamps; a dancer spinning on a lit dance floor | warm orange, green, gold, magenta |
| reggaeton | a packed club with red and purple haze; a dancer silhouetted against neon; a street party at night with car lights | magenta, purple, hot red, gold |
| cumbia | a village fiesta at night under paper lanterns; couples dancing in a plaza; an accordion player in warm light | yellow, orange, red, turquoise |
| latin | a salsa couple turning on a dark dance floor; a beach bar party at night; congas under spotlight | coral, gold, turquoise, red |
| house | a warehouse crowd under one warm spotlight; hands up in soft haze; a DJ's hands on a mixer, backlit | warm amber, teal, soft magenta |
| techno | a dark industrial hall cut by white and red beams; a lone dancer in a laser grid; concrete, fog, strobes | cold white, red, steel blue |
| trance | a festival crowd under sweeping beams at sunrise; arms raised into blue laser fans | cyan, violet, white |
| psytrance | a forest festival at night, UV-lit fabrics and fractal decor; dancers in glowing paint | UV purple, acid green, magenta |
| edm | a festival main stage with fireworks and CO2 jets; a sea of hands and confetti in beams | electric blue, pink, white |
| hardstyle | a massive stage with flames and red beams; a crowd jumping in red haze | red, black, white |
| hardcore | a dark hall with strobes and a moshing crowd; heavy red-white contrast | red, white, black |
| dnb | a basement rave with green and blue lasers; fast motion blur of a dancing crowd | green, cyan, deep blue |
| dubstep | heavy bass shaking a dark room; purple lasers through thick fog; a crowd headbanging | purple, acid green, black |
| hiphop | a block party at night under streetlights; a rapper's silhouette on stage with a crowd; a cypher in a parking lot | gold, deep blue, warm white |
| rnb | a moody lounge in soft red light; a singer on a small stage in velvet shadows | wine red, rose gold, deep purple |
| pop | a bright concert with confetti and colourful lights; friends singing along in a crowd | pink, sky blue, yellow |
| rock | a guitarist backlit on a smoky stage; a crowd with fists in the air | amber, red, white |
| metal | a stage drowned in fire and white strobes; long hair flying in silhouette | fire orange, cold white, black |
| disco | a mirror ball scattering light over a dance floor; dancers in sequins on a lit floor | gold, magenta, silver |
| funk | a band with horns on a warm small stage; a dancer in flares under coloured spots | orange, brown, purple, gold |
| jazz | a smoky club, a saxophone in a single spotlight; a double bass in warm shadow | amber, deep blue, smoke grey |
| classical | an orchestra under warm concert-hall light seen from the dark stalls; a violin bow in light | warm gold, deep red, black |
| cinematic | a vast dark landscape with one beam of light; an orchestra in silhouette before a glowing screen | deep blue, gold, steel |
| ambient | mist over water at blue hour; soft light drifting through fog; a quiet room glowing | soft teal, lavender, pale gold |
| chill | a sunset terrace with lounge chairs and soft lamps; a beach at dusk with a small speaker | peach, warm orange, soft blue |
