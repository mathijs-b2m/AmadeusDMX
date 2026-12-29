using System.Text.Json;
// The Show and Engine pages' logic (the app's Show/ShowLogic.cs): the night's clock and knobs, the messages to
// the engine, the timeline's maths, the words the cards use, the log's filter and follow.
using AmadeusDMX;

namespace AmadeusKit.Tests;

public class ShowLogicTests
{
    static ArcStatus Arc(string json) => ArcStatus.From(System.Text.Json.JsonDocument.Parse(json).RootElement);

    const string ArcJson = """
        {"on": true, "length": 18000, "elapsed": 3725, "stage": "peak",
         "stages": [["warmup", "Warm-up"], ["build", "Build"], ["peak", "Peak Time"]],
         "event": "club", "events": [["club", "Club Night"], ["wedding", "Wedding"]], "locked": false,
         "heat": 0.7, "trend": 0.05, "bpm": 127.6, "base_bpm": 118.4,
         "values": {"groups": 0.5, "specials": 0.2, "intensity": 0.875}, "manual": ["intensity"],
         "groups": 4, "playing": 2, "movement_level": 1, "hold": 4}
        """;

    [Fact]
    public void TheNightsClock()
    {
        Assert.Equal("1:30", Night.Hm(5400));
        Assert.Equal("0:00", Night.Hm(-20));
        Assert.Equal("1:02:05", Night.Hms(3725.9));
        var arc = Arc(ArcJson);
        Assert.Equal("1:02 of 5:00", Night.Clock(arc));
        Assert.Equal("3:57:55", Night.Countdown(arc));
        Assert.Equal("Peak Time", Night.Title(arc));
        Assert.False(Night.Over(arc));
        Assert.Equal("You hold 1 knob", Night.HeldHelp(arc));
        var before = arc with { Elapsed = null };
        Assert.Equal("starts with the music · 5:00", Night.Clock(before));
        Assert.Null(Night.Countdown(before));
        var over = arc with { Elapsed = 18300 };
        Assert.Equal("+0:05:00", Night.Countdown(over));
        Assert.True(Night.Over(over));
        Assert.Equal("Show Arc Off", Night.Title(arc with { On = false }));
        Assert.Equal(" (118 BPM). The stages are detected from it.", Night.HeatHelp(arc)[^44..]);
        Assert.Equal("arrow.up.right", Night.HeatSymbol(arc));
        Assert.Equal("arrow.right", Night.HeatSymbol(arc with { Trend = 0 }));
    }

    [Fact]
    public void TheNightStandsByUntilItIsStarted()
    {
        // an older engine (no `running`): its night starts with the music, the button is New Night
        var older = Arc(ArcJson) with { Elapsed = null };
        Assert.Equal("starts with the music · 5:00", Night.Clock(older));
        Assert.Equal("The music decides the stage", Night.StageNote(older));
        Assert.Equal("Held: the arc stays in this stage", Night.StageNote(older with { Locked = true }));
        Assert.StartsWith("The stage the night is in.", Night.StageHelp(older));
        Assert.Equal("New Night", Night.NightButton(older));
        Assert.StartsWith("Start again:", Night.NightButtonHelp(older));
        Assert.Equal("""{"type":"arc","reset":true}""", ArcMessage.Json(Night.NightButtonMessage(older)));

        // standing by: no clock, the stage stays, Start Night
        var waiting = older with { Running = false };
        Assert.Equal("night not started · 5:00", Night.Clock(waiting));
        Assert.Null(Night.Countdown(waiting));
        Assert.Equal("The show stays in this stage until you start the night", Night.StageNote(waiting));
        Assert.StartsWith("The stage the show plays in until you start the night.", Night.StageHelp(waiting));
        Assert.Equal("Warm-up", Night.FirstStage(waiting));
        Assert.Equal("Start the night: the show goes to Warm-up and the clock starts. From there the music decides the stage", Night.StartHelp(waiting));
        Assert.StartsWith("Start the night: the show goes to its first stage", Night.StartHelp(waiting with { Stages = [] }));
        Assert.Equal("Start Night", Night.NightButton(waiting));
        Assert.StartsWith("Start the night:", Night.NightButtonHelp(waiting));
        Assert.Equal("""{"type":"arc","start":true}""", ArcMessage.Json(Night.NightButtonMessage(waiting)));

        // running: the clock, End Night
        var started = waiting with { Running = true, Elapsed = 60, Stage = "warmup" };
        Assert.Equal("0:01 of 5:00", Night.Clock(started));
        Assert.Equal("End Night", Night.NightButton(started));
        Assert.StartsWith("End the night:", Night.NightButtonHelp(started));
        Assert.Equal("""{"type":"arc","reset":true}""", ArcMessage.Json(Night.NightButtonMessage(started)));

        // the notice: only when the night goes from standing by to running
        Assert.Equal("The night has started: the show is in Warm-up now. The music decides the stage from here.", Night.StartedNotice(true, started));
        Assert.Null(Night.StartedNotice(false, started));
        Assert.Null(Night.StartedNotice(true, waiting));
        Assert.Null(Night.StartedNotice(true, older));  // an older engine never stood by

        // the operator's pick: the arc carries on from there; the music moving on is said, a pick is not
        var picked = started with { Stage = "build", Picked = true, Closed = ["warmup"] };
        Assert.Equal("Your pick: the arc carries on from here", Night.StageNote(picked));
        Assert.Null(Night.MovedOnNotice(started, picked));
        var moved = picked with { Stage = "peak", Picked = false, Closed = [] };
        Assert.StartsWith("The arc moved on to ", Night.MovedOnNotice(picked, moved));
        Assert.Null(Night.MovedOnNotice(waiting, started));  // (the night's start has its own notice)
    }

