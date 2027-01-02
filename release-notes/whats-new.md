# What's new in Amadeus DMX

<!--
The apps show this file in their What's New window, the first time they start after an update, and the release
puts its version's part at the top of the GitHub release (tools/release_notes.py).

- One part per version, newest first: `## 1.12.0`. Write what changed under `## Unreleased`: the release names it
  after its tag. A release with no part of its own gets one made from its merge commits.
- One line per change, `- `, written for the people who use the app, not for us. **Bold** works.
- A line that starts with **Mac:** or **Windows:** shows on that system only (without the label).
- `### Español` under a version: the same lines in Latin American Spanish, for the Windows app in Spanish.
-->

## Unreleased

- **Drops** no longer all land the same way. Next to the breath of darkness and the stage blinders there are six new ones: one pair of lights alone in the dark, the light closing in to the middle, a gentle sweep of the whole rig just before the hit, a swell to white, a hit that shoots from the middle out to the sides, and one full white flash that goes on as a strobe. The drops of a song differ from each other, and a song lands the same way every time you play it. In normal shows and in timecode shows for music with a beat.
- **Timecode shows** no longer go dark in the middle of a drop: the whole rig keeps glowing under the pattern, and blackouts play only where the music itself drops out. A drop always starts with every light, on the beat where the bass really comes in. Saved timecode shows are written again once.
- **Timecode shows** let you see **every kick of a drop**, also in a first drop without strobes and in hardstyle, where the distorted kick used to be missed. A song that opens without a beat, with a choir or strings for example, now **opens calm**: slow fades and slowly drifting heads until the music picks up.
- **Timecode shows** for **hip-hop and reggaeton** now play the drums: the boom and the clap each have lights of their own, it is dark where the drums stop, and a drum fill gets the whole rig, hit by hit, until the beat is back.
- **Timecode shows** follow the **melody** now: where a synth line or stabs lead, the moving heads play those notes and the other lights carry the beat. Where nothing leads, the heads play the beat. Two synth sounds that answer each other in a drop, one high and one low, go back and forth between two sides of the heads. That also goes for riffs that were missed before, in a breakdown for example.
- **djay Pro 6:** when the copy of a streamed track starts a little later or earlier than what djay plays, the show no longer runs behind or ahead: Amadeus hears the difference within half a minute and remembers it for that track. Needs djay's OSC switched on.
- **Timecode shows** hear risers: some of the heads and moving bars start low, climb with the sound while they get brighter, and are at their highest point when the riser ends, right before the drop. The other lights play on.
- Some songs, MORTEN's "London" for example, were counted a touch too fast or too slow, so the lights slowly slid away from the beat and missed fast synth stabs. Amadeus now checks the tempo against the snares and hats of the whole song. A song that was counted wrong is analyzed again the next time you play it.
- **Timecode shows** follow a **voice in a rhythm**, a chant in an intro for example: each syllable is on one side of the moving heads, the next on the other.
- **Timecode shows** play a synth stab that **buzzes** as a strobe burst: in a drop built on such stabs all heads strobe together for as long as the stab sounds, dark in between.
- **Timecode shows** play a fast rattle in a drop with the heads against each other now and then: 1, 3, 5, 7 against 2, 4, 6, 8, each beam its own way, while the other lights carry the kick. Without moving heads the pars do it.
- *Feel* tames every **timecode show** now: towards *Tranquil* the lights play fewer hits, only the strongest, let go slowly and don't strobe. Shows made from what GPT-6.3 Astra heard didn't listen to it.
- **Timecode shows** keep a long intro without drums calm, and let it grow with the song until the drums come in.
- **Timecode shows** no longer send quick notes to fixtures with a **lamp** (a MAC 700, a 7R beam): their mechanical dimmer can't follow. They play fewer hits and each of them in full, the LED fixtures play every note.
- **Timecode shows** play a synth riff in **triplets** note for note too: the moving heads play the notes from side to side, the other lights take the kick.
- **Timecode shows** send one **wave through the whole rig** a few times a song: every light joins in by where it hangs, as if the rig were one long strip, with the colours running along the wave and the moving heads lifting their beams as it passes. It goes left to right, from the middle out, right to left or from the floor up. Saved timecode shows are written again once.
- **Eye safety** on a rig is for lasers only now: moving heads no longer go dark or change their aim when a beam crosses the audience.
- **Timecode shows:** the dubstep **wobble** now works on moving heads that are too slow to tilt with it. The heads stand high and low and the light jumps between them on every "wub", or climbs from height to height, while they slowly rise. Lamp heads (like a MAC 700) stay lit and tilt in two groups that take turns, with much bigger moves. Heads that are fast enough still tilt on every "wub". Saved timecode shows with a wobble are written again once.
- In a **narrow room** the moving heads shine **straight ahead** much more often. Before, the side walls stopped them from swinging outwards only, so they mostly leaned across the room to the left and right.
- Moving heads on the floor no longer turn round and light the **wall behind the stage** in the build-ups of timecode shows. Saved timecode shows are written again once.
- **Mac:** selecting one light after another in the rig editor no longer changes their **groups**. Before, a light could lose its group, or get the group of the light you selected next. If lights that belong together don't play together, check their *Group* once. A group name you type is now also saved when you press *Save* right after it.
- The rig editor's *Group* field now names the **automatic group** a light plays in, for example *Automatic (back)*: the same name as in *Brightness per Group*.
- The rig editor's *Beams towards a camera* setting is gone, and beams follow the show again on rigs that used it. **Show Cam** stays as it is.
- A **club track with a singer** is no longer lit as Pop because of its artist or title. When the kick runs through and it clearly sounds like house, techno or another club genre, it gets that genre's show.
- **Denon DJ players (experimental):** a live show can follow standalone Denon players with Engine DJ OS over the network, without DJ software. Tested on a Prime 4 so far: try your player before a gig.
- **Local models (nimble) work on graphics cards below 24 GB.** Ollama gives them less room there than the app's questions took, refused almost every part of a track, and the rules lit it. The questions are now asked in parts that fit, and on Windows each request no longer waits 2 seconds first.
- **A local model's show is kept.** One part that nimble was unsure about made the whole track count as failed: it was lit by the rules, and asked again each time. And a part it only guesses is no longer a groove: what the analysis hears decides.

