// The engine's live feed (WebSocket, the same one the web visualiser uses): one "hello" per track the lights
// follow, then "frame" messages at ~40 fps. Mirrors amadeus/player.py and amadeus/live.py.
using System.Globalization;
using System.Numerics;
using System.Text;
using System.Text.Json;
using System.Text.Json.Serialization;
using System.Text.RegularExpressions;

namespace AmadeusKit;

public enum JSONKind { String, Number, Bool, Array, Object, Null }

/// Any JSON value: for the parts of a message the app only shows (the director's free-form fields), and for files
/// edited without knowing all their keys (sets, rigs). Immutable, compared by value.
[JsonConverter(typeof(JSONValueConverter))]
public sealed class JSONValue : IEquatable<JSONValue>
{
    public JSONKind Kind { get; }
    readonly string? _string;
    readonly double _number;
    readonly bool _bool;
    readonly JSONValue[]? _array;
    readonly Dictionary<string, JSONValue>? _object;

    JSONValue(JSONKind kind, string? s = null, double n = 0, bool b = false, JSONValue[]? a = null,
              Dictionary<string, JSONValue>? o = null)
    {
        Kind = kind; _string = s; _number = n; _bool = b; _array = a; _object = o;
    }

    public static readonly JSONValue Null = new(JSONKind.Null);
    public static readonly JSONValue True = new(JSONKind.Bool, b: true);
    public static readonly JSONValue False = new(JSONKind.Bool, b: false);
    public static JSONValue Of(string s) => new(JSONKind.String, s: s);
    public static JSONValue Of(double n) => new(JSONKind.Number, n: n);
    public static JSONValue Of(bool b) => b ? True : False;
    public static JSONValue Of(IEnumerable<JSONValue> a) => new(JSONKind.Array, a: a.ToArray());
    public static JSONValue Of(IEnumerable<KeyValuePair<string, JSONValue>> o) =>
        new(JSONKind.Object, o: new Dictionary<string, JSONValue>(o));

    public static implicit operator JSONValue(string s) => Of(s);
    public static implicit operator JSONValue(double n) => Of(n);
    public static implicit operator JSONValue(int n) => Of(n);
    public static implicit operator JSONValue(bool b) => Of(b);

    public string? String => Kind == JSONKind.String ? _string : null;
    public double? Number => Kind == JSONKind.Number ? _number : null;
    public bool? Bool => Kind == JSONKind.Bool ? _bool : null;
    public IReadOnlyList<JSONValue>? Array => _array;
    public IReadOnlyDictionary<string, JSONValue>? Object => _object;
    public bool IsNull => Kind == JSONKind.Null;

    /// A field of an object (nil when it isn't one, or has no such key).
    public JSONValue? this[string key] => _object?.GetValueOrDefault(key);

    /// Short text for display.
    public string Text => Kind switch
    {
        JSONKind.String => _string!,
        JSONKind.Number => _number == Math.Round(_number) && Math.Abs(_number) < 9e18
            ? ((long)_number).ToString(CultureInfo.InvariantCulture)
            : _number.ToString("0.00", CultureInfo.InvariantCulture),
        JSONKind.Bool => _bool ? "yes" : "no",
        JSONKind.Null => "–",
        JSONKind.Array => string.Join(", ", _array!.Select(v => v.Text)),
        _ => "…",
    };

    // MARK: reading and writing

    public static JSONValue From(JsonElement e) => e.ValueKind switch
    {
        JsonValueKind.Null or JsonValueKind.Undefined => Null,
        JsonValueKind.True => True,
        JsonValueKind.False => False,
        JsonValueKind.Number => Of(e.GetDouble()),
        JsonValueKind.String => Of(e.GetString()!),
        JsonValueKind.Array => new(JSONKind.Array, a: e.EnumerateArray().Select(From).ToArray()),
        _ => new(JSONKind.Object, o: e.EnumerateObject().ToDictionary(p => p.Name, p => From(p.Value))),
    };

    /// Parses JSON text (throws when it isn't JSON).
    public static JSONValue Parse(ReadOnlySpan<byte> utf8) => J.DecodeOrThrow(utf8, From);
    public static JSONValue Parse(string text) => Parse(Encoding.UTF8.GetBytes(text));

    /// A JSON object as a dictionary (nil when it isn't JSON or not an object): `[String: JSONValue]` in Swift.
    public static Dictionary<string, JSONValue>? ParseObject(ReadOnlySpan<byte> utf8)
    {
        try { return Parse(utf8)._object is { } o ? new Dictionary<string, JSONValue>(o) : null; }
        catch (JsonException) { return null; }
    }

    public void WriteTo(Utf8JsonWriter w, bool sortKeys = false)
    {
        switch (Kind)
        {
            case JSONKind.Null: w.WriteNullValue(); break;
            case JSONKind.Bool: w.WriteBooleanValue(_bool); break;
            case JSONKind.Number: WriteNumber(w, _number); break;
            case JSONKind.String: w.WriteStringValue(_string); break;
            case JSONKind.Array:
                w.WriteStartArray();
                foreach (var v in _array!) v.WriteTo(w, sortKeys);
                w.WriteEndArray();
                break;
            case JSONKind.Object:
                WriteObject(w, _object!, sortKeys);
                break;
        }
    }

    internal static void WriteObject(Utf8JsonWriter w, IEnumerable<KeyValuePair<string, JSONValue>> o, bool sortKeys)
    {
        w.WriteStartObject();
        foreach (var (k, v) in sortKeys ? o.OrderBy(p => p.Key, StringComparer.Ordinal) : o)
        {
            w.WritePropertyName(k);
            v.WriteTo(w, sortKeys);
        }
        w.WriteEndObject();
    }

    /// Whole numbers without ".0", like Swift's JSONEncoder and Python's json for ints.
    internal static void WriteNumber(Utf8JsonWriter w, double n)
    {
        if (n == Math.Floor(n) && Math.Abs(n) < 9e15) w.WriteNumberValue((long)n);
        else w.WriteNumberValue(n);
    }

    public byte[] ToJson(bool pretty = false, bool sortKeys = false) => Encode(w => WriteTo(w, sortKeys), pretty);

    public static byte[] ToJson(IEnumerable<KeyValuePair<string, JSONValue>> o, bool pretty = false, bool sortKeys = false) =>
        Encode(w => WriteObject(w, o, sortKeys), pretty);

    public override string ToString() => Encoding.UTF8.GetString(ToJson());

    internal static byte[] Encode(Action<Utf8JsonWriter> write, bool pretty = false)
    {
        using var ms = new MemoryStream();
        using (var w = new Utf8JsonWriter(ms, new JsonWriterOptions
               {
                   Indented = pretty,
                   Encoder = System.Text.Encodings.Web.JavaScriptEncoder.UnsafeRelaxedJsonEscaping,
               }))
            write(w);
        return ms.ToArray();
    }

