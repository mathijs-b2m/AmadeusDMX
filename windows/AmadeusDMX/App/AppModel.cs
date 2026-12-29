// The app's state: where the engine is, the show engine and the setup service, the live feed, the sets.
// SwiftUI follows every property the views read; here a property raises PropertyChanged (Observable), and the
// properties computed from others (ShowState from the engine and the feed, ShowLabel from the selection) are
// raised whenever what they come from changes.
namespace AmadeusDMX;

public sealed class AppModel : Observable
{
    Workspace? _workspace;
    public Workspace? Workspace
    {
        get => _workspace;
        set { if (Set(ref _workspace, value)) Changed(nameof(NeedsSetup)); }
    }

    public EngineProcess Engine { get; } = new("show");
    /// What the show costs the computer: the light engine against the 3D stage.
    public PowerMeter Power { get; } = new();
    public EngineProcess Setup { get; } = new("setup");
    /// Installs an optional pack (Settings › General).
    public EngineProcess PackInstall { get; } = new("packs");
    /// The optional packs and whether they're there (null: not read yet), the one being installed, and the last that
    /// failed: Settings › General and the Show page's prompt share them.
    IReadOnlyList<PackInfo>? _packs;
    public IReadOnlyList<PackInfo>? Packs { get => _packs; private set => Set(ref _packs, value); }
    string? _packInstalling, _packFailed;
    public string? PackInstalling { get => _packInstalling; private set => Set(ref _packInstalling, value); }
    public string? PackFailed { get => _packFailed; private set => Set(ref _packFailed, value); }
    /// "Not Now" on the prompt for Genre recognition: until the app starts again. "Don't Ask Again": for good.
    bool _genrePackLater;
    public bool GenrePackLater { get => _genrePackLater || Defaults.Standard.Bool("genrePackNever"); private set => Set(ref _genrePackLater, value); }
    public void HideGenrePack(bool forGood)
    {
        if (forGood) Defaults.Standard.Set("genrePackNever", true);
        GenrePackLater = true;
    }
    /// Instrument analysis, while it isn't installed (the decks' grey instruments icon installs it).
    public PackInfo? MissingInstrumentPack => Packs?.FirstOrDefault(p => p.Name == "instruments" && !p.Installed);
    /// Genre recognition, while it isn't installed: without it a track's genre is a guess, so the apps ask for it.
    public PackInfo? MissingGenrePack => Packs?.FirstOrDefault(p => p.Name == "genre" && !p.Installed);
    public async Task RefreshPacks() => Packs = Workspace is { } ws ? await ws.Packs() : [];

    /// Updates (NetSparkle; a release build only: App.cs gives it its updater).
    public Updates Updates { get; }
    public LiveFeed Feed { get; } = new();
    /// The LED wall's picture on a monitor (the HDMI into the LED processor), or in a window.
    public WallOutputController WallOutput { get; } = new();
    public SetupAPI Api { get; } = new(8181);
    public LinkBrowser Djs { get; } = new();

    Section _section = Section.Show;
    public Section Section { get => _section; set => Set(ref _section, value); }

    /// Your gear (fixtures and patch) and the venues (trusses, stage) it can hang on. A show runs with one of each.
    IReadOnlyList<SetSummary> _sets = [];
    IReadOnlyList<RigSummary> _rigs = [];
    public IReadOnlyList<SetSummary> Sets { get => _sets; private set { if (Set(ref _sets, value)) Derived(); } }
    public IReadOnlyList<RigSummary> Rigs { get => _rigs; private set { if (Set(ref _rigs, value)) Derived(); } }

    string _selectedSet = "", _selectedRig = "";
    public string SelectedSet
    {
        get => _selectedSet;
        set { if (Set(ref _selectedSet, value)) { SelectionChanged(); Derived(); } }
    }
    public string SelectedRig
    {
        get => _selectedRig;
        set { if (Set(ref _selectedRig, value)) { SelectionChanged(); Derived(); } }
    }

    /// Everything computed from the sets, rigs and the selection.
    void Derived() => Changed(nameof(ShowLabel), nameof(Combinations), nameof(CurrentSet), nameof(CurrentRig), nameof(Mounted), nameof(DmxSetName), nameof(BenchSetName));

    /// The set on the rig, in words: "showcase on club".
    public string ShowLabel => SelectedSet.Length == 0 ? L("No Set") : L("{0} on {1}", SelectedSet, SelectedRig);

