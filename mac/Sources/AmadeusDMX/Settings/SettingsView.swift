// Settings (⌘,): the engine folder, the AI key, the DJ software integrations, the look of the stage.
import AmadeusKit
import SwiftUI

/// The same settings in the Settings window (⌘,) and on the main window's Settings page.
struct SettingsView: View {
    @Environment(AppModel.self) private var model
    var page = false

    var body: some View {
        if page {
            tabs.frame(maxWidth: 680).frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .top).padding()
        } else {
            tabs.frame(width: 560).scenePadding()
        }
    }

    @State private var tab = UserDefaults.standard.string(forKey: "settingsTab") ?? "general"  // -settingsTab director (screenshots)

    /// Another page asked for a tab (the import's "Open Settings…": the OpenAI key).
    private func showAsked() {
        guard let t = model.settingsTab else { return }
        tab = t
        model.settingsTab = nil
    }

    private var tabs: some View {
        TabView(selection: $tab) {
            Tab("General", systemImage: "gearshape", value: "general") { GeneralSettings() }
            Tab("Director", systemImage: "wand.and.stars", value: "director") { DirectorSettings() }
            Tab("Integrations", systemImage: "dot.radiowaves.left.and.right", value: "integrations") { IntegrationSettings() }
        }
        .onAppear(perform: showAsked)
        .onChange(of: model.settingsTab) { showAsked() }
    }
}

struct GeneralSettings: View {
    @Environment(AppModel.self) private var model
    @State private var error: String?

    var body: some View {
        @Bindable var model = model
        Form {
            SwiftUI.Section {
                LabeledContent("Engine") {
                    VStack(alignment: .trailing, spacing: 4) {
                        Text(model.workspace.map { $0.isBuiltIn ? "Built into the app" : $0.root.path } ?? "Not set")
                            .font(.callout).foregroundStyle(.secondary)
                            .lineLimit(1).truncationMode(.middle)
                        HStack {
                            if Workspace.builtIn != nil, model.workspace?.isBuiltIn != true {
                                Button("Use Built-in") { model.useBuiltInWorkspace(); error = nil }
                            }
                            Button("Choose Folder…") { choose() }
                        }
                    }
                }
                if let ws = model.workspace, ws.isBuiltIn {
                    LabeledContent("Your data") {
                        Button("Show in Finder") { NSWorkspace.shared.activateFileViewerSelecting([ws.data]) }
                    }
                }
                if let error { Text(error).foregroundStyle(.red).font(.callout) }
            } footer: {
                if model.workspace?.isBuiltIn == true {
                    Text("Your sets, rigs and fixtures are kept apart from the app, so an update never touches them. A development checkout (with its .venv) can be chosen instead.")
                } else {
                    Text("The Amadeus DMX folder with its Python environment (.venv). The web UI uses the same folder, sets and fixtures.")
                }
            }
            PacksSection()
            UpdatesSection()
            FlashLimitSection()
            SwiftUI.Section {
                Picker("Mode", selection: Binding(get: { model.mode }, set: { model.setMode($0) })) {
                    ForEach(ShowMode.allCases) { m in Text(m.title).tag(m) }
                }
            } footer: {
                Text(model.mode.detail + " Perform Only keeps the computer free for the lights at a gig.")
            }
        }
        .formStyle(.grouped)
    }

    private func choose() {
        let p = NSOpenPanel()
        p.canChooseDirectories = true
        p.canChooseFiles = false
        p.message = "Choose the Amadeus DMX engine folder"
        if p.runModal() == .OK, let url = p.url {
            error = model.useWorkspace(url) ? nil : "That folder has no engine (amadeus/ and .venv/bin/python)."
        }
    }
}

/// The flash limit (AmadeusKit/FlashLimit.swift): off by default, the show strobes as it needs to; on, no light
/// flashes faster than the limit, for an audience that needs it.
struct FlashLimitSection: View {
    @Environment(AppModel.self) private var model
    @State private var on = false
    @State private var hz = Workspace.flashLimitDefault