    [Fact]
    public void ARealNightBeforeTheMusic()
    {
        // the arc of `amadeus live` before the first track (a lite frame's "arc", captured from the engine)
        var arc = Arc(File.ReadAllText(Path.Combine(AppContext.BaseDirectory, "Samples", "arc-club.json")));
        Assert.Equal("Warm-Up", Night.Title(arc));
        Assert.Equal("starts with the music · 4:00", Night.Clock(arc));
        Assert.Null(Night.Countdown(arc));
        Knob K(string id) => Knob.All.Single(k => k.Id == id);
        Assert.Equal("calm", Night.KnobValue(K("movement"), arc, Night.KnobLevel(K("movement"), arc)));
        Assert.Equal("÷8", Night.KnobValue(K("changes"), arc, Night.KnobLevel(K("changes"), arc)));
        Assert.Equal("box", Night.KnobValue(K("specials"), arc, Night.KnobLevel(K("specials"), arc)));
        Assert.Equal("100", Night.KnobValue(K("intensity"), arc, Night.KnobLevel(K("intensity"), arc)));
        // every knob the card shows is one the engine reports
        Assert.All(Knob.All, k => Assert.True(arc.Values.ContainsKey(k.Id), k.Id));
        Assert.Equal(4, arc.Events.Count);
    }

    [Fact]
    public void KnobsSayWhatTheirLevelMeans()
    {
        var arc = Arc(ArcJson);
        Knob K(string id) => Knob.All.Single(k => k.Id == id);
        Assert.Equal(11, Knob.All.Count());
        Assert.Equal(["In Play", "Character", "Reaction", "Level"], Knob.Sections.Select(s => s.Title));
        Assert.Equal("mid", Night.KnobValue(K("movement"), arc, 0.3));
        Assert.Equal("full", Night.KnobValue(K("movement"), arc with { MovementLevel = null }, 0.3));
        Assert.Equal("÷4", Night.KnobValue(K("changes"), arc, 0.3));
        Assert.Equal("all", Night.KnobValue(K("changes"), arc with { Hold = 1 }, 0.3));
        Assert.Equal("", Night.KnobValue(K("changes"), arc with { Hold = null }, 0.3));
        Assert.Equal("box", Night.KnobValue(K("specials"), arc, 0.2));
        Assert.Equal("drops", Night.KnobValue(K("specials"), arc, 0.5));
        Assert.Equal("free", Night.KnobValue(K("specials"), arc, 0.75));
        Assert.Equal("88", Night.KnobValue(K("intensity"), arc, 0.875));
        Assert.Equal(0.875, Night.KnobLevel(K("intensity"), arc));
        Assert.Equal(1, Night.KnobLevel(K("smoke"), arc));  // not reported: full
        Assert.EndsWith("(2 of 4 playing)", Night.KnobHelp(K("groups"), arc));
        Assert.True(Night.CanShorten(arc) && Night.CanLengthen(arc));
        Assert.False(Night.CanShorten(arc with { Length = 1800 }));
        Assert.False(Night.CanLengthen(arc with { Length = 12 * 3600 }));
    }

    [Fact]
    public void ADraggedKnobShowsWhereItIsHeld()
    {
        var d = new KnobDraft();
        Assert.Equal(0.4, d.Shown(0.4));
        d.Move(0.9);
        Assert.Equal(0.9, d.Shown(0.4));
        d.End();
        Assert.Equal(0.4, d.Shown(0.4));
    }