    /// Sheets: a new rig (from a template), and "mount the set on this rig?" when it isn't yet.
    bool _showNewRig;
    public bool ShowNewRig { get => _showNewRig; set => Set(ref _showNewRig, value); }
    /// Import from Documents… (a set and a rig built from a venue's files).
    /// The Sets page opens Add Fixtures (a set just made without fixtures).
    bool _openAddFixtures;
    public bool OpenAddFixtures { get => _openAddFixtures; set => Set(ref _openAddFixtures, value); }
    bool _showImport;
    public bool ShowImport { get => _showImport; set => Set(ref _showImport, value); }
    /// Fixtures to select in the rig editor once it opens (a line of the import's report).
    IReadOnlyList<string>? _pendingSelection;
    public IReadOnlyList<string>? PendingSelection { get => _pendingSelection; set => Set(ref _pendingSelection, value); }
    /// The Settings tab to show when the Settings page opens next ("director": the OpenAI key), like the Mac's
    /// "settingsTab".
    string? _settingsTab;
    public string? SettingsTab { get => _settingsTab; set => Set(ref _settingsTab, value); }
    /// Goes up whenever sets or rigs were (re)read: views showing a file reload it.
    int _configVersion;
    public int ConfigVersion { get => _configVersion; private set => Set(ref _configVersion, value); }
    (string Rig, string Set)? _mountPrompt;
    public (string Rig, string Set)? MountPrompt { get => _mountPrompt; set => Set(ref _mountPrompt, value); }
    /// The Sets page edits this set (it has nothing to do with the show's choice).
    string _editingSet = "";
    public string EditingSet { get => _editingSet; set { if (Set(ref _editingSet, value)) Changed(nameof(BenchSetName)); } }
    /// The DMX Output page: it outlives the page, so what you haven't saved is still there when you come back.
    public DMXModel Dmx { get; } = new();
    /// The set the DMX Output page shows, when you chose one there or came from the Sets page ("": the show's set).
    string _dmxSet = "";
    public string DmxSet { get => _dmxSet; set { if (Set(ref _dmxSet, value)) Changed(nameof(DmxSetName)); } }
    public string DmxSetName => Sets.Any(s => s.Name == _dmxSet) ? _dmxSet : SelectedSet;
    /// The Test Bench page: its lights and how you set them are still there when you come back.
    public BenchModel Bench { get; } = new();
    /// The set whose lights are on the bench ("": the one the Sets page shows).
    string _benchSet = "";
    public string BenchSet { get => _benchSet; set { if (Set(ref _benchSet, value)) Changed(nameof(BenchSetName)); } }
    public string BenchSetName =>
        Sets.Any(s => s.Name == _benchSet) ? _benchSet : Sets.Any(s => s.Name == EditingSet) ? EditingSet : SelectedSet;
    /// The Rigs page edits this rig, and the set placed on it whose placement is shown ("": the rig alone).
    /// Opening a rig shows a set on it (RigSetDefault), not the bare rig: that is what you came to see.
    string _editingRig = "", _editingRigSet = "";
    public string EditingRig
    {
        get => _editingRig;
        set
        {
            if (_editingRig == value) return;
            _editingRig = value;
            RememberRigSet(RigSetDefault(value));  // the set with it, before either is announced (no editor for the old pair)
            Changed(nameof(EditingRig), nameof(EditingRigSet));
        }
    }
    public string EditingRigSet
    {
        get => _editingRigSet;
        set { if (RememberRigSet(value)) Changed(); }
    }

    /// Swift's editingRigSet didSet: the choice remembered per rig (settings' "rigEditorSet").
    bool RememberRigSet(string set)
    {
        if (_editingRigSet == set) return false;
        _editingRigSet = set;
        if (_editingRig.Length == 0) return true;
        var chosen = Defaults.Standard.Object("rigEditorSet")?.Object is { } o ? new Dictionary<string, JSONValue>(o) : [];
        chosen[_editingRig] = set;
        Defaults.Standard.Set("rigEditorSet", JSONValue.Of(chosen));
        return true;
    }

    /// The set a rig opens with: the one last shown on it ("" too, when you chose the rig alone), else the show's
    /// set when it is on this rig, else the first one placed on it.
    public string RigSetDefault(string rig)
    {
        var on = SetsOn(rig);
        if (Defaults.Standard.Object("rigEditorSet")?[rig]?.String is { } last && (last.Length == 0 || on.Contains(last))) return last;
        if (on.Contains(SelectedSet)) return SelectedSet;
        return on.FirstOrDefault() ?? "";
    }

    /// A set placed on a rig: what a show runs. Made on the Rigs page; the show picks one of these.
    public readonly record struct Combination(string Rig, string Set)
    {
        public string Id => $"{Set}@{Rig}";
        public string Label => L("{0} on {1}", Set, Rig);
    }

    /// Every set placed on a rig (with or without fixtures mounted yet).
    public IReadOnlyList<Combination> Combinations
    {
        get
        {
            var names = Sets.Select(s => s.Name).ToHashSet();
            return Rigs.SelectMany(r => r.Mounted.Keys.Order(StringComparer.Ordinal).Where(names.Contains).Select(s => new Combination(r.Name, s)))
                .ToList();
        }
    }

    /// The sets placed on a rig.
    public IReadOnlyList<string> SetsOn(string rig) => Combinations.Where(c => c.Rig == rig).Select(c => c.Set).ToList();

    /// <summary>The rig the set being edited hangs on: the show's rig when it is placed there, else the first rig it
    /// is placed on (else the show's). A light test, check or calibration must use it: on a rig where the set isn't
    /// placed its fixtures don't take part, so they can't be found.</summary>
    public string EditingSetRig =>
        SetsOn(SelectedRig).Contains(EditingSet) ? SelectedRig
            : Combinations.FirstOrDefault(x => x.Set == EditingSet).Rig is { Length: > 0 } r ? r : SelectedRig;

