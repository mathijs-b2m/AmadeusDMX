import XCTest
@testable import AmadeusKit

/// A fixture made of several lights (a GigBAR: amadeus/library/parts.py): the editor draws one element per light,
/// along the bar, each picked and lit as the bar.
final class PartsTests: XCTestCase {
    func testAGigbarIsDrawnAsItsLights() throws {
        let gig = try JSONDecoder().decode(FixtureDefinition.self, from: Data(#"""
            {"kind": "moving_head", "manufacturer": "Chauvet", "model": "GigBAR Move", "physical": {"size_mm": [1100, 144, 449]},
             "modes": {"m": [{"attr": "red"}, {"attr": "color_macro", "default": 0}, {"attr": "pan"}, {"attr": "tilt"}]},
             "parts": {"m": [{"name": "Par 1", "kind": "par", "channels": [0], "at": -0.3},
                             {"name": "Derby 1", "kind": "effect", "channels": [1], "at": 0},
                             {"name": "Mover 1", "kind": "moving_head", "channels": [2, 3], "at": 0.4}]}}
            """#.utf8))
        let doc = try RigDocument(rig: "r", set: "s", data: Data(#"""
            {"stage": {"width_m": 8}, "fixtures": [{"id": "gig", "fixture": "chauvet/gigbar-move", "mode": "m", "x": 0.5, "y_m": 0, "z_m": 2, "mount": "stand"}]}
            """#.utf8))
        let els = RigElements.elements(doc) { _ in gig }
        XCTAssertEqual(els.map(\.id), ["gig/par-1", "gig/derby-1", "gig/mover-1"])
        XCTAssertEqual(els.map(\.kind), [.par, .par, .head])
        XCTAssertEqual(els.map(\.body), ["par", "effect", "moving_head"])
        XCTAssertTrue(els.allSatisfy { $0.partOf == "gig" })
        XCTAssertEqual(els[0].pos.x, 4 - 0.33, accuracy: 1e-9)   // along its 1.1 m bar
        XCTAssertEqual(els[2].pos.x, 4 + 0.44, accuracy: 1e-9)
    }
}
