// The app's state: where the engine is, the show engine and the setup service, the live feed, the sets.
import AppKit
import AmadeusKit
import Foundation
import Observation
import Security

@MainActor
@Observable
final class AppModel {
    var workspace: Workspace?
    let engine = EngineProcess(name: "show")
    /// What the show costs the computer: the light engine against the 3D stage.
    let power = PowerMeter()
    let setup = EngineProcess(name: "setup")
    /// Installs an optional pack (Settings › General).
    let packInstall = EngineProcess(name: "packs")
    /// The optional packs and whether they're there (nil: not read yet), the one being installed, and the last that
    /// failed: Settings › General and the Show page's prompt share them.
    var packs: [PackInfo]?
    var packInstalling: String?
    var packFailed: String?
    /// "Not Now" on the prompt for Genre recognition: until the app starts again.
    var genrePackLater = false
    /// Updates (Sparkle; a release build only).
    let updates = Updates()
    let feed = LiveFeed()
    /// The LED wall's picture on a display (the HDMI into the LED processor), or in a window.
    let wallOutput = WallOutputController()
    let api = SetupAPI(port: 8181)

    var section: Section = .show
    /// The sidebar's selection (a List wants an optional; nothing selected keeps the page).
    var sidebarSelection: Section? {
        get { section }
        set { if let v = newValue { section = v } }
    }
    /// Your gear (fixtures and patch) and the venues (trusses, stage) it can hang on. A show runs with one of each.
    var sets: [SetSummary] = []
    var rigs: [RigSummary] = []
    var selectedSet: String = "" { didSet { if selectedSet != oldValue { selectionChanged() } } }
    var selectedRig: String = "" { didSet { if selectedRig != oldValue { selectionChanged() } } }
    /// The DMX Output page: it outlives the page, so what you haven't saved is still there when you come back.
    let dmx = DMXModel()
    /// The Test Bench page: its lights and how you set them are still there when you come back.
    let bench = BenchModel()
    /// The set the DMX Output page shows, when you chose one there or came from the Sets page ("": the show's set).
    var dmxSet = ""
    var dmxSetName: String { sets.contains { $0.name == dmxSet } ? dmxSet : selectedSet }
    /// The set whose lights are on the bench ("": the one the Sets page shows).
    var benchSet = ""
    var benchSetName: String {
        for n in [benchSet, editingSet] where sets.contains(where: { $0.name == n }) { return n }
        return selectedSet
    }
    /// The set on the rig, in words: "showcase on club".
    var showLabel: String { selectedSet.isEmpty ? "No Set" : "\(selectedSet) on \(selectedRig)" }
    /// Sheets: a new rig (from a template), and "mount the set on this rig?" when it isn't yet.
    var showNewRig = false
    /// A set and rig built from a venue's documents (MVR, patch sheets, PDFs read with AI).
    var showImport = false
    /// Fixtures the rig editor selects when it opens next (a line of an import's report).
    var pendingRigSelection: [String]?
    /// The Settings tab to show when Settings opens next (e.g. "director": the OpenAI key).
    var settingsTab: String?
    /// Goes up whenever sets or rigs were (re)read: views showing a file reload it.
    var configVersion = 0
    var mountPrompt: (rig: String, set: String)?
    /// The Sets page edits this set (it has nothing to do with the show's choice).
    var editingSet = ""
    var askEmptySet = false       // New Empty Set…: the Sets page asks for its name
    var openAddFixtures = false   // the Sets page opens Add Fixtures (a set just made without fixtures)
    /// The Rigs page edits this rig, and the set placed on it whose placement is shown ("": the rig alone).
    /// Opening a rig shows a set on it (rigSetDefault), not the bare rig: that is what you came to see.
    var editingRig = "" { didSet { if editingRig != oldValue { editingRigSet = rigSetDefault(editingRig) } } }
    var editingRigSet = "" {
        didSet {
            guard !editingRig.isEmpty, editingRigSet != oldValue else { return }
            var chosen = UserDefaults.standard.dictionary(forKey: "rigEditorSet") as? [String: String] ?? [:]
            chosen[editingRig] = editingRigSet
            UserDefaults.standard.set(chosen, forKey: "rigEditorSet")
        }
    }