    /// The set on the rig the page in front edits, when it isn't the show's own choice: what Start plays. The Rigs
    /// page: its rig with the set shown on it; the Sets page: its set on the show's rig when it hangs there, else on
    /// the first rig it is placed on. Null elsewhere, or when it is the show's choice already.
    public Combination? EditedShow
    {
        get
        {
            Combination? c = Section switch
            {
                Section.Rig when EditingRig.Length > 0 && EditingRigSet.Length > 0 => new Combination(EditingRig, EditingRigSet),
                Section.Set when EditingSet.Length > 0 =>
                    (SetsOn(SelectedRig).Contains(EditingSet) ? SelectedRig : Combinations.FirstOrDefault(x => x.Set == EditingSet).Rig) is { } rig
                        ? new Combination(rig, EditingSet) : null,
                _ => null,
            };
            return c is { } e && (e.Rig != SelectedRig || e.Set != SelectedSet) ? e : null;
        }
    }

    /// Start plays what is being edited: it becomes the show's choice.
    public void TakeEdited()
    {
        if (EditedShow is { } c) ChooseShow(c);
    }

    /// The show runs this combination.
    public void ChooseShow(Combination c)
    {
        if (EngineRunning) return;
        SelectedRig = c.Rig;
        SelectedSet = c.Set;
    }

    /// Puts a set on a rig (a new combination), auto-mounting its fixtures or leaving them to place by hand.
    public async Task PlaceSet(string set, string on, bool auto)
    {
        if (!await EnsureSetupService()) throw SetupAPIException.NotRunningError();
        await Api.PlaceSet(set, on, auto);
        ReloadSets();
        EditingRigSet = set;
    }

    /// Takes a set off a rig (its placements there are forgotten).
    public async Task UnplaceSet(string set, string from)
    {
        if (!await EnsureSetupService()) throw SetupAPIException.NotRunningError();
        await Api.UnplaceSet(set, from);
        if (EditingRigSet == set) EditingRigSet = "";
        ReloadSets();
    }

    /// Visualise / Perform / both (-showMode perform). Perform ↔ both switches live; DMX on/off restarts the show.
    ShowMode _mode = ShowMode.Both;
    public ShowMode Mode
    {
        get => _mode;
        set
        {
            if (!Set(ref _mode, value)) return;
            Defaults.Standard.Set("showMode", value.RawValue());
            UpdateFeedLite();
            Changed(nameof(SendArtNet));
        }
    }
    public bool SendArtNet => Mode.SendsDMX();
    /// Status frames only while nothing draws the show (Perform mode, no LED wall output): the wall needs full frames.
    void UpdateFeedLite() => Feed.Lite = !Mode.Renders3D() && !WallOutput.Settings.On;
    /// A mode change that needs the running show restarted, waiting for the operator's OK.
    ShowMode? _pendingMode;
    public ShowMode? PendingMode { get => _pendingMode; set => Set(ref _pendingMode, value); }
    bool _runningWithDMX;
    string? _remoteCode;
    /// The side column of the show: the night (the show arc's controls) and, as a second tab, the director's
    /// reasoning phrase by phrase (the moment itself is on the track card; its Why opens the Director tab).
    bool _showInspector = true;
    public bool ShowInspector { get => _showInspector; set => Set(ref _showInspector, value); }
    /// The toolbar is short on room (a narrow window): the set, AI and mode menus show their icon only, so Start/Stop
    /// and the Night Panel button never fall off its edge. Set by the toolbar itself (MainWindow.Toolbar).
    bool _compactToolbar;
    public bool CompactToolbar { get => _compactToolbar; set => Set(ref _compactToolbar, value); }
    SideTab _sideTab = SideTab.Night;
    public SideTab SideTab { get => _sideTab; set => Set(ref _sideTab, value); }
    bool _cleanStage;
    /// Clean Stage (for screen recordings): the stage alone in the window, no sidebar, toolbar, cards or inspector,
    /// Show Cam filming. View › Clean Stage (Ctrl+Shift+C) or Escape to leave it.
    public bool CleanStage { get => _cleanStage; set => Set(ref _cleanStage, value); }

    /// The brightness limiter (Workspace.LimiterLevel): a ceiling on every light while testing and setting up.
    /// 1 is off. The app starts at 100 %: a limiter left on from the afternoon's setup never dims the night's show.
    double _limiter = 1;
    public double Limiter { get => _limiter; private set { if (Set(ref _limiter, value)) Changed(nameof(LimiterOn)); } }
    public bool LimiterOn => Limiter < 0.995;

    public void SetLimiter(double level)
    {
        var v = Math.Min(Math.Max(level, Workspace.LimiterMinimum), 1);
        Limiter = v;
        Workspace?.SetLimiterLevel(v);
    }

    /// Follows a change made elsewhere (the web setup page) while the app runs.
    async void WatchLimiter()
    {
        while (true)
        {
            await Task.Delay(TimeSpan.FromSeconds(2));
            if (Workspace is { } ws)
            {
                var v = ws.LimiterLevel();
                if (Math.Abs(v - Limiter) > 0.001) Limiter = v;
            }
        }
    }

    /// Follows changes to the sets and rigs made outside the app (the web setup page, the command line, your AI
    /// assistant through `amadeus mcp`): they are read again, and an open rig editor reloads (RigEditorModel).
    async void WatchConfig()
    {
        _configStamp = Workspace?.ConfigStamp() ?? "";
        while (true)
        {
            await Task.Delay(TimeSpan.FromSeconds(1));
            if (Workspace?.ConfigStamp() is not { } stamp || stamp == _configStamp) continue;
            _configStamp = stamp;
            ReloadSets();
        }
    }
    string _configStamp = "";

    /// Claude Desktop and the assistant server (Settings › Integrations): null until read.
    ClaudeDesktopStatus? _claudeDesktop;
    public ClaudeDesktopStatus? ClaudeDesktop { get => _claudeDesktop; private set => Set(ref _claudeDesktop, value); }

