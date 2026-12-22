// Copies of the tracks the DJ software streams (Spotify), fetched on the DJ laptop and sent to the lighting computer
// like any other file: it then needs no yt-dlp, no internet and no setting of its own. A port of the Fetcher in
// amadeus/show/sources/streamed.py: the same search, the same choice, the same file names, so copies Amadeus DMX
// already has on this laptop are used too. mac/Sources/AmadeusLink/DJ/StreamCopies.swift is the same: change them together.
//
// Off until the DJ switches it on (LinkWindow says what it means). yt-dlp itself isn't part of Link: YtDlp fetches the
// project's own program then, one fixed version, and only runs it when its checksum is right.
using System.Diagnostics;
using System.Net.Http;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;

namespace AmadeusKit.DJ;

/// What yt-dlp says went wrong.
public sealed class CopyException(string message) : Exception(message);

public sealed class StreamCopies : IDisposable
{
    /// This track's fetch stops for one that is playing: it goes back in the queue.
    sealed class GiveWayException : Exception;

    const double Match = 1.0;     // the copy's length vs the stream's: further off is another version (edit, intro, …)
    const double Exact = 0.1;     // this close: the same master
    const double Gap = 3.0;       // at least this long between two requests to YouTube
    const double Wanted = 10.0;   // a queued track no deck has asked for in this long is skipped
    const double Retry = 30.0;    // a fetch that failed for want of a connection: tried again this much later
    const int Downloads = 2;      // at most this many candidates per track
    static readonly HashSet<string> Shunned =
        ["live", "cover", "karaoke", "instrumental", "acapella", "slowed", "sped", "nightcore", "reverb",
         "8d", "loop", "hour", "1hour", "mashup", "reaction", "tutorial", "lyrics", "lyric"];

    public enum Stage { Waiting, Running, Done, Failed, Offline }
    public readonly record struct State(Stage Stage, string File = "", double Until = 0);
    public sealed record Hit(string Id, string Title, double Length, string Channel);

    readonly string _folder;
    readonly IReadOnlyList<string> _others;
    readonly double _pause;
    readonly Func<string, double?> _lengthOf;
    readonly Func<IReadOnlyList<string>, byte[]> _run;
    readonly Lock _lock = new();
    readonly Dictionary<string, State> _states = [];
    readonly Dictionary<string, double> _asked = [];
    readonly Dictionary<string, double> _heard = [];  // when a deck last played it, audibly
    readonly List<StreamedTrack> _waiting = [];
    readonly Dictionary<string, string> _names = [];
    Task _tail = Task.CompletedTask;  // one track at a time
    double _last = -1e9;              // when YouTube was last asked anything (the worker's)
    volatile bool _stopped;

    /// `run`: runs yt-dlp with these arguments and gives what it prints, or throws a CopyException (tests: a pretend one).
    public StreamCopies(string? folder = null, IReadOnlyList<string>? others = null, double pause = Gap,
                        Func<string, double?>? lengthOf = null, Func<IReadOnlyList<string>, byte[]>? run = null)
    {
        _folder = folder ?? Path.Combine(Home, "copies");
        _others = others ?? EngineFolders();
        _pause = pause;
        _lengthOf = lengthOf ?? (f => Resolver.LengthOf(f));
        _run = run ?? (a => YtDlp.Run(a));
    }

    /// %LOCALAPPDATA%\Amadeus Link: Link's own data.
    public static string Home => Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Amadeus Link");

    /// Where Amadeus DMX keeps its copies, when it runs on this laptop too (only read).
    static List<string> EngineFolders()
    {
        List<string> roots = [Workspace.DefaultDataFolder];
        if (AppSettings.EngineRoot is { } root) roots.Add(root);
        return [.. roots.Select(r => Path.Combine(r, ".cache", "streamed"))];
    }

    public void Dispose() => _stopped = true;

    public static string Key(StreamedTrack s) => $"{s.Service}-{s.Id}";

    static StreamedTrack GuessOf(StreamedTrack s) => StreamedTrack.Guessed(s.Title, s.Artist, s.Length);