    var body: some View {
        SwiftUI.Section {
            Toggle(isOn: Binding(get: { on }, set: { on = $0; save() })) {
                Text("Limit flashes")
                Text("No light flashes faster than this. Off, the show strobes like an operator would: 1/16 and 1/32 notes at the top of a build on the fixtures' own strobe channels, and gentle colour strobes now and then.")
            }
            .disabled(model.workspace == nil)
            if on {
                LabeledContent("At most") {
                    Stepper(value: Binding(get: { hz }, set: { hz = $0; save() }), in: Workspace.flashLimitRange, step: 1) {
                        Text("\(Int(hz)) flashes a second")
                    }
                }
            }
        } header: {
            Text("Strobe")
        } footer: {
            Text("4 a second is the stage guideline for flashing light, 3 the stricter one for photosensitive epilepsy. Strobe-free sets never flash at all. Warn your audience about strobe effects either way. Takes effect at the next track.")
        }
        .onAppear {
            if let ws = model.workspace { (on, hz) = ws.flashLimit() }
        }
    }

    private func save() { model.workspace?.setFlashLimit(on: on, hz: hz) }
}

/// Updates (Sparkle, App/Updates.swift): whether to check and install by itself, and checking now.
struct UpdatesSection: View {
    @Environment(AppModel.self) private var model

    var body: some View {
        let updates = model.updates
        SwiftUI.Section {
            if updates.isAvailable {
                UpdateToggles(updates: updates)
                UpdateStatusView(updates: updates, appName: "Amadeus DMX", whenIdle: "when the show stops")
            } else {
                LabeledContent("Amadeus DMX \(updates.version)") {
                    Text("A development build: it updates with the code, not by itself.").foregroundStyle(.secondary)
                }
            }
        } header: {
            Text("Updates")
        } footer: {
            if updates.isAvailable { Text(UpdateToggles.rules) }
        }
    }
}

/// Whether to check and install by itself (Settings › General and the sidebar's version line).
struct UpdateToggles: View {
    let updates: Updates
    @State private var checks = false
    @State private var installs = false

    static let rules = "Never during a show: no check while the lights run, and an update you install then waits until the show stops. One downloaded by itself is installed when you quit. Your sets, rigs and packs stay as they are."

    var body: some View {
        Toggle("Check for updates automatically", isOn: Binding(get: { checks }, set: {
            updates.checksAutomatically = $0; checks = $0
        }))
        Toggle("Download and install updates by themselves", isOn: Binding(get: { installs }, set: {
            updates.installsAutomatically = $0; installs = $0
        }))
        .disabled(!checks)
        .onAppear {
            checks = updates.checksAutomatically
            installs = updates.installsAutomatically
        }
    }
}

/// The optional packs (amadeus/cli/packs.py): what each adds, and installing it.
struct PacksSection: View {
    @Environment(AppModel.self) private var model
    @State private var confirm: PackInfo?

    var body: some View {
        SwiftUI.Section {
            if model.missingGenrePack != nil {
                Label("Genre recognition isn't installed: Amadeus can't tell what kind of music plays. Install it below, or Instrument analysis, which includes it.",
                      systemImage: "exclamationmark.triangle")
                    .foregroundStyle(.orange)
                    .fixedSize(horizontal: false, vertical: true)
            }
            ForEach(model.packs ?? []) { pack in
                VStack(alignment: .leading, spacing: 6) {
                    HStack {
                        Text(pack.title)
                        if pack.name == "genre", !pack.installed {
                            Text("Recommended").font(.caption.weight(.semibold)).foregroundStyle(.white)
                                .padding(.horizontal, 6).padding(.vertical, 2).background(.orange, in: .capsule)
                        }
                        Spacer()
                        if pack.installed {
                            Label("Installed", systemImage: "checkmark.circle.fill").foregroundStyle(.green)
                        } else if model.packInstalling == pack.name {
                            ProgressView().controlSize(.small)
                        } else {
                            Button("Install (\(pack.size))") { confirm = pack }.disabled(model.packInstalling != nil)
                        }
                    }
                    Text(pack.about).font(.callout).foregroundStyle(.secondary)
                    if model.packInstalling == pack.name {
                        Text(model.packInstall.lastLine).font(.caption.monospaced()).foregroundStyle(.secondary)
                            .lineLimit(1).truncationMode(.middle)
                    }
                    if model.packFailed == pack.name {
                        Text("Not installed: \(model.packInstall.failure)")
                            .font(.callout).foregroundStyle(.red)
                    }
                }
                .padding(.vertical, 2)
            }
        } header: {
            Text("Optional packs")
        } footer: {
            Text("Downloaded from the internet when you install them, then they work offline. They take effect at the next show.")
        }
        .task(id: model.workspace) { await model.refreshPacks() }
        .confirmsPack($confirm)
    }
}

