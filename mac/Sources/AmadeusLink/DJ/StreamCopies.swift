// Copies of the tracks the DJ software streams (Spotify), fetched on the DJ laptop and sent to the lighting computer
// like any other file: it then needs no yt-dlp, no internet and no setting of its own. A port of the Fetcher in
// amadeus/show/sources/streamed.py: the same search, the same choice, the same file names, so copies Amadeus DMX
// already has on this laptop are used too. windows/AmadeusKit/DJ/StreamCopies.cs is the same: change them together.
//
// Off until the DJ switches it on (LinkApp says what it means). yt-dlp itself isn't part of Link: YtDlp fetches the
// project's own program then, one fixed version, and only runs it when its checksum is right.
import CryptoKit
import Foundation

final class StreamCopies: @unchecked Sendable {
    static let match = 1.0  // the copy's length vs the stream's: further off is another version (edit, intro, …)
    static let exact = 0.1  // this close: the same master
    static let gap = 3.0  // at least this long between two requests to YouTube
    static let wanted = 10.0  // a queued track no deck has asked for in this long is skipped
    static let retry = 30.0  // a fetch that failed for want of a connection: tried again this much later
    static let downloads = 2  // at most this many candidates per track
    static let shunned: Set<String> = ["live", "cover", "karaoke", "instrumental", "acapella", "slowed", "sped", "nightcore", "reverb",
                                       "8d", "loop", "hour", "1hour", "mashup", "reaction", "tutorial", "lyrics", "lyric"]

    enum State: Equatable { case waiting, running, done(String), failed, offline(until: Double) }

    struct Hit: Equatable {
        var id: String, title: String, length: Double, channel: String
    }

    /// Runs yt-dlp with these arguments and gives what it prints; throws what it says went wrong.
    typealias Run = @Sendable ([String]) throws -> Data

    struct Failure: Error { var message: String }
    /// This track's fetch stops for one that is playing: it goes back in the queue.
    private struct GiveWay: Error {}

    private let folder: URL
    private let others: [URL]
    private let run: Run
    private let pause: Double
    private let lengthOf: @Sendable (URL) -> Double?
    private let lock = NSLock()
    private var states: [String: State] = [:]
    private var asked: [String: Double] = [:]
    private var heard: [String: Double] = [:]  // when a deck last played it, audibly
    private var waiting: [StreamedTrack] = []
    private var names: [String: String] = [:]
    private let q = DispatchQueue(label: "amadeus.link.copies", qos: .utility)
    private var last = -1e9  // when YouTube was last asked anything (on q)
    private var stopped = false

    init(folder: URL = StreamCopies.ownFolder, others: [URL] = StreamCopies.engineFolders, pause: Double = StreamCopies.gap,
         lengthOf: @escaping @Sendable (URL) -> Double? = { Resolver.length(of: $0) }, run: @escaping Run = { try YtDlp.run($0) }) {
        (self.folder, self.others, self.pause, self.lengthOf, self.run) = (folder, others, pause, lengthOf, run)
    }

    private static let support = FileManager.default.homeDirectoryForCurrentUser.appending(path: "Library/Application Support")
    static let ownFolder = support.appending(path: "Amadeus Link/copies")
    /// Where Amadeus DMX keeps its copies, when it runs on this laptop too (only read).
    static var engineFolders: [URL] {
        let root = (Bundle.main.object(forInfoDictionaryKey: "AmadeusEngineRoot") as? String).map { URL(filePath: $0) }
        return ([support.appending(path: "Amadeus DMX")] + (root.map { [$0] } ?? [])).map { $0.appending(path: ".cache/streamed") }
    }

    func stop() { lock.withLock { stopped = true } }

    static func key(_ s: StreamedTrack) -> String { "\(s.service)-\(s.id)" }

