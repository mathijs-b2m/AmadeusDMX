// Colours and room geometry shared by every view of the show (same values as web/index.html).
import Foundation
import simd

public enum Palettes {
    public static let all: [String: [SIMD3<Float>]] = [
        "warm": [[1, 0.45, 0], [1, 0.15, 0], [0.9, 0, 0.05], [1, 0.7, 0.2]],
        "cool": [[0, 0.3, 1], [0, 0.8, 1], [0.45, 0, 1], [0.1, 0.1, 0.9]],
        "neon": [[1, 0, 0.8], [0.4, 1, 0], [0, 1, 0.9], [0.8, 0, 1]],
        "fire": [[1, 0, 0], [1, 0.35, 0], [1, 0.9, 0.7], [0.8, 0.05, 0]],
        "ice": [[0.85, 0.95, 1], [0.3, 0.8, 1], [0.1, 0.35, 1], [1, 1, 1]],
        "sunset": [[1, 0.1, 0.45], [1, 0.4, 0], [0.5, 0, 0.9], [1, 0.6, 0.1]],
        "ocean": [[0, 0.7, 0.65], [0, 0.25, 0.9], [0, 1, 0.85], [0.3, 0.9, 1]],
        "ultraviolet": [[0.45, 0, 1], [0.9, 0, 0.7], [0.1, 0, 0.85], [0.7, 0.2, 1]],
        "emerald": [[0, 0.85, 0.3], [0, 0.7, 0.6], [0.85, 1, 0.9], [0.2, 1, 0.2]],
        "aurora": [[0.1, 1, 0.5], [0, 0.75, 1], [0.55, 0, 1], [0.9, 0, 0.6]],
        "crimson": [[0.85, 0, 0.1], [1, 0, 0.5], [1, 0.8, 0.85], [0.55, 0, 0.2]],
        "citrus": [[1, 0.85, 0], [0.5, 1, 0], [1, 0.45, 0], [1, 1, 0.4]],
        "candy": [[1, 0.3, 0.7], [0.3, 0.7, 1], [0.75, 0.45, 1], [1, 0.6, 0.85]],
        "miami": [[1, 0, 0.6], [0, 0.85, 1], [0.6, 0, 1], [1, 0.3, 0.8]],
        "royal": [[0.05, 0.15, 0.9], [1, 0.7, 0.1], [0.3, 0, 0.8], [1, 0.85, 0.4]],
        "rose": [[1, 0.25, 0.45], [0.9, 0, 0.15], [1, 0.75, 0.7], [1, 0.45, 0.6]],
        "tungsten": [[1, 0.5, 0.05], [1, 0.7, 0.3], [1, 0.95, 0.8], [0.85, 0.35, 0]],
        "contrast": [[1, 0, 0.05], [0.05, 0.15, 1], [1, 1, 1], [0.6, 0, 0.9]],
        "gold": [[1, 0.65, 0.1], [0.55, 0, 0.9], [1, 0.85, 0.45], [0.9, 0.3, 0.6]],
        "disco": [[1, 0, 0.55], [0.55, 0, 1], [1, 0.7, 0.05], [0, 0.85, 0.8]],
        "rave": [[1, 0, 0.5], [0, 0.55, 1], [1, 0.85, 0], [0.3, 1, 0]],
        "fiesta": [[1, 0, 0.45], [0, 0.8, 0.75], [1, 0.8, 0], [0.2, 0.9, 0], [1, 0.35, 0], [0.55, 0, 1]],
        "tropical": [[0, 0.75, 0.8], [1, 0.3, 0.25], [1, 0.6, 0], [0.45, 1, 0.1], [1, 0, 0.5]],
        "lagos": [[1, 0.42, 0], [0.1, 0.75, 0.3], [1, 0.78, 0.15], [0.9, 0, 0.55]],
        "jozi": [[0.45, 0, 0.9], [1, 0.55, 0.1], [1, 0.4, 0.6], [0.1, 0.25, 1]],
        "toxic": [[0.35, 1, 0], [0.55, 0, 1], [0, 0.9, 1], [1, 0, 0.6]],
        "stage": [[1, 0.85, 0.65], [1, 0.55, 0.1], [0.1, 0.2, 0.9], [1, 1, 1]],
        "prydz": [[1, 0, 0], [0.75, 0, 0.02], [1, 1, 1], [1, 0.05, 0.05]],
        "prydz_blue": [[0, 0.06, 0.55], [1, 0, 0], [1, 1, 1], [0, 0.1, 0.8]],
        "prydz_green": [[0, 0.55, 0.12], [1, 0, 0], [1, 1, 1], [0, 0.7, 0.2]],
    ]