    [Fact]
    public void ArcMessagesAsTheEngineReadsThem()
    {
        Assert.Equal("""{"type":"arc","knob":{"intensity":0.7}}""", ArcMessage.Json(ArcMessage.Knob("intensity", 0.7)));
        Assert.Equal("""{"type":"arc","auto":"all"}""", ArcMessage.Json(ArcMessage.Auto("all")));
        Assert.Equal("""{"type":"arc","stage":"peak"}""", ArcMessage.Json(ArcMessage.Stage("peak")));
        Assert.Equal("""{"type":"arc","lock":true}""", ArcMessage.Json(ArcMessage.Lock(true)));
        Assert.Equal("""{"type":"arc","length_s":17100}""", ArcMessage.Json(ArcMessage.Length(18000 - Night.Step)));
        Assert.Equal("""{"type":"arc","event":"wedding"}""", ArcMessage.Json(ArcMessage.Event("wedding")));
        Assert.Equal("""{"type":"arc","enabled":false}""", ArcMessage.Json(ArcMessage.Enabled(false)));
        Assert.Equal("""{"type":"arc","reset":true}""", ArcMessage.Json(ArcMessage.Reset()));
        Assert.Equal("""{"type":"arc","start":true}""", ArcMessage.Json(ArcMessage.Start()));
        Assert.Equal("""{"type":"arc","haze":{"level":0.5,"seconds":60,"every":20}}""", ArcMessage.Json(ArcMessage.Haze(0.5, 60, 20)));
        Assert.Equal("""{"type":"arc","haze":"auto"}""", ArcMessage.Json(ArcMessage.HazeAuto()));
        Assert.Equal("""{"type":"arc","named":"prydz"}""", ArcMessage.Json(ArcMessage.Named("prydz")));
        Assert.Equal("""{"type":"arc","named":""}""", ArcMessage.Json(ArcMessage.Named("")));
    }

    [Fact]
    public void TheNightCardsFoldsSayWhatTheyAreSetTo()
    {
        var arc = Arc(ArcJson);
        Assert.Equal("Club Night · 5:00", Night.NightSummary(arc));
        Assert.Equal("Club Night · 5:00 · arc off", Night.NightSummary(Arc(ArcJson.Replace("\"on\": true", "\"on\": false"))));
        Assert.Equal("the show hazes by itself", Night.HazeSummary(arc));
        Assert.Equal("pushing 60 %, 12 s", Night.HazeSummary(Arc(ArcJson.Replace("\"hold\": 4}",
            "\"hold\": 4, \"haze\": {\"level\": 0.6, \"seconds\": 30, \"mode\": \"push\", \"left\": 12.2}}"))));
        Assert.Equal("holding at 40 %", Night.HazeSummary(Arc(ArcJson.Replace("\"hold\": 4}",
            "\"hold\": 4, \"haze\": {\"level\": 0.4, \"seconds\": 30, \"every\": 20, \"mode\": \"hold\", \"left\": 0}}"))));
        var prefs = Arc(ArcJson.Replace("\"hold\": 4}", "\"hold\": 4, \"prefs\": [{\"name\": \"movement\", \"steps\": [\"auto\", \"flowing\", \"beat\"], \"value\": \"auto\"}, "
            + "{\"name\": \"sequencing\", \"steps\": [\"auto\", \"boost\"], \"value\": \"boost\"}]}"));
        Assert.Equal(["auto", "boost"], prefs.Prefs!.Select(p => p.Value));
    }

    [Fact]
    public void TheIntensityLevelAsTheEngineSendsIt()
    {
        Assert.Null(Arc(ArcJson).Level);  // an engine without levels: no row
        var five = Arc(ArcJson.Replace("\"hold\": 4}", "\"hold\": 4, \"level\": 5, \"levels\": 5}"));
        Assert.Equal(5, five.Level);
        Assert.Equal(5, five.Levels);
        Assert.NotEqual(Arc(ArcJson), five);
        Assert.Equal("""{"type":"arc","level":5}""", ArcMessage.Json(ArcMessage.Level(5)));
        Assert.Equal("The show as designed", Night.LevelStatus(2));
    }

    [Fact]
    public void TheTimecodeShowThatPlaysAsTheEngineSendsIt()
    {
        Assert.Null(Arc(ArcJson).Timecode);
        var on = Arc(ArcJson.Replace("\"hold\": 4}", "\"hold\": 4, \"timecode\": true}"));
        Assert.True(on.Timecode);
        Assert.NotEqual(Arc(ArcJson), on);
    }

    static DeckInfo Deck(string extra) => DeckInfo.From(JsonDocument.Parse($$"""{"deck":2,"track":"A - One","vol":1,"play":true,"ready":true{{extra}}}""").RootElement);

    [Fact]
    public void ADecksTimecodeSwitch()
    {
        Assert.Null(Deck("").Timecode);  // no file yet, or an older engine
        (string Extra, TimecodeState State, string? Status)[] all = [
            (""","timecode":false,"status":{"timecode":"done"}""", TimecodeState.Off, null),
            (""","timecode":true,"status":{}""", TimecodeState.Waiting, "Getting ready"),
            (""","timecode":true,"status":{"timecode":"running","timecode_step":2,"timecode_steps":4}""", TimecodeState.Writing, "Writing 2/4"),
            (""","timecode":true,"status":{"timecode":"done"}""", TimecodeState.Ready, "Ready"),
            (""","timecode":true,"status":{"timecode":"done","timecode_by":"listening"}""", TimecodeState.AstraComing, "Astra's version is coming"),
            (""","timecode":true,"status":{"timecode":"failed"}""", TimecodeState.Failed, "Failed"),
        ];
        foreach (var (extra, state, status) in all)
        {
            var d = Deck(extra);
            Assert.Equal(state, d.TimecodeState);
            Assert.Equal(status, Decks.TimecodeStatus(d));
        }
        Assert.Equal("""{"type":"timecode","deck":2,"track":"A - One","on":true}""", ArcMessage.Json(TimecodeMessage.Deck(Deck(""), true)));
    }

