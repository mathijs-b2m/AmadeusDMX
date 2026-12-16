// Flight cases (amadeus/rig/trusses.py; mac/Tests/AmadeusKitTests/FlightCaseTests.swift): a road case on the floor
// carrying one or two fixtures on its lid, and what the Windows editor does with one.
using System.Numerics;
using AmadeusDMX;

namespace AmadeusKit.Tests;

public class FlightCaseTests
{
    static PlacedFixture Fx(RigEditorModel e, string id) => e.Doc.Fixtures.First(f => f.Id == id);
    static Truss Tr(RigEditorModel e, string id) => e.Doc.Trusses.First(t => t.Id == id);

    [Fact]
    public void Kind()
    {
        var c = Truss.FlightCase("case1", 1, 0.6, 0.7, 1.5, 2);
        Assert.True(c.IsCase);
        Assert.False(c.IsStand || c.IsScaffold || c.IsLoop);
        Assert.Null(c.LightAim);  // in front of the stage, yet not aimed down
        var back = Truss.From(c.ToJSON());
        Assert.True(back.IsCase);
        Assert.Equal(0.6, back.CaseDepth);
    }

    [Fact]
    public void Spots()
    {
        var c = Truss.FlightCase("c", 1, 0.6, 0.7, 2, 0);
        Assert.Equal(0, c.CaseSpot(0.05));
        Assert.Equal(0.25, c.CaseSpot(0.4));
        Assert.Equal(-0.25, c.CaseSpot(0.1, [0.25]));
        Assert.Equal(-0.25, c.CaseSpot(-0.3, [0]));
    }

    /// The Mac's editor self test (16.): three heads dropped on a case, two stand on its lid, the third in front of it;
    /// a full case takes no third; the heads follow the case.
    [Fact]
    public void TwoHeadsStandOnItsLidAThirdIsRefused()
    {
        using var w = new EditorWorkspace();
        var e = w.Editor();
        var W = e.Doc.Width;
        e.AddCase(1, 0.6, 0.7);
        var cid = e.Selection!.Value.TrussId!;
        var c = Tr(e, cid);
        Assert.True(c.IsCase);
        Assert.Equal(0.7 + RigEditorModel.Ground(e.Doc.Stage, c.XM, c.YM), c.ZM, 2);
        Assert.Equal(-0.6, c.YM, 6);
        Assert.True(c.XM < W / 2);  // the first one left of the booth
        // from low in front, so the ray meets the case before any truss above it
        var eye = new Vector3((float)c.XM, (float)(c.YM + 6), (float)(c.ZM + 1.2));
        var dir = Vector3.Normalize(new Vector3((float)c.XM, (float)c.YM, (float)c.ZM) - eye);
        Assert.True(e.Drop(RigEditorModel.Payload(["sharpy1", "sharpy2", "sharpy3"]), eye, dir));
        var on = e.Doc.Fixtures.Where(f => f.Truss == cid).ToList();
        Assert.Equal(2, on.Count);
        Assert.Equal([-0.25, 0.25], on.Select(f => Math.Round(f.TrussPos!.Value * 100) / 100).Order());
        Assert.All(on, f =>
        {
            Assert.Equal(c.ZM + Truss.CaseTop, f.ZM, 2);
            Assert.Equal("stand", f.Mount);
            Assert.Equal("top", f.Side);
        });
        Assert.Null(Fx(e, "sharpy3").Truss);  // the third lands in front of it
        Assert.True(Fx(e, "sharpy3").YM > c.YM);

        e.Message = null;
        e.Attach("sharpy3", cid);
        Assert.Null(Fx(e, "sharpy3").Truss);  // a full case takes no third
        Assert.NotNull(e.Message);

        e.UpdateTruss(cid, "Move", t => { t.XM += 1; t.RotDeg = 90; });
        Assert.All(e.Doc.Fixtures.Where(f => f.Truss == cid), f =>
        {
            Assert.Equal(Tr(e, cid).XM, f.Position(W).X, 2);
            Assert.Equal(90, f.RotDeg, 2);
        });

        e.AddCase(1, 0.6, 0.7);  // the next one right of the booth
        Assert.True(Tr(e, e.Selection!.Value.TrussId!).XM > W / 2);
    }

    [Fact]
    public void AddingFixturesToACaseFillsOnlyItsRoom()
    {
        using var w = new EditorWorkspace();
        var e = w.Editor();
        e.AddCase(1.2, 0.6, 0.9);
        var cid = e.Selection!.Value.TrussId!;
        var before = e.Doc.Fixtures.Count;
        e.AddFixtures("dts/katana", "Extended", 3);
        Assert.Equal(before + 3, e.Doc.Fixtures.Count);
        var on = e.Doc.Fixtures.Where(f => f.Truss == cid).Select(f => f.TrussPos!.Value).Order().ToList();
        Assert.Equal([-0.3, 0.3], on.Select(u => Math.Round(u * 100) / 100));
    }
}
