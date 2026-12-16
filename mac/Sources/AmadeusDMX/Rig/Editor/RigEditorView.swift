// The rig editor: the stage in 3D (or from above), the rig's trusses and zones, the set's fixtures to mount on
// it (one by one, as a group, or automatically), and an inspector for the selection.
import AmadeusKit
import SwiftUI

struct RigEditorView: View {
    @Environment(AppModel.self) private var model
    @Environment(\.undoManager) private var undoManager
    @State var editor: RigEditorModel
    @StateObject private var stage = StageController()
    @State private var showAdd = false
    @State private var error: String?
    @State private var lining: Underlay?          // the Line Up sheet's drawing
    @State private var askSave: Underlay?         // unsaved changes before lining one up
    @State private var removing: Underlay?
    @AppStorage("rigEditorPane") private var pane = "inspector"  // the right column: the inspector or the groups

    var body: some View {
        HSplitView {
            ZStack(alignment: .top) {
                StageView(controller: stage)
                    .onAppear {
                        stage.workLight = 1
                        stage.editor = editor
                        stage.input = { [editor] in (editor.stageInput(), editor.testFrame()) }
                        stage.preset = .drone
                        editor.undoManager = undoManager
                        selectAsked()
                    }
                    .task { await editor.loadDrawings(model) }
                VStack(spacing: 8) {
                    toolbar
                    if editor.changedOnDisk != nil { changedOnDisk }
                }
                .padding(12)
                VStack {
                    Spacer()
                    HStack(alignment: .bottom) {
                        if editor.check != nil { HangCheckPanel(editor: editor) } else { hint }
                        Spacer()
                        cameraButtons
                    }
                    .padding(12)
                }
            }
            .frame(minWidth: 520)

            VStack(spacing: 0) {
                Picker("Show", selection: $pane) {
                    Text("Inspector").tag("inspector")
                    Text("Groups").tag("groups")
                }
                .pickerStyle(.segmented)
                .labelsHidden()
                .padding(.horizontal, 12)
                .padding(.vertical, 8)
                .help("The inspector for what is selected, or the groups the show plays the lights in")
                if pane == "groups" {
                    GroupTable(editor: editor)
                } else {
                    EditorInspector(editor: editor, showAdd: $showAdd)
                        .environment(\.sliderEditing) { editor.gesture($0) }
                }
            }
            .frame(minWidth: 300, idealWidth: 340, maxWidth: 440)
        }
        .onChange(of: undoManager) { editor.undoManager = undoManager }
        .onDisappear {  // the lights go off
            if editor.check != nil { Task { await editor.stopCheck(model) } }
            if !editor.lit.isEmpty { Task { await editor.switchOffTests(model) } }
        }
        .onChange(of: model.configVersion) { editor.reloadIfClean() }
        .onChange(of: model.pendingRigSelection) { selectAsked() }
        .sheet(item: $lining) { u in LineUpSheet(editor: editor, underlay: u).environment(model) }
        .confirmationDialog("Save your changes first?", isPresented: Binding(get: { askSave != nil }, set: { if !$0 { askSave = nil } }),
                            titleVisibility: .visible, presenting: askSave) { u in
            Button("Save") {
                Task {
                    do { try await editor.save(model); lining = u } catch { self.error = error.localizedDescription }
                }
            }
            Button("Discard", role: .destructive) { lining = u }
            Button("Cancel", role: .cancel) {}
        } message: { _ in
            Text("Lining up a drawing moves its fixtures and trusses in the saved rig, and the editor reads it again: changes not saved are lost.")
        }
        .confirmationDialog("Remove the drawing “\(removing?.title ?? "")”?", isPresented: Binding(get: { removing != nil }, set: { if !$0 { removing = nil } }),
                            titleVisibility: .visible, presenting: removing) { u in
            Button("Remove", role: .destructive) { Task { await editor.removeDrawing(model, u) } }
        } message: { _ in
            Text("It is taken away from under the rig; the fixtures stay where they are.")
        }
        .background {  // ⌘S saves the rig
            Button("") { save() }.keyboardShortcut("s", modifiers: .command).hidden()
        }
        .alert("Couldn’t Save", isPresented: Binding(get: { error != nil }, set: { if !$0 { error = nil } })) {
        } message: { Text(error ?? "") }
    }