    /// Reads whether Claude Desktop starts the assistant server; when it does with an engine somewhere else (the
    /// app moved, an update, another engine folder chosen), it is pointed at this one again.
    public async Task RefreshClaudeDesktop()
    {
        if (Workspace is not { } ws) { ClaudeDesktop = null; return; }
        var s = await ws.ClaudeDesktop();
        if (s is { On: true, Current: false, Problem: "" }) s = await ws.ClaudeDesktop("on") ?? s;
        ClaudeDesktop = s;
    }

    public async Task SetClaudeDesktop(bool on)
    {
        if (Workspace is not { } ws) return;
        ClaudeDesktop = await ws.ClaudeDesktop(on ? "on" : "off") ?? ClaudeDesktop;
    }

    /// Open the rig editor.
    public void EditLayout() => Section = Section.Rig;

    bool _showZones = Defaults.Standard.Bool("showZones");  // -showZones YES
    public bool ShowZones { get => _showZones; set => Set(ref _showZones, value); }
    string? _playingFile;
    public string? PlayingFile { get => _playingFile; private set { if (Set(ref _playingFile, value)) ShowChanged(); } }
    PlayProgram? _playingAs;
    /// How the track that plays was asked to be played: null as remembered for the song, else switched to a timecode
    /// show or off it, which is remembered for that song alone (a live show: the button on its deck).
    public PlayProgram? PlayingAs { get => _playingAs; private set => Set(ref _playingAs, value); }
    /// It plays as a timecode show, or its show is being written.
    public bool PlaysTimecode => PlayingAs == PlayProgram.Timecode || (PlayingAs is null && (TimecodeLine is not null || Feed.Hello?.Program == "timecode"));
    string? _timecodeLine;
    /// The engine's last word on the timecode show of the track that plays: the step it is writing, or that it was
    /// written and saved, or played from the saved one (null: none yet).
    public string? TimecodeLine { get => _timecodeLine; private set { if (Set(ref _timecodeLine, value)) Changed(nameof(TimecodeNote)); } }
    /// …said for the now-playing card.
    public string? TimecodeNote => !PlaysTimecode || TimecodeLine is not { } line ? null
        : System.Text.RegularExpressions.Regex.Match(line, @"\(\d/\d\): .*") is { Success: true } m
            ? L("Writing the timecode show for this set and rig {0}…", m.Value)
        : line.Contains(".astra.timecode.json") ? L("Written by GPT-6.3 Astra for this set and rig, and saved")
        : line.Contains("written and saved") ? L("Written and saved for this set and rig: it plays from the saved show next time")
        : line.Contains("playing the saved show") ? L("Playing the saved show, written earlier for this set and rig")
        : null;
    /// Counts the changes of a set's decision model: the toolbar's menu and the Settings page both show it.
    int _directorChanges;
    public int DirectorChanges { get => _directorChanges; private set => Set(ref _directorChanges, value); }

    public async Task SetDirector(string value)
    {
        await Api.SetDirector(value, SelectedRig, SelectedSet);
        DirectorChanges++;
    }

    bool _setupReady;
    public bool SetupReady { get => _setupReady; private set => Set(ref _setupReady, value); }
    string? _aiKeyChecked;
    /// What the setup service found out about the key in use (it holds the current key), see AiKeyWarning.
    public string? AiKeyChecked { get => _aiKeyChecked; private set => Set(ref _aiKeyChecked, value); }
    /// OpenAI refuses the key: the warning. The running show has the last word, it may hold an older key.
    public string? AiKeyWarning => Feed.AiKey ?? AiKeyChecked;

    (string Key, StageInput Input)? _previewCache;
    readonly SynchronizationContext? _ui = SynchronizationContext.Current;

    /// After the current turn of the UI thread (DispatchQueue.main.async).
    void Later(Action a)
    {
        if (_ui is null) a(); else _ui.Post(_ => a(), null);
    }

