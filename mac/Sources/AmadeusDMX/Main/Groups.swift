// How bright each group of lights may get, set by eye on the rig the show plays (amadeus/rig/group_settings.py).
// Saved in the rig; a running show follows within a second. (The main character is chosen in the rig editor.)
import AmadeusKit
import SwiftUI

private let explanation = "Set by eye, on this rig: a group outshining the rest gets a ceiling. At 60 %, a light the show plays at 40 % stays at 40 %; one at 100 % plays at 60 %. Nothing else dims a group: not even the main character (chosen in the rig editor)."

struct GroupsButton: View {
    @Environment(AppModel.self) private var model
    @State private var open = false

    var body: some View {
        Button { open.toggle() } label: {
            Label("Groups", systemImage: "square.3.layers.3d")
        }
        .help("How bright each group of lights on this rig may get")
        .popover(isPresented: $open, arrowEdge: .bottom) { GroupsPanel().environment(model) }
        .disabled(model.workspace == nil || !model.setupReady || model.selectedRig.isEmpty)
    }
}

struct GroupsPanel: View {
    @Environment(AppModel.self) private var model
    @State private var groups: [LightGroup] = []
    @State private var loading = true
    @State private var problem: String?

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack {
                Text("Brightness per Group").font(.headline)
                Spacer()
                Text(model.selectedRig).font(.callout).foregroundStyle(.secondary)
            }
            if loading {
                ProgressView().frame(maxWidth: .infinity)
            } else if groups.isEmpty {
                Text(problem ?? "No lights are mounted on this rig yet.").foregroundStyle(.secondary)
            } else {
                ScrollView {
                    VStack(spacing: 8) {
                        ForEach($groups) { $g in GroupRow(group: $g, save: save) }
                    }
                }
                .frame(height: min(CGFloat(groups.count) * 66, 420))  // (a ScrollView alone collapses in a popover)
            }
            if let problem, !groups.isEmpty {
                Text(problem).font(.caption).foregroundStyle(.red)
            }
            Text(explanation).font(.callout).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
        }
        .padding(16)
        .frame(width: 420)
        .task { await load() }
    }

    private func load() async {
        loading = true
        defer { loading = false }
        do {
            groups = try await model.api.lightGroups(rig: model.selectedRig, set: model.selectedSet)
            problem = nil
        } catch {
            problem = error.localizedDescription
        }
    }

    private func save(_ g: LightGroup, lead: Bool?, max: Double?) {
        Task {
            do {
                try await model.api.setLightGroup(rig: model.selectedRig, set: model.selectedSet, name: g.name,
                                                  lead: lead, max: max)
                problem = nil
            } catch {
                problem = error.localizedDescription
            }
        }
    }
}

private struct GroupRow: View {
    @Binding var group: LightGroup
    let save: (LightGroup, Bool?, Double?) -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack(spacing: 8) {
                Text(group.name)
                if group.lead {
                    Text("main character").font(.caption).foregroundStyle(.secondary)
                        .help("Chosen in the rig editor (Main Character); it dims nothing else")
                }
                Text("\(group.ids.count) \(group.ids.count == 1 ? "fixture" : "fixtures")")
                    .font(.caption).foregroundStyle(.secondary)
                    .help(group.ids.joined(separator: ", "))
                Spacer()
                Text(group.max >= 0.995 ? "Full" : "\(Int((group.max * 100).rounded()))%")
                    .monospacedDigit()
                    .foregroundStyle(group.max < 0.995 ? .orange : .secondary)
                    .frame(width: 44, alignment: .trailing)
            }
            Slider(value: Binding(
                get: { group.max },
                set: { v in
                    let stepped = (v * 20).rounded() / 20
                    guard abs(stepped - group.max) > 0.001 else { return }
                    group.max = Swift.max(stepped, 0.05)
                    save(group, nil, group.max)
                }), in: 0.05...1)
                .controlSize(.small)
                .help("Maximum brightness of \(group.name): the show plays everything under it as it is")
        }
        .padding(8)
        .background(RoundedRectangle(cornerRadius: 8).fill(Color.secondary.opacity(0.06)))
    }
}
