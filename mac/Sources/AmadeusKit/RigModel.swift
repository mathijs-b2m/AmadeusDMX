// A set on a rig, editable: the rig's trusses, stage and zones, and where every fixture of the set sits on it.
// It is the combined view the engine reads (amadeus/rig/store.py compose); saving goes through the engine's
// setup API, which splits it back into the set file (the gear) and the rig file (the venue and placements).
// Unknown keys are kept as they are, so the engine and the web UI keep working.
//
// Placement model (shared with amadeus/geometry.py):
//   fixture.x       position across the stage as a fraction of stage.width_m
//   fixture.y_m     towards the audience (y = 0: the stage's front edge), z_m: height
//   fixture.rot_deg the fixture turned counter-clockwise seen from above; a bar runs along +x at 0°
//   fixture.aim     [azimuth°, elevation°] for fixtures without motors (pars, bars, strobes, blinders)
//   fixture.mount   hang (under a truss) | stand (on top / on a stand) | floor
//   fixture.truss, truss_pos_m, truss_side: the truss it is clamped to, where along it, and on which of the
//                   box truss's four sides: under | top | front (audience side) | back (editor bookkeeping)
import Foundation
import simd

public struct Truss: Codable, Sendable, Identifiable, Equatable, Hashable {
    public var id: String
    public var type: String = "quatro"
    public var lengthM: Double
    public var xM: Double
    public var yM: Double
    public var zM: Double
    public var rotDeg: Double = 0
    public var vertical: Bool = false
    /// "circle": a round truss, hung flat (amadeus/rig/trusses.py): a full circle or an arc of `arcDeg` of
    /// `diameterM`, centred on xM/yM, the middle of the arc facing the audience (turned by rotDeg); lengthM is the
    /// length round the arc and follows the two.
    /// "carre": a rectangle of truss on four legs (a tower at each corner, to the floor), `widthM` across and
    /// `depthM` up and down the stage before rotDeg turns it, centred on xM/yM, the frame at zM; a closed loop like a
    /// full circle, lengthM its perimeter, measured round it from the middle of its front side.
    public var shape: String?
    /// A scaffold (type "scaffold"): a wall of tube standing on the floor (amadeus/rig/trusses.py), straight like a
    /// truss, zM its top, about `bayM` between its standards, `liftM` between its ledgers, `depthM` between its frames.
    public var bayM: Double?
    public var liftM: Double?
    public var diameterM: Double?
    public var arcDeg: Double?
    public var widthM: Double?
    public var depthM: Double?
    /// Where the heads on it play: "audience" or "down"; nil: automatic (down when it hangs over the crowd).
    public var aim: String?
    /// A light stand's (type "bridge" or "tbar") limits as the maker gives them: what it takes, how high it goes.
    public var maxKg: Double?
    public var maxHeightM: Double?
    public var minHeightM: Double?
    /// A light stand's bar: "deco" a triangle of deco truss (about 22 cm across); nil the 40 mm tube.
    public var bar: String?

    /// The usual round truss sizes (any other works too) and arcs.
    public static let ringDiameters: [Double] = [2, 3, 4, 5, 6, 8]
    public static let ringArcs: [Double] = [360, 180]
    /// Carrés as they are hired (any other size works too), their usual 3 m legs, and how far fixtures keep from a
    /// corner (the corner block and the leg).
    public static let carreSizes: [(Double, Double)] = [(3, 3), (4, 3), (4, 4), (6, 4)]
    public static let carreHeightM = 3.0
    public static let cornerClearM = 0.25
    /// Flight cases as they are sold, length × depth × the lid's height (any other size works too), how many fixtures
    /// one carries on its lid, and how far above the lid a fixture's centre is (as on the floor).
    public static let caseSizes: [(Double, Double, Double)] = [(1.0, 0.6, 0.7), (1.2, 0.6, 0.9), (0.6, 0.6, 1.0)]
    public static let caseMax = 2
    public static let caseTop = 0.3
    /// Scaffold walls to start from, width × height (any other size works too).
    public static let scaffoldSizes: [(Double, Double)] = [(8, 5), (12, 7), (16, 9), (20, 11)]

    enum CodingKeys: String, CodingKey {
        case id, type, lengthM = "length_m", xM = "x_m", yM = "y_m", zM = "z_m", rotDeg = "rot_deg", vertical
        case shape, diameterM = "diameter_m", arcDeg = "arc_deg", widthM = "width_m", depthM = "depth_m", bayM = "bay_m", liftM = "lift_m", aim, maxKg = "max_kg", maxHeightM = "max_height_m", minHeightM = "min_height_m", bar
    }

    /// A light stand as it is sold (amadeus/rig/trusses.py): a bridge on two tripods or a T-bar on one.
    public struct StandPreset: Sendable, Hashable {
        public let type: String, lengthM: Double, minHeightM: Double?, maxHeightM: Double, maxKg: Double
        public var title: String {
            let what = type == "tbar" ? "T-bar stand" : "Light bridge"
            return "\(what) \(lengthM.formatted()) m · up to \(maxHeightM.formatted()) m, \(maxKg.formatted()) kg"
        }
    }
    /// The usual budget ones: 3 m bridges up to 3 m (60 kg) and 2.65 m (25 kg), a sturdy T-bar stand up to 3.5 m
    /// (50 kg) and a light one up to 2.5 m (10 kg).
    public static let standPresets: [StandPreset] = [
        StandPreset(type: "bridge", lengthM: 3, minHeightM: nil, maxHeightM: 3, maxKg: 60),
        StandPreset(type: "bridge", lengthM: 3, minHeightM: 1.2, maxHeightM: 2.65, maxKg: 25),
        StandPreset(type: "tbar", lengthM: 1.2, minHeightM: 1.6, maxHeightM: 3.5, maxKg: 50),
        StandPreset(type: "tbar", lengthM: 1, minHeightM: 1.05, maxHeightM: 2.5, maxKg: 10),
    ]
    /// A light bridge's stands: this far in from the bar's ends.
    public static let standInsetM = 0.05

