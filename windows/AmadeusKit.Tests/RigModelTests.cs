// A set on a rig: the check after hanging's fixes (two fixtures trading places, a head calibrated; ported from
// mac/Tests/AmadeusKitTests/HangCheckTests.swift), composing a set onto a rig, trusses, zones and definitions.
using System.Text;
using AmadeusKit;

namespace AmadeusKit.Tests;

public class RigModelTests
{
    static RigDocument Document()
    {
        var json = """
            {"stage": {"width_m": 8}, "trusses": [{"id": "front", "type": "quatro", "length_m": 6, "x_m": 4, "y_m": -1, "z_m": 4}],
             "fixtures": [
              {"id": "a", "fixture": "claypaky/sharpy", "mode": "Standard", "universe": 1, "address": 1, "pan_home_deg": 270,
               "truss": "front", "truss_pos_m": -2, "truss_side": "under", "mount": "hang", "x": 0.25, "y_m": -1, "z_m": 3.58},
              {"id": "b", "fixture": "beamz/fuze75b-beam", "mode": "12ch", "universe": 2, "address": 21, "group": "left",
               "truss": "front", "truss_pos_m": 1.5, "truss_side": "top", "mount": "stand", "x": 0.69, "y_m": -1, "z_m": 4.42,
               "rot_deg": 30}]}
            """;
        return new RigDocument("r", "s", Encoding.UTF8.GetBytes(json));
    }

    static IReadOnlyDictionary<string, JSONValue> Fixture(byte[] json, string id) =>
        JSONValue.ParseObject(json)!["fixtures"].Array!.Select(v => v.Object!).First(o => o["id"].String == id);

    [Fact]
    public void SwappedFixturesTradePlacesButKeepTheirPatch()
    {
        var d = Document();
        d.SwapPlacements("a", "b");
        var a = d.Fixtures.First(f => f.Id == "a");
        var b = d.Fixtures.First(f => f.Id == "b");
        Assert.True(a.TrussPos == 1.5 && a.Side == "top" && a.Mount == "stand" && a.RotDeg == 30 && a.X == 0.69);
        Assert.True(b.TrussPos == -2 && b.Side == "under" && b.Mount == "hang" && b.RotDeg == 0);
        Assert.True(a.Universe == 1 && a.Address == 1 && a.Key == "claypaky/sharpy" && b.Address == 21);
        var json = d.Json();
        var ra = Fixture(json, "a");
        var rb = Fixture(json, "b");
        Assert.True(ra.GetValueOrDefault("group")?.String == "left" && !rb.ContainsKey("group"));  // placement fields the editor doesn't model too
        Assert.True(ra["pan_home_deg"].Number == 270 && !rb.ContainsKey("pan_home_deg"));  // calibration stays with the fixture
    }

    [Fact]
    public void ACalibratedHeadIsSavedWithItsFix()
    {
        var d = Document();
        d.Calibrate("a", new Dictionary<string, JSONValue> { ["pan_invert"] = true, ["pan_home_deg"] = 90 });
        var a = Fixture(d.Json(), "a");
        Assert.True(a["pan_invert"].Bool == true && a["pan_home_deg"].Number == 90);
    }

    [Fact]
    public void WhereARowOfBarsPointsGoesToTheWholeRowAndIsSaved()
    {
        var d = Document();
        Assert.True(d.BarAim("a") is null && d.BarRow(["a"]).SequenceEqual(["a"]));  // (b: another mount)
        d.SetBarAim(["a"], "audience");
        var saved = new RigDocument("r", "s", d.Json());
        Assert.True(saved.BarAim("a") == "audience" && saved.BarAim("b") is null);
        saved.SetBarAim(["a"], "");
        Assert.Null(new RigDocument("r", "s", saved.Json()).BarAim("a"));
    }

    [Fact]
    public void ADjSpotIsSavedOnTheRigAndCanPlayInTheShowAgain()
    {
        var d = Document();
        Assert.False(d.DjSpot("a"));
        d.SetDjSpot(["a"], true);
        var saved = new RigDocument("r", "s", d.Json());
        Assert.True(saved.DjSpot("a") && !saved.DjSpot("b"));
        Assert.Contains("dj_spot", RigDocument.PlacementKeys);  // (on the rig, not in the set)
        saved.SetDjSpot(["a"], false);
        Assert.False(Fixture(saved.Json(), "a").ContainsKey("dj_spot"));
    }