### Español

- Los **drops** ya no caen todos igual. Además del instante de oscuridad y los blinders hay seis nuevos: un solo par de luces en la oscuridad, la luz que se cierra hacia el centro, un barrido suave de todo el rig justo antes del golpe, una subida a blanco, un golpe que sale disparado del centro hacia los lados y un destello blanco de todo el rig que sigue como strobe. Los drops de una canción son distintos entre sí, y una canción cae igual cada vez que la pones. En los shows normales y en los shows timecode para música con beat.
- Los **shows timecode** ya no se apagan en medio de un drop: todo el rig sigue brillando debajo del patrón, y los apagones solo se dan donde la música misma se corta. Un drop siempre empieza con todas las luces, en el beat donde de verdad entra el bajo. Los shows timecode guardados se escriben de nuevo una vez.
- Los **shows timecode** te dejan ver **cada kick de un drop**, también en un primer drop sin strobes y en el hardstyle, donde el kick distorsionado se perdía. Una canción que empieza sin beat, por ejemplo con un coro o cuerdas, ahora **empieza tranquila**: fades lentos y cabezas que se mueven despacio hasta que la música toma fuerza.
- Los **shows timecode** de **hip-hop y reggaetón** ahora tocan la batería: el bombo y el clap tienen cada uno sus propias luces, todo queda a oscuras donde la batería se detiene, y un relleno de batería lleva todo el rig, golpe a golpe, hasta que vuelve el beat.
- Los **shows timecode** ahora siguen la **melodía**: donde manda una línea de sintetizador o unos stabs, las cabezas móviles tocan esas notas y las demás luces llevan el beat. Donde nada manda, las cabezas tocan el beat. Dos sonidos de sintetizador que se responden en un drop, uno agudo y uno grave, van y vienen entre dos lados de las cabezas. También con riffs que antes se perdían, por ejemplo en un breakdown.
- **djay Pro 6:** cuando la copia de un track en streaming empieza un poco antes o después que lo que toca djay, el show ya no va atrasado ni adelantado: Amadeus detecta la diferencia en medio minuto y la recuerda para ese track. Necesita el OSC de djay activado.
- Los **shows timecode** oyen los risers: algunas cabezas y barras móviles empiezan abajo, suben con el sonido mientras ganan brillo y llegan a su punto más alto cuando termina el riser, justo antes del drop. Las demás luces siguen tocando.
- Los **shows timecode** siguen una **voz con ritmo**, por ejemplo un coro que se repite en un intro: cada sílaba sale en un lado de las cabezas móviles y la siguiente en el otro.
- Los **shows timecode** tocan un stab de sintetizador que **zumba** como una ráfaga de strobe: en un drop hecho de esos stabs todas las cabezas hacen strobe juntas mientras suena el stab, y quedan a oscuras entre uno y otro.
- Algunas canciones, por ejemplo "London" de MORTEN, se contaban un poquito más rápido o más lento de lo que son, así que las luces se iban separando del beat y se perdían los stabs rápidos del sintetizador. Amadeus ahora compara el tempo con las cajas y los hi-hats de toda la canción. Una canción mal contada se analiza de nuevo la próxima vez que la pones.
- Los **shows timecode** a veces tocan un redoble rápido del drop con las cabezas unas contra otras: 1, 3, 5, 7 contra 2, 4, 6, 8, cada haz en su propia dirección, mientras las demás luces llevan el kick. Sin cabezas móviles lo hacen los pares.
- *Feel* ahora calma cualquier **show timecode**: hacia *Tranquilo* las luces tocan menos golpes, solo los más fuertes, se apagan despacio y no hacen strobe. Los shows hechos con lo que escuchó GPT-6.3 Astra no le hacían caso.
- Los **shows timecode** mantienen tranquilo un intro largo sin batería y lo hacen crecer con la canción hasta que entra la batería.
- Los **shows timecode** ya no envían notas rápidas a los equipos con **lámpara** (un MAC 700, un beam 7R): su dimmer mecánico no puede seguirlas. Tocan menos golpes y cada uno completo; los equipos LED tocan todas las notas.
- Los **shows timecode** también tocan nota por nota un riff de sintetizador en **tresillos**, como ya hacían con los riffs rectos: las cabezas móviles tocan las notas de un lado al otro y las demás luces siguen el bombo.
- Los **shows timecode** envían una **ola por todo el rig** algunas veces por canción: cada luz participa según el lugar donde cuelga, como si el rig fuera una sola tira larga, con los colores a lo largo de la ola y las cabezas móviles levantando sus beams cuando pasa. Va de izquierda a derecha, del centro hacia afuera, de derecha a izquierda o del piso hacia arriba. Los shows timecode guardados se escriben de nuevo una vez.
- La **seguridad ocular** de un rig ahora es solo para láseres: las cabezas móviles ya no se apagan ni cambian su dirección cuando un beam cruza al público.
- **Shows con timecode:** el **wobble** del dubstep ahora también funciona con cabezas móviles demasiado lentas para inclinarse a su ritmo. Las cabezas se quedan arriba y abajo y la luz salta de unas a otras en cada "wub", o sube de altura en altura, mientras ellas se elevan despacio. Las cabezas de lámpara (como una MAC 700) siguen encendidas y se inclinan en dos grupos que se turnan, con movimientos mucho más amplios. Las cabezas lo bastante rápidas se siguen inclinando en cada "wub". Los shows con timecode guardados que tienen un wobble se escriben de nuevo una vez.
- En un **lugar angosto**, las cabezas móviles apuntan **derecho al frente** mucho más seguido. Antes, las paredes laterales solo les impedían girar hacia afuera, así que casi siempre cruzaban el lugar hacia la izquierda y la derecha.
- Las cabezas móviles en el piso ya no se dan vuelta para iluminar la **pared detrás del escenario** en las subidas de los shows timecode. Los shows timecode guardados se escriben de nuevo una vez.
- **Mac:** seleccionar una luz tras otra en el editor de rigs ya no cambia sus **grupos**. Antes, una luz podía perder su grupo o recibir el de la luz que seleccionabas después. Si unas luces que van juntas no actúan juntas, revisa su *Grupo* una vez. El nombre de grupo que escribes ahora también se guarda si presionas *Guardar* justo después.
- El campo *Grupo* del editor de rigs ahora dice en qué **grupo automático** actúa una luz, por ejemplo *Automático (back)*: el mismo nombre que en *Brillo por grupo*.
- El ajuste *Beams hacia una cámara* del editor de rigs ya no existe, y los beams vuelven a seguir el show en los rigs que lo usaban. **Show Cam** sigue igual.
- Un **track de club con voz** ya no se ilumina como pop por su artista o su título. Cuando el bombo no para y suena claramente a house, techno u otro género de club, recibe el show de ese género.
- **Reproductores Denon DJ (experimental):** un show en vivo puede seguir por la red los reproductores autónomos Denon con Engine DJ OS, sin software de DJ. Por ahora se ha probado con un Prime 4: prueba tu reproductor antes de un evento.
- **Los modelos locales (nimble) funcionan en tarjetas gráficas de menos de 24 GB.** Ollama les da ahí menos espacio del que ocupaban las preguntas de la app, rechazaba casi todas las partes de una pista y la iluminaban las reglas. Ahora las preguntas se hacen en partes que caben, y en Windows cada petición ya no espera antes 2 segundos.
- **El show de un modelo local se conserva.** Una sola parte en la que nimble dudaba hacía que toda la pista contara como fallida: la iluminaban las reglas y se volvía a preguntar cada vez. Y una parte que solo adivina ya no es un groove: decide lo que oye el análisis.

