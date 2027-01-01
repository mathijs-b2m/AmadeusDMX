// The fixtures as they look: a moving head is a base, a yoke that pans and a head that tilts to where its beam
// points; a moving bar tilts on its yoke ends; pixel bars, pars, strobes, blinders and lasers have their
// housings, and every lens glows in the colour the fixture plays (a head's LED ring round it too; a bee eye's
// honeycomb of lenses lit in the pattern it plays, its front turning). Sized from the fixture's real dimensions
// (mac/Sources/AmadeusDMX/Render/FixtureModels.swift).
//
// What never moves (bases, bar housings, cans, boxes) is built once with the scenery; the moving parts and the
// lenses are built every frame from the show's frame (beam directions, colours).
using System.Numerics;

using Frame = AmadeusKit.Frame;   // not WinUI's Frame (the app's global usings)
namespace AmadeusDMX;

/// An orthonormal frame: x across, y the other way across, z "up" (the part's own axis).
public readonly record struct Basis(Vector3 X, Vector3 Y, Vector3 Z)
{
    /// z along `axis`, x as close to `hint` as possible.
    public static Basis Along(Vector3 axis, Vector3 hint)
    {
        var z = Vector3.Normalize(axis);
        var x = hint - z * Vector3.Dot(hint, z);
        if (x.Length() < 1e-4f) x = MathF.Abs(z.Z) < 0.9f ? Vector3.Cross(new(0, 0, 1), z) : new(1, 0, 0);
        x = Vector3.Normalize(x);
        return new Basis(x, Vector3.Cross(z, x), z);
    }

    /// The way a bar's face looks: where it is aimed, square to the bar. Aimed along itself it has no such way: then
    /// up (down, hung). So its housing always lies along its cells.
    public static Vector3 Facing(Vector3 aim, Vector3 across, bool hang)
    {
        var f = aim - across * Vector3.Dot(aim, across);
        return f.Length() > 0.1f ? Vector3.Normalize(f) : new(0, 0, hang ? -1 : 1);
    }
}

/// Triangles for the solid pipeline. Reused frame to frame (Clear()), so the moving parts don't allocate.
public sealed class MeshBuilder
{
    public List<SolidVertex> V { get; } = [];

    public void Clear() => V.Clear();

    public void Quad(Vector3 a, Vector3 b, Vector3 c, Vector3 d, Vector3 n, Vector4 col)
    {
        V.Add(new(a, n, col)); V.Add(new(b, n, col)); V.Add(new(c, n, col));
        V.Add(new(a, n, col)); V.Add(new(c, n, col)); V.Add(new(d, n, col));
    }

    /// A box around `c`, its edges along the basis; size = (x, y, z).
    public void Box(Vector3 c, Basis b, Vector3 size, Vector3 color, float emissive = 0)
    {
        var col = new Vector4(color, emissive);
        var h = size / 2;
        Vector3 P(float i, float j, float k) => c + b.X * (i * h.X) + b.Y * (j * h.Y) + b.Z * (k * h.Z);
        Quad(P(-1, -1, 1), P(1, -1, 1), P(1, 1, 1), P(-1, 1, 1), b.Z, col);
        Quad(P(-1, -1, -1), P(-1, 1, -1), P(1, 1, -1), P(1, -1, -1), -b.Z, col);
        Quad(P(-1, 1, -1), P(-1, 1, 1), P(1, 1, 1), P(1, 1, -1), b.Y, col);
        Quad(P(1, -1, -1), P(1, -1, 1), P(-1, -1, 1), P(-1, -1, -1), -b.Y, col);
        Quad(P(1, 1, -1), P(1, 1, 1), P(1, -1, 1), P(1, -1, -1), b.X, col);
        Quad(P(-1, -1, -1), P(-1, -1, 1), P(-1, 1, 1), P(-1, 1, -1), -b.X, col);
    }

    /// A cylinder around `c` along `axis` (unit), with caps.
    public void Cylinder(Vector3 c, Vector3 axis, float radius, float length, Vector3 color, float emissive = 0, int segments = 16,
                         bool caps = true)
    {
        float r = radius, L = length;
        var n = segments;
        var b = Basis.Along(axis, new(1, 0, 0));
        var col = new Vector4(color, emissive);
        Vector3 top = c + b.Z * (L / 2), bottom = c - b.Z * (L / 2);
        for (var k = 0; k < n; k++)
        {
            float a0 = (float)k / n * 2 * MathF.PI, a1 = (float)(k + 1) / n * 2 * MathF.PI;
            Vector3 r0 = b.X * MathF.Cos(a0) + b.Y * MathF.Sin(a0), r1 = b.X * MathF.Cos(a1) + b.Y * MathF.Sin(a1);
            Quad(bottom + r0 * r, bottom + r1 * r, top + r1 * r, top + r0 * r, Vector3.Normalize(r0 + r1), col);
            if (caps)
            {
                V.Add(new(top, b.Z, col)); V.Add(new(top + r0 * r, b.Z, col)); V.Add(new(top + r1 * r, b.Z, col));
                V.Add(new(bottom, -b.Z, col)); V.Add(new(bottom + r1 * r, -b.Z, col)); V.Add(new(bottom + r0 * r, -b.Z, col));
            }
        }
    }

