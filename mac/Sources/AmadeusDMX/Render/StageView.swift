// SwiftUI ↔ Metal: the stage view with trackpad/mouse camera control.
//   drag: orbit · ⌥-drag or two-finger drag with ⌘: pan · scroll / pinch: zoom · double-click: back to the preset
//   it also walks and flies: WASD/arrows move, Q/E down/up, +/− zoom, F flies (drag looks around), Esc lands
//   (in the rig editor its own keys come first, except while flying: then the camera's do)
import AppKit
import AmadeusKit
import MetalKit
import SwiftUI

/// The rig editor: gets first go at clicks, drags and keys on the stage.
@MainActor
protocol StageEditing: AnyObject {
    /// A click: true if it grabbed something (then drags move it instead of the camera). `extend`: ⇧ held.
    func pick(origin: SIMD3<Float>, dir: SIMD3<Float>, extend: Bool) -> Bool
    func drag(origin: SIMD3<Float>, dir: SIMD3<Float>, free: Bool)
    func endDrag()
    func clickedEmpty()
    func key(_ e: NSEvent) -> Bool
    /// Something dragged in from elsewhere (text, e.g. fixture ids) is over / dropped on the stage.
    func dropHover(origin: SIMD3<Float>, dir: SIMD3<Float>)
    func drop(_ payload: String, origin: SIMD3<Float>, dir: SIMD3<Float>) -> Bool
    func dropEnded()
    /// The pointer moved over the stage (no button down).
    func hover(origin: SIMD3<Float>, dir: SIMD3<Float>)
    /// A selection rectangle drawn over the stage: select what `inside` says is in it (`extend`: ⇧ held, add to
    /// what was selected when the rectangle started). `bandEnded` when the button goes up.
    func band(inside: (SIMD3<Float>) -> Bool, extend: Bool)
    func bandEnded()
    /// Whether a press here may start a selection rectangle instead of picking (nothing there but a zone).
    func bandStarts(origin: SIMD3<Float>, dir: SIMD3<Float>) -> Bool
}

extension StageEditing {
    func dropHover(origin: SIMD3<Float>, dir: SIMD3<Float>) {}
    func drop(_ payload: String, origin: SIMD3<Float>, dir: SIMD3<Float>) -> Bool { false }
    func dropEnded() {}
    func hover(origin: SIMD3<Float>, dir: SIMD3<Float>) {}
    func band(inside: (SIMD3<Float>) -> Bool, extend: Bool) {}
    func bandEnded() {}
    func bandStarts(origin: SIMD3<Float>, dir: SIMD3<Float>) -> Bool { false }
}

final class StageMTKView: MTKView {
    weak var renderer: StageRenderer?
    weak var editor: StageEditing?
    weak var controller: StageController?
    private var last: NSPoint = .zero
    private var dragging = false
    /// A selection rectangle being drawn: where it started (view points), whether it adds (⇧), and its outline.
    private var band: (start: NSPoint, extend: Bool, moved: Bool)?
    private lazy var bandView: NSView = {
        let v = NSView()
        v.wantsLayer = true
        v.layer?.backgroundColor = NSColor.controlAccentColor.withAlphaComponent(0.12).cgColor
        v.layer?.borderColor = NSColor.controlAccentColor.cgColor
        v.layer?.borderWidth = 1
        v.isHidden = true
        return v
    }()
    private var responderWatch: NSKeyValueObservation?

