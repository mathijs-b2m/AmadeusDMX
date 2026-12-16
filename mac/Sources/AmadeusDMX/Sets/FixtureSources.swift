// The ways to make a fixture that is in no library, shared by Add Fixtures and the set-up assistant: from its manual
// (a PDF or a pasted screenshot of its DMX chart, read with AI), from the maker's GDTF file, or from a common layout.
// Each makes the fixture in your library and hands back its key and mode.
import AmadeusKit
import AppKit
import SwiftUI
import UniformTypeIdentifiers

struct FixtureSources: View {
    @Environment(AppModel.self) private var model
    var brand: String              // what was searched for and not found: the brand of a new fixture
    var madeNote: String?          // after one was made: what to do with it (nil: none made yet)
    @Binding var error: String?
    @Binding var busy: Bool
    var onMade: (_ key: String, _ mode: String, _ from: String) -> Void
    @State private var showNew = false
    @State private var hasKey = false     // an OpenAI key in the app: manuals can be read
    @State private var reading: Task<Void, Never>?   // a manual is being read with AI
    @State private var readingSince = Date()          // when it started: the clock beside the spinner
    @State private var pasteKey: Any?     // ⌘V with a picture on the clipboard: it is read as the manual

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            if reading != nil {
                ManualReadingProgress(since: readingSince)
            } else {
                Text(madeNote ?? "Not in any library? Make it from its manual: a PDF, or a screenshot of its DMX chart (paste it with ⌘V). Or import the maker's GDTF file, or start from a common layout.")
                    .font(.callout).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            }
            HStack {
                Menu {
                    Button("Choose a PDF or Picture…") { chooseManual() }
                    Button("Paste from Clipboard") { pasteManual() }
                } label: {
                    Label("From Manual", systemImage: "doc.text.magnifyingglass")
                }
                .menuStyle(.button).fixedSize()
                .disabled(!hasKey || reading != nil)
                .help(hasKey ? "Read the fixture's manual with AI and make the fixture from its DMX chart: a PDF, or a picture of the chart (copy a screenshot and paste it here with ⌘V). It is sent to OpenAI with your own key."
                      : "Reading a manual needs your own OpenAI API key (Settings › Director)")
                if reading != nil {
                    Button("Stop") { reading?.cancel(); reading = nil }
                }
                Spacer()
                Button("Import GDTF…", systemImage: "square.and.arrow.down") { Task { await importGDTF() } }
                    .help("Convert a .gdtf file from the maker's site or your own GDTF Share account into your fixtures")
                    .disabled(reading != nil)
                Button("New Fixture…", systemImage: "plus") { showNew = true }
                    .help("Make it from a common channel layout, then check it channel by channel on the real fixture")
                    .disabled(reading != nil)
            }
        }
        .onAppear {
            hasKey = KeySource.current(model.workspace) != .none
            watchPaste()
        }
        .onDisappear {
            reading?.cancel()
            if let pasteKey { NSEvent.removeMonitor(pasteKey) }
            pasteKey = nil
        }
        .sheet(isPresented: $showNew) {
            NewFixtureSheet(brand: brand) { k, m in onMade(k, m, "") }
                .environment(model)
        }
    }

    /// A .gdtf file you have, converted on this Mac into your fixtures, then chosen like a search result.
    private func importGDTF() async {
        let p = NSOpenPanel()
        p.canChooseDirectories = false
        p.allowedContentTypes = [UTType(filenameExtension: "gdtf") ?? .zip]
        p.message = "Choose a GDTF file: from the fixture maker's website or your own GDTF Share account"
        p.prompt = "Import"
        guard let url = await Self.choose(p) else { return }
        busy = true
        defer { busy = false }
        do {
            guard await model.ensureSetupService() else { throw SetupAPIError.notRunning }
            let r = try await model.api.importGDTF(name: url.lastPathComponent, data: try Data(contentsOf: url))
            guard let k = r.key, let m = r.mode else { throw SetupAPIError.server("Couldn’t import \(url.lastPathComponent)") }
            onMade(k, m, "")
        } catch {
            self.error = error.localizedDescription
        }
    }

    // MARK: the manual

    private func chooseManual() {
        let p = NSOpenPanel()
        p.canChooseDirectories = false
        p.allowedContentTypes = [.pdf, .image]
        p.message = "Choose the fixture's manual (a PDF) or a picture of its DMX chart. It is sent to OpenAI with your own key."
        p.prompt = "Read"
        Task {
            guard let url = await Self.choose(p) else { return }
            guard let file = ManualFile(url: url) else { error = "Couldn’t read \(url.lastPathComponent)"; return }
            read(file)
        }
    }

    /// The open panel as a sheet on the window it was asked from (the set-up assistant, Add Fixtures), so that window
    /// keeps the focus after it: run app-modal, macOS handed the focus to the main window, and with Stage Manager on
    /// the assistant was put aside as if it had closed. Without a window to hold it, app-modal as before.
    @MainActor
    static func choose(_ panel: NSOpenPanel) async -> URL? {
        guard let host = NSApp.keyWindow ?? NSApp.mainWindow else {
            return panel.runModal() == .OK ? panel.url : nil
        }
        let response = await withCheckedContinuation { done in
            panel.beginSheetModal(for: host) { done.resume(returning: $0) }
        }
        host.makeKeyAndOrderFront(nil)
        return response == .OK ? panel.url : nil
    }

    private func pasteManual() {
        guard let file = ManualFile.pasted() else {
            error = "There is no picture or PDF on the clipboard. Copy a screenshot of the DMX chart first."
            return
        }
        read(file)
    }

    /// ⌘V with a picture or PDF (and no text) on the clipboard reads it as the manual, even in the search field.
    private func watchPaste() {
        guard pasteKey == nil else { return }
        pasteKey = NSEvent.addLocalMonitorForEvents(matching: .keyDown) { event in
            guard event.modifierFlags.intersection(.deviceIndependentFlagsMask) == .command,
                  event.charactersIgnoringModifiers == "v", hasKey, reading == nil, !showNew,
                  NSPasteboard.general.string(forType: .string) == nil, ManualFile.pasted() != nil else { return event }
            pasteManual()
            return nil
        }
    }

    /// The manual read with AI into a new fixture in your library (its largest mode), then chosen like a search result.
    private func read(_ file: ManualFile) {
        error = nil
        readingSince = Date()
        reading = Task {
            defer { reading = nil }
            do {
                guard await model.ensureSetupService() else { throw SetupAPIError.notRunning }
                let r = try await model.api.fixtureFromManual(name: file.name, data: file.data)
                guard !Task.isCancelled else { return }
                guard let k = r.key, let m = r.mode else {
                    throw SetupAPIError.server(r.problems?.joined(separator: " ") ?? "Couldn’t make a fixture from \(file.name)")
                }
                onMade(k, m, " from \(file.name)")
            } catch {
                if !Task.isCancelled { self.error = error.localizedDescription }
            }
        }
    }
}

/// A manual being read with AI: one request to OpenAI that says nothing until it is done, so a spinner and the time
/// it has taken so far (it usually takes a minute or two), not a made-up percentage.
struct ManualReadingProgress: View {
    var since: Date
    var compact = true     // a line under the buttons; false: centred in the mapper

    var body: some View {
        TimelineView(.periodic(from: since, by: 1)) { tick in
            let clock = Self.clock(tick.date.timeIntervalSince(since))
            if compact {
                HStack(spacing: 8) {
                    ProgressView().controlSize(.small)
                    Text("Reading the manual with AI… \(clock)").monospacedDigit()
                    Text("Usually a minute or two.").foregroundStyle(.secondary)
                }
                .font(.callout)
            } else {
                VStack(spacing: 12) {
                    ProgressView()
                    Text("Reading the manual with AI… \(clock)").monospacedDigit()
                    Text("This usually takes a minute or two.").font(.callout).foregroundStyle(.secondary)
                }
            }
        }
    }

    static func clock(_ seconds: TimeInterval) -> String {
        let s = max(Int(seconds), 0)
        return String(format: "%d:%02d", s / 60, s % 60)
    }
}
