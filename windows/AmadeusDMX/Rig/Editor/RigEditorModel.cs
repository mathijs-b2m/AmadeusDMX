// The rig editor's state: a set placed on a rig. The rig's trusses can be placed, moved, raised, turned and
// resized; the set's fixtures snap onto trusses (and move along with them), slide along them, turn, and aim.
// Fixtures not mounted yet wait on the floor in front of the stage. Several fixtures can be selected and
// dragged together, or dropped onto a truss from the inspector; auto-mount places the rest.
// Saving goes through the engine, which writes the rig (trusses, stage, zones, placements) and the set.
//
// The port of mac/Sources/AmadeusDMX/Rig/Editor/RigEditorModel.swift. Swift's RigDocument is a value: here `Doc` is
// changed in place and a change keeps a Clone() of what was there (for undo, and to see whether anything changed).
// No WinUI in this file: it is compiled into the kit's tests too.
using System.Globalization;
using System.Numerics;
using AmadeusKit;

namespace AmadeusDMX;

public enum EditorSelectionKind { Truss, Fixture, Zone }

/// What is selected: a truss, a fixture or a zone (Swift: enum EditorSelection).
public readonly record struct EditorSelection(EditorSelectionKind Kind, string Id)
{
    public static EditorSelection Truss(string id) => new(EditorSelectionKind.Truss, id);
    public static EditorSelection Fixture(string id) => new(EditorSelectionKind.Fixture, id);
    public static EditorSelection Zone(string id) => new(EditorSelectionKind.Zone, id);

    public string Key => Kind switch
    {
        EditorSelectionKind.Truss => $"truss:{Id}",
        EditorSelectionKind.Fixture => $"fixture:{Id}",
        _ => $"zone:{Id}",
    };

    public bool IsFixture => Kind == EditorSelectionKind.Fixture;
    public bool IsZone => Kind == EditorSelectionKind.Zone;
    public string? TrussId => Kind == EditorSelectionKind.Truss ? Id : null;
    public string? FixtureId => Kind == EditorSelectionKind.Fixture ? Id : null;
    public string? ZoneId => Kind == EditorSelectionKind.Zone ? Id : null;
}

/// Building trusses in the stage, like a construction game: draw a truss on the floor, click to set a tower,
/// drag a truss's end handles to stretch or turn it, a tower's top to make it taller (Swift: RigEditorModel.Tool).
public enum EditorTool { Select, Truss, Tower }

public static class EditorTools
{
    public static string? Hint(this EditorTool t) => t switch
    {
        EditorTool.Truss => L("Drag on the floor to draw a truss (½ m steps, 15° turns; Alt: free). Esc: done"),
        EditorTool.Tower => L("Click on the floor to set a tower. Esc: done"),
        _ => null,
    };
}

public sealed class RigEditorModel : Observable, IStageEditing
{
    RigDocument _doc;
    RigDocument _saved;
    /// The set on the rig as edited (Swift: `private(set) var doc`). Read it; change it through the model.
    public RigDocument Doc { get => _doc; private set { _doc = value; Changed(nameof(Doc), nameof(IsDirty)); } }

    EditorSelection? _selection;
    /// The primary selection (what the inspector shows); `Group` holds more fixtures selected along with it.
    public EditorSelection? Selection
    {
        get => _selection;
        set
        {
            _selection = value;
            if (value is { IsFixture: false }) _group = [];
            Changed(nameof(Selection), nameof(Group), nameof(SelectedFixtures));
        }
    }

    HashSet<string> _group = [];
    public IReadOnlySet<string> Group
    {
        get => _group;
        set { _group = [.. value]; Changed(nameof(Group), nameof(SelectedFixtures)); }
    }

    string? _dropTarget;
    /// While something is dragged over the stage from the inspector: the truss it would land on.
    public string? DropTarget { get => _dropTarget; private set => Set(ref _dropTarget, value); }
    /// What the pointer is over (a click would pick it): lit a little.
    string? _hovered;

    bool _snap = true;
    public bool Snap { get => _snap; set => Set(ref _snap, value); }
    bool _showZones = true;
    public bool ShowZones { get => _showZones; set { if (Set(ref _showZones, value)) Refresh(); } }

    EditorTool _tool = EditorTool.Select;
    public EditorTool Tool { get => _tool; set { _tool = value; Changed(); Message = value.Hint(); } }
    double _buildHeight = 4.5, _towerHeight = 4.0;
    /// A new truss goes up to this height (m).
    public double BuildHeight { get => _buildHeight; set => Set(ref _buildHeight, value); }
    /// A new tower is this tall (m).
    public double TowerHeight { get => _towerHeight; set => Set(ref _towerHeight, value); }
    public const double BuildGrid = 0.5, BuildAngle = 15.0;

    (string Id, Vec2 Fixed, double PlaneZ, RigDocument Before, bool New)? _stretch;
    (string Id, RigDocument Before)? _raise;

    string? _message;
    public string? Message { get => _message; set { _message = value; Changed(); } }
    bool _busy;
    public bool Busy { get => _busy; set => Set(ref _busy, value); }
    public UndoManager? UndoManager { get; set; }
    readonly Dictionary<string, FixtureDefinition?> _defs = [];
    readonly Workspace _workspace;
    (EditorSelection Sel, Vec3 Grab, Vec3 Start, RigDocument Before)? _drag;
    int _version;
    /// Goes up with every change the stage should show (the scene's key). One event says it: the views that show the
    /// document, and whether it is saved, follow Version (Swift's views follow the whole model).
    public int Version { get => _version; private set { _version = value; TellVersion(); } }

    /// Set by the view: runs an action once the input waiting has been handled (WinUI: a low-priority dispatcher item).
    /// A mouse sends far more moves than the screen shows frames (a gaming mouse 1,000 a second): what a drag or the
    /// hover changes is told once per run of it, not per move. Null (the tests): told at once.
    public Action<Action>? Coalesce { get; set; }
    int _pointerMoving;
    bool _versionPending;

    void TellVersion()
    {
        if (_pointerMoving > 0 && Coalesce is { } later)
        {
            if (_versionPending) return;
            _versionPending = true;
            later(() =>
            {
                if (!_versionPending) return;  // told meanwhile
                _versionPending = false;
                Changed(nameof(Version));
            });
            return;
        }
        _versionPending = false;
        Changed(nameof(Version));
    }

    /// A pointer move's work: its changes told once the moves waiting are handled (Coalesce).
    void PointerMove(Action move)
    {
        _pointerMoving++;
        try { move(); }
        finally { _pointerMoving--; }
    }

    public const double HangDrop = 0.42;   // a fixture under a truss: its beam centre below the truss centre
    public const double SideOut = 0.4;     // a fixture on the front/back face: its centre out from the truss centre
    public const double TubeDrop = 0.28;   // the same on a light stand's tube (40 mm, not 30 cm)
    public const double TubeOut = 0.27;
    public const double DecoDrop = 0.36;   // the same on a light stand's deco truss (a triangle about 22 cm across)
    public const double DecoOut = 0.36;
    public static readonly string[] Sides = ["under", "top", "front", "back"];
    public static readonly string[] TowerSides = ["front", "back", "left", "right", "top"];
    public const double TowerOut = 0.32;   // a fixture on a tower's face: its centre out from the tower's centre
    public const double TowerTop = 0.3;    // a fixture on top of a tower: its centre above the top

    /// The outward direction of a tower's face (front: towards the audience; left/right: across the stage).
    public static Vec2 TowerNormal(Truss t, string side)
    {
        var r = t.RotDeg * Math.PI / 180;
        var front = new Vec2(-Math.Sin(r), Math.Cos(r));
        return side switch
        {
            "back" => front * -1,
            "right" => new Vec2(front.Y, -front.X),
            "left" => new Vec2(-front.Y, front.X),
            _ => front,
        };
    }

    public const double Grid = 0.25;      // snapping step (m)
    public const double Spacing = 0.6;    // fixtures dropped or dragged as a group: this far apart on a truss
    public const double StandGap = 0.05;  // on a light stand's bar: housings this far apart (a box truss: 15 cm)
    public const string PayloadPrefix = "fixtures:";

    /// Swift's `rounded()`: halves away from zero.
    static double Rounded(double v) => Math.Round(v, MidpointRounding.AwayFromZero);

    /// How high a fixture put on the floor stands (its middle): this much above what it stands on.
    public const double FloorZ = 0.25;

    /// (x, y) (metres) is on the stage: behind its front edge, within its width.
    static bool OnStage(Stage stage, double xM, double yM) => yM <= 0 && xM >= 0 && xM <= stage.WidthM;

    /// What a fixture on the floor at (x, y) (metres) stands on: the stage's deck on the stage (stage.deck_m, heights
    /// count from the hall floor), else the hall floor.
    public static double Ground(Stage stage, double xM, double yM) => stage.DeckM > 0 && OnStage(stage, xM, yM) ? stage.DeckM : 0;

    /// How high a fixture put on the floor where it is stands: on the deck on the stage, in the hall on the floor.
    public static double FloorHeight(Stage stage, PlacedFixture f) => FloorZ + Ground(stage, f.X * stage.WidthM, f.YM);

    /// A fixture standing on the floor moved from (x0 as a share of the width, y0): it keeps its height above what it
    /// stands on, stepping up onto the stage's deck or down into the hall.
    static void FollowGround(Stage stage, PlacedFixture f, double x0, double y0)
    {
        if (f.Mount != "floor" || f.Truss is not null) return;
        f.ZM += Ground(stage, f.X * stage.WidthM, f.YM) - Ground(stage, x0 * stage.WidthM, y0);
    }

    /// Where a ray reaches the floor: on the stage's deck where it lands on the stage, else on the hall floor.
    static Vec3? FloorHit(Stage stage, Vec3 o, Vec3 d)
    {
        if (!(d.Z < -1e-4)) return null;
        if (stage.DeckM > 0 && o.Z > stage.DeckM)
        {
            var onDeck = o + d * ((stage.DeckM - o.Z) / d.Z);
            if (Ground(stage, onDeck.X, onDeck.Y) > 0) return onDeck;
        }
        return o + d * (-o.Z / d.Z);
    }

    RigEditorModel(Workspace workspace, RigDocument d)
    {
        _workspace = workspace;
        _doc = d;
        _saved = d.Clone();
    }

    /// The editor for a set on a rig (`set` "": the rig alone); nil when the files can't be read (Swift's init?).
    public static RigEditorModel? Create(Workspace workspace, string rig, string set)
    {
        if (workspace.Document(rig, set) is not { } d) return null;
        // fixtures placed on a tower before towers had faces stood in front of it: onto its front face now
        foreach (var f in d.Fixtures)
        {
            if (f.Truss is not { } tid || d.Trusses.FirstOrDefault(t => t.Id == tid) is not { Vertical: true } t
                || TowerSides.Contains(f.Side ?? "")) continue;
            f.Side = "front";
            Place(f, t, f.TrussPos ?? t.LengthM - 0.3, d.Width);
        }
        return new RigEditorModel(workspace, d);
    }

    (int Version, RigDocument Doc, RigDocument Saved, bool Dirty)? _dirty;
    /// Unsaved changes. Every view's key asks for it on every change: compared once per version of the document (the
    /// document changes in place only with a new Version; undo, revert and saving put other documents in).
    public bool IsDirty
    {
        get
        {
            if (_dirty is { } m && m.Version == _version && ReferenceEquals(m.Doc, _doc) && ReferenceEquals(m.Saved, _saved)) return m.Dirty;
            var dirty = !Same(_doc, _saved);
            _dirty = (_version, _doc, _saved, dirty);
            return dirty;
        }
    }
    public string RigName => Doc.Rig;
    public string SetName => Doc.Set;

    /// Swift's `doc != saved`: the documents as the editor sees them.
    public static bool Same(RigDocument a, RigDocument b) =>
        ReferenceEquals(a, b)
        || a.Rig == b.Rig && a.Set == b.Set && a.Stage == b.Stage && a.Trusses.SequenceEqual(b.Trusses) && a.Zones.SequenceEqual(b.Zones)
           && a.Fixtures.Count == b.Fixtures.Count && a.Fixtures.Zip(b.Fixtures).All(p => p.First.SamePlace(p.Second))
           && a.Raw.Count(Kept) == b.Raw.Count(Kept) && a.Raw.Where(Kept).All(p => b.Raw.TryGetValue(p.Key, out var v) && p.Value.Equals(v));

    /// A document's other keys, but when it was read (`_loaded`, new on every read).
    static bool Kept(KeyValuePair<string, JSONValue> p) => p.Key != "_loaded";

    public FixtureDefinition? Definition(string key)
    {
        if (_defs.TryGetValue(key, out var d)) return d;
        d = _workspace.Definition(key);
        _defs[key] = d;
        return d;
    }

    /// Every selected fixture: the primary one and the group.
    public IReadOnlySet<string> SelectedFixtures
    {
        get
        {
            var s = new HashSet<string>(_group);
            if (Selection?.FixtureId is { } id) s.Add(id);
            return s;
        }
    }

    public void Select(IReadOnlyList<string> fixtures)
    {
        if (fixtures.Count == 0) { Selection = null; Group = new HashSet<string>(); return; }
        Selection = EditorSelection.Fixture(fixtures[0]);
        Group = fixtures.Skip(1).ToHashSet();
        Refresh();
    }

    // MARK: - what the stage shows

    (int Version, RigDocument Doc, IReadOnlyList<FixtureInfo> Elements)? _elements;
    /// Every fixture's elements as placed now, built once per version of the document (the stage asks every frame).
    IReadOnlyList<FixtureInfo> Elements()
    {
        if (_elements is { } c && c.Version == _version && ReferenceEquals(c.Doc, _doc)) return c.Elements;
        var els = RigElements.Elements(Doc, Definition);
        _elements = (_version, _doc, els);
        return els;
    }

    (int Version, RigDocument Doc, EditorSelection? Selection, HashSet<string> Group, string? Drop, string? Hovered, bool Zones,
     IReadOnlyList<Underlay> Underlays, StageInput Input)? _stageInput;

