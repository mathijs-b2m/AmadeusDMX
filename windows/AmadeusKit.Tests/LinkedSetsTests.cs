// Linked fixtures (amadeus/rig/links.py): one light in several sets. The engine's answers as the app reads them,
// the link on a set file's fixture, and the `_loaded` stamp a composed set carries.
using AmadeusKit;

namespace AmadeusKit.Tests;

public class LinkedSetsTests
{
    [Fact]
    public void ASaveSaysWhereALinkedLightNowOverlaps()
    {
        var r = J.DecodeOrThrow(J.Utf8("""
            {"saved": true, "warnings": ["spot1 overlaps spot2", "in big: spot1 overlaps wash3"], "linked_sets": ["big"]}
            """), SaveResult.From);
        Assert.True(r.Saved);
        Assert.Equal(["big"], r.LinkedSets);
        Assert.Equal(["in big: spot1 overlaps wash3"], r.Elsewhere);
        Assert.Empty(J.DecodeOrThrow(J.Utf8("""{"saved": true}"""), SaveResult.From).Elsewhere);  // an older engine
    }

    [Fact]
    public void ACombinePlanDecodesWithItsRows()
    {
        var p = J.DecodeOrThrow(J.Utf8("""
            {"sets": ["a", "b"], "same": ["spot1"], "candidates": ["spot1", "par1"], "overlaps": ["b/par1 overlaps a/wash1"],
             "fixtures": [
               {"set": "a", "id": "spot1", "fixture": "acme/spot", "mode": "16ch", "universe": 1, "address": 1, "end": 16,
                "linked": true, "same_as": null, "new_id": null, "clash_with": null, "suggest": null},
               {"set": "b", "id": "spot1", "fixture": "acme/spot", "mode": "16ch", "universe": 1, "address": 1, "end": 16,
                "linked": true, "same_as": "a", "new_id": null, "clash_with": null, "suggest": null},
               {"set": "b", "id": "par1", "fixture": "acme/par", "mode": "8ch", "universe": 1, "address": 10, "end": 17,
                "linked": false, "same_as": null, "new_id": "par1-2", "clash_with": "a/wash1", "suggest": {"universe": 1, "address": 33}},
               {"set": "b", "id": "bar", "universe": 2, "address": null, "end": null, "linked": false}
             ]}
            """), CombinePlan.From);
        Assert.Equal(["a", "b"], p.Sets);
        Assert.Equal(["spot1", "par1"], p.Candidates);
        Assert.Equal(4, p.Fixtures.Count);
        Assert.Equal("a", p.Fixtures[1].SameAs);
        var par = p.Fixtures[2];
        Assert.Equal("b/par1", par.Key);
        Assert.Equal("par1-2", par.NewID);
        Assert.Equal("a/wash1", par.ClashWith);
        Assert.Equal(new CombinePlan.Spot(1, 33), par.Suggest);
        Assert.Null(p.Fixtures[3].Address);
        Assert.Null(p.Fixtures[3].Fixture);
        Assert.Null(p.Fixtures[3].Suggest);
    }

    [Fact]
    public void CopiesDuplicatesAndACombinationDecode()
    {
        var c = J.DecodeOrThrow(J.Utf8("""{"added": ["spot1"], "skipped": ["spot2: in big already"], "warnings": []}"""), CopyInResult.From);
        Assert.Equal(["spot1"], c.Added);
        Assert.Single(c.Skipped);

        var d = J.DecodeOrThrow(J.Utf8("""
            {"duplicates": [{"id": "spot1", "fixture": "acme/spot", "differs": ["address"],
              "members": [{"set": "a", "linked": false, "mode": "16ch", "universe": 1, "address": 1},
                          {"set": "b", "linked": true, "universe": null, "address": null}]}]}
            """), e => J.Req(e, "duplicates", J.ArrayOf(DuplicateLight.From)));
        Assert.Equal("spot1", d[0].Id);
        Assert.Equal(["address"], d[0].Differs);
        Assert.Equal(["a", "b"], d[0].Members.Select(m => m.Set));
        Assert.True(d[0].Members[1].Linked);
        Assert.Null(d[0].Members[1].Address);

        var r = J.DecodeOrThrow(J.Utf8("""{"name": "a+b", "fixtures": 12, "rigs": ["club"], "warnings": []}"""), CombineResult.From);
        Assert.Equal(("a+b", 12), (r.Name, r.Fixtures));
        Assert.Equal(["club"], r.Rigs);
    }

    [Fact]
    public void TheCombineBodyHasTheEnginesKeys()
    {
        var b = SetupAPI.CombineBody("a", ["b"], null, preview: true);
        Assert.Equal(["base", "others", "preview"], b.Keys);
        Assert.Equal(["base", "others", "same"], SetupAPI.CombineBody("a", ["b"], ["spot1"]).Keys);
    }

    [Fact]
    public void ASetKnowsTheOtherSetsItsLinkedLightsAreIn()
    {
        using var t = new TempWorkspace();
        t.Write("config/sets/small.json", """
            {"fixtures": [{"id": "spot1", "fixture": "acme/spot", "link": "l-1"}, {"id": "par1", "fixture": "acme/par"}]}
            """);
        t.Write("config/sets/big.json", """
            {"fixtures": [{"id": "spot1", "fixture": "acme/spot", "link": "l-1"}, {"id": "par1", "fixture": "acme/par"}]}
            """);
        t.Write("config/sets/club.json", """{"fixtures": [{"id": "front-spot", "fixture": "acme/spot", "link": "l-1"}]}""");
        var ws = t.Ws;
        Assert.Equal("l-1", ws.LoadSet("small")!.Fixtures[0].Link);
        Assert.Null(ws.LoadSet("small")!.Fixtures[1].Link);
        var linked = ws.LinkedWith("small");
        Assert.Equal(["spot1"], linked.Keys);
        Assert.Equal([new Workspace.LinkedCopy("big", "spot1"), new Workspace.LinkedCopy("club", "front-spot")],
                     linked["spot1"].OrderBy(c => c.Set));
        Assert.Empty(ws.LinkedWith("nothing"));
    }

    [Fact]
    public void AComposedSetSaysWhenItWasRead()
    {
        using var t = new TempWorkspace();
        t.Write("config/sets/small.json", """{"fixtures": []}""");
        var before = Workspace.LoadedStamp();
        var doc = JSONValue.ParseObject(t.Ws.Composed("", "small")!)!;
        var stamp = doc["_loaded"].Number!.Value;
        Assert.InRange(stamp, before - 1e9, before + 60e9);  // ns since 1970
        Assert.True(stamp > 1.7e18);
    }
}
