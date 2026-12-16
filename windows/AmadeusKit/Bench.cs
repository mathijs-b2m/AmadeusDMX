// The test bench (mac/Sources/AmadeusKit/Bench.swift and AmadeusDMX/Bench/BenchModel.swift): a few lights of a set
// next to each other, set by hand, to play with them and to compare them (amadeus/rig/bench.py).
using System.Text.Json;
using static AmadeusKit.Strings;

namespace AmadeusKit;

/// A light's look on the bench, in the words of any light: the engine plays it on the light's own channels.
public sealed record BenchLook
{
    public double Dimmer { get; init; } = 0.5;
    public double Red { get; init; } = 1;
    public double Green { get; init; } = 1;
    public double Blue { get; init; } = 1;
    public double Zoom { get; init; }          // 0 the tightest … 1 the widest
    public double Iris { get; init; }          // 0 open … 1 as tight as the show closes it
    public string Beam { get; init; } = "open";
    public int Gobo { get; init; }
    public double Pan { get; init; }           // degrees from the middle of its travel
    public double Tilt { get; init; }
    public double Smoke { get; init; }         // a hazer: its output

    internal object Body => new
    {
        dimmer = Dimmer, rgb = new[] { Red, Green, Blue }, zoom = Zoom, iris = Iris, beam = Beam, gobo = Gobo, pan = Pan, tilt = Tilt,
        smoke = Smoke,
    };
}

/// A channel set by hand: its value, and what the look played there then (when that changes, the look has it again).
public readonly record struct BenchHand(int Value, int Then);

/// A light that plays what another one does: as its clone, or with its pan the other way.
public sealed record BenchFollow(string Lead, bool Mirror);

/// What one light is told.
public sealed record BenchOrder(string Fixture, BenchLook Look, bool On, IReadOnlyDictionary<int, BenchHand> Hand, BenchFollow? Follows = null)
{
    internal object Body => new
    {
        fixture = Fixture, look = Look.Body, on = On,
        hand = Hand.OrderBy(h => h.Key).Select(h => new[] { h.Key, h.Value.Value, h.Value.Then }).ToArray(),
        follows = Follows is { } f ? new { fixture = f.Lead, mirror = f.Mirror } : null,
    };
}

/// What a light gets: `Values` goes out, `Played` is what the look alone gives, `Hand` the hand-set channels that hold.
public sealed record BenchSent(string Fixture, int[] Values, int[] Played, int[][] Hand)
{
    public static BenchSent From(JsonElement c) => new(J.Req(c, "fixture", J.String), J.Req(c, "values", J.ArrayOf(J.Int)),
        J.Req(c, "played", J.ArrayOf(J.Int)), J.Req(c, "hand", J.ArrayOf(J.ArrayOf(J.Int))));
}

/// What a fixture can do on the bench.
public sealed record BenchFixture
{
    public sealed record Channel(int N, string Name, IReadOnlyList<FixtureMapping.Range> Ranges, bool Laser)
    {
        public static Channel From(JsonElement c) => new(J.Req(c, "n", J.Int), J.Req(c, "name", J.String),
            J.Req(c, "ranges", J.ArrayOf(FixtureMapping.Range.From)), J.Req(c, "laser", J.Bool));

        /// What a value does, when the library knows.
        public string? What(int value) => Ranges.FirstOrDefault(r => r.Lo <= value && value <= r.Hi)?.What;
    }

    /// A hazer or fog machine; `Min`: the output it needs to make any.
    public sealed record SmokeMachine(string Type, double Min)
    {
        public static SmokeMachine From(JsonElement c) => new(J.Req(c, "type", J.String), J.Req(c, "min", J.Double));
    }

    public SmokeMachine? Smoke { get; init; }
    public string Fixture { get; init; } = "";
    public string Name { get; init; } = "";
    public string Mode { get; init; } = "";
    public int Universe { get; init; }
    public int? Address { get; init; }
    public string Refusal { get; init; } = "";
    public bool Moves { get; init; }
    public double PanDeg { get; init; }
    public double TiltDeg { get; init; }
    public bool Colour { get; init; }
    public bool Zoom { get; init; }
    public bool Iris { get; init; }
    public IReadOnlyList<string> Beams { get; init; } = [];
    public int Gobos { get; init; }
    public bool Lamp { get; init; }
    public IReadOnlyList<Channel> Channels { get; init; } = [];

