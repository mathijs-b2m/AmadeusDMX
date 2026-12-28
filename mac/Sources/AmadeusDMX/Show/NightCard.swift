// The night (the show arc, live mode): the countdown, the stage the music is in, and the knobs the arc turns
// over the night. Any knob can be taken over (it then stays where you put it) and given back (Auto).
// The engine does the work (amadeus/show/arc.py); this card only shows it and sends what you change.
import AmadeusKit
import SwiftUI

struct NightCard: View {
    @Environment(AppModel.self) private var model
    var arc: ArcStatus
    /// In the show's side column: always open, as tall as the column, no glass of its own.
    var docked = false
    @AppStorage("nightCardOpen") private var cardOpen = false
    private var open: Bool { docked || cardOpen }
    @AppStorage("nightCardKnobsOpen") private var knobsOpen = false
    @AppStorage("nightCardHazeOpen") private var hazeOpen = false
    @AppStorage("nightCardHazeOpen") private var songsOpen = false
    /// The night's setup: nil follows the night (open until it starts, folded after); a click decides it.
    @State private var nightOpen: Bool?
    @AppStorage("hazePushLevel") private var hazeLevel = 50.0
    @AppStorage("hazePushSeconds") private var hazeSeconds = 30.0
    @AppStorage("hazePushEvery") private var hazeEvery = 30.0
    /// Said for a few seconds when the night starts (the stage it went to) and when the music moves the night on.
    @State private var notice: String?

    var body: some View {
        if docked {
            VStack(alignment: .leading, spacing: 10) {
                header
                noticeLine
                ScrollView(.vertical) { rows.padding(.bottom, 14) }.scrollBounceBehavior(.basedOnSize)
            }
            .padding(.horizontal, 14)
            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
            .modifier(behaviour)
        } else {
            VStack(alignment: .leading, spacing: 10) {
                header
                noticeLine
                // a short window (a laptop screen): what's under the header scrolls, the card ends above the timeline.
                // One ScrollView as tall as the rows (not a ViewThatFits: that builds every row twice, and opening the
                // card took a noticeable moment)
                HugHeight {
                    ScrollView(.vertical) { rows }.scrollIndicators(.never).scrollBounceBehavior(.basedOnSize)   // a scroller flickered while the card opened
                }
            }
        .padding(14)
        .frame(width: 340, alignment: .leading)
        .glassEffect(.regular, in: .rect(cornerRadius: 18))
            .modifier(behaviour)
        }
    }

    @ViewBuilder private var noticeLine: some View {
        if let notice {
            Label(notice, systemImage: "play.circle.fill")
                .font(.caption.weight(.semibold)).foregroundStyle(.orange)
                .fixedSize(horizontal: false, vertical: true)
                .transition(.opacity)
        }
    }

    private var behaviour: NightBehaviour {
        NightBehaviour(arc: arc, notice: $notice, nightOpen: $nightOpen,
                       keys: [open, knobsOpen, hazeOpen, songsOpen, nightOpen ?? arc.standingBy])
    }

    @ViewBuilder private var rows: some View {
        VStack(alignment: .leading, spacing: docked ? 16 : 10) {
            // what is reached for most, there without opening the card: the stage and the intensity
            if arc.on { StageRow(arc: arc, open: open, send: send) } else { ArcOffRow(send: send) }
            if let level = arc.level {
                IntensityLevelRow(level: level, levels: arc.levels ?? 5, open: open,
                                  ambience: arc.ambience && arc.timecode != true, send: send)
            }
            if let replan = arc.replan { ReplanLine(replan: replan) }
            if open {
                // live: what is touched during the night
                if (arc.hazers ?? 0) > 0 {
                    Fold(title: "Haze", symbol: "cloud.fog", summary: hazeSummary, accent: arc.haze != nil, open: $hazeOpen) {
                        Button(arc.haze == nil ? "Push" : "Push Again") { pushHaze() }
                            .controlSize(.small)
                            .help("Run the hazers at the output set under Haze, then keep the room that hazy")
                    } content: {
                        HazeRow(haze: arc.haze, send: send)
                    }
                }
                if arc.on { HeatRow(arc: arc) }
                Divider()
                // taste, changed now and then: open, a section each
                if let prefs = arc.prefs, !prefs.isEmpty {
                    PrefsRows(prefs: prefs, timecode: arc.timecode == true, send: send)
                    Divider()
                }
                SectionTitle(text: "Show")
                if let songs = model.feed.timecodeSongs {
                    Fold(title: "Timecode Songs", symbol: "metronome", summary: TimecodeSongs.summary(songs),
                         accent: false, open: $songsOpen) {
                        TimecodeSongs(songs: songs, send: model.feed.send)
                    }
                }
                if let shows = arc.namedShows, !shows.isEmpty {
                    NamedShowRow(arc: arc, shows: shows, send: send)
                }
                if (arc.uplighters ?? 0) > 0, let joe = arc.uncleJoe {
                    UncleJoeRow(on: joe, send: send)
                }
                Divider()
                // setup: open until the night starts, folded after
                Fold(title: "Night", symbol: "calendar", summary: nightSummary, accent: false,
                     open: Binding(get: { nightOpen ?? arc.standingBy }, set: { nightOpen = $0 })) {
                    NightSettings(arc: arc, send: send)
                }
                // the arc's own knobs: hardly ever touched, last
                if arc.on {
                    KnobsHeader(arc: arc, open: $knobsOpen)
                    if knobsOpen {
                        ForEach(Knob.sections, id: \.title) { sec in
                            Text(sec.title.uppercased()).font(.caption2.weight(.semibold)).foregroundStyle(.secondary)
                                .padding(.top, 2)
                            ForEach(sec.knobs) { k in KnobRow(knob: k, arc: arc, send: send) }
                        }
                    }
                }
            }
        }
    }