    /// Fixtures to select that another page asked for (a line of an import's report).
    private func selectAsked() {
        guard let ids = model.pendingRigSelection else { return }
        model.pendingRigSelection = nil
        let here = Set(editor.doc.fixtures.map(\.id))
        editor.select(fixtures: ids.filter(here.contains))
    }

    private func lineUp(_ u: Underlay) {
        if editor.isDirty { askSave = u } else { lining = u }
    }

    /// The drawings under the rig: show or hide each (remembered per rig), how strongly, line one up, remove one.
    @ViewBuilder private var drawingsMenu: some View {
        let list = editor.drawings
        if !list.isEmpty {
            Menu {
                if list.count == 1, let u = list.first {
                    Toggle("Show “\(u.title)”", isOn: Binding(get: { editor.isShown(u) }, set: { editor.show(u, $0) }))
                    opacityPicker
                    Divider()
                    Button("Line Up…", systemImage: "ruler") { lineUp(u) }
                    Button("Remove…", systemImage: "trash", role: .destructive) { removing = u }
                } else {
                    SwiftUI.Section("Show") {
                        ForEach(list) { u in
                            Toggle(u.title, isOn: Binding(get: { editor.isShown(u) }, set: { editor.show(u, $0) }))
                        }
                    }
                    opacityPicker
                    Divider()
                    Menu("Line Up", systemImage: "ruler") {
                        ForEach(list) { u in Button("\(u.title)…") { lineUp(u) } }
                    }
                    Menu("Remove", systemImage: "trash") {
                        ForEach(list) { u in Button("\(u.title)…", role: .destructive) { removing = u } }
                    }
                }
            } label: {
                Label("Drawings", systemImage: "doc.richtext")
            }
            .buttonStyle(.glass)
            .disabled(editor.busy)
            .help("The venue's drawings under the rig (from the import): show or hide them, line one up with the stage, remove one. Best seen from Plan view")
        }
    }

    private var opacityPicker: some View {
        Picker("Opacity", selection: $editor.drawingOpacity) {
            ForEach([0.25, 0.5, 0.75], id: \.self) { o in Text("\(Int(o * 100)) %").tag(o) }
        }
    }

    private func save() {
        Task {
            do { try await editor.save(model) } catch { self.error = error.localizedDescription }
        }
    }

