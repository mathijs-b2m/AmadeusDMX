// The engine's live feed (WebSocket, the same one the web visualiser uses): one "hello" per track the lights
// follow, then "frame" messages at ~40 fps. Mirrors amadeus/player.py and amadeus/live.py.
import Foundation

/// Any JSON value: for the parts of a message the app only shows (the director's free-form fields).
public enum JSONValue: Codable, Hashable, Sendable {
    case string(String), number(Double), bool(Bool), array([JSONValue]), object([String: JSONValue]), null

    public init(from decoder: Decoder) throws {
        let c = try decoder.singleValueContainer()
        if c.decodeNil() { self = .null }
        else if let b = try? c.decode(Bool.self) { self = .bool(b) }
        else if let n = try? c.decode(Double.self) { self = .number(n) }
        else if let s = try? c.decode(String.self) { self = .string(s) }
        else if let a = try? c.decode([JSONValue].self) { self = .array(a) }
        else { self = .object(try c.decode([String: JSONValue].self)) }
    }

    public func encode(to encoder: Encoder) throws {
        var c = encoder.singleValueContainer()
        switch self {
        case .string(let s): try c.encode(s)
        case .number(let n): try c.encode(n)
        case .bool(let b): try c.encode(b)
        case .array(let a): try c.encode(a)
        case .object(let o): try c.encode(o)
        case .null: try c.encodeNil()
        }
    }

    public var string: String? { if case .string(let s) = self { s } else { nil } }
    public var number: Double? { if case .number(let n) = self { n } else { nil } }
    public var object: [String: JSONValue]? { if case .object(let o) = self { o } else { nil } }
    public var array: [JSONValue]? { if case .array(let a) = self { a } else { nil } }

    /// Short text for display.
    public var text: String {
        switch self {
        case .string(let s): s
        case .number(let n): n == n.rounded() ? String(Int(n)) : String(format: "%.2f", n)
        case .bool(let b): b ? "yes" : "no"
        case .null: "–"
        case .array(let a): a.map(\.text).joined(separator: ", ")
        case .object: "…"
        }
    }
}

public struct Stage: Codable, Sendable, Equatable {
    public var widthM: Double
    public var ceilingM: Double
    public var roomDepthM: Double
    /// The hall's width, its side walls the same distance either side of the stage; nil: 2 m either side.
    public var roomWidthM: Double?
    /// How far the room's back wall stands behind the stage's front edge; nil: 1.5 m behind the rig (Room).
    public var roomBackM: Double?
    /// The stage's height above the hall floor (0: the stage is the floor). Heights count from the hall floor.
    public var deckM = 0.0
    /// The deck stands on scaffold: open tube under it, not a solid front (only how it is drawn).
    public var deckScaffold = false
    /// The DJ stands on the floor at a lower console, no riser under them (only how it is drawn).
    public var djFloor = false
    /// Where the front of the DJ's booth stands (0 the stage's front edge, back negative); nil: it follows the stage.
    public var djYM: Double?
    /// A camera filming the show (x across the stage in metres, y towards the audience, z its height): `cameraShare` of
    /// the heads play towards it (nil: 0.7). No cameraXM: no camera.
    public var cameraXM: Double?
    public var cameraYM: Double?
    public var cameraZM: Double?
    public var cameraShare: Double?
    /// Moving-head beams stay off the ceiling / never shine back at the stage and the DJ (on unless switched off).
    public var ceilingGuard = true
    public var backGuard = true
    /// An open-air stage: no ceiling, the sky is free for beams (the director aims there far more often).
    public var outdoor = false

    enum CodingKeys: String, CodingKey {
        case widthM = "width_m", ceilingM = "ceiling_m", roomDepthM = "room_depth_m", ceilingGuard = "ceiling_guard"
        case deckM = "deck_m", deckScaffold = "deck_scaffold", djFloor = "dj_floor", backGuard = "back_guard", outdoor, roomWidthM = "room_width_m", roomBackM = "room_back_m", djYM = "dj_y_m", cameraXM = "camera_x_m", cameraYM = "camera_y_m", cameraZM = "camera_z_m", cameraShare = "camera_share"
    }

    /// The room either side of the stage when the rig doesn't give the hall's width (amadeus/rig/geometry.py).
    public static let roomSideM = 2.0

    /// The hall's width: as the rig gives it, never narrower than the stage.
    public var roomWidth: Double { max(widthM, roomWidthM ?? widthM + 2 * Self.roomSideM) }

    /// Whether a spot (x: fraction of the stage width) is on the stage: behind its front edge, across its width.
    public static func onStage(x: Double, yM: Double) -> Bool { yM <= 0 && x >= 0 && x <= 1 }