    public AppModel(IUpdater? updater = null)
    {
        Updates = new Updates(updater) { IsBusy = () => EngineRunning };
        Engine.OnLine = line =>
        {
            if (line.Contains("timecode show")) TimecodeLine = line.Trim();
        };
        var d = Defaults.Standard;
        // the show's state follows the engine and the feed
        Engine.PropertyChanged += (_, e) => { if (e.PropertyName is nameof(EngineProcess.State) or nameof(EngineProcess.IsRunning)) ShowChanged(); };
        Feed.PropertyChanged += (_, e) =>
        {
            if (e.PropertyName is nameof(LiveFeed.State) or nameof(LiveFeed.Hello) or nameof(LiveFeed.Decks) or nameof(LiveFeed.Dj)) ShowChanged();
            if (e.PropertyName is nameof(LiveFeed.Dj) && Feed.Dj == "sending" && FollowsDjay) Defaults.Standard.Set(DjayHelp.WorkedKey, true);
        };
        EngineProcess.StopLeftover("show");
        EngineProcess.StopLeftover("setup");
        Workspace = Workspace.Locate(d.String("engineRoot"));
        Mode = ShowModes.Parse(d.String("showMode")) ?? (d.BoolIfSet("sendArtNet") == false ? ShowMode.Visualise : ShowMode.Both);
        // the LED wall output reads the show on its own thread: LatestFrame is safe there, the hello a reference
        WallOutput.Source = () =>
        {
            var hello = Feed.State == FeedState.Connected ? Feed.Hello : null;
            return (hello, Feed.LatestFullFrame, (DateTime.UtcNow - Feed.LatestFrameArrival).TotalSeconds < 0.6);
        };
        WallOutput.OnToggle = _ => UpdateFeedLite();
        UpdateFeedLite();
        ReloadSets();
        if (SectionExtensions.Parse(d.String("section")) is { } s) Section = s;  // -section rig
        if (d.String("editSet") is { } editSet && SetsOn(EditingRig).Contains(editSet))
            EditingRigSet = editSet;  // -editSet SET: the rig editor shows where that set hangs (screenshots)
        if (d.Bool("startLive"))  // -startLive YES: start the live show at launch
            Later(() => StartLive());
        else if (d.String("startDJ") is { } dj && d.String("djCode") is { } code)  // -startDJ NAME -djCode 1234
            Later(() => StartLive(dj, code));
        if (d.String("play") is { } file)  // -play FILE [-playFrom SECONDS] [-timecode YES] (-lightshow YES: the timecode show, which replaced it)
        {
            var from = d.Double("playFrom");
            var program = d.Bool("timecode") || d.Bool("lightshow") ? PlayProgram.Timecode : (PlayProgram?)null;
            Later(() => Play(file, from, program));
        }
        Feed.Start();
        Later(() => EditorSelfTest.RunIfRequested(this));  // -editorSelfTest SET (development; it saves into the set and rig SET)
        if (Workspace is { } ws && ws.LimiterLevel() < 1) ws.SetLimiterLevel(1);
        WatchLimiter();
        WatchConfig();
        _ = RefreshClaudeDesktop();
        // with a key the setup service asks OpenAI about it now: an expired key is news before the show, not during it
        if (KeySource.Current(Keychain.OpenAIKey, Workspace).Where != KeySource.Kind.None) _ = EnsureSetupService();
    }

    public bool NeedsSetup => Workspace is null;

    public bool UseWorkspace(string path)
    {
        var ws = new Workspace(path);
        if (!ws.IsValid) return false;
        Workspace = ws;
        Defaults.Standard.Set("engineRoot", path);
        ReloadSets();
        _ = RefreshClaudeDesktop();
        return true;
    }

    /// Installs an optional pack; afterwards the engine runs with it (a release: the packs' environment).
    public async Task<bool> InstallPack(string name)
    {
        if (PackInstalling is not null) return false;
        PackFailed = null;
        PackInstalling = name;
        var ok = await RunPackInstall(name);
        await RefreshPacks();
        PackInstalling = null;
        if (!ok) PackFailed = name;
        return ok;
    }

    async Task<bool> RunPackInstall(string name)
    {
        if (Workspace is not { } ws || PackInstall.IsRunning) return false;
        // the setup service first: it may run the packs' own python.exe, which Windows won't let the install
        // replace while it runs (started again when needed, with the new packages)
        if (Setup.IsRunning) { Setup.StopAndWait(); SetupReady = false; }
        PackInstall.ClearLog();
        PackInstall.Start(ws, ["packs", "install", name], EngineEnvironment);
        while (PackInstall.IsRunning) await Task.Delay(250);
        // kept: an install that went wrong can be looked into after the window is gone
        CrashLog.Save("Amadeus DMX", "packs.log", PackInstall.Log.Select(l => $"{l.Date:HH:mm:ss} {l.Text}"));
        if (ws.IsBuiltIn && Workspace.BuiltIn is { } fresh) Workspace = fresh;
        return PackInstall.State == EngineState.Stopped;
    }

    /// Back to the engine that comes with the app (after a development folder was chosen).
    public void UseBuiltInWorkspace()
    {
        if (Workspace.BuiltIn is not { } ws) return;
        Workspace = ws;
        Defaults.Standard.Remove("engineRoot");
        ReloadSets();
        _ = RefreshClaudeDesktop();
    }

    /// Reads the sets and rigs again (after any change to them), and keeps a valid selection.
    public void ReloadSets()
    {
        if (Workspace is not { } ws) { Sets = []; Rigs = []; return; }
        ws.Prepare();
        Sets = ws.Sets();
        Rigs = ws.Rigs();
        var d = Defaults.Standard;
        if (SelectedSet.Length == 0 || Sets.All(s => s.Name != SelectedSet))
            SelectedSet = (d.String("lastSet") is { } n && Sets.Any(s => s.Name == n) ? n : null) ?? ws.ActiveSet ?? Sets.FirstOrDefault()?.Name ?? "";
        if (SelectedRig.Length == 0 || Rigs.All(r => r.Name != SelectedRig))
            SelectedRig = (d.String("lastRig") is { } n && Rigs.Any(r => r.Name == n) ? n : null) ?? ws.ActiveRig ?? Rigs.FirstOrDefault()?.Name ?? "";
        // the show runs a combination made on the Rigs page (never a set and a rig that were never put together)
        if (!Combinations.Contains(new Combination(SelectedRig, SelectedSet)) && Combinations.Count > 0)
        {
            var c = Combinations[0];
            SelectedRig = c.Rig;
            SelectedSet = c.Set;
        }
        if (EditingSet.Length == 0 || Sets.All(s => s.Name != EditingSet)) EditingSet = SelectedSet;
        if (EditingRig.Length == 0 || Rigs.All(r => r.Name != EditingRig)) EditingRig = SelectedRig;
        if (EditingRigSet.Length > 0 && !SetsOn(EditingRig).Contains(EditingRigSet) || EditingRigSet.Length == 0)
            EditingRigSet = RigSetDefault(EditingRig);  // also once the rigs are read: a rig opens with a set on it
        _previewCache = null;
        ConfigVersion++;
        Derived();
    }