    /// What the stage shows, asked for every frame: built again only when something it shows changed (all of that
    /// gives a new Version, which is also the scene's key; the selection is checked too, it can change on its own).
    public StageInput StageInput()
    {
        if (_stageInput is { } c && c.Version == _version && ReferenceEquals(c.Doc, _doc) && c.Selection == Selection
            && ReferenceEquals(c.Group, _group) && c.Drop == DropTarget && c.Hovered == _hovered && c.Zones == ShowZones
            && ReferenceEquals(c.Underlays, _underlays))
            return c.Input;
        var input = BuildStageInput();
        _stageInput = (_version, _doc, Selection, _group, DropTarget, _hovered, ShowZones, _underlays, input);
        return input;
    }

    StageInput BuildStageInput()
    {
        var els = Elements();
        var selected = Selection is { } s ? new List<string> { s.Key } : [];
        selected.AddRange(_group.Select(id => $"fixture:{id}"));
        if (DropTarget is { } t) selected.Add($"truss:{t}");
        if (_hovered is { } h && !selected.Contains(h)) selected.Add("hover:" + h);
        return new StageInput
        {
            Key = $"edit:{Doc.Label}:{Version}", Fixtures = els, Stage = Doc.Stage with { }, Screen = Doc.HasScreen,
            ScreenAspect = Doc.ScreenAspect, Hello = null,
            Trusses = Doc.Trusses.Select(x => x with { }).ToList(), Selected = selected.ToHashSet(), KeepCamera = true,
            Zones = Doc.Zones.Where(z => ShowZones || Selection == EditorSelection.Zone(z.Id)).Select(z => z.Clone()).ToList(),
            Drawings = Drawings.Where(IsShown).Select(u => Picture(u) is { } p ? new StageDrawing(u.File, p, u.Corners, (float)DrawingOpacity, u.Crop) : null)
                .OfType<StageDrawing>().ToList(),
        };
    }

    // MARK: - changes (all undoable)

    void Change(string name, Action<RigDocument> body)
    {
        if (_gesture is { } g && g.Name == name && g.Steps == UndoManager?.Steps)
        {
            // the same slider still being dragged: one undo step for the whole drag (its first one), no copy per tick
            body(Doc);
            Version++;
            ReaimTests();
            return;
        }
        var before = Doc.Clone();
        body(Doc);
        if (Same(Doc, before)) return;
        Version++;
        RegisterUndo(name, before);
        if (_gesture is not null) _gesture = (name, UndoManager?.Steps);
        ReaimTests();
    }

    (string? Name, int? Steps)? _gesture;

    /// A slider (or another control the pointer drags) is pressed: its changes until EndGesture are one undo step.
    public void BeginGesture() => _gesture = (null, null);

    public void EndGesture() => _gesture = null;

    void RegisterUndo(string name, RigDocument before)
    {
        if (UndoManager is not { } u) return;
        u.RegisterUndo(() =>
        {
            var now = Doc;
            Doc = before;
            Version++;
            RegisterUndo(name, now);
        });
        u.SetActionName(name);
    }

    void Refresh() => Version++;

    // MARK: - the venue

    /// How far behind the stage's front edge the room's back wall stands: where the rig puts it, else where it follows the rig.
    public double RoomBack => Doc.Stage.RoomBackM ?? FollowedRoomBack();

    (int Version, RigDocument Doc, double Back)? _roomBack;

    double FollowedRoomBack()
    {
        if (_roomBack is { } c && c.Version == _version && ReferenceEquals(c.Doc, _doc)) return c.Back;
        var back = -new Room(Doc.Stage, Elements(), Doc.Trusses).Back;
        _roomBack = (_version, _doc, back);
        return back;
    }

    public void UpdateStage(Action<Stage> body) => UpdateStage(L("Change Stage"), body);

    public void UpdateStage(string name, Action<Stage> body) => Change(name, d => PutStage(d, body));

    static void PutStage(RigDocument d, Action<Stage> body)
    {
        var stage = d.Stage with { };
        body(stage);
        d.Stage = stage;
        // merged into what was there: the stage keeps the settings the editor doesn't show (eye safety…)
        var merged = d.Raw.GetValueOrDefault("stage")?.Object is { } o ? new Dictionary<string, JSONValue>(o) : [];
        foreach (var (k, v) in d.Stage.ToJSON().Object!) merged[k] = v;
        d.Raw["stage"] = JSONValue.Of(merged);
    }

    /// How high the stage stands above the hall floor (stage.deck_m): what stands on its floor goes up or down with
    /// it, the trusses stay where they hang (their heights count from the hall floor).
    public void SetDeck(double m) => Change(L("Change Stage Height"), d =>
    {
        var was = d.Stage.DeckM;
        PutStage(d, s => s.DeckM = Math.Max(0, m));
        foreach (var f in d.Fixtures.Where(f => f.Mount == "floor" && f.Truss is null && OnStage(d.Stage, f.X * d.Width, f.YM)))
            f.ZM += d.Stage.DeckM - was;
    });

    public void SetScreen(bool on) => Change(on ? L("Add LED Wall") : L("Remove LED Wall"), d =>
    {
        if (on) d.Raw["screen"] = JSONValue.Of(new Dictionary<string, JSONValue> { ["width_m"] = Rounded(Math.Min(10, d.Width * 0.55)) });
        else d.Raw.Remove("screen");
    });

    /// The LED wall's pixels (its shape, and what its processor maps), nil: not given (16:9).
    public void SetScreenPixels((int W, int H)? px, int? panel = null) => Change(L("Change LED Wall"), d =>
    {
        static JSONValue Pair((int W, int H) p) => JSONValue.Of([JSONValue.Of(p.W), JSONValue.Of(p.H)]);
        if (d.Raw.GetValueOrDefault("screen")?.Object is not { } obj)
        {
            if (px is not { } p) return;
            d.Raw["screen"] = JSONValue.Of(new Dictionary<string, JSONValue> { ["width_m"] = Rounded(Math.Min(10, d.Width * 0.55)), ["pixels"] = Pair(p) });
            return;
        }
        var o = new Dictionary<string, JSONValue>(obj);
        if (px is { } q) o["pixels"] = Pair(q); else o.Remove("pixels");
        if (panel is { } k) o["panel_px"] = k;
        d.Raw["screen"] = JSONValue.Of(o);
    });

    /// One LED panel's pixels (the hang sheet), nil when not given.
    public int? ScreenPanelPx => Doc.Raw.GetValueOrDefault("screen")?.Object?.GetValueOrDefault("panel_px")?.Number is { } n ? (int)n : null;

    // MARK: - trusses

    static int FirstFree(Func<int, bool> taken)
    {
        var i = 1;
        while (taken(i)) i++;
        return i;
    }

    public void AddTruss(double length, bool vertical = false)
    {
        var n = FirstFree(i => Doc.Trusses.Any(t => t.Id == $"truss{i}"));
        var W = Doc.Width;
        var t = new Truss($"truss{n}", length, W / 2, -1.5 - Doc.Trusses.Count % 4 * 1.2,
                          vertical ? length / 2 : Math.Min(Doc.Stage.CeilingM - 1, 4.5), vertical: vertical);
        if (vertical) { t.XM = Doc.Trusses.Count(x => x.Vertical) % 2 == 0 ? -0.6 : W + 0.6; t.YM = -1.5; }
        Change(vertical ? L("Add Tower") : L("Add Truss"), d => d.Trusses.Add(t));
        Selection = EditorSelection.Truss(t.Id);
    }

    /// A light stand (a bridge or a T-bar) just behind the stage edge, at the height it goes up to; T-bars in pairs
    /// left and right of the middle.
    public void AddStand(Truss.StandPreset p)
    {
        var W = Doc.Width;
        var tbars = Doc.Trusses.Count(x => x.Type == "tbar");
        var t = new Truss(NewTrussID(p.Type == "tbar" ? "stand" : "bridge"), p.LengthM,
                          p.Type == "tbar" ? (tbars % 2 == 0 ? W * 0.18 : W * 0.82) : W / 2,
                          -0.8 - (p.Type == "tbar" ? tbars / 2 : Doc.Trusses.Count(x => x.Type == "bridge")) * 1.2,
                          Math.Min(p.MaxHeightM, Doc.Stage.CeilingM - 0.5))
        {
            Type = p.Type, MaxKg = p.MaxKg, MaxHeightM = p.MaxHeightM, MinHeightM = p.MinHeightM,
        };
        Change(p.Type == "tbar" ? L("Add T-Bar Stand") : L("Add Light Bridge"), d => d.Trusses.Add(t));
        Selection = EditorSelection.Truss(t.Id);
    }

    /// A flight case on the stage floor, as a riser for one or two heads: in pairs left and right of the booth, each
    /// next pair further out.
    public void AddCase(double length, double depth, double height)
    {
        var W = Doc.Width;
        var n = Doc.Trusses.Count(x => x.IsCase);
        var x = n % 2 == 0 ? W * (0.3 - 0.12 * (n / 2)) : W * (0.7 + 0.12 * (n / 2));
        var t = Truss.FlightCase(NewTrussID("case"), length, depth, height, Math.Max(length / 2, Math.Min(W - length / 2, x)), -0.6);
        t.ZM += Ground(Doc.Stage, t.XM, t.YM);  // on a raised stage: on its deck
        Change(L("Add Flight Case"), d => d.Trusses.Add(t));
        Selection = EditorSelection.Truss(t.Id);
    }

    /// A round truss (a circle, or a half circle opening towards the audience) over the middle of the stage.
    public void AddRing(double diameter, double arc = 360)
    {
        var W = Doc.Width;
        var t = Truss.Ring(NewTrussID(arc >= 359.5 ? "ring" : "arc"), diameter, arc, W / 2, -0.6 - diameter / 2,
                           Math.Min(Doc.Stage.CeilingM - 1, 4.5), arc >= 359.5 ? 0 : 180);
        Change(arc >= 359.5 ? L("Add Round Truss") : L("Add Half Circle"), d => d.Trusses.Add(t));
        Selection = EditorSelection.Truss(t.Id);
    }

    /// A carré (a rectangle of truss on its own four legs) round the DJ booth: its front side just in front of the
    /// stage edge, its frame as high as its legs go.
    public void AddCarre(double width, double depth)
    {
        var W = Doc.Width;
        var n = Doc.Trusses.Count(x => x.IsCarre);
        var t = Truss.Carre(NewTrussID("carre"), width, depth, W / 2, 1 - depth / 2 + n * (depth + 1),
                            Math.Min(Truss.CarreHeightM, Doc.Stage.CeilingM - 0.5));
        Change(L("Add Carré"), d => d.Trusses.Add(t));
        Selection = EditorSelection.Truss(t.Id);
    }

    /// A scaffold wall at the back of the stage: as many as there are, each a little further back. The LED wall hangs
    /// on it.
    public void AddScaffold(double width, double height)
    {
        var W = Doc.Width;
        var n = Doc.Trusses.Count(x => x.IsScaffold);
        var back = Math.Min(10, Math.Max(6.5, W * 0.45)) + 0.5 + n * 2.0;
        var h = Doc.Stage.Outdoor ? height : Math.Min(height, Doc.Stage.CeilingM - 0.3);
        var t = Truss.Scaffold(NewTrussID("wall"), width, h, W / 2, -back);
        Change(L("Add Scaffold"), d => d.Trusses.Add(t));
        Selection = EditorSelection.Truss(t.Id);
    }

    public void UpdateTruss(string id, Action<Truss> body) => UpdateTruss(id, L("Change Truss"), body);

    public void UpdateTruss(string id, string name, Action<Truss> body) => Change(name, d =>
    {
        var i = d.Trusses.FindIndex(t => t.Id == id);
        if (i < 0) return;
        var oldRot = d.Trusses[i].RotDeg;
        body(d.Trusses[i]);
        d.Trusses[i].Normalise();
        var turn = d.Trusses[i].RotDeg - oldRot;
        if (turn != 0)  // clamped fixtures turn with their truss
            foreach (var f in d.Fixtures.Where(f => f.Truss == id)) f.RotDeg = Wrap(f.RotDeg + turn);
        FollowTruss(d, d.Trusses[i]);
    });

    /// Fixtures on a truss go where the truss goes.
    static void FollowTruss(RigDocument d, Truss t)
    {
        foreach (var f in d.Fixtures.Where(f => f.Truss == t.Id)) Place(f, t, f.TrussPos ?? 0, d.Width);
    }

    /// Clamp a fixture to a truss (amadeus/rig/trusses.py place: the same rules).
    public static void Place(PlacedFixture f, Truss t, double u, double width)
    {
        if (t.IsScaffold)  // onto the ledger it is on (new here: the top one)
        {
            var lift = Math.Min(t.ScaffoldLifts, Math.Max(1, f.TrussLift ?? t.ScaffoldLifts));
            Place(f, t.Ledger(lift), u, width);
            f.TrussLift = lift;
            return;
        }
        f.TrussLift = null;
        if (t.IsCase)  // standing on its lid, never off its ends
        {
            u = Math.Max(-t.LengthM / 2 + 0.1, Math.Min(t.LengthM / 2 - 0.1, u));
            var p = t.Point(u);
            f.Truss = t.Id; f.TrussPos = u; f.Waiting = false;
            f.Side = "top"; f.Mount = "stand"; f.MountRoll = null;
            f.RotDeg = t.RotDeg;
            f.X = p.X / width; f.YM = p.Y; f.ZM = p.Z + Truss.CaseTop;
            return;
        }
        if (t.IsClosed) u = t.Wrapped(u);  // round the loop: past one end is the other
        if (t.IsCarre) u = t.CarreClear(u);  // not on a corner
        u = t.Vertical ? Math.Max(0.2, Math.Min(t.LengthM, u)) : Math.Max(-t.LengthM / 2, Math.Min(t.LengthM / 2, u));
        if (f.Truss != t.Id && !t.Vertical) f.RotDeg = t.RotDeg;  // clamped on: square to the truss
        if (t.IsLoop)  // on a ring or a carré: always turned with it, its front out of it
        {
            var r = (t.DirectionDeg(u) + 180) % 360;
            if (r < 0) r += 360;
            f.RotDeg = Rounded((r - 180) * 10) / 10;
        }
        f.Truss = t.Id;
        f.TrussPos = u;
        f.Waiting = false;
        if (t.Vertical)
        {
            // a tower's four faces: the fixture hangs off the face (base against the truss, head out of it, like
            // on a box truss's side); only on top does it stand
            var side = f.Side is { } s0 && TowerSides.Contains(s0) ? s0 : "front";
            var bottom = t.ZM - t.LengthM / 2;
            f.Side = side;
            if (side == "top")
            {
                f.TrussPos = t.LengthM;
                f.X = t.XM / width;
                f.YM = t.YM;
                f.ZM = bottom + t.LengthM + TowerTop;
                f.Mount = "stand";
                f.MountRoll = null;
            }
            else
            {
                var n = TowerNormal(t, side);
                f.TrussPos = Math.Max(0.2, Math.Min(t.LengthM - 0.2, u));
                f.X = (t.XM + n.X * TowerOut) / width;
                f.YM = t.YM + n.Y * TowerOut;
                f.ZM = bottom + f.TrussPos.Value;
                f.Mount = "hang";
                f.MountRoll = 90;
                var r = Math.Atan2(-n.X, n.Y) * 180 / Math.PI;
                if (r < 0) r += 360;
                f.RotDeg = Rounded(r * 10) / 10;
            }
        }
        else
        {
            // the box truss's four sides: under it, on top, on the front (audience) or the back face
            var side = f.Side is { } s1 && Sides.Contains(s1) ? s1 : f.Mount == "stand" ? "top" : "under";
            // n: towards the audience (on a loop: out of it)
            var p = t.Point(u);
            var r = t.DirectionDeg(u) * Math.PI / 180;
            var n = new Vec2(-Math.Sin(r), Math.Cos(r));
            var q = p.XY;
            var z = p.Z;
            // under = 0°, front = 90°, on top = 180°, back = 270°: the fixture rolled about the truss
            double drop = t.IsDeco ? DecoDrop : t.IsTube ? TubeDrop : HangDrop, outward = t.IsDeco ? DecoOut : t.IsTube ? TubeOut : SideOut;
            switch (side)
            {
                case "top": z += drop; break;
                case "front": q += n * outward; break;
                case "back": q -= n * outward; break;
                default: z -= drop; break;
            }
            f.Side = side;
            f.Mount = side == "top" ? "stand" : "hang";
            f.MountRoll = side == "front" ? 90 : side == "back" ? 270 : null;
            f.X = q.X / width;
            f.YM = q.Y;
            f.ZM = z;
        }
    }

