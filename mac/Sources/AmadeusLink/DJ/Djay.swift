// djay Pro on the DJ laptop: what its window says, read through the macOS Accessibility API, like VoiceOver
// would (a port of amadeus/show/sources/djay.py: the same labels, the same playhead, the same library lookup).
//
// Amadeus Link only reads: whether it may (AXIsProcessTrusted), djay's window, and the text of its deck controls.
// It never clicks, types or changes anything. A deck on SYNC is marked so; the lighting computer reads the
// exact beat from Ableton Link itself. Tracks djay streams (Spotify) have no file here: they stay dark over Link.
import AppKit
import ApplicationServices
import Foundation
import SQLite3

final class Djay: DJReader, @unchecked Sendable {
    let app = "djay Pro"
    static let bundle = "com.algoriddim.djay"
    static let library = FileManager.default.homeDirectoryForCurrentUser
        .appending(path: "Music/djay/djay Media Library.djayMediaLibrary/MediaLibrary.db")

    private let lock = NSLock()
    private var running = true
    private var controls = Controls()
    private var heads: [Int: Playhead] = [:]
    private var info: [Int: (title: String, artist: String, file: String, length: Double, vol: Double?, bpm: Double, sync: Bool, stream: StreamedTrack?)] = [:]
    private var xfader = 0.5
    private var trusted = false
    private var found = false
    private var streamed: Set<Int> = []
    private let resolver = Resolver()
    private let tracks: DjayLibrary
    private let streamsKnown = DjayStreams(path: Djay.library)

    init() {
        tracks = DjayLibrary(path: Self.library)
        trusted = AXIsProcessTrustedWithOptions([kAXTrustedCheckOptionPrompt.takeUnretainedValue() as String: true] as CFDictionary)
        tracks.read()
        resolver.add(tracks.folders)
        Thread.detachNewThread { [weak self] in self?.scanLoop() }
        let t = Thread { [weak self] in self?.readLoop() }
        t.qualityOfService = .userInteractive
        t.start()
    }

    var note: String {
        lock.lock(); defer { lock.unlock() }
        if !trusted { return "Amadeus Link may not read djay's window yet: System Settings › Privacy & Security › Accessibility, switch on Amadeus Link." }
        if !found { return "Waiting for djay Pro." }
        if !streamed.isEmpty { return "A track on a deck is neither a file here nor a stream djay's library knows: it stays dark." }
        return ""
    }

    func stop() {
        lock.lock(); running = false; lock.unlock()
    }

    private var isRunning: Bool { lock.lock(); defer { lock.unlock() }; return running }

    // MARK: finding djay's controls (~0.1 s: never in the way of the playhead)

    private func scanLoop() {
        while isRunning {
            if !trusted { trusted = AXIsProcessTrusted() }
            let found = Controls(trusted ? scan() : [:])
            lock.lock()
            controls = found
            self.found = !found.labels.isEmpty
            lock.unlock()
            Thread.sleep(forTimeInterval: found.labels.isEmpty ? 0.5 : 2.0)
        }
    }

    private func scan() -> [String: [AXUIElement]] {
        guard let app = NSWorkspace.shared.runningApplications.first(where: { ($0.bundleIdentifier ?? "").hasPrefix(Self.bundle) })
        else { return [:] }
        let root = AXUIElementCreateApplication(app.processIdentifier)
        var out: [String: [AXUIElement]] = [:]
        for win in elements(root, "AXWindows") {
            for group in elements(win, "AXChildren") where string(group, "AXDescription") == "Decks" {
                for e in elements(group, "AXChildren") { out[string(e, "AXDescription") ?? "", default: []].append(e) }
            }
        }
        return out
    }

    private func attr(_ e: AXUIElement, _ name: String) -> AnyObject? {
        var v: AnyObject?
        return AXUIElementCopyAttributeValue(e, name as CFString, &v) == .success ? v : nil
    }

    private func elements(_ e: AXUIElement, _ name: String) -> [AXUIElement] { (attr(e, name) as? [AXUIElement]) ?? [] }
    private func string(_ e: AXUIElement, _ name: String) -> String? { attr(e, name) as? String }

    private func value(_ c: Controls, _ label: String) -> String? {
        guard let e = c.labels[label]?.first, let v = attr(e, "AXValue") else { return nil }
        return (v as? String) ?? (v as? NSNumber)?.stringValue
    }

    // MARK: reading