    [Fact]
    public void HeadsGroupedByHandAreSavedAndCanGoBackToAutomatic()
    {
        var d = Document();
        d.SetGroup(["a", "b"], "  floor left ");
        Assert.True(d.Group("a") == "floor left" && d.Group("b") == "floor left" && d.GroupNames.SequenceEqual(["floor left"]));
        d.SetGroup(["b"], "");
        var saved = new RigDocument("r", "s", d.Json());
        Assert.True(saved.Group("a") == "floor left" && saved.Group("b") is null);
    }

    [Fact]
    public void TheHallIsTwoMetresEitherSideUnlessTheRigSaysHowWide()
    {
        var st = new Stage(widthM: 4);
        Assert.True(st.RoomWidth == 8 && new Room(st, []).Side == 2 && !st.ToJSON().Object!.ContainsKey("room_width_m"));
        st.RoomWidthM = 20;
        var back = Stage.From(System.Text.Json.JsonDocument.Parse(Encoding.UTF8.GetBytes(st.ToJSON().ToString())).RootElement);
        Assert.True(back.RoomWidthM == 20 && new Room(back, []).Side == 8);
        st.RoomWidthM = 2;  // never narrower than the stage
        Assert.True(st.RoomWidth == 4 && new Room(st, []).Side == 0);
    }

    [Fact]
    public void ACloneIsItsOwn()
    {
        var d = Document();
        var c = d.Clone();
        c.Fixtures[0].X = 0.9;
        c.Trusses[0].XM = 1;
        c.Calibrate("a", new Dictionary<string, JSONValue> { ["pan_invert"] = true });
        Assert.Equal(0.25, d.Fixtures[0].X);
        Assert.Equal(4, d.Trusses[0].XM);
        Assert.False(d.RawFixture("a").ContainsKey("pan_invert"));
    }

    [Fact]
    public void JsonRoundsAndDropsWhatIsNotThere()
    {
        var d = Document();
        d.Fixtures[1].RotDeg = 0;
        d.Fixtures[1].Truss = null;
        d.Fixtures[0].X = 0.123456;
        d.Fixtures[0].Aim = new Vec2(12.34, 45.66);
        var json = d.Json();
        var b = Fixture(json, "b");
        Assert.False(b.ContainsKey("rot_deg"));
        Assert.False(b.ContainsKey("truss_side"));  // no side without a truss
        var a = Fixture(json, "a");
        Assert.Equal(0.1235, a["x"].Number);
        Assert.Equal([12.3, 45.7], a["aim"].Array!.Select(v => v.Number!.Value));
        var text = Encoding.UTF8.GetString(json);
        Assert.Contains("claypaky/sharpy", text);  // slashes unescaped, like .withoutEscapingSlashes
        Assert.True(text.IndexOf("\"fixtures\"", StringComparison.Ordinal) < text.IndexOf("\"stage\"", StringComparison.Ordinal));  // sorted keys
    }

    [Fact]
    public void ComposePutsTheSetOnTheRig()
    {
        var set = JSONValue.ParseObject("""
            {"description": "mine", "stage": {"width_m": 99}, "fixtures": [
              {"id": "p1", "fixture": "x/par", "x": 0.1, "mount": "stand"}, {"id": "p2", "fixture": "x/par"}, {"id": "p3", "fixture": "x/par"}]}
            """u8)!;
        var rig = JSONValue.ParseObject("""
            {"stage": {"width_m": 10}, "trusses": [], "placements": {"s": {"p1": {"x": 0.5, "y_m": -1, "z_m": 3, "mount": "hang"}}}}
            """u8)!;
        var out_ = RigDocument.Compose(set, rig, "s");
        Assert.Equal(10, out_["stage"]["width_m"]!.Number);
        Assert.Equal("mine", out_["description"].String);
        var fx = out_["fixtures"].Array!.Select(v => v.Object!).ToList();
        Assert.Equal("hang", fx[0]["mount"].String);
        Assert.Equal(0.5, fx[0]["x"].Number);
        Assert.False(fx[0].ContainsKey(RigDocument.UnplacedKey));
        // the two without a place wait in a row on the floor at the front
        Assert.Equal(0.3333, fx[1]["x"].Number);
        Assert.Equal(0.6667, fx[2]["x"].Number);
        Assert.Equal("floor", fx[2]["mount"].String);
        Assert.True(fx[1].ContainsKey(RigDocument.UnplacedKey));
        var doc = new RigDocument("r", "s", JSONValue.ToJson(out_));
        Assert.Equal(2, doc.WaitingCount);
        Assert.Equal(new Vec3(5, -1, 3), doc.Fixtures[0].Position(doc.Width));
        Assert.Equal(new Vec3(0, 0, -1), doc.Fixtures[0].Up);
    }

