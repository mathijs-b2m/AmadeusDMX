// The Test Bench page: several lights of a set next to each other, set by hand, to play with them and to compare one
// with another (an old discharge head beside a new LED one). Above, the controls for all of them together; below, a
// card per light with its own, and every DMX channel of it.
import AmadeusKit
import SwiftUI

struct BenchPage: View {
    @Environment(AppModel.self) private var model
    private var bench: BenchModel { model.bench }

    /// Why nothing can be sent now (nil: it can).
    private var refusal: String? {
        if model.sets.first(where: { $0.name == model.benchSetName })?.isVirtual ?? true {
            return "This set only feeds the visualiser: give it a DMX output first"
        }
        return model.engineRunning ? "Stop the show to use the bench" : nil
    }

    var body: some View {
        @Bindable var bench = bench
        VStack(spacing: 0) {
            bar.padding(.horizontal, 16).padding(.vertical, 10)
            Divider()
            if let e = bench.error ?? refusal {
                Label(e, systemImage: "exclamationmark.triangle.fill").font(.callout).foregroundStyle(.orange)
                    .frame(maxWidth: .infinity, alignment: .leading).padding(.horizontal, 16).padding(.vertical, 8)
            }
            if bench.lights.isEmpty {
                ContentUnavailableView {
                    Label("No Lights on the Bench", systemImage: "slider.horizontal.3")
                } description: {
                    Text("Add the lights you want to play with or compare. A light that isn’t in the list has to be in this set first, with its start address.")
                } actions: {
                    addMenu
                    Button("Open the Set") { model.editingSet = model.benchSetName; model.section = .set }
                }
            } else {
                if bench.lights.contains(where: { $0.can.smoke == nil }) {
                    BenchTogether(bench: bench).padding(.horizontal, 16).padding(.vertical, 12)
                    Divider()
                }
                ScrollView(.horizontal) {
                    HStack(alignment: .top, spacing: 12) {
                        ForEach(bench.lights) { BenchCard(bench: bench, light: $0) }
                    }
                    .padding(16)
                }
            }
        }
        .task(id: model.benchSetName) { await bench.load(model) }
        .onChange(of: model.engineRunning) { _, runs in if runs { bench.stop() } }
        .onDisappear { bench.stop() }
    }

    private var bar: some View {
        @Bindable var bench = bench
        return HStack(spacing: 12) {
            Picker("Set", selection: Binding(get: { model.benchSetName }, set: { model.benchSet = $0 })) {
                ForEach(model.sets) { Text($0.name).tag($0.name) }
            }
            .fixedSize()
            addMenu
            if bench.loading { ProgressView().controlSize(.small) }
            Spacer()
            Button("Reset") { bench.reset() }
                .disabled(bench.lights.isEmpty)
                .help("Every light centred, white and open again, nothing set by hand")
            Toggle("Blackout", isOn: $bench.blackout).toggleStyle(.button).tint(.red)
                .disabled(bench.lights.isEmpty)
            Button { bench.live ? bench.stop() : bench.start() } label: {
                Label(bench.live ? "Lights On" : "Send to the Lights", systemImage: bench.live ? "lightbulb.fill" : "lightbulb")
            }
            .buttonStyle(.borderedProminent)
            .tint(bench.live ? .orange : .accentColor)
            .disabled(!bench.live && (refusal != nil || bench.lights.isEmpty))
            .help(bench.live ? "Switch the bench off: the lights go dark" : "Send these values to the real lights. Heads turn to their place")
        }
    }

    /// The set's fixtures, by model.
    private var addMenu: some View {
        Menu {
            let models = Dictionary(grouping: bench.fixtures, by: \.name)
            ForEach(models.keys.sorted(), id: \.self) { name in
                SwiftUI.Section(name) {
                    ForEach(models[name]!) { f in
                        Button("\(f.fixture) · \(f.refusal.isEmpty ? f.patchText : f.refusal)") { bench.add(f) }
                            .disabled(!f.refusal.isEmpty || bench.lights.contains { $0.id == f.id })
                    }
                }
            }
        } label: { Label("Add Light", systemImage: "plus") }
        .fixedSize()
        .disabled(bench.fixtures.isEmpty || bench.lights.count >= BenchModel.most)
    }
}

/// The controls for every light on the bench.
private struct BenchTogether: View {
    let bench: BenchModel