    private func readLoop() {
        var slow = 0.0
        while isRunning {
            lock.lock()
            let c = controls
            lock.unlock()
            if c.labels.isEmpty {
                Thread.sleep(forTimeInterval: 0.2)
                continue
            }
            let now = monotonic()
            if now - slow > 0.2 {  // what changes slowly: track, tempo, faders
                slow = now
                readSlow(c, now)
            }
            for n in c.decks {  // what must be on time: the playhead
                let play = value(c, "Play / Pause, Deck \(n)") == "Active"
                let clockText = value(c, "Elapsed time, Deck \(n)") ?? value(c, "Time, Deck \(n)")  // djay 6: "Time"
                let duration = clockText?.hasPrefix("-") == true ? value(c, "Duration, Deck \(n)") : nil
                lock.lock()
                let secs = Self.position(clockText, length: info[n]?.length ?? 0, duration: duration)
                let head = heads[n] ?? Playhead()
                heads[n] = head
                head.setPlay(play, now)
                if let secs, secs != head.label { head.seen(secs, monotonic()) }
                lock.unlock()
            }
            Thread.sleep(forTimeInterval: 0.005)
        }
    }

    private func readSlow(_ c: Controls, _ now: Double) {
        let x = Self.percent(value(c, "Crossfader"))
        var streams: Set<Int> = []
        for n in c.decks {
            let title = value(c, "Title, Deck \(n)") ?? "", artist = value(c, "Artist, Deck \(n)") ?? ""
            lock.lock()
            var i = info[n] ?? (title: "", artist: "", file: "", length: 0, vol: nil, bpm: 0, sync: false, stream: nil)
            lock.unlock()
            if (title, artist) != (i.title, i.artist) || (!title.isEmpty && i.file.isEmpty) {
                let known = title.isEmpty ? "" : tracks.find(title: title, artist: artist)
                let file = title.isEmpty ? "" : resolver.find(path: known, artist: artist, title: title)
                i.title = title
                i.artist = artist
                i.file = file
                i.length = file.isEmpty ? 0 : (Resolver.length(of: URL(filePath: file)) ?? 0)
                i.stream = file.isEmpty && !title.isEmpty ? streamsKnown.find(title: title, artist: artist) : nil
                if let st = i.stream { i.length = st.length }
            }
            if !title.isEmpty && i.file.isEmpty && i.stream == nil { streams.insert(n) }
            i.vol = Self.percent(value(c, "Line volume, Deck \(n)"))
            i.bpm = c.bpm[n] ?? 0
            i.sync = value(c, "Sync, Deck \(n)") == "Active"
            let tempo = Self.percent(value(c, "Tempo, Deck \(n)")) ?? 0
            lock.lock()
            info[n] = i
            let head = heads[n] ?? Playhead()
            heads[n] = head
            head.setSpeed(1 + tempo, now)
            lock.unlock()
        }
        lock.lock()
        if let x { xfader = x }
        streamed = streams
        lock.unlock()
    }

    func decks(at now: Double) -> [DeckReading] {
        lock.lock(); defer { lock.unlock() }
        return heads.keys.sorted().compactMap { n in
            guard let head = heads[n], let i = info[n], !i.title.isEmpty else { return nil }
            let x = n % 2 == 1 ? xfader : 1 - xfader  // decks 1/3 on the left of the crossfader, 2/4 on the right
            let gain = min(1, 2 * (1 - x))
            return DeckReading(deck: n, file: i.file, pos: head.at(now), length: i.length, play: head.play, bpm: i.bpm,
                               bpm0: i.bpm > 0 ? i.bpm / head.speed : 0, vol: (i.vol ?? 1) * gain, received: now,
                               title: i.title, artist: i.artist, rate: head.play ? head.speed : 0, sync: i.sync && head.play,
                               stream: i.stream)
        }
    }

    func summary(at now: Double) -> String {
        lock.lock()
        let numbers = controls.decks
        lock.unlock()
        let read = Dictionary(uniqueKeysWithValues: decks(at: now).map { ($0.deck, $0) })
        return numbers.map { read[$0]?.line ?? "\($0): no track" }.joined(separator: "\n")
    }

    /// "01:07" → 67, "1:02:03" → 3723; anything else → nil. (No regex: it runs 200 times a second per deck.)
    static func clock(_ text: String?) -> Int? {
        var t = Substring((text ?? "").trimmingCharacters(in: .whitespaces))
        if t.hasPrefix("-") { t = t.dropFirst() }
        let parts = t.split(separator: ":", omittingEmptySubsequences: false)
        guard (2...3).contains(parts.count), parts.last!.count == 2,
              parts.allSatisfy({ !$0.isEmpty && $0.allSatisfy(\.isASCII) && $0.allSatisfy(\.isNumber) }) else { return nil }
        let n = parts.map { Int($0)! }
        return n.count == 3 ? n[0] * 3600 + n[1] * 60 + n[2] : n[0] * 60 + n[1]
    }

