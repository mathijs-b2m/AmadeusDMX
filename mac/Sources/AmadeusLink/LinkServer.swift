// Amadeus Link, on the DJ's laptop: passes VirtualDJ's mix state to the lighting computer over the network.
//
// The AmadeusLink plugin in VirtualDJ sends its packets to this app (UDP 127.0.0.1:9123, as it would to a
// local engine). The app advertises itself with Bonjour (_amadeuslink._tcp, TCP port 7123), pairs with a
// lighting computer through a 4-digit code, and forwards every packet with this laptop's clock and a
// signature. It serves the lighting computer the tracks VirtualDJ has loaded (and only those).
// Protocol: docs/protocols.md (and amadeus/show/link.py, the receiving end).
import AmadeusKit
import CryptoKit
import Foundation
import Network
import Observation

@MainActor
@Observable
final class LinkServer {
    struct Peer: Identifiable {
        let id: String
        var address: String
        var since = Date()
        var packets = 0
    }

    private(set) var isOn = false
    /// Kept from one start to the next, so a lighting computer that knows it needn't ask again; New Code changes it.
    private(set) var code = LinkServer.keptCode()
    private(set) var peers: [Peer] = []
    private(set) var lastPluginPacket: Date = .distantPast
    private(set) var deckSummary = ""
    /// The DJ software sending the decks: the VirtualDJ plugin, or `amadeus probe NAME --emit` (which names it).
    private(set) var djApp = "VirtualDJ"
    private(set) var error: String?
    /// Why the DJ software can't reach this app (its port is taken), nil while it can. Kept apart from `error`:
    /// switching Link on or off doesn't clear it, only listening again does.
    private(set) var pluginError: String?
    private(set) var tracksServed = 0

    /// The DJ software on this laptop: VirtualDJ sends through its plugin; djay Pro and Mixxx Amadeus Link reads itself.
    enum Software: String, CaseIterable, Identifiable {
        case virtualDJ = "virtualdj", djay, mixxx
        var id: String { rawValue }
        var title: String {
            switch self {
            case .virtualDJ: "VirtualDJ"
            case .djay: "djay Pro"
            case .mixxx: "Mixxx"
            }
        }
    }

    private(set) var software: Software = .virtualDJ
    /// What the DJ should know or do for the chosen DJ software ("" when all is well).
    private(set) var readerNote = ""
    @ObservationIgnored private var reader: DJReader?
    @ObservationIgnored private var pump: DispatchSourceTimer?

    /// Whether Link fetches copies of streamed tracks (Spotify) itself, for the lighting computer. Off by default.
    private(set) var copiesOn = false
    private(set) var copiesBusy = false  // yt-dlp is being fetched
    private(set) var copiesNote = ""
    @ObservationIgnored private var copies: StreamCopies?

    @ObservationIgnored private let net = LinkNet()
    /// Updates (Sparkle; a release build only): never while a lighting computer is connected.
    let updates = Updates()
    static let servicePort: UInt16 = 7123

    init() {
        updates.isBusy = { [weak self] in !(self?.peers.isEmpty ?? true) }
        if let fixed = UserDefaults.standard.string(forKey: "code"), fixed.count == 4 { code = fixed }  // -code 1234 (tests)
        net.onPlugin = { [weak self] summary, app in Task { @MainActor in self?.plugin(summary, app: app) } }
        net.onPeers = { [weak self] peers in
            Task { @MainActor in
                self?.peers = peers
                if peers.isEmpty { self?.updates.becameIdle() }  // an update that waited for the lighting computer
            }
        }
        net.onError = { [weak self] e in Task { @MainActor in self?.error = e.isEmpty ? nil : e } }
        net.onPluginError = { [weak self] e in Task { @MainActor in self?.pluginError = e } }
        net.onServed = { [weak self] in Task { @MainActor in self?.tracksServed += 1 } }
        net.code = code
        let pluginPort = UInt16(UserDefaults.standard.integer(forKey: "pluginPort"))   // -pluginPort 9124 (tests)
        net.startPlugin(port: pluginPort > 0 ? pluginPort : 9123)
        if UserDefaults.standard.object(forKey: "linkOn") as? Bool ?? true { setOn(true) }
        if UserDefaults.standard.bool(forKey: "streamCopies") { setCopies(true) }
        setSoftware(UserDefaults.standard.string(forKey: "djSoftware").flatMap(Software.init(rawValue:)) ?? .virtualDJ)
    }

