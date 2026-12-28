// The live feed client: connects to the engine's WebSocket (ws://127.0.0.1:8765 by default), keeps
// reconnecting, and keeps the last hello + frame (until an engine without a track connects).
//
// Frames (40 a second) are received and decoded off the main thread: if they were decoded on it, every busy
// moment of the UI (layout, glass, the inspector) would hold them up and the show would stutter. The renderer
// reads `latestFrame` (thread-safe) every display frame; the UI observes the slower fields, updated a few
// times a second.
import Foundation
import Observation
import os

@MainActor
@Observable
public final class LiveFeed {
    public enum State: Equatable, Sendable { case idle, connecting, connected }

    public private(set) var state: State = .idle
    public private(set) var hello: Hello?
    /// Updated a few times a second for the UI.
    public private(set) var time: Double = 0
    public private(set) var phrase: Int = 0
    public private(set) var decks: [DeckInfo] = []
    /// The laser guard's latest actions (laser id → what it did).
    public private(set) var laserGuard: [String: String] = [:]
    /// VirtualDJ on another computer (Amadeus Link): the link's health, else nil.
    public private(set) var link: LinkStatus?
    /// The running show found that OpenAI refuses the key: the warning, else nil.
    public private(set) var aiKey: String?
    /// Frames per second actually received.
    public private(set) var fps: Double = 0
    /// Live mode: the show arc (the night's stage and knobs), else nil.
    public private(set) var arc: ArcStatus?
    /// A timecode show playing live: the expressive pads and the song's feel dial, else nil.
    public private(set) var pads: PadStatus?
    /// The songs that play as a timecode show (nil: an engine without them, or none connected).
    public private(set) var timecodeSongs: [TimecodeSong]?

    /// The newest frame (any thread may read it; the receiver writes it).
    @ObservationIgnored private let box = OSAllocatedUnfairLock<(Frame?, Date)>(initialState: (nil, .distantPast))
    public nonisolated var latestFrame: Frame? { box.withLock { $0.0 } }
    public nonisolated var latestFrameArrival: Date { box.withLock { $0.1 } }
    /// Perform Only: the lights in short (the track card's glow), and when they came.
    @ObservationIgnored private let glowBox = OSAllocatedUnfairLock<([[Float]]?, Date)>(initialState: (nil, .distantPast))
    public nonisolated var latestGlow: ([[Float]]?, Date) { glowBox.withLock { $0 } }

    @ObservationIgnored private var loop: Task<Void, Never>?
    /// Which connection loop is the current one. A loop that was stopped (the lite switch reconnects) can still be
    /// waiting on its last message after the new one has connected: what it says then must not count.
    @ObservationIgnored private var generation = 0
    /// The open connection, to talk back to the engine (the show arc's controls).
    @ObservationIgnored private let socket = OSAllocatedUnfairLock<URLSessionWebSocketTask?>(initialState: nil)
    public let url: URL
    /// Status frames only, a few a second (Perform mode: no 3D stage to feed). Reconnects when it changes.
    public var lite = false {
        didSet {
            guard lite != oldValue, loop != nil else { return }
            stop()
            box.withLock { $0 = (nil, .distantPast) }   // a lite frame has no fixtures: never hand it to the renderer
            start()
        }
    }

    public init(url: URL = URL(string: "ws://127.0.0.1:8765")!) {
        self.url = url
    }

    public func start() {
        guard loop == nil else { return }
        generation += 1
        let url = lite ? self.url.appending(path: "lite") : self.url, box = self.box, glowBox = self.glowBox, socket = self.socket, gen = generation
        loop = Task.detached(priority: .userInitiated) { [weak self] in
            while !Task.isCancelled {
                await Self.receive(url: url, box: box, glowBox: glowBox, socket: socket, feed: self, gen: gen)
                try? await Task.sleep(for: .seconds(1))
            }
        }
    }

    public func stop() {
        loop?.cancel(); loop = nil
        generation += 1
        state = .idle
        decks = []  // (the show they were on is over, or this feed no longer follows it)
    }

    /// Tell the engine something (a JSON object), e.g. `["type": "arc", "knob": ["intensity": 0.7]]`.
    /// Dropped when no engine is connected.
    public func send(_ message: [String: Any]) {
        guard let task = socket.withLock({ $0 }),
              let data = try? JSONSerialization.data(withJSONObject: message),
              let text = String(data: data, encoding: .utf8) else { return }
        task.send(.string(text)) { _ in }
    }

    /// True while frames keep arriving (the engine is sending, i.e. a show runs).
    public var isReceiving: Bool { Date().timeIntervalSince(latestFrameArrival) < 1.5 }