    /// A flat disc facing `normal`.
    public void Disc(Vector3 c, Vector3 normal, float radius, Vector3 color, float emissive = 0, int segments = 16)
    {
        var b = Basis.Along(normal, new(1, 0, 0));
        var col = new Vector4(color, emissive);
        for (var k = 0; k < segments; k++)
        {
            float a0 = (float)k / segments * 2 * MathF.PI, a1 = (float)(k + 1) / segments * 2 * MathF.PI;
            V.Add(new(c, b.Z, col));
            V.Add(new(c + (b.X * MathF.Cos(a0) + b.Y * MathF.Sin(a0)) * radius, b.Z, col));
            V.Add(new(c + (b.X * MathF.Cos(a1) + b.Y * MathF.Sin(a1)) * radius, b.Z, col));
        }
    }
}

/// The rig's fixtures as models.
public sealed class FixtureModels
{
    public enum Shape { BeamHead, SpotHead, WashHead, BeeHead, MovingBar, CurveBar, ParBar, Tube, Par, Effect, Strobe, Blinder, Laser, Smoke, GigBar }

    // a party effect light (magic ball, derby, moonflower): a box on a U bracket, the dome lens in the middle of its
    // front, LED windows either side and the laser holes under the dome; one shape for the thousands of models
    static readonly Vector3 EffectSize = new(0.3f, 0.24f, 0.16f);   // across, high, deep

    public sealed record Unit
    {
        public required string Id { get; init; }
        public required Shape Shape { get; init; }
        public required int[] Idx { get; init; }       // its elements (cells) in the hello's fixture list
        public Vector3 P { get; init; }                 // centre (a head: the tilt axis)
        public Vector3 Up { get; init; }                // base → head (heads), the static aim (others)
        public Vector3 Across { get; init; }            // along a bar, across a head's base
        public float Length { get; init; }              // a bar's length
        public float Scale { get; init; }               // the model's size against a typical fixture of its kind
        public Vector3? Size { get; init; }             // real housing size (m) when known
        public bool Selected { get; init; }
        public bool Hovered { get; init; }
        public bool OnStand { get; init; }              // standing in the air, not on a truss: it has its own tripod stand
        public float Shrink { get; init; } = 1;         // a light on a GigBAR: drawn this much smaller round its mounting point (heads: Scale)
    }

    public static readonly Vector3 BodyColor = new(0.075f, 0.078f, 0.088f);
    public static readonly Vector3 YokeColor = new(0.095f, 0.098f, 0.11f);
    public static readonly Vector3 GlassColor = new(0.05f, 0.06f, 0.075f);
    public static readonly Vector3 Pick = new(0.25f, 0.55f, 1.0f);
    public static readonly Vector3 Lit = new(0.35f, 0.45f, 0.6f);  // under the pointer
    public static readonly Vector3 StandColor = new(0.13f, 0.135f, 0.15f);
    public static readonly Vector3 TubeGlass = new(0.32f, 0.33f, 0.35f);   // an LED tube's frosted cover, dark
    public const float TubeR = 0.025f;                                     // an LED tube's radius

    readonly List<Unit> _units = [];
    public IReadOnlyList<Unit> Units => _units;
    readonly Dictionary<string, Vector3> _tiltAxis = [];   // the last tilt axis per head (when the beam is along the pan axis)
    readonly Vector3[] _positions;

    static float Max(Vector3 v) => MathF.Max(v.X, MathF.Max(v.Y, v.Z));

