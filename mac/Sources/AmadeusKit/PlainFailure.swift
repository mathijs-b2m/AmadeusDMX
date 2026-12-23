// Why a show stopped, for people. The engine's own messages are sentences and shown as they are; an error of the
// program itself ("PermissionError: [Errno 13] …") says nothing to anyone: it stays in the log and the feedback.
// (windows/AmadeusKit/DjayHelp.cs does the same.)
import Foundation

public enum PlainFailure {
    public static func isRaw(_ why: String) -> Bool {
        why.trimmingCharacters(in: .whitespaces).range(
            of: #"^(Traceback \(most recent call last\)|([A-Za-z_]\w*\.)*[A-Z]\w*(Error|Exception|Warning)(:|$))"#,
            options: .regularExpression) != nil
    }

    /// `dj`: the DJ software the show followed, or nil (a track the engine played itself).
    public static func text(_ why: String, dj: String?) -> String {
        guard isRaw(why) else { return why }
        let what = dj.map { "The show with \($0) stopped because of an error in Amadeus DMX." }
            ?? "The show stopped because of an error in Amadeus DMX."
        return what + " Start it again. If it keeps stopping, tell us with Help ▸ Send Feedback. The Engine page has the details."
    }
}