    /// Where a streamed track's copy stands; asking is what queues it, one that is `playing` before the others. Never
    /// waits: called with every packet.
    func state(of s: StreamedTrack, playing: Bool = false) -> State {
        let key = Self.key(s), now = monotonic()
        lock.lock(); defer { lock.unlock() }
        asked[key] = now
        heard[key] = playing ? now : nil
        // the DJ software's library just learnt which recording this is: the copy found by title plays on meanwhile
        var stand: State?
        if s.service != "streamed", case .done(let f)? = states[Self.key(.guessed(title: s.title, artist: s.artist, length: s.length))] { stand = .done(f) }
        if let known = states[key] {
            if known == .waiting || known == .running { return stand ?? known }
            guard case .offline(let until) = known, now >= until else { return known }
        }
        states[key] = .waiting
        names[key] = s.artist.isEmpty ? s.title : "\(s.artist) – \(s.title)"
        enqueue(s)
        return stand ?? .waiting
    }

    /// What is going on, for Link's window ("" when there's nothing to say).
    var note: String {
        let now = monotonic()
        lock.lock(); defer { lock.unlock() }
        let live = states.filter { now - (asked[$0.key] ?? -1e9) < 2 }
        func named(_ wanted: (State) -> Bool) -> String { live.filter { wanted($0.value) }.compactMap { names[$0.key] }.sorted().joined(separator: ", ") }
        let offline = named { if case .offline = $0 { true } else { false } }
        if !offline.isEmpty { return "No internet connection? No copy yet of \(offline). Trying again by itself." }
        let failed = named { $0 == .failed }
        if !failed.isEmpty { return "No copy found of \(failed)." }
        let busy = named { $0 == .waiting || $0 == .running }
        return busy.isEmpty ? "" : "Fetching a copy of \(busy) …"
    }

    // MARK: a packet's decks

    /// The packet with its streamed decks' copies as their files: to the lighting computer a track like any other.
    /// Until a copy is here the deck says that it is on its way ("copy"), so the lighting computer doesn't look too;
    /// when there is none, the deck stays as it was, and the lighting computer may still find one.
    func fill(_ packet: Data) -> Data {
        guard packet.range(of: Data("\"stream\"".utf8)) != nil,
              var obj = (try? JSONSerialization.jsonObject(with: packet)) as? [String: Any],
              let decks = obj["decks"] as? [[String: Any]] else { return packet }
        obj["decks"] = decks.map { d -> [String: Any] in
            guard (d["file"] as? String ?? "").isEmpty, var st = d["stream"] as? [String: Any], let id = st["id"] as? String, !id.isEmpty,
                  let title = d["title"] as? String, !title.isEmpty else { return d }
            var d = d
            switch state(of: StreamedTrack(service: st["service"] as? String ?? "spotify", id: id, title: title, artist: d["artist"] as? String ?? "",
                                           isrc: st["isrc"] as? String ?? "", length: d["len"] as? Double ?? 0),
                         playing: (d["play"] as? NSNumber)?.boolValue == true && (d["vol"] as? NSNumber)?.doubleValue ?? 1 > 0.01) {
            case .done(let file):
                d["file"] = file
                d["stream"] = nil
            case .waiting, .running:
                st["copy"] = "running"
                d["stream"] = st
            case .failed, .offline: break
            }
            return d
        }
        return (try? JSONSerialization.data(withJSONObject: obj)) ?? packet
    }

    // MARK: finding and fetching (one at a time, on q)

    /// In the queue (with the lock held): one turn on q each, for whichever track is first by then.
    private func enqueue(_ s: StreamedTrack) {
        waiting.append(s)
        q.async { [weak self] in self?.work() }
    }

    /// Is a deck playing it now? (With the lock held.)
    private func plays(_ s: StreamedTrack) -> Bool { monotonic() - (heard[Self.key(s)] ?? -1e9) < 2 }