    [Fact]
    public void TheTimecodeSongsAsTheEngineSendsThem()
    {
        var m = Assert.IsType<TimecodeSongsMessage>(FeedMessage.Decode("""{"type":"timecode_songs","songs":[{"id":"x","title":"A - One","saved":true}]}"""));
        Assert.Equal([new TimecodeSong("x", "A - One", true)], m.Songs);
        Assert.Equal("1 song", Night.TimecodeSongsSummary(m.Songs));
        Assert.Equal("""{"type":"timecode","song":"x"}""", ArcMessage.Json(TimecodeMessage.Off(m.Songs[0])));
    }

    [Fact]
    public void TheNamedShowsAsTheEngineSendsThem()
    {
        var old = Arc(ArcJson);  // an engine without named shows: no row
        Assert.Null(old.Named);
        Assert.Null(old.NamedShows);
        Assert.Null(old.NamedShow);
        const string shows = "\"named_shows\": [{\"key\": \"prydz\", \"title\": \"Prydz Tomorrow\", \"genre\": \"techno\"}, "
            + "{\"key\": \"disco\", \"title\": \"Studio 54\", \"genre\": \"disco\"}, {\"key\": \"warehouse\", \"title\": \"Warehouse\", \"genre\": \"techno\"}]";
        var none = Arc(ArcJson.Replace("\"hold\": 4}", $"\"hold\": 4, \"timecode\": false, \"named\": \"\", {shows}}}"));
        Assert.Equal("", none.Named);
        Assert.Equal(3, none.NamedShows!.Count);
        Assert.Equal(new NamedShow { Key = "prydz", Title = "Prydz Tomorrow", Genre = "techno" }, none.NamedShows[0]);
        Assert.Null(none.NamedShow);
        Assert.False(Night.NamedShowPlaying(none));
        Assert.Equal("Each track in its genre's style", Night.NamedShowStatus(none));
        Assert.Equal(["techno", "disco"], Night.NamedShowGenres(none.NamedShows));

        var picked = Arc(ArcJson.Replace("\"hold\": 4}", $"\"hold\": 4, \"timecode\": false, \"named\": \"prydz\", {shows}}}"));
        Assert.Equal("Prydz Tomorrow", picked.NamedShow?.Title);
        Assert.True(Night.NamedShowPlaying(picked));
        Assert.Equal("Every track in Prydz Tomorrow, until you pick None", Night.NamedShowStatus(picked));
        Assert.NotEqual(none, picked);
        Assert.Equal(picked, Arc(ArcJson.Replace("\"hold\": 4}", $"\"hold\": 4, \"timecode\": false, \"named\": \"prydz\", {shows}}}")));

        var waits = Arc(ArcJson.Replace("\"hold\": 4}", $"\"hold\": 4, \"timecode\": true, \"named\": \"prydz\", {shows}}}"));
        Assert.False(Night.NamedShowPlaying(waits));
        Assert.Equal("Waits while the timecode show plays", Night.NamedShowStatus(waits));
    }

    [Fact]
    public void TheHazePushAsTheEngineSendsIt()
    {
        var none = Arc(ArcJson);
        Assert.Null(none.Hazers);
        Assert.Null(none.Haze);
        Assert.Equal("The show hazes by itself", Night.HazeStatus(none));
        var push = Arc(ArcJson.Replace("\"hold\": 4}", "\"hold\": 4, \"hazers\": 1, \"haze\": {\"level\": 0.5, \"seconds\": 60, \"mode\": \"push\", \"left\": 32.4}}"));
        Assert.Equal(1, push.Hazers);
        Assert.Equal("Pushing at 50 %: 32 s left", Night.HazeStatus(push));
        var hold = Arc(ArcJson.Replace("\"hold\": 4}", "\"hold\": 4, \"hazers\": 1, \"haze\": {\"level\": 0.5, \"seconds\": 60, \"every\": 20, \"mode\": \"hold\", \"left\": 0}}"));
        Assert.Equal("Holding the haze: a burst at 50 % every 20 s", Night.HazeStatus(hold));
        Assert.NotEqual(push, hold);
        Assert.Equal(hold, Arc(ArcJson.Replace("\"hold\": 4}", "\"hold\": 4, \"hazers\": 1, \"haze\": {\"level\": 0.5, \"seconds\": 60, \"every\": 20, \"mode\": \"hold\", \"left\": 0}}")));
    }

