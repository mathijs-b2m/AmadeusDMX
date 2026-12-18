// The genre's artwork behind the track card: artwork/genres/<genre>/*.jpg (copied beside the app by its project,
// added with tools/artwork.py). A genre holds any number of pictures; a track always gets the same one of them.
// Port of mac/Sources/AmadeusKit/GenreArt.swift: the same picks.
namespace AmadeusKit;

public static class GenreArt
{
    static readonly string[] Kinds = [".jpg", ".jpeg", ".png"];

    /// The artwork folder beside the app (null in a build without it).
    public static string? Folder(string? baseDir = null)
    {
        var dir = Path.Combine(baseDir ?? AppContext.BaseDirectory, "artwork");
        return Directory.Exists(dir) ? dir : null;
    }

    /// The deck whose track the card shows: the one playing, the loudest of those playing (null: none plays).
    public static DeckInfo? Active(IEnumerable<DeckInfo> decks) =>
        decks.Where(d => d.Play).Aggregate((DeckInfo?)null, (best, d) => best is null || d.Vol > best.Vol ? d : best);

    /// The deck the banner shows: the one playing (the loudest of those), else the one it showed last while that is
    /// still loaded (paused between tracks), else the loudest loaded one (null: no deck has a track).
    public static DeckInfo? Shown(IReadOnlyList<DeckInfo> decks, int? last)
    {
        if (Active(decks) is { } d) return d;
        var loaded = decks.Where(x => x.Track.Length > 0).ToList();
        return loaded.FirstOrDefault(x => x.Deck == last) ?? loaded.OrderByDescending(x => x.Vol).FirstOrDefault();
    }

    /// The picture for `track` among a genre's (sorted by name), the same every time: picked by the title's hash.
    public static string? Pick(IEnumerable<string> pictures, string track)
    {
        var sorted = pictures.OrderBy(p => Path.GetFileName(p), StringComparer.Ordinal).ToList();
        return sorted.Count == 0 ? null : sorted[(int)(Fnv1a(track) % (uint)sorted.Count)];
    }

    /// A genre's pictures in `folder`.
    public static IReadOnlyList<string> Pictures(string genre, string folder)
    {
        var dir = Path.Combine(folder, "genres", genre);
        return Directory.Exists(dir)
            ? [.. Directory.EnumerateFiles(dir).Where(f => Kinds.Contains(Path.GetExtension(f).ToLowerInvariant()))]
            : [];
    }

    /// The picture behind the card for this track (null: its genre has none).
    public static string? Picture(string? genre, string track, string? folder) =>
        string.IsNullOrEmpty(genre) || folder is null ? null : Pick(Pictures(genre, folder), track);

    /// "Artist - Title" as its two lines for the banner (a hyphen, en or em dash between spaces; none: the whole
    /// name is the title).
    public static (string Artist, string Title) TitleParts(string track)
    {
        var i = new[] { " - ", " – ", " — " }.Select(d => track.IndexOf(d, StringComparison.Ordinal)).Where(x => x >= 0).DefaultIfEmpty(-1).Min();
        return i < 0 ? ("", track) : (track[..i], track[(i + 3)..]);
    }

    /// Every preparation step done (or not needed): the card folds the chips into one mark.
    public static bool Ready(IEnumerable<string?> states)
    {
        var all = states.ToList();
        return all.Count > 0 && all.All(s => s is "done" or "n/a");
    }

    /// The genre as the banner writes it, large: "Hip-Hop", "R&B", "Drum & Bass"; the rest with a capital (in the
    /// app's language where a genre has a name of its own there: Latina, Clásica).
    public static string Title(string genre) => genre switch
    {
        "hiphop" => "Hip-Hop",
        "rnb" => "R&B",
        "dnb" => "Drum & Bass",
        "edm" => "EDM",
        "latin" => Strings.L("Latin"),
        "classical" => Strings.L("Classical"),
        "cinematic" => Strings.L("Cinematic"),
        "" => "",
        _ => char.ToUpperInvariant(genre[0]) + genre[1..],
    };

    /// FNV-1a over the title's UTF-8: the same number as on the Mac.
    public static uint Fnv1a(string text)
    {
        uint h = 2166136261;
        foreach (var b in System.Text.Encoding.UTF8.GetBytes(text)) h = unchecked((h ^ b) * 16777619);
        return h;
    }
}
