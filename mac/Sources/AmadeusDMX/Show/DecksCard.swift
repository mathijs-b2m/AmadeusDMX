// VirtualDJ's decks: what each one plays and how far its show is prepared.
import AmadeusKit
import SwiftUI

struct DecksCard: View {
    @Environment(AppModel.self) private var model
    /// Perform Only: no stage to keep clear, the card and its picture grow.
    var big = false
    private var width: CGFloat { big ? 480 : 330 }

    var body: some View {
        let active = GenreArt.shown(model.feed.decks, last: memory.last)  // (paused: the deck that played last)
        let _ = GenreArt.active(model.feed.decks).map { memory.last = $0.deck }
        let picture = active.flatMap { GenreArt.picture(genre: $0.genre, track: $0.track, folder: Self.art) }
        VStack(alignment: .leading, spacing: 0) {
            if let active, let picture {  // the playing track on its genre's picture, nothing else over it
                GenreBanner(deck: active, picture: picture, width: width, height: big ? 210 : 124, big: big)
                    .id(picture)
                    .transition(.opacity)
            }
            VStack(alignment: .leading, spacing: 10) {
                if let active, picture != nil { TimecodeSwitch(deck: active) }
                if let link = model.feed.link {  // VirtualDJ on a DJ laptop: how the link is doing
                    HStack(spacing: 6) {
                        Image(systemName: "laptopcomputer").foregroundStyle(link.up ? Color.green : Color.orange)
                        Text(link.name).font(.caption.weight(.semibold)).lineLimit(1)
                        Spacer()
                        Text(link.up ? String(format: "±%.0f ms · %d lost", link.jitterMs, link.lost) : "link down")
                            .font(.caption2.monospacedDigit()).foregroundStyle(.secondary)
                    }
                    if !link.fetching.isEmpty {
                        Label("Fetching \(link.fetching.joined(separator: ", "))", systemImage: "arrow.down.circle")
                            .font(.caption2).foregroundStyle(.secondary).lineLimit(1)
                    }
                }
                // the playing deck is on the banner: its number, steps and volume are there; the others come next
                let others = model.feed.decks.filter { picture == nil || $0.deck != active?.deck }
                if picture != nil, !others.isEmpty {
                    Text("Up next").font(.caption2.weight(.semibold)).textCase(.uppercase).tracking(0.8)
                        .foregroundStyle(.secondary).padding(.bottom, -4)
                }
                ForEach(others) { d in
                    DeckRow(deck: d)
                }
            }
            .padding(14)
        }
        .frame(width: width)
        .clipShape(.rect(cornerRadius: 18))
        .glassEffect(.regular, in: .rect(cornerRadius: 18))
        .animation(.easeInOut(duration: 0.6), value: picture)
    }

    private static let art = GenreArt.folder()
    @State private var memory = Memory()   // (a class: the body notes the playing deck without a view update)

    private final class Memory { var last: Int? }
}

/// The playing track across the top of the card: its genre's picture (artwork/genres), the title in large type
/// along its bottom edge, the genre in a corner.
private struct GenreBanner: View {
    let deck: DeckInfo
    let picture: URL
    var width: CGFloat = 330
    var height: CGFloat = 124
    var big = false
    @MainActor private static var loaded: [URL: NSImage] = [:]  // (the card redraws with every feed update)

