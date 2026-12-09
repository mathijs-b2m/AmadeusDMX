// Linked fixtures (amadeus/rig/links.py): one physical light in several sets. Bringing lights in from another set,
// combining sets into one, and linking lights that were copied between sets by hand.
import AmadeusKit
import SwiftUI

/// Lights of another set brought into this one: the same lights (linked, the default) or copies.
struct CopyInSheet: View {
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    let target: String
    var onDone: () -> Void
    @State private var source = ""
    @State private var picked = Set<String>()
    @State private var same = true
    @State private var busy = false
    @State private var error: String?

    private var sources: [String] { model.sets.filter { !$0.isExample && $0.name != target }.map(\.name) }
    private var fixtures: [RigFile.Fixture] { model.workspace?.loadSet(source)?.fixtures ?? [] }
    /// Lights already in the target (linked), and names it has.
    private var inTarget: (links: Set<String>, ids: Set<String>) {
        let fx = model.workspace?.loadSet(target)?.fixtures ?? []
        return (Set(fx.compactMap(\.link)), Set(fx.map(\.id)))
    }

    var body: some View {
        let have = inTarget
        VStack(alignment: .leading, spacing: 14) {
            Text("Add Lights from Another Set").font(.title2.weight(.semibold))
            Picker("From", selection: $source) {
                ForEach(sources, id: \.self) { Text($0).tag($0) }
            }
            .onChange(of: source) { picked = [] }
            List(fixtures, selection: $picked) { f in
                let here = f.link.map { have.links.contains($0) } ?? false
                HStack {
                    Text(f.id).font(.body.monospaced()).frame(width: 110, alignment: .leading)
                    Text(f.address.map { "\(f.universe ?? 1).\(String(format: "%03d", $0))" } ?? "no address")
                        .monospacedDigit().foregroundStyle(.secondary).frame(width: 80, alignment: .leading)
                    Text(f.model).foregroundStyle(.secondary)
                    Spacer()
                    if here {
                        Text("in \(target) already").font(.caption).foregroundStyle(.secondary)
                    } else if same && have.ids.contains(f.id) {
                        Text("name taken in \(target)").font(.caption).foregroundStyle(.orange)
                    }
                }
                .tag(f.id)
                .selectionDisabled(here)
            }
            .frame(minHeight: 220)
            Picker("Add them as", selection: $same) {
                Text("The same lights (linked)").tag(true)
                Text("Separate copies").tag(false)
            }
            .pickerStyle(.radioGroup)
            Text(same ? "One physical light in both sets: the same name and address; change it in one set and it changes in the other, and it hangs in one place on a rig both are on."
                      : "Lights of their own: changes stay in each set. A name that's taken gets a number.")
                .font(.callout).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            if let error { Label(error, systemImage: "exclamationmark.triangle.fill").foregroundStyle(.red).font(.callout) }
            HStack {
                Spacer()
                Button("Cancel") { dismiss() }.keyboardShortcut(.cancelAction)
                Button(picked.isEmpty ? "Add" : "Add \(picked.count)") { Task { await add() } }
                    .buttonStyle(.borderedProminent).keyboardShortcut(.defaultAction)
                    .disabled(picked.isEmpty || busy)
            }
        }
        .padding(22)
        .frame(width: 560, height: 560)
        .onAppear { if source.isEmpty { source = sources.first ?? "" } }
    }

    private func add() async {
        busy = true
        defer { busy = false }
        do {
            guard await model.ensureSetupService() else { throw SetupAPIError.notRunning }
            let r = try await model.api.copyIn(Array(picked), from: source, into: target, linked: same)
            model.reloadSets()
            if r.added.isEmpty { error = r.skipped.joined(separator: "\n"); return }
            if !r.skipped.isEmpty { error = r.skipped.joined(separator: "\n") }
            onDone()
            if r.skipped.isEmpty { dismiss() }
        } catch { self.error = error.localizedDescription }
    }
}

/// Several sets made into one: the same lights, linked, hung where they were on every rig they hang on.
struct CombineSheet: View {
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    @State var base: String
    @State private var others = Set<String>()
    @State private var name = ""
    @State private var named = false   // typed by hand: no longer follows the picked sets
    @State private var plan: CombinePlan?
    @State private var notSame = Set<String>()   // names that are a different light in each set after all
    @State private var keepWhere = Set<String>()   // overlapping lights left where they are ("set/id")
    @State private var busy = false
    @State private var error: String?