    static string Capitalized(string s) => s.Length == 0 ? s : char.ToUpperInvariant(s[0]) + s[1..];

    /// The undo name of moving onto a side ("Move to Front").
    static string MoveToName(string side) => side switch
    {
        "under" => L("Move to Under"),
        "top" => L("Move to Top"),
        "front" => L("Move to Front"),
        "back" => L("Move to Back"),
        "left" => L("Move to Left"),
        "right" => L("Move to Right"),
        _ => L("Move to {0}", Capitalized(side)),
    };

    /// Every selected fixture on a scaffold: onto this ledger.
    public void SetLift(IReadOnlySet<string> ids, int lift) => Change(L("Move to Lift {0}", lift), d =>
    {
        foreach (var f in d.Fixtures.Where(f => ids.Contains(f.Id)))
        {
            if (d.Trusses.FirstOrDefault(t => t.Id == f.Truss) is not { IsScaffold: true } t) continue;
            f.TrussLift = lift;
            Place(f, t, f.TrussPos ?? 0, d.Width);
        }
    });

    public void SetSide(string id, string side) => UpdateFixture(id, MoveToName(side), f => f.Side = side);

    /// Every selected fixture on a box truss: onto this side of it.
    public void SetSide(IReadOnlySet<string> ids, string side) => Change(MoveToName(side), d =>
    {
        foreach (var f in d.Fixtures.Where(f => ids.Contains(f.Id)))
        {
            if (f.Truss is not { } tid || d.Trusses.FirstOrDefault(t => t.Id == tid) is not { } t
                || !(t.Vertical ? TowerSides : Sides).Contains(side)) continue;
            f.Side = side;
            Place(f, t, f.TrussPos ?? 0, d.Width);
        }
    });

    // MARK: - fixtures

    public void UpdateFixture(string id, Action<PlacedFixture> body) => UpdateFixture(id, L("Change Fixture"), body);

    public void UpdateFixture(string id, string name, Action<PlacedFixture> body) => Change(name, d =>
    {
        if (d.Fixtures.FirstOrDefault(f => f.Id == id) is not { } f) return;
        body(f);
        f.Waiting = false;
        if (f.Truss is { } tid && d.Trusses.FirstOrDefault(t => t.Id == tid) is { } t) Place(f, t, f.TrussPos ?? 0, d.Width);
    });

    /// These fixtures light the DJ (DJ spots), or play in the show again.
    public void SetDjSpot(IEnumerable<string> ids, bool on) =>
        Change(on ? L("Make DJ Spot") : L("Stop Lighting the DJ"), d => d.SetDjSpot(ids, on));

    /// Where the row of these tilting bars points (null or blank: by where it stands).
    public void SetBarAim(IEnumerable<string> ids, string? aim) =>
        Change(L("Change Where the Row Points"), d => d.SetBarAim(ids, aim));

    // main character

    /// What the show is built around on this rig (amadeus/rig/group_settings.py: one model, or one hand-made group;
    /// "" nobody), and what it could be. Kept by the engine in the rig, not in this document: a choice is saved at
    /// once, and the show plays it from the next track.
    public string MainCurrent { get; private set; } = "";
    public IReadOnlyList<MainChoice> MainChoices { get; private set; } = [];

    public async Task LoadMain(IRigEditorHost host)
    {
        if (Doc.Set.Length == 0 || !await host.EnsureSetupService()) return;
        try { (MainCurrent, var choices) = await host.Api.MainCharacter(Doc.Rig, Doc.Set); MainChoices = choices; }
        catch { return; }
        Changed(nameof(MainCurrent));
    }

    public async Task SetMain(IRigEditorHost host, string choice)
    {
        if (Doc.Set.Length == 0 || choice == MainCurrent) return;
        try
        {
            await host.Api.SetMainCharacter(Doc.Rig, Doc.Set, choice);
            var label = MainChoices.FirstOrDefault(c => c.Id == choice)?.Label;
            Message = label is null ? L("The show is built around nobody") : L("The show is built around {0} from the next track", label);
        }
        catch (Exception e) { Message = e.Message; }
        await LoadMain(host);
        if (MainChoices.FirstOrDefault(c => c.Id == MainCurrent) is { } c) Select(c.Ids.ToList());
    }

    /// Heads into one group the show plays as a line (null or blank: grouped by where they stand).
    public void SetGroup(IEnumerable<string> ids, string? name)
    {
        var n = name?.Trim() ?? "";
        Change(n.Length == 0 ? L("Group Automatically") : L("Group as {0}", n), d => d.SetGroup(ids, n));
    }

    // MARK: - the group table (GroupTable.cs)

    IReadOnlyList<LightGroup> _lightGroups = [];
    /// The groups of lights on the layout as it is now, saved or not (amadeus/rig/group_settings.py light_groups).
    public IReadOnlyList<LightGroup> LightGroups { get => _lightGroups; private set => Set(ref _lightGroups, value); }
    string? _groupsProblem;
    public string? GroupsProblem { get => _groupsProblem; private set => Set(ref _groupsProblem, value); }

    int _groupsAsked;

    /// The groups asked of the engine for the layout as it is now (an answer to an older layout that comes later is dropped).
    public async Task LoadGroups(IRigEditorHost host)
    {
        var asked = ++_groupsAsked;
        if (SetName.Length == 0) { LightGroups = []; return; }
        try
        {
            if (!await host.EnsureSetupService()) throw SetupAPIException.NotRunningError();
            var before = Doc.Clone();
            var fresh = await host.Api.LayoutGroups(LayoutDict());
            if (asked != _groupsAsked || !Same(Doc, before)) return;  // changed again meanwhile: the next load answers that
            LightGroups = KeepPlaces(fresh, LightGroups);
            GroupsProblem = null;
        }
        catch (Exception e) when (e is not OutOfMemoryException)
        {
            if (asked == _groupsAsked) GroupsProblem = Error(e);
        }
    }

    /// The engine sorts groups by kind and place, and numbers automatic names in that order: after a move the table
    /// would jump. Each group keeps the place of the one it shares most fixtures with (by name when even); a group
    /// made new goes last.
    public static IReadOnlyList<LightGroup> KeepPlaces(IReadOnlyList<LightGroup> fresh, IReadOnlyList<LightGroup> old)
    {
        if (old.Count == 0) return fresh;
        int Place(LightGroup g)
        {
            var ids = g.Ids.ToHashSet();
            int bestShared = 0, best = old.Count;
            for (var i = 0; i < old.Count; i++)
            {
                var shared = old[i].Ids.Count(ids.Contains) * 2 + (old[i].Name == g.Name ? 1 : 0);
                if (shared > bestShared) { bestShared = shared; best = i; }
            }
            return best;
        }
        return [.. fresh.Select((g, i) => (g, i, place: Place(g))).OrderBy(x => x.place).ThenBy(x => x.i).Select(x => x.g)];
    }

    /// A move shown in the table at once, before the engine has answered: the fixtures out of their groups, into
    /// `name` (a group that isn't there yet goes last); a group left empty goes.
    void ShowMove(IReadOnlySet<string> ids, string? name, bool heads)
    {
        var sorted = ids.Order(StringComparer.Ordinal).ToList();
        var groups = LightGroups.Select(g => g with { Ids = [.. g.Ids.Where(id => !ids.Contains(id))] }).ToList();
        if (name is not null)
        {
            var i = groups.FindIndex(g => g.Name == name);
            if (i >= 0) groups[i] = groups[i] with { Ids = [.. groups[i].Ids, .. sorted] };
            else groups.Add(new LightGroup(name, heads, sorted, Auto: false, How: L("Grouped by hand")));
        }
        LightGroups = [.. groups.Where(g => g.Ids.Count > 0)];
    }

    /// Fixtures dragged onto a group in the table. Into a group made by hand they take its name; into an automatic
    /// one the whole group becomes one by hand under its name (else the engine would sort them back where they
    /// stand). Heads and the other lights play in groups of their own kind.
    public void Regroup(IEnumerable<string> ids, LightGroup g)
    {
        var moving = ids.Except(g.Ids).ToHashSet();
        if (moving.Count == 0) return;
        var heads = new Dictionary<string, bool>();
        foreach (var grp in LightGroups)
            foreach (var id in grp.Ids) heads.TryAdd(id, grp.Heads);
        if (!moving.All(id => heads.TryGetValue(id, out var h) && h == g.Heads))
        {
            Message = g.Heads ? L("Only moving heads go in a group of heads") : L("Moving heads play in head groups, not with these lights");
            return;
        }
        Change(L("Move to {0}", g.Name), d => d.SetGroup(g.Auto ? g.Ids.Union(moving).ToList() : moving, g.Name));
        ShowMove(moving, g.Name, g.Heads);
    }

    /// Fixtures dropped on New Group: a group by hand of their own.
    public void NewGroup(IEnumerable<string> ids)
    {
        var taken = LightGroups.Select(g => g.Name).Union(Doc.GroupNames).ToHashSet();
        var name = Enumerable.Range(1, int.MaxValue - 1).Select(n => $"group {n}").First(n => !taken.Contains(n));
        var list = ids.ToHashSet();
        Change(L("New Group"), d => d.SetGroup(list, name));
        var heads = LightGroups.FirstOrDefault(g => g.Ids.Any(list.Contains))?.Heads ?? true;
        ShowMove(list, name, heads);
    }

    /// A group under another name (an automatic one becomes a group by hand: the name is kept on its fixtures).
    public void RenameGroup(LightGroup g, string name)
    {
        var n = name.Trim();
        if (n.Length == 0 || (n == g.Name && !g.Auto)) return;
        Change(L("Rename Group"), d => d.SetGroup(g.Ids, n));
        LightGroups = [.. LightGroups.Select(o => o.Name == g.Name ? o with { Name = n, Auto = false } : o)];
    }

    /// Fixtures back to being grouped by where they stand (the table's Automatic).
    public void Ungroup(IEnumerable<string> ids)
    {
        var hand = ids.Where(id => Doc.Group(id) is not null).ToList();
        if (hand.Count == 0) { Message = L("These are grouped automatically already"); return; }
        SetGroup(hand, null);
    }

    /// The fixture the pointer is over in the table, lit a little on the stage.
    public void Hover(string? fixture)
    {
        var key = fixture is null ? null : $"fixture:{fixture}";
        if (key == _hovered) return;
        _hovered = key;
        Refresh();
    }

    public void Attach(string id, string? trussID)
    {
        if (Doc.Trusses.FirstOrDefault(t => t.Id == trussID) is { IsCase: true } c && OnCaseNow(Doc, c, [id]).Count >= Truss.CaseMax)
        {
            Message = L("{0} carries two fixtures already", c.Id);
            return;
        }
        UpdateFixture(id, trussID is null ? L("Take Off Truss") : L("Put on Truss"), f =>
        {
            if (trussID is not null)
            {
                f.Truss = trussID;
                f.TrussPos = 0;
                if (f.Mount == "floor") f.Mount = "hang";
            }
            else
            {
                f.Truss = null; f.TrussPos = null; f.Side = null; f.MountRoll = null;
                f.Mount = "floor"; f.ZM = FloorHeight(Doc.Stage, f);
            }
        });
    }

    /// Back to waiting in front of the stage: not mounted on this rig any more (the set keeps them).
    public void Unmount(IReadOnlySet<string> ids)
    {
        Change(ids.Count == 1 ? L("Unmount Fixture") : L("Unmount {0} Fixtures", ids.Count), d =>
        {
            foreach (var f in d.Fixtures.Where(f => ids.Contains(f.Id)))
            {
                f.Waiting = true;
                f.Truss = null; f.TrussPos = null; f.Side = null; f.MountRoll = null;
                f.RotDeg = 0; f.Aim = null;
            }
            LineUpWaiting(d);
        });
        Selection = null;
        Group = new HashSet<string>();
    }

    /// Waiting fixtures stand in a row on the floor at the front of the stage (as the engine puts them).
    static void LineUpWaiting(RigDocument d)
    {
        var waiting = d.Fixtures.Where(f => f.Waiting).ToList();
        for (var k = 0; k < waiting.Count; k++)
        {
            waiting[k].X = (k + 1.0) / (waiting.Count + 1);
            waiting[k].YM = -0.3;
            waiting[k].ZM = FloorHeight(d.Stage, waiting[k]);
            waiting[k].Mount = "floor";
        }
    }