    public FixtureModels(IReadOnlyList<FixtureInfo> fixtures, IReadOnlySet<string> selected)
    {
        _positions = fixtures.Select(f => f.Pos.ToFloat()).ToArray();
        var groups = new Dictionary<string, List<int>>();
        var order = new List<string>();
        // the lights of a fixture made of several (a GigBAR): one small model each on one rail (GigBar), picked and
        // lit as the bar
        var bars = new Dictionary<string, List<int>>();
        for (var i = 0; i < fixtures.Count; i++)
        {
            var k = fixtures[i].Fixture ?? fixtures[i].Id;
            if (!groups.TryGetValue(k, out var g)) { order.Add(k); groups[k] = g = []; }
            g.Add(i);
            if (fixtures[i].PartOf is { } bar) { if (!bars.TryGetValue(bar, out var b)) bars[bar] = b = []; b.Add(i); }
        }
        // how much room each light of a bar has: the closest two along it (a GigBAR's lights sit ~11 cm apart)
        var room = new Dictionary<string, float>();
        foreach (var (bar, ids) in bars)
        {
            var gap = 0.4f;
            for (var a = 0; a < ids.Count; a++)
                for (var b = a + 1; b < ids.Count; b++) gap = MathF.Min(gap, MathF.Max(0.06f, (_positions[ids[a]] - _positions[ids[b]]).Length()));
            room[bar] = gap * 0.95f;
        }
        foreach (var k in order)
        {
            var idx = groups[k].ToArray();
            var f = fixtures[idx[0]];
            var p = idx.Select(i => _positions[i]).Aggregate(Vector3.Zero, (a, b) => a + b) / idx.Length;
            var r = (float)f.Rot * MathF.PI / 180;
            var across = new Vector3(MathF.Cos(r), MathF.Sin(r), 0);
            if (idx.Length > 1 && (_positions[idx[^1]] - _positions[idx[0]]).Length() > 0.05f)
                across = Vector3.Normalize(_positions[idx[^1]] - _positions[idx[0]]);
            Vector3? size = f.Size is { Length: >= 3 } s ? new Vector3((float)s[0], (float)s[1], (float)s[2]) : null;
            var body = f.Body ?? (f.Kind == FixtureKind.Head ? "moving_head" : f.Kind.RawValue());
            var hang = f.Mount == "hang";
            var up = new Vector3(0, 0, hang ? -1 : 1);
            if (f.Up is { } u) up = Vector3.Normalize(u.ToFloat());
            if (f.Dir is { } d && f.Kind != FixtureKind.Head) up = Vector3.Normalize(d.ToFloat());
            var shape = body switch
            {
                "moving_bar" => Shape.MovingBar,
                "curve_bar" => Shape.CurveBar,
                "par_bar" => Shape.ParBar,
                "tube" => Shape.Tube,
                "strobe" => Shape.Strobe,
                "blinder" => Shape.Blinder,
                "laser" => Shape.Laser,
                "smoke" => Shape.Smoke,
                "effect" => Shape.Effect,
                "moving_head" => (f.Lenses ?? 0) > 0 ? Shape.BeeHead : f.BeamDeg <= 6 ? Shape.BeamHead : f.BeamDeg <= 20 ? Shape.SpotHead : Shape.WashHead,
                _ => f.Kind == FixtureKind.Head ? Shape.SpotHead : idx.Length > 1 ? Shape.ParBar : Shape.Par,
            };
            if (shape == Shape.Laser) up = Vector3.Normalize(new Vector3(0, 1, 0.15f));
            if (shape == Shape.Tube && idx.Length == 1 && !hang) across = new(0, 0, 1);   // a one-cell tube stands upright too
            if (shape == Shape.ParBar) up = Basis.Facing(up, across, hang);
            var scale = IsHead(shape) ? HeadScale(f) : 1;
            var shrink = 1f;
            if (f.PartOf is { } partOf && room.TryGetValue(partOf, out var w))   // a light on a bar: as wide as its room along it
            {
                if (IsHead(shape)) scale = MathF.Min(1, w / 0.44f); else shrink = MathF.Min(1, w / EffectSize.X);
            }
            var length = (float)(f.Length ?? (double)(size?.X ?? 1));
            // (an upright tube stands on its own base)
            var stand = f.Mount == "stand" && f.Truss is null && p.Z > 0.6f && !(shape == Shape.Tube && MathF.Abs(across.Z) > 0.9f)
                && f.PartOf is null;
            var sel = f.PartOf ?? k;
            _units.Add(new Unit
            {
                Id = k, Shape = shape, Idx = idx, P = p, Up = up, Across = across, Length = length, Scale = scale, Size = size,
                Selected = selected.Contains($"fixture:{sel}"), Hovered = selected.Contains($"hover:fixture:{sel}"), OnStand = stand,
                Shrink = shrink,
            });
        }
        foreach (var bar in bars.Keys.Order(StringComparer.Ordinal))
            _units.Add(GigBarUnit(bar, bars[bar], fixtures, selected, room[bar]));
    }

    /// The bar a GigBAR's lights sit on: a black rail under them (over them, hung), a little longer than they reach,
    /// on its own T-bar stand when it stands in the air. No elements of its own: its lights are their own models.
    /// Its Scale: the rail's drop under the lights' mounting point, past the lowest of them (by their `room`).
    Unit GigBarUnit(string bar, List<int> idx, IReadOnlyList<FixtureInfo> fixtures, IReadOnlySet<string> selected, float room)
    {
        var f = fixtures[idx[0]];
        var pts = idx.Select(i => _positions[i]).ToArray();
        var p = pts.Aggregate(Vector3.Zero, (a, b) => a + b) / pts.Length;
        var r = (float)f.Rot * MathF.PI / 180;
        var across = new Vector3(MathF.Cos(r), MathF.Sin(r), 0);
        var far = pts.MaxBy(q => (q - p).Length());
        if ((far - p).Length() > 0.05f) across = Vector3.Normalize(new Vector3(far.X - p.X, far.Y - p.Y, 0));
        var reach = pts.Max(q => MathF.Abs(Vector3.Dot(q - p, across)));
        return new Unit
        {
            Id = $"bar:{bar}", Shape = Shape.GigBar, Idx = [], P = p, Up = new(0, 0, f.Mount == "hang" ? -1 : 1), Across = across,
            Length = 2 * reach + room * 1.4f, Scale = MathF.Min(1, room / EffectSize.X) * 0.28f + 0.035f,
            Selected = selected.Contains($"fixture:{bar}"), Hovered = selected.Contains($"hover:fixture:{bar}"),
            OnStand = f.Mount == "stand" && f.Truss is null && p.Z > 0.6f,
        };
    }

    /// A light on a GigBAR drawn smaller: what it added to the mesh pulled in round its mounting point.
    static void ShrinkFrom(MeshBuilder m, int start, Unit u)
    {
        if (u.Shrink >= 1) return;
        for (var k = start; k < m.V.Count; k++) { var v = m.V[k]; v.Pos = u.P + (v.Pos - u.P) * u.Shrink; m.V[k] = v; }
    }

    public static bool IsHead(Shape s) => s is Shape.BeamHead or Shape.SpotHead or Shape.WashHead or Shape.BeeHead;

    /// A head's model size: its height against a typical 55 cm head.
    public static float HeadScale(FixtureInfo f)
    {
        float? size = f.Size is { Length: >= 3 } s ? (float)Math.Max(s[0], s[2]) : null;
        return MathF.Min(1.5f, MathF.Max(0.6f, (size ?? 0.55f) / 0.55f));
    }

    // MARK: bee eyes

