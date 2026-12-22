// Feedback: a problem, a compliment or an idea, written in the app and sent by the app itself through our relay
// (feedback-relay/: a Cloudflare Worker that holds the Mailgun key; the app's source is public, so no key in it).
// Without the relay, or when it can't be reached, the person's own mail app (mailto:) or a copy.
// Windows: AmadeusKit/Feedback.cs, the same message.
import Foundation

public enum Feedback {
    public enum Kind: String, CaseIterable, Identifiable, Sendable {
        case problem, compliment, idea
        public var id: String { rawValue }
        public var title: String {
            switch self {
            case .problem: "Problem"
            case .compliment: "Compliment"
            case .idea: "Idea"
            }
        }
        public var symbol: String {
            switch self {
            case .problem: "exclamationmark.triangle"
            case .compliment: "heart"
            case .idea: "lightbulb"
            }
        }
    }

    /// Where it goes. Empty: the window says so and sends nothing.
    public static let address = HelpLinks.feedbackAddress
    /// The relay the app sends through (nil: none, the mail app instead): https only, from the build (Info.plist
    /// AmadeusFeedbackRelay, build-app.sh's FEEDBACK_RELAY: a GitHub secret, not in the source). `-feedbackRelay
    /// http://…:8787` tries another one for one run (a relay run locally with `npx wrangler dev`), plain http too.
    public static var relay: URL? {
        if let s = UserDefaults.standard.string(forKey: "feedbackRelay") { return URL(string: s) }
        let built = Bundle.main.object(forInfoDictionaryKey: "AmadeusFeedbackRelay") as? String ?? ""
        return URL(string: built).flatMap { $0.scheme == "https" ? $0 : nil }
    }

    /// What the relay takes (feedback-relay/src/index.js `validate`).
    public struct Submission: Encodable, Sendable {
        public var app = "Amadeus DMX"
        public var kind: String
        public var message: String
        public var details: [String]
        public var version: String
        public var platform: String
        public var replyTo: String

        public init(kind: Kind, message: String, details: [String], version: String, platform: String, replyTo: String) {
            self.kind = kind.rawValue
            self.message = message.trimmingCharacters(in: .whitespacesAndNewlines)
            self.details = details
            self.version = version
            self.platform = platform
            self.replyTo = replyTo.trimmingCharacters(in: .whitespacesAndNewlines)
        }
    }

    /// Why a send failed, in words for the window.
    public struct SendError: Error, Sendable {
        public let message: String
        /// The relay could not be reached (no internet): the mail app or a copy may still work.
        public let offline: Bool
    }

    /// Sends it through the relay; nil when sent.
    public static func send(_ s: Submission, to relay: URL? = relay, session: URLSession = .shared) async -> SendError? {
        guard let relay else { return SendError(message: "There is no feedback relay in this version.", offline: false) }
        var req = URLRequest(url: relay.appendingPathComponent("send"), timeoutInterval: 20)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.httpBody = try? JSONEncoder().encode(s)
        do {
            let (data, response) = try await session.data(for: req)
            let status = (response as? HTTPURLResponse)?.statusCode ?? 0
            if status == 200 { return nil }
            let reason = (try? JSONDecoder().decode([String: String].self, from: data))?["error"]
            return SendError(message: reason ?? "The feedback service answered \(status).", offline: false)
        } catch {
            return SendError(message: "Amadeus DMX could not reach the feedback service. Are you online?", offline: true)
        }
    }