    public static func colors(_ name: String?) -> [SIMD3<Float>] {
        all[name ?? ""] ?? [[1, 0.3, 0.8], [0.2, 0.7, 1]]
    }
}

public enum Sections {
    public static let order = ["intro", "groove", "buildup", "drop", "breakdown", "outro", "verse", "chorus", "bridge"]
    public static let colors: [String: SIMD3<Float>] = [
        "intro": [0.357, 0.420, 0.549], "groove": [0.247, 0.561, 0.420], "buildup": [0.788, 0.510, 0.169],
        "drop": [0.847, 0.271, 0.310], "breakdown": [0.424, 0.333, 0.722], "outro": [0.290, 0.322, 0.376],
        "verse": [0.310, 0.498, 0.659], "chorus": [0.816, 0.439, 0.227], "bridge": [0.541, 0.373, 0.627],
    ]
    public static func color(_ s: String) -> SIMD3<Float> { colors[s] ?? [0.4, 0.4, 0.45] }
}

/// Where the camera may be while it stays inside the room.
public struct CameraBox: Sendable, Equatable {
    public var lo: SIMD3<Float>
    public var hi: SIMD3<Float>

    public init(lo: SIMD3<Float>, hi: SIMD3<Float>) { self.lo = lo; self.hi = hi }

    public func clamp(_ p: SIMD3<Float>) -> SIMD3<Float> { simd_clamp(p, lo, hi) }

    /// What the camera looks at keeps this far from the walls: the eye always fits between it and the wall behind.
    public var targets: CameraBox {
        let m = simd_min(SIMD3(repeating: 0.5), (hi - lo) / 2)
        return CameraBox(lo: lo + m, hi: hi - m)
    }

    /// How far from `p` (inside) along the unit vector `d` the box ends.
    public func exit(from p: SIMD3<Float>, along d: SIMD3<Float>) -> Float {
        var t = Float.greatestFiniteMagnitude
        for i in 0..<3 where abs(d[i]) > 1e-5 { t = min(t, ((d[i] > 0 ? hi[i] : lo[i]) - p[i]) / d[i]) }
        return max(0, t)
    }
}

/// The room the show happens in: floor, ceiling, walls. Beams stop where they would hit one.
public struct Room: Sendable {
    /// Where a beam ends: the room's floor, ceiling or a wall, a face of something standing in it (its outward
    /// normal), or nowhere.
    public enum Surface: Sendable, Equatable { case floor, ceiling, back, front, left, right, air, solid(SIMD3<Float>) }

    public var width: Float
    public var ceiling: Float
    public var depth: Float
    public var back: Float
    public var side: Float = 2
    /// An open-air stage: no ceiling, beams going up end in the air.
    public var outdoor = false
    /// The stage's height above the hall floor: beams landing behind its front edge (y ≤ 0) stop on it.
    public var deck: Float = 0

    /// Whether the rig says where the back wall stands (stage.room_back_m): then nothing moves it.
    public var backFixed = false

    /// What stands in the room and stops a beam (the DJ booth, its riser): boxes, lowest and highest corner. A head
    /// hanging behind the booth lights the booth, not the floor in front of it.
    public var solids: [(lo: SIMD3<Float>, hi: SIMD3<Float>)] = []