    /// Where a streamed track's copy stands; asking is what queues it, one that is `playing` before the others. Never
    /// waits: called with every packet.
    public State StateOf(StreamedTrack s, bool playing = false)
    {
        var key = Key(s);
        var now = Clock.Monotonic();
        lock (_lock)
        {
            _asked[key] = now;
            _heard[key] = playing ? now : -1e9;
            if (!_states.TryGetValue(key, out var known) || (known.Stage == Stage.Offline && now >= known.Until))
            {
                _states[key] = known = new State(Stage.Waiting);
                _names[key] = s.Artist.Length == 0 ? s.Title : $"{s.Artist} – {s.Title}";
                Enqueue(s);
            }
            // the DJ software's library just learnt which recording this is: the copy found by title plays on meanwhile
            if (known.Stage is Stage.Waiting or Stage.Running && !s.Guess
                && _states.TryGetValue(Key(GuessOf(s)), out var guess) && guess.Stage == Stage.Done) return guess;
            return known;
        }
    }

    /// What is going on, for Link's window ("" when there's nothing to say).
    public string Note
    {
        get
        {
            var now = Clock.Monotonic();
            lock (_lock)
            {
                string Named(params Stage[] stages) => string.Join(", ", _states
                    .Where(p => stages.Contains(p.Value.Stage) && now - _asked.GetValueOrDefault(p.Key, -1e9) < 2)
                    .Select(p => _names[p.Key]).Order(StringComparer.Ordinal));
                if (Named(Stage.Offline) is { Length: > 0 } off) return $"No internet connection? No copy yet of {off}. Trying again by itself.";
                if (Named(Stage.Failed) is { Length: > 0 } none) return $"No copy found of {none}.";
                return Named(Stage.Waiting, Stage.Running) is { Length: > 0 } busy ? $"Fetching a copy of {busy} …" : "";
            }
        }
    }

    // MARK: a packet's decks

    /// The packet with its streamed decks' copies as their files: to the lighting computer a track like any other.
    /// Until a copy is here the deck says that it is on its way ("copy"), so the lighting computer doesn't look too;
    /// when there is none, the deck stays as it was, and the lighting computer may still find one.
    public byte[] Fill(byte[] packet)
    {
        if (packet.AsSpan().IndexOf("\"stream\""u8) < 0) return packet;
        try
        {
            if (JsonNode.Parse(packet) is not JsonObject obj || obj["decks"] is not JsonArray decks) return packet;
            foreach (var d in decks.OfType<JsonObject>())
            {
                if (Str(d["file"]).Length > 0 || d["stream"] is not JsonObject st || Str(st["id"]) is not { Length: > 0 } id
                    || Str(d["title"]) is not { Length: > 0 } title) continue;
                var service = Str(st["service"]);
                var length = d["len"] is JsonValue v && v.TryGetValue(out double l) ? l : 0;
                var state = StateOf(new StreamedTrack(service.Length == 0 ? "spotify" : service, id, title, Str(d["artist"]), Str(st["isrc"]), length),
                                    playing: Number(d["play"], 0) != 0 && Number(d["vol"], 1) > 0.01);
                if (state.Stage == Stage.Done)
                {
                    d["file"] = state.File;
                    d.Remove("stream");
                }
                else if (state.Stage is Stage.Waiting or Stage.Running) st["copy"] = "running";
            }
            return Encoding.UTF8.GetBytes(obj.ToJsonString());
        }
        catch (JsonException) { return packet; }
    }

    static double Number(JsonNode? n, double missing) => n?.GetValueKind() switch
    {
        JsonValueKind.Number => n.GetValue<JsonElement>().GetDouble(),
        JsonValueKind.True => 1,
        JsonValueKind.False => 0,
        _ => missing,
    };

    static string Str(JsonNode? n) => n is JsonValue v && v.TryGetValue(out string? s) ? s ?? "" : "";

    // MARK: finding and fetching (one at a time)

