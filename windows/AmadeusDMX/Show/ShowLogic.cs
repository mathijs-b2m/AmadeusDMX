// What the Show and Engine pages work out, apart from drawing it: the words, the numbers, the timeline's maths,
// the show arc's knobs and the messages they send. Plain C# (no WinUI): the kit's tests compile this file too.
using System.Globalization;
using System.Text.Json;
using AmadeusKit;

namespace AmadeusDMX;

/// A colour a view gives a value, by meaning (the view maps it to the theme: Tint.Green, the secondary text, …).
public enum Tone { Primary, Secondary, Green, Orange, Red, Yellow }

static class Num
{
    /// Swift's `Int(x.rounded())`: half away from zero.
    public static int Round(double x) => (int)Math.Round(x, MidpointRounding.AwayFromZero);

    /// Swift's `Int(x)`: towards zero.
    public static int Trunc(double x) => (int)Math.Truncate(x);

    public static string Pct(double v) => $"{Round(v * 100)}%";
}

// MARK: the night (NightCard)

/// One of the show arc's knobs, as the engine names it.
public sealed record Knob(string Id, string Title, string Symbol, string Help, bool Toggle = false)
{
    /// The knobs as a lighting director thinks of them: what is in play tonight, the character of each track,
    /// how hard the lights react, and the master level.
    public static IReadOnlyList<(string Title, IReadOnlyList<Knob> Knobs)> Sections =>
    [
        (L("In Play"), [
            new("groups", L("Light Groups"), "square.grid.2x2",
                L("How many groups of lights play: washes first, then the heads, the biggest group last. A group that hasn't played yet tonight is a surprise: it comes out on a drop. All the way down: none")),
            new("specials", L("Special Effects"), "sparkles",
                L("Lasers, strobes and blinders: in the box (off), out for the big moments only (the drops), or free (as the director plans them)")),
            new("screen", L("LED Wall"), "tv",
                L("The LED wall: below half only calm colour (no characters, words or psychedelics), at zero off")),
            new("smoke", L("Smoke"), "cloud.fog", L("How much of the planned smoke goes out")),
        ]),
        (L("Character"), [
            new("movement", L("Movement"), "arrow.up.and.down.and.arrow.left.and.right",
                L("How busy the heads are: calm (slow sweeps and circles, beams stay on), mid (no wild paths), full (the director's beat-locked jumps). Each change re-plans the tracks in a few seconds")),
            new("changes", L("Look Changes"), "rectangle.stack",
                L("How often the look changes within a song: low holds one look for up to eight phrases, high changes with every part the analysis finds. Re-plans the tracks in a few seconds")),
            new("colour", L("Colour Variety"), "paintpalette",
                L("How much colour moves: low keeps a palette for several phrases, high swaps every eight bars")),
        ]),
        (L("Reaction"), [
            new("response", L("Beat Response"), "waveform.path",
                L("How hard the lights hit with the beat: low glows and breathes, high punches every kick. A rig without moving heads keeps its calm warm-up wash while this is low")),
            new("drops", L("Drops"), "arrow.down.to.line",
                L("How big a drop lands: low a lift and (above a quarter) its own look; from a third a breath of darkness; full: blackout, bang, flash (as the director plans it)")),
            new("flashes", L("Flashes"), "bolt", L("White flash accents and strobes")),
        ]),
        (L("Level"), [
            new("intensity", L("Brightness"), "sun.max", L("The master: how bright the whole rig plays. All the way down: dark")),
        ]),
    ];

    public static IEnumerable<Knob> All => Sections.SelectMany(s => s.Knobs);
}

public static class Night
{
    /// 5400 s → "1:30" (hours and minutes).
    public static string Hm(double s)
    {
        var m = Math.Max(0, Num.Trunc(s / 60));
        return $"{m / 60}:{m % 60:00}";
    }

    /// 5400 s → "1:30:00".
    public static string Hms(double s)
    {
        var t = Math.Max(0, Num.Trunc(s));
        return $"{t / 3600}:{t % 3600 / 60:00}:{t % 60:00}";
    }

    /// Under the stage's name: how far the night is.
    public static string Clock(ArcStatus arc) =>
        arc.Elapsed is { } e ? L("{0} of {1}", Hm(e), Hm(arc.Length))
        : arc.StandingBy ? L("night not started · {0}", Hm(arc.Length)) : L("starts with the music · {0}", Hm(arc.Length));

    /// The stage a started night begins in.
    public static string FirstStage(ArcStatus arc) =>
        arc.Stages.Count > 0 && arc.Stages[0].Count > 0 ? arc.Stages[0][^1] : L("its first stage");

    /// The stage picker's help: until the night is started the show stays in the stage picked there.
    public static string StageHelp(ArcStatus arc) =>
        arc.StandingBy ? L("The stage the show plays in until you start the night. Pick another to play in that one")
        : L("The stage the night is in. Pick another to go there now (the arc carries on from there)");

    /// Under the stage row in the open card.
    public static string StageNote(ArcStatus arc) =>
        arc.StandingBy ? L("The show stays in this stage until you start the night")
        : arc.Locked ? L("Held: the arc stays in this stage")
        : arc.IsPicked ? L("Your pick: the arc carries on from here") : L("The music decides the stage");