    /// The set a rig opens with: the one last shown on it ("" too, when you chose the rig alone), else the show's
    /// set when it is on this rig, else the first one placed on it.
    func rigSetDefault(_ rig: String) -> String {
        let on = setsOn(rig)
        if let last = (UserDefaults.standard.dictionary(forKey: "rigEditorSet") as? [String: String])?[rig],
           last.isEmpty || on.contains(last) { return last }
        if on.contains(selectedSet) { return selectedSet }
        return on.first ?? ""
    }

    /// A set placed on a rig: what a show runs. Made on the Rigs page; the show picks one of these.
    struct Combination: Hashable, Identifiable {
        var rig: String
        var set: String
        var id: String { "\(set)@\(rig)" }
        var label: String { "\(set) on \(rig)" }
    }

    /// Every set placed on a rig (with or without fixtures mounted yet).
    var combinations: [Combination] {
        let names = Set(sets.map(\.name))
        return rigs.flatMap { r in r.mounted.keys.sorted().filter { names.contains($0) }.map { Combination(rig: r.name, set: $0) } }
    }

    /// The sets placed on a rig.
    func setsOn(_ rig: String) -> [String] { combinations.filter { $0.rig == rig }.map(\.set) }

    /// The rig the set being edited hangs on: the show's rig when it is placed there, else the first rig it is placed
    /// on (else the show's). A light test, check or calibration must use it: on a rig where the set isn't placed its
    /// fixtures don't take part, so they can't be found.
    var editingSetRig: String {
        setsOn(selectedRig).contains(editingSet) ? selectedRig
            : combinations.first { $0.set == editingSet }?.rig ?? selectedRig
    }

    /// The set on the rig the page in front edits, when it isn't the show's own choice: what Start plays. The Rigs
    /// page: its rig with the set shown on it; the Sets page: its set on the show's rig when it hangs there, else on
    /// the first rig it is placed on. Nil elsewhere, or when it is the show's choice already.
    var editedShow: Combination? {
        let c: Combination?
        switch section {
        case .rig where !editingRig.isEmpty && !editingRigSet.isEmpty:
            c = Combination(rig: editingRig, set: editingRigSet)
        case .set where !editingSet.isEmpty:
            let rig = setsOn(selectedRig).contains(editingSet) ? selectedRig : combinations.first { $0.set == editingSet }?.rig
            c = rig.map { Combination(rig: $0, set: editingSet) }
        default:
            c = nil
        }
        guard let c, c.rig != selectedRig || c.set != selectedSet else { return nil }
        return c
    }

    /// Start plays what is being edited: it becomes the show's choice.
    func takeEdited() {
        if let c = editedShow { chooseShow(c) }
    }

    /// The show runs this combination.
    func chooseShow(_ c: Combination) {
        guard !engineRunning else { return }
        selectedRig = c.rig
        selectedSet = c.set
    }

    /// Puts a set on a rig (a new combination), auto-mounting its fixtures or leaving them to place by hand.
    func placeSet(_ set: String, on rig: String, auto: Bool) async throws {
        guard await ensureSetupService() else { throw SetupAPIError.notRunning }
        try await api.placeSet(set, on: rig, auto: auto)
        reloadSets()
        editingRigSet = set
    }

