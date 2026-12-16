// The test bench's model: one control for all, each light its own, channels set by hand.
using AmadeusKit;
using Xunit;

namespace AmadeusKit.Tests;

public class BenchModelTests
{
    static BenchFixture Can(string id, string refusal = "") => new() { Fixture = id, Name = "Head", Refusal = refusal, Address = 1 };

    static BenchModel Bench()
    {
        var b = new BenchModel();
        b.Read([Can("mac1"), Can("led1"), Can("smoke", "Not tested: a smoke machine")]);
        foreach (var f in b.Fixtures) b.Add(f);
        return b;
    }

    static void Reply(BenchModel b, int[] played) =>
        b.Apply(b.Orders(), [.. b.Lights.Select(l => new BenchSent(l.Id, played, played,
            [.. l.Hand.Where(h => h.Value.Then == played[h.Key]).Select(h => new[] { h.Key, h.Value.Value, h.Value.Then })]))]);

    [Fact]
    public void OneControlForAllLeavesEachLightItsOwn()
    {
        var b = Bench();
        Assert.Equal(["mac1", "led1"], b.Lights.Select(l => l.Id));  // what can't be lit isn't added
        b.SetLook(b.Lights[1], l => l with { Pan = 20 });
        b.SetAll(l => l with { Dimmer = 1 });
        Assert.Equal([(1.0, 0.0), (1.0, 20.0)], b.Lights.Select(l => (l.Look.Dimmer, l.Look.Pan)));
    }

    [Fact]
    public void OnlyAndBlackoutDarkenWithoutSwitchingOff()
    {
        var b = Bench();
        b.Only = "led1";
        Assert.Equal([false, true], b.Orders().Select(o => o.On));
        b.Blackout = true;
        Assert.DoesNotContain(b.Orders(), o => o.On);
        b.Only = null; b.Blackout = false;
        Assert.All(b.Orders(), o => Assert.True(o.On));
    }

    [Fact]
    public void AHazerKeepsGoingInABlackoutAndStopsWithTheBench()
    {
        var b = Bench();
        var hazer = Can("haze") with { Smoke = new("haze", 1) };
        b.Read([.. b.Fixtures, hazer]);
        b.Add(hazer);
        var l = b.Lights[^1];
        b.SetLook(l, x => x with { Smoke = 1 });
        b.Blackout = true; b.Only = "mac1";
        Assert.True(b.Orders()[^1].On);
        b.Stop();
        Assert.Equal(0, l.Look.Smoke);
    }

    [Fact]
    public void AChannelSetByHandIsLetGoWhenTheLookTakesItBack()
    {
        var b = Bench();
        Reply(b, [100, 0]);
        var l = b.Lights[0];
        b.SetChannel(l, 0, 30);
        Assert.Equal(30, l.Value(0));
        Reply(b, [100, 50]);  // another channel moved: it holds
        Assert.Equal(30, l.Value(0));
        Reply(b, [200, 50]);
        Assert.Equal(200, l.Value(0));
        b.SetChannel(l, 0, 200);  // what the look plays already: nothing by hand
        Assert.Empty(l.Hand);
    }

    [Fact]
    public void ALightFollowsAnotherAsCloneOrMirror()
    {
        var b = new BenchModel();
        b.Read([Can("a") with { Lamp = true }, Can("b") with { Lamp = true }, Can("c"), Can("d")]);
        foreach (var f in b.Fixtures) b.Add(f);
        var (a, second, c, d) = (b.Lights[0], b.Lights[1], b.Lights[2], b.Lights[3]);
        b.Follow(c, new("b", true));
        Assert.Equal(["a", "d"], b.Leads(second).Select(l => l.Id));  // none that follows another itself
        b.Follow(second, new("a", true));                             // what followed it goes along
        Assert.Equal(new BenchFollow("a", false), c.Follows);
        b.Follow(d, new("c", false));                                 // refused: it follows one itself
        Assert.Null(d.Follows);
        b.SetLook(a, l => l with { Pan = 30, Dimmer = 1 });
        Assert.Equal(new BenchFollow("a", true), b.Orders()[1].Follows);
        b.Remove("a");                                                // on its own again, as it stood
        Assert.Null(second.Follows);
        Assert.Equal((-30.0, 1.0), (second.Look.Pan, second.Look.Dimmer));
        Assert.Equal(30.0, c.Look.Pan);
    }

    [Fact]
    public void ALightThatLeftTheSetLeavesTheBench()
    {
        var b = Bench();
        b.Read([Can("led1")]);
        Assert.Equal(["led1"], b.Lights.Select(l => l.Id));
    }
}