    var body: some View {
        let name = GenreArt.titleParts(deck.track)
        ZStack(alignment: .bottomLeading) {
            if let img = Self.image(picture) {
                Image(nsImage: img).resizable().scaledToFill()
                    .frame(width: width, height: height).clipped()
            }
            RigGlow()  // the picture in the colours the lights play, swelling and fading with them
            LinearGradient(stops: [.init(color: .black.opacity(0.5), location: 0), .init(color: .clear, location: 0.38),
                                   .init(color: .clear, location: 0.45), .init(color: .black.opacity(0.85), location: 1)],
                           startPoint: .top, endPoint: .bottom)
            VStack(alignment: .leading, spacing: 1) {
                if !name.artist.isEmpty {
                    Text(name.artist).font((big ? Font.callout : .caption).weight(.semibold)).opacity(0.85).lineLimit(1)
                }
                Text(name.title).font((big ? Font.title : .title3).weight(.heavy)).lineLimit(big ? 2 : 1)
            }
            .foregroundStyle(.white)
            .shadow(color: .black.opacity(0.6), radius: 4)
            .padding(.horizontal, big ? 18 : 14).padding(.bottom, big ? 14 : 10)
        }
        .frame(width: width, height: height)
        // the title on the picture only: on the whole banner it would cover the genre's, the steps' and the deck's
        // own hints (SwiftUI on the Mac shows the outer one there)
        .help(deck.track)
        .overlay(alignment: .topLeading) { genreName }
        .overlay(alignment: .topTrailing) {  // the deck: its steps (one mark once ready) and its number
            HStack(spacing: 6) {
                if let s = deck.status { DeckSteps(status: s, label: false) }
                if !deck.play {  // nothing plays: the deck that played last, paused
                    Image(systemName: "pause.fill").font(.caption.weight(.bold)).foregroundStyle(.white.opacity(0.85))
                        .help("Paused")
                }
                DeckBadge(deck: deck)
            }
            .environment(\.colorScheme, .dark)
            .padding(big ? 12 : 9)
        }
        .overlay(alignment: .bottom) {  // its volume, a thin line along the bottom edge
            GeometryReader { g in
                Rectangle().fill(.green).frame(width: g.size.width * min(1, max(0, deck.vol)), height: 3)
                    .frame(maxHeight: .infinity, alignment: .bottomLeading)
            }
            .allowsHitTesting(false)  // (the title's hint under it)
        }
    }

    /// The genre, large, top left: the card says at a glance what plays (and in which style, when the set lights it
    /// in another genre's).
    private var genreName: some View {
        let genre = deck.genre ?? "", style = deck.style ?? ""
        return VStack(alignment: .leading, spacing: 0) {
            Text(GenreArt.title(genre))
                .font(.system(size: big ? 44 : 28, weight: .black).italic())
                .tracking(-0.5)
                .lineLimit(1).minimumScaleFactor(0.6)
            if !style.isEmpty, style != genre {
                Text("in the \(GenreArt.title(style)) style").font((big ? Font.callout : .caption2).weight(.semibold)).opacity(0.85)
            }
        }
        .foregroundStyle(.white)
        .shadow(color: .black.opacity(0.55), radius: 6, y: 1)
        .padding(.horizontal, big ? 18 : 14).padding(.top, big ? 12 : 8)
        .frame(maxWidth: width * 0.6, alignment: .leading)  // (the deck's steps and number top right)
        .help("Genre: \(genre)." + (!style.isEmpty && style != genre ? " Lit in the set's \(style) style, so the set looks like one show." : ""))
    }

    @MainActor private static func image(_ url: URL) -> NSImage? {
        if let img = loaded[url] { return img }
        let img = NSImage(contentsOf: url)
        loaded[url] = img
        return img
    }
}

/// The rig's colours over the banner's picture: stage left's on the left, stage right's on the right, tinting it
/// (colour blend) and glowing with the lights' brightness (CardGlow), redrawn with the display, the rest of the card not.
private struct RigGlow: View {
    @Environment(AppModel.self) private var model
    @State private var glow = CardGlow()
    @State private var clock = Clock()   // (a class: drawing changes it without a view update)

    private final class Clock { var last = Date() }

    var body: some View {
        TimelineView(.animation(minimumInterval: 1 / 30)) { tick in
            let (a, b, level) = step(tick.date)
            ZStack {
                // the picture takes on the lights' colours, more as they shine
                LinearGradient(colors: [a.opacity(0.3 + 0.45 * level), b.opacity(0.3 + 0.45 * level)],
                               startPoint: .leading, endPoint: .trailing)
                    .blendMode(.color)
                // and glows with them, like haze lit from below
                ZStack {
                    EllipticalGradient(colors: [a.opacity(0.5 * level), .clear], center: UnitPoint(x: 0.2, y: 1),
                                       startRadiusFraction: 0, endRadiusFraction: 0.75)
                    EllipticalGradient(colors: [b.opacity(0.5 * level), .clear], center: UnitPoint(x: 0.8, y: 1),
                                       startRadiusFraction: 0, endRadiusFraction: 0.75)
                }
                .blendMode(.plusLighter)
            }
        }
        .allowsHitTesting(false)
    }