extension View {
    /// "Install …?", with what the pack's note says (its license), then the install.
    func confirmsPack(_ pack: Binding<PackInfo?>) -> some View { modifier(PackConfirmation(confirm: pack)) }
}

private struct PackConfirmation: ViewModifier {
    @Environment(AppModel.self) private var model
    @Binding var confirm: PackInfo?

    func body(content: Content) -> some View {
        content.confirmationDialog("Install \(confirm?.title ?? "")?", isPresented: Binding(get: { confirm != nil }, set: { if !$0 { confirm = nil } }),
                                   presenting: confirm) { pack in
            Button("Install (\(pack.size))") { Task { await model.installPack(pack.name) } }
            Button("Cancel", role: .cancel) {}
        } message: { pack in
            Text(pack.note.isEmpty ? pack.about : pack.note)
        }
    }
}

struct DirectorSettings: View {
    var body: some View {
        Form {
            DirectorChoiceSection()
            SwiftUI.Section {
                OpenAIKeyView()
            } header: {
                Text("AI Director: OpenAI API key")
            } footer: {
                Text("With a key, the AI director (OpenAI) decides the show; without one, the rule-based director does. Your key is kept in your Keychain and handed to the engine when it starts, never written to a file, and only sent to OpenAI.")
            }
            AstraSection()
        }
        .formStyle(.grouped)
    }
}

/// The Astra experiment, off by default: GPT-6.3 Astra hears the song and directs its show (amadeus/director/astra.py,
/// amadeus/timecode/reading.py).
struct AstraSection: View {
    @Environment(AppModel.self) private var model
    @State private var shows = false

    var body: some View {
        SwiftUI.Section {
            Toggle(isOn: Binding(get: { shows }, set: { shows = $0; model.workspace?.setIntegrationSetting("astra", "shows", $0) })) {
                Text("Let GPT-6.3 Astra direct the shows")
                Text("It listens to the whole song, cuts it into its own phrases and designs the show for them: every normal show, instead of the set's decision model, and every timecode show. Amadeus' own show plays until it is ready.")
            }
            .disabled(model.workspace == nil)
            if shows, KeySource.current(model.workspace) == .none {
                Label("Needs an OpenAI API key: enter one above.", systemImage: "exclamationmark.triangle")
                    .font(.callout).foregroundStyle(.orange)
            }
            AstraCosts()
        } header: {
            Text("Experiment")
        } footer: {
            Text("Off by default. The whole recording of every track, up to 20 minutes, is sent to OpenAI, without its title. Takes effect at the next track.")
        }
        .onAppear {
            shows = model.workspace?.integrationSetting("astra", "shows") ?? false
        }
    }
}