    // MARK: equality

    public bool Equals(JSONValue? other)
    {
        if (other is null || Kind != other.Kind) return false;
        return Kind switch
        {
            JSONKind.Null => true,
            JSONKind.Bool => _bool == other._bool,
            JSONKind.Number => _number == other._number,
            JSONKind.String => _string == other._string,
            JSONKind.Array => _array!.SequenceEqual(other._array!),
            _ => _object!.Count == other._object!.Count
                 && _object.All(p => other._object.TryGetValue(p.Key, out var v) && p.Value.Equals(v)),
        };
    }

    public override bool Equals(object? obj) => obj is JSONValue v && Equals(v);

    public override int GetHashCode() => Kind switch
    {
        JSONKind.Bool => _bool.GetHashCode(),
        JSONKind.Number => _number.GetHashCode(),
        JSONKind.String => _string!.GetHashCode(),
        JSONKind.Array => _array!.Length,
        JSONKind.Object => _object!.Count * 31,
        _ => 0,
    };

    public static bool operator ==(JSONValue? a, JSONValue? b) => a?.Equals(b) ?? b is null;
    public static bool operator !=(JSONValue? a, JSONValue? b) => !(a == b);
}

/// JSONValue in System.Text.Json (request bodies of the setup API).
public sealed class JSONValueConverter : JsonConverter<JSONValue>
{
    public override JSONValue Read(ref Utf8JsonReader reader, Type typeToConvert, JsonSerializerOptions options)
    {
        using var doc = JsonDocument.ParseValue(ref reader);
        return JSONValue.From(doc.RootElement);
    }

    public override void Write(Utf8JsonWriter writer, JSONValue value, JsonSerializerOptions options) => value.WriteTo(writer);
}

public sealed record Stage
{
    public double WidthM { get; set; } = 6;
    public double CeilingM { get; set; } = 4.5;
    public double RoomDepthM { get; set; } = 6;
    /// The hall's width, its side walls the same distance either side of the stage; null: 2 m either side.
    public double? RoomWidthM { get; set; }
    /// How far the room's back wall stands behind the stage's front edge; null: 1.5 m behind the rig (Room).
    public double? RoomBackM { get; set; }
    /// The stage's height above the hall floor (0: the stage is the floor). Heights count from the hall floor.
    public double DeckM { get; set; }
    /// The deck stands on scaffold: open tube under it, not a solid front (only how it is drawn).
    public bool DeckScaffold { get; set; }
    /// The DJ stands on the floor at a lower console, no riser under them (only how it is drawn).
    public bool DjFloor { get; set; }
    /// Where the front of the DJ's booth stands (0 the stage's front edge, back negative); null: it follows the stage.
    public double? DjYM { get; set; }
    /// A camera filming the show (x across the stage in metres, y towards the audience, z its height): CameraShare of
    /// the heads play towards it (null: 0.7). No CameraXM: no camera.
    public double? CameraXM { get; set; }
    public double? CameraYM { get; set; }
    public double? CameraZM { get; set; }
    public double? CameraShare { get; set; }
    /// Moving-head beams stay off the ceiling / never shine back at the stage and the DJ (on unless switched off).
    public bool CeilingGuard { get; set; } = true;
    public bool BackGuard { get; set; } = true;
    /// An open-air stage: no ceiling, the sky is free for beams (the director aims there far more often).
    public bool Outdoor { get; set; }

    public Stage(double widthM = 6, double ceilingM = 4.5, double roomDepthM = 6)
    {
        WidthM = widthM; CeilingM = ceilingM; RoomDepthM = roomDepthM;
    }

    /// The room either side of the stage when the rig doesn't give the hall's width (amadeus/rig/geometry.py).
    public const double RoomSideM = 2;

    /// The hall's width: as the rig gives it, never narrower than the stage.
    public double RoomWidth => Math.Max(WidthM, RoomWidthM ?? WidthM + 2 * RoomSideM);

    public static Stage From(JsonElement c) => new()
    {
        WidthM = J.Val(c, "width_m", J.Double) ?? 6,
        CeilingM = J.Val(c, "ceiling_m", J.Double) ?? 4.5,
        RoomDepthM = J.Val(c, "room_depth_m", J.Double) ?? 6,
        RoomWidthM = J.Val(c, "room_width_m", J.Double),
        RoomBackM = J.Val(c, "room_back_m", J.Double),
        DeckM = J.Val(c, "deck_m", J.Double) ?? 0,
        DeckScaffold = J.Val(c, "deck_scaffold", J.Bool) ?? false,
        DjFloor = J.Val(c, "dj_floor", J.Bool) ?? false,
        DjYM = J.Val(c, "dj_y_m", J.Double),
        CameraXM = J.Val(c, "camera_x_m", J.Double),
        CameraYM = J.Val(c, "camera_y_m", J.Double),
        CameraZM = J.Val(c, "camera_z_m", J.Double),
        CameraShare = J.Val(c, "camera_share", J.Double),
        CeilingGuard = J.Val(c, "ceiling_guard", J.Bool) ?? true,
        BackGuard = J.Val(c, "back_guard", J.Bool) ?? true,
        Outdoor = J.Val(c, "outdoor", J.Bool) ?? false,
    };

    public JSONValue ToJSON()
    {
        var o = new Dictionary<string, JSONValue>
        {
            ["width_m"] = WidthM, ["ceiling_m"] = CeilingM, ["room_depth_m"] = RoomDepthM, ["deck_m"] = DeckM,
            ["deck_scaffold"] = DeckScaffold, ["dj_floor"] = DjFloor, ["ceiling_guard"] = CeilingGuard, ["back_guard"] = BackGuard, ["outdoor"] = Outdoor,
        };
        if (RoomWidthM is { } w) o["room_width_m"] = w;
        if (RoomBackM is { } b) o["room_back_m"] = b;
        if (DjYM is { } dj) o["dj_y_m"] = dj;
        if (CameraXM is { } cx) o["camera_x_m"] = cx;
        if (CameraYM is { } cy) o["camera_y_m"] = cy;
        if (CameraZM is { } cz) o["camera_z_m"] = cz;
        if (CameraShare is { } cs) o["camera_share"] = cs;
        return JSONValue.Of(o);
    }
}

public enum FixtureKind { Head, Laser, Blinder, Par, Strobe, Smoke, Other }