    /// A reply address worth sending: empty, or something@somewhere.tld (the relay checks the same).
    public static func isReplyAddress(_ s: String) -> Bool {
        let t = s.trimmingCharacters(in: .whitespaces)
        return t.isEmpty || t.range(of: #"^[^\s@<>,;"]+@[^\s@<>,;"]+\.[^\s@<>,;"]+$"#, options: .regularExpression) != nil
    }

    /// "Amadeus DMX 1.12.0 (Mac) · Problem: the wall flickers at the drop"
    public static func subject(kind: Kind, version: String, platform: String, message: String) -> String {
        let first = message.split(whereSeparator: \.isNewline).first.map(String.init)?
            .trimmingCharacters(in: .whitespaces) ?? ""
        let words = first.count > 60 ? String(first.prefix(57)).trimmingCharacters(in: .whitespaces) + "…" : first
        return "Amadeus DMX \(version) (\(platform)) · \(kind.title)" + (words.isEmpty ? "" : ": \(words)")
    }

    /// The message, then the details (when the person keeps them in) under a line.
    public static func body(message: String, details: [String]) -> String {
        var out = message.trimmingCharacters(in: .whitespacesAndNewlines)
        if !details.isEmpty { out += "\n\n--\n" + details.joined(separator: "\n") }
        return out + "\n"
    }

    /// One of the app's logs, for `logDetails`: its lines ("21:34:30 …"), and whether each was an error.
    public struct Log: Sendable {
        public var name: String
        public var lines: [(text: String, isError: Bool)]
        public init(name: String, lines: [(text: String, isError: Bool)]) { self.name = name; self.lines = lines }
    }

    /// The log lines that say what went wrong, as details: per log the last errors and warnings. In pieces of at most
    /// 400 characters, 4 per log (the relay takes 20 details of 400). The home folder and API keys are left out.
    public static func logDetails(_ logs: [Log], home: String = NSHomeDirectory()) -> [String] {
        logs.flatMap { log -> [String] in
            var pieces: [String] = []
            var piece = ""
            // from the newest back, until the pieces are full
            for line in log.lines.reversed() where tells(line.text, line.isError) {
                var t = home.isEmpty ? line.text : line.text.replacingOccurrences(of: home, with: "~")
                t = t.replacingOccurrences(of: #"sk-[A-Za-z0-9_\-]{6,}"#, with: "sk-…", options: .regularExpression)
                if t.utf16.count > 300 { t = String(t.prefix(140)) + "…" }
                if piece.utf16.count + t.utf16.count + 1 > 370 {
                    pieces.insert(piece, at: 0)
                    piece = ""
                    if pieces.count == 4 { break }
                }
                piece = piece.isEmpty ? t : t + "\n" + piece
            }
            if !piece.isEmpty, pieces.count < 4 { pieces.insert(piece, at: 0) }
            if let first = pieces.first { pieces[0] = "Log (\(log.name)):\n" + first }
            return pieces
        }
    }

    private static func tells(_ text: String, _ isError: Bool) -> Bool {
        isError || text.contains("⚠") || text.contains("Traceback") || text.contains("Error")
    }

    /// The whole email as text, for when there is no mail app: copy it into any mail.
    public static func plainText(subject: String, body: String) -> String {
        "To: \(address)\nSubject: \(subject)\n\n\(body)"
    }

    /// The beta report form on GitHub, filled in with what the window knows: the version, the computer, the set and
    /// rig, and the message under "what didn't work" or "what worked well". The person adds pictures and files there.
    public static func betaReport(kind: Kind, message: String, details: [String], version: String,
                                  platform: String) -> URL? {
        var allowed = CharacterSet(charactersIn: "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789")
        allowed.insert(charactersIn: "-._~")
        func enc(_ s: String) -> String { s.addingPercentEncoding(withAllowedCharacters: allowed) ?? "" }
        var q = [("version", version), ("platform", platform == "Mac" ? "Mac (Apple Silicon)" : platform)]
        let rig = details.filter { $0.hasPrefix("Set: ") || $0.hasPrefix("Rig: ") }
        if !rig.isEmpty { q.append(("rig", rig.joined(separator: "\n"))) }
        let text = String(message.trimmingCharacters(in: .whitespacesAndNewlines).prefix(3000))
        if !text.isEmpty, kind != .idea { q.append((kind == .compliment ? "worked" : "didnt", text)) }
        return URL(string: HelpLinks.betaReport + q.map { "&\($0.0)=\(enc($0.1))" }.joined())
    }

    public static func mailto(subject: String, body: String) -> URL? {
        guard !address.isEmpty else { return nil }
        // only letters, digits and -._~ unescaped: mail apps differ in how they read + & = and line ends
        var allowed = CharacterSet.alphanumerics
        allowed.insert(charactersIn: "-._~")
        func enc(_ s: String) -> String {
            s.replacingOccurrences(of: "\r\n", with: "\n").replacingOccurrences(of: "\n", with: "\r\n")
                .addingPercentEncoding(withAllowedCharacters: allowed) ?? ""
        }
        return URL(string: "mailto:\(address)?subject=\(enc(subject))&body=\(enc(body))")
    }
}