    /// A deck's clock as the second the playhead last crossed. djay 5 shows the elapsed time ("01:07" → 67);
    /// djay 6 one clock, elapsed or (after a click on it) remaining ("-02:28"). Both drop the fraction, so the
    /// remaining clock turns to -02:28 when the playhead crosses length - 149 s: exact with the track's exact
    /// length; without it djay's whole-second Duration + 0.5 (up to half a second off).
    static func position(_ text: String?, length: Double, duration: String?) -> Double? {
        guard let secs = clock(text) else { return nil }
        guard (text ?? "").trimmingCharacters(in: .whitespaces).hasPrefix("-") else { return Double(secs) }
        var length = length
        if length <= 0 {
            guard let whole = clock(duration) else { return nil }
            length = Double(whole) + 0.5
        }
        return max(0, length - Double(secs) - 1)
    }

    /// "73%" → 0.73.
    static func percent(_ text: String?) -> Double? {
        guard let t = text?.trimmingCharacters(in: .whitespaces) else { return nil }
        return Double(t.hasSuffix("%") ? String(t.dropLast()) : t).map { $0 / 100 }
    }
}

/// djay's deck controls by their VoiceOver labels, with what the labels themselves say: the deck numbers
/// ("Elapsed time, Deck 1"; djay 6: "Time, Deck 1") and each deck's tempo (its tempo button is labelled "125.0, Deck 1").
struct Controls {
    var labels: [String: [AXUIElement]] = [:]
    var decks: [Int] = []
    var bpm: [Int: Double] = [:]

    init(_ labels: [String: [AXUIElement]] = [:]) {
        self.labels = labels
        var decks = Set<Int>()
        for k in labels.keys {
            guard let r = k.range(of: ", Deck ", options: .backwards), let n = Int(k[r.upperBound...]) else { continue }
            let head = k[..<r.lowerBound]
            if head == "Elapsed time" || head == "Time" { decks.insert(n) } else if let b = Double(head) { bpm[n] = b }
        }
        self.decks = decks.sorted()
    }
}

/// One deck's position from its whole-second label: a new second is seen at most `late` after the playhead
/// crossed it, never before. Over the last ticks, the one predicting the furthest position is the least late.
final class Playhead {
    static let late = 0.15  // djay redraws ~10× a second, plus our polling
    static let keep = 8

    private var ticks: [(seen: Double, pos: Double)] = []
    private var coarse: (seen: Double, pos: Double)?
    private(set) var label: Double?
    private(set) var speed = 1.0
    private(set) var play = false
    private var frozen = 0.0

    func at(_ t: Double) -> Double {
        let s = play ? speed : 0
        if !ticks.isEmpty { return ticks.map { $0.pos + (t - $0.seen) * s }.max()! }
        if let c = coarse { return c.pos + (t - c.seen) * s }
        return frozen
    }

    /// Speed or play state changes: what we know becomes one anchor at the current position.
    private func rebase(_ t: Double) {
        let exact = !ticks.isEmpty
        let pos = at(t)
        ticks.removeAll()
        if exact { ticks.append((t, pos)); coarse = nil } else { coarse = (t, pos) }
        frozen = pos
    }

    func setPlay(_ p: Bool, _ t: Double) {
        guard p != play else { return }
        rebase(t)
        play = p
    }

    func setSpeed(_ s: Double, _ t: Double) {
        guard abs(s - speed) > 1e-4 else { return }
        rebase(t)
        speed = s
    }

    /// A new label value: a tick (the playhead crossed a whole second) or a jump (seek, loop).
    func seen(_ new: Double, _ t: Double) {
        let old = label
        label = new
        guard let old else {
            coarse = (t, new + 0.5)
            frozen = new + 0.5
            return
        }
        if abs(new - old - 1) < 1e-6 {
            if !ticks.isEmpty, !(-0.05...(Self.late + 0.05)).contains(at(t) - new) { ticks.removeAll() }  // a nudge meanwhile
            ticks.append((t, new))
            if ticks.count > Self.keep { ticks.removeFirst() }
            coarse = nil
            frozen = new
            return
        }
        ticks.removeAll()  // anything else: the DJ moved the playhead
        coarse = (t, new + 0.5)
        frozen = new + 0.5
    }
}