    /// What a fixture there stands on: the stage's deck, else the hall floor (heights count from the hall floor).
    public func ground(x: Double, yM: Double) -> Double { Self.onStage(x: x, yM: yM) ? deckM : 0 }

    public init(widthM: Double = 6, ceilingM: Double = 4.5, roomDepthM: Double = 6) {
        self.widthM = widthM; self.ceilingM = ceilingM; self.roomDepthM = roomDepthM
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        widthM = try c.decodeIfPresent(Double.self, forKey: .widthM) ?? 6
        ceilingM = try c.decodeIfPresent(Double.self, forKey: .ceilingM) ?? 4.5
        roomDepthM = try c.decodeIfPresent(Double.self, forKey: .roomDepthM) ?? 6
        deckM = try c.decodeIfPresent(Double.self, forKey: .deckM) ?? 0
        deckScaffold = try c.decodeIfPresent(Bool.self, forKey: .deckScaffold) ?? false
        djFloor = try c.decodeIfPresent(Bool.self, forKey: .djFloor) ?? false
        ceilingGuard = try c.decodeIfPresent(Bool.self, forKey: .ceilingGuard) ?? true
        backGuard = try c.decodeIfPresent(Bool.self, forKey: .backGuard) ?? true
        outdoor = try c.decodeIfPresent(Bool.self, forKey: .outdoor) ?? false
        roomWidthM = try c.decodeIfPresent(Double.self, forKey: .roomWidthM)
        roomBackM = try c.decodeIfPresent(Double.self, forKey: .roomBackM)
        djYM = try c.decodeIfPresent(Double.self, forKey: .djYM)
        cameraXM = try c.decodeIfPresent(Double.self, forKey: .cameraXM)
        cameraYM = try c.decodeIfPresent(Double.self, forKey: .cameraYM)
        cameraZM = try c.decodeIfPresent(Double.self, forKey: .cameraZM)
        cameraShare = try c.decodeIfPresent(Double.self, forKey: .cameraShare)
    }
}

public enum FixtureKind: String, Codable, Sendable {
    case head, laser, blinder, par, strobe, smoke, other
    public init(from decoder: Decoder) throws {
        self = FixtureKind(rawValue: try decoder.singleValueContainer().decode(String.self)) ?? .other
    }
}

/// A bee eye's front this frame: how fast it turns (turns per second, negative the other way) and each lens's light.
public struct BeeState: Sendable, Equatable {
    public var turns: Float
    public var lit: [Float]
}

/// One light element as the visualiser sees it (a fixture can have several, e.g. a multi-cell bar).
public struct FixtureInfo: Codable, Sendable, Identifiable {
    public var id: String
    public var kind: FixtureKind
    public var label: String
    public var pos: SIMD3<Double>
    public var mount: String
    public var beamDeg: Double
    public var beamWide: Double
    /// Its light against the reference beam (BeamLight), and its field angle as a multiple of the beam angle.
    public var flux: Double
    public var field: Double
    // drawing facts (newer engines): the fixture it belongs to, its housing, rotation, cells, static aim
    public var fixture: String?
    public var body: String?
    public var rot: Double = 0
    public var size: [Double]?
    public var cells: Int?
    public var length: Double?
    public var dir: SIMD3<Double>?
    /// Base → head (moving heads): down when hanging, up on a stand, out of a truss face when side-mounted.
    public var up: SIMD3<Double>?
    /// The truss it is clamped to (nil: on the floor, or on its own stand).
    public var truss: String?
    /// A bee eye's lenses: a honeycomb on its front, a narrow beam each (nil: one lens).
    public var lenses: Int?
    /// One light of a fixture made of several (a GigBAR's par, derby, mover): the set's fixture it belongs to.
    public var partOf: String?

    public init(id: String, kind: FixtureKind, label: String, pos: SIMD3<Double>, mount: String, beamDeg: Double,
                beamWide: Double? = nil) {
        self.id = id; self.kind = kind; self.label = label; self.pos = pos; self.mount = mount
        self.beamDeg = beamDeg; self.beamWide = beamWide ?? beamDeg; flux = 1; field = BeamLight.field
    }