    var body: some View {
        let cans = bench.lights.map(\.can).filter { $0.smoke == nil }
        let lamps = cans.filter(\.lamp).map(\.fixture)
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                Text("All Together").font(.headline)
                Text("Moving one of these sets it on every light below").font(.callout).foregroundStyle(.secondary)
                Spacer()
                if !lamps.isEmpty {
                    Button("Lamps On", systemImage: "power") { bench.strike(lamps) }
                        .disabled(!bench.live)
                        .help(bench.live ? "Lamp on for \(lamps.joined(separator: ", ")): a discharge lamp takes a minute to come up"
                              : "Send to the lights first")
                }
            }
            BenchControls(look: bench.together, cans: cans, columns: 2) { change in change.apply(to: bench) }
        }
    }
}

/// One light: what it is, its own controls, its channels.
private struct BenchCard: View {
    let bench: BenchModel
    let light: BenchModel.Light

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack(alignment: .firstTextBaseline) {
                VStack(alignment: .leading, spacing: 2) {
                    Text(light.id).font(.headline)
                    Text("\(light.can.name) · \(light.can.patchText)").font(.caption).foregroundStyle(.secondary).lineLimit(1)
                }
                Spacer()
                if light.can.smoke == nil { Toggle("Only", isOn: Binding(get: { bench.only == light.id }, set: { bench.only = $0 ? light.id : nil }))
                    .toggleStyle(.button).controlSize(.small)
                    .help("Only this light, the others dark: go back and forth to compare") }
                Toggle("On", isOn: Binding(get: { light.on }, set: { on in bench.edit(light.id) { $0.on = on } }))
                    .toggleStyle(.switch).controlSize(.small).labelsHidden()
                    .help("This light on or off")
                Button { bench.remove(light.id) } label: { Image(systemName: "xmark") }
                    .buttonStyle(.borderless).help("Take it off the bench")
            }
            if light.can.smoke == nil && (light.follows != nil || !bench.leads(for: light.id).isEmpty) { plays }
            if let f = light.follows { following(f) } else { controls }
        }
        .padding(14)
        .frame(width: light.follows == nil ? 390 : 250)
        .frame(maxHeight: .infinity, alignment: .top)
        .background(.quaternary.opacity(0.4), in: .rect(cornerRadius: 12))
        .opacity(light.on ? 1 : 0.6)
    }

    /// On its own, or what another light on the bench does.
    private var plays: some View {
        Picker("Plays", selection: Binding(get: { light.follows }, set: { bench.follow(light.id, $0) })) {
            Text("On its own").tag(BenchFollow?.none)
            ForEach(bench.leads(for: light.id)) { l in
                Text("Clone of \(l.id)").tag(Optional(BenchFollow(lead: l.id, mirror: false)))
                Text("Mirror of \(l.id)").tag(Optional(BenchFollow(lead: l.id, mirror: true)))
            }
        }
        .fixedSize()
        .help("Clone: it does exactly what the other light does, as if both had the same address. Mirror: the same, turning the other way")
    }

    @ViewBuilder private func following(_ f: BenchFollow) -> some View {
        let lead = bench.lights.first { $0.id == f.lead }
        let same = lead.map { $0.can.name == light.can.name && $0.can.mode == light.can.mode } ?? true
        Text((same ? "It gets the DMX values of \(f.lead), also the channels you set by hand."
              : "Another model than \(f.lead): it gets the same dimmer, colour, beam and position, not the channels you set by hand.")
             + (f.mirror ? " Its pan turns the other way." : ""))
            .font(.callout).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
    }

    @ViewBuilder private var controls: some View {
        if let s = light.can.smoke {
            smoke(s)
        } else {
            BenchControls(look: light.look, cans: [light.can], columns: 1) { change in
                bench.edit(light.id) { change.apply(to: &$0.look) }
            }
        }
        Divider()
        HStack {
            Text("DMX Channels").font(.subheadline.weight(.semibold))
            Spacer()
            if light.can.lamp {
                Button("Lamp On") { bench.strike([light.id]) }.controlSize(.small).disabled(!bench.live)
            }
            Button("Release All") { bench.edit(light.id) { $0.hand = [:] } }
                .controlSize(.small).disabled(light.hand.isEmpty)
                .help("The controls above play every channel again")
        }
        ScrollView {
            LazyVStack(alignment: .leading, spacing: 10) {
                ForEach(light.can.channels) { channel($0) }
            }
            .padding(.trailing, 10)
        }
    }

    @ViewBuilder private func smoke(_ s: BenchFixture.Smoke) -> some View {
        HStack(spacing: 8) {
            Text(s.type == "haze" ? "Haze" : "Smoke").font(.callout).frame(width: 52, alignment: .leading)
            Fader(value: Binding(get: { light.look.smoke * 100 }, set: { v in bench.edit(light.id) { $0.look.smoke = v / 100 } }), range: 0...100)
        }
        HStack {
            Button("Puff", systemImage: "smoke") { bench.puff(light.id) }
                .disabled(!bench.live).help("Full for 4 seconds, then nothing")
            Button("Stop") { bench.edit(light.id) { $0.look.smoke = 0 } }.disabled(light.look.smoke == 0)
        }
        Text("Blackout and Only leave it on; it stops with the bench. It has to be warm first."
             + (s.min > 0 ? " This one needs at least \(Int((s.min * 100).rounded()))% to make any." : ""))
            .font(.caption).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
    }

    private func channel(_ c: BenchFixture.Channel) -> some View {
        let ch = c.n - 1, value = light.value(ch), hand = light.hand[ch] != nil
        return VStack(alignment: .leading, spacing: 3) {
            HStack(spacing: 6) {
                Text("\(c.n)").font(.callout.weight(.semibold).monospacedDigit())
                Text(c.name).font(.callout).lineLimit(1)
                if c.laser {
                    Image(systemName: "exclamationmark.triangle.fill").foregroundStyle(.orange)
                        .help("A laser: check where this fixture points before you raise it, never into eyes")
                }
                Spacer(minLength: 4)
                if !c.ranges.isEmpty {
                    Menu {
                        ForEach(c.ranges, id: \.self) { r in
                            Button("\(r.lo)–\(r.hi)  \(r.what.isEmpty ? "–" : r.what)") { bench.setChannel(light.id, ch, r.mid) }
                        }
                    } label: { Text(c.what(value).flatMap { $0.isEmpty ? nil : $0 } ?? "Values").lineLimit(1) }
                    .menuStyle(.borderlessButton).font(.caption).frame(maxWidth: 170, alignment: .trailing)
                    .help("What its values do: pick one to set it")
                }
                if hand {
                    Button { bench.edit(light.id) { $0.hand[ch] = nil } } label: { Image(systemName: "arrow.uturn.backward") }
                        .buttonStyle(.borderless).help("Set by hand: let the controls above play it again")
                }
            }
            Fader(value: Binding(get: { Double(value) }, set: { bench.setChannel(light.id, ch, Int($0)) }),
                  tint: hand ? .orange : .accentColor)
        }
    }
}