    /// The Start Night button beside the stage (it stands where Hold does until the night is started).
    public static string StartHelp(ArcStatus arc) =>
        L("Start the night: the show goes to {0} and the clock starts. From there the music decides the stage", FirstStage(arc));

    /// The night settings' button: Start Night while the arc stands by, End Night while the night runs, New Night
    /// on an older engine (whose night starts with the music).
    public static string NightButton(ArcStatus arc) =>
        arc.StandingBy ? L("Start Night") : arc.Running == true ? L("End Night") : L("New Night");

    public static string NightButtonHelp(ArcStatus arc) =>
        arc.StandingBy ? L("Start the night: the show goes to its first stage and the clock starts. From there the music decides the stage")
        : arc.Running == true ? L("End the night: the clock stops and the show stays in one stage until you start a night again")
        : L("Start again: the clock waits for the music, the night begins with the warm-up");

    /// What that button sends.
    public static Dictionary<string, object> NightButtonMessage(ArcStatus arc) => arc.StandingBy ? ArcMessage.Start() : ArcMessage.Reset();

    /// Said for a few seconds when the night starts (here or from another screen): the stage it went to.
    /// Null when this change isn't the night starting.
    public static string? StartedNotice(bool wasStandingBy, ArcStatus now) =>
        wasStandingBy && !now.StandingBy && now.Running == true
            ? L("The night has started: the show is in {0} now. The music decides the stage from here.", now.StageName) : null;

    /// Said for a few seconds when the music moves a running night on by itself (not the operator's pick, not the
    /// night's start, not while held). Null otherwise.
    public static string? MovedOnNotice(ArcStatus was, ArcStatus now) =>
        was.Running == true && now.Running == true && was.Stage != now.Stage && !now.IsPicked && !now.Locked
            ? L("The arc moved on to {0}.", now.StageName) : null;

    /// How long that notice stays.
    public const double NoticeSeconds = 8;

    /// The countdown (nil before the night started); over the length: "+0:05:00".
    public static string? Countdown(ArcStatus arc) => arc.Remaining is { } left ? (left >= 0 ? Hms(left) : "+" + Hms(-left)) : null;

    public static bool Over(ArcStatus arc) => arc.Remaining is < 0;

    public static string Title(ArcStatus arc) => arc.On ? arc.StageName : L("Show Arc Off");

    public static string HeldHelp(ArcStatus arc) => arc.Manual.Count == 1 ? L("You hold 1 knob") : L("You hold {0} knobs", arc.Manual.Count);

    /// What a knob's row says at its right: its level, or what the level means for that knob.
    public static string KnobValue(Knob knob, ArcStatus arc, double value) => knob.Id switch
    {
        "movement" => new[] { L("calm"), L("mid"), L("full") }[Math.Min(2, Math.Max(0, arc.MovementLevel ?? 2))],
        "changes" => arc.Hold is { } h ? (h <= 1 ? L("all") : $"÷{h}") : "",
        "specials" => value < 0.25 ? L("box") : value < 0.75 ? L("drops") : L("free"),
        _ => $"{Num.Round(value * 100)}",
    };

    /// The knob's value as the arc has it (a knob the engine doesn't report: full).
    public static double KnobLevel(Knob knob, ArcStatus arc) => arc.Values.TryGetValue(knob.Id, out var v) ? v : 1;

    public static string KnobHelp(Knob knob, ArcStatus arc) =>
        knob.Id == "groups" ? L("{0} ({1} of {2} playing)", knob.Help, arc.Playing, arc.Groups) : knob.Help;

    public static string HeatSymbol(ArcStatus arc) => arc.Trend > 0.02 ? "arrow.up.right" : arc.Trend < -0.02 ? "arrow.down.right" : "arrow.right";

    public static string HeatHelp(ArcStatus arc) =>
        arc.BaseBpm is { } b
            ? L("How hot the mix runs: the tracks' energy and the tempo against tonight's warm-up tempo ({0} BPM). The stages are detected from it.", Num.Round(b))
            : L("How hot the mix runs: the tracks' energy and the tempo against tonight's warm-up tempo. The stages are detected from it.");

    /// The Timecode Songs line of the card, folded.
    public static string TimecodeSongsSummary(IReadOnlyList<TimecodeSong> songs) => songs.Count switch
    {
        0 => L("None"),
        1 => L("1 song"),
        _ => L("{0} songs", songs.Count),
    };

    public static string TimecodeSongLine(TimecodeSong song) => song.Saved ? L("Written for this set and rig") : L("Not written yet for this set and rig");

    /// The Intensity row's line: what the operator's level does.
    public static string LevelStatus(int level) => level switch
    {
        1 => L("Gentler: no strobing heads, calmer paths"),
        2 => L("The show as designed"),
        3 => L("Harder: the heads hit the kick, drops flash"),
        4 => L("Drops hammer, builds strobe, faster heads"),
        _ => L("All out: every look harder, fast heads, waves"),
    };

