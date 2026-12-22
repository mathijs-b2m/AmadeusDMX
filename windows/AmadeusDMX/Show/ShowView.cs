// The show: the stage edge to edge, glass panels floating over it, the night and the director in the side column.
namespace AmadeusDMX;

/// The show's side column: the night first (what the operator plays during the night), the director's reasoning
/// as a second tab.
public sealed class SidePanel(AppModel model)
{
    public FrameworkElement Build()
    {
        var feed = model.Feed;
        var tabs = UI.Segmented([SideTab.Night, SideTab.Director], model.SideTab,
            t => t == SideTab.Night ? L("Night") : L("Director"), t => model.SideTab = t).Padding(14, 10);
        tabs.HorizontalAlignment = HorizontalAlignment.Center;
        tabs.Width = 260;   // one compact switch at the top of the column, its two halves alike
        tabs.Bind(model, nameof(AppModel.SideTab), s =>
        {
            // the Why on the track card switches it too
            foreach (var b in s.Children.OfType<Microsoft.UI.Xaml.Controls.Primitives.ToggleButton>())
                b.IsChecked = b.Tag is SideTab t && t == model.SideTab;
        });
        // each built once and kept: the scroll positions and the open folds stay put
        var night = new NightCard(model, docked: true).Build();
        var director = new DirectorInspector(model).Build();
        var noShow = UI.Unavailable("moon.stars", L("No Show Running"), L("Start the show (Ctrl+R) for the night's controls."))
            .Margin(0, 80, 0, 0).Align(VerticalAlignment.Top);
        var host = new ContentControl
        {
            HorizontalContentAlignment = HorizontalAlignment.Stretch, VerticalContentAlignment = VerticalAlignment.Stretch, IsTabStop = false,
        };
        void Show(FrameworkElement _)
        {
            var shown = model.SideTab == SideTab.Director ? director
                : feed.Arc is not null && feed.State == FeedState.Connected ? night : noShow;
            if (!ReferenceEquals(host.Content, shown)) host.Content = shown;
        }
        host.Bind(model, nameof(AppModel.SideTab), Show).Bind(feed, [nameof(LiveFeed.Arc), nameof(LiveFeed.State)], Show);
        return UI.VStack(0, tabs, host.Grow());
    }
}

public sealed class ShowView(AppModel model)
{
    /// The stage's camera, haze, LED wall… (Swift's StageController, a @StateObject of the window): kept while
    /// the app runs, like the page itself (MainWindow builds it once).
    public StageSettings Stage { get; } = new();

