import Foundation
import XCTest
@testable import AmadeusKit

/// Linked fixtures (amadeus/rig/links.py): the `_loaded` stamp a composed set carries.
final class LinkedTests: XCTestCase {
    private func doc(_ stamp: Double) throws -> RigDocument {
        let json = #"{"_loaded": \#(stamp), "fixtures": [{"id": "beam1", "fixture": "claypaky/sharpy", "mode": "Vector", "universe": 1, "address": 1, "link": "l-1"}]}"#
        return try RigDocument(rig: "club", set: "kit", data: Data(json.utf8))
    }

    func testTwoReadsOfTheSameFileAreTheSameDocument() throws {
        XCTAssertEqual(try doc(1_000), try doc(2_000))  // else a clean editor reloads, a dirty one says "changed on disk"
    }

    func testTheStampGoesBackOnSave() throws {
        let out = try JSONDecoder().decode([String: JSONValue].self, from: try doc(1_765_000_000_000_000_000).json())
        XCTAssertEqual(out["_loaded"]?.number, 1_765_000_000_000_000_000)
        XCTAssertEqual(out["fixtures"]?.array?.first?.object?["link"]?.string, "l-1")
    }
}