    private var header: some View {
        Button { if !docked { cardOpen.toggle() } } label: {
            HStack(spacing: 10) {
                Image(systemName: arc.on ? "moon.stars" : "moon.zzz").foregroundStyle(.secondary)
                VStack(alignment: .leading, spacing: 1) {
                    HStack(spacing: 5) {
                        Text(arc.on ? arc.stageName : "Show Arc Off").font(.headline)
                        if arc.timecode == true {
                            Image(systemName: "metronome").font(.caption).foregroundStyle(.orange)
                                .help("Timecode: this song plays from a show written for it")
                        }
                        if let show = arc.namedShow {
                            Image(systemName: "star.circle.fill").font(.caption).foregroundStyle(.orange)
                                .help("Named show: \(show.title)")
                        }
                        if arc.uncleJoe == true && (arc.uplighters ?? 0) > 0 {
                            Image(systemName: "figure.walk").font(.caption).foregroundStyle(.orange)
                                .help("Uncle Joe: the uplighting stays lit")
                        }
                        if arc.haze != nil {
                            Image(systemName: "cloud.fog.fill").font(.caption).foregroundStyle(.orange)
                                .help("You push the haze")
                        }
                        if !arc.manual.isEmpty {
                            Image(systemName: "hand.raised.fill").font(.caption).foregroundStyle(.orange)
                                .help("You hold \(arc.manual.count) knob\(arc.manual.count == 1 ? "" : "s")")
                        }
                    }
                    Text(clockText).font(.caption.monospacedDigit()).foregroundStyle(.secondary)
                }
                Spacer(minLength: 8)
                if let left = arc.remaining {
                    Text(left >= 0 ? hms(left) : "+\(hms(-left))")
                        .font(.title2.weight(.semibold).monospacedDigit())
                        .foregroundStyle(left < 0 ? .orange : .primary)
                        .help(left >= 0 ? "Left of the night" : "Over the night's length")
                }
                if !docked {
                    Image(systemName: "chevron.down").rotationEffect(.degrees(open ? 180 : 0)).foregroundStyle(.secondary)
                }
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .allowsHitTesting(!docked)
        .help(open ? "Close the night's card: the stage and the intensity stay" : "Open the night: the timecode songs, the knobs the show arc turns, the haze and the night's length")
    }

    private var hazeSummary: String {
        guard let h = arc.haze else { return "the show hazes by itself" }
        let pct = "\(Int((h.level * 100).rounded())) %"
        return h.mode == "push" ? "pushing \(pct), \(Int(h.left.rounded())) s" : "holding at \(pct)"
    }

    private var nightSummary: String {
        let event = arc.events.first { $0.first == arc.event }?.last ?? arc.event
        return "\(event) · \(hm(arc.length))\(arc.on ? "" : " · arc off")"
    }

    private func pushHaze() {
        send(["haze": ["level": hazeLevel / 100, "seconds": hazeSeconds, "every": hazeEvery]])
    }

    private var clockText: String {
        guard let e = arc.elapsed else {
            return "\(arc.standingBy ? "night not started" : "starts with the music") · \(hm(arc.length))"
        }
        return "\(hm(e)) of \(hm(arc.length))"
    }

    private func send(_ fields: [String: Any]) {
        model.feed.send(["type": "arc"].merging(fields) { a, _ in a })
    }
}

/// The card's animations and its notices (the night started, the arc moved on), docked or floating.
private struct NightBehaviour: ViewModifier {
    var arc: ArcStatus
    @Binding var notice: String?
    @Binding var nightOpen: Bool?
    var keys: [Bool]

    func body(content: Content) -> some View {
        content
            .animation(.snappy(duration: 0.2), value: keys)
            .animation(.snappy(duration: 0.2), value: notice)
            .onChange(of: arc.standingBy) { was, now in
                nightOpen = nil   // started or ended: the setup follows the night again
                // the night started (here or from another screen): say where it went
                guard was, !now, arc.running == true else { return }
                notice = "The night has started: the show is in \(arc.stageName) now. The music decides the stage from here."
            }
            .onChange(of: arc) { was, now in
                // the music moved a running night on by itself (not the operator's pick, not the night's start): say so
                guard was.running == true, now.running == true, was.stage != now.stage, !now.isPicked, !now.locked
                else { return }
                notice = "The arc moved on to \(now.stageName)."
            }
            .task(id: notice) {
                guard notice != nil else { return }
                try? await Task.sleep(for: .seconds(8))
                if !Task.isCancelled { notice = nil }
            }
    }
}

/// As tall as its content wants (a ScrollView: all its rows), never taller than offered: then the content scrolls.
private struct HugHeight: Layout {
    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        guard let view = subviews.first else { return .zero }
        let ideal = view.sizeThatFits(ProposedViewSize(width: proposal.width, height: nil))
        return CGSize(width: proposal.width ?? ideal.width, height: min(ideal.height, proposal.height ?? ideal.height))
    }

    func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
        subviews.first?.place(at: bounds.origin, anchor: .topLeading, proposal: ProposedViewSize(bounds.size))
    }
}

