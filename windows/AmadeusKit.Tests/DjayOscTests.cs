// djay Pro 6's OSC output in Amadeus Link, against tests/test_djay_osc.py and the Mac's DjayOscTests.swift.
using System.Buffers.Binary;
using System.Net;
using System.Net.Sockets;
using AmadeusKit.DJ;
using Xunit;

namespace AmadeusKit.Tests;

public class DjayOscTests
{
    static byte[] Be(int v) { var b = new byte[4]; BinaryPrimitives.WriteInt32BigEndian(b, v); return b; }

    static byte[] Message(string address, object arg)
    {
        var body = new byte[4];
        if (arg is not string) BinaryPrimitives.WriteSingleBigEndian(body, Convert.ToSingle(arg));
        return [.. DjayOsc.Padded(address), .. DjayOsc.Padded(arg is string ? ",s" : ",f"), .. arg is string s ? DjayOsc.Padded(s) : body];
    }

    [Fact]
    public void MessagesParse()
    {
        byte[] inner = Message("/djay/mixer/crossfader", 0.25), title = Message("/djay/turntable2/song/title", "MATADORA");
        byte[] bundle = [.. DjayOsc.Padded("#bundle"), .. new byte[8], .. Be(inner.Length), .. inner, .. Be(title.Length), .. title];
        var two = DjayOsc.Parse(bundle);
        Assert.Equal(["/djay/mixer/crossfader", "/djay/turntable2/song/title"], two.Select(m => m.Address));
        Assert.Equal(0.25, two[0].Args[0]);
        Assert.Equal("MATADORA", two[1].Args[0]);
        Assert.Empty(DjayOsc.Parse([0xFF, 0x20, 0x67]));
        for (var n = 0; n < bundle.Length; n++) DjayOsc.Parse(bundle.AsSpan(0, n));  // cut off anywhere: never an exception
        Assert.Equal((3, "lineFader"), DjayOsc.Deck("/djay/mixer/turntable3/lineFader"));
        Assert.Null(DjayOsc.Deck("/djay/mixer/crossfader"));
    }

    [Theory]
    [InlineData(@"Beyonc\303\251", "Beyoncé")]
    [InlineData(@"Beyonc\351", "Beyoncé")]
    [InlineData(@"caf\289", "caf\u0121")]
    [InlineData(@"\u015e\u0131mar\u0131k", "Şımarık")]
    [InlineData(@"party \ud83c\udf89", "party 🎉")]
    [InlineData(@"a\b", @"a\b")]
    public void TextEscapes(string sent, string shown) => Assert.Equal(shown, DjayOsc.Text(sent));

    [Fact]
    public void ClockTakesTheLeastLateMessage()
    {
        var c = new OscClock();
        for (var i = 0; i < 200; i++) c.Add(10 + i * 0.02, i * 0.02 + i * 7 % 16 / 1000.0);  // 0..15 ms late
        Assert.Equal(14, c.At(4, true), 0.004);
        c.Add(60, 4.1);  // a seek
        Assert.Equal(60, c.At(4.1, true), 1e-9);
        Assert.Equal(60, c.At(9, false));
    }

    [Fact]
    public void ADeckBecomesAReading()
    {
        var osc = new DjayOsc(listen: false);
        var t = 0.0;
        void Send(string what, object v) => osc.Handle("/djay/" + what, [v is string ? v : Convert.ToDouble(v)], t);
        for (var i = 0; i < 10; i++) { t = i * 0.02; Send("turntable1/playback/time", 30 + t); }
        Assert.True(Assert.Single(osc.Tracks()).Unnamed);  // mid-set: only its position is known
        Assert.Empty(osc.Readings(new Dictionary<int, OscTrack>(), t));
        Send("turntable1/song/loaded", 0);
        Assert.Empty(osc.Tracks());
        Send("turntable1/song/title", "Lose My Mind");
        Send("turntable1/song/artist", "Brennan Heart");
        Send("turntable1/song/duration", 183.2);
        Send("turntable1/song/bpm", 150);
        Send("turntable1/song/loaded", 1);
        Send("turntable1/playback/bpm", 147);
        Send("turntable1/playback/playing", 1);
        Send("mixer/turntable1/lineFader", 0.5);
        Send("mixer/crossfader", 0.75);
        var r = Assert.Single(osc.Readings(new Dictionary<int, OscTrack> { [1] = new("Lose My Mind", "Brennan Heart", "/a.mp3") }, t));
        Assert.True(r is { File: "/a.mp3", Play: true, Length: 183.2, Bpm: 147, Bpm0: 150 });
        Assert.Equal(0.98, r.Rate, 1e-9);
        Assert.Equal(0.25, r.Vol, 1e-9);
        Assert.Equal(30.18, r.Pos, 1e-6);
        // the track before it, until this one is looked up: never its file under the new title
        Assert.Equal("", Assert.Single(osc.Readings(new Dictionary<int, OscTrack> { [1] = new("Old", "X", "/old.mp3") }, t)).File);
        Assert.True(osc.Fresh(t + 0.4) && !osc.Fresh(t + 0.6));
        Send("turntable1/playback/playing", 0);
        Assert.False(Assert.Single(osc.Readings(new Dictionary<int, OscTrack>(), t)).Play);
    }

    [Fact]
    public void ATrackDjayHasNotPlayedYetIsGuessed()  // the same key as tests/test_streamed.py
    {
        var g = StreamedTrack.Guessed("Şımarık", "Tarkan", 235.2);
        Assert.True(g is { Guess: true, Service: "streamed", Id: "bdba57d98f79", Length: 235.2 });
    }

