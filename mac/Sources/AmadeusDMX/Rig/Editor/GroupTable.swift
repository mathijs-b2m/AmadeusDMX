// The groups the show plays the lights in (amadeus/rig/group_settings.py light_groups), as the rig is now in the
// editor, saved or not: each group, automatic or made by hand, why its lights are together, and its fixtures.
// Drag fixtures onto another group, onto New Group, or back to Automatic; every move is a change of the editor (undo,
// Save) through the fixtures' `group` field.
import AmadeusKit
import AppKit
import SwiftUI

private let explanation = "Automatic groups come from where the lights stand: heads in a row at one depth and height, up a tower, round a ring; other lights by kind. Drag fixtures to another group, or right-click one, to change them: an automatic group they join becomes a group by hand. Double-click a name to rename it. Click a group to see it on the stage."

struct GroupTable: View {
    @Environment(AppModel.self) private var model
    @Bindable var editor: RigEditorModel
    @State private var renaming: String?
    @State private var draft = ""
    @State private var target: String?  // the group (or zone) a drag is over
    @FocusState private var typing: Bool

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 10) {
                if editor.setName.isEmpty {
                    Text("The rig alone: choose a set under “Showing” to see the groups its lights play in.")
                        .foregroundStyle(.secondary)
                } else if editor.lightGroups.isEmpty {
                    Text(editor.groupsProblem ?? "No lights are mounted on this rig yet.").foregroundStyle(.secondary)
                } else {
                    ForEach(editor.lightGroups) { g in card(g) }
                    HStack(spacing: 8) {
                        zone("New Group", icon: "plus.rectangle.on.rectangle", key: "+new") { editor.newGroup($0) }
                        zone("Automatic", icon: "wand.and.stars", key: "+auto") { editor.ungroup($0) }
                    }
                    if let p = editor.groupsProblem { Text(p).font(.caption).foregroundStyle(.red) }
                }
                Text(explanation).font(.callout).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            }
            .padding(12)
        }
        .task(id: editor.doc) {  // the groups again after every change (a moment after the last one)
            try? await Task.sleep(for: .milliseconds(200))
            guard !Task.isCancelled else { return }
            await editor.loadGroups(model)
        }
        .onDisappear { editor.hover(fixture: nil) }
    }

    // MARK: - a group

    private func card(_ g: LightGroup) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack(spacing: 6) {
                if renaming == g.name {
                    TextField("Name", text: $draft)
                        .textFieldStyle(.roundedBorder)
                        .focused($typing)
                        .onSubmit { commitRename(g) }
                        .onExitCommand { renaming = nil }
                        .onChange(of: typing) { was, now in if was && !now { commitRename(g) } }
                } else {
                    Text(g.name).font(.headline)
                        .onTapGesture(count: 2) { startRename(g) }
                        .help("Double-click to rename")
                }
                Text(g.auto ? "Automatic" : "By hand")
                    .font(.caption2.weight(.medium))
                    .padding(.horizontal, 6).padding(.vertical, 2)
                    .background(Capsule().fill(g.auto ? Color.secondary.opacity(0.15) : Color.accentColor.opacity(0.2)))
                    .foregroundStyle(g.auto ? Color.secondary : Color.accentColor)
                if g.lead { Image(systemName: "star.fill").foregroundStyle(.yellow).help("The main character") }
                if g.max < 0.995 {
                    Text("max \(Int((g.max * 100).rounded()))%").font(.caption).foregroundStyle(.orange)
                        .help("Its maximum brightness (Groups, next to the Brightness Limiter)")
                }
                Spacer()
                Text("\(g.ids.count)").font(.caption).foregroundStyle(.secondary).monospacedDigit()
                Menu {
                    Button("Select on Stage") { editor.select(fixtures: g.ids) }
                    Button("Rename…") { startRename(g) }
                    Divider()
                    if g.auto {
                        Button("Keep as a Group by Hand") { editor.setGroup(Set(g.ids), g.name) }
                    } else {
                        Button("Back to Automatic") { editor.setGroup(Set(g.ids), nil) }
                    }
                } label: {
                    Image(systemName: "ellipsis.circle")
                }
                .menuStyle(.borderlessButton)
                .menuIndicator(.hidden)
                .fixedSize()
            }
            Text(g.how).font(.caption).foregroundStyle(.secondary)
            FlowLayout(spacing: 4) {
                ForEach(g.ids, id: \.self) { id in chip(id) }
            }
        }
        .padding(10)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(RoundedRectangle(cornerRadius: 8)
            .fill(target == g.name ? Color.accentColor.opacity(0.16) : Color.secondary.opacity(0.07)))
        .overlay(RoundedRectangle(cornerRadius: 8).stroke(target == g.name ? Color.accentColor : .clear, lineWidth: 2))
        .contentShape(Rectangle())
        .onTapGesture { editor.select(fixtures: g.ids) }
        .dropDestination(for: String.self) { items, _ in
            editor.regroup(ids(items), into: g)
            return true
        } isTargeted: { on in
            if on { target = g.name } else if target == g.name { target = nil }
        }
    }

    private func chip(_ id: String) -> some View {
        let selected = editor.selectedFixtures.contains(id)
        let key = editor.doc.fixtures.first { $0.id == id }?.key
        let model = key.flatMap { editor.definition($0) }.map { "\($0.manufacturer) \($0.model)" } ?? ""
        return Text(id)
            .font(.callout)
            .lineLimit(1)
            .padding(.horizontal, 7).padding(.vertical, 3)
            .background(Capsule().fill(selected ? Color.accentColor : Color.secondary.opacity(0.16)))
            .foregroundStyle(selected ? Color.white : Color.primary)
            .help(model.isEmpty ? id : "\(id): \(model). Drag to another group; ⌘-click to select more")
            .onHover { editor.hover(fixture: $0 ? id : nil) }
            .onTapGesture {
                if NSEvent.modifierFlags.contains(.command) {
                    var picked = editor.selectedFixtures
                    if picked.contains(id) {
                        picked.remove(id)
                        editor.select(fixtures: picked.sorted())
                    } else {
                        editor.select(fixtures: [id] + picked.sorted())
                    }
                } else {
                    editor.select(fixtures: [id])
                }
            }
            .contextMenu { moveMenu(id) }
            .draggable(drag(id)) {
                Text(dragCount(id) > 1 ? "\(dragCount(id)) fixtures" : id)
                    .padding(.horizontal, 8).padding(.vertical, 4)
                    .background(Capsule().fill(Color.accentColor))
                    .foregroundStyle(.white)
            }
    }

    /// Right-click on a fixture: the same moves as dragging, for the fixture (or the selection it is part of).
    @ViewBuilder private func moveMenu(_ id: String) -> some View {
        let ids = Set(drag(id).split(separator: "\n").map(String.init))
        let from = editor.lightGroups.first { $0.ids.contains(id) }
        Menu(ids.count > 1 ? "Move \(ids.count) Fixtures To" : "Move To") {
            ForEach(editor.lightGroups.filter { $0.heads == from?.heads && $0.name != from?.name }) { g in
                Button(g.name) { editor.regroup(ids, into: g) }
            }
        }
        Button("New Group") { editor.newGroup(ids) }
        Button("Back to Automatic") { editor.ungroup(ids) }
            .disabled(!ids.contains { editor.doc.group($0) != nil })
        Divider()
        Button("Select on Stage") { editor.select(fixtures: ids.sorted()) }
    }

    // MARK: - the drop zones under the groups

    private func zone(_ title: String, icon: String, key: String, drop: @escaping (Set<String>) -> Void) -> some View {
        Label(title, systemImage: icon)
            .font(.callout)
            .foregroundStyle(target == key ? Color.accentColor : .secondary)
            .frame(maxWidth: .infinity, minHeight: 44)
            .background(RoundedRectangle(cornerRadius: 8).fill(target == key ? Color.accentColor.opacity(0.16) : .clear))
            .overlay(RoundedRectangle(cornerRadius: 8)
                .strokeBorder(target == key ? Color.accentColor : Color.secondary.opacity(0.4),
                              style: StrokeStyle(lineWidth: 1.5, dash: [5, 4])))
            .help(key == "+new" ? "Drop fixtures here to make a group of their own"
                                : "Drop fixtures here to let the show group them by where they stand")
            .dropDestination(for: String.self) { items, _ in
                let picked = ids(items)
                if !picked.isEmpty { drop(picked) }
                return true
            } isTargeted: { on in
                if on { target = key } else if target == key { target = nil }
            }
    }

    // MARK: - helpers

    /// What a chip carries: the whole selection when the chip is part of it, else the chip alone.
    private func drag(_ id: String) -> String {
        let picked = editor.selectedFixtures
        return picked.contains(id) && picked.count > 1 ? picked.sorted().joined(separator: "\n") : id
    }

    private func dragCount(_ id: String) -> Int {
        let picked = editor.selectedFixtures
        return picked.contains(id) ? picked.count : 1
    }

    /// The fixtures a drop carries (only this set's: text dragged in from elsewhere is no fixture).
    private func ids(_ items: [String]) -> Set<String> {
        let here = Set(editor.doc.fixtures.map(\.id))
        return Set(items.flatMap { $0.split(separator: "\n").map(String.init) }).intersection(here)
    }

    private func startRename(_ g: LightGroup) {
        draft = g.name
        renaming = g.name
        typing = true
    }

    private func commitRename(_ g: LightGroup) {
        guard renaming == g.name else { return }
        renaming = nil
        editor.renameGroup(g, to: draft)
    }
}

