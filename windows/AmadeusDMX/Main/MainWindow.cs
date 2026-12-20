// The main window: the menu in the title bar, a sidebar (Show, DMX Output, Sets, Rigs, Engine, Settings), the set on the rig
// and the engine controls in the toolbar above the page.
using System.Runtime.InteropServices;
using Microsoft.UI.Windowing;
using Microsoft.UI.Xaml.Input;
using Microsoft.UI.Xaml.Media;
using Windows.System;

namespace AmadeusDMX;

public sealed partial class MainWindow : Window
{
    readonly AppModel _model;
    readonly Dictionary<Section, FrameworkElement> _pages = [];
    readonly ContentControl _page = new()
    {
        HorizontalContentAlignment = HorizontalAlignment.Stretch, VerticalContentAlignment = VerticalAlignment.Stretch, IsTabStop = false,
    };
    readonly NavigationView _nav = new();
    bool _askedOnce;

    public MainWindow(AppModel model)
    {
        _model = model;
        Title = "Amadeus DMX";
        ExtendsContentIntoTitleBar = true;
        AppWindow.TitleBar.PreferredHeightOption = TitleBarHeightOption.Tall;
        var icon = Path.Combine(AppContext.BaseDirectory, "Assets", "AmadeusDMX.ico");
        if (File.Exists(icon)) AppWindow.SetIcon(icon);
        SystemBackdrop = new MicaBackdrop();
        WindowFit.Open(this, 1440, 900, 980, 620);  // a small screen: the whole work area
        Content = Build(out var dragRegion);
        SetTitleBar(dragRegion);
        Activated += (_, _) => FirstShown();
        // a new rig, or a set placed on one: ask how the set goes on it (Swift: MainView's .sheet(item: mountPrompt))
        model.PropertyChanged += (_, e) =>
        {
            if (e.PropertyName == nameof(AppModel.MountPrompt) && model.MountPrompt is { } m)
                MountPromptSheet.Present(model, this, m.Rig, m.Set);
        };
    }

