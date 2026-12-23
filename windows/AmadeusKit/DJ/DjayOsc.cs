// djay Pro 6's OSC output on the DJ laptop: what djay itself sends about its decks, over UDP (a port of
// mac/Sources/AmadeusLink/DJ/DjayOsc.swift and amadeus/show/sources/djay_osc.py: the same messages, the same clock;
// change them together).
//
// djay: the menu at the top left ▸ Advanced, at the bottom ▸ OSC: Start Sending. Its default target is this computer,
// port 10000, where Link listens (on 127.0.0.1 only: djay runs on this laptop, and Windows Firewall has nothing to
// ask). About 50 times a second per deck it sends the position; the track, play state, tempo and faders only when
// they change.
using System.Buffers.Binary;
using System.Net;
using System.Net.Sockets;
using System.Text;

namespace AmadeusKit.DJ;

/// A deck's position from djay's `playback/time` messages: each arrives late by a few ms, never early, so over the
/// last half second the one predicting the furthest position is the least late.
public sealed class OscClock
{
    public const double Keep = 0.5;
    public const double Jump = 0.1;       // this far from where the deck should be: the DJ moved the playhead
    public const double MovedFor = 0.12;  // the time stood still for this long (6 messages): the deck doesn't play

    readonly List<(double At, double Pos)> _seen = [];
    public double? Last { get; private set; }
    public double Moved { get; private set; } = -1e9;  // when the time last changed
    public double Heard { get; private set; } = -1e9;  // when its last message arrived
    public double Speed { get; private set; } = 1;

    public void Add(double pos, double t)
    {
        if (Last is { } last && Math.Abs(pos - last) > 1e-5) Moved = t;
        var playing = t - Moved < MovedFor;
        Heard = t;
        if (_seen.Count > 0 && Math.Abs(pos - At(t, playing)) > Jump) _seen.Clear();
        Last = pos;
        _seen.Add((t, pos));
        _seen.RemoveAll(s => t - s.At > Keep);
    }

    public void SetSpeed(double s, double t)
    {
        if (s <= 0 || Math.Abs(s - Speed) <= 1e-4) return;
        if (_seen.Count > 0)
        {
            var p = At(t, true);
            _seen.Clear();
            _seen.Add((t, p));
        }
        Speed = s;
    }

    public double At(double t, bool playing) =>
        _seen.Count == 0 ? Last ?? 0 : playing ? _seen.Max(s => s.Pos + (t - s.At) * Speed) : _seen[^1].Pos;
}

/// One djay deck as its OSC messages say. null: not heard yet.
public sealed class OscDeck
{
    const double Silent = 1.0;  // no time message at all for this long: the deck doesn't play either

    public string? Title, Artist;
    public bool? Loaded, Playing;
    public double Duration, SongBpm, Bpm;  // SongBpm: the track's own tempo; Bpm: as it plays now
    public double Started = -1e9;          // when `Playing` last turned on
    public double Line = 1, External = 1;  // External: an external mixer's line fader (djay hears it over MIDI)
    public readonly OscClock Clock = new();

    public double Speed => Bpm > 1 && SongBpm > 1 ? Bpm / SongBpm : 1;

    /// djay hasn't named a track on it since we listen, nor said that it is empty: it may have one.
    public bool Nameless => Title is null && Loaded != false;
    /// A track is surely on it (it isn't at 0:00, as an empty deck is), but we began listening after djay named it.
    public bool Unnamed => Nameless && (Clock.Last ?? 0) > 0;

    /// Playing: djay says so (or hasn't said) and its time moves (or it just started).
    public bool Play(double t)
    {
        if (Playing == false) return false;
        var since = Math.Max(Clock.Moved, Playing == true ? Started : -1e9);
        if (t - since < OscClock.MovedFor) return true;
        return Clock.Heard - since < OscClock.MovedFor && t - since < Silent;
    }

    public double Pos(double t) => Clock.At(t, Play(t));
}

/// The track on a deck, as OSC names it, and where it is.
public sealed record OscTrack(string Title, string Artist, string File = "", StreamedTrack? Stream = null);