    /// A bee eye's lenses on its front, in the order of its pixels (amadeus/library/fixtures.py honeycomb): the middle
    /// one, then ring by ring, each from the top clockwise as you face it; one lens apart, the outer ring's corners
    /// `rings` out.
    public static (Vector2[] Spots, int Rings) Honeycomb(int n)
    {
        var output = new List<Vector2> { Vector2.Zero };
        var r = 0;
        static Vector2 Corner(int c, int r)
        {
            var a = c * MathF.PI / 3;
            return new Vector2(MathF.Sin(a), MathF.Cos(a)) * r;   // a ring's corners, from the top round
        }
        while (output.Count < n)
        {
            r += 1;
            for (var k = 0; k < 6 * r && output.Count < n; k++)
            {
                int c = k / r;
                var j = (float)(k % r) / r;
                output.Add(Corner(c, r) + (Corner(c + 1, r) - Corner(c, r)) * j);
            }
        }
        return (output.ToArray(), r);
    }

    /// Where a bee eye's lenses sit: the front's distance from the tilt axis, the lens spacing and a lens's radius.
    public static (float Front, float Pitch, float LensR) BeeFace(float scale, int lenses)
    {
        float s = scale, rings = Honeycomb(lenses).Rings, faceR = 0.175f * s;
        var pitch = faceR * 0.9f / (rings + 0.5f);
        return (0.24f * s * 0.35f, pitch, pitch * 0.44f);
    }

    /// The face's axes: x and y across it (a lens at (u, v) sits at x·u + y·v), turned `roll` radians. The same for
    /// the model and its beams.
    public static (Vector3 X, Vector3 Y) BeeBasis(Vector3 up, Vector3 d, float roll)
    {
        var t = Vector3.Cross(up, d);
        if (t.Length() < 0.05f) t = MathF.Abs(d.Z) > 0.9f ? new Vector3(1, 0, 0) : Vector3.Cross(d, new(0, 0, 1));
        var b = Basis.Along(d, t);
        return (b.X * MathF.Cos(roll) + b.Y * MathF.Sin(roll), b.Y * MathF.Cos(roll) - b.X * MathF.Sin(roll));
    }

    // MARK: the parts that never move (built with the scenery)

    /// A tripod stand from the floor up to `top`, under a fixture that stands in the air.
    static void Tripod(MeshBuilder m, Vector3 p, float top, Vector3 col, float em)
    {
        if (top <= 0.3f) return;
        m.Cylinder(new(p.X, p.Y, top / 2), new(0, 0, 1), radius: 0.022f, length: top, col, emissive: em, segments: 8);
        m.Cylinder(new(p.X, p.Y, top - 0.01f), new(0, 0, 1), radius: 0.04f, length: 0.03f, col, emissive: em, segments: 8);
        var hub = new Vector3(p.X, p.Y, MathF.Min(0.55f, top * 0.4f));
        for (var k = 0; k < 3; k++)  // three legs out from the hub to the floor
        {
            var a = (float)k / 3 * 2 * MathF.PI + 0.5f;
            var foot = new Vector3(p.X + MathF.Cos(a) * 0.38f, p.Y + MathF.Sin(a) * 0.38f, 0.01f);
            var v = hub - foot;
            m.Cylinder((hub + foot) / 2, Vector3.Normalize(v), radius: 0.014f, length: v.Length(), col, emissive: em, segments: 6);
        }
    }