    /// In the queue (with the lock held): one turn each, for whichever track is first by then.
    void Enqueue(StreamedTrack s)
    {
        _waiting.Add(s);
        _tail = _tail.ContinueWith(_ => Work(), CancellationToken.None, TaskContinuationOptions.LongRunning, TaskScheduler.Default);
    }

    /// Is a deck playing it now? (With the lock held.)
    bool Plays(StreamedTrack s) => Clock.Monotonic() - _heard.GetValueOrDefault(Key(s), -1e9) < 2;

    void Work()
    {
        StreamedTrack s;
        string key;
        lock (_lock)
        {
            if (_waiting.Count == 0) return;
            var at = Math.Max(0, _waiting.FindIndex(Plays));
            s = _waiting[at];
            _waiting.RemoveAt(at);
            key = Key(s);
            if (_stopped || Clock.Monotonic() - _asked.GetValueOrDefault(key, -1e9) > Wanted)
            {
                _states.Remove(key);  // no longer on a deck
                return;
            }
            _states[key] = new State(Stage.Running);
        }
        var end = new State(Stage.Failed);
        try { end = new State(Stage.Done, Cached(s) ?? Fetch(s)); }
        catch (GiveWayException)
        {
            lock (_lock)
            {
                _states[key] = new State(Stage.Waiting);
                Enqueue(s);
            }
            return;
        }
        catch (Exception e) when (e is CopyException or IOException or UnauthorizedAccessException or System.ComponentModel.Win32Exception or JsonException)
        {
            if (IsOffline(e.Message)) end = new State(Stage.Offline, Until: Clock.Monotonic() + Retry);
        }
        lock (_lock) _states[key] = end;
    }

    public static string Stem(StreamedTrack s)
    {
        var name = s.Artist.Length == 0 ? s.Title : $"{s.Artist} - {s.Title}";
        var safe = new string([.. name.Select(c => c < 32 || "/\\:*?\"<>|".Contains(c) ? '_' : c)]);
        return $"{(safe.Length > 120 ? safe[..120] : safe)} [{Key(s)}]";
    }

    /// A copy already on this laptop: this very stream's, else the one fetched by its title before the DJ software's
    /// library knew it, when that is the same recording (its length). M4A only: any lighting computer reads it.
    public string? Cached(StreamedTrack s)
    {
        foreach (var wanted in s.Guess ? [s] : new[] { s, GuessOf(s) })
            foreach (var dir in _others.Prepend(_folder).Where(Directory.Exists))
                foreach (var f in Directory.EnumerateFiles(dir, "*.m4a").Where(f => f.EndsWith($"[{Key(wanted)}].m4a", StringComparison.Ordinal)))
                    if (s.Length <= 0 || (KeptLength(f) ?? _lengthOf(f)) is not { } l || Math.Abs(l - s.Length) <= Slack(s)) return f;
        return null;
    }