    public static BenchFixture From(JsonElement c) => new()
    {
        Smoke = J.Ref(c, "smoke", SmokeMachine.From),
        Fixture = J.Req(c, "fixture", J.String), Name = J.Req(c, "name", J.String), Mode = J.Req(c, "mode", J.String), Universe = J.Req(c, "universe", J.Int),
        Address = J.Val(c, "address", J.Int), Refusal = J.Req(c, "refusal", J.String), Moves = J.Req(c, "moves", J.Bool),
        PanDeg = J.Req(c, "pan_deg", J.Double), TiltDeg = J.Req(c, "tilt_deg", J.Double), Colour = J.Req(c, "colour", J.Bool),
        Zoom = J.Req(c, "zoom", J.Bool), Iris = J.Req(c, "iris", J.Bool), Beams = J.Req(c, "beams", J.ArrayOf(J.String)),
        Gobos = J.Req(c, "gobos", J.Int), Lamp = J.Req(c, "lamp", J.Bool), Channels = J.Req(c, "channels", J.ArrayOf(Channel.From)),
    };
}

/// The Test Bench page's model: the lights on the bench, how each is set, and sending it. "Lights" changes when the
/// page has other lights or controls to show, "Values" when only values moved.
public sealed class BenchModel : Observable
{
    public sealed class Light(BenchFixture can)
    {
        public BenchFixture Can { get; internal set; } = can;
        public BenchLook Look { get; internal set; } = new();
        public bool On { get; internal set; } = true;
        public Dictionary<int, BenchHand> Hand { get; internal set; } = [];
        public int[] Values { get; internal set; } = [];
        public int[] Played { get; internal set; } = [];
        /// It plays what another light on the bench does.
        public BenchFollow? Follows { get; internal set; }
        public string Id => Can.Fixture;
        public int Value(int ch) => Hand.TryGetValue(ch, out var h) ? h.Value : ch < Values.Length ? Values[ch] : 0;
    }

    public const int Most = 12;
    public const string Values = "Values";

    IReadOnlyList<BenchFixture> _fixtures = [];
    readonly List<Light> _lights = [];
    bool _live, _blackout, _pumping, _dirty, _lit;
    string? _error, _only;
    int _keep;
    string _set = "";
    SetupAPI? _api;
    IReadOnlyDictionary<string, JSONValue> _layout = new Dictionary<string, JSONValue>();
    List<string> _strikes = [];

    public IReadOnlyList<BenchFixture> Fixtures { get => _fixtures; private set => Set(ref _fixtures, value); }
    public IReadOnlyList<Light> Lights => _lights;
    /// The controls for all: moving one sets it on every light.
    public BenchLook Together { get; private set; } = new();
    public bool Live { get => _live; private set => Set(ref _live, value); }
    public string? Error { get => _error; private set => Set(ref _error, value); }
    public bool Blackout { get => _blackout; set { if (Set(ref _blackout, value)) Send(); } }
    /// One light alone, to look at.
    public string? Only { get => _only; set { if (Set(ref _only, value)) Send(); } }

    /// Reads the set; the lights on the bench stay when it is the same set.
    public async Task Load(SetupAPI api, string set, string rig)
    {
        if (set != _set)
        {
            Stop();
            _lights.Clear(); Fixtures = []; Only = null; Together = new();
            Changed(nameof(Lights));
        }
        _set = set;
        if (set.Length == 0) return;
        try
        {
            var layout = await api.Rig(rig.Length == 0 ? null : rig, set);
            var fixtures = await api.BenchFixtures(layout);
            if (set != _set) return;  // another set was chosen meanwhile
            _api = api; _layout = layout;
            Read(fixtures);
            Error = null;
            Send();
        }
        catch (Exception e) when (IsApiError(e)) { Error = e.Message; }
    }

