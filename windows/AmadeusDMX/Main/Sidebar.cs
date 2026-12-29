// The sidebar: the pages, and at the bottom the engine's state and this version with its updates.
using System.Globalization;
using Microsoft.UI.Xaml.Media;

namespace AmadeusDMX;

public sealed class Sidebar(AppModel model, MainWindow window)
{
    /// The pages, for the NavigationView (Tag: the Section).
    public IEnumerable<NavigationViewItem> Items() => SectionExtensions.All.Select(s =>
        new NavigationViewItem { Content = s.Title(), Icon = new FontIcon { Glyph = Symbols.Glyph(s.Symbol()), FontFamily = Theme.SymbolFont }, Tag = s }
            .Tooltip(s.Help())
            .Bind(model, nameof(AppModel.ShowState), i =>
            {
                // the engine page says when the engine stopped by itself
                if (s == Section.Engine) i.InfoBadge = model.ShowState.Kind == ShowStateKind.Failed ? new InfoBadge { Value = -1 } : null;
            }));

    /// The engine's card and the version line, with "Amadeus DMX" on its side above them where there is room.
    public FrameworkElement Footer(NavigationView nav)
    {
        var cards = UI.VStack(6, new EngineFooter(model, window).Build(), new VersionFooter(model).Build()).Padding(10);
        var mark = new SidebarWordmark();
        var footer = UI.VStack(0, mark.View, cards);
        // the room between the last page and the cards: the pane's height less the pages and the cards (not the
        // footer's own height, which holds the wordmark: that would chase itself)
        void Fit()
        {
            var last = nav.MenuItems.OfType<FrameworkElement>().LastOrDefault();
            if (last is null || last.ActualHeight == 0 || nav.ActualHeight == 0) { mark.Fit(0, 0); return; }
            var pagesEnd = last.TransformToVisual(nav).TransformPoint(new Windows.Foundation.Point(0, last.ActualHeight)).Y;
            mark.Fit(nav.ActualHeight - pagesEnd - cards.ActualHeight, nav.OpenPaneLength);
        }
        nav.SizeChanged += (_, _) => Fit();
        cards.SizeChanged += (_, _) => Fit();
        nav.Loaded += (_, _) => Fit();
        return footer;
    }
}

/// "Amadeus DMX" turned on its side, quietly, in the free space between the pages and the engine's card (as on the
/// Mac). Only where it fits whole: a short window leaves it out rather than crowd the card. Decoration only: screen
/// readers skip it (the version line names the app) and clicks go through it.
public sealed class SidebarWordmark
{
    const double Margin = 28, Shortest = 150, Longest = 300, Thick = 60;

    readonly Canvas _canvas = new() { IsHitTestVisible = false, Visibility = Visibility.Collapsed };
    readonly Viewbox _box = new() { Stretch = Stretch.Uniform, StretchDirection = StretchDirection.DownOnly, Height = Thick };

    public FrameworkElement View => _canvas;

    public SidebarWordmark()
    {
        var text = new TextBlock { FontSize = 46, CharacterSpacing = -10, Foreground = Tint.Brush(Tint.White, 0.13) };
        text.Inlines.Add(new Microsoft.UI.Xaml.Documents.Run { Text = "Amadeus", FontWeight = Microsoft.UI.Text.FontWeights.Light });
        text.Inlines.Add(new Microsoft.UI.Xaml.Documents.Run
        {
            Text = "DMX", FontWeight = Microsoft.UI.Text.FontWeights.SemiBold, Foreground = Tint.Brush(Tint.Accent, 0.45),
        });
        _box.Child = text;
        // read from the bottom up, like a book's spine
        _box.RenderTransformOrigin = new Windows.Foundation.Point(0.5, 0.5);
        _box.RenderTransform = new RotateTransform { Angle = -90 };
        _canvas.Children.Add(_box);
        Microsoft.UI.Xaml.Automation.AutomationProperties.SetAccessibilityView(_canvas, Microsoft.UI.Xaml.Automation.Peers.AccessibilityView.Raw);
    }

    double _width;

    /// Give it the free height; too little and it steps aside.
    public void Fit(double free, double width)
    {
        _width = width;
        var length = free - 2 * Margin;
        if (length < Shortest) { _canvas.Visibility = Visibility.Collapsed; return; }
        _box.Width = Math.Min(length, Longest);
        _canvas.Height = free;
        _canvas.Visibility = Visibility.Visible;
        Place();
    }

    // the canvas doesn't clip: the box, wider than the pane before it turns, stands centred in it
    void Place()
    {
        Canvas.SetLeft(_box, (_width - _box.Width) / 2);
        Canvas.SetTop(_box, (_canvas.Height - Thick) / 2);
    }
}