    public FrameworkElement Build()
    {
        var feed = model.Feed;

        // the stage, or the Perform board: no 3D view at all in Perform Only (nothing is drawn 60 times a second)
        bool? renders = null;
        var back = new ContentControl
        {
            HorizontalContentAlignment = HorizontalAlignment.Stretch, VerticalContentAlignment = VerticalAlignment.Stretch, IsTabStop = false,
        }.Bind(model, nameof(AppModel.Mode), c =>
        {
            if (renders == model.Mode.Renders3D()) return;  // the same kind: keep it (the stage is costly to make)
            renders = model.Mode.Renders3D();
            c.Content = renders == true ? StageHost.Create(model, Stage) : new PerformBoard(model).Build();
        });

        var noSet = UI.Unavailable("square.stack.3d.up.slash", L("No Set"), L("Create a set to see the rig here."));
        void NoSet(FrameworkElement e) => e.Visible(model.Mode.Renders3D() && model.StageInput() is null);
        noSet.Bind(model, [nameof(AppModel.Mode), nameof(AppModel.SelectedSet), nameof(AppModel.SelectedRig), nameof(AppModel.ConfigVersion)], NoSet)
             .Bind(feed, [nameof(LiveFeed.Hello), nameof(LiveFeed.State)], NoSet);

        // the cards: at the top the track, the night and the decks; at the bottom the timeline and the stage's controls
        var nightCard = new NightCard(model);
        // the side column closed: the night floats over the stage as before (open, it is the column's Night tab)
        void Night(FrameworkElement n) => n.Visible(!model.ShowInspector && feed.Arc is not null && feed.State == FeedState.Connected);
        var night = nightCard.Build().Align(VerticalAlignment.Top)
            .Bind(feed, [nameof(LiveFeed.Arc), nameof(LiveFeed.State)], Night).Bind(model, nameof(AppModel.ShowInspector), Night);
        var decks = new DecksCard(model).Build().Align(VerticalAlignment.Top);
        void Decks(FrameworkElement e) => e.Visible(feed.Decks.Count > 0 && (model.EngineRunning || model.ShowState.Kind == ShowStateKind.Attached));
        decks.Bind(feed, nameof(LiveFeed.Decks), Decks).Bind(model, [nameof(AppModel.EngineRunning), nameof(AppModel.ShowState)], Decks);
        // the track's card takes the free room (up to its 420) and gives way first on a narrow page, so the night
        // card stays on the page and clear of the inspector (a laptop screen)
        var playing = new NowPlayingCard(model).Build().Align(VerticalAlignment.Top);
        playing.MinWidth = 160;
        var top = UI.HStack(12,
            playing.Grow(),
            night,
            decks);

        Hello? shown = null;
        var timeline = new ContentControl { HorizontalContentAlignment = HorizontalAlignment.Stretch, IsTabStop = false, VerticalAlignment = VerticalAlignment.Bottom }
            .Bind(feed, [nameof(LiveFeed.Hello), nameof(LiveFeed.State)], c =>
            {
                var h = feed.State == FeedState.Connected ? feed.Hello : null;
                if (ReferenceEquals(h, shown) && (c.Content is not null) == (h is not null)) return;
                shown = h;
                c.Content = h is null ? null : new TimelineCard(model, h).Build();
            });
        var controls = new StageControls(Stage, model).Build().Align(VerticalAlignment.Bottom)
            .Bind(model, nameof(AppModel.Mode), e => e.Visible(model.Mode.Renders3D()));
        var bottom = UI.HStack(12, timeline.Grow(), controls);

        // OpenAI refuses the key: the show goes on with the rules, so it has to be said
        var key = new ContentControl { HorizontalContentAlignment = HorizontalAlignment.Stretch, IsTabStop = false };
        void Key(ContentControl c) => c.Content = model.AiKeyWarning is { } warning ? ShowUI.Glass(UI.HStack(10,
            Form.Note("key", warning, Tint.Orange).Grow(),
            UI.Button(L("Open Settings…"), () => { model.SettingsTab = "director"; model.Section = Section.Settings; })
                .Tooltip(L("Settings › Director: enter a new OpenAI API key"))), 10, 10) : null;
        key.Bind(feed, nameof(LiveFeed.AiKey), Key).Bind(model, nameof(AppModel.AiKeyChecked), Key);

        // Without Genre recognition a track's genre is unknown (unless the AI or a tag names it), and the pack is a
        // scroll away in Settings: the Show page asks for it, and installs it right here
        var genre = new ContentControl { HorizontalContentAlignment = HorizontalAlignment.Stretch, IsTabStop = false };
        genre.Bind(model, nameof(AppModel.Workspace), c => { _ = model.RefreshPacks(); });
        genre.Bind(model, [nameof(AppModel.Packs), nameof(AppModel.PackInstalling), nameof(AppModel.PackFailed), nameof(AppModel.GenrePackLater)], c =>
        {
            var pack = model.GenrePackLater ? null : model.MissingGenrePack;
            c.Visible(pack is not null);
            if (pack is null) { c.Content = null; return; }
            var installing = model.PackInstalling == pack.Name;
            var text = installing ? L("Installing Genre recognition…")
                : model.PackFailed == pack.Name ? L("Genre recognition isn't installed: {0}", model.PackInstall.Failure)
                : L("Amadeus can't hear what genre a track is yet, so many tracks get the same everyday show. Install Genre recognition to give every genre its own.")
                    + (KeySource.Current(Keychain.OpenAIKey, model.Workspace).Where == KeySource.Kind.None ? " " + L("An OpenAI API key (Settings › Director) helps too.") : "");
            c.Content = ShowUI.Glass(UI.HStack(10, Form.Note("waveform", text, Tint.Orange).Grow(),
                installing ? UI.Spinner() : null,
                installing ? null : UI.Link(L("Don't Ask Again"), () => model.HideGenrePack(true))
                    .Tooltip(L("You can still install it: Settings › General › Optional packs")),
                installing ? null : UI.Button(L("Not Now"), () => model.HideGenrePack(false)),
                installing ? null : UI.Button(L("Install ({0})…", pack.Size), () => _ = PacksSection.Ask(genre.XamlRoot, model, pack))
                    .Prominent().Disabled(model.PackInstalling is not null)), 10, 10);
        });
        var notes = UI.VStack(12, key, genre);

        var cards = UI.VStack(12, notes, top, UI.Spacer(), bottom).Padding(16)
            .Bind(model, nameof(AppModel.CleanStage), c => c.Visible(!model.CleanStage));   // (none on a Clean Stage)
        // the night ends above the timeline: on a short page (a laptop screen) its body scrolls, not runs off.
        // Measured on the window (its XamlRoot): the page's own panels grow with what they hold, a card taller
        // than the page included
        var root = new Grid();
        void Fit()
        {
            if (root.XamlRoot is not { } xr || xr.Size.Height <= 0) return;
            var pageTop = root.TransformToVisual(null).TransformPoint(default).Y;
            // the padding, the notes' row and the stack's gaps (notes, top, spacer, bottom: three gaps of 12)
            var room = xr.Size.Height - pageTop - 32 - notes.ActualHeight - 36 - bottom.ActualHeight;
            nightCard.Room = Math.Max(160, room);
        }
        void Root(XamlRoot xr, XamlRootChangedEventArgs e) => Fit();
        root.Loaded += (_, _) => { root.XamlRoot.Changed -= Root; root.XamlRoot.Changed += Root; Fit(); };
        root.Unloaded += (_, _) => { if (root.XamlRoot is { } xr) xr.Changed -= Root; };
        bottom.SizeChanged += (_, _) => Fit();
        notes.SizeChanged += (_, _) => Fit();
        var stage = UI.ZStack(back, noSet, cards);

        // the night and the director, in the side column at the right (Ctrl+Alt+I, the toolbar's button)
        var inspector = new Border
        {
            Child = new SidePanel(model).Build(),
            Background = Theme.Brush("LayerFillColorDefaultBrush"),
            BorderBrush = Theme.Brush("DividerStrokeColorDefaultBrush"),
            BorderThickness = new Thickness(1, 0, 0, 0),
        };
        root.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
        var column = new ColumnDefinition { Width = new GridLength(Inspector) };
        root.ColumnDefinitions.Add(column);
        Grid.SetColumn(inspector, 1);
        root.Children.Add(stage);
        root.Children.Add(inspector);
        return root.Bind(model, [nameof(AppModel.ShowInspector), nameof(AppModel.CleanStage)], _ =>
        {
            var shown = model.ShowInspector && !model.CleanStage;
            column.Width = new GridLength(shown ? Inspector : 0);
            inspector.Visible(shown);
        }).Bind(model, nameof(AppModel.CleanStage), _ => CleanStageCam(model.CleanStage));
    }

    /// The side column's width (the Mac's ideal; it ranges 300–440 there).
    const double Inspector = 380;   // wider than the Mac's 340: WinUI text and buttons run larger (Stage and Movement were cut)

    /// A recording: Show Cam films on a Clean Stage; leaving it, Show Cam is back as it was before.
    void CleanStageCam(bool clean)
    {
        if (clean)
        {
            _camBeforeClean ??= Stage.ShowCam;
            Stage.ShowCam = true;
        }
        else if (_camBeforeClean is { } was)
        {
            Stage.ShowCam = was;
            _camBeforeClean = null;
        }
    }
    bool? _camBeforeClean;
}