    private func step(_ now: Date) -> (Color, Color, Double) {
        let feed = model.feed
        // the full frames' lights, or in Perform Only the lights in short (left and right)
        var fx = now.timeIntervalSince(feed.latestFrameArrival) < 1 ? feed.latestFrame?.fx : nil
        if fx?.isEmpty != false {
            let (short, when) = feed.latestGlow
            fx = now.timeIntervalSince(when) < 1 ? short : nil
        }
        glow.step(fx?.isEmpty == false ? fx : nil, dt: now.timeIntervalSince(clock.last))
        clock.last = now
        return (Color(red: glow.left.r, green: glow.left.g, blue: glow.left.b),
                Color(red: glow.right.r, green: glow.right.g, blue: glow.right.b), glow.level)
    }
}

struct DeckRow: View {
    var deck: DeckInfo

    var body: some View {
        VStack(alignment: .leading, spacing: 5) {
            HStack(spacing: 8) {
                DeckBadge(deck: deck)
                Text(deck.track).font(.callout.weight(.medium)).lineLimit(1)
                if deck.genre == "cinematic" {  // a program of its own: say so
                    Image(systemName: "film.stack").foregroundStyle(.orange).help("Cinematic program")
                }
                GenreChip(genre: deck.genre ?? "", source: deck.genreSource ?? "", style: deck.style ?? "")
                Spacer()
                Image(systemName: deck.play ? "play.fill" : "pause.fill").font(.caption).foregroundStyle(.secondary)
            }
            ProgressView(value: min(1, deck.vol)).progressViewStyle(.linear).tint(deck.play ? .green : .gray)
            if let s = deck.status { DeckSteps(status: s) }
            TimecodeSwitch(deck: deck)
        }
    }
}

/// This song as a timecode show, on its own deck: a setting of the song, remembered (amadeus/timecode/songs.py). Off
/// for every other one. A switch with its label right beside it, one control (not a pill: those only tell something);
/// at the far side how far the show is: the song's usual show plays until it is ready.
struct TimecodeSwitch: View {
    @Environment(AppModel.self) private var model
    var deck: DeckInfo

    var body: some View {
        let state = deck.timecodeState
        HStack(spacing: 6) {
            Toggle("Timecode for \(deck.track)", isOn: Binding(get: { deck.timecode == true }, set: { set($0) }))
                .labelsHidden().toggleStyle(.switch).controlSize(.mini)
            Text("Timecode Show").font(.callout)
                .foregroundStyle(deck.timecode == nil ? .secondary : .primary)
                .contentShape(.rect)
                .onTapGesture { if deck.timecode != nil { set(deck.timecode != true) } }  // (one control: its label clicks too)
                .accessibilityHidden(true)
                .layoutPriority(1)
            Spacer(minLength: 4)
            if let status = Self.status(state) {
                Text(status).monospacedDigit().foregroundStyle(state == .failed ? Color.red : Color.secondary)
            }
            if state == .failed {
                Button("Try Again") { model.feed.send(deck.timecodeMessage(true)) }.controlSize(.mini)
            }
        }
        .disabled(deck.timecode == nil)
        .font(.caption).lineLimit(1)
        .help(deck.timecode == nil ? "Timecode: possible once this song's file is here" : Self.hint(state))
    }

    private func set(_ on: Bool) { model.feed.send(deck.timecodeMessage(on)) }

    /// How far its show is (nil: off, nothing to say).
    static func status(_ s: DeckInfo.TimecodeState) -> String? {
        switch s {
        case .off: nil
        case .waiting: "Getting ready"
        case .writing(let k, let n): "Writing \(k)/\(n)"
        case .astraComing: "Astra's version is coming"
        case .ready: "Ready"
        case .failed: "Failed"
        }
    }

    static func hint(_ s: DeckInfo.TimecodeState) -> String {
        switch s {
        case .off: "Off: this song plays its usual show. Switched on, it gets a timecode show, written for it on this rig, every hit and swell in time. Remembered for this song; every other song plays as usual."
        case .waiting, .writing: "This song's timecode show is being made. Its usual show plays until it is ready."
        case .astraComing: "Amadeus' own timecode show for this song plays now. GPT-6.3 Astra is writing its version, which takes over as soon as its first part is there."
        case .ready: "This song plays as a timecode show, also the next time."
        case .failed: "This song's timecode show could not be written: its usual show plays."
        }
    }
}