    static Hello Track() => Hello.From(System.Text.Json.JsonDocument.Parse("""
        {"track": "Deck 1: track.mp3", "duration": 100, "bpm": 128, "energy": [0, 0.5, 1],
         "plan": [{"phrase": 0, "start": 0, "end": 40, "section": "intro", "par_base": "glow", "par_accent": "hit",
                   "movement": "slow_sweep", "aim": "crowd", "palette": "cool"},
                  {"phrase": 1, "start": 40, "end": 100, "section": "drop", "drop_score": 0.9, "palette": "fire",
                   "probabilities": {"movement": {"a": 0.1, "b": 0.6, "c": 0.3}}, "confidence": {"section": 0.5}}]}
        """).RootElement);

    [Fact]
    public void TheWrittenPhrasesAreListed()
    {
        var h = Hello.From(System.Text.Json.JsonDocument.Parse("""
        {"type": "hello", "track": "t", "duration": 100, "plan": [{"phrase": 0, "start": 0, "end": 100, "section": "drop"}],
        "written": [{"phrase": 0, "start": 0, "end": 40, "section": "intro", "role": "opening", "source": "astra", "heard": "a horn", "colours": [[1, 0.5, 0]], "rows": [["Heads", "rise"]]},
        {"phrase": 1, "start": 40, "end": 100, "section": "drop", "role": "climax", "source": "astra", "heard": "all"}]}
        """).RootElement);
        Assert.Equal((1, 2), (h.Plan.Count, h.Phrases.Count));
        Assert.Equal((1, 0), (h.Listed(0, 41), h.Listed(0, 5)));
        Assert.Equal("0:00 · opening · a horn", Timeline.Describe(h.Phrases[0]));
        Assert.Equal([("Heads", "rise")], h.Phrases[0].Rows);
        Assert.Equal(0.5f, Assert.Single(h.Phrases[0].Swatches).Y);
        Assert.Equal(3, Track().Listed(3, 41));
    }

    [Fact]
    public void TheTimelinesMaths()
    {
        var h = Track();
        Assert.Equal(50, Timeline.X(25, 100, 200));
        Assert.Equal(25, Timeline.Time(50, 200, 100));
        Assert.Equal(0, Timeline.Time(50, 0, 100));
        Assert.Equal(99, Timeline.PlayheadX(50, 100, 200));
        Assert.Equal(199, Timeline.PlayheadX(500, 100, 200));  // kept in the timeline
        Assert.Equal(-1, Timeline.PlayheadX(-5, 100, 200));
        Assert.Equal((80, 119), Timeline.Bar(h.Plan[1], h, 200));
        var e = Timeline.Energy(h.Energy, 200, 54);
        Assert.Equal([(0, 39), (0, 39), (100, 39 - 0.5 * 36), (200, 3), (200, 39)], e);
        Assert.Empty(Timeline.Energy([0.4], 200, 54));
        Assert.Equal([1], Timeline.Drops(h).Select(d => d.Phrase));
        Assert.Equal("0:00 · intro · pars glow + hit · heads slow_sweep / crowd · cool", Timeline.Describe(h.Plan[0]));
        Assert.Equal("0:40 · drop ⚡ · pars – + – · heads – / – · fire", Timeline.Describe(h.Plan[1]));
        Assert.Equal(1, h.PhraseIndex(Timeline.Time(150, 200, h.Duration)));
    }

    [Fact]
    public void NowPlayingWords()
    {
        var h = Track();
        Assert.Null(NowPlaying.At(h, 2));
        Assert.Null(NowPlaying.At(h, -1));
        var next = NowPlaying.At(h, 1)!;
        Assert.Equal("⚡ 12s", NowPlaying.NextValue(next, 27.5));
        Assert.Equal("⚡ drop in 0 s", NowPlaying.NextLine(next, 45));
        Assert.Equal("intro in 0 s", NowPlaying.NextLine(h.Plan[0], 3));
        Assert.True(NowPlaying.GuardIsSevere("blanked: in zone"));
        Assert.False(NowPlaying.GuardIsSevere("raised 0.4 m"));
        Assert.Equal(["a", "b"], NowPlaying.Guard(new Dictionary<string, string> { ["b"] = "x", ["a"] = "y" }).Select(g => g.Id));
    }

