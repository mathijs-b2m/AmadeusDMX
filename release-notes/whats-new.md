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
- La barra lateral lleva el nombre Amadeus DMX de lado, discreto, en el espacio libre bajo las páginas. En una ventana baja se aparta.

## Unreleased

- **DJ Spot:** mark one or more lights on a rig as a DJ spot (*Lights the DJ* in the rig editor). They leave the show and light the DJ all night, through blackouts, strobes and between tracks, in a soft warm white: Amadeus works out how much light each gives from how strong it is, how far it is from the DJ and how bright the stage is. A moving head aims at the DJ and zooms to frame them.
- **What's New and Feedback:** after an update a small window tells you what changed. Tell us what went wrong, or what you liked, with *Help › Send Feedback…*: the app sends it. To add screenshots or files, write a beta report on GitHub from the same window.
- **Night panel:** the night's controls have their own column beside the stage: stage, intensity, haze, your preferences and the show style always in view, the rest folded away. *Why* on the track card shows what the director decided for this part, every choice of it. With the show arc off, *Turn On* is right at the top.
- **Movement:** moving heads glide at a steady pace of their own while the lights play the rhythm, and go on the beat where the music asks for it, like the peak of a drop. Pick *Flowing* or *Beat* in the Night panel to keep one.
- **Ambience mode:** slow gobos, prisms and colour melts with no beat, for dinners, entrances and the room before the doors open. Its banner has a *Turn Off*.
- **Show Cam:** the visualiser cuts and dissolves between camera angles by itself, and *Clean Stage* hides everything but the stage for recording.
- **Test Bench:** try several lights side by side by hand, a hazer too; a light can follow another as its clone or its mirror.
- **DMX Output** has its own set picker, with *Save* and *Revert* in the page.
- **GigBARs and party bars** play as their separate lights: pars, derbies, strobes and lasers.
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

### Español

- **Foco del DJ:** marca una o más luces de un rig como foco del DJ (*Ilumina al DJ* en el editor de rig). Salen del show e iluminan al DJ toda la noche, en apagones, estrobos y entre temas, con un blanco cálido y suave: Amadeus calcula cuánta luz da cada una según su potencia, su distancia al DJ y lo iluminado que está el escenario. Una cabeza móvil apunta al DJ y ajusta el zoom para encuadrarlo.
- **Novedades y comentarios:** después de una actualización, una ventanita te cuenta qué cambió. Cuéntanos qué falló, o qué te gustó, con *Ayuda › Enviar comentarios…*: la app lo envía. Para añadir capturas o archivos, escribe un informe beta en GitHub desde la misma ventana.
- **Panel de la noche:** los controles de la noche tienen su propia columna junto al escenario: etapa, intensidad, haze, tus preferencias y el estilo del show siempre a la vista, el resto plegado. *Por qué* en la tarjeta del tema muestra qué decidió el director para esta parte, cada una de sus decisiones. Con el arco del show apagado, *Activar* está arriba del todo.
- **Movimiento:** los cabezales se deslizan a un ritmo propio y constante mientras las luces marcan el ritmo, y van al compás donde la música lo pide, como el pico de un drop. Elige *Fluido* o *Al ritmo* en el panel de la noche para quedarte con uno.
- **Modo Ambiente:** gobos lentos, prismas y colores que se funden sin ritmo, para cenas, entradas y la sala antes de abrir. Su aviso tiene *Apagar*.
- **Show Cam:** el visualizador corta y funde entre ángulos de cámara por sí solo, y *Escenario limpio* oculta todo menos el escenario para grabar.
- **Banco de pruebas:** prueba varias luces lado a lado a mano, también una máquina de haze; una luz puede seguir a otra como su clon o su espejo.
- **Salida DMX** tiene su propio selector de set, con *Guardar* y *Revertir* en la página.
- **GigBARs y barras de fiesta** tocan como sus luces por separado: pares, derbys, estrobos y láseres.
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