    public static string LevelHelp => L("How hard the show plays, whatever the knobs say: 2 is the show as designed, 1 a step gentler, 5 really intense (a lot of strobing, every look harder, the heads twice as fast, very fast waves now and then). Within the set's flash limit. Re-plans the tracks in a few seconds");

    /// The named show plays: one is picked and no timecode show plays (it waits for it).
    public static bool NamedShowPlaying(ArcStatus arc) => arc.NamedShow is not null && arc.Timecode != true;

    /// The Named Show row's line.
    public static string NamedShowStatus(ArcStatus arc) =>
        arc.NamedShow is not { } show ? L("Each track in its genre's style")
        : arc.Timecode == true ? L("Waits while the timecode show plays") : L("Every track in {0}, until you pick None", show.Title);

    /// The named shows' genres, in the engine's order (the menu's sections).
    public static IReadOnlyList<string> NamedShowGenres(IReadOnlyList<NamedShow> shows) => shows.Select(s => s.Genre).Distinct().ToList();

    /// The line under the intensity while a change is on its way: planned into the tracks, then waiting for the
    /// next phrase.
    public static string ReplanText(Replan r) =>
        r.State != "waiting" ? L("Re-planning the tracks…")
        : r.In is not { } s ? L("New plan starts with the next track")
        : s < 1 ? L("New plan starts now")
        : L("New plan starts with the next phrase, in {0} s", Num.Round(s));

    public static string ReplanHelp => L("A change you made (intensity, a knob, a preference) is planned into the tracks first, then the playing track takes it over as the next phrase starts, so the switch lands with the music");

    /// A show preference's name, a step's, the line under it and its tooltip (amadeus/show/prefs.py).
    public static string PrefTitle(string name) => name switch
    {
        "movement" => L("Movement"),
        "sequencing" => L("Sequencing"),
        "ambience" => L("Ambience"),
        _ => Formatting.Capitalized(name),
    };

    public static string PrefStep(string step) => step switch
    {
        "auto" => L("Auto"),
        "boost" => L("Boost"),
        "flowing" => L("Flowing"),
        "beat" => L("Beat"),
        "off" => L("Off"),
        "on" => L("On"),
        _ => Formatting.Capitalized(step),
    };

    public static string PrefStatus(ShowPref pref, bool timecode, bool ambience) => timecode ? L("Not in a timecode show: it plays its own")
        : ambience && pref.Name != "ambience" ? L("Rests while Ambience is on")
        : (pref.Name, pref.Value) switch
        {
            ("movement", "auto") => L("The director picks: mostly gliding, on the beat at peaks"),
            ("movement", "flowing") => L("Heads always glide, the lights play the rhythm"),
            ("movement", "beat") => L("Heads move on the beat, the faster the music the faster"),
            ("sequencing", "auto") => L("Now and then neighbouring lights take turns"),
            ("sequencing", "boost") => L("Lots of lights taking turns, in smaller groups, faster"),
            ("ambience", "off") => L("The show plays the music's beat"),
            ("ambience", "on") => L("Slow light: gobos, prisms and colours melt into each other"),
            _ => "",
        };

    public static string PrefHelp(string name) => name switch
    {
        "movement" => L("How the moving heads move with the music. Auto: the director chooses per part of a track: mostly smooth paths at a steady pace of their own, the same at any tempo, while the lights play the rhythm; now and then twice as fast; on the beat only where the music asks for it, like the peak of a drop (and moves that are steps by nature, like a swing or a bounce). Flowing: the heads always glide, never on the beat. Beat: every path lands on the beat and follows the tempo. Re-plans the tracks in a few seconds"),
        "sequencing" => L("How much of the music's rhythm runs through the lights as neighbours taking turns: lights next to each other alternate in colour or switch on and off, in 2 to 8 steps, alone or in groups. Auto: now and then, in a groove or a build-up. Boost: in every energetic part, faster and in smaller groups. Re-plans the tracks in a few seconds"),
        "ambience" => L("Slow, gentle light in place of the show on the beat: the heads glide, gobos, prisms and colours mix softly, and groups of lights take turns fading in and out. The music only sets the atmosphere, how full the light is and its colours: no hits, no drops, no strobes. The intensity level and the sequencing rest meanwhile. Best with a little haze. Re-plans the tracks in a few seconds"),
        _ => "",
    };

    public static string NamedShowHelp => L("A show with a style of its own, for a DJ who wants one look all set long: its colours, how the heads light and move. Every track is lit in it, whatever its genre. Takes a few seconds per track to prepare; the show keeps playing meanwhile.");

    /// The haze push's line: what the hazers do now.
    public static string HazeStatus(ArcStatus arc)
    {
        if (arc.Haze is not { } h) return L("The show hazes by itself");
        var pct = Num.Round(h.Level * 100);
        return h.Mode == "push" ? L("Pushing at {0} %: {1} s left", pct, Num.Round(h.Left)) : L("Holding the haze: a burst at {0} % every {1} s", pct, Num.Round(h.Every ?? 0));
    }

    // MARK: the night card's folds: one line each for what a folded part is set to

    /// The Haze fold's line.
    public static string HazeSummary(ArcStatus arc)
    {
        if (arc.Haze is not { } h) return L("the show hazes by itself");
        var pct = Num.Round(h.Level * 100);
        return h.Mode == "push" ? L("pushing {0} %, {1} s", pct, Num.Round(h.Left)) : L("holding at {0} %", pct);
    }