public static class FixtureKinds
{
    public static FixtureKind Parse(string s) => s switch
    {
        "head" => FixtureKind.Head, "laser" => FixtureKind.Laser, "blinder" => FixtureKind.Blinder, "par" => FixtureKind.Par,
        "strobe" => FixtureKind.Strobe, "smoke" => FixtureKind.Smoke, _ => FixtureKind.Other,
    };

    public static string RawValue(this FixtureKind k) => k.ToString().ToLowerInvariant();
}

/// A bee eye's front this frame: how fast it turns (turns per second, negative the other way) and each lens's light.
public sealed record BeeState(float Turns, float[] Lit)
{
    public bool Equals(BeeState? o) => o is not null && Turns == o.Turns && Lit.SequenceEqual(o.Lit);

    public override int GetHashCode() => HashCode.Combine(Turns, Lit.Length);
}

/// One light element as the visualiser sees it (a fixture can have several, e.g. a multi-cell bar).
public sealed record FixtureInfo
{
    public string Id { get; set; }
    public FixtureKind Kind { get; set; }
    public string Label { get; set; }
    public Vec3 Pos { get; set; }
    public string Mount { get; set; }
    public double BeamDeg { get; set; }
    public double BeamWide { get; set; }
    /// Its light against the reference beam (BeamLight), and its field angle as a multiple of the beam angle.
    public double Flux { get; set; } = 1;
    public double Field { get; set; } = BeamLight.Field;
    // drawing facts (newer engines): the fixture it belongs to, its housing, rotation, cells, static aim
    public string? Fixture { get; set; }
    public string? Body { get; set; }
    public double Rot { get; set; }
    public double[]? Size { get; set; }
    public int? Cells { get; set; }
    public double? Length { get; set; }
    public Vec3? Dir { get; set; }
    /// Base → head (moving heads): down when hanging, up on a stand, out of a truss face when side-mounted.
    public Vec3? Up { get; set; }
    /// The truss it is clamped to (nil: on the floor, or on its own stand).
    public string? Truss { get; set; }
    /// A bee eye's lenses: a honeycomb on its front, a narrow beam each (null: one lens).
    public int? Lenses { get; set; }
    /// One light of a fixture made of several (a GigBAR's par, derby, mover): the set's fixture it belongs to.
    public string? PartOf { get; set; }

    public FixtureInfo(string id, FixtureKind kind, string label, Vec3 pos, string mount, double beamDeg, double? beamWide = null)
    {
        Id = id; Kind = kind; Label = label; Pos = pos; Mount = mount; BeamDeg = beamDeg; BeamWide = beamWide ?? beamDeg;
    }

    static Vec3? Vector(JsonElement c, string key) =>
        J.Ref(c, key, J.ArrayOf(J.Double)) is { Length: 3 } d ? new Vec3(d[0], d[1], d[2]) : null;

    public static FixtureInfo From(JsonElement c)
    {
        var id = J.Req(c, "id", J.String);
        var p = J.Req(c, "pos", J.ArrayOf(J.Double));
        var beamDeg = J.Val(c, "beam_deg", J.Double) ?? 25;
        return new FixtureInfo(id, J.Ref(c, "kind", J.String) is { } k ? FixtureKinds.Parse(k) : FixtureKind.Other,
            J.Ref(c, "label", J.String) ?? id, new Vec3(p[0], p[1], p.Length > 2 ? p[2] : 0),
            J.Ref(c, "mount", J.String) ?? "stand", beamDeg, J.Val(c, "beam_wide", J.Double) ?? beamDeg)
        {
            Flux = J.Val(c, "flux", J.Double) ?? 1,
            Field = J.Val(c, "field", J.Double) ?? BeamLight.Field,
            Fixture = J.Ref(c, "fixture", J.String),
            Body = J.Ref(c, "body", J.String),
            Rot = J.Val(c, "rot", J.Double) ?? 0,
            Size = J.Ref(c, "size", J.ArrayOf(J.Double)),
            Cells = J.Val(c, "cells", J.Int),
            Length = J.Val(c, "length", J.Double),
            Dir = Vector(c, "dir"),
            Up = Vector(c, "up"),
            Truss = J.Ref(c, "truss", J.String),
            Lenses = J.Val(c, "lenses", J.Int),
            PartOf = J.Ref(c, "part_of", J.String),
        };
    }

    /// What the Swift encoder writes (the basic fields only).
    public JSONValue ToJSON() => JSONValue.Of(new Dictionary<string, JSONValue>
    {
        ["id"] = Id, ["kind"] = Kind.RawValue(), ["label"] = Label,
        ["pos"] = JSONValue.Of([Pos.X, Pos.Y, Pos.Z]), ["mount"] = Mount,
        ["beam_deg"] = BeamDeg, ["beam_wide"] = BeamWide, ["flux"] = Flux, ["field"] = Field,
    });
}

/// What the director decided for one phrase. The well-known fields are typed; everything is also kept in
/// `Fields` (the vocabulary grows on the Python side without the app having to follow).
public sealed class Decision
{
    public int Phrase { get; init; }
    public double Start { get; init; }
    public double End { get; init; }
    public string Section { get; init; } = "groove";
    public string Palette { get; init; } = "cool";
    public int Intensity { get; init; } = 1;
    public string Source { get; init; } = "rules";
    public double DropScore { get; init; }
    public string? Screen { get; init; }
    public string Prompt { get; init; } = "";
    public IReadOnlyDictionary<string, double> Confidence { get; init; } = new Dictionary<string, double>();
    public IReadOnlyDictionary<string, IReadOnlyDictionary<string, double>> Probabilities { get; init; } =
        new Dictionary<string, IReadOnlyDictionary<string, double>>();
    public IReadOnlyDictionary<string, JSONValue> Fields { get; init; } = new Dictionary<string, JSONValue>();

    public int Id => Phrase;

    static Dictionary<string, double> Numbers(JSONValue? v) =>
        (v?.Object ?? new Dictionary<string, JSONValue>())
        .Where(p => p.Value.Number is not null).ToDictionary(p => p.Key, p => p.Value.Number!.Value);

    public static Decision From(JsonElement e)
    {
        if (e.ValueKind != JsonValueKind.Object) throw new JsonException("a decision is an object");
        var all = J.Dict(e, JSONValue.From);
        JSONValue? F(string k) => all.GetValueOrDefault(k);
        return new Decision
        {
            Fields = all,
            Phrase = (int)(F("phrase")?.Number ?? 0),
            Start = F("start")?.Number ?? 0,
            End = F("end")?.Number ?? 0,
            Section = F("section")?.String ?? "groove",
            Palette = F("palette")?.String ?? "cool",
            Intensity = (int)(F("intensity")?.Number ?? 1),
            Source = F("source")?.String ?? "rules",
            DropScore = F("drop_score")?.Number ?? 0,
            Screen = F("screen")?.String,
            Prompt = F("prompt")?.String ?? "",
            Confidence = Numbers(F("confidence")),
            Probabilities = (F("probabilities")?.Object ?? new Dictionary<string, JSONValue>())
                .Where(p => p.Value.Object is not null)
                .ToDictionary(p => p.Key, p => (IReadOnlyDictionary<string, double>)Numbers(p.Value)),
        };
    }