    private var mine: [String] { model.sets.filter { !$0.isExample }.map(\.name) }
    private var same: [String]? { plan.map { p in p.candidates.filter { !notSame.contains($0) } } }

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text("Combine Sets").font(.title2.weight(.semibold))
            Text("One set of the lights of several: the same lights, linked to the sets they come from. It hangs where they hang, on every rig they're on.")
                .foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            Form {
                Picker("Base set", selection: $base) { ForEach(mine, id: \.self) { Text($0).tag($0) } }
                    .help("Its DMX output, safety and decision model; the others add the universes it doesn't send")
                LabeledContent("With") {
                    VStack(alignment: .leading) {
                        ForEach(mine.filter { $0 != base }, id: \.self) { s in
                            Toggle(s, isOn: Binding(get: { others.contains(s) }, set: { v in if v { others.insert(s) } else { others.remove(s) } }))
                        }
                    }
                }
                TextField("Name", text: Binding(get: { name }, set: { name = $0; named = true }))
            }
            .formStyle(.grouped)
            .frame(height: 170 + CGFloat(max(0, mine.count - 2)) * 22)
            if let plan {
                if !plan.candidates.isEmpty {
                    Text("In more than one of them (same name and model): the same light?").font(.headline)
                    ScrollView(.horizontal) {
                        HStack {
                            ForEach(plan.candidates, id: \.self) { id in
                                Toggle(id, isOn: Binding(get: { !notSame.contains(id) }, set: { v in if v { notSame.remove(id) } else { notSame.insert(id) } }))
                                    .toggleStyle(.button)
                                    .help("On: one light, in each set. Off: different lights; the second comes in renamed")
                            }
                        }
                    }
                }
                Table(plan.fixtures) {
                    TableColumn("Set", value: \.set).width(90)
                    TableColumn("Name") { r in Text(r.newID.map { "\(r.id) → \($0)" } ?? r.id).font(.body.monospaced()) }.width(110)
                    TableColumn("Patch") { r in Text(patch(r.universe, r.address, r.end)).monospacedDigit() }.width(90)
                    TableColumn("") { r in status(r) }
                }
                .frame(minHeight: 200)
                if plan.fixtures.contains(where: { $0.suggest != nil }) {
                    Text("Moving a light changes its address in its own set too: it is the same light. Set it on the fixture afterwards.")
                        .font(.callout).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
                }
            } else {
                Spacer()
            }
            if let error { Label(error, systemImage: "exclamationmark.triangle.fill").foregroundStyle(.red).font(.callout) }
            HStack {
                if busy { ProgressView().controlSize(.small) }
                Spacer()
                Button("Cancel") { dismiss() }.keyboardShortcut(.cancelAction)
                Button("Combine") { Task { await make() } }
                    .buttonStyle(.borderedProminent).keyboardShortcut(.defaultAction)
                    .disabled(others.isEmpty || name.isEmpty || plan == nil || busy)
            }
        }
        .padding(22)
        .frame(width: 680, height: 720)
        .task(id: [base, others.sorted().joined(separator: ","), notSame.sorted().joined(separator: ",")].joined(separator: "|")) {
            if !named { name = ([base] + others.sorted()).joined(separator: "+") }
            await preview()
        }
    }

    private func patch(_ u: Int, _ a: Int?, _ end: Int?) -> String {
        guard let a else { return "no address" }
        return "\(u).\(String(format: "%03d", a))" + (end.map { "–\(String(format: "%03d", $0))" } ?? "")
    }

    @ViewBuilder
    private func status(_ r: CombinePlan.Row) -> some View {
        if let s = r.sameAs {
            Label("same light as in \(s)", systemImage: "link").foregroundStyle(.secondary)
        } else if let c = r.clashWith, let to = r.suggest {
            Toggle(isOn: Binding(get: { !keepWhere.contains(r.key) }, set: { v in if v { keepWhere.remove(r.key) } else { keepWhere.insert(r.key) } })) {
                Text("overlaps \(c): move to \(patch(to.universe, to.address, nil))").foregroundStyle(.orange)
            }
        } else if let c = r.clashWith {
            Label("overlaps \(c)", systemImage: "exclamationmark.triangle.fill").foregroundStyle(.orange)
        } else if r.newID != nil {
            Text("a different light: renamed, a copy").foregroundStyle(.secondary)
        } else if r.linked {
            Label("linked", systemImage: "link").foregroundStyle(.secondary)
        }
    }

    private func preview() async {
        guard !others.isEmpty else { plan = nil; return }
        busy = true
        defer { busy = false }
        do {
            guard await model.ensureSetupService() else { throw SetupAPIError.notRunning }
            var p = try await model.api.combinePreview(base: base, others: Array(others), same: nil)
            if !notSame.isEmpty {  // the same lights but these: asked again, with them as different lights
                p = try await model.api.combinePreview(base: base, others: Array(others), same: p.candidates.filter { !notSame.contains($0) })
            }
            plan = p
            error = nil
        } catch { self.error = error.localizedDescription }
    }

    private func make() async {
        guard let plan else { return }
        busy = true
        defer { busy = false }
        var moves: [String: CombinePlan.Spot] = [:]
        for r in plan.fixtures where r.sameAs == nil && r.newID == nil && !keepWhere.contains(r.key) {
            if let to = r.suggest { moves[r.key] = to }
        }
        do {
            let r = try await model.api.combine(name: name, base: base, others: Array(others), same: same, moves: moves)
            model.reloadSets()
            model.editingSet = r.name
            dismiss()
        } catch { self.error = error.localizedDescription }
    }
}

