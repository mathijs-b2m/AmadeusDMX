// The phrases GPT-6.3 Astra cut itself are listed in place of the plan's; without them the plan's are.
import Foundation
import Testing

@testable import AmadeusKit

@Test func theWrittenPhrasesAreListed() throws {
    let json = #"""
    {"type": "hello", "track": "t", "duration": 100, "plan": [{"phrase": 0, "start": 0, "end": 100, "section": "drop"}],
     "written": [{"phrase": 0, "start": 0, "end": 40, "section": "intro", "role": "opening", "source": "astra", "heard": "a horn", "colours": [[1, 0.5, 0]], "rows": [["Heads", "rise"]]},
                 {"phrase": 1, "start": 40, "end": 100, "section": "drop", "role": "climax", "source": "astra", "heard": "all"}]}
    """#
    guard case .hello(let h) = try #require(FeedMessage.decode(Data(json.utf8))) else { Issue.record("not a hello"); return }
    #expect(h.plan.count == 1 && h.phrases.count == 2)
    #expect(h.listed(0, at: 41) == 1 && h.listed(0, at: 5) == 0)
    let d = h.phrases[0]
    #expect(d["heard"] == "a horn" && d.swatches == [[1, 0.5, 0]] && d.rows.map(\.0) == ["Heads"])
    var own = h
    own.written = []
    #expect(own.phrases.count == 1 && own.listed(3, at: 41) == 3)
}
