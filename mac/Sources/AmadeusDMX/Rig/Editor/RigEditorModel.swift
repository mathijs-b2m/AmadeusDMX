// The rig editor's state: a set placed on a rig. The rig's trusses can be placed, moved, raised, turned and
// resized; the set's fixtures snap onto trusses (and move along with them), slide along them, turn, and aim.
// Fixtures not mounted yet wait on the floor in front of the stage. Several fixtures can be selected and
// dragged together, or dropped onto a truss from the inspector; auto-mount places the rest.
// Saving goes through the engine, which writes the rig (trusses, stage, zones, placements) and the set.
import AppKit
import AmadeusKit
import Foundation
import Observation
import PDFKit
import simd

enum EditorSelection: Hashable {
    case truss(String)
    case fixture(String)
    case zone(String)

    var key: String {
        switch self {
        case .truss(let id): "truss:\(id)"
        case .fixture(let id): "fixture:\(id)"
        case .zone(let id): "zone:\(id)"
        }
    }
}

@MainActor
@Observable
final class RigEditorModel: StageEditing {
    private(set) var doc: RigDocument
    private var saved: RigDocument
    /// The primary selection (what the inspector shows); `group` holds more fixtures selected along with it.
    var selection: EditorSelection? { didSet { if case .fixture = selection {} else if selection != nil { group = [] } } }
    var group: Set<String> = []
    /// While something is dragged over the stage from the inspector: the truss it would land on.
    private(set) var dropTarget: String?
    /// What the pointer is over (a click would pick it): lit a little.
    @ObservationIgnored private var hovered: String?
    var snap = true
    var showZones = true { didSet { version += 1 } }

    // building trusses in the stage, like a construction game: draw a truss on the floor, click to set a tower,
    // drag a truss's end handles to stretch or turn it, a tower's top to make it taller
    enum Tool: String {
        case select, truss, tower

        var hint: String? {
            switch self {
            case .select: nil
            case .truss: "Drag on the floor to draw a truss (½ m steps, 15° turns; ⌥: free). Esc: done"
            case .tower: "Click on the floor to set a tower. Esc: done"
            }
        }
    }
    var tool: Tool = .select { didSet { message = tool.hint } }
    var buildHeight = 4.5     // a new truss goes up to this height (m)
    var towerHeight = 4.0     // a new tower is this tall (m)
    static let buildGrid = 0.5, buildAngle = 15.0
    @ObservationIgnored private var stretch: (id: String, fixed: SIMD2<Double>, planeZ: Double, before: RigDocument, new: Bool)?
    @ObservationIgnored private var raise: (id: String, before: RigDocument)?
    var message: String?
    var busy = false
    // The window's undo manager doesn't keep its targets alive: a step left behind for an editor that's gone
    // (another rig or set picked, the page left) would crash on undo, so they go with the editor.
    @ObservationIgnored var undoManager: UndoManager? {
        didSet {
            if oldValue !== undoManager { oldValue?.removeAllActions(withTarget: self) }
            // every step holds a copy of the whole set on its rig: the oldest go after 200 (unless the window has a limit)
            if let u = undoManager, u.levelsOfUndo == 0 { u.levelsOfUndo = 200 }
        }
    }
    @ObservationIgnored private var defs: [String: FixtureDefinition] = [:]
    @ObservationIgnored private let workspace: Workspace
    @ObservationIgnored private var drag: (sel: EditorSelection, grab: SIMD3<Double>, start: SIMD3<Double>, before: RigDocument)?
    @ObservationIgnored private var version = 0

    static let hangDrop = 0.42    // a fixture under a truss: its beam centre below the truss centre
    static let sideOut = 0.4      // a fixture on the front/back face: its centre out from the truss centre
    static let tubeDrop = 0.28    // the same on a light stand's tube (40 mm, not 30 cm)
    static let tubeOut = 0.27
    static let decoDrop = 0.36    // the same on a light stand's deco truss (a triangle about 22 cm across)
    static let decoOut = 0.36
    static let sides = ["under", "top", "front", "back"]
    static let towerSides = ["front", "back", "left", "right", "top"]
    static let towerOut = 0.32    // a fixture on a tower's face: its centre out from the tower's centre
    static let towerTop = 0.3     // a fixture on top of a tower: its centre above the top

    /// The outward direction of a tower's face (front: towards the audience; left/right: across the stage).
    static func towerNormal(_ t: Truss, _ side: String) -> SIMD2<Double> {
        let r = t.rotDeg * .pi / 180, front = SIMD2(-sin(r), cos(r))
        switch side {
        case "back": return -front
        case "right": return SIMD2(front.y, -front.x)
        case "left": return SIMD2(-front.y, front.x)
        default: return front
        }
    }
    static let grid = 0.25        // snapping step (m)
    static let spacing = 0.6      // fixtures dropped or dragged as a group: this far apart on a truss
    static let standGap = 0.05    // on a light stand's bar: housings this far apart (a box truss: 15 cm)
    static let payloadPrefix = "fixtures:"

    init?(workspace: Workspace, rig: String, set: String) {
        guard var d = workspace.document(rig: rig, set: set) else { return nil }
        // fixtures placed on a tower before towers had faces stood in front of it: onto its front face now
        for i in d.fixtures.indices {
            guard let tid = d.fixtures[i].truss, let t = d.trusses.first(where: { $0.id == tid }), t.vertical,
                  !Self.towerSides.contains(d.fixtures[i].side ?? "") else { continue }
            d.fixtures[i].side = "front"
            Self.place(&d.fixtures[i], on: t, at: d.fixtures[i].trussPos ?? t.lengthM - 0.3, width: d.width)
        }
        self.workspace = workspace
        doc = d
        saved = d
    }

    isolated deinit { undoManager?.removeAllActions(withTarget: self) }

    var isDirty: Bool { doc != saved || groupDraft.edited }

    /// The Group field of the selected heads. Here, not in the inspector: a name typed without Return is a change too,
    /// so Save lights up for it and saves it.
    var groupDraft = GroupDraft()

    /// The group these heads share ("" automatic), nil when they differ.
    func sharedGroup(_ ids: Set<String>) -> String? {
        let names = Set(ids.map { doc.group($0) ?? "" })
        return names.count == 1 ? names.first : nil
    }

    /// The group name typed, into the heads it was typed for.
    func keepTypedGroup() {
        if let typed = groupDraft.commit() { setGroup(typed.ids, typed.name) }
    }

    /// The Group field for these heads; what was typed for the ones before is kept first.
    func fillGroup(_ ids: Set<String>) {
        keepTypedGroup()
        groupDraft.load(ids, group: sharedGroup(ids))
    }
    var rigName: String { doc.rig }
    var setName: String { doc.set }

    func definition(_ key: String) -> FixtureDefinition? {
        if let d = defs[key] { return d }
        let d = workspace.definition(key)
        defs[key] = d
        return d
    }

    /// Every selected fixture: the primary one and the group.
    var selectedFixtures: Set<String> {
        var s = group
        if case .fixture(let id) = selection { s.insert(id) }
        return s
    }

    func select(fixtures ids: [String]) {
        guard let first = ids.first else { selection = nil; group = []; return }
        selection = .fixture(first)
        group = Set(ids.dropFirst())
        refresh()
    }

    // MARK: - what the stage shows

    func stageInput() -> StageInput {
        let els = RigElements.elements(doc) { [unowned self] in definition($0) }
        var selected = selection.map { [$0.key] } ?? []
        selected += group.map { "fixture:\($0)" }
        if let t = dropTarget { selected.append("truss:\(t)") }
        if let h = hovered, !selected.contains(h) { selected.append("hover:" + h) }
        return StageInput(key: "edit:\(doc.label):\(version)", fixtures: els, stage: doc.stage, screen: doc.hasScreen,
                          screenAspect: doc.screenAspect, hello: nil, trusses: doc.trusses, selected: Set(selected), keepCamera: true,
                          zones: doc.zones.filter { z in showZones || selection == .zone(z.id) },
                          drawings: floorDrawings())
    }

    // MARK: - changes (all undoable)

    private func change(_ name: String, _ body: (inout RigDocument) -> Void) {
        let before = doc
        body(&doc)
        guard doc != before else { return }
        version += 1
        if gesturing, gestureStep == name, undoManager?.undoActionName == name {
            reaimTests()  // the same slider still dragged: its first step undoes the whole drag
            return
        }
        registerUndo(name, before)
        if gesturing { gestureStep = name }
        reaimTests()
    }

    /// While a slider is pressed: its changes are one undo step (each tick is an event of its own, so groupsByEvent
    /// would make a step per tick).
    @ObservationIgnored private var gesturing = false
    @ObservationIgnored private var gestureStep: String?

    /// A slider pressed (true) or let go (false).
    func gesture(_ on: Bool) {
        gesturing = on
        gestureStep = nil
    }

    private func registerUndo(_ name: String, _ before: RigDocument) {
        undoManager?.registerUndo(withTarget: self) { m in
            let now = m.doc
            m.doc = before
            m.version += 1
            m.registerUndo(name, now)
        }
        undoManager?.setActionName(name)
    }

    private func refresh() { version += 1 }

    // MARK: - the venue

    /// How far behind the stage's front edge the room's back wall stands: where the rig puts it, else where it follows the rig.
    var roomBack: Double {
        doc.stage.roomBackM ?? Double(-Room(stage: doc.stage, fixtures: RigElements.elements(doc) { [unowned self] in definition($0) },
                                            trusses: doc.trusses).back)
    }

    func updateStage(_ name: String = "Change Stage", _ body: (inout Stage) -> Void) {
        change(name) { d in
            body(&d.stage)
            Self.keepStage(&d)
        }
    }

    /// The stage's height above the hall floor: what stands on the stage (on the floor or a stand, not on a truss)
    /// goes up or down with it; trusses stay where they hang.
    func setStageHeight(_ h: Double) {
        change("Change Stage Height") { d in
            let was = d.stage.deckM
            d.stage.deckM = (h * 100).rounded() / 100
            Self.keepStage(&d)
            for i in d.fixtures.indices where d.fixtures[i].truss == nil && d.fixtures[i].mount != "hang"
                && Stage.onStage(x: d.fixtures[i].x, yM: d.fixtures[i].yM) {
                d.fixtures[i].zM = max(0, d.fixtures[i].zM + d.stage.deckM - was)
            }
        }
    }

    /// The stage merged into what was there: it keeps the settings the editor doesn't show (eye safety…).
    private static func keepStage(_ d: inout RigDocument) {
        var merged = d.raw["stage"]?.object ?? [:]
        if let o = (try? JSONDecoder().decode(JSONValue.self, from: JSONEncoder().encode(d.stage)))?.object {
            merged.merge(o) { _, new in new }
        }
        d.raw["stage"] = .object(merged)
    }

    func setScreen(_ on: Bool) {
        change(on ? "Add LED Wall" : "Remove LED Wall") { d in
            d.raw["screen"] = on ? .object(["width_m": .number(min(10, d.width * 0.55).rounded())]) : nil
        }
    }

    /// The LED wall's pixels (its shape, and what its processor maps), nil: not given (16:9).
    func setScreenPixels(_ px: (w: Int, h: Int)?, panel: Int? = nil) {
        change("Change LED Wall") { d in
            guard case .object(var o)? = d.raw["screen"] else {
                guard let px else { return }
                d.raw["screen"] = .object(["width_m": .number(min(10, d.width * 0.55).rounded()),
                                           "pixels": .array([.number(Double(px.w)), .number(Double(px.h))])])
                return
            }
            o["pixels"] = px.map { .array([.number(Double($0.w)), .number(Double($0.h))]) }
            if let panel { o["panel_px"] = .number(Double(panel)) }
            d.raw["screen"] = .object(o)
        }
    }

    /// One LED panel's pixels (the hang sheet), nil when not given.
    var screenPanelPx: Int? { doc.raw["screen"]?.object?["panel_px"]?.number.map { Int($0) } }

    // MARK: - trusses

