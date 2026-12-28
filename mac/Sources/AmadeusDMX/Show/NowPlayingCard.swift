// The track, the section and what comes next; the laser guard's actions.
import AmadeusKit
import SwiftUI

struct NowPlayingCard: View {
    @Environment(AppModel.self) private var model
    /// Turn Off pressed: on which program, when (it says so until the program has gone, or for a while)
    @State private var turningOff: (program: String, at: Date)?

    /// What the banner says after Turn Off while the program still plays: the new plan waiting for the next phrase,
    /// or being made (nil: not pressed, or long ago: the button again)
    private func offNote(_ program: String) -> String? {
        guard let t = turningOff, t.program == program, Date().timeIntervalSince(t.at) < 60 else { return nil }
        if let r = model.feed.arc?.replan, r.state == "waiting", let s = r.inSeconds { return "Off in \(Int(s.rounded(.up))) s" }
        if model.feed.arc?.replan?.state == "waiting" { return "Off with the next track" }
        return "Turning off…"
    }

    /// The banner's off button: the program switched on by hand, switched off where it was switched on
    private func programOff(_ program: String, playing: Bool) -> (() -> Void)? {
        switch program {
        case "ambience":
            return { model.feed.send(["type": "arc", "prefs": ["ambience": "off"]]) }
        case "sequencing":   // (the show of looks with the operator's Boost: back to the show's own way)
            return { model.feed.send(["type": "arc", "prefs": ["sequencing": "auto"]]) }
        case "timecode", "lightshow":
            if playing { return { model.setPlayProgram(.looks) } }   // a track on its own
            guard let deck = GenreArt.active(model.feed.decks), deck.timecode == true else { return nil }
            return { model.feed.send(deck.timecodeMessage(false)) }   // this song, on its deck
        default:
            return nil
        }
    }

    var body: some View {
        let state = model.showState
        Group {
            if let h = model.feed.hello, state.isActive {
                let i = model.feed.phrase
                let d = h.phrases.indices.contains(i) ? h.phrases[i] : nil
                let next = h.phrases.indices.contains(i + 1) ? h.phrases[i + 1] : nil
                VStack(alignment: .leading, spacing: 8) {
                    let program = h.program.isEmpty && model.feed.arc?.sequencingBoost == true ? "sequencing" : h.program
                    ProgramBanner(program: program, off: programOff(program, playing: state == .playing).map { off in
                        { turningOff = (program, Date()); off() }
                    }, turningOff: offNote(program))
                    .onChange(of: program) { turningOff = nil }   // gone (or another one now): switched on again, the button
                    HStack(spacing: 8) {
                        Image(systemName: state == .playing ? "music.note" : "dot.radiowaves.left.and.right")
                            .foregroundStyle(.secondary)
                        Text(h.title).font(.headline).lineLimit(1)
                        GenreChip(genre: h.genre, source: h.genreSource, style: h.style)
                    }
                    HStack(spacing: 14) {
                        Metric(value: "\(Int(h.bpm.rounded()))", label: "BPM")
                        Metric(value: timeString(model.feed.time), label: "of \(timeString(h.duration))")
                        if let d { Metric(value: d.section.capitalized, label: "now", color: Color(simd: Sections.color(d.section))) }
                        if let next {
                            let left = max(0, next.start - model.feed.time)
                            Metric(value: next.dropScore >= 0.6 || next.section == "drop" ? "⚡ \(Int(left))s" : "\(Int(left))s",
                                   label: "→ \(next.section)")
                        }
                    }
                    if let d { MomentLine(decision: d, phrase: i, phrases: h.phrases.count) }
                    PadsCard()  // a timecode show playing live: the feel dial and the expressive pads
                    if state == .playing {  // a track on its own: the timecode show here (a live show: the night card)
                        Toggle(isOn: Binding(get: { model.playsTimecode },
                                             set: { model.setPlayProgram($0 ? .timecode : .looks) })) {
                            Label("Timecode Show", systemImage: "metronome")
                        }
                        .toggleStyle(.switch).controlSize(.small)
                        .help("Play this track from a show written for it on this set and rig, the way a desk programmer would: the washes fade with the music, the beams play the melody and the rhythm, the big hits land on the whole rig, the same to the frame every time. Written once and saved (a minute or so the first time), and remembered for this song: every other one plays as usual. The track starts again where it is.")
                        if let note = model.timecodeNote {  // writing it (step by step), or where it came from
                            Label(note, systemImage: note.hasPrefix("Writing") ? "hourglass" : "externaldrive.badge.checkmark")
                                .font(.caption).foregroundStyle(.secondary)
                        }
                    }
                    if !model.feed.laserGuard.isEmpty {
                        VStack(alignment: .leading, spacing: 2) {
                            ForEach(model.feed.laserGuard.sorted { $0.key < $1.key }, id: \.key) { id, note in
                                Label("\(id): \(note)", systemImage: note.hasPrefix("blanked") || note.hasPrefix("dark")
                                      ? "exclamationmark.octagon.fill" : "arrow.up.circle")
                                    .font(.caption)
                                    .foregroundStyle(note.hasPrefix("blanked") || note.hasPrefix("dark") ? .red : .orange)
                            }
                        }
                        .help("The laser guard keeps laser beams out of the laser safety zones (rig editor)")
                    }
                }
            } else {
                VStack(alignment: .leading, spacing: 6) {
                    Text(model.currentSet?.name ?? "No set").font(.headline)
                    Text(idleText(state)).font(.callout).foregroundStyle(.secondary)
                }
            }
        }
        .padding(14)
        .frame(maxWidth: 420, alignment: .leading)
        .glassEffect(.regular, in: .rect(cornerRadius: 18))
    }

