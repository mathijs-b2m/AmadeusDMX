// Show Cam: the camera runs by itself, as a camera crew would film the show for a video. It moves through a set of
// shots (dolly in, pull back wide, truck across, crane up, drone orbit, a push through the crowd, close on the DJ, low
// from the side, up under the crowd's rig, a sweep from the side) and changes on a bar: as a director would, now gliding into
// the next shot, now a hard cut, now a soft dissolve (the renderer blends the last picture of the old shot away).
import AmadeusKit
import Foundation
import simd

struct ShowCam {
    struct Shot {
        var name: String; var from: CameraPose; var to: CameraPose; var seconds: Double
        /// The whole rig in the picture.
        var wide: Bool { name.hasPrefix("wide") || name == "drone orbit" || name == "pull back wide" }
    }

    private var order: [Int] = []
    private var index = -1
    private var start: Double = 0
    private var startPose: CameraPose?
    private var lastBar: Int?
    private var seed: UInt64 = 0x5E0_CA11

    /// How the camera went into the shot it is on.
    enum Change { case glide, cut, dissolve }
    private(set) var change: Change = .glide
    /// When (the clock `pose` was given).
    private(set) var changeAt: Double = -1
    /// How long a dissolve takes.
    static let dissolve: Double = 1.1

    /// How long a glide into the next shot takes.
    static let glide: Double = 3.0

    /// Start again from the shot after this one (the camera was moved by hand, or Show Cam came back on).
    mutating func reset() { index = -1; startPose = nil }

    /// The camera now: `bp` the show's beat position (shots change on a bar), `current` where the camera is.
    mutating func pose(now: Double, bp: Double?, current: CameraPose, shots: [Shot]) -> CameraPose {
        guard !shots.isEmpty else { return current }
        let bar = bp.map { Int(floor($0 / 4)) }
        let elapsed = now - start
        let due = index < 0 || (elapsed >= shots[index % shots.count].seconds && (bar == nil || bar != lastBar))
        if due {
            if order.isEmpty {  // a wide shot of the whole rig every other shot
                let wide = shots.indices.filter { shots[$0].wide }, close = shots.indices.filter { !shots[$0].wide }
                let w = shuffled(wide.count, avoiding: -1).map { wide[$0] }, c = shuffled(close.count, avoiding: -1).map { close[$0] }
                for k in 0..<max(w.count, c.count) {
                    order.append(w[k % max(w.count, 1)])
                    if k < c.count { order.append(c[k]) }
                }
                if order.first == index, order.count > 1 { order.swapAt(0, 1) }
            }
            let first = index < 0
            index = order.removeFirst()
            start = now
            // the first shot glides from where the camera was; then about half glide, the rest cut or dissolve
            if first {
                change = .glide
            } else {
                seed = seed &* 6364136223846793005 &+ 1442695040888963407
                let r = Double((seed >> 33) % 1000) / 1000
                change = r < 0.45 ? .glide : r < 0.8 ? .cut : .dissolve
            }
            changeAt = now
            startPose = change == .glide ? current : nil
        }
        lastBar = bar
        let shot = shots[index % shots.count], t = now - start
        let along = CameraPose.lerp(shot.from, shot.to, Float(Self.ease(min(1, t / shot.seconds))))
        guard let s = startPose else { return Self.aboveFloor(along, deck: deck) }
        return Self.aboveFloor(CameraPose.lerp(s, along, Float(Self.ease(min(1, t / Self.glide)))), deck: deck)
    }

    /// The stage's height above the hall floor (the camera stays above it over the stage).
    var deck: Float = 0

    /// Gliding between two shots swings the eye round its target: it can dip into the floor. Never lower than a
    /// standing person's eyes, on the stage too.
    static func aboveFloor(_ p: CameraPose, deck: Float) -> CameraPose {
        var eye = p.eye
        let floor: Float = (eye.y < 0 ? deck : 0) + 1.6
        guard eye.z < floor else { return p }
        eye.z = floor
        return .from(eye: eye, target: p.target)
    }

    static func ease(_ u: Double) -> Double { u * u * (3 - 2 * u) }

    /// Every shot once, in a new order, not starting with the one just shown.
    private mutating func shuffled(_ n: Int, avoiding last: Int) -> [Int] {
        var a = Array(0..<n)
        for i in stride(from: n - 1, to: 0, by: -1) {
            seed = seed &* 6364136223846793005 &+ 1442695040888963407
            a.swapAt(i, Int((seed >> 33) % UInt64(i + 1)))
        }
        if a.first == last, a.count > 1 { a.swapAt(0, 1) }
        return a
    }