    void SelectionChanged()
    {
        _previewCache = null;
        if (SelectedSet.Length > 0) Defaults.Standard.Set("lastSet", SelectedSet);
        if (SelectedRig.Length > 0) Defaults.Standard.Set("lastRig", SelectedRig);
    }

    public SetSummary? CurrentSet => Sets.FirstOrDefault(s => s.Name == SelectedSet);
    public RigSummary? CurrentRig => Rigs.FirstOrDefault(r => r.Name == SelectedRig);

    /// How much of the set hangs on the rig: (mounted, all).
    public (int Placed, int Total) Mounted => Workspace?.Mounted(SelectedRig, SelectedSet) ?? (0, 0);

    /// Picks the rig (and the set) for the show.
    public void Choose(string? rig = null, string? set = null)
    {
        if (EngineRunning) return;
        if (rig is not null) SelectedRig = rig;
        if (set is not null) SelectedSet = set;
    }

    /// Auto-mount the set's fixtures that aren't mounted on the rig yet (or all of them).
    public async Task AutoMount(string rig, string set, bool all = false)
    {
        if (!await EnsureSetupService()) throw SetupAPIException.NotRunningError();
        await Api.Automount(rig, set, all: all);
        ReloadSets();
    }

    // MARK: show state

    /// The engine or the feed changed: so did what follows from them.
    /// EngineRunning only when it really changed: the DJ's decks report many times a second, and pages that rebuild on
    /// it (the Test Bench's bar) flickered with every report.
    /// The state and its words too: every part of the window they rebuild costs Windows a little memory for good.
    void ShowChanged()
    {
        var now = (ShowState, ShowTitle, DjWaiting);
        if (now != _shown)
        {
            _shown = now;
            Changed(nameof(ShowState), nameof(ShowTitle), nameof(DjWaiting));
        }
        if (EngineRunning == _engineWasRunning) return;
        _engineWasRunning = EngineRunning;
        Changed(nameof(EngineRunning));
    }
    bool _engineWasRunning;
    (ShowState, string, string)? _shown;

    public ShowState ShowState => Engine.State.Kind switch
    {
        EngineStateKind.Failed => ShowState.Failed(PlainFailure.Text(Engine.State.Reason, PlayingFile is null ? DjName : null)),
        EngineStateKind.Starting => ShowState.Starting,
        EngineStateKind.Running when PlayingFile is not null =>
            Feed.State == FeedState.Connected && Feed.Hello is not null ? ShowState.Playing : ShowState.Starting,
        EngineStateKind.Running => Feed.Decks.Any(d => d.Play) && Feed.Hello is not null ? ShowState.Live : ShowState.WaitingForDJ,
        _ => Feed.State == FeedState.Connected && Feed.Hello is not null ? ShowState.Attached : ShowState.Stopped,
    };

    public bool EngineRunning => Engine.IsRunning;

    /// The DJ laptop the show follows (Amadeus Link), when it isn't this computer.
    string? _remoteDJ;
    public string? RemoteDJ { get => _remoteDJ; private set { if (Set(ref _remoteDJ, value)) ShowChanged(); } }
    /// The DJ software a live show on this computer follows (from the engine's list; VirtualDJ unless chosen).
    DJSource? _liveSource;
    public DJSource? LiveSource { get => _liveSource; private set { if (Set(ref _liveSource, value)) ShowChanged(); } }

    /// Who the show waits for or follows, for people: the DJ laptop, else the DJ software.
    public string DjName => RemoteDJ ?? LiveSource?.App ?? "VirtualDJ";

    /// The live show follows djay on this computer (not a DJ laptop's, through Amadeus Link).
    bool FollowsDjay => RemoteDJ is null && LiveSource?.Name == DjayHelp.Source;

    /// What to do while the show waits for the DJ software.
    public string DjWaiting => RemoteDJ is { } r ? L("Waiting for {0}…", r)
        : FollowsDjay ? DjayHelp.Waiting(Feed.Dj)
        : Feed.Decks.Count > 0 ? L("{0} is connected. Press play: the lights start with the music.", DjName)  // between songs: no setup steps
        : LiveSource?.Waiting ?? L("Load a track in VirtualDJ with AmadeusLink as master effect.");

    /// The show's state for people: "Waiting for djay Pro" rather than a fixed name.
    public string ShowTitle => ShowState.Kind == ShowStateKind.WaitingForDJ ? L("Waiting for {0}", DjName) : ShowState.Title;

    /// The DJ software Start (Ctrl+R) follows: the last one chosen in the Start menu.
    public string NextSourceName => Workspace?.DJSource(NextSource)?.App ?? "VirtualDJ";
    static string NextSource => Defaults.Standard.String("djSource") ?? "vdj";