/// Lights copied between sets by hand before links existed (same name and model), grouped by the sets they are
/// in: linked into one light each, with the values of the set picked as right.
struct DuplicatesSheet: View {
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    @State private var found: [DuplicateLight]?
    @State private var truth: [String: String] = [:]   // per group of sets: the one whose addresses are right
    @State private var open = Set<String>()
    @State private var busy = false
    @State private var error: String?

    struct Batch: Identifiable {
        var sets: [String]
        var lights: [DuplicateLight]
        var id: String { sets.joined(separator: "+") }
        var differing: Int { lights.filter { !$0.differs.isEmpty }.count }
    }

    private var batches: [Batch] {
        var by: [String: Batch] = [:]
        for d in found ?? [] {
            let sets = d.members.map(\.set).sorted()
            by[sets.joined(separator: "+"), default: Batch(sets: sets, lights: [])].lights.append(d)
        }
        return by.values.sorted { ($0.lights.count, $0.id) > ($1.lights.count, $1.id) }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text("Lights Copied Between Sets").font(.title2.weight(.semibold))
            Text("The same name and model in several sets, not linked: probably the same lights. Link them, and pick the set whose addresses are the ones on the fixtures.")
                .foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            if let found, found.isEmpty {
                ContentUnavailableView("Nothing Copied", systemImage: "checkmark.circle",
                                       description: Text("Every light that is in several sets is linked."))
            } else if found != nil {
                List(batches) { b in
                    VStack(alignment: .leading, spacing: 6) {
                        HStack {
                            Text(b.sets.joined(separator: " + ")).font(.headline)
                            Text("\(b.lights.count) lights").foregroundStyle(.secondary)
                            if b.differing > 0 {
                                Text("\(b.differing) differ").font(.caption).foregroundStyle(.orange)
                            }
                            Spacer()
                            Button("Link All") { Task { await join(b) } }.disabled(busy)
                        }
                        Picker("Right values from", selection: Binding(get: { truth[b.id] ?? b.sets[0] }, set: { truth[b.id] = $0 })) {
                            ForEach(b.sets, id: \.self) { Text($0).tag($0) }
                        }
                        .pickerStyle(.segmented)
                        DisclosureGroup(isExpanded: Binding(get: { open.contains(b.id) }, set: { v in if v { open.insert(b.id) } else { open.remove(b.id) } })) {
                            ForEach(b.lights) { d in
                                HStack {
                                    Text(d.id).font(.body.monospaced()).frame(width: 110, alignment: .leading)
                                    Text(d.members.map { m in "\(m.set) \(m.address.map { "\(m.universe ?? 1).\(String(format: "%03d", $0))" } ?? "–")" }
                                        .joined(separator: " · "))
                                        .font(.caption.monospacedDigit()).foregroundStyle(d.differs.isEmpty ? Color.secondary : Color.orange)
                                }
                            }
                        } label: {
                            Text(b.lights.prefix(6).map(\.id).joined(separator: ", ") + (b.lights.count > 6 ? ", …" : ""))
                                .font(.caption).foregroundStyle(.secondary)
                        }
                    }
                    .padding(.vertical, 4)
                }
            } else {
                ProgressView().frame(maxWidth: .infinity, maxHeight: .infinity)
            }
            if let error { Label(error, systemImage: "exclamationmark.triangle.fill").foregroundStyle(.red).font(.callout) }
            HStack {
                if busy { ProgressView().controlSize(.small) }
                Spacer()
                Button("Done") { dismiss() }.keyboardShortcut(.defaultAction)
            }
        }
        .padding(22)
        .frame(width: 660, height: 580)
        .task { await reload() }
    }

    private func reload() async {
        do {
            guard await model.ensureSetupService() else { throw SetupAPIError.notRunning }
            found = try await model.api.duplicates()
        } catch { self.error = error.localizedDescription }
    }

    private func join(_ b: Batch) async {
        busy = true
        defer { busy = false }
        do {
            try await model.api.join(b.lights.map(\.id), sets: b.sets, truth: truth[b.id] ?? b.sets[0])
            model.reloadSets()
            await reload()
        } catch { self.error = error.localizedDescription }
    }
}