    /// Takes a set off a rig (its placements there are forgotten).
    func unplaceSet(_ set: String, from rig: String) async throws {
        guard await ensureSetupService() else { throw SetupAPIError.notRunning }
        try await api.unplaceSet(set, from: rig)
        if editingRigSet == set { editingRigSet = "" }
        reloadSets()
    }
    /// Visualise / Perform / both (-showMode perform). Perform ↔ both switches live; DMX on/off restarts the show.
    var mode: ShowMode = .both {
        didSet {
            UserDefaults.standard.set(mode.rawValue, forKey: "showMode")
            updateFeedLite()
        }
    }
    var sendArtNet: Bool { mode.sendsDMX }
    /// Status frames only while nothing draws the show (Perform mode, no LED wall output): the wall needs full frames.
    private func updateFeedLite() { feed.lite = !mode.renders3D && !wallOutput.settings.on }
    /// A mode change that needs the running show restarted, waiting for the operator's OK.
    var pendingMode: ShowMode?
    @ObservationIgnored private var runningWithDMX = false
    @ObservationIgnored private var remoteCode: String?
    /// The side column of the show: the night (the show arc's controls) and, as a second tab, the director's
    /// reasoning phrase by phrase (the moment itself is on the track card; its Why opens the Director tab).
    var showInspector = true
    var sideTab: SideTab = .night
    enum SideTab: String { case night, director }
    /// Clean Stage (for screen recordings): the stage alone in the window, no sidebar, toolbar, cards or inspector,
    /// Show Cam filming. View ▸ Clean Stage (⌃⌘C) or Escape to leave it.
    var cleanStage = false

    /// The brightness limiter (Workspace.limiterLevel): a ceiling on every light while testing and setting up.
    /// 1 is off. The app starts at 100 %: a limiter left on from the afternoon's setup never dims the night's show.
    private(set) var limiter: Double = 1
    var limiterOn: Bool { limiter < 0.995 }

    func setLimiter(_ level: Double) {
        let v = min(max(level, Workspace.limiterMinimum), 1)
        limiter = v
        workspace?.setLimiterLevel(v)
    }

    /// Follows a change made elsewhere (the web setup page) while the app runs.
    private func watchLimiter() {
        Task { [weak self] in
            while true {
                try? await Task.sleep(for: .seconds(2))
                guard let self else { return }
                if let ws = self.workspace {
                    let v = ws.limiterLevel()
                    if abs(v - self.limiter) > 0.001 { self.limiter = v }
                }
            }
        }
    }

    /// Follows changes to the sets and rigs made outside the app (the web setup page, the command line, your AI
    /// assistant through `amadeus mcp`): they are read again, and an open rig editor reloads (RigEditorModel).
    private func watchConfig() {
        configStamp = workspace?.configStamp() ?? ""
        Task { [weak self] in
            while true {
                try? await Task.sleep(for: .seconds(1))
                guard let self else { return }
                guard let stamp = self.workspace?.configStamp(), stamp != self.configStamp else { continue }
                self.configStamp = stamp
                self.reloadSets()
            }
        }
    }

    /// Claude Desktop and the assistant server (Settings › Integrations): nil until read.
    var claudeDesktop: ClaudeDesktopStatus?

    /// Reads whether Claude Desktop starts the assistant server; when it does with an engine somewhere else (the
    /// app moved, an update, another engine folder chosen), it is pointed at this one again.
    func refreshClaudeDesktop() async {
        guard let ws = workspace else { claudeDesktop = nil; return }
        var s = await ws.claudeDesktop()
        if let now = s, now.on, !now.current, now.problem.isEmpty { s = await ws.claudeDesktop("on") ?? s }
        claudeDesktop = s
    }

    func setClaudeDesktop(_ on: Bool) async {
        guard let ws = workspace else { return }
        claudeDesktop = await ws.claudeDesktop(on ? "on" : "off") ?? claudeDesktop
    }

    /// Open the rig editor.
    func editLayout() {
        section = .rig
    }
    var showZones = UserDefaults.standard.bool(forKey: "showZones")   // -showZones YES
    /// Opens the main window again (set by the window): closing it during a show asks to quit, and Cancel keeps
    /// the show and brings its window back.
    @ObservationIgnored var reopenMain: (() -> Void)?

    // MARK: What's New (Main/WhatsNewView.swift)

    /// release-notes/whats-new.md as this version ships it (nil in a build without it).
    @ObservationIgnored let releaseNotes = ReleaseNotes.bundled()
    /// What the What's New window shows: the news at launch, or everything up to this version from the Help menu.
    var whatsNewShown: [ReleaseNotes.Release] = []
    /// The window comes up by itself at launch (MainView): the first start after an update with notes for the Mac.
    @ObservationIgnored private(set) var whatsNewAtLaunch = false