    /// The shots for this room and rig.
    static func shots(_ s: Scenery) -> [Shot] {
        let r = s.room, W = r.width, cx = W / 2, back = r.back
        let ceiling = r.outdoor ? max(14, s.top + 8) : r.ceiling, deck = r.deck
        let front = min(r.depth - 1, max(14, W * 1.6))   // how far out the wide shots stand
        let dj = s.djHead
        let stage = SIMD3<Float>(cx, back / 3, deck + max(2.5, s.top * 0.45))
        // (in the room, a little in from its walls)
        func inRoom(_ p: SIMD3<Float>) -> SIMD3<Float> {
            [min(W + r.side - 0.6, max(-r.side + 0.6, p.x)), min(r.depth - 0.6, max(back + 0.6, p.y)),
             min(ceiling - 0.4, max(1.6, p.z))]
        }
        func shot(_ name: String, _ e0: SIMD3<Float>, _ t0: SIMD3<Float>, _ e1: SIMD3<Float>, _ t1: SIMD3<Float>,
                  _ seconds: Double = 12) -> Shot {
            Shot(name: name, from: .from(eye: inRoom(e0), target: t0), to: .from(eye: inRoom(e1), target: t1), seconds: seconds)
        }
        let far = min(r.depth - 0.8, front + 10), high = min(ceiling - 0.6, max(deck + 6, ceiling * 0.8))
        let whole = SIMD3<Float>(cx, min(4, r.depth / 4), deck + max(2, s.top * 0.4))   // the stage and the rig over the crowd
        var out = [
            // wide: the whole rig, from the back of the room (twice as often as each close one)
            shot("wide from the back", [cx - 3, far, high], whole, [cx + 3, far - 2, high - 1], whole, 16),
            shot("wide high truck", [-r.side + 1, far - 3, high], whole + [-2, 0, 0], [W + r.side - 1, far - 3, high], whole + [2, 0, 0], 16),
            shot("wide crane down", [cx + 2, far, high], whole, [cx, far - 4, 2.5], whole + [0, -2, 1], 15),
            shot("wide corner", [W + r.side - 1, far, high], whole, [-r.side + 1.5, far - 1, high - 1.5], whole, 16),
            shot("dolly in", [cx, front, deck + 3], stage, [cx, 6, deck + 2.2], stage + [0, 0, 0.5], 13),
            shot("pull back wide", [cx, 3.5, deck + 2.2], stage, [cx, front + 4, min(ceiling - 1, deck + 7)], stage + [0, 1, 0.5], 14),
            shot("truck across", [-r.side + 1, 9, 2.2], stage + [-W * 0.15, 0, 0], [W + r.side - 1, 9, 2.2], stage + [W * 0.15, 0, 0], 13),
            shot("crane up", [cx + 3, 9, 1.7], stage + [0, 0, -0.5], [cx + 1.5, 13, ceiling - 0.8], [cx, back / 3, deck + 1.2], 12),
            shot("drone orbit", [cx - W * 0.7, front, ceiling - 0.8], [cx, back / 3, deck + 1], [cx + W * 0.7, front, ceiling - 0.8],
                 [cx, back / 3, deck + 1], 14),
            shot("push through the crowd", [cx - 2, front + 2, 1.7], stage + [0, 0, 1], [cx - 1, 7, 1.7], stage + [0, 0, 1.5], 12),
            shot("close on the DJ", dj + [3.2, 5.5, 0.6], dj + [0, 0, -0.1], dj + [-2.6, 4, 0.9], dj + [0, 0, 0.1], 11),
            // over the DJ's shoulder: behind them, out over the decks at the crowd and the rig above it
            shot("over the DJ's shoulder", dj + [0.6, -1.1, 0.35], [cx + 1, 12, 2.4], dj + [-0.6, -1.0, 0.45], [cx - 1, 12, 2.8], 12),
            shot("low from the side", [-r.side + 0.8, 7, 1.8], stage + [-1, 0, 0], [2.5, 8, 1.5], stage + [1, 0, 0], 12),
            shot("under the crowd's rig", [cx, 12, 1.6], [cx, 6, ceiling - 1.5], [cx + 2.5, 5, 1.6], [cx, 0, ceiling - 2.5], 12),
            shot("sweep from the side", [W + r.side - 1, 2, 4], stage, [W + r.side - 1.5, 12, 3], stage + [-1, 0, 0], 13),
        ]
        if !r.outdoor && ceiling < 5 { out.removeAll { $0.name == "under the crowd's rig" } }   // (no rig to look up at)
        return out
    }
}