/// Chips left to right, wrapping onto the next line.
struct FlowLayout: Layout {
    var spacing: CGFloat = 4

    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        let rows = arrange(proposal.width ?? .infinity, subviews)
        return CGSize(width: rows.map(\.width).max() ?? 0, height: rows.last.map { $0.y + $0.height } ?? 0)
    }

    func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
        for row in arrange(bounds.width, subviews) {
            var x = bounds.minX
            for i in row.items {
                let size = subviews[i].sizeThatFits(.unspecified)
                subviews[i].place(at: CGPoint(x: x, y: bounds.minY + row.y), proposal: ProposedViewSize(size))
                x += size.width + spacing
            }
        }
    }

    private struct Row { var items: [Int] = []; var width: CGFloat = 0; var y: CGFloat = 0; var height: CGFloat = 0 }

    private func arrange(_ width: CGFloat, _ subviews: Subviews) -> [Row] {
        var rows = [Row()]
        for (i, v) in subviews.enumerated() {
            let size = v.sizeThatFits(.unspecified)
            if !rows[rows.count - 1].items.isEmpty, rows[rows.count - 1].width + spacing + size.width > width {
                let last = rows[rows.count - 1]
                rows.append(Row(y: last.y + last.height + spacing))
            }
            var r = rows[rows.count - 1]
            r.width += (r.items.isEmpty ? 0 : spacing) + size.width
            r.height = max(r.height, size.height)
            r.items.append(i)
            rows[rows.count - 1] = r
        }
        return rows
    }
}