    func showWhatsNew() { whatsNewShown = releaseNotes?.upTo(updates.version) ?? [] }
    var playingFile: URL?
    /// How the track that plays was asked to be played: nil as remembered for the song, else switched to a timecode
    /// show or off it, which is remembered for that song alone (a live show: the button on its deck).
    var playingAs: PlayProgram?
    /// It plays as a timecode show, or its show is being written.
    var playsTimecode: Bool { playingAs == .timecode || (playingAs == nil && (timecodeLine != nil || feed.hello?.program == "timecode")) }
    /// The engine's last word on the timecode show of the track that plays: the step it is writing, or that it was
    /// written and saved, or played from the saved one (nil: none yet).
    var timecodeLine: String?
    /// …said for the now-playing card.
    var timecodeNote: String? {
        guard playsTimecode, let line = timecodeLine else { return nil }
        if let r = line.range(of: #"\(\d/\d\): .*"#, options: .regularExpression) {  // "(2/4): casting the rig"
            return "Writing the timecode show for this set and rig \(line[r])…"
        }
        if line.contains(".astra.timecode.json") { return "Written by GPT-6.3 Astra for this set and rig, and saved" }
        if line.contains("written and saved") { return "Written and saved for this set and rig: it plays from the saved show next time" }
        if line.contains("playing the saved show") { return "Playing the saved show, written earlier for this set and rig" }
        return nil
    }
    var setupReady = false
    /// Counts the changes of a set's decision model: the toolbar's menu and the Settings page both show it.
    private(set) var directorChanges = 0

    func setDirector(_ value: String) async throws {
        try await api.setDirector(value, rig: selectedRig, set: selectedSet)
        directorChanges += 1
    }

    /// What the setup service found out about the key in use (it holds the current key), see `aiKeyWarning`.
    var aiKeyChecked: String?
    /// OpenAI refuses the key: the warning. The running show has the last word, it may hold an older key.
    var aiKeyWarning: String? { feed.aiKey ?? aiKeyChecked }

    @ObservationIgnored private var setupStartedAt: Date?
    @ObservationIgnored private var configStamp = ""
    @ObservationIgnored private var previewCache: (key: String, input: StageInput)?

    /// Settings saved before the rename to Amadeus DMX (another bundle id): copied once, where not set here.
    private static func adoptOldSettings() {
        let d = UserDefaults.standard
        guard !d.bool(forKey: "adoptedOldSettings") else { return }
        for (k, v) in d.persistentDomain(forName: "io.github.decisivelightning.app") ?? [:] where d.object(forKey: k) == nil {
            d.set(v, forKey: k)
        }
        d.set(true, forKey: "adoptedOldSettings")
    }