public sealed class DjayOsc
{
    public const int Port = 10000;       // where djay sends to: its own default
    public const int ReplyPort = 10001;  // where djay listens for requests, if the DJ typed one in (none by default)
    const double FreshFor = 0.5;         // djay sends 50 times a second: this long without a message, it stopped sending

    readonly Lock _lock = new();
    readonly Dictionary<int, OscDeck> _decks = [];
    double _crossfader = 0.5, _last = -1e9, _asked = -1e9;
    volatile bool _running = true, _taken;
    Socket? _socket;

    public DjayOsc(int port = Port, bool listen = true)
    {
        if (listen) new Thread(() => Listen(port)) { IsBackground = true, Name = "djay osc", Priority = ThreadPriority.AboveNormal }.Start();
    }

    /// Another program holds the port (Amadeus DMX's own live show on this laptop).
    public bool PortTaken => _taken;

    public bool Fresh(double t) { lock (_lock) return t - _last < FreshFor; }

    public void Stop() => _running = false;

    // MARK: the socket

    /// Until it stops; a port that is taken is tried again every two seconds.
    void Listen(int port)
    {
        var buffer = new byte[65536];
        while (_running)
        {
            try
            {
                using var s = new Socket(AddressFamily.InterNetwork, SocketType.Dgram, ProtocolType.Udp) { ReceiveTimeout = 500 };
                s.Bind(new IPEndPoint(IPAddress.Loopback, port));
                _taken = false;
                lock (_lock) _socket = s;
                try
                {
                    while (_running)
                    {
                        int n;
                        try { n = s.Receive(buffer); }
                        // nothing for half a second; or (Windows) nobody listens where our request went
                        catch (SocketException e) when (e.SocketErrorCode is SocketError.TimedOut or SocketError.WouldBlock or SocketError.ConnectionReset) { continue; }
                        Packet(buffer.AsSpan(0, n), DJ.Clock.Monotonic());
                    }
                }
                finally { lock (_lock) _socket = null; }
            }
            catch (SocketException)
            {
                _taken = true;
                for (var i = 0; i < 20 && _running; i++) Thread.Sleep(100);
            }
        }
    }

    /// Ask djay to send everything again (titles, play state, faders), at most once a second. Only answered when the
    /// DJ typed 10001 as djay's listen port.
    public void AskAll(double t)
    {
        lock (_lock)
        {
            if (_socket is null || t - _asked < 1) return;
            _asked = t;
            try { _socket.SendTo([.. Padded("/djay/request/dumpAll"), .. Padded(",")], new IPEndPoint(IPAddress.Loopback, ReplyPort)); }
            catch (SocketException) { }
        }
    }

    // MARK: messages

    public void Packet(ReadOnlySpan<byte> data, double t)
    {
        foreach (var (address, args) in Parse(data)) Handle(address, args, t);
    }

    static double? Number(object? v) => v switch { double d => d, bool b => b ? 1 : 0, _ => null };

    public void Handle(string address, IReadOnlyList<object?> args, double t)
    {
        lock (_lock)
        {
            _last = t;
            if (args.Count == 0) return;
            var x = Number(args[0]);
            var text = Text(args[0] as string ?? "");
            if (address == "/djay/mixer/crossfader") { _crossfader = x ?? _crossfader; return; }
            if (Deck(address) is not var (n, what)) return;
            if (!_decks.TryGetValue(n, out var d)) _decks[n] = d = new OscDeck();
            switch (what)
            {
                case "playback/time": if (x is { } pos) d.Clock.Add(pos, t); break;
                case "playback/bpm": if (x is { } bpm) { d.Bpm = bpm; d.Clock.SetSpeed(d.Speed, t); } break;
                case "playback/playing":
                    var on = (x ?? 0) != 0;
                    if (on && d.Playing != true) d.Started = t;
                    d.Playing = on;
                    break;
                case "song/title": d.Title = text; break;
                case "song/artist": d.Artist = text; break;
                case "song/loaded":
                    d.Loaded = (x ?? 0) != 0;
                    if (d.Loaded == false)  // ejected, or a new track coming (its title follows in a few ms)
                    {
                        d.Title = d.Artist = null;
                        d.Duration = d.SongBpm = 0;
                    }
                    break;
                case "song/duration": d.Duration = x ?? 0; break;
                case "song/bpm": if (x is { } own) { d.SongBpm = own; d.Clock.SetSpeed(d.Speed, t); } break;
                case "lineFader": d.Line = x ?? d.Line; break;
                case "externalLineFader": d.External = x ?? d.External; break;
            }
        }
    }