    /// The Night fold's line: the event and the length ("Club Night · 5:00"), and when the arc is off.
    public static string NightSummary(ArcStatus arc)
    {
        var ev = arc.Events.FirstOrDefault(e => e.Count > 0 && e[0] == arc.Event) is { Count: > 0 } found ? found[^1] : arc.Event;
        return arc.On ? $"{ev} · {Hm(arc.Length)}" : L("{0} · {1} · arc off", ev, Hm(arc.Length));
    }

    /// A night is between half an hour and twelve hours, a quarter of an hour per click.
    public const double Step = 900, MinLength = 1800, MaxLength = 12 * 3600;
    public static bool CanShorten(ArcStatus arc) => arc.Length > MinLength;
    public static bool CanLengthen(ArcStatus arc) => arc.Length < MaxLength;
}

/// A song's timecode show, switched over the feed: `{"type": "timecode", …}` (docs/protocols.md).
public static class TimecodeMessage
{
    /// The song on this deck, on or off (only while it is still on it).
    public static Dictionary<string, object> Deck(DeckInfo deck, bool on) =>
        new() { ["type"] = "timecode", ["deck"] = deck.Deck, ["track"] = deck.Track, ["on"] = on };
    /// A song of the list, off.
    public static Dictionary<string, object> Off(TimecodeSong song) => new() { ["type"] = "timecode", ["song"] = song.Id };
}

/// The messages the Night card sends the engine over the feed: `{"type": "arc", …}` (docs/protocols.md).
public static class ArcMessage
{
    public static Dictionary<string, object> Make(string key, object value) => new() { ["type"] = "arc", [key] = value };

    public static Dictionary<string, object> Knob(string id, double value) => Make("knob", new Dictionary<string, double> { [id] = value });
    public static Dictionary<string, object> Auto(string id) => Make("auto", id);          // a knob, or "all"
    public static Dictionary<string, object> Stage(string key) => Make("stage", key);
    public static Dictionary<string, object> Lock(bool on) => Make("lock", on);
    public static Dictionary<string, object> Length(double seconds) => Make("length_s", seconds);
    public static Dictionary<string, object> Event(string key) => Make("event", key);
    public static Dictionary<string, object> Enabled(bool on) => Make("enabled", on);
    /// Start the night: its first stage, the clock runs, the music decides the stages from there.
    public static Dictionary<string, object> Start() => Make("start", true);
    /// End the night: the arc stands by again (an older engine: a new night).
    public static Dictionary<string, object> Reset() => Make("reset", true);
    public static Dictionary<string, object> UncleJoe(bool on) => Make("uncle_joe", on);
    /// The DJ's named show by its key ("": none, each track in its genre's style).
    public static Dictionary<string, object> Named(string key) => Make("named", key);
    /// The operator's intensity level (1..5; 2: the show as designed).
    public static Dictionary<string, object> Level(int level) => Make("level", level);
    /// The operator's show preferences, by name: a step each ("auto": the show's own way).
    public static Dictionary<string, object> Prefs(Dictionary<string, string> steps) => Make("prefs", steps);
    /// Push the hazers at `level` (0..1) for `seconds`, then keep the room that hazy with a burst every `every`
    /// seconds; "auto" gives it back.
    public static Dictionary<string, object> Haze(double level, double seconds, double every) =>
        Make("haze", new Dictionary<string, double> { ["level"] = level, ["seconds"] = seconds, ["every"] = every });
    public static Dictionary<string, object> HazeAuto() => Make("haze", "auto");

    /// As it goes on the wire.
    public static string Json(Dictionary<string, object> m) => JsonSerializer.Serialize(m, SetupAPI.JsonOptions);
}

/// A knob's slider while it is dragged: it shows where you hold it, not the arc's (older) echo of it.
public sealed class KnobDraft
{
    public double? Draft { get; private set; }

    /// The value to show: the draft while there is one, else the arc's.
    public double Shown(double arcValue) => Draft ?? arcValue;

    public void Move(double v) => Draft = v;

    /// The drag ended (Swift's `onEditingChanged(false)`): the arc's value counts again.
    public void End() => Draft = null;
}

// MARK: the timeline (TimelineCard)

public static class Timeline
{
    public const double BarHeight = 12;
    public const double DropScore = 0.6;

    static double Dur(Hello h) => Math.Max(h.Duration, 1);

    /// Where a time is across the width.
    public static double X(double t, double duration, double width) => t / Math.Max(duration, 1) * width;

    /// The time at a point across the width (a click, the pointer).
    public static double Time(double x, double width, double duration) => width <= 0 ? 0 : x / width * duration;

    /// The playhead's left edge: the time's x, kept in the timeline, minus half its 2 px.
    public static double PlayheadX(double t, double duration, double width) =>
        width * Math.Min(1, Math.Max(0, t / Math.Max(duration, 1))) - 1;