    init() {
        // nothing saved yet (here or under the old name): a first start, nothing is "new" to this person
        let isNewUser = (UserDefaults.standard.persistentDomain(forName: Bundle.main.bundleIdentifier ?? "")?.isEmpty ?? true)
            && UserDefaults.standard.persistentDomain(forName: "io.github.decisivelightning.app") == nil
        Self.adoptOldSettings()
        if let notes = releaseNotes {
            whatsNewShown = WhatsNewLaunch.releasesToShow(notes, version: updates.version, isNewUser: isNewUser)
            whatsNewAtLaunch = !whatsNewShown.isEmpty
        }
        updates.isBusy = { [weak self] in self?.engineRunning ?? false }
        engine.onLine = { [weak self] line in
            if line.contains("timecode show") { self?.timecodeLine = line.trimmingCharacters(in: .whitespaces) }
        }
        EngineProcess.stopLeftover(name: "show")
        EngineProcess.stopLeftover(name: "setup")
        workspace = Workspace.locate(saved: UserDefaults.standard.string(forKey: "engineRoot"))
        mode = UserDefaults.standard.string(forKey: "showMode").flatMap(ShowMode.init(rawValue:))
            ?? (UserDefaults.standard.object(forKey: "sendArtNet") as? Bool == false ? .visualise : .both)
        reloadSets()
        if let s = UserDefaults.standard.string(forKey: "section").flatMap(Section.init(rawValue:)) { section = s }  // -section rig
        if UserDefaults.standard.string(forKey: "section") == "sets" { section = .set }
        DispatchQueue.main.async { EditorSelfTest.runIfRequested(self) }  // -editorSelfTest SET (development)
        if let set = UserDefaults.standard.string(forKey: "editSet"), setsOn(editingRig).contains(set) {
            editingRigSet = set  // -editSet SET: the rig editor shows where that set hangs (screenshots)
        }
        if UserDefaults.standard.bool(forKey: "startLive") {  // -startLive YES: start the live show at launch
            DispatchQueue.main.async { self.startLive() }
        } else if let dj = UserDefaults.standard.string(forKey: "startDJ"),  // -startDJ NAME -djCode 1234
                  let code = UserDefaults.standard.string(forKey: "djCode") {
            DispatchQueue.main.async { self.startLive(dj: dj, code: code) }
        }
        // -play FILE [-playFrom SECONDS] [-timecode YES] (-lightshow YES: the timecode show, which replaced it)
        if let file = UserDefaults.standard.string(forKey: "play") {
            let from = UserDefaults.standard.double(forKey: "playFrom")
            let program: PlayProgram? = UserDefaults.standard.bool(forKey: "timecode")
                || UserDefaults.standard.bool(forKey: "lightshow") ? .timecode : nil
            DispatchQueue.main.async { self.play(URL(filePath: file), from: from, as: program) }
        }
        wallOutput.source = { [weak self] in
            guard let self else { return (nil, nil, false) }
            let hello = self.feed.state == .connected ? self.feed.hello : nil
            return (hello, self.feed.latestFullFrame, Date().timeIntervalSince(self.feed.latestFrameArrival) < 0.6)
        }
        wallOutput.onToggle = { [weak self] _ in self?.updateFeedLite() }
        updateFeedLite()
        feed.start()
        if let ws = workspace, ws.limiterLevel() < 1 { ws.setLimiterLevel(1) }
        watchLimiter()
        watchConfig()
        Task { await refreshClaudeDesktop() }
        // with a key the setup service asks OpenAI about it now: an expired key is news before the show, not during it
        if KeySource.current(workspace) != .none { Task { _ = await ensureSetupService() } }
    }

    var needsSetup: Bool { workspace == nil }

    func useWorkspace(_ url: URL) -> Bool {
        let ws = Workspace(root: url)
        guard ws.isValid else { return false }
        workspace = ws
        UserDefaults.standard.set(url.path, forKey: "engineRoot")
        reloadSets()
        Task { await refreshClaudeDesktop() }
        return true
    }

    /// Installs an optional pack; afterwards the engine runs with it (a release: the packs' environment).
    @discardableResult
    func installPack(_ name: String) async -> Bool {
        guard packInstalling == nil else { return false }
        packInstalling = name
        packFailed = nil
        let ok = await runPackInstall(name)
        packs = await workspace?.packs() ?? []
        packInstalling = nil
        if !ok { packFailed = name }
        return ok
    }

    func refreshPacks() async { packs = await workspace?.packs() ?? [] }

    /// Instrument analysis, while it isn't installed (the decks' grey instruments icon installs it).
    var missingInstrumentPack: PackInfo? { packs?.first { $0.name == "instruments" && !$0.installed } }

    /// Genre recognition, while it isn't installed: without it a track's genre is a guess, so the apps ask for it.
    var missingGenrePack: PackInfo? { packs?.first { $0.name == "genre" && !$0.installed } }

    private func runPackInstall(_ name: String) async -> Bool {
        guard let ws = workspace, !packInstall.isRunning else { return false }
        packInstall.clearLog()
        packInstall.start(ws, ["packs", "install", name], environment: engineEnvironment)
        while packInstall.isRunning { try? await Task.sleep(for: .milliseconds(250)) }
        if ws.isBuiltIn, let fresh = Workspace.builtIn { workspace = fresh }
        if setup.isRunning { setup.stop(); setupReady = false }  // started again when needed, with the new packages
        return packInstall.state == .stopped
    }

