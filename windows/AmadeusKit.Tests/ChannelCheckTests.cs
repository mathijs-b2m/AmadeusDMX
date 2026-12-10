// The DMX mapper's check, channel by channel: what the others hold while one sweeps, and what an answer makes a
// channel. The description is the engine's (amadeus/library/mapper.py describe) for a fixture made from a layout
// (mac/Tests/AmadeusKitTests/ChannelCheckTests.swift).
namespace AmadeusKit.Tests;

public class ChannelCheckTests
{
    static FixtureMapping Mapping() => J.DecodeOrThrow(J.Utf8("""
        {"key":"chegit/spot","name":"Chegit Spot","mode":"9ch","kind":"moving_head","kinds":{"par":"Par / wash / effect","moving_head":"Moving head"},
         "roles":[{"role":"dimmer","label":"Dimmer","group":"Intensity","cell":true,"light":true,"check":255},
                  {"role":"color_wheel","label":"Colour wheel","group":"Colour","cell":false,"light":false,"check":0},
                  {"role":"pan","label":"Pan","group":"Position","cell":false,"light":false,"check":128},
                  {"role":"tilt","label":"Tilt","group":"Position","cell":false,"light":false,"check":128}],
         "channels":[{"n":1,"attr":"pan","role":"pan","cell":0,"value":0,"name":"Pan","ranges":[]},
                     {"n":2,"attr":"tilt","role":"tilt","cell":0,"value":0,"name":"Tilt","ranges":[]},
                     {"n":3,"attr":"color_wheel","role":"color_wheel","cell":0,"value":0,"name":"Colour wheel","ranges":[[0,9,"open / white"]]},
                     {"n":4,"attr":"gobo","role":"hold","cell":0,"value":5,"name":"Gobo","ranges":[]},
                     {"n":5,"attr":"dimmer","role":"dimmer","cell":0,"value":0,"name":"Dimmer","ranges":[]}],
         "plays":true,"mapped":false,"refusal":"","made":true,"checked":false,
         "check":[{"answer":"Turns left and right","role":"pan"},{"answer":"Tilts up and down","role":"tilt"},
                  {"answer":"Gobos change","role":"hold","attr":"gobo","value":0},{"answer":"Nothing I can see","role":"hold","value":0}],
         "wheel":[{"name":"open","from":0,"to":15,"rgb":[1.0,1.0,1.0]},{"name":"red","from":16,"to":31,"rgb":[1.0,0.0,0.0]}]}
        """), FixtureMapping.From);

    [Fact]
    public void TheOthersKeepTheLightOnWhileOneSweeps()
    {
        var m = Mapping();
        Assert.True(m.Made && !m.Checked && m.Wheel.Count == 2);
        Assert.Equal([128, 128, 77, 5, 255], m.CheckValues(2, 77));  // head centred, gobo held, dimmer up
        Assert.Equal([4], m.LightChannels);
        Assert.True(new MapperModel { Mapping = m }.NeedsCheck);
    }

    [Fact]
    public void AnAnswerMakesTheChannel()
    {
        var m = new MapperModel { Mapping = Mapping() };
        m.Answer(m.Mapping!.Check[1], 0);  // channel 1 tilts: the manual had pan and tilt swapped
        Assert.Equal("tilt", m.Mapping!.Channels[0].Role);
        m.Answer(m.Mapping.Check[2], 2);  // channel 3 is the gobo wheel
        Assert.True(m.Mapping.Channels[2] is { Role: "hold", Attr: "gobo", Value: 0 });
        m.Answer(m.Mapping.Check[3], 3);  // channel 4 does nothing: not the gobo any more
        Assert.True(m.Mapping.Channels[3] is { Role: "hold", Attr: "channel_4" });
    }