    /// A phrase's bar: x, width (1 px gap; at least 1 px).
    public static (double X, double Width) Bar(Decision d, Hello h, double width)
    {
        var x0 = d.Start / Dur(h) * width;
        var x1 = d.End / Dur(h) * width;
        return (x0, Math.Max(1, x1 - x0 - 1));
    }

    /// The loudness curve above the bars: the points of its outline, from the baseline at the left to the
    /// baseline at the right (filled and stroked).
    public static IReadOnlyList<(double X, double Y)> Energy(IReadOnlyList<double> e, double width, double height)
    {
        if (e.Count <= 1) return [];
        var baseY = height - BarHeight - 3;
        var span = height - BarHeight - 6;
        var pts = new List<(double, double)>(e.Count + 2) { (0, baseY) };
        for (var i = 0; i < e.Count; i++) pts.Add((i / (double)(e.Count - 1) * width, baseY - e[i] * span));
        pts.Add((width, baseY));
        return pts;
    }

    public static IEnumerable<Decision> Drops(Hello h) => h.Phrases.Where(d => d.DropScore >= DropScore);

    /// What the header says for the phrase under the pointer.
    public static string Describe(Decision d) => d.Source == "astra" ? $"{Formatting.TimeString(d.Start)} · {d["role"]} · {d["heard"]}" :
        L("{0} · {1}{2} · pars {3} + {4} · heads {5} / {6} · {7}", Formatting.TimeString(d.Start), d.Section, d.DropScore >= DropScore ? " ⚡" : "",
          d["par_base"], d["par_accent"], d["movement"], d["aim"], d.Palette);
}

// MARK: now playing (NowPlayingCard, PerformBoard)

public static class NowPlaying
{
    public static Decision? At(Hello h, int i) => i >= 0 && i < h.Phrases.Count ? h.Phrases[i] : null;

    public static bool IsDrop(Decision next) => next.DropScore >= Timeline.DropScore || next.Section == "drop";

    /// Seconds to the next phrase (never negative).
    public static double Left(Decision next, double time) => Math.Max(0, next.Start - time);

    /// The "next" metric: "⚡ 12s" before a drop, else "12s".
    public static string NextValue(Decision next, double time) =>
        (IsDrop(next) ? "⚡ " : "") + $"{Num.Trunc(Left(next, time))}s";

    /// The Perform board's line: "⚡ drop in 12 s".
    public static string NextLine(Decision next, double time) =>
        (IsDrop(next) ? "⚡ " : "") + L("{0} in {1} s", next.Section, Num.Trunc(Left(next, time)));

    public static bool GuardIsSevere(string note) => note.StartsWith("blanked", StringComparison.Ordinal) || note.StartsWith("dark", StringComparison.Ordinal);

    /// The laser guard's notes, by laser.
    public static IEnumerable<(string Id, string Note)> Guard(IReadOnlyDictionary<string, string> g) =>
        g.OrderBy(p => p.Key, StringComparer.Ordinal).Select(p => (p.Key, p.Value));

    /// The Perform board's output line.
    public static string Output(SetSummary? set) =>
        set is null ? L("No set") : set.IsVirtual ? L("No lights in this set (visualiser only)") : set.OutputText;
}

// MARK: the decks (DecksCard)

public static class Decks
{
    public static string LinkLine(LinkStatus link) =>
        link.Up ? L("±{0:F0} ms · {1} lost", link.JitterMs, link.Lost) : L("link down");

    /// `settled`: no model's plan is coming (no key), so the rules' one is the show, not a quick one before it.
    public static string Lights(string l, bool settled = false) => l switch { "rules" when settled => L("rules"), "openai" => L("AI plan"), "astra" => L("Astra's plan"), "rules" => L("quick plan"), "tempo" => L("tempo groove"), "timecode" => L("timecode show"), "cinematic" => L("cinematic show"), _ => l };

    /// A preparation step, shown as its icon in its state's colour, with the time or count beside it while it
    /// works; the hover says which step and how it stands.
    public sealed record Step(string Title, string Icon, string? State, string? Extra = null, string? Note = null, string? Why = null)
    {
        /// `Why`: said in place of how it stands.
        public string Hint => Why is not null ? Why : NeedsPack ? L("Instruments: Instrument analysis isn't installed. Click to install it.") : Note is null ? Word : $"{Word} ({Note})";

        /// Grey because the optional pack that separates the instruments isn't there (the engine's only "n/a" for them).
        public bool NeedsPack => Icon == InstrumentsIcon && State == "n/a";
        public const string InstrumentsIcon = "slider.vertical.3";

        string Word => State switch
        {
            "done" => L("{0}: done", Title),
            "running" => L("{0}: working on it", Title),
            "failed" => L("{0}: failed", Title),
            "n/a" => L("{0}: not needed", Title),
            _ => L("{0}: waiting", Title),
        };

        public Tone Tone => State switch { "done" => Tone.Green, "running" => Tone.Orange, "failed" => Tone.Red, _ => Tone.Secondary };
    }

    /// Why no copy of a streamed track is coming at all, null when one is (or may be).
    static string? NoCopy(string service, string? copy) => copy switch
    {
        "off" => L("{0} copy: switched off. A streamed track plays its own show from a copy: Settings › Integrations › Streamed tracks.", service),
        "missing" => L("{0} copy: Streamed tracks isn't installed. Settings › General › Optional packs.", service),
        _ => null,
    };

