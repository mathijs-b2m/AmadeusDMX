// Colours and room geometry shared by every view of the show (same values as web/index.html).
using System.Numerics;

namespace AmadeusKit;

public static class Palettes
{
    static Vector3 C(float r, float g, float b) => new(r, g, b);

    public static readonly IReadOnlyDictionary<string, Vector3[]> All = new Dictionary<string, Vector3[]>
    {
        ["warm"] = [C(1, 0.45f, 0), C(1, 0.15f, 0), C(0.9f, 0, 0.05f), C(1, 0.7f, 0.2f)],
        ["cool"] = [C(0, 0.3f, 1), C(0, 0.8f, 1), C(0.45f, 0, 1), C(0.1f, 0.1f, 0.9f)],
        ["neon"] = [C(1, 0, 0.8f), C(0.4f, 1, 0), C(0, 1, 0.9f), C(0.8f, 0, 1)],
        ["fire"] = [C(1, 0, 0), C(1, 0.35f, 0), C(1, 0.9f, 0.7f), C(0.8f, 0.05f, 0)],
        ["ice"] = [C(0.85f, 0.95f, 1), C(0.3f, 0.8f, 1), C(0.1f, 0.35f, 1), C(1, 1, 1)],
        ["sunset"] = [C(1, 0.1f, 0.45f), C(1, 0.4f, 0), C(0.5f, 0, 0.9f), C(1, 0.6f, 0.1f)],
        ["ocean"] = [C(0, 0.7f, 0.65f), C(0, 0.25f, 0.9f), C(0, 1, 0.85f), C(0.3f, 0.9f, 1)],
        ["ultraviolet"] = [C(0.45f, 0, 1), C(0.9f, 0, 0.7f), C(0.1f, 0, 0.85f), C(0.7f, 0.2f, 1)],
        ["emerald"] = [C(0, 0.85f, 0.3f), C(0, 0.7f, 0.6f), C(0.85f, 1, 0.9f), C(0.2f, 1, 0.2f)],
        ["aurora"] = [C(0.1f, 1, 0.5f), C(0, 0.75f, 1), C(0.55f, 0, 1), C(0.9f, 0, 0.6f)],
        ["crimson"] = [C(0.85f, 0, 0.1f), C(1, 0, 0.5f), C(1, 0.8f, 0.85f), C(0.55f, 0, 0.2f)],
        ["citrus"] = [C(1, 0.85f, 0), C(0.5f, 1, 0), C(1, 0.45f, 0), C(1, 1, 0.4f)],
        ["candy"] = [C(1, 0.3f, 0.7f), C(0.3f, 0.7f, 1), C(0.75f, 0.45f, 1), C(1, 0.6f, 0.85f)],
        ["miami"] = [C(1, 0, 0.6f), C(0, 0.85f, 1), C(0.6f, 0, 1), C(1, 0.3f, 0.8f)],
        ["royal"] = [C(0.05f, 0.15f, 0.9f), C(1, 0.7f, 0.1f), C(0.3f, 0, 0.8f), C(1, 0.85f, 0.4f)],
        ["rose"] = [C(1, 0.25f, 0.45f), C(0.9f, 0, 0.15f), C(1, 0.75f, 0.7f), C(1, 0.45f, 0.6f)],
        ["tungsten"] = [C(1, 0.5f, 0.05f), C(1, 0.7f, 0.3f), C(1, 0.95f, 0.8f), C(0.85f, 0.35f, 0)],
        ["contrast"] = [C(1, 0, 0.05f), C(0.05f, 0.15f, 1), C(1, 1, 1), C(0.6f, 0, 0.9f)],
        ["gold"] = [C(1, 0.65f, 0.1f), C(0.55f, 0, 0.9f), C(1, 0.85f, 0.45f), C(0.9f, 0.3f, 0.6f)],
        ["disco"] = [C(1, 0, 0.55f), C(0.55f, 0, 1), C(1, 0.7f, 0.05f), C(0, 0.85f, 0.8f)],
        ["rave"] = [C(1, 0, 0.5f), C(0, 0.55f, 1), C(1, 0.85f, 0), C(0.3f, 1, 0)],
        ["fiesta"] = [C(1, 0, 0.45f), C(0, 0.8f, 0.75f), C(1, 0.8f, 0), C(0.2f, 0.9f, 0), C(1, 0.35f, 0), C(0.55f, 0, 1)],
        ["tropical"] = [C(0, 0.75f, 0.8f), C(1, 0.3f, 0.25f), C(1, 0.6f, 0), C(0.45f, 1, 0.1f), C(1, 0, 0.5f)],
        ["lagos"] = [C(1, 0.42f, 0), C(0.1f, 0.75f, 0.3f), C(1, 0.78f, 0.15f), C(0.9f, 0, 0.55f)],
        ["jozi"] = [C(0.45f, 0, 0.9f), C(1, 0.55f, 0.1f), C(1, 0.4f, 0.6f), C(0.1f, 0.25f, 1)],
        ["toxic"] = [C(0.35f, 1, 0), C(0.55f, 0, 1), C(0, 0.9f, 1), C(1, 0, 0.6f)],
        ["stage"] = [C(1, 0.85f, 0.65f), C(1, 0.55f, 0.1f), C(0.1f, 0.2f, 0.9f), C(1, 1, 1)],
        ["prydz"] = [C(1, 0, 0), C(0.75f, 0, 0.02f), C(1, 1, 1), C(1, 0.05f, 0.05f)],
        ["prydz_blue"] = [C(0, 0.06f, 0.55f), C(1, 0, 0), C(1, 1, 1), C(0, 0.1f, 0.8f)],
        ["prydz_green"] = [C(0, 0.55f, 0.12f), C(1, 0, 0), C(1, 1, 1), C(0, 0.7f, 0.2f)],
    };