/// The engine at a glance, at the bottom of the sidebar.
public sealed class EngineFooter(AppModel model, MainWindow window)
{
    public FrameworkElement Build()
    {
        // rebuilt when the app's state changes, and when the feed's link or kind changes (not with every frame's
        // time: a button rebuilt 5 times a second can't be clicked). The link comes with every feed update: its
        // jitter moves in place, only another DJ laptop or the link going up or down rebuilds. The power meter's
        // numbers move in place too (PowerLine): a rebuild for every sample, all night, piles up in Windows' memory.
        var live = UI.Live([model], Content)
            .BindAll(model.Power, c => { if (PowerShape() != _power) c.Rebuild(Content); })
            .Bind(model.Feed, [nameof(LiveFeed.Link), nameof(LiveFeed.Lite), nameof(LiveFeed.State)], c =>
            {
                var feed = model.Feed;
                var shape = $"{feed.Link?.Name}|{feed.Link?.Up}|{feed.Lite}|{feed.State}";
                if (shape != _shape) c.Rebuild(Content);
                else if (_linkLine is not null && feed.Link is { } link) _linkLine.Text = LinkLine(link);
            });
        var card = UI.Card(live, padding: 12, corner: 14);
        // the power meter runs while the show does
        return card.Bind(model, nameof(AppModel.EngineRunning), _ => Meter(model.EngineRunning));
    }

    void Meter(bool running)
    {
        // the 3D stage adds its frames' GPU time (Direct3D timestamp queries) to the meter
        StageRenderer.OnGPUTime ??= s => model.Power.GpuSeconds += s;
        if (running) model.Power.Start(() => model.Engine.Pid); else model.Power.Stop();
    }

    string? _shape;
    (bool, bool, bool, bool, bool)? _power;
    TextBlock? _linkLine;

    (bool, bool, bool, bool, bool) PowerShape() =>
        (model.Power.Measured, model.Power.StageIsHeavy, model.Power.OnBattery, model.Power.LowPower, model.Power.Hot);

    static string LinkLine(LinkStatus link) => link.Up ? L("{0} · {1:F0} ms jitter", link.Name, link.JitterMs) : L("{0}: link down", link.Name);

    UIElement Content()
    {
        _shape = $"{model.Feed.Link?.Name}|{model.Feed.Link?.Up}|{model.Feed.Lite}|{model.Feed.State}";
        _power = PowerShape();
        _linkLine = null;
        var state = model.ShowState;
        var fps = model.Feed.State == FeedState.Connected && state.IsActive && !model.Feed.Lite
            ? UI.Text("", Font.Caption).Secondary().Bind(model.Feed, nameof(LiveFeed.Fps),
                  t => t.Text = L("{0} fps", Math.Round(model.Feed.Fps)))
            : null;
        var rows = new List<UIElement?>
        {
            UI.HStack(8, UI.Icon(state.Symbol).Foreground(state.Color), UI.Text(model.ShowTitle, Font.Callout).Bold(), UI.Spacer(), fps),
        };
        if (model.EngineRunning && model.Power.Measured)
        {
            rows.Add(PowerLine.Build(model.Power, model.Mode.Renders3D()));
            if (model.Mode.SendsDMX() && model.Mode.Renders3D() && model.Power.StageIsHeavy)
                rows.Add(PowerWarning.Build(model.Power, () => model.SetMode(ShowMode.Perform)));
        }
        if (state.Kind == ShowStateKind.Failed)
            rows.Add(UI.Text(state.Reason, Font.Caption).Secondary().Wrap(6));
        else if (model.Feed.Link is { } link && model.EngineRunning)
        {
            var line = UI.Label(link.Up ? "laptopcomputer" : "exclamationmark.triangle.fill", LinkLine(link), Font.Caption)
                .Foreground(link.Up ? Theme.Brush("TextFillColorSecondaryBrush") : Tint.Brush(Tint.Orange));
            _linkLine = line.Children.OfType<TextBlock>().FirstOrDefault();
            rows.Add(line);
            if (model.EngineFirewall is { BlockedOn: { } profile } fw) rows.Add(FirewallRows(fw, profile, link.Name));
        }
        else if (state.Kind == ShowStateKind.WaitingForDJ)
            rows.Add(UI.Text(model.DjWaiting, Font.Caption).Secondary().Wrap());
        else if (state.Kind == ShowStateKind.Attached)
            rows.Add(UI.Text(L("An engine started outside the app is running; the app shows its lights."), Font.Caption).Secondary().Wrap());
        else if (model.CurrentSet is { } set)
        {
            var output = new HyperlinkButton
            {
                Content = UI.Label("cable.connector", set.IsVirtual || !model.SendArtNet ? L("Visualiser only") : set.OutputText, Font.Caption).Secondary(),
                Padding = new Thickness(0),
            }.Tooltip(L("DMX Output (Ctrl+Shift+D)"));
            output.Click += (_, _) => { model.DmxSet = ""; window.OpenDMX(); };  // the show's output: the show's set
            rows.Add(output);
        }
        return UI.VStack(6, [.. rows]);
    }