    private func work() {
        guard let s = lock.withLock({ waiting.isEmpty ? nil : waiting.remove(at: waiting.firstIndex(where: plays) ?? 0) }) else { return }
        let key = Self.key(s)
        let go = lock.withLock { () -> Bool in
            if stopped || monotonic() - (asked[key] ?? -1e9) > Self.wanted { states[key] = nil; return false }  // no longer on a deck
            states[key] = .running
            return true
        }
        guard go else { return }
        var end = State.failed
        if let f = cached(s) { end = .done(f.path) } else {
            do { if let f = try fetch(s) { end = .done(f.path) } } catch is GiveWay {
                lock.withLock { states[key] = .waiting; enqueue(s) }
                return
            } catch {
                let why = (error as? Failure)?.message ?? error.localizedDescription
                if Self.offline(why) { end = .offline(until: monotonic() + Self.retry) }
                NSLog("Amadeus Link: no copy of %@: %@", s.title, String(why.suffix(300)))
            }
        }
        lock.withLock { states[key] = end }
    }

    static func stem(_ s: StreamedTrack) -> String {
        let name = (s.artist.isEmpty ? s.title : "\(s.artist) - \(s.title)")
        let safe = String(name.map { "/\\:*?\"<>|".contains($0) || $0.unicodeScalars.contains { $0.value < 32 } ? "_" : $0 })
        return "\(safe.prefix(120)) [\(key(s))]"
    }

    /// A copy already on this laptop: this very stream's, else the one fetched by its title before the DJ software's
    /// library knew it, when that is the same recording (its length). M4A only: any lighting computer reads it.
    func cached(_ s: StreamedTrack) -> URL? {
        let fm = FileManager.default
        let guess = StreamedTrack.guessed(title: s.title, artist: s.artist, length: s.length)
        for wanted in s.service == guess.service ? [s] : [s, guess] {
            for dir in [folder] + others {
                let files = (try? fm.contentsOfDirectory(at: dir, includingPropertiesForKeys: nil)) ?? []
                for f in files where f.lastPathComponent.hasSuffix("[\(Self.key(wanted))].m4a") {
                    let meta = (try? JSONSerialization.jsonObject(with: Data(contentsOf: f.deletingPathExtension().appendingPathExtension("json")))) as? [String: Any]
                    if s.length > 0, let l = meta?["length"] as? Double ?? lengthOf(f), abs(l - s.length) > Self.slack(s) { continue }
                    return f
                }
            }
        }
        return nil
    }

    /// How far a copy's length may be off: more for a guess, whose length may come from the deck's clock.
    static func slack(_ s: StreamedTrack) -> Double { match + (s.service == "streamed" ? 1 : 0) }

    /// At most one request to YouTube every `gap`; none for `s` when a playing track waits for its copy.
    private func polite(_ s: StreamedTrack) throws {
        Thread.sleep(forTimeInterval: max(0, last + pause - monotonic()))
        if lock.withLock({ !plays(s) && waiting.contains(where: plays) }) { throw GiveWay() }
        last = monotonic()
    }

    private func fetch(_ s: StreamedTrack) throws -> URL? {
        let hits = try search(s)
        guard !hits.isEmpty else { throw Failure(message: "no recording of the same length found") }
        let fm = FileManager.default
        try fm.createDirectory(at: folder, withIntermediateDirectories: true)
        var best: (off: Double, file: URL, hit: Hit, length: Double)?, kept = false
        defer { if !kept, let b = best { try? fm.removeItem(at: b.file) } }
        for hit in hits.prefix(Self.downloads) {
            guard let f = try download(s, hit) else { continue }
            let length = lengthOf(f) ?? hit.length, off = s.length > 0 ? abs(length - s.length) : 0
            if off <= Self.slack(s), off < best?.off ?? .infinity {
                if let b = best { try? fm.removeItem(at: b.file) }
                best = (off, f, hit, length)
            } else { try? fm.removeItem(at: f) }  // another version after all
            if let b = best, b.off <= (s.service == "streamed" ? Self.match : Self.exact) { break }
        }
        guard let best else { throw Failure(message: "no download of the same length") }
        let keep = folder.appending(path: Self.stem(s) + ".m4a")
        try? fm.removeItem(at: keep)
        try fm.moveItem(at: best.file, to: keep)
        kept = true
        let meta: [String: Any] = ["youtube": best.hit.id, "channel": best.hit.channel, "length": best.length]
        try? JSONSerialization.data(withJSONObject: meta).write(to: keep.deletingPathExtension().appendingPathExtension("json"))
        return keep
    }