    override var acceptsFirstResponder: Bool { true }
    override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }

    // don't draw while minimised (occlusion state is unreliable with Stage Manager: it paused visible windows)
    override func viewDidMoveToWindow() {
        super.viewDidMoveToWindow()
        responderWatch = nil
        guard let w = window else { return }
        for (name, paused) in [(NSWindow.didMiniaturizeNotification, true), (NSWindow.didDeminiaturizeNotification, false)] {
            NotificationCenter.default.addObserver(forName: name, object: w, queue: .main) { [weak self] _ in
                MainActor.assumeIsolated { self?.isPaused = paused }
            }
        }
        // nor while the app is hidden (⌘H): nobody sees it, the lights don't need it
        for (name, paused) in [(NSApplication.didHideNotification, true), (NSApplication.didUnhideNotification, false)] {
            NotificationCenter.default.addObserver(forName: name, object: nil, queue: .main) { [weak self] _ in
                MainActor.assumeIsolated {
                    guard let self else { return }
                    self.isPaused = paused || (self.window?.isMiniaturized ?? false)
                    if !paused { self.renderer?.wake() }
                }
            }
        }
        isPaused = false
        registerForDraggedTypes([.string])
        // a click in the sidebar leaves the keys with it, where ↑↓ and W/S switch pages: they walk and fly here instead
        responderWatch = w.observe(\.firstResponder, options: [.initial, .new]) { [weak self] w, _ in
            MainActor.assumeIsolated { self?.takeKeys(from: w.firstResponder) }
        }
    }

    /// The window's sidebar is the first pane of its outermost split view (a page's own lists stay as they are).
    private func takeKeys(from responder: NSResponder?) {
        guard let list = responder as? NSTableView, !isHiddenOrHasHiddenAncestor else { return }
        var split: NSSplitView?
        var v = superview
        while let s = v { if let s = s as? NSSplitView { split = s }; v = s.superview }
        guard let sidebar = split?.arrangedSubviews.first, list.isDescendant(of: sidebar), !isDescendant(of: sidebar) else { return }
        DispatchQueue.main.async { [weak self] in  // not while the click is still selecting the row
            guard let self, self.window?.firstResponder === list else { return }
            self.window?.makeFirstResponder(self)
        }
    }

    private func ray(_ e: NSEvent) -> (SIMD3<Float>, SIMD3<Float>)? { ray(windowPoint: e.locationInWindow) }

    private func ray(windowPoint: NSPoint) -> (SIMD3<Float>, SIMD3<Float>)? {
        guard let r = renderer else { return nil }
        let p = convert(windowPoint, from: nil)
        let ray = r.ray(at: p, in: bounds.size)
        return (ray.origin, ray.dir)
    }

    // fixtures dragged in from the inspector
    override func draggingEntered(_ info: NSDraggingInfo) -> NSDragOperation { draggingUpdated(info) }

    override func draggingUpdated(_ info: NSDraggingInfo) -> NSDragOperation {
        guard let editor, let (o, d) = ray(windowPoint: info.draggingLocation) else { return [] }
        editor.dropHover(origin: o, dir: d)
        return .move
    }

    override func draggingExited(_ info: NSDraggingInfo?) { editor?.dropEnded() }

    override func performDragOperation(_ info: NSDraggingInfo) -> Bool {
        guard let editor, let text = info.draggingPasteboard.string(forType: .string),
              let (o, d) = ray(windowPoint: info.draggingLocation) else { return false }
        return editor.drop(text, origin: o, dir: d)
    }

    override func mouseMoved(with e: NSEvent) {
        renderer?.wake()
        if let editor, let (o, d) = ray(e) { editor.hover(origin: o, dir: d) }
        super.mouseMoved(with: e)
    }

    override func updateTrackingAreas() {  // mouse-moved events (the editor lights what a click would pick)
        super.updateTrackingAreas()
        trackingAreas.forEach(removeTrackingArea)
        addTrackingArea(NSTrackingArea(rect: .zero, options: [.mouseMoved, .activeInKeyWindow, .inVisibleRect], owner: self))
    }

    override func mouseDown(with e: NSEvent) {
        renderer?.wake()
        last = e.locationInWindow
        window?.makeFirstResponder(self)
        if let editor, let (o, d) = ray(e) {
            let shift = e.modifierFlags.contains(.shift)
            // empty space (or only a zone): ⇧-drag (in the Plan view any drag) draws a selection rectangle; a
            // click there still picks or clears as before
            if e.clickCount == 1, shift || (renderer?.preset == .plan && e.modifierFlags.isDisjoint(with: [.option, .command])),
               editor.bandStarts(origin: o, dir: d) {
                band = (convert(e.locationInWindow, from: nil), shift, false)
                return
            }
            if editor.pick(origin: o, dir: d, extend: shift) { dragging = true; return }
            if e.clickCount == 1 { editor.clickedEmpty() }
        }
        if e.clickCount == 2, let r = renderer { r.setPreset(r.preset) }
    }

    override func mouseUp(with e: NSEvent) {
        if dragging { editor?.endDrag(); dragging = false }
        if let b = band {
            band = nil
            bandView.isHidden = true
            if !b.moved, let editor, let (o, d) = ray(e) {   // a click: what a click does there
                if editor.pick(origin: o, dir: d, extend: b.extend) { editor.endDrag() } else if !b.extend { editor.clickedEmpty() }
            }
            editor?.bandEnded()
        }
    }

    /// The rectangle from where it started to the pointer: outline it, and select what is in it.
    private func dragBand(to windowPoint: NSPoint) {
        guard let b = band, let renderer, let editor else { return }
        let p = convert(windowPoint, from: nil)
        let rect = NSRect(x: min(b.start.x, p.x), y: min(b.start.y, p.y), width: abs(p.x - b.start.x), height: abs(p.y - b.start.y))
        guard b.moved || rect.width > 3 || rect.height > 3 else { return }   // not a shaky click
        band?.moved = true
        if bandView.superview == nil { addSubview(bandView) }
        bandView.frame = rect
        bandView.isHidden = false
        let size = bounds.size
        editor.band(inside: { renderer.project($0, in: size).map(rect.contains) ?? false }, extend: b.extend)
        renderer.wake()
    }

    override func keyDown(with e: NSEvent) {
        if renderer?.fly == true, flyKey(e) { return }  // flying: the camera's keys first (Esc lands)
        if editor?.key(e) == true { return }
        if flyKey(e) { return }
        super.keyDown(with: e)
    }

    override func keyUp(with e: NSEvent) {
        renderer?.heldKeys.remove(e.keyCode)
        super.keyUp(with: e)
    }

    override func resignFirstResponder() -> Bool {
        renderer?.heldKeys = []
        return super.resignFirstResponder()
    }

    /// The walking and flying keys, the same in the show and the rig editor.
    private func flyKey(_ e: NSEvent) -> Bool {
        guard let renderer, e.modifierFlags.isDisjoint(with: [.command, .control]) else { return false }
        if StageRenderer.Key.movement.contains(e.keyCode) {
            renderer.heldKeys.insert(e.keyCode)
            return true
        }
        guard !e.isARepeat else { return false }
        switch e.keyCode {
        case 3: controller?.fly.toggle(); return true                       // F
        case 53 where renderer.fly: controller?.fly = false; return true    // Esc
        default: return false
        }
    }

    override func mouseDragged(with e: NSEvent) {
        if band != nil { dragBand(to: e.locationInWindow); return }
        if dragging, let (o, d) = ray(e) {
            editor?.drag(origin: o, dir: d, free: e.modifierFlags.contains(.option))
            return
        }
        let p = e.locationInWindow, dx = Float(p.x - last.x), dy = Float(p.y - last.y)
        last = p
        if e.modifierFlags.contains(.option) || e.modifierFlags.contains(.command) {
            renderer?.pan(dx: dx, dy: dy)
        } else {
            renderer?.orbit(dx: dx, dy: dy)
        }
    }

    override func rightMouseDown(with e: NSEvent) { last = e.locationInWindow }
    override func rightMouseDragged(with e: NSEvent) {
        let p = e.locationInWindow
        renderer?.pan(dx: Float(p.x - last.x), dy: Float(p.y - last.y))
        last = p
    }

    override func scrollWheel(with e: NSEvent) {
        if e.hasPreciseScrollingDeltas && !e.modifierFlags.isDisjoint(with: [.option, .command]) {
            renderer?.zoom(1 - Float(e.scrollingDeltaY) * 0.01)   // ⌥/⌘ + two-finger scroll: zoom
        } else if e.hasPreciseScrollingDeltas {  // trackpad: two-finger scroll orbits, like turning a model
            renderer?.orbit(dx: Float(-e.scrollingDeltaX) * 1.5, dy: Float(-e.scrollingDeltaY) * 1.5)
        } else {
            renderer?.zoom(1 - Float(e.scrollingDeltaY) * 0.04)
        }
    }

    override func magnify(with e: NSEvent) {
        renderer?.zoom(1 - Float(e.magnification))
    }
}

