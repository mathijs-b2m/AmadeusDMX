// What's New: release-notes/whats-new.md (embedded in the kit), read for the window that shows what changed the
// first time the app starts after an update. Port of mac/Sources/AmadeusKit/WhatsNew.swift: the same rules.
namespace AmadeusKit;

public sealed class ReleaseNotes
{
    public sealed record Release(string Version, IReadOnlyList<string> Lines, IReadOnlyList<string> Spanish)
    {
        public bool IsUnreleased => Version == Unreleased;

        /// The lines in the app's language: the `### Español` ones in Spanish, when there are.
        public IReadOnlyList<string> LinesIn(string language) => language.StartsWith("es") && Spanish.Count > 0 ? Spanish : Lines;
    }

    public const string Unreleased = "Unreleased";
    public IReadOnlyList<Release> Releases { get; }

    public ReleaseNotes(IReadOnlyList<Release> releases) => Releases = releases;

    /// The `## version` parts of the file, in its order (newest first).
    public static ReleaseNotes Parse(string text)
    {
        var out_ = new List<Release>();
        string? version = null;
        List<string> lines = [], spanish = [];
        var inSpanish = false;
        void Close() { if (version is not null) out_.Add(new Release(version, lines, spanish)); }
        foreach (var raw in text.Split('\n'))
        {
            var line = raw.Trim();
            if (line.StartsWith("## "))
            {
                Close();
                version = line[3..].Trim();
                lines = []; spanish = []; inSpanish = false;
            }
            else if (line.StartsWith("### ")) inSpanish = line[4..].Trim() == "Español";
            else if (line.StartsWith("- ") && version is not null) (inSpanish ? spanish : lines).Add(line[2..]);
        }
        Close();
        return new ReleaseNotes(out_);
    }

    /// The app's own copy (embedded at build time; nil when the build had none).
    public static ReleaseNotes? Bundled()
    {
        using var stream = typeof(ReleaseNotes).Assembly.GetManifestResourceStream("AmadeusKit.whats-new.md");
        if (stream is null) return null;
        using var reader = new StreamReader(stream, System.Text.Encoding.UTF8);
        return Parse(reader.ReadToEnd());
    }

    // MARK: which

    /// What a person who last saw `seen` hasn't seen yet, up to the version that runs: the newest first.
    /// Nothing for a development build (its version has no part), nor `Unreleased`.
    public IReadOnlyList<Release> Unseen(string? seen, string current) =>
        Releases.Where(r => !r.IsUnreleased && Compare(r.Version, current) <= 0 && (seen is null || Compare(r.Version, seen) > 0)).ToList();

    /// For Help › What's New: the version that runs and the ones before it; a development build gets them all.
    public IReadOnlyList<Release> UpTo(string current) =>
        Releases.All(r => r.Version != current) ? Releases
            : Releases.Where(r => !r.IsUnreleased && Compare(r.Version, current) <= 0).ToList();

    /// Versions by their numbers ("1.10.0" after "1.9.3"); a pre-release ("1.2.0-beta.1") before its release.
    public static int Compare(string a, string b)
    {
        static (int[] Parts, bool Pre) Split(string v)
        {
            var dash = v.IndexOf('-');
            var core = dash < 0 ? v : v[..dash];
            return (core.Split('.').Select(p => int.TryParse(p, out var n) ? n : 0).ToArray(), dash >= 0);
        }
        var (x, xp) = Split(a);
        var (y, yp) = Split(b);
        for (var i = 0; i < Math.Max(x.Length, y.Length); i++)
        {
            int p = i < x.Length ? x[i] : 0, q = i < y.Length ? y[i] : 0;
            if (p != q) return p < q ? -1 : 1;
        }
        return xp == yp ? 0 : xp ? -1 : 1;
    }

    // MARK: the lines one system shows

    public enum Platform { Mac, Windows }

    /// The lines for `platform`: a line labelled for the other system left out, this system's label taken off.
    public static IReadOnlyList<string> LinesFor(IEnumerable<string> items, Platform platform)
    {
        var own = $"**{platform}:**";
        var other = $"**{(platform == Platform.Mac ? Platform.Windows : Platform.Mac)}:**";
        var out_ = new List<string>();
        foreach (var line in items)
        {
            if (line.StartsWith(other)) continue;
            if (!line.StartsWith(own)) { out_.Add(line); continue; }
            var rest = line[own.Length..].Trim();
            out_.Add(rest.Length == 0 ? rest : char.ToUpperInvariant(rest[0]) + rest[1..]);
        }
        return out_;
    }

    /// A line's text in pieces, bold or italic or plain (`**bold**`, `*italic*`), for runs of a TextBlock.
    public static IReadOnlyList<(string Text, bool Bold, bool Italic)> Pieces(string line)
    {
        var out_ = new List<(string, bool, bool)>();
        var i = 0;
        var plain = new System.Text.StringBuilder();
        void Flush() { if (plain.Length > 0) { out_.Add((plain.ToString(), false, false)); plain.Clear(); } }
        while (i < line.Length)
        {
            var bold = line.AsSpan(i).StartsWith("**");
            var mark = bold ? "**" : "*";
            if (line[i] == '*' && line.IndexOf(mark, i + mark.Length, StringComparison.Ordinal) is var end and > 0 && end > i + mark.Length)
            {
                Flush();
                out_.Add((line[(i + mark.Length)..end], bold, !bold));
                i = end + mark.Length;
            }
            else plain.Append(line[i++]);
        }
        Flush();
        return out_;
    }
}

/// When the window comes up by itself: once per update, never on a first start (nothing changed for a new user).
public static class WhatsNewLaunch
{
    public const string SeenKey = "whatsNewSeen";

    /// The releases to show now (newest first), and remembers the version as seen. `isNewUser`: the app never ran
    /// here before. Someone who never saw the window (updated from before it existed) gets this version's part only.
    /// Development builds (0.x, pre-releases) are never remembered: the release after one is still news.
    /// `-whatsNew YES` shows the version that runs whatever was seen (screenshots, testing).
    public static IReadOnlyList<ReleaseNotes.Release> ReleasesToShow(ReleaseNotes notes, string version, Defaults defaults,
                                                                     bool isNewUser, ReleaseNotes.Platform platform = ReleaseNotes.Platform.Windows)
    {
        if (defaults.Bool("whatsNew")) return notes.UpTo(version).Take(1).ToList();
        var seen = defaults.String(SeenKey);
        if (!version.Contains('-') && !version.StartsWith("0.")) defaults.Set(SeenKey, version);
        if (seen is null && isNewUser) return [];
        return notes.Unseen(seen, version)
            .Where(r => seen is not null || r.Version == version)
            .Where(r => ReleaseNotes.LinesFor(r.Lines, platform).Count > 0)
            .ToList();
    }
}