/// The knobs, as the engine names them.
struct Knob: Identifiable {
    var id: String
    var title: String
    var symbol: String
    var help: String
    var toggle = false

    /// The knobs as a lighting director thinks of them: what is in play tonight, the character of each track,
    /// how hard the lights react, and the master level.
    static let sections: [(title: String, knobs: [Knob])] = [
        ("In Play", [
            Knob(id: "groups", title: "Light Groups", symbol: "square.grid.2x2",
                 help: "How many groups of lights play: washes first, then the heads, the biggest group last. A group that hasn't played yet tonight is a surprise: it comes out on a drop. All the way down: none"),
            Knob(id: "specials", title: "Special Effects", symbol: "sparkles",
                 help: "Lasers, strobes and blinders: in the box (off), out for the big moments only (the drops), or free (as the director plans them)"),
            Knob(id: "screen", title: "LED Wall", symbol: "tv",
                 help: "The LED wall: below half only calm colour (no characters, words or psychedelics), at zero off"),
            Knob(id: "smoke", title: "Smoke", symbol: "cloud.fog", help: "How much of the planned smoke goes out"),
        ]),
        ("Character", [
            Knob(id: "movement", title: "Movement", symbol: "arrow.up.and.down.and.arrow.left.and.right",
                 help: "How busy the heads are: calm (slow sweeps and circles, beams stay on), mid (no wild paths), full (the director's beat-locked jumps). Each change re-plans the tracks in a few seconds"),
            Knob(id: "changes", title: "Look Changes", symbol: "rectangle.stack",
                 help: "How often the look changes within a song: low holds one look for up to eight phrases, high changes with every part the analysis finds. Re-plans the tracks in a few seconds"),
            Knob(id: "colour", title: "Colour Variety", symbol: "paintpalette",
                 help: "How much colour moves: low keeps a palette for several phrases, high swaps every eight bars"),
        ]),
        ("Reaction", [
            Knob(id: "response", title: "Beat Response", symbol: "waveform.path",
                 help: "How hard the lights hit with the beat: low glows and breathes, high punches every kick. A rig without moving heads keeps its calm warm-up wash while this is low"),
            Knob(id: "drops", title: "Drops", symbol: "arrow.down.to.line",
                 help: "How big a drop lands: low a lift and (above a quarter) its own look; from a third a breath of darkness; full: blackout, bang, flash (as the director plans it)"),
            Knob(id: "flashes", title: "Flashes", symbol: "bolt", help: "White flash accents and strobes"),
        ]),
        ("Level", [
            Knob(id: "intensity", title: "Brightness", symbol: "sun.max", help: "The master: how bright the whole rig plays. All the way down: dark"),
        ]),
    ]
}

private struct KnobRow: View {
    var knob: Knob
    var arc: ArcStatus
    var send: ([String: Any]) -> Void
    @State private var draft: Double?