    func addTruss(length: Double, vertical: Bool = false) {
        let n = (1...).first { i in !doc.trusses.contains { $0.id == "truss\(i)" } }!
        let W = doc.width
        var t = Truss(id: "truss\(n)", lengthM: length, xM: W / 2, yM: -1.5 - Double(doc.trusses.count % 4) * 1.2,
                      zM: vertical ? length / 2 : min(doc.stage.ceilingM - 1, 4.5), vertical: vertical)
        if vertical { t.xM = doc.trusses.filter(\.vertical).count % 2 == 0 ? -0.6 : W + 0.6; t.yM = -1.5 }
        change(vertical ? "Add Tower" : "Add Truss") { $0.trusses.append(t) }
        selection = .truss(t.id)
    }

    /// A light stand (a bridge or a T-bar) just behind the stage edge, at the height it goes up to; T-bars in pairs
    /// left and right of the middle.
    func addStand(_ p: Truss.StandPreset) {
        let W = doc.width, tbars = doc.trusses.filter { $0.type == "tbar" }.count
        var t = Truss(id: newTrussID(p.type == "tbar" ? "stand" : "bridge"), lengthM: p.lengthM,
                      xM: p.type == "tbar" ? (tbars % 2 == 0 ? W * 0.18 : W * 0.82) : W / 2,
                      yM: -0.8 - Double(p.type == "tbar" ? tbars / 2 : doc.trusses.filter { $0.type == "bridge" }.count) * 1.2,
                      zM: min(p.maxHeightM, doc.stage.ceilingM - 0.5))
        t.type = p.type; t.maxKg = p.maxKg; t.maxHeightM = p.maxHeightM; t.minHeightM = p.minHeightM
        change(p.type == "tbar" ? "Add T-Bar Stand" : "Add Light Bridge") { $0.trusses.append(t) }
        selection = .truss(t.id)
    }

    /// A flight case on the stage floor, as a riser for one or two heads: in pairs left and right of the booth, each
    /// next pair further out.
    func addCase(length: Double, depth: Double, height: Double) {
        let W = doc.width, n = doc.trusses.filter(\.isCase).count
        let x = n % 2 == 0 ? W * (0.3 - 0.12 * Double(n / 2)) : W * (0.7 + 0.12 * Double(n / 2))
        var t = Truss.flightCase(id: newTrussID("case"), length: length, depth: depth, height: height,
                                 xM: max(length / 2, min(W - length / 2, x)), yM: -0.6)
        t.zM += doc.stage.ground(x: t.xM / W, yM: t.yM)  // on a raised stage: on its deck
        change("Add Flight Case") { $0.trusses.append(t) }
        selection = .truss(t.id)
    }

    /// A round truss (a circle, or a half circle opening towards the audience) over the middle of the stage.
    func addRing(diameter: Double, arc: Double = 360) {
        let W = doc.width
        let t = Truss.ring(id: newTrussID(arc >= 359.5 ? "ring" : "arc"), diameter: diameter, arc: arc, xM: W / 2,
                           yM: -0.6 - diameter / 2, zM: min(doc.stage.ceilingM - 1, 4.5), rotDeg: arc >= 359.5 ? 0 : 180)
        change(arc >= 359.5 ? "Add Round Truss" : "Add Half Circle") { $0.trusses.append(t) }
        selection = .truss(t.id)
    }

    /// A carré (a rectangle of truss on its own four legs) round the DJ booth: its front side just in front of the
    /// stage edge, its frame as high as its legs go.
    func addCarre(width: Double, depth: Double) {
        let W = doc.width, n = doc.trusses.filter(\.isCarre).count
        let t = Truss.carre(id: newTrussID("carre"), width: width, depth: depth, xM: W / 2,
                            yM: 1 - depth / 2 + Double(n) * (depth + 1), zM: min(Truss.carreHeightM, doc.stage.ceilingM - 0.5))
        change("Add Carré") { $0.trusses.append(t) }
        selection = .truss(t.id)
    }

    /// A scaffold wall at the back of the stage: as many as there are, each a little further back. The LED wall hangs
    /// on it.
    func addScaffold(width: Double, height: Double) {
        let W = doc.width, n = doc.trusses.filter(\.isScaffold).count
        let back = min(10, max(6.5, W * 0.45)) + 0.5 + Double(n) * 2
        let h = doc.stage.outdoor ? height : min(height, doc.stage.ceilingM - 0.3)
        let t = Truss.scaffold(id: newTrussID("wall"), width: width, height: h, xM: W / 2, yM: -back)
        change("Add Scaffold") { $0.trusses.append(t) }
        selection = .truss(t.id)
    }

    func updateTruss(_ id: String, _ name: String = "Change Truss", _ body: (inout Truss) -> Void) {
        change(name) { d in
            guard let i = d.trusses.firstIndex(where: { $0.id == id }) else { return }
            let oldRot = d.trusses[i].rotDeg
            body(&d.trusses[i])
            d.trusses[i].normalise()
            let turn = d.trusses[i].rotDeg - oldRot
            if turn != 0 {  // clamped fixtures turn with their truss
                for j in d.fixtures.indices where d.fixtures[j].truss == id {
                    d.fixtures[j].rotDeg = Self.wrap(d.fixtures[j].rotDeg + turn)
                }
            }
            Self.followTruss(&d, d.trusses[i])
        }
    }

    /// Fixtures on a truss go where the truss goes.
    private static func followTruss(_ d: inout RigDocument, _ t: Truss) {
        for i in d.fixtures.indices where d.fixtures[i].truss == t.id {
            place(&d.fixtures[i], on: t, at: d.fixtures[i].trussPos ?? 0, width: d.width)
        }
    }

    /// Clamp a fixture to a truss (amadeus/rig/trusses.py place: the same rules).
    static func place(_ f: inout PlacedFixture, on t: Truss, at u: Double, width: Double) {
        if t.isScaffold {  // onto the ledger it is on (new here: the top one)
            let lift = min(t.scaffoldLifts, max(1, f.trussLift ?? t.scaffoldLifts))
            place(&f, on: t.ledger(lift), at: u, width: width)
            f.trussLift = lift
            return
        }
        f.trussLift = nil
        if t.isCase {  // standing on its lid, never off its ends
            let u = max(-t.lengthM / 2 + 0.1, min(t.lengthM / 2 - 0.1, u)), p = t.point(u)
            f.truss = t.id; f.trussPos = u; f.waiting = false
            f.side = "top"; f.mount = "stand"; f.mountRoll = nil
            f.rotDeg = t.rotDeg
            f.x = p.x / width; f.yM = p.y; f.zM = p.z + Truss.caseTop
            return
        }
        var u = u
        if t.isClosed { u = t.wrapped(u) }  // round the loop: past one end is the other
        if t.isCarre { u = t.carreClear(u) }  // not on a corner
        u = t.vertical ? max(0.2, min(t.lengthM, u)) : max(-t.lengthM / 2, min(t.lengthM / 2, u))
        if f.truss != t.id && !t.vertical { f.rotDeg = t.rotDeg }  // clamped on: square to the truss
        if t.isLoop {  // on a ring or a carré: always turned with it, its front out of it
            var r = (t.directionDeg(u) + 180).truncatingRemainder(dividingBy: 360)
            if r < 0 { r += 360 }
            f.rotDeg = ((r - 180) * 10).rounded() / 10
        }
        f.truss = t.id
        f.trussPos = u
        f.waiting = false
        if t.vertical {
            // a tower's four faces: the fixture hangs off the face (base against the truss, head out of it, like
            // on a box truss's side); only on top does it stand
            let side = f.side.flatMap { towerSides.contains($0) ? $0 : nil } ?? "front"
            let base = t.zM - t.lengthM / 2
            f.side = side
            if side == "top" {
                f.trussPos = t.lengthM
                f.x = t.xM / width
                f.yM = t.yM
                f.zM = base + t.lengthM + towerTop
                f.mount = "stand"
                f.mountRoll = nil
            } else {
                let n = towerNormal(t, side)
                f.trussPos = max(0.2, min(t.lengthM - 0.2, u))
                f.x = (t.xM + n.x * towerOut) / width
                f.yM = t.yM + n.y * towerOut
                f.zM = base + f.trussPos!
                f.mount = "hang"
                f.mountRoll = 90
                var r = atan2(-n.x, n.y) * 180 / .pi
                if r < 0 { r += 360 }
                f.rotDeg = (r * 10).rounded() / 10
            }
        } else {
            // the box truss's four sides: under it, on top, on the front (audience) or the back face
            let side = f.side.flatMap { sides.contains($0) ? $0 : nil } ?? (f.mount == "stand" ? "top" : "under")
            // n: towards the audience (on a loop: out of it)
            let p = t.point(u), r = t.directionDeg(u) * .pi / 180, n = SIMD2(-sin(r), cos(r))
            var q = SIMD2(p.x, p.y), z = p.z
            // under = 0°, front = 90°, on top = 180°, back = 270°: the fixture rolled about the truss
            let drop = t.isDeco ? decoDrop : t.isTube ? tubeDrop : hangDrop, out = t.isDeco ? decoOut : t.isTube ? tubeOut : sideOut
            switch side {
            case "top": z += drop
            case "front": q += n * out
            case "back": q -= n * out
            default: z -= drop
            }
            f.side = side
            f.mount = side == "top" ? "stand" : "hang"
            f.mountRoll = side == "front" ? 90 : side == "back" ? 270 : nil
            f.x = q.x / width
            f.yM = q.y
            f.zM = z
        }
    }

    /// Every selected fixture on a scaffold: onto this ledger.
    func setLift(_ ids: Set<String>, _ lift: Int) {
        change("Move to Lift \(lift)") { d in
            for i in d.fixtures.indices where ids.contains(d.fixtures[i].id) {
                guard let t = d.trusses.first(where: { $0.id == d.fixtures[i].truss }), t.isScaffold else { continue }
                d.fixtures[i].trussLift = lift
                Self.place(&d.fixtures[i], on: t, at: d.fixtures[i].trussPos ?? 0, width: d.width)
            }
        }
    }

    func setSide(_ id: String, _ side: String) {
        updateFixture(id, "Move to \(side.capitalized)") { $0.side = side }
    }

    /// Every selected fixture on a box truss: onto this side of it.
    func setSide(_ ids: Set<String>, _ side: String) {
        change("Move to \(side.capitalized)") { d in
            for i in d.fixtures.indices where ids.contains(d.fixtures[i].id) {
                guard let tid = d.fixtures[i].truss, let t = d.trusses.first(where: { $0.id == tid }),
                      (t.vertical ? Self.towerSides : Self.sides).contains(side) else { continue }
                d.fixtures[i].side = side
                Self.place(&d.fixtures[i], on: t, at: d.fixtures[i].trussPos ?? 0, width: d.width)
            }
        }
    }

    // MARK: - fixtures

    func updateFixture(_ id: String, _ name: String = "Change Fixture", _ body: (inout PlacedFixture) -> Void) {
        change(name) { d in
            guard let i = d.fixtures.firstIndex(where: { $0.id == id }) else { return }
            body(&d.fixtures[i])
            d.fixtures[i].waiting = false
            if let tid = d.fixtures[i].truss, let t = d.trusses.first(where: { $0.id == tid }) {
                Self.place(&d.fixtures[i], on: t, at: d.fixtures[i].trussPos ?? 0, width: d.width)
            }
        }
    }

    /// Heads into one group the show plays as a line (nil or blank: grouped by where they stand).
    func setGroup(_ ids: Set<String>, _ name: String?) {
        let name = name?.trimmingCharacters(in: .whitespaces) ?? ""
        change(name.isEmpty ? "Group Automatically" : "Group as \(name)") { d in d.setGroup(ids, name) }
    }

    // MARK: - main character

    /// What the show is built around on this rig (amadeus/rig/group_settings.py: one model, or one hand-made group;
    /// "" nobody), and what it could be. Kept by the engine in the rig, not in this document: a choice is saved at
    /// once, and the show plays it from the next track.
    var mainCurrent = ""
    var mainChoices: [MainChoice] = []

    func loadMain(_ model: AppModel) async {
        guard !doc.set.isEmpty, await model.ensureSetupService(),
              let r = try? await model.api.mainCharacter(rig: doc.rig, set: doc.set) else { return }
        mainCurrent = r.current
        mainChoices = r.choices
    }