    /// Fixtures in a row along a truss, centred as near `u` as there is room (or one above the other on a tower),
    /// `spacing` apart, clear of the fixtures already on that side of the truss.
    /// Returns the ones it had no room for (a full flight case): they stay where they were.
    internal static List<string> Arrange(RigDocument d, IReadOnlyList<string> ids, Truss t, double u, string? side, Func<PlacedFixture, double> width)
    {
        if (t.IsCase) return OnCase(d, ids, t, u);
        var n = (double)ids.Count;
        var own = ids.Select(id => d.Fixtures.FirstOrDefault(f => f.Id == id)).OfType<PlacedFixture>().Select(width).DefaultIfEmpty(0.4).Max();
        var gap = t.IsStand ? StandGap : 0.15;
        var step = t.Vertical ? 0.6 : t.IsStand ? own + gap : Math.Max(Spacing, own + gap);
        var span = step * (n - 1);
        // keep the whole row on the truss
        double lo = t.Vertical ? 0.3 : -t.LengthM / 2, hi = t.Vertical ? t.LengthM - 0.3 : t.LengthM / 2;
        var mine = ids.ToHashSet();
        var lift = d.Fixtures.FirstOrDefault(f => f.Id == ids.FirstOrDefault())?.TrussLift;
        var busy = d.Fixtures
            .Where(f => !mine.Contains(f.Id) && f.Truss == t.Id && (t.Vertical || (f.Side ?? "under") == (side ?? "under"))
                        && (!t.IsScaffold || f.TrussLift == lift))
            .Where(f => f.TrussPos is not null)
            .Select(f => (Pos: f.TrussPos!.Value, Width: t.Vertical ? 0.45 : width(f))).ToList();
        bool Fits(double start) =>  // housings at least `gap` apart
            start >= lo - 1e-6 && start + span <= hi + 1e-6
            && Enumerable.Range(0, ids.Count).All(k => busy.All(b => Math.Abs(start + step * k - b.Pos) >= (own + b.Width) / 2 + gap - 1e-6));
        var wanted = Math.Max(lo, Math.Min(hi - span, u - span / 2));
        // the nearest free stretch: try further and further to either side
        double? found = null;
        for (var i = 0; found is null; i++)
        {
            var off = i * 0.05;
            if (off > t.LengthM) break;
            if (Fits(wanted - off)) found = wanted - off;
            else if (Fits(wanted + off)) found = wanted + off;
        }
        var start = found ?? wanted;
        for (var k = 0; k < ids.Count; k++)
        {
            if (d.Fixtures.FirstOrDefault(f => f.Id == ids[k]) is not { } f) continue;
            if (f.Truss != t.Id)
            {
                f.Side = side;
                if (f.Mount == "floor" || f.Waiting) f.Mount = "hang";
            }
            Place(f, t, start + step * k, d.Width);
        }
        return [];
    }

    /// Where the fixtures already on a flight case (not `except`) stand on its lid.
    public static List<double> OnCaseNow(RigDocument d, Truss t, IReadOnlyCollection<string>? except = null) =>
        d.Fixtures.Where(f => f.Truss == t.Id && except?.Contains(f.Id) != true).Select(f => f.TrussPos ?? 0).ToList();

    /// Fixtures onto a flight case: as many as it has room for (two at most), one in the middle, two side by side.
    /// Returns the ones it had no room for (they stay where they were).
    static List<string> OnCase(RigDocument d, IReadOnlyList<string> ids, Truss t, double u)
    {
        var others = OnCaseNow(d, t, ids.ToHashSet());
        var take = ids.Take(Math.Max(0, Truss.CaseMax - others.Count)).ToList();
        double[] spots = take.Count == 2 ? [-t.LengthM / 4, t.LengthM / 4] : take.Count == 1 ? [t.CaseSpot(u, others)] : [];
        foreach (var (id, spot) in take.Zip(spots))
            if (d.Fixtures.FirstOrDefault(f => f.Id == id) is { } f) Place(f, t, spot, d.Width);
        return ids.Skip(take.Count).ToList();
    }

    /// Fixtures in a row on the floor around a point, left to right.
    static void LineUp(RigDocument d, IReadOnlyList<string> ids, Vec2 p)
    {
        var span = Spacing * (ids.Count - 1);
        for (var k = 0; k < ids.Count; k++)
        {
            if (d.Fixtures.FirstOrDefault(f => f.Id == ids[k]) is not { } f) continue;
            f.Truss = null; f.TrussPos = null; f.Side = null; f.MountRoll = null;
            f.Waiting = false;
            f.Mount = "floor";
            f.X = (p.X - span / 2 + Spacing * k) / d.Width;
            f.YM = p.Y;
            f.ZM = FloorHeight(d.Stage, f);
        }
    }

    /// Adds fixtures to the set: spread along the selected truss, or in a row on the stage floor. No start
    /// addresses: you give them on the Sets page (a guess is usually wrong, and then they overlap).
    public void AddFixtures(string key, string mode, int count)
    {
        if (Definition(key) is not { } def || count <= 0) return;
        var last = key.Split('/').LastOrDefault() ?? "";
        var letters = new string(last.TakeWhile(char.IsLetter).ToArray());
        var prefix = letters.Length == 0 ? "fx" : letters;
        Change(L("Add {0} × {1}", count, def.Model), d =>
        {
            var truss = Selection?.TrussId is { } tid ? d.Trusses.FirstOrDefault(t => t.Id == tid) : null;
            var newIDs = new List<string>();
            for (var k = 0; k < count; k++)
            {
                var n = 1;
                while (d.Fixtures.Any(f => f.Id == $"{prefix}{n}") || newIDs.Contains($"{prefix}{n}")) n++;
                var id = $"{prefix}{n}";
                newIDs.Add(id);
                var f = new PlacedFixture(id, key, mode, 1, null, "floor", (k + 1.0) / (count + 1), -0.6, FloorZ + d.Stage.DeckM, 0, null, null,
                                          null);
                if (truss is { IsCase: false } t)
                {
                    var span = t.Vertical ? t.LengthM : t.LengthM * 0.9;
                    var pos = t.Vertical ? span * (k + 1.0) / (count + 1) : -span / 2 + span * (k + 0.5) / count;
                    f.Mount = "hang";
                    Place(f, t, pos, d.Width);
                }
                d.Fixtures.Add(f);
            }
            if (truss is { IsCase: true } c) OnCase(d, newIDs, c, 0);  // as many as it has room for
        });
    }

    // MARK: - auto-mount

    static string Error(Exception e) => e is AggregateException { InnerException: { } inner } ? inner.Message : e.Message;

    /// Mount fixtures the engine's way (amadeus/rig/automount.py): `ids`, or the ones waiting, or `all`.
    /// One undoable change; nothing is saved until Save.
    public async Task AutoMount(IRigEditorHost host, IReadOnlyList<string>? ids = null, bool all = false)
    {
        Busy = true;
        try
        {
            if (!await host.EnsureSetupService()) throw SetupAPIException.NotRunningError();
            var (places, trusses) = await host.Api.AutomountPlacements(Doc.JsonObject(), ids, all);
            Apply(places, trusses, places.Count == 1 ? L("Auto-Mount Fixture") : L("Auto-Mount {0} Fixtures", places.Count));
            if (trusses is { Length: > 0 } && Doc.Trusses.Count == trusses.Length)
            {
                Message = L("The rig had no trusses: it has {0} now (where its fixtures hung, or a standard set-up)", trusses.Length);
                return;
            }
            Message = places.Count == 0 ? L("Everything is mounted already") : places.Count == 1 ? L("Mounted 1 fixture") : L("Mounted {0} fixtures", places.Count);
        }
        catch (Exception e) when (e is not OutOfMemoryException)
        {
            Message = Error(e);
        }
        finally { Busy = false; }
    }

    /// The hang sheet of the layout as it is now (saved or not), opened in the browser to print or save as PDF:
    /// where every fixture goes, which way round, its DMX address, and labels for the fixtures.
    public async Task HangSheet(IRigEditorHost host)
    {
        Busy = true;
        try
        {
            if (!await host.EnsureSetupService()) throw SetupAPIException.NotRunningError();
            var page = await host.Api.HangSheet(Doc.JsonObject(), Doc.Set, Doc.Rig);
            var path = Path.Combine(Path.GetTempPath(), FileName(L("Hang Sheet – {0} on {1}", Doc.Set, Doc.Rig) + ".html"));
            await File.WriteAllBytesAsync(path, page);
            host.Open(path);
            Message = Doc.WaitingCount > 0 ? L("{0} fixtures aren’t mounted yet: they’re not on the sheet", Doc.WaitingCount) : L("Hang sheet opened in your browser");
        }
        catch (Exception e) when (e is not OutOfMemoryException)
        {
            Message = Error(e);
        }
        finally { Busy = false; }
    }

    /// A file name without the characters Windows doesn't allow in one.
    static string FileName(string s) => string.Concat(s.Select(c => Path.GetInvalidFileNameChars().Contains(c) || c is ':' or '/' or '\\' ? '-' : c));

    // MARK: - the check after hanging

    /// The check after hanging: every fixture lit on its own in the hang sheet's order, a moving head pointing its
    /// beam a known way. What the crew sees wrong is put right here: two fixtures swapped, a head mirrored or turned
    /// round (its calibration). The changes are the editor's like any other: undo, Save.
    public sealed class HangCheck(IReadOnlyList<HangCheckStep> steps)
    {
        public IReadOnlyList<HangCheckStep> Steps { get; set; } = steps;
        public int Index { get; set; }
        public string Output { get; set; } = "";                 // where its DMX goes, in words
        public Dictionary<string, string> Fixed { get; } = [];   // fixture id → what was put right
        public HangCheckStep? Step => Index >= 0 && Index < Steps.Count ? Steps[Index] : null;
    }

    HangCheck? _check;
    public HangCheck? Check { get => _check; set { _check = value; Changed(); } }
    void CheckChanged() => Changed(nameof(Check));

    Dictionary<string, JSONValue> LayoutDict() => Doc.JsonObject();

    // MARK: - the light test (as on the Sets page)

    readonly HashSet<string> _lit = [];
    /// Fixtures the light test keeps on, and their switch-off when the engine's time runs out.
    public IReadOnlySet<string> Lit => _lit;
    readonly Dictionary<string, CancellationTokenSource> _testOff = [];
    readonly Dictionary<string, Vector3> _testDirs = [];
    /// Where each lit head's beam goes (straight out to the audience): drawn on the stage, to compare with the real one.
    public IReadOnlyDictionary<string, Vector3> TestDirs => _testDirs;
    IRigEditorHost? _testHost;
    CancellationTokenSource? _retest;
    Task _retesting = Task.CompletedTask;
    /// The heads being aimed again after a change (the tests wait for it).
    public Task Retesting => _retesting;

    void LitChanged() => Changed(nameof(Lit));

    /// The lit fixtures as a still frame for the stage (nil: none lit).
    public AmadeusKit.Frame? TestFrame()  // AmadeusKit's: the app's global usings bring WinUI's Frame too
    {
        if (_lit.Count == 0) return null;
        var els = Elements();
        var on = els.Select(e => _lit.Contains(e.PartOf ?? e.Fixture ?? e.Id)).ToArray();
        return new AmadeusKit.Frame(on.Select(o => o ? new float[] { 1, 1, 1, 1, 0, 0.5f, 0.5f } : [0, 0, 0, 0, 0, 0.5f, 0.5f]).ToArray(),
                         els.Zip(on, (e, o) => o && _testDirs.TryGetValue(e.PartOf ?? e.Fixture ?? e.Id, out var d) ? d : (Vector3?)null).ToArray());
    }

    /// The fixture moved or turned while lit: its head aimed again from the new placing (the real one moves, the
    /// beam on the stage stays pointing at the audience: they agree once it is placed the way it hangs).
    void ReaimTests()
    {
        if (_lit.Count == 0 || _testHost is not { } host) return;
        _retest?.Cancel();
        var cts = _retest = new CancellationTokenSource();
        _retesting = Reaim(host, cts.Token);
    }

    async Task Reaim(IRigEditorHost host, CancellationToken ct)
    {
        try { await Task.Delay(150, ct); }
        catch (TaskCanceledException) { return; }
        var layout = LayoutDict();
        foreach (var id in _lit.ToList())
        {
            try
            {
                if ((await host.Api.TestLightFront(id, true, layout)).Dir is { } d) _testDirs[id] = d;
                else _testDirs.Remove(id);
            }
            catch (Exception e) when (e is not OutOfMemoryException) { }
        }
        Version++;
    }

    /// Why this fixture can't be lit on the real rig now (nil: it can).
    public string? TestRefusal(IRigEditorHost host, PlacedFixture f)
    {
        if (host.IsVirtual(SetName)) return L("This set only feeds the visualiser: give it a DMX output to test the real lights");
        if (host.EngineRunning) return L("Stop the show to test the lights");
        if (f.Address is null) return L("No start address yet: give it one on the Sets page");
        if (Definition(f.Key) is { Inert.Length: > 0 } d) return L("Not tested: {0}", d.Inert);
        if (Definition(f.Key)?.Kind == "smoke") return L("Smoke machines fire only in the show or the hardware test");
        return null;
    }

    /// The fixture on (the rest of the set dark, a head pointed straight out to the audience) until switched off again.
    public async Task ToggleTest(IRigEditorHost host, string id)
    {
        var on = !_lit.Contains(id);
        if (on) _lit.Add(id); else _lit.Remove(id);
        LitChanged();
        if (_testOff.Remove(id, out var old)) old.Cancel();
        try
        {
            if (!await host.EnsureSetupService()) throw SetupAPIException.NotRunningError();
            _testHost = host;
            var r = await host.Api.TestLightFront(id, on, LayoutDict());
            if (on && r.Dir is { } d) _testDirs[id] = d; else _testDirs.Remove(id);
            Version++;
            if (on)
            {
                Message = L("{0} on: {1}", id, r.Summary);
                SwitchOffLater(id, r.Seconds);
            }
        }
        catch (Exception e) when (e is not OutOfMemoryException)
        {
            _lit.Remove(id);
            _testDirs.Remove(id);
            LitChanged();
            Message = Error(e);
        }
    }

