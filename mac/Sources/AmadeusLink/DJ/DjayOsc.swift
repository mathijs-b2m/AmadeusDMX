// djay Pro 6's OSC output on the DJ laptop: what djay itself sends about its decks, over UDP (a port of
// amadeus/show/sources/djay_osc.py: the same messages, the same clock; change them together).
//
// djay Pro ▸ Settings ▸ Advanced ▸ OSC: Start Sending. Its default target is this computer, port 10000, where Link
// listens (on 127.0.0.1 only: djay runs on this laptop). About 50 times a second per deck it sends the position; the
// track, play state, tempo and faders only when they change. No macOS permission is needed for any of it.
import Foundation

/// One OSC argument, as far as djay uses them.
enum OscValue: Equatable {
    case number(Double), text(String), flag(Bool), other

    var double: Double? {
        switch self {
        case .number(let v): v
        case .flag(let b): b ? 1 : 0
        default: nil
        }
    }
    var string: String { if case .text(let s) = self { s } else { "" } }
}

/// A deck's position from djay's `playback/time` messages: each arrives late by a few ms, never early, so over the
/// last half second the one predicting the furthest position is the least late.
struct OscClock {
    static let keep = 0.5
    static let jump = 0.1  // this far from where the deck should be: the DJ moved the playhead
    static let movedFor = 0.12  // the time stood still for this long (6 messages): the deck doesn't play

    private(set) var seen: [(at: Double, pos: Double)] = []
    private(set) var last: Double?
    private(set) var moved = -1e9  // when the time last changed
    private(set) var heard = -1e9  // when its last message arrived
    private(set) var speed = 1.0

    mutating func add(_ pos: Double, _ t: Double) {
        if let last, abs(pos - last) > 1e-5 { moved = t }
        let playing = t - moved < Self.movedFor
        heard = t
        if !seen.isEmpty, abs(pos - at(t, playing: playing)) > Self.jump { seen.removeAll() }
        last = pos
        seen.append((t, pos))
        seen.removeAll { t - $0.at > Self.keep }
    }

    mutating func setSpeed(_ s: Double, _ t: Double) {
        guard s > 0, abs(s - speed) > 1e-4 else { return }
        if !seen.isEmpty { seen = [(t, at(t, playing: true))] }
        speed = s
    }

    func at(_ t: Double, playing: Bool) -> Double {
        guard let newest = seen.last else { return last ?? 0 }
        return playing ? seen.map { $0.pos + (t - $0.at) * speed }.max()! : newest.pos
    }
}

/// One djay deck as its OSC messages say. nil: not heard yet.
struct OscDeck {
    static let silent = 1.0  // no time message at all for this long: the deck doesn't play either

    var title: String?
    var artist: String?
    var loaded: Bool?
    var duration = 0.0
    var songBpm = 0.0  // the track's own tempo
    var bpm = 0.0  // as it plays now
    var playing: Bool?
    var started = -1e9  // when `playing` last turned on
    var line = 1.0
    var external = 1.0  // an external mixer's line fader (djay hears it over MIDI)
    var clock = OscClock()

    var speed: Double { bpm > 1 && songBpm > 1 ? bpm / songBpm : 1 }

    /// djay hasn't named a track on it since we listen, nor said that it is empty: it may have one.
    var nameless: Bool { title == nil && loaded != false }
    /// A track is surely on it (it isn't at 0:00, as an empty deck is), but we began listening after djay named it.
    var unnamed: Bool { nameless && (clock.last ?? 0) > 0 }

    /// Playing: djay says so (or hasn't said) and its time moves (or it just started).
    func play(_ t: Double) -> Bool {
        if playing == false { return false }
        let since = max(clock.moved, playing == true ? started : -1e9)
        if t - since < OscClock.movedFor { return true }
        return clock.heard - since < OscClock.movedFor && t - since < Self.silent
    }

    func pos(_ t: Double) -> Double { clock.at(t, playing: play(t)) }
}

final class DjayOsc: @unchecked Sendable {
    static let port: UInt16 = 10000  // where djay sends to: its own default
    static let replyPort: UInt16 = 10001  // where djay listens for requests, if the DJ typed one in (none by default)
    static let freshFor = 0.5  // djay sends 50 times a second: this long without a message, it stopped sending

    private let lock = NSLock()
    private var decksNow: [Int: OscDeck] = [:]
    private var xfader: Double?
    private var last = -1e9
    private var asked = -1e9
    private var running = true
    private var taken = false
    private var fd: Int32 = -1

    init(port: UInt16 = DjayOsc.port, listen: Bool = true) {
        guard listen else { return }
        let t = Thread { [weak self] in Self.listen(port) { self } }
        t.name = "djay osc"
        t.qualityOfService = .userInteractive
        t.start()
    }