    /// What plays in a phrase Astra wrote, line by line, in its own words.
    public IReadOnlyList<(string Name, string Value)> Rows =>
        [.. (Fields.GetValueOrDefault("rows")?.Array ?? []).Select(r => r.Array).Where(r => r is { Count: 2 })
            .Select(r => (r![0].Text, r[1].Text))];

    /// The colours it plays: its own (a phrase Astra wrote), else its palette's.
    public IReadOnlyList<Vector3> Swatches
    {
        get
        {
            var own = (Fields.GetValueOrDefault("colours")?.Array ?? [])
                .Select(c => (c.Array ?? []).Select(v => (float)(v.Number ?? 0)).ToArray())
                .Where(v => v.Length == 3).Select(v => new Vector3(v[0], v[1], v[2])).ToList();
            return own.Count > 0 ? own : Palettes.Colors(Palette);
        }
    }

    public string this[string key] => Fields.GetValueOrDefault(key)?.Text ?? "–";
}

public sealed partial class Hello
{
    public string Track { get; init; } = "";
    public double Duration { get; init; }
    public double Bpm { get; init; } = 120;
    public string Director { get; init; } = "rules";
    public IReadOnlyList<FixtureInfo> Fixtures { get; init; } = [];
    public Stage Stage { get; init; } = new();
    public IReadOnlyList<Decision> Plan { get; init; } = [];
    /// The phrases GPT-6.3 Astra cut itself, when it wrote the timecode show that plays (empty: ours are shown).
    public IReadOnlyList<Decision> Written { get; init; } = [];
    /// The phrases the app lists: of the show that plays, else of the plan. (The LED wall keeps to the plan.)
    public IReadOnlyList<Decision> Phrases => Written.Count > 0 ? Written : Plan;
    /// The listed phrase that plays: `i` is the plan's own.
    public int Listed(int i, double t) => Written.Count > 0 ? PhraseIndex(t) ?? 0 : i;
    public double MaxFlashHz { get; init; } = 4;
    public IReadOnlyList<double> Energy { get; init; } = [];
    public bool Screen { get; init; }
    /// The LED wall's pixels, when the rig gives them (its shape).
    public IReadOnlyList<int>? ScreenPx { get; init; }
    /// The LED wall's shape, width over height (16:9 without its pixels).
    public double ScreenAspect => ScreenShape.Aspect(ScreenPx is { } p ? (p[0], p[1]) : null);
    /// The phrase of the drop the LED wall counts into (3-2-1 DROP!): a rare moment, once or twice a night.
    public int? Countdown { get; init; }
    public IReadOnlyList<Truss> Trusses { get; init; } = [];
    public IReadOnlyList<Zone> Zones { get; init; } = [];
    /// What kind of music (one word), where that came from (you, ai, tag, audio), and the program it gets.
    public string Genre { get; init; } = "";
    public string GenreSource { get; init; } = "";
    public string Program { get; init; } = "";
    /// The genre whose house style the plan follows: in a live set the set's genre, which can differ.
    public string Style { get; init; } = "";
    /// The pictures on the heads' gobo wheels; a frame's `gobo` points into this list.
    public IReadOnlyList<GoboPicture> Gobos { get; init; } = [];

    public static Hello From(JsonElement c) => new()
    {
        Track = J.Ref(c, "track", J.String) ?? "",
        Duration = J.Val(c, "duration", J.Double) ?? 0,
        Bpm = J.Val(c, "bpm", J.Double) ?? 120,
        Director = J.Ref(c, "director", J.String) ?? "rules",
        Fixtures = J.Ref(c, "fixtures", J.ArrayOf(FixtureInfo.From)) ?? [],
        Stage = J.Ref(c, "stage", Stage.From) ?? new Stage(),
        Plan = J.Ref(c, "plan", J.ArrayOf(Decision.From)) ?? [],
        Written = J.Try(() => J.Ref(c, "written", J.ArrayOf(Decision.From))) ?? [],
        MaxFlashHz = J.Val(c, "max_flash_hz", J.Double) ?? 4,
        Energy = J.Ref(c, "energy", J.ArrayOf(J.Double)) ?? [],
        Screen = J.Val(c, "screen", J.Bool) ?? false,
        ScreenPx = J.Try(() => J.Ref(c, "screen_px", J.ArrayOf(J.Int))) is { Length: 2 } px && px.All(v => v > 0) ? px : null,
        Countdown = J.Try(() => J.Val(c, "countdown", J.Int)),
        Trusses = J.Try(() => J.Ref(c, "trusses", J.ArrayOf(Truss.From))) ?? [],
        Genre = J.Try(() => J.Ref(c, "genre", J.String)) ?? "",
        GenreSource = J.Try(() => J.Ref(c, "genre_source", J.String)) ?? "",
        Program = J.Try(() => J.Ref(c, "program", J.String)) ?? "",
        Style = J.Try(() => J.Ref(c, "style", J.String)) ?? "",
        Zones = J.Try(() => J.Ref(c, "zones", J.ArrayOf(Zone.From))) ?? [],
        Gobos = J.Try(() => J.Ref(c, "gobos", J.ArrayOf(GoboPicture.From))) ?? [],
    };

    [GeneratedRegex(@"^Deck \w+:\s*")]
    private static partial Regex DeckPrefix();

    /// The track title without the "Deck A: " prefix and the file extension.
    public string Title
    {
        get
        {
            var t = DeckPrefix().Replace(Track, "", 1);
            // NSString.deletingPathExtension: only an extension after the last "/", never a leading dot alone
            var slash = t.LastIndexOf('/');
            var dot = t.LastIndexOf('.');
            return dot > slash + 1 ? t[..dot] : t;
        }
    }

    public int? PhraseIndex(double t)
    {
        for (var i = Phrases.Count - 1; i >= 0; i--)
            if (Phrases[i].Start <= t) return i;
        return null;
    }
}

