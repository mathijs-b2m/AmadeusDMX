import Testing
@testable import AmadeusKit

@Test func aRawErrorIsSaidInPlainWords() {
    let raw = #"PermissionError: [Errno 13] Permission denied: 'C:\\Program Files\\x.py'"#
    #expect(PlainFailure.isRaw(raw))
    #expect(PlainFailure.isRaw("websockets.exceptions.ConnectionClosedError: gone"))
    #expect(PlainFailure.isRaw("KeyError"))
    #expect(!PlainFailure.text(raw, dj: "djay Pro").contains("Errno"))
    #expect(PlainFailure.text(raw, dj: "djay Pro").hasPrefix("The show with djay Pro stopped"))
    // the engine's own sentences stay as they are
    let said = "VirtualDJ's port (9123) is taken by another program on this computer: close it and try again."
    #expect(PlainFailure.text(said, dj: "VirtualDJ") == said)
}
