// Switching Perform Only off reconnects the feed (lite → full): the stopped connection must not mark the new one
// as gone, or the Night and Director panels say "No Show Running" during a show.
import Foundation
import Network
import Testing

@testable import AmadeusKit

/// A stand-in engine feed on a free local port: every client gets a status frame every 20 ms.
private final class FakeFeed: @unchecked Sendable {
    let listener: NWListener
    private let queue = DispatchQueue(label: "fake-feed")
    private var clients: [NWConnection] = []

    func stop() { queue.sync { listener.cancel(); clients.forEach { $0.cancel() } } }

    init(decks: String = "") throws {
        let params = NWParameters.tcp
        params.defaultProtocolStack.applicationProtocols.insert(NWProtocolWebSocket.Options(), at: 0)
        listener = try NWListener(using: params, on: .any)
        listener.newConnectionHandler = { [queue, weak self] c in
            c.start(queue: queue)
            self?.clients.append(c)
            let frame = Data(#"{"type": "frame", "lite": true, "t": 1.0, "phrase": 0\#(decks)}"#.utf8)
            func tick() {
                let meta = NWProtocolWebSocket.Metadata(opcode: .text)
                let ctx = NWConnection.ContentContext(identifier: "frame", metadata: [meta])
                c.send(content: frame, contentContext: ctx, completion: .contentProcessed { error in
                    if error == nil { queue.asyncAfter(deadline: .now() + 0.02, execute: tick) }
                })
            }
            tick()
        }
    }

    func start() async throws -> UInt16 {
        listener.start(queue: queue)
        for _ in 0..<100 {
            if let port = listener.port?.rawValue, port != 0 { return port }
            try await Task.sleep(for: .milliseconds(20))
        }
        throw CancellationError()
    }
}

@MainActor
@Test func liteSwitchKeepsTheFeedConnected() async throws {
    let server = try FakeFeed()
    defer { server.listener.cancel() }
    let port = try await server.start()
    let feed = LiveFeed(url: URL(string: "ws://127.0.0.1:\(port)")!)
    feed.start()
    defer { feed.stop() }

    func waitConnected() async throws {
        for _ in 0..<150 where feed.state != .connected { try await Task.sleep(for: .milliseconds(20)) }
        #expect(feed.state == .connected)
    }
    try await waitConnected()
    for i in 0..<4 {
        feed.lite = i % 2 == 0  // Perform Only on, off, …: each switch reconnects
        try await waitConnected()
        try await Task.sleep(for: .milliseconds(300))  // the stopped loop's last word arrives meanwhile
        #expect(feed.state == .connected, "switch \(i): still connected after the old connection ended")
    }
}

/// A show that stopped leaves no deck on screen: the next one may be a file, whose frames name no decks.
@MainActor
@Test func theDecksGoWithTheirShow() async throws {
    let server = try FakeFeed(decks: #", "decks": [{"deck": 1, "track": "song", "vol": 1, "play": true, "ready": true}]"#)
    let port = try await server.start()
    let feed = LiveFeed(url: URL(string: "ws://127.0.0.1:\(port)")!)
    feed.start()
    func wait(_ until: () -> Bool) async throws {
        for _ in 0..<150 where !until() { try await Task.sleep(for: .milliseconds(20)) }
    }
    try await wait { feed.decks.count == 1 }
    #expect(feed.decks.count == 1)
    server.stop()
    try await wait { feed.decks.isEmpty }
    #expect(feed.decks.isEmpty)
    feed.stop()
}
