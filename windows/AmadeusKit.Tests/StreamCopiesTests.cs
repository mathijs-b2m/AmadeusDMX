// Link's own copies of streamed tracks, with a pretend yt-dlp (nothing is downloaded): the Mac's StreamCopiesTests.swift.
using System.Globalization;
using System.Net;
using System.Net.Http;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json.Nodes;

using AmadeusKit.DJ;
using Xunit;

namespace AmadeusKit.Tests;

public sealed class StreamCopiesTests : IDisposable
{
    static readonly StreamedTrack Isla = new("spotify", "3GCDeC", "La Isla Respira", "Fimiani", "DEBY41201082", 183.2);
    const string Results = """
        {"entries":[{"id":"aaaaaaaaaaa","title":"La Isla Respira (Slowed)","duration":183,"channel":"x"},
        {"id":"bbbbbbbbbbb","title":"La Isla Respira","duration":184,"channel":"Fimiani"},
        {"id":"ccccccccccc","title":"La Isla Respira","duration":184,"channel":"Fimiani - Topic"},{"id":"../../../etc","title":"La Isla Respira","duration":183}]}
        """;

    readonly string _dir = Directory.CreateTempSubdirectory("copies").FullName;
    readonly List<IReadOnlyList<string>> _calls = [];

    public void Dispose() => Directory.Delete(_dir, true);

    /// A yt-dlp that knows these results; a "download" is a file that holds its length.
    StreamCopies Pretend(string results, Dictionary<string, double>? lengths = null, string? error = null, string[]? others = null) =>
        new(Path.Combine(_dir, "own"), others ?? [], 0,
            f => double.TryParse(File.ReadAllText(f), NumberStyles.Float, CultureInfo.InvariantCulture, out var l) ? l : null,
            a =>
            {
                lock (_calls) _calls.Add(a);
                if (error is not null) throw new CopyException(error);
                if (a.Contains("-J")) return Encoding.UTF8.GetBytes(results);
                var to = a[a.ToList().IndexOf("-o") + 1].Replace("%%", "%");
                File.WriteAllText(to, (lengths?.GetValueOrDefault(a[^1][^11..]) ?? 0).ToString(CultureInfo.InvariantCulture));
                return [];
            });

    static async Task<StreamCopies.State> Settle(StreamCopies c, StreamedTrack s)
    {
        for (var i = 0; i < 300; i++)
        {
            var st = c.StateOf(s);
            if (st.Stage is not (StreamCopies.Stage.Waiting or StreamCopies.Stage.Running)) return st;
            await Task.Delay(10);
        }
        return c.StateOf(s);
    }

    [Fact]
    public async Task ACopyIsTheSameRecording()
    {
        var c = Pretend(Results, new() { ["ccccccccccc"] = 190, ["bbbbbbbbbbb"] = 183.25 });  // the first turns out to be another version
        var st = await Settle(c, Isla);
        Assert.Equal((StreamCopies.Stage.Done, "Fimiani - La Isla Respira [spotify-3GCDeC].m4a"), (st.Stage, Path.GetFileName(st.File)));
        Assert.Equal(3, _calls.Count);
        Assert.Equal("ytsearch8:DEBY41201082", _calls[0][^1]);
        Assert.EndsWith("ccccccccccc", _calls[1][^1]);
        Assert.Equal(2, Directory.GetFiles(Path.Combine(_dir, "own")).Length);  // the copy and its .json: no leftovers
        Assert.Equal(st, await Settle(Pretend(""), Isla));
        Assert.Equal(3, _calls.Count);  // kept: never fetched twice
    }

    [Fact]
    public async Task ACopyFoundByTitlePlaysOnWhileTheExactOneIsLookedFor()
    {
        var c = Pretend(Results, new() { ["ccccccccccc"] = 183.2 });
        var guess = await Settle(c, StreamedTrack.Guessed(Isla.Title, Isla.Artist, 183));
        Assert.Equal(StreamCopies.Stage.Done, guess.Stage);
        Assert.Equal(guess, c.StateOf(Isla));  // never a moment without a file
        Assert.Null(c.Cached(Isla with { Length = 150 }));  // another version
    }