/// What is ready for a track in live mode: analysis, separated instruments, AI plan.
public sealed record TrackStatus
{
    public string? Analysis { get; init; }
    public string? Stems { get; init; }
    public string? Ai { get; init; }
    /// The model asked for its plan ("astra": GPT-6.3 Astra listens to the track).
    public string? AiModel { get; init; }
    /// GPT-6.3 Astra listens to the track, to direct it; the show that plays meanwhile is another's.
    public bool AstraListens => Ai == "running" && AiModel == "astra";
    public int? AiDone { get; init; }
    public int? AiTotal { get; init; }
    public string? Lights { get; init; }
    public int? Elapsed { get; init; }
    /// Its show is being written for this rig (the plan is there).
    public bool? Writing { get; init; }
    public string? Stream { get; init; }  // a streamed track ("spotify"): its local copy is fetched first
    public string? Copy { get; init; }
    /// The song's timecode show: "waiting" for its turn, "running" while it is written, "done", "failed"; the step it
    /// is at (of TimecodeSteps) and what that is; TimecodeFrom "written" (now, and saved) or "saved" (stored).
    public string? Timecode { get; init; }
    public int? TimecodeStep { get; init; }
    public int? TimecodeSteps { get; init; }
    public string? TimecodeText { get; init; }
    public string? TimecodeFrom { get; init; }
    /// Who wrote it, while GPT-6.3 Astra may (an experiment): "astra", "amadeus", or "listening" (Amadeus' own plays
    /// while Astra listens); empty when the experiment is off.
    public string? TimecodeBy { get; init; }

    public static TrackStatus From(JsonElement c) => new()
    {
        Analysis = J.Ref(c, "analysis", J.String), Stems = J.Ref(c, "stems", J.String), Ai = J.Ref(c, "ai", J.String),
        AiModel = J.Ref(c, "ai_model", J.String), AiDone = J.Val(c, "ai_done", J.Int), AiTotal = J.Val(c, "ai_total", J.Int), Lights = J.Ref(c, "lights", J.String),
        Elapsed = J.Val(c, "elapsed", J.Int), Stream = J.Ref(c, "stream", J.String), Copy = J.Ref(c, "copy", J.String),
        Timecode = J.Ref(c, "timecode", J.String), TimecodeStep = J.Val(c, "timecode_step", J.Int),
        TimecodeSteps = J.Val(c, "timecode_steps", J.Int), TimecodeText = J.Ref(c, "timecode_text", J.String),
        TimecodeFrom = J.Ref(c, "timecode_from", J.String), TimecodeBy = J.Ref(c, "timecode_by", J.String), Writing = J.Val(c, "writing", J.Bool),
    };
}

public sealed record DeckInfo
{
    public int Deck { get; init; }
    public string Track { get; init; } = "";
    public double Vol { get; init; }
    public bool Play { get; init; }
    public bool Ready { get; init; }
    public TrackStatus? Status { get; init; }
    public string? Genre { get; init; }
    /// "unknown": nothing but its tempo to go by (Genre is empty then).
    public string? GenreSource { get; init; }
    public string? Style { get; init; }
    /// This song plays as a timecode show, a setting of the song (null: no file to write one from yet).
    public bool? Timecode { get; init; }
    public int Id => Deck;

    /// How the song's timecode show stands, for its button.
    public TimecodeState TimecodeState => Timecode != true ? TimecodeState.Off : Status?.Timecode switch
    {
        "failed" => TimecodeState.Failed,
        "running" => TimecodeState.Writing,
        "done" => Status.TimecodeBy == "listening" ? TimecodeState.AstraComing : TimecodeState.Ready,
        _ => TimecodeState.Waiting,
    };

    public static DeckInfo From(JsonElement c) => new()
    {
        Deck = J.Req(c, "deck", J.Int), Track = J.Req(c, "track", J.String), Vol = J.Req(c, "vol", J.Double),
        Play = J.Req(c, "play", J.Bool), Ready = J.Req(c, "ready", J.Bool), Status = J.Ref(c, "status", TrackStatus.From),
        Genre = J.Ref(c, "genre", J.String), GenreSource = J.Try(() => J.Ref(c, "genre_source", J.String)), Style = J.Ref(c, "style", J.String),
        Timecode = J.Val(c, "timecode", J.Bool),
    };
}

/// AstraComing: Amadeus' own plays, GPT-6.3 Astra's is on its way (an experiment).
public enum TimecodeState { Off, Waiting, Writing, AstraComing, Ready, Failed }

/// A song that plays as a timecode show (amadeus/timecode/songs.py); Saved: its show is written for this set on this rig.
public sealed record TimecodeSong(string Id, string Title, bool Saved)
{
    public static TimecodeSong From(JsonElement c) => new(J.Req(c, "id", J.String), J.Req(c, "title", J.String), J.Req(c, "saved", J.Bool));
}

/// A gobo picture from the fixture libraries (amadeus/library/gobos.py): how much light it lets through.
public sealed record GoboPicture
{
    public string Key { get; init; } = "";
    /// Base64 PNG (a metal gobo, grey) or JPEG (a glass gobo, in colour).
    public string Img { get; init; } = "";
    /// dots, shapes, rings, curves or figure (a picture or words).
    public string Style { get; init; } = "";

    public static GoboPicture From(JsonElement c) => new()
    {
        Key = J.Req(c, "key", J.String), Img = J.Req(c, "img", J.String), Style = J.Req(c, "style", J.String),
    };
}

/// The gobo in a moving head's beam this frame (amadeus/engine/realism.py).
/// Picture and Next: the picture in the beam and the next one on the wheel (indices into Hello.Gobos; -1: the open
/// hole). Slide: how far the wheel has turned towards the next picture, 0..1. Turn: the gobo turning in its slot,
/// turns per second, minus the other way. Shake: wobbles per second (0: still). Prism: a prism splits the gobo beam
/// into three.
/// Over it: a second wheel's gobo (LayerPicture -1 none, -2 one without a picture; LayerScroll gobos per second, ±)
/// and an animation wheel turning in front (AnimationTurn turns per second, ±).
public readonly record struct GoboState(int Picture, int Next = -1, float Slide = 0, float Turn = 0, float Shake = 0,
                                        bool Prism = false, int LayerPicture = -1, float LayerScroll = 0, bool Animation = false,
                                        float AnimationTurn = 0);

/// One laser beam: direction from the laser, colour and brightness.
public readonly record struct LaserBeam(Vector3 Dir, Vector3 Color, float Bright);