    enum CodingKeys: String, CodingKey {
        case id, kind, label, pos, mount, beamDeg = "beam_deg", beamWide = "beam_wide", flux, field
        case fixture, body, rot, size, cells, length, dir, up, truss, lenses, partOf = "part_of"
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id)
        kind = try c.decodeIfPresent(FixtureKind.self, forKey: .kind) ?? .other
        label = try c.decodeIfPresent(String.self, forKey: .label) ?? id
        let p = try c.decode([Double].self, forKey: .pos)
        pos = SIMD3(p[0], p[1], p.count > 2 ? p[2] : 0)
        mount = try c.decodeIfPresent(String.self, forKey: .mount) ?? "stand"
        beamDeg = try c.decodeIfPresent(Double.self, forKey: .beamDeg) ?? 25
        beamWide = try c.decodeIfPresent(Double.self, forKey: .beamWide) ?? beamDeg
        flux = try c.decodeIfPresent(Double.self, forKey: .flux) ?? 1
        field = try c.decodeIfPresent(Double.self, forKey: .field) ?? BeamLight.field
        fixture = try c.decodeIfPresent(String.self, forKey: .fixture)
        body = try c.decodeIfPresent(String.self, forKey: .body)
        rot = try c.decodeIfPresent(Double.self, forKey: .rot) ?? 0
        size = try c.decodeIfPresent([Double].self, forKey: .size)
        cells = try c.decodeIfPresent(Int.self, forKey: .cells)
        length = try c.decodeIfPresent(Double.self, forKey: .length)
        if let d = try c.decodeIfPresent([Double].self, forKey: .dir), d.count == 3 { dir = SIMD3(d[0], d[1], d[2]) }
        if let u = try c.decodeIfPresent([Double].self, forKey: .up), u.count == 3 { up = SIMD3(u[0], u[1], u[2]) }
        truss = try c.decodeIfPresent(String.self, forKey: .truss)
        lenses = try c.decodeIfPresent(Int.self, forKey: .lenses)
        partOf = try c.decodeIfPresent(String.self, forKey: .partOf)
    }

    public func encode(to encoder: Encoder) throws {
        var c = encoder.container(keyedBy: CodingKeys.self)
        try c.encode(id, forKey: .id); try c.encode(kind, forKey: .kind); try c.encode(label, forKey: .label)
        try c.encode([pos.x, pos.y, pos.z], forKey: .pos); try c.encode(mount, forKey: .mount)
        try c.encode(beamDeg, forKey: .beamDeg); try c.encode(beamWide, forKey: .beamWide)
        try c.encode(flux, forKey: .flux); try c.encode(field, forKey: .field)
    }
}

/// What the director decided for one phrase. The well-known fields are typed; everything is also kept in
/// `fields` (the vocabulary grows on the Python side without the app having to follow).
public struct Decision: Decodable, Sendable, Identifiable {
    public var phrase: Int
    public var start: Double
    public var end: Double
    public var section: String
    public var palette: String
    public var intensity: Int
    public var source: String
    public var dropScore: Double
    public var screen: String?
    public var prompt: String
    public var confidence: [String: Double]
    public var probabilities: [String: [String: Double]]
    public var fields: [String: JSONValue]

    public var id: Int { phrase }

    public init(from decoder: Decoder) throws {
        let all = try decoder.singleValueContainer().decode([String: JSONValue].self)
        fields = all
        phrase = Int(all["phrase"]?.number ?? 0)
        start = all["start"]?.number ?? 0
        end = all["end"]?.number ?? 0
        section = all["section"]?.string ?? "groove"
        palette = all["palette"]?.string ?? "cool"
        intensity = Int(all["intensity"]?.number ?? 1)
        source = all["source"]?.string ?? "rules"
        dropScore = all["drop_score"]?.number ?? 0
        screen = all["screen"]?.string
        prompt = all["prompt"]?.string ?? ""
        confidence = (all["confidence"]?.object ?? [:]).compactMapValues(\.number)
        probabilities = (all["probabilities"]?.object ?? [:]).compactMapValues { $0.object?.compactMapValues(\.number) }
    }

    public subscript(_ key: String) -> String { fields[key]?.text ?? "–" }

    /// The colours it plays: its own (a phrase Astra wrote), else its palette's.
    public var swatches: [SIMD3<Float>] {
        let own = (fields["colours"]?.array ?? []).compactMap { c -> SIMD3<Float>? in
            let v = (c.array ?? []).compactMap(\.number).map(Float.init)
            return v.count == 3 ? SIMD3(v[0], v[1], v[2]) : nil
        }
        return own.isEmpty ? Palettes.colors(palette) : own
    }

    /// What plays in a phrase Astra wrote, line by line, in its own words.
    public var rows: [(String, String)] {
        (fields["rows"]?.array ?? []).compactMap { r in
            guard let r = r.array, r.count == 2, let a = r[0].string, let b = r[1].string else { return nil }
            return (a, b)
        }
    }
}