## 1.13.0

- **Experiment:** *Let GPT-6.3 Astra direct the shows* (Settings, *Director*): it listens to the whole song, cuts it into phrases of its own and designs the show for them. That goes for normal shows, where it takes the place of the set's decision model, and for timecode shows: themes with places of their own, swells, the strings' accents running over the lights and one climax for film music; blackouts, strobes and a second drop that beats the first for music with a beat. Amadeus' own show plays until Astra's takes over: for a song that already plays that is as soon as the first part is written, the rest follows while you listen. The deck says who made the show that plays, and the *Director* tab and the timeline follow Astra's phrases. Off by default; about 15 to 25 cents for a normal show and 25 to 70 for a timecode show, once per song, on your own OpenAI key.
- **Timecode** is now a setting of the song. Every deck has a *Timecode Show* switch: switched on, that song is written as a timecode show for your set and rig, saved, and plays that way from then on, also another night; every other song plays as usual. Beside it you see how far the show is, and the usual show plays until it is ready. *Timecode Songs* in the night card lists them, and switches them off. It replaces the night card's *Timecode Show* switch, which was for every track.
- **Timecode shows** play a dubstep **wobble**: where the bass goes "wub wub", the moving heads tilt up and down on every wub, lit and without turning. They do it in four ways that take turns: two groups against each other, crossing beams, all together, and two by two in different directions. A song needs *Instrument analysis* for it.
- **Timecode shows** put big **profile heads** (like a MAC 700) in front: they play with the beams instead of only glowing behind them, with turning gobos, a prism and their second gobo and animation wheels, changed only while they are dark. Saved timecode shows are written again once.
- Moving heads that mix their colours (CMY) and also have a colour wheel now show the **exact colour** of the show, in every show; before, they took the nearest colour of their wheel, often much darker.
- **Timecode shows** follow two sounds hit by hit that used to run past the beat: a hit that speeds up like a bouncing ball, from single flashes to a strobe as fast as the sound, and a synth chopped into triplets while the drums are out. The silence between them is dark. A song needs *Instrument analysis* for it.
- **Timecode shows** play a drop's riff note for note: where a synth steps and stutters, every step and stutter is a hit of its own on the lights, dark in between, instead of a pattern on the beat. Saved timecode shows are written again once.
- Amadeus DMX has a new license, the **PolyForm Shield License 1.0.0**: it stays free for everyone, gigs and paid events included, and you may still change and share it, but nobody may sell it or offer a product that competes with it. Versions up to 1.12.2 stay under the MIT license.
- The apps no longer include Ableton Link. **djay Pro 6** sends its decks itself (*OSC output*) and is exact without it; with djay Pro 5 on SYNC the lights now follow djay's clock, a little looser.
- A streamed track (Spotify) whose first copy turned out to be another version no longer stays lit from that version, seconds beside the music, after the right copy is in: the show switches to the right one. **djay Pro** and **VirtualDJ**.
- **Amadeus Link** follows **djay Pro 6** through its *OSC output*: switch on OSC in djay's Advanced settings (on a Mac: *Enable OSC*), and start it if its status says stopped. On a Mac it no longer asks for the Accessibility permission; that is only for djay Pro 5, or djay without a Pro subscription.
- **Amadeus Link:** a streamed track (Spotify) you load in **djay Pro** for the first time reaches the lighting computer as soon as it is on a deck, not only once it plays: its show is ready in time.
- **Amadeus Link** can fetch the copies of streamed tracks (Spotify) itself, on the DJ laptop, and send them to the lighting computer: switch on *Light streamed tracks* in Link. The lighting computer then needs no setting and no internet for them. Off by default.
- The pairing code is remembered: Amadeus Link keeps its code until you press *New Code*, and *Start with a DJ Laptop…* fills in the last DJ laptop and its code.
- With a DJ laptop, a deck whose track is still on its way is lit on its tempo meanwhile, and one bad moment on the connection no longer leaves the show waiting for the DJ laptop.
- Two songs on the decks: the one that **plays** goes first now, for its copy (Spotify) as well as its show, in Amadeus DMX and in Amadeus Link. Songs that left the decks no longer keep the playing one waiting on the lights of its tempo, sometimes for minutes on a slower computer.
- **Amadeus Link** shows every deck in its window: a long title no longer hides the deck below it.
- **djay Pro:** a track that was already on a deck, not played yet, when you start Amadeus Link or the show is found right away; before, you had to press play or load it again. On a Mac this needs the Accessibility permission.
- **Mixxx:** the lights keep steadier time with the music. Mixxx gives its position only 15 times a second, which made the show's clock jump a little back and forth; it now runs evenly in between. In Amadeus DMX and in Amadeus Link.
- **Windows:** starting a show with **Mixxx** says so when the MIDI port it needs isn't there yet, with *Get loopMIDI* and the guide, and Mixxx no longer has to be opened once before its *Amadeus DMX* mapping can be put in place.
- **Windows:** the screen stays on while a show runs.
- **Windows:** a show with **djay Pro** on the same computer starts again when Amadeus DMX is installed for all users: it used to stop right away with an error.
- **Windows:** choosing **djay Pro** on the same computer tells you first what it needs: a Pro subscription and its *OSC output* (the free version of djay 6 can't be followed). While the show waits, it says what djay is doing and what to switch on.
- A show that stops on an error says so in plain words, with what to do next. The technical details are on the *Engine* page.
- The decks' grey instruments icon says when **Instrument analysis** isn't installed: click it to install it.
- **Windows:** tracks with a very long name (a live recording that names every performer) get their own show: they used to stay on the simple lights, with no copy or no analysis.
- When Amadeus can't tell a track's genre, it says *Genre unknown* and plays the everyday show, instead of guessing from the tempo (hardstyle came out as psytrance or cinematic, pop as house).
- **Genre recognition** is a small download of its own (about 20 MB): it hears what kind of music plays, so every genre gets its own show, also a pop or rock song in the middle of a techno set. The Show page offers it while it isn't installed, and the optional packs now come first in Settings › General.
- **Windows:** installing *Instrument analysis* no longer fails at its last step on some computers, with a certificate error. An install that fails now says why.
- When a set's decision model is OpenAI but the computer has no API key, the rule-based director lights the tracks and the Show page says so. Before, preparing every track ended in an error and its *AI* icon stayed at work.
- The title of a streamed track that Amadeus lights from a copy no longer ends in a code.
- **Send Feedback** adds the log's last errors to a problem report. You can see them before you send it, and leave them out.
- On a slower computer, a track's own show is ready much sooner while a show runs: preparing it no longer competes with the lights. A deck says *Writing the show* while that is going on.
- When a set's decision model is OpenAI but there is no API key, each track is prepared once instead of twice.
- The decks of a show that stopped no longer stay on screen, also when you play a file next.
- The director menu in the toolbar follows a decision model you choose in *Settings*, and no longer says *Rules* before it knows the set's own.
- **Windows:** the *Perform Only* button beside the warning about the 3D stage is no longer cut off.
- **Mac:** the hints of the icons also show while your DJ software is in front.
- **Windows:** a song that plays gets its own show soon, also while other programs keep the computer busy. Before, preparing it could come to a standstill.
- A streamed track (Spotify) whose copy will never come says why: the copy icon on its deck tells you that *Streamed tracks* is switched off or not installed, instead of *waiting*.
- Some songs were counted at three quarters of their tempo, with the lights beside the beat (Katrina & The Waves' "Walking On Sunshine", some house tracks). They now run on the beat. Every song is analysed again the first time you play it.
- Without an OpenAI key, a deck says *rules* instead of *quick plan*: no other plan is coming.
- **Heads that mix their colour (CMY)**, like a MAC 700, no longer send their colour filters back and forth between two flashes of one colour, and no longer show a wrong colour as a flash starts: they go to their next colour while dark. The visualizer now shows the filters travel.
- **Windows:** the deck card asks less of the computer.
- **Windows:** the app no longer uses more and more memory while a show runs.
- **Windows:** the list of decision models opens at once when Ollama isn't running; it took about 4 seconds.
- Between songs the app says your DJ software is connected, instead of showing how to set it up again.

### Español

- **Experimento:** *Deja que GPT-6.3 Astra dirija los shows* (en la configuración, *Director*): escucha la canción completa, la corta en sus propias frases y diseña el show para ellas. Vale para los shows normales, donde toma el lugar del modelo de decisión del set, y para los shows con timecode: temas con su propio lugar, crescendos, los acentos de las cuerdas recorriendo las luces y un solo clímax en la música de cine; apagones, estrobos y un segundo drop que supera al primero en la música con ritmo. El show de Amadeus sigue hasta que entra el de Astra: en una canción que ya está sonando, apenas está escrita la primera parte; el resto llega mientras escuchas. El deck dice de quién es el show que suena, y la pestaña *Director* y la línea de tiempo siguen las frases de Astra. Desactivado por defecto; entre 15 y 25 centavos de dólar por un show normal y entre 25 y 70 por uno con timecode, una vez por canción, con tu propia clave de OpenAI.
- **Timecode** ahora es un ajuste de la canción. Cada deck tiene un interruptor *Show con timecode*: al activarlo, esa canción se escribe como show con timecode para tu set y rig, se guarda, y toca así desde entonces, también otra noche; todas las demás tocan como siempre. Al lado ves cómo va el show, y el show de siempre toca hasta que esté listo. *Canciones con timecode*, en la tarjeta de la noche, las muestra y las apaga. Reemplaza el interruptor *Show con timecode* de la tarjeta de la noche, que era para todas las pistas.
- **Los shows con timecode** tocan el **wobble** del dubstep: donde el bajo hace "wub wub", las cabezas móviles suben y bajan en cada wub, encendidas y sin girar. Lo hacen de cuatro formas que se turnan: dos grupos opuestos, haces que se cruzan, todas juntas, y de dos en dos en distintas direcciones. La canción necesita el *Análisis de instrumentos*.
- **Los shows con timecode** ponen al frente las **cabezas de perfil** grandes (como una MAC 700): tocan junto a los haces en lugar de solo brillar detrás, con gobos que giran, prisma y su segunda rueda de gobos y rueda de animación, que cambian solo mientras están apagadas. Los shows con timecode guardados se escriben de nuevo una vez.
- Las cabezas móviles que mezclan sus colores (CMY) y además tienen rueda de colores ahora muestran el **color exacto** del show, en todos los shows; antes tomaban el color más cercano de su rueda, muchas veces mucho más oscuro.
- **Los shows con timecode** siguen golpe a golpe dos sonidos que antes se salían del ritmo: un golpe que se acelera como una pelota que rebota, de destellos sueltos a un estrobo tan rápido como el sonido, y un sintetizador cortado en tresillos cuando no suena la batería. El silencio entre los dos queda a oscuras. La canción necesita el *Análisis de instrumentos*.
- **Los shows con timecode** tocan el riff de un drop nota por nota: donde un sintetizador va por pasos y tartamudeos, cada uno es un golpe propio en las luces, con oscuridad en medio, en lugar de un patrón sobre el beat. Los shows con timecode guardados se escriben de nuevo una vez.
- Amadeus DMX tiene una nueva licencia, la **PolyForm Shield License 1.0.0**: sigue siendo gratis para todos, también en eventos pagados, y todavía puedes cambiarlo y compartirlo, pero nadie puede venderlo ni ofrecer un producto que compita con él. Las versiones hasta la 1.12.2 siguen bajo la licencia MIT.
- Las apps ya no incluyen Ableton Link. **djay Pro 6** envía sus decks por sí mismo (*OSC output*) y es exacto sin él; con djay Pro 5 en SYNC las luces ahora siguen el reloj de djay, un poco menos ajustadas.
- Un track en streaming (Spotify) cuya primera copia resultó ser otra versión ya no sigue iluminado con esa versión, segundos fuera de la música, cuando ya llegó la copia correcta: el show cambia a la correcta. **djay Pro** y **VirtualDJ**.
- **Amadeus Link** sigue a **djay Pro 6** por su *OSC output*: activa OSC en los ajustes avanzados de djay (en una Mac: *Enable OSC*), e inícialo si su estado dice que está detenido. En una Mac ya no pide el permiso de Accesibilidad; ese es solo para djay Pro 5, o djay sin suscripción Pro.
- **Amadeus Link:** un track en streaming (Spotify) que cargas en **djay Pro** por primera vez llega a la computadora de iluminación apenas está en un deck, no solo cuando suena: su show está listo a tiempo.
- **Amadeus Link** puede descargar por sí mismo las copias de los tracks en streaming (Spotify), en la laptop del DJ, y enviarlas a la computadora de iluminación: activa *Light streamed tracks* en Link. Así la computadora de iluminación no necesita ningún ajuste ni internet para ellos. Desactivado por defecto.
- El código de emparejamiento se recuerda: Amadeus Link conserva su código hasta que presionas *New Code*, y al iniciar con la laptop de un DJ ya aparecen la última laptop y su código.
- Con la laptop de un DJ, un deck cuyo track todavía está en camino se ilumina mientras tanto con su tempo, y un mal momento en la conexión ya no deja el show esperando a la laptop del DJ.
- Con dos canciones en los decks, ahora va primero la que **suena**, tanto para su copia (Spotify) como para su show, en Amadeus DMX y en Amadeus Link. Las canciones que ya salieron de los decks no hacen esperar a la que suena con las luces de su tempo, a veces por minutos en una computadora más lenta.
- **Amadeus Link** muestra todos los decks en su ventana: un título largo ya no oculta el deck de abajo.
- **djay Pro:** un track que ya estaba en un deck, sin haber sonado, cuando inicias Amadeus Link o el show se encuentra de inmediato; antes tenías que darle play o cargarlo otra vez. En una Mac esto necesita el permiso de Accesibilidad.
- **Windows:** la pantalla se queda encendida mientras corre un show.
- **Windows:** un show con **djay Pro** en la misma computadora vuelve a iniciar cuando Amadeus DMX está instalado para todos los usuarios: antes se detenía de inmediato con un error.
- **Windows:** al elegir **djay Pro** en la misma computadora, primero te dice lo que necesita: una suscripción Pro y su *salida OSC* (la versión gratuita de djay 6 no se puede seguir). Mientras el show espera, dice qué está haciendo djay y qué activar.
- Un show que se detiene por un error lo dice con palabras claras, y qué hacer después. Los detalles técnicos están en la página *Motor*.
- El icono gris de instrumentos en los decks avisa cuando **Instrument analysis** no está instalado: haz clic en él para instalarlo.
- **Windows:** los tracks con un nombre muy largo (una grabación en vivo que nombra a todos los intérpretes) tienen su propio show: antes se quedaban con las luces simples, sin copia o sin análisis.
- Cuando Amadeus no puede saber el género de una pista, dice *Género desconocido* y toca el show de siempre, en lugar de adivinar por el tempo (el hardstyle salía como psytrance o cinematic, el pop como house).
- **Genre recognition** es ahora una descarga pequeña aparte (unos 20 MB): escucha qué tipo de música suena, para que cada género tenga su propio show, también una canción de pop o rock en medio de un set de techno. La página del show la ofrece mientras no está instalada, y los paquetes opcionales ahora aparecen primero en Configuración › General.
- **Windows:** la instalación de *Instrument analysis* ya no falla en el último paso en algunas computadoras, con un error de certificado. Si una instalación falla, ahora dice por qué.
- Cuando el modelo de decisión de un set es OpenAI pero la computadora no tiene clave de API, el director basado en reglas ilumina los tracks y la página del show lo dice. Antes, la preparación de cada track terminaba en un error y su ícono de *IA* se quedaba trabajando.
- El título de un track en streaming que Amadeus ilumina con una copia ya no termina en un código.
- **Enviar comentarios** agrega los últimos errores del registro al reporte de un problema. Puedes verlos antes de enviarlo, y quitarlos.
- **Mixxx:** las luces siguen la música con un tiempo más parejo. Mixxx da su posición solo 15 veces por segundo, y por eso el reloj del show saltaba un poco hacia adelante y hacia atrás; ahora avanza parejo entre una y otra. En Amadeus DMX y en Amadeus Link.
- **Windows:** al iniciar un show con **Mixxx**, la app te avisa si todavía falta el puerto MIDI que necesita, con *Obtener loopMIDI* y la guía, y ya no hace falta abrir Mixxx una vez antes de que su mapeo *Amadeus DMX* quede en su lugar.
- En una computadora más lenta, el show propio de un track está listo mucho antes mientras corre un show: prepararlo ya no compite con las luces. El deck dice *Escribiendo el show* mientras tanto.
- Cuando el modelo de decisión de un set es OpenAI pero no hay clave de API, cada track se prepara una vez en lugar de dos.
- Los decks de un show que se detuvo ya no se quedan en pantalla, tampoco cuando después reproduces un archivo.
- El menú del director en la barra de herramientas sigue el modelo de decisión que eliges en *Configuración*, y ya no dice *Reglas* antes de saber el del set.
- **Windows:** el botón *Solo luces* junto al aviso sobre el escenario 3D ya no aparece cortado.
- **Mac:** las descripciones de los iconos también aparecen mientras tu software de DJ está al frente.
- **Windows:** una canción que suena tiene pronto su propio show, también cuando otros programas mantienen ocupada la computadora. Antes, prepararlo podía quedarse detenido.
- Una pista en streaming (Spotify) cuya copia nunca va a llegar dice por qué: el ícono de la copia en su deck te avisa que *Pistas en streaming* está desactivado o no está instalado, en vez de *en espera*.
- Algunas canciones se contaban a tres cuartos de su tempo, con las luces fuera del beat ("Walking On Sunshine" de Katrina & The Waves, algunas pistas house). Ahora van con el beat. Cada canción se analiza de nuevo la primera vez que la reproduces.
- Sin una clave de OpenAI, un deck dice *reglas* en vez de *plan rápido*: no va a llegar otro plan.
- **Las cabezas que mezclan su color (CMY)**, como una MAC 700, ya no mueven sus filtros de color de un lado a otro entre dos destellos del mismo color, ni muestran un color equivocado al empezar un destello: van a su próximo color mientras están apagadas. El visualizador ahora muestra cómo se mueven los filtros.
- **Windows:** la tarjeta de los decks le exige menos a la computadora.
- **Windows:** la app ya no usa cada vez más memoria mientras corre un show.
- **Windows:** la lista de modelos de decisión se abre al instante cuando Ollama no está abierto; tardaba unos 4 segundos.
- Entre canciones, la app dice que tu software de DJ está conectado, en vez de mostrar otra vez cómo configurarlo.

## 1.12.2

- The **SHEHDS Beam 275W 10R** no longer flashes when it should stay on, most visible in the calm parts of a song. Its gobo shake is held off too.
- Thanks to Richard for the videos and the manual.

### Español

- La **SHEHDS Beam 275W 10R** ya no parpadea cuando debería quedarse encendida, algo que se notaba sobre todo en las partes tranquilas de una canción. La vibración de sus gobos también queda desactivada.
- Gracias a Richard por los videos y el manual.

## 1.12.1

- The lights no longer go dark while the tempo glides in a mix of streamed tracks that aren't prepared yet: the light show that plays carries on until the new tempo settles.
- A club track is no longer lit as jazz, R&B or chill because the AI guessed wrong or its file has a wrong genre tag: when the music clearly plays like a club track, with a steady kick and no singing all the way through, the show follows the music. Sung songs keep their genre.
- Restarting the show no longer wipes its log: the logs of the last 20 runs are kept (in the data folder's `.cache/logs`), so after a problem at a gig you can still send it. The log now also holds the show's errors, and if the show ever hangs, where it got stuck.
- Powerful beam heads (a Sharpy, a 10R beam and the like) now play on your lights: they used to be kept dark whenever the DMX went to real lights, in *Perform + Visualise* and *Perform Only*, so most of the show stayed dark. They play the show you see in the visualiser.
- The **SHEHDS Beam 275W 10R** is in the fixture library (16 channels): its lamp is struck when the show starts.
- When a groove ends and the music calms down, the lights now calm down with it: they no longer go soft a bar or two while the beat is still going, or stay busy after it has stopped. Tracks are analysed again the first time they play after the update.
- Lights that can't change colour, like tungsten PAR cans on a dimmer, now take their turn when neighbouring lights alternate in colour (*Sequencing*, more often on *Boost*), instead of all staying on in white.
- **Mac:** On the playing track's picture in the decks card, hovering the step icons, the pause sign or the deck number shows what they mean again, instead of the track's title.
- Thanks to @Dj_Grantz and Richard for reporting these problems.

### Español

- Las luces ya no se apagan mientras el tempo cambia poco a poco en una mezcla de tracks en streaming que todavía no están preparados: el show de luces en curso continúa hasta que el nuevo tempo se estabiliza.
- Un track de club ya no se ilumina como jazz, R&B o chill porque la IA se equivocó o el archivo tiene una etiqueta de género incorrecta: cuando la música suena claramente como un track de club, con un bombo constante y sin canto de principio a fin, el show sigue a la música. Las canciones cantadas conservan su género.
- Reiniciar el show ya no borra su log: se guardan los logs de las últimas 20 ejecuciones (en `.cache/logs` de la carpeta de datos), así que después de un problema en un evento todavía puedes enviarlo. El log ahora también guarda los errores del show y, si alguna vez se congela, dónde se quedó atorado.
- Las cabezas móviles de beam potentes (una Sharpy, un beam 10R y similares) ahora se encienden: antes se quedaban apagadas cada vez que el DMX iba a luces reales, en *Luces + visualizar* y *Solo luces*, así que la mayor parte del show quedaba a oscuras. Ahora tocan el mismo show que ves en el visualizador.
- La **SHEHDS Beam 275W 10R** está en la biblioteca de fixtures (16 canales): su lámpara se enciende al empezar el show.
- Cuando un groove termina y la música se calma, las luces ahora se calman con ella: ya no se suavizan uno o dos compases antes mientras el ritmo sigue, ni siguen agitadas después de que se detuvo. Los tracks se vuelven a analizar la primera vez que suenan después de la actualización.
- Las luces que no pueden cambiar de color, como los PAR de tungsteno en un dimmer, ahora toman su turno cuando las luces vecinas alternan de color (*Secuencias*, más seguido en *Boost*), en vez de quedarse todas prendidas en blanco.
- **Mac:** En la imagen del track que suena en la tarjeta de decks, al pasar el puntero sobre los íconos de los pasos, la pausa o el número del deck se vuelve a ver qué significan, en vez del título del track.
- Gracias a @Dj_Grantz y a Richard por reportar estos problemas.

## 1.12.0

- **DJ Spot:** mark one or more lights on a rig as a DJ spot (*Lights the DJ* in the rig editor). They leave the show and light the DJ all night, through blackouts, strobes and between tracks, in a soft warm white: Amadeus works out how much light each gives from how strong it is, how far it is from the DJ and how bright the stage is. A moving head aims at the DJ and zooms to frame them.
- The track card shows the playing track on a picture of its genre, with the genre and the title in large type (three pictures for every genre). The picture takes on the colours the lights play and glows with them, in *Perform Only* too, where the card is larger. The preparation steps are small icons, explained when you hover; once a track is ready they fold into one *Ready* mark.
- **Afrobeats and amapiano** are genres of their own. Amapiano is recognised by its sound, even without a tag or an AI key: the lights play the log drum and the claps as two voices, in their own deep violet and amber (the other palettes in the breaks), with long smooth moves; a skipping kick no longer reads as a break. Afrobeats, recognised by its artist or its tag, rolls warm and laid back on the kick and the percussion. The show arc has an *Afro Night* event.
- In reggaeton's boom-tac the snare lights no longer blink back on for a moment with the next kick, and colours change on a hit, never while a light holds its note.
- **What's New and Feedback:** after an update a small window tells you what changed. Tell us what went wrong, or what you liked, with *Help › Send Feedback…*: the app sends it. To add screenshots or files, write a beta report on GitHub from the same window.
- **Night panel:** the night's controls have their own column beside the stage: stage, intensity, haze, your preferences and the show style always in view, the rest folded away. *Why* on the track card shows what the director decided for this part, every choice of it. With the show arc off, *Turn On* is right at the top.
- **Movement:** moving heads glide at a steady pace of their own while the lights play the rhythm, and go on the beat where the music asks for it, like the peak of a drop. Pick *Flowing* or *Beat* in the Night panel to keep one.
- **Ambience mode:** slow gobos, prisms and colour melts with no beat, for dinners, entrances and the room before the doors open. Its banner has a *Turn Off*.
- **Show Cam:** the visualiser cuts and dissolves between camera angles by itself, and *Clean Stage* hides everything but the stage for recording.
- **Test Bench:** try several lights side by side by hand, a hazer too; a light can follow another as its clone or its mirror. Trying values on a light no longer drops it to black in between.
- **DMX Output** has its own set picker, with *Save* and *Revert* in the page.
- **GigBARs and party bars** play as their separate lights: pars, derbies, strobes and lasers.
- **Linked fixtures:** one light can be in several sets. Change its name, address, mode or calibration in one set and the others follow, and it hangs in the same place on every rig they share. Duplicate a set as the same lights or as separate ones, *Combine* several sets into one, and *Lights Copied Between Sets* finds lights you copied by hand and links them.
- Right-click a set or a rig in its list for its menu: duplicate, rename, show in Finder or File Explorer, delete.
- Heads with an animation wheel or a second gobo wheel, like the MAC 700, lay a slowly moving texture over their gobo in Ambience mode, calm parts and build-ups.
- A laser hung high may lie flat over the crowd, and a laser aimed by hand keeps its pattern on its aim instead of fanning up to the ceiling. Timecode shows take a named show's colours.
- Reading a manual with AI (*Add Fixtures › From Manual*, *Import Manual* in the mapper) shows a spinner and the time so far.
- A track's title alone no longer overrules a genre clearly heard in its sound.
- **Mac:** big rigs, around a hundred lights with lasers, no longer crash the visualiser.
- Quitting or closing the window during a show asks first: the lights go dark the moment the show stops.
- Wall uplighters strike full in every phrase, and a light asked to shine strikes full: calm parts lower only the glow.
- Mirrored lights play alike again.
- Timecode shows of a song follow its verses and choruses, and *Feel* paces groove shows: a ballad no longer plays like a club drop.
- Hardstyle is counted at its own tempo, and a breath between vocal lines no longer pulls a section two bars early.
- djay: titles with accents and other letters are read right, and a tempo glide in a mix no longer stalls the show.
- Leaving *Perform Only* during a show no longer leaves the Night and Director panels saying no show is running.
- Nu-disco, disco house and French house, like Purple Disco Machine, get the disco show instead of house.
- VirtualDJ: a Spotify track lights up as soon as it's loaded, also on a DJ laptop through Amadeus Link. It used to stay dark for minutes, until VirtualDJ saved its library. Update the AmadeusLink plugin in VirtualDJ to get this.
- **Windows:** the brightness banner no longer shows at 100%, and Esc leaves Clean Stage.
- **Windows:** while a DJ plays, the *Start* button and the Test Bench's buttons no longer flicker.
- The sidebar wears the Amadeus DMX name on its side, quietly, in the free space under the pages. On a short window it steps aside.
- **Windows:** in a narrow window the toolbar shortens the track's name and shows the set, AI and mode menus as icons, instead of pushing its buttons out of view.
- **Windows:** side-by-side choices, like *Night* and *Director* above the Night panel, are one joined switch with halves of the same size.

### Español

- **Foco del DJ:** marca una o más luces de un rig como foco del DJ (*Ilumina al DJ* en el editor de rig). Salen del show e iluminan al DJ toda la noche, en apagones, estrobos y entre temas, con un blanco cálido y suave: Amadeus calcula cuánta luz da cada una según su potencia, su distancia al DJ y lo iluminado que está el escenario. Una cabeza móvil apunta al DJ y ajusta el zoom para encuadrarlo.
- La tarjeta del tema muestra el tema que suena sobre una imagen de su género, con el género y el título en grande (tres imágenes para cada género). La imagen toma los colores que tocan las luces y brilla con ellas, también en *Solo luces*, donde la tarjeta es más grande. Los pasos de preparación son íconos pequeños que se explican al pasar el cursor; cuando un tema está listo se pliegan en una sola marca *Listo*.
- **Afrobeats y amapiano** son géneros propios. El amapiano se reconoce por su sonido, incluso sin etiqueta ni clave de IA: las luces tocan el log drum y las palmas como dos voces, en su propio violeta profundo y ámbar (las otras paletas en los breaks), con movimientos largos y suaves; un bombo que salta ya no se lee como un break. El afrobeats, reconocido por su artista o su etiqueta, rueda cálido y relajado sobre el bombo y la percusión. El arco del show tiene el evento *Afro Night*.
- En el boom-tac del reguetón, las luces de la caja ya no se vuelven a encender un instante con el siguiente bombo, y los colores cambian con un golpe, nunca mientras una luz sostiene su nota.
- **Novedades y comentarios:** después de una actualización, una ventanita te cuenta qué cambió. Cuéntanos qué falló, o qué te gustó, con *Ayuda › Enviar comentarios…*: la app lo envía. Para añadir capturas o archivos, escribe un informe beta en GitHub desde la misma ventana.
- **Panel de la noche:** los controles de la noche tienen su propia columna junto al escenario: etapa, intensidad, haze, tus preferencias y el estilo del show siempre a la vista, el resto plegado. *Por qué* en la tarjeta del tema muestra qué decidió el director para esta parte, cada una de sus decisiones. Con el arco del show apagado, *Activar* está arriba del todo.
- **Movimiento:** los cabezales se deslizan a un ritmo propio y constante mientras las luces marcan el ritmo, y van al compás donde la música lo pide, como el pico de un drop. Elige *Fluido* o *Al ritmo* en el panel de la noche para quedarte con uno.
- **Modo Ambiente:** gobos lentos, prismas y colores que se funden sin ritmo, para cenas, entradas y la sala antes de abrir. Su aviso tiene *Apagar*.
- **Show Cam:** el visualizador corta y funde entre ángulos de cámara por sí solo, y *Escenario limpio* oculta todo menos el escenario para grabar.
- **Banco de pruebas:** prueba varias luces lado a lado a mano, también una máquina de haze; una luz puede seguir a otra como su clon o su espejo. Probar valores en una luz ya no la deja a oscuras entre uno y otro.
- **Salida DMX** tiene su propio selector de set, con *Guardar* y *Revertir* en la página.
- **GigBARs y barras de fiesta** tocan como sus luces por separado: pares, derbys, estrobos y láseres.
- **Fixtures vinculados:** una luz puede estar en varios sets. Cambia su nombre, dirección, modo o calibración en un set y los demás la siguen, y cuelga en el mismo lugar en cada rig que comparten. Duplica un set como las mismas luces o como luces separadas, *Combinar* une varios sets en uno, y *Luces copiadas entre sets* encuentra las luces que copiaste a mano y las vincula.
- Haz clic derecho en un set o un rig de su lista para ver su menú: duplicar, renombrar, mostrar en el Finder o el Explorador de archivos, eliminar.
- Los cabezales con rueda de animación o una segunda rueda de gobos, como el MAC 700, ponen una textura que se mueve despacio sobre su gobo en el modo Ambiente, las partes tranquilas y las subidas.
- Un láser colgado alto puede quedar plano sobre el público, y un láser apuntado a mano mantiene su figura en su punto en vez de abrirse hasta el techo. Los shows de timecode toman los colores de un show con nombre.
- Leer un manual con IA (*Agregar fixtures › Desde el manual*, *Importar manual* en el mapeador) muestra un indicador de progreso y el tiempo transcurrido.
- El título de un tema por sí solo ya no se impone a un género que se oye claramente en su sonido.
- **Mac:** los rigs grandes, de unas cien luces con láseres, ya no hacen fallar el visualizador.
- Salir o cerrar la ventana durante un show pregunta primero: las luces se apagan en cuanto el show se detiene.
- Los uplights de pared golpean a fondo en cada frase, y una luz que debe brillar golpea a fondo: las partes tranquilas solo bajan el brillo de fondo.
- Las luces en espejo vuelven a tocar igual.
- Los shows de timecode de una canción siguen sus estrofas y coros, y *Sensación* marca el ritmo de los shows de groove: una balada ya no suena como un drop de club.
- El hardstyle se cuenta a su propio tempo, y una respiración entre líneas de voz ya no adelanta una sección dos compases.
- djay: los títulos con acentos y otras letras se leen bien, y un cambio de tempo en una mezcla ya no detiene el show.
- Al salir de *Solo luces* durante un show, los paneles de la noche y del director ya no dicen que no hay ningún show en curso.
- VirtualDJ: una pista de Spotify se ilumina en cuanto se carga, también en la laptop de un DJ con Amadeus Link. Antes se quedaba oscura varios minutos, hasta que VirtualDJ guardaba su biblioteca. Actualiza el plugin AmadeusLink en VirtualDJ para tenerlo.
- **Windows:** el aviso de brillo ya no aparece al 100 %, y Esc sale de Escenario limpio.
- **Windows:** mientras un DJ toca, el botón *Iniciar* y los botones del Banco de pruebas ya no parpadean.
- El nu-disco, el disco house y el French house, como Purple Disco Machine, reciben el show de disco en vez del de house.
- **Windows:** en una ventana estrecha, la barra de herramientas acorta el nombre del tema y muestra los menús de set, IA y modo como íconos, en vez de sacar sus botones de la vista.
- **Windows:** las opciones lado a lado, como *Noche* y *Director* sobre el panel de la noche, son un solo selector unido con mitades del mismo tamaño.
- La barra lateral lleva el nombre Amadeus DMX de lado, discreto, en el espacio libre bajo las páginas. En una ventana baja se aparta.