    /// Which DJ software to pass on. djay Pro and Mixxx are read here, 50 times a second, into the plugin's packets.
    func setSoftware(_ s: Software) {
        UserDefaults.standard.set(s.rawValue, forKey: "djSoftware")
        software = s
        pump?.cancel()
        pump = nil
        reader?.stop()
        reader = nil
        readerNote = ""
        net.setPluginOn(s == .virtualDJ)
        guard s != .virtualDJ else { return }
        let r: DJReader = s == .djay ? Djay() : Mixxx()
        reader = r
        let start = monotonic()
        let timer = DispatchSource.makeTimerSource(queue: DispatchQueue(label: "amadeus.link.reader", qos: .userInteractive))
        var noted = 0.0
        timer.schedule(deadline: .now(), repeating: .milliseconds(20), leeway: .milliseconds(1))
        timer.setEventHandler { [weak self, net] in
            let now = monotonic()
            let decks = r.decks(at: now)
            if !decks.isEmpty, let packet = Packet.make(app: r.app, decks: decks, now: now, start: start) { net.send(packet) }
            if now - noted > 0.5 {
                noted = now
                let note = r.note, summary = r.summary(at: now)
                Task { @MainActor in
                    guard self?.reader === r else { return }
                    self?.readerNote = note
                    self?.deckSummary = self?.copies == nil ? summary : summary.replacingOccurrences(of: DeckReading.fetchedThere, with: "copied by Link")
                    // (every deck, also those not passed on)
                }
            }
        }
        timer.resume()
        pump = timer
    }

    /// Fetching copies on this laptop, on or off. On needs yt-dlp: fetched first, when it isn't here yet.
    func setCopies(_ on: Bool) {
        UserDefaults.standard.set(on, forKey: "streamCopies")
        copiesOn = on
        copiesNote = ""
        copies?.stop()
        copies = nil
        net.setCopies(nil)
        guard on, !copiesBusy else { return }
        guard YtDlp.installed else {
            copiesBusy = true
            Task {
                var why: String?
                do { try await YtDlp.install() } catch { why = (error as? StreamCopies.Failure)?.message ?? error.localizedDescription }
                copiesBusy = false
                guard copiesOn else { return }
                if let why { setCopies(false); copiesNote = why } else { setCopies(true) }
            }
            return
        }
        let c = StreamCopies()
        copies = c
        net.setCopies(c)
    }

    var djConnected: Bool { Date().timeIntervalSince(lastPluginPacket) < 1.5 }

    func setOn(_ on: Bool) {
        UserDefaults.standard.set(on, forKey: "linkOn")
        isOn = on
        error = nil
        if on { net.startService(port: Self.servicePort, name: Host.current().localizedName ?? "DJ") } else { net.stopService() }
    }

    func renewCode() {
        code = Self.newCode()
        UserDefaults.standard.set(code, forKey: "pairingCode")
        net.code = code
    }

    func disconnect(_ id: String) { net.drop(id) }

    private func plugin(_ summary: String, app: String) {
        lastPluginPacket = Date()
        if let copies { copiesNote = copies.note }
        if software == .virtualDJ { deckSummary = summary }  // a reader of our own writes its own (every deck)
        djApp = app
    }

    /// The code Link had last time (the first time: a new one).
    static func keptCode(_ d: UserDefaults = .standard) -> String {
        if let c = d.string(forKey: "pairingCode"), c.count == 4, c.allSatisfy({ $0.isASCII && $0.isNumber }) { return c }
        let c = newCode()
        d.set(c, forKey: "pairingCode")
        return c
    }

    static func newCode() -> String { String(format: "%04d", Int.random(in: 0...9999)) }
}

/// After a wrong code an address waits before its next try: the code stays the same for weeks, so nobody on the
/// network gets to run through all ten thousand.
struct CodeBrake {
    static let wait = 3.0
    private var until: [String: Double] = [:]

    func allows(_ address: String, now: Double = monotonic()) -> Bool { now >= until[address] ?? 0 }

    mutating func wrong(_ address: String, now: Double = monotonic()) {
        until = until.filter { $0.value > now }
        until[address] = now + Self.wait
    }
}

/// The networking, on its own queue (never the main thread: the forwarding must stay on time).
final class LinkNet: @unchecked Sendable {
    var code = "0000"
    private var brake = CodeBrake()
    var onPlugin: ((String, String) -> Void)?
    var onPeers: (([LinkServer.Peer]) -> Void)?
    var onError: ((String) -> Void)?
    /// The plugin's port: a message while it can't be opened, nil once it is.
    var onPluginError: ((String?) -> Void)?
    var onServed: (() -> Void)?