    /// Back to the engine inside the app (after a development folder was chosen).
    func useBuiltInWorkspace() {
        guard let ws = Workspace.builtIn else { return }
        workspace = ws
        UserDefaults.standard.removeObject(forKey: "engineRoot")
        reloadSets()
        Task { await refreshClaudeDesktop() }
    }

    /// Reads the sets and rigs again (after any change to them), and keeps a valid selection.
    func reloadSets() {
        guard let ws = workspace else { sets = []; rigs = []; return }
        ws.prepare()
        sets = ws.sets()
        rigs = ws.rigs()
        if selectedSet.isEmpty || !sets.contains(where: { $0.name == selectedSet }) {
            selectedSet = UserDefaults.standard.string(forKey: "lastSet").flatMap { n in sets.contains { $0.name == n } ? n : nil }
                ?? ws.activeSet ?? sets.first?.name ?? ""
        }
        if selectedRig.isEmpty || !rigs.contains(where: { $0.name == selectedRig }) {
            selectedRig = UserDefaults.standard.string(forKey: "lastRig").flatMap { n in rigs.contains { $0.name == n } ? n : nil }
                ?? ws.activeRig ?? rigs.first?.name ?? ""
        }
        // the show runs a combination made on the Rigs page (never a set and a rig that were never put together)
        if !combinations.contains(Combination(rig: selectedRig, set: selectedSet)), let c = combinations.first {
            selectedRig = c.rig
            selectedSet = c.set
        }
        if editingSet.isEmpty || !sets.contains(where: { $0.name == editingSet }) { editingSet = selectedSet }
        if editingRig.isEmpty || !rigs.contains(where: { $0.name == editingRig }) { editingRig = selectedRig }
        if !editingRigSet.isEmpty && !setsOn(editingRig).contains(editingRigSet) || editingRigSet.isEmpty {
            editingRigSet = rigSetDefault(editingRig)  // also once the rigs are read: a rig opens with a set on it
        }
        previewCache = nil
        configVersion += 1
    }

    private func selectionChanged() {
        previewCache = nil
        if !selectedSet.isEmpty { UserDefaults.standard.set(selectedSet, forKey: "lastSet") }
        if !selectedRig.isEmpty { UserDefaults.standard.set(selectedRig, forKey: "lastRig") }
    }

    var currentSet: SetSummary? { sets.first { $0.name == selectedSet } }
    var currentRig: RigSummary? { rigs.first { $0.name == selectedRig } }

    /// How much of the set hangs on the rig: (mounted, all).
    var mounted: (placed: Int, total: Int) {
        workspace?.mounted(rig: selectedRig, set: selectedSet) ?? (0, 0)
    }

    /// Picks the rig (and the set) for the show; offers to mount the set if it doesn't hang there yet.
    func choose(rig: String? = nil, set: String? = nil) {
        guard !engineRunning else { return }
        if let rig { selectedRig = rig }
        if let set { selectedSet = set }
    }

    /// Auto-mount the set's fixtures that aren't mounted on the rig yet (or all of them).
    func autoMount(rig: String, set: String, all: Bool = false) async throws {
        guard await ensureSetupService() else { throw SetupAPIError.notRunning }
        try await api.automount(rig: rig, set: set, all: all)
        reloadSets()
    }

    // MARK: show state

    var showState: ShowState {
        switch engine.state {
        case .failed(let why): return .failed(PlainFailure.text(why, dj: playingFile == nil ? djName : nil))
        case .starting: return .starting
        case .running:
            if playingFile != nil { return feed.state == .connected && feed.hello != nil ? .playing : .starting }
            return feed.decks.contains { $0.play } && feed.hello != nil ? .live : .waitingForDJ
        case .stopped:
            return feed.state == .connected && feed.hello != nil ? .attached : .stopped
        }
    }

    var engineRunning: Bool { engine.isRunning }