/// The deck's number in a circle, blue while it plays.
struct DeckBadge: View {
    var deck: DeckInfo

    var body: some View {
        Text("\(deck.deck)")
            .font(.caption.weight(.bold))
            .frame(width: 20, height: 20)
            .background(deck.play ? Color.accentColor : Color.secondary.opacity(0.3), in: .circle)
            .foregroundStyle(.white)
            .help("Deck \(deck.deck)\(deck.play ? ", playing" : "")")
    }
}

/// How far a deck's track is prepared: the steps as icons, each explained on hover, one mark once all are done;
/// `label`: the kind of plan written beside them.
struct DeckSteps: View {
    var status: TrackStatus
    var label = true

    var body: some View {
        let s = status
        HStack(spacing: 5) {
            if GenreArt.ready(DeckRow.states(s)) {  // all prepared: one mark instead of the chips
                StepChip(title: "Ready", icon: "checkmark", state: "done",
                         hint: "Ready: \(s.stream.map { "\($0.capitalized) copy, " } ?? "")analysis\(s.stems == "n/a" ? "" : ", instruments") and \(s.lights == "timecode" ? "timecode show" : DeckRow.lights(s.lights ?? "AI plan", settled: s.ai == "n/a")) done")
                if s.stems == "n/a" { InstrumentsChip() }
                if s.lights == "timecode" { WrittenBy(status: s) }
            } else {
                if let stream = s.stream {
                    StepChip(title: "\(stream.capitalized) copy", icon: "arrow.down.circle",
                             state: s.copy == "waiting" ? "running" : s.copy, hint: DeckRow.noCopy(stream, s.copy))
                }
                StepChip(title: "Analysis", icon: "waveform", state: s.analysis)
                if s.stems == "n/a" {
                    InstrumentsChip()
                } else {
                    StepChip(title: "Instruments", icon: "slider.vertical.3", state: s.stems,
                             extra: s.stems == "running" ? s.elapsed.map { timeString(Double($0)) } : nil)
                }
                if s.timecode == "running" {
                    EmptyView()  // (the song's Timecode switch says how far it is)
                } else if s.timecode != nil && s.lights == "timecode" {
                    StepChip(title: "Timecode", icon: "metronome", state: s.timecode,
                             hint: s.timecodeFrom == "saved" ? "Timecode: played from the show saved earlier for this track on this rig"
                                 : "Timecode: written for this track on this rig and saved, played from it the next time")
                    if s.lights == "timecode" { WrittenBy(status: s) }
                } else {
                    let deciding = s.ai == "running" && s.writing != true  // (writing the show: the AI has decided every phrase)
                    StepChip(title: "AI", icon: "sparkles", state: s.ai == "running" && !deciding ? "done" : s.ai,
                             extra: !deciding ? nil : s.astraListens ? "Astra listening" : "\(s.aiDone ?? 0)/\(s.aiTotal.map(String.init) ?? "…")",
                             hint: deciding && s.astraListens ? "GPT-6.3 Astra listens to the song to direct it; its show takes over when it is ready" : nil)
                    if s.writing == true {
                        StepChip(title: "Show", icon: "pencil", state: "running", extra: "Writing the show")
                    }
                }
            }
            if label {
                Spacer()
                if let l = s.lights, l != "timecode" {  // (the Timecode switch says that)
                    Text(DeckRow.lights(l, settled: s.ai == "n/a")).font(.caption2).foregroundStyle(.secondary).lineLimit(1)
                }
            }
        }
    }
}

/// Whose timecode show plays, while GPT-6.3 Astra may write them (Settings › Director, an experiment).
private struct WrittenBy: View {
    var status: TrackStatus

    var body: some View {
        switch status.timecodeBy {
        case "astra": StepChip(title: "Timecode", icon: "metronome", state: "done", extra: "Astra",
                               hint: "This timecode show was written by GPT-6.3 Astra")
        case "listening": StepChip(title: "Timecode", icon: "ear", state: "running", extra: "Astra listening",
                                   hint: "Amadeus' own timecode show plays while GPT-6.3 Astra listens to the song; its show takes over when it is ready")
        case "amadeus": StepChip(title: "Timecode", icon: "metronome", state: "done", extra: "Amadeus",
                                 hint: "This timecode show was written by Amadeus itself")
        default: EmptyView()
        }
    }
}