    var body: some View {
        let manual = arc.manual.contains(knob.id)
        let value = draft ?? arc.values[knob.id] ?? 1
        HStack(spacing: 8) {
            Image(systemName: knob.symbol).frame(width: 18).foregroundStyle(.secondary)
            Text(knob.title).frame(width: 110, alignment: .leading).lineLimit(1)
            if knob.toggle {
                Toggle("", isOn: Binding(get: { value >= 0.5 }, set: { send(["knob": [knob.id: $0 ? 1.0 : 0.0]]) }))
                    .labelsHidden().toggleStyle(.switch).controlSize(.small)
                Spacer()
            } else {
                Slider(value: Binding(get: { value }, set: { v in draft = v; send(["knob": [knob.id: v]]) }), in: 0...1) { editing in
                    if !editing { draft = nil }
                }
                .controlSize(.small)
                Text(knob.id == "movement" ? ["calm", "mid", "full"][min(2, max(0, arc.movementLevel ?? 2))]
                     : knob.id == "changes" ? (arc.hold.map { $0 <= 1 ? "all" : "÷\($0)" } ?? "")
                     : knob.id == "specials" ? (value < 0.25 ? "box" : value < 0.75 ? "drops" : "free")
                     : "\(Int((value * 100).rounded()))")
                    .font(.caption.monospacedDigit()).foregroundStyle(.secondary)
                    .frame(width: 34, alignment: .trailing)
            }
            Button("Auto") { send(["auto": knob.id]) }
                .buttonStyle(.borderless)
                .font(.caption.weight(manual ? .regular : .semibold))
                .foregroundStyle(manual ? Color.secondary : Color.accentColor)
                .disabled(!manual)
                .help(manual ? "Give this knob back to the show arc" : "The show arc turns this knob")
        }
        .font(.callout)
        .help(knob.id == "groups" ? "\(knob.help) (\(arc.playing) of \(arc.groups) playing)" : knob.help)
    }
}

/// The songs that play as a timecode show, each switched on at its deck: which have their show for this set on this
/// rig, and off again here (also for a song on no deck).
private struct TimecodeSongs: View {
    var songs: [TimecodeSong]
    var send: ([String: Any]) -> Void

    static func summary(_ songs: [TimecodeSong]) -> String {
        songs.isEmpty ? "None" : songs.count == 1 ? "1 song" : "\(songs.count) songs"
    }

    var body: some View {
        if songs.isEmpty {
            Text("No songs yet. Switch on Timecode Show at a song's deck: that song plays as a timecode show from then on, all others as usual.")
                .font(.caption).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
        } else {
            VStack(alignment: .leading, spacing: 8) {
                ForEach(songs) { song in
                    HStack(spacing: 8) {
                        VStack(alignment: .leading, spacing: 1) {
                            Text(GenreArt.titleParts(song.title).title).font(.callout).lineLimit(1).help(song.title)
                            Text(song.saved ? "Written for this set and rig" : "Not written yet for this set and rig")
                                .font(.caption).foregroundStyle(.secondary)
                        }
                        Spacer(minLength: 4)
                        Toggle("Timecode for \(song.title)", isOn: Binding(get: { true }, set: { on in
                            if !on { send(["type": "timecode", "song": song.id]) }
                        }))
                        .labelsHidden().toggleStyle(.switch).controlSize(.mini)
                        .help("Switch timecode off for this song. Its written show is kept.")
                    }
                }
            }
        }
    }
}

/// Uncle Joe: the wall uplighting never goes dark, all night (engine/uplights.py): nobody walking to the toilets in a
/// blackout trips over a chair. The uplighters still play the music, by changing colour: they only can't go dim.
private struct UncleJoeRow: View {
    let on: Bool
    let send: ([String: Any]) -> Void

    var body: some View {
        HStack(spacing: 8) {
            Image(systemName: "figure.walk").frame(width: 18).foregroundStyle(on ? Color.orange : Color.secondary)
            VStack(alignment: .leading, spacing: 1) {
                Text("Uncle Joe").font(.callout.weight(.semibold))
                Text("Keep Uncle Joe from tripping in the dark: turn on so the uplights never go dim during the night")
                    .font(.caption).foregroundStyle(on ? Color.orange : Color.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
            Spacer()
            Toggle("Uncle Joe", isOn: Binding(get: { on }, set: { send(["uncle_joe": $0]) }))
                .labelsHidden().toggleStyle(.switch).controlSize(.small)
        }
        .help("Keeps the uplighting round the walls on all night, so a guest walking to the toilets never ends up in the dark. The uplights still move with the music: the rhythm and the variation play as colour, they just never go dim or dark.")
    }
}

/// The operator's intensity level: how hard the show plays, 1 … 5. 2 is the show as designed; 1 a step gentler;
/// 3, 4 and 5 ever harder, 5 with a lot of strobing, every look harder and very fast waves now and then. The set's flash limit holds.
private struct IntensityLevelRow: View {
    var level: Int
    var levels: Int
    var open: Bool
    var ambience: Bool
    var send: ([String: Any]) -> Void

    private var status: String {
        if ambience { return "Rests while Ambience is on" }
        return switch level {
        case 1: "Gentler: no strobing heads, calmer paths"
        case 2: "The show as designed"
        case 3: "Harder: the heads hit the kick, drops flash"
        case 4: "Drops hammer, builds strobe, faster heads"
        default: "All out: every look harder, fast heads, waves"
        }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack(spacing: 8) {
                Image(systemName: "flame").frame(width: 18).foregroundStyle(level > 2 ? Color.orange : Color.secondary)
                Text("Intensity").font(.callout.weight(.semibold)).frame(width: 62, alignment: .leading)
                Picker("Intensity", selection: Binding(get: { level }, set: { send(["level": $0]) })) {
                    ForEach(1...max(levels, 1), id: \.self) { Text("\($0)").tag($0) }
                }
                .pickerStyle(.segmented).labelsHidden()
            }
            if open {
                Text(status).font(.caption).foregroundStyle(level > 2 ? Color.orange : Color.secondary)
                    .padding(.leading, 26)
            }
        }
        .help("How hard the show plays, whatever the knobs say: 2 is the show as designed, 1 a step gentler, 5 really intense (a lot of strobing, every look harder, the heads twice as fast, very fast waves now and then). Within the set's flash limit. Re-plans the tracks in a few seconds")
    }
}

/// A change on its way to the lights: the tracks being planned again, then the playing track's new plan waiting
/// for the next phrase (it takes over as the phrase starts: the phrase change is the transition).
private struct ReplanLine: View {
    var replan: Replan