    func setMain(_ model: AppModel, _ choice: String) async {
        guard !doc.set.isEmpty, choice != mainCurrent else { return }
        do {
            try await model.api.setMainCharacter(rig: doc.rig, set: doc.set, choice: choice)
            let label = mainChoices.first { $0.id == choice }?.label
            message = label.map { "The show is built around \($0) from the next track" } ?? "The show is built around nobody"
        } catch {
            message = error.localizedDescription
        }
        await loadMain(model)
        if let c = mainChoices.first(where: { $0.id == mainCurrent }) { select(fixtures: c.ids) }
    }

    // MARK: - the group table (GroupTable.swift)

    /// The groups of lights on the layout as it is now, saved or not (amadeus/rig/group_settings.py light_groups).
    var lightGroups: [LightGroup] = []
    var groupsProblem: String?

    func loadGroups(_ model: AppModel) async {
        guard !setName.isEmpty else { lightGroups = []; return }
        do {
            guard await model.ensureSetupService() else { throw SetupAPIError.notRunning }
            let asked = doc
            let fresh = try await model.api.layoutGroups(layout: try layoutDict())
            guard doc == asked else { return }  // changed again meanwhile: the next load answers that
            lightGroups = Self.keepPlaces(fresh, after: lightGroups)
            groupsProblem = nil
        } catch {
            groupsProblem = error.localizedDescription
        }
    }

    /// The engine sorts groups by kind and place, and numbers automatic names in that order: after a move the table
    /// would jump. Each group keeps the place of the one it shares most fixtures with (by name when even); a group
    /// made new goes last.
    static func keepPlaces(_ fresh: [LightGroup], after old: [LightGroup]) -> [LightGroup] {
        guard !old.isEmpty else { return fresh }
        func place(_ g: LightGroup) -> Int {
            let ids = Set(g.ids)
            var best: (Int, Int)?  // (shared, index)
            for (i, o) in old.enumerated() {
                let shared = ids.intersection(o.ids).count * 2 + (o.name == g.name ? 1 : 0)
                if shared > 0, shared > (best?.0 ?? 0) { best = (shared, i) }
            }
            return best?.1 ?? old.count
        }
        return fresh.enumerated()
            .sorted { a, b in (place(a.element), a.offset) < (place(b.element), b.offset) }
            .map(\.element)
    }

    /// A move shown in the table at once, before the engine has answered: the fixtures out of their groups, into
    /// `name` (a group that isn't there yet goes last); a group left empty goes.
    private func showMove(_ ids: Set<String>, to name: String?, heads: Bool) {
        var groups = lightGroups.map { g in var g = g; g.ids.removeAll { ids.contains($0) }; return g }
        if let name {
            if let i = groups.firstIndex(where: { $0.name == name }) {
                groups[i].ids += ids.sorted()
            } else {
                groups.append(LightGroup(name: name, heads: heads, ids: ids.sorted(), auto: false, how: "Grouped by hand"))
            }
        }
        lightGroups = groups.filter { !$0.ids.isEmpty }
    }

    /// Fixtures dragged onto a group in the table. Into a group made by hand they take its name; into an automatic
    /// one the whole group becomes one by hand under its name (else the engine would sort them back where they
    /// stand). Heads and the other lights play in groups of their own kind.
    func regroup(_ ids: Set<String>, into g: LightGroup) {
        let moving = ids.subtracting(g.ids)
        guard !moving.isEmpty else { return }
        let heads = Dictionary(lightGroups.flatMap { grp in grp.ids.map { ($0, grp.heads) } }, uniquingKeysWith: { a, _ in a })
        guard moving.allSatisfy({ heads[$0] == g.heads }) else {
            message = g.heads ? "Only moving heads go in a group of heads" : "Moving heads play in head groups, not with these lights"
            return
        }
        change("Move to \(g.name)") { d in d.setGroup(g.auto ? Set(g.ids).union(moving) : moving, g.name) }
        showMove(moving, to: g.name, heads: g.heads)
    }

    /// Fixtures dropped on New Group: a group by hand of their own.
    func newGroup(_ ids: Set<String>) {
        let taken = Set(lightGroups.map(\.name)).union(doc.groupNames)
        let name = (1...).lazy.map { "group \($0)" }.first { !taken.contains($0) }!
        change("New Group") { d in d.setGroup(ids, name) }
        let heads = lightGroups.first { !Set($0.ids).isDisjoint(with: ids) }?.heads ?? true
        showMove(ids, to: name, heads: heads)
    }

    /// A group under another name (an automatic one becomes a group by hand: the name is kept on its fixtures).
    func renameGroup(_ g: LightGroup, to name: String) {
        let name = name.trimmingCharacters(in: .whitespaces)
        guard !name.isEmpty, name != g.name || g.auto else { return }
        change("Rename Group") { d in d.setGroup(Set(g.ids), name) }
        if let i = lightGroups.firstIndex(where: { $0.name == g.name }) { lightGroups[i].name = name; lightGroups[i].auto = false }
    }

    /// Fixtures back to being grouped by where they stand (the table's Automatic).
    func ungroup(_ ids: Set<String>) {
        let hand = ids.filter { doc.group($0) != nil }
        guard !hand.isEmpty else { message = "These are grouped automatically already"; return }
        setGroup(hand, nil)
    }

    /// The fixture the pointer is over in the table, lit a little on the stage.
    func hover(fixture id: String?) {
        let key = id.map { "fixture:\($0)" }
        guard key != hovered else { return }
        hovered = key
        refresh()
    }

    /// These fixtures light the DJ (DJ spots), or play in the show again.
    func setDjSpot(_ ids: Set<String>, _ on: Bool) {
        change(on ? "Make DJ Spot" : "Stop Lighting the DJ") { d in d.setDjSpot(ids, on) }
    }

    /// Where the row of these tilting bars points (nil or blank: by where it stands).
    func setBarAim(_ ids: Set<String>, _ aim: String?) {
        change("Change Where the Row Points") { d in d.setBarAim(ids, aim) }
    }

    func attach(_ id: String, to trussID: String?) {
        let stage = doc.stage
        if let t = doc.trusses.first(where: { $0.id == trussID }), t.isCase,
           Self.onCaseNow(doc, t, except: [id]).count >= Truss.caseMax {
            message = "\(t.id) carries two fixtures already"
            return
        }
        updateFixture(id, trussID == nil ? "Take Off Truss" : "Put on Truss") { f in
            if let trussID {
                f.truss = trussID
                f.trussPos = 0
                if f.mount == "floor" { f.mount = "hang" }
            } else {
                f.truss = nil; f.trussPos = nil; f.side = nil; f.mountRoll = nil
                f.mount = "floor"; f.zM = 0.25 + stage.ground(x: f.x, yM: f.yM)
            }
        }
    }

    /// Back to waiting in front of the stage: not mounted on this rig any more (the set keeps them).
    func unmount(_ ids: Set<String>) {
        change(ids.count == 1 ? "Unmount Fixture" : "Unmount \(ids.count) Fixtures") { d in
            for i in d.fixtures.indices where ids.contains(d.fixtures[i].id) {
                d.fixtures[i].waiting = true
                d.fixtures[i].truss = nil; d.fixtures[i].trussPos = nil; d.fixtures[i].side = nil; d.fixtures[i].mountRoll = nil
                d.fixtures[i].rotDeg = 0; d.fixtures[i].aim = nil
            }
            Self.lineUpWaiting(&d)
        }
        selection = nil
        group = []
    }

    /// Waiting fixtures stand in a row on the floor at the front of the stage (as the engine puts them; on a raised
    /// stage on its deck).
    private static func lineUpWaiting(_ d: inout RigDocument) {
        let waiting = d.fixtures.indices.filter { d.fixtures[$0].waiting }
        for (k, i) in waiting.enumerated() {
            d.fixtures[i].x = (Double(k) + 1) / Double(waiting.count + 1)
            d.fixtures[i].yM = -0.3
            d.fixtures[i].zM = 0.25 + d.stage.ground(x: d.fixtures[i].x, yM: -0.3)
            d.fixtures[i].mount = "floor"
        }
    }

    /// Fixtures in a row along a truss, centred as near `u` as there is room (or one above the other on a tower),
    /// `spacing` apart, clear of the fixtures already on that side of the truss.
    @discardableResult
    private static func arrange(_ d: inout RigDocument, _ ids: [String], on t: Truss, at u: Double, side: String?,
                                width: (PlacedFixture) -> Double) -> [String] {
        if t.isCase { return onCase(&d, ids, t, at: u) }
        let n = Double(ids.count)
        let own = ids.compactMap { id in d.fixtures.first { $0.id == id } }.map(width).max() ?? 0.4
        let gap = t.isStand ? standGap : 0.15
        let step = t.vertical ? 0.6 : t.isStand ? own + gap : max(spacing, own + gap)
        let span = step * (n - 1)
        // keep the whole row on the truss
        let lo = t.vertical ? 0.3 : -t.lengthM / 2, hi = t.vertical ? t.lengthM - 0.3 : t.lengthM / 2
        let mine = Set(ids), lift = d.fixtures.first { $0.id == ids.first }?.trussLift
        let busy = d.fixtures.filter { f in
            !mine.contains(f.id) && f.truss == t.id && (t.vertical || (f.side ?? "under") == (side ?? "under"))
                && (!t.isScaffold || f.trussLift == lift)
        }.compactMap { f in f.trussPos.map { ($0, t.vertical ? 0.45 : width(f)) } }
        func fits(_ start: Double) -> Bool {   // housings at least `gap` apart
            start >= lo - 1e-6 && start + span <= hi + 1e-6
                && (0..<ids.count).allSatisfy { k in
                    busy.allSatisfy { abs(start + step * Double(k) - $0.0) >= (own + $0.1) / 2 + gap - 1e-6 }
                }
        }
        let wanted = max(lo, min(hi - span, u - span / 2))
        // the nearest free stretch: try further and further to either side
        let start = stride(from: 0.0, through: t.lengthM, by: 0.05).lazy
            .flatMap { off in [wanted - off, wanted + off] }
            .first(where: fits) ?? wanted
        for (k, id) in ids.enumerated() {
            guard let i = d.fixtures.firstIndex(where: { $0.id == id }) else { continue }
            if d.fixtures[i].truss != t.id {
                d.fixtures[i].side = side
                if d.fixtures[i].mount == "floor" || d.fixtures[i].waiting { d.fixtures[i].mount = "hang" }
            }
            place(&d.fixtures[i], on: t, at: start + step * Double(k), width: d.width)
        }
        return []
    }

    /// Where the fixtures already on a flight case (not `except`) stand on its lid.
    static func onCaseNow(_ d: RigDocument, _ t: Truss, except: Set<String> = []) -> [Double] {
        d.fixtures.filter { $0.truss == t.id && !except.contains($0.id) }.map { $0.trussPos ?? 0 }
    }

    /// Fixtures onto a flight case: as many as it has room for (two at most), one in the middle, two side by side.
    /// Returns the ones it had no room for (they stay where they were).
    @discardableResult
    private static func onCase(_ d: inout RigDocument, _ ids: [String], _ t: Truss, at u: Double) -> [String] {
        let others = onCaseNow(d, t, except: Set(ids))
        let take = Array(ids.prefix(max(0, Truss.caseMax - others.count)))
        let spots: [Double] = take.count == 2 ? [-t.lengthM / 4, t.lengthM / 4]
            : take.count == 1 ? [t.caseSpot(u, others: others)] : []
        for (id, spot) in zip(take, spots) {
            guard let i = d.fixtures.firstIndex(where: { $0.id == id }) else { continue }
            place(&d.fixtures[i], on: t, at: spot, width: d.width)
        }
        return Array(ids.dropFirst(take.count))
    }

    /// Fixtures in a row on the floor around a point, left to right.
    private static func lineUp(_ d: inout RigDocument, _ ids: [String], at p: SIMD2<Double>) {
        let span = spacing * Double(ids.count - 1)
        for (k, id) in ids.enumerated() {
            guard let i = d.fixtures.firstIndex(where: { $0.id == id }) else { continue }
            d.fixtures[i].truss = nil; d.fixtures[i].trussPos = nil; d.fixtures[i].side = nil; d.fixtures[i].mountRoll = nil
            d.fixtures[i].waiting = false
            d.fixtures[i].mount = "floor"
            d.fixtures[i].x = (p.x - span / 2 + spacing * Double(k)) / d.width
            d.fixtures[i].yM = p.y
            d.fixtures[i].zM = 0.25 + d.stage.ground(x: d.fixtures[i].x, yM: p.y)
        }
    }

