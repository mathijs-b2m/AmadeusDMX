// Amadeus DMX for Windows: a native front end for the Python light engine.
using Microsoft.UI.Xaml.Input;
using Microsoft.Windows.AppLifecycle;
using Microsoft.Windows.Storage.Pickers;
using Windows.System;

namespace AmadeusDMX;

public sealed partial class App : Application
{
    AppModel? _model;
    MainWindow? _window;

    public App()
    {
        RequestedTheme = ApplicationTheme.Dark;  // like the Mac app on a dark Mac; the stage is dark either way
        UnhandledException += (_, e) =>
        {
            // whatever went wrong, never leave the lights on: stop the engine cleanly first
            CrashLog.Write("Amadeus DMX", e.Exception, "unhandled");
            _model?.Shutdown();
            e.Handled = false;
        };
        // a view's `_ = Load()` that threw: nothing shows it, the view just stops (the mapper's endless spinner);
        // at least the crash log says what (written when the task is collected)
        TaskScheduler.UnobservedTaskException += (_, e) => CrashLog.Write("Amadeus DMX", e.Exception, "unobserved task");
    }

    protected override void OnLaunched(LaunchActivatedEventArgs args)
    {
        try { Launch(); }
        catch (Exception e)
        {
            CrashLog.Write("Amadeus DMX", e, "launch");
            throw;
        }
    }

    void Launch()
    {
        Resources.MergedDictionaries.Add(new XamlControlsResources());
        // no settings saved yet: a first start, nothing is "new" to this person (What's New stays away)
        var isNewUser = !File.Exists(Defaults.FileFor("Amadeus DMX"));
        Defaults.Standard = new Defaults(Defaults.FileFor("Amadeus DMX"), Environment.GetCommandLineArgs());
        Strings.Start(Defaults.Standard.String(Strings.SettingKey));  // before any view: they take their words as they are built
        var updater = Updater.Create();  // NetSparkle, for a release with a feed (Settings/Updater.cs); nil in a development build
        _model = new AppModel(updater);
        _window = new MainWindow(_model);
        _window.AppWindow.Closing += AskBeforeClosing;  // during a show: ask first, the lights go dark
        _window.Closed += (_, _) => _model.Shutdown();  // the last window: the app quits, the lights black out
        _model.WallOutput.Attach(_window);  // the LED wall output never covers the monitor this window is on
        updater?.Attach(_model, _window);  // after Shutdown: a background download installs once the engine is stopped
        // ended from outside (logoff, a terminal's Ctrl+C): stop the engine first, like a normal quit
        AppDomain.CurrentDomain.ProcessExit += (_, _) => _model.Shutdown();
        _model.PropertyChanged += (_, e) =>
        {
            if (e.PropertyName == nameof(AppModel.EngineRunning) && !_model.EngineRunning) _model.Updates.BecameIdle();
        };
        // a second start (Program.Main): show this one
        var queue = Microsoft.UI.Dispatching.DispatcherQueue.GetForCurrentThread();
        AppInstance.GetCurrent().Activated += (_, _) => queue.TryEnqueue(() => _window.Activate());
        _window.Activate();
        // the first start after an update: what changed (not over a show started from the command line)
        if (ReleaseNotes.Bundled() is { } notes
            && WhatsNewLaunch.ReleasesToShow(notes, _model.Updates.Version, Defaults.Standard, isNewUser) is { Count: > 0 } news
            && !Defaults.Standard.Bool("startLive") && Defaults.Standard.String("play") is null)
            WhatsNewWindow.Open(_model, news);
    }

    bool _asking;