    private let q = DispatchQueue(label: "amadeus.link", qos: .userInteractive)
    private var pluginListener: NWListener?
    private var service: NWListener?
    private struct Session {
        var key: SymmetricKey
        var udp: NWConnection
        var control: NWConnection
        var address: String
        var since = Date()
        var packets = 0
    }
    private var sessions: [String: Session] = [:]
    private var allowed: Set<String> = []          // files the plugin has reported: the only ones served
    private var seq: Int64 = 0
    private var lastSummary = Date.distantPast
    private var hashes: [String: (size: Int, mtime: Double, sha: String)] = [:]

    // MARK: VirtualDJ's plugin (local)

    /// Listens for the plugin on 127.0.0.1. Another program may hold the port (a lighting engine started on this
    /// laptop before Link): then it tries again every two seconds, until it's free.
    func startPlugin(port: UInt16) {
        let params = NWParameters.udp
        params.requiredLocalEndpoint = .hostPort(host: "127.0.0.1", port: NWEndpoint.Port(rawValue: port)!)
        params.allowLocalEndpointReuse = true
        let busy = "Port \(port) is taken: the DJ software can't reach Link. Quit a lighting engine running on this laptop (Amadeus DMX's own live show); Link tries again by itself."
        do {
            let l = try NWListener(using: params)
            l.newConnectionHandler = { [weak self] c in
                c.start(queue: self?.q ?? .main)
                self?.receivePlugin(c)
            }
            l.stateUpdateHandler = { [weak self, weak l] st in
                switch st {
                case .ready:
                    self?.onPluginError?(nil)
                case .failed, .waiting:
                    l?.cancel()
                    self?.onPluginError?(busy)
                    self?.q.asyncAfter(deadline: .now() + 2) { self?.startPlugin(port: port) }
                default: break
                }
            }
            l.start(queue: q)
            pluginListener = l
        } catch {
            onPluginError?(busy)
            q.asyncAfter(deadline: .now() + 2) { [weak self] in self?.startPlugin(port: port) }
        }
    }

    /// VirtualDJ's streamed tracks (Spotify): named from its database before they're passed on.
    private let vdjStreams = VirtualDJStreams()

    /// Whether VirtualDJ's plugin is the DJ software passed on (another one is read by Amadeus Link itself).
    var pluginOn = true

    func setPluginOn(_ on: Bool) { q.async { [weak self] in self?.pluginOn = on } }

    /// Copies of streamed tracks, when Link fetches them.
    private var copies: StreamCopies?

    func setCopies(_ c: StreamCopies?) { q.async { [weak self] in self?.copies = c } }

    /// A packet Amadeus Link made itself (djay Pro, Mixxx), passed on like the plugin's.
    func send(_ packet: Data) { q.async { [weak self] in self?.forward(packet) } }

    private func receivePlugin(_ c: NWConnection) {
        c.receiveMessage { [weak self] data, _, _, err in
            guard let self else { return }
            if let data, !data.isEmpty, self.pluginOn { self.forward(self.vdjStreams.enrich(data)) }
            if err == nil { self.receivePlugin(c) }
        }
    }

    /// One plugin packet: remember its files, then send it on, stamped and signed, to every lighting computer.
    private func forward(_ packet: Data) {
        let plugin = copies?.fill(packet) ?? packet
        let now = DispatchTime.now().uptimeNanoseconds
        if let obj = try? JSONSerialization.jsonObject(with: plugin) as? [String: Any], let decks = obj["decks"] as? [[String: Any]] {
            for d in decks { if let f = d["file"] as? String, !f.isEmpty { allowed.insert(f) } }
            if Date().timeIntervalSince(lastSummary) > 0.5 {
                lastSummary = Date()
                let s = decks.map { d in
                    let file = (d["file"] as? String) ?? ""
                    let name = d["stream"] != nil
                        ? "\((d["artist"] as? String) ?? "") – \((d["title"] as? String) ?? "")  (\(((d["stream"] as? [String: Any])?["service"] as? String ?? "stream").capitalized): \(copies == nil ? DeckReading.fetchedThere : "copied by Link"))"
                        : file.isEmpty ? "streamed, not named yet: dark" : (file.split(separator: "/").last.map(String.init) ?? "–")
                    return "\(d["deck"] ?? "?"): \((d["play"] as? Int) == 1 ? "▶" : "■") \(name)"
                }.joined(separator: "\n")
                onPlugin?(s, (obj["app"] as? String) ?? "VirtualDJ")
            }
        }
        guard !sessions.isEmpty else { return }
        seq += 1
        var payload = Data("{\"s\":\(seq),\"ts\":\(now),\"d\":".utf8)
        payload.append(plugin)
        payload.append(Data("}".utf8))
        for (id, var s) in sessions {
            var signed = payload
            signed.append(Data("|".utf8))
            signed.append(Data(Self.sign(s.key, payload).utf8))
            s.udp.send(content: signed, completion: .idempotent)
            s.packets += 1
            sessions[id] = s
        }
    }