    /// The engine switches a test off by itself after `seconds`: so does the editor.
    async void SwitchOffLater(string id, double seconds)
    {
        var cts = new CancellationTokenSource();
        _testOff[id] = cts;
        try { await Task.Delay(TimeSpan.FromSeconds(seconds), cts.Token); }
        catch (TaskCanceledException) { return; }
        _testOff.Remove(id);
        _lit.Remove(id);
        _testDirs.Remove(id);
        LitChanged();
        Version++;
    }

    /// The real beam went `seen` ("left" / "right" as the audience sees it, "back") instead of to the audience: the
    /// head's calibration put right in the set (its pan home, as amadeus bringup did), and aimed again to see.
    public async Task FixFront(IRigEditorHost host, string id, string seen)
    {
        try
        {
            var fields = await host.Api.HangCheckFix(LayoutDict(), id, seen);
            Change(L("Calibrate {0}", id), d => d.Calibrate(id, fields));   // re-aims it (ReaimTests)
            Message = L("{0} calibrated: its beam should come round to the audience now", id);
        }
        catch (Exception e) when (e is not OutOfMemoryException)
        {
            Message = Error(e);
        }
    }

    public async Task SwitchOffTests(IRigEditorHost host)
    {
        var ids = _lit.ToList();
        _lit.Clear();
        _testDirs.Clear();
        _retest?.Cancel();
        foreach (var c in _testOff.Values) c.Cancel();
        _testOff.Clear();
        LitChanged();
        foreach (var id in ids) await Quietly(() => host.Api.TestLight(id, false, LayoutDict(), false));
    }

    public async Task StartCheck(IRigEditorHost host)
    {
        Busy = true;
        try
        {
            if (!await host.EnsureSetupService()) throw SetupAPIException.NotRunningError();
            var steps = await host.Api.HangCheck(LayoutDict());
            if (steps.Length == 0) { Message = L("Nothing to check: no fixture is mounted yet"); return; }
            Check = new HangCheck(steps);
            await LightCheck(host);
        }
        catch (Exception e) when (e is not OutOfMemoryException)
        {
            Message = Error(e);
        }
        finally { Busy = false; }
    }

    public async Task StopCheck(IRigEditorHost host)
    {
        if (Check?.Step?.Id is not { } id) { Check = null; return; }
        Check = null;
        await Quietly(() => host.Api.TestLight(id, false, LayoutDict(), false));
    }

    static async Task Quietly(Func<Task> op)  // Swift's `_ = try? await …`
    {
        try { await op(); }
        catch (Exception e) when (e is not OutOfMemoryException) { }
    }

    public async Task MoveCheck(IRigEditorHost host, int index)
    {
        if (Check is not { } c || index < 0 || index >= c.Steps.Count) return;
        if (c.Step?.Id is { } id && id != c.Steps[index].Id)
            await Quietly(() => host.Api.TestLight(id, false, LayoutDict(), false));
        if (Check is null) return;
        Check.Index = index;
        CheckChanged();
        await LightCheck(host);
    }

    /// Light the step's fixture (with the layout as it is now, fixes and all) and select it in the view.
    async Task LightCheck(IRigEditorHost host)
    {
        if (Check?.Step is not { } step) return;
        Selection = EditorSelection.Fixture(step.Id);
        Group = new HashSet<string>();
        if (step.Dark.Length > 0) { Check.Output = ""; CheckChanged(); return; }
        string output;
        try
        {
            var r = await host.Api.TestLight(step.Id, true, LayoutDict(), step.Moving);
            output = r.Summary;
        }
        catch (Exception e) when (e is not OutOfMemoryException)
        {
            output = Error(e);
        }
        if (Check is { } now) { now.Output = output; CheckChanged(); }
    }

    /// The head is hung wrong the way the crew saw: its calibration put right, and lit again to see.
    public async Task FixCheck(IRigEditorHost host, HangCheckStep.Fault fault)
    {
        if (Check?.Step is not { } step) return;
        try
        {
            var fields = await host.Api.HangCheckFix(LayoutDict(), step.Id, fault.Fix);
            Change(L("Fix {0}", step.Label), d => d.Calibrate(step.Id, fields));
            if (Check is { } c) c.Fixed[step.Id] = FixText.GetValueOrDefault(fault.Fix) ?? fault.Fix;
            CheckChanged();
            await RelightCheck(host);
        }
        catch (Exception e) when (e is not OutOfMemoryException)
        {
            Message = Error(e);
        }
    }

    public static IReadOnlyDictionary<string, string> FixText => new Dictionary<string, string>
    {
        ["mirrored"] = L("pans the other way now"), ["turned"] = L("turned round now"), ["both"] = L("turned round and pans the other way now"),
    };

    /// The fixture lit at another step's place: the two trade places in the layout. The step stays at its place,
    /// now with the other fixture, lit to see.
    public async Task SwapCheck(IRigEditorHost host, HangCheckStep other)
    {
        if (Check?.Step is not { } step || step.Id == other.Id) return;
        Change(L("Swap {0} and {1}", step.Label, other.Label), d => d.SwapPlacements(step.Id, other.Id));
        await Quietly(() => host.Api.TestLight(step.Id, false, LayoutDict(), false));
        if (Check is { } c)
        {
            c.Fixed[other.Id] = L("swapped with {0}", step.Id);
            c.Fixed[step.Id] = L("swapped with {0}", other.Id);
            CheckChanged();
        }
        await RelightCheck(host);
    }

    /// The steps again after a change (a swap changes which fixture is at a place), at the same place.
    async Task RelightCheck(IRigEditorHost host)
    {
        if (Check is not { } c) return;
        try
        {
            var steps = await host.Api.HangCheck(LayoutDict());
            if (steps.Length > 0 && Check is { } now)
            {
                now.Steps = steps;
                now.Index = Math.Min(c.Index, steps.Length - 1);
                CheckChanged();
            }
        }
        catch (Exception e) when (e is not OutOfMemoryException) { }
        await LightCheck(host);
    }

    /// The fixtures on the spots they already take, put in name order along the rig: top1 at the first place,
    /// top2 at the next (the hang sheet's order), so a name and a place count the same way.
    public async Task PutInOrder(IRigEditorHost host)
    {
        Busy = true;
        try
        {
            if (!await host.EnsureSetupService()) throw SetupAPIException.NotRunningError();
            var places = await host.Api.InOrderPlacements(Doc.JsonObject());
            Apply(places, null, L("Put in Name Order"));
            Message = places.Count == 0 ? L("Already in name order") : L("{0} fixtures in name order now", places.Count);
        }
        catch (Exception e) when (e is not OutOfMemoryException)
        {
            Message = Error(e);
        }
        finally { Busy = false; }
    }

    /// Placements (fixture id → position fields, as in a rig file) onto the fixtures.
    public void Apply(IReadOnlyDictionary<string, Dictionary<string, JSONValue>> places, IReadOnlyList<Truss>? trusses, string name) =>
        Change(name, d =>
        {
            if (trusses is not null && d.Trusses.Count == 0) d.Trusses = trusses.Select(t => t with { }).ToList();  // a rig without trusses got its structure
            foreach (var f in d.Fixtures)
            {
                if (!places.TryGetValue(f.Id, out var p)) continue;
                f.Waiting = false;
                f.Mount = p.GetValueOrDefault("mount")?.String ?? "stand";
                f.X = p.GetValueOrDefault("x")?.Number ?? f.X;
                f.YM = p.GetValueOrDefault("y_m")?.Number ?? f.YM;
                f.ZM = p.GetValueOrDefault("z_m")?.Number ?? f.ZM;
                f.RotDeg = p.GetValueOrDefault("rot_deg")?.Number ?? 0;
                f.Aim = p.GetValueOrDefault("aim")?.Array is { Count: 2 } a ? new Vec2(a[0].Number ?? 0, a[1].Number ?? 0) : null;
                f.Truss = p.GetValueOrDefault("truss")?.String;
                f.TrussPos = p.GetValueOrDefault("truss_pos_m")?.Number;
                f.TrussLift = (int?)p.GetValueOrDefault("truss_lift")?.Number;
                f.Side = p.GetValueOrDefault("truss_side")?.String;
                f.MountRoll = p.GetValueOrDefault("mount_roll_deg")?.Number;
            }
            LineUpWaiting(d);
        });

    // MARK: - zones

    public enum ZonePreset { Wall, FloorArea, KeepIn, LaserAudience, LaserPlane }

    public static readonly ZonePreset[] ZonePresets = Enum.GetValues<ZonePreset>();

    public static string Title(ZonePreset p) => p switch
    {
        ZonePreset.Wall => L("Keep Beams Off a Wall or Set Piece"),
        ZonePreset.FloorArea => L("Keep Beams Off a Floor Area"),
        ZonePreset.KeepIn => L("Keep Beams Inside an Area"),
        ZonePreset.LaserAudience => L("Laser Safety: Audience Box (no lasers)"),
        _ => L("Laser Safety: Floating Plane"),
    };

    public static string Symbol(ZonePreset p) => p switch
    {
        ZonePreset.Wall => "rectangle.portrait",
        ZonePreset.FloorArea => "rectangle.dashed",
        ZonePreset.KeepIn => "cube.transparent",
        ZonePreset.LaserAudience => "person.3.fill",
        _ => "square.3.layers.3d.down.right",
    };

    public void AddZone(ZonePreset p)
    {
        var W = Doc.Width;
        var D = Doc.Stage.RoomDepthM;
        var back = Math.Min(-2.5, (Doc.Fixtures.Count == 0 ? -1 : Doc.Fixtures.Min(f => f.YM)) - 1.5);  // the room's back wall (as the visualisers place it)
        var n = FirstFree(i => Doc.Zones.Any(z => z.Id == $"zone{i}"));
        var id = $"zone{n}";
        var z = p switch
        {
            ZonePreset.Wall => new Zone(id, L("Back wall"), "avoid", "rect", new Vec3(W / 2, back + 0.1, 3), [Math.Min(W, 8), 4]),
            ZonePreset.FloorArea => new Zone(id, L("VIP corner"), "avoid", "rect", new Vec3(W * 0.85, D * 0.3, 0.05), [3, 3], tiltDeg: 90),
            ZonePreset.KeepIn => new Zone(id, L("Dance floor and sky"), "keep_in", "box", new Vec3(W / 2, D * 0.35, Doc.Stage.CeilingM / 2),
                                          [W + 2, D * 0.7, Doc.Stage.CeilingM]),
            ZonePreset.LaserAudience => new Zone(id, L("Audience (no lasers)"), "laser_out", "box", new Vec3(W / 2, D / 2 + 0.25, 1.5),
                                                 [W + 6, D - 0.5, 3]),
            _ => new Zone(id, L("No lasers below"), "laser_out", "rect", new Vec3(W / 2, D / 2, 3.0), [W + 6, D], tiltDeg: 90),
        };
        Change(L("Add Zone"), d => d.Zones.Add(z));
        Selection = EditorSelection.Zone(z.Id);
    }

    public void UpdateZone(string id, Action<Zone> body) => UpdateZone(id, L("Change Zone"), body);

    public void UpdateZone(string id, string name, Action<Zone> body) => Change(name, d =>
    {
        if (d.Zones.FirstOrDefault(z => z.Id == id) is { } z) body(z);
    });

    /// Delete/Backspace: a zone or truss is deleted; fixtures are unmounted (they stay in the set, waiting in front).
    public void DeleteSelection()
    {
        if (Selection is not { } sel) return;
        switch (sel.Kind)
        {
            case EditorSelectionKind.Zone:
                Change(L("Delete Zone"), d => d.Zones.RemoveAll(z => z.Id == sel.Id));
                break;
            case EditorSelectionKind.Truss:
                Change(L("Delete Truss"), d =>
                {
                    d.Trusses.RemoveAll(t => t.Id == sel.Id);
                    foreach (var f in d.Fixtures.Where(f => f.Truss == sel.Id))
                    {
                        f.Truss = null; f.TrussPos = null;
                        f.Mount = "floor"; f.ZM = FloorHeight(d.Stage, f);
                    }
                });
                break;
            case EditorSelectionKind.Fixture:
                Unmount(SelectedFixtures);
                return;
        }
        Selection = null;
    }

    public void DuplicateSelection()
    {
        if (Selection?.ZoneId is { } zid && Doc.Zones.FirstOrDefault(z => z.Id == zid) is { } zone)
        {
            var n = FirstFree(i => Doc.Zones.Any(z => z.Id == $"zone{i}"));
            var c = zone.Clone();
            c.Id = $"zone{n}"; c.Name = L("{0} copy", zone.Name);
            c.CenterV += new Vec3(1, 1, 0);
            Change(L("Duplicate Zone"), d => d.Zones.Add(c));
            Selection = EditorSelection.Zone(c.Id);
            return;
        }
        if (Selection?.TrussId is not { } id || Doc.Trusses.FirstOrDefault(t => t.Id == id) is not { } truss) return;
        var m = FirstFree(i => Doc.Trusses.Any(t => t.Id == $"truss{i}"));
        var copy = truss with { Id = $"truss{m}" };
        if (truss.Vertical) copy.XM += 1.0; else copy.YM -= 1.5;
        Change(L("Duplicate Truss"), d => d.Trusses.Add(copy));
        Selection = EditorSelection.Truss(copy.Id);
    }

    public void RotateSelection(double by)
    {
        switch (Selection)
        {
            case { Kind: EditorSelectionKind.Truss, Id: var id }:
                UpdateTruss(id, L("Rotate Truss"), t => t.RotDeg = Wrap(t.RotDeg + by));
                break;
            case { Kind: EditorSelectionKind.Fixture }:
                var ids = SelectedFixtures;
                Change(L("Rotate"), d =>
                {
                    foreach (var f in d.Fixtures.Where(f => ids.Contains(f.Id)))
                    {
                        f.RotDeg = Wrap(f.RotDeg + by);
                        f.Waiting = false;
                    }
                });
                break;
            case { Kind: EditorSelectionKind.Zone, Id: var zid }:
                UpdateZone(zid, L("Rotate Zone"), z => z.RotDeg = Wrap(z.RotDeg + by));
                break;
        }
    }

