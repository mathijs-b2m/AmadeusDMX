// The track, the section and what comes next; the laser guard's actions.
using static AmadeusDMX.Formatting;

namespace AmadeusDMX;

public sealed class NowPlayingCard(AppModel model)
{
    /// The banner's program: the track's own, else the operator's Sequencing Boost on the show of looks.
    string Program(Hello h) => h.Program.Length == 0 && model.Feed.Arc?.SequencingBoost == true ? "sequencing" : h.Program;

    /// The banner's off button: the program switched on by hand, switched off where it was switched on.
    Action? ProgramOff(string program, bool playing) => program switch
    {
        "ambience" => () => model.Feed.Send(ArcMessage.Prefs(new() { ["ambience"] = "off" })),
        // (the show of looks with the operator's Boost: back to the show's own way)
        "sequencing" => () => model.Feed.Send(ArcMessage.Prefs(new() { ["sequencing"] = "auto" })),
        "timecode" or "lightshow" when playing => () => model.SetPlayProgram(PlayProgram.Looks),   // a track on its own
        "timecode" or "lightshow" when GenreArt.Active(model.Feed.Decks) is { Timecode: true } deck => () => model.Feed.Send(TimecodeMessage.Deck(deck, false)),   // this song, on its deck
        _ => null,
    };

    /// Turn Off pressed: on which program, when (it says so until the program has gone, or for a while).
    (string Program, DateTime At)? _turningOff;
    string? _bannerShown;   // the banner as last built: program and note (the arc and the decks only rebuild the card when it changes)

    /// What the banner says after Turn Off while the program still plays: the new plan waiting for the next phrase,
    /// or being made (null: not pressed, or long ago: the button again).
    string? OffNote(string program)
    {
        if (_turningOff is not { } t || t.Program != program || (DateTime.Now - t.At).TotalSeconds >= 60) return null;
        var replan = model.Feed.Arc?.Replan;
        if (replan is { State: "waiting", In: { } s }) return L("Off in {0} s", (int)Math.Ceiling(s));
        if (replan is { State: "waiting" }) return L("Off with the next track");
        return L("Turning off…");
    }

    FrameworkElement? Banner(Hello h, bool playing)
    {
        var program = Program(h);
        if (_turningOff?.Program != program) _turningOff = null;   // gone (or another one now): switched on again, the button
        _bannerShown = BannerKey();
        var off = ProgramOff(program, playing);
        return ProgramBanner.Build(program, off is null ? null : () => { _turningOff = (program, DateTime.Now); off(); }, OffNote(program));
    }

    string BannerKey()
    {
        if (model.Feed.Hello is not { } h) return "";
        var deck = GenreArt.Active(model.Feed.Decks) is { Timecode: true } d ? $"{d.Deck}:{d.Track}" : "";  // whose show Turn Off switches off
        return $"{Program(h)}|{OffNote(Program(h))}|{deck}";
    }

    readonly PadsCard _pads = new(model);  // (one for the card's life: its MIDI and keys outlive a rebuild)

    public FrameworkElement Build()
    {
        // rebuilt when the state, the track, the phrase or the guard changes; the times follow the feed by themselves
        var live = UI.Live(model, Content, nameof(AppModel.ShowState), nameof(AppModel.ShowTitle), nameof(AppModel.DjWaiting), nameof(AppModel.CurrentSet), nameof(AppModel.TimecodeNote))
            .Bind(model.Feed, [nameof(LiveFeed.Hello), nameof(LiveFeed.Phrase), nameof(LiveFeed.LaserGuard)], c => c.Rebuild(Content))
            .Bind(model.Feed, [nameof(LiveFeed.Arc), nameof(LiveFeed.Decks)], c => { if (BannerKey() != _bannerShown) c.Rebuild(Content); });
        return ShowUI.Glass(live).MaxWidth(420).Leading();
    }

    UIElement Content()
    {
        var state = model.ShowState;
        var feed = model.Feed;
        if (feed.Hello is not { } h || !state.IsActive)
            return UI.VStack(6,
                UI.Text(model.CurrentSet?.Name ?? L("No set"), Font.Headline).Leading(),
                UI.Text(Idle(state), Font.Callout).Secondary().Wrap().Leading());

        var i = feed.Phrase;
        var d = NowPlaying.At(h, i);
        var next = NowPlaying.At(h, i + 1);
        var metrics = UI.HStack(14,
            Metric.Build($"{Num.Round(h.Bpm)}", L("BPM")),
            Metric.Build("", L("of {0}", TimeString(h.Duration)), bind: t => t.Text = TimeString(feed.Time), feed: feed),
            d is null ? null : Metric.Build(Capitalized(d.Section), L("now"), ShowUI.Section(d.Section)),
            next is null ? null : Metric.Build("", $"→ {next.Section}", bind: t => t.Text = NowPlaying.NextValue(next, feed.Time), feed: feed));
        var rows = new List<UIElement?>
        {
            Banner(h, state.Kind == ShowStateKind.Playing),
            UI.HStack(8,
                UI.Icon(state.Kind == ShowStateKind.Playing ? "music.note" : "dot.radiowaves.left.and.right").Secondary(),
                UI.Text(h.Title, Font.Headline).Lines(1),
                GenreChip.Build(h.Genre, h.GenreSource, h.Style)),
            metrics.Leading(),
            d is null ? null : MomentLine.Build(model, d, i, h.Phrases.Count),
            _pads.Build(),  // a timecode show playing live: the feel dial and the expressive pads
            state.Kind == ShowStateKind.Playing ? TimecodeSwitch() : null,  // a track on its own (a live show: the night card)
            state.Kind == ShowStateKind.Playing && model.TimecodeNote is { } note  // writing it (step by step), or where it came from
                ? UI.Label(note.StartsWith(L("Writing"), StringComparison.Ordinal) ? "hourglass" : "externaldrive.badge.checkmark", note, Font.Caption)
                    .Foreground(Theme.Brush("TextFillColorSecondaryBrush")).Leading()
                : null,
        };
        if (feed.LaserGuard.Count > 0)
            rows.Add(UI.VStack(2, [.. NowPlaying.Guard(feed.LaserGuard).Select(g =>
                    (UIElement)UI.Label(NowPlaying.GuardIsSevere(g.Note) ? "exclamationmark.octagon.fill" : "arrow.up.circle", $"{g.Id}: {g.Note}", Font.Caption)
                        .Foreground(NowPlaying.GuardIsSevere(g.Note) ? Tint.Red : Tint.Orange).Leading())])
                .Tooltip(L("The laser guard keeps laser beams out of the laser safety zones (rig editor)")).Leading());
        return UI.VStack(8, [.. rows]);
    }

