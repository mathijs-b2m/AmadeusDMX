import XCTest
@testable import AmadeusKit

/// LED tubes (amadeus/library/fixtures.py tube): standing, they stand upright with their cells stacked from the base;
/// hung, they lie along the truss like a batten.
final class TubeTests: XCTestCase {
    private func def(_ json: String) throws -> FixtureDefinition {
        try JSONDecoder().decode(FixtureDefinition.self, from: Data(json.utf8))
    }

    func testKnownByNameOrShape() throws {
        let cells = #"{"m": [{"attr": "red", "head": 1}, {"attr": "red", "head": 2}]}"#
        let stick = try def(#"{"kind": "par_bar", "manufacturer": "Chauvet", "model": "Freedom Stick", "physical": {"size_mm": [161, 1550, 161]}, "modes": \#(cells)}"#)
        XCTAssertTrue(stick.isTube)
        XCTAssertEqual(stick.look, "tube")
        XCTAssertEqual(stick.barLength, 1.55, accuracy: 1e-9)
        let slim = try def(#"{"kind": "par_bar", "manufacturer": "X", "model": "Pixel Line", "physical": {"size_mm": [1000, 40, 45]}, "modes": \#(cells)}"#)
        XCTAssertTrue(slim.isTube)
        let batten = try def(#"{"kind": "par_bar", "manufacturer": "X", "model": "Batten", "physical": {"size_mm": [1000, 100, 100]}, "modes": \#(cells)}"#)
        XCTAssertFalse(batten.isTube)
    }

    func testAStandingTubeStandsUpright() throws {
        let stick = try def(#"{"kind": "par_bar", "manufacturer": "Chauvet", "model": "Freedom Stick", "physical": {"size_mm": [161, 1550, 161]}, "modes": {"m": [{"attr": "red", "head": 1}, {"attr": "red", "head": 2}]}}"#)
        let doc = try RigDocument(rig: "r", set: "s", data: Data(#"""
            {"stage": {"width_m": 8}, "fixtures": [{"id": "t", "fixture": "x/stick", "mode": "m", "x": 0.25, "y_m": 1, "z_m": 0, "mount": "floor"},
                                                   {"id": "h", "fixture": "x/stick", "mode": "m", "x": 0.5, "y_m": -1, "z_m": 4, "mount": "hang"}]}
            """#.utf8))
        let els = RigElements.elements(doc) { _ in stick }
        XCTAssertEqual(els[0].pos.x, 2, accuracy: 1e-9)
        XCTAssertEqual(els[1].pos.x, 2, accuracy: 1e-9)
        XCTAssertEqual(els[0].pos.z, 0.3875, accuracy: 1e-9)
        XCTAssertEqual(els[1].pos.z, 1.1625, accuracy: 1e-9)
        XCTAssertEqual(els[0].body, "tube")
        XCTAssertEqual(els[2].pos.z, 4, accuracy: 1e-9)   // hung: along the truss
        XCTAssertNotEqual(els[2].pos.x, els[3].pos.x)
        // what a click takes hold of: the standing tube from its foot up, the hung one along its truss
        let held = RigElements.span(doc.fixtures[0], stick, width: 8), hung = RigElements.span(doc.fixtures[1], stick, width: 8)
        XCTAssertEqual(held.from.z, 0, accuracy: 1e-9)
        XCTAssertEqual(held.to.z, 1.55, accuracy: 1e-9)
        XCTAssertEqual(held.to.x, held.from.x, accuracy: 1e-9)
        XCTAssertEqual(hung.to.x - hung.from.x, 1.55, accuracy: 1e-9)
    }
}