    private var text: String {
        if replan.state != "waiting" { return "Re-planning the tracks…" }
        guard let s = replan.inSeconds else { return "New plan starts with the next track" }
        return s < 1 ? "New plan starts now" : "New plan starts with the next phrase, in \(Int(s.rounded())) s"
    }

    var body: some View {
        HStack(spacing: 8) {
            if replan.state == "waiting" {
                Image(systemName: "clock").frame(width: 18)
            } else {
                ProgressView().controlSize(.mini).frame(width: 18)
            }
            Text(text).font(.caption).monospacedDigit()
        }
        .foregroundStyle(.secondary)
        .help("A change you made (intensity, a knob, a preference) is planned into the tracks first, then the playing track takes it over as the next phrase starts, so the switch lands with the music")
    }
}

/// The operator's show preferences (show/prefs.py): their taste for the whole night, a row of buttons each, Auto the
/// show's own way. The arc still turns the night within them. Not in the Lightshow: it plays its plan as made.
private struct PrefsRows: View {
    var prefs: [ShowPref]
    var timecode: Bool
    var send: ([String: Any]) -> Void

    private static let titles = ["movement": "Movement", "sequencing": "Sequencing", "ambience": "Ambience"]
    private static let icons = ["movement": "wind", "sequencing": "square.grid.3x3", "ambience": "moon.haze"]
    private static let stepLabels = ["beat": "Beat"]
    private static let notes = [
        "movement": [
            "auto": "The director picks: mostly gliding, on the beat at peaks",
            "flowing": "Heads always glide, the lights play the rhythm",
            "beat": "Heads move on the beat, the faster the music the faster",
        ],
        "sequencing": [
            "auto": "Now and then neighbouring lights take turns",
            "boost": "Lots of lights taking turns, in smaller groups, faster",
        ],
        "ambience": [
            "off": "The show plays the music's beat",
            "on": "Slow light: gobos, prisms and colours melt into each other",
        ],
    ]
    private static let help = [
        "movement": "How the moving heads move with the music. Auto: the director chooses per part of a track: mostly smooth paths at a steady pace of their own, the same at any tempo, while the lights play the rhythm; now and then twice as fast; on the beat only where the music asks for it, like the peak of a drop (and moves that are steps by nature, like a swing or a bounce). Flowing: the heads always glide, never on the beat. Beat: every path lands on the beat and follows the tempo. Re-plans the tracks in a few seconds",
        "sequencing": "How much of the music's rhythm runs through the lights as neighbours taking turns: lights next to each other alternate in colour or switch on and off, in 2 to 8 steps, alone or in groups. Auto: now and then, in a groove or a build-up. Boost: in every energetic part, faster and in smaller groups. Re-plans the tracks in a few seconds",
        "ambience": "Slow, gentle light in place of the show on the beat: the heads glide, gobos, prisms and colours mix softly, and groups of lights take turns fading in and out. The music only sets the atmosphere, how full the light is and its colours: no hits, no drops, no strobes. The intensity level and the sequencing rest meanwhile. Best with a little haze. Re-plans the tracks in a few seconds",
    ]

