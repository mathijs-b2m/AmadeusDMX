// The expressive pads and the song's feel dial, for a timecode show playing live (amadeus/show/padlive.py).
//
// Four pads, on any MIDI controller (any note: the first four you press while linking become pads 1–4) or the
// keyboard's F G H J. No pad means anything by itself: tap what you feel along the song, the engine reads it
// against the music and writes the song's show again with it at the next section. The lights don't answer a tap.
import AmadeusKit
import AppKit
import CoreMIDI
import SwiftUI

/// The pads' input: MIDI notes from every source, and F G H J while the app is in front.
@MainActor @Observable
final class PadInput {
    static let keys: [UInt16: Int] = [3: 0, 5: 1, 4: 2, 38: 3]  // F G H J (key codes)
    static let keyNames = ["F", "G", "H", "J"]

    /// Each pad held down now (drawn lit).
    private(set) var down = [false, false, false, false]
    /// Linking: the next distinct MIDI notes become pads 1, 2, 3, 4.
    private(set) var linking: Int?
    var midiSources = 0
    var onPad: ((Int, Bool, Double) -> Void)?

    @ObservationIgnored private var notes: [Int: Int] = PadInput.savedNotes()
    @ObservationIgnored private var monitor: Any?
    @ObservationIgnored private var client = MIDIClientRef()
    @ObservationIgnored private var port = MIDIPortRef()

    func start() {
        if monitor == nil {
            monitor = NSEvent.addLocalMonitorForEvents(matching: [.keyDown, .keyUp]) { [weak self] e in
                guard let self, let pad = Self.keys[e.keyCode], e.modifierFlags.intersection([.command, .control, .option]).isEmpty,
                      !(NSApp.keyWindow?.firstResponder is NSText) else { return e }
                if e.type == .keyDown, !e.isARepeat { self.press(pad, true, 0.8) }
                if e.type == .keyUp { self.press(pad, false, 0) }
                return nil  // (ours: not typed anywhere else)
            }
        }
        if client == 0 {
            MIDIClientCreateWithBlock("Amadeus pads" as CFString, &client) { [weak self] _ in
                Task { @MainActor in self?.connectAll() }  // a controller plugged in or out
            }
            MIDIInputPortCreateWithProtocol(client, "pads" as CFString, ._1_0, &port) { [weak self] list, _ in
                for (status, note, vel) in Self.notes(in: list) {
                    Task { @MainActor in self?.midi(status: status, note: note, vel: vel) }
                }
            }
            connectAll()
        }
    }

    func stop() {
        if let monitor { NSEvent.removeMonitor(monitor) }
        monitor = nil
        for pad in 0..<4 where down[pad] { press(pad, false, 0) }
    }

    func link() { linking = 0; notes = [:] }

    private func connectAll() {
        let n = MIDIGetNumberOfSources()
        for i in 0..<n { MIDIPortConnectSource(port, MIDIGetSource(i), nil) }
        midiSources = n
    }

    private func midi(status: UInt8, note: UInt8, vel: UInt8) {
        let on = status & 0xF0 == 0x90 && vel > 0
        let off = status & 0xF0 == 0x80 || (status & 0xF0 == 0x90 && vel == 0)
        guard on || off else { return }
        let key = Int(note)
        if on, let k = linking {
            if notes[key] == nil { notes[key] = k; linking = k + 1 < 4 ? k + 1 : nil }
            if linking == nil { UserDefaults.standard.set(notes.map { "\($0.key):\($0.value)" }, forKey: "padNotes") }
            return
        }
        let pad = notes[key] ?? (notes.isEmpty ? key % 4 : nil)  // (not linked yet: any note plays, by its place in 4)
        guard let pad else { return }
        press(pad, on, Double(vel) / 127)
    }

    private func press(_ pad: Int, _ isDown: Bool, _ vel: Double) {
        guard down[pad] != isDown else { return }
        down[pad] = isDown
        onPad?(pad, isDown, vel)
    }

    private static func savedNotes() -> [Int: Int] {
        var out: [Int: Int] = [:]
        for s in UserDefaults.standard.stringArray(forKey: "padNotes") ?? [] {
            let p = s.split(separator: ":").compactMap { Int($0) }
            if p.count == 2 { out[p[0]] = p[1] }
        }
        return out
    }

    /// The note-ons and note-offs in a MIDI 1.0 event list: (status, note, velocity).
    nonisolated private static func notes(in list: UnsafePointer<MIDIEventList>) -> [(UInt8, UInt8, UInt8)] {
        var out: [(UInt8, UInt8, UInt8)] = []
        for packet in list.unsafeSequence() {
            let words = MIDIEventPacket.WordCollection(packet)
            for w in words where (w >> 28) == 0x2 {  // a MIDI 1.0 channel voice message
                out.append((UInt8((w >> 16) & 0xFF), UInt8((w >> 8) & 0x7F), UInt8(w & 0x7F)))
            }
        }
        return out
    }
}

