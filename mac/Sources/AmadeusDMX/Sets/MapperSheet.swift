// The DMX mapper: what each channel of a fixture's mode does, set by hand, for fixtures the show can't play from
// their library file (effect lights, colour macros, numbered or unnamed channels). Each channel is played (a
// dimmer, a colour, pan or tilt, optionally for one cell of a bar) or held at a value. "Try on the Lights" sends
// the values as they are to one fixture of the set, so you can find what a channel does; the library's names and
// ranges are shown where QLC+ or the Open Fixture Library has them. Saved into your copy of the definition
// (amadeus/library/mapper.py): every fixture of that model plays by it. With an OpenAI key in the app, "Import
// Manual" reads the fixture's manual with AI (a PDF, or a picture of its DMX chart: chosen, or pasted from the
// clipboard, also with ⌘V) and fills the channels from its DMX chart for this mode (amadeus/library/manual.py); it
// is shown to check and correct, and saved like any mapping. A party bar (a GigBAR: pars, derbies, a strobe, a laser,
// small moving heads on one address) gets its lights under Lights, and each channel the light it belongs to: saved
// as the fixture's parts, the show plays each light as what it is (amadeus/library/parts.py from_lights).
import AmadeusKit
import SwiftUI
import UniformTypeIdentifiers

struct MapTarget: Identifiable {
    var key: String
    var mode: String
    var fixture: String               // the one tried on the lights first (the selected one, if any)
    var fixtures: [PlacedFixture]     // every one of this model and mode in the set: any can be tried
    var id: String { "\(key)|\(mode)" }
}

struct MapperSheet: View {
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    let target: MapTarget
    let setRefusal: String?          // why nothing of the set can be tried on the lights now (nil: it can)
    let saved: () -> Void

    @State private var on = ""               // the fixture tried on the lights (any of this model and mode)
    private var tried: PlacedFixture? { target.fixtures.first { $0.id == on } }
    /// Why it can't be tried on the lights now (nil: it can).
    private var tryRefusal: String? {
        if let setRefusal { return setRefusal }
        return tried?.address == nil ? "Give \(on) a start address to try values on it" : nil
    }

    @State private var mapping: FixtureMapping?
    @State private var problems: [String] = []
    @State private var error: String?
    @State private var trying = false
    @State private var sending: Task<Void, Never>?
    @State private var saving = false
    // the check, channel by channel on the fixture
    @State private var checking: Int?        // the channel being checked
    @State private var probe = 0
    @State private var sweeping = true
    @State private var checkLoop: Task<Void, Never>?
    @State private var checkedAll = false    // every channel was checked: saved as checked
    @State private var colours: Int?         // the colour wheel (or ring colour) channel whose colours are being named
    @State private var loadedWheel: [FixtureMapping.Slot] = []   // the wheel as loaded: saved again only when changed
    @State private var loadedRing: [FixtureMapping.Slot] = []
    @State private var hasKey = false        // an OpenAI key in the app: manuals can be read
    @State private var reading: Task<Void, Never>?   // a manual is being read with AI
    @State private var readingSince = Date()          // when it started: the clock beside the spinner
    @State private var pasteKey: Any?        // ⌘V while the sheet is open: a picture on the clipboard is read

    var body: some View {
        VStack(spacing: 0) {
            header
            Divider()
            if reading != nil {
                VStack(spacing: 12) {
                    ManualReadingProgress(since: readingSince, compact: false)
                    Button("Cancel") { reading?.cancel(); reading = nil }
                }
                .frame(maxWidth: .infinity, maxHeight: .infinity)
            } else if let m = mapping {
                if !m.refusal.isEmpty {
                    ContentUnavailableView("Not Mapped Here", systemImage: "exclamationmark.triangle", description: Text(m.refusal))
                } else if let i = checking {
                    ChannelCheck(fixture: on, mapping: Binding(get: { mapping! }, set: { mapping = $0 }),
                                 index: Binding(get: { i }, set: { checking = $0 }),
                                 probe: $probe, sweeping: $sweeping) {
                        checkedAll = true
                        stopCheck()
                    }
                } else if let i = colours {
                    ColourWheelEditor(mapping: Binding(get: { mapping! }, set: { mapping = $0 }), index: i,
                                      probe: $probe, sweeping: $sweeping) { closeColours() }
                } else {
                    channels(m)
                }
            } else if let error {
                ContentUnavailableView("Couldn’t Read the Fixture", systemImage: "exclamationmark.triangle", description: Text(error))
            } else {
                ProgressView().frame(maxWidth: .infinity, maxHeight: .infinity)
            }
            Divider()
            footer
        }
        .frame(minWidth: 820, idealWidth: 980, minHeight: 520, idealHeight: 680)
        .task { await load() }
        .onChange(of: on) { old, _ in switchTo(from: old) }
        .onAppear {
            if on.isEmpty { on = target.fixture }
            hasKey = KeySource.current(model.workspace) != .none
            watchPaste()
        }
        .onDisappear {
            stopTrying(); stopCheck(); closeColours(); reading?.cancel()
            if let pasteKey { NSEvent.removeMonitor(pasteKey) }
            pasteKey = nil
        }
    }

