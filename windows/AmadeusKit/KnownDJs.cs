// The DJ laptops this computer paired with, and their codes: starting the show again doesn't ask for them again.
// (Amadeus Link keeps its code until its New Code is pressed.) Mac: KnownDJs.swift.
namespace AmadeusKit;

public sealed class KnownDJs(Defaults? defaults = null)
{
    readonly Defaults _d = defaults ?? Defaults.Standard;

    /// The code last used with this DJ laptop.
    public string? Code(string dj) => _d.String("djCode:" + dj) is { Length: 4 } c ? c : null;

    public void Remember(string dj, string code)
    {
        _d.Set("djCode:" + dj, code);
        _d.Set("lastDJ", dj);
    }

    /// Who to choose of the DJs nearby: the last one used, else the only one.
    public string? Pick(IReadOnlyList<LinkBrowser.DJ> found) =>
        _d.String("lastDJ") is { } last && found.Any(f => f.Name == last) ? last : found.Count == 1 ? found[0].Name : null;
}

/// The code Amadeus Link had last time (the first time: a new one).
public static class KeptCode
{
    public static string Get(Defaults d)
    {
        if (d.String("pairingCode") is { Length: 4 } c && c.All(char.IsAsciiDigit)) return c;
        return Renew(d);
    }

    public static string Renew(Defaults d)
    {
        var c = LinkProtocol.NewCode();
        d.Set("pairingCode", c);
        return c;
    }
}

/// After a wrong code an address waits before its next try: the code stays the same for weeks, so nobody on the
/// network gets to run through all ten thousand.
public sealed class CodeBrake
{
    public const double Wait = 3.0;
    readonly Dictionary<string, double> _until = [];

    public bool Allows(string address, double now) { lock (_until) return now >= _until.GetValueOrDefault(address); }

    public void Wrong(string address, double now)
    {
        lock (_until)
        {
            foreach (var old in _until.Where(p => p.Value <= now).Select(p => p.Key).ToList()) _until.Remove(old);
            _until[address] = now + Wait;
        }
    }
}
