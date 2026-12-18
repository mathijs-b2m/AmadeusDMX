// The genre's artwork behind the track card (GenreArt.swift).
import XCTest
@testable import AmadeusKit

final class GenreArtTests: XCTestCase {
    private func deck(_ n: Int, play: Bool, vol: Double) -> DeckInfo {
        DeckInfo(deck: n, track: "t\(n)", vol: vol, play: play, ready: true, status: nil, genre: "amapiano", style: nil)
    }

    func testTheLoudestPlayingDeckIsShown() {
        XCTAssertEqual(GenreArt.active([deck(1, play: true, vol: 0.4), deck(2, play: true, vol: 0.9)])?.deck, 2)
        XCTAssertEqual(GenreArt.active([deck(1, play: true, vol: 0.4), deck(2, play: false, vol: 1)])?.deck, 1)
        XCTAssertNil(GenreArt.active([deck(1, play: false, vol: 1)]))
    }

    func testTheBannerStaysWhenNothingPlays() {
        let decks = [deck(1, play: false, vol: 0.2), deck(2, play: false, vol: 0.9)]
        XCTAssertEqual(GenreArt.shown(decks, last: 1)?.deck, 1)  // the deck it showed, paused
        XCTAssertEqual(GenreArt.shown(decks, last: nil)?.deck, 2)  // nothing yet: the loudest
        XCTAssertEqual(GenreArt.shown([deck(1, play: false, vol: 1), deck(2, play: true, vol: 0.1)], last: 1)?.deck, 2)
        XCTAssertNil(GenreArt.shown([], last: 1))
    }

    func testATrackKeepsItsPictureAndTracksSpreadOverThem() {
        let pics = (1...3).map { URL(fileURLWithPath: "/a/0\($0).jpg") }
        let t = "Kabza De Small - Track"
        XCTAssertEqual(GenreArt.pick(pics, track: t), GenreArt.pick(pics.reversed(), track: t))
        XCTAssertEqual(Set((0..<30).compactMap { GenreArt.pick(pics, track: "track \($0)") }).count, 3)
        XCTAssertNil(GenreArt.pick([], track: t))
    }

    func testTheBannerSplitsArtistAndTitle() {
        XCTAssertEqual(GenreArt.titleParts("Kabza De Small, Zawadi - Imithandazo - Remix").artist, "Kabza De Small, Zawadi")
        XCTAssertEqual(GenreArt.titleParts("Kabza De Small, Zawadi - Imithandazo - Remix").title, "Imithandazo - Remix")
        XCTAssertEqual(GenreArt.titleParts("Nektunez – Ameno Amapiano").artist, "Nektunez")
        XCTAssertEqual(GenreArt.titleParts("Untitled").title, "Untitled")
        XCTAssertEqual(GenreArt.titleParts("Untitled").artist, "")
    }

    func testTheBannerWritesTheGenreProperly() {
        XCTAssertEqual(GenreArt.title("amapiano"), "Amapiano")
        XCTAssertEqual(GenreArt.title("hiphop"), "Hip-Hop")
        XCTAssertEqual(GenreArt.title("dnb"), "Drum & Bass")
        XCTAssertEqual(GenreArt.title("edm"), "EDM")
    }

    func testTheChipsFoldOnlyWhenEveryStepIsDone() {
        XCTAssertTrue(GenreArt.ready(["done", "done", "n/a", "done"]))
        XCTAssertFalse(GenreArt.ready(["done", "running", "done"]))
        XCTAssertFalse(GenreArt.ready(["done", "failed"]))
        XCTAssertFalse(GenreArt.ready(["done", nil]))
        XCTAssertFalse(GenreArt.ready([]))
    }

    func testTheHashIsWindowsOwn() {  // (GenreArtTests.cs checks the same numbers)
        XCTAssertEqual(GenreArt.fnv1a(""), 2_166_136_261)
        XCTAssertEqual(GenreArt.fnv1a("a"), 0xE40C_292C)
    }

    func testTheRepositoryHasAmapianoArt() throws {
        let folder = try XCTUnwrap(GenreArt.folder())
        XCTAssertFalse(GenreArt.pictures("amapiano", in: folder).isEmpty)
        XCTAssertNil(GenreArt.picture(genre: "no-such-genre", track: "x", folder: folder))
    }
}