    [Fact]
    public void AColourWheelGetsTheUsualSlotsUntilNamed()
    {
        var m = Mapping() with { Wheel = [] };
        var a = new FixtureMapping.Answer("Colours change", "color_wheel", null, null);
        var w = m.Answered(a, 3).Wheel;
        Assert.Equal(8, w.Count);
        Assert.Equal(("orange", 112, 127), (w[7].Name, w[7].From, w[7].To));
        Assert.Equal(0, m.Answered(a, 3).Channels[3].Cell);
    }

    [Fact]
    public void AMappingReadFromAManualSavesItsChartAndWheel()
    {
        var m = Mapping();
        Assert.Null(m.Manual);
        Assert.False(SetupAPI.MappingBody(m, false, false).ContainsKey("manual"));
        var read = m with { Manual = new("mini.pdf", "9 channel", [new("9 channel", 9), new("11 channel", 11)]) };
        var body = SetupAPI.MappingBody(read, false, false);
        Assert.True(body.ContainsKey("wheel"));   // the manual's colours go along, unasked
        var json = System.Text.Json.JsonSerializer.Serialize(body["manual"]);
        Assert.Contains("\"file\":\"mini.pdf\"", json);
        Assert.Equal(m.Channels.Count, System.Text.Json.JsonDocument.Parse(json).RootElement.GetProperty("channels").GetArrayLength());
        var decoded = J.DecodeOrThrow(J.Utf8("""{"file":"a.pdf","mode":"13CH","modes":[{"name":"13CH","channels":13}]}"""),
                                      FixtureMapping.ManualSource.From);
        Assert.Equal(("a.pdf", "13CH", 13), (decoded.File, decoded.Mode, decoded.Modes[0].Channels));
    }

    [Fact]
    public void NamedColoursAreSavedWithoutTheCheck()
    {
        var m = Mapping();
        Assert.False(SetupAPI.MappingBody(m, false, false).ContainsKey("wheel"));
        Assert.True(SetupAPI.MappingBody(m, false, true).ContainsKey("wheel"));   // Colours…: named, not checked
        Assert.True(SetupAPI.MappingBody(m, true, false).ContainsKey("wheel"));
        Assert.False(SetupAPI.MappingBody(m with { Wheel = [] }, false, true).ContainsKey("wheel"));
        var noWheel = m with { Channels = [.. m.Channels.Where(c => c.Role != "color_wheel")] };
        Assert.False(SetupAPI.MappingBody(noWheel, true, true).ContainsKey("wheel"));
    }

    [Fact]
    public void ColoursOpensOnTheUsualWheelAndSavesOnlyAChange()
    {
        var loaded = Mapping().Wheel;
        Assert.True(FixtureMapping.SameWheel(loaded, Mapping().Wheel));  // decoded twice: equal by value
        var mm = new MapperModel { Mapping = Mapping() };
        Assert.Equal(7, mm.OpenWheel());  // the first colour's middle, the wheel as it was
        Assert.True(FixtureMapping.SameWheel(loaded, mm.Mapping!.Wheel));
        mm.SetSlot(1, sl => sl with { Name = "orange" });
        Assert.False(FixtureMapping.SameWheel(loaded, mm.Mapping.Wheel));

        var empty = new MapperModel { Mapping = Mapping() with { Wheel = [] } };
        Assert.Equal(7, empty.OpenWheel());
        Assert.Equal(8, empty.Mapping!.Wheel.Count);
    }