    [Fact]
    public void TheDecksPreparation()
    {
        var s = new TrackStatus { Analysis = "done", Stems = "running", Elapsed = 75, Ai = "running", AiDone = 3, Stream = "spotify", Copy = "waiting", Lights = "rules" };
        var steps = Decks.Steps(s);
        Assert.Equal(["Spotify copy", "Analysis", "Instruments", "AI"], steps.Select(x => x.Title));
        Assert.Equal([null, null, "1:15", "3/…"], steps.Select(x => x.Extra));
        Assert.Equal(["arrow.down.circle", "waveform", "slider.vertical.3", "sparkles"], steps.Select(x => x.Icon));
        Assert.Equal(["running", "done", "running", "running"], steps.Select(x => x.State));
        Assert.Equal(Tone.Green, steps[1].Tone);
        Assert.Equal("Analysis: done", steps[1].Hint);
        // no copy is coming: why, instead of waiting for good
        Assert.StartsWith("Spotify copy: switched off", Decks.Steps(s with { Copy = "off" })[0].Hint);
        Assert.StartsWith("Spotify copy: Streamed tracks isn't installed", Decks.Steps(s with { Copy = "missing" })[0].Hint);
        Assert.Equal("Spotify copy: failed", Decks.Steps(s with { Copy = "failed" })[0].Hint);
        Assert.Equal("rules", Decks.Lights("rules", settled: true));  // no key: no better plan is coming
        Assert.Equal("quick plan", Decks.Lights("rules"));
        // the AI has decided every phrase, its show is being written: said, not a counter that stands still
        var writing = Decks.Steps(s with { Stems = "done", AiDone = 9, AiTotal = 9, Writing = true });
        Assert.Equal([null, null, null, null, "Writing the show"], writing.Select(x => x.Extra));
        Assert.Equal(["done", "running"], writing.Skip(3).Select(x => x.State));
        Assert.Equal(["Ready"], Decks.Shown(new TrackStatus { Analysis = "done", Stems = "done", Ai = "done" }).Select(x => x.Title));
        Assert.Equal(4, Decks.Shown(new TrackStatus { Analysis = "done", Stems = "done", Ai = "done", Writing = true }).Count);
        Assert.Equal("AI: waiting", new Decks.Step("AI", "sparkles", null).Hint);
        Assert.Equal(Tone.Secondary, new Decks.Step("AI", "sparkles", "n/a").Tone);
        // the instruments' pack isn't installed: said, also once the rest is ready
        var bare = new TrackStatus { Analysis = "done", Stems = "n/a", Ai = "done", Lights = "openai" };
        Assert.Equal(["Ready", "Instruments"], Decks.Shown(bare).Select(x => x.Title));
        Assert.Contains("isn't installed", Decks.Shown(bare)[1].Hint);
        Assert.Equal(["Ready"], Decks.Shown(bare with { Stems = "done", Ai = "n/a" }).Select(x => x.Title));
        // whose timecode show plays, only while GPT-6.3 Astra may write them
        var timecode = new TrackStatus { Analysis = "done", Stems = "done", Timecode = "done", Lights = "timecode" };
        Assert.Equal(["Ready"], Decks.Shown(timecode with { TimecodeBy = "" }).Select(x => x.Title));
        Assert.Equal([null, "by Astra"], Decks.Shown(timecode with { TimecodeBy = "astra" }).Select(x => x.Extra));
        Assert.Equal([null, "Astra listening"], Decks.Shown(timecode with { TimecodeBy = "listening" }).Select(x => x.Extra));
        Assert.Equal(4, Decks.Shown(s).Count);
        // GPT-6.3 Astra listens to a track, to direct it; another's show plays meanwhile
        var listens = Decks.Steps(new TrackStatus { Analysis = "done", Stems = "done", Ai = "running", AiModel = "astra", AiTotal = 0, Lights = "openai" });
        Assert.Equal("Astra listening", listens[^1].Extra);
        Assert.Equal("Astra's plan", Decks.Lights("astra"));
        Assert.Equal("quick plan", Decks.Lights("rules"));
        Assert.Equal("cinematic show", Decks.Lights("cinematic"));
        Assert.Equal("±4 ms · 2 lost", Decks.LinkLine(new LinkStatus { Name = "DJ", Up = true, JitterMs = 3.6, Lost = 2 }));
        Assert.Equal("link down", Decks.LinkLine(new LinkStatus { Name = "DJ" }));
        // the volume moves without changing the card's shape
        DeckInfo D(double vol) => new() { Deck = 1, Track = "a", Vol = vol, Play = true, Status = s };
        Assert.Equal(Decks.Shape([D(0.2)], null), Decks.Shape([D(0.9)], null));
        Assert.NotEqual(Decks.Shape([D(0.2)], null), Decks.Shape([D(0.2) with { Play = false }], null));
        Assert.NotEqual(Decks.Shape([D(0.2)], null, 1), Decks.Shape([D(0.2)], null, 2));  // another deck on the banner
        // nor do the preparation and the Timecode switch: a rebuilt card blinks
        Assert.Equal(Decks.Shape([D(0.2)], null), Decks.Shape([D(0.2) with { Timecode = true, Status = s with { Elapsed = 76, Stems = "done", Timecode = "running", TimecodeStep = 2 } }], null));
        // the steps follow what they show, not every second the engine counts
        var prepared = s with { Stems = "done", Ai = "done", Copy = "done" };
        Assert.Equal(Decks.StepsShape(prepared), Decks.StepsShape(prepared with { Elapsed = 76 }));
        Assert.NotEqual(Decks.StepsShape(s), Decks.StepsShape(s with { Elapsed = 76 }));  // (the instruments' clock)
        Assert.NotEqual(Decks.StepsShape(s), Decks.StepsShape(s with { AiDone = 4 }));
    }