    public void AddStatic(MeshBuilder m)
    {
        foreach (var u in _units)
        {
            var col = u.Selected ? Pick : u.Hovered ? Lit : BodyColor;
            var em = u.Selected ? 0.7f : u.Hovered ? 0.3f : 0;
            var start = m.V.Count;
            if (u.OnStand)  // its own stand, under the fixture's lowest point
            {
                var bottom = u.Shape switch
                {
                    Shape.BeamHead or Shape.SpotHead or Shape.WashHead or Shape.BeeHead => u.P.Z - (HeadGeometryOf(u).ArmLen + 0.12f * u.Scale),
                    Shape.MovingBar or Shape.CurveBar => u.P.Z - 0.25f,
                    Shape.Tube => u.P.Z - 0.05f,
                    Shape.GigBar => u.P.Z - u.Scale - 0.03f,
                    _ => u.P.Z - 0.2f,
                };
                Tripod(m, u.P, bottom, u.Selected ? Pick : u.Hovered ? Lit : StandColor, em);
            }
            switch (u.Shape)
            {
                case Shape.BeamHead or Shape.SpotHead or Shape.WashHead or Shape.BeeHead:
                {
                    var s = u.Scale;
                    var g = HeadGeometryOf(u);
                    var b = Basis.Along(u.Up, u.Across);
                    var baseC = u.P - u.Up * (g.ArmLen + 0.06f * s);
                    m.Box(baseC, b, new(g.ArmOffset * 2 + 0.1f * s, 0.3f * s, 0.12f * s), col, emissive: em);
                    // the display on the base, faintly lit
                    m.Box(baseC + b.Y * (0.151f * s), b, new(0.08f * s, 0.002f, 0.035f * s), new(0.25f, 0.45f, 0.9f), emissive: 0.5f);
                    break;
                }
                case Shape.MovingBar:
                {
                    var b = Basis.Along(new(0, 0, 1), u.Across);
                    float h = 0.12f, hang = u.Up.Z < 0 ? 1 : -1;
                    foreach (var e in new[] { -1f, 1f })   // the yoke ends that carry the tilting bar
                        m.Box(u.P + u.Across * ((u.Length / 2 + 0.05f) * e) + new Vector3(0, 0, hang * h * 0.55f), b, new(0.07f, 0.12f, h * 1.9f),
                              col * 1.1f, emissive: em);
                    break;
                }
                case Shape.CurveBar:
                {
                    // the base that stays put; its cells tilt on their own above it (dynamic)
                    var b = Basis.Along(u.Up, u.Across);
                    m.Box(u.P - u.Up * 0.1f, b, new(u.Length, 0.16f, 0.08f), col, emissive: em);
                    break;
                }
                case Shape.ParBar:
                {
                    var b = Basis.Along(u.Up, u.Across);
                    float d = MathF.Min(0.25f, u.Size?.Y ?? 0.12f), h = MathF.Min(0.25f, u.Size?.Z ?? 0.1f);
                    m.Box(u.P - u.Up * (h / 2), b, new(u.Length, d, h), col, emissive: em);
                    foreach (var e in new[] { -1f, 1f })   // the brackets
                        m.Box(u.P - u.Up * (h * 0.9f) + u.Across * ((u.Length / 2 - 0.08f) * e), b, new(0.03f, d * 1.2f, h * 0.9f),
                              col * 1.2f, emissive: em);
                    break;
                }
                case Shape.Effect:
                {
                    var b = Basis.Along(u.Up, u.Across);
                    var s = EffectSize;
                    m.Box(u.P - u.Up * (s.Z / 2), b, s, col, emissive: em);
                    m.Cylinder(u.P + u.Up * 0.012f, u.Up, radius: 0.085f, length: 0.024f, col * 0.7f, emissive: em);  // the dome's rim
                    foreach (var e in new[] { -1f, 1f })   // the U bracket round the sides, its strap over the back
                        m.Box(u.P - u.Up * (s.Z / 2) + b.X * ((s.X / 2 + 0.012f) * e), b, new(0.012f, 0.05f, s.Z * 0.9f), col * 1.2f, emissive: em);
                    m.Box(u.P - u.Up * (s.Z + 0.03f), b, new(s.X + 0.036f, 0.05f, 0.012f), col * 1.2f, emissive: em);
                    break;
                }
                case Shape.Tube:
                {
                    // its end caps; standing upright, the round foot it stands on (its cells glow in between, dynamic)
                    foreach (var e in new[] { -1f, 1f })
                        m.Cylinder(u.P + u.Across * ((u.Length / 2 + 0.015f) * e), u.Across, radius: TubeR * 1.15f, length: 0.03f,
                                   col * 1.3f, emissive: em, segments: 10);
                    if (MathF.Abs(u.Across.Z) > 0.9f)
                    {
                        var foot = u.P - new Vector3(0, 0, u.Length / 2 + 0.03f);
                        m.Cylinder(new(foot.X, foot.Y, MathF.Max(0.008f, foot.Z - 0.004f)), new(0, 0, 1), radius: 0.09f, length: 0.016f, col,
                                   emissive: em, segments: 16);
                    }
                    break;
                }
                case Shape.Par:
                {
                    m.Cylinder(u.P - u.Up * 0.1f, u.Up, radius: 0.1f, length: 0.2f, col, emissive: em);
                    m.Cylinder(u.P - u.Up * 0.205f, u.Up, radius: 0.06f, length: 0.02f, col * 0.8f, emissive: em);
                    var b = Basis.Along(u.Up, u.Across);
                    foreach (var e in new[] { -1f, 1f })   // a U bracket
                        m.Box(u.P - u.Up * 0.1f + b.X * (0.12f * e), b, new(0.015f, 0.04f, 0.24f), col * 1.2f, emissive: em);
                    break;
                }
                case Shape.Strobe:
                {
                    var b = Basis.Along(u.Up, u.Across);
                    float w = u.Size?.X ?? 0.42f, h = u.Size?.Z ?? 0.24f;
                    m.Box(u.P - u.Up * 0.08f, b, new(w, h, 0.16f), col, emissive: em);
                    m.Box(u.P - u.Up * 0.165f, b, new(w * 0.6f, h * 0.6f, 0.02f), col * 0.8f, emissive: em);   // the cooling back
                    break;
                }
                case Shape.Blinder:
                {
                    var b = Basis.Along(u.Up, u.Across);
                    m.Box(u.P - u.Up * 0.06f, b, new(0.42f, 0.24f, 0.12f), col, emissive: em);
                    break;
                }
                case Shape.Smoke:
                {
                    // a level box (the real housing when known), its nozzle towards where it blows
                    var s = u.Size ?? new Vector3(0.4f, 0.25f, 0.22f);
                    var fwd = new Vector3(u.Up.X, u.Up.Y, 0);
                    fwd = fwd.Length() > 0.05f ? Vector3.Normalize(fwd) : new Vector3(0, 1, 0);
                    var b = new Basis(Vector3.Cross(fwd, new(0, 0, 1)), new(0, 0, 1), fwd);
                    var c = u.P - fwd * (s.Y / 2) + new Vector3(0, 0, s.Z / 2 - 0.1f);
                    m.Box(c, b, new(s.X, s.Z, s.Y), col, emissive: em);
                    m.Cylinder(u.P + new Vector3(0, 0, s.Z / 2 - 0.12f) + u.Up * 0.02f, u.Up, radius: MathF.Min(0.045f, s.X * 0.15f), length: 0.06f,
                               col * 1.4f, emissive: em);
                    break;
                }
                case Shape.Laser:
                {
                    var b = Basis.Along(u.Up, new(1, 0, 0));
                    m.Box(u.P - u.Up * 0.12f, b, new(0.24f, 0.12f, 0.24f), col * 0.9f, emissive: em);
                    m.Box(u.P - u.Up * 0.12f + b.Y * 0.061f, b, new(0.2f, 0.002f, 0.08f), new(0.6f, 0.6f, 0.65f), emissive: 0.05f);  // the label
                    break;
                }
                case Shape.GigBar:
                {
                    // the rail and its end caps under the lights
                    var b = Basis.Along(u.Up, u.Across);
                    var rail = u.P - u.Up * u.Scale;
                    m.Box(rail, b, new(u.Length, 0.06f, 0.05f), col, emissive: em);
                    foreach (var e in new[] { -1f, 1f })
                        m.Box(rail + u.Across * (u.Length / 2) * e, b, new(0.02f, 0.07f, 0.06f), col * 1.3f, emissive: em);
                    if (u.OnStand)   // the T-bar's sleeve where the stand's post meets the rail
                        m.Box(rail - u.Up * 0.045f, b, new(0.12f, 0.07f, 0.04f), col * 1.2f, emissive: em);
                    break;
                }
            }
            ShrinkFrom(m, start, u);
        }
    }

