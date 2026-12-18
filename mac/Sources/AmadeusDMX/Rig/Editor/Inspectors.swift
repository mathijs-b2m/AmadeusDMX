// The editor's inspector: with nothing selected, the set on this rig (what hangs where, and what still waits,
// in groups to drag onto the stage) and the venue; else the selected truss, fixture(s) or zone.
import AmadeusKit
import SwiftUI

struct EditorInspector: View {
    @Environment(AppModel.self) private var model
    @Bindable var editor: RigEditorModel
    @Binding var showAdd: Bool

    var body: some View {
        Form {
            if editor.selectedFixtures.count > 1 {
                MultiFixtureInspector(editor: editor, ids: editor.selectedFixtures)
            } else {
                switch editor.selection {
                case .truss(let id):
                    if let t = editor.doc.trusses.first(where: { $0.id == id }) { TrussInspector(editor: editor, truss: t) }
                case .fixture(let id):
                    if let f = editor.doc.fixtures.first(where: { $0.id == id }) { FixtureInspector(editor: editor, fixture: f) }
                case .zone(let id):
                    if let z = editor.doc.zones.first(where: { $0.id == id }) { ZoneInspector(editor: editor, zone: z) }
                case nil:
                    overview
                }
            }
        }
        .formStyle(.grouped)
    }