    private func note(_ p: ShowPref) -> String {
        if timecode { return "Not in a timecode show: it plays its own" }
        if p.name != "ambience", prefs.contains(where: \.isAmbienceOn) { return "Rests while Ambience is on" }
        return Self.notes[p.name]?[p.value] ?? ""
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                SectionTitle(text: "Preferences")
                Spacer()
                if prefs.contains(where: { !$0.isDefault }) {
                    Button("Back to Auto") {
                        send(["prefs": Dictionary(uniqueKeysWithValues: prefs.map { ($0.name, $0.steps.first ?? "auto") })])
                    }
                    .buttonStyle(.link).font(.caption)
                }
            }
            ForEach(prefs) { p in
                VStack(alignment: .leading, spacing: 3) {
                    HStack(spacing: 8) {
                        Image(systemName: Self.icons[p.name] ?? "slider.horizontal.3").frame(width: 18)
                            .foregroundStyle(p.isDefault ? Color.secondary : Color.accentColor)
                        Text(Self.titles[p.name] ?? p.name.capitalized).font(.callout.weight(.semibold))
                            .frame(width: 86, alignment: .leading)
                        Picker(Self.titles[p.name] ?? p.name, selection: Binding(
                            get: { p.value }, set: { send(["prefs": [p.name: $0]]) }
                        )) {
                            ForEach(p.steps, id: \.self) { Text(Self.stepLabels[$0] ?? $0.capitalized).tag($0) }
                        }
                        .pickerStyle(.segmented).labelsHidden()
                    }
                    Text(note(p))
                        .font(.caption).foregroundStyle(.secondary).padding(.leading, 26)
                }
                .help(Self.help[p.name] ?? "")
            }
        }
    }
}

/// The DJ's named show: a fixed style for their whole set (Prydz Tomorrow …), per genre; None: the house style of
/// each track's genre. The tracks are planned again in the background when it changes.
private struct NamedShowRow: View {
    var arc: ArcStatus
    var shows: [NamedShow]
    var send: ([String: Any]) -> Void

    private var genres: [String] {
        var out: [String] = []
        for show in shows where !out.contains(show.genre) { out.append(show.genre) }
        return out
    }

    private func of(_ genre: String) -> [NamedShow] { shows.filter { $0.genre == genre } }

    private var playing: Bool { arc.namedShow != nil && arc.timecode != true }

    private var caption: String {
        guard let show = arc.namedShow else { return "Each track in its genre's style" }
        return arc.timecode == true ? "Waits while the timecode show plays" : "Every track in \(show.title), until you pick None"
    }

    private var selection: Binding<String> {
        Binding(get: { arc.named ?? "" }, set: { send(["named": $0]) })
    }

    var body: some View {
        HStack(spacing: 8) {
            Image(systemName: "star.circle").frame(width: 18)
                .foregroundStyle(playing ? Color.orange : Color.secondary)
            VStack(alignment: .leading, spacing: 1) {
                Text("Named Show").font(.callout.weight(.semibold))
                Text(caption).font(.caption).foregroundStyle(playing ? Color.orange : Color.secondary)
            }
            Spacer()
            Picker("Named Show", selection: selection) {
                Text("None").tag("")
                ForEach(genres, id: \.self) { genre in
                    SwiftUI.Section {
                        ForEach(of(genre)) { show in
                            Text(show.title).tag(show.key)
                        }
                    } header: {
                        Text(genre.capitalized)
                    }
                }
            }
            .labelsHidden().pickerStyle(.menu).controlSize(.small).fixedSize()
        }
        .help("A show with a style of its own, for a DJ who wants one look all set long: its colours, how the heads light and move. Every track is lit in it, whatever its genre. Takes a few seconds per track to prepare; the show keeps playing meanwhile.")
    }
}

/// The haze push: the hazers at a level for a while (to fill the room), then the room kept that hazy with
/// bursts at that level until given back (Auto). Push itself is on the Haze line, reachable folded.
private struct HazeRow: View {
    var haze: HazePush?
    var send: ([String: Any]) -> Void
    @AppStorage("hazePushLevel") private var level = 50.0
    @AppStorage("hazePushSeconds") private var seconds = 30.0
    @AppStorage("hazePushEvery") private var every = 30.0

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack(spacing: 8) {
                Image(systemName: "cloud.fog").frame(width: 18).foregroundStyle(.secondary)
                Text("Output").frame(width: 110, alignment: .leading)
                Slider(value: $level, in: 5...100, step: 5).controlSize(.small)
                Text("\(Int(level)) %").font(.caption.monospacedDigit()).foregroundStyle(.secondary)
                    .frame(width: 40, alignment: .trailing)
            }
            .help("How hard the hazers run while you push: a level at which yours make haze")
            HStack(spacing: 8) {
                Image(systemName: "timer").frame(width: 18).foregroundStyle(.secondary)
                Text("For").frame(width: 110, alignment: .leading)
                Stepper(value: $seconds, in: 5...600, step: 5) {
                    Text("\(Int(seconds)) s").font(.callout.monospacedDigit())
                }
                .controlSize(.small)
            }
            .help("How long the push runs: long enough to fill the room")
            HStack(spacing: 8) {
                Image(systemName: "repeat").frame(width: 18).foregroundStyle(.secondary)
                Text("Then every").frame(width: 110, alignment: .leading)
                Stepper(value: $every, in: 10...600, step: 5) {
                    Text("\(Int(every)) s").font(.callout.monospacedDigit())
                }
                .controlSize(.small)
            }
            .help("How often a short burst at this output tops the haze up: shorter when the room loses it fast")
            HStack {
                Text(status).font(.caption).foregroundStyle(haze == nil ? Color.secondary : Color.orange)
                Spacer()
                Button("Auto") { send(["haze": "auto"]) }
                    .buttonStyle(.borderless).font(.caption)
                    .disabled(haze == nil)
                    .help(haze == nil ? "The show hazes by itself" : "Give the haze back to the show")
            }
        }
        .font(.callout)
    }

    private var status: String {
        guard let h = haze else { return "The show hazes by itself" }
        let pct = "\(Int((h.level * 100).rounded())) %"
        return h.mode == "push" ? "Pushing at \(pct): \(Int(h.left.rounded())) s left"
            : "Holding the haze: a burst at \(pct) every \(Int((h.every ?? 0).rounded())) s"
    }
}