    FrameworkElement Build(out UIElement dragRegion)
    {
        // the title bar: the icon, the name, the menu; the rest of it drags the window
        var drag = new Border { Background = new SolidColorBrush(Microsoft.UI.Colors.Transparent) };
        dragRegion = drag;
        var titleBar = UI.HStack(10,
            new Image { Source = new Microsoft.UI.Xaml.Media.Imaging.BitmapImage(new Uri(Path.Combine(AppContext.BaseDirectory, "Assets", "AmadeusDMX.ico"))), Width = 16, Height = 16 },
            UI.Text("Amadeus DMX", Font.Caption),
            AppCommands.Build(_model, this),
            drag.Grow().Fill()
        ).Padding(14, 0).Frame(height: 48);

        // the sidebar and the page
        var sidebar = new Sidebar(_model, this);
        _nav.PaneDisplayMode = NavigationViewPaneDisplayMode.Left;
        _nav.IsBackButtonVisible = NavigationViewBackButtonVisible.Collapsed;
        _nav.IsSettingsVisible = false;
        _nav.OpenPaneLength = 230;
        _nav.IsTitleBarAutoPaddingEnabled = false;
        foreach (var item in sidebar.Items()) _nav.MenuItems.Add(item);
        _nav.PaneFooter = sidebar.Footer(_nav);
        _nav.SelectionChanged += (_, e) => { if (e.SelectedItem is NavigationViewItem { Tag: Section s }) _model.Section = s; };
        _nav.Bind(_model, nameof(AppModel.Section), n =>
        {
            n.SelectedItem = n.MenuItems.OfType<NavigationViewItem>().FirstOrDefault(i => i.Tag is Section s && s == _model.Section);
            ShowPage();
        });
        _nav.Bind(_model, nameof(AppModel.NeedsSetup), _ => { _pages.Clear(); ShowPage(); });

        var detail = new Grid();
        detail.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
        detail.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
        detail.RowDefinitions.Add(new RowDefinition { Height = new GridLength(1, GridUnitType.Star) });
        var toolbar = Toolbar();
        var banner = new LimiterBanner(_model).Build();  // a row of its own above the page: it pushes the page down, never covers it; it hides itself in Clean Stage
        Grid.SetRow(toolbar, 0);
        Grid.SetRow(banner, 1);
        Grid.SetRow(_page, 2);
        detail.Children.Add(toolbar);
        detail.Children.Add(banner);
        detail.Children.Add(_page);
        _nav.Content = detail;

        var root = new Grid();
        root.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
        root.RowDefinitions.Add(new RowDefinition { Height = new GridLength(1, GridUnitType.Star) });
        Grid.SetRow(titleBar, 0);
        Grid.SetRow(_nav, 1);
        root.Children.Add(titleBar);
        root.Children.Add(_nav);

        // a mode change that needs the show restarted asks first; New Rig… opens its sheet
        root.Bind(_model, nameof(AppModel.PendingMode), _ => { if (_model.PendingMode is { } m) AskToSwitch(m); });
        root.Bind(_model, nameof(AppModel.ShowNewRig), _ => { if (_model.ShowNewRig) NewRigSheet.Present(_model, this); });
        root.Bind(_model, nameof(AppModel.ShowImport), _ => { if (_model.ShowImport) ImportSheet.Present(_model, this); });

        // Clean Stage: the stage alone, full screen (the Show page hides its cards and the inspector itself).
        // Ctrl+Shift+C lives on the window, not the menu: the menu is hidden then; Esc leaves.
        var cleanKey = new KeyboardAccelerator { Key = VirtualKey.C, Modifiers = VirtualKeyModifiers.Control | VirtualKeyModifiers.Shift };
        cleanKey.Invoked += (_, e) => { e.Handled = true; ToggleCleanStage(); };
        root.KeyboardAccelerators.Add(cleanKey);
        root.KeyboardAcceleratorPlacementMode = KeyboardAcceleratorPlacementMode.Hidden;
        // Esc as an accelerator too: hiding the toolbar and the navigation can leave nothing focused, and then a plain
        // KeyDown never reaches the root (accelerators still do)
        var escKey = new KeyboardAccelerator { Key = VirtualKey.Escape };
        escKey.Invoked += (_, e) => { if (_model.CleanStage) { e.Handled = true; _model.CleanStage = false; } };
        root.KeyboardAccelerators.Add(escKey);
        root.Bind(_model, nameof(AppModel.CleanStage), _ =>
        {
            var clean = _model.CleanStage;
            titleBar.Visible(!clean);
            toolbar.Visible(!clean);
            _nav.IsPaneVisible = !clean;
            CleanStageScreen(clean);
        });
        return root;
    }