    private func idleText(_ s: ShowState) -> String {
        switch s {
        case .stopped: "Rig preview. Press Start (⌘R) for a live show, or play a track (⌘O)."
        case .starting: model.timecodeNote ?? (model.playsTimecode
            ? "Getting the timecode show ready: written for this set and rig the first time (a minute or so), then saved"
            : "The engine is starting…")
        case .waitingForDJ: "\(model.showTitle). \(model.djWaiting)"
        case .failed(let why): why
        default: ""
        }
    }
}

struct Metric: View {
    var value: String
    var label: String
    var color: Color? = nil

    var body: some View {
        VStack(alignment: .leading, spacing: 1) {
            Text(value).font(.title3.weight(.semibold).monospacedDigit()).foregroundStyle(color ?? .primary)
            Text(label).font(.caption).foregroundStyle(.secondary)
        }
    }
}

/// The moment the director is lighting (it used to head the inspector): intensity, palette, which phrase, and Why,
/// which opens the director's reasoning for it.
struct MomentLine: View {
    @Environment(AppModel.self) private var model
    var decision: Decision
    var phrase: Int
    var phrases: Int

    var body: some View {
        HStack(spacing: 10) {
            IntensityPips(level: decision.intensity)
            HStack(spacing: 3) {
                ForEach(Array(decision.swatches.enumerated()), id: \.offset) { _, c in
                    RoundedRectangle(cornerRadius: 2).fill(Color(simd: c)).frame(width: 9, height: 9)
                }
            }
            .help("Palette: \(decision.palette.capitalized)")
            Text("phrase \(phrase + 1)/\(phrases)").font(.caption2.monospacedDigit()).foregroundStyle(.secondary)
            Spacer(minLength: 4)
            let showing = model.showInspector && model.sideTab == .director
            Button(showing ? "Why ‹" : "Why ›") {
                if showing { model.sideTab = .night } else { model.sideTab = .director; model.showInspector = true }
            }
            .buttonStyle(.borderless).font(.caption)
            .help(showing ? "Back to the night's controls" : "What the director decided for this phrase, and how sure it was")
        }
    }
}

struct IntensityPips: View {
    var level: Int
    var caption: String? = "intensity"
    var body: some View {
        HStack(spacing: 3) {
            ForEach(0..<4) { k in
                Capsule().fill(k <= level ? Color.orange : Color.secondary.opacity(0.25)).frame(width: 18, height: 4)
            }
            if let caption { Text(caption).font(.caption2).foregroundStyle(.secondary).padding(.leading, 4) }
        }
    }
}
