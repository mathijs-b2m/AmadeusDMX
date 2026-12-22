// The DJ laptops this computer paired with, and their codes: starting the show again doesn't ask for them again.
// (Amadeus Link keeps its code until its New Code is pressed.) Windows: KnownDJs.cs.
import Foundation

public struct KnownDJs {
    private let defaults: UserDefaults

    public init(_ defaults: UserDefaults = .standard) { self.defaults = defaults }

    /// The code last used with this DJ laptop.
    public func code(of dj: String) -> String? {
        (defaults.dictionary(forKey: "djCodes")?[dj] as? String).flatMap { $0.count == 4 ? $0 : nil }
    }

    public func remember(_ dj: String, code: String) {
        var codes = defaults.dictionary(forKey: "djCodes") ?? [:]
        codes[dj] = code
        defaults.set(codes, forKey: "djCodes")
        defaults.set(dj, forKey: "lastDJ")
    }

    /// Who to choose of the DJs nearby: the last one used, else the only one.
    public func pick(from found: [String]) -> String? {
        if let last = defaults.string(forKey: "lastDJ"), found.contains(last) { return last }
        return found.count == 1 ? found[0] : nil
    }
}