    public static Vector3[] Colors(string? name) => All.GetValueOrDefault(name ?? "") ?? [C(1, 0.3f, 0.8f), C(0.2f, 0.7f, 1)];
}

public static class Sections
{
    public static readonly string[] Order = ["intro", "groove", "buildup", "drop", "breakdown", "outro", "verse", "chorus", "bridge"];

    public static readonly IReadOnlyDictionary<string, Vector3> Colors = new Dictionary<string, Vector3>
    {
        ["intro"] = new(0.357f, 0.420f, 0.549f), ["groove"] = new(0.247f, 0.561f, 0.420f), ["buildup"] = new(0.788f, 0.510f, 0.169f),
        ["drop"] = new(0.847f, 0.271f, 0.310f), ["breakdown"] = new(0.424f, 0.333f, 0.722f), ["outro"] = new(0.290f, 0.322f, 0.376f),
        ["verse"] = new(0.310f, 0.498f, 0.659f), ["chorus"] = new(0.816f, 0.439f, 0.227f), ["bridge"] = new(0.541f, 0.373f, 0.627f),
    };

    public static Vector3 Color(string s) => Colors.GetValueOrDefault(s, new Vector3(0.4f, 0.4f, 0.45f));
}

/// Where the camera may be while it stays inside the room.
public readonly record struct CameraBox(Vector3 Lo, Vector3 Hi)
{
    public Vector3 Clamp(Vector3 p) => Vector3.Clamp(p, Lo, Hi);

    /// What the camera looks at keeps this far from the walls: the eye always fits between it and the wall behind.
    public CameraBox Targets
    {
        get
        {
            var m = Vector3.Min(new Vector3(0.5f), (Hi - Lo) / 2);
            return new CameraBox(Lo + m, Hi - m);
        }
    }

    /// How far from `p` (inside) along the unit vector `d` the box ends.
    public float Exit(Vector3 p, Vector3 d)
    {
        var t = float.MaxValue;
        for (var i = 0; i < 3; i++)
            if (MathF.Abs(d[i]) > 1e-5f) t = MathF.Min(t, ((d[i] > 0 ? Hi[i] : Lo[i]) - p[i]) / d[i]);
        return MathF.Max(0, t);
    }
}

/// The room the show happens in: floor, ceiling, walls. Beams stop where they would hit one.
public sealed record Room
{
    /// Where a beam ends: the room's floor, ceiling or a wall, nowhere, or a face of something standing in it (Solid…,
    /// by the way that face looks: up, towards the audience, back, left, right, down).
    public enum Surface { Floor, Ceiling, Back, Front, Left, Right, Air, SolidUp, SolidFront, SolidBack, SolidLeft, SolidRight, SolidDown }

    public float Width { get; init; }
    public float Ceiling { get; init; }
    public float Depth { get; init; }
    public float Back { get; init; }
    public float Side { get; init; } = 2;
    /// An open-air stage: no ceiling, beams going up end in the air.
    public bool Outdoor { get; init; }
    /// The stage's height above the hall floor: beams landing behind its front edge (y ≤ 0) stop on it.
    public float Deck { get; init; }

    /// Whether the rig says where the back wall stands (stage.room_back_m): then nothing moves it.
    public bool BackFixed { get; init; }

    /// What stands in the room and stops a beam (the DJ booth, its riser): boxes, lowest and highest corner. A head
    /// hanging behind the booth lights the booth, not the floor in front of it.
    public List<(Vector3 Lo, Vector3 Hi)> Solids { get; init; } = [];

    public static bool IsSolid(Surface s) => s >= Surface.SolidUp;