    /// The back wall stands where the rig says, else 1.5 m behind the rearmost fixture or truss (a round truss: its
    /// back edge).
    public init(stage: Stage, fixtures: [FixtureInfo], trusses: [Truss] = []) {
        width = Float(stage.widthM)
        ceiling = Float(stage.ceilingM)
        outdoor = stage.outdoor
        deck = Float(stage.deckM)
        depth = Float(stage.roomDepthM)
        side = Float(stage.roomWidth - stage.widthM) / 2
        let trussBack = trusses.map { t -> Double in
            t.vertical ? t.yM : t.pieces().map { min($0.0.y, $0.1.y) }.min() ?? t.yM
        }
        let rear = (fixtures.map { Double($0.pos.y) } + trussBack).min() ?? -1
        back = min(-2.5, Float(rear) - 1.5)
        if let b = stage.roomBackM { back = -Float(b); backFixed = true }
    }

    /// Where the camera may be to stay inside: a hand's width off the walls and the ceiling. Outdoors there is no room.
    public var cameraBox: CameraBox? {
        guard !outdoor else { return nil }
        let m: Float = 0.25
        return CameraBox(lo: [-side + m, back + m, 0.15], hi: [width + side - m, depth - m, ceiling - m])
    }

    /// Where a beam from `p` along `d` ends: distance and surface (at most `maxLen`).
    public func hit(_ p: SIMD3<Float>, _ d: SIMD3<Float>, maxLen: Float = 30) -> (t: Float, surface: Surface) {
        var best: (Float, Surface) = (maxLen, .air)
        func consider(_ t: Float, _ s: Surface) { if t > 0, t < best.0 { best = (t, s) } }
        if d.z < -1e-3 {  // the hall floor, or the stage where it lands behind its front edge (geometry.py beam_end)
            let onDeck = (deck - p.z) / d.z
            consider(deck > 0 && p.z > deck && p.y + d.y * onDeck <= 0 ? onDeck : -p.z / d.z, .floor)
        }
        if d.z > 1e-3, !outdoor { consider((ceiling - p.z) / d.z, .ceiling) }
        if d.y > 1e-3 { consider((depth - p.y) / d.y, .front) }
        if d.y < -1e-3 { consider((back - p.y) / d.y, .back) }
        if d.x > 1e-3 { consider((width + side - p.x) / d.x, .right) }
        if d.x < -1e-3 { consider((-side - p.x) / d.x, .left) }
        for b in solids { if let (t, n) = Self.enter(b.lo, b.hi, p, d) { consider(t, .solid(n)) } }
        return best
    }

    /// Where a ray from `p` along `d` enters the box `lo`…`hi`, and the outward normal of the face it enters by (nil
    /// when it misses, or starts inside).
    static func enter(_ lo: SIMD3<Float>, _ hi: SIMD3<Float>, _ p: SIMD3<Float>, _ d: SIMD3<Float>)
        -> (Float, SIMD3<Float>)? {
        var tIn = -Float.greatestFiniteMagnitude, tOut = Float.greatestFiniteMagnitude, n = SIMD3<Float>.zero
        for i in 0..<3 {
            if abs(d[i]) < 1e-6 {
                if p[i] < lo[i] || p[i] > hi[i] { return nil }
                continue
            }
            var a = (lo[i] - p[i]) / d[i], b = (hi[i] - p[i]) / d[i], face: Float = -1
            if a > b { swap(&a, &b); face = 1 }
            if a > tIn { tIn = a; n = .zero; n[i] = face }
            tOut = min(tOut, b)
        }
        return tIn > 0 && tIn <= tOut ? (tIn, n) : nil
    }

    public static func normal(_ s: Surface) -> SIMD3<Float> {
        switch s {
        case .floor: [0, 0, 1]
        case .ceiling: [0, 0, -1]
        case .front: [0, -1, 0]
        case .back: [0, 1, 0]
        case .left: [1, 0, 0]
        case .right: [-1, 0, 0]
        case .air: [0, 1, 0]
        case .solid(let n): n
        }
    }
}
