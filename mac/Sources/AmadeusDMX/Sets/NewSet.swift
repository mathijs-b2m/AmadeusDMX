// The two ways to make a set: an empty one (a name, then Add Fixtures with all its ways: the libraries, a manual, a
// GDTF file, a common layout), or with the set-up assistant (output, fixtures, rig and director, step by step).
import AmadeusKit
import SwiftUI

struct NewSetItems: View {
    @Environment(AppModel.self) private var model
    @Environment(\.openWindow) private var openWindow
    var long = false   // in a menu of other things: say they make a set

    var body: some View {
        Button(long ? "New Empty Set…" : "Empty Set…", systemImage: "square.dashed") {
            model.section = .set
            model.askEmptySet = true
        }
        Button(long ? "New Set with the Assistant…" : "With the Set-Up Assistant…", systemImage: "wand.and.stars") {
            openWindow(id: "wizard")
        }
    }
}

/// Asks the new set's name, makes it (empty, with the current set's DMX output and safety) and opens Add Fixtures.
struct EmptySetPrompt: ViewModifier {
    @Environment(AppModel.self) private var model
    @State private var name = ""
    @State private var error: String?

    func body(content: Content) -> some View {
        @Bindable var model = model
        content
            .alert("New Empty Set", isPresented: $model.askEmptySet) {
                TextField("Name", text: $name)
                Button("Create") { create() }
                Button("Cancel", role: .cancel) { name = "" }
            } message: {
                Text("Your fixtures go in it next: Add Fixtures searches the libraries, reads a manual, imports a GDTF file or makes one from a common layout.")
            }
            .alert("Couldn’t Make the Set", isPresented: Binding(get: { error != nil }, set: { if !$0 { error = nil } })) {
            } message: { Text(error ?? "") }
    }

    private func create() {
        let set = WizardModel.safe(name)
        name = ""
        guard !set.isEmpty else { return }
        guard !model.sets.contains(where: { $0.name == set }) else { error = "A set called “\(set)” already exists."; return }
        Task {
            guard await model.ensureSetupService() else { error = "The engine's setup service did not start."; return }
            do {
                try await model.api.createSet(name: set)
                model.reloadSets()
                model.editingSet = set
                model.openAddFixtures = true
            } catch {
                self.error = error.localizedDescription
            }
        }
    }
}
