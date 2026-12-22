import Foundation
import Testing

@testable import AmadeusLink

@Test func linkKeepsItsCode() async throws {
    let name = "link-code-\(UUID().uuidString)"
    let d = try #require(UserDefaults(suiteName: name))
    defer { d.removePersistentDomain(forName: name) }
    let code = await LinkServer.keptCode(d)
    #expect(code.count == 4)
    #expect(await LinkServer.keptCode(d) == code)
}

@Test func aWrongCodeWaits() {
    var b = CodeBrake()
    #expect(b.allows("a", now: 10))
    b.wrong("a", now: 10)
    #expect(!b.allows("a", now: 12) && b.allows("b", now: 12) && b.allows("a", now: 13))
}
