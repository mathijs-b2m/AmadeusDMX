// The track card's picture moves with the show (CardGlow.swift).
import XCTest
@testable import AmadeusKit

final class CardGlowTests: XCTestCase {
    func testTheGlowTakesTheRigsColoursSideBySide() {
        let g = CardGlow()
        let fx: [[Float]] = [[1, 1, 0, 0], [1, 1, 0, 0], [1, 0, 0, 1], [0.5, 0, 0, 1]]
        for _ in 0..<60 { g.step(fx, dt: 1 / 30) }
        XCTAssertEqual(g.left.r, 1, accuracy: 0.01)
        XCTAssertEqual(g.right.b, 1, accuracy: 0.01)
        XCTAssertGreaterThan(g.level, 0.95)
    }

    func testItHitsAtOnceAndFadesGently() {
        let g = CardGlow()
        for _ in 0..<30 { g.step([[1, 1, 1, 1], [1, 1, 1, 1]], dt: 1 / 30) }
        g.step([[0, 0, 0, 0], [0, 0, 0, 0]], dt: 1 / 30)
        XCTAssertGreaterThan(g.level, 0.85)  // (no blink to dark)
        for _ in 0..<30 { g.step([[0, 0, 0, 0], [0, 0, 0, 0]], dt: 1 / 30) }
        XCTAssertLessThan(g.level, 0.1)
        g.step([[1, 1, 1, 1], [1, 1, 1, 1]], dt: 1 / 30)
        XCTAssertGreaterThan(g.level, 0.95)  // the next hit lands at once
    }

    func testNoShowFadesOut() {
        let g = CardGlow()
        for _ in 0..<10 { g.step([[1, 1, 0, 1]], dt: 1 / 30) }
        for _ in 0..<60 { g.step(nil, dt: 1 / 30) }
        XCTAssertLessThan(g.level, 0.01)
    }
}