    var decks: [Int: OscDeck] { lock.withLock { decksNow } }
    var crossfader: Double { lock.withLock { xfader ?? 0.5 } }
    /// Another program holds the port (Amadeus DMX's own live show on this laptop).
    var portTaken: Bool { lock.withLock { taken } }

    func fresh(_ t: Double) -> Bool { lock.withLock { t - last < Self.freshFor } }

    func stop() { lock.withLock { running = false } }

    // MARK: the socket

    private var isRunning: Bool { lock.withLock { running } }

    /// Until it stops; a port that is taken is tried again every two seconds.
    private static func listen(_ port: UInt16, _ owner: () -> DjayOsc?) {
        var fd: Int32 = -1
        defer { if fd >= 0 { close(fd) } }
        var buffer = [UInt8](repeating: 0, count: 65536)
        while let me = owner(), me.isRunning {
            if fd < 0 {
                fd = open(port)
                me.lock.withLock { me.taken = fd < 0; me.fd = fd }
                if fd < 0 { Thread.sleep(forTimeInterval: 2); continue }
            }
            let n = recv(fd, &buffer, buffer.count, 0)  // back after 0.5 s without a message
            if n > 0 { me.packet(buffer[0..<n], monotonic()) }
        }
        owner()?.lock.withLock { owner()?.fd = -1 }
    }

    private static func address(_ port: UInt16) -> sockaddr_in {
        var a = sockaddr_in()
        a.sin_len = UInt8(MemoryLayout<sockaddr_in>.size)
        a.sin_family = sa_family_t(AF_INET)
        a.sin_port = port.bigEndian
        a.sin_addr.s_addr = inet_addr("127.0.0.1")
        return a
    }