    // MARK: parts

    private var header: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack(alignment: .firstTextBaseline) {
                Text("Map DMX Channels").font(.title2.weight(.semibold))
                Text(mapping?.name ?? target.key).foregroundStyle(.secondary)
                Spacer()
                if let m = mapping, m.refusal.isEmpty {
                    Picker("Kind", selection: Binding(get: { m.kind }, set: { mapping?.kind = $0 })) {
                        ForEach(kindChoices(m), id: \.0) { Text($0.1).tag($0.0) }
                    }
                    .fixedSize()
                    .help("What it is, when its channels don't say: pan and tilt make a moving head, cells a bar")
                }
            }
            HStack(spacing: 14) {
                Text("Mode \(target.mode)").font(.callout).foregroundStyle(.secondary)
                fixturePicker
                if let m = mapping {
                    Label(m.plays ? "The show plays it" : "The show plays nothing in this mode yet",
                          systemImage: m.plays ? "checkmark.circle" : "exclamationmark.triangle.fill")
                        .font(.callout).foregroundStyle(m.plays ? Color.secondary : Color.orange)
                }
                Spacer()
            }
            // The buttons get a row of their own: beside the fixture picker they were cut down to "Try on t…".
            HStack(spacing: 10) {
                Spacer()
                if hasKey && checking == nil && colours == nil {
                    Menu {
                        Button("Choose a PDF or Picture…") { chooseManual() }
                        Button("Paste from Clipboard") { pasteManual() }
                    } label: {
                        Label("Import Manual", systemImage: "doc.text.magnifyingglass")
                    }
                    .menuStyle(.button).buttonStyle(.bordered).fixedSize()
                    .disabled(mapping == nil || !(mapping?.refusal.isEmpty ?? false) || reading != nil)
                    .help("Read the fixture's manual with AI and fill in the channels of this mode from its DMX chart: a PDF, or a picture of the chart (copy a screenshot and paste it here with ⌘V). It is sent to OpenAI with your own key. Nothing is saved until you save.")
                }
                if checking == nil && colours == nil {
                    Toggle(isOn: Binding(get: { trying }, set: { $0 ? startTrying() : stopTrying() })) {
                        Label("Try on the Lights", systemImage: trying ? "lightbulb.fill" : "lightbulb")
                    }
                    .toggleStyle(.button)
                    .fixedSize()
                    .tint(trying ? .yellow : nil)
                    .disabled(tryRefusal != nil || mapping == nil || !(mapping?.refusal.isEmpty ?? false))
                    .help(tryRefusal ?? "Send these values as they are to \(on) (the rest of the set dark, a running show paused), to see what each channel does")
                }
                Button(checking == nil ? "Check Channels" : "Stop Checking",
                       systemImage: checking == nil ? "checklist" : "stop.fill") {
                    checking == nil ? startCheck() : stopCheck()
                }
                .buttonStyle(.bordered)
                .fixedSize()
                .tint(needsCheck && checking == nil ? .orange : nil)
                .disabled(tryRefusal != nil || mapping == nil || !(mapping?.refusal.isEmpty ?? false) || colours != nil)
                .help(tryRefusal ?? "Go through the channels one by one on \(on): each sweeps while you say what the fixture does")
            }
            if let m = mapping, let lit = m.channels.first(where: { $0.laserNote?.warn == true }) {
                // a laser that lights: said at the top as well, it is the one setting here that can hurt someone
                Label("Needs your attention: channel \(lit.n) lights a laser. Check where this fixture points before a show.",
                      systemImage: "exclamationmark.triangle.fill")
                    .font(.callout.weight(.semibold)).foregroundStyle(.orange)
            }
            if let manual = mapping?.manual, checking == nil, !checkedAll {
                Label("Filled in from \(manual.file), the manual's mode “\(manual.mode)”. Check it, then save.",
                      systemImage: "doc.text.magnifyingglass")
                    .font(.callout).foregroundStyle(.orange)
            } else if needsCheck && !checkedAll && checking == nil {
                Label("Made from a common layout: check it channel by channel on \(on), manuals of these are often wrong. What you find holds for every one of this model.",
                      systemImage: "exclamationmark.triangle.fill")
                    .font(.callout).foregroundStyle(.orange)
            } else if checkedAll && checking == nil {
                Label("Every channel checked: save it.", systemImage: "checkmark.circle.fill").font(.callout).foregroundStyle(.green)
            } else {
                Text("Give each channel what the show plays on it, or hold it at a value (programs off, a shutter open, a macro on a colour). Every \(mapping?.name ?? "fixture of this model") in your sets plays by it.")
                    .font(.caption).foregroundStyle(.secondary)
            }
        }
        .padding(16)
    }

    /// Which fixture the values and the check go to. The mapping itself is the model's: every one plays by it.
    @ViewBuilder private var fixturePicker: some View {
        let others = target.fixtures.count - 1
        if target.fixtures.count > 1 {
            Picker(selection: $on) {
                ForEach(target.fixtures) { f in Text("\(f.id) · \(f.patchText)").tag(f.id) }
            } label: {
                Label("On", systemImage: "lightbulb")
            }
            .fixedSize()
            .help("The fixture the values and the check go to. What you map is for the model: the \(others) other\(others == 1 ? "" : "s") of it in this set play by it too.")
        } else {
            Label("On \(on) · \(tried?.patchText ?? "")", systemImage: "lightbulb")
                .font(.callout).foregroundStyle(.secondary)
                .help("The fixture the values and the check go to")
        }
    }

    /// Another fixture picked: the one before goes dark, the new one takes over what was being tried or checked.
    private func switchTo(from old: String) {
        guard !old.isEmpty, old != on else { return }
        let rig = model.editingSetRig, set = model.editingSet
        if trying || checkLoop != nil {
            Task { _ = try? await model.api.testLight(fixture: old, on: false, rig: rig, set: set) }
        }
        if tryRefusal != nil {
            stopTrying(); stopCheck(); closeColours()
        } else if checkLoop != nil {
            startProbing()
        } else if trying {
            send()
        }
    }

    private func channels(_ m: FixtureMapping) -> some View {
        VStack(spacing: 0) {
            lightsBar(m)
            Divider()
            List {
                ForEach(m.channels.indices, id: \.self) { i in
                    ChannelRow(channel: binding(i), roles: m.roles, lights: m.lights.indices.map { m.lightName($0 + 1) },
                               address: tried?.address.map { $0 + i }, universe: tried?.universe ?? 1,
                               colours: tryRefusal == nil ? { openColours(i) } : nil) {
                        valuesChanged()
                    }
                }
            }
            .listStyle(.inset(alternatesRowBackgrounds: true))
        }
    }

    /// The lights of a party bar: each a name and a kind; the channels say which they belong to.
    @ViewBuilder private func lightsBar(_ m: FixtureMapping) -> some View {
        if m.lights.isEmpty {
            HStack {
                Text("One light. A party bar or GigBAR (pars, derbies, a laser, small moving heads on one address) is several: give it its lights.")
                    .font(.callout).foregroundStyle(.secondary)
                Spacer()
                Button("Split into Lights", systemImage: "rectangle.split.3x1") {
                    mapping?.lights = [.init(name: "Light 1", kind: "par"), .init(name: "Light 2", kind: "par")]
                }
                .help("Say which lights the fixture is made of, then which light each channel belongs to: the show plays each as what it is")
            }
            .padding(.horizontal, 16).padding(.vertical, 8)
        } else {
            VStack(alignment: .leading, spacing: 6) {
                HStack {
                    Text("Lights").font(.headline)
                    Text("Give each channel below the light it belongs to; programs and masters belong to the whole fixture.")
                        .font(.caption).foregroundStyle(.secondary)
                    Spacer()
                    Button("Add Light", systemImage: "plus") {
                        mapping?.lights.append(.init(name: "Light \(m.lights.count + 1)", kind: m.lights.last?.kind ?? "par"))
                    }
                    Button("One Light", systemImage: "rectangle") {
                        while let n = mapping?.lights.count, n > 0 { mapping?.removeLight(n) }
                    }
                    .help("It is one light after all: every channel belongs to the whole fixture")
                }
                ScrollView(.horizontal) {
                    HStack(spacing: 10) {
                        ForEach(m.lights.indices, id: \.self) { k in lightChip(m, k) }
                    }
                    .padding(.bottom, 4)
                }
            }
            .padding(.horizontal, 16).padding(.vertical, 8)
        }
    }

    private func light(_ k: Int) -> FixtureMapping.Light? {
        guard let l = mapping?.lights, k < l.count else { return nil }
        return l[k]
    }

    private func lightChip(_ m: FixtureMapping, _ k: Int) -> some View {
        HStack(spacing: 6) {
            Text("\(k + 1)").font(.caption.monospacedDigit()).foregroundStyle(.secondary)
            TextField("Name", text: Binding(get: { light(k)?.name ?? "" },
                                            set: { if k < (mapping?.lights.count ?? 0) { mapping?.lights[k].name = $0 } }))
                .frame(width: 90)
            Picker("", selection: Binding(get: { light(k)?.kind ?? "par" },
                                          set: { if k < (mapping?.lights.count ?? 0) { mapping?.lights[k].kind = $0 } })) {
                ForEach(m.lightKinds.sorted { $0.value < $1.value }, id: \.key) { Text($0.value).tag($0.key) }
            }
            .labelsHidden().fixedSize()
            Button { mapping?.removeLight(k + 1) } label: { Image(systemName: "xmark.circle.fill") }
                .buttonStyle(.borderless).foregroundStyle(.secondary)
                .help("Remove this light: its channels go to the whole fixture")
        }
        .padding(.horizontal, 8).padding(.vertical, 4)
        .background(RoundedRectangle(cornerRadius: 6).fill(Color.secondary.opacity(0.1)))
    }

    private var footer: some View {
        HStack(alignment: .top) {
            VStack(alignment: .leading, spacing: 4) {
                ForEach(problems, id: \.self) { p in
                    Label(p, systemImage: "exclamationmark.triangle.fill").foregroundStyle(.orange).font(.callout)
                }
            }
            Spacer()
            Button("Cancel", role: .cancel) { dismiss() }.keyboardShortcut(.cancelAction)
            Button("Save Mapping") { Task { await save() } }
                .keyboardShortcut(.defaultAction)
                .buttonStyle(.borderedProminent)
                .disabled(mapping == nil || !(mapping?.refusal.isEmpty ?? false) || saving || model.engineRunning)
                .help(model.engineRunning ? "Stop the show to change a fixture" : "Save it into your copy of the fixture")
        }
        .padding(16)
    }

    // MARK: helpers

    private func binding(_ i: Int) -> Binding<FixtureMapping.Channel> {
        Binding(get: { mapping!.channels[i] }, set: { mapping?.channels[i] = $0 })
    }

    private func kindChoices(_ m: FixtureMapping) -> [(String, String)] {
        var out = m.kinds.sorted { $0.value < $1.value }.map { ($0.key, $0.value) }
        if m.kinds[m.kind] == nil { out.insert((m.kind, m.kind.replacingOccurrences(of: "_", with: " ").capitalized), at: 0) }
        return out
    }

    private func load() async {
        guard await model.ensureSetupService() else { error = SetupAPIError.notRunning.localizedDescription; return }
        do {
            mapping = try await model.api.mapping(key: target.key, mode: target.mode)
            loadedWheel = mapping?.wheel ?? []
            loadedRing = mapping?.ring ?? []
        }
        catch { self.error = error.localizedDescription }
    }

    private func save() async {
        guard let m = mapping else { return }
        saving = true
        defer { saving = false }
        do {
            problems = try await model.api.saveMapping(m, checked: checkedAll, wheel: m.wheel != loadedWheel, ring: m.ring != loadedRing)
            if problems.isEmpty { stopTrying(); saved(); dismiss() }
        } catch { problems = [error.localizedDescription] }
    }

    // MARK: the manual

    /// A PDF of the fixture's manual, read with AI: the channels of this mode, the colour wheel's colours and the
    /// held values are filled in from its DMX chart. Shown to check and correct; saving is the user's.
    private func chooseManual() {
        let p = NSOpenPanel()
        p.canChooseDirectories = false
        p.allowedContentTypes = [.pdf, .image]
        p.message = "Choose the fixture's manual (a PDF) or a picture of its DMX chart. It is sent to OpenAI with your own key."
        p.prompt = "Read"
        guard p.runModal() == .OK, let url = p.url else { return }
        guard let file = ManualFile(url: url) else { problems = ["Couldn’t read \(url.lastPathComponent)"]; return }
        read(file)
    }

    /// The picture (a screenshot of the chart), PDF or file on the clipboard.
    private func pasteManual() {
        guard let file = ManualFile.pasted() else {
            problems = ["There is no picture or PDF on the clipboard. Copy a screenshot of the DMX chart first."]
            return
        }
        read(file)
    }

    /// ⌘V anywhere in the sheet reads what is on the clipboard, unless text is being typed (then it pastes there).
    private func watchPaste() {
        guard pasteKey == nil else { return }
        pasteKey = NSEvent.addLocalMonitorForEvents(matching: .keyDown) { event in
            guard event.modifierFlags.intersection(.deviceIndependentFlagsMask) == .command,
                  event.charactersIgnoringModifiers == "v",
                  hasKey, reading == nil, checking == nil, colours == nil, mapping?.refusal.isEmpty == true,
                  !(NSApp.keyWindow?.firstResponder is NSText), ManualFile.pasted() != nil else { return event }
            pasteManual()
            return nil
        }
    }

    private func read(_ file: ManualFile) {
        stopTrying()
        problems = []
        readingSince = Date()
        reading = Task {
            defer { reading = nil }
            do {
                guard await model.ensureSetupService() else { throw SetupAPIError.notRunning }
                let read = try await model.api.readManual(key: target.key, mode: target.mode, name: file.name, data: file.data)
                guard !Task.isCancelled else { return }
                mapping = read
                checkedAll = false
            } catch {
                if !Task.isCancelled { problems = [error.localizedDescription] }
            }
        }
    }

    // MARK: the check

    private var needsCheck: Bool { (mapping?.made ?? false) && !(mapping?.checked ?? true) }

    private func startCheck() {
        stopTrying()
        checking = 0
        probe = 0
        sweeping = true
        startProbing()
    }

    /// The colour wheel's (or the ring's) colours, shown one by one on the fixture (the light on, the head in the middle).
    private func openColours(_ i: Int) {
        stopTrying()
        let ring = mapping?.channels[i].role == "ring_color"
        if ring, mapping?.ring.isEmpty ?? false { mapping?.ring = FixtureMapping.usualRing }
        if !ring, mapping?.wheel.isEmpty ?? false { mapping?.wheel = FixtureMapping.usualWheel }
        colours = i
        probe = (ring ? mapping?.ring.first?.mid : mapping?.wheel.first?.mid) ?? 0
        sweeping = false
        startProbing()
    }

    private func closeColours() {
        guard colours != nil else { return }
        colours = nil
        stopCheck()
    }

    /// Sends the probed channel's value (sweeping, or as set) with the others holding the light on, ~10 times a second.
    private func startProbing() {
        checkLoop?.cancel()
        let id = on, rig = model.editingSetRig, set = model.editingSet
        checkLoop = Task {
            var up = true
            while !Task.isCancelled, let i = checking ?? colours, let m = mapping {
                if sweeping {  // 0 → 255 → 0 in about 8 s
                    probe = up ? min(probe + 6, 255) : max(probe - 6, 0)
                    if probe == 255 || probe == 0 { up.toggle() }
                }
                do {
                    _ = try await model.api.testLight(fixture: id, on: true, raw: m.checkValues(probe: i, value: probe),
                                                      light: m.lightChannels, rig: rig, set: set)
                } catch {
                    problems = [error.localizedDescription]
                    checking = nil
                    colours = nil
                    break
                }
                try? await Task.sleep(for: .milliseconds(90))
            }
        }
    }

    private func stopCheck() {
        guard checking != nil || checkLoop != nil else { return }
        checking = nil
        checkLoop?.cancel()
        checkLoop = nil
        let id = on, rig = model.editingSetRig, set = model.editingSet
        Task { _ = try? await model.api.testLight(fixture: id, on: false, rig: rig, set: set) }
    }

    // MARK: trying on the lights

    private var raw: [Int] { mapping?.channels.map(\.value) ?? [] }
    /// The channels given a light role: the engine keeps them under the brightness limiter.
    private var light: [Int] { mapping?.lightChannels ?? [] }

    private func startTrying() {
        trying = true
        send()
    }

    private func stopTrying() {
        guard trying else { return }
        trying = false
        sending?.cancel()
        let id = on, rig = model.editingSetRig, set = model.editingSet
        Task { _ = try? await model.api.testLight(fixture: id, on: false, rig: rig, set: set) }
    }

    private func valuesChanged() { if trying { send() } }

    /// The values to the fixture, at most ~20 times a second while a slider moves.
    private func send() {
        sending?.cancel()
        let values = raw, lit = light, id = on, rig = model.editingSetRig, set = model.editingSet
        sending = Task {
            try? await Task.sleep(for: .milliseconds(50))
            guard !Task.isCancelled, trying else { return }
            do { _ = try await model.api.testLight(fixture: id, on: true, raw: values, light: lit, rig: rig, set: set) }
            catch { trying = false; problems = [error.localizedDescription] }
        }
    }
}