    // MARK: the service (Bonjour, pairing, tracks)

    /// Advertises Link and accepts lighting computers. All on Link's own queue: a stop queued before a start once
    /// cancelled the new listener (Link then wasn't reachable). A port that isn't free yet (Link just restarted)
    /// is tried again every two seconds, as long as Link is on.
    func startService(port: UInt16, name: String) {
        q.async { [self] in
            serviceWanted = (port, name)
            stopNow()
            listen(port: port, name: name)
        }
    }

    private var serviceWanted: (port: UInt16, name: String)?

    private func listen(port: UInt16, name: String) {
        let retry = { [weak self] in
            self?.q.asyncAfter(deadline: .now() + 2) {
                guard let self, let w = self.serviceWanted, w.port == port, self.service == nil else { return }
                self.listen(port: port, name: name)
            }
        }
        do {
            let params = NWParameters.tcp
            params.allowLocalEndpointReuse = true
            let l = try NWListener(using: params, on: NWEndpoint.Port(rawValue: port)!)
            l.service = NWListener.Service(name: name, type: "_amadeuslink._tcp")
            l.newConnectionHandler = { [weak self] c in
                c.start(queue: self?.q ?? .main)
                self?.readLines(c, buffer: Data()) { msg, rest in self?.handshake(c, msg, rest) }
            }
            l.stateUpdateHandler = { [weak self, weak l] st in
                switch st {
                case .ready:
                    self?.onError?("")
                case .failed(let e), .waiting(let e):
                    l?.cancel()
                    if self?.service === l { self?.service = nil }
                    self?.onError?("Can’t advertise yet: \(e.localizedDescription). Trying again …")
                    retry()
                default: break
                }
            }
            l.start(queue: q)
            service = l
        } catch {
            onError?("Can’t advertise yet: \(error.localizedDescription). Trying again …")
            retry()
        }
    }

    func stopService() {
        q.async { [self] in
            serviceWanted = nil
            stopNow()
        }
    }

    private func stopNow() {
        service?.cancel(); service = nil
        for s in sessions.values { s.udp.cancel(); s.control.cancel() }
        sessions = [:]
        publish()
    }

    func drop(_ id: String) {
        q.async { [self] in
            if let s = sessions.removeValue(forKey: id) { s.udp.cancel(); s.control.cancel() }
            publish()
        }
    }

    private func publish() {
        let peers = sessions.map { LinkServer.Peer(id: $0.key, address: $0.value.address, since: $0.value.since,
                                                   packets: $0.value.packets) }
        onPeers?(peers.sorted { $0.since < $1.since })
    }

    /// Reads one JSON line, then hands it over with whatever came after it.
    private func readLines(_ c: NWConnection, buffer: Data, _ handle: @escaping ([String: Any], Data) -> Void) {
        if let nl = buffer.firstIndex(of: 0x0A) {
            let line = buffer[buffer.startIndex..<nl], rest = Data(buffer[buffer.index(after: nl)...])
            if let obj = try? JSONSerialization.jsonObject(with: line) as? [String: Any] { handle(obj, rest) } else { c.cancel() }
            return
        }
        c.receive(minimumIncompleteLength: 1, maximumLength: 65536) { [weak self] data, _, done, err in
            guard let self, err == nil, let data, !data.isEmpty else { c.cancel(); return }
            self.readLines(c, buffer: buffer + data, handle)
            _ = done
        }
    }

    private func send(_ c: NWConnection, _ obj: [String: Any], then: (() -> Void)? = nil) {
        var d = (try? JSONSerialization.data(withJSONObject: obj)) ?? Data()
        d.append(0x0A)
        c.send(content: d, completion: .contentProcessed { _ in then?() })
    }

