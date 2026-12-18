// The track card's picture moves with the show: a wash in the colours the rig plays now (stage left on the left,
// stage right on the right), swelling and fading as the lights do. Static artwork, a live card.
import Foundation

public final class CardGlow {
    public struct Colour: Equatable, Sendable { public var r, g, b: Double }

    public private(set) var left = Colour(r: 0, g: 0, b: 0)
    public private(set) var right = Colour(r: 0, g: 0, b: 0)
    /// How strongly the lights shine now, against the strongest of the last moments (0..1).
    public private(set) var level = 0.0
    private var peak = 0.05

    static let release = 0.35   // seconds the glow takes to fade back, like a light's gentle release
    static let colourTime = 0.25   // seconds a colour takes to blend into the next
    static let peakFade = 8.0   // seconds the strongest light so far is remembered (a small rig still glows)

    public init() {}

    /// One display frame: `fx` per element [dimmer, r, g, b, …] (nil: no show), `dt` seconds since the last.
    public func step(_ fx: [[Float]]?, dt: Double) {
        let dt = max(0, min(dt, 0.5))
        guard let fx, !fx.isEmpty else {
            level -= level * min(1, dt / Self.release)
            return
        }
        let half = fx.count / 2
        let (l, lw) = Self.mean(fx[..<max(half, 1)])
        let (r, rw) = Self.mean(fx[half...])
        let now = Double((lw + rw) / Float(fx.count))
        peak = max(now, peak - peak * min(1, dt / Self.peakFade), 0.05)
        let target = min(1, now / peak)
        level = target > level ? target : level - (level - target) * min(1, dt / Self.release)
        let k = min(1, dt / Self.colourTime)
        if lw > 0.01 { left = Self.blend(left, l, k) }
        if rw > 0.01 { right = Self.blend(right, r, k) }
    }

    /// The colour of the lit elements, weighted by how bright each shines, and their summed brightness.
    static func mean(_ fx: ArraySlice<[Float]>) -> (Colour, Float) {
        var r: Float = 0, g: Float = 0, b: Float = 0, w: Float = 0
        for e in fx where e.count >= 4 {
            let lit = e[0] * max(e[1], e[2], e[3])
            guard lit > 0.02 else { continue }
            r += e[1] * lit; g += e[2] * lit; b += e[3] * lit; w += lit
        }
        guard w > 0 else { return (Colour(r: 0, g: 0, b: 0), 0) }
        let m = max(r, g, b) / w   // full colour, its brightness in `level`
        return (Colour(r: Double(r / w / m), g: Double(g / w / m), b: Double(b / w / m)), w)
    }

    static func blend(_ a: Colour, _ b: Colour, _ k: Double) -> Colour {
        Colour(r: a.r + (b.r - a.r) * k, g: a.g + (b.g - a.g) * k, b: a.b + (b.b - a.b) * k)
    }
}