    // MARK: every frame: the moving parts and the lenses

    /// What an element shows this frame: its dimmer and colour (normalised).
    static (float Dim, Vector3 Col) Light(int i, Frame? frame, bool hl)
    {
        float dim = 0;
        var col = Vector3.One;
        if (frame is not null && i < frame.Fx.Length && frame.Fx[i].Length >= 5)
        {
            var v = frame.Fx[i];
            dim = MathF.Min(1, v[0]); col = new Vector3(v[1] + v[4], v[2] + v[4], v[3] + v[4]);
        }
        if (hl) { dim = 1; col = Vector3.One; }
        return (dim, col / MathF.Max(Max(col), 1));
    }

    static void Lens(MeshBuilder m, Vector3 c, Vector3 n, float r, float dim, Vector3 col, float glow = 1.4f)
    {
        if (dim > 0.01f) m.Disc(c, n, radius: r, col, emissive: glow * dim + 0.05f);
        else m.Disc(c, n, radius: r, GlassColor, emissive: 0);
    }

    readonly record struct HeadGeometry(float HeadR, float HeadL, float LensR, float ArmOffset, float ArmLen);

    static HeadGeometry HeadGeometryOf(Unit u)
    {
        var s = u.Scale;
        return u.Shape switch
        {
            Shape.BeamHead => new(0.1f * s, 0.3f * s, 0.08f * s, 0.14f * s, 0.22f * s),
            Shape.WashHead => new(0.17f * s, 0.2f * s, 0.155f * s, 0.2f * s, 0.26f * s),
            Shape.BeeHead => new(0.19f * s, 0.24f * s, 0.175f * s, 0.22f * s, 0.27f * s),
            _ => new(0.13f * s, 0.4f * s, 0.09f * s, 0.17f * s, 0.26f * s),
        };
    }

    static Vector3? Dir(Frame? frame, int i) => frame is not null && i < frame.Dirs.Length ? frame.Dirs[i] : null;

