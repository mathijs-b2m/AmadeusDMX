// djay Pro 6's OSC output in Amadeus Link, against tests/test_djay_osc.py: the same messages, the same results.
import Foundation
import Testing

@testable import AmadeusLink

private func be(_ v: UInt32) -> [UInt8] { withUnsafeBytes(of: v.bigEndian) { Array($0) } }

private func message(_ address: String, _ args: OscValue...) -> [UInt8] {
    var tags = ",", body: [UInt8] = []
    for a in args {
        if case .text(let s) = a { tags += "s"; body += DjayOsc.padded(s) } else { tags += "f"; body += be(Float(a.double!).bitPattern) }
    }
    return DjayOsc.padded(address) + DjayOsc.padded(tags) + body
}

@Test func oscMessagesParse() {
    let m = DjayOsc.parse(message("/djay/turntable1/playback/time", .number(19.5))[...])
    #expect(m.count == 1 && m[0].0 == "/djay/turntable1/playback/time" && m[0].1 == [.number(19.5)])
    let inner = message("/djay/mixer/crossfader", .number(0.25)), title = message("/djay/turntable2/song/title", .text("MATADORA"))
    let bundle = DjayOsc.padded("#bundle") + [UInt8](repeating: 0, count: 8) + be(UInt32(inner.count)) + inner + be(UInt32(title.count)) + title
    let two = DjayOsc.parse(bundle[...])
    #expect(two.map(\.0) == ["/djay/mixer/crossfader", "/djay/turntable2/song/title"] && two[1].1 == [.text("MATADORA")])
    #expect(DjayOsc.parse([0xFF, 0x20, 0x67][...]).isEmpty && DjayOsc.parse([][...]).isEmpty)
    for n in 0..<bundle.count { _ = DjayOsc.parse(bundle[0..<n]) }  // cut off anywhere: never a crash
    #expect(DjayOsc.deck("/djay/mixer/turntable3/lineFader")! == (3, "lineFader") && DjayOsc.deck("/djay/mixer/crossfader") == nil)
}

@Test func oscTextEscapes() {
    #expect(DjayOsc.text(#"Beyonc\303\251"#) == "Beyoncé" && DjayOsc.text(#"Beyonc\351"#) == "Beyoncé")
    #expect(DjayOsc.text(#"caf\289"#) == "caf\u{121}" && DjayOsc.text(#"\u015e\u0131mar\u0131k"#) == "Şımarık")
    #expect(DjayOsc.text(#"party \ud83c\udf89"#) == "party 🎉" && DjayOsc.text(#"a\b"#) == #"a\b"#)
}

@Test func oscClockTakesTheLeastLateMessage() {
    var c = OscClock()
    for i in 0..<200 { c.add(10 + Double(i) * 0.02, Double(i) * 0.02 + Double(i * 7 % 16) / 1000) }  // 0..15 ms late
    #expect(abs(c.at(4, playing: true) - 14) < 0.004)
    c.add(60, 4.1)  // a seek
    #expect(abs(c.at(4.1, playing: true) - 60) < 1e-9 && c.seen.count == 1 && c.at(9, playing: false) == 60)
}

/// Loaded before Link started and not played yet: its title is looked for in the window, but it may be empty (no note).
@Test func aDeckAtZeroMayHaveATrack() {
    let osc = DjayOsc(listen: false)
    for i in 0..<10 { osc.handle("/djay/turntable1/playback/time", [.number(0)], Double(i) * 0.02) }
    let d = osc.decks[1]!
    #expect(d.nameless && !d.unnamed)
    #expect(Djay.reading(1, d, track: nil, crossfader: 0.5, now: 0.18) == nil)  // the window names nothing: empty
    let r = Djay.reading(1, d, track: .init(title: "Adagio For Strings", artist: "Brennan Heart"), crossfader: 0.5, now: 0.18)
    #expect(r?.title == "Adagio For Strings" && r?.play == false && r?.pos == 0)
    osc.handle("/djay/turntable1/song/loaded", [.number(0)], 0.2)
    #expect(!osc.decks[1]!.nameless)  // djay says it is empty
}