    [Fact]
    public void RingsFollowTheirDiameterAndArc()
    {
        var t = Truss.Ring("ring", diameter: 4, arc: 180, xM: 5, yM: 2, zM: 4);
        Assert.Equal(Math.Round(Math.PI * 2, 3), t.LengthM);
        Assert.True(t.IsRing && !t.IsFullRing);
        var mid = t.Point(0);  // the middle of the arc faces the audience
        Assert.Equal(5, mid.X, 6);
        Assert.Equal(4, mid.Y, 6);
        var (u, dist) = t.Project(new Vec2(5, 4.5));
        Assert.Equal(0, u, 6);
        Assert.Equal(0.5, dist, 6);
        Assert.True(t.Pieces().Count >= 8);
        Assert.Equal("down", t.LightAim);  // over the crowd
        var straight = new Truss("front", 6, 4, -1, 4);
        Assert.Null(straight.LightAim);
        Assert.Equal((2.0, 1.0), straight.Project(new Vec2(6, 0)));
        var back = Truss.From(J.ParseElement(t.ToJSON().ToJson()));
        Assert.Equal(t, back);
    }

    [Fact]
    public void ZonesAreHitByRays()
    {
        var wall = new Zone("w", "Wall", "avoid", "rect", new Vec3(0, 5, 2), [4, 2]);
        Assert.Equal(5, wall.Hit(new Vec3(0, 0, 2), new Vec3(0, 1, 0)));
        Assert.Null(wall.Hit(new Vec3(0, 0, 2), new Vec3(0, -1, 0)));
        Assert.Null(wall.Hit(new Vec3(3, 0, 2), new Vec3(0, 1, 0)));
        var box = new Zone("b", "Crowd", "laser_out", "box", new Vec3(0, 10, 1.5), [10, 10, 3]);
        Assert.Equal(5, box.MarginDeg);
        Assert.Equal(5, box.Hit(new Vec3(0, 0, 1.5), new Vec3(0, 1, 0)));
        Assert.Equal(0, box.Hit(new Vec3(0, 10, 1), new Vec3(0, 0, 1)));  // starting inside
        Assert.Equal(8, box.Corners.Count);
        Assert.Equal(4, wall.Corners.Count);
        Assert.Equal(box, Zone.From(J.ParseElement(box.ToJSON().ToJson())));
    }

    [Fact]
    public void DefinitionsSayWhatTheShowDrives()
    {
        FixtureDefinition Def(string json) => FixtureDefinition.From(J.ParseElement(Encoding.UTF8.GetBytes(json)));
        var smoke = Def("""{"kind": "smoke", "modes": {"2ch": [{"attr": "dimmer"}, {"attr": "other"}]}}""");
        Assert.Contains("smoke machine", smoke.Inert);
        Assert.StartsWith("Not driven by the show", smoke.AddingNote);
        var laser = Def("""{"kind": "laser", "warning": "use a key switch", "modes": {}}""");
        Assert.Contains("laser", laser.Inert);
        Assert.Contains("⚠ use a key switch.", laser.AddingNote);
        Assert.Equal("", Def("""{"kind": "laser", "laser": {}}""").Inert);
        var bar = Def("""
            {"manufacturer": "Ayra", "model": "Bar", "kind": "par_bar", "physical": {"beam_deg": 25, "size_mm": [1200, 300, 140]},
             "modes": {"4ch": [{"attr": "dimmer"}], "16ch": [{"attr": "red", "head": 1}, {"attr": "red", "head": 2}, {"attr": "red", "head": 3},
                       {"attr": "red", "head": 4}], "fx": [{"attr": "macro"}, {"attr": "dimmer", "default": 255}]}}
            """);
        Assert.Equal(4, bar.Cells("16ch"));
        Assert.Equal(1, bar.Cells("4ch"));
        Assert.Equal("16ch", bar.DefaultMode);
        Assert.True(bar.Plays("16ch"));
        Assert.False(bar.Plays("fx"));  // only a macro and a dimmer held at its default
        Assert.Equal(new Vec3(1.2, 0.3, 0.14), bar.Size);
        Assert.Equal(FixtureKind.Par, bar.ElementKind);
        Assert.Equal("Ayra Bar", bar.Name);
        var blacklight = Def("""{"kind": "par", "modes": {"1": [{"attr": "uv", "default": 0}]}}""");
        Assert.True(blacklight.Plays("1"));
    }

