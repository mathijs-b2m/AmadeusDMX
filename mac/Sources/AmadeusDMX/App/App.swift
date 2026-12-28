// Amadeus DMX for macOS: a native front end for the Python light engine.
import AppKit
import AmadeusKit
import SwiftUI

@main
struct AmadeusDMXApp: App {
    @NSApplicationDelegateAdaptor(AppDelegate.self) private var delegate
    @State private var model = AppModel()

    init() {
        StageSnapshot.runIfAsked()  // development: -stageSnapshot DIR draws recorded frames and quits
        // tooltips (.help) after a quarter second instead of the system's second: the icon buttons explain themselves
        UserDefaults.standard.register(defaults: ["NSInitialToolTipDelay": 250])
    }

    var body: some Scene {
        WindowGroup("Amadeus DMX", id: "main") {
            MainView()
                .environment(model)
                .onAppear { delegate.model = model }
                .onChange(of: model.engineRunning) { _, running in if !running { model.updates.becameIdle() } }
                .minSizeWithoutMeasuring(width: 980, height: 620)   // not .frame(minWidth:): that re-measures the whole window every update
        }
        .defaultSize(width: 1440, height: 900)
        .commands { AppCommands(model: model) }

        Window("Set Up a Rig", id: "wizard") {
            WizardView()
                .environment(model)
        }
        .windowResizability(.contentSize)
        .windowStyle(.hiddenTitleBar)
        .defaultPosition(.center)

        Window("LED Wall Output", id: "walloutput") {
            LEDWallOutputPanel()
                .environment(model)
        }
        .windowResizability(.contentSize)
        .defaultPosition(.center)

        Window("What's New", id: "whatsnew") {
            WhatsNewView()
                .environment(model)
        }
        .windowResizability(.contentSize)
        .defaultPosition(.center)

        Window("Send Feedback", id: "feedback") {
            FeedbackView()
                .environment(model)
        }
        .windowResizability(.contentSize)
        .defaultPosition(.center)

        Settings {
            SettingsView()
                .environment(model)
        }
    }
}

final class AppDelegate: NSObject, NSApplicationDelegate {
    var model: AppModel?

    private var signalSources: [DispatchSourceSignal] = []

    func applicationDidFinishLaunching(_ n: Notification) {
        NSApp.setActivationPolicy(.regular)
        NSApp.activate()
        // killed (SIGTERM/SIGINT, e.g. at logout or from a terminal): stop the engine first, like a normal quit
        for sig in [SIGTERM, SIGINT] {
            signal(sig, SIG_IGN)
            let src = DispatchSource.makeSignalSource(signal: sig, queue: .main)
            src.setEventHandler { [weak self] in
                MainActor.assumeIsolated { self?.model?.shutdown() }
                exit(0)
            }
            src.resume()
            signalSources.append(src)
        }
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ app: NSApplication) -> Bool { true }

    /// Quitting (⌘Q, the Dock, logging out, closing the last window) while a show runs asks first: the lights go
    /// dark the moment the engine stops.
    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        MainActor.assumeIsolated {
            guard let model, model.engineRunning, !model.updates.quitsToInstall else { return .terminateNow }
            let alert = NSAlert()
            alert.alertStyle = .warning
            if model.playingFile != nil {
                alert.messageText = "Quit Amadeus DMX while a track plays?"
                alert.informativeText = "The track stops and the lights go dark."
            } else {
                alert.messageText = "Quit Amadeus DMX during the live show?"
                alert.informativeText = "The show stops and the lights go dark until you start it again."
            }
            let quit = alert.addButton(withTitle: "Quit Anyway")
            quit.hasDestructiveAction = true
            quit.keyEquivalent = ""
            let cancel = alert.addButton(withTitle: "Cancel")
            cancel.keyEquivalent = "\r"  // Return (or a stray ⌘Q, Esc) keeps the show going
            NSApp.activate()
            if alert.runModal() == .alertFirstButtonReturn { return .terminateNow }
            // the last window was closed: the show keeps running, so bring its window back
            if !NSApp.windows.contains(where: { $0.isVisible && $0.canBecomeMain }) { model.reopenMain?() }
            return .terminateCancel
        }
    }

    func applicationWillTerminate(_ n: Notification) {
        // stop the engine cleanly: it blacks out the lights before it exits
        MainActor.assumeIsolated { model?.shutdown() }
    }
}

