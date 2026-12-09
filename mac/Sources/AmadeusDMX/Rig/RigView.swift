// Rigs: the venues. A list of your rigs; the one picked is edited in 3D (trusses, towers, stage, zones). Sets are
// placed on a rig here, and only here: a set on a rig is a combination the show can run, and its fixtures are
// arranged on the rig in the same editor. With no set picked you edit the rig alone.
import AmadeusKit
import SwiftUI

struct RigView: View {
    @Environment(AppModel.self) private var model

    var body: some View {
        HSplitView {
            RigList()
                .frame(minWidth: 180, idealWidth: 220, maxWidth: 300, maxHeight: .infinity)
            VStack(spacing: 0) {
                if !model.editingRig.isEmpty {
                    PlacementBar()
                    Divider()
                }
                if let ws = model.workspace, !model.editingRig.isEmpty,
                   let editor = RigEditorModel(workspace: ws, rig: model.editingRig, set: model.editingRigSet) {
                    RigEditorView(editor: editor)
                        .id("\(model.editingRig)/\(model.editingRigSet)")
                } else {
                    ContentUnavailableView {
                        Label("No Rig Yet", systemImage: "square.split.bottomrightquarter")
                    } description: {
                        Text("A rig is the venue: the stage and the trusses your fixtures hang on.")
                    } actions: {
                        Button("New Rig…") { model.showNewRig = true }.buttonStyle(.borderedProminent)
                    }
                }
            }
            .frame(minWidth: 600, maxWidth: .infinity, maxHeight: .infinity)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
    }
}

/// Your rigs.
private struct RigList: View {
    @Environment(AppModel.self) private var model

    var body: some View {
        List(selection: Binding(get: { model.editingRig }, set: { if let v = $0 { model.editingRig = v } })) {  // it opens showing a set on it (rigSetDefault)
            SwiftUI.Section {
                ForEach(model.rigs.filter { !$0.isExample }) { RigRow(rig: $0) }
                if !model.rigs.contains(where: { !$0.isExample }) {
                    Text("None yet. Your venues go in rigs of your own: make one with New Rig…")
                        .font(.callout).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
                        .selectionDisabled()
                }
            } header: {
                HStack {
                    Text("Your Rigs")
                    Spacer()
                    Button("New Rig…", systemImage: "plus") { model.showNewRig = true }
                        .labelStyle(.iconOnly).buttonStyle(.borderless)
                        .help("Make a new rig (⌥⌘N)")
                }
            }
            if model.rigs.contains(where: \.isExample) {
                SwiftUI.Section {
                    ForEach(model.rigs.filter(\.isExample)) { RigRow(rig: $0) }
                } header: {
                    Text("Examples")
                } footer: {
                    Text("Venues to look around in and try the show on.").font(.caption).foregroundStyle(.secondary)
                }
            }
        }
        .safeAreaInset(edge: .bottom) {
            // real buttons, full width under the list: the first place you look for a new rig
            VStack(spacing: 8) {
                Button { model.showNewRig = true } label: {
                    Label("New Rig…", systemImage: "plus").frame(maxWidth: .infinity)
                }
                .buttonStyle(.borderedProminent).controlSize(.large)
                .help("Make a new rig: start from an empty room or a template (⌥⌘N)")
                Button { model.showImport = true } label: {
                    Label("Import from Documents…", systemImage: "doc.badge.arrow.up").frame(maxWidth: .infinity)
                }
                .controlSize(.large)
                .help("Build a set and a rig from a venue's documents: an MVR file, patch sheets, or PDFs (patch lists, riders, light plots) read with AI")
            }
            .padding(10)
        }
    }
}

private struct RigRow: View {
    @Environment(AppModel.self) private var model
    let rig: RigSummary
    @State private var error: String?
    @State private var renaming: String?
    @State private var confirmDelete = false

    var body: some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(rig.name).font(.headline)
            let on = model.setsOn(rig.name)
            Text(rig.summary + (on.isEmpty ? "" : " · " + on.joined(separator: ", ")))
                .font(.caption).foregroundStyle(.secondary).lineLimit(2)
        }
        .tag(Optional(rig.name))
        .contextMenu {  // what the rig's name menu in the editor has, but New Rig and Import
            Group {
                // a copy of any rig, an example too: it lands under Your Rigs and opens
                Button("Duplicate", systemImage: "plus.square.on.square") { duplicate() }
                Button("Rename…", systemImage: "pencil") { renaming = rig.name }
                Button("Show in Finder", systemImage: "folder") {
                    if let url = model.workspace?.rigURL(rig.name) { NSWorkspace.shared.activateFileViewerSelecting([url]) }
                }
                Divider()
                Button("Delete…", systemImage: "trash", role: .destructive) { confirmDelete = true }
                    .disabled(model.rigs.count <= 1)
            }
            .disabled(model.engineRunning)
        }
        .alert("Rename the Rig “\(rig.name)”", isPresented: Binding(get: { renaming != nil }, set: { if !$0 { renaming = nil } })) {
            TextField("Name", text: Binding(get: { renaming ?? "" }, set: { renaming = $0 }))
            Button("Rename") {
                let old = rig.name, new = renaming ?? old, editing = model.editingRig == old
                run {
                    try await model.api.renameRig(old, to: new)
                    if editing { await MainActor.run { model.editingRig = new.lowercased() } }
                }
            }
            Button("Cancel", role: .cancel) {}
        }
        .confirmationDialog("Delete the rig “\(rig.name)”?", isPresented: $confirmDelete, titleVisibility: .visible) {
            Button("Delete", role: .destructive) { let r = rig.name; run { try await model.api.deleteRig(r) } }
        } message: {
            Text("Its trusses, zones and where every set hung on it are removed. Your sets (the fixtures) stay.")
        }
        .alert("Couldn’t Change the Rig", isPresented: Binding(get: { error != nil }, set: { if !$0 { error = nil } })) {
        } message: { Text(error ?? "") }
    }

    private func run(_ op: @escaping () async throws -> Void) {
        Task {
            guard await model.ensureSetupService() else { error = "The engine's setup service did not start."; return }
            do { try await op() } catch { self.error = error.localizedDescription }
            model.reloadSets()
        }
    }

    private func duplicate() {
        var copy = rig.name + "-copy", i = 2
        while model.rigs.contains(where: { $0.name == copy }) { copy = "\(rig.name)-copy\(i)"; i += 1 }
        let from = rig.name, name = copy
        Task {
            guard await model.ensureSetupService() else { error = "The engine's setup service did not start."; return }
            do {
                try await model.api.createRig(name: name, copyOf: from)
                model.reloadSets()
                model.editingRig = name
            } catch {
                self.error = error.localizedDescription
                model.reloadSets()
            }
        }
    }
}