    public init(id: String, lengthM: Double, xM: Double, yM: Double, zM: Double, rotDeg: Double = 0, vertical: Bool = false) {
        self.id = id; self.lengthM = lengthM; self.xM = xM; self.yM = yM; self.zM = zM; self.rotDeg = rotDeg
        self.vertical = vertical
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id)
        type = try c.decodeIfPresent(String.self, forKey: .type) ?? "quatro"
        lengthM = try c.decodeIfPresent(Double.self, forKey: .lengthM) ?? 2
        xM = try c.decodeIfPresent(Double.self, forKey: .xM) ?? 0
        yM = try c.decodeIfPresent(Double.self, forKey: .yM) ?? -1
        zM = try c.decodeIfPresent(Double.self, forKey: .zM) ?? 3
        rotDeg = try c.decodeIfPresent(Double.self, forKey: .rotDeg) ?? 0
        vertical = try c.decodeIfPresent(Bool.self, forKey: .vertical) ?? false
        shape = try c.decodeIfPresent(String.self, forKey: .shape)
        diameterM = try c.decodeIfPresent(Double.self, forKey: .diameterM)
        arcDeg = try c.decodeIfPresent(Double.self, forKey: .arcDeg)
        widthM = try c.decodeIfPresent(Double.self, forKey: .widthM)
        depthM = try c.decodeIfPresent(Double.self, forKey: .depthM)
        bayM = try c.decodeIfPresent(Double.self, forKey: .bayM)
        liftM = try c.decodeIfPresent(Double.self, forKey: .liftM)
        aim = try c.decodeIfPresent(String.self, forKey: .aim)
        maxKg = try c.decodeIfPresent(Double.self, forKey: .maxKg)
        maxHeightM = try c.decodeIfPresent(Double.self, forKey: .maxHeightM)
        minHeightM = try c.decodeIfPresent(Double.self, forKey: .minHeightM)
        bar = try c.decodeIfPresent(String.self, forKey: .bar)
        normalise()
    }

    /// A round truss.
    public static func ring(id: String, diameter: Double, arc: Double = 360, xM: Double, yM: Double, zM: Double,
                            rotDeg: Double = 0) -> Truss {
        var t = Truss(id: id, lengthM: 1, xM: xM, yM: yM, zM: zM, rotDeg: rotDeg)
        t.shape = "circle"; t.diameterM = diameter; t.arcDeg = arc
        t.normalise()
        return t
    }

    /// A carré: a `width` × `depth` frame at `zM` on four legs.
    public static func carre(id: String, width: Double, depth: Double, xM: Double, yM: Double,
                             zM: Double = carreHeightM, rotDeg: Double = 0) -> Truss {
        var t = Truss(id: id, lengthM: 1, xM: xM, yM: yM, zM: zM, rotDeg: rotDeg)
        t.shape = "carre"; t.widthM = width; t.depthM = depth
        t.normalise()
        return t
    }

    /// A scaffold wall `width` across and `height` high.
    public static func scaffold(id: String, width: Double, height: Double, xM: Double, yM: Double) -> Truss {
        var t = Truss(id: id, lengthM: width, xM: xM, yM: yM, zM: height)
        t.type = "scaffold"; t.depthM = 1; t.bayM = 2.5; t.liftM = 1
        return t
    }

    /// A flight case on the floor, `length` × `depth`, its lid `height` above the floor.
    public static func flightCase(id: String, length: Double, depth: Double, height: Double, xM: Double, yM: Double) -> Truss {
        var t = Truss(id: id, lengthM: length, xM: xM, yM: yM, zM: height)
        t.type = "case"; t.depthM = depth
        return t
    }

    /// A truss this far in front of the stage edge hangs over the crowd (amadeus/rig/trusses.py OVER_CROWD_M).
    public static let overCrowdM = 1.0

    /// Where the heads on it play, automatic resolved: "audience", "down", or nil (wherever the director aims).
    public var lightAim: String? {
        if let aim, aim == "audience" || aim == "down" { return aim }
        if isScaffold { return "audience" }  // a wall: nothing to play behind it
        if isCase { return nil }  // on the floor: plays like the floor heads
        return !vertical && yM >= Self.overCrowdM ? "down" : nil
    }

    public var isRing: Bool { shape == "circle" && !vertical }
    /// A light stand: a tube on tripods (a bridge or a T-bar), not a box truss.
    public var isStand: Bool { (type == "bridge" || type == "tbar") && !vertical && !isLoop }
    /// A scaffold wall: tube, bays across and lifts up, standing on the floor.
    public var isScaffold: Bool { type == "scaffold" && !vertical && !isLoop }
    /// A flight case on the floor: a riser for one or two fixtures standing on its lid.
    public var isCase: Bool { type == "case" && !vertical && !isLoop }
    public var caseDepth: Double { depthM ?? 0.6 }
    /// Where on a case's lid a fixture dropped at `u` stands (amadeus/rig/trusses.py case_spot): in the middle when
    /// alone, a quarter of the case from an end when it shares it (`others`: where the ones on it stand).
    public func caseSpot(_ u: Double, others: [Double] = []) -> Double {
        let q = lengthM / 4
        guard let o = others.first else { return abs(u) < q / 2 ? 0 : (u < 0 ? -q : q) }
        if abs(o) > 1e-3 { return o > 0 ? -q : q }
        return u < 0 ? -q : q
    }
    /// A bar fixtures clamp close to: a light stand's tube, or a ledger of a scaffold.
    /// A light stand whose bar is a triangle of deco truss.
    public var isDeco: Bool { isStand && bar == "deco" }
    public var isTube: Bool { isStand || type == "ledger" }
    public var scaffoldDepth: Double { depthM ?? 1 }
    /// How many bays across and lifts up: the standards and ledgers share its size evenly, the top ledger at zM.
    public var scaffoldBays: Int { max(1, Int((lengthM / (bayM ?? 2.5)).rounded())) }
    public var scaffoldLifts: Int { max(1, Int((zM / (liftM ?? 1)).rounded())) }
    public func liftHeight(_ lift: Int) -> Double { zM * Double(lift) / Double(scaffoldLifts) }
    /// The ledger nearest height `z`.
    public func nearestLift(_ z: Double) -> Int { min(scaffoldLifts, max(1, Int((z / zM * Double(scaffoldLifts)).rounded()))) }
    /// Ledger `lift` of a scaffold's front frame, as a straight bar (under the scaffold's own id).
    public func ledger(_ lift: Int) -> Truss {
        let k = min(scaffoldLifts, max(1, lift)), n = normal * (scaffoldDepth / 2)
        var t = Truss(id: id, lengthM: lengthM, xM: xM + n.x, yM: yM + n.y, zM: liftHeight(k), rotDeg: rotDeg)
        t.type = "ledger"
        return t
    }
    /// The scaffold an LED wall hangs on: the widest one that faces the audience.
    public static func screenWall(_ trusses: [Truss]) -> Truss? {
        trusses.filter { $0.isScaffold && abs($0.rotDeg) < 1 }.max { $0.lengthM < $1.lengthM }
    }
    /// A carré: a rectangle of truss on four legs.
    public var isCarre: Bool { shape == "carre" && !vertical }
    /// A truss whose heads play round it: a round truss (or an arc) or a carré.
    public var isLoop: Bool { isRing || isCarre }
    /// A loop without ends: a full circle or a carré (round it, past one end is the other).
    public var isClosed: Bool { isFullRing || isCarre }
    public var carreWidth: Double { widthM ?? 3 }
    public var carreDepth: Double { depthM ?? 3 }
    /// A carré's corners, where its legs stand: front +x, back +x, back -x, front -x (the way round it goes).
    public var carreCorners: [SIMD2<Double>] {
        guard isCarre else { return [] }
        let w = carreWidth / 2, d = carreDepth / 2, r = rotDeg * .pi / 180
        return [(w, d), (w, -d), (-w, -d), (-w, d)].map { SIMD2(xM + cos(r) * $0.0 - sin(r) * $0.1, yM + sin(r) * $0.0 + cos(r) * $0.1) }
    }
    /// Where a light stand's tripods stand: under both ends of a bridge, under the middle of a T-bar.
    public var standFeet: [SIMD2<Double>] {
        guard isStand else { return [] }
        if type == "tbar" { return [SIMD2(xM, yM)] }
        let u = max(0, lengthM / 2 - Self.standInsetM)
        return [-u, u].map { SIMD2(point($0).x, point($0).y) }
    }
    public var isFullRing: Bool { isRing && arc >= 359.5 }
    public var arc: Double { min(360, max(10, arcDeg ?? 360)) }
    public var radius: Double { (diameterM ?? 4) / 2 }

    /// A round truss's length follows its diameter and arc (they are what is edited).
    public mutating func normalise() {
        if isRing { lengthM = (arc * .pi / 180 * radius * 1000).rounded() / 1000 }
        if isCarre { lengthM = 2 * (carreWidth + carreDepth) }
        if isStand {  // a stand goes as high (and as low) as it does
            let z = max(zM, minHeightM ?? 0)
            zM = min(z, maxHeightM ?? z)
        }
    }

    /// The angle (radians, counter-clockwise from +x) of the point `u` along a round truss from its arc's middle.
    public func ringAngle(_ u: Double) -> Double { (rotDeg + 90) * .pi / 180 - u / radius }

    /// Which way the truss runs at `u` (degrees; on a loop round it, so its "front" faces out of it).
    public func directionDeg(_ u: Double) -> Double {
        isRing ? ringAngle(u) * 180 / .pi - 90 : isCarre ? rotDeg + carreLocal(u).dir : rotDeg
    }

    /// Where `u` is round an unturned carré from its front middle, and which way the frame runs there (degrees).
    func carreLocal(_ u: Double) -> (x: Double, y: Double, dir: Double) {
        let w = carreWidth, d = carreDepth
        var s = (u + w / 2).truncatingRemainder(dividingBy: 2 * (w + d))  // from the front -x corner
        if s < 0 { s += 2 * (w + d) }
        if s < w { return (-w / 2 + s, d / 2, 0) }  // the front, towards +x
        if s < w + d { return (w / 2, d / 2 - (s - w), -90) }  // the +x side, upstage
        if s < 2 * w + d { return (w / 2 - (s - w - d), -d / 2, 180) }  // the back, towards -x
        return (-w / 2, -d / 2 + (s - 2 * w - d), 90)  // the -x side, downstage
    }

    /// `u` round a closed loop kept in -length/2..length/2 (past one end is the other).
    public func wrapped(_ u: Double) -> Double {
        var v = (u + lengthM / 2).truncatingRemainder(dividingBy: lengthM)
        if v < 0 { v += lengthM }
        return v - lengthM / 2
    }

    /// `u` moved off a carré's corner (cornerClearM), staying on the side it was on.
    public func carreClear(_ u: Double) -> Double {
        guard isCarre else { return u }
        let w = carreWidth, d = carreDepth, L = 2 * (w + d)
        var s = (u + w / 2).truncatingRemainder(dividingBy: L)
        if s < 0 { s += L }
        for c in [0, w, w + d, 2 * w + d, L] where abs(s - c) < Self.cornerClearM {
            s = s >= c ? c + Self.cornerClearM : c - Self.cornerClearM
            break
        }
        return wrapped(s - w / 2)
    }

    /// Unit vector along the truss (horizontal trusses).
    public var axis: SIMD2<Double> { SIMD2(cos(rotDeg * .pi / 180), sin(rotDeg * .pi / 180)) }
    /// Unit vector out of its front (towards the audience when it isn't turned).
    public var normal: SIMD2<Double> { SIMD2(-axis.y, axis.x) }

    /// A point on the truss: `u` metres from its centre along it (or above its base, for a tower).
    public func point(_ u: Double) -> SIMD3<Double> {
        if vertical { return SIMD3(xM, yM, zM - lengthM / 2 + u) }
        if isRing {
            let a = ringAngle(u)
            return SIMD3(xM + radius * cos(a), yM + radius * sin(a), zM)
        }
        if isCarre {
            let l = carreLocal(u)
            return SIMD3(xM + axis.x * l.x - axis.y * l.y, yM + axis.y * l.x + axis.x * l.y, zM)
        }
        return SIMD3(xM + axis.x * u, yM + axis.y * u, zM)
    }

    /// A horizontal truss as straight pieces (one for a straight truss, short chords round a ring, a carré's four
    /// sides), for drawing and picking.
    public func pieces(_ step: Double = 0.4) -> [(SIMD3<Double>, SIMD3<Double>)] {
        if isScaffold {  // the ledgers of its front frame
            return (1...scaffoldLifts).map { k in let l = ledger(k); return (l.point(-lengthM / 2), l.point(lengthM / 2)) }
        }
        if isCarre {
            let c = carreCorners.map { SIMD3($0.x, $0.y, zM) }
            return (0..<4).map { (c[($0 + 3) % 4], c[$0]) }  // front, +x side, back, -x side
        }
        guard isRing else { return [(point(-lengthM / 2), point(lengthM / 2))] }
        let n = max(8, Int((lengthM / step).rounded(.up)))
        return (0..<n).map { k in
            (point(-lengthM / 2 + lengthM * Double(k) / Double(n)), point(-lengthM / 2 + lengthM * Double(k + 1) / Double(n)))
        }
    }

    /// Where a point (seen from above) lands on the truss, and how far it is from it.
    public func project(_ p: SIMD2<Double>) -> (u: Double, distance: Double) {
        if vertical { return (0, simd_length(p - SIMD2(xM, yM))) }
        if isCarre {  // the nearest of its sides
            let w = carreWidth, d = carreDepth
            let starts = [-w / 2, w / 2, w / 2 + d, 3 * w / 2 + d]  // where each side starts round it
            var best = (u: 0.0, distance: Double.infinity)
            for (k, (a, b)) in pieces().enumerated() {
                let a2 = SIMD2(a.x, a.y), ab = SIMD2(b.x, b.y) - a2, len = simd_length(ab)
                let along = max(0, min(len, simd_dot(p - a2, ab / len)))
                let dist = simd_length(p - (a2 + ab / len * along))
                if dist < best.distance { best = (wrapped(starts[k] + along), dist) }
            }
            return best
        }
        if isRing {  // round the circle from the arc's middle, kept on the arc
            let d = p - SIMD2(xM, yM)
            var u = ((rotDeg + 90) * .pi / 180 - atan2(d.y, d.x)) * radius
            let C = 2 * .pi * radius
            u = (u + C / 2).truncatingRemainder(dividingBy: C)
            if u < 0 { u += C }
            u -= C / 2
            u = max(-lengthM / 2, min(lengthM / 2, u))
            let q = point(u)
            return (u, simd_length(p - SIMD2(q.x, q.y)))
        }
        let d = p - SIMD2(xM, yM)
        let u = max(-lengthM / 2, min(lengthM / 2, simd_dot(d, axis)))
        let q = SIMD2(xM, yM) + axis * u
        return (u, simd_length(p - q))
    }
}