/// The instruments, grey: the optional pack that separates them isn't installed (the engine's only "n/a" for them).
/// Says so, and a click installs it.
private struct InstrumentsChip: View {
    @Environment(AppModel.self) private var model
    @State private var asks = false

    private var installing: Bool { model.packInstalling == "instruments" }
    private var failed: Bool { model.packFailed == "instruments" }

    var body: some View {
        if installing {
            chip("running", "Installing Instrument analysis…")
        } else if let pack = model.missingInstrumentPack {
            Button { asks = true } label: {
                chip("n/a", failed ? "Instruments: the install failed. Click to try again."
                     : "Instruments: Instrument analysis isn't installed. Click to install it.")
            }
            .buttonStyle(.plain)
            .disabled(model.packInstalling != nil)
            .confirmationDialog("Instrument analysis isn't installed", isPresented: $asks) {
                Button("Install (\(pack.size))") { Task { await model.installPack(pack.name) } }
                Button("Cancel", role: .cancel) {}
            } message: {
                Text(message(pack))
            }
        } else {
            chip("n/a", model.packs == nil ? "Instruments: Instrument analysis isn't installed"
                 : "Instrument analysis is installed: it takes effect at the next show")
        }
    }

    private func chip(_ state: String, _ hint: String) -> StepChip {
        StepChip(title: "Instruments", icon: "slider.vertical.3", state: state, hint: hint)
    }

    private func message(_ pack: PackInfo) -> String {
        [failed ? "Not installed: \(model.packInstall.failure)" : "",
         "Without it the lights still follow the music, but they can't play the drums, bass, vocals and other instruments one by one.",
         pack.about, "It is a large download: best before or after a show. It takes effect at the next show.", pack.note]
            .filter { !$0.isEmpty }.joined(separator: "\n\n")
    }
}

extension DeckRow {
    /// The preparation steps' states, as the chips show them.
    static func states(_ s: TrackStatus) -> [String?] {
        let last = s.timecode == "running" || (s.timecode != nil && s.lights == "timecode") ? s.timecode : s.ai
        return (s.stream != nil ? [s.copy == "waiting" ? "running" : s.copy] : []) + [s.analysis, s.stems, last]
            + (s.writing == true ? ["running"] : [])
    }

    /// Why no copy of a streamed track is coming at all, nil when one is (or may be).
    static func noCopy(_ stream: String, _ copy: String?) -> String? {
        switch copy {
        case "off": "\(stream.capitalized) copy: switched off. A streamed track plays its own show from a copy: Settings › Integrations › Streamed tracks."
        case "missing": "\(stream.capitalized) copy: Streamed tracks isn't installed. Settings › General › Optional packs."
        default: nil
        }
    }

    /// `settled`: no model's plan is coming (no key), so the rules' one is the show, not a quick one before it.
    static func lights(_ l: String, settled: Bool = false) -> String {
        l == "rules" && settled ? "rules" : l == "openai" ? "AI plan" : l == "astra" ? "Astra's plan" : l == "rules" ? "quick plan" : l == "tempo" ? "tempo groove" : l == "timecode" ? "timecode show" : l == "cinematic" ? "cinematic show" : l
    }
}

/// A preparation step as an icon, its colour the state (green done, orange working, red failed), the time or
/// count beside it while it works; hover says which step and how it stands.
struct StepChip: View {
    var title: String
    var icon: String
    var state: String?
    var extra: String? = nil
    var hint: String? = nil

    var body: some View {
        HStack(spacing: 3) {
            Image(systemName: icon)   // static: a spinning icon redraws the window every frame
            if let extra { Text(extra).monospacedDigit().lineLimit(1).fixedSize() }
        }
        .font(.caption2.weight(.semibold))
        .frame(minWidth: 16)
        .padding(.horizontal, 6).padding(.vertical, 3)
        .background(tint.opacity(0.18), in: .capsule)
        .foregroundStyle(tint)
        .help(hint ?? "\(title): \(word)")
    }

    private var word: String {
        switch state {
        case "done": "done"
        case "running": "working on it"
        case "failed": "failed"
        case "n/a": "not needed"
        default: "waiting"
        }
    }

    private var tint: Color {
        switch state {
        case "done": .green
        case "running": .orange
        case "failed": .red
        default: .secondary
        }
    }
}