    public void Nudge(double dx, double dy)
    {
        switch (Selection)
        {
            case { Kind: EditorSelectionKind.Truss, Id: var id }:
                UpdateTruss(id, L("Move Truss"), t => { t.XM += dx; t.YM += dy; });
                break;
            case { Kind: EditorSelectionKind.Fixture }:
                var ids = SelectedFixtures;
                Change(L("Move"), d =>
                {
                    foreach (var f in d.Fixtures.Where(f => ids.Contains(f.Id)))
                    {
                        f.Waiting = false;
                        if (f.Truss is { } tid && d.Trusses.FirstOrDefault(t => t.Id == tid) is { } t)
                            Place(f, t, (f.TrussPos ?? 0) + dx, d.Width);
                        else
                        {
                            var (x0, y0) = (f.X, f.YM);
                            f.X += dx / d.Width; f.YM += dy;
                            FollowGround(d.Stage, f, x0, y0);
                        }
                    }
                });
                break;
            case { Kind: EditorSelectionKind.Zone, Id: var zid }:
                UpdateZone(zid, L("Move Zone"), z => z.CenterV += new Vec3(dx, dy, 0));
                break;
        }
    }

    /// ↑ / ↓ on fixtures clamped to a truss: round the truss to its next side (under → front → top → back), or
    /// round a tower to its next face (front → right → back → left). False if none of them is on a truss.
    public bool RollAround(int step)
    {
        if (Selection is not { IsFixture: true }) return false;
        var ids = SelectedFixtures;
        if (!Doc.Fixtures.Any(f => ids.Contains(f.Id) && f.Truss is not null)) return false;
        Change(step > 0 ? L("Round the Truss") : L("Round the Truss Back"), d =>
        {
            foreach (var f in d.Fixtures.Where(f => ids.Contains(f.Id)))
            {
                if (f.Truss is not { } tid || d.Trusses.FirstOrDefault(t => t.Id == tid) is not { } t) continue;
                string[] order = t.Vertical ? ["front", "right", "back", "left"] : ["under", "front", "top", "back"];
                var now = f.Side ?? (t.Vertical ? "front" : f.Mount == "stand" ? "top" : "under");
                var k = Math.Max(0, Array.IndexOf(order, now));
                f.Side = order[((k + step) % order.Length + order.Length) % order.Length];
                f.Waiting = false;
                Place(f, t, f.TrussPos ?? 0, d.Width);
            }
        });
        return true;
    }

    public static double Wrap(double a)
    {
        a %= 360;
        if (a > 180) a -= 360;
        if (a <= -180) a += 360;
        return a;
    }

    // MARK: - the drawings under the rig (an import's plans: amadeus/rig/importer/underlay.py)

    IReadOnlyList<Underlay> _underlays = [];
    /// Every drawing under the rig (all its sets'), as the engine has them.
    public IReadOnlyList<Underlay> Underlays
    {
        get => _underlays;
        private set { _underlays = value; Changed(nameof(Underlays), nameof(Drawings)); }
    }
    /// The drawings for what is showing: the set's, or all of them with the rig alone.
    public IReadOnlyList<Underlay> Drawings => _underlays.Where(u => Doc.Set.Length == 0 || u.Set == Doc.Set).ToList();
    readonly Dictionary<string, DrawingPicture> _pictures = [];
    /// A drawing's page, once it is rendered.
    public DrawingPicture? Picture(Underlay u) => _pictures.GetValueOrDefault(u.File);

    /// Remembered per rig in the app's settings: the drawings hidden, how opaque they are.
    const string HiddenKey = "rigDrawingsHidden", OpacityKey = "rigDrawingsOpacity";
    public static readonly double[] Opacities = [0.25, 0.5, 0.75];

