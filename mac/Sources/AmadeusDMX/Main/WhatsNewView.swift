// What's New (after an update, and Help › What's New) and Send Feedback (Help › Send Feedback…): two small windows
// that open each other. The notes are release-notes/whats-new.md (AmadeusKit/WhatsNew.swift); feedback goes out as
// a mail from the person's own mail app (AmadeusKit/Feedback.swift).
import AmadeusKit
import SwiftUI

struct WhatsNewView: View {
    @Environment(AppModel.self) private var model
    @Environment(\.openWindow) private var openWindow
    @Environment(\.dismissWindow) private var dismissWindow

    var body: some View {
        let releases = model.whatsNewShown
        VStack(spacing: 0) {
            HStack(spacing: 14) {
                Image(nsImage: NSApp.applicationIconImage).resizable().frame(width: 56, height: 56)
                VStack(alignment: .leading, spacing: 2) {
                    Text("What's New in Amadeus DMX").font(.title2.weight(.semibold))
                    Text(releases.first.map { $0.isUnreleased ? "Coming in the next version" : "Version \($0.version)" }
                         ?? "Version \(model.updates.version)")
                        .foregroundStyle(.secondary)
                }
                Spacer()
            }
            .padding(.horizontal, 24).padding(.top, 22).padding(.bottom, 14)
            Divider()
            ScrollView {
                VStack(alignment: .leading, spacing: 18) {
                    if releases.isEmpty {
                        Text("No notes for this version.").foregroundStyle(.secondary)
                    }
                    ForEach(Array(releases.enumerated()), id: \.element.id) { i, r in
                        VStack(alignment: .leading, spacing: 8) {
                            if releases.count > 1 {
                                Text(r.isUnreleased ? "Next version" : (i == 0 ? "Version \(r.version)" : "\(r.version)"))
                                    .font(.headline)
                                    .foregroundStyle(i == 0 ? .primary : .secondary)
                            }
                            ForEach(Array(ReleaseNotes.lines(r.lines, for: .mac).enumerated()), id: \.offset) { _, line in
                                HStack(alignment: .firstTextBaseline, spacing: 8) {
                                    Text("•").foregroundStyle(.secondary)
                                    Text(Self.markdown(line)).fixedSize(horizontal: false, vertical: true)
                                }
                            }
                        }
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(24)
            }
            Divider()
            HStack {
                Button("Send Feedback…") { openWindow(id: "feedback") }
                Link("All Release Notes", destination: HelpLinks.releaseNotes).padding(.leading, 8)
                Spacer()
                Button("Continue") { dismissWindow(id: "whatsnew") }
                    .keyboardShortcut(.defaultAction)
            }
            .padding(.horizontal, 24).padding(.vertical, 14)
        }
        .frame(width: 540, height: 520)
    }

    static func markdown(_ s: String) -> AttributedString {
        (try? AttributedString(markdown: s, options: .init(interpretedSyntax: .inlineOnlyPreservingWhitespace))) ?? AttributedString(s)
    }
}

struct FeedbackView: View {
    @Environment(AppModel.self) private var model
    @Environment(\.openWindow) private var openWindow
    @State private var kind = Feedback.Kind.problem
    @State private var message = ""
    @State private var replyTo = ""
    @State private var withDetails = true
    @State private var showDetails = false
    @State private var sending = false
    @State private var failed = false   // the relay refused or couldn't be reached: the mail app is offered
    @State private var note: (text: String, warning: Bool)?

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            VStack(alignment: .leading, spacing: 2) {
                Text("Send Feedback").font(.title2.weight(.semibold))
                Text("Something went wrong, or something you like? Tell us: every message is read.")
                    .foregroundStyle(.secondary)
            }
            Picker("", selection: $kind) {
                ForEach(Feedback.Kind.allCases) { k in Label(k.title, systemImage: k.symbol).tag(k) }
            }
            .pickerStyle(.segmented)
            .labelsHidden()

            ZStack(alignment: .topLeading) {
                TextEditor(text: $message)
                    .font(.body)
                    .scrollContentBackground(.hidden)
                    .padding(6)
                if message.isEmpty {
                    Text(prompt).foregroundStyle(.tertiary).padding(.horizontal, 11).padding(.vertical, 6)
                        .allowsHitTesting(false)
                }
            }
            .background(Color(nsColor: .textBackgroundColor), in: RoundedRectangle(cornerRadius: 6))
            .overlay(RoundedRectangle(cornerRadius: 6).strokeBorder(.separator))
            .frame(minHeight: 160)

            if direct {
                VStack(alignment: .leading, spacing: 4) {
                    TextField("Your email (optional)", text: $replyTo)
                        .textFieldStyle(.roundedBorder)
                        .textContentType(.emailAddress)
                    Text(Feedback.isReplyAddress(replyTo) ? "Only if you'd like an answer: we use it for nothing else."
                         : "That email address doesn't look right.")
                        .font(.caption)
                        .foregroundStyle(Feedback.isReplyAddress(replyTo) ? Color.secondary : Color.orange)
                }
            }

            VStack(alignment: .leading, spacing: 6) {
                HStack {
                    Toggle("Add details about this Mac and the show, and the log's last errors", isOn: $withDetails)
                    Spacer()
                    Button(showDetails ? "Hide" : "Show") { showDetails.toggle() }
                        .buttonStyle(.link).disabled(!withDetails)
                }
                if withDetails && showDetails {
                    Text((details + logs).joined(separator: "\n"))
                        .font(.caption.monospaced()).foregroundStyle(.secondary)
                        .textSelection(.enabled)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .padding(8)
                        .background(.quaternary.opacity(0.5), in: RoundedRectangle(cornerRadius: 6))
                }
            }

            if !direct {
                Text(Feedback.address.isEmpty
                     ? "There is no feedback address in this version yet: copy the message and send it to us another way."
                     : "It goes from your own mail app to \(Feedback.address): nothing is sent until you press Send there.")
                    .font(.callout).foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
            // the other way: GitHub's beta report form, for screenshots, videos and files
            HStack(spacing: 4) {
                Text("Want to add screenshots or files?").foregroundStyle(.secondary)
                Button("Write a beta report on GitHub…") { openBetaReport() }
                    .buttonStyle(.link)
            }
            .font(.callout)
            if let note {
                Label(note.text, systemImage: note.warning ? "exclamationmark.triangle.fill" : "checkmark.circle.fill")
                    .font(.callout)
                    .foregroundStyle(note.warning ? Color.orange : Color.green)
                    .fixedSize(horizontal: false, vertical: true)
            }

            HStack {
                Button("What's New") {
                    model.showWhatsNew()
                    openWindow(id: "whatsnew")
                }
                Spacer()
                Button("Copy") {
                    copy()
                    note = (Feedback.address.isEmpty ? "Copied: paste it wherever you reach us."
                            : "Copied: paste it into a mail to \(Feedback.address).", false)
                }
                .disabled(empty)
                if !direct || failed {
                    Button("Open in Mail…") { openMail() }
                        .disabled(empty || Feedback.address.isEmpty)
                }
                if direct {
                    if sending { ProgressView().controlSize(.small) }
                    Button("Send") { Task { await send() } }
                        .keyboardShortcut(.defaultAction)
                        .disabled(empty || sending || !Feedback.isReplyAddress(replyTo))
                }
            }
        }
        .padding(24)
        .frame(width: 540)
        .frame(minHeight: 500)
        .onChange(of: kind) { note = nil }
    }

    /// The app sends it itself (a relay is set); else the person's mail app.
    private var direct: Bool { Feedback.relay != nil }
    private var empty: Bool { message.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty }

    private var prompt: String {
        switch kind {
        case .problem: "What happened, and what did you expect? Which song or moment, if you know. Did the lights do something odd, or the app?"
        case .compliment: "What do you like? A look, a moment in a song, the way it works…"
        case .idea: "What would you like Amadeus DMX to do?"
        }
    }

    private var subject: String {
        Feedback.subject(kind: kind, version: model.updates.version, platform: "Mac", message: message)
    }

    private var bodyText: String { text(withDetails ? details + logs : []) }

    private func text(_ given: [String]) -> String {
        var d = given
        if !replyTo.trimmingCharacters(in: .whitespaces).isEmpty { d.append("Reply to: \(replyTo.trimmingCharacters(in: .whitespaces))") }
        return Feedback.body(message: message, details: d)
    }

    /// What helps to answer: the version, the Mac, what plays. Shown before it goes, and it can be left out.
    private var details: [String] {
        let os = ProcessInfo.processInfo.operatingSystemVersion
        let memory = ProcessInfo.processInfo.physicalMemory / 1_073_741_824
        var out = [
            "Amadeus DMX \(model.updates.version) (\(model.updates.build))",
            "macOS \(os.majorVersion).\(os.minorVersion).\(os.patchVersion), \(Self.sysctl("hw.model") ?? "Mac"), "
                + "\(Self.sysctl("machdep.cpu.brand_string") ?? "?"), \(memory) GB",
        ]
        // the set and rig the window shows (the toolbar's "set on rig"), not the files a show last left behind
        if !model.selectedSet.isEmpty {
            let s = model.sets.first { $0.name == model.selectedSet }
            let models = s.map { $0.models.map { "\($0.count)× \($0.model)" }.joined(separator: ", ") } ?? ""
            out.append("Set: \(model.selectedSet)" + (s.map { ", \($0.fixtureCount) fixtures (\(models))" } ?? ""))
        }
        if !model.selectedRig.isEmpty { out.append("Rig: \(model.selectedRig)") }
        out.append("Mode: \(model.mode.title)" + (model.engineRunning ? ", a show is running" : ""))
        return out
    }

    /// A problem comes with what the logs say went wrong: the show's, the last pack install's and the setup service's.
    private var logs: [String] {
        guard kind == .problem else { return [] }
        let time = Date.FormatStyle(date: .omitted, time: .standard)
        return Feedback.logDetails([("show", model.engine), ("packs", model.packInstall), ("setup", model.setup)].map { name, p in
            .init(name: name, lines: p.log.map { ("\($0.date.formatted(time)) \($0.text)", $0.isError) })
        })
    }

    private func copy() {
        NSPasteboard.general.clearContents()
        NSPasteboard.general.setString(Feedback.plainText(subject: subject, body: bodyText), forType: .string)
    }

    private func send() async {
        sending = true
        note = nil
        let s = Feedback.Submission(kind: kind, message: message, details: withDetails ? details + logs : [],
                                    version: model.updates.version, platform: "Mac", replyTo: replyTo)
        let error = await Feedback.send(s)
        sending = false
        if let error {
            failed = true
            note = (error.message + " You can send it from your mail app instead, or copy it.", true)
        } else {
            failed = false
            message = ""
            note = ("Sent. Thank you!", false)
        }
    }

    private func openBetaReport() {
        guard let url = Feedback.betaReport(kind: kind, message: message, details: withDetails ? details : [],
                                            version: model.updates.version, platform: "Mac") else { return }
        NSWorkspace.shared.open(url)
    }

    /// (without the log: a mailto: link only takes a short message)
    private func openMail() {
        guard let url = Feedback.mailto(subject: subject, body: text(withDetails ? details : [])) else { return }
        if NSWorkspace.shared.urlForApplication(toOpen: url) != nil, NSWorkspace.shared.open(url) {
            note = ("Your mail app has the message: press Send there. Thank you!", false)
        } else {
            copy()
            note = ("No mail app is set up here. The message is copied: paste it into a mail to \(Feedback.address).", true)
        }
    }

    private static func sysctl(_ name: String) -> String? {
        var size = 0
        guard sysctlbyname(name, nil, &size, nil, 0) == 0, size > 0 else { return nil }
        var buf = [CChar](repeating: 0, count: size)
        guard sysctlbyname(name, &buf, &size, nil, 0) == 0 else { return nil }
        return String(cString: buf)
    }
}