/// What the Astra experiment costs, before it is switched on: OpenAI bills the user's own key, song by song.
struct AstraCosts: View {
    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Label("This costs money for every new song", systemImage: "dollarsign.circle.fill")
                .font(.headline)
            VStack(spacing: 6) {
                row("Normal show, per song", "$0.15 – $0.25")
                row("Timecode show, per song", "$0.25 – $0.70")
                Divider()
                row("For example: a night of 50 new songs, normal shows", "$7.50 – $12.50")
            }
            VStack(alignment: .leading, spacing: 4) {
                point("OpenAI charges this to your own API key. The amounts are estimates; long songs cost the most.")
                point("Loading a new song on a deck is enough to be charged, even if you don't play it.")
                point("Each show is paid once. After that it is saved and plays for free.")
                point("A normal and a timecode show of the same song are paid separately. A rig with other kinds of lights can mean paying again for a normal show.")
            }
            .font(.callout).foregroundStyle(.secondary)
        }
        .padding(.vertical, 4)
    }

    private func row(_ what: LocalizedStringKey, _ price: String) -> some View {
        HStack(alignment: .firstTextBaseline) {
            Text(what)
            Spacer(minLength: 12)
            Text(verbatim: price).font(.title3.weight(.semibold)).monospacedDigit().fixedSize()
        }
        .accessibilityElement(children: .combine)
    }

    private func point(_ text: LocalizedStringKey) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: 6) {
            Text(verbatim: "•").accessibilityHidden(true)
            Text(text).fixedSize(horizontal: false, vertical: true)
        }
    }
}

/// What each DJ software integration needs or may do: one section per DJ software.
struct IntegrationSettings: View {
    var body: some View {
        Form {
            VirtualDJSection()
            StreamedSection()
            AssistantSection()
        }
        .formStyle(.grouped)
    }
}

/// Streamed tracks (Spotify in djay Pro and VirtualDJ, here or on a DJ laptop through Amadeus Link): a copy of the
/// same recording, downloaded to analyse it (amadeus/show/sources/streamed.py). One switch for all, off by default.
struct StreamedSection: View {
    @Environment(AppModel.self) private var model
    @State private var on = false
    @State private var confirming = false

    var body: some View {
        SwiftUI.Section {
            Toggle(isOn: Binding(get: { on }, set: { new in
                if new { confirming = true } else { save(false) }
            })) {
                Text("Light streamed tracks")
                Text("Spotify tracks in djay Pro and VirtualDJ have no file to analyse. When one is loaded on a deck (on this Mac, or on a DJ laptop through Amadeus Link), a copy of the same recording is downloaded from YouTube (yt-dlp, once per track) and analysed. The audience still hears the DJ software's own stream. Needs an internet connection during the show.")
            }
            .disabled(model.workspace == nil)
            if on, model.workspace?.hasPythonPackage("yt_dlp") == false {
                Label("yt-dlp isn't installed: install Streamed tracks under General › Optional packs", systemImage: "exclamationmark.triangle")
                    .font(.callout).foregroundStyle(.orange)
            }
        } header: {
            Text("Streamed tracks")
        } footer: {
            Text("Off by default. Downloading from YouTube goes against YouTube's terms of service and may not be allowed by copyright law where you are. Only switch this on for music you may copy; you are responsible for that choice. Needs an internet connection: a track is fetched when it is loaded on a deck (a few seconds); offline, streamed tracks stay dark, while tracks fetched before still light. Copies stay on this Mac (the engine's .cache/streamed) and are used only to analyse the track. Takes effect at the next live show.")
        }
        .onAppear {
            on = (model.workspace?.integrationSetting("streamed", "on") ?? false)
                || (model.workspace?.integrationSetting("djay", "streamed") ?? false)  // the switch as djay's own, from before
        }
        .confirmationDialog("Download copies of streamed tracks?", isPresented: $confirming) {
            Button("Switch On") { save(true) }
            Button("Cancel", role: .cancel) {}
        } message: {
            Text("Each Spotify track you load in djay Pro or VirtualDJ is downloaded from YouTube to analyse it. That goes against YouTube's terms of service and may not be allowed where you are. Only use it for music you may copy.")
        }
    }

    private func save(_ value: Bool) {
        model.workspace?.setIntegrationSetting("streamed", "on", value)
        if !value { model.workspace?.setIntegrationSetting("djay", "streamed", false) }  // off means off, also the old one
        on = value
    }
}

