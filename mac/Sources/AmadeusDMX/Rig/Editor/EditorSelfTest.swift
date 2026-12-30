// `-editorSelfTest NAME`: runs the rig editor's picking, dragging, snapping, grouping, dropping, auto-mount, undo
// and save on the set NAME placed on the rig NAME (use copies: it saves!) and writes a report to
// $TMPDIR/editor-selftest.txt, then quits. For development.
import AppKit
import AmadeusKit
import Foundation
import simd

@MainActor
enum EditorSelfTest {
    static func runIfRequested(_ model: AppModel) {
        guard let name = UserDefaults.standard.string(forKey: "editorSelfTest"), let ws = model.workspace,
              let e = RigEditorModel(workspace: ws, rig: name, set: name) else { return }
        Task { await run(model, ws, e, name) }
    }

    private static func run(_ model: AppModel, _ ws: Workspace, _ e: RigEditorModel, _ name: String) async {
        var out: [String] = []
        let undo = UndoManager()
        undo.groupsByEvent = false
        undo.beginUndoGrouping()          // one open group for everything after the undo test
        e.undoManager = undo
        func log(_ s: String) { out.append(s) }
        func check(_ name: String, _ ok: Bool, _ detail: String = "") { log("\(ok ? "PASS" : "FAIL")  \(name)\(detail.isEmpty ? "" : "  (\(detail))")") }
        let down = SIMD3<Float>(0, 0, -1)
        func above(_ x: Double, _ y: Double) -> SIMD3<Float> { SIMD3(Float(x), Float(y), 30) }
        func fx(_ id: String) -> PlacedFixture { e.doc.fixtures.first { $0.id == id }! }
        func tr(_ id: String) -> Truss { e.doc.trusses.first { $0.id == id }! }
        let W = e.doc.width
        if let wall = e.doc.trusses.first(where: \.isScaffold) {  // a set on a scaffold: only what is its own
            scaffold(e, wall, check)
            finish(out)
            return
        }

        // 1. pick a truss between its fixtures
        let front = tr("front")
        undo.endUndoGrouping()
        undo.beginUndoGrouping()
        check("pick truss", e.pick(origin: above(front.xM, front.yM), dir: down, extend: false) && e.selection == .truss("front"))
        // 2. drag it 0.8 m back: its fixtures follow
        e.drag(origin: above(front.xM, front.yM - 0.8), dir: down, free: false)
        e.endDrag()
        undo.endUndoGrouping()
        check("truss moved (snapped to 25 cm)", abs(tr("front").yM - ((front.yM - 0.8) / 0.25).rounded() * 0.25) < 0.01, "y \(tr("front").yM)")
        check("fixtures follow", abs(fx("sharpy1").yM - tr("front").yM) < 0.01, "sharpy1 y \(fx("sharpy1").yM)")
        // 3. undo
        undo.undo()
        undo.beginUndoGrouping()
        check("undo", abs(tr("front").yM - front.yM) < 0.01 && abs(fx("sharpy1").yM - front.yM) < 0.01)
        // 4. pick a fixture under the truss (fixtures win)
        let s1 = fx("sharpy1").position(width: W)
        check("pick fixture under truss", e.pick(origin: above(s1.x, s1.y), dir: down, extend: false) && e.selection == .fixture("sharpy1"))
        // 5. slide along the truss, snapping to 25 cm
        e.drag(origin: above(s1.x + 1.37, s1.y + 0.1), dir: down, free: false)
        check("slide along truss", fx("sharpy1").truss == "front" && abs((fx("sharpy1").trussPos ?? 0) - (-4.5 + 1.25)) < 0.01,
              "pos \(fx("sharpy1").trussPos ?? .nan)")
        // 5b. drag across the truss: onto its front face, then its back face, then back under it
        let fr = tr("front")
        e.drag(origin: above(s1.x + 1.37, fr.yM + 0.5), dir: down, free: false)
        check("front face (90°)", fx("sharpy1").side == "front" && fx("sharpy1").mountRoll == 90 && abs(fx("sharpy1").yM - (fr.yM + 0.4)) < 0.01
              && abs(fx("sharpy1").zM - fr.zM) < 0.01 && simd_length(fx("sharpy1").up - SIMD3(0, 1, 0)) < 0.01,
              "side \(fx("sharpy1").side ?? "-") y \(fx("sharpy1").yM)")
        e.drag(origin: above(s1.x + 1.37, fr.yM - 0.5), dir: down, free: false)
        check("back face (270°)", fx("sharpy1").side == "back" && fx("sharpy1").mountRoll == 270 && abs(fx("sharpy1").yM - (fr.yM - 0.4)) < 0.01
              && simd_length(fx("sharpy1").up - SIMD3(0, -1, 0)) < 0.01)
        e.drag(origin: above(s1.x + 1.37, fr.yM + 0.05), dir: down, free: false)
        check("centre: under again (0°)", fx("sharpy1").side == "under" && fx("sharpy1").mountRoll == nil
              && abs(fx("sharpy1").zM - (fr.zM - 0.42)) < 0.01)
        // 6. drag far from any truss: drops to the floor
        e.drag(origin: above(s1.x + 4.5, s1.y + 4), dir: down, free: false)
        check("detach to floor", fx("sharpy1").truss == nil && fx("sharpy1").mount == "floor" && fx("sharpy1").zM < 0.5)
        e.endDrag()
        // 7. drag onto the back truss: hangs there
        let back = tr("back")
        let p = fx("sharpy1").position(width: W)
        _ = e.pick(origin: above(p.x, p.y), dir: down, extend: false)
        e.drag(origin: above(back.xM + 0.6, back.yM + 0.2), dir: down, free: false)
        e.endDrag()
        let f = fx("sharpy1")
        check("attach to back truss", f.truss == "back" && f.mount == "hang" && abs(f.zM - (back.zM - 0.42)) < 0.01,
              "truss \(f.truss ?? "-") z \(f.zM)")
        // 7b. seen from front of house: a fixture on the floor dragged up to where the front truss shows on screen
        //     (the pointer is above the horizon, far from where the truss stands on the floor) hangs on it there
        let onBack = fx("sharpy1").position(width: W)   // back down onto the floor first
        _ = e.pick(origin: above(onBack.x, onBack.y), dir: down, extend: false)
        e.drag(origin: above(s1.x + 4.5, s1.y + 4), dir: down, free: false)
        e.endDrag()
        let foh = SIMD3<Float>(Float(W / 2), 14, 1.7)
        func look(_ p: SIMD3<Double>) -> SIMD3<Float> { simd_normalize(SIMD3<Float>(p) - foh) }
        let onFloor = fx("sharpy1").position(width: W)
        let ft0 = tr("front"), aim = ft0.point(1.0)
        check("picked from FOH", e.pick(origin: foh, dir: look(onFloor), extend: false) && e.selection == .fixture("sharpy1"))
        e.drag(origin: foh, dir: look(aim + [0, 0, 0.15]), free: false)
        check("lit truss while dragging over it", e.stageInput().selected.contains("truss:front"))
        e.endDrag()
        check("FOH drag onto a truss overhead", fx("sharpy1").truss == "front" && abs((fx("sharpy1").trussPos ?? 0) - 1.0) < 0.13,
              "truss \(fx("sharpy1").truss ?? "-") pos \(fx("sharpy1").trussPos ?? .nan)")
        check("no truss lit after the drop", !e.stageInput().selected.contains("truss:front"))
        //     dragged down off it to the floor in front of the stage: it lands where the pointer meets the floor
        _ = e.pick(origin: foh, dir: look(fx("sharpy1").position(width: W)), extend: false)
        let floorSpot = SIMD3(aim.x + 3, aim.y + 5, 0.0)
        e.drag(origin: foh, dir: look(floorSpot), free: false)
        e.endDrag()
        let landed = fx("sharpy1").position(width: W)
        check("FOH drag off it: on the floor under the pointer", fx("sharpy1").truss == nil && fx("sharpy1").mount == "floor"
              && simd_length(SIMD2(landed.x - floorSpot.x, landed.y - floorSpot.y)) < 0.2,
              "truss \(fx("sharpy1").truss ?? "-") at \(String(format: "%.2f, %.2f", landed.x, landed.y))")
        // 7c. rectangle selection: what is inside (the test stands in for the screen), ⇧ adds to it
        e.selection = nil
        let onFront = Set(e.doc.fixtures.filter { $0.truss == "front" }.map(\.id))
        let frontAt = onFront.map { SIMD3<Float>(fx($0).position(width: W)) }
        e.band(inside: { p in frontAt.contains { simd_distance($0, p) < 0.01 } }, extend: false)
        e.bandEnded()
        check("rectangle selects what is in it", !onFront.isEmpty && e.selectedFixtures == onFront, e.selectedFixtures.sorted().joined(separator: ","))
        e.band(inside: { abs($0.x - Float(fx("sharpy1").position(width: W).x)) < 0.05 && $0.z < 1 }, extend: true)
        check("⇧-rectangle adds", e.selectedFixtures == onFront.union(["sharpy1"]))
        e.band(inside: { _ in false }, extend: true)
        check("⇧-rectangle shrunk back keeps what was selected", e.selectedFixtures == onFront)
        e.bandEnded()
        e.band(inside: { _ in false }, extend: false)
        e.bandEnded()
        check("an empty rectangle selects nothing", e.selection == nil && e.selectedFixtures.isEmpty)
        // back onto the back truss, where the rest of the test expects it
        let bk = tr("back")
        _ = e.pick(origin: above(fx("sharpy1").position(width: W).x, fx("sharpy1").yM), dir: down, extend: false)
        e.drag(origin: above(bk.xM + 0.6, bk.yM + 0.2), dir: down, free: false)
        e.endDrag()
        // 8. a new truss with two Katanas on it
        e.addTruss(length: 3)
        guard case .truss(let newID) = e.selection else { check("add truss", false); return finish(out) }
        check("add truss", e.doc.trusses.contains { $0.id == newID })
        e.addFixtures(key: "dts/katana", mode: "Extended", count: 2)
        let ks = e.doc.fixtures.filter { $0.truss == newID }
        check("add fixtures on truss", ks.count == 2 && ks.allSatisfy { $0.mount == "hang" },
              ks.map { "\($0.id)@\($0.patchText)" }.joined(separator: " "))
        check("added without addresses (given on the Sets page)", ks.allSatisfy { $0.address == nil })
        // 9. rotate the new truss 90°: the Katanas turn with it (they now run front to back)
        let before = ks.map { $0.position(width: W) }
        e.selection = .truss(newID)
        e.rotateSelection(by: 90)
        let after = e.doc.fixtures.filter { $0.truss == newID }.map { $0.position(width: W) }
        check("bars turn with the truss", e.doc.fixtures.filter { $0.truss == newID }.allSatisfy { abs($0.rotDeg - 90) < 0.01 })
        check("fixtures follow rotation", abs(after[0].x - after[1].x) < 0.01 && abs(after[0].y - after[1].y) > 0.5,
              "before dx \(String(format: "%.2f", before[1].x - before[0].x)) after dy \(String(format: "%.2f", after[1].y - after[0].y))")
        // 9b. zones: one of each preset; pick one where nothing else is; drag it; trusses still win
        let zonesBefore = e.doc.zones.count
        for p in RigEditorModel.ZonePreset.allCases { e.addZone(p) }
        check("add zones", e.doc.zones.count == zonesBefore + RigEditorModel.ZonePreset.allCases.count,
              e.doc.zones.map { "\($0.kind)/\($0.shape)" }.joined(separator: " "))
        let floorZone = e.doc.zones.first { $0.name == "VIP corner" }!
        e.selection = nil
        let zc = floorZone.centerV
        check("pick zone", e.pick(origin: above(zc.x, zc.y), dir: down, extend: false) && e.selection == .zone(floorZone.id))
        e.drag(origin: above(zc.x - 1.3, zc.y + 0.6), dir: down, free: false)
        e.endDrag()
        let moved = e.doc.zones.first { $0.id == floorZone.id }!.centerV
        check("drag zone (snapped)", abs(moved.x - ((zc.x - 1.3) / 0.25).rounded() * 0.25) < 0.01 && abs(moved.z - zc.z) < 1e-6,
              String(format: "x %.2f y %.2f", moved.x, moved.y))
        let fb = tr("back")
        // a spot on the back truss with no fixture within reach
        let free = stride(from: -fb.lengthM / 2 + 0.3, to: fb.lengthM / 2 - 0.3, by: 0.1).first { u in
            let p = fb.point(u)
            return e.doc.fixtures.allSatisfy { simd_length(SIMD2($0.position(width: W).x, $0.position(width: W).y) - SIMD2(p.x, p.y)) > 1.0 }
        } ?? 0
        check("trusses win over zones", e.pick(origin: above(fb.point(free).x, fb.yM), dir: down, extend: false) && e.selection == .truss("back"),
              String(format: "at u %.1f", free))
        e.selection = .zone(floorZone.id)
        e.rotateSelection(by: 15)
        e.nudge(0.1, 0)
        let z2 = e.doc.zones.first { $0.id == floorZone.id }!
        check("rotate + nudge zone", abs(z2.rotDeg - 15) < 1e-6 && abs(z2.centerV.x - moved.x - 0.1) < 1e-6)
        let plane = e.doc.zones.first { $0.name == "No lasers below" }!
        let pc = plane.centerV
        check("plane hit maths", plane.hit(SIMD3(pc.x, pc.y, 6), SIMD3(0, 0, -1)).map { abs($0 - (6 - pc.z)) < 1e-6 } == true
              && plane.hit(SIMD3(pc.x, pc.y, 6), SIMD3(0, 0, 1)) == nil)
        // 10. unmount: back to waiting in front of the stage
        e.selection = .fixture("sharpy2")
        e.deleteSelection()
        check("unmount", fx("sharpy2").waiting && fx("sharpy2").truss == nil && abs(fx("sharpy2").yM + 0.3) < 0.01,
              "y \(fx("sharpy2").yM)")
        // 11. drop two fixtures from the inspector onto the back truss: a row, 60 cm apart
        let bt = tr("back")
        let two = ["sharpy2", "sharpy3"]
        check("drop a group on a truss", e.drop(RigEditorModel.payload(two), origin: above(bt.xM, bt.yM), dir: down))
        let a = fx("sharpy2"), b = fx("sharpy3")
        check("a row on that truss", a.truss == "back" && b.truss == "back" && !a.waiting
              && abs(abs((a.trussPos ?? 0) - (b.trussPos ?? 0)) - RigEditorModel.spacing) < 0.01,
              String(format: "%.2f / %.2f", a.trussPos ?? .nan, b.trussPos ?? .nan))
        // 12. ⇧-click two fixtures, drag one onto the front truss: the other comes along
        e.selection = nil
        let pa = fx("sharpy2").position(width: W), pb = fx("sharpy3").position(width: W)
        _ = e.pick(origin: above(pa.x, pa.y), dir: down, extend: false)
        e.endDrag()
        _ = e.pick(origin: above(pb.x, pb.y), dir: down, extend: true)
        check("⇧-click selects more", e.selectedFixtures == Set(two), e.selectedFixtures.sorted().joined(separator: ","))
        let ft = tr("front")
        e.drag(origin: above(ft.xM + 2.0, ft.yM), dir: down, free: false)
        e.endDrag()
        check("group drag onto a truss", fx("sharpy2").truss == "front" && fx("sharpy3").truss == "front",
              "\(fx("sharpy2").truss ?? "-") \(fx("sharpy3").truss ?? "-")")
        // 13. auto-mount what waits (through the engine)
        e.unmount(["sharpy2", "sharpy3", "sharpy4"])
        await e.autoMount(model)
        check("auto-mount", e.doc.waitingCount == 0 && fx("sharpy4").truss != nil,
              "waiting \(e.doc.waitingCount), sharpy4 on \(fx("sharpy4").truss ?? "-")")
        // 13a. ↑ / ↓ round a fixture about its truss: under → front → top → back
        e.select(fixtures: ["sharpy1"])
        e.setSide("sharpy1", "under")
        _ = e.rollAround(1)
        let side1 = fx("sharpy1").side
        _ = e.rollAround(1)
        let side2 = fx("sharpy1").side
        _ = e.rollAround(-1); _ = e.rollAround(-1); _ = e.rollAround(-1)
        check("↑/↓ round the truss", side1 == "front" && side2 == "top" && fx("sharpy1").side == "back" && fx("sharpy1").mountRoll == 270,
              "\(side1 ?? "-") \(side2 ?? "-") \(fx("sharpy1").side ?? "-")")
        // 13b. building: draw a truss on the floor, stretch it by an end handle, set a tower and raise it by its top
        let trussesBefore = e.doc.trusses.count
        e.tool = .truss
        _ = e.pick(origin: above(1.1, -6.1), dir: down, extend: false)
        e.drag(origin: above(4.1, -6.1), dir: down, free: false)
        e.endDrag()
        let drawn = e.doc.trusses.last!
        check("draw a truss (½ m grid, 15° steps)", e.doc.trusses.count == trussesBefore + 1 && abs(drawn.lengthM - 3) < 0.01
              && abs(drawn.rotDeg) < 0.01 && abs(drawn.xM - 2.5) < 0.01 && abs(drawn.yM + 6) < 0.01 && abs(drawn.zM - e.buildHeight) < 0.01,
              "\(drawn.lengthM) m at \(drawn.rotDeg)° (\(drawn.xM), \(drawn.yM), \(drawn.zM))")
        e.tool = .select
        e.selection = .truss(drawn.id)
        let grabbed = e.pick(origin: SIMD3(4.0, -6.0, 30), dir: down, extend: false)
        e.drag(origin: above(5.1, -6.0), dir: down, free: false)
        e.endDrag()
        let stretched = tr(drawn.id)
        check("stretch it by an end", grabbed && abs(stretched.lengthM - 4) < 0.01 && abs(stretched.xM - 3) < 0.01,
              "\(stretched.lengthM) m, x \(stretched.xM)")
        e.tool = .tower
        _ = e.pick(origin: above(7.2, -2.9), dir: down, extend: false)
        e.endDrag()
        let tower = e.doc.trusses.last!
        check("place a tower", tower.vertical && abs(tower.xM - 7) < 0.01 && abs(tower.yM + 3) < 0.01 && abs(tower.lengthM - e.towerHeight) < 0.01,
              "(\(tower.xM), \(tower.yM)) \(tower.lengthM) m")
        e.tool = .select
        e.selection = .truss(tower.id)
        let eye = SIMD3<Float>(7, 10, 6)
        let toTop = simd_normalize(SIMD3<Float>(7, -3, Float(tower.lengthM) + 0.2) - eye)
        let raised = e.pick(origin: eye, dir: toTop, extend: false)
        e.drag(origin: eye, dir: simd_normalize(SIMD3<Float>(7, -3, 5.5) - eye), free: false)
        e.endDrag()
        check("raise the tower by its top", raised && abs(tr(tower.id).lengthM - 5.5) < 0.01 && abs(tr(tower.id).zM - 2.75) < 0.01,
              "\(tr(tower.id).lengthM) m")
        // 13c. a fixture dragged onto the tower from the audience: at the height the pointer is at
        let tw = tr(tower.id), twEye = SIMD3<Float>(Float(tw.xM), 12, 1.7)
        let s4 = fx("sharpy4").position(width: W)
        _ = e.pick(origin: twEye, dir: simd_normalize(SIMD3<Float>(s4) - twEye), extend: false)
        e.drag(origin: twEye, dir: simd_normalize(SIMD3<Float>(Float(tw.xM), Float(tw.yM) + 0.3, 3.0) - twEye), free: false)
        e.endDrag()
        check("onto a tower at the pointer's height", fx("sharpy4").truss == tower.id && abs(fx("sharpy4").zM - 3.0) < 0.2
              && fx("sharpy4").side == "front", "truss \(fx("sharpy4").truss ?? "-") z \(fx("sharpy4").zM) side \(fx("sharpy4").side ?? "-")")
        // 14. save (through the engine: the rig and the set files) and read back; a waiting fixture stays unmounted
        e.unmount(["sharpy4"])
        // a group name typed in the field, no Return, and straight to Save; one typed for the heads before it too
        e.fillGroup(["sharpy1"])
        e.groupDraft.text = "typed one"
        e.fillGroup(["sharpy2"])
        check("a typed group goes to its own head", e.doc.group("sharpy1") == "typed one" && e.doc.group("sharpy2") != "typed one")
        e.groupDraft.text = "typed two"
        check("a typed group can be saved", e.isDirty)
        do {
            try await e.save(model)
            let typed = ws.document(rig: name, set: name)
            check("save keeps a typed group", typed?.group("sharpy1") == "typed one" && typed?.group("sharpy2") == "typed two" && !e.isDirty,
                  "\(typed?.group("sharpy1") ?? "-"), \(typed?.group("sharpy2") ?? "-")")
            let back = ws.document(rig: name, set: name)!
            check("save + reload", back.trusses.count == e.doc.trusses.count && back.fixtures.count == e.doc.fixtures.count
                  && back.zones == e.doc.zones && back.fixtures.first { $0.id == "sharpy1" }?.truss == "back")
            check("waiting stays unmounted", back.fixtures.first { $0.id == "sharpy4" }?.waiting == true
                  && ws.mounted(rig: name, set: name).placed == back.fixtures.count - 1)
        } catch {
            check("save", false, error.localizedDescription)
        }
        // the Group field names the automatic group a head plays in, as the engine calls it
        await e.loadGroups(model)
        let autos = e.lightGroups.filter { $0.auto && $0.heads }
        check("automatic groups have names", !autos.isEmpty && autos.allSatisfy { g in
            LightGroup.automatic(Set(g.ids), in: e.lightGroups)?.components(separatedBy: ", ").contains(g.name) == true },
              autos.map(\.name).joined(separator: ", "))
        // 15. an editor that's gone (another rig picked, the page left) takes its undo steps with it: undo doesn't crash
        let undo2 = UndoManager()
        undo2.groupsByEvent = false
        if let gone = RigEditorModel(workspace: ws, rig: name, set: name) {
            gone.undoManager = undo2
            undo2.beginUndoGrouping()
            gone.unmount(["sharpy1"])
            undo2.endUndoGrouping()
        }
        check("undo after the editor is gone", !undo2.canUndo)
        if undo2.canUndo { undo2.undo() }
        // 16. a flight case (not saved): three heads dropped on it, two stand on its lid, the third in front of it
        e.addCase(length: 1, depth: 0.6, height: 0.7)
        if case .truss(let cid) = e.selection {
            let c = tr(cid)
            check("flight case on the floor", c.isCase && abs(c.zM - 0.7 - e.doc.stage.ground(x: c.xM / W, yM: c.yM)) < 0.01, "lid \(c.zM)")
            // from low in front, so the ray meets the case before any truss above it
            let eye = SIMD3<Float>(Float(c.xM), Float(c.yM + 6), Float(c.zM + 1.2))
            let dir = simd_normalize(SIMD3<Float>(Float(c.xM), Float(c.yM), Float(c.zM)) - eye)
            let dropped = e.drop(RigEditorModel.payload(["sharpy1", "sharpy2", "sharpy3"]), origin: eye, dir: dir)
            let on = e.doc.fixtures.filter { $0.truss == cid }
            check("two heads on its lid", dropped && on.count == 2
                  && Set(on.compactMap { $0.trussPos.map { ($0 * 100).rounded() / 100 } }) == [-0.25, 0.25]
                  && on.allSatisfy { abs($0.zM - (c.zM + Truss.caseTop)) < 0.01 && $0.mount == "stand" && $0.side == "top" },
                  on.map { "\($0.id) \($0.trussPos ?? .nan) z \($0.zM)" }.joined(separator: ", "))
            check("a third lands in front of it", fx("sharpy3").truss == nil && fx("sharpy3").yM > c.yM, "y \(fx("sharpy3").yM)")
            e.attach("sharpy3", to: cid)
            check("a full case takes no third", fx("sharpy3").truss == nil && e.message != nil)
            e.updateTruss(cid, "Move") { $0.xM += 1; $0.rotDeg = 90 }
            check("heads follow the case", e.doc.fixtures.filter { $0.truss == cid }.allSatisfy {
                abs($0.position(width: W).x - tr(cid).xM) < 0.01 && abs($0.rotDeg - 90) < 0.01 })
        } else {
            check("add flight case", false)
        }
        finish(out)
    }