/// The stage the night is in, as a menu of the event's stages: pick one to go there now. Hold keeps the night
/// in it. The menu's label is the stage the show plays in right now. Until the night is started the show stays
/// in the stage picked here, and Start Night stands where Hold does.
private struct StageRow: View {
    var arc: ArcStatus
    var open: Bool
    var send: ([String: Any]) -> Void

    /// The stage a started night begins in.
    private var first: String { arc.stages.first?.last ?? "its first stage" }

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack(spacing: 8) {
                Image(systemName: "flag").frame(width: 18).foregroundStyle(arc.locked ? Color.orange : Color.secondary)
                Text("Stage").font(.callout.weight(.semibold)).frame(width: 62, alignment: .leading)
                Picker("Stage", selection: Binding(get: { arc.stage }, set: { send(["stage": $0]) })) {
                    ForEach(arc.stages, id: \.self) { s in Text(s.last ?? "").tag(s.first ?? "") }
                }
                .labelsHidden().pickerStyle(.menu)
                .help(arc.standingBy ? "The stage the show plays in until you start the night. Pick another to play in that one"
                      : "The stage the night is in. Pick another to go there now (the arc carries on from there)")
                if arc.standingBy {
                    Button { send(["start": true]) } label: { Label("Start Night", systemImage: "play.fill") }
                        .controlSize(.small).buttonStyle(.borderedProminent)
                        .help("Start the night: the show goes to \(first) and the clock starts. From there the music decides the stage")
                } else {
                    Toggle(isOn: Binding(get: { arc.locked }, set: { send(["lock": $0]) })) {
                        Label("Hold", systemImage: arc.locked ? "pin.fill" : "pin")
                    }
                    .toggleStyle(.button).controlSize(.small).tint(.orange)
                    .help(arc.locked ? "Held: the arc stays in this stage. Click to let the music decide again"
                          : "Keep the night in this stage until you let go")
                }
            }
            if open {
                Text(arc.standingBy ? "The show stays in this stage until you start the night"
                     : arc.locked ? "Held: the arc stays in this stage"
                     : arc.isPicked ? "Your pick: the arc carries on from here" : "The music decides the stage")
                    .font(.caption).foregroundStyle(arc.locked || arc.isPicked ? Color.orange : Color.secondary)
                    .padding(.leading, 26)
            }
        }
    }
}

/// A small capital heading over a part of the card.
private struct SectionTitle: View {
    var text: String
    var body: some View {
        Text(text.uppercased()).font(.caption2.weight(.semibold)).foregroundStyle(.secondary)
    }
}

/// A part of the card folded to one line (its title and what it is set to); an accessory (Push) stays reachable.
private struct Fold<Accessory: View, Content: View>: View {
    var title: String
    var symbol: String
    var summary: String
    var accent: Bool
    @Binding var open: Bool
    @ViewBuilder var accessory: Accessory
    @ViewBuilder var content: Content

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack(spacing: 8) {
                Button { open.toggle() } label: {
                    HStack(spacing: 8) {
                        Image(systemName: symbol).frame(width: 18).foregroundStyle(accent ? Color.accentColor : Color.secondary)
                        Text(title).font(.callout.weight(.semibold))
                        if !open {
                            Text(summary).font(.caption).foregroundStyle(accent ? Color.orange : Color.secondary)
                                .lineLimit(1)
                        }
                        Spacer(minLength: 4)
                        Image(systemName: "chevron.down").font(.caption).rotationEffect(.degrees(open ? 180 : 0))
                            .foregroundStyle(.secondary)
                    }
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                accessory
            }
            if open { content }
        }
    }
}

extension Fold where Accessory == EmptyView {
    init(title: String, symbol: String, summary: String, accent: Bool, open: Binding<Bool>,
         @ViewBuilder content: () -> Content) {
        self.init(title: title, symbol: symbol, summary: summary, accent: accent, open: open,
                  accessory: { EmptyView() }, content: content)
    }
}

/// The show arc switched off: said where the stage would be, with the way back on (then Start Night is there).
private struct ArcOffRow: View {
    var send: ([String: Any]) -> Void