    let djs = LinkBrowser()
    /// The DJ laptop the show follows (Amadeus Link), when it isn't this Mac.
    private(set) var remoteDJ: String?
    /// The DJ software a live show on this Mac follows (from the engine's list; VirtualDJ unless chosen).
    private(set) var liveSource: DJSource?

    /// Who the show waits for or follows, for people: the DJ laptop, else the DJ software.
    var djName: String { remoteDJ ?? liveSource?.app ?? "VirtualDJ" }

    /// What to do while the show waits for the DJ software.
    var djWaiting: String {
        if let remoteDJ { return "Waiting for \(remoteDJ)…" }
        if !feed.decks.isEmpty { return "\(djName) is connected. Press play: the lights start with the music." }  // between songs: no setup steps
        return liveSource?.waiting ?? "Load a track in VirtualDJ with AmadeusLink as master effect."
    }

    /// The show's state for people: "Waiting for djay Pro" rather than a fixed name.
    var showTitle: String { showState == .waitingForDJ ? "Waiting for \(djName)" : showState.title }

    /// The DJ software Start (⌘R) follows: the last one chosen in the Start menu.
    var nextSourceName: String {
        workspace?.djSource(UserDefaults.standard.string(forKey: "djSource") ?? "vdj")?.app ?? "VirtualDJ"
    }

    /// Start live mode: the lights follow the DJ software on this Mac (VirtualDJ, Mixxx, …) or on a DJ laptop.
    func startLive(dj: String? = nil, code: String? = nil, source: String? = nil) {
        guard let ws = workspace, !selectedSet.isEmpty else { return }
        section = .show  // starting a show: watch it
        playingFile = nil
        remoteDJ = dj
        remoteCode = code
        if let source { UserDefaults.standard.set(source, forKey: "djSource") }
        liveSource = dj == nil ? ws.djSource(source ?? UserDefaults.standard.string(forKey: "djSource") ?? "vdj") : nil
        runningWithDMX = sendArtNet
        var args = ["live", "--set", selectedSet, "--rig", selectedRig, "--health", "30"]
        if let dj, let code { args += ["--remote", "dj:" + dj, "--code", code] }
        else if let source = source ?? UserDefaults.standard.string(forKey: "djSource"), source != "vdj" {
            args += ["--source", source]   // another DJ software on this Mac (the last one chosen in the Start menu)
        }
        if sendArtNet { args.insert("--artnet", at: 1) }
        engine.start(ws, args, environment: engineEnvironment, readyWhen: "Live mode", keepAwake: true)
    }

    /// Play a track with the engine itself (no VirtualDJ): to try a set or a look. `program`: as a timecode
    /// show or not, from now on for this song (nil: as remembered for it). A timecode show is written first if there is none for this set
    /// and rig yet (the engine says "Visualiser" once it is).
    func play(_ file: URL, from start: Double = 0, as program: PlayProgram? = nil) {
        guard let ws = workspace, !selectedSet.isEmpty else { return }
        section = .show  // starting a show: watch it
        playingFile = file
        playingAs = program
        timecodeLine = nil
        runningWithDMX = sendArtNet
        var args = ["play", file.path, "--set", selectedSet, "--rig", selectedRig]
        if let program { args += ["--timecode", program == .timecode ? "on" : "off"] }
        if sendArtNet { args.append("--artnet") }
        if start > 0 { args += ["--start", String(Int(start))] }
        if UserDefaults.standard.bool(forKey: "muted") { args.append("--mute") }   // -muted YES (testing)
        engine.start(ws, args, environment: engineEnvironment, readyWhen: "Visualiser", keepAwake: true)
    }

    func stopShow() { engine.stop() }

    /// The track that plays as a timecode show or the show of looks: it starts again where it was.
    func setPlayProgram(_ program: PlayProgram) {
        guard playingFile != nil, engineRunning, (program == .timecode) != playsTimecode else { return }
        jump(to: feed.time, as: program)
    }