    [Fact]
    public async Task ThePlayingTrackGoesFirst()
    {
        using var gate = new ManualResetEventSlim();
        List<string> asked = [];
        var c = new StreamCopies(Path.Combine(_dir, "own"), [], 0, _ => null, a =>
        {
            lock (asked) asked.Add(a[^1]);
            gate.Wait(5000);
            return """{"entries":[]}"""u8.ToArray();
        });
        static StreamedTrack Track(string id) => new("spotify", id, id, "", $"isrc-{id}", 100);
        StreamedTrack[] loaded = [Track("one"), Track("two")];
        var playing = Track("three");
        foreach (var s in loaded) c.StateOf(s);
        int Asked() { lock (asked) return asked.Count; }
        for (var i = 0; i < 1000 && Asked() == 0; i++) await Task.Delay(5);  // its first request is under way
        Assert.Equal(StreamCopies.Stage.Waiting, c.StateOf(playing, playing: true).Stage);
        gate.Set();
        for (var i = 0; i < 300 && c.StateOf(playing, playing: true).Stage != StreamCopies.Stage.Failed; i++) await Task.Delay(10);
        foreach (var s in loaded) Assert.Equal(StreamCopies.Stage.Failed, (await Settle(c, s)).Stage);  // back in the queue, not forgotten
        Assert.Equal(["ytsearch8:isrc-one", "ytsearch8:isrc-three"], asked.Take(2));  // it gave way at its next request
    }

    [Fact]
    public async Task FailuresAreSaid()
    {
        var none = Pretend("""{"entries":[]}""");
        Assert.Equal(StreamCopies.Stage.Failed, (await Settle(none, Isla)).Stage);
        Assert.Contains("No copy found of Fimiani – La Isla Respira", none.Note);
        var off = Pretend("", error: "ERROR: getaddrinfo failed");
        Assert.Equal(StreamCopies.Stage.Offline, (await Settle(off, Isla)).Stage);
        Assert.Contains("internet", off.Note);
    }

    [Fact]
    public async Task APacketCarriesTheCopyAsAFile()
    {
        var c = Pretend(Results, new() { ["ccccccccccc"] = 183.2 });
        var packet = Packet.Make("djay Pro", [new DeckReading { Deck = 2, Length = 183.2, Play = true, Title = Isla.Title, Artist = Isla.Artist, Stream = Isla }], 5, 5);
        JsonNode First(byte[] p) => JsonNode.Parse(p)!["decks"]![0]!;
        Assert.Equal("running", (string?)First(c.Fill(packet))["stream"]!["copy"]);
        await Settle(c, Isla);
        var sent = First(c.Fill(packet));
        Assert.EndsWith("[spotify-3GCDeC].m4a", (string?)sent["file"]);
        Assert.Null(sent["stream"]);
        Assert.Equal(Isla.Title, (string?)sent["title"]);
        var plain = """{"decks":[{"deck":1,"file":"/x.mp3"}]}"""u8.ToArray();
        Assert.Same(plain, c.Fill(plain));
    }

    sealed class Served(byte[] body) : HttpMessageHandler
    {
        protected override Task<HttpResponseMessage> SendAsync(HttpRequestMessage r, CancellationToken ct) =>
            Task.FromResult(new HttpResponseMessage(HttpStatusCode.OK) { Content = new ByteArrayContent(body) });
    }

    [Fact]
    public async Task YtDlpIsOnlyUsedWhenItsChecksumIsRight()
    {
        var program = "a program"u8.ToArray();
        using var http = new HttpClient(new Served(program));
        var to = Path.Combine(_dir, "bin", "yt-dlp.exe");
        await Assert.ThrowsAsync<CopyException>(() => YtDlp.Install(http, sha256: "00", to: to));
        Assert.False(File.Exists(to));
        await YtDlp.Install(http, sha256: Convert.ToHexStringLower(SHA256.HashData(program)), to: to);
        Assert.Equal(program, File.ReadAllBytes(to));
    }

    [Fact]
    public void LinkKeepsItsCodeAndAWrongOneWaits()
    {
        var d = new Defaults(null, []);
        var code = KeptCode.Get(d);
        Assert.Equal(4, code.Length);
        Assert.Equal(code, KeptCode.Get(d));
        Assert.Equal(KeptCode.Renew(d), KeptCode.Get(d));
        var b = new CodeBrake();
        b.Wrong("a", 10);
        Assert.False(b.Allows("a", 12));
        Assert.True(b.Allows("b", 12) && b.Allows("a", 13));
    }
}
