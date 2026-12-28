// What the director decided for the phrase that is playing (or the one you pick).
using static AmadeusDMX.Formatting;

namespace AmadeusDMX;

public sealed class DirectorInspector(AppModel model)
{
    int? _pinned;
    string? _shown;
    readonly ContentControl _host = new() { HorizontalContentAlignment = HorizontalAlignment.Stretch, VerticalContentAlignment = VerticalAlignment.Stretch, IsTabStop = false };

    public FrameworkElement Build()
    {
        // built again when what it shows changes (another track, phrase or pin, the AI's progress), not with
        // every feed update: the scroll position and an open disclosure stay put
        var scroll = UI.Scroll(_host);
        _host.BindAll(model.Feed, _ => Refresh());
        return scroll;
    }

    void Refresh(bool force = false)
    {
        var feed = model.Feed;
        var h = feed.Hello;
        var running = h is not null && feed.State == FeedState.Connected && h.Phrases.Count > 0;
        var i = running ? Director.Shown(_pinned, feed.Phrase, h!.Phrases.Count) : -1;
        var note = running && h!.Phrases[i].Source == "rules" ? Director.RulesNote(feed.Decks) : "";
        var key = running ? $"{System.Runtime.CompilerServices.RuntimeHelpers.GetHashCode(h)}|{i}|{_pinned is not null}|{note}" : "none";
        if (key == _shown && !force) return;
        _shown = key;
        _host.Rebuild(() => running ? Content(h!, i, note) : NoShow());
    }

    static FrameworkElement NoShow() =>
        UI.Unavailable("wand.and.stars", L("No Show Running"), L("The director's decisions appear here, phrase by phrase.")).Margin(0, 80, 0, 0);

    void Pin(int? i)
    {
        _pinned = i;
        Refresh(force: true);
    }