@Test func oscDeckBecomesAReading() throws {
    let osc = DjayOsc(listen: false)
    var t = 0.0
    func send(_ what: String, _ v: OscValue) { osc.handle("/djay/\(what)", [v], t) }
    for i in 0..<10 { t = Double(i) * 0.02; send("turntable1/playback/time", .number(30 + t)) }
    #expect(osc.decks[1]!.unnamed && osc.decks[1]!.play(t))  // mid-set: only its position is known
    #expect(Djay.reading(1, osc.decks[1]!, track: nil, crossfader: 0.5, now: t) == nil)
    send("turntable1/song/loaded", .number(0))
    #expect(!osc.decks[1]!.unnamed)
    send("turntable1/song/title", .text("Lose My Mind"))
    send("turntable1/song/artist", .text("Brennan Heart"))
    send("turntable1/song/duration", .number(183.2))
    send("turntable1/song/bpm", .number(150))
    send("turntable1/song/loaded", .number(1))
    send("turntable1/playback/bpm", .number(147))
    send("turntable1/playback/playing", .number(1))
    send("mixer/turntable1/lineFader", .number(0.5))
    send("mixer/crossfader", .number(0.75))
    let d = osc.decks[1]!
    let r = try #require(Djay.reading(1, d, track: .init(title: "Lose My Mind", artist: "Brennan Heart", file: "/a.mp3"), crossfader: osc.crossfader, now: t))
    #expect(r.file == "/a.mp3" && r.play && r.length == 183.2 && r.bpm == 147 && r.bpm0 == 150 && abs(r.rate - 0.98) < 1e-9)
    #expect(abs(r.vol - 0.25) < 1e-9 && abs(r.pos - 30.18) < 1e-6)
    // the track before it, until this one is looked up: never its file under the new title
    #expect(Djay.reading(1, d, track: .init(title: "Old", artist: "X", file: "/old.mp3"), crossfader: 0.5, now: t)?.file == "")
    #expect(osc.fresh(t + 0.4) && !osc.fresh(t + 0.6))
    send("turntable1/playback/playing", .number(0))
    #expect(!osc.decks[1]!.play(t))
}

@Test func oscListensOnThisComputer() async throws {
    let port = UInt16.random(in: 40000...60000)
    let osc = DjayOsc(port: port)
    defer { osc.stop() }
    let fd = socket(AF_INET, SOCK_DGRAM, 0)
    defer { close(fd) }
    var a = sockaddr_in()
    a.sin_family = sa_family_t(AF_INET)
    a.sin_port = port.bigEndian
    a.sin_addr.s_addr = inet_addr("127.0.0.1")
    let m = message("/djay/turntable2/song/title", .text("MATADORA"))
    for _ in 0..<100 where osc.decks[2] == nil {
        _ = withUnsafePointer(to: &a) {
            $0.withMemoryRebound(to: sockaddr.self, capacity: 1) { sendto(fd, m, m.count, 0, $0, socklen_t(MemoryLayout<sockaddr_in>.size)) }
        }
        try await Task.sleep(for: .milliseconds(50))
    }
    #expect(osc.decks[2]?.title == "MATADORA" && osc.fresh(monotonic()) && !osc.portTaken)
}

@Test func aTrackDjayHasNotPlayedYetIsGuessed() throws {  // the same key as tests/test_streamed.py
    let g = StreamedTrack.guessed(title: "Şımarık", artist: "Tarkan", length: 235.2)
    #expect(g.service == "streamed" && g.id == "bdba57d98f79" && g.length == 235.2)
    let deck = DeckReading(deck: 2, file: "", pos: 0, length: 235.2, play: false, bpm: 0, bpm0: 0, vol: 1, received: 5,
                           title: g.title, artist: g.artist, stream: g)
    let data = try #require(Packet.make(app: "djay Pro", decks: [deck], now: 5, start: 5))
    let o = try #require(try JSONSerialization.jsonObject(with: data) as? [String: Any])
    #expect((o["decks"] as? [[String: Any]])?.count == 1)  // sent, though djay's library doesn't know it
}