    /// The back wall stands where the rig says, else 1.5 m behind the rearmost fixture or truss (a round truss: its
    /// back edge).
    public Room(Stage stage, IEnumerable<FixtureInfo> fixtures, IEnumerable<Truss>? trusses = null)
    {
        Width = (float)stage.WidthM;
        Ceiling = (float)stage.CeilingM;
        Outdoor = stage.Outdoor;
        Deck = (float)stage.DeckM;
        Depth = (float)stage.RoomDepthM;
        Side = (float)(stage.RoomWidth - stage.WidthM) / 2;
        var trussBack = (trusses ?? []).Select(t => t.Vertical ? t.YM : t.Pieces().Select(p => Math.Min(p.A.Y, p.B.Y)).DefaultIfEmpty(t.YM).Min());
        var rear = fixtures.Select(f => f.Pos.Y).Concat(trussBack).DefaultIfEmpty(-1).Min();
        Back = Math.Min(-2.5f, (float)rear - 1.5f);
        if (stage.RoomBackM is { } b) { Back = -(float)b; BackFixed = true; }
    }

    /// Where the camera may be to stay inside: a hand's width off the walls and the ceiling. Outdoors there is no room.
    public CameraBox? CameraBox
    {
        get
        {
            if (Outdoor) return null;
            const float m = 0.25f;
            return new CameraBox(new Vector3(-Side + m, Back + m, 0.15f), new Vector3(Width + Side - m, Depth - m, Ceiling - m));
        }
    }

    /// Where a beam from `p` along `d` ends: distance and surface (at most `maxLen`).
    public (float T, Surface Surface) Hit(Vector3 p, Vector3 d, float maxLen = 30)
    {
        var best = (maxLen, Surface.Air);
        void Consider(float t, Surface s) { if (t > 0 && t < best.Item1) best = (t, s); }
        if (d.Z < -1e-3f)  // the hall floor, or the stage where it lands behind its front edge (geometry.py beam_end)
        {
            var onDeck = (Deck - p.Z) / d.Z;
            Consider(Deck > 0 && p.Z > Deck && p.Y + d.Y * onDeck <= 0 ? onDeck : -p.Z / d.Z, Surface.Floor);
        }
        if (d.Z > 1e-3f && !Outdoor) Consider((Ceiling - p.Z) / d.Z, Surface.Ceiling);
        if (d.Y > 1e-3f) Consider((Depth - p.Y) / d.Y, Surface.Front);
        if (d.Y < -1e-3f) Consider((Back - p.Y) / d.Y, Surface.Back);
        if (d.X > 1e-3f) Consider((Width + Side - p.X) / d.X, Surface.Right);
        if (d.X < -1e-3f) Consider((-Side - p.X) / d.X, Surface.Left);
        foreach (var (lo, hi) in Solids) if (Enter(lo, hi, p, d) is { } e) Consider(e.T, e.Face);
        return best;
    }

    /// Where a ray from `p` along `d` enters the box `lo`…`hi`, and the face it enters by (null when it misses, or
    /// starts inside).
    internal static (float T, Surface Face)? Enter(Vector3 lo, Vector3 hi, Vector3 p, Vector3 d)
    {
        float tIn = float.MinValue, tOut = float.MaxValue;
        var face = Surface.Air;
        Surface[] down = [Surface.SolidLeft, Surface.SolidBack, Surface.SolidDown], up = [Surface.SolidRight, Surface.SolidFront, Surface.SolidUp];
        for (var i = 0; i < 3; i++)
        {
            float pi = p[i], di = d[i], l = lo[i], h = hi[i];
            if (MathF.Abs(di) < 1e-6f)
            {
                if (pi < l || pi > h) return null;
                continue;
            }
            float a = (l - pi) / di, b = (h - pi) / di;
            var f = down[i];
            if (a > b) { (a, b) = (b, a); f = up[i]; }
            if (a > tIn) { tIn = a; face = f; }
            tOut = MathF.Min(tOut, b);
        }
        return tIn > 0 && tIn <= tOut ? (tIn, face) : null;
    }

    public static Vector3 Normal(Surface s) => s switch
    {
        Surface.Floor => new(0, 0, 1),
        Surface.Ceiling => new(0, 0, -1),
        Surface.Front => new(0, -1, 0),
        Surface.Back => new(0, 1, 0),
        Surface.Left => new(1, 0, 0),
        Surface.Right => new(-1, 0, 0),
        Surface.SolidUp => new(0, 0, 1),
        Surface.SolidDown => new(0, 0, -1),
        Surface.SolidFront => new(0, 1, 0),
        Surface.SolidBack => new(0, -1, 0),
        Surface.SolidLeft => new(-1, 0, 0),
        Surface.SolidRight => new(1, 0, 0),
        _ => new(0, 1, 0),
    };
}