struct PadsCard: View {
    @Environment(AppModel.self) private var model
    @State private var input = PadInput()
    @AppStorage("padsTrain") private var train = false
    @State private var dial: Double = 0.5

    var body: some View {
        if let pads = model.feed.pads {
            VStack(alignment: .leading, spacing: 8) {
                feel(pads)
                Divider()
                Toggle(isOn: $train) { Label("Train with the pads", systemImage: "hand.tap") }
                    .toggleStyle(.switch).controlSize(.small)
                    .help("Tap what you feel along the song on four pads: a MIDI controller, or F G H J. No pad means anything by itself: the engine reads your taps against the music (what you follow, how fast, punch or swell, how you move over the pads, where you leave space) and writes the song's show again with them at the next section. The lights don't answer a tap. Every rig plays it with what it has.")
                if train {
                    HStack(spacing: 8) {
                        ForEach(0..<4, id: \.self) { k in
                            RoundedRectangle(cornerRadius: 8)
                                .fill(input.down[k] ? AnyShapeStyle(Color.orange) : AnyShapeStyle(.quaternary))
                                .frame(width: 46, height: 38)
                                .overlay(Text(PadInput.keyNames[k]).font(.caption.weight(.bold))
                                    .foregroundStyle(input.down[k] ? .white : .secondary))
                        }
                        Spacer(minLength: 0)
                    }
                    Text(said(pads)).font(.caption).foregroundStyle(.secondary).lineLimit(2)
                    HStack {
                        Button(input.linking.map { "Press MIDI pad \($0 + 1)…" } ?? "Link MIDI pads") { input.link() }
                            .help("Press four pads or keys on your MIDI controller, one after the other: they become pads 1–4. Until then any note plays.")
                        Spacer()
                        Button("Forget training", role: .destructive) { model.feed.send(["type": "pad", "forget": true]) }
                            .disabled(pads.trained == 0 && pads.fresh == 0)
                            .help("Forget every tap trained on this song: its show is written again from the music alone")
                    }
                    .controlSize(.small)
                }
            }
            .onAppear { hook() }
            .onChange(of: train) { hook() }
            .onDisappear { input.stop() }
            .onChange(of: pads.feel) { if let f = pads.feel { dial = f } }
        }
    }

    @ViewBuilder private func feel(_ pads: PadStatus) -> some View {
        let auto = pads.feel == nil
        VStack(alignment: .leading, spacing: 4) {
            HStack {
                Label("Feel", systemImage: "dial.medium").font(.callout.weight(.semibold))
                Spacer()
                Toggle("Auto", isOn: Binding(get: { auto }, set: { on in
                    model.feed.send(["type": "feel", "value": on ? NSNull() : (pads.heard ?? dial) as Any])
                    if !on { dial = pads.heard ?? dial }
                }))
                .toggleStyle(.checkbox).controlSize(.small)
                .help("Auto: heard from the song. Calm music: how near its loud parts it stays and how many low hits it has. A groove: a club track plays Epic, a song by its tempo. Off: you set it for this song, and it's kept.")
            }
            HStack(spacing: 6) {
                Text("Tranquil").font(.caption2).foregroundStyle(.secondary)
                Slider(value: Binding(get: { auto ? (pads.heard ?? 0.5) : dial }, set: { dial = $0 }), in: 0...1) { editing in
                    if !editing { model.feed.send(["type": "feel", "value": dial]) }
                }
                .disabled(auto)
                Text("Epic").font(.caption2).foregroundStyle(.secondary)
            }
            .help(pads.calm ? "How this song's show plays: slow swells and long takeovers, or quicker, bigger, every group joining and the orchestra's hits lifting the lights. Changing it writes the song's show again."
                  : "How this song's show plays: Tranquil steps the beams every half bar and keeps the drums off the rig, the middle steps on the beat with the drums in the biggest parts, Epic chases the eighths with the kick and snare on every light. Changing it writes the song's show again.")
        }
    }

    private func said(_ p: PadStatus) -> String {
        if p.fresh > 0 { return "\(p.fresh) taps: trained at the next section" }
        if !p.says.isEmpty { return "Heard: \(p.says)" }
        if p.trained > 0 { return "\(p.trained) taps trained on this song" }
        return input.midiSources > 0 ? "Tap along: MIDI pads or F G H J" : "Tap along on F G H J (or plug in a MIDI controller)"
    }

    private func hook() {
        if train {
            input.onPad = { pad, isDown, vel in
                model.feed.send(["type": "pad", "pad": pad, "down": isDown, "vel": vel])
            }
            input.start()
        } else {
            input.stop()
            input.onPad = nil
        }
    }
}