    /// The chips for a deck's track: the streamed copy (if any), analysis, instruments, AI.
    public static IReadOnlyList<Step> Steps(TrackStatus s)
    {
        var steps = new List<Step>();
        if (s.Stream is { } stream) steps.Add(new(L("{0} copy", Formatting.Capitalized(stream)), "arrow.down.circle", s.Copy == "waiting" ? "running" : s.Copy, Why: NoCopy(Formatting.Capitalized(stream), s.Copy)));
        steps.Add(new(L("Analysis"), "waveform", s.Analysis));
        steps.Add(new(L("Instruments"), Step.InstrumentsIcon, s.Stems, s.Stems == "running" && s.Elapsed is { } e ? Formatting.TimeString(e) : null));
        if (s.Timecode == "running") return steps;  // (the song's Timecode switch says how far it is)
        if (s.Timecode is not null && s.Lights == "timecode")  // where it came from
            steps.Add(new(L("Timecode"), "metronome", s.Timecode, null,
                s.TimecodeFrom == "saved" ? L("from saved") : s.Timecode == "done" ? L("saved") : null));
        else
        {
            var deciding = s.Ai == "running" && s.Writing != true;  // (writing the show: the AI has decided every phrase)
            steps.Add(new(L("AI"), "sparkles", s.Ai == "running" && !deciding ? "done" : s.Ai, !deciding ? null : s.AstraListens ? L("Astra listening") : $"{s.AiDone ?? 0}/{s.AiTotal?.ToString(CultureInfo.InvariantCulture) ?? "…"}"));
            if (s.Writing == true) steps.Add(new(L("Show"), "pencil", "running", L("Writing the show")));
        }
        return steps;
    }

    /// The chips on the card: one mark once all is done, and the instruments beside it while their pack is missing.
    public static IReadOnlyList<Step> Shown(TrackStatus s)
    {
        var all = Steps(s);
        List<Step> shown = s.Timecode != "running" && GenreArt.Ready(all.Select(x => x.State)) ? [new(L("Ready"), "checkmark", "done"), .. all.Where(x => x.NeedsPack)] : [.. all];
        if (WrittenBy(s) is { } by) shown.Add(by);
        return shown;
    }

    /// Whose timecode show plays, while GPT-6.3 Astra may write them (Settings › Director, an experiment).
    static Step? WrittenBy(TrackStatus s) => s.Lights != "timecode" ? null : s.TimecodeBy switch
    {
        "astra" => new(L("Timecode"), "metronome", "done", L("by Astra")),
        "listening" => new(L("Timecode"), "metronome", "running", L("Astra listening")),
        "amadeus" => new(L("Timecode"), "metronome", "done", L("by Amadeus")),
        _ => null,
    };

    /// Beside the deck's Timecode switch: how far the song's show is (null: off, nothing to say). The song's usual show
    /// plays until it is ready.
    public static string? TimecodeStatus(DeckInfo d) => d.TimecodeState switch
    {
        TimecodeState.Waiting => L("Getting ready"),
        TimecodeState.Writing => L("Writing {0}/{1}", d.Status?.TimecodeStep ?? 0, d.Status?.TimecodeSteps ?? 4),
        TimecodeState.AstraComing => L("Astra's version is coming"),
        TimecodeState.Ready => L("Ready"),
        TimecodeState.Failed => L("Failed"),
        _ => null,
    };

    public static string TimecodeHint(DeckInfo d) => d.Timecode is null ? L("Timecode: possible once this song's file is here") : d.TimecodeState switch
    {
        TimecodeState.Waiting or TimecodeState.Writing => L("This song's timecode show is being made. Its usual show plays until it is ready."),
        TimecodeState.AstraComing => L("Amadeus' own timecode show for this song plays now. GPT-6.3 Astra is writing its version, which takes over as soon as its first part is there."),
        TimecodeState.Ready => L("This song plays as a timecode show, also the next time."),
        TimecodeState.Failed => L("This song's timecode show could not be written: its usual show plays."),
        _ => L("Off: this song plays its usual show. Switched on, it gets a timecode show, written for it on this rig, every hit and swell in time. Remembered for this song; every other song plays as usual."),
    };

    /// What the card is built from: it is rebuilt only when this changes. Without what moves in place, the volumes, the
    /// link's numbers, the preparation steps and the Timecode switches: a rebuild makes the picture and the switches
    /// blink. `banner`: the deck on it.
    public static string Shape(IReadOnlyList<DeckInfo> decks, LinkStatus? link, int? banner = null) =>
        $"{banner}#" + string.Join("|", decks.Select(d => $"{d.Deck}:{d.Track}:{d.Play}:{d.Genre}:{d.GenreSource}:{d.Style}:{d.Status is not null}"))
        + (link is null ? "" : $"#{link.Name}:{link.Up}:{string.Join(",", link.Fetching)}");

    /// What a deck's preparation steps show: their chips are made again only when this changes (not for every second
    /// the engine counts).
    public static string StepsShape(TrackStatus s) => $"{string.Join("|", Shown(s))}#{s.Lights}:{s.Ai == "n/a"}";
}