/// A control that was moved, on one light or on all.
private enum BenchChange {
    case dimmer(Double), rgb([Double]), zoom(Double), iris(Double), beam(String), gobo(Int), pan(Double), tilt(Double)

    func apply(to l: inout BenchLook) {
        switch self {
        case .dimmer(let v): l.dimmer = v
        case .rgb(let v): l.rgb = v
        case .zoom(let v): l.zoom = v
        case .iris(let v): l.iris = v
        case .beam(let v): l.beam = v
        case .gobo(let v): l.gobo = v
        case .pan(let v): l.pan = v
        case .tilt(let v): l.tilt = v
        }
    }

    @MainActor func apply(to bench: BenchModel) {
        switch self {
        case .dimmer(let v): bench.all(\.dimmer, v)
        case .rgb(let v): bench.all(\.rgb, v)
        case .zoom(let v): bench.all(\.zoom, v)
        case .iris(let v): bench.all(\.iris, v)
        case .beam(let v): bench.all(\.beam, v)
        case .gobo(let v): bench.all(\.gobo, v)
        case .pan(let v): bench.all(\.pan, v)
        case .tilt(let v): bench.all(\.tilt, v)
        }
    }
}

/// Dimmer, colour, zoom, beam and position, as far as one of the lights has them.
private struct BenchControls: View {
    let look: BenchLook
    let cans: [BenchFixture]
    let columns: Int
    let change: (BenchChange) -> Void