/// The show arc (live mode): the night's clock, the stage the music is in, and the knobs
/// (amadeus/show/arc.py). Every value is 0..1; `Manual` names the knobs the operator holds.
public sealed record ArcStatus
{
    public bool On { get; init; }
    public double Length { get; init; }
    /// Seconds since the operator started the night (nil: the night hasn't started).
    public double? Elapsed { get; init; }
    /// Whether the night runs (false: the arc stands by in one stage until Start Night; nil: an older engine,
    /// whose night starts with the music).
    public bool? Running { get; init; }
    public string Stage { get; init; } = "";
    /// [key, name] per stage, named for the event.
    public IReadOnlyList<IReadOnlyList<string>> Stages { get; init; } = [];
    public string Event { get; init; } = "";
    /// [key, title] per event type.
    public IReadOnlyList<IReadOnlyList<string>> Events { get; init; } = [];
    public bool Locked { get; init; }
    /// The operator picked the stage the night is in (the arc carries on from there; null: an older engine).
    public bool? Picked { get; init; }
    /// The stages the arc won't go back to now: the ones before the operator's pick (null: an older engine).
    public IReadOnlyList<string>? Closed { get; init; }
    public double Heat { get; init; }
    public double Trend { get; init; }
    public double? Bpm { get; init; }
    public double? BaseBpm { get; init; }
    public IReadOnlyDictionary<string, double> Values { get; init; } = new Dictionary<string, double>();
    public IReadOnlyList<string> Manual { get; init; } = [];
    public int Groups { get; init; }
    public int Playing { get; init; }
    /// The heads' movement the plans are calmed to: 0 calm, 1 moderate, 2 as the director planned.
    public int? MovementLevel { get; init; }
    /// How many phrases a look is held (1: every phrase as the director planned it).
    public int? Hold { get; init; }
    /// How many hazers the set has (the haze push is offered when it has any).
    public int? Hazers { get; init; }
    /// The operator's haze push (null: the show hazes by itself).
    public HazePush? Haze { get; init; }
    /// The song that leads the mix plays as a timecode show.
    public bool? Timecode { get; init; }
    /// The DJ's named show: a fixed style for the set ("": none; null: an engine without named shows).
    public string? Named { get; init; }
    /// The named shows the engine offers, per genre.
    public IReadOnlyList<NamedShow>? NamedShows { get; init; }
    /// The operator's intensity level, 1 … `Levels` (2: the show as designed; null: an engine without levels).
    public int? Level { get; init; }
    public int? Levels { get; init; }
    /// Uncle Joe: the uplighting never goes dark (null: an engine without it).
    public bool? UncleJoe { get; init; }
    /// How many wall uplighters the rig has (Uncle Joe is offered when it has any).
    public int? Uplighters { get; init; }
    /// The operator's show preferences, in order (amadeus/show/prefs.py; null: an engine without them).
    public IReadOnlyList<ShowPref>? Prefs { get; init; }
    /// The tracks being planned again after a change, or the playing track's new plan waiting for the next phrase
    /// (null: nothing on its way).
    public Replan? Replan { get; init; }

    /// The operator's Ambience (amadeus/engine/ambience.py) is on: slow light, whatever the intensity level.
    public bool Ambience => (Prefs ?? []).Any(p => p.Name == "ambience" && p.Value == "on");
    /// The operator's Sequencing at Boost: lights taking turns in every energetic part (Ambience rests it).
    public bool SequencingBoost => !Ambience && (Prefs ?? []).Any(p => p.Name == "sequencing" && p.Value == "boost");

    public string StageName => Stages.FirstOrDefault(s => s.Count > 0 && s[0] == Stage) is { Count: > 0 } s ? s[^1] : Stage;
    public double? Remaining => Elapsed is { } e ? Length - e : null;
    /// The night waits for the operator: the stage stays where it is until Start Night.
    public bool StandingBy => Running == false;
    /// The stage is the operator's pick (the music hasn't moved the night on from it yet).
    public bool IsPicked => Picked == true;
    /// The named show that plays, if any.
    public NamedShow? NamedShow => NamedShows?.FirstOrDefault(s => s.Key == Named);

    public static ArcStatus From(JsonElement c)
    {
        var pairs = J.ArrayOf(J.ArrayOf(J.String));
        return new ArcStatus
        {
            On = J.Req(c, "on", J.Bool), Length = J.Req(c, "length", J.Double), Elapsed = J.Val(c, "elapsed", J.Double),
            Running = J.Val(c, "running", J.Bool),
            Stage = J.Req(c, "stage", J.String), Stages = J.Req(c, "stages", pairs), Event = J.Req(c, "event", J.String),
            Events = J.Req(c, "events", pairs), Locked = J.Req(c, "locked", J.Bool),
            Picked = J.Val(c, "picked", J.Bool), Closed = J.Ref(c, "closed", J.ArrayOf(J.String)), Heat = J.Req(c, "heat", J.Double),
            Trend = J.Req(c, "trend", J.Double), Bpm = J.Val(c, "bpm", J.Double), BaseBpm = J.Val(c, "base_bpm", J.Double),
            Values = J.Req(c, "values", J.DictOf(J.Double)), Manual = J.Req(c, "manual", J.ArrayOf(J.String)),
            Groups = J.Req(c, "groups", J.Int), Playing = J.Req(c, "playing", J.Int),
            MovementLevel = J.Val(c, "movement_level", J.Int), Hold = J.Val(c, "hold", J.Int),
            Hazers = J.Val(c, "hazers", J.Int), Haze = J.Ref(c, "haze", HazePush.From),
            Timecode = J.Val(c, "timecode", J.Bool),
            Named = J.Ref(c, "named", J.String), NamedShows = J.Ref(c, "named_shows", J.ArrayOf(AmadeusKit.NamedShow.From)),
            Level = J.Val(c, "level", J.Int), Levels = J.Val(c, "levels", J.Int),
            UncleJoe = J.Val(c, "uncle_joe", J.Bool), Uplighters = J.Val(c, "uplighters", J.Int),
            Prefs = J.Ref(c, "prefs", J.ArrayOf(ShowPref.From)),
            Replan = J.Ref(c, "replan", AmadeusKit.Replan.From),
        };
    }

    public bool Equals(ArcStatus? o) =>
        o is not null && On == o.On && Length == o.Length && Elapsed == o.Elapsed && Stage == o.Stage
        && Stages.Count == o.Stages.Count && Stages.Zip(o.Stages).All(p => p.First.SequenceEqual(p.Second))
        && Event == o.Event && Events.Count == o.Events.Count && Events.Zip(o.Events).All(p => p.First.SequenceEqual(p.Second))
        && Locked == o.Locked && Picked == o.Picked
        && (Closed is null ? o.Closed is null : o.Closed is not null && Closed.SequenceEqual(o.Closed)) && Heat == o.Heat && Trend == o.Trend && Bpm == o.Bpm && BaseBpm == o.BaseBpm
        && Values.Count == o.Values.Count && Values.All(p => o.Values.TryGetValue(p.Key, out var v) && v == p.Value)
        && Manual.SequenceEqual(o.Manual) && Groups == o.Groups && Playing == o.Playing
        && MovementLevel == o.MovementLevel && Hold == o.Hold && Hazers == o.Hazers && Equals(Haze, o.Haze)
        && Timecode == o.Timecode && Named == o.Named && Level == o.Level && Levels == o.Levels
        && UncleJoe == o.UncleJoe && Uplighters == o.Uplighters
        && (Prefs is null ? o.Prefs is null : o.Prefs is not null && Prefs.SequenceEqual(o.Prefs)) && Replan == o.Replan
        && (NamedShows is null ? o.NamedShows is null : o.NamedShows is not null && NamedShows.SequenceEqual(o.NamedShows));