/// A fixture definition (fixtures/BRAND/MODEL.json), the parts placement and drawing need.
public struct FixtureDefinition: Decodable, Sendable {
    public struct Physical: Decodable, Sendable {
        public var beamDeg: Double?
        public var beamDegMax: Double?
        public var lumens: Double?
        public var sizeMM: [Double]?
        public var fieldDeg: Double?
        enum CodingKeys: String, CodingKey {
            case beamDeg = "beam_deg", beamDegMax = "beam_deg_max", lumens, sizeMM = "size_mm", fieldDeg = "field_deg"
        }
    }
    public var manufacturer: String
    public var model: String
    public var kind: String
    public var physical: Physical?
    public var modes: [String: [[String: JSONValue]]]
    /// Why the show never drives it ("" if it does): see fixtures.inert in the engine.
    public var inert: String
    /// Something the user must do for it to be safe (a laser DMX can't keep off).
    public var warning: String?
    /// Made here from a common layout and not yet checked channel by channel on the fixture.
    public var needsCheck: Bool
    /// The lights a fixture is made of, per mode (a GigBAR: pars, derbies, a laser, a strobe, moving heads), as the
    /// converters read them from the channel names (amadeus/library/parts.py). Empty: it is one light.
    public var parts: [String: [Part]]

    public struct Part: Decodable, Sendable {
        public var name: String
        public var kind: String        // par | effect | strobe | laser | moving_head
        public var at: Double          // its place along the bar, from the middle (-0.5…0.5)
        enum CodingKeys: String, CodingKey { case name, kind, at }
        public init(from decoder: Decoder) throws {
            let c = try decoder.container(keyedBy: CodingKeys.self)
            name = try c.decodeIfPresent(String.self, forKey: .name) ?? "part"
            kind = try c.decodeIfPresent(String.self, forKey: .kind) ?? "par"
            at = try c.decodeIfPresent(Double.self, forKey: .at) ?? 0
        }
        /// Its id after the set fixture's: "gig/par-1" (parts.py slug).
        public var slug: String {
            let s = name.lowercased().replacingOccurrences(of: "[^a-z0-9]+", with: "-", options: .regularExpression)
                .trimmingCharacters(in: CharacterSet(charactersIn: "-"))
            return s.isEmpty ? "part" : s
        }
        public var elementKind: FixtureKind {
            switch kind {
            case "moving_head": .head
            case "laser": .laser
            case "strobe": .strobe
            default: .par
            }
        }
        /// How it is drawn: an effect light (a derby) as a box with a dome, the rest as their kind.
        public var look: String { kind == "effect" ? "effect" : kind }
    }