    UIElement TimecodeSwitch()
    {
        var toggle = UI.Toggle("", model.PlaysTimecode, on => model.SetPlayProgram(on ? PlayProgram.Timecode : PlayProgram.Looks));
        return UI.HStack(8, UI.Label("metronome", L("Timecode Show"), Font.Callout), toggle).Leading()
            .Tooltip(L("Play this track from a show written for it on this set and rig, the way a desk programmer would: the washes fade with the music, the beams play the melody and the rhythm, the big hits land on the whole rig, the same to the frame every time. Written once and saved (a minute or so the first time), and remembered for this song: every other one plays as usual. The track starts again where it is."));
    }

    string Idle(ShowState s) => s.Kind switch
    {
        ShowStateKind.Stopped => L("Rig preview. Press Start (Ctrl+R) for a live show, or play a track (Ctrl+O)."),
        ShowStateKind.Starting => model.TimecodeNote ?? (model.PlaysTimecode
            ? L("Getting the timecode show ready: written for this set and rig the first time (a minute or so), then saved")
            : L("The engine is starting…")),
        ShowStateKind.WaitingForDJ => $"{model.ShowTitle}. {model.DjWaiting}",
        ShowStateKind.Failed => s.Reason,
        _ => "",
    };
}

/// A number and what it is: "128" over "BPM".
public static class Metric
{
    /// `bind`: the value follows the feed's time (set again whenever it moves).
    public static FrameworkElement Build(string value, string label, Microsoft.UI.Xaml.Media.Brush? color = null,
                                         Action<TextBlock>? bind = null, LiveFeed? feed = null)
    {
        var v = UI.Text(value, Font.Title3).Bold().Leading();
        if (color is not null) v.Foreground = color;
        if (bind is not null && feed is not null) v.Bind(feed, nameof(LiveFeed.Time), bind);
        return UI.VStack(1, v, UI.Text(label, Font.Caption).Secondary().Leading());
    }
}

/// The moment the director is lighting (it used to head the inspector): intensity, palette, which phrase, and Why,
/// which opens the director's reasoning for it.
public static class MomentLine
{
    public static FrameworkElement Build(AppModel model, Decision decision, int phrase, int phrases)
    {
        var swatches = UI.HStack(3, [.. decision.Swatches.Select(c => (UIElement)new Border
        {
            Width = 9, Height = 9, CornerRadius = new CornerRadius(2), Background = Tint.Brush(Tint.From(c)),
        })]).Tooltip(L("Palette: {0}", Capitalized(decision.Palette)));
        // the side column open on the Director tab: back to the night; else the Director tab, opening the column
        bool Showing() => model.ShowInspector && model.SideTab == SideTab.Director;
        var why = UI.Button("", () =>
            {
                if (Showing()) model.SideTab = SideTab.Night;
                else { model.SideTab = SideTab.Director; model.ShowInspector = true; }
            }).Borderless().Font(Font.Caption)
            .Bind(model, [nameof(AppModel.ShowInspector), nameof(AppModel.SideTab)], b =>
            {
                b.Content = Showing() ? L("Why ‹") : L("Why ›");
                b.Tooltip(Showing() ? L("Back to the night's controls") : L("What the director decided for this phrase, and how sure it was"));
            });
        var count = UI.Text(L("phrase {0}/{1}", phrase + 1, phrases), Font.Caption2).Secondary();
        return UI.HStack(10, IntensityPips.Build(decision.Intensity), swatches, count, UI.Spacer(4), why);
    }
}

/// The phrase's intensity, 0..3: four short bars, lit up to it.
public static class IntensityPips
{
    public static Stack Build(int level, bool labelHidden = false)
    {
        var row = UI.HStack(3);
        for (var k = 0; k < 4; k++)
            row.Children.Add(new Border
            {
                Width = 18, Height = 4, CornerRadius = new CornerRadius(2),
                Background = k <= level ? Tint.Brush(Tint.Orange) : ShowUI.Brush(Tone.Secondary, 0.25),
            });
        if (!labelHidden) row.Children.Add(UI.Text(L("intensity"), Font.Caption2).Secondary().Margin(4, 0, 0, 0));
        return row;
    }
}
