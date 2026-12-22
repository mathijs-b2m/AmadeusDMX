import Foundation
import Testing

@testable import AmadeusKit

@Test func theLastDJAndTheirCodeAreRemembered() throws {
    let name = "known-djs-\(UUID().uuidString)"
    let d = try #require(UserDefaults(suiteName: name))
    defer { d.removePersistentDomain(forName: name) }
    let k = KnownDJs(d)
    #expect(k.code(of: "A") == nil && k.pick(from: ["A", "B"]) == nil && k.pick(from: ["A"]) == "A")
    k.remember("A", code: "1234")
    k.remember("B", code: "5678")
    #expect(k.code(of: "A") == "1234" && k.pick(from: ["A", "B"]) == "B" && k.pick(from: ["A", "C"]) == nil)
    k.remember("B", code: "0001")
    #expect(KnownDJs(d).code(of: "B") == "0001")
}