/// Your own AI assistant (amadeus mcp, docs/ai-assistants.md): Claude Desktop starts the engine's assistant server and
/// can then make and change your sets and rigs. Off until switched on; the engine writes Claude's config.
struct AssistantSection: View {
    @Environment(AppModel.self) private var model
    /// The switch as shown: it moves at once (the engine writes Claude's config meanwhile), then follows the config.
    @State private var on = false
    @State private var busy = false

    var body: some View {
        let status = model.claudeDesktop
        SwiftUI.Section {
            Toggle(isOn: Binding(get: { on }, set: { new in
                guard !busy else { return }
                on = new
                busy = true
                Task {
                    await model.setClaudeDesktop(new)
                    on = model.claudeDesktop?.on ?? false
                    busy = false
                }
            })) {
                Text("Claude Desktop can work on your sets and rigs")
                Text("Ask Claude to make a rig for a venue from its PDFs, add fixtures, mount them or check what is unfinished. It uses your own Claude subscription.")
            }
            .disabled(status == nil || status?.installed == false && !on)
            if let status {
                if !status.problem.isEmpty {
                    Label(status.problem, systemImage: "exclamationmark.triangle").font(.callout).foregroundStyle(.orange)
                } else if !status.installed {
                    Label("Claude Desktop isn't installed (or hasn't been opened yet).", systemImage: "info.circle")
                        .font(.callout).foregroundStyle(.secondary)
                } else if status.on {
                    Label("Restart Claude Desktop to pick this up. In a new chat, amadeus-dmx is under the tools button.",
                          systemImage: "checkmark.circle").font(.callout).foregroundStyle(.secondary)
                }
            }
            HStack {
                Spacer()
                Link("Other assistants (Claude Code, Codex)…", destination: HelpLinks.assistants).font(.callout)
            }
        } header: {
            Text("Your AI assistant")
        } footer: {
            Text("Everything it saves is checked as in the app, and before each change your sets and rigs are copied aside: ask it to undo. It can't delete sets or rigs, switch lights on or change a show that is running. An open rig editor shows its changes, or asks first when you have unsaved changes there.")
        }
        .onChange(of: model.claudeDesktop) { if !busy { on = model.claudeDesktop?.on ?? false } }
        .task(id: model.workspace) {  // while it shows: Claude's config can change elsewhere (Claude, another app)
            while !Task.isCancelled {
                if !busy { await model.refreshClaudeDesktop() }
                on = busy ? on : model.claudeDesktop?.on ?? false
                try? await Task.sleep(for: .seconds(5))
            }
        }
    }
}

struct VirtualDJSection: View {
    @Environment(AppModel.self) private var model
    @State private var message = ""
    @State private var installed = VirtualDJPlugin.Status.notInstalled

    var body: some View {
        let bundled = model.workspace?.pluginBundle
        SwiftUI.Section {
            LabeledContent("AmadeusLink plugin") {
                Text(installedText).foregroundStyle(installed == .outdated ? .orange : .secondary)
            }
            HStack {
                Spacer()
                if !message.isEmpty { Text(message).foregroundStyle(.secondary) }
                Button(installed == .outdated ? "Update Plugin" : "Install Plugin") { install(bundled) }
                    .disabled(!(FileManager.default.fileExists(atPath: bundled?.path ?? "")) || installed == .upToDate)
            }
        } header: {
            Text("VirtualDJ")
        } footer: {
            Text("In VirtualDJ, add AmadeusLink as master effect. It sends every deck's position, tempo and volume to the engine (UDP 9123). Restart VirtualDJ after installing. On a separate DJ laptop, Amadeus Link installs it.")
        }
        .onAppear { installed = VirtualDJPlugin.status(comparedTo: bundled) }
    }

    private var installedText: String {
        switch installed {
        case .notInstalled: "Not installed"
        case .upToDate: "Installed"
        case .outdated: "An update is ready"
        }
    }

    private func install(_ bundled: URL?) {
        guard let bundled else { return }
        do {
            try VirtualDJPlugin.install(from: bundled)
            message = "Installed. Restart VirtualDJ."
        } catch {
            message = error.localizedDescription
        }
        installed = VirtualDJPlugin.status(comparedTo: bundled)
    }
}