    FrameworkElement Content(Hello h, int i, string rulesNote)
    {
        var d = h.Phrases[i];
        var hasLasers = h.Fixtures.Any(f => f.Kind == FixtureKind.Laser);
        var hasGroups = d.Fields.ContainsKey("grouping") && h.Fixtures.Count(f => f.Kind == FixtureKind.Head) > 4;
        var hasSmoke = h.Fixtures.Any(f => f.Kind == FixtureKind.Smoke);
        var hasWallCells = Director.ShowsWallCells(d, model.Feed.Arc);

        var back = UI.IconButton("chevron.left", "", () => Pin(Math.Max(0, i - 1))).Borderless().Disabled(i == 0);
        var forward = UI.IconButton("chevron.right", "", () => Pin(Math.Min(h.Phrases.Count - 1, i + 1))).Borderless().Disabled(i == h.Phrases.Count - 1);
        var title = UI.VStack(2,
            UI.Text(L("Phrase {0} of {1}", i + 1, h.Phrases.Count), Font.Headline).Center(),
            UI.Text($"{TimeString(d.Start)} – {TimeString(d.End)}", Font.Caption).Secondary().Center());
        title.Alignment = 0.5;
        var sections = new List<UIElement?>
        {
            Director.Ambience(d) ? ShowUI.FormSection(null, UI.HStack(8, UI.Icon("moon.haze").Secondary(),
                UI.Text(L("Ambience: slow light, only the atmosphere from the music"), Font.Callout).Secondary().Wrap().Grow())) : null,
            ShowUI.FormSection(null,
                UI.HStack(back, title.Grow(), forward),
                _pinned is null ? null : UI.Button(L("Follow the Show"), () => Pin(null)).Align(HorizontalAlignment.Stretch)),
            ShowUI.FormSection(L("Moment"),
                ShowUI.Labeled(L("Section"), UI.HStack(6,
                    new Border { Width = 9, Height = 9, CornerRadius = new CornerRadius(4.5), Background = ShowUI.Section(d.Section) },
                    UI.Text(Capitalized(d.Source == "astra" ? d["role"] : d.Section)).Secondary(),
                    d.DropScore >= Timeline.DropScore ? UI.Icon("bolt.fill").Foreground(Tint.Yellow) : null,
                    Confidence(d, "section"))),
                ShowUI.Labeled(L("Intensity"), IntensityPips.Build(d.Intensity)),
                ShowUI.Labeled(L("Palette"), UI.HStack(4, [
                    UI.Text(Capitalized(d.Palette)).Secondary(),
                    .. d.Swatches.Select(c => (UIElement)new Border
                    {
                        Width = 12, Height = 12, CornerRadius = new CornerRadius(3), Background = Tint.Brush(Tint.From(c)),
                    })])),
                Director.Brightness(d) is { } brightness ? ShowUI.Labeled(L("Brightness"), IntensityPips.Build(brightness, labelHidden: true)) : null,
                Director.Drop(d) is { } drop ? ShowUI.Labeled(L("Drop"), drop) : null,
                ShowUI.Labeled(L("Decided by"), Director.Source(d.Source))),
        };
        if (d.Source == "astra") return UI.VStack(16, [.. sections, .. Written(d)]).Padding(16, 14);
        sections.AddRange([
            ShowUI.FormSection(L("Pars"),
                Row(L("Between hits"), d, "par_base"),
                Row(L("On a hit"), d, "par_accent"),
                Row(L("A hit is"), d, "trigger")),
            ShowUI.FormSection(L("Moving Heads"),
                Row(L("Light"), d, "head_light"),
                Row(L("Path"), d, "movement"),
                Row(L("Formation"), d, "formation"),
                Row(L("Aim"), d, "aim"),
                Row(L("Colour"), d, "head_color"),
                Row(L("Beam"), d, "beam_fx"),
                Row(L("Gobos"), d, "gobo_style"),
                Row(L("Dynamics"), d, "dynamics"),
                d.Fields.ContainsKey("move_clock") ? Row(L("Clock"), d, "move_clock", Director.Clock) : null,
                Director.Pace(d) is { } pace ? ShowUI.Labeled(L("Pace"), pace) : null,
                Director.Has(d, "head_trigger", "same") ? Row(L("Pulses on"), d, "head_trigger") : null),
        ]);
        if (hasGroups)
            sections.Add(ShowUI.FormSection(L("Groups"),
                Row(L("Together"), d, "grouping"),
                Director.ShowsFeatured(d) ? Row(L("Featured"), d, "featured") : null,
                d["grouping"] == "split" ? Row(L("Others' path"), d, "movement2") : null,
                d["grouping"] == "split" ? Row(L("Others' formation"), d, "formation2") : null,
                Row(L("Layering"), d, "layer_split"),
                Row(L("Base glow"), d, "base_glow")));
        if (hasLasers)
            sections.Add(ShowUI.FormSection(L("Lasers"),
                Row(L("Look"), d, "laser_look"),
                d["laser_look"] != "off" ? Row(L("Movement"), d, "laser_move") : null,
                d["laser_look"] != "off" ? Row(L("Colour"), d, "laser_color") : null));
        var sequence = Director.Has(d, "sequence", "");
        var special = Director.Has(d, "special", "off");
        if (sequence || hasWallCells || hasSmoke || special)
            sections.Add(ShowUI.FormSection(L("More"),
                sequence ? Row(L("Sequencing"), d, "sequence") : null,
                hasWallCells ? Row(L("Wall cells"), d, "wall_cells") : null,
                hasSmoke ? Row(L("Smoke"), d, "fog") : null,
                special ? Row(L("Special"), d, "special") : null));
        if (h.Screen)
            sections.Add(ShowUI.FormSection(L("LED Wall"), Row(L("Shows"), d, "screen")));
        if (Director.BestProbabilities(d) is { } probs)
            sections.Add(ShowUI.FormSection(L("How Sure: {0}", probs.Title), [.. probs.Values.Select(v => (UIElement)UI.HStack(8,
                UI.Text(v.Key.Replace('_', ' '), Font.Callout).Frame(width: 110),
                UI.Progress(v.P).Grow(),
                UI.Text(Num.Pct(v.P), Font.Callout).Secondary().Frame(width: 38).AlignRight()))]));
        else if (d.Source == "rules")
            sections.Add(ShowUI.FormSection(null, UI.Text(rulesNote, Font.Callout).Secondary().Wrap()));
        if (d.Prompt.Length > 0)
            sections.Add(ShowUI.FormSection(null, new Expander
            {
                Header = d.Source == "astra-director" ? L("What Astra heard") : L("What the AI was told"),
                Content = UI.Text(d.Prompt, Font.MonoCaption).Wrap().Selectable(),
                HorizontalAlignment = HorizontalAlignment.Stretch,
                HorizontalContentAlignment = HorizontalAlignment.Stretch,
            }));
        return UI.VStack(16, [.. sections]).Padding(16, 14);
    }

    /// A phrase GPT-6.3 Astra cut itself: what it hears there, why it plays this, and what plays.
    static UIElement[] Written(Decision d) =>
    [
        ShowUI.FormSection(L("Heard"),
            UI.Text(d["heard"]).Wrap().Selectable(),
            Director.Has(d, "why", "") ? UI.Text(d["why"], Font.Callout).Secondary().Wrap().Selectable() : null),
        ShowUI.FormSection(L("What plays"), [.. d.Rows.Select(r => (UIElement)ShowUI.Labeled(Director.Line(r.Name), UI.Text(r.Value).Secondary()))]),
    ];

    /// A decision's value, and how sure the director was of it.
    static Stack Row(string title, Decision d, string key, Func<string, string>? label = null) =>
        ShowUI.Labeled(title, UI.HStack(6, UI.Text(label is null ? Director.Value(d, key) : label(d[key])).Secondary(), Confidence(d, key)));

    static FrameworkElement? Confidence(Decision d, string key)
    {
        if (!d.Confidence.TryGetValue(key, out var v)) return null;
        var tone = Director.Confidence(v);
        return ShowUI.Capsule(UI.Text(Num.Pct(v), Font.Caption2).Foreground(ShowUI.Brush(tone)), ShowUI.Brush(tone, 0.18), 5, 1);
    }
}