    @ViewBuilder
    private var overview: some View {
        let fixtures = editor.doc.fixtures
        let waiting = editor.doc.waitingCount
        if editor.setName.isEmpty {  // the rig alone
            SwiftUI.Section {
                Label("The rig alone: its structure. Choose a set under “Showing” to arrange its fixtures here.",
                      systemImage: "building.2")
                    .font(.callout).foregroundStyle(.secondary)
                if editor.isDirty { Label("Unsaved changes", systemImage: "circle.fill").foregroundStyle(.orange).font(.callout) }
            }
        } else {
        SwiftUI.Section {
            VStack(alignment: .leading, spacing: 8) {
                HStack {
                    Image(systemName: "light.overhead.right").foregroundStyle(.tint)
                    Text("Set “\(editor.setName)”").font(.headline)
                    Spacer()
                    Button("Fixtures…") { model.editingSet = editor.setName; model.section = .set }.buttonStyle(.link).font(.caption)
                }
                if !fixtures.isEmpty {
                    ProgressView(value: Double(fixtures.count - waiting), total: Double(fixtures.count))
                        .tint(waiting == 0 ? .green : .orange)
                    Text(waiting == 0 ? "All \(fixtures.count) fixtures hang on this rig."
                         : "\(fixtures.count - waiting) of \(fixtures.count) mounted. \(waiting) wait in front of the stage.")
                        .font(.callout).foregroundStyle(.secondary)
                }
                if waiting > 0 {
                    Button {
                        Task { await editor.autoMount(model) }
                    } label: {
                        Label("Auto-Mount the \(waiting) Waiting", systemImage: "wand.and.stars").frame(maxWidth: .infinity)
                    }
                    .buttonStyle(.borderedProminent)
                    .disabled(editor.busy)
                }
                if editor.isDirty { Label("Unsaved changes", systemImage: "circle.fill").foregroundStyle(.orange).font(.callout) }
            }
        } footer: {
            if !fixtures.isEmpty {
                Text("Drag a group or a fixture onto a truss in the stage: a group hangs in a row. Click a group to select it all.")
            }
        }
        MainCharacterSection(editor: editor)
        SwiftUI.Section("Fixtures by Model") {
            if fixtures.isEmpty {
                Text("The set has no fixtures yet.").foregroundStyle(.secondary)
                Button("Add Fixtures to the Set…") { model.editingSet = editor.setName; model.section = .set }
            }
            ForEach(modelGroups(fixtures), id: \.key) { g in
                ModelGroupRow(editor: editor, key: g.key, fixtures: g.fixtures)
            }
        }
        }
        SwiftUI.Section("Venue") {
            ValueSlider(title: "Stage width", value: stageBinding(\.widthM), range: 2...30, step: 0.5)
            Toggle("Outdoor", isOn: Binding(get: { editor.doc.stage.outdoor }, set: { v in editor.updateStage { $0.outdoor = v } }))
                .help("An open-air stage: no ceiling, so the director uses the sky far more (beams up into the night). Indoors the ceiling is kept clear.")
            if !editor.doc.stage.outdoor {
                ValueSlider(title: "Ceiling", value: stageBinding(\.ceilingM), range: 2.5...20, step: 0.1)
            }
            ValueSlider(title: "Room depth", value: stageBinding(\.roomDepthM), range: 3...60, step: 0.1)
                .help("From the stage's front edge to the far wall")
            ValueSlider(title: "Behind the stage", value: Binding(get: { editor.roomBack }, set: { v in
                editor.updateStage("Change Back Wall") { $0.roomBackM = v }
            }), range: 2...40, step: 0.1)
            .help("From the stage's front edge back to the room's back wall. The room's whole length is this plus the room depth. Left alone, the wall stands 1.5 m behind the rig")
            ValueSlider(title: "Room width", value: Binding(get: { editor.doc.stage.roomWidth }, set: { v in
                editor.updateStage("Change Room Width") { $0.roomWidthM = v }
            }), range: editor.doc.width...max(80, editor.doc.width), step: 0.1)
            .help("The hall's width, wall to wall: beams end on its side walls and the haze fills it. The stage stands in its middle")
            ValueSlider(title: "Stage height", value: Binding(get: { editor.doc.stage.deckM }, set: { editor.setStageHeight($0) }),
                        range: 0...3, step: 0.1)
                .help("How high the stage stands above the hall floor: heights count from the hall floor, so the stage's grid is its height plus the height above the stage")
            if editor.doc.stage.deckM > 0 {
                Toggle("Stage on scaffold", isOn: Binding(get: { editor.doc.stage.deckScaffold },
                                                          set: { v in editor.updateStage("Change Stage") { $0.deckScaffold = v } }))
                    .help("Open tube under the stage instead of a solid front")
            }
            Toggle("DJ on the floor", isOn: Binding(get: { editor.doc.stage.djFloor },
                                                    set: { v in editor.updateStage("Change DJ Booth") { $0.djFloor = v } }))
                .help("The DJ stands on the floor at a lower console, no riser (on a raised stage: on the stage). Only how it is drawn")
            ValueSlider(title: "DJ from the stage front", value: Binding(get: { -(editor.doc.stage.djYM ?? -1.3) }, set: { v in
                editor.updateStage("Move DJ Booth") { $0.djYM = -v }
            }), range: 0...8, step: 0.1)
                .help("How far behind the stage's front edge the front of the DJ's booth stands. Left alone, it follows the stage and the rig")
            Toggle("Beams towards a camera", isOn: Binding(get: { editor.doc.stage.cameraXM != nil }, set: { on in
                editor.updateStage("Change Camera") { s in
                    s.cameraXM = on ? s.widthM / 2 : nil; s.cameraYM = on ? s.roomDepthM * 0.7 : nil
                    s.cameraZM = on ? 1.6 : nil; s.cameraShare = nil
                }
            }))
                .help("For filming: most heads play towards the camera, wherever the show aims the rest")
            if editor.doc.stage.cameraXM != nil {
                ValueSlider(title: "Camera across", value: Binding(get: { editor.doc.stage.cameraXM ?? 0 }, set: { v in
                    editor.updateStage("Move Camera") { $0.cameraXM = v }
                }), range: -10...(editor.doc.stage.widthM + 10), step: 0.1)
                ValueSlider(title: "Camera from the stage front", value: Binding(get: { editor.doc.stage.cameraYM ?? 0 }, set: { v in
                    editor.updateStage("Move Camera") { $0.cameraYM = v }
                }), range: 0...max(3, editor.doc.stage.roomDepthM), step: 0.1)
                ValueSlider(title: "Camera height", value: Binding(get: { editor.doc.stage.cameraZM ?? 1.6 }, set: { v in
                    editor.updateStage("Move Camera") { $0.cameraZM = v }
                }), range: 0.2...max(3, editor.doc.stage.ceilingM), step: 0.1)
                ValueSlider(title: "Heads on the camera", value: Binding(get: { (editor.doc.stage.cameraShare ?? 0.7) * 100 }, set: { v in
                    editor.updateStage("Change Camera") { $0.cameraShare = v / 100 }
                }), range: 10...100, step: 5, unit: "%")
            }
            Toggle("LED wall behind the DJ", isOn: Binding(get: { editor.doc.hasScreen }, set: { editor.setScreen($0) }))
            if editor.doc.hasScreen { ScreenPixelsRow(editor: editor) }
            if !editor.doc.stage.outdoor {
                Toggle("Beams stay off the ceiling", isOn: Binding(get: { editor.doc.stage.ceilingGuard },
                                                                   set: { v in editor.updateStage { $0.ceilingGuard = v } }))
                    .help("Moving heads only go up so far that their beam reaches the ceiling at least the room's depth away")
            }
            Toggle("Beams never shine back at the DJ", isOn: Binding(get: { editor.doc.stage.backGuard },
                                                                     set: { v in editor.updateStage { $0.backGuard = v } }))
                .help("Moving heads never swing back past the rig towards the stage (pointing steeply down is fine)")
        }
        SwiftUI.Section("Trusses") {
            if editor.doc.trusses.isEmpty {
                Text("No trusses: fixtures stand on the floor. Add one with Truss; fixtures snap onto it.").foregroundStyle(.secondary)
            }
            ForEach(editor.doc.trusses) { t in
                Button { editor.selection = .truss(t.id) } label: {
                    HStack {
                        Image(systemName: t.vertical ? "building.columns" : t.isRing ? "circle" : t.isCarre ? "square" : t.isScaffold ? "squareshape.split.3x3" : t.isCase ? "shippingbox" : "square.split.bottomrightquarter")
                        Text(t.id)
                        Spacer()
                        Text("\(t.isRing ? ringName(t) : t.isCarre ? carreName(t) : t.isScaffold ? scaffoldName(t) : t.isCase ? caseName(t) : "\(t.lengthM.formatted()) m") · \(fixtures.filter { $0.truss == t.id }.count) fixtures")
                            .foregroundStyle(.secondary).font(.caption)
                    }
                }
                .buttonStyle(.plain)
            }
        }
        SwiftUI.Section("Zones") {
            if editor.doc.zones.isEmpty {
                Text("No zones. Use Zone to keep beams off walls and the set, or lasers out of the audience.")
                    .foregroundStyle(.secondary)
            }
            ForEach(editor.doc.zones) { z in
                Button { editor.selection = .zone(z.id) } label: {
                    HStack {
                        Image(systemName: ZoneInspector.symbol(z)).foregroundStyle(ZoneInspector.color(z))
                        Text(z.name)
                        Spacer()
                        Text(ZoneInspector.kindName(z.kind)).foregroundStyle(.secondary).font(.caption)
                    }
                    .opacity(z.enabled ? 1 : 0.5)
                }
                .buttonStyle(.plain)
            }
        }
    }

    private func modelGroups(_ fixtures: [PlacedFixture]) -> [(key: String, fixtures: [PlacedFixture])] {
        var order: [String] = [], by: [String: [PlacedFixture]] = [:]
        for f in fixtures {
            if by[f.key] == nil { order.append(f.key) }
            by[f.key, default: []].append(f)
        }
        return order.map { ($0, by[$0]!) }
    }

    private func stageBinding(_ kp: WritableKeyPath<Stage, Double>) -> Binding<Double> {
        Binding(get: { editor.doc.stage[keyPath: kp] }, set: { v in editor.updateStage { $0[keyPath: kp] = v } })
    }
}

/// One model of the set: how many, mounted or waiting; drag it (the waiting ones, else all) onto the stage.
private struct ModelGroupRow: View {
    let editor: RigEditorModel
    let key: String
    let fixtures: [PlacedFixture]
    @State private var open = false

