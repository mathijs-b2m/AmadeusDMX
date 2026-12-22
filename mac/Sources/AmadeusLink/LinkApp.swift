// Amadeus Link: a menu bar app for the DJ's laptop. Switch it on, read the code to the lighting operator.
import AmadeusKit
import SwiftUI

@main
struct AmadeusLinkApp: App {
    @NSApplicationDelegateAdaptor(LinkDelegate.self) private var delegate
    private var link: LinkServer { delegate.link }

    var body: some Scene {
        // a window as well as the menu bar icon: a full menu bar (or the notch) can hide the icon
        Window("Amadeus Link", id: "link") {
            LinkMenu()
                .environment(link)
        }
        .windowResizability(.contentSize)
        .defaultPosition(.topTrailing)

        MenuBarExtra {
            LinkMenu()
                .environment(link)
        } label: {
            Image(systemName: !link.isOn ? "dot.radiowaves.left.and.right.slash"
                  : link.peers.isEmpty ? "dot.radiowaves.left.and.right" : "link.circle.fill")
        }
        .menuBarExtraStyle(.window)
    }
}

/// Owns the link, so quitting (the Quit button, ⌘Q, the Dock, logging out) can ask first while it's in use.
@MainActor
final class LinkDelegate: NSObject, NSApplicationDelegate {
    let link = LinkServer()

    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        // an update relaunches on purpose (and only once no lighting computer is connected)
        guard !link.peers.isEmpty, !link.updates.quitsToInstall else { return .terminateNow }
        let who = link.peers.map(\.address).joined(separator: ", ")
        let alert = NSAlert()
        alert.alertStyle = .warning
        alert.messageText = "Quit Amadeus Link during the show?"
        alert.informativeText = "A lighting computer is connected (\(who)). If you quit, it loses the mix: "
            + "the lights stop following the music until Amadeus Link is back."
        let quit = alert.addButton(withTitle: "Quit Anyway")
        quit.hasDestructiveAction = true
        quit.keyEquivalent = ""
        let cancel = alert.addButton(withTitle: "Cancel")
        cancel.keyEquivalent = "\r"  // Return keeps the show going
        NSApp.activate(ignoringOtherApps: true)
        return alert.runModal() == .alertFirstButtonReturn ? .terminateNow : .terminateCancel
    }
}

struct LinkMenu: View {
    @Environment(LinkServer.self) private var link
    private var updates: Updates { link.updates }

    private var waiting: String {
        switch link.software {
        case .virtualDJ: "Waiting for VirtualDJ (the AmadeusLink plugin as master effect)"
        case .djay: "Waiting for djay Pro to play a track"
        case .mixxx: "Waiting for Mixxx to play a track"
        }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            HStack {
                Image(nsImage: NSApp.applicationIconImage).resizable().frame(width: 20, height: 20)
                Text("Amadeus Link").font(.headline)
                Spacer()
                Toggle("", isOn: Binding(get: { link.isOn }, set: { link.setOn($0) }))
                    .toggleStyle(.switch)
                    .labelsHidden()
            }

            Picker("DJ software", selection: Binding(get: { link.software }, set: { link.setSoftware($0) })) {
                ForEach(LinkServer.Software.allCases) { Text($0.title).tag($0) }
            }
            .pickerStyle(.segmented)
            .labelsHidden()

            TimelineView(.periodic(from: .now, by: 1)) { _ in
                Label(link.djConnected ? "\(link.djApp) connected" : waiting,
                      systemImage: link.djConnected ? "checkmark.circle.fill" : "hourglass")
                    .foregroundStyle(link.djConnected ? .green : .secondary)
                    .font(.callout)
            }
            if !link.djConnected && link.software == .virtualDJ { PluginRow() }
            if !link.readerNote.isEmpty {
                Text(link.readerNote).font(.caption).foregroundStyle(.orange).fixedSize(horizontal: false, vertical: true)
                if link.software == .djay && link.readerNote.contains("Accessibility") {
                    Button("Open Accessibility Settings") {
                        Djay.askToReadWindow()  // lists Amadeus Link there
                        NSWorkspace.shared.open(URL(string: "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility")!)
                    }
                    .font(.callout)
                }
            }
            if link.djConnected && !link.deckSummary.isEmpty {
                VStack(alignment: .leading, spacing: 4) {  // every deck its own two lines: a long title never hides the next deck
                    ForEach(link.deckSummary.split(separator: "\n").map(String.init), id: \.self) { Text($0).lineLimit(2) }
                }
                .font(.caption.monospaced()).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            }

            if link.software != .mixxx { StreamedRow() }

            if link.isOn {
                VStack(spacing: 4) {
                    Text("Pairing code").font(.caption).foregroundStyle(.secondary)
                    Text(link.code)
                        .font(.system(size: 40, weight: .bold, design: .rounded).monospacedDigit())
                        .tracking(8)
                        .textSelection(.enabled)
                    Button("New Code") { link.renewCode() }.buttonStyle(.link).font(.caption)
                }
                .frame(maxWidth: .infinity)
                .padding(.vertical, 8)
                .background(.quaternary.opacity(0.5), in: .rect(cornerRadius: 12))

                if link.peers.isEmpty {
                    Text("The lighting computer finds this laptop under “Nearby DJs” and asks for the code.")
                        .font(.caption).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
                } else {
                    VStack(alignment: .leading, spacing: 6) {
                        Text("Connected").font(.caption).foregroundStyle(.secondary)
                        ForEach(link.peers) { p in
                            HStack {
                                Image(systemName: "light.overhead.right").foregroundStyle(.tint)
                                Text(p.address).font(.callout)
                                Spacer()
                                Button { link.disconnect(p.id) } label: { Image(systemName: "xmark.circle.fill") }
                                    .buttonStyle(.borderless).foregroundStyle(.secondary).help("Disconnect")
                            }
                        }
                        if link.tracksServed > 0 {
                            Text("\(link.tracksServed) track\(link.tracksServed == 1 ? "" : "s") sent").font(.caption).foregroundStyle(.secondary)
                        }
                    }
                }
            } else {
                Text("Off: this laptop is invisible on the network.").font(.callout).foregroundStyle(.secondary)
            }

            if let e = link.pluginError {
                Label(e, systemImage: "exclamationmark.triangle.fill").font(.caption).foregroundStyle(.orange)
                    .fixedSize(horizontal: false, vertical: true)
            }
            if let e = link.error {
                Label(e, systemImage: "exclamationmark.triangle.fill").font(.caption).foregroundStyle(.orange)
                    .fixedSize(horizontal: false, vertical: true)
            }
            Divider()
            if updates.isAvailable {
                UpdateStatusView(updates: updates, appName: "Amadeus Link", whenIdle: "when the lighting computer disconnects",
                                 compact: true)
                Toggle("Check for updates automatically", isOn: Binding(get: { updates.checksAutomatically },
                                                                        set: { updates.checksAutomatically = $0 }))
                    .toggleStyle(.checkbox).font(.callout)
            } else {
                Text("Amadeus Link \(updates.version) (a development build)").font(.caption).foregroundStyle(.secondary)
            }
            Button("Quit Amadeus Link") { NSApp.terminate(nil) }
                .keyboardShortcut("q")
        }
        .padding(16)
        .frame(width: 300)
    }
}