public struct Hello: Decodable, Sendable {
    public var track: String
    public var duration: Double
    public var bpm: Double
    public var director: String
    public var fixtures: [FixtureInfo]
    public var stage: Stage
    public var plan: [Decision]
    /// The phrases GPT-6.3 Astra cut itself, when it wrote the timecode show that plays (empty: ours are shown).
    public var written: [Decision]
    public var maxFlashHz: Double
    public var energy: [Double]
    public var screen: Bool
    /// The LED wall's pixels, when the rig gives them (its shape).
    public var screenPx: [Int]?
    /// The phrase of the drop the LED wall counts into (3-2-1 DROP!): a rare moment, once or twice a night.
    public var countdown: Int?
    public var trusses: [Truss]
    public var zones: [Zone]
    /// What kind of music (one word), where that came from (you, ai, tag, audio), and the program it gets.
    public var genre: String
    public var genreSource: String
    public var program: String
    /// The genre whose house style the plan follows: in a live set the set's genre, which can differ.
    public var style: String
    /// The pictures on the heads' gobo wheels; a frame's `gobo` points into this list.
    public var gobos: [GoboPicture]

    enum CodingKeys: String, CodingKey {
        case track, duration, bpm, director, fixtures, stage, plan, maxFlashHz = "max_flash_hz", energy, screen, screenPx = "screen_px", countdown, trusses, zones
        case genre, genreSource = "genre_source", program, style, gobos, written
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        track = try c.decodeIfPresent(String.self, forKey: .track) ?? ""
        duration = try c.decodeIfPresent(Double.self, forKey: .duration) ?? 0
        bpm = try c.decodeIfPresent(Double.self, forKey: .bpm) ?? 120
        director = try c.decodeIfPresent(String.self, forKey: .director) ?? "rules"
        fixtures = try c.decodeIfPresent([FixtureInfo].self, forKey: .fixtures) ?? []
        stage = try c.decodeIfPresent(Stage.self, forKey: .stage) ?? Stage()
        plan = try c.decodeIfPresent([Decision].self, forKey: .plan) ?? []
        written = (try? c.decodeIfPresent([Decision].self, forKey: .written)) ?? []
        maxFlashHz = try c.decodeIfPresent(Double.self, forKey: .maxFlashHz) ?? 4
        energy = try c.decodeIfPresent([Double].self, forKey: .energy) ?? []
        screen = try c.decodeIfPresent(Bool.self, forKey: .screen) ?? false
        screenPx = (try? c.decodeIfPresent([Int].self, forKey: .screenPx)).flatMap { $0.count == 2 && $0.allSatisfy { $0 > 0 } ? $0 : nil }
        countdown = try? c.decodeIfPresent(Int.self, forKey: .countdown)
        trusses = (try? c.decodeIfPresent([Truss].self, forKey: .trusses)) ?? []
        genre = (try? c.decodeIfPresent(String.self, forKey: .genre)) ?? ""
        genreSource = (try? c.decodeIfPresent(String.self, forKey: .genreSource)) ?? ""
        program = (try? c.decodeIfPresent(String.self, forKey: .program)) ?? ""
        style = (try? c.decodeIfPresent(String.self, forKey: .style)) ?? ""
        zones = (try? c.decodeIfPresent([Zone].self, forKey: .zones)) ?? []
        gobos = (try? c.decodeIfPresent([GoboPicture].self, forKey: .gobos)) ?? []
    }

    /// The LED wall's shape, width over height (16:9 without its pixels).
    public var screenAspect: Double { ScreenShape.aspect(screenPx.map { (w: $0[0], h: $0[1]) }) }

    /// The track title without the "Deck A: " prefix and the file extension.
    public var title: String {
        var t = track
        if let r = t.range(of: #"^Deck \w+:\s*"#, options: .regularExpression) { t.removeSubrange(r) }
        return (t as NSString).deletingPathExtension
    }

    /// The phrases the app lists: of the show that plays, else of the plan. (The LED wall keeps to the plan.)
    public var phrases: [Decision] { written.isEmpty ? plan : written }

    public func phraseIndex(at t: Double) -> Int? {
        phrases.lastIndex { $0.start <= t }
    }

    /// The listed phrase that plays: `i` is the plan's own.
    public func listed(_ i: Int, at t: Double) -> Int { written.isEmpty ? i : phraseIndex(at: t) ?? 0 }
}

/// What is ready for a track in live mode: analysis, separated instruments, AI plan.
public struct TrackStatus: Decodable, Sendable, Equatable {
    public var analysis: String?
    public var stems: String?
    public var ai: String?
    public var aiDone: Int?
    public var aiTotal: Int?
    public var aiModel: String?  // the model asked for its plan ("astra": GPT-6.3 Astra listens to the track)
    public var lights: String?
    public var elapsed: Int?
    public var writing: Bool?  // its show is being written for this rig (the plan is there)
    public var stream: String?  // a streamed track ("spotify"): its local copy is fetched first
    public var copy: String?
    /// The song's timecode show: "waiting" for its turn, "running" while it is written, "done", "failed"; the step it
    /// is at (of `timecodeSteps`) and what that is; `timecodeFrom` "written" (now, and saved) or "saved" (stored).
    public var timecode: String?
    public var timecodeStep: Int?
    public var timecodeSteps: Int?
    public var timecodeText: String?
    public var timecodeFrom: String?
    /// Who wrote it, while GPT-6.3 Astra may (an experiment): "astra", "amadeus", or "listening" (Amadeus' own plays while
    /// Astra listens); empty when the experiment is off.
    public var timecodeBy: String?