    /// The set's fixtures as they are now: a light no longer there leaves the bench.
    public void Read(IReadOnlyList<BenchFixture> fixtures)
    {
        Fixtures = fixtures;
        foreach (var l in _lights.ToList())
        {
            if (fixtures.FirstOrDefault(f => f.Fixture == l.Id && f.Refusal.Length == 0) is not { } can) { _lights.Remove(l); continue; }
            if (can.Name != l.Can.Name || can.Channels.Count != l.Can.Channels.Count) l.Hand.Clear();
            l.Can = can;
        }
        foreach (var l in _lights) if (l.Follows is { } f && _lights.All(x => x.Id != f.Lead)) LetGo(l);
        Changed(nameof(Lights));
    }

    // MARK: the lights

    public void Add(BenchFixture f)
    {
        if (_lights.Count >= Most || f.Refusal.Length > 0 || _lights.Any(l => l.Id == f.Fixture)) return;
        _lights.Add(new Light(f) { Look = Together });
        Changed(nameof(Lights));
        Send();
    }

    public void Remove(string id)
    {
        foreach (var l in _lights) if (l.Follows?.Lead == id) LetGo(l);
        _lights.RemoveAll(l => l.Id == id);
        if (Only == id) Only = null;
        Changed(nameof(Lights));
        Send();
    }

    /// The lights this one can follow: no hazer, and none that follows another itself.
    public IReadOnlyList<Light> Leads(Light l) => [.. _lights.Where(x => x != l && x.Can.Smoke is null && x.Follows is null)];

    /// Lets a light play what another one does, as its clone or its mirror; null: on its own again, as it stands.
    public void Follow(Light l, BenchFollow? follow)
    {
        if (l.Follows == follow) return;
        if (follow is null) LetGo(l);
        else
        {
            if (Leads(l).All(x => x.Id != follow.Lead)) return;
            l.Follows = follow;
            l.Hand.Clear();
            foreach (var x in _lights)  // those that followed it go along
                if (x.Follows is { } f && f.Lead == l.Id) x.Follows = new(follow.Lead, f.Mirror != follow.Mirror);
        }
        Changed(nameof(Lights));
        Send();
    }

    void LetGo(Light l)
    {
        if (l.Follows is not { } f) return;
        if (_lights.FirstOrDefault(x => x.Id == f.Lead) is { } lead) l.Look = f.Mirror ? lead.Look with { Pan = -lead.Look.Pan } : lead.Look;
        l.Follows = null;
    }

    public void SetOn(Light l, bool on) { l.On = on; Send(); }

    /// One light's control.
    public void SetLook(Light l, Func<BenchLook, BenchLook> change) { l.Look = change(l.Look); Moved(); }

    /// One control for all: every light gets this value, its own others stay.
    public void SetAll(Func<BenchLook, BenchLook> change)
    {
        Together = change(Together);
        foreach (var l in _lights) l.Look = change(l.Look);
        Moved();
    }

    /// A channel by hand; the value the look plays there gives it back.
    public void SetChannel(Light l, int ch, int value)
    {
        if (ch >= l.Played.Length) return;
        if (value == l.Played[ch]) l.Hand.Remove(ch);
        else l.Hand[ch] = new BenchHand(Math.Clamp(value, 0, 255), l.Played[ch]);
        Moved();
    }

    public void Release(Light l, int? ch = null)
    {
        if (ch is { } c) l.Hand.Remove(c); else l.Hand.Clear();
        Moved();
    }

    /// Everything as the bench starts: centred, white, open.
    public void Reset()
    {
        Together = new();
        foreach (var l in _lights) { l.Look = Together; l.Hand.Clear(); l.On = true; }
        Blackout = false; Only = null;
        Changed(nameof(Lights));
        Moved();
    }

    /// The lamps on: a discharge lamp stays dark until it is told to.
    public void Strike(IEnumerable<string> ids)
    {
        var told = ids.ToList();
        _strikes.AddRange(told);
        _strikes.AddRange(_lights.Where(l => l.Can.Lamp && !told.Contains(l.Id) && l.Follows is { } f && told.Contains(f.Lead)).Select(l => l.Id));
        Send();
    }

