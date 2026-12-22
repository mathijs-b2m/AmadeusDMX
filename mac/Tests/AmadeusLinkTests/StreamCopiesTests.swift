// Link's own copies of streamed tracks, with a pretend yt-dlp (nothing is downloaded): as tests/test_streamed.py.
import CryptoKit
import Foundation
import Testing

@testable import AmadeusLink

private let isla = StreamedTrack(service: "spotify", id: "3GCDeC", title: "La Isla Respira", artist: "Fimiani", isrc: "DEBY41201082", length: 183.2)

private func folder() throws -> URL {
    let f = FileManager.default.temporaryDirectory.appending(path: "copies-\(UUID().uuidString)")
    try FileManager.default.createDirectory(at: f, withIntermediateDirectories: true)
    return f
}

/// A yt-dlp that knows these results; a "download" is a file that holds its length.
private final class Pretend: @unchecked Sendable {
    let lock = NSLock()
    var calls: [[String]] = []
    var results: String, lengths: [String: Double], error: String?
    let gate = DispatchSemaphore(value: 0)
    var held = false  // the first request waits for the gate
    init(_ results: String, _ lengths: [String: Double] = [:], error: String? = nil) { (self.results, self.lengths, self.error) = (results, lengths, error) }

    func run(_ a: [String]) throws -> Data {
        if lock.withLock({ held && calls.isEmpty }) { gate.wait() }
        lock.lock(); defer { lock.unlock() }
        calls.append(a)
        if let error { throw StreamCopies.Failure(message: error) }
        if a.contains("-J") { return Data(results.utf8) }
        let out = a[a.firstIndex(of: "-o")! + 1].replacingOccurrences(of: "%%", with: "%")
        try "\(lengths[String(a.last!.suffix(11))] ?? 0)".write(toFile: out, atomically: true, encoding: .utf8)
        return Data()
    }

    func copies(_ dir: URL, others: [URL] = []) -> StreamCopies {
        StreamCopies(folder: dir, others: others, pause: 0, lengthOf: { (try? String(contentsOf: $0, encoding: .utf8)).flatMap(Double.init) }, run: run)
    }
}

private func settle(_ c: StreamCopies, _ s: StreamedTrack) async throws -> StreamCopies.State {
    for _ in 0..<300 {
        let st = c.state(of: s)
        if st != .waiting && st != .running { return st }
        try await Task.sleep(for: .milliseconds(10))
    }
    return c.state(of: s)
}

private let results = """
{"entries":[{"id":"aaaaaaaaaaa","title":"La Isla Respira (Slowed)","duration":183,"channel":"x"},\
{"id":"bbbbbbbbbbb","title":"La Isla Respira","duration":184,"channel":"Fimiani"},\
{"id":"ccccccccccc","title":"La Isla Respira","duration":184,"channel":"Fimiani - Topic"},{"id":"../../../etc","title":"La Isla Respira","duration":183}]}
"""

@Test func copyIsTheSameRecording() async throws {
    let dir = try folder()
    defer { try? FileManager.default.removeItem(at: dir) }
    let y = Pretend(results, ["ccccccccccc": 190, "bbbbbbbbbbb": 183.25])  // the first turns out to be another version
    let c = y.copies(dir)
    #expect(try await settle(c, isla) == .done(dir.appending(path: "Fimiani - La Isla Respira [spotify-3GCDeC].m4a").path))
    #expect(y.calls.count == 3 && y.calls[0].last == "ytsearch8:DEBY41201082" && y.calls[1].last!.hasSuffix("ccccccccccc"))
    #expect(try FileManager.default.contentsOfDirectory(atPath: dir.path).count == 2)  // the copy and its .json: no leftovers
    let again = Pretend("")
    #expect(try await settle(again.copies(dir), isla) != .failed && again.calls.isEmpty)  // kept: never fetched twice
}

@Test func copyFetchedByTitleServesTheStream() async throws {
    let engine = try folder(), dir = try folder()
    defer { for d in [engine, dir] { try? FileManager.default.removeItem(at: d) } }
    let g = StreamedTrack.guessed(title: isla.title, artist: isla.artist, length: 183)
    let f = engine.appending(path: StreamCopies.stem(g) + ".m4a")
    try "183.21".write(to: f, atomically: true, encoding: .utf8)
    let y = Pretend(results)
    #expect(y.copies(dir, others: [engine]).cached(isla)?.lastPathComponent == f.lastPathComponent)
    var radio = isla
    radio.length = 150
    #expect(y.copies(dir, others: [engine]).cached(radio) == nil)  // another version
}