/// djay's library (MediaLibrary.db, read only): a track's file by its title and artist.
final class DjayLibrary: @unchecked Sendable {
    let path: URL
    private let lock = NSLock()
    private var files: [String: String] = [:]  // "title\u{0}artist" → path
    private var readAt = 0.0

    init(path: URL) { self.path = path }

    var folders: [URL] {
        lock.lock(); defer { lock.unlock() }
        return Array(Set(files.values.map { URL(filePath: $0).deletingLastPathComponent() }))
    }

    func find(title: String, artist: String) -> String {
        lock.lock()
        let missing = files["\(title)\u{0}\(artist)"] == nil && monotonic() - readAt > 2
        lock.unlock()
        if missing { read() }  // a track djay hasn't told us about yet: it may have just been added
        lock.lock(); defer { lock.unlock() }
        return files["\(title)\u{0}\(artist)"] ?? files.first { $0.key.hasPrefix("\(title)\u{0}") }?.value ?? ""
    }

    func read() {
        var found: [String: String] = [:]
        var db: OpaquePointer?
        defer { sqlite3_close(db) }
        guard sqlite3_open_v2(path.path, &db, SQLITE_OPEN_READONLY, nil) == SQLITE_OK else { return }
        var st: OpaquePointer?
        defer { sqlite3_finalize(st) }
        guard sqlite3_prepare_v2(db, "SELECT data FROM database2 WHERE collection = 'localMediaItemLocations'", -1, &st, nil) == SQLITE_OK
        else { return }
        while sqlite3_step(st) == SQLITE_ROW {
            guard let p = sqlite3_column_blob(st, 0) else { continue }
            let s = Self.strings(Data(bytes: p, count: Int(sqlite3_column_bytes(st, 0))))
            guard let url = s.first(where: { $0.hasPrefix("file://") }), let file = URL(string: url)?.path else { continue }
            let title = s.firstIndex(of: "title").flatMap { $0 > 0 ? s[$0 - 1] : nil } ?? ""
            let artist = s.firstIndex(of: "artist").flatMap { $0 > 0 ? s[$0 - 1] : nil } ?? ""
            found["\(title)\u{0}\(artist)"] = file
        }
        lock.lock()
        files.merge(found) { _, new in new }
        readAt = monotonic()
        lock.unlock()
    }

    /// The strings in djay's record format: 0x08, 1–1000 bytes, 0x00 (as re.findall(rb"\x08([^\x00]{1,1000})\x00")).
    static func strings(_ data: Data) -> [String] {
        let b = [UInt8](data)
        var out: [String] = []
        var i = 0
        while i < b.count {
            if b[i] == 0x08, let end = b[(i + 1)..<min(b.count, i + 1002)].firstIndex(of: 0), end - i - 1 >= 1, end - i - 1 <= 1000 {
                out.append(String(decoding: b[(i + 1)..<end], as: UTF8.self))
                i = end + 1
            } else {
                i += 1
            }
        }
        return out
    }
}

/// The tracks djay streams (Spotify), from its library (MediaLibrary.db, read only): which recording each is (the
/// service's id, the ISRC, the length), by title and artist as its decks show them. A port of streamed.py's
/// djay_streams: djay's records are a key/value archive ("TSAF"), each value followed by its key; strings as
/// 0x08 + text + 0x00, 32-bit floats as 0x13, zero padding to a 4-byte boundary, then 4 bytes (little endian); 64-bit ones (djay Pro 6 for
/// Windows) as 0x14, zero padding to an 8-byte boundary, then 8 bytes.
final class DjayStreams: @unchecked Sendable {
    static let text: Set<String> = ["title", "artist", "isrc"]
    static let keys = text.union(["duration", "uuid", "titleIDs", "titleID", "sourceURIs", "type", "bpm"])  // never a value

    let path: URL
    private let lock = NSLock()
    private var known: [String: StreamedTrack] = [:]  // "title\u{0}artist"
    private var readAt = -10.0

    init(path: URL) { self.path = path }

    /// Read again (at most every 2 s) when a deck shows a track we don't know yet.
    func find(title: String, artist: String) -> StreamedTrack? {
        let key = "\(title)\u{0}\(artist)"
        lock.lock()
        let stale = known[key] == nil && monotonic() - readAt > 2
        lock.unlock()
        if stale { read() }
        lock.lock(); defer { lock.unlock() }
        return known[key] ?? known.first { $0.key.hasPrefix("\(title)\u{0}") && !title.isEmpty }?.value
    }