    private var toolbar: some View {
        GlassEffectContainer(spacing: 8) {
            HStack(spacing: 8) {
                RigMenu(editor: editor)
                Picker("Tool", selection: $editor.tool) {
                    Label("Select", systemImage: "cursorarrow").tag(RigEditorModel.Tool.select)
                    Label("Draw Truss", systemImage: "line.diagonal").tag(RigEditorModel.Tool.truss)
                    Label("Place Tower", systemImage: "arrow.up.to.line").tag(RigEditorModel.Tool.tower)
                }
                .pickerStyle(.segmented)
                .labelStyle(.iconOnly)
                .fixedSize()
                .help("Select and move · Draw a truss on the floor (T) · Click to set a tower · Esc: back to select")
                if editor.tool == .truss {
                    Stepper(String(format: "at %.1f m", editor.buildHeight), value: $editor.buildHeight, in: 1...15, step: 0.25)
                        .fixedSize()
                        .help("The height a new truss goes up to")
                } else if editor.tool == .tower {
                    Stepper(String(format: "%.1f m tall", editor.towerHeight), value: $editor.towerHeight, in: 1...12, step: 0.5)
                        .fixedSize()
                        .help("How tall a new tower is")
                }
                Menu {
                    SwiftUI.Section("Box truss (quatro, 30 cm)") {
                        ForEach([1.0, 2.0, 3.0, 4.0, 6.0, 8.0, 10.0], id: \.self) { l in
                            Button("\(Int(l)) m") { editor.addTruss(length: l) }
                        }
                    }
                    SwiftUI.Section("Round truss (circle)") {
                        ForEach(Truss.ringDiameters, id: \.self) { d in
                            Button("Ø \(Int(d)) m circle") { editor.addRing(diameter: d) }
                        }
                    }
                    SwiftUI.Section("Half circle") {
                        ForEach(Truss.ringDiameters, id: \.self) { d in
                            Button("Ø \(Int(d)) m half circle") { editor.addRing(diameter: d, arc: 180) }
                        }
                    }
                    SwiftUI.Section("Carré (on four legs)") {
                        ForEach(Truss.carreSizes.indices, id: \.self) { k in
                            let (w, d) = Truss.carreSizes[k]
                            Button("\(Int(w)) × \(Int(d)) m carré") { editor.addCarre(width: w, depth: d) }
                        }
                    }
                    SwiftUI.Section("Scaffold (a wall of tube)") {
                        ForEach(Truss.scaffoldSizes.indices, id: \.self) { k in
                            let (w, h) = Truss.scaffoldSizes[k]
                            Button("\(Int(w)) × \(Int(h)) m scaffold") { editor.addScaffold(width: w, height: h) }
                        }
                    }
                    SwiftUI.Section("Tower") {
                        ForEach([2.0, 3.0, 4.0], id: \.self) { l in
                            Button("\(Int(l)) m tower") { editor.addTruss(length: l, vertical: true) }
                        }
                    }
                    SwiftUI.Section("Flight case (one or two heads on its lid)") {
                        ForEach(Truss.caseSizes.indices, id: \.self) { k in
                            let (l, d, h) = Truss.caseSizes[k]
                            Button("Flight case \(l.formatted()) × \(d.formatted()) m, \(h.formatted()) m high") {
                                editor.addCase(length: l, depth: d, height: h)
                            }
                        }
                    }
                    SwiftUI.Section("Light stands (bar on tripods)") {
                        ForEach(Truss.standPresets, id: \.self) { p in
                            Button(p.title) { editor.addStand(p) }
                        }
                    }
                } label: {
                    Label("Truss", systemImage: "square.split.bottomrightquarter")
                }
                .buttonStyle(.glass)
                .help("Add a truss or a tower")
                Menu {
                    SwiftUI.Section("Artistic (moving heads)") {
                        ForEach([RigEditorModel.ZonePreset.wall, .floorArea, .keepIn]) { p in
                            Button(p.title, systemImage: p.symbol) { editor.addZone(p) }
                        }
                    }
                    SwiftUI.Section("Safety (lasers)") {
                        ForEach([RigEditorModel.ZonePreset.laserAudience, .laserPlane]) { p in
                            Button(p.title, systemImage: p.symbol) { editor.addZone(p) }
                        }
                    }
                } label: {
                    Label("Zone", systemImage: "square.dashed")
                }
                .buttonStyle(.glass)
                .help("Draw a zone: where beams may not go (or may only go)")
                Menu {
                    Button("Mount the \(editor.doc.waitingCount) Waiting", systemImage: "wand.and.stars") {
                        Task { await editor.autoMount(model) }
                    }
                    .disabled(editor.doc.waitingCount == 0)
                    if editor.selectedFixtures.count > 0 {
                        Button("Re-Mount the Selected \(editor.selectedFixtures.count)", systemImage: "arrow.triangle.2.circlepath") {
                            Task { await editor.autoMount(model, ids: Array(editor.selectedFixtures)) }
                        }
                    }
                    Button("Put in Name Order", systemImage: "list.number") { Task { await editor.putInOrder(model) } }
                        .disabled(editor.doc.fixtures.count == editor.doc.waitingCount)
                        .help("The fixtures stay on their spots, but in name order along the rig: top1 at the first place, top2 at the next")
                    Divider()
                    Button("Re-Mount Everything", systemImage: "arrow.counterclockwise") { Task { await editor.autoMount(model, all: true) } }
                } label: {
                    Label("Auto-Mount", systemImage: "wand.and.stars")
                } primaryAction: {
                    Task { await editor.autoMount(model, all: editor.doc.waitingCount == 0) }
                }
                .buttonStyle(.glass)
                .disabled(editor.busy || editor.doc.fixtures.isEmpty)
                .help("Hang the fixtures that wait in front of the stage: heads on the trusses, lasers high at the back, bars on the floor…")
                if !editor.doc.set.isEmpty {
                    Button("Check the Hang", systemImage: "checklist") {
                        Task { editor.check == nil ? await editor.startCheck(model) : await editor.stopCheck(model) }
                    }
                    .buttonStyle(editor.check == nil ? AnyPrimitiveButtonStyle(.glass) : AnyPrimitiveButtonStyle(.glassProminent))
                    .labelStyle(.iconOnly)
                    .disabled(editor.busy || editor.doc.fixtures.isEmpty)
                    .help("The check after hanging: light the fixtures one by one in the hang sheet's order, and put right what was hung the wrong way in the app")
                    Button("Hang Sheet", systemImage: "printer") { Task { await editor.hangSheet(model) } }
                        .buttonStyle(.glass)
                        .labelStyle(.iconOnly)
                        .disabled(editor.busy || editor.doc.fixtures.isEmpty)
                        .help("The hang sheet for the crew: where every fixture goes on which truss, which way round, its DMX address, and labels to stick on them. Opens in your browser to print or save as PDF")
                }
                drawingsMenu
                Toggle(isOn: $editor.showZones) { Label("Zones", systemImage: editor.showZones ? "eye" : "eye.slash") }
                    .toggleStyle(.button)
                    .buttonStyle(.glass)
                    .labelStyle(.iconOnly)
                    .help("Show or hide the zones (a selected zone always shows)")
                Toggle(isOn: $editor.snap) { Label("Snap", systemImage: "squareshape.split.3x3") }
                    .toggleStyle(.button)
                    .buttonStyle(.glass)
                    .labelStyle(.iconOnly)
                    .help("Snap to the 25 cm grid and onto trusses (hold ⌥ while dragging to place freely)")
                Spacer()
                if editor.busy { ProgressView().controlSize(.small) }
                if let m = editor.message {
                    Text(m).font(.callout).foregroundStyle(.secondary)
                        .task(id: m) { try? await Task.sleep(for: .seconds(2.5)); editor.message = nil }
                }
                Button("Revert") { editor.revert() }
                    .buttonStyle(.glass)
                    .disabled(!editor.isDirty)
                Button("Save") { save() }
                    .buttonStyle(.glassProminent)
                    .disabled(!editor.isDirty)
                    .help("Save the rig, and where the set hangs on it (⌘S)")
            }
        }
    }

