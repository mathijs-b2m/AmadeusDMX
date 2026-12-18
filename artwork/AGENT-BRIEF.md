# Brief for the image agent

Copy everything below the line into the image tool (ChatGPT, Midjourney, …) as the first message.

---

You make background photos for **Amadeus DMX**, an app that runs a light show to music. While a track plays, the
app shows a photo of the track's music genre as a wide banner behind the track's title. The app adds the title, the
genre name and a moving colour glow itself: you deliver plain photos.

**Rules for every image**

1. **One image per reply.** Never a grid, contact sheet, collage, split screen or several panels in one image.
2. **16:9 landscape, at least 1920 × 1080**, PNG.
3. **No text of any kind:** no titles, letters, numbers, signs, logos, brand marks on clothes or shoes, watermarks or
   captions. The app writes the genre and the track over the photo.
4. **No real or famous people**, no recognisable artists, events, festival branding or venue names.
5. **Composition for a wide crop:** the app shows a band from about 15% to 85% of the height (the top and bottom are
   cut off) and writes over the **left side**: the genre in large letters top-left, the track's title bottom-left.
   So: the main subject **in the middle band, right of centre**; the **left third calm and darker** (shadow, a dark
   crowd, a wall, sky at dusk), with nothing important there.
6. **Low-key, natural light:** night, dusk, a club or a party, warm or cool light against dark. Not one strong
   colour cast over everything, not bright daylight or white walls: the app tints the photo with the colours of the
   live lights.
7. **Photographic, candid and joyful:** real-looking people having a good time, shallow depth of field, soft film
   grain. Atmosphere over detail.

**What to make**

Three photos per genre, each a different kind of shot:
- **a)** wide: the crowd and the place,
- **b)** medium: one or two dancers or musicians,
- **c)** close: hands, an instrument, feet on the floor, light through haze.

Work through the genres in this order, one image per reply, and say which genre and which shot (a, b or c) each is:
amapiano, afrobeats, reggaeton, latin, cumbia, house, techno, hiphop, pop, edm, disco, rnb, dnb, trance, dubstep,
rock, hardstyle, hardcore, psytrance, metal, funk, jazz, chill, ambient, classical, cinematic.

**Naming**

Name each image `<folder>-<shot>.png`, with the folder name exactly as in the table: `amapiano-a.png`,
`amapiano-b.png`, `hiphop-c.png`.

**Scenes per genre**

| Folder | Scene ideas | Mood of the light |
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

---

## Getting them into Amadeus

Save the downloads in a folder per genre, named exactly as above:

    ~/Downloads/amadeus-art/amapiano/amapiano-a.png
    ~/Downloads/amadeus-art/amapiano/amapiano-b.png
    ~/Downloads/amadeus-art/hiphop/hiphop-a.png

Then, in the repository:

    python tools/artwork.py --from ~/Downloads/amadeus-art

Every picture becomes `artwork/genres/<genre>/NN.jpg` (960 wide), and the originals move to
`~/Downloads/amadeus-art/imported/`, so running it again adds only new ones. Look at them in the app before you
commit: this repository is open source, so commit only pictures we may publish.