    struct Made: Decodable { var checked: Bool? }
    enum CodingKeys: String, CodingKey { case manufacturer, model, kind, physical, modes, inert, warning, laser, made, parts }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        manufacturer = try c.decodeIfPresent(String.self, forKey: .manufacturer) ?? ""
        model = try c.decodeIfPresent(String.self, forKey: .model) ?? ""
        kind = try c.decodeIfPresent(String.self, forKey: .kind) ?? "par"
        physical = try c.decodeIfPresent(Physical.self, forKey: .physical)
        modes = (try? c.decodeIfPresent([String: [[String: JSONValue]]].self, forKey: .modes)) ?? [:]
        warning = try c.decodeIfPresent(String.self, forKey: .warning)
        needsCheck = (try? c.decodeIfPresent(Made.self, forKey: .made)).flatMap { $0 }.map { !($0.checked ?? false) } ?? false
        parts = (try? c.decodeIfPresent([String: [Part]].self, forKey: .parts)) ?? [:]
        let reason = try c.decodeIfPresent(String.self, forKey: .inert) ?? ""
        inert = !reason.isEmpty ? reason
            : kind == "smoke" && !modes.values.joined().contains(where: { $0["attr"]?.string == "fog" })
                ? "a smoke machine whose output channel isn’t known: the show never fires it"
            : kind == "laser" && !c.contains(.laser) ? "a laser whose channels aren’t mapped by hand yet: it stays dark"
            : ""
    }

    /// What to tell someone adding it (nil: nothing special).
    public var addingNote: String? {
        let parts = [inert.isEmpty ? nil : "Not driven by the show: \(inert).", warning.map { "⚠ \($0)." }].compactMap { $0 }
        return parts.isEmpty ? nil : parts.joined(separator: " ")
    }

    public var name: String { "\(manufacturer) \(model)" }
    public var isMoving: Bool { kind == "moving_head" || kind == "moving_bar" }
    /// Housing size in metres (width = along a bar, height, depth).
    public var size: SIMD3<Double> {
        guard let s = physical?.sizeMM, s.count == 3, s.allSatisfy({ $0 > 0 }) else {
            return kind == "par_bar" || kind == "moving_bar" ? [1.0, 0.15, 0.1] : [0.3, 0.35, 0.25]
        }
        return SIMD3(s[0], s[1], s[2]) / 1000
    }
    public var elementKind: FixtureKind {
        switch kind {
        case "moving_head", "moving_bar": .head
        case "laser": .laser
        case "blinder": .blinder
        case "strobe": .strobe
        case "smoke": .smoke
        default: .par
        }
    }
    /// Cells per mode (1 = the fixture is one element).
    public func cells(_ mode: String) -> Int {
        let heads = Set((modes[mode] ?? []).compactMap { $0["head"]?.number }.map(Int.init))
        return max(1, heads.count)
    }
    public func channels(_ mode: String) -> Int { modes[mode]?.count ?? 0 }
    /// A party effect light (a magic ball, a derby, a moonflower): drawn as a box with a dome lens, not a par can
    /// (amadeus/library/fixtures.py effect_light).
    public var isEffectLight: Bool {
        guard kind == "par" else { return false }
        if modes.values.joined().contains(where: { $0["attr"]?.string?.contains("laser") == true }) { return true }
        return model.range(of: #"magic|derby|moon ?flower|kaleido|mushroom|butterfly|\d[ -]?in[ -]?1|effect|laser"#,
                           options: [.regularExpression, .caseInsensitive]) != nil
    }
    /// An LED tube (a Freedom Stick, an Astera Titan): a stick that glows all round. Standing, it stands upright with
    /// its cells stacked from the bottom; hung, it lies along its truss (amadeus/library/fixtures.py tube).
    public var isTube: Bool {
        guard kind == "par" || kind == "par_bar", !isEffectLight else { return false }
        if model.range(of: #"\btubes?\b|\bstick\b|titan|helios|hyperion|pavotube"#, options: [.regularExpression, .caseInsensitive]) != nil {
            return true
        }
        guard kind == "par_bar", let s = physical?.sizeMM, s.count == 3, s.allSatisfy({ $0 > 0 }) else { return false }
        let o = s.sorted()
        return o[2] >= 12 * o[1]   // (fixtures.py TUBE_SLENDER)
    }
    /// What it is drawn and shown as (FixtureIcon, the stage's models): its kind, or "tube" / "effect".
    public var look: String { isTube ? "tube" : isEffectLight ? "effect" : kind }
    /// Its icon: "multi" for a fixture made of several lights (a GigBAR), else its look.
    public var iconLook: String { parts.values.contains { !$0.isEmpty } ? "multi" : look }
    /// A bar's length in metres: along its width, a tube's longest side (fixtures.py bar_length_m).
    public var barLength: Double {
        if isTube, let s = physical?.sizeMM, s.count == 3, let m = s.max(), m > 0 { return m / 1000 }
        return size.x
    }
    /// A zoom channel in any mode: the lens has a tightest and a widest beam.
    public var hasZoom: Bool { modes.values.joined().contains { $0["attr"]?.string == "zoom" } }
    /// Does the show light anything in this mode? (amadeus/library/mapper.py `plays`) A fixture that plays
    /// nothing (only effect, macro or unnamed channels) is one for the DMX mapper.
    public func plays(_ mode: String) -> Bool {
        let light: Set<String> = ["dimmer", "red", "green", "blue", "white", "uv", "cyan", "magenta", "yellow"]
        let attrs = Set(modes.values.joined().compactMap { $0["attr"]?.string })
        let blacklight = attrs.contains("uv") && attrs.isDisjoint(with: ["red", "green", "blue", "white", "cyan", "color_wheel"])
        return (modes[mode] ?? []).contains { c in
            guard let a = c["attr"]?.string, light.contains(a) else { return false }
            return c["default"] == nil || (a == "uv" && blacklight)
        }
    }
    public var defaultMode: String { modes.max { $0.value.count < $1.value.count }?.key ?? "" }
}