    /// The decks djay hasn't said are empty: with a title, or without (surely a track: `Unnamed`; at 0:00: maybe).
    public IReadOnlyList<(int Deck, string? Title, string Artist, double Length, bool Unnamed)> Tracks()
    {
        lock (_lock)
            return [.. _decks.Where(d => d.Value.Loaded != false).OrderBy(d => d.Key)
                             .Select(d => (d.Key, d.Value.Title, d.Value.Artist ?? "", d.Value.Duration, d.Value.Unnamed))];
    }

    /// The decks as djay sends them. `tracks`: what was found for a deck's title, or (not looked up yet) an older one's.
    public IReadOnlyList<DeckReading> Readings(IReadOnlyDictionary<int, OscTrack> tracks, double now)
    {
        lock (_lock)
        {
            List<DeckReading> all = [];
            foreach (var (n, d) in _decks.OrderBy(d => d.Key))
            {
                if (d.Loaded == false) continue;
                var t = tracks.GetValueOrDefault(n);
                if (d.Title is { } title && (title, d.Artist ?? "") != (t?.Title, t?.Artist)) t = new OscTrack(title, d.Artist ?? "");
                if (t is null || t.Title.Length == 0) continue;
                var play = d.Play(now);
                var bpm = d.Bpm > 0 ? d.Bpm : d.SongBpm;
                all.Add(new DeckReading
                {
                    Deck = n, File = t.File, Pos = d.Pos(now), Length = t.Stream is { Length: > 0 } s ? s.Length : d.Duration, Play = play,
                    Bpm = bpm, Bpm0 = d.SongBpm > 0 ? d.SongBpm : bpm, Vol = d.Line * d.External * Gain(n, _crossfader), Received = now,
                    Title = t.Title, Artist = t.Artist, Rate = play ? d.Speed : 0, Stream = t.Stream,
                });
            }
            return all;
        }
    }

    /// What the crossfader lets through: decks 1/3 on its left, 2/4 on its right; full up to the middle.
    public static double Gain(int n, double crossfader) => Math.Min(1, 2 * (1 - (n % 2 == 1 ? crossfader : 1 - crossfader)));

    /// "/djay/turntable1/song/title" and "/djay/mixer/turntable1/lineFader" → (1, the rest).
    public static (int, string)? Deck(string address)
    {
        const string root = "/djay/", mixer = "mixer/", deck = "turntable";
        if (!address.StartsWith(root, StringComparison.Ordinal)) return null;
        var s = address[root.Length..];
        if (s.StartsWith(mixer, StringComparison.Ordinal)) s = s[mixer.Length..];
        if (!s.StartsWith(deck, StringComparison.Ordinal)) return null;
        s = s[deck.Length..];
        var slash = s.IndexOf('/');
        return slash > 0 && int.TryParse(s[..slash], out var n) ? (n, s[(slash + 1)..]) : null;
    }

    public static byte[] Padded(string s)
    {
        var b = Encoding.UTF8.GetBytes(s);
        return [.. b, .. new byte[4 - b.Length % 4]];
    }