    /// Fixtures up and down a scaffold's ledgers, looking at it from the audience. Needs a fixture "h1" not on it yet.
    private static func scaffold(_ e: RigEditorModel, _ wall: Truss, _ check: (String, Bool, String) -> Void) {
        let eye = SIMD3<Float>(Float(wall.xM), 25, 3)
        func toward(_ u: Double, _ z: Double) -> SIMD3<Float> {
            simd_normalize(SIMD3(Float(wall.xM + u), Float(wall.yM + wall.scaffoldDepth / 2), Float(z)) - eye)
        }
        func h1() -> PlacedFixture { e.doc.fixtures.first { $0.id == "h1" }! }
        func w() -> Truss { e.doc.trusses.first { $0.id == wall.id }! }
        check("dropped on a ledger", e.drop(RigEditorModel.payloadPrefix + "h1", origin: eye, dir: toward(-6, 6)) && h1().truss == wall.id
              && h1().trussLift == 6, "truss \(h1().truss ?? "-") lift \(h1().trussLift ?? 0)")
        check("hangs under that ledger", abs(h1().zM - (6 - RigEditorModel.tubeDrop)) < 0.01 && h1().mount == "hang", "z \(h1().zM)")
        let at = h1().position(width: e.doc.width)
        check("picked on the wall", e.pick(origin: eye, dir: simd_normalize(SIMD3<Float>(at) - eye), extend: false) && e.selection == .fixture("h1"), "")
        e.drag(origin: eye, dir: toward(-3, 3.1), free: false)
        check("dragged down the wall and along it", h1().trussLift == 3 && abs((h1().trussPos ?? 0) + 3) < 0.13,
              "lift \(h1().trussLift ?? 0) pos \(h1().trussPos ?? .nan)")
        e.drag(origin: eye, dir: toward(-3, 99), free: false)
        check("above the wall: off it, or the top", h1().truss == nil || h1().trussLift == w().scaffoldLifts, "truss \(h1().truss ?? "-")")
        e.drag(origin: eye, dir: toward(-3, 4), free: false)
        e.endDrag()
        check("back on a lower ledger", h1().truss == wall.id && h1().trussLift == 4, "lift \(h1().trussLift ?? 0)")
        e.updateTruss(wall.id) { $0.yM -= 1 }
        check("follows the scaffold", abs(h1().yM - (w().yM + w().scaffoldDepth / 2)) < 0.01, "y \(h1().yM)")
        e.updateTruss(wall.id) { $0.zM = 2 * wall.zM }
        check("a taller scaffold: the same ledger, higher", h1().trussLift == 4 && abs(h1().zM - (w().liftHeight(4) - RigEditorModel.tubeDrop)) < 0.01,
              "lifts \(w().scaffoldLifts) z \(h1().zM)")
        e.updateTruss(wall.id) { $0.zM = 3 }
        check("a lower scaffold: the highest there is", h1().trussLift == w().scaffoldLifts, "lift \(h1().trussLift ?? 0)")
    }

    private static func finish(_ out: [String]) {
        let url = FileManager.default.temporaryDirectory.appending(path: "editor-selftest.txt")
        try? out.joined(separator: "\n").write(to: url, atomically: true, encoding: .utf8)
        NSApp.terminate(nil)
    }
}