    private var hint: some View {
        let n = editor.selectedFixtures.count
        let text = if editor.doc.waitingCount > 0 && editor.selection == nil {
            "\(editor.doc.waitingCount) fixtures wait in front of the stage: drag them onto a truss, drag a group from the list, or Auto-Mount"
        } else if editor.selection == nil {
            "Click to select · ⇧-click for more · ⇧-drag a rectangle (in Plan any drag) · ⌘A all · drag empty space to turn the view · WASD walks · F flies"
        } else if n > 1 {
            "\(n) selected: drag one and the rest come along · ⌫ unmounts them · R rotates"
        } else {
            "Drag to move · R rotates 15° (⇧R 90°) · arrows nudge · ⌫ unmounts or deletes · ⌥-drag places freely"
        }
        return Text(text)
            .font(.caption)
            .padding(.horizontal, 10).padding(.vertical, 6)
            .glassEffect(.regular, in: .capsule)
    }

    /// Saved elsewhere (your AI assistant, the web setup page) while there are unsaved changes here: which to keep.
    private var changedOnDisk: some View {
        HStack(spacing: 10) {
            Label("Saved elsewhere while you were editing", systemImage: "exclamationmark.triangle")
                .font(.callout)
                .help("Your AI assistant, the setup page or the command line saved this rig while you have unsaved changes here. Load theirs (Undo brings yours back), or keep yours.")
            Button("Load Their Changes") { editor.takeChangesOnDisk() }
                .buttonStyle(.glassProminent)
                .help("Show the rig as it was saved elsewhere. Undo brings your changes back")
            Button("Keep Mine") { editor.keepChangesHere() }
                .buttonStyle(.glass)
                .help("Keep your changes: saving puts them over the other ones")
        }
        .padding(.horizontal, 12).padding(.vertical, 8)
        .glassEffect(.regular.tint(.orange.opacity(0.25)), in: .capsule)
    }

