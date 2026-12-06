import XCTest
@testable import AmadeusKit

/// Flight cases (amadeus/rig/trusses.py): a road case on the floor carrying one or two fixtures on its lid.
final class FlightCaseTests: XCTestCase {
    func testKind() throws {
        let c = Truss.flightCase(id: "case1", length: 1, depth: 0.6, height: 0.7, xM: 1.5, yM: 2)
        XCTAssertTrue(c.isCase)
        XCTAssertFalse(c.isStand || c.isScaffold || c.isLoop)
        XCTAssertNil(c.lightAim)  // in front of the stage, yet not aimed down
        let json = try JSONEncoder().encode(c)
        let back = try JSONDecoder().decode(Truss.self, from: json)
        XCTAssertTrue(back.isCase)
        XCTAssertEqual(back.caseDepth, 0.6)
    }

    func testSpots() {
        let c = Truss.flightCase(id: "c", length: 1, depth: 0.6, height: 0.7, xM: 2, yM: 0)
        XCTAssertEqual(c.caseSpot(0.05), 0)
        XCTAssertEqual(c.caseSpot(0.4), 0.25)
        XCTAssertEqual(c.caseSpot(0.1, others: [0.25]), -0.25)
        XCTAssertEqual(c.caseSpot(-0.3, others: [0]), -0.25)
    }
}