/// A manual to read: a PDF, or a picture of its DMX chart in a form OpenAI takes (PNG, JPEG, GIF, WebP; any other
/// picture is made a PNG).
struct ManualFile {
    var name: String
    var data: Data

    init(name: String, data: Data) { self.name = name; self.data = data }

    init?(url: URL) {
        let type = UTType(filenameExtension: url.pathExtension)
        if type?.conforms(to: .pdf) == true || ["png", "jpg", "jpeg", "gif", "webp"].contains(url.pathExtension.lowercased()) {
            guard let d = try? Data(contentsOf: url) else { return nil }
            self.init(name: url.lastPathComponent, data: d)
        } else if type?.conforms(to: .image) == true, let image = NSImage(contentsOf: url), let png = Self.png(image) {
            self.init(name: url.deletingPathExtension().lastPathComponent + ".png", data: png)
        } else {
            return nil
        }
    }

    /// What is on the clipboard: a copied PDF or picture file, else the picture itself (a screenshot).
    static func pasted(_ board: NSPasteboard = .general) -> ManualFile? {
        if let urls = board.readObjects(forClasses: [NSURL.self], options: [.urlReadingFileURLsOnly: true]) as? [URL],
           let file = urls.lazy.compactMap({ ManualFile(url: $0) }).first { return file }
        if let d = board.data(forType: .png) { return ManualFile(name: "Pasted picture.png", data: d) }
        if let image = NSImage(pasteboard: board), let png = png(image) { return ManualFile(name: "Pasted picture.png", data: png) }
        if let d = board.data(forType: .pdf) { return ManualFile(name: "Pasted page.pdf", data: d) }
        return nil
    }