public struct PlacedFixture: Identifiable, Equatable, Sendable {
    /// "1.033", or what it is without a start address.
    public var patchText: String { address.map { "\(universe).\(String(format: "%03d", $0))" } ?? "no address" }

    public var id: String
    public var key: String
    public var mode: String
    public var universe: Int
    public var address: Int?      // nil: no start address yet (the visualiser only until you give it one)
    public var mount: String
    public var x: Double          // fraction of the stage width
    public var yM: Double
    public var zM: Double
    public var rotDeg: Double
    public var aim: SIMD2<Double>?  // azimuth, elevation (fixtures without motors)
    public var truss: String?
    public var trussPos: Double?
    public var trussLift: Int?      // on a scaffold: which ledger (1 is the lowest)
    public var side: String?        // under | top | front | back (on a truss)
    public var mountRoll: Double?   // 90: on the front face, 270: on the back face (rolled about the truss)
    /// Not mounted on this rig yet: it waits on the floor at the front (the engine's waiting spot).
    public var waiting = false

    /// Base → head, as the engine sees it (geometry.mount_up).
    public var up: SIMD3<Double> {
        let down = mount == "hang"
        guard down, let roll = mountRoll, roll != 0 else { return [0, 0, down ? -1 : 1] }
        let t = roll * .pi / 180, r = rotDeg * .pi / 180
        let n = SIMD3(-sin(r), cos(r), 0)               // R(-z) = -z cos t + n sin t
        return SIMD3(0, 0, -cos(t)) + n * sin(t)
    }

    public func position(width: Double) -> SIMD3<Double> { SIMD3(x * width, yM, zM) }

    public init(id: String, key: String, mode: String, universe: Int, address: Int?, mount: String, x: Double, yM: Double,
                zM: Double, rotDeg: Double, aim: SIMD2<Double>?, truss: String?, trussPos: Double?, side: String? = nil,
                mountRoll: Double? = nil) {
        self.id = id; self.key = key; self.mode = mode; self.universe = universe; self.address = address
        self.mount = mount; self.x = x; self.yM = yM; self.zM = zM; self.rotDeg = rotDeg; self.aim = aim
        self.truss = truss; self.trussPos = trussPos; self.side = side; self.mountRoll = mountRoll
    }
}

/// A set on a rig, editable. `raw` keeps everything the editor doesn't touch.
public struct RigDocument: Equatable {
    public var rig: String
    public var set: String
    public var raw: [String: JSONValue]
    public var trusses: [Truss]
    public var fixtures: [PlacedFixture]
    public var zones: [Zone]
    public var stage: Stage
    /// When it was read (`_loaded`, amadeus/rig/links.py): sent back on save, never part of comparing documents.
    public var loaded = LoadStamp()

    /// A stamp every equal document shares: a fresh read of the same file is still the same document.
    public struct LoadStamp: Equatable, Sendable {
        public var ns: Double?
        public init(ns: Double? = nil) { self.ns = ns }
        public static func == (a: Self, b: Self) -> Bool { true }
    }

    /// What belongs to the rig rather than the set, and a fixture's fields that say where it is
    /// (amadeus/rig/store.py: RIG_KEYS, PLACEMENT_KEYS).
    public static let rigKeys = ["stage", "trusses", "zones", "screen"]
    public static let placementKeys = ["x", "y_m", "z_m", "mount", "rot_deg", "aim", "truss", "truss_pos_m", "truss_lift", "truss_side",
                                       "mount_roll_deg", "reverse", "width", "group", "bar_aim", "dj_spot"]
    public static let unplacedKey = "_unplaced"

    /// The set placed on the rig (amadeus/rig/store.py compose).
    public static func compose(set: [String: JSONValue], rig: [String: JSONValue], setName: String) -> [String: JSONValue] {
        var out = set.filter { !rigKeys.contains($0.key) }
        for k in rigKeys { if let v = rig[k] { out[k] = v } }
        let places = rig["placements"]?.object?[setName]?.object ?? [:]
        var fixtures = (out["fixtures"]?.array ?? []).compactMap(\.object)
        let waiting = fixtures.filter { places[$0["id"]?.string ?? ""] == nil }.count
        let deck = out["stage"]?.object?["deck_m"]?.number ?? 0   // a raised stage: they wait on its deck (store.py)
        var k = 0
        for i in fixtures.indices {
            for key in placementKeys { fixtures[i][key] = nil }
            if let p = places[fixtures[i]["id"]?.string ?? ""]?.object {
                fixtures[i].merge(p) { _, new in new }
            } else {
                let spot: [String: JSONValue] = ["x": .number(((Double(k) + 1) / Double(waiting + 1) * 10000).rounded() / 10000),
                                                 "y_m": .number(-0.3), "z_m": .number(((0.25 + deck) * 1000).rounded() / 1000),
                                                 "mount": .string("floor")]
                fixtures[i].merge(spot) { _, new in new }
                fixtures[i][unplacedKey] = .object(spot)
                k += 1
            }
        }
        out["fixtures"] = .array(fixtures.map(JSONValue.object))
        return out
    }