    var body: some View {
        let def = editor.definition(key)
        let waiting = fixtures.filter(\.waiting)
        let dragIDs = (waiting.isEmpty ? fixtures : waiting).map(\.id)
        DisclosureGroup(isExpanded: $open) {
            ForEach(fixtures) { f in
                HStack {
                    Image(systemName: "line.3.horizontal").foregroundStyle(.tertiary).font(.caption)
                    Text(f.id).font(.callout.monospaced())
                    Spacer()
                    Text(f.waiting ? "waiting" : f.truss.map { "\($0) · \(f.side ?? "")" } ?? f.mount)
                        .font(.caption).foregroundStyle(f.waiting ? Color.orange : Color.secondary)
                }
                .contentShape(.rect)
                .onTapGesture { editor.select(fixtures: [f.id]) }
                .draggable(RigEditorModel.payload([f.id]))
            }
        } label: {
            HStack(spacing: 8) {
                Image(systemName: FixtureIcon.symbol(def?.iconLook)).foregroundStyle(.tint).frame(width: 20)
                VStack(alignment: .leading, spacing: 1) {
                    Text("\(fixtures.count)× \(def?.name ?? key)").lineLimit(1)
                    Text(waiting.isEmpty ? "all mounted" : "\(waiting.count) waiting")
                        .font(.caption).foregroundStyle(waiting.isEmpty ? Color.secondary : Color.orange)
                }
                Spacer()
                Image(systemName: "hand.draw").foregroundStyle(.tertiary)
                    .help("Drag onto a truss: they hang in a row")
            }
            .contentShape(.rect)
            .onTapGesture { editor.select(fixtures: fixtures.map(\.id)) }
            .draggable(RigEditorModel.payload(dragIDs)) {
                Label("\(dragIDs.count)× \(def?.model ?? key)", systemImage: FixtureIcon.symbol(def?.iconLook))
                    .padding(8).background(.regularMaterial, in: .capsule)
            }
        }
    }
}

/// Several fixtures selected: what they have in common, and what can be done to all of them.
private struct MultiFixtureInspector: View {
    @Environment(AppModel.self) private var model
    let editor: RigEditorModel
    let ids: Set<String>

    var body: some View {
        let fixtures = editor.doc.fixtures.filter { ids.contains($0.id) }
        let models = Set(fixtures.map(\.key))
        let onBoxTruss = fixtures.allSatisfy { f in f.truss.flatMap { t in editor.doc.trusses.first { $0.id == t } }.map { !$0.vertical } ?? false }
        let onTower = fixtures.allSatisfy { f in f.truss.flatMap { t in editor.doc.trusses.first { $0.id == t } }.map(\.vertical) ?? false }
        SwiftUI.Section {
            HStack {
                Image(systemName: "square.stack.3d.up").font(.title2).foregroundStyle(.tint)
                VStack(alignment: .leading) {
                    Text("\(fixtures.count) Fixtures").font(.headline)
                    Text(models.count == 1 ? (editor.definition(models.first!)?.name ?? models.first!) : "\(models.count) models")
                        .font(.caption).foregroundStyle(.secondary)
                }
            }
            Text(fixtures.map(\.id).sorted().joined(separator: ", ")).font(.caption.monospaced()).foregroundStyle(.secondary)
        } footer: {
            Text("Drag one of them in the stage and the others come along: onto a truss they hang in a row.")
        }
        if onBoxTruss {
            let onRing = fixtures.allSatisfy { f in f.truss.flatMap { t in editor.doc.trusses.first { $0.id == t } }?.isLoop ?? false }
            SwiftUI.Section("Position on the Truss") {
                Picker("Side", selection: Binding(get: { Set(fixtures.compactMap(\.side)).count == 1 ? fixtures.first?.side ?? "under" : "" },
                                                  set: { editor.setSide(ids, $0) })) {
                    Text("Under").tag("under"); Text(onRing ? "Outside" : "Front").tag("front"); Text("Top").tag("top")
                    Text(onRing ? "Inside" : "Back").tag("back")
                }
                .pickerStyle(.segmented)
            }
        } else if onTower {
            SwiftUI.Section("Position on the Tower") {
                Picker("Face", selection: Binding(get: { Set(fixtures.compactMap(\.side)).count == 1 ? fixtures.first?.side ?? "front" : "" },
                                                  set: { editor.setSide(ids, $0) })) {
                    Text("Front").tag("front"); Text("Left").tag("left"); Text("Right").tag("right"); Text("Back").tag("back")
                    Text("Top").tag("top")
                }
                .pickerStyle(.segmented)
            }
        }
        let lights = fixtures.filter { !$0.waiting && DjSpotSection.can(editor.definition($0.key)) }
        if !lights.isEmpty {
            DjSpotSection(editor: editor, ids: Set(lights.map(\.id)))
        }
        let heads = fixtures.filter { !$0.waiting && editor.definition($0.key)?.isMoving == true && !editor.doc.djSpot($0.id) }
        if !heads.isEmpty {
            HeadGroupSection(editor: editor, ids: Set(heads.map(\.id)))
        }
        let bars = fixtures.filter { !$0.waiting && editor.definition($0.key)?.kind == "moving_bar" }
        if !bars.isEmpty {
            BarRowSection(editor: editor, ids: Set(bars.map(\.id)))
        }
        SwiftUI.Section {
            Button("Auto-Mount These", systemImage: "wand.and.stars") { Task { await editor.autoMount(model, ids: Array(ids)) } }
            Button("Rotate 90°", systemImage: "rotate.right") { editor.rotateSelection(by: 90) }
            Button("Unmount (Back to Waiting)", systemImage: "arrow.down.to.line") { editor.unmount(ids) }
        }
    }
}

/// The head group of the selected moving heads (amadeus/rig/groups.py): Automatic groups them by where they
/// stand (one row per depth and height, a tower, a ring); a name puts them in a group of their own.
struct HeadGroupSection: View {
    let editor: RigEditorModel
    let ids: Set<String>
    @State private var draft = ""
    @State private var draftFor: Set<String> = []  // the heads the name being typed is for
    @FocusState private var typing: Bool

