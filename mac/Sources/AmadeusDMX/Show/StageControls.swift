// Camera presets, flying through the room, the LED wall scene, zones, haze and exposure.
import AmadeusKit
import SwiftUI

struct StageControls: View {
    @ObservedObject var stage: StageController
    @Environment(AppModel.self) private var model
    @State private var showLook = false
    @State private var showWall = false
    @Environment(\.openWindow) private var openWindow

    private var hasWall: Bool { model.stageInput()?.screen ?? false }

    var body: some View {
        GlassEffectContainer(spacing: 8) {
            HStack(spacing: 8) {
                CameraButtons(stage: stage, outdoor: model.stageInput()?.stage.outdoor ?? false)
                // a glass button with a popover, like the others (a Menu lost its glass once it had opened a window)
                Button {
                    showWall.toggle()
                } label: {
                    Image(systemName: stage.wallScene == .auto ? "tv" : stage.wallScene.symbol).frame(width: 18, height: 18)
                }
                .buttonStyle(stage.wallScene == .auto ? AnyPrimitiveButtonStyle(.glass) : AnyPrimitiveButtonStyle(.glassProminent))
                .popover(isPresented: $showWall, arrowEdge: .top) {
                    VStack(alignment: .leading, spacing: 10) {
                        Picker("LED Wall", selection: $stage.wallScene) {
                            ForEach(WallScene.allCases) { s in Label(s.title, systemImage: s.symbol).tag(s) }
                        }
                        .pickerStyle(.radioGroup)
                        .disabled(!hasWall)
                        Divider()
                        Button("LED Wall Output…", systemImage: "rectangle.on.rectangle") {
                            showWall = false
                            DispatchQueue.main.async { openWindow(id: "walloutput") }   // once the popover has gone
                        }
                    }
                    .padding()
                }
                .help(hasWall ? "LED wall: the director's choice, or try one scene; and the LED Wall Output"
                              : "LED Wall Output (this rig has no LED wall to try scenes on)")
                Button {
                    model.showZones.toggle()
                } label: {
                    Image(systemName: "square.dashed").frame(width: 18, height: 18)
                }
                .buttonStyle(model.showZones ? AnyPrimitiveButtonStyle(.glassProminent) : AnyPrimitiveButtonStyle(.glass))
                .help("Show the zones: where beams may (not) go")
                Button {
                    showLook.toggle()
                } label: {
                    Image(systemName: "cloud.fog").frame(width: 18, height: 18)
                }
                .buttonStyle(.glass)
                .popover(isPresented: $showLook, arrowEdge: .top) {
                    Form {
                        Slider(value: $stage.haze, in: 0...1.5) { Text("Haze") }
                        Slider(value: $stage.exposure, in: 0.4...2) { Text("Exposure") }
                        Toggle("Slow orbit", isOn: $stage.autoOrbit)
                    }
                    .frame(width: 260)
                    .padding()
                }
                .help("Haze and exposure")
            }
        }
    }
}

/// The camera presets and flying through the room: the same in the show and the rig editor.
struct CameraButtons: View {
    @ObservedObject var stage: StageController
    var presets: [CameraPreset] = CameraPreset.allCases
    var outdoor = false
    /// The same in the show and the rig editor, and remembered.
    @AppStorage("stageInRoom") private var inRoom = false

    var body: some View {
        if stage.fly {
            Text("WASD move · Q/E down/up · drag to look · ⇧ faster · Esc lands")
                .font(.caption)
                .foregroundStyle(.secondary)
                .padding(.horizontal, 12)
                .padding(.vertical, 8)
                .glassEffect()
        }
        ForEach(presets) { p in
            Button {
                stage.preset = p
            } label: {
                Image(systemName: p.symbol).frame(width: 18, height: 18)
            }
            .buttonStyle(p == stage.preset ? AnyPrimitiveButtonStyle(.glassProminent) : AnyPrimitiveButtonStyle(.glass))
            .help(p.rawValue)
        }
        Button {
            stage.showCam.toggle()
        } label: {
            Image(systemName: "video").frame(width: 18, height: 18)
        }
        .buttonStyle(stage.showCam ? AnyPrimitiveButtonStyle(.glassProminent) : AnyPrimitiveButtonStyle(.glass))
        .help("Show Cam: the camera films the show by itself, shot after shot on the bar (dolly, crane, truck, drone, close-ups), now gliding, now a hard cut or a soft dissolve. Move the camera or pick a view to take over.")
        Button {
            stage.fly.toggle()
        } label: {
            Image(systemName: "figure.walk.motion").frame(width: 18, height: 18)
        }
        .buttonStyle(stage.fly ? AnyPrimitiveButtonStyle(.glassProminent) : AnyPrimitiveButtonStyle(.glass))
        .help("Fly through the room (F): WASD or arrows move, Q/E down/up, drag to look around, scroll or pinch to move, ⇧ faster. Without flying: WASD still walks, +/− zoom.")
        Button {
            inRoom.toggle()
        } label: {
            Image(systemName: "cube.transparent").frame(width: 18, height: 18)
        }
        .buttonStyle(inRoom && !outdoor ? AnyPrimitiveButtonStyle(.glassProminent) : AnyPrimitiveButtonStyle(.glass))
        .disabled(outdoor)
        .help(outdoor ? "An open-air stage has no walls or ceiling"
                      : "Inside the room: show the walls and the ceiling and keep the camera between them (Plan still looks from above). The room's size is in the rig editor, under Venue.")
        .onChange(of: inRoom, initial: true) { stage.inRoom = inRoom }
    }
}