    public init(rig: String, set: String, data: Data) throws {
        self.rig = rig
        self.set = set
        raw = try JSONDecoder().decode([String: JSONValue].self, from: data)
        loaded = LoadStamp(ns: raw.removeValue(forKey: "_loaded")?.number)
        stage = (raw["stage"]).flatMap { try? JSONDecoder().decode(Stage.self, from: JSONEncoder().encode($0)) } ?? Stage()
        trusses = (raw["trusses"]).flatMap { try? JSONDecoder().decode([Truss].self, from: JSONEncoder().encode($0)) } ?? []
        zones = (raw["zones"]).flatMap { try? JSONDecoder().decode([Zone].self, from: JSONEncoder().encode($0)) } ?? []
        let mounts: [String: (Double, Double)] = ["stand": (-0.6, 1.8), "hang": (-1.0, 3.0), "floor": (-0.4, 0.3)]
        let deck = stage.deckM
        fixtures = (raw["fixtures"]?.array ?? []).compactMap { v in
            guard let o = v.object, let id = o["id"]?.string, let key = o["fixture"]?.string else { return nil }
            let mount = o["mount"]?.string ?? "stand"
            let d = mounts[mount] ?? (-0.6, 1.8)
            let aim = o["aim"]?.array.flatMap { a in a.count == 2 ? SIMD2(a[0].number ?? 0, a[1].number ?? 0) : nil }
            var f = PlacedFixture(id: id, key: key, mode: o["mode"]?.string ?? "", universe: Int(o["universe"]?.number ?? 1),
                                  address: o["address"]?.number.map { Int($0) }, mount: mount, x: o["x"]?.number ?? 0.5,
                                  yM: o["y_m"]?.number ?? d.0, zM: o["z_m"]?.number ?? d.1, rotDeg: o["rot_deg"]?.number ?? 0,
                                  aim: aim, truss: o["truss"]?.string, trussPos: o["truss_pos_m"]?.number,
                                  side: o["truss_side"]?.string, mountRoll: o["mount_roll_deg"]?.number)
            f.trussLift = o["truss_lift"]?.number.map { Int($0) }
            f.waiting = o[Self.unplacedKey] != nil
            // a waiting spot the engine gave at the hall floor's height (store.py): on a raised stage, on its deck
            if f.waiting, f.mount == "floor", f.zM < deck, Stage.onStage(x: f.x, yM: f.yM) { f.zM += deck }
            return f
        }
    }

    public var width: Double { stage.widthM }
    public var label: String { "\(set) on \(rig)" }

    /// Two fixtures trade places (where each hangs, which way round, on which truss): the check after hanging found
    /// them hung the other way about. Their gear, patch and calibration stay their own.
    public mutating func swapPlacements(_ a: String, _ b: String) {
        guard a != b, let i = fixtures.firstIndex(where: { $0.id == a }), let j = fixtures.firstIndex(where: { $0.id == b }) else { return }
        let fi = fixtures[i], fj = fixtures[j]
        for (k, from) in [(i, fj), (j, fi)] {
            fixtures[k].mount = from.mount; fixtures[k].x = from.x; fixtures[k].yM = from.yM; fixtures[k].zM = from.zM
            fixtures[k].rotDeg = from.rotDeg; fixtures[k].aim = from.aim; fixtures[k].truss = from.truss
            fixtures[k].trussPos = from.trussPos; fixtures[k].trussLift = from.trussLift; fixtures[k].side = from.side; fixtures[k].mountRoll = from.mountRoll
            fixtures[k].waiting = from.waiting
        }
        // the placement fields the editor doesn't model (reverse, width, group) trade places too
        let other = Set(Self.placementKeys).subtracting(["x", "y_m", "z_m", "mount", "rot_deg", "aim", "truss", "truss_pos_m", "truss_lift",
                                                         "truss_side", "mount_roll_deg"])
        let ra = rawFixture(a), rb = rawFixture(b)
        updateRaw(a) { o in for k in other { o[k] = rb[k] } }
        updateRaw(b) { o in for k in other { o[k] = ra[k] } }
    }

    /// Calibration fields set on a fixture of the set (pan_invert, pan_home_deg, tilt_invert…).
    public mutating func calibrate(_ id: String, _ fields: [String: JSONValue]) {
        updateRaw(id) { o in o.merge(fields) { _, new in new } }
    }

    /// The head group a fixture is put in by hand (amadeus/rig/groups.py); nil: grouped by where it stands.
    public func group(_ id: String) -> String? { rawFixture(id)["group"]?.string }

    /// The hand-made group names on this rig, sorted.
    public var groupNames: [String] {
        Array(Set(fixtures.filter { !$0.waiting }.compactMap { group($0.id) })).sorted()
    }

    /// These fixtures into one hand-made group, or back to grouping by where they stand (nil or blank).
    public mutating func setGroup(_ ids: Set<String>, _ name: String?) {
        let name = name?.trimmingCharacters(in: .whitespaces) ?? ""
        for id in ids { updateRaw(id) { o in o["group"] = name.isEmpty ? nil : .string(name) } }
    }

    /// Where a row of tilting bars points (amadeus/engine/barrow.py): "audience" low over the floor into the room,
    /// "up" over the stage; nil: by where the row stands.
    public func barAim(_ id: String) -> String? { rawFixture(id)["bar_aim"]?.string }

    /// The bars standing in a row with these: the same model on the same mount, at about their depth and height
    /// (amadeus/rig/barrows.py). The show plays such a row as one, so a row's setting goes to all of it.
    public func barRow(_ ids: Set<String>) -> Set<String> {
        let picked = fixtures.filter { ids.contains($0.id) && !$0.waiting }
        let row = fixtures.filter { f in
            !f.waiting && picked.contains { $0.key == f.key && $0.mount == f.mount
                && abs($0.yM - f.yM) <= 0.5 && abs($0.zM - f.zM) <= 0.5 }
        }
        return Set(row.map(\.id))
    }

    /// The row of these bars points there ("audience", "up"), or by where it stands again (nil or blank).
    public mutating func setBarAim(_ ids: Set<String>, _ aim: String?) {
        let aim = aim ?? ""
        for id in barRow(ids) { updateRaw(id) { o in o["bar_aim"] = aim.isEmpty ? nil : .string(aim) } }
    }

    /// A light that lights the DJ (amadeus/engine/djspot.py): in no look, aimed at the DJ, its level worked out.
    public func djSpot(_ id: String) -> Bool { if case .bool(true) = rawFixture(id)["dj_spot"] { true } else { false } }

    /// These light the DJ, or play in the show again.
    public mutating func setDjSpot(_ ids: Set<String>, _ on: Bool) {
        for id in ids { updateRaw(id) { o in o["dj_spot"] = on ? .bool(true) : nil } }
    }

    public func rawFixture(_ id: String) -> [String: JSONValue] {
        (raw["fixtures"]?.array ?? []).compactMap(\.object).first { $0["id"]?.string == id } ?? [:]
    }

    private mutating func updateRaw(_ id: String, _ body: (inout [String: JSONValue]) -> Void) {
        guard var list = raw["fixtures"]?.array,
              let i = list.firstIndex(where: { $0.object?["id"]?.string == id }), var o = list[i].object else { return }
        body(&o)
        list[i] = .object(o)
        raw["fixtures"] = .array(list)
    }
    public var waitingCount: Int { fixtures.filter(\.waiting).count }

    public var hasScreen: Bool {
        switch raw["screen"] {
        case nil, .some(.null), .some(.bool(false)): false
        default: true
        }
    }

    /// The LED wall's pixels (`screen.pixels`), nil when not given.
    public var screenPixels: (w: Int, h: Int)? { ScreenShape.pixels(raw["screen"]) }
    /// The LED wall's shape, width over height.
    public var screenAspect: Double { ScreenShape.aspect(screenPixels) }

