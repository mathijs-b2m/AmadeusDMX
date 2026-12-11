// Show Cam: the camera runs by itself, as a camera crew would film the show for a video. It moves through a set of
// shots (dolly in, pull back wide, truck across, crane up, drone orbit, a push through the crowd, close on the DJ, low
// from the side, up under the crowd's rig, a sweep from the side) and changes on a bar: as a director would, now gliding into
// the next shot, now a hard cut, now a soft dissolve (the renderer blends the last picture of the old shot away).
// (mac/Sources/AmadeusDMX/Render/ShowCam.swift)
using System.Numerics;

namespace AmadeusDMX;

public sealed class ShowCam
{
    public sealed record Shot(string Name, CameraPose From, CameraPose To, double Seconds)
    {
        /// The whole rig in the picture.
        public bool Wide => Name.StartsWith("wide", StringComparison.Ordinal) || Name == "drone orbit" || Name == "pull back wide";
    }

    readonly List<int> _order = [];
    int _index = -1;
    double _start;
    CameraPose? _startPose;
    int? _lastBar;
    ulong _seed = 0x5E0_CA11;

    /// How the camera went into the shot it is on.
    public enum Changes { Glide, Cut, Dissolve }
    public Changes Change { get; private set; } = Changes.Glide;
    /// When (the clock `Pose` was given).
    public double ChangeAt { get; private set; } = -1;
    /// How long a dissolve takes.
    public const double Dissolve = 1.1;

    /// How long a glide into the next shot takes.
    public const double Glide = 3.0;

    /// Start again from the shot after this one (the camera was moved by hand, or Show Cam came back on).
    public void Reset() { _index = -1; _startPose = null; }

    /// The camera now: `bp` the show's beat position (shots change on a bar), `current` where the camera is.
    public CameraPose Pose(double now, double? bp, CameraPose current, IReadOnlyList<Shot> shots)
    {
        if (shots.Count == 0) return current;
        int? bar = bp is { } b ? (int)Math.Floor(b / 4) : null;
        var elapsed = now - _start;
        var due = _index < 0 || (elapsed >= shots[_index % shots.Count].Seconds && (bar is null || bar != _lastBar));
        if (due)
        {
            if (_order.Count == 0)  // a wide shot of the whole rig every other shot
            {
                var wide = Enumerable.Range(0, shots.Count).Where(i => shots[i].Wide).ToArray();
                var close = Enumerable.Range(0, shots.Count).Where(i => !shots[i].Wide).ToArray();
                var w = Shuffled(wide.Length, -1).Select(i => wide[i]).ToArray();
                var c = Shuffled(close.Length, -1).Select(i => close[i]).ToArray();
                for (var k = 0; k < Math.Max(w.Length, c.Length); k++)
                {
                    _order.Add(w[k % Math.Max(w.Length, 1)]);
                    if (k < c.Length) _order.Add(c[k]);
                }
                if (_order.Count > 1 && _order[0] == _index) (_order[0], _order[1]) = (_order[1], _order[0]);
            }
            var first = _index < 0;
            _index = _order[0];
            _order.RemoveAt(0);
            _start = now;
            // the first shot glides from where the camera was; then about half glide, the rest cut or dissolve
            if (first)
            {
                Change = Changes.Glide;
            }
            else
            {
                Step();
                var r = (double)((_seed >> 33) % 1000) / 1000;
                Change = r < 0.45 ? Changes.Glide : r < 0.8 ? Changes.Cut : Changes.Dissolve;
            }
            ChangeAt = now;
            _startPose = Change == Changes.Glide ? current : null;
        }
        _lastBar = bar;
        var shot = shots[_index % shots.Count];
        var t = now - _start;
        var along = CameraPose.Lerp(shot.From, shot.To, (float)Ease(Math.Min(1, t / shot.Seconds)));
        if (_startPose is not { } s) return AboveFloor(along, Deck);
        return AboveFloor(CameraPose.Lerp(s, along, (float)Ease(Math.Min(1, t / Glide))), Deck);
    }

    /// The stage's height above the hall floor (the camera stays above it over the stage).
    public float Deck { get; set; }

    /// Gliding between two shots swings the eye round its target: it can dip into the floor. Never lower than a
    /// standing person's eyes, on the stage too.
    public static CameraPose AboveFloor(CameraPose p, float deck)
    {
        var eye = p.Eye;
        var floor = (eye.Y < 0 ? deck : 0) + 1.6f;
        if (!(eye.Z < floor)) return p;
        eye.Z = floor;
        return CameraPose.From(eye, p.Target);
    }

    public static double Ease(double u) => u * u * (3 - 2 * u);

    void Step() => _seed = unchecked(_seed * 6364136223846793005UL + 1442695040888963407UL);

    /// Every shot once, in a new order, not starting with the one just shown.
    int[] Shuffled(int n, int last)
    {
        var a = Enumerable.Range(0, n).ToArray();
        for (var i = n - 1; i > 0; i--)
        {
            Step();
            var j = (int)((_seed >> 33) % (ulong)(i + 1));
            (a[i], a[j]) = (a[j], a[i]);
        }
        if (a.Length > 1 && a[0] == last) (a[0], a[1]) = (a[1], a[0]);
        return a;
    }

