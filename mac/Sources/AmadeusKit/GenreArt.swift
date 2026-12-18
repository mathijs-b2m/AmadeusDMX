// The genre's artwork behind the track card: artwork/genres/<genre>/*.jpg (bundled by build-app.sh, added with
// tools/artwork.py). A genre holds any number of pictures; a track always gets the same one of them.
import Foundation

public enum GenreArt {
    /// The artwork folder: the app's own copy, or the repository's in a development build run from the package.
    public static func folder(_ bundle: Bundle = .main) -> URL? {
        if let url = bundle.url(forResource: "artwork", withExtension: nil) { return url }
        let repo = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
            .appendingPathComponent("../../../artwork").standardizedFileURL
        return FileManager.default.fileExists(atPath: repo.path) ? repo : nil
    }

    /// The deck whose track the card shows: the one playing, the loudest of those playing (nil: none plays).
    public static func active(_ decks: [DeckInfo]) -> DeckInfo? {
        decks.filter(\.play).max { $0.vol < $1.vol }
    }

    /// The deck the banner shows: the one playing (the loudest of those), else the one it showed last while that is
    /// still loaded (paused between tracks), else the loudest loaded one (nil: no deck has a track).
    public static func shown(_ decks: [DeckInfo], last: Int?) -> DeckInfo? {
        if let d = active(decks) { return d }
        let loaded = decks.filter { !$0.track.isEmpty }
        return loaded.first { $0.deck == last } ?? loaded.max { $0.vol < $1.vol }
    }

    /// The picture for `track` among a genre's (sorted by name), the same every time: picked by the title's hash.
    public static func pick(_ pictures: [URL], track: String) -> URL? {
        guard !pictures.isEmpty else { return nil }
        let sorted = pictures.sorted { $0.lastPathComponent < $1.lastPathComponent }
        return sorted[Int(fnv1a(track) % UInt32(sorted.count))]
    }

    /// A genre's pictures in `folder`.
    public static func pictures(_ genre: String, in folder: URL) -> [URL] {
        let dir = folder.appendingPathComponent("genres").appendingPathComponent(genre)
        let names = (try? FileManager.default.contentsOfDirectory(atPath: dir.path)) ?? []
        return names.filter { ["jpg", "jpeg", "png"].contains(($0 as NSString).pathExtension.lowercased()) }
            .map { dir.appendingPathComponent($0) }
    }

    /// The picture behind the card for this track (nil: its genre has none).
    public static func picture(genre: String?, track: String, folder: URL? = folder()) -> URL? {
        guard let genre, !genre.isEmpty, let folder else { return nil }
        return pick(pictures(genre, in: folder), track: track)
    }

    /// "Artist - Title" as its two lines for the banner (a hyphen, en or em dash between spaces; none: the whole
    /// name is the title).
    public static func titleParts(_ track: String) -> (artist: String, title: String) {
        let found = [" - ", " – ", " — "].compactMap { track.range(of: $0) }.min { $0.lowerBound < $1.lowerBound }
        guard let r = found else { return ("", track) }
        return (String(track[..<r.lowerBound]), String(track[r.upperBound...]))
    }

    /// Every preparation step done (or not needed): the card folds the chips into one mark.
    public static func ready(_ states: [String?]) -> Bool {
        !states.isEmpty && states.allSatisfy { $0 == "done" || $0 == "n/a" }
    }

    /// The genre as the banner writes it, large: "Hip-Hop", "R&B", "Drum & Bass"; the rest with a capital.
    public static func title(_ genre: String) -> String {
        let special = ["hiphop": "Hip-Hop", "rnb": "R&B", "dnb": "Drum & Bass", "edm": "EDM"]
        return special[genre] ?? genre.prefix(1).uppercased() + genre.dropFirst()
    }

    /// FNV-1a over the title's UTF-8: the same number on the Mac and on Windows (GenreArt.cs).
    public static func fnv1a(_ text: String) -> UInt32 {
        var h: UInt32 = 2_166_136_261
        for b in text.utf8 { h = (h ^ UInt32(b)) &* 16_777_619 }
        return h
    }
}