/// Owns the renderer for a view's lifetime and lets SwiftUI talk to it.
@MainActor
final class StageController: ObservableObject {
    fileprivate(set) var renderer: StageRenderer?
    @Published var preset: CameraPreset = UserDefaults.standard.string(forKey: "camera").flatMap(CameraPreset.init(rawValue:))
        ?? .frontOfHouse {   // -camera Plan / Drone … (development)
        didSet { renderer?.setPreset(preset) }
    }
    @Published var haze: Double = 0.6 { didSet { renderer?.haze = Float(haze) } }
    @Published var exposure: Double = 1.0 { didSet { renderer?.exposure = Float(exposure) } }
    @Published var autoOrbit = false { didSet { renderer?.autoOrbit = autoOrbit } }
    /// Show Cam: the camera moves from shot to shot by itself, for filming the show.
    @Published var showCam = false { didSet { if renderer?.showCam != showCam { renderer?.showCam = showCam } } }
    /// Fly through the room: you are the camera.
    @Published var fly = false {
        didSet {
            renderer?.fly = fly
            if fly, let v = view { v.window?.makeFirstResponder(v) }   // the keys go to the stage
        }
    }
    /// Show the room's walls and ceiling and keep the camera inside them.
    var inRoom = false { didSet { renderer?.inRoom = inRoom } }
    var workLight: Float = 0 { didSet { renderer?.workLight = workLight } }
    /// The LED wall: the director's choice or one scene tried out. One for the app (the stages and the LED Wall
    /// Output show the same picture).
    @Published var wallScene: WallScene = WallSource.shared.force {
        didSet { WallSource.shared.force = wallScene; renderer?.wake() }
    }