    func read() {
        var found: [String: StreamedTrack] = [:]
        var db: OpaquePointer?
        defer { sqlite3_close(db) }
        if sqlite3_open_v2(path.path, &db, SQLITE_OPEN_READONLY, nil) == SQLITE_OK {
            var st: OpaquePointer?
            defer { sqlite3_finalize(st) }
            if sqlite3_prepare_v2(db, "SELECT data FROM database2 WHERE collection = 'globalMediaItemLocations'", -1, &st, nil) == SQLITE_OK {
                while sqlite3_step(st) == SQLITE_ROW {
                    guard let p = sqlite3_column_blob(st, 0) else { continue }
                    if let s = Self.stream(Data(bytes: p, count: Int(sqlite3_column_bytes(st, 0)))) {
                        found["\(s.title)\u{0}\(s.artist)"] = s
                    }
                }
            }
        }
        lock.lock()
        known = found
        readAt = monotonic()
        lock.unlock()
    }

    /// One record → its stream, nil when it isn't a streamed track.
    static func stream(_ data: Data) -> StreamedTrack? {
        let f = fields(data)
        guard let uri = f.uris.first(where: { $0.hasPrefix("spotify:track:") }), let title = f.text["title"] else { return nil }
        return StreamedTrack(service: "spotify", id: String(uri.split(separator: ":").last!), title: title, artist: f.text["artist"] ?? "",
                      isrc: f.text["isrc"] ?? "", length: f.floats["duration"] ?? 0)
    }

    /// The strings and floats of one record, by key (the first of each key: the record's own, not a nested one).
    static func fields(_ data: Data) -> (text: [String: String], floats: [String: Double], uris: [String]) {
        let b = [UInt8](data)
        var strings: [(start: Int, end: Int, text: String)] = []  // as re.finditer(rb"\x08([^\x00]{0,1000})\x00")
        var i = 0
        while i < b.count {
            if b[i] == 0x08, let end = b[(i + 1)..<min(b.count, i + 1002)].firstIndex(of: 0), end - i - 1 <= 1000 {
                strings.append((i, end + 1, String(decoding: b[(i + 1)..<end], as: UTF8.self)))
                i = end + 1
            } else {
                i += 1
            }
        }
        var text: [String: String] = [:]
        for (v, k) in zip(strings, strings.dropFirst()) where v.end == k.start && Self.text.contains(k.text) && !keys.contains(v.text) {
            if text[k.text] == nil { text[k.text] = v.text }  // a value directly followed by its key
        }
        var floats: [String: Double] = [:]
        for key in ["duration", "bpm"] {
            let needle: [UInt8] = [0x08] + Array(key.utf8) + [0x00]
            guard let at = firstIndex(of: needle, in: b), at >= 8 else { continue }
            // the number ends where its key starts: a double (0x14, djay Pro 6 for Windows) or a float (0x13)
            if at >= 16, let last = b[(at - 16)..<(at - 8)].lastIndex(where: { $0 != 0 }), b[last] == 0x14 {
                floats[key] = b[(at - 8)..<at].withUnsafeBytes { Double(bitPattern: UInt64(littleEndian: $0.loadUnaligned(as: UInt64.self))) }
            } else if let last = b[(at - 8)..<(at - 4)].lastIndex(where: { $0 != 0 }), b[last] == 0x13 {
                floats[key] = Double(b[(at - 4)..<at].withUnsafeBytes { Float(bitPattern: UInt32(littleEndian: $0.loadUnaligned(as: UInt32.self))) })
            }
        }
        let uris = strings.map(\.text).filter { u in
            let parts = u.split(separator: ":", omittingEmptySubsequences: false)
            return parts.count == 3 && parts[1] == "track" && !parts[0].isEmpty && parts[0].allSatisfy { $0.isASCII && $0.isLowercase }
                && !parts[2].isEmpty && parts[2].allSatisfy { $0.isASCII && ($0.isLetter || $0.isNumber) }
        }
        return (text, floats, uris)
    }

    private static func firstIndex(of needle: [UInt8], in b: [UInt8]) -> Int? {
        guard needle.count <= b.count else { return nil }
        for i in 0...(b.count - needle.count) where b[i] == needle[0] && Array(b[i..<(i + needle.count)]) == needle { return i }
        return nil
    }
}