// MARK: the director (DirectorInspector)

public static class Director
{
    public static string Source(string s) => s switch
    {
        "openai" => L("AI (Decisions API)"),
        "openai+hold" => L("AI, unsure: held the look"),
        "rules" => L("Rules"),
        "astra" or "astra-director" => L("GPT-6.3 Astra, by ear"),
        _ when s.StartsWith("ollama", StringComparison.Ordinal) =>
            s.Contains("+hold", StringComparison.Ordinal) ? L("AI, unsure: held the look") : L("Local AI"),
        _ => s,
    };

    /// What a line of a phrase Astra wrote is about (timecode/reading.py names them).
    public static string Line(string name) => name switch
    {
        "Washes" => L("Washes"), "Heads" => L("Heads"), "Strobes" => L("Strobes"), "Movement" => L("Movement"),
        "Single cues" => L("Single cues"), "Riff" => L("Riff"), "Leads" => L("Leads"), "Light" => L("Light"),
        "Place" => L("Place"), "Beam" => L("Beam"), "Part" => L("Part"),
        _ => name,
    };

    /// Under a rules plan: why there are no probabilities (yet).
    public static string RulesNote(IReadOnlyList<DeckInfo> decks)
    {
        var st = decks.Select(d => d.Status).FirstOrDefault(s => s?.Lights == "rules");
        if (st?.Ai == "running" && st.Writing == true) return L("Quick plan for now: the AI has decided this track and its show is being written.");
        if (st?.AstraListens == true) return L("Quick plan for now: GPT-6.3 Astra listens to this track. Its show takes over when it is ready.");
        if (st?.Ai == "running")
            return L("Quick plan for now: the AI is still deciding this track ({0}/{1} phrases). It takes over when it is done.", st.AiDone ?? 0, st.AiTotal?.ToString(CultureInfo.InvariantCulture) ?? "…");
        if (st?.Stems == "running") return L("Quick plan for now: the instruments are separated first, then the AI decides.");
        if (st?.Ai == "failed") return L("OpenAI refused the API key: the rule-based director lights this track.");
        return L("The rule-based director has no probabilities. Choose an AI director in the set's settings to see how sure it is.");
    }

    /// The first decision with probabilities, its five likeliest choices.
    public static (string Title, IReadOnlyList<(string Key, double P)> Values)? BestProbabilities(Decision d)
    {
        foreach (var key in new[] { "par_accent", "movement", "section", "screen" })
            if (d.Probabilities.TryGetValue(key, out var p) && p.Count > 0)
                return (key.Replace('_', ' '), p.OrderByDescending(x => x.Value).Take(5).Select(x => (x.Key, x.Value)).ToList());
        return null;
    }

    /// A decision's value for people: "slow_sweep" → "slow sweep".
    public static string Value(Decision d, string key) => d[key].Replace('_', ' ');

    public static Tone Confidence(double v) => v >= 0.6 ? Tone.Green : v >= 0.4 ? Tone.Orange : Tone.Red;

    public static bool ShowsFeatured(Decision d) => d["featured"] != "–" && d["featured"].Length > 0;

    /// The field is there and says something other than its resting value (a decision shown only when it applies).
    public static bool Has(Decision d, string key, string besides) =>
        d.Fields.GetValueOrDefault(key) is { } v && v.Text.Length > 0 && v.Text != besides;

    /// The heads' clock as the night card's Movement says it.
    public static string Clock(string v) => v switch
    {
        "flow" => L("glide"),
        "flow_fast" => L("2× glide"),
        "beat" => L("on the beat"),
        _ => v.Replace('_', ' '),
    };

    /// The heads' pace when it isn't their own ("1.5×"); null at 1.
    public static string? Pace(Decision d) =>
        d.Fields.GetValueOrDefault("pace")?.Number is { } p && Math.Abs(p - 1) > 0.01 ? L("{0}×", Number(p, "0.#")) : null;

    /// How much of a drop the phrase is ("82%"); null when it is hardly one.
    public static string? Drop(Decision d) => d.DropScore > 0.05 ? Num.Pct(d.DropScore) : null;

    /// The phrase's brightness level (the director's dimmer, 0..3); null when it leaves it (below 0 or not sent).
    public static int? Brightness(Decision d) =>
        d.Fields.GetValueOrDefault("brightness")?.Number is { } b && b >= 0 ? (int)b : null;

    /// The rig has wall uplighters (its cells are a decision), or the director chose them anyway.
    public static bool ShowsWallCells(Decision d, ArcStatus? arc) => (arc?.Uplighters ?? 0) > 0 || Has(d, "wall_cells", "auto");

    public static bool Ambience(Decision d) => d.Fields.GetValueOrDefault("ambience")?.Bool == true;

    /// The phrase shown: the pinned one, else the one playing (always one of the plan's).
    public static int Shown(int? pinned, int playing, int count) => Math.Max(0, Math.Min(count - 1, pinned ?? playing));
}

// MARK: the genre (Genre.swift)