    /// Windows Firewall keeps the DJ laptop's decks from the engine: say so, and let them in.
    static UIElement FirewallRows(FirewallWatch fw, NetProfile profile, string dj) =>
        UI.VStack(4,
            UI.Text(L("Windows Firewall keeps {0}'s decks out on this network (a {1} network to Windows).", dj, Firewall.Name(profile)),
                    Font.Caption).Foreground(Tint.Orange).Wrap(3),
            UI.Button(fw.Allowing ? L("Allowing…") : L("Allow the Engine…"), () => _ = fw.Allow()).Disabled(fw.Allowing).Font(Font.Caption)
                .Tooltip(L("Windows asks for an administrator.")),
            fw.Note is { } note ? UI.Text(note, Font.Caption).Secondary().Wrap() : null);
}

/// This version and its updates, under the engine's card: not everybody looks in Settings. A newer one gets its
/// one click here; the line opens the update settings. It checks by itself only when checking automatically is on,
/// and never while a show runs.
public sealed class VersionFooter(AppModel model)
{
    public FrameworkElement Build()
    {
        var view = UI.Live(model.Updates, Content).Padding(6, 0);
        view.Loaded += (_, _) => Refresh();
        return view.Bind(model, nameof(AppModel.EngineRunning), _ => { if (!model.EngineRunning) Refresh(); });
    }

    /// The sidebar's own check: only with checking automatically on (opt-in), never during a show.
    void Refresh()
    {
        var u = model.Updates;
        if (u.IsAvailable && u.ChecksAutomatically && !model.EngineRunning) u.Refresh();
    }

    UIElement Content()
    {
        var u = model.Updates;
        var (symbol, color) = !u.IsAvailable ? ("info.circle", (Windows.UI.Color?)null) : u.State switch
        {
            UpdateState.Available => ("arrow.down.circle", Tint.Orange),
            UpdateState.UpToDate => ("checkmark.circle.fill", Tint.Green),
            UpdateState.Failed => ("exclamationmark.triangle.fill", Tint.Orange),
            UpdateState.Installing => (u.WaitingForIdle ? "clock" : "arrow.triangle.2.circlepath", null),
            _ => ("info.circle", null),
        };
        var icon = UI.Icon(symbol, 12);
        if (color is { } c) icon.Foreground(c); else icon.Secondary();
        var line = new HyperlinkButton
        {
            Content = UI.HStack(5, icon, UI.Text(Line(u), Font.Caption).Secondary()),
            Padding = new Thickness(0),
        }.Tooltip(!u.IsAvailable ? L("A development build: it updates with the code, not by itself")
            : u.State == UpdateState.Available ? L("{0} is available: you have {1}. Click for the update settings.", u.Newest, u.Version)
            : L("Updates: this version, the newest, and whether to check by itself"));
        Microsoft.UI.Xaml.Automation.AutomationProperties.SetName(line, Line(u));  // its content is a stack: no name of its own
        line.Click += (_, _) => new Flyout { Content = Options(u), Placement = Microsoft.UI.Xaml.Controls.Primitives.FlyoutPlacementMode.RightEdgeAlignedBottom }.ShowAt(line);
        UIElement? action = u.State switch
        {
            UpdateState.Available when u.IsAvailable => UI.Button(L("Update to {0}", u.Newest), () => u.InstallNewest()).Prominent()
                .Disabled(!u.CanCheck).Font(Font.Caption).Tooltip(L("Downloads Amadeus DMX {0} and installs it; Amadeus DMX starts again", u.Newest)),
            UpdateState.Downloading => UI.HStack(4, UI.Progress(u.Progress).Frame(width: 50),
                UI.IconButton("xmark.circle.fill", L("Stop the download"), u.CancelInstall)),
            _ => null,
        };
        var row = UI.HStack(6, line.Grow(), action);
        row.Alignment = 0.5;
        return row;
    }