    /// GPT-6.3 Astra listens to the track, to direct it; the show that plays meanwhile is another's.
    public var astraListens: Bool { ai == "running" && aiModel == "astra" }

    enum CodingKeys: String, CodingKey {
        case analysis, stems, ai, aiDone = "ai_done", aiTotal = "ai_total", aiModel = "ai_model", lights, elapsed, writing, stream, copy, timecode
        case timecodeStep = "timecode_step", timecodeSteps = "timecode_steps", timecodeText = "timecode_text"
        case timecodeFrom = "timecode_from", timecodeBy = "timecode_by"
    }
}

public struct DeckInfo: Decodable, Sendable, Identifiable, Equatable {
    public var deck: Int
    public var track: String
    public var vol: Double
    public var play: Bool
    public var ready: Bool
    public var status: TrackStatus?
    public var genre: String?
    /// "unknown": nothing but its tempo to go by (genre is empty then).
    public var genreSource: String?
    public var style: String?
    /// This song plays as a timecode show, a setting of the song (nil: no file to write one from yet).
    public var timecode: Bool?
    public var id: Int { deck }

    /// How the song's timecode show stands, for its button.
    public enum TimecodeState: Equatable, Sendable { case off, waiting, writing(step: Int, of: Int), ready, failed
        /// Amadeus' own plays, GPT-6.3 Astra's is on its way (an experiment).
        case astraComing
    }
    public var timecodeState: TimecodeState {
        guard timecode == true else { return .off }
        switch status?.timecode {
        case "failed": return .failed
        case "running": return .writing(step: status?.timecodeStep ?? 0, of: status?.timecodeSteps ?? 4)
        case "done": return status?.timecodeBy == "listening" ? .astraComing : .ready
        default: return .waiting
        }
    }
    /// Switches the song on this deck on or off (`track`: only while it is still on it).
    public func timecodeMessage(_ on: Bool) -> [String: Any] { ["type": "timecode", "deck": deck, "track": track, "on": on] }

    enum CodingKeys: String, CodingKey { case deck, track, vol, play, ready, status, genre, genreSource = "genre_source", style, timecode }
}

/// A gobo picture from the fixture libraries (amadeus/library/gobos.py): how much light it lets through.
public struct GoboPicture: Decodable, Sendable, Hashable {
    public var key: String
    /// Base64 PNG (a metal gobo, grey) or JPEG (a glass gobo, in colour).
    public var img: String
    /// dots, shapes, rings, curves or figure (a picture or words).
    public var style: String
}

/// The gobo in a moving head's beam this frame (amadeus/engine/realism.py).
public struct GoboState: Sendable, Equatable {
    /// The picture in the beam and the next one on the wheel (indices into Hello.gobos; -1: the open hole).
    public var picture: Int
    public var next: Int
    /// How far the wheel has turned towards the next picture, 0..1.
    public var slide: Float
    /// The gobo turning in its slot: turns per second, minus the other way.
    public var turn: Float
    /// Shaking: wobbles per second (0: still).
    public var shake: Float
    /// A prism splits the gobo beam into three.
    public var prism: Bool
    /// Over it, a second wheel's gobo: its picture (-1: none, -2: one without a picture) and its wheel scrolling
    /// (gobos per second, minus the other way).
    public var layerPicture: Int
    public var layerScroll: Float
    /// An animation wheel turning in front of the gobo (flames, water), and its turn per second.
    public var animation: Bool
    public var animationTurn: Float