    /// Adds fixtures to the set: spread along the selected truss, or in a row on the stage floor. No start
    /// addresses: you give them on the Sets page (a guess is usually wrong, and then they overlap).
    func addFixtures(key: String, mode: String, count: Int) {
        guard let def = definition(key), count > 0 else { return }
        let base = key.split(separator: "/").last.map { String($0.prefix { $0.isLetter }) }.flatMap { $0.isEmpty ? nil : $0 } ?? "fx"
        change("Add \(count) × \(def.model)") { d in
            let truss: Truss? = if case .truss(let id) = selection { d.trusses.first { $0.id == id } } else { nil }
            var newIDs: [String] = []
            for k in 0..<count {
                var n = 1
                while d.fixtures.contains(where: { $0.id == "\(base)\(n)" }) || newIDs.contains("\(base)\(n)") { n += 1 }
                let id = "\(base)\(n)"
                newIDs.append(id)
                var f = PlacedFixture(id: id, key: key, mode: mode, universe: 1, address: nil, mount: "floor",
                                      x: (Double(k) + 1) / Double(count + 1), yM: -0.6, zM: 0.25 + d.stage.deckM, rotDeg: 0, aim: nil,
                                      truss: nil, trussPos: nil)
                if let t = truss, !t.isCase {
                    let span = t.vertical ? t.lengthM : t.lengthM * 0.9
                    let pos = t.vertical ? span * (Double(k) + 1) / Double(count + 1)
                        : -span / 2 + span * (Double(k) + 0.5) / Double(count)
                    f.mount = "hang"
                    Self.place(&f, on: t, at: pos, width: d.width)
                }
                d.fixtures.append(f)
            }
            if let t = truss, t.isCase { Self.onCase(&d, newIDs, t, at: 0) }  // as many as it has room for
        }
    }

    // MARK: - auto-mount

    /// Mount fixtures the engine's way (amadeus/rig/automount.py): `ids`, or the ones waiting, or `all`.
    /// One undoable change; nothing is saved until Save.
    func autoMount(_ model: AppModel, ids: [String]? = nil, all: Bool = false) async {
        busy = true
        defer { busy = false }
        do {
            guard await model.ensureSetupService() else { throw SetupAPIError.notRunning }
            guard let layout = try JSONSerialization.jsonObject(with: try doc.json()) as? [String: Any] else { return }
            let (places, trusses) = try await model.api.automountPlacements(layout: layout, ids: ids, all: all)
            apply(places, trusses: trusses, name: places.count == 1 ? "Auto-Mount Fixture" : "Auto-Mount \(places.count) Fixtures")
            if let trusses, !trusses.isEmpty, doc.trusses.count == trusses.count {
                message = "The rig had no trusses: it has \(trusses.count) now (where its fixtures hung, or a standard set-up)"
                return
            }
            message = places.isEmpty ? "Everything is mounted already" : "Mounted \(places.count) fixture\(places.count == 1 ? "" : "s")"
        } catch {
            message = error.localizedDescription
        }
    }

    /// The hang sheet of the layout as it is now (saved or not), opened in the browser to print or save as PDF:
    /// where every fixture goes, which way round, its DMX address, and labels for the fixtures.
    func hangSheet(_ model: AppModel) async {
        busy = true
        defer { busy = false }
        do {
            guard await model.ensureSetupService() else { throw SetupAPIError.notRunning }
            guard let layout = try JSONSerialization.jsonObject(with: try doc.json()) as? [String: Any] else { return }
            let page = try await model.api.hangSheet(layout: layout, set: doc.set, rig: doc.rig)
            let url = FileManager.default.temporaryDirectory.appending(path: "Hang Sheet – \(doc.set) on \(doc.rig).html")
            try page.write(to: url)
            NSWorkspace.shared.open(url)
            message = doc.waitingCount > 0 ? "\(doc.waitingCount) fixtures aren’t mounted yet: they’re not on the sheet" : "Hang sheet opened in your browser"
        } catch {
            message = error.localizedDescription
        }
    }

    // MARK: - the check after hanging

    /// The check after hanging: every fixture lit on its own in the hang sheet's order, a moving head pointing its
    /// beam a known way. What the crew sees wrong is put right here: two fixtures swapped, a head mirrored or turned
    /// round (its calibration). The changes are the editor's like any other: undo, Save.
    struct HangCheck {
        var steps: [HangCheckStep]
        var index = 0
        var output = ""             // where its DMX goes, in words
        var fixed: [String: String] = [:]  // fixture id → what was put right
        var step: HangCheckStep? { steps.indices.contains(index) ? steps[index] : nil }
    }

    var check: HangCheck?

    private func layoutDict() throws -> [String: Any] {
        (try JSONSerialization.jsonObject(with: try doc.json()) as? [String: Any]) ?? [:]
    }

    // MARK: - the light test (as on the Sets page)

    /// Fixtures the light test keeps on, and their switch-off when the engine's time runs out.
    var lit = Set<String>()
    private var testOff: [String: Task<Void, Never>] = [:]
    /// Where each lit head's beam goes (straight out to the audience): drawn on the stage, to compare with the real one.
    var testDirs: [String: SIMD3<Float>] = [:]
    private weak var testModel: AppModel?
    private var retest: Task<Void, Never>?

    /// The lit fixtures as a still frame for the stage (nil: none lit).
    func testFrame() -> Frame? {
        guard !lit.isEmpty else { return nil }
        let els = RigElements.elements(doc) { [unowned self] in definition($0) }
        let on = els.map { e in lit.contains(e.partOf ?? e.fixture ?? e.id) }
        return Frame(fx: on.map { $0 ? [1, 1, 1, 1, 0, 0.5, 0.5] : [0, 0, 0, 0, 0, 0.5, 0.5] },
                     dirs: zip(els, on).map { e, on in on ? testDirs[e.partOf ?? e.fixture ?? e.id] : nil })
    }

    /// The fixture moved or turned while lit: its head aimed again from the new placing (the real one moves, the
    /// beam on the stage stays pointing at the audience: they agree once it is placed the way it hangs).
    private func reaimTests() {
        guard !lit.isEmpty, let model = testModel else { return }
        retest?.cancel()
        retest = Task { [weak self] in
            try? await Task.sleep(for: .milliseconds(150))
            guard let self, !Task.isCancelled, let layout = try? layoutDict() else { return }
            for id in lit {
                if let r = try? await model.api.testLightFront(fixture: id, on: true, layout: layout) { testDirs[id] = r.dir }
            }
            version += 1
        }
    }

    /// Why this fixture can't be lit on the real rig now (nil: it can).
    func testRefusal(_ model: AppModel, _ f: PlacedFixture) -> String? {
        if model.sets.first(where: { $0.name == setName })?.isVirtual ?? true {
            return "This set only feeds the visualiser: give it a DMX output to test the real lights"
        }
        if model.engineRunning { return "Stop the show to test the lights" }
        if f.address == nil { return "No start address yet: give it one on the Sets page" }
        if let d = definition(f.key), !d.inert.isEmpty { return "Not tested: \(d.inert)" }
        if definition(f.key)?.kind == "smoke" { return "Smoke machines fire only in the show or the hardware test" }
        return nil
    }

    /// The fixture on (the rest of the set dark, a head aimed where it is aimed here) until switched off again.
    func toggleTest(_ model: AppModel, _ id: String) async {
        let on = !lit.contains(id)
        if on { lit.insert(id) } else { lit.remove(id) }
        testOff[id]?.cancel()
        do {
            guard await model.ensureSetupService() else { throw SetupAPIError.notRunning }
            testModel = model
            let r = try await model.api.testLightFront(fixture: id, on: on, layout: try layoutDict())
            testDirs[id] = on ? r.dir : nil
            version += 1
            if on {
                message = "\(id) on: \(r.summary)"
                testOff[id] = Task { [weak self] in
                    try? await Task.sleep(for: .seconds(r.seconds))
                    if !Task.isCancelled { self?.lit.remove(id); self?.testDirs[id] = nil; self?.version += 1 }
                }
            }
        } catch {
            lit.remove(id)
            testDirs[id] = nil
            message = error.localizedDescription
        }
    }

    /// The real beam went `seen` ("left" / "right" as the audience sees it, "back") instead of to the audience: the
    /// head's calibration put right in the set (its pan home, as amadeus bringup did), and aimed again to see.
    func fixFront(_ model: AppModel, _ id: String, seen: String) async {
        do {
            let fields = try await model.api.hangCheckFix(layout: try layoutDict(), fixture: id, fix: seen)
            change("Calibrate \(id)") { d in d.calibrate(id, fields) }   // re-aims it (reaimTests)
            message = "\(id) calibrated: its beam should come round to the audience now"
        } catch {
            message = error.localizedDescription
        }
    }

    func switchOffTests(_ model: AppModel) async {
        let ids = lit
        lit = []
        testDirs = [:]
        retest?.cancel()
        testOff.values.forEach { $0.cancel() }
        testOff = [:]
        for id in ids { _ = try? await model.api.testLight(fixture: id, on: false, layout: try layoutDict(), point: false) }
    }

    func startCheck(_ model: AppModel) async {
        busy = true
        defer { busy = false }
        do {
            guard await model.ensureSetupService() else { throw SetupAPIError.notRunning }
            let steps = try await model.api.hangCheck(layout: try layoutDict())
            guard !steps.isEmpty else { message = "Nothing to check: no fixture is mounted yet"; return }
            check = HangCheck(steps: steps)
            await lightCheck(model)
        } catch {
            message = error.localizedDescription
        }
    }

    func stopCheck(_ model: AppModel) async {
        guard let id = check?.step?.id else { check = nil; return }
        check = nil
        _ = try? await model.api.testLight(fixture: id, on: false, layout: try layoutDict(), point: false)
    }

    func moveCheck(_ model: AppModel, to index: Int) async {
        guard let c = check, c.steps.indices.contains(index) else { return }
        if let id = c.step?.id, id != c.steps[index].id {
            _ = try? await model.api.testLight(fixture: id, on: false, layout: try layoutDict(), point: false)
        }
        check?.index = index
        await lightCheck(model)
    }

    /// Light the step's fixture (with the layout as it is now, fixes and all) and select it in the view.
    private func lightCheck(_ model: AppModel) async {
        guard let step = check?.step else { return }
        selection = .fixture(step.id)
        group = []
        guard step.dark.isEmpty else { check?.output = ""; return }
        do {
            let r = try await model.api.testLight(fixture: step.id, on: true, layout: try layoutDict(), point: step.moving)
            check?.output = r.summary
        } catch {
            check?.output = error.localizedDescription
        }
    }

    /// The head is hung wrong the way the crew saw: its calibration put right, and lit again to see.
    func fixCheck(_ model: AppModel, _ fault: HangCheckStep.Fault) async {
        guard let step = check?.step else { return }
        do {
            let fields = try await model.api.hangCheckFix(layout: try layoutDict(), fixture: step.id, fix: fault.fix)
            change("Fix \(step.label)") { d in d.calibrate(step.id, fields) }
            check?.fixed[step.id] = Self.fixText[fault.fix] ?? fault.fix
            await relightCheck(model)
        } catch {
            message = error.localizedDescription
        }
    }

    static let fixText = ["mirrored": "pans the other way now", "turned": "turned round now",
                          "both": "turned round and pans the other way now"]

    /// The fixture lit at another step's place: the two trade places in the layout. The step stays at its place,
    /// now with the other fixture, lit to see.
    func swapCheck(_ model: AppModel, with other: HangCheckStep) async {
        guard let step = check?.step, step.id != other.id else { return }
        change("Swap \(step.label) and \(other.label)") { d in d.swapPlacements(step.id, other.id) }
        _ = try? await model.api.testLight(fixture: step.id, on: false, layout: try layoutDict(), point: false)
        check?.fixed[other.id] = "swapped with \(step.id)"
        check?.fixed[step.id] = "swapped with \(other.id)"
        await relightCheck(model)
    }