/// The sets on this rig: which one's placement you edit, putting another set on it, taking one off.
private struct PlacementBar: View {
    @Environment(AppModel.self) private var model
    @State private var placing: String?
    @State private var removing: String?
    @State private var busy = false
    @State private var error: String?

    var body: some View {
        let rig = model.editingRig
        let on = model.setsOn(rig)
        let off = model.sets.map(\.name).filter { !on.contains($0) }
        HStack(spacing: 10) {
            if on.isEmpty {
                Text("No set on this rig yet").foregroundStyle(.secondary)
                Menu {
                    ForEach(off, id: \.self) { s in Button(s) { placing = s } }
                } label: {
                    Label("Place a Set", systemImage: "plus")
                }
                .menuStyle(.button).buttonStyle(.borderedProminent)
                .fixedSize()
                .disabled(off.isEmpty || model.engineRunning || busy)
                .help("Put one of your sets on this rig, to hang its fixtures: a combination the show can run")
            } else {
                Text("Showing").foregroundStyle(.secondary)
                Picker("Showing", selection: Binding(get: { model.editingRigSet }, set: { model.editingRigSet = $0 })) {
                    ForEach(on, id: \.self) { s in Text(s).tag(s) }
                    Divider()
                    Text("No set: the rig alone").tag("")
                }
                .labelsHidden()
                .fixedSize()
                .help("Which of the sets on this rig you see and hang; or the rig alone (its trusses, no fixtures)")
                Menu {
                    ForEach(off, id: \.self) { s in Button(s) { placing = s } }
                } label: {
                    Label("Place Another Set", systemImage: "plus")
                }
                .fixedSize()
                .disabled(off.isEmpty || model.engineRunning || busy)
                .help(off.isEmpty ? "Every set is on this rig already" : "Put another of your sets on this rig: another combination the show can run")
            }
            if !model.editingRigSet.isEmpty {
                Button("Take Off…", systemImage: "minus.circle") { removing = model.editingRigSet }
                    .disabled(model.engineRunning || busy)
                    .help("Take this set off the rig: where its fixtures hang here is forgotten")
            }
            if busy { ProgressView().controlSize(.small) }
            Spacer()
            if !on.isEmpty {
                Text("\(on.count) combination\(on.count == 1 ? "" : "s") for the show").font(.caption).foregroundStyle(.secondary)
            }
        }
        .padding(.horizontal, 14).padding(.vertical, 8)
        .confirmationDialog("Place “\(placing ?? "")” on \(rig)", isPresented: Binding(get: { placing != nil }, set: { if !$0 { placing = nil } }),
                            titleVisibility: .visible) {
            Button("Auto-Mount the Fixtures") { place(auto: true) }
            Button("Place Them by Hand") { place(auto: false) }
            Button("Cancel", role: .cancel) { placing = nil }
        } message: {
            Text("Auto-mount hangs them the way a lighting tech would start; by hand they wait in front of the stage until you drag them onto the trusses.")
        }
        .confirmationDialog("Take “\(removing ?? "")” off \(rig)?", isPresented: Binding(get: { removing != nil }, set: { if !$0 { removing = nil } }),
                            titleVisibility: .visible) {
            Button("Take Off", role: .destructive) {
                let s = removing ?? ""
                removing = nil
                run { try await model.unplaceSet(s, from: rig) }
            }
        } message: {
            Text("Where its fixtures hang on this rig is forgotten, and the show can no longer run this combination. The set and the rig stay.")
        }
        .alert("Couldn’t Change the Rig", isPresented: Binding(get: { error != nil }, set: { if !$0 { error = nil } })) {
        } message: { Text(error ?? "") }
    }

    private func place(auto: Bool) {
        guard let s = placing else { return }
        placing = nil
        let rig = model.editingRig
        run { try await model.placeSet(s, on: rig, auto: auto) }
    }

    private func run(_ op: @escaping () async throws -> Void) {
        busy = true
        Task {
            do { try await op() } catch { self.error = error.localizedDescription }
            busy = false
        }
    }
}