    public init(picture: Int, next: Int = -1, slide: Float = 0, turn: Float = 0, shake: Float = 0, prism: Bool = false,
                layerPicture: Int = -1, layerScroll: Float = 0, animation: Bool = false, animationTurn: Float = 0) {
        self.picture = picture; self.next = next; self.slide = slide; self.turn = turn; self.shake = shake; self.prism = prism
        self.layerPicture = layerPicture; self.layerScroll = layerScroll; self.animation = animation
        self.animationTurn = animationTurn
    }
}

/// One laser beam: direction from the laser, colour and brightness.
public struct LaserBeam: Sendable {
    public var dir: SIMD3<Float>
    public var color: SIMD3<Float>
    public var bright: Float
}

/// The show arc (live mode): the night's clock, the stage the music is in, and the knobs
/// (amadeus/show/arc.py). Every value is 0..1; `manual` names the knobs the operator holds.
public struct ArcStatus: Decodable, Sendable, Equatable {
    public var on: Bool
    public var length: Double
    /// Seconds since the operator started the night (nil: the night hasn't started).
    public var elapsed: Double?
    /// Whether the night runs (false: the arc stands by in one stage until Start Night; nil: an older engine,
    /// whose night starts with the music).
    public var running: Bool?
    public var stage: String
    /// [key, name] per stage, named for the event.
    public var stages: [[String]]
    public var event: String
    /// [key, title] per event type.
    public var events: [[String]]
    public var locked: Bool
    /// The operator picked the stage the night is in (the arc carries on from there; nil: an older engine).
    public var picked: Bool?
    /// The stages the arc won't go back to now: the ones before the operator's pick (nil: an older engine).
    public var closed: [String]?
    public var heat: Double
    public var trend: Double
    public var bpm: Double?
    public var baseBpm: Double?
    public var values: [String: Double]
    public var manual: [String]
    public var groups: Int
    public var playing: Int
    /// The heads' movement the plans are calmed to: 0 calm, 1 moderate, 2 as the director planned.
    public var movementLevel: Int?
    /// How many phrases a look is held (1: every phrase as the director planned it).
    public var hold: Int?
    /// How many hazers the set has (the haze push is offered when it has any).
    public var hazers: Int?
    /// The operator's haze push (nil: the show hazes by itself).
    public var haze: HazePush?
    /// The song that leads the mix plays as a timecode show.
    public var timecode: Bool?
    /// The DJ's named show: a fixed style for the set ("": none; nil: an engine without named shows).
    public var named: String?
    /// The named shows the engine offers, per genre.
    public var namedShows: [NamedShow]?
    /// The operator's intensity level, 1 … `levels` (2: the show as designed; nil: an engine without levels).
    public var level: Int?
    public var levels: Int?
    /// Uncle Joe: the uplighting never goes dark (nil: an engine without it).
    public var uncleJoe: Bool?
    /// How many wall uplighters the rig has (Uncle Joe is offered when it has any).
    public var uplighters: Int?
    /// The operator's show preferences, in order (show/prefs.py; nil: an engine without them).
    public var prefs: [ShowPref]?
    /// The tracks being planned again after a change (a level, a knob, a preference), or the playing track's new
    /// plan waiting for the next phrase (nil: nothing on its way).
    public var replan: Replan?

    enum CodingKeys: String, CodingKey {
        case on, length, elapsed, running, stage, stages, event, events, locked, picked, closed, heat, trend, bpm, baseBpm = "base_bpm"
        case values, manual, groups, playing, movementLevel = "movement_level", hold, hazers, haze, timecode
        case named, namedShows = "named_shows", level, levels, uncleJoe = "uncle_joe", uplighters, prefs, replan
    }

    /// The operator's Ambience is on: slow light, whatever the intensity level.
    public var ambience: Bool { prefs?.contains(where: \.isAmbienceOn) == true }
    /// The operator's Sequencing at Boost: lights taking turns in every energetic part (Ambience rests it).
    public var sequencingBoost: Bool { !ambience && prefs?.contains { $0.name == "sequencing" && $0.value == "boost" } == true }
    public var stageName: String { stages.first { $0.first == stage }?.last ?? stage }
    /// The named show that plays, if any.
    public var namedShow: NamedShow? { namedShows?.first { $0.key == named } }
    public var remaining: Double? { elapsed.map { length - $0 } }
    /// The night waits for the operator: the stage stays where it is until Start Night.
    public var standingBy: Bool { running == false }
    /// The stage is the operator's pick (the music hasn't moved the night on from it yet).
    public var isPicked: Bool { picked == true }
}

/// A change on its way to the lights (amadeus/show/live.py, replan_status): "planning" (the tracks planned again),
/// or "waiting" (the playing track's new plan takes over as the next phrase starts, `inSeconds` from now; nil: in
/// its last phrase, the next track brings it).
public struct Replan: Decodable, Sendable, Equatable {
    public var state: String
    public var inSeconds: Double?