    /// The group these heads share ("" automatic), nil when they differ.
    private func shared(_ ids: Set<String>) -> String? {
        let names = Set(ids.map { editor.doc.group($0) ?? "" })
        return names.count == 1 ? names.first! : nil
    }

    /// What was typed, into the heads it was typed for: on Return, and also when the field is left or another
    /// fixture is picked (a name typed without Return was lost before). A blank over mixed groups changes nothing.
    private func commit() {
        let typed = draft.trimmingCharacters(in: .whitespaces)
        let now = shared(draftFor)
        guard !draftFor.isEmpty, typed != (now ?? ""), !(now == nil && typed.isEmpty) else { return }
        editor.setGroup(draftFor, typed)
    }

    private func load() {
        draftFor = ids
        draft = shared(ids) ?? ""
    }

    var body: some View {
        let current = shared(ids)
        SwiftUI.Section {
            LabeledContent("Group") {
                HStack(spacing: 4) {
                    TextField("Group", text: $draft, prompt: Text(current == nil ? "Mixed" : "Automatic"))
                        .labelsHidden()
                        .multilineTextAlignment(.trailing)
                        .focused($typing)
                        .onSubmit { commit() }
                    Menu {
                        Button("Automatic") { editor.setGroup(ids, nil) }
                        let groups = editor.doc.groupNames
                        if !groups.isEmpty { Divider() }
                        ForEach(groups, id: \.self) { g in Button(g) { editor.setGroup(ids, g) } }
                    } label: {
                        Image(systemName: "chevron.up.chevron.down")
                    }
                    .menuStyle(.borderlessButton)
                    .menuIndicator(.hidden)
                    .fixedSize()
                    .help("Put them in a group already on this rig, or back to Automatic")
                }
            }
            .onAppear { load() }
            .onDisappear { commit() }
            .onChange(of: typing) { was, now in if was && !now { commit() } }
            .onChange(of: current) { _, v in if !typing { draft = v ?? "" } }
            .onChange(of: ids) { commit(); load() }
            if let current, !current.isEmpty {
                let count = editor.doc.fixtures.filter { !$0.waiting && editor.doc.group($0.id) == current }.count
                LabeledContent("Heads in it", value: "\(count)")
            }
        } header: {
            Text("Head Group")
        } footer: {
            Text("The show plays a group as one line: fans, waves and chases run through it, and the groups answer each "
                 + "other. Automatic groups heads by where they stand: a row at one depth and height, a tower, a ring. "
                 + "Type a name to group heads that don't stand in a line, such as a scattered floor.")
        }
    }
}

/// The selected lights as DJ spots (amadeus/engine/djspot.py): they light the DJ all night and play in no look. Kept
/// on the rig: the same light lights the DJ in one venue and plays in the show in another.
struct DjSpotSection: View {
    let editor: RigEditorModel
    let ids: Set<String>

    /// A light that can light the DJ: a head, a par, a bar, a blinder (not a laser, a strobe or smoke).
    static func can(_ def: FixtureDefinition?) -> Bool {
        guard let def else { return false }
        return [.head, .par, .blinder].contains(def.elementKind)
    }

    var body: some View {
        let on = ids.filter { editor.doc.djSpot($0) }
        SwiftUI.Section {
            Toggle(isOn: Binding(get: { !on.isEmpty && on.count == ids.count },
                                 set: { editor.setDjSpot(ids, $0) })) {
                Text(ids.count == 1 ? "Lights the DJ" : "Light the DJ")
            }
            .help("A DJ spot takes no part in the show: it lights the DJ all night, with just enough light")
            if !on.isEmpty && on.count < ids.count {
                Text("\(on.count) of the \(ids.count) light the DJ.").font(.caption).foregroundStyle(.secondary)
            }
        } header: {
            Text("DJ Spot")
        } footer: {
            Text("A DJ spot lights the DJ all night, through blackouts, strobes and between tracks, in a soft warm white. "
                 + "Amadeus works out how much light it gives from how strong it is, how far it is from the DJ and how "
                 + "bright the stage is around them. A moving head aims at the DJ and zooms to frame them.")
        }
    }
}

/// Where the row of the selected tilting bars points (amadeus/engine/barrow.py). The show plays the bars standing
/// side by side as one row, so the choice goes to the whole row.
struct BarRowSection: View {
    let editor: RigEditorModel
    let ids: Set<String>

    var body: some View {
        let row = editor.doc.barRow(ids)
        let aims = Set(row.map { editor.doc.barAim($0) ?? "" })
        SwiftUI.Section {
            Picker("Points", selection: Binding(get: { aims.count == 1 ? aims.first! : "mixed" },
                                                set: { v in if v != "mixed" { editor.setBarAim(ids, v) } })) {
                if aims.count > 1 { Text("Mixed").tag("mixed") }
                Text("Automatic").tag("")
                Text("Into the room").tag("audience")
                Text("Up over the stage").tag("up")
            }
            .help("Where this row of bars plays. Automatic: into the room when the DJ stands on the floor behind it, else up")
            LabeledContent("Bars in the row", value: "\(row.count)")
        } header: {
            Text("Row of Bars")
        } footer: {
            Text("Tilting bars side by side are one row to the show: tilt figures bar by bar, and the kick as one line "
                 + "of light along all their cells. Into the room: low over the floor towards the audience, where haze "
                 + "shows every beam. Up over the stage: atmosphere above and towards the performers.")
        }
    }
}

private func metres(_ v: Double) -> String { String(format: "%.2f m", v) }