/// Streamed tracks (Spotify): Link fetches a copy of each and sends it, so the lighting computer can light them.
struct StreamedRow: View {
    @Environment(LinkServer.self) private var link

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            Toggle("Light streamed tracks", isOn: Binding(get: { link.copiesOn }, set: { on in
                if !on || Self.agreed() { link.setCopies(on) }
            }))
            .toggleStyle(.checkbox).font(.callout)
            Text(link.copiesBusy ? "Fetching yt-dlp (38 MB) …" : !link.copiesNote.isEmpty ? link.copiesNote
                 : "Link fetches a copy of each Spotify track on a deck and sends it to the lighting computer.")
                .font(.caption).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
        }
    }

    /// The DJ's own choice, each time it is switched on (the same warning as Amadeus DMX's own switch).
    private static func agreed() -> Bool {
        let alert = NSAlert()
        alert.messageText = "Download copies of streamed tracks?"
        alert.informativeText = "Each Spotify track you load is downloaded from YouTube to analyse it, and sent to the lighting computer. "
            + "That goes against YouTube’s terms of service and may not be allowed where you are. Only use it for music you may copy.\n\n"
            + "Link first downloads yt-dlp (38 MB) from the yt-dlp project on GitHub, if it isn’t here yet. Your audience still hears your DJ software."
        alert.addButton(withTitle: "Switch On")
        alert.addButton(withTitle: "Cancel")
        NSApp.activate(ignoringOtherApps: true)
        return alert.runModal() == .alertFirstButtonReturn
    }
}

/// The AmadeusLink plugin for VirtualDJ: Link carries it (Contents/Resources), so a DJ laptop needs nothing else.
struct PluginRow: View {
    @State private var status = VirtualDJPlugin.Status.notInstalled
    @State private var message = ""
    private let bundled = Bundle.main.url(forResource: "AmadeusLink", withExtension: "bundle")

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack {
                Label(title, systemImage: status == .upToDate ? "puzzlepiece.extension.fill" : "puzzlepiece.extension")
                .font(.callout)
                .foregroundStyle(status == .upToDate ? Color.secondary : Color.orange)
                Spacer()
                if status != .upToDate, bundled != nil {
                    Button(status == .outdated ? "Update" : "Install") { install() }.font(.callout)
                }
            }
            Text(message.isEmpty
                 ? "In VirtualDJ: Master effect › AmadeusLink. Restart VirtualDJ after installing."
                 : message)
                .font(.caption).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
        }
        .onAppear { status = VirtualDJPlugin.status(comparedTo: bundled) }
    }

    private var title: String {
        switch status {
        case .notInstalled: "VirtualDJ plugin not installed"
        case .upToDate: "VirtualDJ plugin installed"
        case .outdated: "VirtualDJ plugin: an update is ready"
        }
    }

    private func install() {
        guard let bundled else { return }
        do {
            try VirtualDJPlugin.install(from: bundled)
            message = "Installed. Restart VirtualDJ, then switch on AmadeusLink as master effect."
        } catch {
            message = error.localizedDescription
        }
        status = VirtualDJPlugin.status(comparedTo: bundled)
    }
}