    /// The steps again after a change (a swap changes which fixture is at a place), at the same place.
    private func relightCheck(_ model: AppModel) async {
        guard let c = check else { return }
        if let steps = try? await model.api.hangCheck(layout: try layoutDict()), !steps.isEmpty {
            check?.steps = steps
            check?.index = min(c.index, steps.count - 1)
        }
        await lightCheck(model)
    }

    /// The fixtures on the spots they already take, put in name order along the rig: top1 at the first place,
    /// top2 at the next (the hang sheet's order), so a name and a place count the same way.
    func putInOrder(_ model: AppModel) async {
        busy = true
        defer { busy = false }
        do {
            guard await model.ensureSetupService() else { throw SetupAPIError.notRunning }
            guard let layout = try JSONSerialization.jsonObject(with: try doc.json()) as? [String: Any] else { return }
            let places = try await model.api.inOrderPlacements(layout: layout)
            apply(places, name: "Put in Name Order")
            message = places.isEmpty ? "Already in name order" : "\(places.count) fixtures in name order now"
        } catch {
            message = error.localizedDescription
        }
    }

    /// Placements (fixture id → position fields, as in a rig file) onto the fixtures.
    func apply(_ places: [String: [String: JSONValue]], trusses: [Truss]? = nil, name: String) {
        change(name) { d in
            if let trusses, d.trusses.isEmpty { d.trusses = trusses }  // a rig without trusses got its structure
            for i in d.fixtures.indices {
                guard let p = places[d.fixtures[i].id] else { continue }
                var f = d.fixtures[i]
                f.waiting = false
                f.mount = p["mount"]?.string ?? "stand"
                f.x = p["x"]?.number ?? f.x
                f.yM = p["y_m"]?.number ?? f.yM
                f.zM = p["z_m"]?.number ?? f.zM
                f.rotDeg = p["rot_deg"]?.number ?? 0
                f.aim = p["aim"]?.array.flatMap { a in a.count == 2 ? SIMD2(a[0].number ?? 0, a[1].number ?? 0) : nil }
                f.truss = p["truss"]?.string
                f.trussPos = p["truss_pos_m"]?.number
                f.trussLift = p["truss_lift"]?.number.map { Int($0) }
                f.side = p["truss_side"]?.string
                f.mountRoll = p["mount_roll_deg"]?.number
                d.fixtures[i] = f
            }
            Self.lineUpWaiting(&d)
        }
    }

    // MARK: - zones

    enum ZonePreset: String, CaseIterable, Identifiable {
        case wall, floorArea, keepIn, laserAudience, laserPlane
        var id: String { rawValue }
        var title: String {
            switch self {
            case .wall: "Keep Beams Off a Wall or Set Piece"
            case .floorArea: "Keep Beams Off a Floor Area"
            case .keepIn: "Keep Beams Inside an Area"
            case .laserAudience: "Laser Safety: Audience Box (no lasers)"
            case .laserPlane: "Laser Safety: Floating Plane"
            }
        }
        var symbol: String {
            switch self {
            case .wall: "rectangle.portrait"
            case .floorArea: "rectangle.dashed"
            case .keepIn: "cube.transparent"
            case .laserAudience: "person.3.fill"
            case .laserPlane: "square.3.layers.3d.down.right"
            }
        }
    }

    func addZone(_ p: ZonePreset) {
        let W = doc.width, D = doc.stage.roomDepthM
        let back = min(-2.5, (doc.fixtures.map(\.yM).min() ?? -1) - 1.5)   // the room's back wall (as the visualisers place it)
        let n = (1...).first { i in !doc.zones.contains { $0.id == "zone\(i)" } }!
        let z: Zone = switch p {
        case .wall: Zone(id: "zone\(n)", name: "Back wall", kind: "avoid", shape: "rect",
                         center: [W / 2, back + 0.1, 3], size: [min(W, 8), 4])
        case .floorArea: Zone(id: "zone\(n)", name: "VIP corner", kind: "avoid", shape: "rect",
                              center: [W * 0.85, D * 0.3, 0.05], size: [3, 3], tiltDeg: 90)
        case .keepIn: Zone(id: "zone\(n)", name: "Dance floor and sky", kind: "keep_in", shape: "box",
                           center: [W / 2, D * 0.35, doc.stage.ceilingM / 2], size: [W + 2, D * 0.7, doc.stage.ceilingM])
        case .laserAudience: Zone(id: "zone\(n)", name: "Audience (no lasers)", kind: "laser_out", shape: "box",
                                  center: [W / 2, D / 2 + 0.25, 1.5], size: [W + 6, D - 0.5, 3])
        case .laserPlane: Zone(id: "zone\(n)", name: "No lasers below", kind: "laser_out", shape: "rect",
                               center: [W / 2, D / 2, 3.0], size: [W + 6, D], tiltDeg: 90)
        }
        change("Add Zone") { $0.zones.append(z) }
        selection = .zone(z.id)
    }

    func updateZone(_ id: String, _ name: String = "Change Zone", _ body: (inout Zone) -> Void) {
        change(name) { d in
            guard let i = d.zones.firstIndex(where: { $0.id == id }) else { return }
            body(&d.zones[i])
        }
    }

    /// ⌫: a zone or truss is deleted; fixtures are unmounted (they stay in the set, waiting in front).
    func deleteSelection() {
        guard let sel = selection else { return }
        switch sel {
        case .zone(let id):
            change("Delete Zone") { $0.zones.removeAll { $0.id == id } }
        case .truss(let id):
            change("Delete Truss") { d in
                d.trusses.removeAll { $0.id == id }
                for i in d.fixtures.indices where d.fixtures[i].truss == id {
                    d.fixtures[i].truss = nil; d.fixtures[i].trussPos = nil
                    d.fixtures[i].mount = "floor"; d.fixtures[i].zM = 0.25 + d.stage.ground(x: d.fixtures[i].x, yM: d.fixtures[i].yM)
                }
            }
        case .fixture:
            unmount(selectedFixtures)
            return
        }
        selection = nil
    }

    func duplicateSelection() {
        if case .zone(let id) = selection, let z = doc.zones.first(where: { $0.id == id }) {
            let n = (1...).first { i in !doc.zones.contains { $0.id == "zone\(i)" } }!
            var c = z
            c.id = "zone\(n)"; c.name = z.name + " copy"
            c.centerV += [1, 1, 0]
            change("Duplicate Zone") { $0.zones.append(c) }
            selection = .zone(c.id)
            return
        }
        guard case .truss(let id) = selection, let t = doc.trusses.first(where: { $0.id == id }) else { return }
        let n = (1...).first { i in !doc.trusses.contains { $0.id == "truss\(i)" } }!
        var c = t
        c.id = "truss\(n)"
        if t.vertical { c.xM += 1.0 } else { c.yM -= 1.5 }
        change("Duplicate Truss") { $0.trusses.append(c) }
        selection = .truss(c.id)
    }

    func rotateSelection(by deg: Double) {
        switch selection {
        case .truss(let id): updateTruss(id, "Rotate Truss") { $0.rotDeg = Self.wrap($0.rotDeg + deg) }
        case .fixture:
            let ids = selectedFixtures
            change("Rotate") { d in
                for i in d.fixtures.indices where ids.contains(d.fixtures[i].id) {
                    d.fixtures[i].rotDeg = Self.wrap(d.fixtures[i].rotDeg + deg)
                    d.fixtures[i].waiting = false
                }
            }
        case .zone(let id): updateZone(id, "Rotate Zone") { $0.rotDeg = Self.wrap($0.rotDeg + deg) }
        case nil: break
        }
    }

    func nudge(_ dx: Double, _ dy: Double) {
        switch selection {
        case .truss(let id): updateTruss(id, "Move Truss") { $0.xM += dx; $0.yM += dy }
        case .fixture:
            let ids = selectedFixtures
            change("Move") { d in
                for i in d.fixtures.indices where ids.contains(d.fixtures[i].id) {
                    var f = d.fixtures[i]
                    f.waiting = false
                    if let tid = f.truss, let t = d.trusses.first(where: { $0.id == tid }) {
                        Self.place(&f, on: t, at: (f.trussPos ?? 0) + dx, width: d.width)
                    } else {
                        f.x += dx / d.width; f.yM += dy
                    }
                    d.fixtures[i] = f
                }
            }
        case .zone(let id): updateZone(id, "Move Zone") { $0.centerV += [dx, dy, 0] }
        case nil: break
        }
    }

    /// ↑ / ↓ on fixtures clamped to a truss: round the truss to its next side (under → front → top → back), or
    /// round a tower to its next face (front → right → back → left). False if none of them is on a truss.
    func rollAround(_ step: Int) -> Bool {
        guard case .fixture = selection else { return false }
        let ids = selectedFixtures
        guard doc.fixtures.contains(where: { ids.contains($0.id) && $0.truss != nil }) else { return false }
        change(step > 0 ? "Round the Truss" : "Round the Truss Back") { d in
            for i in d.fixtures.indices where ids.contains(d.fixtures[i].id) {
                guard let tid = d.fixtures[i].truss, let t = d.trusses.first(where: { $0.id == tid }) else { continue }
                let order = t.vertical ? ["front", "right", "back", "left"] : ["under", "front", "top", "back"]
                let now = d.fixtures[i].side ?? (t.vertical ? "front" : (d.fixtures[i].mount == "stand" ? "top" : "under"))
                let k = order.firstIndex(of: now) ?? 0
                d.fixtures[i].side = order[((k + step) % order.count + order.count) % order.count]
                d.fixtures[i].waiting = false
                Self.place(&d.fixtures[i], on: t, at: d.fixtures[i].trussPos ?? 0, width: d.width)
            }
        }
        return true
    }

    static func wrap(_ a: Double) -> Double {
        var a = a.truncatingRemainder(dividingBy: 360)
        if a > 180 { a -= 360 }
        if a <= -180 { a += 360 }
        return a
    }

    // MARK: - the drawings under the rig

    /// The rig's drawings (a venue's light plots, from an import), each with its corners on the rig.
    private(set) var underlays: [Underlay] = []
    /// Their pages, rendered once (per page file, for every editor).
    private static var pages: [String: CGImage] = [:]
    /// Drawings you hid on this rig (remembered per rig).
    private(set) var hiddenDrawings: Set<String> = []
    /// How strongly the drawings show over the floor (remembered per rig).
    var drawingOpacity = 0.5 {
        didSet {
            guard drawingOpacity != oldValue else { return }
            Self.remember("rigDrawingsOpacity", rig: doc.rig, drawingOpacity)
            refresh()
        }
    }

    /// The drawings of the set showing (all of them when the rig is shown alone).
    var drawings: [Underlay] {
        underlays.filter { u in doc.set.isEmpty || (u.set ?? doc.set) == doc.set }
    }

    func page(_ u: Underlay) -> CGImage? { Self.pages[u.file] }

    func isShown(_ u: Underlay) -> Bool { !hiddenDrawings.contains(u.id) }

    func show(_ u: Underlay, _ on: Bool) {
        if on { hiddenDrawings.remove(u.id) } else { hiddenDrawings.insert(u.id) }
        Self.remember("rigDrawingsHidden", rig: doc.rig, hiddenDrawings.sorted())
        refresh()
    }

    private static func remember(_ key: String, rig: String, _ value: Any) {
        var all = UserDefaults.standard.dictionary(forKey: key) ?? [:]
        all[rig] = value
        UserDefaults.standard.set(all, forKey: key)
    }

    /// The drawings on the floor as the stage draws them: the shown ones whose page is there.
    private func floorDrawings() -> [FloorDrawing] {
        drawings.compactMap { u in
            guard isShown(u), u.corners.count == 4, let img = Self.pages[u.file] else { return nil }
            return FloorDrawing(key: u.file, image: img, corners: u.corners.map { SIMD2(Float($0.x), Float($0.y)) },
                                crop: SIMD4(u.crop.map(Float.init)), opacity: Float(drawingOpacity))
        }
    }