    /// Closing the window (its ✕, Alt+F4, the taskbar) while a show runs asks first: the lights go dark the moment the
    /// engine stops. Only a person's close comes here; the updater's own Close() to install does not.
    async void AskBeforeClosing(Microsoft.UI.Windowing.AppWindow sender, Microsoft.UI.Windowing.AppWindowClosingEventArgs e)
    {
        if (_model is null || _window is null || !_model.EngineRunning) return;
        e.Cancel = true;
        if (_asking) return;  // a second Alt+F4 while the question is up
        _asking = true;
        try
        {
            var playing = _model.PlayingFile is not null;
            var quit = await Dialogs.Confirm(_window.Root,
                playing ? L("Quit Amadeus DMX while a track plays?") : L("Quit Amadeus DMX during the live show?"),
                playing ? L("The track stops and the lights go dark.") : L("The show stops and the lights go dark until you start it again."),
                L("Quit Anyway"), destructive: true);
            if (quit) _window.Close();
        }
        finally { _asking = false; }
    }
}

/// The app's menu (the Mac's app menu and commands): in the title bar, with the shortcuts (⌘ → Ctrl, ⌥ → Alt).
public static class AppCommands
{
    const VirtualKeyModifiers Ctrl = VirtualKeyModifiers.Control, Shift = VirtualKeyModifiers.Shift, Alt = VirtualKeyModifiers.Menu;

    static MenuFlyoutItem Command(string title, Action action, VirtualKey key = VirtualKey.None, VirtualKeyModifiers mods = Ctrl)
    {
        var i = new MenuFlyoutItem { Text = title };
        i.Click += (_, _) => action();
        if (key != VirtualKey.None) i.KeyboardAccelerators.Add(new KeyboardAccelerator { Key = key, Modifiers = mods });
        return i;
    }