    static func png(_ image: NSImage) -> Data? {
        guard let tiff = image.tiffRepresentation, let rep = NSBitmapImageRep(data: tiff) else { return nil }
        return rep.representation(using: .png, properties: [:])
    }
}

/// One channel: its number and address, the library's name and ranges, what the show does with it, its value.
private struct ChannelRow: View {
    @Binding var channel: FixtureMapping.Channel
    let roles: [FixtureMapping.Role]
    let lights: [String]          // a party bar's lights by name (empty: one light)
    let address: Int?
    let universe: Int
    let colours: (() -> Void)?   // name the colour wheel's or the ring's colours (nil: can't be tried on the lights now)
    let changed: () -> Void

    private var role: FixtureMapping.Role? { roles.first { $0.role == channel.role } }

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            row
            if let note = channel.laserNote {  // a laser: what it does now, in orange when it lights
                Label(note.text, systemImage: note.warn ? "exclamationmark.triangle.fill" : "rays")
                    .font(.caption)
                    .foregroundStyle(note.warn ? Color.orange : Color.secondary)
                    .fixedSize(horizontal: false, vertical: true)
                    .padding(.leading, 56)
            }
        }
    }

    private var row: some View {
        HStack(alignment: .center, spacing: 12) {
            VStack(alignment: .leading, spacing: 1) {
                Text("\(channel.n)").font(.body.monospacedDigit().weight(.semibold))
                Text(address.map { "\(universe).\(String(format: "%03d", $0))" } ?? "–").font(.caption2.monospacedDigit()).foregroundStyle(.secondary)
            }
            .frame(width: 44, alignment: .leading)

            HStack(spacing: 4) {
                Text(channel.name).lineLimit(1).truncationMode(.tail)
                if !channel.ranges.isEmpty {
                    Menu {
                        ForEach(channel.ranges, id: \.self) { r in
                            Button("\(r.lo)–\(r.hi)  \(r.what.isEmpty ? "–" : r.what)") { channel.value = r.mid; changed() }
                        }
                    } label: { Image(systemName: "list.bullet") }
                    .menuStyle(.borderlessButton).menuIndicator(.hidden).fixedSize()
                    .help("What its values do (from the fixture library): pick one to set it")
                }
            }
            .frame(width: 200, alignment: .leading)

            Picker("", selection: Binding(get: { channel.role }, set: { channel.role = $0 })) {
                Text("Hold at value").tag("hold")
                if channel.role == "keep" { Text("Keep (\(channel.attr.replacingOccurrences(of: "_", with: " ")))").tag("keep") }
                Divider()
                ForEach(Array(Set(roles.map(\.group))).sorted(), id: \.self) { g in
                    SwiftUI.Section(g) {
                        ForEach(roles.filter { $0.group == g }, id: \.role) { Text($0.label).tag($0.role) }
                    }
                }
            }
            .labelsHidden()
            .frame(width: 150)

            if !lights.isEmpty {
                Picker("", selection: Binding(get: { channel.light ?? 0 }, set: { channel.light = $0 })) {
                    Text("Whole fixture").tag(0)
                    Divider()
                    ForEach(lights.indices, id: \.self) { k in Text(lights[k]).tag(k + 1) }
                }
                .labelsHidden()
                .frame(width: 130)
                .help("The light on the bar this channel belongs to (Whole fixture: programs, sound mode, a master)")
            }

            if role?.cell == true && lights.isEmpty {
                Stepper(channel.cell == 0 ? "Whole" : "Cell \(channel.cell)", value: $channel.cell, in: 0...64)
                    .frame(width: 110, alignment: .leading)
                    .help("Which cell of a bar it belongs to (Whole: the fixture as one)")
            } else if channel.role == "color_wheel" || channel.role == "ring_color" {
                Button("Colours…") { colours?() }
                    .disabled(colours == nil)
                    .frame(width: 110, alignment: .leading)
                    .help(colours == nil ? "Give the fixture a start address and a DMX output to see its colours"
                                         : channel.role == "ring_color"
                                         ? "Show each colour of the ring on the fixture, name it and set its values (name the one where it is off \"off\")"
                                         : "Show each colour of the wheel on the fixture, name it and set its values")
            } else {
                Color.clear.frame(width: 110, height: 1)
            }

            Slider(value: Binding(get: { Double(channel.value) }, set: { channel.value = Int($0.rounded()); changed() }), in: 0...255)
                .frame(minWidth: 120)
                .help(channel.role == "hold" ? "The value it is held at" : "A value to try on the lights (the show plays this channel)")
            TextField("", value: Binding(get: { channel.value }, set: { channel.value = min(max($0, 0), 255); changed() }),
                      format: .number)
                .frame(width: 44)
                .multilineTextAlignment(.trailing)
                .foregroundStyle(channel.role == "hold" ? .primary : .secondary)
        }
        .padding(.vertical, 2)
    }
}
