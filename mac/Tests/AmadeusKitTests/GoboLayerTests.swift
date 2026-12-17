import Foundation
import Testing
@testable import AmadeusKit

/// The gobo in a beam (amadeus/engine/realism.py): what lies over it, the second wheel and the animation wheel.
@Test func goboLayersDecode() throws {
    let json = #"{"type": "frame", "t": 1, "gobo": [[3, 4, 0, 0, 0, 0, -2, -0.14, 1, 0.12], [-1, 2, 0.5, 0, 0, 0], null]}"#
    let f = try JSONDecoder().decode(Frame.self, from: Data(json.utf8))
    let g = try #require(f.gobo[0])
    #expect(g.layerPicture == -2 && abs(g.layerScroll + 0.14) < 1e-6 && g.animation && abs(g.animationTurn - 0.12) < 1e-6)
    let old = try #require(f.gobo[1])   // an engine sending six: nothing over it
    #expect(old.layerPicture == -1 && !old.animation && old.layerScroll == 0)
    #expect(f.gobo[2] == nil)
}