    [Fact]
    public void ARingGetsItsOwnUsualColoursAndIsSavedLikeTheWheel()
    {
        var m = Mapping() with { Wheel = [] };
        Assert.Empty(m.Ring);  // no "ring" from the engine: none
        var a = new FixtureMapping.Answer("Ring colours change", "ring_color", null, null);
        var answered = m.Answered(a, 3);
        Assert.Equal(8, answered.Ring.Count);
        Assert.Equal(("off", 0, 15), (answered.Ring[0].Name, answered.Ring[0].From, answered.Ring[0].To));
        Assert.Equal("white", answered.Ring[7].Name);
        Assert.Empty(answered.Wheel);  // the wheel is left alone
        Assert.False(SetupAPI.MappingBody(answered, false, false, false).ContainsKey("ring"));
        Assert.True(SetupAPI.MappingBody(answered, false, false, true).ContainsKey("ring"));
        Assert.True(SetupAPI.MappingBody(answered, true, false, false).ContainsKey("ring"));
        Assert.False(SetupAPI.MappingBody(Mapping(), true, true, true).ContainsKey("ring"));  // no ring_color channel

        var mm = new MapperModel { Mapping = answered with { Ring = [] } };
        Assert.True(mm.IsRing(3) && !mm.IsRing(2));
        Assert.Equal(7, mm.OpenWheel(ring: true));
        Assert.Equal(8, mm.Mapping!.Ring.Count);
        mm.SetSlot(0, sl => sl with { Name = "red" }, ring: true);
        Assert.Equal("red", mm.Mapping.Ring[0].Name);

        var decoded = J.DecodeOrThrow(J.Utf8("""
            {"key":"k","name":"n","mode":"m","kind":"moving_head","kinds":{},"roles":[],"channels":[],"plays":true,"mapped":true,"refusal":"",
             "ring":[{"name":"off","from":0,"to":9,"rgb":[0,0,0]}]}
            """), FixtureMapping.From);
        Assert.Equal(("off", 9), (decoded.Ring[0].Name, decoded.Ring[0].To));
    }

    [Fact]
    public void AnOlderEngineWithoutTheCheckStillDecodes()
    {
        var m = J.DecodeOrThrow(J.Utf8("""
            {"key":"k","name":"n","mode":"m","kind":"par","kinds":{},"roles":[{"role":"dimmer","label":"Dimmer","group":"Intensity","cell":true}],
             "channels":[],"plays":false,"mapped":false,"refusal":""}
            """), FixtureMapping.From);
        Assert.True(!m.Made && m.Checked && m.Check.Count == 0 && m.Roles[0].Check is null);
    }

    [Fact]
    public void ADefinitionMadeFromALayoutWantsTheCheck()
    {
        FixtureDefinition D(string made) => J.DecodeOrThrow(J.Utf8($$"""{"manufacturer":"x","model":"y","modes":{}{{made}}}"""), FixtureDefinition.From);
        Assert.True(D(""","made":{"template":"spot9","checked":false}""").NeedsCheck);
        Assert.True(D(""","made":{}""").NeedsCheck);
        Assert.False(D(""","made":{"checked":true}""").NeedsCheck);
        Assert.False(D("").NeedsCheck);
        Assert.False(D(""","made":true""").NeedsCheck);
    }

    [Fact]
    public void APartyBarsLightsGoWithItsChannels()
    {
        var m = new MapperModel { Mapping = Mapping() };
        Assert.Empty(m.Mapping!.Lights);
        Assert.All(m.Mapping.Channels, c => Assert.Equal(0, c.Light));
        m.SplitIntoLights();
        m.AddLight();
        m.SetLightPart(1, l => l with { Name = "Head", Kind = "moving_head" });
        m.SetLight(0, 1); m.SetLight(1, 1); m.SetLight(4, 3);
        Assert.Equal(("Head", "Light 3"), (m.Mapping!.LightName(1), m.Mapping.LightName(3)));
        var json = System.Text.Json.JsonSerializer.Serialize(SetupAPI.MappingBody(m.Mapping, false, false));
        Assert.Contains("\"lights\":[{\"name\":\"Head\",\"kind\":\"moving_head\"}", json);
        Assert.Contains("\"light\":3", json);
        m.RemoveLight(2);   // the later light moves up one
        Assert.Equal([1, 1, 0, 0, 2], m.Mapping!.Channels.Select(c => c.Light));
        m.OneLight();
        Assert.Empty(m.Mapping!.Lights);
        Assert.All(m.Mapping.Channels, c => Assert.Equal(0, c.Light));
    }
}