    [Fact]
    public void ElementsAreExpandedLikeTheEngine()
    {
        var doc = new RigDocument("r", "s", """
            {"stage": {"width_m": 10}, "fixtures": [{"id": "bar", "fixture": "x/bar", "mode": "16ch", "x": 0.5, "y_m": -1, "z_m": 2},
                                                    {"id": "head", "fixture": "x/head", "mode": "m", "mount": "hang", "x": 0.2}]}
            """u8);
        var defs = new Dictionary<string, FixtureDefinition>
        {
            ["x/bar"] = FixtureDefinition.From(J.ParseElement("""
                {"kind": "par_bar", "physical": {"size_mm": [1000, 100, 100]}, "modes": {"16ch": [{"attr": "red", "head": 1}, {"attr": "red", "head": 2}]}}
                """u8)),
            ["x/head"] = FixtureDefinition.From(J.ParseElement("""{"kind": "moving_head", "physical": {"beam_deg": 3}, "modes": {"m": []}}"""u8)),
        };
        var els = RigElements.Elements(doc, k => defs.GetValueOrDefault(k));
        Assert.Equal(["bar.1", "bar.2", "head"], els.Select(e => e.Id));
        Assert.Equal(4.75, els[0].Pos.X, 6);
        Assert.Equal(5.25, els[1].Pos.X, 6);
        Assert.Equal(2, els[0].Cells);
        Assert.NotNull(els[0].Dir);  // a par shines where it's aimed (up, by default)
        Assert.Equal(FixtureKind.Head, els[2].Kind);
        Assert.Equal(new Vec3(0, 0, -1), els[2].Up);
        Assert.Equal(-1.0, els[2].Pos.Y);  // hang: 1 m behind the stage edge by default
        Assert.Equal(3, els[2].BeamDeg);
    }

    [Fact]
    public void AGigbarIsDrawnAsItsLights()
    {
        // a fixture made of several lights (amadeus/library/parts.py): one element per light, along the bar, picked as the bar
        var gig = FixtureDefinition.From(J.ParseElement("""
            {"kind": "moving_head", "manufacturer": "Chauvet", "model": "GigBAR Move", "physical": {"size_mm": [1100, 144, 449]},
             "modes": {"m": [{"attr": "red"}, {"attr": "color_macro", "default": 0}, {"attr": "pan"}, {"attr": "tilt"}]},
             "parts": {"m": [{"name": "Par 1", "kind": "par", "channels": [0], "at": -0.3},
                             {"name": "Derby 1", "kind": "effect", "channels": [1], "at": 0},
                             {"name": "Mover 1", "kind": "moving_head", "channels": [2, 3], "at": 0.4}]}}
            """u8));
        var doc = new RigDocument("r", "s", """
            {"stage": {"width_m": 8}, "fixtures": [{"id": "gig", "fixture": "chauvet/gigbar-move", "mode": "m", "x": 0.5, "y_m": 0, "z_m": 2, "mount": "stand"}]}
            """u8);
        var els = RigElements.Elements(doc, _ => gig);
        Assert.Equal(["gig/par-1", "gig/derby-1", "gig/mover-1"], els.Select(e => e.Id));
        Assert.Equal([FixtureKind.Par, FixtureKind.Par, FixtureKind.Head], els.Select(e => e.Kind));
        Assert.Equal(["par", "effect", "moving_head"], els.Select(e => e.Body));
        Assert.All(els, e => Assert.Equal("gig", e.PartOf));
        Assert.Equal(4 - 0.33, els[0].Pos.X, 9);  // along its 1.1 m bar
        Assert.Equal(4 + 0.44, els[2].Pos.X, 9);
    }