    /// The newest frame, when it carries the fixtures (not a lite status frame).
    public nonisolated var latestFullFrame: Frame? { latestFrame.flatMap { $0.lite ? nil : $0 } }

    /// One connection: receive until it drops. Runs off the main thread.
    private nonisolated static func receive(url: URL, box: OSAllocatedUnfairLock<(Frame?, Date)>,
                                            glowBox: OSAllocatedUnfairLock<([[Float]]?, Date)>,
                                            socket: OSAllocatedUnfairLock<URLSessionWebSocketTask?>, feed: LiveFeed?, gen: Int) async {
        await feed?.set(state: .connecting, gen: gen)
        let task = URLSession.shared.webSocketTask(with: url)
        task.maximumMessageSize = 16 << 20
        task.resume()
        socket.withLock { $0 = task }
        defer { socket.withLock { if $0 === task { $0 = nil } } }
        var connected = false
        var count = 0, since = Date(), lastUI = Date.distantPast, lastPhrase = -1
        do {
            while !Task.isCancelled {
                let msg = try await task.receive()
                let first = !connected
                if !connected { connected = true; await feed?.set(state: .connected, gen: gen); await feed?.set(timecodeSongs: nil, gen: gen) }
                let data: Data
                switch msg {
                case .string(let s): data = Data(s.utf8)
                case .data(let d): data = d
                @unknown default: continue
                }
                guard let m = FeedMessage.decode(data) else { continue }
                switch m {
                case .hello(let h):
                    await feed?.set(hello: h, gen: gen)
                case .timecodeSongs(let s):
                    await feed?.set(timecodeSongs: s, gen: gen)
                case .glow(let fx):
                    glowBox.withLock { $0 = (fx, Date()) }
                case .frame(let f):
                    if first { await feed?.set(hello: nil, gen: gen) }  // the engine greets with its track: it has none, this is the last one's
                    let now = Date()
                    if Task.isCancelled { break }  // stopped: the current loop owns the newest frame
                    box.withLock { $0 = (f, now) }
                    count += 1
                    var fps: Double?
                    if now.timeIntervalSince(since) >= 1 {
                        fps = Double(count) / now.timeIntervalSince(since)
                        count = 0; since = now
                        if UserDefaults.standard.bool(forKey: "gpuStats") {  // development: what the counter shows
                            let line = String(format: "feed counter %.1f fps\n", fps!)
                            let url = FileManager.default.temporaryDirectory.appending(path: "gpu-stats.txt")
                            if let h = try? FileHandle(forWritingTo: url) { h.seekToEndOfFile(); h.write(Data(line.utf8)); try? h.close() }
                        }
                    }
                    // the UI: a few times a second, or at once when the phrase changes
                    if now.timeIntervalSince(lastUI) >= 0.2 || f.phrase != lastPhrase || fps != nil {
                        lastUI = now; lastPhrase = f.phrase
                        let t = f.t, p = f.phrase, d = f.decks, g = f.laserGuard ?? [:], l = f.link, a = f.arc, k = f.aiKey, pd = f.pads
                        // hand the UI its update without waiting: a busy main thread must never hold up the frames
                        Task { @MainActor in feed?.update(gen: gen, time: t, phrase: p, decks: d, guard: g, link: l, arc: a, aiKey: k, pads: pd, fps: fps) }
                    }
                }
            }
        } catch {
            // engine not running (yet) or it went away: try again
        }
        task.cancel(with: .goingAway, reason: nil)
        await feed?.set(state: .connecting, gen: gen)
        await feed?.clearDecks(gen: gen)
    }

    /// The show ended: its decks go. (The next one may be a file, whose frames name no decks.)
    private func clearDecks(gen: Int) { if gen == generation, !decks.isEmpty { decks = [] } }

    private func set(state s: State, gen: Int) { if gen == generation, state != s { state = s } }
    private func set(timecodeSongs s: [TimecodeSong]?, gen: Int) { if gen == generation, timecodeSongs != s { timecodeSongs = s } }
    private func set(hello h: Hello?, gen: Int) { if gen == generation { hello = h } }

    private func update(gen: Int, time t: Double, phrase p: Int, decks d: [DeckInfo]?, guard g: [String: String], link l: LinkStatus?,
                        arc a: ArcStatus?, aiKey k: String?, pads pd: PadStatus?, fps f: Double?) {
        guard gen == generation else { return }
        if l != link { link = l }
        if pd != pads { pads = pd }
        if k != aiKey { aiKey = k }
        if a != arc { arc = a }
        time = t
        let shown = hello?.listed(p, at: t) ?? p
        if shown != phrase { phrase = shown }
        if let d, d != decks { decks = d }
        if g != laserGuard { laserGuard = g }
        if let f { fps = f }
    }
}