    enum CodingKeys: String, CodingKey { case state, inSeconds = "in" }
}

/// One of the operator's show preferences (amadeus/show/prefs.py): its steps (the first: the show's own way) and where
/// it stands, for the whole night.
public struct ShowPref: Decodable, Sendable, Equatable, Identifiable {
    public var name: String
    public var steps: [String]
    public var value: String
    public var id: String { name }
    /// At its first step: the show's own way.
    public var isDefault: Bool { value == steps.first }
    /// The operator's Ambience (amadeus/engine/ambience.py), switched on: slow light, the other preferences rest.
    public var isAmbienceOn: Bool { name == "ambience" && value == "on" }
}

/// A named show (amadeus/director/style.py, NAMED): a style of its own within a genre, for a DJ's whole set.
public struct NamedShow: Decodable, Sendable, Equatable, Identifiable {
    public var key: String
    public var title: String
    public var genre: String
    public var id: String { key }
}

/// The operator's haze push: the hazers at `level` for `seconds`, then the room kept that hazy with bursts.
public struct HazePush: Decodable, Sendable, Equatable {
    public var level: Double
    public var seconds: Double
    /// How often a hold burst tops the haze up (nil: as the room is said to clear).
    public var every: Double?
    /// "push" (for `left` seconds more) or "hold".
    public var mode: String
    public var left: Double
}

public struct Frame: Decodable, Sendable {
    public var t: Double
    public var phrase: Int
    /// The beat position (beat index + phase), when the engine sends it.
    public var bp: Double?
    /// Per element: [dimmer, r, g, b, white, pan, tilt]
    public var fx: [[Float]]
    public var bands: [Float]
    /// While lights strobe: the share of the rig that does (x, 0..1) and its flash on the beat grid now (y, 0 dark ..
    /// 1 lit). The LED wall flashes with it.
    public var strobe: SIMD2<Float>?
    public var beam: [String?]
    public var dirs: [SIMD3<Float>?]
    public var lz: [[LaserBeam]?]
    /// Per element: the gobo in a head's beam (nil: an open beam, or not a head).
    public var gobo: [GoboState?]
    /// Per element: a head's zoom, 0 tightest .. 1 widest (nil: no zoom).
    public var zoom: [Float?]
    /// Per element: the colour of a head's LED ring round the lens (nil: off, or no ring).
    public var ring: [SIMD3<Float>?]
    /// Per element: a bee eye's front, how fast it turns (turns/s, negative the other way) and each lens lit
    /// 0 .. 1 (nil: not a bee eye).
    public var bee: [BeeState?]
    public var decks: [DeckInfo]?
    /// What the laser guard did this frame: laser id → "zone 'Audience'" / "blanked (…)".
    public var laserGuard: [String: String]?
    /// VirtualDJ on another computer: the link's health.
    public var link: LinkStatus?
    /// OpenAI refuses the key: the warning to show.
    public var aiKey: String?
    /// A status frame (Perform mode): time, phrase, decks; no fixtures.
    public var lite: Bool
    /// Each smoke machine's output now, 0..1 (element id → level).
    public var fog: [String: Float]
    /// The show arc (live mode).
    public var arc: ArcStatus?
    /// A timecode show playing live: the expressive pads and the song's feel dial (amadeus/show/padlive.py).
    public var pads: PadStatus?

    enum CodingKeys: String, CodingKey { case t, phrase, bp, fx, bands, strobe, beam, dirs, lz, gobo, zoom, ring, bee, decks, laserGuard = "guard", link, aiKey = "ai_key", lite, fog, arc, pads }