    /// The set as JSON, with the editor's changes merged into what was there.
    public func json() throws -> Data {
        var out = raw
        out["_loaded"] = loaded.ns.map(JSONValue.number)
        out["trusses"] = trusses.isEmpty ? nil : try JSONDecoder().decode(JSONValue.self, from: JSONEncoder().encode(trusses))
        out["zones"] = zones.isEmpty ? nil : try JSONDecoder().decode(JSONValue.self, from: JSONEncoder().encode(zones))
        let old = Dictionary((raw["fixtures"]?.array ?? []).compactMap { v -> (String, [String: JSONValue])? in
            guard let o = v.object, let id = o["id"]?.string else { return nil }
            return (id, o)
        }, uniquingKeysWith: { a, _ in a })
        out["fixtures"] = .array(fixtures.map { f in
            var o = old[f.id] ?? [:]
            let r = { (v: Double, k: Double) in (v * k).rounded() / k }
            if f.waiting {  // not mounted: its waiting spot, marked as such (the engine doesn't save it as a place)
                for k in Self.placementKeys { o[k] = nil }
                let spot: [String: JSONValue] = ["x": .number(r(f.x, 10000)), "y_m": .number(r(f.yM, 1000)),
                                                 "z_m": .number(r(f.zM, 1000)), "mount": .string(f.mount)]
                o.merge(spot) { _, new in new }
                o[Self.unplacedKey] = .object(spot)
                o["id"] = .string(f.id); o["fixture"] = .string(f.key); o["mode"] = .string(f.mode)
                o["universe"] = .number(Double(f.universe)); o["address"] = f.address.map { .number(Double($0)) }
                return .object(o)
            }
            o[Self.unplacedKey] = nil
            o["id"] = .string(f.id); o["fixture"] = .string(f.key); o["mode"] = .string(f.mode)
            o["universe"] = .number(Double(f.universe)); o["address"] = f.address.map { .number(Double($0)) }
            o["mount"] = .string(f.mount)
            o["x"] = .number(r(f.x, 10000)); o["y_m"] = .number(r(f.yM, 1000)); o["z_m"] = .number(r(f.zM, 1000))
            o["rot_deg"] = f.rotDeg == 0 ? nil : .number(r(f.rotDeg, 10))
            o["aim"] = f.aim.map { .array([.number(r($0.x, 10)), .number(r($0.y, 10))]) }
            o["truss"] = f.truss.map(JSONValue.string)
            o["truss_pos_m"] = f.trussPos.map { .number(r($0, 1000)) }
            o["truss_lift"] = f.truss == nil ? nil : f.trussLift.map { .number(Double($0)) }
            o["truss_side"] = f.truss == nil ? nil : f.side.map(JSONValue.string)
            o["mount_roll_deg"] = (f.mountRoll ?? 0) == 0 ? nil : .number(f.mountRoll!)
            return .object(o)
        })
        let enc = JSONEncoder()
        enc.outputFormatting = [.prettyPrinted, .sortedKeys, .withoutEscapingSlashes]
        return try enc.encode(out)
    }
}

// MARK: - elements, as the engine expands them (amadeus/fixtures.py expand + geometry.position)

public enum RigElements {
    /// Does it stand on its end: a standing tube (fixtures.py upright)?
    public static func standsUpright(_ f: PlacedFixture, _ def: FixtureDefinition?) -> Bool { f.mount != "hang" && def?.isTube == true }

    /// Where a fixture's housing reaches from and to, for a click on it: along a bar, up a standing tube; one point
    /// for a fixture of one cell.
    public static func span(_ f: PlacedFixture, _ def: FixtureDefinition?, width: Double) -> (from: SIMD3<Double>, to: SIMD3<Double>) {
        let p = f.position(width: width), length = def?.barLength ?? 1
        if standsUpright(f, def) { return (p, p + SIMD3(0, 0, length)) }
        if (def?.cells(f.mode) ?? 1) <= 1 { return (p, p) }
        let r = f.rotDeg * .pi / 180, half = SIMD3(cos(r), sin(r), 0) * (length / 2)
        return (p - half, p + half)
    }

    static let staticAim: [FixtureKind: SIMD2<Double>] = [.par: [0, 80], .blinder: [0, 7], .strobe: [0, 8], .smoke: [0, 10]]

    public static func direction(azimuth: Double, elevation: Double) -> SIMD3<Double> {
        let a = azimuth * .pi / 180, e = elevation * .pi / 180
        return SIMD3(cos(e) * sin(a), cos(e) * cos(a), sin(e))
    }

    /// Visualiser elements for a set (cells of bars along the bar), with the extra drawing facts.
    public static func elements(_ doc: RigDocument, definitions: (String) -> FixtureDefinition?) -> [FixtureInfo] {
        var out: [FixtureInfo] = []
        for f in doc.fixtures {
            let def = definitions(f.key)
            let kind = def?.elementKind ?? .par
            let n = def?.cells(f.mode) ?? 1
            let length = def?.barLength ?? 1
            let base = f.position(width: doc.width)
            let r = f.rotDeg * .pi / 180
            // a standing tube stands upright on its base: its cells stacked from the bottom (geometry.position)
            let upright = standsUpright(f, def)
            if let parts = def?.parts[f.mode], !parts.isEmpty, let def {   // a GigBAR: one element per light on it
                for part in parts {
                    let off = part.at * length
                    var info = FixtureInfo(id: "\(f.id)/\(part.slug)", kind: part.elementKind, label: "\(def.name) \(part.name)",
                                           pos: base + SIMD3(off * cos(r), off * sin(r), 0), mount: f.mount,
                                           beamDeg: part.kind == "effect" ? max(def.physical?.beamDeg ?? 25, 40) : def.physical?.beamDeg ?? 25)
                    info.fixture = info.id
                    info.partOf = f.id
                    info.body = part.look
                    info.rot = f.rotDeg
                    info.truss = f.truss
                    if info.kind == .head { info.up = f.up; info.flux = BeamLight.flux(lumens: nil) }
                    if info.kind == .par || info.kind == .strobe {
                        // hung: down over the floor; standing: the bar's face to the dance floor (geometry.static_aim)
                        let aim = f.aim ?? (info.kind == .par && f.mount == "hang" ? [0, -40] : [0, -20])
                        info.dir = direction(azimuth: aim.x - f.rotDeg, elevation: aim.y)
                    }
                    out.append(info)
                }
                continue
            }
            for k in 0..<n {
                let off = n == 1 ? 0 : -length / 2 + length * (Double(k) + 0.5) / Double(n)
                let pos = upright ? base + SIMD3(0, 0, length / 2 + off) : base + SIMD3(off * cos(r), off * sin(r), 0)
                var info = FixtureInfo(id: n == 1 ? f.id : "\(f.id).\(k + 1)", kind: kind, label: def?.name ?? f.key,
                                       pos: pos, mount: f.mount, beamDeg: def?.physical?.beamDeg ?? 25,
                                       beamWide: def?.physical?.beamDegMax)
                info.fixture = f.id
                info.body = def?.look
                if kind == .head {
                    info.flux = BeamLight.flux(lumens: def?.physical?.lumens)
                    if let fd = def?.physical?.fieldDeg, fd > info.beamDeg { info.field = fd / info.beamDeg }
                }
                info.rot = f.rotDeg
                info.truss = f.truss
                if kind == .head { info.up = f.up }
                info.size = def.map { [$0.size.x, $0.size.y, $0.size.z] }
                if n > 1 || upright { info.cells = n; info.length = length }
                if kind == .par || kind == .blinder || kind == .strobe || kind == .smoke {
                    // a hung par shines down over the floor in front (geometry.static_aim): an uplighter's aim is up
                    let aim = f.aim ?? (kind == .par && f.mount == "hang" ? [0, -40] : staticAim[kind] ?? [0, 80])
                    info.dir = direction(azimuth: aim.x - f.rotDeg, elevation: aim.y)
                }
                out.append(info)
            }
        }
        return out
    }
}