    /// The page's title and what it is about (the Mac's navigation title and subtitle), then the tools.
    FrameworkElement Toolbar()
    {
        var title = UI.Text("", Font.Headline);
        var subtitle = UI.Text("", Font.Caption).Secondary();
        void Titles(FrameworkElement _)
        {
            title.Text = _model.Section == Section.Show ? (_model.ShowState.IsActive ? _model.Feed.Hello?.Title ?? L("Show") : L("Show")) : _model.Section.Title();
            subtitle.Text = Subtitle();
        }
        var showOnly = UI.HStack(8, new SetMenu(_model).Build(), new DirectorMenu(_model).Build())
            .Bind(_model, nameof(AppModel.Section), s => s.Visible(_model.Section == Section.Show));  // the combination the show runs: only on the Show page
        var inspector = UI.IconButton("sidebar.trailing", L("The night's controls, and what the director decided for this phrase (Director tab)"),
                () => _model.ShowInspector = !_model.ShowInspector)
            .Bind(_model, nameof(AppModel.Section), b => b.Visible(_model.Section == Section.Show));
        Microsoft.UI.Xaml.Automation.AutomationProperties.SetName(inspector, L("Night Panel"));  // the Mac's label: an icon alone here
        // a grid, not a row: the title and the status share what is left and cut their text short ("…"), the tools on
        // the right always keep their room (a long track name pushed them out of a narrow window)
        title.Lines(1);
        subtitle.Lines(1);
        var titles = UI.VStack(0, title, subtitle);
        var pill = new StatusPill(_model).Build();
        pill.HorizontalAlignment = HorizontalAlignment.Center;  // (as wide as it needs, up to its column: then it shortens the name)
        var tools = UI.HStack(8,
            new LimiterButton(_model).Build(),
            new GroupsButton(_model).Build(),
            new ModeMenu(_model).Build(),
            new EngineButton(_model, this).Build(),
            inspector);
        var bar = new Grid { ColumnSpacing = 8, Padding = new Thickness(16, 8, 16, 8) };
        // the title and the status share what is left; both cut their text short when the window is narrow
        GridLength Star(double w) => new(w, GridUnitType.Star);
        foreach (var width in new[] { Star(2), GridLength.Auto, Star(3), GridLength.Auto })
            bar.ColumnDefinitions.Add(new ColumnDefinition { Width = width });
        bar.ColumnDefinitions[0].MinWidth = 140;  // (a star column ignores its content's MinWidth)
        foreach (var (cell, column) in new (FrameworkElement, int)[] { (titles, 0), (showOnly, 1), (pill, 2), (tools, 3) })
        {
            Grid.SetColumn(cell, column);
            bar.Children.Add(cell);
        }
        // short on room (a narrow window): the menus fold to their icons, so the tools on the right keep their place.
        // What the bar needs is measured with the menus' names showing; folded, the last such measure decides when
        // there is room to unfold again.
        double full = 0;
        void Fit()
        {
            if (!_model.CompactToolbar)
            {
                var inf = new Windows.Foundation.Size(double.PositiveInfinity, double.PositiveInfinity);
                showOnly.Measure(inf);
                tools.Measure(inf);
                full = bar.Padding.Left + bar.Padding.Right + 3 * bar.ColumnSpacing
                       + 140 + 170   // the title's least, and room for the status and its time
                       + showOnly.DesiredSize.Width + tools.DesiredSize.Width;
            }
            var compact = bar.ActualWidth > 0 && bar.ActualWidth < full;
            if (compact != _model.CompactToolbar) _model.CompactToolbar = compact;
            // folded, the title gives way too (on the Show page the status beside it names the track as well)
            bar.ColumnDefinitions[0].MinWidth = compact ? 48 : 140;
        }
        bar.SizeChanged += (_, _) => Fit();
        tools.SizeChanged += (_, _) => Fit();      // Start becomes Stop, another mode's name
        showOnly.SizeChanged += (_, _) => Fit();   // another set or rig, the Show page and back
        bar.BindAll(_model, Titles);
        bar.Bind(_model.Feed, nameof(LiveFeed.Hello), Titles);
        return bar;
    }

    /// View › Clean Stage for Recording, and back: to the Show page first.
    public void ToggleCleanStage()
    {
        if (!_model.CleanStage) _model.Section = Section.Show;
        _model.CleanStage = !_model.CleanStage;
    }

    AppWindowPresenterKind? _beforeClean;

    /// Full screen on the display the window is on (a 16:9 screen gives a 16:9 picture), and out again; the pointer
    /// hides until the mouse moves.
    void CleanStageScreen(bool clean)
    {
        var kind = AppWindow.Presenter.Kind;
        if (clean && kind != AppWindowPresenterKind.FullScreen)
        {
            _beforeClean = kind;
            AppWindow.SetPresenter(AppWindowPresenterKind.FullScreen);
            // after the switch to full screen has settled (it moves the window under the pointer, which shows it again)
            var t = DispatcherQueue.CreateTimer();
            t.Interval = TimeSpan.FromSeconds(0.6);
            t.IsRepeating = false;
            t.Tick += (_, _) => { if (_model.CleanStage) SetCursor(IntPtr.Zero); };
            t.Start();
        }
        else if (!clean && _beforeClean is { } before)
        {
            _beforeClean = null;
            AppWindow.SetPresenter(before == AppWindowPresenterKind.FullScreen ? AppWindowPresenterKind.Overlapped : before);
        }
    }

    /// No pointer until the mouse moves (the next move sets the cursor again).
    [DllImport("user32.dll")] static extern IntPtr SetCursor(IntPtr cursor);

