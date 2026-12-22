// The show: the stage edge to edge, glass panels floating over it, the director in the inspector.
import AmadeusKit
import SwiftUI

/// OpenAI refuses the key: the show goes on with the rules, so it has to be said.
struct AIKeyBanner: View {
    @Environment(AppModel.self) private var model
    @Environment(\.openSettings) private var openSettings
    var text: String

    var body: some View {
        HStack(spacing: 10) {
            Label(text, systemImage: "key.slash").font(.callout).foregroundStyle(.orange)
                .fixedSize(horizontal: false, vertical: true)
            Spacer()
            Button("Open Settings…") { model.settingsTab = "director"; openSettings() }
                .help("Settings ▸ Director: enter a new OpenAI API key")
        }
        .padding(.horizontal, 12).padding(.vertical, 8)
        .background(.regularMaterial, in: .rect(cornerRadius: 10))
    }
}

/// Without Genre recognition a track's genre is unknown (unless the AI or a tag names it), and the pack is a scroll
/// away in Settings: the Show page asks for it, and installs it right here.
struct GenrePackBanner: View {
    @Environment(AppModel.self) private var model
    @AppStorage("genrePackNever") private var never = false
    @State private var confirm: PackInfo?

    var body: some View {
        Group {
            if let pack = model.missingGenrePack, !never, !model.genrePackLater {
                HStack(spacing: 10) {
                    Label(text(pack), systemImage: "waveform.badge.magnifyingglass").font(.callout)
                        .fixedSize(horizontal: false, vertical: true)
                    Spacer()
                    if model.packInstalling == pack.name {
                        ProgressView().controlSize(.small)
                    } else {
                        Button("Don't Ask Again") { never = true }
                            .buttonStyle(.link)
                            .help("You can still install it: Settings ▸ General ▸ Optional packs")
                        Button("Not Now") { model.genrePackLater = true }
                        Button("Install (\(pack.size))…") { confirm = pack }
                            .buttonStyle(.borderedProminent)
                            .disabled(model.packInstalling != nil)
                    }
                }
                .padding(.horizontal, 12).padding(.vertical, 8)
                .background(.regularMaterial, in: .rect(cornerRadius: 10))
            }
        }
        .confirmsPack($confirm)
    }

    private func text(_ pack: PackInfo) -> String {
        if model.packInstalling == pack.name { return "Installing Genre recognition…" }
        if model.packFailed == pack.name { return "Genre recognition isn't installed: \(model.packInstall.failure)" }
        let key = KeySource.current(model.workspace) == .none ? " An OpenAI API key (Settings ▸ Director) helps too." : ""
        return "Amadeus can't hear what genre a track is yet, so many tracks get the same everyday show. Install Genre recognition to give every genre its own.\(key)"
    }
}

/// The show's side column: the night first (what the operator plays during the night), the director's reasoning
/// as a second tab.
struct SidePanel: View {
    @Environment(AppModel.self) private var model

    var body: some View {
        @Bindable var model = model
        VStack(spacing: 0) {
            Picker("Panel", selection: $model.sideTab) {
                Text("Night").tag(AppModel.SideTab.night)
                Text("Director").tag(AppModel.SideTab.director)
            }
            .pickerStyle(.segmented).labelsHidden()
            .padding(.horizontal, 14).padding(.vertical, 10)
            switch model.sideTab {
            case .night:
                if let arc = model.feed.arc, model.feed.state == .connected {
                    NightCard(arc: arc, docked: true)
                } else {
                    ContentUnavailableView("No Show Running", systemImage: "moon.stars",
                                           description: Text("Start the show (⌘R) for the night's controls."))
                }
            case .director:
                DirectorInspector()
            }
        }
    }
}

struct ShowView: View {
    @Environment(AppModel.self) private var model
    @ObservedObject var stage: StageController

    var body: some View {
        @Bindable var model = model
        ZStack {
            if model.mode.renders3D {
                StageView(controller: stage)
                    .ignoresSafeArea()
                    .onAppear { stage.input = { [weak model] in (model?.stageInput(), model?.feed.latestFullFrame) } }
            } else {
                PerformBoard()   // no Metal view at all: nothing is drawn 60 times a second
            }

            if model.mode.renders3D, model.stageInput() == nil {
                ContentUnavailableView("No Set", systemImage: "square.stack.3d.up.slash",
                                       description: Text("Create a set to see the rig here."))
            }

            if !model.cleanStage { cards }
        }
        // beside the inspector this is a hosting view of its own: its minimum size, asked after every frame the
        // feed changes, would measure the stage and every card each time (the night card opened at a crawl)
        .minSizeWithoutMeasuring(width: 480, height: 400)
        .inspector(isPresented: Binding(get: { model.showInspector && !model.cleanStage }, set: { model.showInspector = $0 })) {
            SidePanel()
                .inspectorColumnWidth(min: 300, ideal: 340, max: 440)
        }
    }

    /// The glass cards over the stage (none on a Clean Stage).
    private var cards: some View {
            VStack(spacing: 12) {
                if let warning = model.aiKeyWarning { AIKeyBanner(text: warning) }
                GenrePackBanner()
                HStack(alignment: .top, spacing: 12) {
                    NowPlayingCard()
                    Spacer(minLength: 12)
                    if !model.showInspector, let arc = model.feed.arc, model.feed.state == .connected {
                        NightCard(arc: arc)   // the side column closed: the night floats over the stage as before
                    }
                    if !model.feed.decks.isEmpty, model.engineRunning || model.showState == .attached {
                        DecksCard(big: model.mode == .perform)
                    }
                }
                .layoutPriority(1)   // the cards take the room before the spacer: a tall night card scrolls in it
                Spacer()
                HStack(alignment: .bottom, spacing: 12) {
                    if let h = model.feed.hello, model.feed.state == .connected {
                        TimelineCard(hello: h)
                    } else {
                        Spacer()
                    }
                    if model.mode.renders3D { StageControls(stage: stage) }
                }
            }
            .padding(16)
            // for GenrePackBanner: on the cards, a view that shows nothing never starts its task
            .task(id: model.workspace) { await model.refreshPacks() }
    }
}