struct AppCommands: Commands {
    let model: AppModel
    @Environment(\.openWindow) private var openWindow

    var body: some Commands {
        CommandGroup(after: .appInfo) {
            if model.updates.isAvailable {
                Button("Check for Updates…") { model.updates.checkForUpdates() }
                    .disabled(!model.updates.canCheck)
            }
        }
        CommandGroup(replacing: .help) {
            Link("Amadeus DMX Help", destination: HelpLinks.documentation)
            Link("Mac Setup Guide", destination: HelpLinks.setupGuide)
            Divider()
            Button("What's New in Amadeus DMX") { model.showWhatsNew(); openWindow(id: "whatsnew") }
            Button("Send Feedback…") { openWindow(id: "feedback") }
            Link("All Release Notes", destination: HelpLinks.releaseNotes)
        }
        CommandGroup(after: .newItem) {
            Button("New Empty Set…") { model.section = .set; model.askEmptySet = true }
                .disabled(model.workspace == nil)
            Button("New Set with the Assistant…") { openWindow(id: "wizard") }
                .keyboardShortcut("n", modifiers: [.command, .shift])
            Button("New Rig…") { model.section = .rig; model.showNewRig = true }
                .keyboardShortcut("n", modifiers: [.command, .option])
                .disabled(model.workspace == nil)
        }
        CommandMenu("Show") {
            Button(model.engineRunning ? "Stop Show" : "Start Live Show") {
                if model.engineRunning { model.stopShow() } else { model.takeEdited(); model.startLive() }
            }
            .keyboardShortcut("r", modifiers: .command)
            .disabled(model.workspace == nil)
            Button("Play a Track…") { PlayPanel.choose(model) }
                .keyboardShortcut("o", modifiers: .command)
                .disabled(model.workspace == nil || model.engineRunning)
            Button("Play a Track as Timecode Show…") { PlayPanel.choose(model, as: .timecode) }
                .keyboardShortcut("o", modifiers: [.command, .option])
                .disabled(model.workspace == nil || model.engineRunning)
            Divider()
            Button("DMX Output") { model.section = .dmx }
                .keyboardShortcut("d", modifiers: [.command, .shift])
                .disabled(model.workspace == nil)
            Button("LED Wall Output…") { openWindow(id: "walloutput") }
                .keyboardShortcut("l", modifiers: [.command, .shift])
            Divider()
            Picker("Mode", selection: Binding(get: { model.mode }, set: { model.setMode($0) })) {
                ForEach(ShowMode.allCases) { m in Label(m.title, systemImage: m.symbol).tag(m) }
            }
            .pickerStyle(.inline)
        }
        CommandGroup(after: .sidebar) {
            ForEach(Array(Section.allCases.enumerated()), id: \.element) { i, s in
                Button(s.title) { model.section = s }
                    .keyboardShortcut(KeyEquivalent(Character(String(i + 1))), modifiers: .command)
            }
            Button("Edit Rig Layout") { model.editLayout() }
                .keyboardShortcut("e", modifiers: .command)
            Divider()
            Button(model.showInspector ? "Hide Night Panel" : "Show Night Panel") { model.showInspector.toggle() }
                .keyboardShortcut("i", modifiers: [.command, .option])
            Button(model.cleanStage ? "Leave Clean Stage" : "Clean Stage for Recording") {
                if !model.cleanStage { model.section = .show }
                model.cleanStage.toggle()
            }
            .keyboardShortcut("c", modifiers: [.command, .control])
        }
    }
}

/// Open panel for "Play a Track…" (and "… as Timecode Show").
@MainActor
enum PlayPanel {
    static func choose(_ model: AppModel, as program: PlayProgram? = nil) {
        let p = NSOpenPanel()
        p.allowedContentTypes = [.audio]
        p.message = switch program {
        case .timecode: "Choose a track to play as a timecode show, from now on (written for this set and rig the first time: a minute or so)"
        default: "Choose a track to play with the lights"
        }
        p.prompt = "Play"
        model.takeEdited()   // the set and rig being edited, as the message says
        if p.runModal() == .OK, let url = p.url { model.play(url, as: program) }
    }
}
