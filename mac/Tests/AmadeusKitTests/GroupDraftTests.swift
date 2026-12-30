// The rig editor's Group field: picking fixtures never changes a group, typing does.
import Testing

@testable import AmadeusKit

@Test func pickingAnotherFixtureLeavesTheGroupsAlone() {
    // from a head in a group to one without, and back; SwiftUI may report the group or the fixture first
    for (from, to) in [("5", ""), ("", "55"), ("5", "55")] {
        for groupFirst in [true, false] {
            var d = GroupDraft()
            d.load(["a"], group: from)
            if groupFirst { d.follow(["b"], group: to) }
            let kept = d.commit()
            #expect(kept == nil)
            d.load(["b"], group: to)
            if !groupFirst { d.follow(["b"], group: to) }
            #expect(d.text == to && d.ids == ["b"] && !d.edited)
        }
    }
}

@Test func anAutomaticGroupGoesByItsName() {
    let groups = [LightGroup(name: "back", heads: true, ids: ["fx7", "fx8"]),
                  LightGroup(name: "front", heads: true, ids: ["mac3"]),
                  LightGroup(name: "front 2", heads: true, ids: ["mac3"]),  // (cells in two rows)
                  LightGroup(name: "55", heads: true, ids: ["bar1"], auto: false)]
    #expect(LightGroup.automatic(["fx7"], in: groups) == "back")
    #expect(LightGroup.automatic(["fx7", "fx8"], in: groups) == "back")
    #expect(LightGroup.automatic(["fx7", "mac3"], in: groups) == nil)  // different ones
    #expect(LightGroup.automatic(["mac3"], in: groups) == "front, front 2")
    #expect(LightGroup.automatic(["bar1"], in: groups) == nil)  // by hand
    #expect(LightGroup.automatic([], in: groups) == nil && LightGroup.automatic(["fx7"], in: []) == nil)
}

@Test func aTypedNameGoesToTheFixturesItWasTypedFor() throws {
    var d = GroupDraft()
    d.load(["a"], group: "5")
    d.text = " floor "
    d.follow(["b"], group: "")  // another fixture picked without Return
    let typed = d.commit()
    let kept = try #require(typed)
    #expect(kept.ids == ["a"] && kept.name == "floor")
    let again = d.commit()
    #expect(again == nil)  // once
}

@Test func aGroupChangedElsewhereIsShownAndNotPutBack() {
    var d = GroupDraft()
    d.load(["a"], group: "5")
    d.follow(["a"], group: "55")  // the menu, the Groups table, undo
    #expect(d.text == "55" && !d.edited)
}

@Test func emptyingTheFieldGoesBackToAutomaticButNotOverMixedGroups() throws {
    var d = GroupDraft()
    d.load(["a"], group: "5")
    d.text = ""
    let emptied = d.commit()
    #expect(try #require(emptied).name == "")
    d.load(["a", "b"], group: nil)
    #expect(!d.edited)
}
