// What's New: release-notes/whats-new.md (bundled in the app by build-app.sh), read for the window that shows what
// changed the first time the app starts after an update. Windows: AmadeusKit/WhatsNew.cs, the same rules.
import Foundation

public struct ReleaseNotes: Sendable {
    public struct Release: Sendable, Identifiable, Equatable {
        public let version: String
        /// The lines (markdown: **bold**, *italic*), still with their **Mac:** / **Windows:** labels.
        public let lines: [String]
        /// The `### Español` lines.
        public let spanish: [String]
        public var id: String { version }
        public var isUnreleased: Bool { version == ReleaseNotes.unreleased }
    }

    public static let unreleased = "Unreleased"
    public let releases: [Release]

    public init(releases: [Release]) { self.releases = releases }

    /// The `## version` parts of the file, in its order (newest first).
    public init(text: String) {
        var out: [Release] = []
        var version: String?, lines: [String] = [], spanish: [String] = [], inSpanish = false
        func close() {
            if let version { out.append(Release(version: version, lines: lines, spanish: spanish)) }
        }
        for raw in text.components(separatedBy: .newlines) {
            let line = raw.trimmingCharacters(in: .whitespaces)
            if line.hasPrefix("## ") {
                close()
                version = String(line.dropFirst(3)).trimmingCharacters(in: .whitespaces)
                lines = []; spanish = []; inSpanish = false
            } else if line.hasPrefix("### ") {
                inSpanish = line.dropFirst(4).trimmingCharacters(in: .whitespaces) == "Español"
            } else if line.hasPrefix("- "), version != nil {
                let item = String(line.dropFirst(2))
                if inSpanish { spanish.append(item) } else { lines.append(item) }
            }
        }
        close()
        releases = out
    }

    /// The app's own copy (nil when there is none: a development build run from the package).
    public static func bundled(_ bundle: Bundle = .main) -> ReleaseNotes? {
        let url = bundle.url(forResource: "whats-new", withExtension: "md")
            ?? URL(fileURLWithPath: #filePath)  // swift run: the repository's own
                .deletingLastPathComponent().appendingPathComponent("../../../release-notes/whats-new.md").standardizedFileURL
        guard let text = try? String(contentsOf: url, encoding: .utf8) else { return nil }
        return ReleaseNotes(text: text)
    }

    // MARK: which

    /// What a person who last saw `seen` hasn't seen yet, up to the version that runs: the newest first.
    /// Nothing for a development build (its version has no part), nor `Unreleased`.
    public func unseen(after seen: String?, upTo current: String) -> [Release] {
        releases.filter { r in
            !r.isUnreleased && Self.compare(r.version, current) != .orderedDescending
                && (seen.map { Self.compare(r.version, $0) == .orderedDescending } ?? true)
        }
    }

    /// For Help › What's New: the version that runs and the ones before it; a development build gets them all.
    public func upTo(_ current: String) -> [Release] {
        guard releases.contains(where: { $0.version == current }) else { return releases }
        return releases.filter { !$0.isUnreleased && Self.compare($0.version, current) != .orderedDescending }
    }

    /// Versions by their numbers ("1.10.0" after "1.9.3"); a pre-release ("1.2.0-beta.1") before its release.
    public static func compare(_ a: String, _ b: String) -> ComparisonResult {
        func split(_ v: String) -> ([Int], Bool) {
            let (core, pre) = v.firstIndex(of: "-").map { (v[..<$0], true) } ?? (v[...], false)
            return (core.split(separator: ".").map { Int($0) ?? 0 }, pre)
        }
        let (x, xp) = split(a), (y, yp) = split(b)
        for i in 0..<max(x.count, y.count) {
            let p = i < x.count ? x[i] : 0, q = i < y.count ? y[i] : 0
            if p != q { return p < q ? .orderedAscending : .orderedDescending }
        }
        if xp != yp { return xp ? .orderedAscending : .orderedDescending }
        return .orderedSame
    }

    // MARK: the lines one system shows

    public enum Platform: String, Sendable { case mac = "Mac", windows = "Windows" }

    /// The lines for `platform`: a line labelled for the other system left out, this system's label taken off.
    public static func lines(_ items: [String], for platform: Platform) -> [String] {
        let other: Platform = platform == .mac ? .windows : .mac
        return items.compactMap { line in
            if line.hasPrefix("**\(other.rawValue):**") { return nil }
            let own = "**\(platform.rawValue):**"
            guard line.hasPrefix(own) else { return line }
            let rest = line.dropFirst(own.count).trimmingCharacters(in: .whitespaces)
            return rest.prefix(1).uppercased() + rest.dropFirst()
        }
    }
}

/// When the window comes up by itself: once per update, never on a first start (nothing changed for a new user).
public enum WhatsNewLaunch {
    public static let seenKey = "whatsNewSeen"

    /// The releases to show now (newest first), and remembers the version as seen. `isNewUser`: the app never ran
    /// here before. Someone who never saw the window (updated from before it existed) gets this version's part only.
    /// Development builds (0.x, pre-releases) are never remembered: the release after one is still news.
    /// `-whatsNew YES` shows the version that runs whatever was seen (screenshots, testing).
    public static func releasesToShow(_ notes: ReleaseNotes, version: String, platform: ReleaseNotes.Platform = .mac,
                                      defaults: UserDefaults = .standard, isNewUser: Bool) -> [ReleaseNotes.Release] {
        if defaults.bool(forKey: "whatsNew") { return Array(notes.upTo(version).prefix(1)) }
        let seen = defaults.string(forKey: seenKey)
        if !version.contains("-") && !version.hasPrefix("0.") { defaults.set(version, forKey: seenKey) }
        if seen == nil && isNewUser { return [] }
        let unseen = notes.unseen(after: seen, upTo: version).filter { seen != nil || $0.version == version }
        return unseen.filter { !ReleaseNotes.lines($0.lines, for: platform).isEmpty }
    }
}