    public override int GetHashCode() => HashCode.Combine(Stage, Heat, Elapsed, Manual.Count, Values.Count);
}

/// A change on its way to the lights (amadeus/show/live.py, replan_status): "planning" (the tracks planned again),
/// or "waiting" (the playing track's new plan takes over as the next phrase starts, `In` seconds from now; null: in
/// its last phrase, the next track brings it).
public sealed record Replan
{
    public string State { get; init; } = "planning";
    public double? In { get; init; }

    public static Replan From(JsonElement c) => new() { State = J.Req(c, "state", J.String), In = J.Val(c, "in", J.Double) };
}

/// One of the operator's show preferences (amadeus/show/prefs.py): its steps (the first: the show's own way) and where
/// it stands, for the whole night.
public sealed record ShowPref
{
    public string Name { get; init; } = "";
    public IReadOnlyList<string> Steps { get; init; } = [];
    public string Value { get; init; } = "auto";
    /// The show's own way: its first step.
    public string Default => Steps.Count > 0 ? Steps[0] : "auto";
    public bool IsDefault => Value == Default;

    public static ShowPref From(JsonElement c) => new()
    {
        Name = J.Req(c, "name", J.String), Steps = J.Req(c, "steps", J.ArrayOf(J.String)), Value = J.Req(c, "value", J.String),
    };

    public bool Equals(ShowPref? o) => o is not null && Name == o.Name && Value == o.Value && Steps.SequenceEqual(o.Steps);
    public override int GetHashCode() => HashCode.Combine(Name, Value);
}

/// A named show (amadeus/director/style.py, NAMED): a style of its own within a genre, for a DJ's whole set.
public sealed record NamedShow
{
    public string Key { get; init; } = "";
    public string Title { get; init; } = "";
    public string Genre { get; init; } = "";

    public static NamedShow From(JsonElement c) => new()
    {
        Key = J.Req(c, "key", J.String), Title = J.Req(c, "title", J.String), Genre = J.Req(c, "genre", J.String),
    };
}

/// The operator's haze push: the hazers at `Level` for `Seconds`, then the room kept that hazy with bursts.
public sealed record HazePush
{
    public double Level { get; init; }
    public double Seconds { get; init; }
    /// How often a hold burst tops the haze up (null: as the room is said to clear).
    public double? Every { get; init; }
    /// "push" (for `Left` seconds more) or "hold".
    public string Mode { get; init; } = "";
    public double Left { get; init; }

    public static HazePush From(JsonElement c) => new()
    {
        Level = J.Req(c, "level", J.Double), Seconds = J.Req(c, "seconds", J.Double), Every = J.Val(c, "every", J.Double),
        Mode = J.Req(c, "mode", J.String), Left = J.Req(c, "left", J.Double),
    };
}

public sealed class Frame
{
    double _t;
    double? _bp;
    public double T { get => _t; init => _t = value; }
    public int Phrase { get; init; }
    /// The beat position (beat index + phase), when the engine sends it.
    public double? Bp { get => _bp; init => _bp = value; }
    /// Per element: [dimmer, r, g, b, white, pan, tilt]
    public float[][] Fx { get; init; } = [];
    public float[] Bands { get; init; } = [];
    /// While lights strobe: the share of the rig that does (X, 0..1) and its flash on the beat grid now (Y, 0 dark ..
    /// 1 lit). The LED wall flashes with it.
    public Vector2? Strobe { get; init; }
    public string?[] Beam { get; init; } = [];
    public Vector3?[] Dirs { get; init; } = [];
    public LaserBeam[]?[] Lz { get; init; } = [];
    /// Per element: the gobo in a head's beam (null: an open beam, or not a head).
    public GoboState?[] Gobo { get; init; } = [];
    /// Per element: a head's zoom, 0 tightest .. 1 widest (null: no zoom).
    public float?[] Zoom { get; init; } = [];
    /// Per element: the colour of a head's LED ring round the lens (null: off, or no ring).
    public Vector3?[] Ring { get; init; } = [];
    /// Per element: a bee eye's front, how fast it turns (turns/s, negative the other way) and each lens lit
    /// 0 .. 1 (null: not a bee eye).
    public BeeState?[] Bee { get; init; } = [];
    public IReadOnlyList<DeckInfo>? Decks { get; init; }
    /// What the laser guard did this frame: laser id → "zone 'Audience'" / "blanked (…)".
    public IReadOnlyDictionary<string, string>? LaserGuard { get; init; }
    /// VirtualDJ on another computer: the link's health.
    public LinkStatus? Link { get; init; }
    /// OpenAI refuses the key: the warning to show.
    public string? AiKey { get; init; }
    /// While the show waits: what the DJ software does, when the engine knows ("silent": open, sends nothing; "sending").
    public string? Dj { get; init; }
    /// A timecode show playing live: the expressive pads and the song's feel dial (amadeus/show/padlive.py).
    public PadStatus? Pads { get; init; }
    /// A status frame (Perform mode): time, phrase, decks; no fixtures.
    public bool Lite { get; init; }
    /// Each smoke machine's output now, 0..1 (element id → level).
    public IReadOnlyDictionary<string, float> Fog { get; init; } = new Dictionary<string, float>();
    /// The show arc (live mode).
    public ArcStatus? Arc { get; init; }

    public Frame() { }

    /// A copy at another moment of the show (Swift: `var f = frame; f.t = …; f.bp = …`), for the LED wall output's lead.
    public Frame At(double t, double? bp)
    {
        var f = (Frame)MemberwiseClone();
        f._t = t;
        f._bp = bp;
        return f;
    }

    /// A still frame made in the app (the rig editor's light test): fixtures lit, heads pointed.
    public Frame(float[][] fx, Vector3?[] dirs)
    {
        Fx = fx;
        Beam = dirs.Select(d => d is null ? null : "open").ToArray();
        Dirs = dirs;
        Lz = new LaserBeam[]?[fx.Length];
        Bee = [];
    }

    static Vector3? Direction(JsonElement e)
    {
        if (e.ValueKind == JsonValueKind.Null) return null;
        var d = J.Array(e, J.Float);
        return d.Length >= 3 ? new Vector3(d[0], d[1], d[2]) : null;
    }