    private var cameraButtons: some View {
        GlassEffectContainer(spacing: 6) {
            HStack(spacing: 6) {
                CameraButtons(stage: stage, outdoor: editor.doc.stage.outdoor)
            }
        }
    }
}

/// The rig's name: make a new one, duplicate, rename, delete (switching rigs is the list on the Rigs page).
private struct RigMenu: View {
    @Environment(AppModel.self) private var model
    let editor: RigEditorModel
    @State private var renaming: String?
    @State private var confirmDelete = false
    @State private var error: String?

    var body: some View {
        Menu {
            Button("New Rig…", systemImage: "plus") { model.showNewRig = true }
            Button("Duplicate", systemImage: "plus.square.on.square") {
                let r = model.editingRig
                run { try await model.api.createRig(name: unique(r + "-copy"), copyOf: r) }
            }
            Button("Import from Documents…", systemImage: "doc.badge.arrow.up") { model.showImport = true }
            Button("Rename…", systemImage: "pencil") { renaming = model.editingRig }
            Button("Show in Finder", systemImage: "folder") {
                if let url = model.workspace?.rigURL(model.editingRig) { NSWorkspace.shared.activateFileViewerSelecting([url]) }
            }
            Divider()
            Button("Delete…", systemImage: "trash", role: .destructive) { confirmDelete = true }
                .disabled(model.rigs.count <= 1)
        } label: {
            Label(editor.isDirty ? "\(model.editingRig) •" : model.editingRig, systemImage: "building.2")
        }
        .buttonStyle(.glass)
        .disabled(model.engineRunning)
        .help("The rig: a new one, duplicate, import from a venue's documents, rename, delete")
        .alert("Rename the Rig", isPresented: Binding(get: { renaming != nil }, set: { if !$0 { renaming = nil } })) {
            TextField("Name", text: Binding(get: { renaming ?? "" }, set: { renaming = $0 }))
            Button("Rename") {
                let old = model.editingRig, new = renaming ?? old
                run { try await model.api.renameRig(old, to: new); await MainActor.run { model.editingRig = new.lowercased() } }
            }
            Button("Cancel", role: .cancel) {}
        }
        .confirmationDialog("Delete the rig “\(model.editingRig)”?", isPresented: $confirmDelete, titleVisibility: .visible) {
            Button("Delete", role: .destructive) { let r = model.editingRig; run { try await model.api.deleteRig(r) } }
        } message: {
            Text("Its trusses, zones and where every set hung on it are removed. Your sets (the fixtures) stay.")
        }
        .alert("Couldn’t Change the Rigs", isPresented: Binding(get: { error != nil }, set: { if !$0 { error = nil } })) {
        } message: { Text(error ?? "") }
    }

    private func unique(_ base: String) -> String {
        var n = base, i = 2
        while model.rigs.contains(where: { $0.name == n }) { n = "\(base)\(i)"; i += 1 }
        return n
    }

    private func run(_ op: @escaping () async throws -> Void) {
        Task {
            guard await model.ensureSetupService() else { error = "The engine's setup service did not start."; return }
            do { try await op() } catch { self.error = error.localizedDescription }
            model.reloadSets()
        }
    }
}