    /// The track that plays, started again at `at` seconds (the timeline's click to jump). The old engine has to
    /// be gone first: it says so on the main actor, so waiting for it there would leave play() to find it running.
    func jump(to at: Double, as program: PlayProgram? = nil) {
        guard let file = playingFile else { return }
        engine.stop()
        Task {
            for _ in 0..<80 where engine.isRunning { try? await Task.sleep(for: .milliseconds(100)) }
            play(file, from: at, as: program)
        }
    }

    /// Switch the mode. Turning the lights on or off needs a new engine: a running show asks first.
    func setMode(_ m: ShowMode) {
        if engineRunning && m.sendsDMX != runningWithDMX {
            pendingMode = m
        } else {
            mode = m
        }
    }

    /// The operator said yes: switch and restart the show where it was.
    func confirmPendingMode() {
        guard let m = pendingMode else { return }
        pendingMode = nil
        mode = m
        let file = playingFile, at = feed.time, dj = remoteDJ, code = remoteCode
        engine.stop()
        Task {
            for _ in 0..<80 where engine.isRunning { try? await Task.sleep(for: .milliseconds(100)) }
            if let file { play(file, from: at) } else { startLive(dj: dj, code: code) }
        }
    }

    var engineEnvironment: [String: String] {
        var env: [String: String] = [:]
        if let ws = workspace { env.merge(ws.environment) { _, new in new } }  // where the engine and your data are
        if let key = Keychain.openAIKey, !key.isEmpty { env["OPENAI_API_KEY"] = key }
        if let host = UserDefaults.standard.string(forKey: "ollamaHost"), !host.isEmpty { env["OLLAMA_HOST"] = host }
        return env
    }

    // MARK: setup service (the engine's setup API, for the wizard and the rig tools)

    func ensureSetupService() async -> Bool {
        if await api.isUp() { setupUp(); return true }
        guard let ws = workspace else { return false }
        if !setup.isRunning {
            setup.start(ws, ["setup", "--port", "8181"], environment: engineEnvironment, readyWhen: "Fixture setup")
        }
        for _ in 0..<60 {
            if await api.isUp() { setupUp(); return true }
            try? await Task.sleep(for: .milliseconds(250))
        }
        return false
    }

    private func setupUp() {
        setupReady = true
        Task { aiKeyChecked = try? await api.aiKeyProblem() }  // (the service asks OpenAI once, not for every call)
    }

    /// Start the setup service again (e.g. with a new OpenAI key or Ollama address), when it runs.
    func restartSetupService() async {
        guard setup.isRunning else { return }
        setup.stopAndWait(timeout: 2)
        setupReady = false
        _ = await ensureSetupService()
    }

    func shutdown() {
        engine.stopAndWait()
        setup.stopAndWait(timeout: 2)
    }

    // MARK: what the stage shows

    /// The running show's rig, or a preview of the selected set.
    func stageInput() -> StageInput? {
        if let h = feed.hello, feed.state == .connected {
            return StageInput(key: "show:\(h.stage.widthM):\(h.screen):\(h.screenAspect):\(StageInput.layout(h.fixtures, h.trusses))", fixtures: h.fixtures,
                              stage: h.stage, screen: h.screen, screenAspect: h.screenAspect, hello: h, trusses: h.trusses,
                              zones: showZones ? h.zones : [])
        }
        return preview(rig: selectedRig, set: selectedSet)
    }

    /// The set on the rig, before a show runs. Cached until the selection changes or a save (`reloadSets`).
    func preview(rig: String, set: String) -> StageInput? {
        let key = "\(rig)/\(set)"
        if let c = previewCache, c.key == key { return c.input }
        guard let ws = workspace, let p = ws.preview(rig: rig, set: set) else { return nil }
        let inp = StageInput(key: "preview:\(key):\(p.screenAspect):\(StageInput.layout(p.fixtures, p.trusses))", fixtures: p.fixtures, stage: p.stage,
                             screen: p.screen, screenAspect: p.screenAspect, hello: nil, trusses: p.trusses)
        previewCache = (key, inp)
        return inp
    }
}

/// How a track on its own is played (Start › Play a Track…).
enum PlayProgram: String {
    case looks, timecode
}