    var input: (() -> (StageInput?, Frame?))? {
        didSet { renderer?.input = input }
    }
    var highlight: Set<String> = [] { didSet { renderer?.highlight = highlight } }
    weak var editor: StageEditing? { didSet { view?.editor = editor } }
    fileprivate weak var view: StageMTKView?

    func setPreset(_ p: CameraPreset) { preset = p }

    fileprivate func attach(_ r: StageRenderer) {
        renderer = r
        r.input = input
        r.highlight = highlight
        r.haze = Float(haze)
        r.exposure = Float(exposure)
        r.autoOrbit = autoOrbit
        r.showCam = showCam
        r.onShowCamEnd = { [weak self] in DispatchQueue.main.async { self?.showCam = false } }
        r.fly = fly
        r.inRoom = inRoom
        r.workLight = workLight
        r.setPreset(preset, animated: false)
    }
}

struct StageView: NSViewRepresentable {
    @ObservedObject var controller: StageController

    func makeNSView(context: Context) -> StageMTKView {
        let v = StageMTKView(frame: .zero)
        if let r = StageRenderer(view: v) {
            v.renderer = r
            v.editor = controller.editor
            v.controller = controller
            controller.view = v
            controller.attach(r)
            context.coordinator.renderer = r
            context.coordinator.controller = controller
        }
        return v
    }

    func updateNSView(_ v: StageMTKView, context: Context) {}

    static func dismantleNSView(_ v: StageMTKView, coordinator: Coordinator) {
        v.isPaused = true
        v.renderer = nil
        if let c = coordinator.controller, c.renderer === coordinator.renderer { c.renderer = nil }
        coordinator.renderer = nil
    }

    func makeCoordinator() -> Coordinator { Coordinator() }

    final class Coordinator {
        var renderer: StageRenderer?   // keeps the renderer (the view's delegate is weak)
        weak var controller: StageController?
    }
}