    /// A still frame made in the app (the rig editor's light test): fixtures lit, heads pointed.
    public init(fx: [[Float]], dirs: [SIMD3<Float>?]) {
        t = 0; phrase = 0; bp = nil; self.fx = fx; bands = []; strobe = nil; beam = dirs.map { $0 == nil ? nil : "open" }
        self.dirs = dirs; lz = fx.map { _ in nil }; gobo = []; zoom = []; ring = []; bee = []; decks = nil; laserGuard = nil; link = nil; aiKey = nil; lite = false; fog = [:]; arc = nil; pads = nil
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        t = try c.decodeIfPresent(Double.self, forKey: .t) ?? 0
        phrase = try c.decodeIfPresent(Int.self, forKey: .phrase) ?? 0
        bp = try c.decodeIfPresent(Double.self, forKey: .bp)
        fx = try c.decodeIfPresent([[Float]].self, forKey: .fx) ?? []
        bands = try c.decodeIfPresent([Float].self, forKey: .bands) ?? []
        strobe = ((try? c.decodeIfPresent([Float].self, forKey: .strobe)) ?? nil).flatMap { $0.count >= 2 ? SIMD2($0[0], $0[1]) : nil }
        beam = try c.decodeIfPresent([String?].self, forKey: .beam) ?? []
        dirs = (try c.decodeIfPresent([[Float]?].self, forKey: .dirs) ?? []).map { d in
            d.flatMap { $0.count >= 3 ? SIMD3($0[0], $0[1], $0[2]) : nil }
        }
        lz = (try c.decodeIfPresent([[[Float]]?].self, forKey: .lz) ?? []).map { beams in
            beams?.compactMap { b in
                b.count >= 7 ? LaserBeam(dir: SIMD3(b[0], b[1], b[2]), color: SIMD3(b[3], b[4], b[5]), bright: b[6]) : nil
            }
        }
        gobo = ((try? c.decodeIfPresent([[Float]?].self, forKey: .gobo)) ?? nil ?? []).map { g in
            g.flatMap { v in
                guard v.count >= 6 else { return nil }
                let more = v.count >= 10   // (an engine before the second wheel and the animation wheel sends six)
                return GoboState(picture: Int(v[0]), next: Int(v[1]), slide: v[2], turn: v[3], shake: v[4], prism: v[5] > 0.5,
                                 layerPicture: more ? Int(v[6]) : -1, layerScroll: more ? v[7] : 0,
                                 animation: more && v[8] > 0.5, animationTurn: more ? v[9] : 0)
            }
        }
        zoom = (try? c.decodeIfPresent([Float?].self, forKey: .zoom)) ?? nil ?? []
        ring = ((try? c.decodeIfPresent([[Float]?].self, forKey: .ring)) ?? nil ?? []).map { r in
            r.flatMap { $0.count >= 3 ? SIMD3($0[0], $0[1], $0[2]) : nil }
        }
        bee = ((try? c.decodeIfPresent([[Float]?].self, forKey: .bee)) ?? nil ?? []).map { b in
            b.flatMap { $0.count >= 2 ? BeeState(turns: $0[0], lit: Array($0.dropFirst())) : nil }
        }
        decks = try c.decodeIfPresent([DeckInfo].self, forKey: .decks)
        laserGuard = try? c.decodeIfPresent([String: String].self, forKey: .laserGuard)
        link = try? c.decodeIfPresent(LinkStatus.self, forKey: .link)
        aiKey = try? c.decodeIfPresent(String.self, forKey: .aiKey)
        lite = try c.decodeIfPresent(Bool.self, forKey: .lite) ?? false
        fog = (try? c.decodeIfPresent([String: Float].self, forKey: .fog)) ?? [:]
        arc = try? c.decodeIfPresent(ArcStatus.self, forKey: .arc)
        pads = try? c.decodeIfPresent(PadStatus.self, forKey: .pads)
    }
}

/// The expressive pads of the timecode show playing live (amadeus/show/padlive.py): how many taps the song has
/// trained, what the engine read from them in the section playing, and the song's feel dial.
public struct PadStatus: Decodable, Sendable, Equatable {
    /// Taps trained on this song so far.
    public var trained: Int
    /// Taps since the last training (trained at the next section).
    public var fresh: Int
    /// What the engine read from the taps here ("following the snare · every note · punchy · sweeping"), or "".
    public var says: String
    /// The feel dial, 0 tranquil … 1 epic (nil: Auto, heard from the song).
    public var feel: Double?
    /// The feel the show plays at (the dial, or what was heard); nil while it is being written.
    public var heard: Double?
    /// A calm show (film score, ambient): the feel shapes it.
    public var calm: Bool

    enum CodingKeys: String, CodingKey { case trained, fresh, says, feel, heard, calm }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        trained = try c.decodeIfPresent(Int.self, forKey: .trained) ?? 0
        fresh = try c.decodeIfPresent(Int.self, forKey: .fresh) ?? 0
        says = try c.decodeIfPresent(String.self, forKey: .says) ?? ""
        feel = try c.decodeIfPresent(Double.self, forKey: .feel)
        heard = try c.decodeIfPresent(Double.self, forKey: .heard)
        calm = try c.decodeIfPresent(Bool.self, forKey: .calm) ?? false
    }
}

/// A message on the feed.
public enum FeedMessage: Sendable {
    case hello(Hello)
    case frame(Frame)
    /// Perform Only: the lights in short, per half of the rig [level, r, g, b] (amadeus/show/feed.py Feed.glow).
    case glow([[Float]])
    /// The songs that play as a timecode show (amadeus/timecode/songs.py).
    case timecodeSongs([TimecodeSong])

    public static func decode(_ data: Data) -> FeedMessage? {
        struct Kind: Decodable { var type: String }
        guard let kind = try? JSONDecoder().decode(Kind.self, from: data) else { return nil }
        switch kind.type {
        case "hello": return (try? JSONDecoder().decode(Hello.self, from: data)).map(FeedMessage.hello)
        case "frame": return (try? JSONDecoder().decode(Frame.self, from: data)).map(FeedMessage.frame)
        case "glow":
            struct Glow: Decodable { var fx: [[Float]] }
            return (try? JSONDecoder().decode(Glow.self, from: data)).map { FeedMessage.glow($0.fx) }
        case "timecode_songs":
            struct Songs: Decodable { var songs: [TimecodeSong] }
            return (try? JSONDecoder().decode(Songs.self, from: data)).map { FeedMessage.timecodeSongs($0.songs) }
        default: return nil
        }
    }
}

/// A song that plays as a timecode show; `saved`: its show is written for this set on this rig.
public struct TimecodeSong: Decodable, Sendable, Identifiable, Equatable {
    public var id: String
    public var title: String
    public var saved: Bool
}