// MARK: - zones: where beams may (not) go

/// A zone in the room that limits beams (`zones` in the set file; amadeus/zones.py enforces them).
///
///   kind  avoid     artistic: moving-head beams stay off it (a wall, the set, the LED wall, a VIP corner)
///         keep_in   artistic: moving-head beams land only inside it (e.g. the dance floor and the sky)
///         laser_out safety: no laser beam may enter it (with a safety margin); the engine lifts/shrinks
///                   the pattern, or blanks the laser. On top of the laser's masking plate, never instead.
///   shape rect  a flat rectangle: `size` = [width, height], turned by `rot_deg` (around z) and tilted by
///               `tilt_deg` (0 = upright, facing the audience; 90 = lying flat, like a ceiling over the crowd)
///         box   `size` = [width, depth, height], turned by `rot_deg`
public struct Zone: Codable, Sendable, Identifiable, Equatable, Hashable {
    public var id: String
    public var name: String
    public var kind: String          // avoid | keep_in | laser_out
    public var shape: String         // rect | box
    public var center: [Double]      // x, y, z (m)
    public var size: [Double]
    public var rotDeg: Double = 0
    public var tiltDeg: Double = 0
    public var marginDeg: Double = 3
    public var applies: String = "auto"  // auto (heads for avoid/keep_in, lasers for laser_out) | heads | lasers | all
    public var enabled: Bool = true

    enum CodingKeys: String, CodingKey {
        case id, name, kind, shape, center, size, rotDeg = "rot_deg", tiltDeg = "tilt_deg", marginDeg = "margin_deg"
        case applies, enabled
    }

    public init(id: String, name: String, kind: String, shape: String, center: SIMD3<Double>, size: [Double],
                rotDeg: Double = 0, tiltDeg: Double = 0) {
        self.id = id; self.name = name; self.kind = kind; self.shape = shape
        self.center = [center.x, center.y, center.z]; self.size = size; self.rotDeg = rotDeg; self.tiltDeg = tiltDeg
        marginDeg = kind == "laser_out" ? 5 : 2
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id)
        name = try c.decodeIfPresent(String.self, forKey: .name) ?? id
        kind = try c.decodeIfPresent(String.self, forKey: .kind) ?? "avoid"
        shape = try c.decodeIfPresent(String.self, forKey: .shape) ?? "rect"
        center = try c.decodeIfPresent([Double].self, forKey: .center) ?? [0, 0, 2]
        size = try c.decodeIfPresent([Double].self, forKey: .size) ?? [2, 2, 2]
        rotDeg = try c.decodeIfPresent(Double.self, forKey: .rotDeg) ?? 0
        tiltDeg = try c.decodeIfPresent(Double.self, forKey: .tiltDeg) ?? 0
        marginDeg = try c.decodeIfPresent(Double.self, forKey: .marginDeg) ?? 3
        applies = try c.decodeIfPresent(String.self, forKey: .applies) ?? "auto"
        enabled = try c.decodeIfPresent(Bool.self, forKey: .enabled) ?? true
    }

    public var centerV: SIMD3<Double> {
        get { SIMD3(center[0], center[1], center.count > 2 ? center[2] : 0) }
        set { center = [newValue.x, newValue.y, newValue.z] }
    }
    public var isSafety: Bool { kind == "laser_out" }

    /// The zone's own axes: u along its width, v along its height (rect) / depth (box), n its normal (rect) / up (box).
    public var axes: (u: SIMD3<Double>, v: SIMD3<Double>, n: SIMD3<Double>) {
        let r = rotDeg * .pi / 180
        let u = SIMD3(cos(r), sin(r), 0)
        if shape == "box" { return (u, SIMD3(-sin(r), cos(r), 0), SIMD3(0, 0, 1)) }
        let t = tiltDeg * .pi / 180
        let facing = SIMD3(-sin(r), cos(r), 0)                    // upright: faces the audience
        let n = facing * cos(t) + SIMD3(0, 0, 1) * sin(t)          // tilted back to lie flat (normal up)
        let v = SIMD3(0, 0, 1) * cos(t) - facing * sin(t)
        return (u, v, n)
    }

    /// The rectangle's four corners (rect), or the box's eight corners.
    public var corners: [SIMD3<Double>] {
        let (u, v, n) = axes, c = centerV
        if shape == "box" {
            let w = size[0] / 2, d = (size.count > 1 ? size[1] : 1) / 2, h = (size.count > 2 ? size[2] : 1) / 2
            return [(-1, -1, -1), (1, -1, -1), (1, 1, -1), (-1, 1, -1), (-1, -1, 1), (1, -1, 1), (1, 1, 1), (-1, 1, 1)]
                .map { c + u * (Double($0.0) * w) + v * (Double($0.1) * d) + n * (Double($0.2) * h) }
        }
        let w = size[0] / 2, h = (size.count > 1 ? size[1] : 1) / 2
        return [c - u * w - v * h, c + u * w - v * h, c + u * w + v * h, c - u * w + v * h]
    }

    /// Where a ray enters the zone (distance), or nil.
    public func hit(_ o: SIMD3<Double>, _ d: SIMD3<Double>) -> Double? {
        let (u, v, n) = axes, c = centerV
        if shape == "box" {  // slab test in the box's frame
            let p = o - c
            let lo = [simd_dot(p, u), simd_dot(p, v), simd_dot(p, n)], dd = [simd_dot(d, u), simd_dot(d, v), simd_dot(d, n)]
            let half = [size[0] / 2, (size.count > 1 ? size[1] : 1) / 2, (size.count > 2 ? size[2] : 1) / 2]
            var t0 = -Double.infinity, t1 = Double.infinity
            for k in 0..<3 {
                if abs(dd[k]) < 1e-9 { if abs(lo[k]) > half[k] { return nil }; continue }
                var a = (-half[k] - lo[k]) / dd[k], b = (half[k] - lo[k]) / dd[k]
                if a > b { swap(&a, &b) }
                t0 = max(t0, a); t1 = min(t1, b)
                if t0 > t1 { return nil }
            }
            return t1 < 0 ? nil : max(t0, 0)
        }
        let den = simd_dot(d, n)
        guard abs(den) > 1e-9 else { return nil }
        let t = simd_dot(c - o, n) / den
        guard t > 0 else { return nil }
        let q = o + d * t - c
        return abs(simd_dot(q, u)) <= size[0] / 2 && abs(simd_dot(q, v)) <= (size.count > 1 ? size[1] : 1) / 2 ? t : nil
    }
}