    /// Reads the rig's drawings from the engine, and renders the pages not seen yet.
    func loadDrawings(_ model: AppModel) async {
        let defaults = UserDefaults.standard
        hiddenDrawings = Set((defaults.dictionary(forKey: "rigDrawingsHidden")?[doc.rig] as? [String]) ?? [])
        drawingOpacity = (defaults.dictionary(forKey: "rigDrawingsOpacity")?[doc.rig] as? Double) ?? 0.5
        guard await model.ensureSetupService(), let list = try? await model.api.underlays(rig: doc.rig) else { return }
        underlays = list
        refresh()
        for file in Set(list.map(\.file)) where Self.pages[file] == nil {
            guard let data = try? await model.api.underlayPage(file: file),
                  let img = await Task.detached(operation: { Self.render(data) }).value else { continue }
            Self.pages[file] = img
            refresh()
        }
    }

    /// A one-page PDF as a picture, about `longSide` pixels on its long side, on white.
    nonisolated static func render(_ data: Data, longSide: CGFloat = 2048) -> CGImage? {
        guard let pdf = PDFDocument(data: data), let page = pdf.page(at: 0) else { return nil }
        let box = page.bounds(for: .cropBox)
        let turned = page.rotation % 180 != 0
        let size = turned ? CGSize(width: box.height, height: box.width) : box.size
        guard size.width > 0, size.height > 0 else { return nil }
        let k = longSide / max(size.width, size.height)
        let w = Int((size.width * k).rounded()), h = Int((size.height * k).rounded())
        guard let ctx = CGContext(data: nil, width: w, height: h, bitsPerComponent: 8, bytesPerRow: w * 4,
                                  space: CGColorSpace(name: CGColorSpace.sRGB)!,
                                  bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) else { return nil }
        ctx.setFillColor(CGColor(gray: 1, alpha: 1))
        ctx.fill(CGRect(x: 0, y: 0, width: w, height: h))
        ctx.interpolationQuality = .high
        ctx.scaleBy(x: k, y: k)
        withExtendedLifetime(pdf) { page.draw(with: .cropBox, to: ctx) }  // the page's own rotation applied
        return ctx.makeImage()
    }

    /// Takes a drawing away from under the rig (the rig file is saved; the fixtures stay where they are).
    func removeDrawing(_ model: AppModel, _ u: Underlay) async {
        busy = true
        defer { busy = false }
        do {
            guard await model.ensureSetupService() else { throw SetupAPIError.notRunning }
            underlays = try await model.api.removeUnderlay(rig: doc.rig, id: u.id)
            message = "Removed the drawing “\(u.title)”"
            refresh()
        } catch {
            message = error.localizedDescription
        }
    }

    /// Lines a drawing up again (`a`, `b`: the stage's front edge at stage left and stage right, page fractions,
    /// `width` metres apart). The engine saves the rig with the drawing's fixtures and trusses moved; the editor
    /// reads it again (unsaved changes here are gone: save them first).
    func lineUp(_ model: AppModel, _ u: Underlay, a: SIMD2<Double>, b: SIMD2<Double>, width: Double) async throws {
        busy = true
        defer { busy = false }
        guard await model.ensureSetupService() else { throw SetupAPIError.notRunning }
        let lined = try await model.api.alignUnderlay(rig: doc.rig, id: u.id, a: [a.x, a.y], b: [b.x, b.y], widthM: width)
        if let i = underlays.firstIndex(where: { $0.id == lined.id }) { underlays[i] = lined }
        reloadFromDisk()
        model.reloadSets()
        let mounted = Set(doc.fixtures.filter { !$0.waiting }.map(\.id))
        let moved = doc.set == (lined.set ?? doc.set) ? lined.fixtures.keys.filter(mounted.contains).count : lined.fixtures.count
        message = "Lined up: \(moved) fixture\(moved == 1 ? "" : "s") moved"
    }

    /// The rig as saved (the engine changed it): what is here is replaced, the undo history with it.
    private func reloadFromDisk() {
        guard let d = workspace.document(rig: doc.rig, set: doc.set) else { return }
        doc = d
        saved = d
        selection = nil
        group = []
        undoManager?.removeAllActions(withTarget: self)
        refresh()
    }

    // MARK: - save / revert

    /// Saved through the engine's setup API: it splits the layout into the rig file and the set file.
    func save(_ model: AppModel) async throws {
        keepTypedGroup()
        guard await model.ensureSetupService() else { throw SetupAPIError.notRunning }
        let saving = doc  // (what is changed while this is being saved stays unsaved)
        guard let layout = try JSONSerialization.jsonObject(with: try saving.json()) as? [String: Any] else { return }
        if doc.set.isEmpty {  // the rig alone
            try await model.api.saveRigStructure(layout, rig: doc.rig)
        } else {
            try await model.api.saveRig(layout, rigName: doc.rig, setName: doc.set)
        }
        saved = saving
        changedOnDisk = nil
        message = "Saved \(doc.rig)"
        model.reloadSets()
    }

    /// The files changed (an auto-mount from elsewhere, a fixture added to the set, your AI assistant): read them
    /// again. With unsaved changes here, nothing is replaced: `changedOnDisk` asks which to keep.
    func reloadIfClean() {
        guard let d = workspace.document(rig: doc.rig, set: doc.set) else { return }
        if d == doc {  // what is here (just saved, or the same change made elsewhere)
            saved = d
            changedOnDisk = nil
            return
        }
        guard d != saved else { return }
        if isDirty {
            changedOnDisk = d
            return
        }
        doc = d
        saved = d
        selection = nil
        group = []
        refresh()
    }

    /// The rig or its set as another program saved it, while there are unsaved changes here.
    private(set) var changedOnDisk: RigDocument?

    /// Takes what was saved elsewhere; the changes made here can come back with Undo.
    func takeChangesOnDisk() {
        guard let d = changedOnDisk else { return }
        let before = doc
        doc = d
        saved = d
        changedOnDisk = nil
        refresh()
        registerUndo("Reload", before)
    }

    /// Keeps the changes made here: Save puts them over what was saved elsewhere.
    func keepChangesHere() {
        guard let d = changedOnDisk else { return }
        saved = d
        changedOnDisk = nil
    }

    func revert() {
        let before = doc
        doc = saved
        groupDraft.load(groupDraft.ids, group: sharedGroup(groupDraft.ids))  // (a name being typed goes too)
        refresh()
        registerUndo("Revert", before)
    }

    // MARK: - picking and dragging (StageEditing)

    private func s(_ v: SIMD3<Float>) -> SIMD3<Double> { SIMD3(Double(v.x), Double(v.y), Double(v.z)) }

    /// Distance from a ray to a segment, and how far along the ray.
    private static func rayToSegment(_ o: SIMD3<Double>, _ d: SIMD3<Double>, _ a: SIMD3<Double>, _ b: SIMD3<Double>)
        -> (dist: Double, t: Double) {
        let u = b - a, w = o - a
        let A = simd_dot(d, d), B = simd_dot(d, u), C = simd_dot(u, u), D = simd_dot(d, w), E = simd_dot(u, w)
        let den = A * C - B * B
        var sc = den > 1e-9 ? (B * E - C * D) / den : 0
        var tc = den > 1e-9 ? (A * E - B * D) / den : E / max(C, 1e-9)
        tc = max(0, min(1, tc))
        sc = max(0, (B * tc - D) / A)
        return (simd_length((o + d * sc) - (a + u * tc)), sc)
    }

    /// The truss under the pointer as seen from the camera (not where the pointer meets the floor): the one the
    /// ray passes closest to, within about 3° of view (at least 35 cm), and where along it. `point`: the ray's
    /// point nearest the truss (its height: on a scaffold, the ledger).
    private func truss(under o: SIMD3<Double>, _ d: SIMD3<Double>, scaffolds: Bool = true)
        -> (t: Truss, u: Double, point: SIMD3<Double>)? {
        var best: (t: Truss, u: Double, point: SIMD3<Double>, score: Double)?
        for t in doc.trusses where scaffolds || !t.isScaffold {
            let pieces = t.vertical ? [(SIMD3(t.xM, t.yM, 0), SIMD3(t.xM, t.yM, t.zM + t.lengthM / 2))] : t.pieces()
            for (a, b) in pieces {
                let (dist, along) = Self.rayToSegment(o, d, a, b)
                guard along > 0, dist < max(Self.trussReach, along * Self.dropAngle) else { continue }
                let score = dist / max(along, 0.5)   // how far off the pointer is, as an angle on screen
                guard best == nil || score < best!.score else { continue }
                let hit = o + d * along
                let u = t.vertical ? hit.z - (t.zM - t.lengthM / 2) : t.project(SIMD2(hit.x, hit.y)).u
                best = (t, u, hit, score)
            }
        }
        return best.map { ($0.t, $0.u, $0.point) }
    }

    static let dropAngle = 0.05      // ~3° of view: a fixture dragged this close to a truss on screen goes onto it
    static let trussReach = 0.35     // and at least this close (m), for a truss right in front of the camera

    /// Where a ray goes through the front of a scaffold, within its reach: which one, how far along, which ledger, and
    /// how far along the ray.
    private func wall(_ o: SIMD3<Double>, _ d: SIMD3<Double>) -> (t: Truss, u: Double, lift: Int, ray: Double)? {
        var best: (t: Truss, u: Double, lift: Int, ray: Double)?
        for t in doc.trusses where t.isScaffold {
            let n = SIMD3(t.normal.x, t.normal.y, 0), den = simd_dot(d, n)
            guard abs(den) > 1e-4 else { continue }
            let front = SIMD3(t.xM, t.yM, 0) + n * (t.scaffoldDepth / 2), ray = simd_dot(front - o, n) / den
            let hit = o + d * ray, u = simd_dot(SIMD2(hit.x - t.xM, hit.y - t.yM), t.axis)
            guard ray > 0, abs(u) <= t.lengthM / 2 + 0.5, hit.z >= 0, hit.z <= t.zM + 0.8, ray < best?.ray ?? .infinity else { continue }
            best = (t, u, t.nearestLift(hit.z), ray)
        }
        return best
    }

    /// A fixture dragged over a scaffold's front: up and down its ledgers with the pointer. One that is on it follows
    /// the pointer over all of it; one coming from elsewhere only once the pointer is past the wall (on its way
    /// across the stage it stays in the stage).
    private func dragOnWall(_ id: String, _ g: (sel: EditorSelection, grab: SIMD3<Double>, start: SIMD3<Double>, before: RigDocument),
                            _ o: SIMD3<Double>, _ d: SIMD3<Double>) -> Bool {
        guard let i = doc.fixtures.firstIndex(where: { $0.id == id }), let w = wall(o, d) else { return false }
        var f = doc.fixtures[i]
        let plane = abs(d.z) > 1e-4 ? (g.grab.z - o.z) / d.z : Double.infinity
        guard f.truss == w.t.id || plane <= 0 || plane >= w.ray - 0.9 else { return false }
        let u = snap ? (w.u / Self.grid).rounded() * Self.grid : w.u
        if f.truss != w.t.id { f.side = nil; if f.mount == "floor" { f.mount = "hang" } }
        f.trussLift = w.lift
        f.waiting = false
        Self.place(&f, on: w.t, at: u, width: doc.width)
        doc.fixtures[i] = f
        if !group.isEmpty {  // the others come along, in a row on the same ledger
            let ids = rowOrder([id] + group, from: g.before)
            for k in doc.fixtures.indices where ids.contains(doc.fixtures[k].id) { doc.fixtures[k].trussLift = w.lift }
            Self.arrange(&doc, ids, on: w.t, at: groupCentre(ids, lead: id, leadU: u), side: f.side, width: housingWidth)
        }
        refresh()
        return true
    }

    // MARK: - building trusses

    private static func plane(_ o: SIMD3<Double>, _ d: SIMD3<Double>, z: Double) -> SIMD2<Double>? {
        guard abs(d.z) > 1e-4 else { return nil }
        let t = (z - o.z) / d.z
        guard t > 0 else { return nil }
        let p = o + d * t
        return SIMD2(p.x, p.y)
    }

    private func snapped(_ p: SIMD2<Double>) -> SIMD2<Double> {
        guard snap else { return p }
        let g = Self.buildGrid
        return SIMD2((p.x / g).rounded() * g, (p.y / g).rounded() * g)
    }

    private func newTrussID(_ base: String) -> String {
        "\(base)\((1...).first { i in !doc.trusses.contains { $0.id == "\(base)\(i)" } }!)"
    }

