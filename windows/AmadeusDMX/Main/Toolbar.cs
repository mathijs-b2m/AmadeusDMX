// The toolbar: the set, the show's status, the mode and the start/stop button.
using Microsoft.UI.Xaml.Media;
using Microsoft.UI.Xaml.Shapes;
using static AmadeusDMX.Formatting;

namespace AmadeusDMX;

static class ToolbarLabel
{
    /// A menu's face: icon and name, or the icon alone when the toolbar is short on room (the name is in its tooltip).
    public static UIElement Make(AppModel model, string symbol, string title) =>
        model.CompactToolbar ? UI.Icon(symbol) : UI.Label(symbol, title);
}

/// The rig and the set the show runs with: "showcase on club". Most people have one set, and a rig per venue.
public sealed class SetMenu(AppModel model)
{
    public FrameworkElement Build()
    {
        var button = UI.MenuButton(new Border(), () =>
        {
            var combos = model.Combinations;
            var current = new AppModel.Combination(model.SelectedRig, model.SelectedSet);
            var items = new List<MenuFlyoutItemBase>();
            if (combos.Count == 0) items.Add(UI.Note(L("No set is placed on a rig yet")));
            else items.AddRange(combos.Select(c => UI.Choice(c.Label, "show", c == current, () => model.ChooseShow(c))));
            items.Add(UI.Separator());
            items.Add(UI.Item(L("Place Sets on Rigs…"), () =>
            {
                model.EditingRig = model.SelectedRig;
                model.EditingRigSet = model.SelectedSet;
                model.Section = Section.Rig;
            }, "square.split.bottomrightquarter"));
            return UI.Menu([.. items]);
        });
        return button.Bind(model, [nameof(AppModel.Combinations), nameof(AppModel.ShowLabel), nameof(AppModel.EngineRunning),
                                   nameof(AppModel.CompactToolbar)], b =>
        {
            var name = model.Combinations.Count == 0 ? L("No Combination") : model.ShowLabel;
            b.Content = ToolbarLabel.Make(model, "square.split.bottomrightquarter", name);
            b.IsEnabled = !model.EngineRunning;
            var tip = model.EngineRunning ? L("A show runs with this set on this rig; stop it to switch")
                : L("The set on the rig the show runs with: the combinations made on the Rigs page");
            b.Tooltip(model.CompactToolbar ? $"{name}. {tip}" : tip);
        });
    }
}

public sealed class StatusPill(AppModel model)
{
    public FrameworkElement Build()
    {
        var time = UI.Text("", Font.Callout).Secondary().Bind(model.Feed, nameof(LiveFeed.Time), t => t.Text = TimeString(model.Feed.Time));
        UIElement Content()
        {
            var state = model.ShowState;
            var dot = new Ellipse { Width = 8, Height = 8, Fill = Tint.Brush(state.Color), VerticalAlignment = VerticalAlignment.Center };
            if (model.Feed.Hello is { } h && state.IsActive)
            {
                var phrase = model.Feed.Phrase;
                var d = phrase >= 0 && phrase < h.Phrases.Count ? h.Phrases[phrase] : null;
                var section = d is null ? null : new Border
                {
                    Background = Tint.Brush(Tint.From(AmadeusKit.Sections.Color(d.Section)), 0.85),
                    CornerRadius = new CornerRadius(999),
                    Padding = new Thickness(7, 2, 7, 2),
                    Child = UI.Text(Capitalized(d.Section), Font.Caption).Bold().Foreground(Tint.White),
                };
                return Row(dot, UI.Text(h.Title, Font.Callout).MaxWidth(260), section);
            }
            return Row(dot, UI.Text(model.ShowTitle, Font.Callout).Secondary(), null);
        }
        // a grid, not a row: the name takes the room left and is cut short ("…") in a narrow window
        static Grid Row(UIElement dot, FrameworkElement name, UIElement? section)
        {
            var g = new Grid { ColumnSpacing = 8 };
            g.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            g.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            g.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            Grid.SetColumn(name, 1);
            g.Children.Add(dot);
            g.Children.Add(name);
            if (section is FrameworkElement s) { Grid.SetColumn(s, 2); g.Children.Add(s); }
            return g;
        }
        // rebuilt when the state, the track or the phrase changes; the time alone follows the feed 5 times a second,
        // beside it (one element can't move into each new rebuild: WinUI refuses an element with a parent still)
        var live = UI.Live(model, Content, nameof(AppModel.ShowState), nameof(AppModel.ShowTitle))
            .Bind(model.Feed, [nameof(LiveFeed.Hello), nameof(LiveFeed.Phrase)], c => c.Rebuild(Content));
        time.Bind(model, [nameof(AppModel.ShowState)], t => t.Visible(model.Feed.Hello is not null && model.ShowState.IsActive))
            .Bind(model.Feed, [nameof(LiveFeed.Hello)], t => t.Visible(model.Feed.Hello is not null && model.ShowState.IsActive));
        var pill = new Grid { ColumnSpacing = 8, Padding = new Thickness(12, 0, 12, 0) };
        pill.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
        pill.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
        Grid.SetColumn(time, 1);
        pill.Children.Add(live);
        pill.Children.Add(time);
        return pill;
    }
}

