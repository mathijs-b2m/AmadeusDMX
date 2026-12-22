// What's New picks the right parts of release-notes/whats-new.md, and Feedback writes a mail any mail app reads.
import Foundation
import Testing

@testable import AmadeusKit

private let file = """
# What's new
<!-- how -->

## Unreleased

- Next thing

## 1.12.0

- **Ambience mode:** slow gobos
- **Windows:** the banner
- **Mac:** the night card

### Español

- **Modo Ambiente:** gobos lentos

## 1.11.1

- **Windows:** the mapper

## 1.10.0

- Old thing
"""

private func fresh() -> UserDefaults {
    let name = "whatsnew-test-\(UUID().uuidString)"
    return UserDefaults(suiteName: name)!
}

@Test func whatsNewParsesTheParts() {
    let n = ReleaseNotes(text: file)
    #expect(n.releases.map(\.version) == ["Unreleased", "1.12.0", "1.11.1", "1.10.0"])
    #expect(n.releases[1].lines.count == 3)
    #expect(n.releases[1].spanish == ["**Modo Ambiente:** gobos lentos"])
}

@Test func whatsNewLinesPerSystem() {
    let lines = ReleaseNotes(text: file).releases[1].lines
    #expect(ReleaseNotes.lines(lines, for: .mac) == ["**Ambience mode:** slow gobos", "The night card"])
    #expect(ReleaseNotes.lines(lines, for: .windows) == ["**Ambience mode:** slow gobos", "The banner"])
}

@Test func whatsNewVersionsCompareByNumber() {
    #expect(ReleaseNotes.compare("1.10.0", "1.9.3") == .orderedDescending)
    #expect(ReleaseNotes.compare("1.2.0-beta.1", "1.2.0") == .orderedAscending)
    #expect(ReleaseNotes.compare("1.2", "1.2.0") == .orderedSame)
}

@Test func whatsNewShowsOnceAfterAnUpdate() {
    let n = ReleaseNotes(text: file), d = fresh()
    d.set("1.10.0", forKey: WhatsNewLaunch.seenKey)
    // 1.11.1 was Windows only: the Mac skips it
    #expect(WhatsNewLaunch.releasesToShow(n, version: "1.12.0", defaults: d, isNewUser: false).map(\.version) == ["1.12.0"])
    #expect(WhatsNewLaunch.releasesToShow(n, version: "1.12.0", defaults: d, isNewUser: false).isEmpty)
    #expect(WhatsNewLaunch.releasesToShow(n, version: "1.12.0", platform: .windows, defaults: fresh(), isNewUser: false)
        .map(\.version) == ["1.12.0"])
}

@Test func whatsNewNotForANewUserNorADevelopmentBuild() {
    let n = ReleaseNotes(text: file), d = fresh()
    #expect(WhatsNewLaunch.releasesToShow(n, version: "1.12.0", defaults: d, isNewUser: true).isEmpty)
    #expect(d.string(forKey: WhatsNewLaunch.seenKey) == "1.12.0")
    let dev = fresh()
    dev.set("1.11.1", forKey: WhatsNewLaunch.seenKey)
    #expect(WhatsNewLaunch.releasesToShow(n, version: "0.1.900", defaults: dev, isNewUser: false).isEmpty)
    #expect(dev.string(forKey: WhatsNewLaunch.seenKey) == "1.11.1")
    #expect(n.upTo("0.1.900").count == 4)  // Help › What's New in a development build: everything
    #expect(n.upTo("1.11.1").map(\.version) == ["1.11.1", "1.10.0"])
}

@Test func feedbackMail() {
    let s = Feedback.subject(kind: .problem, version: "1.12.0", platform: "Mac", message: "The wall flickers\nat the drop")
    #expect(s == "Amadeus DMX 1.12.0 (Mac) · Problem: The wall flickers")
    let b = Feedback.body(message: "  Hi & bye = 1+1 \n", details: ["macOS 26.2"])
    #expect(b == "Hi & bye = 1+1\n\n--\nmacOS 26.2\n")
    if !Feedback.address.isEmpty {
        let url = Feedback.mailto(subject: s, body: b)!.absoluteString
        #expect(url.contains("body=Hi%20%26%20bye%20%3D%201%2B1%0D%0A"))
    } else {
        #expect(Feedback.mailto(subject: s, body: b) == nil)
    }
}

@Test func feedbackForTheRelay() throws {
    let s = Feedback.Submission(kind: .idea, message: " More strobes \n", details: ["x"], version: "1.12.0",
                                platform: "Mac", replyTo: " dj@example.com ")
    let json = try #require(try JSONSerialization.jsonObject(with: JSONEncoder().encode(s)) as? [String: Any])
    #expect(json["app"] as? String == "Amadeus DMX")
    #expect(json["kind"] as? String == "idea")
    #expect(json["message"] as? String == "More strobes")
    #expect(json["replyTo"] as? String == "dj@example.com")
    #expect(Feedback.isReplyAddress(""))
    #expect(Feedback.isReplyAddress("dj@example.com"))
    #expect(!Feedback.isReplyAddress("dj@example"))
    #expect(!Feedback.isReplyAddress("a@b.c\nBcc: x@y.z"))
}

@Test func betaReportOnGitHub() throws {
    let url = try #require(Feedback.betaReport(kind: .problem, message: " Wall went black & stayed\n", details: [
        "Amadeus DMX 1.12.0 (900)", "Set: club, 8 fixtures", "Rig: café",
    ], version: "1.12.0", platform: "Mac")).absoluteString
    #expect(url.hasPrefix("https://github.com/mathijs-b2m/AmadeusDMX/issues/new?template=beta-report.yml&version=1.12.0"))
    #expect(url.contains("&platform=Mac%20%28Apple%20Silicon%29"))
    #expect(url.contains("&rig=Set%3A%20club%2C%208%20fixtures%0ARig%3A%20caf%C3%A9"))
    #expect(url.contains("&didnt=Wall%20went%20black%20%26%20stayed"))
    let idea = try #require(Feedback.betaReport(kind: .idea, message: "x", details: [], version: "1", platform: "Mac"))
    #expect(!idea.absoluteString.contains("didnt") && !idea.absoluteString.contains("worked"))
}

@Test func feedbackBringsTheLogsErrors() {
    let traceback = [("21:34:29 Downloading the instrument models", false), ("21:34:30   File \"/Users/ann/x.py\", line 9", true),
                     ("21:34:30 URLError: CERTIFICATE_VERIFY_FAILED sk-proj-abcdef123456", true)]
    let d = Feedback.logDetails([.init(name: "show", lines: [("20:00:00 ✓ song.mp3: 12 phrases", false)]),
                                 .init(name: "packs", lines: traceback)], home: "/Users/ann")
    #expect(d == ["Log (packs):\n21:34:30   File \"~/x.py\", line 9\n21:34:30 URLError: CERTIFICATE_VERIFY_FAILED sk-…"])
    // a long log: the newest errors, never more than the relay takes
    let many = Feedback.logDetails([.init(name: "show", lines: (0..<500).map { ("⚠ problem number \($0) " + String(repeating: "é", count: 90), true) })])
    #expect(many.count == 4 && many.allSatisfy { $0.utf16.count <= 400 })
    #expect(many.last!.contains("number 499") && many.first!.hasPrefix("Log (show):"))
}