    static double? KeptLength(string file)
    {
        try { return JsonNode.Parse(File.ReadAllBytes(Path.ChangeExtension(file, ".json")))?["length"] is JsonValue v && v.TryGetValue(out double l) ? l : null; }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or JsonException or InvalidOperationException) { return null; }
    }

    /// How far a copy's length may be off: more for a guess, whose length may come from the deck's clock.
    static double Slack(StreamedTrack s) => Match + (s.Guess ? 1 : 0);

    /// At most one request to YouTube every Gap; none for `s` when a playing track waits for its copy.
    void Polite(StreamedTrack s)
    {
        Pause(_last + _pause - Clock.Monotonic());
        lock (_lock)
            if (!Plays(s) && _waiting.Any(Plays)) throw new GiveWayException();
        _last = Clock.Monotonic();
    }

    static void Pause(double seconds) { if (seconds > 0) Thread.Sleep(TimeSpan.FromSeconds(seconds)); }

    string Fetch(StreamedTrack s)
    {
        var hits = Search(s);
        if (hits.Count == 0) throw new CopyException("no recording of the same length found");
        Directory.CreateDirectory(_folder);
        (double Off, string File, Hit Hit, double Length)? best = null;
        foreach (var hit in hits.Take(Downloads))
        {
            string? got;
            try { got = Download(s, hit); }
            catch when (best is not null)
            {
                File.Delete(best.Value.File);
                throw;
            }
            if (got is not { } f) continue;
            var length = _lengthOf(f) ?? hit.Length;
            var off = s.Length > 0 ? Math.Abs(length - s.Length) : 0;
            if (off <= Slack(s) && (best is null || off < best.Value.Off))
            {
                if (best is { } b) File.Delete(b.File);
                best = (off, f, hit, length);
            }
            else File.Delete(f);  // another version after all
            if (best is { } x && x.Off <= (s.Guess ? Match : Exact)) break;
        }
        if (best is not { } keep) throw new CopyException("no download of the same length");
        var to = Path.Combine(_folder, Stem(s) + ".m4a");
        File.Move(keep.File, to, overwrite: true);
        File.WriteAllBytes(Path.ChangeExtension(to, ".json"), JsonSerializer.SerializeToUtf8Bytes(
            new Dictionary<string, object> { ["youtube"] = keep.Hit.Id, ["channel"] = keep.Hit.Channel, ["length"] = keep.Length }));
        return to;
    }

    List<Hit> Search(StreamedTrack s)
    {
        Dictionary<string, (double Score, Hit Hit)> found = [];
        var first = s.Artist.Split(',')[0];
        List<string> queries = [$"{first} {s.Title}", $"{s.Artist} {s.Title} audio"];
        if (s.Isrc.Length > 0) queries.Insert(0, s.Isrc);
        foreach (var query in queries)
        {
            Polite(s);
            foreach (var hit in Hits(_run(["--ignore-config", "--no-warnings", "--flat-playlist", "-J", $"ytsearch8:{query}"])))
            {
                if (Score(s, hit) is not { } sc) continue;
                if (query == s.Isrc) sc += 2;  // found by the recording's own code
                if (!found.TryGetValue(hit.Id, out var had) || sc > had.Score) found[hit.Id] = (sc, hit);
            }
            if (found.Values.Any(f => f.Score >= 2)) break;  // the label's upload, or an ISRC hit
        }
        return [.. found.Values.OrderByDescending(f => f.Score).Select(f => f.Hit)];
    }

    /// yt-dlp's search results. An id that isn't one of YouTube's is left out: it goes into a file name and an address.
    public static List<Hit> Hits(byte[] json)
    {
        if (JsonNode.Parse(json)?["entries"] is not JsonArray entries) return [];
        return [.. entries.OfType<JsonObject>()
            .Where(e => Str(e["id"]) is { Length: 11 } id && id.All(c => char.IsAsciiLetterOrDigit(c) || c is '-' or '_'))
            .Select(e => new Hit(Str(e["id"]), Str(e["title"]), e["duration"] is JsonValue v && v.TryGetValue(out double l) ? l : 0,
                                 Str(e["channel"]) is { Length: > 0 } c ? c : Str(e["uploader"])))];
    }

    /// How likely a search result is the streamed recording itself; null: it isn't (wrong length, or a version).
    public static double? Score(StreamedTrack s, Hit hit)
    {
        if (hit.Length <= 0 || (s.Length > 0 && Math.Abs(hit.Length - s.Length) > Slack(s) + 1)) return null;
        var title = Resolver.Words(hit.Title).ToHashSet();
        var want = Resolver.Words(s.Title).ToHashSet();
        var both = want.Count(title.Contains);
        if (want.Count > 0 && both < Math.Max(1, want.Count / 2)) return null;
        if (title.Except(want).Except(Resolver.Words(s.Artist)).Any(Shunned.Contains)) return null;
        var sc = both / (double)Math.Max(1, want.Count);
        if (hit.Channel.EndsWith(" - Topic", StringComparison.Ordinal)) sc += 1;  // the label's own upload: the master itself
        if (Resolver.Words(s.Artist.Split(',')[0]).Intersect(Resolver.Words(hit.Channel)).Any()) sc += 0.5;
        return s.Length > 0 ? sc - Math.Abs(hit.Length - s.Length) / 10 : sc;
    }

    string? Download(StreamedTrack s, Hit hit)
    {
        var f = Path.Combine(_folder, $"{hit.Id}.part.m4a");
        foreach (var wait in new double?[] { 2, 5, null })  // YouTube refuses a download now and then (403): again, a bit later
        {
            Polite(s);
            File.Delete(f);
            try
            {
                _run(["--ignore-config", "--no-warnings", "--no-playlist", "--no-progress", "--quiet", "-f", "bestaudio[ext=m4a]",
                      "-o", f.Replace("%", "%%"), $"https://www.youtube.com/watch?v={hit.Id}"]);
                if (File.Exists(f)) return f;
            }
            catch (CopyException e) when (!IsOffline(e.Message)) { }  // no connection: the next won't come either
            if (wait is { } w) Pause(Math.Min(w, _pause));
        }
        return null;
    }

    public static bool IsOffline(string why) =>
        new[] { "nodename nor servname", "name or service not known", "getaddrinfo", "network is unreachable", "no route to host", "timed out",
                "connection refused", "actively refused", "temporary failure in name resolution", "unreachable network", "unreachable host",
                "internet connection" }.Any(t => why.Contains(t, StringComparison.OrdinalIgnoreCase));
}