    static string Line(Updates u)
    {
        if (!u.IsAvailable) return L("Amadeus DMX {0} · development build", u.Version);
        return u.State switch
        {
            UpdateState.Available => u.Version,  // the button names the newer one
            UpdateState.Downloading => L("Downloading {0}…", u.Newest),
            UpdateState.Installing => u.WaitingForIdle ? L("{0} installs when the show stops", u.Newest) : L("Installing {0}…", u.Newest),
            UpdateState.Checking => L("Amadeus DMX {0} · checking…", u.Version),
            UpdateState.UpToDate => L("Amadeus DMX {0} · up to date", u.Version),
            UpdateState.Failed => L("Amadeus DMX {0} · couldn’t check", u.Version),
            _ => $"Amadeus DMX {u.Version}",
        };
    }

    /// The flyout: the status with its one click, and whether to check and install by itself.
    static FrameworkElement Options(Updates u)
    {
        if (!u.IsAvailable)
            return UI.VStack(6, UI.Text($"Amadeus DMX {u.Version}", Font.Headline),
                UI.Text(L("A development build: it updates with the code, not by itself.")).Secondary().Wrap()).Frame(width: 340);
        var toggles = UI.Live(u, () => UI.VStack(4,
            UI.Row(L("Check for updates automatically"), UI.Toggle("", u.ChecksAutomatically, v => u.ChecksAutomatically = v)),
            UI.Row(L("Download and install updates by themselves"),
                UI.Toggle("", u.InstallsAutomatically, v => u.InstallsAutomatically = v).Disabled(!u.ChecksAutomatically))));
        return UI.VStack(10,
            UpdateStatusView.Build(u, "Amadeus DMX", L("when the show stops")),
            toggles,
            UI.Text(UpdatesSection.Rules, Font.Caption).Secondary().Wrap()).Frame(width: 360);
    }
}

/// What the show costs the computer: the lights against the 3D stage.
public static class PowerLine
{
    public static FrameworkElement Build(PowerMeter power, bool stageOn) =>
        UI.VStack(2,
            Row(power, L("Lights"), () => power.Engine.Cpu, null),
            stageOn ? Row(power, L("3D stage"), () => power.Stage.Cpu, () => power.Gpu) : null)
        .Tooltip(L("CPU use (100% = one core) of the light engine and of the app's 3D stage, and the GPU time the stage takes. Measured every {0} s.",
                   (int)PowerMeter.Interval.TotalSeconds));

    // one line each, however narrow the sidebar: a taller footer would push the show's timeline out of the window
    static FrameworkElement Row(PowerMeter power, string name, Func<double> cpu, Func<double>? gpu) =>
        UI.HStack(6,
            UI.Text(name, Font.Caption).Secondary().Frame(width: 58),
            UI.Text("", Font.Caption).Secondary().Lines(1).BindAll(power, t =>
            {
                var text = gpu is null ? L("{0:F0}% CPU", cpu() * 100) : L("{0:F0}% CPU · GPU {1:F0}%", cpu() * 100, gpu() * 100);
                if (t.Text != text) t.Text = text;
            }));
}

/// The 3D stage costs more than the show can spare: say so, and offer Perform Only.
public static class PowerWarning
{
    // short, on one line with its button (the whole story in the tooltip): the footer must stay low
    public static FrameworkElement Build(PowerMeter power, Action performOnly)
    {
        var ratio = (power.Stage.Cpu + power.Gpu) / Math.Max(power.Engine.Cpu, 0.05);
        string? why = power.Hot ? L("The computer is getting hot") : power.LowPower ? L("Battery saver is on") : power.OnBattery ? L("On battery") : null;
        var cost = L("3D is heavy");
        var shortText = power.Hot ? L("Hot · {0}", cost) : power.LowPower ? L("Battery Saver · {0}", cost) : power.OnBattery ? L("Battery · {0}", cost) : cost;
        var longCost = ratio >= 1.5 ? L("the 3D stage takes {0}× what the lights do", Math.Round(ratio)) : L("the 3D stage adds to the load");
        var reason = why is null ? L("{0}. During a gig, Perform Only keeps the lights on time.", longCost)
            : L("{0}: {1}. During a gig, Perform Only keeps the lights on time.", why, longCost);
        var button = UI.Button(L("Perform Only"), performOnly).Font(Font.Caption).Padding(6, 2);
        return UI.HStack(6,
            UI.Icon("exclamationmark.triangle.fill", Theme.Size(Font.Caption)).Foreground(Tint.Orange),
            UI.Text(shortText, Font.Caption).Foreground(Tint.Orange).Lines(1),  // (on its own in the row: it gives way, not the button)
            UI.Spacer(),
            button)
        .Tooltip(L("{0} Perform Only: the lights only, no 3D stage, so the computer's power goes to the show.", reason));
    }
}