    /// Start a live show as the operator asks for it (the Start button, its menu, Ctrl+R): with djay on this computer
    /// first what it needs, until it has been followed here once; with Mixxx how to make its MIDI port, while there is
    /// none (without it the engine can't start). `edited`: plays what is being edited.
    public async Task AskAndStartLive(XamlRoot? root, string? source = null, bool edited = true)
    {
        if ((source ?? NextSource) == DjayHelp.Source && root is not null && !Defaults.Standard.Bool(DjayHelp.WorkedKey))
        {
            if (_asking) return;  // (Ctrl+R again while the note is open)
            _asking = true;
            ContentDialogResult answer;
            try
            {
                answer = await Dialogs.Show(new ContentDialog
                {
                    XamlRoot = root, Title = DjayHelp.NoteTitle, Content = UI.Text(DjayHelp.Note).Wrap(), PrimaryButtonText = L("Start Show"),
                    SecondaryButtonText = L("Open the Guide"), CloseButtonText = L("Cancel"), DefaultButton = ContentDialogButton.Primary,
                });
            }
            finally { _asking = false; }
            if (answer == ContentDialogResult.Secondary) Dialogs.OpenURL(HelpLinks.DjayWindows);
            if (answer != ContentDialogResult.Primary || EngineRunning) return;
        }
        if ((source ?? NextSource) == MixxxHelp.Source && root is not null && MixxxHelp.NeedsPort(MidiPorts.Inputs(), Workspace?.IntegrationText(MixxxHelp.Source, "port")))
        {
            if (_asking) return;
            _asking = true;
            ContentDialogResult answer;
            try
            {
                answer = await Dialogs.Show(new ContentDialog
                {
                    XamlRoot = root, Title = MixxxHelp.NoPortTitle, Content = UI.Text(MixxxHelp.Port).Wrap(), PrimaryButtonText = L("Get loopMIDI"),
                    SecondaryButtonText = L("Open the Guide"), CloseButtonText = L("Cancel"), DefaultButton = ContentDialogButton.Primary,
                });
            }
            finally { _asking = false; }
            if (answer == ContentDialogResult.Primary) Dialogs.OpenURL(HelpLinks.LoopMidi);
            if (answer == ContentDialogResult.Secondary) Dialogs.OpenURL(HelpLinks.MixxxWindows);
            return;  // the port has to be there before Mixxx and the show start
        }
        if (edited) TakeEdited();
        StartLive(source: source);
    }
    bool _asking;

    /// With a DJ laptop: whether Windows Firewall keeps its decks (UDP) away from the engine.
    FirewallWatch? _engineFirewall;
    public FirewallWatch? EngineFirewall { get => _engineFirewall; private set => Set(ref _engineFirewall, value); }

    void WatchFirewall(Workspace? ws)
    {
        EngineFirewall?.Dispose();
        EngineFirewall = null;
        if (ws is null || !OperatingSystem.IsWindows()) return;
        var watch = new FirewallWatch("Amadeus DMX engine", ws.ListeningPythons(), [(NetProtocol.Udp, null)]);
        watch.PropertyChanged += (_, _) => Changed(nameof(EngineFirewall));  // the footer rebuilds with the model
        EngineFirewall = watch;
        watch.Start(TimeSpan.FromSeconds(30));
    }

    /// Start live mode: the lights follow the DJ software on this computer (VirtualDJ, Mixxx, …) or on a DJ laptop.
    public void StartLive(string? dj = null, string? code = null, string? source = null)
    {
        if (Workspace is not { } ws || SelectedSet.Length == 0) return;
        Section = Section.Show;  // starting a show: watch it
        PlayingFile = null;
        RemoteDJ = dj;
        _remoteCode = code;
        var d = Defaults.Standard;
        if (source is not null) d.Set("djSource", source);
        LiveSource = dj is null ? ws.DJSource(source ?? d.String("djSource") ?? "vdj") : null;
        _runningWithDMX = SendArtNet;
        var args = new List<string> { "live", "--set", SelectedSet, "--rig", SelectedRig, "--health", "30" };
        WatchFirewall(dj is not null ? ws : null);
        if (dj is not null && code is not null) args.AddRange(["--remote", "dj:" + dj, "--code", code]);
        else if ((source ?? d.String("djSource")) is { } src && src != "vdj")
            args.AddRange(["--source", src]);  // another DJ software on this computer (the last one chosen in the Start menu)
        if (SendArtNet) args.Insert(1, "--artnet");
        Engine.Start(ws, args, EngineEnvironment, readyWhen: "Live mode", keepAwake: true);
    }

    /// Play a track with the engine itself (no VirtualDJ): to try a set or a look. `program`: as a timecode
    /// show or not, from now on for this song (null: as remembered for it). A timecode show is written first if there is none for this set
    /// and rig yet (the engine says "Visualiser" once it is).
    public void Play(string file, double from = 0, PlayProgram? program = null)
    {
        if (Workspace is not { } ws || SelectedSet.Length == 0) return;
        Section = Section.Show;  // starting a show: watch it
        PlayingFile = file;
        PlayingAs = program;
        TimecodeLine = null;
        WatchFirewall(null);
        _runningWithDMX = SendArtNet;
        var args = new List<string> { "play", file, "--set", SelectedSet, "--rig", SelectedRig };
        if (program is { } p) args.AddRange(["--timecode", p == PlayProgram.Timecode ? "on" : "off"]);
        if (SendArtNet) args.Add("--artnet");
        if (from > 0) args.AddRange(["--start", ((int)from).ToString(System.Globalization.CultureInfo.InvariantCulture)]);
        if (Defaults.Standard.Bool("muted")) args.Add("--mute");  // -muted YES (testing)
        Engine.Start(ws, args, EngineEnvironment, readyWhen: "Visualiser", keepAwake: true);
    }

