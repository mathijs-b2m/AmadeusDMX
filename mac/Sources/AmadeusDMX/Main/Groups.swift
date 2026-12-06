// Groups of lights, set by eye on the rig the show plays (amadeus/rig/group_settings.py): which head group is the
// main character, and how bright each group may get. Saved in the rig; a running show follows within a second.
import AmadeusKit
import SwiftUI

private let explanation = "Set by eye, on the rig: a group outshining the rest gets a ceiling. At 60 %, a light the show plays at 40 % stays at 40 %; one at 100 % plays at 60 %. A main character is a group of heads the show is told around: the calm parts are theirs, they lead build-ups and grooves, and they play to the camera. Give heads a group of their own in the rig editor to mark just them."

struct GroupsButton: View {
    @Environment(AppModel.self) private var model
    @State private var open = false

    var body: some View {
        Button { open.toggle() } label: {
            Label("Groups", systemImage: "square.3.layers.3d")
        }
        .help("Groups of lights on this rig: main character and maximum brightness")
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
                Text("Groups").font(.headline)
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
                .frame(maxHeight: 420)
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
                if group.heads {
                    Button {
                        group.lead.toggle()
                        save(group, group.lead, nil)
                    } label: {
                        Image(systemName: group.lead ? "star.fill" : "star")
                            .foregroundStyle(group.lead ? .yellow : .secondary)
                    }
                    .buttonStyle(.borderless)
                    .help(group.lead ? "The main character: click to make it an ordinary group again"
                                     : "Make these heads the show's main character (from the next track)")
                } else {
                    Image(systemName: "star").hidden()
                }
                Text(group.name).fontWeight(group.lead ? .semibold : .regular)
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
        .background(RoundedRectangle(cornerRadius: 8).fill(group.lead ? Color.yellow.opacity(0.08) : Color.secondary.opacity(0.06)))
    }
}