    string Subtitle()
    {
        var m = _model;
        switch (m.Section)  // each page about its own thing
        {
            case Section.Set:
                return m.Sets.FirstOrDefault(s => s.Name == m.EditingSet) is { } set ? (set.FixtureCount == 1 ? L("1 fixture") : L("{0} fixtures", set.FixtureCount)) : "";
            case Section.Rig:
                return m.Rigs.FirstOrDefault(r => r.Name == m.EditingRig) is { } r
                    ? r.Summary + (m.EditingRigSet.Length == 0 ? "" : L(" · {0} on it", m.EditingRigSet)) : "";
            case Section.Dmx:
                return L("set “{0}”", m.DmxSetName);
            case Section.Bench:
                return L("set “{0}”", m.BenchSetName);
            case Section.Engine or Section.Settings:
                return "";
        }
        if (m.ShowState.IsActive)
            return m.Feed.Hello is { } h ? $"{(int)Math.Round(h.Bpm)} BPM · {m.ShowTitle}" : m.ShowTitle;
        var (placed, total) = m.Mounted;
        if (total == 0) return m.CurrentRig?.Summary ?? "";
        return placed < total ? L("{0} of {1} fixtures not mounted", total - placed, total) : L("{0} fixtures · {1}", total, m.CurrentRig?.Summary ?? "");
    }

    void ShowPage()
    {
        var s = _model.NeedsSetup ? (Section?)null : _model.Section;
        if (s is not { } section) { _page.Content = EngineMissingView(); return; }
        if (!_pages.TryGetValue(section, out var page))
        {
            page = section switch
            {
                Section.Show => new ShowView(_model).Build(),
                Section.Dmx => new DMXPage(_model).Build(),
                Section.Bench => new BenchPage(_model).Build(),
                Section.Rig => new RigView(_model).Build(),
                Section.Set => new SetView(_model, this).Build(),
                Section.Engine => new EngineView(_model).Build(),
                _ => new SettingsView(_model).Build(),
            };
            _pages[section] = page;  // built once: a page keeps its state (scroll, selection) when you come back
        }
        _page.Content = page;
    }

    FrameworkElement EngineMissingView() =>
        UI.Unavailable("shippingbox", L("Engine Not Found"), L("Amadeus DMX needs its engine folder (with the Python environment)."),
                       UI.Button(L("Set Up…"), OpenWizard).Prominent());

    void FirstShown()
    {
        if (_askedOnce) return;
        _askedOnce = true;
        if (_model.NeedsSetup || _model.Sets.Count == 0 || Defaults.Standard.Bool("wizard")) OpenWizard();
        switch (Defaults.Standard.String("openWindow"))  // -openWindow wizard (screenshots); dmx is a page now
        {
            case "dmx": OpenDMX(); break;
            case "wizard": OpenWizard(); break;
        }
    }

    // MARK: other windows and dialogs

    WizardWindow? _wizard;

    public void OpenWizard()
    {
        if (_wizard is null)
        {
            _wizard = new WizardWindow(_model);
            _wizard.Closed += (_, _) => _wizard = null;
        }
        _wizard.Activate();
    }

    /// A set with no fixtures yet: its name, then Add Fixtures.
    public void NewEmptySet()
    {
        if (_model.Workspace is null) return;
        _model.Section = Section.Set;
        NewSet.Empty(_model, Root);
    }

    /// The DMX Output page (it was a window of its own).
    public void OpenDMX()
    {
        if (_model.Workspace is null) return;
        _model.Section = Section.Dmx;
    }

    public XamlRoot? Root => Content?.XamlRoot;

    async void AskToSwitch(ShowMode m)
    {
        if (Root is null) return;
        var dialog = new ContentDialog
        {
            XamlRoot = Root,
            Title = L("Switch to {0}?", m.Title()),
            Content = UI.Text(m.SendsDMX() ? L("Sending to the lights needs the show to restart. It picks up where it was in a few seconds.")
                              : L("The show restarts without sending to the lights: the lights black out.")).Wrap(),
            PrimaryButtonText = L("Restart Show"),
            CloseButtonText = L("Cancel"),
            DefaultButton = ContentDialogButton.Primary,
        };
        if (await dialog.ShowAsync() == ContentDialogResult.Primary) _model.ConfirmPendingMode();
        else _model.PendingMode = null;
    }

    public async void ShowAbout()
    {
        if (Root is null) return;
        var version = typeof(App).Assembly.GetCustomAttributes(typeof(System.Reflection.AssemblyInformationalVersionAttribute), false)
            .OfType<System.Reflection.AssemblyInformationalVersionAttribute>().FirstOrDefault()?.InformationalVersion ?? "";
        await new ContentDialog
        {
            XamlRoot = Root,
            Title = "Amadeus DMX",
            Content = UI.Text(L("Version {0}", version)),
            CloseButtonText = L("OK"),
        }.ShowAsync();
    }
}