    private func search(_ s: StreamedTrack) throws -> [Hit] {
        var found: [String: (score: Double, hit: Hit)] = [:]
        let first = s.artist.split(separator: ",").first.map(String.init) ?? ""
        for query in (s.isrc.isEmpty ? [] : [s.isrc]) + ["\(first) \(s.title)", "\(s.artist) \(s.title) audio"] {
            try polite(s)
            for hit in Self.hits(try run(["--ignore-config", "--no-warnings", "--flat-playlist", "-J", "ytsearch8:\(query)"])) {
                guard var sc = Self.score(s, hit) else { continue }
                if query == s.isrc { sc += 2 }  // found by the recording's own code
                if sc > found[hit.id]?.score ?? -.infinity { found[hit.id] = (sc, hit) }
            }
            if found.values.contains(where: { $0.score >= 2 }) { break }  // the label's upload, or an ISRC hit
        }
        return found.values.sorted { $0.score > $1.score }.map(\.hit)
    }

    /// yt-dlp's search results. An id that isn't one of YouTube's is left out: it goes into a file name and an address.
    static func hits(_ json: Data) -> [Hit] {
        let entries = ((try? JSONSerialization.jsonObject(with: json)) as? [String: Any])?["entries"] as? [Any] ?? []
        return entries.compactMap { e in
            guard let e = e as? [String: Any], let id = e["id"] as? String, id.count == 11,
                  id.allSatisfy({ $0.isASCII && ($0.isLetter || $0.isNumber || $0 == "-" || $0 == "_") }) else { return nil }
            return Hit(id: id, title: e["title"] as? String ?? "", length: (e["duration"] as? NSNumber)?.doubleValue ?? 0,
                       channel: e["channel"] as? String ?? e["uploader"] as? String ?? "")
        }
    }

    /// How likely a search result is the streamed recording itself; nil: it isn't (wrong length, or a version).
    static func score(_ s: StreamedTrack, _ hit: Hit) -> Double? {
        guard hit.length > 0, s.length <= 0 || abs(hit.length - s.length) <= slack(s) + 1 else { return nil }
        let title = Set(Resolver.words(hit.title)), want = Set(Resolver.words(s.title)), both = Double(want.intersection(title).count)
        if !want.isEmpty, Int(both) < max(1, want.count / 2) { return nil }
        guard title.subtracting(want).subtracting(Resolver.words(s.artist)).isDisjoint(with: shunned) else { return nil }
        var sc = both / Double(max(1, want.count))
        if hit.channel.hasSuffix(" - Topic") { sc += 1 }  // the label's own upload: the master itself
        if !Set(Resolver.words(String(s.artist.split(separator: ",").first ?? ""))).isDisjoint(with: Resolver.words(hit.channel)) { sc += 0.5 }
        return s.length > 0 ? sc - abs(hit.length - s.length) / 10 : sc
    }