    private static let colours: [(String, [Double])] = [
        ("White", [1, 1, 1]), ("Red", [1, 0, 0]), ("Amber", [1, 0.5, 0]), ("Yellow", [1, 1, 0]), ("Green", [0, 1, 0]),
        ("Cyan", [0, 1, 1]), ("Blue", [0, 0, 1]), ("Purple", [0.5, 0, 1]), ("Magenta", [1, 0, 1]), ("Pink", [1, 0.35, 0.6]),
    ]

    var body: some View {
        let beams = cans.reduce(into: [String]()) { all, c in all += c.beams.filter { !all.contains($0) } }
        let gobos = cans.map(\.gobos).max() ?? 0
        let moves = cans.filter(\.moves)
        LazyVGrid(columns: Array(repeating: GridItem(.flexible(), spacing: 24, alignment: .leading), count: columns),
                  alignment: .leading, spacing: 8) {
            percent("Dimmer", look.dimmer) { change(.dimmer($0)) }
            if cans.contains(where: \.colour) { row("Colour") { swatches } }
            if !moves.isEmpty {
                let pan = (moves.map(\.panDeg).max() ?? 540) / 2, tilt = (moves.map(\.tiltDeg).max() ?? 270) / 2
                row("Pan °") {
                    Fader(value: Binding(get: { look.pan }, set: { change(.pan($0)) }), range: -pan...pan, centred: true)
                }
                row("Tilt °") {
                    Fader(value: Binding(get: { look.tilt }, set: { change(.tilt($0)) }), range: -tilt...tilt, centred: true)
                }
            }
            if cans.contains(where: \.zoom) { percent("Zoom", look.zoom) { change(.zoom($0)) } }
            if cans.contains(where: \.iris) { percent("Iris", look.iris) { change(.iris($0)) } }
            if !beams.isEmpty {
                row("Beam") {
                    Picker("", selection: Binding(get: { look.beam }, set: { change(.beam($0)) })) {
                        Text("Open").tag("open")
                        ForEach(beams, id: \.self) { Text(Self.name($0)).tag($0) }
                        if look.beam != "open" && !beams.contains(look.beam) { Text(Self.name(look.beam)).tag(look.beam) }
                    }
                    .labelsHidden().fixedSize()
                    if look.beam.hasPrefix("gobo") && gobos > 1 {
                        Stepper("Gobo \(look.gobo % gobos + 1)", value: Binding(get: { look.gobo % gobos }, set: { change(.gobo(($0 + gobos) % gobos)) }),
                                in: -1...gobos)
                            .fixedSize()
                    }
                }
            }
        }
    }

    private static func name(_ beam: String) -> String {
        ["gobo": "Gobo", "gobo2": "Gobo, second wheel", "gobo_rotate": "Gobo turning", "gobo_shake": "Gobo shaking",
         "gobo_spin": "Gobo wheel turning", "prism": "Prism", "prism_spin": "Prism turning", "frost": "Frost"][beam]
            ?? beam.replacingOccurrences(of: "_", with: " ").capitalized
    }

    private func row(_ title: String, @ViewBuilder _ control: () -> some View) -> some View {
        HStack(spacing: 8) {
            Text(title).font(.callout).frame(width: 52, alignment: .leading)
            control()
            Spacer(minLength: 0)
        }
        .frame(minHeight: 26)
    }

    private func percent(_ title: String, _ value: Double, _ set: @escaping (Double) -> Void) -> some View {
        row(title) { Fader(value: Binding(get: { value * 100 }, set: { set($0 / 100) }), range: 0...100).help("In percent") }
    }

    private var swatches: some View {
        HStack(spacing: 5) {
            ForEach(Self.colours, id: \.0) { name, rgb in
                Button { change(.rgb(rgb)) } label: {
                    Circle().fill(Color(red: rgb[0], green: rgb[1], blue: rgb[2])).frame(width: 20, height: 20)
                        .overlay(Circle().strokeBorder(look.rgb == rgb ? Color.primary : .clear, lineWidth: 2).padding(-3))
                }
                .buttonStyle(.plain).help(name).accessibilityLabel(name)
            }
            ColorPicker("", selection: Binding(
                get: { Color(red: look.rgb[0], green: look.rgb[1], blue: look.rgb[2]) },
                set: { c in
                    guard let n = NSColor(c).usingColorSpace(.sRGB) else { return }
                    change(.rgb([n.redComponent, n.greenComponent, n.blueComponent].map { min(max(Double($0), 0), 1) }))
                }), supportsOpacity: false)
                .labelsHidden().help("Any colour")
        }
    }
}