    /// The shots for this room and rig.
    public static List<Shot> Shots(Scenery s)
    {
        var r = s.Room;
        float W = r.Width, cx = W / 2, back = r.Back;
        float ceiling = r.Outdoor ? MathF.Max(14, s.Top + 8) : r.Ceiling, deck = r.Deck;
        var front = MathF.Min(r.Depth - 1, MathF.Max(14, W * 1.6f));   // how far out the wide shots stand
        var dj = s.DjHead;
        var stage = new Vector3(cx, back / 3, deck + MathF.Max(2.5f, s.Top * 0.45f));
        // (in the room, a little in from its walls)
        Vector3 InRoom(Vector3 p) =>
            new(MathF.Min(W + r.Side - 0.6f, MathF.Max(-r.Side + 0.6f, p.X)), MathF.Min(r.Depth - 0.6f, MathF.Max(back + 0.6f, p.Y)),
                MathF.Min(ceiling - 0.4f, MathF.Max(1.6f, p.Z)));
        Shot S(string name, Vector3 e0, Vector3 t0, Vector3 e1, Vector3 t1, double seconds = 12) =>
            new(name, CameraPose.From(InRoom(e0), t0), CameraPose.From(InRoom(e1), t1), seconds);
        static Vector3 V(float x, float y, float z) => new(x, y, z);
        float far = MathF.Min(r.Depth - 0.8f, front + 10), high = MathF.Min(ceiling - 0.6f, MathF.Max(deck + 6, ceiling * 0.8f));
        var whole = V(cx, MathF.Min(4, r.Depth / 4), deck + MathF.Max(2, s.Top * 0.4f));   // the stage and the rig over the crowd
        List<Shot> out_ =
        [
            // wide: the whole rig, from the back of the room (twice as often as each close one)
            S("wide from the back", V(cx - 3, far, high), whole, V(cx + 3, far - 2, high - 1), whole, 16),
            S("wide high truck", V(-r.Side + 1, far - 3, high), whole + V(-2, 0, 0), V(W + r.Side - 1, far - 3, high), whole + V(2, 0, 0), 16),
            S("wide crane down", V(cx + 2, far, high), whole, V(cx, far - 4, 2.5f), whole + V(0, -2, 1), 15),
            S("wide corner", V(W + r.Side - 1, far, high), whole, V(-r.Side + 1.5f, far - 1, high - 1.5f), whole, 16),
            S("dolly in", V(cx, front, deck + 3), stage, V(cx, 6, deck + 2.2f), stage + V(0, 0, 0.5f), 13),
            S("pull back wide", V(cx, 3.5f, deck + 2.2f), stage, V(cx, front + 4, MathF.Min(ceiling - 1, deck + 7)), stage + V(0, 1, 0.5f), 14),
            S("truck across", V(-r.Side + 1, 9, 2.2f), stage + V(-W * 0.15f, 0, 0), V(W + r.Side - 1, 9, 2.2f), stage + V(W * 0.15f, 0, 0), 13),
            S("crane up", V(cx + 3, 9, 1.7f), stage + V(0, 0, -0.5f), V(cx + 1.5f, 13, ceiling - 0.8f), V(cx, back / 3, deck + 1.2f), 12),
            S("drone orbit", V(cx - W * 0.7f, front, ceiling - 0.8f), V(cx, back / 3, deck + 1), V(cx + W * 0.7f, front, ceiling - 0.8f),
              V(cx, back / 3, deck + 1), 14),
            S("push through the crowd", V(cx - 2, front + 2, 1.7f), stage + V(0, 0, 1), V(cx - 1, 7, 1.7f), stage + V(0, 0, 1.5f), 12),
            S("close on the DJ", dj + V(3.2f, 5.5f, 0.6f), dj + V(0, 0, -0.1f), dj + V(-2.6f, 4, 0.9f), dj + V(0, 0, 0.1f), 11),
            // over the DJ's shoulder: behind them, out over the decks at the crowd and the rig above it
            S("over the DJ's shoulder", dj + V(0.6f, -1.1f, 0.35f), V(cx + 1, 12, 2.4f), dj + V(-0.6f, -1.0f, 0.45f), V(cx - 1, 12, 2.8f), 12),
            S("low from the side", V(-r.Side + 0.8f, 7, 1.8f), stage + V(-1, 0, 0), V(2.5f, 8, 1.5f), stage + V(1, 0, 0), 12),
            S("under the crowd's rig", V(cx, 12, 1.6f), V(cx, 6, ceiling - 1.5f), V(cx + 2.5f, 5, 1.6f), V(cx, 0, ceiling - 2.5f), 12),
            S("sweep from the side", V(W + r.Side - 1, 2, 4), stage, V(W + r.Side - 1.5f, 12, 3), stage + V(-1, 0, 0), 13),
        ];
        if (!r.Outdoor && ceiling < 5) out_.RemoveAll(x => x.Name == "under the crowd's rig");   // (no rig to look up at)
        return out_;
    }
}
