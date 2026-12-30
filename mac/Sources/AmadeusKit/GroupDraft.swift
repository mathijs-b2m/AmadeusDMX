// The name in the rig editor's Group field while it is being typed. The field outlives a selection: SwiftUI keeps it
// when another fixture is picked, and tells it about the new fixture's group before it tells it about the new fixture.
import Foundation

public struct GroupDraft: Equatable, Sendable {
    /// What the field shows.
    public var text = ""
    /// The fixtures it was filled in for.
    public private(set) var ids: Set<String> = []
    private var filled = ""  // what the field showed before anything was typed

    public init() {}

    /// Something was typed that isn't kept yet.
    public var edited: Bool { text.trimmingCharacters(in: .whitespaces) != filled }

    /// The field for these fixtures and the group they share ("" automatic, nil when they differ).
    public mutating func load(_ ids: Set<String>, group: String?) {
        self.ids = ids
        filled = group ?? ""
        text = filled
    }

    /// The selected fixtures' group changed. Ignored while the field still belongs to the fixtures picked before
    /// (their group didn't change), and while a name is being typed.
    public mutating func follow(_ ids: Set<String>, group: String?) {
        guard ids == self.ids, !edited else { return }
        load(ids, group: group)
    }

    /// What to keep: the typed name and the fixtures it was typed for. Nil when nothing was typed.
    public mutating func commit() -> (ids: Set<String>, name: String)? {
        guard !ids.isEmpty, edited else { return nil }
        filled = text.trimmingCharacters(in: .whitespaces)
        return (ids, filled)
    }
}