public static class Genre
{
    public static string Symbol(string genre) => genre switch
    {
        "cinematic" => "film.stack",
        "classical" => "music.quarternote.3",
        "ambient" => "cloud",
        "rock" or "metal" => "guitars",
        "hiphop" or "rnb" => "music.mic",
        "jazz" or "funk" => "music.note.list",
        "disco" => "sparkles",
        "hardstyle" => "bolt.fill",
        "hardcore" => "figure.run",
        "cumbia" or "afrobeats" or "amapiano" => "figure.dance",
        "dubstep" => "waveform.path",
        "pop" or "latin" or "reggaeton" => "music.note",
        _ => "waveform",
    };

    public static string Source(string s) => s switch
    {
        "you" => L("Your choice"),
        "ai" => L("From the artist and title (Decisions API)"),
        "tag" => L("From the file's genre tag"),
        "sound" => L("From its sound (EffNet-Discogs)"),
        _ => L("From the audio: how it sounds"),
    };

    /// Nothing but a tempo to go by (no AI answer, no tag, Genre recognition not installed): said, not guessed.
    public static bool Unknown(string genre, string source) => genre.Length == 0 && source == "unknown";
    public static string UnknownHelp => L("Amadeus can't tell this track's genre, so it gets the everyday show. Genre recognition (Settings › General › Optional packs) hears most genres, and an OpenAI API key (Settings › Director) knows them by artist and title.");

    static bool Restyled(string genre, string style) => style.Length > 0 && style != genre;

    /// "TECHNO"; "POP → HOUSE" when the set plays it in another genre's style.
    public static string Chip(string genre, string style) =>
        Restyled(genre, style) ? $"{genre.ToUpperInvariant()} → {style.ToUpperInvariant()}" : genre.ToUpperInvariant();

    public static string ChipHelp(string genre, string source, string style) =>
        Restyled(genre, style) ? L("Genre: {0}. {1}. Lit in the set's {2} style, so the set looks like one show.", genre, Source(source), style)
            : L("Genre: {0}. {1}.", genre, Source(source));
}

// MARK: the engine's log (EngineView)

public static class EngineLog
{
    /// The lines with the filter in them (any case), or all.
    public static IReadOnlyList<EngineProcess.LogLine> Filter(IReadOnlyList<EngineProcess.LogLine> log, string filter) =>
        filter.Length == 0 ? log : log.Where(l => l.Text.Contains(filter, StringComparison.CurrentCultureIgnoreCase)).ToList();

    /// The DMX trace shows at most this many lines at once (the filter looks through all that are kept).
    public const int TraceShown = 3000;

    /// The trace's lines on screen: those with the filter in them, the newest `TraceShown`.
    public static IReadOnlyList<EngineProcess.LogLine> Trace(IReadOnlyList<EngineProcess.LogLine> lines, string filter)
    {
        var match = Filter(lines, filter);
        return match.Count <= TraceShown ? match : match.Skip(match.Count - TraceShown).ToList();
    }

    /// A trace line has its own time in its text, and the engine's notes ("# …") stand back.
    public static Tone TraceTone(EngineProcess.LogLine l) => DMXTrace.IsNote(l) ? AmadeusDMX.Tone.Secondary : AmadeusDMX.Tone.Primary;

    public static Tone Tone(EngineProcess.LogLine l) =>
        l.IsError ? AmadeusDMX.Tone.Red : l.Text.Contains('✓') ? AmadeusDMX.Tone.Green : l.Text.Contains('⚠') ? AmadeusDMX.Tone.Orange : AmadeusDMX.Tone.Primary;

    public static string Empty(bool show) => show ? L("The Show Engine Hasn’t Run Yet") : L("Setup Service Not Started");

    public static string EmptyDetail(bool show) =>
        show ? L("Start a show (Ctrl+R) and its output appears here.") : L("It starts when the wizard or the rig tools need it.");

    /// How the list on screen follows the log: drop lines from its front (the log keeps its last 4000), add the
    /// new ones at its end; or, when the two no longer line up (cleared, a new filter), start again.
    public readonly record struct Change(bool Reset, int DropFront, IReadOnlyList<EngineProcess.LogLine> Append);

    public static Change Sync(IReadOnlyList<int> shown, IReadOnlyList<EngineProcess.LogLine> log, string filter)
    {
        var lines = Filter(log, filter);
        if (shown.Count == 0) return new(lines.Count > 0, 0, lines);
        if (lines.Count == 0) return new(true, 0, []);
        var first = lines[0].Id;
        var drop = 0;
        while (drop < shown.Count && shown[drop] < first) drop++;
        // what stays must be the start of the lines as they are now
        var kept = shown.Count - drop;
        if (kept > lines.Count) return new(true, 0, lines);
        for (var i = 0; i < kept; i++)
            if (lines[i].Id != shown[drop + i]) return new(true, 0, lines);
        return new(false, drop, lines.Skip(kept).ToList());
    }
}

// MARK: the DJ laptop (DJLinkSheet)

public static class PairingCode
{
    /// What the code field keeps of what is typed: digits, at most four.
    public static string Clean(string typed) => new([.. typed.Where(char.IsAsciiDigit).Take(4)]);

    public static bool CanConnect(string? chosen, string code) => chosen is not null && code.Length == 4;
}