    /// A puff of smoke: full for a few seconds, then nothing.
    public async void Puff(Light l)
    {
        l.On = true;
        SetLook(l, x => x with { Smoke = 1 });
        await Task.Delay(TimeSpan.FromSeconds(4));
        SetLook(l, x => x with { Smoke = 0 });
    }

    void Moved() { Changed(Values); Send(); }

    // MARK: sending

    public void Start() { Live = true; Send(); _ = KeepLit(++_keep); }
    public void Stop()
    {
        foreach (var l in _lights.Where(l => l.Can.Smoke is not null)) { l.Look = l.Look with { Smoke = 0 }; l.Hand.Clear(); }  // no smoke by surprise the next time
        if (!Live) return;
        Live = false;
        _keep++;
        Send();
    }

    /// The engine switches the bench off when it hears nothing: while the page is open it hears from us.
    async Task KeepLit(int mine)
    {
        while (true)
        {
            await Task.Delay(TimeSpan.FromSeconds(15));
            if (mine != _keep || !Live) return;
            Send();
        }
    }

    /// What every light is told now.
    public IReadOnlyList<BenchOrder> Orders() =>
        [.. _lights.Select(l => new BenchOrder(l.Id, l.Look, l.On && (l.Can.Smoke is not null || (!Blackout && (Only is null || Only == l.Id))), new Dictionary<int, BenchHand>(l.Hand), l.Follows))];

    /// Sends the newest state, one call at a time: while one is under way the values in between are skipped.
    async void Send()
    {
        _dirty = true;
        if (_pumping || _api is null) return;
        _pumping = true;
        try
        {
            while (_dirty)
            {
                _dirty = false;
                await SendOnce(_api);
                await Task.Delay(25);
            }
        }
        finally { _pumping = false; }
    }

    async Task SendOnce(SetupAPI api)
    {
        var orders = Orders();
        var live = Live;
        IReadOnlyList<string> strike = live ? _strikes : [];
        if (live) _strikes = [];
        try
        {
            if (_lit && (!live || orders.Count == 0))
            {
                await api.Bench(_layout, []);
                _lit = false;
            }
            if (orders.Count == 0) return;
            if (live) _lit = true;
            Apply(orders, await api.Bench(_layout, orders, strike, preview: !live));
            Error = null;
        }
        catch (Exception e) when (IsApiError(e))
        {
            Error = e.Message;
            Live = false;  // the engine lets the lights go dark by itself
            _keep++;
        }
    }

    /// What went out, into the lights; a hand-set channel the look took back is let go, unless it was set again since.
    public void Apply(IReadOnlyList<BenchOrder> sent, IReadOnlyList<BenchSent> got)
    {
        foreach (var g in got)
        {
            if (_lights.FirstOrDefault(l => l.Id == g.Fixture) is not { } l || sent.FirstOrDefault(o => o.Fixture == g.Fixture) is not { } was) continue;
            l.Values = g.Values;
            l.Played = g.Played;
            var holds = g.Hand.Select(h => h[0]).ToHashSet();
            foreach (var (ch, h) in was.Hand)
                if (!holds.Contains(ch) && l.Hand.TryGetValue(ch, out var now) && now == h) l.Hand.Remove(ch);
        }
        Changed(Values);
    }

    /// A beam effect in words.
    public static string BeamName(string beam) => beam switch
    {
        "open" => L("Open"), "gobo" => L("Gobo"), "gobo2" => L("Gobo, second wheel"), "gobo_rotate" => L("Gobo turning"),
        "gobo_shake" => L("Gobo shaking"), "gobo_spin" => L("Gobo wheel turning"), "prism" => L("Prism"),
        "prism_spin" => L("Prism turning"), "frost" => L("Frost"), _ => beam.Replace('_', ' '),
    };

    static bool IsApiError(Exception e) =>
        e is HttpRequestException or SetupAPIException or TaskCanceledException or JsonException;
}
