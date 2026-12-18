// The track card's picture moves with the show (mac/Tests/AmadeusKitTests/CardGlowTests.swift).
namespace AmadeusKit.Tests;

public class CardGlowTests
{
    [Fact]
    public void TheGlowTakesTheRigsColoursSideBySide()
    {
        var g = new CardGlow();
        float[][] fx = [[1, 1, 0, 0], [1, 1, 0, 0], [1, 0, 0, 1], [0.5f, 0, 0, 1]];
        for (var i = 0; i < 60; i++) g.Step(fx, 1 / 30.0);
        Assert.Equal(1, g.Left.R, 2);
        Assert.Equal(1, g.Right.B, 2);
        Assert.True(g.Level > 0.95);
    }

    [Fact]
    public void ItHitsAtOnceAndFadesGently()
    {
        var g = new CardGlow();
        float[][] on = [[1, 1, 1, 1], [1, 1, 1, 1]], off = [[0, 0, 0, 0], [0, 0, 0, 0]];
        for (var i = 0; i < 30; i++) g.Step(on, 1 / 30.0);
        g.Step(off, 1 / 30.0);
        Assert.True(g.Level > 0.85);  // (no blink to dark)
        for (var i = 0; i < 30; i++) g.Step(off, 1 / 30.0);
        Assert.True(g.Level < 0.1);
        g.Step(on, 1 / 30.0);
        Assert.True(g.Level > 0.95);  // the next hit lands at once
    }

    [Fact]
    public void PerformOnlyReadsTheLightsInShort()
    {
        var m = Assert.IsType<GlowMessage>(FeedMessage.Decode("""{"type":"glow","fx":[[0.5,1,0,0],[0.2,0,0,1]]}"""));
        Assert.Equal(2, m.Fx.Length);
        var g = new CardGlow();
        for (var i = 0; i < 60; i++) g.Step(m.Fx, 1 / 30.0);
        Assert.Equal(1, g.Left.R, 2);
        Assert.Equal(1, g.Right.B, 2);
    }

    [Fact]
    public void NoShowFadesOut()
    {
        var g = new CardGlow();
        for (var i = 0; i < 10; i++) g.Step([[1, 1, 0, 1]], 1 / 30.0);
        for (var i = 0; i < 60; i++) g.Step(null, 1 / 30.0);
        Assert.True(g.Level < 0.01);
    }
}