    [Fact]
    public void AStandingTubeStandsUprightAHungOneLiesAlongItsTruss()
    {
        // LED tubes (amadeus/library/fixtures.py tube): known by name or by a slender pixel bar
        var stick = FixtureDefinition.From(J.ParseElement("""
            {"kind": "par_bar", "model": "Freedom Stick", "physical": {"size_mm": [161, 1550, 161]}, "modes": {"m": [{"attr": "red", "head": 1}, {"attr": "red", "head": 2}]}}
            """u8));
        Assert.True(stick.IsTube);
        Assert.Equal("tube", stick.Look);
        Assert.Equal(1.55, stick.BarLength, 9);
        Assert.True(FixtureDefinition.From(J.ParseElement("""{"kind": "par_bar", "model": "Pixel Line", "physical": {"size_mm": [1000, 40, 45]}, "modes": {}}"""u8)).IsTube);
        Assert.False(FixtureDefinition.From(J.ParseElement("""{"kind": "par_bar", "model": "Batten", "physical": {"size_mm": [1000, 100, 100]}, "modes": {}}"""u8)).IsTube);
        var doc = new RigDocument("r", "s", """
            {"stage": {"width_m": 8}, "fixtures": [{"id": "t", "fixture": "x/stick", "mode": "m", "x": 0.25, "y_m": 1, "z_m": 0, "mount": "floor"},
                                                   {"id": "h", "fixture": "x/stick", "mode": "m", "x": 0.5, "y_m": -1, "z_m": 4, "mount": "hang"}]}
            """u8);
        var els = RigElements.Elements(doc, _ => stick);
        Assert.Equal(2, els[0].Pos.X, 9);
        Assert.Equal(2, els[1].Pos.X, 9);
        Assert.Equal(0.3875, els[0].Pos.Z, 9);
        Assert.Equal(1.1625, els[1].Pos.Z, 9);
        Assert.Equal("tube", els[0].Body);
        Assert.Equal(4, els[2].Pos.Z, 9);
        Assert.NotEqual(els[2].Pos.X, els[3].Pos.X);
        // what a click takes hold of: the standing tube from its foot up, the hung one along its truss
        var (foot, top) = RigElements.Span(doc.Fixtures[0], stick, 8);
        Assert.Equal(0, foot.Z, 9);
        Assert.Equal(1.55, top.Z, 9);
        Assert.Equal(foot.X, top.X, 9);
        var (left, right) = RigElements.Span(doc.Fixtures[1], stick, 8);
        Assert.Equal(1.55, right.X - left.X, 9);
        Assert.Equal(4, right.Z, 9);
    }

    [Fact]
    public void ALightStandsTripodsStandUnderItsEndsOrItsMiddle()
    {
        var bridge = new Truss("bridge1", 3, 4, -1, 2.5) { Type = "bridge" };
        Assert.True(bridge.IsStand);
        var feet = bridge.StandFeet;
        Assert.Equal(2, feet.Count);
        Assert.Equal(4 - 1.5 + Truss.StandInsetM, feet[0].X, 9);
        Assert.Equal(4 + 1.5 - Truss.StandInsetM, feet[1].X, 9);
        Assert.All(feet, f => Assert.Equal(-1, f.Y, 9));
        var tbar = new Truss("stand1", 1.2, 2, -0.8, 2.5, rotDeg: 30) { Type = "tbar" };
        Assert.Equal([new Vec2(2, -0.8)], tbar.StandFeet);
        Assert.Empty(new Truss("t", 3, 4, -1, 4).StandFeet);  // a box truss has none
        Assert.False(new Truss("t", 3, 4, -1, 4, vertical: true) { Type = "tbar" }.IsStand);
    }

    [Fact]
    public void ALightStandGoesOnlyAsHighAsItDoesAndKeepsItsLimits()
    {
        var json = """
            {"stage": {"width_m": 8}, "trusses": [
              {"id": "bridge1", "type": "bridge", "length_m": 3, "x_m": 4, "y_m": -0.8, "z_m": 3.4, "max_kg": 25,
               "min_height_m": 1.2, "max_height_m": 2.65},
              {"id": "stand1", "type": "tbar", "length_m": 1, "x_m": 1, "y_m": -0.8, "z_m": 0.5, "min_height_m": 1.05},
              {"id": "stand2", "type": "tbar", "length_m": 1, "x_m": 7, "y_m": -0.8, "z_m": 0.5, "min_height_m": 1.05,
               "max_height_m": 2.5},
              {"id": "front", "type": "quatro", "length_m": 6, "x_m": 4, "y_m": -1, "z_m": 4.5, "max_height_m": 3}],
             "fixtures": []}
            """;
        var d = new RigDocument("r", "s", Encoding.UTF8.GetBytes(json));
        var bridge = d.Trusses.Single(t => t.Id == "bridge1");
        Assert.Equal(2.65, bridge.ZM);  // clamped to what it goes up to
        Assert.Equal(1.05, d.Trusses.Single(t => t.Id == "stand1").ZM);  // raised to its lowest, with or without a top
        Assert.Equal(1.05, d.Trusses.Single(t => t.Id == "stand2").ZM);  // and down to
        Assert.Equal(4.5, d.Trusses.Single(t => t.Id == "front").ZM);  // a box truss isn't a stand

        var o = bridge.ToJSON().Object!;
        Assert.Equal(25, o["max_kg"].Number);
        Assert.Equal(1.2, o["min_height_m"].Number);
        Assert.Equal(2.65, o["max_height_m"].Number);
        var again = Truss.From(bridge.ToJSON());
        Assert.Equal(bridge, again);
        var plain = new Truss("t", 3, 4, -1, 4).ToJSON().Object!;  // absent stays absent
        Assert.False(plain.ContainsKey("max_kg") || plain.ContainsKey("min_height_m") || plain.ContainsKey("max_height_m"));
        var t = d.Trusses.Single(t => t.Id == "stand1");
        t.ZM = 9;
        t.Normalise();
        Assert.Equal(9, t.ZM);  // no max: it isn't held down
    }