    static GoboState? GoboOf(JsonElement e)
    {
        if (e.ValueKind == JsonValueKind.Null) return null;
        var g = J.Array(e, J.Float);
        if (g.Length < 6) return null;
        var more = g.Length >= 10;   // (an engine before the second wheel and the animation wheel sends six)
        return new GoboState((int)g[0], (int)g[1], g[2], g[3], g[4], g[5] > 0.5f, more ? (int)g[6] : -1, more ? g[7] : 0,
                             more && g[8] > 0.5f, more ? g[9] : 0);
    }

    static Vector3? RingOf(JsonElement e) => Direction(e);   // [r, g, b]: three numbers, read like a direction

    static BeeState? BeeOf(JsonElement e)
    {
        if (e.ValueKind == JsonValueKind.Null) return null;
        var b = J.Array(e, J.Float);
        return b.Length >= 2 ? new BeeState(b[0], b[1..]) : null;
    }

    static float? ZoomOf(JsonElement e) => e.ValueKind == JsonValueKind.Null ? null : J.Float(e);

    static LaserBeam[]? Beams(JsonElement e)
    {
        if (e.ValueKind == JsonValueKind.Null) return null;
        return J.Array(e, J.ArrayOf(J.Float))
            .Where(b => b.Length >= 7)
            .Select(b => new LaserBeam(new Vector3(b[0], b[1], b[2]), new Vector3(b[3], b[4], b[5]), b[6]))
            .ToArray();
    }

    public static Frame From(JsonElement c) => new()
    {
        T = J.Val(c, "t", J.Double) ?? 0,
        Phrase = J.Val(c, "phrase", J.Int) ?? 0,
        Bp = J.Val(c, "bp", J.Double),
        Fx = J.Ref(c, "fx", J.ArrayOf(J.ArrayOf(J.Float))) ?? [],
        Bands = J.Ref(c, "bands", J.ArrayOf(J.Float)) ?? [],
        Strobe = J.Try(() => J.Ref(c, "strobe", J.ArrayOf(J.Float))) is { Length: >= 2 } st ? new Vector2(st[0], st[1]) : null,
        Beam = J.Ref(c, "beam", J.ArrayOf(J.OrNull(J.String))) ?? [],
        Dirs = J.Ref(c, "dirs", J.ArrayOf(Direction)) ?? [],
        Lz = J.Ref(c, "lz", J.ArrayOf(Beams)) ?? [],
        Gobo = J.Try(() => J.Ref(c, "gobo", J.ArrayOf(GoboOf))) ?? [],
        Zoom = J.Try(() => J.Ref(c, "zoom", J.ArrayOf(ZoomOf))) ?? [],
        Ring = J.Try(() => J.Ref(c, "ring", J.ArrayOf(RingOf))) ?? [],
        Bee = J.Try(() => J.Ref(c, "bee", J.ArrayOf(BeeOf))) ?? [],
        Decks = J.Ref(c, "decks", J.ArrayOf(DeckInfo.From)),
        LaserGuard = J.Try(() => J.Ref(c, "guard", J.DictOf(J.String))),
        Link = J.Try(() => J.Ref(c, "link", LinkStatus.From)),
        AiKey = J.Try(() => J.Ref(c, "ai_key", J.String)),
        Dj = J.Try(() => J.Ref(c, "dj", J.String)),
        Lite = J.Val(c, "lite", J.Bool) ?? false,
        Fog = J.Try(() => J.Ref(c, "fog", J.DictOf(J.Float))) ?? new Dictionary<string, float>(),
        Arc = J.Try(() => J.Ref(c, "arc", ArcStatus.From)),
        Pads = J.Try(() => J.Ref(c, "pads", PadStatus.From)),
    };
}

/// The expressive pads of the timecode show playing live (amadeus/show/padlive.py): how many taps the song has
/// trained, what the engine read from them in the section playing, and the song's feel dial.
public sealed record PadStatus
{
    /// Taps trained on this song so far.
    public int Trained { get; init; }
    /// Taps since the last training (trained at the next section).
    public int Fresh { get; init; }
    /// What the engine read from the taps here ("following the snare · every note · punchy · sweeping"), or "".
    public string Says { get; init; } = "";
    /// The feel dial, 0 tranquil … 1 epic (null: Auto, heard from the song).
    public double? Feel { get; init; }
    /// The feel the show plays at (the dial, or what was heard); null while it is being written.
    public double? Heard { get; init; }
    /// A calm show (film score, ambient): the feel shapes it.
    public bool Calm { get; init; }

    public static PadStatus From(JsonElement c) => new()
    {
        Trained = J.Val(c, "trained", J.Int) ?? 0, Fresh = J.Val(c, "fresh", J.Int) ?? 0,
        Says = J.Ref(c, "says", J.String) ?? "", Feel = J.Val(c, "feel", J.Double), Heard = J.Val(c, "heard", J.Double),
        Calm = J.Val(c, "calm", J.Bool) ?? false,
    };
}

/// A message on the feed: a HelloMessage or a FrameMessage.
public abstract record FeedMessage
{
    public static FeedMessage? Decode(ReadOnlySpan<byte> utf8)
    {
        try
        {
            var reader = new Utf8JsonReader(utf8);
            using var doc = JsonDocument.ParseValue(ref reader);
            var root = doc.RootElement;
            string kind;
            try { kind = J.Req(root, "type", J.String); }
            catch (JsonException) { return null; }
            return kind switch
            {
                "hello" => J.Try(() => Hello.From(root)) is { } h ? new HelloMessage(h) : null,
                "frame" => J.Try(() => Frame.From(root)) is { } f ? new FrameMessage(f) : null,
                "glow" => J.Ref(root, "fx", J.ArrayOf(J.ArrayOf(J.Float))) is { } g ? new GlowMessage(g) : null,
                "timecode_songs" => J.Ref(root, "songs", J.ArrayOf(TimecodeSong.From)) is { } s ? new TimecodeSongsMessage(s) : null,
                _ => null,
            };
        }
        catch (JsonException) { return null; }
    }

    public static FeedMessage? Decode(string text) => Decode(Encoding.UTF8.GetBytes(text));
}

public sealed record HelloMessage(Hello Hello) : FeedMessage;

/// The songs that play as a timecode show.
public sealed record TimecodeSongsMessage(IReadOnlyList<TimecodeSong> Songs) : FeedMessage;

public sealed record FrameMessage(Frame Frame) : FeedMessage;
/// Perform Only: the lights in short, per half of the rig [level, r, g, b] (amadeus/show/feed.py Feed.glow).
public sealed record GlowMessage(float[][] Fx) : FeedMessage;
