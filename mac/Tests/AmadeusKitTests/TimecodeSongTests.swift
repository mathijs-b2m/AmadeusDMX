import Foundation
import Testing
@testable import AmadeusKit

private func deck(_ extra: String) throws -> DeckInfo {
    try JSONDecoder().decode(DeckInfo.self, from: Data(#"{"deck": 2, "track": "A - One", "vol": 1, "play": true, "ready": true\#(extra)}"#.utf8))
}

@Test func aDeckSaysHowItsTimecodeShowStands() throws {
    #expect(try deck("").timecode == nil)  // no file yet, or an older engine
    #expect(try deck(#", "timecode": false, "status": {"timecode": "done"}"#).timecodeState == .off)
    #expect(try deck(#", "timecode": true, "status": {}"#).timecodeState == .waiting)
    #expect(try deck(#", "timecode": true, "status": {"timecode": "running", "timecode_step": 2, "timecode_steps": 4}"#).timecodeState == .writing(step: 2, of: 4))
    #expect(try deck(#", "timecode": true, "status": {"timecode": "done"}"#).timecodeState == .ready)
    #expect(try deck(#", "timecode": true, "status": {"timecode": "done", "timecode_by": "listening"}"#).timecodeState == .astraComing)
    #expect(try deck(#", "timecode": true, "status": {"timecode": "done", "timecode_by": "astra"}"#).timecodeState == .ready)
    #expect(try deck(#", "timecode": true, "status": {"timecode": "failed"}"#).timecodeState == .failed)
}

@Test func theSwitchNamesTheSongOnTheDeck() throws {
    let m = try deck(#", "timecode": false"#).timecodeMessage(true)
    #expect(m["type"] as? String == "timecode" && m["deck"] as? Int == 2 && m["track"] as? String == "A - One" && m["on"] as? Bool == true)
}

@Test func theTimecodeSongsDecode() throws {
    let data = Data(#"{"type": "timecode_songs", "songs": [{"id": "x", "title": "A - One", "saved": true}]}"#.utf8)
    guard case .timecodeSongs(let songs)? = FeedMessage.decode(data) else { Issue.record("not decoded"); return }
    #expect(songs == [TimecodeSong(id: "x", title: "A - One", saved: true)])
}