    var body: some View {
        HStack(spacing: 8) {
            Image(systemName: "moon.zzz").frame(width: 18).foregroundStyle(.secondary)
            VStack(alignment: .leading, spacing: 1) {
                Text("Show arc is off").font(.callout.weight(.semibold))
                Text("Every track plays as the director made it, no night").font(.caption).foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
            Spacer(minLength: 6)
            Button("Turn On") { send(["enabled": true]) }
                .controlSize(.small).buttonStyle(.borderedProminent)
                .help("Switch the show arc on: the night gets its stages, from warm-up to finale, and Start Night appears")
        }
    }
}

/// The knobs the show arc turns, folded away until asked for: they are set once, not played.
private struct KnobsHeader: View {
    var arc: ArcStatus
    @Binding var open: Bool

    var body: some View {
        Button { open.toggle() } label: {
            HStack(spacing: 8) {
                Image(systemName: "slider.horizontal.3").frame(width: 18).foregroundStyle(.secondary)
                Text("Knobs").font(.callout.weight(.semibold))
                Text(arc.manual.isEmpty ? "the show arc turns them" : "you hold \(arc.manual.count)")
                    .font(.caption).foregroundStyle(arc.manual.isEmpty ? Color.secondary : Color.orange)
                Spacer()
                Image(systemName: "chevron.down").font(.caption).rotationEffect(.degrees(open ? 180 : 0))
                    .foregroundStyle(.secondary)
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .help("The knobs the show arc turns over the night: what is in play, the character, the reaction and the brightness. Take one over and it stays where you put it")
    }
}

/// How hot the mix runs (what the stages are detected from).
private struct HeatRow: View {
    var arc: ArcStatus

    var body: some View {
        HStack(spacing: 8) {
            Image(systemName: "thermometer.medium").frame(width: 18).foregroundStyle(.secondary)
            Text("Music heat").frame(width: 110, alignment: .leading)
            ProgressView(value: arc.heat).tint(.orange)
            Image(systemName: arc.trend > 0.02 ? "arrow.up.right" : arc.trend < -0.02 ? "arrow.down.right" : "arrow.right")
                .font(.caption).foregroundStyle(.secondary)
            if let bpm = arc.bpm { Text("\(Int(bpm.rounded()))").font(.caption.monospacedDigit()).foregroundStyle(.secondary) }
        }
        .font(.callout)
        .help("How hot the mix runs: the tracks' energy and the tempo against tonight's warm-up tempo\(arc.baseBpm.map { " (\(Int($0.rounded())) BPM)" } ?? ""). The stages are detected from it.")
    }
}

/// The event type, the night's length, on/off, and starting or ending the night.
private struct NightSettings: View {
    var arc: ArcStatus
    var send: ([String: Any]) -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                Picker("Event", selection: Binding(get: { arc.event }, set: { send(["event": $0]) })) {
                    ForEach(arc.events, id: \.self) { e in Text(e.last ?? "").tag(e.first ?? "") }
                }
                .help("What kind of night: it names the stages, sets where in the night they may come, and the character (a wedding: fewer lasers, less smoke)")
            }
            HStack {
                Text("Length")
                Spacer()
                Button { send(["length_s": arc.length - 900]) } label: { Image(systemName: "minus") }
                    .buttonStyle(.borderless).disabled(arc.length <= 1800)
                Text(hm(arc.length)).font(.body.monospacedDigit()).frame(width: 48)
                Button { send(["length_s": arc.length + 900]) } label: { Image(systemName: "plus") }
                    .buttonStyle(.borderless).disabled(arc.length >= 12 * 3600)
            }
            .help("How long the night is: the countdown, and where the warm-up and the finale belong (a quarter of an hour per click)")
            HStack {
                Toggle("Show arc", isOn: Binding(get: { arc.on }, set: { send(["enabled": $0]) }))
                    .help("Off: the lights play every track as the director made it, at full")
                Spacer()
                if !arc.manual.isEmpty {
                    Button("All Auto") { send(["auto": "all"]) }.controlSize(.small)
                }
                if !arc.standingBy {   // (Start Night stands by the stage, up top)
                    Button(arc.running == true ? "End Night" : "New Night") { send(["reset": true]) }.controlSize(.small)
                        .help(arc.running == true ? "End the night: the clock stops and the show stays in one stage until you start a night again"
                              : "Start again: the clock waits for the music, the night begins with the warm-up")
                }
            }
        }
        .font(.callout)
    }
}

private func hm(_ s: Double) -> String {
    let m = max(0, Int(s / 60))
    return String(format: "%d:%02d", m / 60, m % 60)
}

private func hms(_ s: Double) -> String {
    let t = max(0, Int(s))
    return String(format: "%d:%02d:%02d", t / 3600, t % 3600 / 60, t % 60)
}