    /// The moving parts and lenses for this frame, into `m` (cleared first). `roll`: each bee eye's front, turned this
    /// far (radians, the renderer's clock).
    public void Dynamic(IReadOnlyList<FixtureInfo> fixtures, Frame? frame, IReadOnlySet<string> highlight, MeshBuilder m,
                        IReadOnlyDictionary<string, float>? roll = null)
    {
        m.Clear();
        if (m.V.Capacity < _units.Count * 400) m.V.Capacity = _units.Count * 400;
        foreach (var u in _units)
        {
            var col = u.Selected ? Pick : u.Hovered ? Lit : YokeColor;
            var em = u.Selected ? 0.7f : u.Hovered ? 0.3f : 0;
            var hl = u.Idx.Any(i => highlight.Contains(fixtures[i].Id));
            var start = m.V.Count;
            switch (u.Shape)
            {
                case Shape.BeamHead or Shape.SpotHead or Shape.WashHead or Shape.BeeHead:
                {
                    var i = u.Idx[0];
                    var g = HeadGeometryOf(u);
                    var s = u.Scale;
                    var d = Vector3.Normalize(Dir(frame, i) ?? Vector3.Normalize(u.Up + new Vector3(0, 0.6f, 0)));
                    // the yoke pans so the tilt axis is square to the beam; along the pan axis it keeps its last angle
                    var t = Vector3.Cross(u.Up, d);
                    if (t.Length() < 0.05f) t = _tiltAxis.TryGetValue(u.Id, out var keep) ? keep : Basis.Along(u.Up, u.Across).X;
                    t = Vector3.Normalize(t);
                    if (_tiltAxis.TryGetValue(u.Id, out var last) && Vector3.Dot(last, t) < 0) t = -t;   // a symmetric yoke: no sudden flips
                    _tiltAxis[u.Id] = t;
                    var yoke = new Basis(t, Vector3.Cross(u.Up, t), u.Up);
                    // the yoke: a turntable, a bridge and two arms up to the tilt axis
                    m.Cylinder(u.P - u.Up * (g.ArmLen - 0.005f * s), u.Up, radius: 0.07f * s, length: 0.03f * s, col * 0.8f, emissive: em);
                    m.Box(u.P - u.Up * (g.ArmLen - 0.03f * s), yoke, new(g.ArmOffset * 2 + 0.05f * s, 0.11f * s, 0.04f * s), col, emissive: em);
                    foreach (var e in new[] { -1f, 1f })
                    {
                        m.Box(u.P - u.Up * (g.ArmLen / 2 - 0.01f * s) + t * (g.ArmOffset * e), yoke,
                              new(0.04f * s, 0.1f * s, g.ArmLen + 0.02f * s), col, emissive: em);
                        m.Cylinder(u.P + t * ((g.ArmOffset - 0.025f * s) * e), t, radius: 0.045f * s, length: 0.03f * s,
                                   col * 1.15f, emissive: em);
                    }
                    // the head: a barrel along the beam, a bezel and the lens
                    var headCol = u.Selected ? Pick : BodyColor;
                    m.Cylinder(u.P - d * (g.HeadL * 0.15f), d, radius: g.HeadR, length: g.HeadL, headCol, emissive: em);
                    var front = u.P + d * (g.HeadL * 0.35f);
                    m.Cylinder(front, d, radius: g.HeadR * 1.04f, length: 0.025f * s, headCol * 1.6f, emissive: em, caps: false);
                    var (dim, lc) = Light(i, frame, hl);
                    if (frame is not null && i < frame.Ring.Length && frame.Ring[i] is { } rc && Max(rc) > 0.01f)
                    {
                        // an LED ring round the lens, in the colour it plays (the lens drawn over its middle)
                        m.Disc(front + d * 0.0015f, d, radius: (g.LensR + g.HeadR) / 2, rc / Max(rc), emissive: 1.4f);
                    }
                    if (u.Shape == Shape.BeeHead && fixtures[i].Lenses is { } n)
                    {
                        // a honeycomb of lenses in a dark face, each lit as the pattern says, the front turning
                        m.Disc(front + d * 0.003f, d, radius: g.LensR, GlassColor * 0.6f, emissive: 0);
                        var bee = frame is not null && i < frame.Bee.Length ? frame.Bee[i] : null;
                        var face = BeeFace(s, n);
                        var ax = BeeBasis(u.Up, d, roll?.GetValueOrDefault(fixtures[i].Id) ?? 0);
                        var spots = Honeycomb(n).Spots;
                        for (var k = 0; k < spots.Length; k++)
                        {
                            var q = spots[k];
                            var share = hl ? 1 : bee is null ? 1 : k < bee.Lit.Length ? bee.Lit[k] : 1;
                            Lens(m, front + d * 0.006f + (ax.X * q.X + ax.Y * q.Y) * face.Pitch, d, face.LensR, dim * share, lc, glow: 1.8f);
                        }
                    }
                    else
                    {
                        Lens(m, front + d * 0.003f, d, g.LensR, dim, lc, glow: u.Shape == Shape.WashHead ? 0.6f : 1.6f);
                    }
                    if (u.Shape == Shape.WashHead)   // the LEDs of a wash: one in the middle, a ring around it
                    {
                        var b = Basis.Along(d, t);
                        for (var k = 0; k < 7; k++)
                        {
                            var a = (float)k / 6 * 2 * MathF.PI;
                            var off = k == 6 ? Vector3.Zero : (b.X * MathF.Cos(a) + b.Y * MathF.Sin(a)) * (g.LensR * 0.62f);
                            Lens(m, front + d * 0.006f + off, d, g.LensR * 0.22f, dim, lc, glow: 1.8f);
                        }
                    }
                    break;
                }
                case Shape.MovingBar:
                {
                    // the bar tilts on its long axis towards where its cells shine
                    var face = Vector3.Zero;
                    foreach (var i in u.Idx)
                        if (Dir(frame, i) is { } v) face += Vector3.Normalize(v);
                    if (face.Length() < 1e-3f) face = u.Up + new Vector3(0, 0.6f, 0);
                    face -= u.Across * Vector3.Dot(face, u.Across);
                    if (face.Length() < 1e-3f) face = u.Up;
                    face = Vector3.Normalize(face);
                    var b = Basis.Along(face, u.Across);
                    float h = 0.12f, d = 0.1f;
                    m.Box(u.P - face * 0.02f, b, new(u.Length, d, h), u.Selected ? Pick : BodyColor, emissive: em);
                    foreach (var e in new[] { -1f, 1f })
                        m.Cylinder(u.P + u.Across * ((u.Length / 2 + 0.01f) * e), u.Across, radius: 0.04f, length: 0.03f, col, emissive: em);
                    var pitch = u.Length / Math.Max(1, u.Idx.Length);
                    foreach (var i in u.Idx)
                    {
                        var (dim, lc) = Light(i, frame, hl);
                        var along = Vector3.Dot(_positions[i] - u.P, u.Across);
                        Lens(m, u.P + u.Across * along + face * (h / 2 - 0.02f + 0.002f), face, MathF.Min(0.04f, pitch * 0.38f), dim, lc);
                    }
                    break;
                }
                case Shape.CurveBar:
                {
                    // every cell its own little head, tilting on its own motor towards where it shines
                    var pitch = u.Length / Math.Max(1, u.Idx.Length);
                    foreach (var i in u.Idx)
                    {
                        var face = Dir(frame, i) ?? u.Up + new Vector3(0, 0.6f, 0);
                        face -= u.Across * Vector3.Dot(face, u.Across);
                        face = face.Length() < 1e-3f ? u.Up : Vector3.Normalize(face);
                        var along = Vector3.Dot(_positions[i] - u.P, u.Across);
                        var c = u.P + u.Across * along;
                        m.Box(c - u.Up * 0.04f, Basis.Along(u.Up, u.Across), new(pitch * 0.25f, 0.08f, 0.06f), col, emissive: em);
                        m.Box(c, Basis.Along(face, u.Across), new(pitch * 0.8f, 0.09f, 0.1f), u.Selected ? Pick : BodyColor, emissive: em);
                        var (dim, lc) = Light(i, frame, hl);
                        Lens(m, c + face * 0.052f, face, MathF.Min(0.035f, pitch * 0.33f), dim, lc);
                    }
                    break;
                }
                case Shape.ParBar:
                {
                    var pitch = u.Length / Math.Max(1, u.Idx.Length);
                    var d = MathF.Min(0.25f, u.Size?.Y ?? 0.12f);
                    foreach (var i in u.Idx)
                    {
                        var (dim, lc) = Light(i, frame, hl);
                        var along = Vector3.Dot(_positions[i] - u.P, u.Across);
                        Lens(m, u.P + u.Across * along + u.Up * 0.002f, u.Up, MathF.Min(MathF.Min(0.05f, d * 0.4f), pitch * 0.4f), dim, lc);
                    }
                    break;
                }
                case Shape.Tube:
                {
                    // a frosted stick: each cell a stretch of it, glowing all round in its colour (milky white when dark)
                    var pitch = u.Length / Math.Max(1, u.Idx.Length);
                    foreach (var i in u.Idx)
                    {
                        var (dim, lc) = Light(i, frame, hl);
                        var c = u.P + u.Across * Vector3.Dot(_positions[i] - u.P, u.Across);
                        m.Cylinder(c, u.Across, radius: TubeR, length: pitch * 0.98f, dim > 0.01f ? lc : TubeGlass,
                                   emissive: dim > 0.01f ? 1.6f * dim + 0.05f : 0, segments: 10, caps: false);
                    }
                    break;
                }
                case Shape.Par:
                {
                    var (dim, lc) = Light(u.Idx[0], frame, hl);
                    Lens(m, u.P + u.Up * 0.002f, u.Up, 0.085f, dim, lc);
                    break;
                }
                case Shape.Effect:
                {
                    var i = u.Idx[0];
                    var (dim, lc) = Light(i, frame, hl);
                    var b = Basis.Along(u.Up, u.Across);
                    var s = EffectSize;
                    Lens(m, u.P + u.Up * 0.025f, u.Up, 0.075f, dim, lc);   // the dome
                    foreach (var x in new[] { -1f, 1f })   // the LED windows either side
                        foreach (var y in new[] { -1f, 1f })
                            m.Box(u.P + u.Up * 0.002f + b.X * (s.X * 0.36f * x) + b.Y * (s.Y * 0.2f * y), b, new(0.035f, 0.035f, 0.004f),
                                  dim > 0.01f ? lc : GlassColor, emissive: dim > 0.01f ? dim * 1.6f : 0);
                    // the laser holes under the dome: lit in the laser's colours while the show plays it
                    var dots = frame is not null && i < frame.Lz.Length ? frame.Lz[i] : null;
                    for (var k = 0; k < 2; k++)
                    {
                        Vector3? on = dots is { Length: > 0 } ? dots[Math.Min(dots.Length - 1, k * dots.Length / 2)].Color : null;
                        m.Disc(u.P + u.Up * 0.002f + b.X * (0.03f * (k == 0 ? -1 : 1)) - b.Y * (s.Y * 0.38f), u.Up, 0.012f,
                               on ?? new Vector3(0.12f, 0.12f, 0.14f), emissive: on is null ? 0 : 3);
                    }
                    break;
                }
                case Shape.Strobe:
                {
                    var (dim, _) = Light(u.Idx[0], frame, hl);
                    var b = Basis.Along(u.Up, u.Across);
                    float w = u.Size?.X ?? 0.42f, hh = u.Size?.Z ?? 0.24f;
                    m.Box(u.P + u.Up * 0.002f, b, new(w * 0.86f, hh * 0.62f, 0.004f), dim > 0.01f ? new(0.9f, 0.95f, 1) : GlassColor,
                          emissive: dim > 0.01f ? dim * 3 : 0);
                    break;
                }
                case Shape.Blinder:
                {
                    var (dim, lc) = Light(u.Idx[0], frame, hl);
                    var b = Basis.Along(u.Up, u.Across);
                    var warm = Vector3.Lerp(lc, new(1, 0.75f, 0.45f), 0.5f);
                    foreach (var e in new[] { -1f, 1f })
                    {
                        var c = u.P + u.Up * 0.002f + b.X * (0.1f * e);
                        m.Cylinder(c - u.Up * 0.01f, u.Up, radius: 0.09f, length: 0.02f, BodyColor * 1.5f, caps: false);
                        Lens(m, c, u.Up, 0.08f, dim, warm, glow: 1.8f);
                    }
                    break;
                }
                case Shape.Laser:
                {
                    var (dim, lc) = Light(u.Idx[0], frame, hl);
                    Lens(m, u.P + u.Up * 0.002f, u.Up, 0.025f, dim, lc, glow: 3);
                    break;
                }
                case Shape.Smoke:
                {
                    // its ready light: green, amber while it fires
                    var firing = hl || (frame?.Fog.GetValueOrDefault(fixtures[u.Idx[0]].Id) ?? 0) > 0;
                    var s = u.Size ?? new Vector3(0.4f, 0.25f, 0.22f);
                    m.Disc(u.P + new Vector3(0, 0, s.Z / 2 - 0.1f + 0.001f), new(0, 0, 1), radius: 0.012f,
                           firing ? new(1, 0.6f, 0.2f) : new(0.3f, 0.8f, 0.45f), emissive: firing ? 3 : 0.8f);
                    break;
                }
                case Shape.GigBar: break;   // its lights are their own models
            }
            ShrinkFrom(m, start, u);
        }
    }
}