    // A carré (a rectangle of truss on four legs) goes round the same way as amadeus/rig/trusses.py has it
    // (mac/Tests/AmadeusKitTests/CarreTests.swift).
    [Fact]
    public void AStandCanCarryDecoTruss()
    {
        var json = """{"id": "b", "type": "bridge", "bar": "deco", "length_m": 3, "x_m": 2, "y_m": -1.5, "z_m": 3}""";
        var t = Truss.From(J.ParseElement(Encoding.UTF8.GetBytes(json)));
        Assert.True(t.IsDeco && t.IsStand && t.IsTube);
    }

    [Fact]
    public void ACarreDecodesAndGoesRoundFromItsFrontMiddle()
    {
        var json = """{"id": "c", "type": "quatro", "shape": "carre", "width_m": 4, "depth_m": 3, "x_m": 4, "y_m": -1, "z_m": 3}""";
        var t = Truss.From(J.ParseElement(Encoding.UTF8.GetBytes(json)));
        Assert.True(t.IsCarre && t.IsLoop && t.IsClosed && !t.IsRing && !t.IsStand);
        Assert.Equal(14, t.LengthM);
        Assert.Equal([new Vec2(6, 0.5), new Vec2(6, -2.5), new Vec2(2, -2.5), new Vec2(2, 0.5)], t.CarreCorners);
        Assert.Equal(new Vec3(4, 0.5, 3), t.Point(0));  // the middle of the front side
        Assert.Equal(new Vec3(6, -1, 3), t.Point(3.5));  // the +x side, going upstage
        Assert.Equal(-90, t.DirectionDeg(3.5));
        Assert.Equal(new Vec3(2, -2.5, 3), t.Point(-5));  // the -x side, coming back
        Assert.Equal(90, t.DirectionDeg(-4));
        Assert.Equal(2.25, t.CarreClear(2.0));  // off the corner, on its own side
        Assert.Equal(1.75, t.CarreClear(1.9));
        Assert.Equal(-6.5, t.Wrapped(7.5));  // no ends
        var (u, dist) = t.Project(new Vec2(6.3, -1.2));
        Assert.Equal(3.7, u, 9);
        Assert.Equal(0.3, dist, 9);
        Assert.Equal(4, t.Pieces().Count);
        var o = t.ToJSON().Object!;  // its size survives a save
        Assert.Equal(4, o["width_m"].Number);
        Assert.Equal(3, o["depth_m"].Number);
        Assert.Equal(t, Truss.From(t.ToJSON()));
    }

    [Fact]
    public void ATurnedCarreTurnsItsFrame()
    {
        var t = Truss.Carre("c", width: 4, depth: 2, xM: 0, yM: 0, zM: 3, rotDeg: 90);
        Assert.True((t.CarreCorners[0] - new Vec2(-1, 2)).Length < 1e-9);
        Assert.Equal(90, t.DirectionDeg(0));
    }

    [Fact]
    public void AnAutomaticGroupGoesByItsName()
    {
        LightGroup[] groups = [new("back", true, ["fx7", "fx8"]), new("front", true, ["mac3"]), new("front 2", true, ["mac3"]), new("55", true, ["bar1"], Auto: false)];
        Assert.Equal("back", LightGroup.Automatic(["fx7", "fx8"], groups));
        Assert.Null(LightGroup.Automatic(["fx7", "mac3"], groups));  // different ones
        Assert.Equal("front, front 2", LightGroup.Automatic(["mac3"], groups));  // cells in two rows
        Assert.Null(LightGroup.Automatic(["bar1"], groups));  // by hand
        Assert.Null(LightGroup.Automatic([], groups));
    }
}
