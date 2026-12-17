// The lights of one frame: beams, spots on surfaces, lens flares and laser lines, from the feed's frame. A head with a
// gobo in its beam draws it as a gobo beam: the pattern in the haze and projected where it lands, turning, shaking
// and sliding on its wheel as the frame says; its zoom sets how wide the beam opens. A bee eye shines a narrow beam
// out of every lens it lights, fanning a little apart and opening with the zoom, turning with its front.
import AmadeusKit
import Metal
import MetalKit
import MetalPerformanceShaders
import QuartzCore
import simd

extension StageRenderer {
    func buildLights(_ inp: StageInput, _ frame: Frame?, _ s: Scenery, eye: SIMD3<Float>, t: Float,
                             beams: inout [BeamInstance], sprites: inout [SpriteInstance], decals: inout [DecalInstance],
                             lines: inout [LineInstance], goboBeams: inout [GoboBeamInstance],
                             goboDecals: inout [GoboDecalInstance], ambient: inout SIMD3<Float>) {
        let room = s.room
        let nHeads = max(1, inp.fixtures.filter { $0.kind == .head }.count)
        let density = min(1, 4 / Float(nHeads).squareRoot())
        var lightSum = SIMD3<Float>(repeating: 0)
        // a spot lands where there's a surface to see: not on the back wall while it is cut away
        let backCut = s.backCut(eye: eye)
        let inRoom = self.inRoom
        func lands(_ surf: Room.Surface) -> Bool {
            if case .solid = surf { return true }
            return surf != .air && !(backCut && surf == .back) && !(inRoom && s.shellCut(surf, eye: eye))
        }

        func beam(_ p: SIMD3<Float>, _ d: SIMD3<Float>, spreadDeg: Float, color: SIMD3<Float>, intensity: Float,
                  maxLen: Float = 30, spot: Bool = true) {
            let (len, surf) = room.hit(p, d, maxLen: maxLen)
            let R = max(0.05, len * tan(spreadDeg * .pi / 360))
            beams.append(BeamInstance(apexLen: SIMD4(p, len), dirRadius: SIMD4(d, R), color: SIMD4(color, intensity),
                                      extra: [0.05, 0, 0, 0]))
            if spot && lands(surf) {
                let n = Room.normal(surf)
                let squash = surf == .floor ? max(1, min(3, 1 / max(0.25, abs(d.z)))) : 1
                decals.append(DecalInstance(centerRadius: SIMD4(p + d * len, max(0.12, R * 1.3)), normal: SIMD4(n, Float(squash)),
                                            color: SIMD4(color, intensity * 0.9)))
            }
        }

        // a head's beam (BeamLight): the lens's beam angle, a faint field round it; the shaft as bright as its light
        // over its width, the spot as bright as its light over its size
        func headBeam(_ p: SIMD3<Float>, _ d: SIMD3<Float>, beamDeg: Float, field: Float, color: SIMD3<Float>, light: Float) {
            let (len, surf) = room.hit(p, d, maxLen: 30)
            let lands = lands(surf)
            let n = Room.normal(surf)
            let squash = max(1, min(3, 1 / max(0.25, abs(simd_dot(d, n)))))
            for (deg, k) in [(BeamLight.fieldDeg(beamDeg, field), BeamLight.fieldGlow), (beamDeg, Float(1))] {
                let R = max(0.03, len * tan(deg * .pi / 360))
                beams.append(BeamInstance(apexLen: SIMD4(p, len), dirRadius: SIMD4(d, R), color: SIMD4(color, light * k * BeamLight.haze),
                                          extra: [0.04, BeamLight.refRadius, 0, 0]))
                if lands {
                    decals.append(DecalInstance(centerRadius: SIMD4(p + d * len, max(0.06, R * 1.15)), normal: SIMD4(n, squash),
                                                color: SIMD4(color, light * k * 0.8 * BeamLight.gain(radius: R))))
                }
            }
        }

        // the light over the width, as headBeam: in the haze where it is halfway, on the surface where it lands
        func goboBeam(_ p: SIMD3<Float>, _ d: SIMD3<Float>, spreadDeg: Float, color: SIMD3<Float>, intensity: Float,
                      wheel: SIMD4<Float>, axis: SIMD4<Float>, layer: SIMD4<Float>) {
            let (len, surf) = room.hit(p, d, maxLen: 30)
            let r0 = wheel.w, R = max(r0 + 0.01, len * tan(spreadDeg * .pi / 360))
            let haze = BeamLight.gain(radius: (r0 + R) / 2), spot = BeamLight.gain(radius: R)
            goboBeams.append(GoboBeamInstance(apexLen: SIMD4(p, len), dirRadius: SIMD4(d, R), color: SIMD4(color, intensity * haze),
                                              wheel: wheel, axis: axis, layer: layer))
            if lands(surf) {
                let n = Room.normal(surf)
                let squash = max(1, min(3, 1 / max(0.25, abs(simd_dot(d, n)))))
                goboDecals.append(GoboDecalInstance(centerRadius: SIMD4(p + d * len, max(0.12, R * 1.15)), normal: SIMD4(n, squash),
                                                    color: SIMD4(color, intensity * 0.75 * spot), apexLen: SIMD4(p, len),
                                                    dirK: SIMD4(d, (R - r0) / max(len, 1e-3)), wheel: wheel, axis: axis,
                                                    layer: layer))
            }
        }

        // one lens's beam of a bee eye: the core only (its neighbours are its glow), its spot where it lands
        func lensBeam(_ p: SIMD3<Float>, _ d: SIMD3<Float>, beamDeg: Float, color: SIMD3<Float>, light: Float) {
            let (len, surf) = room.hit(p, d, maxLen: 30)
            let R = max(0.02, len * tan(beamDeg * .pi / 360))
            beams.append(BeamInstance(apexLen: SIMD4(p, len), dirRadius: SIMD4(d, R), color: SIMD4(color, light * BeamLight.haze),
                                      extra: [0.02, BeamLight.refRadius, 0, 0]))
            if lands(surf) {
                let n = Room.normal(surf)
                let squash = max(1, min(3, 1 / max(0.25, abs(simd_dot(d, n)))))
                decals.append(DecalInstance(centerRadius: SIMD4(p + d * len, max(0.05, R * 1.15)), normal: SIMD4(n, squash),
                                            color: SIMD4(color, light * 0.8 * BeamLight.gain(radius: R))))
            }
        }

        // the lens glows in the model; a flare only when the head points at the viewer (audience scanning), smaller for
        // the cells of a bar or a bee eye's lenses (many small lenses, not one big one)
        func flare(_ p: SIMD3<Float>, _ d: SIMD3<Float>, _ col: SIMD3<Float>, _ dim: Float, cells: Int) {
            let glare = pow(max(0, simd_dot(d, simd_normalize(eye - p))), 8)
            guard glare > 0.05 else { return }
            let cellK = 1 / Float(max(1, cells)).squareRoot()
            let size = min(0.08 + 0.3 * glare, max(0.1, simd_length(eye - p) * 0.035)) * cellK
            sprites.append(SpriteInstance(centerSize: SIMD4(p, size), color: SIMD4(col, min(2.0, dim * glare * 2) * cellK),
                                          extra: [glare > 0.6 ? 1 : 0.3, 0, 0, 0]))
        }

        // a laser's beams: thin lines in the haze, a dot where each lands, its aperture glowing in their colours
        func laserBeams(_ p: SIMD3<Float>, _ beamsLZ: [LaserBeam], dim: Float) {
            let thin = 1 / max(1, (Float(beamsLZ.count) / 6).squareRoot())
            var hot = SIMD3<Float>(repeating: 0)
            for b in beamsLZ {
                let a = b.bright * dim
                if a <= 0.02 { continue }
                let d = simd_normalize(b.dir)
                let (len, surf) = room.hit(p, d, maxLen: 40)
                let end = p + d * len
                lines.append(LineInstance(p0Width: SIMD4(p, 0.05 * thin), p1: SIMD4(end, 0), color: SIMD4(b.color, a * 0.22 * thin)))
                lines.append(LineInstance(p0Width: SIMD4(p, 0.008), p1: SIMD4(end, 0), color: SIMD4(b.color, a * 2.6)))
                if lands(surf) {
                    decals.append(DecalInstance(centerRadius: SIMD4(end, 0.06), normal: SIMD4(Room.normal(surf), 1),
                                                color: SIMD4(b.color, a * 3)))
                }
                hot += b.color * a / Float(beamsLZ.count)
            }
            let hm = max(hot.max(), 0.01)
            sprites.append(SpriteInstance(centerSize: SIMD4(p, 0.22), color: SIMD4(hot / hm, min(1, dim) * 2.5), extra: [1, 0, 0, 0]))
        }

        // gobos turn and shake with the renderer's own clock (smooth between the show's frames)
        let gdt = min(0.2, max(0, t - goboT))
        goboT = t

        for (i, fx) in inp.fixtures.enumerated() {
            let p = SIMD3<Float>(Float(fx.pos.x), Float(fx.pos.y), Float(fx.pos.z))
            if let bee = frame.flatMap({ i < $0.bee.count ? $0.bee[i] : nil }) {   // a bee eye's front turns, lit or not
                beeRoll[fx.id] = ((beeRoll[fx.id] ?? 0) + bee.turns * 2 * .pi * gdt).truncatingRemainder(dividingBy: 2 * .pi)
            }
            var dim: Float = 0, col = SIMD3<Float>(repeating: 1)
            if let frame, i < frame.fx.count {
                let v = frame.fx[i]
                if v.count >= 5 { dim = min(1, v[0]); col = SIMD3(v[1] + v[4], v[2] + v[4], v[3] + v[4]) }
            } else if highlight.contains(fx.id) {
                dim = 1
            }
            if highlight.contains(fx.id) { dim = max(dim, 0.9); col = [1, 1, 1] }
            let cm = max(col.max(), 1)
            col /= cm
            // an effect light's party laser, while the show lights it: its dots, whatever its LEDs do (dark or not)
            if fx.kind != .laser, let party = frame.flatMap({ i < $0.lz.count ? $0.lz[i] : nil }), !party.isEmpty {
                laserBeams(p, party, dim: 1)
            }
            if dim <= 0.01 || fx.kind == .smoke { continue }   // a dark fixture: its model shows it (dark glass in the lens)
            lightSum += col * dim

            switch fx.kind {
            case .head:
                let rest = fx.up.map { SIMD3<Float>(Float($0.x), Float($0.y), Float($0.z)) } ?? SIMD3(0, 0, -1)
                var d = frame.flatMap { i < $0.dirs.count ? $0.dirs[i] : nil } ?? simd_normalize(rest + SIMD3(0, 0.6, 0))
                d = simd_normalize(d)
                let name = frame.flatMap { i < $0.beam.count ? $0.beam[i] : nil } ?? "open"
                let gobo = highlight.contains(fx.id) ? nil : frame.flatMap { i < $0.gobo.count ? $0.gobo[i] : nil }
                // the lens with the zoom the show sends: between its tightest and widest beam (the same light spread
                // wider: dimmer, BeamLight)
                let zoom = frame.flatMap { i < $0.zoom.count ? $0.zoom[i] : nil }
                let lens = Float(fx.beamDeg) + Float(fx.beamWide - fx.beamDeg) * (zoom ?? 0)
                // the gobo's picture across the beam: along the head's tilt axis (pan turns it with the head)
                let tilt = simd_cross(rest, d)
                if simd_length(tilt) > 0.15 { goboAxis[fx.id] = simd_normalize(tilt) }
                let across = goboAxis[fx.id] ?? (abs(d.z) > 0.9 ? [1, 0, 0] : simd_normalize(simd_cross(d, [0, 0, 1])))
                var turn = goboTurn[fx.id] ?? 0
                if let g = gobo { turn = (turn + g.turn * 2 * .pi * gdt).truncatingRemainder(dividingBy: 2 * .pi) }
                goboTurn[fx.id] = turn
                let prism = name.hasPrefix("prism") || gobo?.prism == true
                var rays = [d]
                if prism {
                    let side: SIMD3<Float> = abs(d.z) > 0.9 ? [1, 0, 0] : [0, 0, 1]
                    let a1 = simd_normalize(simd_cross(d, side)), a2 = simd_cross(d, a1)
                    let spin = gobo.map { _ in turn } ?? (name != "prism" ? t * 2.5 : 0)
                    rays = (0..<3).map { k in
                        let a = spin + Float(k) * 2.094
                        return simd_normalize(d + 0.07 * (cos(a) * a1 + sin(a) * a2))
                    }
                }
                if let n = fx.lenses, n > 0 {
                    // a bee eye: a narrow beam from each lens it lights, fanning apart a little more as the zoom opens
                    let bee = frame.flatMap { i < $0.bee.count ? $0.bee[i] : nil }
                    let face = FixtureModels.beeFace(scale: FixtureModels.headScale(fx), lenses: n)
                    let (spots, rings) = FixtureModels.honeycomb(n)
                    let ax = FixtureModels.beeBasis(up: rest, d: d, roll: beeRoll[fx.id] ?? 0)
                    let fan = tan((7 + lens * 0.3) * .pi / 180) / Float(max(rings, 1))
                    var each = dim * density * Float(fx.flux) * 1.1 / Float(n).squareRoot()
                    if highlight.contains(fx.id) { each = max(each, 1.5 / Float(n).squareRoot()) }
                    for (k, q) in spots.enumerated() {
                        let share = highlight.contains(fx.id) ? 1 : bee.map { k < $0.lit.count ? $0.lit[k] : 1 } ?? 1
                        if share <= 0.01 { continue }
                        let off = ax.x * q.x + ax.y * q.y
                        lensBeam(p + d * face.front + off * face.pitch, simd_normalize(d + off * fan), beamDeg: max(lens, 0.5),
                                 color: col, light: each * share)
                    }
                    flare(p, d, col, dim, cells: n)
                    continue
                }
                let frost = name == "frost"   // a frost spreads it wide and soft
                var a = (rays.count > 1 ? dim * 0.6 : dim) * density * Float(fx.flux)
                if highlight.contains(fx.id) { a = max(a, 1.5) }
                if let g = gobo, goboSlices > 0 {
                    // a shaking gobo wobbles on its wheel: a little to and fro, a little turned
                    let wobble = g.shake > 0 ? sin(t * g.shake * 2 * .pi) : 0
                    func slot(_ k: Int) -> Float { k >= 0 && k < goboSlices ? Float(k) : -1 }
                    let wheel = SIMD4<Float>(slot(g.picture), slot(g.next), min(1, max(0, g.slide + wobble * 0.06)), 0.05)
                    let rot = (prism ? 0 : turn) + wobble * 0.25
                    // over it: a second wheel's gobo (its wheel scrolling), an animation wheel turning; on our clock
                    let scroll = (layerScroll[fx.id] ?? 0) + g.layerScroll * gdt
                    let spin = ((animationTurn[fx.id] ?? 0) + g.animationTurn * 2 * .pi * gdt).truncatingRemainder(dividingBy: 2 * .pi)
                    layerScroll[fx.id] = scroll.truncatingRemainder(dividingBy: 64)
                    animationTurn[fx.id] = spin
                    let second: Float = g.layerPicture >= 0 ? slot(g.layerPicture) : g.layerPicture == -2 ? -2 : -1
                    let layer = SIMD4<Float>(second, scroll, g.animation ? 1 : 0, spin)
                    // a gobo is projected with the lens as it is (the haze cone's extra width would blur the pattern); its
                    // shafts a little brighter than a plain beam's haze, as the metal between them takes most of the light
                    for r in rays {
                        goboBeam(p, r, spreadDeg: max(lens, 1), color: col, intensity: a * 1.1, wheel: wheel, axis: SIMD4(across, rot),
                                 layer: layer)
                    }
                } else {
                    for r in rays {
                        headBeam(p, r, beamDeg: frost ? max(Float(fx.beamWide), 25) : max(lens, 0.5), field: frost ? 1.4 : Float(fx.field),
                                 color: col, light: a)
                    }
                }
                flare(p, d, col, dim, cells: fx.cells ?? 1)
            case .laser:
                guard let beamsLZ = frame.flatMap({ i < $0.lz.count ? $0.lz[i] : nil }), !beamsLZ.isEmpty else {
                    if highlight.contains(fx.id) {
                        sprites.append(SpriteInstance(centerSize: SIMD4(p, 0.2), color: SIMD4(0, 1, 0.3, 2), extra: [1, 0, 0, 0]))
                    }
                    continue
                }
                laserBeams(p, beamsLZ, dim: dim)
            case .blinder:
                let bd = fx.dir.map { SIMD3<Float>(Float($0.x), Float($0.y), Float($0.z)) } ?? SIMD3(0, 1, 0.12)
                beam(p, simd_normalize(bd), spreadDeg: 70, color: col, intensity: dim * 0.5, maxLen: 5, spot: false)
                sprites.append(SpriteInstance(centerSize: SIMD4(p + simd_normalize(bd) * 0.02, 0.18 * (1 + dim)),
                                              color: SIMD4(simd_mix(col, [1, 0.95, 0.85], SIMD3(repeating: 0.5)), dim * 0.9),
                                              extra: [0.3, 0, 0, 0]))
            case .strobe:
                // a white flash from the face that lights the room for a moment: kept gentle on screen (a real strobe
                // would blind; ten of them flashing on the beat must not hurt the eyes of whoever watches)
                let sd = fx.dir.map { SIMD3<Float>(Float($0.x), Float($0.y), Float($0.z)) } ?? SIMD3(0, 1, 0.14)
                beam(p, simd_normalize(sd), spreadDeg: 100, color: [1, 1, 1], intensity: dim * 0.4, maxLen: 8)
                sprites.append(SpriteInstance(centerSize: SIMD4(p, 0.3 * (1 + 0.6 * dim)), color: SIMD4(0.9, 0.95, 1, dim * 1.2),
                                              extra: [1, 0, 0, 0]))
                lightSum += SIMD3(repeating: dim * 2)   // the room lights up
            case .par where fx.body == "tube":
                // an LED tube glows all round, no beam: a soft halo along each cell, the size of the cell
                let pitch = Float(fx.length ?? 1) / Float(max(1, fx.cells ?? 1))
                sprites.append(SpriteInstance(centerSize: SIMD4(p, max(0.07, pitch * 1.5)), color: SIMD4(col, dim * 0.45),
                                              extra: .zero))
            case .par, .smoke, .other:
                // a bar's cells share its light: many small beams, not many full-strength ones
                let cellK: Float = (fx.cells ?? 1) > 1 ? 1.6 / Float(fx.cells!) : 1
                let pd = fx.dir.map { SIMD3<Float>(Float($0.x), Float($0.y), Float($0.z)) } ?? SIMD3(0, 0.18, 1)
                // a wash with a zoom opens as the show sends it
                let zoom = frame.flatMap { i < $0.zoom.count ? $0.zoom[i] : nil }
                let lens = zoom.map { Float(fx.beamDeg) + Float(fx.beamWide - fx.beamDeg) * $0 } ?? min(Float(fx.beamDeg), 40)
                beam(p, simd_normalize(pd), spreadDeg: lens, color: col, intensity: dim * 0.8 * cellK, maxLen: 3.5)
                if (fx.cells ?? 1) <= 1 {   // a bar's cells glow in its model; a single par gets a soft halo
                    sprites.append(SpriteInstance(centerSize: SIMD4(p, 0.16), color: SIMD4(col, dim * 0.35), extra: .zero))
                }
            }
        }
        ambient = lightSum / Float(max(1, inp.fixtures.count)) * 0.8

        // smoke: a plume blows out of the nozzle on each burst and lingers; the room's haze builds up and clears. Smoke
        // gives no light of its own: the plume shows only where the room's lights catch it, in their colour
        let dt = min(0.2, max(0, t - fogT))
        fogT = t
        var fogSum: Float = 0
        let lit = min(1, ambient.max() * 2 + workLight * 0.6)
        let tint = simd_mix(SIMD3<Float>(repeating: 1), ambient / max(ambient.max(), 1e-3), SIMD3(repeating: 0.5))
        for fx in inp.fixtures where fx.kind == .smoke {
            let out = highlight.contains(fx.id) ? 0.6 : frame?.fog[fx.id] ?? 0
            var pf = fogPuffs[fx.id] ?? [0, 9]   // (amount, seconds since it fired)
            pf = out > 0 ? [max(pf.x, out), 0] : [pf.x * exp(-dt / 2.5), pf.y + dt]
            fogPuffs[fx.id] = pf
            fogSum += out
            guard pf.x > 0.02, lit > 0.01 else { continue }
            let p = SIMD3<Float>(Float(fx.pos.x), Float(fx.pos.y), Float(fx.pos.z))
            var d = fx.dir.map { SIMD3<Float>(Float($0.x), Float($0.y), Float($0.z)) } ?? SIMD3(0, 0.98, 0.17)
            d = simd_normalize(d + SIMD3(0, 0, 0.15 * min(1, pf.y / 3)))   // warm fog rises as it drifts
            let reach = 0.6 + 2.6 * min(1, pf.y / 2 + pf.x * 0.6)
            beam(p, d, spreadDeg: 38 + 20 * min(1, pf.y / 3), color: tint * [0.82, 0.85, 0.9], intensity: 0.5 * pf.x * lit,
                 maxLen: reach, spot: false)
        }
        roomFog = min(1, roomFog * exp(-dt / 90) + fogSum * dt * 0.08)
    }
}