/// Who decides the show: the rules (instant, offline) or an AI model. It belongs to the set; a running live
/// show follows a change (the rules' plan plays until the AI's plan is ready).
public sealed class DirectorMenu(AppModel model)
{
    IReadOnlyList<DirectorOption> _options = [];
    string _current = "";
    string? _problem;
    DropDownButton? _button;

    string Short => _current switch
    {
        "" => L("Director"),  // (not read yet)
        "rules" => L("Rules"),
        var d when d.StartsWith("ollama:", StringComparison.Ordinal) => L("AI · {0}", d[7..]),
        _ => L("AI"),
    };

    public FrameworkElement Build()
    {
        _button = UI.MenuButton(new Border(), () =>
        {
            var items = _options.Select(d =>
            {
                var i = UI.Choice(d.Available ? d.Label : $"{d.Label} ({d.Note ?? L("not available")})", "director", d.Value == _current,
                                  () => Choose(d.Value));
                i.IsEnabled = d.Available;
                return (MenuFlyoutItemBase)i;
            }).ToList();
            if (_problem is not null) items.Add(UI.Note(_problem));
            return UI.Menu([.. items]);
        });
        Show();
        // the set's director: read again whenever the show's set or rig changes (SwiftUI's .task(id:)), it is chosen
        // elsewhere (Settings), or the setup service comes up (later than the menu waited for it, on a slow computer)
        _button.Bind(model, [nameof(AppModel.SetupReady)], b => { if (model.SetupReady && _current == "") _ = Load(); });
        _button.Bind(model, [nameof(AppModel.CompactToolbar)], _ => Show());
        return _button.Bind(model, [nameof(AppModel.SelectedRig), nameof(AppModel.SelectedSet), nameof(AppModel.DirectorChanges)], b => { _ = Load(); });
    }

    void Show()
    {
        if (_button is null) return;
        _button.Content = ToolbarLabel.Make(model, _current is "rules" or "" ? "list.bullet.rectangle" : "sparkles", Short);
        _button.IsEnabled = model.SelectedSet.Length > 0;
        _button.Tooltip(L("Decision model of this set: {0}", _options.FirstOrDefault(o => o.Value == _current)?.Label ?? _current));
    }

    async Task Load()
    {
        var (rig, set) = (model.SelectedRig, model.SelectedSet);
        Show();
        if (set.Length == 0 || !await model.EnsureSetupService()) return;
        try
        {
            // the set's own first: listing the models can take a while (it looks for a local one), or fail
            var raw = await model.Api.Rig(rig, set);
            if ((rig, set) != (model.SelectedRig, model.SelectedSet)) return;  // changed meanwhile: that load wins
            _current = raw.GetValueOrDefault("director")?.String ?? "rules";
            Show();
            _options = await model.Api.Directors();
        }
        catch (Exception e) when (e is HttpRequestException or SetupAPIException or TaskCanceledException or System.Text.Json.JsonException) { }
        Show();
    }