/// The yt-dlp project's own program: fetched once, when the DJ switches copies on.
public static class YtDlp
{
    public const string Version = "2026.12.12";
    public const string Source = $"https://github.com/yt-dlp/yt-dlp/releases/download/{Version}/yt-dlp.exe";
    public const string Sha256 = "4ecf269cf8d492df9a1e5c8b52658a2b531bb18cb7739045229707fa3d8c76b6";
    public static string FilePath => Path.Combine(StreamCopies.Home, $"yt-dlp-{Version}.exe");

    public static bool Installed => File.Exists(FilePath);

    /// Downloads it, checks it, and only then puts it where it is run from.
    public static async Task Install(HttpClient? client = null, string source = Source, string sha256 = Sha256, string? to = null)
    {
        to ??= FilePath;
        using var own = client is null ? new HttpClient { Timeout = TimeSpan.FromMinutes(10) } : null;
        byte[] program;
        try { program = await (client ?? own!).GetByteArrayAsync(source).ConfigureAwait(false); }
        catch (Exception e) when (e is HttpRequestException or TaskCanceledException) { throw new CopyException($"yt-dlp couldn't be downloaded ({e.Message})."); }
        if (Convert.ToHexStringLower(SHA256.HashData(program)) != sha256) throw new CopyException("The yt-dlp download wasn't what it should be, so it isn't used.");
        Directory.CreateDirectory(Path.GetDirectoryName(to)!);
        await File.WriteAllBytesAsync(to + ".part", program).ConfigureAwait(false);
        File.Move(to + ".part", to, overwrite: true);
    }

    public static byte[] Run(IReadOnlyList<string> arguments, string? program = null, double timeout = 120)
    {
        var info = new ProcessStartInfo(program ?? FilePath)
        {
            RedirectStandardInput = true, RedirectStandardOutput = true, RedirectStandardError = true, UseShellExecute = false, CreateNoWindow = true,
        };
        foreach (var a in arguments) info.ArgumentList.Add(a);
        using var p = Process.Start(info) ?? throw new CopyException("yt-dlp didn't start");
        p.StandardInput.Close();
        using var printed = new MemoryStream();
        var output = p.StandardOutput.BaseStream.CopyToAsync(printed);
        var said = p.StandardError.ReadToEndAsync();
        if (!p.WaitForExit(TimeSpan.FromSeconds(timeout)))
        {
            p.Kill(entireProcessTree: true);
            throw new CopyException("yt-dlp timed out");
        }
        Task.WaitAll(output, said);
        return p.ExitCode == 0 ? printed.ToArray() : throw new CopyException(said.Result);
    }
}