    [Fact]
    public void TheDirectorsWords()
    {
        var h = Track();
        Assert.Equal("AI (Decisions API)", Director.Source("openai"));
        Assert.Equal("Local AI", Director.Source("ollama:llama3"));
        Assert.Equal("Rules", Director.Source("rules"));
        Assert.Null(Director.BestProbabilities(h.Plan[0]));
        var p = Director.BestProbabilities(h.Plan[1])!.Value;
        Assert.Equal("movement", p.Title);
        Assert.Equal(["b", "c", "a"], p.Values.Select(v => v.Key));
        Assert.Equal("slow sweep", Director.Value(h.Plan[0], "movement"));
        Assert.Equal(Tone.Orange, Director.Confidence(0.5));
        Assert.Equal(Tone.Green, Director.Confidence(0.6));
        Assert.Equal(Tone.Red, Director.Confidence(0.39));
        Assert.False(Director.ShowsFeatured(h.Plan[0]));
        Assert.Equal(1, Director.Shown(null, 5, 2));
        Assert.Equal(0, Director.Shown(0, 1, 2));
        var deck = new DeckInfo { Deck = 1, Status = new TrackStatus { Lights = "rules", Ai = "running", AiDone = 2, AiTotal = 9 } };
        Assert.Contains("(2/9 phrases)", Director.RulesNote([deck]));
        Assert.Contains("Astra listens", Director.RulesNote([deck with { Status = deck.Status! with { AiModel = "astra" } }]));
        Assert.Equal("GPT-6.3 Astra, by ear", Director.Source("astra-director"));
        Assert.StartsWith("The rule-based director", Director.RulesNote([]));
    }

    [Fact]
    public void EveryDirectorDecisionOnlyWhenItApplies()
    {
        static Decision D(string json) => Decision.From(System.Text.Json.JsonDocument.Parse(json).RootElement);
        var plain = D("""{"phrase": 0, "drop_score": 0.03, "head_trigger": "same", "special": "off", "sequence": "", "wall_cells": "auto", "brightness": -1}""");
        Assert.False(Director.Has(plain, "head_trigger", "same"));
        Assert.False(Director.Has(plain, "special", "off"));
        Assert.False(Director.Has(plain, "sequence", ""));
        Assert.False(Director.Has(plain, "fog", ""));
        Assert.Null(Director.Drop(plain));
        Assert.Null(Director.Pace(plain));
        Assert.Null(Director.Brightness(plain));
        Assert.False(Director.Ambience(plain));
        Assert.False(Director.ShowsWallCells(plain, null));
        Assert.True(Director.ShowsWallCells(plain, Arc(ArcJson.Replace("\"hold\": 4}", "\"hold\": 4, \"uplighters\": 4}"))));
        var full = D("""
            {"phrase": 1, "drop_score": 0.82, "head_trigger": "snare", "special": "confetti", "sequence": "chase",
             "wall_cells": "halves", "brightness": 2, "pace": 1.5, "ambience": true}
            """);
        Assert.True(Director.Has(full, "head_trigger", "same"));
        Assert.True(Director.Has(full, "sequence", ""));
        Assert.Equal("82%", Director.Drop(full));
        Assert.Equal($"{Number(1.5)}×", Director.Pace(full));   // the decimal as the language writes it
        Assert.Equal(2, Director.Brightness(full));
        Assert.True(Director.Ambience(full));
        Assert.True(Director.ShowsWallCells(full, null));
        Assert.Equal("glide", Director.Clock("flow"));
        Assert.Equal("2× glide", Director.Clock("flow_fast"));
        Assert.Equal("on the beat", Director.Clock("beat"));
        Assert.Equal("half time", Director.Clock("half_time"));
    }

    [Fact]
    public void GenreChips()
    {
        Assert.Equal("TECHNO", Genre.Chip("techno", ""));
        Assert.True(Genre.Unknown("", "unknown"));
        Assert.False(Genre.Unknown("", ""));  // (not analysed yet)
        Assert.Equal("POP → HOUSE", Genre.Chip("pop", "house"));
        Assert.Equal("POP", Genre.Chip("pop", "pop"));
        Assert.Equal("Genre: pop. From the file's genre tag. Lit in the set's house style, so the set looks like one show.", Genre.ChipHelp("pop", "tag", "house"));
        Assert.Equal("guitars", Genre.Symbol("metal"));
        Assert.Equal("waveform", Genre.Symbol("techno"));
        Assert.Equal("figure.dance", Genre.Symbol("cumbia"));
        Assert.Equal("figure.dance", Genre.Symbol("amapiano"));
        Assert.Equal("waveform.path", Genre.Symbol("dubstep"));
    }

    static EngineProcess.LogLine L(int id, string text, bool error = false) => new(id, DateTime.Now, text, error);