    async void Choose(string value)
    {
        var before = _current;
        _current = value;
        Show();
        try
        {
            await model.SetDirector(value);
            _problem = null;
        }
        catch (Exception e) when (e is HttpRequestException or SetupAPIException or TaskCanceledException or System.Text.Json.JsonException)
        {
            _current = before;
            _problem = L("Couldn't switch: {0}", e.Message);
        }
        Show();
    }
}

public sealed class ModeMenu(AppModel model)
{
    public FrameworkElement Build()
    {
        var button = UI.MenuButton(new Border(), () => UI.Menu([.. ShowModes.All.Select(m =>
            (MenuFlyoutItemBase)UI.Choice(m.Title(), "mode", model.Mode == m, () => model.SetMode(m), m.Symbol()).Tooltip(m.Detail()))]));
        return button.Bind(model, [nameof(AppModel.Mode), nameof(AppModel.CompactToolbar)], b =>
        {
            b.Content = ToolbarLabel.Make(model, model.Mode.Symbol(), model.Mode.Title());
            b.Tooltip($"{model.Mode.Title()}: {model.Mode.Detail()}");
        });
    }
}

public sealed class EngineButton(AppModel model, MainWindow window)
{
    public FrameworkElement Build() => UI.Live(model, Content, nameof(AppModel.EngineRunning));

    UIElement Content()
    {
        if (model.EngineRunning)
            return UI.Button(L("Stop"), model.StopShow, "stop.fill").Tooltip(L("Stop the show (the lights black out) Ctrl+R"));
        var start = new SplitButton { Content = UI.Label("play.fill", L("Start")) };
        start.Click += (_, _) => _ = model.AskAndStartLive(start.XamlRoot);
        var flyout = new MenuFlyout();
        flyout.Opening += (_, _) =>
        {
            flyout.Items.Clear();
            foreach (var dj in model.Workspace?.DJSources() ?? [])
            {
                var untested = dj.Verified.StartsWith("not yet", StringComparison.Ordinal);
                flyout.Items.Add(UI.Item(untested ? L("Start Live Show ({0}, untested)", dj.App) : L("Start Live Show ({0})", dj.App), () => _ = model.AskAndStartLive(start.XamlRoot, dj.Name), "dot.radiowaves.left.and.right"));
            }
            flyout.Items.Add(UI.Item(L("Start with a DJ Laptop…"), () => DJLinkSheet.Present(model, window), "laptopcomputer.and.arrow.down"));
            flyout.Items.Add(UI.Item(L("Play a Track…"), () => PlayPanel.Choose(model, window), "music.note"));
            flyout.Items.Add(UI.Item(L("Play a Track as Timecode Show…"), () => PlayPanel.Choose(model, window, PlayProgram.Timecode), "metronome"));
            if (model.EditedShow is { } edited)  // Start plays what is being edited; the show chosen before stays at hand
            {
                flyout.Items.Add(UI.Separator());
                flyout.Items.Add(new MenuFlyoutItem { Text = L("Plays {0}, the one being edited", edited.Label), IsEnabled = false });
                flyout.Items.Add(UI.Item(L("Start Live Show with {0} Instead", model.ShowLabel), () => _ = model.AskAndStartLive(start.XamlRoot, edited: false), "clock.arrow.circlepath"));
            }
        };
        start.Flyout = flyout;
        return start.Bind(model, [nameof(AppModel.Workspace), nameof(AppModel.SelectedSet), nameof(AppModel.ShowState), nameof(AppModel.Section),
                                  nameof(AppModel.EditingRig), nameof(AppModel.EditingRigSet), nameof(AppModel.EditingSet)], b =>
        {
            b.IsEnabled = model.Workspace is not null && model.SelectedSet.Length > 0 && model.ShowState.Kind != ShowStateKind.Attached;
            b.Tooltip(model.ShowState.Kind == ShowStateKind.Attached ? L("An engine is already running outside the app")
                : L("Start the live show with {0}: the lights follow {1} Ctrl+R", model.EditedShow?.Label ?? model.ShowLabel, model.NextSourceName));
        });
    }
}