/// "Takes 60 kg, goes 1.2 to 2.65 m high": a light stand's limits as the maker gives them.
func standLimits(_ t: Truss) -> String {
    var parts: [String] = []
    if let kg = t.maxKg { parts.append("takes \(kg.formatted()) kg") }
    if let top = t.maxHeightM {
        parts.append(t.minHeightM.map { "goes \($0.formatted()) to \(top.formatted()) m high" } ?? "goes up to \(top.formatted()) m")
    }
    let s = parts.joined(separator: ", ")
    return s.prefix(1).uppercased() + s.dropFirst() + "."
}

/// "16 × 9 m".
func scaffoldName(_ t: Truss) -> String { "\(t.lengthM.formatted()) × \(t.zM.formatted()) m" }

/// "3 × 3 m".
func carreName(_ t: Truss) -> String { "\(t.carreWidth.formatted()) × \(t.carreDepth.formatted()) m" }

/// "1 × 0.6 m, lid at 0.7 m".
func caseName(_ t: Truss) -> String {
    "\(t.lengthM.formatted()) × \(t.caseDepth.formatted()) m, lid at \(t.zM.formatted(.number.precision(.fractionLength(0...2)))) m"
}

/// "Ø 4 m circle" / "Ø 6 m half circle".
func ringName(_ t: Truss) -> String {
    let d = (t.diameterM ?? 4).formatted()
    return t.isFullRing ? "Ø \(d) m circle" : t.arc == 180 ? "Ø \(d) m half circle" : "Ø \(d) m, \(Int(t.arc))° arc"
}

struct TrussInspector: View {
    let editor: RigEditorModel
    let truss: Truss

    var body: some View {
        let id = truss.id
        SwiftUI.Section {
            HStack {
                Image(systemName: truss.vertical ? "building.columns" : truss.isRing ? "circle" : truss.isCarre ? "square" : truss.isScaffold ? "squareshape.split.3x3"
                      : truss.isStand ? "lamp.floor" : truss.isCase ? "shippingbox" : "square.split.bottomrightquarter")
                    .font(.title2).foregroundStyle(.tint)
                VStack(alignment: .leading) {
                    Text(truss.id).font(.headline)
                    Text(truss.vertical ? "Tower, box truss 30 cm" : truss.isRing ? "Round truss, \(ringName(truss))"
                         : truss.isCarre ? "Carré \(carreName(truss)), on four legs"
                         : truss.isScaffold ? "Scaffold \(scaffoldName(truss)), \(truss.scaffoldBays) bays, \(truss.scaffoldLifts) lifts"
                         : truss.isCase ? "Flight case \(caseName(truss))"
                         : truss.type == "tbar" ? "T-bar stand, on one tripod" : truss.isStand ? "Light bridge, on two tripods"
                         : "Box truss (quatro), 30 cm").font(.caption).foregroundStyle(.secondary)
                }
            }
            if truss.isStand, truss.maxKg != nil || truss.maxHeightM != nil {
                Text(standLimits(truss)).font(.caption).foregroundStyle(.secondary)
            }
            if truss.isRing {
                Text("Heads on a ring play it as a circle: crowns of beams out of it, cones, twisters, waves running round.")
                    .font(.caption).foregroundStyle(.secondary)
            }
            if truss.isScaffold {
                Text("A wall of tube, standing on the floor. Drag fixtures up and down it: they clamp to its ledgers, and the LED wall hangs on its front.")
                    .font(.caption).foregroundStyle(.secondary)
            }
            if truss.isCase {
                Text("A road case on the floor as a riser: one or two fixtures stand on its lid, one in the middle or two side by side.")
                    .font(.caption).foregroundStyle(.secondary)
            }
            if truss.isCarre {
                Text("A square of truss standing on its own legs. Heads on it play it like a ring: crowns of beams out of it, cones, twisters, waves running round.")
                    .font(.caption).foregroundStyle(.secondary)
            }
        }
        SwiftUI.Section("Size and Place") {
            if truss.isRing {
                Picker("Diameter", selection: Binding(get: { truss.diameterM ?? 4 }, set: { v in
                    editor.updateTruss(truss.id, "Change Diameter") { $0.diameterM = v }
                })) {
                    ForEach(Array(Set(Truss.ringDiameters + [truss.diameterM ?? 4])).sorted(), id: \.self) { d in
                        Text("Ø \(d.formatted()) m").tag(d)
                    }
                }
                Stepper(value: Binding(get: { truss.diameterM ?? 4 }, set: { v in
                    editor.updateTruss(truss.id, "Change Diameter") { $0.diameterM = v }
                }), in: 1...20, step: 0.5) {
                    LabeledContent("Round the arc", value: metres(truss.lengthM))
                }
                Picker("Shape", selection: Binding(get: { truss.arc }, set: { v in
                    editor.updateTruss(truss.id, v >= 359.5 ? "Make Full Circle" : "Make Half Circle") { $0.arcDeg = v }
                })) {
                    Text("Full circle").tag(360.0); Text("Half circle").tag(180.0)
                    if !Truss.ringArcs.contains(truss.arc) { Text("\(Int(truss.arc))°").tag(truss.arc) }
                }
                .pickerStyle(.segmented)
            } else if truss.isCarre {
                Stepper(value: Binding(get: { truss.carreWidth }, set: { v in
                    editor.updateTruss(truss.id, "Change Width") { $0.widthM = v }
                }), in: 1...20, step: 0.5) {
                    LabeledContent("Width", value: metres(truss.carreWidth))
                }
                Stepper(value: Binding(get: { truss.carreDepth }, set: { v in
                    editor.updateTruss(truss.id, "Change Depth") { $0.depthM = v }
                }), in: 1...20, step: 0.5) {
                    LabeledContent("Depth", value: metres(truss.carreDepth))
                }
            } else if truss.isScaffold {
                Stepper(value: binding(\.lengthM), in: 2...60, step: 0.5) {
                    LabeledContent("Width", value: metres(truss.lengthM))
                }
                Stepper(value: binding(\.zM), in: 2...30, step: 0.5) {
                    LabeledContent("Height", value: metres(truss.zM))
                }
                Stepper(value: Binding(get: { truss.scaffoldDepth }, set: { v in
                    editor.updateTruss(truss.id, "Change Depth") { $0.depthM = v }
                }), in: 0.5...3, step: 0.25) {
                    LabeledContent("Depth", value: metres(truss.scaffoldDepth))
                }
                Stepper(value: Binding(get: { truss.bayM ?? 2.5 }, set: { v in
                    editor.updateTruss(truss.id, "Change Bays") { $0.bayM = v }
                }), in: 1...4, step: 0.25) {
                    LabeledContent("Bay", value: metres(truss.bayM ?? 2.5))
                }
                Stepper(value: Binding(get: { truss.liftM ?? 1 }, set: { v in
                    editor.updateTruss(truss.id, "Change Lifts") { $0.liftM = v }
                }), in: 0.5...3, step: 0.25) {
                    LabeledContent("Lift", value: metres(truss.liftM ?? 1))
                }
            } else if truss.isCase {
                Stepper(value: binding(\.lengthM), in: 0.4...2.5, step: 0.1) {
                    LabeledContent("Length", value: metres(truss.lengthM))
                }
                Stepper(value: Binding(get: { truss.caseDepth }, set: { v in
                    editor.updateTruss(truss.id, "Change Depth") { $0.depthM = v }
                }), in: 0.3...1.5, step: 0.1) {
                    LabeledContent("Depth", value: metres(truss.caseDepth))
                }
            } else {
            Stepper(value: binding(\.lengthM), in: 0.5...20, step: 0.5) {
                LabeledContent("Length", value: metres(truss.lengthM))
            }
            }
            ValueSlider(title: "Across (x)", value: binding(\.xM), range: -6...(editor.doc.width + 6), step: 0.25)
            ValueSlider(title: "Depth (y)", value: binding(\.yM), range: -14...4, step: 0.25)
            if !truss.vertical {
                if !truss.isScaffold {
                ValueSlider(title: truss.isCase ? "Lid height" : "Height", value: binding(\.zM), range: truss.isCase ? 0.3...1.8 : truss.isStand
                            ? (truss.minHeightM ?? 1)...max((truss.minHeightM ?? 1) + 0.1, truss.maxHeightM ?? 4)
                            : 0.5...max(2, editor.doc.stage.ceilingM), step: truss.isStand || truss.isCase ? 0.05 : 0.1)
                }
                ValueSlider(title: "Rotation", value: binding(\.rotDeg), range: -180...180, step: 15, unit: "°")
            }
        }
        if truss.isStand {
            SwiftUI.Section("Bar") {
                Picker("Bar", selection: Binding(get: { truss.bar ?? "" }, set: { v in
                    editor.updateTruss(truss.id, "Change Bar") { $0.bar = v.isEmpty ? nil : v }
                })) {
                    Text("Tube").tag("")
                    Text("Deco truss (triangle)").tag("deco")
                }
                .help("What the stand carries: a plain tube, or a triangle of deco truss")
            }
        }
        if !truss.vertical && !truss.isCase {
            SwiftUI.Section("Lights") {
                Picker("Aim", selection: Binding(get: { truss.aim ?? "" }, set: { v in
                    editor.updateTruss(truss.id, "Change Aim") { $0.aim = v.isEmpty ? nil : v }
                })) {
                    Text(truss.isScaffold ? "Automatic (audience)" : truss.yM >= Truss.overCrowdM ? "Automatic (down)" : "Automatic").tag("")
                    Text("Towards the audience").tag("audience")
                    Text("Down").tag("down")
                }
                .help("Where the heads on this truss play. Automatic: down when it hangs over the crowd, else wherever the show aims")
                Text(aimNote).font(.caption).foregroundStyle(.secondary)
            }
        }
        SwiftUI.Section {
            LabeledContent("Fixtures on it", value: "\(editor.doc.fixtures.filter { $0.truss == id }.count)")
            Button("Duplicate", systemImage: "plus.square.on.square") { editor.duplicateSelection() }
            Button("Delete Truss", systemImage: "trash", role: .destructive) { editor.deleteSelection() }
        }
    }