    public void StopShow() => Engine.Stop();

    /// The track that plays as a timecode show or the show of looks: it starts again where it was.
    public void SetPlayProgram(PlayProgram program)
    {
        if (PlayingFile is null || !EngineRunning || (program == PlayProgram.Timecode) == PlaysTimecode) return;
        JumpTo(Feed.Time, program);
    }

    /// The track that plays, started again at `at` seconds (the timeline's click to jump). The old engine has to
    /// be gone first: it says so on this thread, so waiting for it here would leave Play to find it still running.
    public async void JumpTo(double at, PlayProgram? program = null)
    {
        if (PlayingFile is not { } file) return;
        Engine.Stop();
        for (var i = 0; i < 80 && Engine.IsRunning; i++) await Task.Delay(100);
        Play(file, at, program);
    }

    /// Switch the mode. Turning the lights on or off needs a new engine: a running show asks first.
    public void SetMode(ShowMode m)
    {
        if (EngineRunning && m.SendsDMX() != _runningWithDMX) PendingMode = m;
        else Mode = m;
    }

    /// The operator said yes: switch and restart the show where it was.
    public async void ConfirmPendingMode()
    {
        if (PendingMode is not { } m) return;
        PendingMode = null;
        Mode = m;
        var (file, at, dj, code) = (PlayingFile, Feed.Time, RemoteDJ, _remoteCode);
        Engine.Stop();
        for (var i = 0; i < 80 && Engine.IsRunning; i++) await Task.Delay(100);
        if (file is not null) Play(file, at); else StartLive(dj, code);
    }

    public IReadOnlyDictionary<string, string> EngineEnvironment
    {
        get
        {
            var env = new Dictionary<string, string>();
            if (Workspace is { } ws) foreach (var (k, v) in ws.Environment) env[k] = v;  // where the engine and your data are
            if (Keychain.OpenAIKey is { Length: > 0 } key) env["OPENAI_API_KEY"] = key;
            if (Defaults.Standard.String("ollamaHost") is { Length: > 0 } host) env["OLLAMA_HOST"] = host;
            return env;
        }
    }

    // MARK: setup service (the engine's setup API, for the wizard and the rig tools)

    public async Task<bool> EnsureSetupService()
    {
        if (await Api.IsUp()) { SetupUp(); return true; }
        if (Workspace is not { } ws) return false;
        if (!Setup.IsRunning) Setup.Start(ws, ["setup", "--port", "8181"], EngineEnvironment, readyWhen: "Fixture setup");
        for (var i = 0; i < 60; i++)
        {
            if (await Api.IsUp()) { SetupUp(); return true; }
            await Task.Delay(250);
        }
        return false;
    }

    async void SetupUp()
    {
        SetupReady = true;
        try { AiKeyChecked = await Api.AiKeyProblem(); }  // (the service asks OpenAI once, not for every call)
        catch (Exception e) when (e is HttpRequestException or TaskCanceledException or SetupAPIException) { }
    }

    /// Start the setup service again (e.g. with a new OpenAI key or Ollama address), when it runs.
    public async Task RestartSetupService()
    {
        if (!Setup.IsRunning) return;
        await Task.Run(() => Setup.StopAndWait(2));
        SetupReady = false;
        await EnsureSetupService();
    }

    /// Before the app quits: stop the engine cleanly, so it blacks out the lights before it exits.
    public void Shutdown()
    {
        Engine.StopAndWait();
        Setup.StopAndWait(2);
    }

    // MARK: what the stage shows

    /// The running show's rig, or a preview of the selected set.
    public StageInput? StageInput()
    {
        if (Feed.Hello is { } h && Feed.State == FeedState.Connected)
            return new StageInput
            {
                Key = $"show:{h.Stage.WidthM}:{h.Screen}:{h.ScreenAspect.ToString(System.Globalization.CultureInfo.InvariantCulture)}:{AmadeusDMX.StageInput.Layout(h.Fixtures, h.Trusses)}", Fixtures = h.Fixtures,
                Stage = h.Stage, Screen = h.Screen, ScreenAspect = h.ScreenAspect, Hello = h, Trusses = h.Trusses, Zones = ShowZones ? h.Zones : [],
            };
        return Preview(SelectedRig, SelectedSet);
    }

    /// The set on the rig, before a show runs. Cached until the selection changes or a save (`ReloadSets`).
    public StageInput? Preview(string rig, string set)
    {
        var key = $"{rig}/{set}";
        if (_previewCache is { } c && c.Key == key) return c.Input;
        if (Workspace?.Preview(rig, set) is not { } p) return null;
        var input = new StageInput
        {
            Key = $"preview:{key}:{p.ScreenAspect.ToString(System.Globalization.CultureInfo.InvariantCulture)}:{AmadeusDMX.StageInput.Layout(p.Fixtures, p.Trusses)}",
            Fixtures = p.Fixtures, Stage = p.Stage, Screen = p.Screen, ScreenAspect = p.ScreenAspect, Trusses = p.Trusses,
        };
        _previewCache = (key, input);
        return input;
    }
}

/// The show's side column: the night's controls, or the director's reasoning.
public enum SideTab { Night, Director }

/// How a track on its own is played (Start › Play a Track…).
public enum PlayProgram { Looks, Timecode }