    private static func open(_ port: UInt16) -> Int32 {
        let fd = socket(AF_INET, SOCK_DGRAM, 0)
        guard fd >= 0 else { return -1 }
        var wait = timeval(tv_sec: 0, tv_usec: 500_000)
        setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &wait, socklen_t(MemoryLayout<timeval>.size))
        var a = address(port)
        let ok = withUnsafePointer(to: &a) {
            $0.withMemoryRebound(to: sockaddr.self, capacity: 1) { bind(fd, $0, socklen_t(MemoryLayout<sockaddr_in>.size)) }
        }
        if ok != 0 { close(fd); return -1 }
        return fd
    }

    /// Ask djay to send everything again (titles, play state, faders), at most once a second. Only answered when
    /// the DJ typed 10001 as djay's listen port.
    func askAll(_ t: Double) {
        lock.lock(); defer { lock.unlock() }
        guard fd >= 0, t - asked >= 1 else { return }
        asked = t
        let request = Self.padded("/djay/request/dumpAll") + Self.padded(",")
        var a = Self.address(Self.replyPort)
        _ = withUnsafePointer(to: &a) {
            $0.withMemoryRebound(to: sockaddr.self, capacity: 1) {
                sendto(fd, request, request.count, 0, $0, socklen_t(MemoryLayout<sockaddr_in>.size))
            }
        }
    }

    // MARK: messages

    func packet(_ data: ArraySlice<UInt8>, _ t: Double) {
        for (address, args) in Self.parse(data) { handle(address, args, t) }
    }

    func handle(_ address: String, _ args: [OscValue], _ t: Double) {
        lock.lock(); defer { lock.unlock() }
        last = t
        guard let v = args.first else { return }
        if address == "/djay/mixer/crossfader" {
            xfader = v.double ?? xfader
            return
        }
        guard let (n, what) = Self.deck(address) else { return }
        var d = decksNow[n] ?? OscDeck()
        defer { decksNow[n] = d }
        let x = v.double
        switch what {
        case "playback/time": if let x { d.clock.add(x, t) }
        case "playback/bpm":
            if let x { d.bpm = x; d.clock.setSpeed(d.speed, t) }
        case "playback/playing":
            let on = (x ?? 0) != 0
            if on, d.playing != true { d.started = t }
            d.playing = on
        case "song/title": d.title = Self.text(v.string)
        case "song/artist": d.artist = Self.text(v.string)
        case "song/loaded":
            d.loaded = (x ?? 0) != 0
            if d.loaded == false {  // ejected, or a new track coming (its title follows in a few ms)
                d.title = nil
                d.artist = nil
                d.duration = 0
                d.songBpm = 0
            }
        case "song/duration": d.duration = x ?? 0
        case "song/bpm":
            if let x { d.songBpm = x; d.clock.setSpeed(d.speed, t) }
        case "lineFader": d.line = x ?? d.line
        case "externalLineFader": d.external = x ?? d.external
        default: break
        }
    }

    /// "/djay/turntable1/song/title" and "/djay/mixer/turntable1/lineFader" → (1, the rest).
    static func deck(_ address: String) -> (Int, String)? {
        var s = Substring(address)
        guard s.hasPrefix("/djay/") else { return nil }
        s = s.dropFirst(6)
        if s.hasPrefix("mixer/") { s = s.dropFirst(6) }
        guard s.hasPrefix("turntable") else { return nil }
        s = s.dropFirst(9)
        guard let slash = s.firstIndex(of: "/"), let n = Int(s[..<slash]) else { return nil }
        return (n, String(s[s.index(after: slash)...]))
    }

    static func padded(_ s: String) -> [UInt8] {
        let b = Array(s.utf8)
        return b + [UInt8](repeating: 0, count: 4 - b.count % 4)
    }

    /// One OSC packet → its messages (bundles opened). A bad packet gives nothing.
    static func parse(_ data: ArraySlice<UInt8>, depth: Int = 0) -> [(String, [OscValue])] {
        let b = Array(data)
        var i = 0
        func string() -> String? {
            guard i < b.count, let end = b[i...].firstIndex(of: 0) else { return nil }
            defer { i = (end + 4) & ~3 }
            return String(String.UnicodeScalarView(b[i..<end].map { UnicodeScalar($0) }))  // Latin-1
        }
        func bits(_ n: Int) -> UInt64? {
            guard i + n <= b.count else { return nil }
            defer { i += n }
            return b[i..<(i + n)].reduce(0) { $0 << 8 | UInt64($1) }
        }
        guard let address = string() else { return [] }
        if address == "#bundle" {
            guard depth < 8 else { return [] }
            var out: [(String, [OscValue])] = []
            i = 16
            while let n = bits(4).map(Int.init), n > 0, i + n <= b.count {
                out += parse(b[i..<(i + n)], depth: depth + 1)
                i += n
            }
            return out
        }
        guard i < b.count else { return [(address, [])] }
        guard let tags = string() else { return [] }
        var args: [OscValue] = []
        for tag in tags.dropFirst() {
            switch tag {
            case "i": guard let v = bits(4) else { return [] }; args.append(.number(Double(Int32(bitPattern: UInt32(v)))))
            case "f": guard let v = bits(4) else { return [] }; args.append(.number(Double(Float(bitPattern: UInt32(v)))))
            case "h": guard let v = bits(8) else { return [] }; args.append(.number(Double(Int64(bitPattern: v))))
            case "d": guard let v = bits(8) else { return [] }; args.append(.number(Double(bitPattern: v)))
            case "s": guard let s = string() else { return [] }; args.append(.text(s))
            case "T", "F": args.append(.flag(tag == "T"))
            case "b":
                guard let n = bits(4).map(Int.init), i + n <= b.count else { return [] }
                i = (i + n + 3) & ~3
                args.append(.other)
            default: return []  // a type we don't know: the rest can't be read
            }
        }
        return args.contains { $0.double.map { !$0.isFinite } ?? false } ? [] : [(address, args)]
    }

    /// djay's text: ASCII, other characters as '\303\251' (octal bytes of UTF-8, else Latin-1; decimal code points
    /// when octal can't be), past Latin-1 as '\u015e' (UTF-16). As text() in djay_osc.py.
    static func text(_ s: String) -> String {
        guard s.contains("\\") else { return s }
        let c = Array(s.unicodeScalars)
        func digits(_ i: Int) -> String? {
            guard i + 4 <= c.count, c[i] == "\\", c[(i + 1)..<(i + 4)].allSatisfy({ ("0"..."9").contains($0) }) else { return nil }
            return String(String.UnicodeScalarView(c[(i + 1)..<(i + 4)]))
        }
        func unit(_ i: Int) -> UInt16? {
            guard i + 6 <= c.count, c[i] == "\\", c[i + 1] == "u", c[(i + 2)..<(i + 6)].allSatisfy({ $0.properties.isASCIIHexDigit })
            else { return nil }
            return UInt16(String(String.UnicodeScalarView(c[(i + 2)..<(i + 6)])), radix: 16)
        }
        var out = "", i = 0
        while i < c.count {
            var units: [UInt16] = []
            while let u = unit(i) { units.append(u); i += 6 }
            if !units.isEmpty { out += String(decoding: units, as: UTF16.self); continue }
            var codes: [String] = []
            while let d = digits(i) { codes.append(d); i += 4 }
            if !codes.isEmpty {
                let octal = codes.compactMap { Int($0, radix: 8) }
                if octal.count == codes.count {
                    let raw = octal.map { UInt8($0 & 0xFF) }
                    out += String(bytes: raw, encoding: .utf8) ?? String(String.UnicodeScalarView(raw.map { UnicodeScalar($0) }))
                } else {
                    out += String(String.UnicodeScalarView(codes.compactMap { UInt32($0).flatMap(UnicodeScalar.init) }))
                }
                continue
            }
            out.unicodeScalars.append(c[i])
            i += 1
        }
        return out
    }
}