    /// The end points of a horizontal truss, seen from above.
    private static func ends(_ t: Truss) -> (SIMD2<Double>, SIMD2<Double>) {
        let a = t.point(-t.lengthM / 2), b = t.point(t.lengthM / 2)
        return (SIMD2(a.x, a.y), SIMD2(b.x, b.y))
    }

    /// A press in a build tool, or on a selected truss's handle: true if it starts a build drag.
    private func pickBuild(_ o: SIMD3<Double>, _ d: SIMD3<Double>) -> Bool {
        switch tool {
        case .truss:
            guard let p = Self.plane(o, d, z: 0).map(snapped) else { return false }
            let before = doc
            let t = Truss(id: newTrussID("truss"), lengthM: 0, xM: p.x, yM: p.y, zM: buildHeight)
            doc.trusses.append(t)
            selection = .truss(t.id)
            stretch = (t.id, p, 0, before, true)
            refresh()
            return true
        case .tower:
            guard let p = Self.plane(o, d, z: 0).map(snapped) else { return false }
            let t = Truss(id: newTrussID("tower"), lengthM: towerHeight, xM: p.x, yM: p.y, zM: towerHeight / 2, vertical: true)
            change("Place Tower") { $0.trusses.append(t) }
            selection = .truss(t.id)
            return true
        case .select:
            guard case .truss(let id) = selection, let t = doc.trusses.first(where: { $0.id == id }) else { return false }
            if t.vertical {  // the handle on top: taller or shorter
                let top = SIMD3(t.xM, t.yM, t.zM + t.lengthM / 2)
                if Self.rayToSegment(o, d, top, top + [0, 0, 0.01]).0 < 0.35 { raise = (id, doc); return true }
                return false
            }
            if t.isLoop { return false }  // a ring or a carré has no ends to stretch: its size is in the inspector
            let (a, b) = Self.ends(t)
            for (end, other) in [(a, b), (b, a)] {
                let p = SIMD3(end.x, end.y, t.zM)
                if Self.rayToSegment(o, d, p, p + [0, 0, 0.01]).0 < 0.35 {  // an end handle: stretch or turn
                    stretch = (id, other, t.zM, doc, false)
                    return true
                }
            }
            return false
        }
    }

    /// Dragging a build: true if one is going on.
    private func dragBuild(_ o: SIMD3<Double>, _ d: SIMD3<Double>, free: Bool) -> Bool {
        if let st = stretch {
            guard let i = doc.trusses.firstIndex(where: { $0.id == st.id }), var p = Self.plane(o, d, z: st.planeZ) else { return true }
            if !free { p = snapped(p) }
            var v = p - st.fixed
            var length = simd_length(v)
            var angle = atan2(v.y, v.x) * 180 / .pi
            if snap && !free {
                length = (length / Self.buildGrid).rounded() * Self.buildGrid
                angle = (angle / Self.buildAngle).rounded() * Self.buildAngle
            }
            let r = angle * .pi / 180
            v = SIMD2(cos(r), sin(r)) * length
            doc.trusses[i].lengthM = length
            doc.trusses[i].rotDeg = Self.wrap(angle)
            doc.trusses[i].xM = st.fixed.x + v.x / 2
            doc.trusses[i].yM = st.fixed.y + v.y / 2
            Self.followTruss(&doc, doc.trusses[i])
            message = String(format: "%.1f m at %.0f°", length, Self.wrap(angle))
            refresh()
            return true
        }
        if let r = raise {
            guard let i = doc.trusses.firstIndex(where: { $0.id == r.id }) else { return true }
            let t = doc.trusses[i]
            // the pointer on an upright plane through the tower, facing the camera
            let n = simd_normalize(SIMD3(d.x, d.y, 0) + [1e-9, 0, 0])
            let a = SIMD3(t.xM, t.yM, 0.0)
            let den = simd_dot(d, n)
            guard abs(den) > 1e-6 else { return true }
            let z = (o + d * (simd_dot(a - o, n) / den)).z
            var length = max(1, z)
            if snap && !free { length = max(1, (length / Self.buildGrid).rounded() * Self.buildGrid) }
            doc.trusses[i].lengthM = length
            doc.trusses[i].zM = length / 2
            Self.followTruss(&doc, doc.trusses[i])
            message = String(format: "tower %.1f m", length)
            refresh()
            return true
        }
        return false
    }

    func pick(origin: SIMD3<Float>, dir: SIMD3<Float>, extend: Bool) -> Bool {
        let o = s(origin), d = s(dir)
        if pickBuild(o, d) { return true }
        if tool != .select { return true }  // building: the camera doesn't turn under the pointer
        guard let b = hit(o, d) else { return false }
        return grab(b, extend: extend)
    }

    /// What is under the pointer: a fixture when the ray passes right over it, else the nearest truss (as seen
    /// from the camera: a tolerance of about 1.5° of view, at least 30 cm), else a zone.
    private func hit(_ o: SIMD3<Double>, _ d: SIMD3<Double>) -> (sel: EditorSelection, score: Double, at: SIMD3<Double>)? {
        var best: (sel: EditorSelection, score: Double, at: SIMD3<Double>)?
        func consider(_ sel: EditorSelection, _ a: SIMD3<Double>, _ b: SIMD3<Double>, radius: Double) {
            let (dist, t) = Self.rayToSegment(o, d, a, b)
            let tolerance = max(radius, t * Self.pickAngle)
            guard dist < tolerance else { return }
            // how close the pointer is, as seen from the camera; a fixture right under the pointer wins from the
            // truss it hangs on, but a click on the truss between fixtures is the truss
            var score = dist / max(t, 0.5)
            if sel.isFixture && dist < Self.fixtureCore { score -= 1 }
            if best == nil || score < best!.score { best = (sel, score, o + d * t) }
        }
        for f in doc.fixtures {
            let p = f.position(width: doc.width)
            let def = definition(f.key)
            let L = (def?.cells(f.mode) ?? 1) > 1 ? (def?.size.x ?? 1) : 0.0
            let r = f.rotDeg * .pi / 180, ax = SIMD3(cos(r), sin(r), 0) * (L / 2)
            consider(.fixture(f.id), p - ax, p + ax, radius: 0.22)
            if f.mount == "stand" && f.truss == nil && p.z > 0.6 {  // its stand is the fixture too
                consider(.fixture(f.id), [p.x, p.y, 0], [p.x, p.y, p.z - 0.2], radius: 0.15)
            }
        }
        for t in doc.trusses {
            if t.vertical {
                consider(.truss(t.id), [t.xM, t.yM, 0], [t.xM, t.yM, t.zM + t.lengthM / 2], radius: 0.3)
            } else {
                for (a, b) in t.pieces() { consider(.truss(t.id), a, b, radius: 0.3) }
            }
        }
        if best == nil {  // zones last: they're big and see-through, never in the way of rigging
            // overlapping zones: the smallest wins (a big keep-in box would otherwise grab every click;
            // it stays selectable from the list)
            var pickZone: (z: Zone, t: Double, size: Double)?
            for z in doc.zones where showZones || selection == .zone(z.id) {   // hidden ones can't be picked
                guard let t = z.hit(o, d) else { continue }
                let size = z.shape == "box" ? pow(z.size.reduce(1, *), 2.0 / 3.0) : z.size.prefix(2).reduce(1, *)
                if pickZone == nil || size < pickZone!.size { pickZone = (z, t, size) }
            }
            if let p = pickZone { best = (.zone(p.z.id), p.t, o + d * p.t) }
        }
        return best
    }

    static let pickAngle = 0.026          // ~1.5° of view: how close to something a click must be
    static let fixtureCore = 0.2          // a click this close to a fixture (m) is the fixture, not its truss

    /// The pointer moved over the stage: light up what a click would pick.
    func hover(origin: SIMD3<Float>, dir: SIMD3<Float>) {
        let key = tool == .select ? hit(s(origin), s(dir)).map { $0.sel.key } : nil
        if key != hovered { hovered = key; refresh() }
    }

    private func grab(_ b: (sel: EditorSelection, score: Double, at: SIMD3<Double>), extend: Bool) -> Bool {
        if case .fixture(let id) = b.sel {
            if extend {  // ⇧-click: add to (or take out of) the selection
                var all = selectedFixtures
                if all.contains(id) { all.remove(id) } else { all.insert(id) }
                let ordered = [id] + all.filter { $0 != id }.sorted()
                select(fixtures: all.contains(id) ? ordered : Array(all.sorted()))
                if !all.contains(id) { return true }
            } else if !selectedFixtures.contains(id) {
                group = []
                selection = b.sel
            } else {  // a click on one of the selected fixtures: it leads, the others come along
                var rest = selectedFixtures
                rest.remove(id)
                selection = b.sel
                group = rest
            }
        } else {
            group = []
            selection = b.sel
        }
        refresh()
        let start: SIMD3<Double>
        switch b.sel {
        case .truss(let id): let t = doc.trusses.first { $0.id == id }!; start = [t.xM, t.yM, t.zM]
        case .fixture(let id): start = doc.fixtures.first { $0.id == id }!.position(width: doc.width)
        case .zone(let id): start = doc.zones.first { $0.id == id }!.centerV
        }
        drag = (b.sel, b.at, start, doc)
        return true
    }