    [Fact]
    public void TheLogFiltersAndFollows()
    {
        Assert.Equal(Tone.Red, EngineLog.Tone(L(0, "✓ fine", error: true)));
        Assert.Equal(Tone.Green, EngineLog.Tone(L(0, "✓ fine")));
        Assert.Equal(Tone.Orange, EngineLog.Tone(L(0, "⚠ hmm")));
        Assert.Equal(Tone.Primary, EngineLog.Tone(L(0, "hello")));
        List<EngineProcess.LogLine> log = [L(1, "Analysis"), L(2, "deck A"), L(3, "analysis done")];
        Assert.Equal([1, 3], EngineLog.Filter(log, "ANALYSIS").Select(l => l.Id));
        // first time: everything
        var c = EngineLog.Sync([], log, "");
        Assert.True(c.Reset);
        Assert.Equal(3, c.Append.Count);
        // grew: the new lines only
        log.Add(L(4, "more"));
        c = EngineLog.Sync([1, 2, 3], log, "");
        Assert.False(c.Reset);
        Assert.Equal(0, c.DropFront);
        Assert.Equal([4], c.Append.Select(l => l.Id));
        // the oldest went (the log keeps its last lines)
        log.RemoveAt(0);
        c = EngineLog.Sync([1, 2, 3, 4], log, "");
        Assert.Equal((false, 1, 0), (c.Reset, c.DropFront, c.Append.Count));
        // cleared, or filtered differently: start again
        Assert.True(EngineLog.Sync([2, 3, 4], [], "").Reset);
        Assert.True(EngineLog.Sync([2, 3, 4], log, "analysis").Reset);
        Assert.Equal(["The Show Engine Hasn’t Run Yet", "Setup Service Not Started"], new[] { EngineLog.Empty(true), EngineLog.Empty(false) });
    }

    [Fact]
    public void ThePairingCode()
    {
        Assert.Equal("1234", PairingCode.Clean("12a34 5"));
        Assert.Equal("", PairingCode.Clean("abc"));
        Assert.False(PairingCode.CanConnect(null, "1234"));
        Assert.False(PairingCode.CanConnect("DJ", "123"));
        Assert.True(PairingCode.CanConnect("DJ", "1234"));
        var known = new KnownDJs(new Defaults(null, []));
        LinkBrowser.DJ a = new("A"), b = new("B");
        Assert.Equal("A", known.Pick([a]));
        Assert.Null(known.Pick([a, b]));
        Assert.Null(known.Code("A"));
        known.Remember("A", "1234");
        known.Remember("B", "0001");
        Assert.Equal("B", known.Pick([a, b]));
        Assert.Equal(("1234", "0001"), (known.Code("A"), known.Code("B")));
    }
}

public sealed class DMXTraceTests
{
    [Fact]
    public void TheTraceFollowsTheFileAndItsSwitch()
    {
        var data = Path.Combine(Path.GetTempPath(), "dmx-trace-" + Guid.NewGuid().ToString("N"));
        try
        {
            var trace = new DMXTrace(data);
            var changes = 0;
            trace.Changed += () => changes++;
            Assert.False(trace.IsOn);
            trace.Set(true);
            Assert.True(trace.IsOn && File.Exists(trace.Flag));
            trace.Poll();  // no file yet
            Assert.Empty(trace.Lines);

            File.WriteAllText(trace.Log, "# 14:03:07.412  trace on\n14:03:07.412  U1.017  fx1  pan  · → 131\n14:03:07.43");
            changes = 0;
            trace.Poll();
            Assert.Equal(1, changes);
            Assert.Equal(["# 14:03:07.412  trace on", "14:03:07.412  U1.017  fx1  pan  · → 131"], trace.Lines.Select(l => l.Text));
            Assert.True(DMXTrace.IsNote(trace.Lines[0]) && !DMXTrace.IsNote(trace.Lines[1]));
            Assert.Equal(Tone.Secondary, EngineLog.TraceTone(trace.Lines[0]));
            File.AppendAllText(trace.Log, "7  U1.021  fx1  dimmer  0 → 255\n");  // the half line is finished
            trace.Poll();
            Assert.Equal("14:03:07.437  U1.021  fx1  dimmer  0 → 255", trace.Lines[^1].Text);
            trace.Poll(read: false);
            trace.Poll();
            Assert.Equal(3, trace.Lines.Count);
            Assert.Equal([2], EngineLog.Trace(trace.Lines, "DIMMER").Select(l => l.Id));

            File.WriteAllText(trace.Log, "14:04:00.000  U1.001  -  -  1 → 2\n");  // started over, shorter
            trace.Poll();
            Assert.Equal("14:04:00.000  U1.001  -  -  1 → 2", trace.Lines[^1].Text);

            trace.Clear();
            Assert.Empty(trace.Lines);
            trace.Set(false);
            Assert.False(trace.IsOn);
        }
        finally { Directory.Delete(data, true); }
    }
}