    private var aimNote: String {
        switch truss.lightAim {
        case "down": "The heads play down onto the crowd under it (they still go up for a build)."
        case "audience": "The heads play out towards the audience, never back at the stage."
        default: "The heads play wherever the show aims: the crowd, the stage or the sky."
        }
    }

    private func binding(_ kp: WritableKeyPath<Truss, Double>) -> Binding<Double> {
        Binding(get: { truss[keyPath: kp] }, set: { v in editor.updateTruss(truss.id) { $0[keyPath: kp] = v } })
    }
}

struct FixtureInspector: View {
    @Environment(AppModel.self) private var model
    let editor: RigEditorModel
    let fixture: PlacedFixture

    var body: some View {
        let def = editor.definition(fixture.key)
        let truss = editor.doc.trusses.first { $0.id == fixture.truss }
        SwiftUI.Section {
            HStack {
                Image(systemName: icon(def?.iconLook)).font(.title2).foregroundStyle(.tint)
                VStack(alignment: .leading) {
                    Text(fixture.id).font(.headline)
                    Text(def?.name ?? fixture.key).font(.caption).foregroundStyle(.secondary)
                }
            }
            LabeledContent("Patch", value: "\(fixture.patchText) · \(fixture.mode)")
            let refusal = editor.testRefusal(model, fixture), on = editor.lit.contains(fixture.id)
            Button(on ? "On: Click to Switch Off" : "Test on the Lights", systemImage: on ? "lightbulb.fill" : "lightbulb") {
                Task { await editor.toggleTest(model, fixture.id) }
            }
            .buttonStyle(.bordered)
            .tint(on ? .yellow : nil)
            .disabled(refusal != nil && !on)
            .help(refusal ?? (on ? "Switch it off again"
                              : "Light it on the real rig until you switch it off (a minute at most), a head aimed as here: is it patched, connected and hung the way it is placed?"))
            if let refusal {
                Text(refusal).font(.caption).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            }
            if on && def?.isMoving == true {
                VStack(alignment: .leading, spacing: 6) {
                    Text("Its beam should point at the audience, as on the stage here. Where does the real one point?")
                        .font(.caption).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
                    HStack {
                        Button("Left", systemImage: "arrow.left") { fix("left") }
                        Button("Right", systemImage: "arrow.right") { fix("right") }
                        Button("Back", systemImage: "arrow.uturn.down") { fix("back") }
                    }
                    .controlSize(.small)
                    .help("Left and right as seen from the audience, facing the stage. The head's calibration is put right in the set and it is aimed again: pressed the wrong one, it ends up the other way; press that one")
                }
            }
        }
        SwiftUI.Section("Mounting") {
            Picker("Truss", selection: Binding(get: { fixture.truss ?? "" }, set: { editor.attach(fixture.id, to: $0.isEmpty ? nil : $0) })) {
                Text("None (floor / stand)").tag("")
                ForEach(editor.doc.trusses) { t in Text(t.id).tag(t.id) }
            }
            if let t = truss, !t.vertical {
                Picker("Position", selection: Binding(get: { fixture.side ?? (fixture.mount == "stand" ? "top" : "under") },
                                                      set: { editor.setSide(fixture.id, $0) })) {
                    Text("Under 0°").tag("under"); Text(t.isLoop ? "Outside 90°" : "Front 90°").tag("front"); Text("Top 180°").tag("top")
                    Text(t.isLoop ? "Inside 270°" : "Back 270°").tag("back")
                }
                .pickerStyle(.segmented)
            } else if let t = truss, t.vertical {
                Picker("Face", selection: Binding(get: { fixture.side ?? "front" }, set: { editor.setSide(fixture.id, $0) })) {
                    Text("Front").tag("front"); Text("Left").tag("left"); Text("Right").tag("right"); Text("Back").tag("back")
                    Text("Top").tag("top")
                }
                .pickerStyle(.segmented)
                Text(fixture.side == "top" ? "Standing on top of the tower." : "Hanging off the tower's face, the head pointing out.")
                    .font(.caption).foregroundStyle(.secondary)
            } else {
            Picker("Mount", selection: Binding(get: { fixture.mount }, set: { m in
                let stage = editor.doc.stage
                editor.updateFixture(fixture.id, "Change Mount") { f in
                    f.mount = m
                    if m == "floor" && f.truss == nil { f.zM = 0.25 + stage.ground(x: f.x, yM: f.yM) }
                }
            })) {
                Text(truss == nil ? "Hanging" : "Under").tag("hang")
                Text(truss == nil ? "Stand" : "On top").tag("stand")
                if truss == nil { Text("Floor").tag("floor") }
            }
            .pickerStyle(.segmented)
            }
            if let t = truss, t.isScaffold {
                let lift = min(t.scaffoldLifts, max(1, fixture.trussLift ?? t.scaffoldLifts))
                Stepper(value: Binding(get: { lift }, set: { editor.setLift(editor.selectedFixtures, $0) }), in: 1...t.scaffoldLifts) {
                    LabeledContent("Lift", value: "\(lift) of \(t.scaffoldLifts), \(metres(t.liftHeight(lift)))")
                }
            }
            if let t = truss {
                ValueSlider(title: t.vertical ? "Height on tower" : "Along the truss",
                            value: binding(\.trussPos, default: 0),
                            range: t.vertical ? 0.2...t.lengthM : -t.lengthM / 2...t.lengthM / 2, step: 0.05)
            } else {
                ValueSlider(title: "Across (x)", value: Binding(get: { fixture.x * editor.doc.width }, set: { v in
                    editor.updateFixture(fixture.id, "Move Fixture") { $0.x = v / editor.doc.width }
                }), range: -6...(editor.doc.width + 6), step: 0.05)
                ValueSlider(title: "Depth (y)", value: binding(\.yM), range: -14...4, step: 0.05)
                ValueSlider(title: "Height", value: binding(\.zM), range: 0...max(2, editor.doc.stage.ceilingM), step: 0.05)
            }
        }
        SwiftUI.Section("Orientation") {
            ValueSlider(title: "Rotation", value: binding(\.rotDeg), range: -180...180, step: 5, unit: "°")
            if !(def?.isMoving ?? true) {
                let aim = fixture.aim ?? defaultAim(def?.elementKind)
                ValueSlider(title: "Aim up/down", value: Binding(get: { aim.y }, set: { v in
                    editor.updateFixture(fixture.id, "Aim") { $0.aim = SIMD2(aim.x, v) }
                }), range: -90...90, step: 5, unit: "°")
                ValueSlider(title: "Aim left/right", value: Binding(get: { aim.x }, set: { v in
                    editor.updateFixture(fixture.id, "Aim") { $0.aim = SIMD2(v, aim.y) }
                }), range: -180...180, step: 5, unit: "°")
                if def?.elementKind == .laser {
                    Text("Where the laser points when its pattern is centred: measure it on the real laser. The laser "
                         + "guard uses it to keep beams out of the laser safety zones.")
                        .font(.caption).foregroundStyle(.orange)
                }
            } else {
                Text("Moving fixtures aim themselves; the rotation tells the engine where their front is.")
                    .font(.caption).foregroundStyle(.secondary)
            }
        }
        if !fixture.waiting && DjSpotSection.can(def) {
            DjSpotSection(editor: editor, ids: [fixture.id])
        }
        if def?.isMoving == true && !fixture.waiting && !editor.doc.djSpot(fixture.id) {
            HeadGroupSection(editor: editor, ids: [fixture.id])
        }
        if def?.kind == "moving_bar" && !fixture.waiting {
            BarRowSection(editor: editor, ids: [fixture.id])
        }
        SwiftUI.Section {
            if fixture.waiting {
                Label("Waiting in front of the stage: drag it onto a truss, or Auto-Mount.", systemImage: "hourglass")
                    .font(.callout).foregroundStyle(.orange)
            } else {
                Button("Unmount (Back to Waiting)", systemImage: "arrow.down.to.line") { editor.unmount([fixture.id]) }
            }
        } footer: {
            Text("The fixture stays in the set; to remove it from your gear, use the Set page.")
        }
    }

