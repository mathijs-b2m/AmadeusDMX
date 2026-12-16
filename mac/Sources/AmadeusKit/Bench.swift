// The test bench's messages (amadeus/rig/bench.py): a few lights of a set next to each other, set by hand.
import Foundation

/// A light's look on the bench, in the words of any light: the engine plays it on the light's own channels.
public struct BenchLook: Equatable, Sendable {
    public var dimmer = 0.5
    public var rgb: [Double] = [1, 1, 1]
    public var zoom = 0.0          // 0 the tightest … 1 the widest
    public var iris = 0.0          // 0 open … 1 as tight as the show closes it
    public var beam = "open"
    public var gobo = 0
    public var pan = 0.0           // degrees from the middle of its travel
    public var tilt = 0.0
    public var smoke = 0.0         // a hazer: its output
    public init() {}

    var body: [String: Any] {
        ["dimmer": dimmer, "rgb": rgb, "zoom": zoom, "iris": iris, "beam": beam, "gobo": gobo, "pan": pan, "tilt": tilt, "smoke": smoke]
    }
}

/// A channel set by hand: its value, and what the look played there then (when that changes, the look has it again).
public struct BenchHand: Equatable, Sendable {
    public var value: Int
    public var then: Int
    public init(value: Int, then: Int) { self.value = value; self.then = then }
}

/// A light that plays what another one does: as its clone, or with its pan the other way.
public struct BenchFollow: Hashable, Sendable {
    public var lead: String
    public var mirror: Bool
    public init(lead: String, mirror: Bool) { self.lead = lead; self.mirror = mirror }
}

/// What one light is told.
public struct BenchOrder: Sendable {
    public var fixture: String
    public var look: BenchLook
    public var on: Bool
    public var hand: [Int: BenchHand]
    public var follows: BenchFollow?
    public init(fixture: String, look: BenchLook, on: Bool, hand: [Int: BenchHand], follows: BenchFollow? = nil) {
        self.fixture = fixture; self.look = look; self.on = on; self.hand = hand; self.follows = follows
    }

    var body: [String: Any] {
        var b: [String: Any] = ["fixture": fixture, "look": look.body, "on": on,
                                "hand": hand.sorted { $0.key < $1.key }.map { [$0.key, $0.value.value, $0.value.then] }]
        if let follows { b["follows"] = ["fixture": follows.lead, "mirror": follows.mirror] as [String: Any] }
        return b
    }
}

public struct BenchReply: Decodable, Sendable {
    public struct Light: Decodable, Sendable {
        public var fixture: String
        public var values: [Int]     // what goes out
        public var played: [Int]     // what the look alone gives
        public var hand: [[Int]]     // the channels set by hand that still hold
    }
    public var lights: [Light]
    public var seconds: Double
}

/// What a fixture can do on the bench.
public struct BenchFixture: Decodable, Sendable, Identifiable, Equatable {
    public struct Channel: Decodable, Sendable, Identifiable, Equatable {
        public var n: Int
        public var name: String
        public var ranges: [FixtureMapping.Range]
        public var laser: Bool
        public var id: Int { n }
        /// What a value does, when the library knows.
        public func what(_ value: Int) -> String? { ranges.first { $0.lo <= value && value <= $0.hi }?.what }
    }
    /// A hazer or fog machine; `min`: the output it needs to make any.
    public struct Smoke: Decodable, Sendable, Equatable { public var type: String; public var min: Double }
    public var smoke: Smoke?
    public var fixture: String
    public var name: String
    public var mode: String
    public var universe: Int
    public var address: Int?
    public var refusal: String
    public var moves: Bool
    public var panDeg: Double
    public var tiltDeg: Double
    public var colour: Bool
    public var zoom: Bool
    public var iris: Bool
    public var beams: [String]
    public var gobos: Int
    public var lamp: Bool
    public var channels: [Channel]
    public var id: String { fixture }
    public var patchText: String { address.map { "\(universe).\(String(format: "%03d", $0))" } ?? "no address" }

    enum CodingKeys: String, CodingKey {
        case smoke, fixture, name, mode, universe, address, refusal, moves, colour, zoom, iris, beams, gobos, lamp, channels
        case panDeg = "pan_deg", tiltDeg = "tilt_deg"
    }
}