    private func handshake(_ c: NWConnection, _ first: [String: Any], _ rest: Data) {
        if first["file"] != nil { serveFile(c, first); return }
        guard first["hello"] as? String == "amadeus", let cn = first["nonce"] as? String else { c.cancel(); return }
        let sn = Self.randomHex()
        send(c, ["v": 1, "name": Host.current().localizedName ?? "DJ", "nonce": sn])
        readLines(c, buffer: rest) { [weak self] msg, rest in
            guard let self else { return }
            let code = self.code
            guard case .hostPort(let host, _) = c.currentPath?.remoteEndpoint ?? c.endpoint else { c.cancel(); return }
            guard self.brake.allows("\(host)") else {
                self.send(c, ["ok": false, "error": "wrong pairing code just now: try again in a few seconds"]) { c.cancel() }
                return
            }
            guard let proof = msg["proof"] as? String, let udpPort = msg["udp"] as? Int,
                  proof == Self.hmac(code, "pair", sn, cn).hexString else {
                self.brake.wrong("\(host)")
                self.send(c, ["ok": false, "error": "wrong pairing code"]) { c.cancel() }
                return
            }
            let key = SymmetricKey(data: Self.hmac(code, "key", sn, cn))
            let id = Self.randomHex().prefix(12).description
            let udp = NWConnection(host: host, port: NWEndpoint.Port(rawValue: UInt16(udpPort))!, using: .udp)
            udp.start(queue: self.q)
            self.sessions[id] = Session(key: key, udp: udp, control: c, address: "\(host)")
            self.send(c, ["ok": true, "session": id])
            self.publish()
            self.keepalive(c, id: id, buffer: rest)
        }
    }

    private func keepalive(_ c: NWConnection, id: String, buffer: Data) {
        readLines(c, buffer: buffer) { [weak self] msg, rest in
            guard let self else { return }
            if let n = msg["ping"] { self.send(c, ["pong": n]) }
            self.keepalive(c, id: id, buffer: rest)
        }
        c.stateUpdateHandler = { [weak self] st in
            switch st {
            case .failed, .cancelled:
                self?.q.async {
                    if let s = self?.sessions.removeValue(forKey: id) { s.udp.cancel() }
                    self?.publish()
                }
            default: break
            }
        }
    }

    private func serveFile(_ c: NWConnection, _ req: [String: Any]) {
        guard let path = req["file"] as? String, let sid = req["session"] as? String, let s = sessions[sid],
              let auth = req["auth"] as? String,
              auth == HMAC<SHA256>.authenticationCode(for: Data(("file" + path).utf8), using: s.key).hexString else {
            send(c, ["ok": false, "error": "not allowed"]) { c.cancel() }
            return
        }
        guard allowed.contains(path), let data = FileManager.default.contents(atPath: path),
              let attrs = try? FileManager.default.attributesOfItem(atPath: path) else {
            send(c, ["ok": false, "error": "not a track the DJ software has loaded"]) { c.cancel() }
            return
        }
        let mtime = (attrs[.modificationDate] as? Date)?.timeIntervalSince1970 ?? 0
        let sha: String
        if let h = hashes[path], h.size == data.count, h.mtime == mtime { sha = h.sha } else {
            sha = SHA256.hash(data: data).hexString
            hashes[path] = (data.count, mtime, sha)
        }
        send(c, ["ok": true, "size": data.count, "mtime": mtime, "sha256": sha])
        c.send(content: data, completion: .contentProcessed { [weak self] _ in
            c.cancel()
            self?.onServed?()
        })
    }

    // MARK: crypto (same as amadeus/link.py)

    static func hmac(_ code: String, _ parts: String...) -> Data {
        var h = HMAC<SHA256>(key: SymmetricKey(data: Data(code.utf8)))
        for p in parts { h.update(data: Data(p.utf8)) }
        return Data(h.finalize())
    }

    static func sign(_ key: SymmetricKey, _ payload: Data) -> String {
        Data(HMAC<SHA256>.authenticationCode(for: payload, using: key)).prefix(16).hexString
    }

    static func randomHex() -> String {
        (0..<16).map { _ in String(format: "%02x", UInt8.random(in: 0...255)) }.joined()
    }
}

extension Data {
    var hexString: String { map { String(format: "%02x", $0) }.joined() }
}

extension Sequence where Element == UInt8 {
    var hexString: String { map { String(format: "%02x", $0) }.joined() }
}