    private func defaultAim(_ k: FixtureKind?) -> SIMD2<Double> {
        switch k {
        case .laser: [0, 13]
        case .blinder: [0, 7]
        case .strobe: [0, 8]
        case .smoke: [0, 10]
        default: [0, 80]
        }
    }

    private func binding(_ kp: WritableKeyPath<PlacedFixture, Double>) -> Binding<Double> {
        Binding(get: { fixture[keyPath: kp] }, set: { v in editor.updateFixture(fixture.id, "Move Fixture") { $0[keyPath: kp] = v } })
    }

    private func binding(_ kp: WritableKeyPath<PlacedFixture, Double?>, default d: Double) -> Binding<Double> {
        Binding(get: { fixture[keyPath: kp] ?? d }, set: { v in editor.updateFixture(fixture.id, "Move Fixture") { $0[keyPath: kp] = v } })
    }

    private func fix(_ seen: String) { Task { await editor.fixFront(model, fixture.id, seen: seen) } }

    private func icon(_ kind: String?) -> String { FixtureIcon.symbol(kind) }
}

extension EnvironmentValues {
    /// A slider pressed (true) or let go (false): the rig editor makes the changes in between one undo step.
    @Entry var sliderEditing: (Bool) -> Void = { _ in }
}

/// A labelled slider with its value; snaps to `step`.
struct ValueSlider: View {
    @Environment(\.sliderEditing) private var editing
    let title: String
    @Binding var value: Double
    let range: ClosedRange<Double>
    var step: Double = 0.1
    var unit = " m"