    func drag(origin: SIMD3<Float>, dir: SIMD3<Float>, free: Bool) {
        if dragBuild(s(origin), s(dir), free: free) { return }
        guard let g = drag else { return }
        let o = s(origin), d = s(dir)
        if case .fixture(let id) = g.sel, !free, dragOnWall(id, g, o, d) { return }
        // move in the horizontal plane at the height where it was grabbed (a fixture also onto a truss the pointer
        // is over, when the pointer is above the horizon)
        let t = abs(d.z) > 1e-4 ? (g.grab.z - o.z) / d.z : -1
        let onPlane = t > 0
        var target = onPlane ? g.start + (o + d * t - g.grab) : g.start
        let grid = Self.grid
        let snapOn = snap && !free
        guard onPlane || g.sel.isFixture else { return }
        switch g.sel {
        case .zone(let id):
            if snapOn { target.x = (target.x / grid).rounded() * grid; target.y = (target.y / grid).rounded() * grid }
            if let i = doc.zones.firstIndex(where: { $0.id == id }) {
                doc.zones[i].centerV = SIMD3(target.x, target.y, doc.zones[i].centerV.z)
            }
        case .truss(let id):
            if snapOn { target.x = (target.x / grid).rounded() * grid; target.y = (target.y / grid).rounded() * grid }
            if let i = doc.trusses.firstIndex(where: { $0.id == id }) {
                doc.trusses[i].xM = target.x
                doc.trusses[i].yM = target.y
                Self.followTruss(&doc, doc.trusses[i])
            }
        case .fixture(let id):
            guard let i = doc.fixtures.firstIndex(where: { $0.id == id }) else { return }
            var f = doc.fixtures[i]
            f.waiting = false
            var p2 = SIMD2(target.x, target.y)
            // onto the truss the pointer is over on screen, at whatever height it hangs; else one at the height it
            // was grabbed at, within reach of where the pointer meets that height (towers by their footprint)
            var near: (Truss, Double)?
            var towerU: Double?   // on a tower: the height the pointer is at
            if let r = truss(under: o, d, scaffolds: false) {
                near = (r.t, r.u)
                if r.t.vertical { towerU = min(max(r.u, 0.3), r.t.lengthM - 0.3) }
                // which face: where the pointer crosses the truss's own height, if the camera sees that plane
                // close by; else beside the truss as seen from the camera
                let z = r.t.vertical ? r.point.z : r.t.zM
                if let q = Self.plane(o, d, z: z), simd_length(q - SIMD2(r.point.x, r.point.y)) < 1.5 { p2 = q }
                else { p2 = SIMD2(r.point.x, r.point.y) }
            } else if onPlane {
                near = doc.trusses.filter { t in
                    !t.isScaffold && (t.vertical ? g.grab.z <= t.zM + t.lengthM / 2 + 0.5 : abs(t.zM - g.grab.z) < 0.6)
                }.map { ($0, $0.project(p2)) }.filter { $0.1.distance < 0.9 }.min { $0.1.distance < $1.1.distance }.map { ($0.0, $0.1.u) }
            }
            // a full flight case takes no more (one already on it may move about on it)
            if let c = near?.0, c.isCase, f.truss != c.id,
               Self.onCaseNow(doc, c, except: Set([id] + group)).count + 1 + group.count > Truss.caseMax { near = nil }
            let target0 = dropTarget
            dropTarget = snap || !free ? near?.0.id : nil
            if dropTarget != target0 { refresh() }
            if let (tr, nu) = near, snap || !free {
                var u = tr.vertical ? (towerU ?? (f.truss == tr.id ? (f.trussPos ?? 1) : min(tr.lengthM - 0.3, 1.0))) : nu
                if tr.vertical && snapOn { u = (u / grid).rounded() * grid }
                if snapOn && !tr.vertical { u = (u / grid).rounded() * grid }
                if tr.isCase { u = tr.caseSpot(u, others: Self.onCaseNow(doc, tr, except: Set([id] + group))) }
                if f.truss != tr.id && f.mount == "floor" { f.mount = "hang"; f.side = nil }
                if tr.vertical {  // dragged off one side of the tower: onto that face (on top stays on top)
                    let off = p2 - SIMD2(tr.xM, tr.yM)
                    if simd_length(off) > 0.12 && f.side != "top" {
                        f.side = ["front", "back", "left", "right"].max { simd_dot(off, Self.towerNormal(tr, $0)) < simd_dot(off, Self.towerNormal(tr, $1)) }
                    } else if f.truss != tr.id { f.side = "front" }
                } else {  // dragged across the truss: onto its front or back face (centre: under / on top)
                    let r = tr.rotDeg * .pi / 180, n = SIMD2(-sin(r), cos(r))
                    let across = simd_dot(p2 - SIMD2(tr.point(nu).x, tr.point(nu).y), n)
                    if across > 0.2 { f.side = "front" }
                    else if across < -0.2 { f.side = "back" }
                    else if f.side == "front" || f.side == "back" || f.truss != tr.id { f.side = f.mount == "stand" ? "top" : "under" }
                }
                Self.place(&f, on: tr, at: u, width: doc.width)
                doc.fixtures[i] = f
                if !group.isEmpty {  // the others come along, in a row on the same truss
                    let ids = rowOrder([id] + group, from: g.before)
                    Self.arrange(&doc, ids, on: tr, at: groupCentre(ids, lead: id, leadU: u), side: f.side, width: housingWidth)
                }
            } else {
                // grabbed up high (off a truss): onto the floor where the pointer meets it, as seen from the camera
                if g.grab.z > 1, let h = floorHit(o, d) { target = SIMD3(h.x, h.y, 0) } else if !onPlane { return }
                if snapOn { target.x = (target.x / grid).rounded() * grid; target.y = (target.y / grid).rounded() * grid }
                let delta = SIMD2(target.x - g.start.x, target.y - g.start.y)
                let under = doc.stage.ground(x: f.x, yM: f.yM)
                if f.truss != nil { f.truss = nil; f.trussPos = nil; f.side = nil; f.mountRoll = nil; f.mount = "floor"; f.zM = 0.25 + under }
                f.x = target.x / doc.width
                f.yM = target.y
                // onto the stage or off it: it stands on what is under it now (a raised stage's deck or the hall floor)
                if f.mount != "hang" { f.zM = max(0, f.zM + doc.stage.ground(x: f.x, yM: f.yM) - under) }
                doc.fixtures[i] = f
                for other in group {  // the others move by as much, onto the floor
                    guard let j = doc.fixtures.firstIndex(where: { $0.id == other }),
                          let was = g.before.fixtures.first(where: { $0.id == other }) else { continue }
                    var o2 = doc.fixtures[j]
                    let p = was.position(width: doc.width)
                    o2.waiting = false
                    o2.truss = nil; o2.trussPos = nil; o2.side = nil; o2.mountRoll = nil; o2.mount = "floor"
                    o2.x = (p.x + delta.x) / doc.width
                    o2.yM = (was.waiting ? f.yM : p.y + delta.y)
                    o2.zM = 0.25 + doc.stage.ground(x: o2.x, yM: o2.yM)
                    doc.fixtures[j] = o2
                }
            }
        }
        refresh()
    }

    /// How much of a truss a fixture takes up: its housing's width (a bar's length).
    private func housingWidth(_ f: PlacedFixture) -> Double { definition(f.key)?.size.x ?? 0.4 }

    /// The order of a group in a row: as they were, left to right.
    private func rowOrder(_ ids: [String], from before: RigDocument) -> [String] {
        ids.sorted { a, b in
            let pa = before.fixtures.first { $0.id == a }?.x ?? 0, pb = before.fixtures.first { $0.id == b }?.x ?? 0
            return pa < pb
        }
    }

    /// Where a group's row is centred so that the leading fixture stays under the pointer.
    private func groupCentre(_ ids: [String], lead: String, leadU: Double) -> Double {
        let k = Double(ids.firstIndex(of: lead) ?? 0), n = Double(ids.count)
        return leadU - (k - (n - 1) / 2) * Self.spacing
    }

    func endDrag() {
        if let st = stretch {
            stretch = nil
            if let t = doc.trusses.first(where: { $0.id == st.id }), t.lengthM < Self.buildGrid {  // a click, no drag
                doc.trusses.removeAll { $0.id == st.id }
                if st.new { selection = nil }
            }
            if doc != st.before { registerUndo(st.new ? "Draw Truss" : "Stretch Truss", st.before) }
            refresh()
            return
        }
        if let r = raise {
            raise = nil
            if doc != r.before { registerUndo("Change Tower Height", r.before) }
            return
        }
        guard let g = drag else { return }
        drag = nil
        dropEnded()
        if doc != g.before {
            registerUndo(g.sel.isFixture ? (group.isEmpty ? "Move Fixture" : "Move Fixtures") : g.sel.isZone ? "Move Zone" : "Move Truss",
                         g.before)
        }
    }

    // MARK: - selecting with a rectangle

    /// What was selected when a ⇧-rectangle started: it adds to that.
    @ObservationIgnored private var bandBase: [String]?

    func band(inside: (SIMD3<Float>) -> Bool, extend: Bool) {
        if bandBase == nil {
            var base = selectedFixtures.sorted()
            if case .fixture(let id) = selection { base = [id] + base.filter { $0 != id } }
            bandBase = extend ? base : []
        }
        let base = bandBase ?? []
        let inBand = doc.fixtures.filter { f in
            let p = f.position(width: doc.width)
            return inside(SIMD3(Float(p.x), Float(p.y), Float(p.z)))
        }.sorted { $0.x < $1.x }.map(\.id)   // left to right: the leftmost leads
        let ids = base + inBand.filter { !base.contains($0) }
        let lead: String? = if case .fixture(let id) = selection { id } else { nil }
        if Set(ids) != selectedFixtures || ids.first != lead { select(fixtures: ids) }
    }

    func bandEnded() { bandBase = nil }

    /// Whether a press here may start a selection rectangle: nothing under it, or only a zone that isn't selected
    /// (zones are big and see-through; a click without a drag still selects one).
    func bandStarts(origin: SIMD3<Float>, dir: SIMD3<Float>) -> Bool {
        guard tool == .select else { return false }
        guard let b = hit(s(origin), s(dir)) else { return true }
        if case .zone = b.sel { return b.sel != selection }
        return false
    }

    func clickedEmpty() {
        if selection != nil || !group.isEmpty { selection = nil; group = []; refresh() }
    }

    // MARK: - dropping fixtures from the inspector

    static func payload(_ ids: [String]) -> String { payloadPrefix + ids.joined(separator: ",") }

    private static func ids(from payload: String) -> [String]? {
        guard payload.hasPrefix(payloadPrefix) else { return nil }
        let ids = payload.dropFirst(payloadPrefix.count).split(separator: ",").map(String.init)
        return ids.isEmpty ? nil : ids
    }

    func dropHover(origin: SIMD3<Float>, dir: SIMD3<Float>) {
        let t = truss(under: s(origin), s(dir))?.t.id
        if t != dropTarget { dropTarget = t; refresh() }
    }

    func dropEnded() {
        if dropTarget != nil { dropTarget = nil; refresh() }
    }

    /// Where a ray meets the floor: a raised stage's deck where it is over the stage, else the hall floor.
    private func floorHit(_ o: SIMD3<Double>, _ d: SIMD3<Double>) -> SIMD3<Double>? {
        guard d.z < -1e-4 else { return nil }
        let hit = o + d * (-o.z / d.z)
        let deck = doc.stage.deckM, on = o + d * ((deck - o.z) / d.z)
        if deck > 0, o.z > deck, Stage.onStage(x: on.x / doc.width, yM: on.y) { return on }
        return hit
    }

    /// Fixtures dropped on the stage: in a row on the truss under the pointer, else on the floor there.
    func drop(_ payload: String, origin: SIMD3<Float>, dir: SIMD3<Float>) -> Bool {
        defer { dropEnded() }
        guard let ids = Self.ids(from: payload)?.filter({ id in doc.fixtures.contains { $0.id == id } }), !ids.isEmpty else { return false }
        let o = s(origin), d = s(dir)
        if let (t, u, hit) = truss(under: o, d) {
            let z = hit.z
            change(ids.count == 1 ? "Mount Fixture" : "Mount \(ids.count) Fixtures") { doc in
                if t.isScaffold {  // onto the ledger it was dropped on
                    for k in doc.fixtures.indices where ids.contains(doc.fixtures[k].id) { doc.fixtures[k].trussLift = t.nearestLift(z) }
                }
                let left = Self.arrange(&doc, ids, on: t, at: u, side: nil, width: housingWidth)
                if !left.isEmpty {  // a full flight case: the rest on the floor in front of it
                    let n = t.normal * (t.caseDepth / 2 + 0.4)
                    Self.lineUp(&doc, left, at: SIMD2(t.xM + n.x, t.yM + n.y))
                }
                Self.lineUpWaiting(&doc)
            }
        } else {
            guard let hit = floorHit(o, d) else { return false }
            change(ids.count == 1 ? "Place Fixture" : "Place \(ids.count) Fixtures") { doc in
                Self.lineUp(&doc, ids, at: SIMD2(hit.x, hit.y))
                Self.lineUpWaiting(&doc)
            }
        }
        select(fixtures: ids)
        return true
    }

    func key(_ e: NSEvent) -> Bool {
        // nothing selected: the arrows walk the camera, like in the show
        if selection == nil, (123...126).contains(e.keyCode), e.modifierFlags.isDisjoint(with: [.command, .control]) { return false }
        let shift = e.modifierFlags.contains(.shift)
        let step = shift ? 0.5 : 0.1
        switch e.keyCode {
        case 51, 117: deleteSelection(); return selection == nil  // ⌫ / ⌦
        case 123 where !e.modifierFlags.contains(.option): nudge(-step, 0); return true  // ←
        case 124: nudge(step, 0); return true                        // →
        case 125 where !e.modifierFlags.contains(.option):  // ↓: round the truss back, or towards the audience
            if !rollAround(-1) { nudge(0, step) }
            return true
        case 126 where !e.modifierFlags.contains(.option):  // ↑: round the truss, or towards the back
            if !rollAround(1) { nudge(0, -step) }
            return true
        default: break
        }
        if e.modifierFlags.contains(.command), e.charactersIgnoringModifiers == "a" {  // ⌘A: every fixture
            select(fixtures: doc.fixtures.map(\.id))
            return true
        }
        if e.modifierFlags.contains(.option), e.keyCode == 126 || e.keyCode == 125, case .truss(let id) = selection {
            let up = e.keyCode == 126 ? 0.25 : -0.25  // ⌥↑ / ⌥↓: raise or lower the truss
            updateTruss(id, up > 0 ? "Raise Truss" : "Lower Truss") { t in
                if t.vertical { t.lengthM = max(1, t.lengthM + up); t.zM = t.lengthM / 2 } else { t.zM = max(0.5, t.zM + up) }
            }
            return true
        }
        switch e.charactersIgnoringModifiers?.lowercased() {
        case "r": rotateSelection(by: shift ? 90 : 15); return true
        case "t": tool = .truss; return true
        case "\u{1b}":
            if tool != .select { tool = .select } else { clickedEmpty() }
            return true
        default: return false
        }
    }
}

extension EditorSelection {
    var isFixture: Bool { if case .fixture = self { true } else { false } }
    var isZone: Bool { if case .zone = self { true } else { false } }
}