@Test func copyFoundByTitlePlaysOnWhileTheExactOneIsLookedFor() async throws {
    let dir = try folder()
    defer { try? FileManager.default.removeItem(at: dir) }
    let c = Pretend(results, ["ccccccccccc": 183.2]).copies(dir)
    let guess = try await settle(c, StreamedTrack.guessed(title: isla.title, artist: isla.artist, length: 183))
    guard case .done = guess else { Issue.record("no copy"); return }
    #expect(c.state(of: isla) == guess)  // never a moment without a file
}

@Test func playingTrackGoesFirst() async throws {
    let dir = try folder()
    defer { try? FileManager.default.removeItem(at: dir) }
    let y = Pretend(#"{"entries":[]}"#)
    y.held = true
    let c = y.copies(dir)
    func track(_ id: String) -> StreamedTrack { StreamedTrack(service: "spotify", id: id, title: id, artist: "", isrc: "isrc-\(id)", length: 100) }
    let loaded = [track("one"), track("two")], playing = track("three")
    for s in loaded { #expect(c.state(of: s) != .failed) }
    while c.state(of: loaded[0]) != .running { try await Task.sleep(for: .milliseconds(5)) }  // its first request is under way
    #expect(c.state(of: playing, playing: true) == .waiting)
    y.gate.signal()
    for _ in 0..<300 where c.state(of: playing, playing: true) != .failed { try await Task.sleep(for: .milliseconds(10)) }
    for s in loaded { #expect(try await settle(c, s) == .failed) }  // back in the queue, not forgotten
    #expect(y.calls.prefix(2).map { $0.last! } == ["ytsearch8:isrc-one", "ytsearch8:isrc-three"])  // it gave way at its next request
}

@Test func failuresAreSaid() async throws {
    let dir = try folder()
    defer { try? FileManager.default.removeItem(at: dir) }
    let none = Pretend(#"{"entries":[]}"#).copies(dir)
    #expect(try await settle(none, isla) == .failed && none.note.contains("No copy found of Fimiani – La Isla Respira"))
    let off = Pretend("", error: "ERROR: getaddrinfo failed").copies(dir)
    if case .offline = try await settle(off, isla) {} else { Issue.record("not offline") }
    #expect(off.note.contains("internet"))
}

@Test func packetCarriesTheCopyAsAFile() async throws {
    let dir = try folder()
    defer { try? FileManager.default.removeItem(at: dir) }
    let c = Pretend(results, ["ccccccccccc": 183.2]).copies(dir)
    let deck = DeckReading(deck: 2, file: "", pos: 1, length: 183.2, play: true, bpm: 126, bpm0: 126, vol: 1, received: 5, title: isla.title,
                           artist: isla.artist, stream: isla)
    let packet = try #require(Packet.make(app: "djay Pro", decks: [deck], now: 5, start: 5))
    func first(_ d: Data) throws -> [String: Any] {
        let o = try #require(try JSONSerialization.jsonObject(with: d) as? [String: Any])
        return try #require((o["decks"] as? [[String: Any]])?.first)
    }
    #expect((try first(c.fill(packet))["stream"] as? [String: Any])?["copy"] as? String == "running")
    _ = try await settle(c, isla)
    let sent = try first(c.fill(packet))
    #expect((sent["file"] as? String)?.hasSuffix("[spotify-3GCDeC].m4a") == true && sent["stream"] == nil && sent["title"] as? String == isla.title)
    let plain = Data(#"{"decks":[{"deck":1,"file":"/x.mp3"}]}"#.utf8)
    #expect(c.fill(plain) == plain)
}

@Test func ytDlpIsOnlyUsedWhenItsChecksumIsRight() async throws {
    let dir = try folder()
    defer { try? FileManager.default.removeItem(at: dir) }
    let source = dir.appending(path: "download"), to = dir.appending(path: "bin/yt-dlp")
    let program = Data("#!/bin/sh\n[ \"$1\" = fail ] && { echo wrong >&2; exit 1; }\necho \"$@\"\n".utf8)
    try program.write(to: source)
    await #expect(throws: StreamCopies.Failure.self) { try await YtDlp.install(from: source, sha256: "00", to: to) }
    #expect(!FileManager.default.fileExists(atPath: to.path))
    try await YtDlp.install(from: source, sha256: Data(SHA256.hash(data: program)).hexString, to: to)
    #expect(String(decoding: try YtDlp.run(to, ["-J", "ytsearch8:a b"]), as: UTF8.self) == "-J ytsearch8:a b\n")
    #expect(throws: StreamCopies.Failure.self) { try YtDlp.run(to, ["fail"]) }
}