    /// The rig's file has drawings (the engine is asked only then).
    bool HasDrawings()
    {
        try { return JSONValue.ParseObject(File.ReadAllBytes(_workspace.RigURL(Doc.Rig)))?.GetValueOrDefault("underlays")?.Array is { Count: > 0 }; }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or System.Text.Json.JsonException) { return false; }
    }

    /// Reads the rig's drawings and renders their pages (once per file). Nothing to show when that fails: the rig
    /// is the same without them.
    public async Task LoadDrawings(IRigEditorHost host)
    {
        if (!HasDrawings()) { if (_underlays.Count > 0) { Underlays = []; Refresh(); } return; }
        try
        {
            if (!await host.EnsureSetupService()) return;
            Underlays = await host.Api.Underlays(Doc.Rig);
            foreach (var u in Drawings)
                if (!_pictures.ContainsKey(u.File) && await host.PagePicture(u.File) is { } p) _pictures[u.File] = p;
            Refresh();
        }
        catch (Exception e) when (e is not OutOfMemoryException) { }
    }

    public bool IsShown(Underlay u) => Defaults.Standard.Object(HiddenKey)?[Doc.Rig]?.Array?.Any(v => v.String == u.Id) != true;

    public void SetShown(Underlay u, bool on)
    {
        var all = Defaults.Standard.Object(HiddenKey)?.Object is { } o ? new Dictionary<string, JSONValue>(o) : [];
        var ids = (all.GetValueOrDefault(Doc.Rig)?.Array ?? []).Select(v => v.String).OfType<string>().Where(id => id != u.Id).ToList();
        if (!on) ids.Add(u.Id);
        if (ids.Count > 0) all[Doc.Rig] = JSONValue.Of(ids.Select(JSONValue.Of));
        else all.Remove(Doc.Rig);
        Defaults.Standard.Set(HiddenKey, JSONValue.Of(all));
        Refresh();
    }

    /// How opaque the drawings are on the floor (25, 50 or 75 %; half by default).
    public double DrawingOpacity
    {
        get => Defaults.Standard.Object(OpacityKey)?[Doc.Rig]?.Number ?? 0.5;
        set
        {
            var all = Defaults.Standard.Object(OpacityKey)?.Object is { } o ? new Dictionary<string, JSONValue>(o) : [];
            all[Doc.Rig] = value;
            Defaults.Standard.Set(OpacityKey, JSONValue.Of(all));
            Changed();
            Refresh();
        }
    }

    /// Lines a drawing up again from two clicks on its page (`a`: the stage's front edge at stage left, `b`: at stage
    /// right, page fractions) `widthM` apart. The engine moves its fixtures and their trusses and saves the rig; the
    /// editor reads it again (unsaved changes here must be saved or discarded first).
    public async Task<bool> LineUp(IRigEditorHost host, Underlay u, Vec2 a, Vec2 b, double widthM)
    {
        Busy = true;
        try
        {
            if (!await host.EnsureSetupService()) throw SetupAPIException.NotRunningError();
            var lined = await host.Api.AlignUnderlay(Doc.Rig, u.Id, a, b, widthM);
            Underlays = _underlays.Any(x => x.Id == lined.Id) ? _underlays.Select(x => x.Id == lined.Id ? lined : x).ToList() : [.. _underlays, lined];
            Reload();
            Refresh();   // the drawing's new corners, also when nothing else changed
            host.ReloadSets();
            var moved = lined.Fixtures.Keys.Count(id => Doc.Fixtures.Any(f => f.Id == id));
            Message = moved == 1 ? L("Lined up: 1 fixture moved") : L("Lined up: {0} fixtures moved", moved);
            return true;
        }
        catch (Exception e) when (e is not OutOfMemoryException)
        {
            Message = Error(e);
            return false;
        }
        finally { Busy = false; }
    }

    /// Takes a drawing away from the rig (the fixtures stay where they are).
    public async Task RemoveDrawing(IRigEditorHost host, Underlay u)
    {
        Busy = true;
        try
        {
            if (!await host.EnsureSetupService()) throw SetupAPIException.NotRunningError();
            Underlays = await host.Api.RemoveUnderlay(Doc.Rig, u.Id);
            Refresh();
            Message = L("Removed the drawing {0}", u.Name);
        }
        catch (Exception e) when (e is not OutOfMemoryException)
        {
            Message = Error(e);
        }
        finally { Busy = false; }
    }

    // MARK: - save / revert

    /// Keeps a name still being typed in a field (the Group box): Ctrl+S saves without leaving the field.
    public Action? KeepTyped { get; set; }

    /// Saved through the engine's setup API: it splits the layout into the rig file and the set file.
    public async Task Save(IRigEditorHost host)
    {
        KeepTyped?.Invoke();
        if (!await host.EnsureSetupService()) throw SetupAPIException.NotRunningError();
        var layout = Doc.JsonObject();
        var saving = Doc.Clone();
        if (Doc.Set.Length == 0)  // the rig alone
            await host.Api.SaveRigStructure(layout, Doc.Rig);
        else
            await host.Api.SaveRig(layout, Doc.Rig, Doc.Set);
        _saved = saving;
        ChangedOnDisk = null;
        Changed(nameof(IsDirty));
        Message = L("Saved {0}", Doc.Rig);
        host.ReloadSets();
    }

    /// The files changed (an auto-mount from elsewhere, a fixture added to the set, your AI assistant): read them
    /// again. With unsaved changes here, nothing is replaced: `ChangedOnDisk` asks which to keep.
    public void ReloadIfClean()
    {
        if (_workspace.Document(Doc.Rig, Doc.Set) is not { } d) return;
        if (Same(d, Doc))  // what is here (just saved, or the same change made elsewhere)
        {
            _saved = d;
            ChangedOnDisk = null;
            Changed(nameof(IsDirty));
            return;
        }
        if (Same(d, _saved)) return;
        if (IsDirty)
        {
            ChangedOnDisk = d;
            return;
        }
        Load(d);
    }

    /// Reads the files again, whatever was changed here (after a line-up the engine saved, with the changes here
    /// saved or discarded first).
    public void Reload()
    {
        if (_workspace.Document(Doc.Rig, Doc.Set) is not { } d) return;
        ChangedOnDisk = null;
        Load(d);
    }

    void Load(RigDocument d)
    {
        Doc = d;
        _saved = d.Clone();
        Selection = null;
        Group = new HashSet<string>();
        Refresh();
    }

    /// The rig or its set as another program saved it, while there are unsaved changes here.
    RigDocument? _changedOnDisk;
    public RigDocument? ChangedOnDisk { get => _changedOnDisk; private set => Set(ref _changedOnDisk, value); }

    /// Takes what was saved elsewhere; the changes made here can come back with Undo.
    public void TakeChangesOnDisk()
    {
        if (ChangedOnDisk is not { } d) return;
        var before = Doc;
        Doc = d;
        _saved = d.Clone();
        ChangedOnDisk = null;
        Refresh();
        RegisterUndo(L("Reload"), before);
    }

    /// Keeps the changes made here: Save puts them over what was saved elsewhere.
    public void KeepChangesHere()
    {
        if (ChangedOnDisk is not { } d) return;
        _saved = d;
        ChangedOnDisk = null;
        Changed(nameof(IsDirty));
    }

    public void Revert()
    {
        var before = Doc;
        Doc = _saved.Clone();
        Refresh();
        RegisterUndo(L("Revert"), before);
    }

    // MARK: - picking and dragging (StageEditing)

    static Vec3 S(Vector3 v) => new(v.X, v.Y, v.Z);

    static double Dot(Vec3 a, Vec3 b) => Vec3.Dot(a, b);

    /// Distance from a ray to a segment, and how far along the ray.
    static (double Dist, double T) RayToSegment(Vec3 o, Vec3 d, Vec3 a, Vec3 b)
    {
        var u = b - a;
        var w = o - a;
        double A = Dot(d, d), B = Dot(d, u), C = Dot(u, u), D = Dot(d, w), E = Dot(u, w);
        var den = A * C - B * B;
        var tc = den > 1e-9 ? (A * E - B * D) / den : E / Math.Max(C, 1e-9);
        tc = Math.Max(0, Math.Min(1, tc));
        var sc = Math.Max(0, (B * tc - D) / A);
        return (((o + d * sc) - (a + u * tc)).Length, sc);
    }

    /// The truss under the pointer as seen from the camera (not where the pointer meets the floor): the one the
    /// ray passes closest to, within about 3° of view (at least 35 cm), and where along it. `Point`: the ray's
    /// point nearest the truss (its height: on a scaffold, the ledger).
    (Truss T, double U, Vec3 Point)? TrussUnder(Vec3 o, Vec3 d, bool scaffolds = true)
    {
        (Truss T, double U, Vec3 Point, double Score)? best = null;
        foreach (var t in Doc.Trusses.Where(x => scaffolds || !x.IsScaffold))
        {
            IReadOnlyList<(Vec3 A, Vec3 B)> pieces = t.Vertical ? [(new Vec3(t.XM, t.YM, 0), new Vec3(t.XM, t.YM, t.ZM + t.LengthM / 2))] : t.Pieces();
            foreach (var (a, b) in pieces)
            {
                var (dist, along) = RayToSegment(o, d, a, b);
                if (!(along > 0 && dist < Math.Max(TrussReach, along * DropAngle))) continue;
                var score = dist / Math.Max(along, 0.5);   // how far off the pointer is, as an angle on screen
                if (best is { } bb && !(score < bb.Score)) continue;
                var hit = o + d * along;
                var u = t.Vertical ? hit.Z - (t.ZM - t.LengthM / 2) : t.Project(hit.XY).U;
                best = (t, u, hit, score);
            }
        }
        return best is { } r ? (r.T, r.U, r.Point) : null;
    }

    public const double DropAngle = 0.05;     // ~3° of view: a fixture dragged this close to a truss on screen goes onto it
    public const double TrussReach = 0.35;    // and at least this close (m), for a truss right in front of the camera

    /// Where a ray goes through the front of a scaffold, within its reach: which one, how far along, which ledger, and
    /// how far along the ray.
    (Truss T, double U, int Lift, double Ray)? Wall(Vec3 o, Vec3 d)
    {
        (Truss T, double U, int Lift, double Ray)? best = null;
        foreach (var t in Doc.Trusses.Where(x => x.IsScaffold))
        {
            var n = new Vec3(t.Normal.X, t.Normal.Y, 0);
            var den = Vec3.Dot(d, n);
            if (!(Math.Abs(den) > 1e-4)) continue;
            var front = new Vec3(t.XM, t.YM, 0) + n * (t.ScaffoldDepth / 2);
            var ray = Vec3.Dot(front - o, n) / den;
            var hit = o + d * ray;
            var u = Vec2.Dot(new Vec2(hit.X - t.XM, hit.Y - t.YM), t.Axis);
            if (!(ray > 0 && Math.Abs(u) <= t.LengthM / 2 + 0.5 && hit.Z >= 0 && hit.Z <= t.ZM + 0.8
                  && ray < (best?.Ray ?? double.PositiveInfinity))) continue;
            best = (t, u, t.NearestLift(hit.Z), ray);
        }
        return best;
    }

    /// A fixture dragged over a scaffold's front: up and down its ledgers with the pointer. One that is on it follows
    /// the pointer over all of it; one coming from elsewhere only once the pointer is past the wall (on its way
    /// across the stage it stays in the stage).
    bool DragOnWall(string id, (EditorSelection Sel, Vec3 Grab, Vec3 Start, RigDocument Before) g, Vec3 o, Vec3 d)
    {
        if (Doc.Fixtures.FirstOrDefault(x => x.Id == id) is not { } f || Wall(o, d) is not { } w) return false;
        var plane = Math.Abs(d.Z) > 1e-4 ? (g.Grab.Z - o.Z) / d.Z : double.PositiveInfinity;
        if (!(f.Truss == w.T.Id || plane <= 0 || plane >= w.Ray - 0.9)) return false;
        var u = Snap ? Rounded(w.U / Grid) * Grid : w.U;
        if (f.Truss != w.T.Id)
        {
            f.Side = null;
            if (f.Mount == "floor") f.Mount = "hang";
        }
        f.TrussLift = w.Lift;
        f.Waiting = false;
        Place(f, w.T, u, Doc.Width);
        if (_group.Count > 0)  // the others come along, in a row on the same ledger
        {
            var ids = RowOrder([id, .. _group], g.Before);
            foreach (var o2 in Doc.Fixtures.Where(x => ids.Contains(x.Id))) o2.TrussLift = w.Lift;
            Arrange(Doc, ids, w.T, GroupCentre(ids, id, u), f.Side, HousingWidth);
        }
        Refresh();
        return true;
    }

    // MARK: - building trusses

    static Vec2? Plane(Vec3 o, Vec3 d, double z)
    {
        if (!(Math.Abs(d.Z) > 1e-4)) return null;
        var t = (z - o.Z) / d.Z;
        if (!(t > 0)) return null;
        return (o + d * t).XY;
    }

    Vec2 Snapped(Vec2 p)
    {
        if (!Snap) return p;
        const double g = BuildGrid;
        return new Vec2(Rounded(p.X / g) * g, Rounded(p.Y / g) * g);
    }

    string NewTrussID(string prefix) => $"{prefix}{FirstFree(i => Doc.Trusses.Any(t => t.Id == $"{prefix}{i}"))}";

    /// The end points of a horizontal truss, seen from above.
    static (Vec2, Vec2) Ends(Truss t) => (t.Point(-t.LengthM / 2).XY, t.Point(t.LengthM / 2).XY);

    /// A press in a build tool, or on a selected truss's handle: true if it starts a build drag.
    bool PickBuild(Vec3 o, Vec3 d)
    {
        switch (Tool)
        {
            case EditorTool.Truss:
            {
                if (Plane(o, d, 0) is not { } p0) return false;
                var p = Snapped(p0);
                var before = Doc.Clone();
                var t = new Truss(NewTrussID("truss"), 0, p.X, p.Y, BuildHeight);
                Doc.Trusses.Add(t);
                Selection = EditorSelection.Truss(t.Id);
                _stretch = (t.Id, p, 0, before, true);
                Refresh();
                return true;
            }
            case EditorTool.Tower:
            {
                if (Plane(o, d, 0) is not { } p0) return false;
                var p = Snapped(p0);
                var t = new Truss(NewTrussID("tower"), TowerHeight, p.X, p.Y, TowerHeight / 2, vertical: true);
                Change(L("Place Tower"), x => x.Trusses.Add(t));
                Selection = EditorSelection.Truss(t.Id);
                return true;
            }
            default:
            {
                if (Selection?.TrussId is not { } id || Doc.Trusses.FirstOrDefault(x => x.Id == id) is not { } t) return false;
                if (t.Vertical)  // the handle on top: taller or shorter
                {
                    var top = new Vec3(t.XM, t.YM, t.ZM + t.LengthM / 2);
                    if (RayToSegment(o, d, top, top + new Vec3(0, 0, 0.01)).Dist < 0.35) { _raise = (id, Doc.Clone()); return true; }
                    return false;
                }
                if (t.IsLoop) return false;  // a ring or a carré has no ends to stretch: its size is in the inspector
                var (a, b) = Ends(t);
                foreach (var (end, other) in new[] { (a, b), (b, a) })
                {
                    var p = new Vec3(end.X, end.Y, t.ZM);
                    if (RayToSegment(o, d, p, p + new Vec3(0, 0, 0.01)).Dist < 0.35)  // an end handle: stretch or turn
                    {
                        _stretch = (id, other, t.ZM, Doc.Clone(), false);
                        return true;
                    }
                }
                return false;
            }
        }
    }

    /// Dragging a build: true if one is going on.
    bool DragBuild(Vec3 o, Vec3 d, bool free)
    {
        if (_stretch is { } st)
        {
            var i = Doc.Trusses.FindIndex(t => t.Id == st.Id);
            if (i < 0 || Plane(o, d, st.PlaneZ) is not { } p0) return true;
            var p = free ? p0 : Snapped(p0);
            var v = p - st.Fixed;
            var length = v.Length;
            var angle = Math.Atan2(v.Y, v.X) * 180 / Math.PI;
            if (Snap && !free)
            {
                length = Rounded(length / BuildGrid) * BuildGrid;
                angle = Rounded(angle / BuildAngle) * BuildAngle;
            }
            var r = angle * Math.PI / 180;
            v = new Vec2(Math.Cos(r), Math.Sin(r)) * length;
            var t = Doc.Trusses[i];
            t.LengthM = length;
            t.RotDeg = Wrap(angle);
            t.XM = st.Fixed.X + v.X / 2;
            t.YM = st.Fixed.Y + v.Y / 2;
            FollowTruss(Doc, t);
            Message = L("{0:0.0} m at {1:0}°", length, Wrap(angle));
            Refresh();
            return true;
        }
        if (_raise is { } rs)
        {
            var i = Doc.Trusses.FindIndex(t => t.Id == rs.Id);
            if (i < 0) return true;
            var t = Doc.Trusses[i];
            // the pointer on an upright plane through the tower, facing the camera
            var n0 = new Vec3(d.X + 1e-9, d.Y, 0);
            var n = n0 / n0.Length;
            var a = new Vec3(t.XM, t.YM, 0);
            var den = Dot(d, n);
            if (!(Math.Abs(den) > 1e-6)) return true;
            var z = (o + d * (Dot(a - o, n) / den)).Z;
            var length = Math.Max(1, z);
            if (Snap && !free) length = Math.Max(1, Rounded(length / BuildGrid) * BuildGrid);
            t.LengthM = length;
            t.ZM = length / 2;
            FollowTruss(Doc, t);
            Message = L("tower {0:0.0} m", length);
            Refresh();
            return true;
        }
        return false;
    }

    public bool Pick(Vector3 origin, Vector3 dir, bool extend)
    {
        Vec3 o = S(origin), d = S(dir);
        if (PickBuild(o, d)) return true;
        if (Tool != EditorTool.Select) return true;  // building: the camera doesn't turn under the pointer
        if (Hit(o, d) is not { } b) return false;
        return Grab(b, extend);
    }

    /// What is under the pointer: a fixture when the ray passes right over it, else the nearest truss (as seen
    /// from the camera: a tolerance of about 1.5° of view, at least 30 cm), else a zone.
    (EditorSelection Sel, double Score, Vec3 At)? Hit(Vec3 o, Vec3 d)
    {
        (EditorSelection Sel, double Score, Vec3 At)? best = null;
        void Consider(EditorSelection sel, Vec3 a, Vec3 b, double radius)
        {
            var (dist, t) = RayToSegment(o, d, a, b);
            var tolerance = Math.Max(radius, t * PickAngle);
            if (!(dist < tolerance)) return;
            // how close the pointer is, as seen from the camera; a fixture right under the pointer wins from the
            // truss it hangs on, but a click on the truss between fixtures is the truss
            var score = dist / Math.Max(t, 0.5);
            if (sel.IsFixture && dist < FixtureCore) score -= 1;
            if (best is not { } bb || score < bb.Score) best = (sel, score, o + d * t);
        }
        foreach (var f in Doc.Fixtures)
        {
            var p = f.Position(Doc.Width);
            var def = Definition(f.Key);
            var L = (def?.Cells(f.Mode) ?? 1) > 1 ? def?.Size.X ?? 1 : 0.0;
            var r = f.RotDeg * Math.PI / 180;
            var ax = new Vec3(Math.Cos(r), Math.Sin(r), 0) * (L / 2);
            Consider(EditorSelection.Fixture(f.Id), p - ax, p + ax, 0.22);
            if (f.Mount == "stand" && f.Truss is null && p.Z > 0.6)  // its stand is the fixture too
                Consider(EditorSelection.Fixture(f.Id), new Vec3(p.X, p.Y, 0), new Vec3(p.X, p.Y, p.Z - 0.2), 0.15);
        }
        foreach (var t in Doc.Trusses)
        {
            if (t.Vertical)
                Consider(EditorSelection.Truss(t.Id), new Vec3(t.XM, t.YM, 0), new Vec3(t.XM, t.YM, t.ZM + t.LengthM / 2), 0.3);
            else
                foreach (var (a, b) in t.Pieces()) Consider(EditorSelection.Truss(t.Id), a, b, 0.3);
        }
        if (best is null)  // zones last: they're big and see-through, never in the way of rigging
        {
            // overlapping zones: the smallest wins (a big keep-in box would otherwise grab every click;
            // it stays selectable from the list)
            (Zone Z, double T, double Size)? pickZone = null;
            foreach (var z in Doc.Zones)
            {
                if (!ShowZones && Selection != EditorSelection.Zone(z.Id)) continue;   // hidden ones can't be picked
                if (z.Hit(o, d) is not { } t) continue;
                var size = z.Shape == "box" ? Math.Pow(z.Size.Aggregate(1.0, (x, y) => x * y), 2.0 / 3.0) : z.Size.Take(2).Aggregate(1.0, (x, y) => x * y);
                if (pickZone is not { } pz || size < pz.Size) pickZone = (z, t, size);
            }
            if (pickZone is { } p) best = (EditorSelection.Zone(p.Z.Id), p.T, o + d * p.T);
        }
        return best;
    }

    public const double PickAngle = 0.026;     // ~1.5° of view: how close to something a click must be
    public const double FixtureCore = 0.2;     // a click this close to a fixture (m) is the fixture, not its truss

    /// The pointer moved over the stage: light up what a click would pick.
    public void Hover(Vector3 origin, Vector3 dir) => PointerMove(() =>
    {
        var key = Tool == EditorTool.Select ? Hit(S(origin), S(dir))?.Sel.Key : null;
        if (key != _hovered) { _hovered = key; Refresh(); }
    });

    bool Grab((EditorSelection Sel, double Score, Vec3 At) b, bool extend)
    {
        if (b.Sel.FixtureId is { } id)
        {
            if (extend)  // Shift-click: add to (or take out of) the selection
            {
                var all = new HashSet<string>(SelectedFixtures);
                if (!all.Remove(id)) all.Add(id);
                var ordered = new[] { id }.Concat(all.Where(x => x != id).Order(StringComparer.Ordinal)).ToList();
                Select(all.Contains(id) ? ordered : all.Order(StringComparer.Ordinal).ToList());
                if (!all.Contains(id)) return true;
            }
            else if (!SelectedFixtures.Contains(id))
            {
                Group = new HashSet<string>();
                Selection = b.Sel;
            }
            else  // a click on one of the selected fixtures: it leads, the others come along
            {
                var rest = new HashSet<string>(SelectedFixtures);
                rest.Remove(id);
                Selection = b.Sel;
                Group = rest;
            }
        }
        else
        {
            Group = new HashSet<string>();
            Selection = b.Sel;
        }
        Refresh();
        var start = b.Sel.Kind switch
        {
            EditorSelectionKind.Truss => TrussCentre(Doc.Trusses.First(t => t.Id == b.Sel.Id)),
            EditorSelectionKind.Fixture => Doc.Fixtures.First(f => f.Id == b.Sel.Id).Position(Doc.Width),
            _ => Doc.Zones.First(z => z.Id == b.Sel.Id).CenterV,
        };
        _drag = (b.Sel, b.At, start, Doc.Clone());
        return true;
    }

    static Vec3 TrussCentre(Truss t) => new(t.XM, t.YM, t.ZM);

    public void Drag(Vector3 origin, Vector3 dir, bool free) => PointerMove(() => DragNow(origin, dir, free));

    void DragNow(Vector3 origin, Vector3 dir, bool free)
    {
        if (DragBuild(S(origin), S(dir), free)) return;
        if (_drag is not { } g) return;
        Vec3 o = S(origin), d = S(dir);
        if (g.Sel.Kind == EditorSelectionKind.Fixture && !free && DragOnWall(g.Sel.Id, g, o, d)) return;
        // move in the horizontal plane at the height where it was grabbed (a fixture also onto a truss the pointer
        // is over, when the pointer is above the horizon)
        var t0 = Math.Abs(d.Z) > 1e-4 ? (g.Grab.Z - o.Z) / d.Z : -1;
        var onPlane = t0 > 0;
        var target = onPlane ? g.Start + (o + d * t0 - g.Grab) : g.Start;
        const double grid = Grid;
        var snapOn = Snap && !free;
        Vec3 SnapXY(Vec3 v) => snapOn ? v with { X = Rounded(v.X / grid) * grid, Y = Rounded(v.Y / grid) * grid } : v;
        if (!onPlane && g.Sel.Kind != EditorSelectionKind.Fixture) return;
        switch (g.Sel.Kind)
        {
            case EditorSelectionKind.Zone:
            {
                target = SnapXY(target);
                if (Doc.Zones.FirstOrDefault(z => z.Id == g.Sel.Id) is { } z) z.CenterV = new Vec3(target.X, target.Y, z.CenterV.Z);
                break;
            }
            case EditorSelectionKind.Truss:
            {
                target = SnapXY(target);
                if (Doc.Trusses.FirstOrDefault(t => t.Id == g.Sel.Id) is { } t)
                {
                    t.XM = target.X;
                    t.YM = target.Y;
                    FollowTruss(Doc, t);
                }
                break;
            }
            case EditorSelectionKind.Fixture:
            {
                var id = g.Sel.Id;
                if (Doc.Fixtures.FirstOrDefault(x => x.Id == id) is not { } f) return;
                f.Waiting = false;
                var p2 = target.XY;
                // onto the truss the pointer is over on screen, at whatever height it hangs; else one at the height it
                // was grabbed at, within reach of where the pointer meets that height (towers by their footprint)
                (Truss T, double U)? near = null;
                double? towerU = null;   // on a tower: the height the pointer is at
                if (TrussUnder(o, d, scaffolds: false) is { } r0)
                {
                    near = (r0.T, r0.U);
                    if (r0.T.Vertical) towerU = Math.Min(Math.Max(r0.U, 0.3), r0.T.LengthM - 0.3);
                    // which face: where the pointer crosses the truss's own height, if the camera sees that plane
                    // close by; else beside the truss as seen from the camera
                    var z = r0.T.Vertical ? r0.Point.Z : r0.T.ZM;
                    p2 = Plane(o, d, z) is { } q && (q - r0.Point.XY).Length < 1.5 ? q : r0.Point.XY;
                }
                else if (onPlane)
                {
                    var p2c = p2;
                    var cands = Doc.Trusses
                        .Where(t => !t.IsScaffold && (t.Vertical ? g.Grab.Z <= t.ZM + t.LengthM / 2 + 0.5 : Math.Abs(t.ZM - g.Grab.Z) < 0.6))
                        .Select(t => (T: t, P: t.Project(p2c))).Where(x => x.P.Distance < 0.9).ToList();
                    if (cands.Count > 0) { var m = cands.MinBy(x => x.P.Distance); near = (m.T, m.P.U); }
                }
                // a full flight case takes no more (one already on it may move about on it)
                if (near is { } nc && nc.T.IsCase && f.Truss != nc.T.Id
                    && OnCaseNow(Doc, nc.T, [id, .. _group]).Count + 1 + _group.Count > Truss.CaseMax) near = null;
                var dropTarget = Snap || !free ? near?.T.Id : null;
                if (dropTarget != DropTarget) { DropTarget = dropTarget; Refresh(); }
                if (near is { } nr && (Snap || !free))
                {
                    var (tr, nu) = nr;
                    var u = tr.Vertical ? towerU ?? (f.Truss == tr.Id ? f.TrussPos ?? 1 : Math.Min(tr.LengthM - 0.3, 1.0)) : nu;
                    if (tr.Vertical && snapOn) u = Rounded(u / grid) * grid;
                    if (snapOn && !tr.Vertical) u = Rounded(u / grid) * grid;
                    if (tr.IsCase) u = tr.CaseSpot(u, OnCaseNow(Doc, tr, [id, .. _group]));
                    if (f.Truss != tr.Id && f.Mount == "floor") { f.Mount = "hang"; f.Side = null; }
                    if (tr.Vertical)  // dragged off one side of the tower: onto that face (on top stays on top)
                    {
                        var off = p2 - new Vec2(tr.XM, tr.YM);
                        if (off.Length > 0.12 && f.Side != "top")
                            f.Side = new[] { "front", "back", "left", "right" }.MaxBy(s => Vec2.Dot(off, TowerNormal(tr, s)));
                        else if (f.Truss != tr.Id) f.Side = "front";
                    }
                    else  // dragged across the truss: onto its front or back face (centre: under / on top)
                    {
                        var r = tr.RotDeg * Math.PI / 180;
                        var n = new Vec2(-Math.Sin(r), Math.Cos(r));
                        var across = Vec2.Dot(p2 - tr.Point(nu).XY, n);
                        if (across > 0.2) f.Side = "front";
                        else if (across < -0.2) f.Side = "back";
                        else if (f.Side is "front" or "back" || f.Truss != tr.Id) f.Side = f.Mount == "stand" ? "top" : "under";
                    }
                    Place(f, tr, u, Doc.Width);
                    if (_group.Count > 0)  // the others come along, in a row on the same truss
                    {
                        var ids = RowOrder([id, .. _group], g.Before);
                        Arrange(Doc, ids, tr, GroupCentre(ids, id, u), f.Side, HousingWidth);
                    }
                }
                else
                {
                    // grabbed up high (off a truss): onto the floor where the pointer meets it, as seen from the camera
                    if (g.Grab.Z > 1 && FloorHit(Doc.Stage, o, d) is { } h) target = new Vec3(h.X, h.Y, 0);
                    else if (!onPlane) return;
                    target = SnapXY(target);
                    var delta = new Vec2(target.X - g.Start.X, target.Y - g.Start.Y);
                    var (x0, y0) = (f.X, f.YM);
                    var fell = f.Truss is not null;
                    if (fell) { f.Truss = null; f.TrussPos = null; f.Side = null; f.MountRoll = null; f.Mount = "floor"; }
                    f.X = target.X / Doc.Width;
                    f.YM = target.Y;
                    if (fell) f.ZM = FloorHeight(Doc.Stage, f);
                    else FollowGround(Doc.Stage, f, x0, y0);
                    foreach (var other in _group)  // the others move by as much, onto the floor
                    {
                        if (Doc.Fixtures.FirstOrDefault(x => x.Id == other) is not { } o2
                            || g.Before.Fixtures.FirstOrDefault(x => x.Id == other) is not { } was) continue;
                        var p = was.Position(Doc.Width);
                        o2.Waiting = false;
                        var (ox, oy, onFloor) = (o2.X, o2.YM, o2.Truss is null && o2.Mount == "floor");
                        o2.Truss = null; o2.TrussPos = null; o2.Side = null; o2.MountRoll = null; o2.Mount = "floor";
                        o2.X = (p.X + delta.X) / Doc.Width;
                        o2.YM = was.Waiting ? f.YM : p.Y + delta.Y;
                        if (onFloor) FollowGround(Doc.Stage, o2, ox, oy);
                        else o2.ZM = FloorHeight(Doc.Stage, o2);
                    }
                }
                break;
            }
        }
        Refresh();
    }

    /// How much of a truss a fixture takes up: its housing's width (a bar's length).
    double HousingWidth(PlacedFixture f) => Definition(f.Key)?.Size.X ?? 0.4;

    /// The order of a group in a row: as they were, left to right.
    static List<string> RowOrder(IEnumerable<string> ids, RigDocument before) =>
        ids.OrderBy(a => before.Fixtures.FirstOrDefault(f => f.Id == a)?.X ?? 0).ToList();  // stable, like Swift's sort here

    /// Where a group's row is centred so that the leading fixture stays under the pointer.
    static double GroupCentre(IReadOnlyList<string> ids, string lead, double leadU)
    {
        var k = (double)Math.Max(0, ids.ToList().IndexOf(lead));
        var n = (double)ids.Count;
        return leadU - (k - (n - 1) / 2) * Spacing;
    }

    public void EndDrag()
    {
        if (_versionPending) TellVersion();  // where the drag ended, at once
        if (_stretch is { } st)
        {
            _stretch = null;
            if (Doc.Trusses.FirstOrDefault(t => t.Id == st.Id) is { } t && t.LengthM < BuildGrid)  // a click, no drag
            {
                Doc.Trusses.RemoveAll(x => x.Id == st.Id);
                if (st.New) Selection = null;
            }
            if (!Same(Doc, st.Before)) RegisterUndo(st.New ? L("Draw Truss") : L("Stretch Truss"), st.Before);
            Refresh();
            return;
        }
        if (_raise is { } r)
        {
            _raise = null;
            if (!Same(Doc, r.Before)) RegisterUndo(L("Change Tower Height"), r.Before);
            return;
        }
        if (_drag is not { } g) return;
        _drag = null;
        DropEnded();
        if (!Same(Doc, g.Before))
            RegisterUndo(g.Sel.IsFixture ? (_group.Count == 0 ? L("Move Fixture") : L("Move Fixtures")) : g.Sel.IsZone ? L("Move Zone") : L("Move Truss"),
                         g.Before);
        Changed(nameof(IsDirty));
    }

    // MARK: - selecting with a rectangle

    /// What was selected when a Shift-rectangle started: it adds to that.
    List<string>? _bandBase;

    public void Band(Func<Vector3, bool> inside, bool extend)
    {
        if (_bandBase is null)
        {
            var b = SelectedFixtures.OrderBy(x => x, StringComparer.Ordinal).ToList();
            if (Selection?.FixtureId is { } id) b = [id, .. b.Where(x => x != id)];
            _bandBase = extend ? b : [];
        }
        var bas = _bandBase;
        var inBand = Doc.Fixtures.Where(f =>
        {
            var p = f.Position(Doc.Width);
            return inside(new Vector3((float)p.X, (float)p.Y, (float)p.Z));
        }).OrderBy(f => f.X).Select(f => f.Id).ToList();   // left to right: the leftmost leads
        var ids = bas.Concat(inBand.Where(x => !bas.Contains(x))).ToList();
        var lead = Selection?.FixtureId;
        if (!SelectedFixtures.SetEquals(ids) || ids.FirstOrDefault() != lead) Select(ids);
    }

    public void BandEnded() => _bandBase = null;

    /// Whether a press here may start a selection rectangle: nothing under it, or only a zone that isn't selected
    /// (zones are big and see-through; a click without a drag still selects one).
    public bool BandStarts(Vector3 origin, Vector3 dir)
    {
        if (Tool != EditorTool.Select) return false;
        if (Hit(S(origin), S(dir)) is not { } b) return true;
        return b.Sel.IsZone && b.Sel != Selection;
    }

    public void ClickedEmpty()
    {
        if (Selection is not null || _group.Count > 0)
        {
            Selection = null;
            Group = new HashSet<string>();
            Refresh();
        }
    }

    // MARK: - dropping fixtures from the inspector

    public static string Payload(IEnumerable<string> ids) => PayloadPrefix + string.Join(",", ids);

    static List<string>? Ids(string payload)
    {
        if (!payload.StartsWith(PayloadPrefix, StringComparison.Ordinal)) return null;
        var ids = payload[PayloadPrefix.Length..].Split(',', StringSplitOptions.RemoveEmptyEntries).ToList();
        return ids.Count == 0 ? null : ids;
    }

    public void DropHover(Vector3 origin, Vector3 dir) => PointerMove(() =>
    {
        var t = TrussUnder(S(origin), S(dir))?.T.Id;
        if (t != DropTarget) { DropTarget = t; Refresh(); }
    });

    public void DropEnded()
    {
        if (DropTarget is not null) { DropTarget = null; Refresh(); }
    }

    /// Fixtures dropped on the stage: in a row on the truss under the pointer, else on the floor there.
    public bool Drop(string payload, Vector3 origin, Vector3 dir)
    {
        try
        {
            if (Ids(payload)?.Where(id => Doc.Fixtures.Any(f => f.Id == id)).ToList() is not { Count: > 0 } ids) return false;
            Vec3 o = S(origin), d = S(dir);
            if (TrussUnder(o, d) is { } near)
            {
                var z = near.Point.Z;
                Change(ids.Count == 1 ? L("Mount Fixture") : L("Mount {0} Fixtures", ids.Count), doc =>
                {
                    if (near.T.IsScaffold)  // onto the ledger it was dropped on
                        foreach (var f in doc.Fixtures.Where(f => ids.Contains(f.Id))) f.TrussLift = near.T.NearestLift(z);
                    var left = Arrange(doc, ids, near.T, near.U, null, HousingWidth);
                    if (left.Count > 0)  // a full flight case: the rest on the floor in front of it
                    {
                        var n = near.T.Normal * (near.T.CaseDepth / 2 + 0.4);
                        LineUp(doc, left, new Vec2(near.T.XM + n.X, near.T.YM + n.Y));
                    }
                    LineUpWaiting(doc);
                });
            }
            else
            {
                if (FloorHit(Doc.Stage, o, d) is not { } hit) return false;
                Change(ids.Count == 1 ? L("Place Fixture") : L("Place {0} Fixtures", ids.Count), doc =>
                {
                    LineUp(doc, ids, hit.XY);
                    LineUpWaiting(doc);
                });
            }
            Select(ids);
            return true;
        }
        finally { DropEnded(); }
    }

    public bool Key(EditorKey e)
    {
        // nothing selected: the arrows walk the camera, like in the show
        if (Selection is null && !e.Control && e.Code is EditorKeyCode.Left or EditorKeyCode.Right or EditorKeyCode.Up or EditorKeyCode.Down) return false;
        var shift = e.Shift;
        var step = shift ? 0.5 : 0.1;
        switch (e.Code)
        {
            case EditorKeyCode.Backspace or EditorKeyCode.Delete:
                DeleteSelection();
                return Selection is null;
            case EditorKeyCode.Left when !e.Alt:
                Nudge(-step, 0);
                return true;
            case EditorKeyCode.Right:
                Nudge(step, 0);
                return true;
            case EditorKeyCode.Down when !e.Alt:  // ↓: round the truss back, or towards the audience
                if (!RollAround(-1)) Nudge(0, step);
                return true;
            case EditorKeyCode.Up when !e.Alt:  // ↑: round the truss, or towards the back
                if (!RollAround(1)) Nudge(0, -step);
                return true;
        }
        if (e.Control && e.Characters == "a")  // Ctrl+A: every fixture
        {
            Select(Doc.Fixtures.Select(f => f.Id).ToList());
            return true;
        }
        if (e.Alt && (e.Code is EditorKeyCode.Up or EditorKeyCode.Down) && Selection?.TrussId is { } id)
        {
            var up = e.Code == EditorKeyCode.Up ? 0.25 : -0.25;  // Alt+↑ / Alt+↓: raise or lower the truss
            UpdateTruss(id, up > 0 ? L("Raise Truss") : L("Lower Truss"), t =>
            {
                if (t.Vertical) { t.LengthM = Math.Max(1, t.LengthM + up); t.ZM = t.LengthM / 2; }
                else t.ZM = Math.Max(0.5, t.ZM + up);
            });
            return true;
        }
        if (e.Code == EditorKeyCode.Escape)
        {
            if (Tool != EditorTool.Select) Tool = EditorTool.Select; else ClickedEmpty();
            return true;
        }
        switch (e.Characters.ToLowerInvariant())
        {
            case "r": RotateSelection(shift ? 90 : 15); return true;
            case "t": Tool = EditorTool.Truss; return true;
            default: return false;
        }
    }
}
