// The show arc's status as the engine sends it (a frame from amadeus/show/arc.py) decodes in full.
import Foundation
import Testing
import simd

@testable import AmadeusKit

@Test func arcStatusDecodesFromAnEngineFrame() throws {
    let json = #"""
    {"type": "frame", "lite": true, "t": 0, "phrase": 0, "arc": {"on": true, "length": 14400, "elapsed": 10.0,
     "stage": "warmup", "stages": [["warmup", "Dinner & Drinks"], ["build", "Opening the Floor"], ["peak", "Party"],
     ["deep", "Slow Dances"], ["finale", "Last Dances"], ["outro", "Goodnight"]], "event": "wedding",
     "events": [["club", "DJ Set / Club Night"], ["wedding", "Wedding"]], "locked": false, "heat": 0.628,
     "trend": 0.0, "bpm": 124.0, "base_bpm": 124.0, "values": {"groups": 0.4, "specials": 0.0, "response": 0.315,
     "smoke": 0.2, "colour": 0.2, "intensity": 0.565, "flashes": 0.0}, "manual": ["smoke"], "groups": 8, "playing": 8}}
    """#
    guard case .frame(let f) = try #require(FeedMessage.decode(Data(json.utf8))) else { Issue.record("not a frame"); return }
    let arc = try #require(f.arc)
    #expect(arc.stageName == "Dinner & Drinks")
    #expect(arc.remaining == 14390)
    #expect(arc.baseBpm == 124 && arc.manual == ["smoke"] && arc.values["intensity"] == 0.565)
    #expect(f.lite && f.fx.isEmpty)
}

@Test func theHazePushDecodes() throws {
    let base = #"{"on": true, "length": 14400, "stage": "peak", "stages": [], "event": "club", "events": [], "locked": false, "heat": 0.5, "trend": 0, "values": {}, "manual": [], "groups": 2, "playing": 2"#
    let none = try JSONDecoder().decode(ArcStatus.self, from: Data((base + "}").utf8))
    #expect(none.hazers == nil && none.haze == nil)  // an engine without the haze push
    let push = try JSONDecoder().decode(ArcStatus.self, from: Data((base + #", "hazers": 1, "haze": {"level": 0.5, "seconds": 60, "every": 20, "mode": "push", "left": 32.4}}"#).utf8))
    #expect(push.hazers == 1 && push.haze == HazePush(level: 0.5, seconds: 60, every: 20, mode: "push", left: 32.4))
    let auto = try JSONDecoder().decode(ArcStatus.self, from: Data((base + #", "hazers": 1, "haze": null}"#).utf8))
    #expect(auto.hazers == 1 && auto.haze == nil)
}

@Test func theTimecodeShowThatPlaysDecodes() throws {
    let base = #"{"on": true, "length": 14400, "stage": "peak", "stages": [], "event": "club", "events": [], "locked": false, "heat": 0.5, "trend": 0, "values": {}, "manual": [], "groups": 2, "playing": 2"#
    #expect(try JSONDecoder().decode(ArcStatus.self, from: Data((base + "}").utf8)).timecode == nil)  // an older engine
    let on = try JSONDecoder().decode(ArcStatus.self, from: Data((base + #", "timecode": true}"#).utf8))
    #expect(on.timecode == true)
}

@Test func theIntensityLevelDecodes() throws {
    let base = #"{"on": true, "length": 14400, "stage": "peak", "stages": [], "event": "club", "events": [], "locked": false, "heat": 0.5, "trend": 0, "values": {}, "manual": [], "groups": 2, "playing": 2"#
    #expect(try JSONDecoder().decode(ArcStatus.self, from: Data((base + "}").utf8)).level == nil)  // an older engine
    let five = try JSONDecoder().decode(ArcStatus.self, from: Data((base + #", "level": 5, "levels": 5}"#).utf8))
    #expect(five.level == 5 && five.levels == 5)
}

@Test func outdoorStageRoundTrips() throws {
    let st = try JSONDecoder().decode(Stage.self, from: Data(#"{"width_m": 12, "outdoor": true}"#.utf8))
    #expect(st.outdoor)
    let back = try JSONSerialization.jsonObject(with: JSONEncoder().encode(st)) as? [String: Any]
    #expect(back?["outdoor"] as? Bool == true)
    let room = Room(stage: st, fixtures: [])
    #expect(room.hit([0, 0, 2], [0, 0, 1]).surface == .air)  // straight up: no ceiling
}

@Test func aHeadsRingColourDecodesPerElement() throws {
    let json = #"{"type": "frame", "t": 1, "phrase": 0, "fx": [[1, 1, 0, 0, 0, 0.5, 0.5], [0, 0, 0, 0, 0, 0.5, 0.5]], "ring": [[1, 0, 0], null]}"#
    guard case .frame(let f) = try #require(FeedMessage.decode(Data(json.utf8))) else { Issue.record("not a frame"); return }
    #expect(f.ring.count == 2 && f.ring[0] == SIMD3(1, 0, 0) && f.ring[1] == nil)
    guard case .frame(let older) = try #require(FeedMessage.decode(Data(#"{"type": "frame", "t": 1, "phrase": 0}"#.utf8))) else { return }
    #expect(older.ring.isEmpty)  // an engine without rings
}

@Test func aBeeEyesLensesAndTurningDecodePerElement() throws {
    let json = #"{"type": "frame", "t": 1, "phrase": 0, "fx": [[1, 1, 0, 0, 0, 0.5, 0.5], [0, 0, 0, 0, 0, 0.5, 0.5]], "bee": [[-0.25, 1, 0, 1], null]}"#
    guard case .frame(let f) = try #require(FeedMessage.decode(Data(json.utf8))) else { Issue.record("not a frame"); return }
    #expect(f.bee.count == 2 && f.bee[0] == BeeState(turns: -0.25, lit: [1, 0, 1]) && f.bee[1] == nil)
    let hello = #"{"id": "big1", "kind": "head", "pos": [1, 2, 4], "lenses": 19}"#
    #expect(try JSONDecoder().decode(FixtureInfo.self, from: Data(hello.utf8)).lenses == 19)
}

@Test func aBeamStopsOnTheBooth() throws {
    let st = try JSONDecoder().decode(Stage.self, from: Data(#"{"width_m": 6}"#.utf8))
    var room = Room(stage: st, fixtures: [])
    room.solids = [([2.2, -0.8, 0], [3.8, -0.2, 0.85])]
    // a head behind the booth aiming at the floor just in front of it: it lights the booth top, not the floor
    let d = simd_normalize(SIMD3<Float>(0, 0.9, -2.7))
    let hit = room.hit([3, -1.0, 2.7], d)
    #expect(hit.surface == Room.Surface.solid(SIMD3<Float>(0, 0, 1)))
    #expect(abs(hit.t - (2.7 - 0.85) / 2.7 * simd_length(SIMD3<Float>(0, 0.9, -2.7))) < 1e-3)
    // past the booth's side it still reaches the floor
    #expect(room.hit([1, -1.0, 2.7], d).surface == .floor)
    // a fixture inside the box (on its front) is not stopped by it
    #expect(room.hit([3, -0.5, 0.5], [0, 1, 0]).surface == .front)
}

@Test func theNightWaitsUntilItIsStarted() throws {
    let base = #"{"on": true, "length": 14400, "stage": "finale", "stages": [["finale", "Headliner"]], "event": "festival", "events": [], "locked": false, "heat": 0.5, "trend": 0, "values": {}, "manual": [], "groups": 2, "playing": 2"#
    let older = try JSONDecoder().decode(ArcStatus.self, from: Data((base + "}").utf8))
    #expect(older.running == nil && !older.standingBy)  // an older engine: its night starts with the music
    let waiting = try JSONDecoder().decode(ArcStatus.self, from: Data((base + #", "running": false, "elapsed": null}"#).utf8))
    #expect(waiting.standingBy && waiting.remaining == nil && waiting.stageName == "Headliner")
    let started = try JSONDecoder().decode(ArcStatus.self, from: Data((base + #", "running": true, "elapsed": 60}"#).utf8))
    #expect(!started.standingBy && started.remaining == 14340)
    #expect(!started.isPicked && started.closed == nil)  // (an engine without picks)
    let picked = try JSONDecoder().decode(ArcStatus.self, from: Data((base + #", "running": true, "picked": true, "closed": ["warmup"]}"#).utf8))
    #expect(picked.isPicked && picked.closed == ["warmup"])
}

@Test func theShowPreferencesDecode() throws {
    let base = #"{"on": true, "length": 14400, "stage": "peak", "stages": [], "event": "club", "events": [], "locked": false, "heat": 0.5, "trend": 0, "values": {}, "manual": [], "groups": 2, "playing": 2"#
    #expect(try JSONDecoder().decode(ArcStatus.self, from: Data((base + "}").utf8)).prefs == nil)  // an older engine
    let got = try JSONDecoder().decode(ArcStatus.self, from: Data((base + #", "prefs": [{"name": "sequencing", "steps": ["low", "auto", "high"], "value": "high"}]}"#).utf8))
    #expect(got.prefs == [ShowPref(name: "sequencing", steps: ["low", "auto", "high"], value: "high")])
}

@Test func ambienceIsRead() throws {
    let base = #"{"on": true, "length": 14400, "stage": "peak", "stages": [], "event": "club", "events": [], "locked": false, "heat": 0.5, "trend": 0, "values": {}, "manual": [], "groups": 2, "playing": 2"#
    func arc(_ v: String) throws -> ArcStatus {
        try JSONDecoder().decode(ArcStatus.self, from: Data((base + #", "prefs": [{"name": "sequencing", "steps": ["auto", "boost"], "value": "boost"}, {"name": "ambience", "steps": ["off", "on"], "value": "\#(v)"}]}"#).utf8))
    }
    #expect(try arc("on").ambience && !arc("off").ambience)
    #expect(try arc("off").prefs?.map(\.isDefault) == [false, true])
    #expect(try !JSONDecoder().decode(ArcStatus.self, from: Data((base + "}").utf8)).ambience)
    #expect(try arc("off").sequencingBoost && !arc("on").sequencingBoost)   // (Ambience rests the sequencing)
}

@Test func aReplanDecodes() throws {
    let base = #"{"on": true, "length": 14400, "stage": "peak", "stages": [], "event": "club", "events": [], "locked": false, "heat": 0.5, "trend": 0, "values": {}, "manual": [], "groups": 2, "playing": 2"#
    #expect(try JSONDecoder().decode(ArcStatus.self, from: Data((base + "}").utf8)).replan == nil)
    let waiting = try JSONDecoder().decode(ArcStatus.self, from: Data((base + #", "replan": {"state": "waiting", "in": 12.0}}"#).utf8))
    #expect(waiting.replan == Replan(state: "waiting", inSeconds: 12))
    let last = try JSONDecoder().decode(ArcStatus.self, from: Data((base + #", "replan": {"state": "waiting", "in": null}}"#).utf8))
    #expect(last.replan == Replan(state: "waiting", inSeconds: nil))
}