    /// One OSC packet → its messages (bundles opened): numbers as double, text as string, T/F as bool, a blob as
    /// null. A bad packet gives nothing.
    public static List<(string Address, List<object?> Args)> Parse(ReadOnlySpan<byte> b, int depth = 0)
    {
        List<(string, List<object?>)> all = [];
        var i = 0;
        if (String(b, ref i) is not { } address) return all;
        if (address == "#bundle")
        {
            if (depth >= 8) return all;
            i = 16;
            while (i + 4 <= b.Length)
            {
                var n = BinaryPrimitives.ReadInt32BigEndian(b[i..]);
                i += 4;
                if (n <= 0 || n > b.Length - i) break;
                all.AddRange(Parse(b.Slice(i, n), depth + 1));
                i += n;
            }
            return all;
        }
        List<object?> args = [];
        if (i < b.Length)
        {
            if (String(b, ref i) is not { } tags) return all;
            foreach (var tag in tags.Skip(1))
            {
                var size = tag switch { 'i' or 'f' or 'b' => 4, 'h' or 'd' => 8, _ => 0 };
                if (size > b.Length - i) return all;
                var at = size > 0 ? b.Slice(i, size) : default;
                i += size;
                switch (tag)
                {
                    case 'i': args.Add((double)BinaryPrimitives.ReadInt32BigEndian(at)); break;
                    case 'f': args.Add((double)BinaryPrimitives.ReadSingleBigEndian(at)); break;
                    case 'h': args.Add((double)BinaryPrimitives.ReadInt64BigEndian(at)); break;
                    case 'd': args.Add(BinaryPrimitives.ReadDoubleBigEndian(at)); break;
                    case 's':
                        if (String(b, ref i) is not { } s) return all;
                        args.Add(s);
                        break;
                    case 'T' or 'F': args.Add(tag == 'T'); break;
                    case 'b':
                        var n = BinaryPrimitives.ReadInt32BigEndian(at);
                        if (n < 0 || n > b.Length - i) return all;
                        i = Math.Min(b.Length, (i + n + 3) & ~3);
                        args.Add(null);
                        break;
                    default: return all;  // a type we don't know: the rest can't be read
                }
            }
        }
        if (!args.Any(a => a is double d && !double.IsFinite(d))) all.Add((address, args));
        return all;
    }

    static string? String(ReadOnlySpan<byte> b, ref int i)
    {
        if (i >= b.Length) return null;
        var n = b[i..].IndexOf((byte)0);
        if (n < 0) return null;
        var s = Encoding.Latin1.GetString(b.Slice(i, n));
        i = Math.Min(b.Length, (i + n + 4) & ~3);
        return s;
    }

    /// djay's text: ASCII, other characters as '\303\251' (octal bytes of UTF-8, else Latin-1; decimal code points when
    /// octal can't be), past Latin-1 as '\u015e' (UTF-16). As text() in djay_osc.py.
    public static string Text(string s)
    {
        if (!s.Contains('\\')) return s;
        var all = new StringBuilder();
        for (var i = 0; i < s.Length;)
        {
            if (i + 6 <= s.Length && s[i] == '\\' && s[i + 1] == 'u' && s.AsSpan(i + 2, 4).IndexOfAnyExcept(Hex) < 0)
            {
                all.Append((char)Convert.ToInt32(s.Substring(i + 2, 4), 16));  // a surrogate pair is two of these
                i += 6;
                continue;
            }
            List<string> codes = [];
            for (; i + 4 <= s.Length && s[i] == '\\' && s.AsSpan(i + 1, 3).IndexOfAnyExceptInRange('0', '9') < 0; i += 4) codes.Add(s.Substring(i + 1, 3));
            if (codes.Count == 0) { all.Append(s[i++]); continue; }
            if (codes.All(c => c.All(d => d <= '7')))
            {
                byte[] raw = [.. codes.Select(c => (byte)(Convert.ToInt32(c, 8) & 0xFF))];
                try { all.Append(Strict.GetString(raw)); }
                catch (DecoderFallbackException) { all.Append(Encoding.Latin1.GetString(raw)); }
            }
            else foreach (var c in codes) all.Append((char)int.Parse(c, System.Globalization.CultureInfo.InvariantCulture));
        }
        return all.ToString();
    }

    static readonly System.Buffers.SearchValues<char> Hex = System.Buffers.SearchValues.Create("0123456789abcdefABCDEF");
    static readonly UTF8Encoding Strict = new(false, throwOnInvalidBytes: true);
}
