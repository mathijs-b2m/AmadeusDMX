// The track card's picture moves with the show: a wash in the colours the rig plays now (stage left on the left,
// stage right on the right), swelling and fading as the lights do. Static artwork, a live card.
// Port of mac/Sources/AmadeusKit/CardGlow.swift: the same numbers.
namespace AmadeusKit;

public sealed class CardGlow
{
    public readonly record struct Colour(double R, double G, double B);

    public Colour Left { get; private set; }
    public Colour Right { get; private set; }
    /// How strongly the lights shine now, against the strongest of the last moments (0..1).
    public double Level { get; private set; }
    double _peak = 0.05;

    const double Release = 0.35;   // seconds the glow takes to fade back, like a light's gentle release
    const double ColourTime = 0.25;   // seconds a colour takes to blend into the next
    const double PeakFade = 8.0;   // seconds the strongest light so far is remembered (a small rig still glows)

    /// One display frame: `fx` per element [dimmer, r, g, b, …] (null: no show), `dt` seconds since the last.
    public void Step(float[][]? fx, double dt)
    {
        dt = Math.Clamp(dt, 0, 0.5);
        if (fx is null || fx.Length == 0)
        {
            Level -= Level * Math.Min(1, dt / Release);
            return;
        }
        var half = fx.Length / 2;
        var (l, lw) = Mean(fx.AsSpan(0, Math.Max(half, 1)));
        var (r, rw) = Mean(fx.AsSpan(half));
        var now = (double)((lw + rw) / fx.Length);
        _peak = Math.Max(Math.Max(now, _peak - _peak * Math.Min(1, dt / PeakFade)), 0.05);
        var target = Math.Min(1, now / _peak);
        Level = target > Level ? target : Level - (Level - target) * Math.Min(1, dt / Release);
        var k = Math.Min(1, dt / ColourTime);
        if (lw > 0.01f) Left = Blend(Left, l, k);
        if (rw > 0.01f) Right = Blend(Right, r, k);
    }

    /// The colour of the lit elements, weighted by how bright each shines, and their summed brightness.
    static (Colour, float) Mean(ReadOnlySpan<float[]> fx)
    {
        float r = 0, g = 0, b = 0, w = 0;
        foreach (var e in fx)
        {
            if (e.Length < 4) continue;
            var lit = e[0] * Math.Max(e[1], Math.Max(e[2], e[3]));
            if (lit <= 0.02f) continue;
            r += e[1] * lit; g += e[2] * lit; b += e[3] * lit; w += lit;
        }
        if (w <= 0) return (default, 0);
        var m = Math.Max(r, Math.Max(g, b)) / w;   // full colour, its brightness in Level
        return (new Colour(r / w / m, g / w / m, b / w / m), w);
    }

    static Colour Blend(Colour a, Colour b, double k) => new(a.R + (b.R - a.R) * k, a.G + (b.G - a.G) * k, a.B + (b.B - a.B) * k);
}