    private func download(_ s: StreamedTrack, _ hit: Hit) throws -> URL? {
        let f = folder.appending(path: "\(hit.id).part.m4a")
        for wait in [2.0, 5.0, nil] {  // YouTube refuses a download now and then (403): again, a bit later
            try polite(s)
            try? FileManager.default.removeItem(at: f)
            do {
                _ = try run(["--ignore-config", "--no-warnings", "--no-playlist", "--no-progress", "--quiet", "-f", "bestaudio[ext=m4a]",
                             "-o", f.path.replacingOccurrences(of: "%", with: "%%"), "https://www.youtube.com/watch?v=\(hit.id)"])
                if FileManager.default.fileExists(atPath: f.path) { return f }
            } catch let e as Failure where !Self.offline(e.message) {}  // no connection: the next won't come either
            guard let wait else { return nil }
            Thread.sleep(forTimeInterval: min(wait, pause))
        }
        return nil
    }

    static func offline(_ why: String) -> Bool {
        let t = why.lowercased()
        return ["nodename nor servname", "name or service not known", "getaddrinfo", "network is unreachable", "no route to host", "timed out",
                "connection refused", "temporary failure in name resolution", "internet connection"].contains { t.contains($0) }
    }
}

/// The yt-dlp project's own program: fetched once, when the DJ switches copies on.
enum YtDlp {
    static let version = "2026.12.12"
    static let source = URL(string: "https://github.com/yt-dlp/yt-dlp/releases/download/\(version)/yt-dlp_macos")!
    static let sha256 = "1f5896e8d8f6a29c97ce1b9831923284cbe852d086a52b9d7286065e5bbed619"
    static var file: URL { StreamCopies.ownFolder.deletingLastPathComponent().appending(path: "yt-dlp-\(version)") }

    static var installed: Bool { FileManager.default.isExecutableFile(atPath: file.path) }

    /// Downloads it, checks it, and only then puts it where it is run from.
    static func install(from source: URL = source, sha256 wanted: String = sha256, to file: URL = file) async throws {
        let (tmp, response) = try await URLSession.shared.download(from: source)
        defer { try? FileManager.default.removeItem(at: tmp) }
        if let code = (response as? HTTPURLResponse)?.statusCode, code != 200 { throw StreamCopies.Failure(message: "yt-dlp couldn't be downloaded (\(code)).") }
        guard Data(SHA256.hash(data: try Data(contentsOf: tmp, options: .mappedIfSafe))).hexString == wanted else {
            throw StreamCopies.Failure(message: "The yt-dlp download wasn't what it should be, so it isn't used.")
        }
        let fm = FileManager.default
        try fm.createDirectory(at: file.deletingLastPathComponent(), withIntermediateDirectories: true)
        try fm.setAttributes([.posixPermissions: 0o755], ofItemAtPath: tmp.path)
        try? fm.removeItem(at: file)
        try fm.moveItem(at: tmp, to: file)
    }

    static func run(_ arguments: [String]) throws -> Data { try run(file, arguments) }

    static func run(_ program: URL, _ arguments: [String], timeout: Double = 120) throws -> Data {
        let p = Process(), out = Pipe(), err = Pipe()
        p.executableURL = program
        p.arguments = arguments
        var env = ProcessInfo.processInfo.environment
        env["PATH"] = "/usr/bin:/bin:/opt/homebrew/bin:/usr/local/bin"  // a deno or ffmpeg the DJ has helps yt-dlp
        p.environment = env
        p.standardInput = FileHandle.nullDevice
        p.standardOutput = out
        p.standardError = err
        try p.run()
        let late = DispatchWorkItem { p.terminate() }
        DispatchQueue.global().asyncAfter(deadline: .now() + timeout, execute: late)
        defer { late.cancel() }
        nonisolated(unsafe) var said = Data()
        let both = DispatchGroup()
        DispatchQueue.global().async(group: both) { said = err.fileHandleForReading.readDataToEndOfFile() }
        let data = out.fileHandleForReading.readDataToEndOfFile()
        both.wait()
        p.waitUntilExit()
        guard p.terminationReason == .exit else { throw StreamCopies.Failure(message: "yt-dlp timed out") }
        guard p.terminationStatus == 0 else { throw StreamCopies.Failure(message: String(decoding: said, as: UTF8.self)) }
        return data
    }
}