    sealed class NoWindow : IDjayWindow<string>
    {
        public void Attach() { }
        public Dictionary<string, List<string>> Scan() => [];
        public string? Read(string control) => null;
        public string Note => "the window's note";
    }

    sealed class TitlesWindow : IDjayWindow<string>
    {
        readonly Dictionary<string, string> _says = new()
        {
            ["Title, Deck 1"] = "Adagio For Strings", ["Artist, Deck 1"] = "Brennan Heart", ["Duration, Deck 1"] = "03:05",
            ["Title, Deck 2"] = "", ["Artist, Deck 2"] = "",
        };
        public void Attach() { }
        public Dictionary<string, List<string>> Scan() => _says.Keys.ToDictionary(k => k, k => new List<string> { k });
        public string? Read(string control) => _says.GetValueOrDefault(control);
        public string Note => "";
    }

    /// Loaded before Link started and not played yet: djay sends 0:00, as for an empty deck; the window says which.
    [Fact]
    public async Task ALoadedDeckAtZeroIsNamedByTheWindow()
    {
        using var w = new TempWorkspace();
        int port;
        using (var free = new Socket(AddressFamily.InterNetwork, SocketType.Dgram, ProtocolType.Udp))
        {
            free.Bind(new IPEndPoint(IPAddress.Loopback, 0));
            port = ((IPEndPoint)free.LocalEndPoint!).Port;
        }
        var reader = new DjayReader<string>(new TitlesWindow(), Path.Combine(w.Root, "none.db"), new Resolver([Path.Combine(w.Root, "Music")]), new DjayOsc(port));
        try
        {
            using var djay = new UdpClient();
            IReadOnlyList<DeckReading> decks = [];
            for (var i = 0; i < 200 && !(decks.Count > 0 && decks[0].Stream is not null); i++)
            {
                foreach (var n in new[] { 1, 2 })
                    await djay.SendAsync(Message($"/djay/turntable{n}/playback/time", 0.0), new IPEndPoint(IPAddress.Loopback, port));
                await Task.Delay(50);
                decks = reader.Decks(Clock.Monotonic());
            }
            var d = Assert.Single(decks);  // deck 2 is empty: not listed, no note about it
            Assert.Equal((1, "Adagio For Strings", false, 0.0), (d.Deck, d.Title, d.Play, d.Pos));
            Assert.Equal(StreamedTrack.Guessed("Adagio For Strings", "Brennan Heart", 185).Id, d.Stream?.Id);
            Assert.Equal("", reader.Note);
            Assert.DoesNotContain("2:", reader.Summary(Clock.Monotonic()));
        }
        finally { reader.Stop(); }
    }

    [Fact]
    public async Task TheReaderFollowsWhatDjaySends()
    {
        using var w = new TempWorkspace();
        w.Write("Music/Daft Punk - One More Time.mp3", "audio");
        int port;
        using (var free = new Socket(AddressFamily.InterNetwork, SocketType.Dgram, ProtocolType.Udp))
        {
            free.Bind(new IPEndPoint(IPAddress.Loopback, 0));
            port = ((IPEndPoint)free.LocalEndPoint!).Port;
        }
        var reader = new DjayReader<string>(new NoWindow(), Path.Combine(w.Root, "none.db"), new Resolver([Path.Combine(w.Root, "Music")]), new DjayOsc(port));
        try
        {
            Assert.Contains("Advanced › OSC, switch it on", reader.Note);
            using var djay = new UdpClient();
            IReadOnlyList<DeckReading> decks = [];
            for (var i = 0; i < 200 && (decks.Count == 0 || decks[0].File.Length == 0); i++)
            {
                foreach (var (what, v) in new (string, object)[] { ("song/title", "One More Time"), ("song/artist", "Daft Punk"), ("song/bpm", 123.0),
                                                                   ("playback/bpm", 123.0), ("playback/playing", 1.0), ("playback/time", 66 + i * 0.05) })
                    await djay.SendAsync(Message("/djay/turntable1/" + what, v), new IPEndPoint(IPAddress.Loopback, port));
                await Task.Delay(50);
                decks = reader.Decks(Clock.Monotonic());
            }
            var d = Assert.Single(decks);
            Assert.Equal(Path.Combine(w.Root, "Music", "Daft Punk - One More Time.mp3"), d.File);
            Assert.True(d.Play && d.Bpm == 123);
            // deck 2: loaded, not played yet, so nowhere in djay's library: passed on as a guess
            foreach (var (what, v) in new (string, object)[] { ("title", "Şımarık"), ("artist", "Tarkan"), ("duration", 235.2) })
                await djay.SendAsync(Message("/djay/turntable2/song/" + what, v is string s ? string.Concat(s.Select(c => c < 128 ? $"{c}" : $"\\u{(int)c:x4}")) : v),
                                     new IPEndPoint(IPAddress.Loopback, port));
            for (var i = 0; i < 100 && !(decks.Count == 2 && decks[1].Stream is not null); i++)
            {
                await djay.SendAsync(Message("/djay/turntable1/playback/time", 80 + i * 0.05), new IPEndPoint(IPAddress.Loopback, port));
                await Task.Delay(50);
                decks = reader.Decks(Clock.Monotonic());
            }
            Assert.Equal(StreamedTrack.Guessed("Şımarık", "Tarkan", 235.2).Id, decks[1].Stream?.Id);
            Assert.Equal("", reader.Note);
        }
        finally { reader.Stop(); }
    }
}