    var body: some View {
        LabeledContent(title) {
            HStack {
                Slider(value: Binding(get: { min(max(value, range.lowerBound), range.upperBound) },
                                      set: { value = ($0 / step).rounded() * step }), in: range, onEditingChanged: editing)
                Text(unit == "°" ? "\(Int(value.rounded()))°" : String(format: "%.2f%@", value, unit))
                    .monospacedDigit().foregroundStyle(.secondary).frame(width: 58, alignment: .trailing)
            }
        }
    }
}

/// The LED wall's resolution, as its processor maps it: it sets the wall's shape (and the animations' layout).
/// Typed in pixels, or worked out from its panels.
private struct ScreenPixelsRow: View {
    let editor: RigEditorModel
    @State private var cols = 6
    @State private var rows = 3
    @State private var panel = 128

    var body: some View {
        let px = editor.doc.screenPixels
        LabeledContent("LED wall pixels") {
            HStack(spacing: 4) {
                TextField("Width", value: Binding(get: { px?.w }, set: { w in
                    editor.setScreenPixels(w.map { (max(1, $0), px?.h ?? max(1, $0 * 9 / 16)) })
                }), format: .number.grouping(.never), prompt: Text("W"))
                .frame(width: 56)
                Text("×").foregroundStyle(.secondary)
                TextField("Height", value: Binding(get: { px?.h }, set: { h in
                    editor.setScreenPixels(h.map { (px?.w ?? max(1, $0 * 16 / 9), max(1, $0)) })
                }), format: .number.grouping(.never), prompt: Text("H"))
                .frame(width: 56)
                Menu {
                    Stepper("\(cols) panels across", value: $cols, in: 1...64)
                    Stepper("\(rows) panels high", value: $rows, in: 1...64)
                    Picker("Panel", selection: $panel) {
                        ForEach([64, 96, 104, 112, 128, 144, 160, 168, 176, 192, 208, 256], id: \.self) { Text("\($0) px").tag($0) }
                    }
                    Button("Set \(cols * panel) × \(rows * panel)") {
                        editor.setScreenPixels((cols * panel, rows * panel), panel: panel)
                    }
                } label: { Image(systemName: "square.grid.3x2") }
                .menuIndicator(.hidden)
                .fixedSize()
                .help("From its panels: how many across and high, and one panel's pixels")
            }
        }
        .help(px == nil ? "Not given: the wall is 16:9. Its pixels give it its shape, and the LED Wall Output and the hang sheet use them."
                        : "The wall's resolution as its LED processor maps it: its shape follows")
        .onAppear { if let p = editor.screenPanelPx { panel = p } }
    }
}

/// The rig's one main character (amadeus/rig/group_settings.py): the heads of one model, or a group named by hand.
struct MainCharacterSection: View {
    @Environment(AppModel.self) private var model
    let editor: RigEditorModel

    private static let footer = "The heads the show is built around on this rig: the calm parts are theirs, they lead build-ups and grooves, carry the melody, and when one group takes the front in a drop it is them. Nothing else is dimmed for them: set how bright each group is with Groups in the toolbar. From the next track."

    private func row(_ c: MainChoice) -> some View {
        Text("\(c.label) (\(c.ids.count))").tag(c.id)
    }

    var body: some View {
        let models = editor.mainChoices.filter { $0.kind == "model" }
        let named = editor.mainChoices.filter { $0.kind != "model" }
        let chosen = editor.mainChoices.first { $0.id == editor.mainCurrent }
        let pick = Binding<String>(get: { editor.mainCurrent }, set: { v in Task { await editor.setMain(model, v) } })
        SwiftUI.Section {
            Picker("Show built around", selection: pick) {
                Text("Nobody: every group alike").tag("")
                if !models.isEmpty {
                    SwiftUI.Section("Heads of one model") { ForEach(models) { row($0) } }
                }
                if !named.isEmpty {
                    SwiftUI.Section("A group you named") { ForEach(named) { row($0) } }
                }
            }
            if let chosen {
                Button("Select These \(chosen.ids.count) on the Stage", systemImage: "scope") {
                    editor.select(fixtures: chosen.ids)
                }
                .buttonStyle(.link)
            }
        } header: {
            Text("Main Character")
        } footer: {
            Text(Self.footer)
        }
        .task(id: editor.rigName + "|" + editor.setName) { await editor.loadMain(model) }
    }
}
