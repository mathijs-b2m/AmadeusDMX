// The track's genre (one word), and the program it gets: a chip for every track, and a banner that stands
// out for a program of its own (cinematic: every hit played by its own fixtures; the lightshow, switched on by
// hand: the same, as a show piece that builds up).
import AmadeusKit
import SwiftUI

enum Genre {
    static func symbol(_ genre: String) -> String {
        switch genre {
        case "cinematic": "film.stack"
        case "classical": "music.quarternote.3"
        case "ambient": "cloud"
        case "rock", "metal": "guitars"
        case "hiphop", "rnb": "music.mic"
        case "jazz", "funk": "music.note.list"
        case "disco": "sparkles"
        case "hardstyle": "bolt.fill"
        case "hardcore": "figure.run"
        case "cumbia", "afrobeats", "amapiano": "figure.dance"
        case "dubstep": "waveform.path"
        case "pop", "latin", "reggaeton": "music.note"
        default: "waveform"
        }
    }

    static func source(_ s: String) -> String {
        switch s {
        case "you": "Your choice"
        case "ai": "From the artist and title (Decisions API)"
        case "tag": "From the file's genre tag"
        case "sound": "From its sound (EffNet-Discogs)"
        default: "From the audio: how it sounds"
        }
    }
}

/// "TECHNO", small; "POP → HOUSE" when the set plays it in another genre's style.
struct GenreChip: View {
    let genre: String
    var source = ""
    var style = ""

    private var restyled: Bool { !style.isEmpty && style != genre }

    var body: some View {
        if genre.isEmpty, source == "unknown" {
            Label("GENRE UNKNOWN", systemImage: "questionmark.circle")
                .font(.caption2.weight(.bold))
                .padding(.horizontal, 7).padding(.vertical, 3)
                .foregroundStyle(.orange)
                .background(.quaternary, in: .capsule)
                .help("Amadeus can't tell this track's genre, so it gets the everyday show. Genre recognition (Settings ▸ General ▸ Optional packs) hears most genres, and an OpenAI API key (Settings ▸ Director) knows them by artist and title.")
        } else if !genre.isEmpty {
            Label(restyled ? "\(genre.uppercased()) → \(style.uppercased())" : genre.uppercased(),
                  systemImage: Genre.symbol(genre))
                .font(.caption2.weight(.bold))
                .padding(.horizontal, 7).padding(.vertical, 3)
                .background(.quaternary, in: .capsule)
                .help("Genre: \(genre). \(Genre.source(source))."
                      + (restyled ? " Lit in the set's \(style) style, so the set looks like one show." : ""))
        }
    }
}

/// A program of its own: said loudly.
/// The banner's Turn Off: dims and shrinks a little while held.
private struct PressedOff: ButtonStyle {
    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .opacity(configuration.isPressed ? 0.6 : 1)
            .scaleEffect(configuration.isPressed ? 0.95 : 1)
            .animation(.easeOut(duration: 0.1), value: configuration.isPressed)
    }
}

struct ProgramBanner: View {
    let program: String
    /// Switches the program off, for one switched on by hand (nil: none, e.g. a film score's own)
    var off: (() -> Void)? = nil
    /// Turn Off was pressed and the program still plays (the tracks are planned again): what to say meanwhile
    var turningOff: String? = nil

    private var look: (symbol: String, title: String, line: String, help: String)? {
        switch program {
        case "lightshow":
            ("sparkles", "LIGHTSHOW", "Every hit played, building up section by section",
             "You switched the Lightshow on: every hit is played by its own lights. One section starts, the others join phrase by phrase, each with an instrument of its own, until the whole rig plays at the climax.")
        case "timecode":
            ("metronome", "TIMECODE SHOW", "Written for this song on this rig, every hit and swell in time",
             "A show written for this song on this set and rig ahead of time, and saved: every part you hear (kick, snare, riff, voice, bass) has lights of its own for the whole song, a melody climbs across its lights by pitch, and it plays the same to the frame every time.")
        case "ambience":
            ("moon.haze", "AMBIENCE", "Slow light in the music’s atmosphere, nothing on the beat",
             "You switched Ambience on: the heads glide and gobos, prisms and colours mix gently. The music only sets how full the light is and its colours.")
        case "sequencing":
            ("square.grid.3x3", "SEQUENCING BOOST", "Lots of lights taking turns, in smaller groups, faster",
             "You set Sequencing to Boost: in every energetic part neighbouring lights take turns, alternating in colour or switching on and off, faster and in smaller groups than the show’s own way.")
        case "cinematic":
            ("film.stack", "CINEMATIC PROGRAM", "Every hit played by its own fixtures, exactly on time",
             "A film-score track: no beat grid. The hits are found where they are, sorted into voices, and every voice plays its own fixtures; the biggest hits play the whole rig.")
        default: nil
        }
    }

    var body: some View {
        if let look {
            HStack(spacing: 10) {
                Image(systemName: look.symbol).font(.title2.weight(.semibold))
                VStack(alignment: .leading, spacing: 1) {
                    Text(look.title).font(.callout.weight(.heavy)).tracking(1.5)
                    Text(look.line).font(.caption).opacity(0.85)
                }
                Spacer(minLength: 0)
                if let turningOff {   // pressed: it says so until the banner goes
                    HStack(spacing: 6) {
                        ProgressView().controlSize(.mini).tint(.white)
                        Text(turningOff).font(.caption.weight(.semibold)).monospacedDigit()
                    }
                    .padding(.horizontal, 9).padding(.vertical, 5)
                    .background(.white.opacity(0.12), in: .capsule)
                    .help("Switching \(look.title.capitalized) off: the tracks are planned again, the new plan takes over as the next phrase starts")
                } else if let off {
                    Button(action: off) {
                        Label("Turn Off", systemImage: "xmark")
                            .font(.caption.weight(.semibold))
                            .padding(.horizontal, 9).padding(.vertical, 5)
                            .background(.white.opacity(0.2), in: .capsule)
                    }
                    .buttonStyle(PressedOff())
                    .help("Switch \(look.title.capitalized) off: back to the show on the beat")
                }
            }
            .foregroundStyle(.white)
            .padding(.horizontal, 12).padding(.vertical, 9)
            .background(
                LinearGradient(colors: [Color(red: 0.95, green: 0.45, blue: 0.1), Color(red: 0.55, green: 0.1, blue: 0.6)],
                               startPoint: .leading, endPoint: .trailing),
                in: .rect(cornerRadius: 12)
            )
            .help(look.help)
        }
    }
}