    public static MenuBar Build(AppModel model, MainWindow window)
    {
        var bar = new MenuBar();

        var file = new MenuBarItem { Title = L("File") };
        file.Items.Add(Command(L("New Set…"), window.OpenWizard, VirtualKey.N, Ctrl | Shift));
        file.Items.Add(Command(L("New Rig…"), () => { model.Section = Section.Rig; model.ShowNewRig = true; }, VirtualKey.N, Ctrl | Alt)
            .Follow(model, [nameof(AppModel.Workspace)], i => i.IsEnabled = model.Workspace is not null));
        file.Items.Add(new MenuFlyoutSeparator());
        file.Items.Add(Command(L("Settings"), () => model.Section = Section.Settings, (VirtualKey)0xBC /* the comma key */));
        file.Items.Add(new MenuFlyoutSeparator());
        file.Items.Add(Command(L("Exit"), window.Close));
        bar.Items.Add(file);

        var show = new MenuBarItem { Title = L("Show") };
        show.Items.Add(Command(L("Start Live Show"), () => { if (model.EngineRunning) model.StopShow(); else _ = model.AskAndStartLive(window.Content?.XamlRoot); }, VirtualKey.R)
            .Follow(model, [nameof(AppModel.EngineRunning), nameof(AppModel.Workspace)], i =>
            {
                i.Text = model.EngineRunning ? L("Stop Show") : L("Start Live Show");
                i.IsEnabled = model.Workspace is not null;
            }));
        show.Items.Add(Command(L("Play a Track…"), () => PlayPanel.Choose(model, window), VirtualKey.O)
            .Follow(model, [nameof(AppModel.EngineRunning), nameof(AppModel.Workspace)],
                    i => i.IsEnabled = model.Workspace is not null && !model.EngineRunning));
        show.Items.Add(Command(L("Play a Track as Timecode Show…"), () => PlayPanel.Choose(model, window, PlayProgram.Timecode), VirtualKey.O, Ctrl | Alt)
            .Follow(model, [nameof(AppModel.EngineRunning), nameof(AppModel.Workspace)],
                    i => i.IsEnabled = model.Workspace is not null && !model.EngineRunning));
        show.Items.Add(new MenuFlyoutSeparator());
        show.Items.Add(Command(L("DMX Output"), window.OpenDMX, VirtualKey.D, Ctrl | Shift)
            .Follow(model, [nameof(AppModel.Workspace)], i => i.IsEnabled = model.Workspace is not null));
        show.Items.Add(Command(L("LED Wall Output…"), () => LEDWallOutputWindow.Open(model), VirtualKey.L, Ctrl | Shift));
        show.Items.Add(new MenuFlyoutSeparator());
        foreach (var m in ShowModes.All)
            show.Items.Add(UI.Choice(m.Title(), "mode", model.Mode == m, () => model.SetMode(m), m.Symbol())
                .Follow(model, [nameof(AppModel.Mode)], i => i.IsChecked = model.Mode == m));
        bar.Items.Add(show);

        var view = new MenuBarItem { Title = L("View") };
        var n = 1;
        foreach (var s in SectionExtensions.All)
            view.Items.Add(Command(s.Title(), () => model.Section = s, VirtualKey.Number0 + n++));
        view.Items.Add(Command(L("Edit Rig Layout"), model.EditLayout, VirtualKey.E));
        view.Items.Add(new MenuFlyoutSeparator());
        view.Items.Add(Command(L("Hide Night Panel"), () => model.ShowInspector = !model.ShowInspector, VirtualKey.I, Ctrl | Alt)
            .Follow(model, [nameof(AppModel.ShowInspector)], i => i.Text = model.ShowInspector ? L("Hide Night Panel") : L("Show Night Panel")));
        // (its Ctrl+Shift+C is the window's own: the menu is hidden on a Clean Stage)
        var clean = Command(L("Clean Stage for Recording"), window.ToggleCleanStage);
        clean.KeyboardAcceleratorTextOverride = "Ctrl+Shift+C";
        view.Items.Add(clean.Follow(model, [nameof(AppModel.CleanStage)],
            i => i.Text = model.CleanStage ? L("Leave Clean Stage") : L("Clean Stage for Recording")));
        bar.Items.Add(view);

        var help = new MenuBarItem { Title = L("Help") };
        help.Items.Add(Command(L("Amadeus DMX Help"), () => Dialogs.OpenURL(HelpLinks.Documentation), VirtualKey.F1, VirtualKeyModifiers.None));
        help.Items.Add(Command(L("System Requirements"), () => Dialogs.OpenURL(HelpLinks.SystemRequirements)));
        help.Items.Add(new MenuFlyoutSeparator());
        help.Items.Add(Command(L("What's New in Amadeus DMX"), () => WhatsNewWindow.OpenAll(model)));
        help.Items.Add(Command(L("Send Feedback…"), () => FeedbackWindow.Open(model)));
        help.Items.Add(Command(L("All Release Notes"), () => Dialogs.OpenURL(HelpLinks.ReleaseNotes)));
        help.Items.Add(new MenuFlyoutSeparator());
        if (model.Updates.IsAvailable)
            help.Items.Add(Command(L("Check for Updates…"), model.Updates.CheckForUpdates)
                .Follow(model.Updates, [nameof(Updates.CanCheck)], i => i.IsEnabled = model.Updates.CanCheck));
        help.Items.Add(Command(L("About Amadeus DMX"), window.ShowAbout));
        bar.Items.Add(help);
        return bar;
    }

    /// A menu item following the model (menu items aren't FrameworkElements: no UI.Bind; the menu lives as long as
    /// the window, so it simply stays subscribed).
    static T Follow<T>(this T item, System.ComponentModel.INotifyPropertyChanged model, string[] properties, Action<T> apply)
        where T : MenuFlyoutItemBase
    {
        apply(item);
        model.PropertyChanged += (_, e) => { if (e.PropertyName is null || properties.Contains(e.PropertyName)) apply(item); };
        return item;
    }
}

/// The file picker for "Play a Track…" (and "… as Timecode Show").
public static class PlayPanel
{
    static readonly string[] Audio = [".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".aiff", ".aif", ".opus"];

    public static async void Choose(AppModel model, Window window, PlayProgram program = PlayProgram.Looks)
    {
        var picker = new FileOpenPicker(window.AppWindow.Id)
        {
            CommitButtonText = L("Play"),  // choose a track to play with the lights
            SuggestedStartLocation = PickerLocationId.MusicLibrary,
        };
        foreach (var t in Audio) picker.FileTypeFilter.Add(t);
        model.TakeEdited();  // the set and rig being edited
        if (await picker.PickSingleFileAsync() is { } file) model.Play(file.Path, program: program);
    }
}
