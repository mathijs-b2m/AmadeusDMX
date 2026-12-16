// Sets: your gear, nothing else. A list of your sets; the one picked shows every fixture, grouped by model, with
// its DMX patch, and lets you add and remove fixtures. Rigs (and where a set hangs on one) are on the Rigs page
// (mac/Sources/AmadeusDMX/Sets/SetView.swift).
using Microsoft.UI.Xaml.Input;

namespace AmadeusDMX;

public sealed class SetView(AppModel model, MainWindow window)
{
    RigDocument? _doc;
    Dictionary<string, JSONValue> _layout = [];   // the set as in its file (what the inspector edits)
    readonly Dictionary<string, FixtureDefinition?> _names = [];
    HashSet<string> _selection = [];
    readonly HashSet<string> _lit = [];          // fixtures the light test keeps on
    readonly Dictionary<string, CancellationTokenSource> _testOff = [];  // their switch-off when the engine's time runs out
    string? _message;
    string _loaded = "";
    IReadOnlyDictionary<string, IReadOnlyList<Workspace.LinkedCopy>> _linked = new Dictionary<string, IReadOnlyList<Workspace.LinkedCopy>>();  // linked fixtures: the other sets each is in
    readonly PatchInspector.Typing _typing = new();   // what is typed in the inspector, kept while it is made again
    PatchInspector? _patchInspector;

    readonly ListView _sets = new() { SelectionMode = ListViewSelectionMode.Single };
    readonly ListView _fixtures = new() { SelectionMode = ListViewSelectionMode.Extended };
    readonly ContentControl _header = Host(), _middle = Host(), _inspector = Host(), _flash = Host();
    FrameworkElement? _root;
    bool _quiet;

    static ContentControl Host() => new()
    {
        HorizontalContentAlignment = HorizontalAlignment.Stretch, VerticalContentAlignment = VerticalAlignment.Stretch, IsTabStop = false,
    };

    XamlRoot? Root => _root?.XamlRoot;

    public FrameworkElement Build()
    {
        // the sets
        _sets.SelectionChanged += (_, _) =>
        {
            if (_quiet) return;
            if (_sets.SelectedItem is ListViewItem { Tag: string name }) { if (name != model.EditingSet) model.EditingSet = name; }
            else ListSets();  // a section header isn't a set
        };
        var newSet = NewSet.Button(window).Prominent();
        newSet.HorizontalAlignment = HorizontalAlignment.Stretch;
        var setsPane = new Grid { MinWidth = 180, Width = 220 };
        setsPane.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
        setsPane.RowDefinitions.Add(new RowDefinition { Height = new GridLength(1, GridUnitType.Star) });
        setsPane.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
        var setsTitle = UI.Text(L("Sets"), Font.Subheadline).Secondary().Bold().Margin(16, 12, 0, 4);
        setsTitle.Visibility = Visibility.Collapsed;  // the list has its own sections
        Grid.SetRow(setsTitle, 0);
        Grid.SetRow(_sets, 1);
        Grid.SetRow(newSet.Margin(6, 6, 6, 10), 2);
        setsPane.Children.Add(setsTitle);
        setsPane.Children.Add(_sets);
        setsPane.Children.Add(newSet);

        // the fixtures
        _fixtures.SelectionChanged += (_, _) =>
        {
            if (_quiet) return;
            // group headers aren't fixtures
            foreach (var h in _fixtures.SelectedItems.OfType<ListViewItem>().Where(i => i.Tag is not string).ToList()) _fixtures.SelectedItems.Remove(h);
            _selection = _fixtures.SelectedItems.OfType<ListViewItem>().Select(i => i.Tag).OfType<string>().ToHashSet();
            _patchInspector?.Commit();  // another fixture picked: keep what was typed
            ShowInspector();
            Header();
        };
        var middle = new Grid { MinWidth = 480 };
        middle.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
        middle.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
        middle.RowDefinitions.Add(new RowDefinition { Height = new GridLength(1, GridUnitType.Star) });
        var line = UI.Divider();
        Grid.SetRow(_header, 0);
        Grid.SetRow(line, 1);
        Grid.SetRow(_middle, 2);
        middle.Children.Add(_header);
        middle.Children.Add(line);
        middle.Children.Add(_middle);

        // the inspector
        var right = new Grid { MinWidth = 320, Width = 380 };
        right.RowDefinitions.Add(new RowDefinition { Height = new GridLength(1, GridUnitType.Star) });
        right.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
        Grid.SetRow(_inspector, 0);
        Grid.SetRow(_flash, 1);
        right.Children.Add(_inspector);
        right.Children.Add(_flash);

        var grid = new Grid();
        grid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
        grid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
        grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
        grid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
        grid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
        var d1 = UI.Divider(vertical: true);
        var d2 = UI.Divider(vertical: true);
        Grid.SetColumn(setsPane, 0);
        Grid.SetColumn(d1, 1);
        Grid.SetColumn(middle, 2);
        Grid.SetColumn(d2, 3);
        Grid.SetColumn(right, 4);
        foreach (var e in new UIElement[] { setsPane, d1, middle, d2, right }) grid.Children.Add(e);
        _root = grid;

        // what it follows: the sets as read (every save reads them again), the set edited, the show
        grid.Bind(model, [nameof(AppModel.ConfigVersion), nameof(AppModel.Sets)], _ => { ListSets(); Load(); });
        grid.Bind(model, nameof(AppModel.EditingSet), _ =>
        {
            if (_loaded == model.EditingSet) return;
            SwitchOffTests(_loaded);
            _typing.Forget();
            _selection = [];
            ListSets();
            Load();
        });
        grid.Bind(model, nameof(AppModel.EngineRunning), _ =>
        {
            if (model.EngineRunning) SwitchOffTests();
            ListSets();
            Header();
            ListFixtures();
        });
        grid.Unloaded += (_, _) => SwitchOffTests();
        // a set just made without fixtures (New Empty Set…, the assistant's Add Fixtures): Add Fixtures opens
        void OpenAdd()
        {
            if (!model.OpenAddFixtures || Root is null) return;
            model.OpenAddFixtures = false;
            ShowAdd();
        }
        grid.Bind(model, nameof(AppModel.OpenAddFixtures), _ => OpenAdd());
        grid.Loaded += (_, _) => OpenAdd();
        return grid;
    }

    // MARK: the lists

    void ListSets()
    {
        _quiet = true;
        try
        {
            _sets.Items.Clear();
            void Title(UIElement content) =>
                _sets.Items.Add(new ListViewItem
                {
                    Content = content, IsTabStop = false, Padding = new Thickness(12, 10, 12, 2), HorizontalContentAlignment = HorizontalAlignment.Stretch,
                });
            void Row(SetSummary s) =>
                _sets.Items.Add(new ListViewItem
                {
                    Tag = s.Name,
                    ContextFlyout = SetMenu(s.Name),
                    Content = UI.VStack(2,
                        UI.Text(s.Name, Font.Headline),
                        UI.Text(L("{0} fixtures · {1}", s.FixtureCount, s.IsVirtual ? L("visualiser only") : s.OutputText), Font.Caption).Secondary().Lines(1)
                    ).Padding(0, 4),
                });
            // as on the Rigs page: a + by the title, the big button under the list
            Title(UI.HStack(8, UI.Text(L("Your Sets"), Font.Subheadline).Secondary().Bold(), UI.Spacer(),
                            NewSetIcon()));
            foreach (var s in model.Sets.Where(s => !s.IsExample)) Row(s);
            if (!model.Sets.Any(s => !s.IsExample))
                Title(UI.Text(L("None yet. Your fixtures go in a set of your own: make one with New Set…"), Font.Callout).Secondary().Wrap());
            if (model.Sets.Any(s => s.IsExample))
            {
                Title(UI.VStack(1, UI.Text(L("Examples"), Font.Subheadline).Secondary().Bold(),
                                UI.Text(L("To look around in and try the show."), Font.Caption).Secondary().Wrap()));
                foreach (var s in model.Sets.Where(s => s.IsExample)) Row(s);
            }
            _sets.SelectedItem = _sets.Items.OfType<ListViewItem>().FirstOrDefault(i => i.Tag as string == model.EditingSet);
        }
        finally { _quiet = false; }
    }

    public sealed record Group(string Key, FixtureDefinition? Definition, IReadOnlyList<PlacedFixture> Fixtures);

    IReadOnlyList<Group> Groups(RigDocument doc)
    {
        var order = new List<string>();
        var by = new Dictionary<string, List<PlacedFixture>>();
        foreach (var f in doc.Fixtures.OrderBy(f => f.Universe).ThenBy(f => f.Address ?? Patch.UniverseSize + 1))
        {
            if (!by.TryGetValue(f.Key, out var l)) { order.Add(f.Key); by[f.Key] = l = []; }
            l.Add(f);
        }
        return order.Select(k => new Group(k, _names.GetValueOrDefault(k), by[k])).ToList();
    }

    void ListFixtures()
    {
        if (_doc is not { Fixtures.Count: > 0 } doc)
        {
            _middle.Content = UI.Unavailable("light.overhead.right", L("No Fixtures Yet"),
                L("Add the fixtures you own: search by brand or model across our library, QLC+, the Open Fixture Library and DMXControl."),
                UI.Button(L("Add Fixtures…"), ShowAdd).Prominent());
            return;
        }
        _quiet = true;
        try
        {
            _fixtures.Items.Clear();
            foreach (var g in Groups(doc))
            {
                _fixtures.Items.Add(new ListViewItem
                {
                    Content = GroupHeader(g), IsTabStop = false, Padding = new Thickness(12, 10, 12, 4),
                    HorizontalContentAlignment = HorizontalAlignment.Stretch,
                });
                foreach (var f in g.Fixtures)
                {
                    var item = new ListViewItem
                    {
                        Tag = f.Id,
                        Content = FixtureRow(f, _lit.Contains(f.Id), _linked.GetValueOrDefault(f.Id) ?? [], f.Address is null ? L("No start address yet: give it one first") : TestRefusal(g.Definition)),
                        HorizontalContentAlignment = HorizontalAlignment.Stretch,
                    };
                    item.ContextFlyout = ContextMenu(f.Id);
                    _fixtures.Items.Add(item);
                    if (_selection.Contains(f.Id)) _fixtures.SelectedItems.Add(item);
                }
            }
        }
        finally { _quiet = false; }
        _middle.Content = _fixtures;
    }

    /// Right-click: the selection when the row is in it, else that row.
    MenuFlyout ContextMenu(string id)
    {
        var menu = new MenuFlyout();
        menu.Opening += (_, _) =>
        {
            var ids = _selection.Contains(id) ? _selection.ToHashSet() : [id];
            menu.Items.Clear();
            var identify = UI.Item(L("Identify on the Lights"), () => Identify(ids), "lightbulb.max");
            identify.IsEnabled = !((EditingSummary?.IsVirtual ?? true) || model.EngineRunning);
            var map = UI.Item(L("Map DMX Channels…"), () => MapChannels(_doc?.Fixtures.FirstOrDefault(f => ids.Contains(f.Id))), "slider.vertical.3");
            map.IsEnabled = ids.Count > 0 && !model.EngineRunning;
            var remove = UI.Item(L("Remove from the Set"), () => Remove(ids), "trash");
            remove.IsEnabled = !model.EngineRunning;
            menu.Items.Add(identify);
            menu.Items.Add(map);
            if (_doc is { } doc && Groups(doc).FirstOrDefault(g => g.Fixtures.Any(f => ids.Contains(f.Id))) is { } g && Calibrates(g))
            {
                var calibrate = UI.Item(L("Calibrate…"), () => Calibrate(g, g.Fixtures.FirstOrDefault(f => ids.Contains(f.Id))?.Id), "scope");
                calibrate.IsEnabled = CalibrateRefusal(g) is null;
                menu.Items.Add(calibrate);
            }
            if (ids.Any(_linked.ContainsKey))
            {
                var unlink = UI.Item(L("Unlink"), () => Unlink(ids.Where(_linked.ContainsKey).ToHashSet()), "link.badge.plus")
                    .Tooltip(L("Make it a light of its own: a change here no longer changes it in the other sets"));
                unlink.IsEnabled = !model.EngineRunning;
                menu.Items.Add(unlink);
            }
            menu.Items.Add(UI.Separator());
            menu.Items.Add(remove);
        };
        return menu;
    }

    UIElement GroupHeader(Group g)
    {
        var d = g.Definition;
        var f = g.Fixtures.FirstOrDefault();
        // the mapper tries its values on the selected one, else a patched one (looked up on the click: the selection moves)
        PlacedFixture? Tried() => g.Fixtures.FirstOrDefault(x => _selection.Contains(x.Id)) ?? g.Fixtures.FirstOrDefault(x => x.Address is not null) ?? f;
        var row = UI.HStack(8,
            UI.Icon(FixtureIcon.Symbol(d?.IconLook)).Foreground(Tint.Accent),
            UI.Text(L("{0}× {1}", g.Fixtures.Count, d?.Name ?? g.Key), Font.Headline),
            f is null ? null : UI.Text(L("{0} · {1} ch", f.Mode, d?.ChannelCount(f.Mode) ?? 0), Font.Caption).Secondary(),
            UI.Spacer());
        if (d is not null && f is not null && d.Inert.Length == 0 && d.Kind != "smoke")
        {
            var dark = !d.Plays(f.Mode);
            if (dark)
                row.Children.Add(UI.Label("exclamationmark.triangle.fill", L("Plays nothing"), Font.Caption).Foreground(Tint.Orange)
                    .Tooltip(L("The show finds no dimmer or colour channel in this mode: map its channels by hand")));
            else if (d.NeedsCheck)
                row.Children.Add(UI.Label("exclamationmark.triangle.fill", L("Not checked yet"), Font.Caption).Foreground(Tint.Orange)
                    .Tooltip(L("Made from a common layout: check its channels one by one on the fixture")));
            var b = UI.Button(dark ? L("Map Channels…") : d.NeedsCheck ? L("Check Channels…") : L("Channels…"), () => MapChannels(Tried()), "slider.vertical.3")
                .Font(Font.Caption).Padding(8, 3)
                .Disabled(model.EngineRunning)
                .Tooltip(L("The DMX mapper: what each channel does, by hand, with the values tried on the selected fixture (or the first). It is for the model: every one of them plays by it"));
            if (dark || d.NeedsCheck) b.Foreground(Tint.Orange);
            row.Children.Add(b);
            if (Calibrates(g))
            {
                var refusal = CalibrateRefusal(g);
                row.Children.Add(UI.Button(L("Calibrate…"), () => Calibrate(g), "scope").Font(Font.Caption).Padding(8, 3)
                    .Disabled(refusal is not null)
                    .Tooltip(refusal ?? L("One behaves oddly (goes the wrong way, a bar runs backwards)? Light each on the real rig and say what it does: it is put right")));
            }
        }
        return row;
    }

    UIElement FixtureRow(PlacedFixture f, bool lit, IReadOnlyList<Workspace.LinkedCopy> linked, string? test)
    {
        var button = UI.Button(lit ? L("On") : L("Test"), () => ToggleTest(f.Id), lit ? "lightbulb.fill" : "lightbulb").Font(Font.Caption).Padding(8, 3)
            .Disabled(test is not null && !lit)
            .Tooltip(test ?? (lit ? L("Switch it off again")
                : L("Light it on the real rig until you switch it off (a minute at most): is it patched and connected?")));
        if (lit) button.Foreground(Tint.Yellow);
        return UI.HStack(8,
            UI.Text(f.Id, Font.Mono).Frame(width: 110),
            // the same light in other sets: how many sets it is in
            (linked.Count == 0 ? new Border()
                : (FrameworkElement)UI.Label("link", $"{linked.Count + 1}", Font.Caption).Foreground(Tint.Accent)
                    .Tooltip(L("The same light is in {0}: a change to its name, patch or calibration changes it there too",
                               string.Join(", ", linked.Select(c => c.Id == f.Id ? c.Set : $"{c.Set} ({c.Id})"))))).Frame(width: 36),
            (f.Address is null ? UI.Text(L("no address")).Foreground(Tint.Orange) : UI.Text(f.PatchText).Secondary()).Frame(width: 80)
                .Tooltip(f.Address is null ? L("No start address yet: select it and give it one (the visualiser only until then)")
                    : L("Universe.address: set this start address on the fixture's display")),
            UI.Text(f.Mode, Font.Callout).Secondary(),
            UI.Spacer(),
            button);
    }

    // MARK: header and inspector

    SetHeader MakeHeader() => new(model, window, _doc, ShowAdd, () => Identify(_selection), _selection.Count > 0,
                                  (t, m) => _ = Dialogs.Alert(Root, t, m), _linked.Count);

    void Header() => _header.Content = MakeHeader().Build();

    /// A set's right-click menu in the list: what its name's menu has, but making new sets.
    MenuFlyout SetMenu(string set)
    {
        var menu = new MenuFlyout();
        menu.Opening += (_, _) =>
        {
            menu.Items.Clear();
            foreach (var item in MakeHeader().Items(set))
            {
                item.IsEnabled &= !model.EngineRunning;
                menu.Items.Add(item);
            }
        };
        return menu;
    }

    void ShowInspector()
    {
        if (_selection.Count == 0)
        {
            _patchInspector = null;
            _inspector.Content = UI.Unavailable("slider.horizontal.3", L("Select a Fixture"),
                L("Its DMX mode, universe and address, and its name, are edited here. Select several to patch them in a row."));
            return;
        }
        _patchInspector = new PatchInspector(_selection, SetLayout.Fixtures(_layout), Definition, Change, RenameFixture, _typing, SaveLens,
            new FavoritesSection.Source(LoadFavorites, SaveFavorites), _linked, id => Unlink(new HashSet<string> { id }));
        _inspector.Content = _patchInspector.Build();
    }

    /// A fixture's lens, saved into your copy of it: its definition read again, its beams follow.
    async Task<IReadOnlyList<string>> SaveLens(string key, double beamDeg, double? zoomTo, double? lumens)
    {
        if (!await model.EnsureSetupService()) throw SetupAPIException.NotRunningError();
        var problems = await model.Api.SaveLens(key, beamDeg, zoomTo, lumens);
        if (problems.Count == 0)
        {
            _names[key] = model.Workspace?.Definition(key);
            Flash(L("Saved the lens of {0}", _names[key]?.Name ?? key));
        }
        return problems;
    }

    /// A model's favourite colours and gobos, from the engine.
    async Task<Favorites> LoadFavorites(string key)
    {
        if (!await model.EnsureSetupService()) throw SetupAPIException.NotRunningError();
        return await model.Api.Favorites(key);
    }

    /// A model's favourites, saved into your copy of it at once: the problems (nothing saved if any).
    async Task<IReadOnlyList<string>> SaveFavorites(string key, IReadOnlyList<int>? colors, IReadOnlyList<int>? gobos)
    {
        if (!await model.EnsureSetupService()) throw SetupAPIException.NotRunningError();
        return await model.Api.SaveFavorites(key, colors, gobos);
    }

    void ShowFlash()
    {
        _flash.Content = _message is { } m
            ? new Border
            {
                Child = UI.Text(m, Font.Callout).Wrap(), Padding = new Thickness(14, 8, 14, 8), Margin = new Thickness(12),
                CornerRadius = new CornerRadius(999), Background = Theme.Brush("AcrylicInAppFillColorDefaultBrush"),
                BorderBrush = Theme.Brush("CardStrokeColorDefaultBrush"), BorderThickness = new Thickness(1),
                HorizontalAlignment = HorizontalAlignment.Center,
            }
            : null;
    }

    FixtureDefinition? Definition(string key)
    {
        if (!_names.TryGetValue(key, out var d)) _names[key] = d = model.Workspace?.Definition(key);
        return d;
    }

    SetSummary? EditingSummary => model.Sets.FirstOrDefault(s => s.Name == model.EditingSet);

    void Load()
    {
        if (model.Workspace is not { } ws) return;
        _loaded = model.EditingSet;
        _doc = ws.Document("", model.EditingSet);  // the set alone: no rig
        _layout = SetLayout.Parse(ws.Composed("", model.EditingSet)) ?? [];
        foreach (var key in _doc?.Fixtures.Select(f => f.Key).Distinct() ?? []) Definition(key);
        _linked = ws.LinkedWith(model.EditingSet);
        _selection = _selection.Where(id => _doc?.Fixtures.Any(f => f.Id == id) == true).ToHashSet();
        Header();
        ListFixtures();
        ShowInspector();
    }

    // MARK: changes, saved at once

    /// A change to the set's fixtures, saved at once (the set alone).
    async void Change(string name, Action<List<Dictionary<string, JSONValue>>> body)
    {
        var fixtures = SetLayout.Fixtures(_layout);
        body(fixtures);
        var l = SetLayout.WithFixtures(_layout, fixtures);
        _layout = l;
        var set = model.EditingSet;
        try
        {
            if (!await model.EnsureSetupService()) throw SetupAPIException.NotRunningError();
            var r = await model.Api.SaveSet(l, set);
            model.ReloadSets();  // and so Load()
            if (r.Elsewhere is { Count: > 0 } e)  // a linked light moved onto something in one of its other sets
                Flash(L("Saved, but {0}", string.Join("; ", e.Take(2)) + (e.Count > 2 ? " " + L("(+{0} more)", e.Count - 2) : "")), 10);
        }
        catch (Exception e) when (IsApiError(e))
        {
            await Dialogs.Alert(Root, L("Couldn’t Change the Set"), e.Message);
            Load();
        }
    }

    /// Linked fixtures become lights of their own (the other sets keep theirs).
    async void Unlink(IReadOnlySet<string> ids)
    {
        var set = model.EditingSet;
        try
        {
            if (!await model.EnsureSetupService()) throw SetupAPIException.NotRunningError();
            foreach (var id in ids) await model.Api.Unlink(id, set);
            model.ReloadSets();
            Load();
            Flash(ids.Count == 1 ? L("Unlinked {0}: changes here stay in {1}", ids.First(), set)
                                 : L("Unlinked {0} fixtures: changes here stay in {1}", ids.Count, set));
        }
        catch (Exception e) when (IsApiError(e)) { await Dialogs.Alert(Root, L("Couldn’t Change the Set"), e.Message); }
    }

    async void RenameFixture(string old, string to)
    {
        var set = model.EditingSet;
        try
        {
            if (!await model.EnsureSetupService()) throw SetupAPIException.NotRunningError();
            await model.Api.RenameFixture(old, to, set);
            _selection = [to];
            model.ReloadSets();
            Flash(L("Renamed {0} → {1}", old, to));
        }
        catch (Exception e) when (IsApiError(e)) { await Dialogs.Alert(Root, L("Couldn’t Change the Set"), e.Message); }
    }

    async void Flash(string text, double seconds = 3)
    {
        _message = text;
        ShowFlash();
        await Task.Delay(TimeSpan.FromSeconds(seconds));
        if (_message == text) { _message = null; ShowFlash(); }
    }

    async void Identify(IReadOnlySet<string> ids)
    {
        var (rig, set) = (model.EditingSetRig, model.EditingSet);  // (identify only needs the set's patch and output)
        if (!await model.EnsureSetupService()) { await Dialogs.Alert(Root, L("Couldn’t Change the Set"), L("The engine's setup service did not start.")); return; }
        foreach (var id in ids)
        {
            try { await model.Api.Identify(id, rig, set); }
            catch (Exception e) when (IsApiError(e)) { }
        }
        Flash(ids.Count == 1 ? L("Lit {0} for 2 s", ids.First()) : L("Lit {0} fixtures for 2 s", ids.Count));
    }

    void ShowAdd() => AddToSetSheet.Present(model, Root, () => model.ReloadSets());

    /// The + by the title: the two ways to make a set.
    DropDownButton NewSetIcon()
    {
        var b = UI.MenuButton(UI.Icon("plus"), () => NewSet.Menu(window));
        b.Background = Tint.Brush(Tint.Black, 0);
        b.BorderThickness = new Thickness(0);
        b.IsEnabled = !model.EngineRunning;
        return b.Tooltip(L("Make a new set: an empty one, or with the set-up assistant"));
    }

    /// The DMX mapper for this fixture's model and mode (tried on this fixture; any other of them can be picked in it).
    void MapChannels(PlacedFixture? f)
    {
        if (f is null) return;
        SwitchOffTests();
        var same = (_doc?.Fixtures ?? []).Where(x => x.Key == f.Key && x.Mode == f.Mode)
            .OrderBy(x => x.Universe).ThenBy(x => x.Address ?? 513).ToList();
        var target = new MapTarget(f.Key, f.Mode, f.Id, same.Count == 0 ? [f] : same);
        MapperSheet.Present(model, Root, target, TryRefusal, () =>
        {
            _names[target.Key] = model.Workspace?.Definition(target.Key);
            model.ReloadSets();
            Flash(L("Mapped {0} ({1}): every one in your sets plays by it", _names[target.Key]?.Name ?? target.Key, target.Mode));
        });
    }

    /// Models the calibration has something to ask about: moving heads, and bars (their cells' order).
    public static bool Calibrates(Group g) =>
        g.Definition is { Inert.Length: 0 } d && d.Kind != "smoke" && g.Fixtures.FirstOrDefault() is { } f && d.Plays(f.Mode)
        && (d.IsMoving || d.Cells(f.Mode) > 1);

    /// Why this model can't be calibrated now (nil: it can).
    string? CalibrateRefusal(Group g)
    {
        if (TryRefusal is { } r) return r;
        if (model.EditingSetRig.Length == 0) return L("Pick a rig first: a fixture is calibrated as it hangs on one");
        if (!g.Fixtures.Any(f => f.Address is not null)) return L("No start address yet: give them one first");
        return null;
    }

    /// The calibration for a model's fixtures (those with an address), from `start` on.
    void Calibrate(Group g, string? start = null)
    {
        SwitchOffTests();
        var ids = g.Fixtures.Where(f => f.Address is not null).Select(f => f.Id).ToList();
        var target = new CalibrateTarget(g.Key, g.Definition?.Name ?? g.Key, ids, start is null ? 0 : Math.Max(ids.IndexOf(start), 0));
        CalibrateSheet.Present(model, Root, target, g.Definition, model.EditingSetRig, model.EditingSet, () =>
        {
            Load();
            Flash(L("Calibration of {0} saved", target.Name));
        });
    }

    /// Why nothing can be lit on the real rig now (nil: it can).
    string? TryRefusal
    {
        get
        {
            if (EditingSummary?.IsVirtual ?? true) return L("This set only feeds the visualiser: give it a DMX output to test the real lights");
            if (model.EngineRunning) return L("Stop the show to test the lights");
            return null;
        }
    }

    /// Why the light test can't light this model here (nil: it can).
    string? TestRefusal(FixtureDefinition? d)
    {
        if (TryRefusal is { } r) return r;
        if (d is { Inert.Length: > 0 }) return L("Not tested: {0}", d.Inert);
        if (d?.Kind == "smoke") return L("Smoke machines fire only in the show or the hardware test");
        return null;
    }

    /// The light test: the fixture on (the rest of the set dark) until switched off again, to see that it is
    /// patched and connected. The engine switches it off by itself after a minute.
    async void ToggleTest(string id)
    {
        var on = !_lit.Contains(id);
        var (rig, set) = (model.EditingSetRig, model.EditingSet);
        if (on) _lit.Add(id); else _lit.Remove(id);
        if (_testOff.Remove(id, out var old)) old.Cancel();
        ListFixtures();
        try
        {
            if (!await model.EnsureSetupService()) throw SetupAPIException.NotRunningError();
            var r = await model.Api.TestLight(id, on, rig: rig, set: set);
            if (on)
            {
                Flash(L("{0} on: {1}", id, r.Summary), 8);
                var cts = new CancellationTokenSource();
                _testOff[id] = cts;
                try
                {
                    await Task.Delay(TimeSpan.FromSeconds(r.Seconds), cts.Token);
                    _lit.Remove(id);
                    _testOff.Remove(id);
                    ListFixtures();
                }
                catch (TaskCanceledException) { }
            }
        }
        catch (Exception e) when (IsApiError(e))
        {
            _lit.Remove(id);
            ListFixtures();
            await Dialogs.Alert(Root, L("Couldn’t Change the Set"), e.Message);
        }
    }

    void SwitchOffTests(string? set = null)
    {
        if (_lit.Count == 0) return;
        var ids = _lit.ToList();
        var (rig, s) = (model.EditingSetRig, set ?? model.EditingSet);
        _lit.Clear();
        foreach (var c in _testOff.Values) c.Cancel();
        _testOff.Clear();
        _ = Task.Run(async () =>
        {
            foreach (var id in ids)
            {
                try { await model.Api.TestLight(id, false, rig: rig, set: s); }
                catch (Exception e) when (IsApiError(e)) { }
            }
        });
        if (_root?.IsLoaded == true) ListFixtures();
    }

    async void Remove(IReadOnlySet<string> ids)
    {
        var set = model.EditingSet;
        try
        {
            if (!await model.EnsureSetupService() || model.Workspace is not { } ws || SetLayout.Parse(ws.Composed("", set)) is not { } layout)
                throw SetupAPIException.NotRunningError();
            var kept = SetLayout.Fixtures(layout).Where(f => !ids.Contains(Patch.Id(f)));
            await model.Api.SaveSet(SetLayout.WithFixtures(layout, kept), set);
            _selection = [];
            model.ReloadSets();
            Flash(ids.Count == 1 ? L("Removed {0}", ids.First()) : L("Removed {0} fixtures", ids.Count));
        }
        catch (Exception e) when (IsApiError(e)) { await Dialogs.Alert(Root, L("Couldn’t Change the Set"), e.Message); }
    }

    internal static bool IsApiError(Exception e) =>
        e is HttpRequestException or SetupAPIException or TaskCanceledException or System.Text.Json.JsonException or IOException;
}

/// The set's name (a menu for the rare second set), what it holds, and where the DMX goes.
public sealed class SetHeader(AppModel model, MainWindow window, RigDocument? doc, Action showAdd, Action identify, bool hasSelection,
                              Action<string, string> error, int linked = 0)
{
    public FrameworkElement Build()
    {
        var set = model.Sets.FirstOrDefault(s => s.Name == model.EditingSet);
        var example = set?.IsExample ?? false;
        var name = UI.MenuButton(UI.Text(model.EditingSet, Font.Title2), () =>
        {
            var menu = UI.Menu(
                UI.Item(L("New Empty Set…"), window.NewEmptySet, "square.dashed"),
                UI.Item(L("New Set with the Assistant…"), window.OpenWizard, "wand.and.stars"));
            foreach (var item in Items(model.EditingSet)) menu.Items.Add(item);
            return menu;
        }).Disabled(model.EngineRunning);
        name.Background = Tint.Brush(Tint.Black, 0);
        name.BorderThickness = new Thickness(0);
        var identifyButton = UI.Button(L("Identify"), identify, "lightbulb.max")
            .Disabled(!hasSelection || (set?.IsVirtual ?? true) || model.EngineRunning)
            .Tooltip(L("Light the selected fixtures on the real rig for 2 seconds"));
        var add = example
            ? UI.Button(L("Add Fixtures…"), AddToExample, "plus").Disabled(model.EngineRunning)
            : UI.Button(L("Add Fixtures…"), showAdd, "plus").Prominent().Disabled(model.EngineRunning);
        var output = new Button
        {
            Content = Metric(set?.IsVirtual ?? true ? L("Visualiser") : set?.OutputText ?? "–", L("DMX output ›")),
            Background = Tint.Brush(Tint.Black, 0), BorderThickness = new Thickness(0), Padding = new Thickness(0),
        }.Tooltip(L("Where the set's universes go: the DMX Output page (Ctrl+Shift+D)"));
        output.Click += (_, _) => { model.DmxSet = model.EditingSet; window.OpenDMX(); };
        var fixtures = doc?.Fixtures ?? [];
        return UI.VStack(12,
            UI.HStack(8, name, UI.Text(example ? L("example") : L("your fixtures")).Secondary(), UI.Spacer(), identifyButton, add),
            UI.HStack(18,
                Metric($"{fixtures.Count}", L("fixtures")),
                Metric($"{fixtures.Select(f => f.Key).Distinct().Count()}", L("models")),
                Metric($"{fixtures.Select(f => f.Universe).Distinct().Count()}", L("universes")),
                linked > 0
                    ? Metric($"{linked}", L("linked"))
                        .Tooltip(L("Lights that are in other sets too (the same physical light): a change to one changes it there"))
                    : null,
                fixtures.Count(f => f.Address is null) is > 0 and var unpatched
                    ? Metric($"{unpatched}", L("without address"), Tint.Orange)
                        .Tooltip(L("Fixtures without a start address play in the visualiser only: select one and give it the address set on the fixture"))
                    : null,
                output,
                UI.Spacer()),
            example ? ExampleNotice() : null
        ).Padding(16);
    }

    /// Over an example set: it is not yours, and where yours go.
    FrameworkElement ExampleNotice() => new Border
    {
        Background = Tint.Brush(Tint.Accent, 0.12), CornerRadius = new CornerRadius(8), Padding = new Thickness(12),
        Child = UI.HStack(12,
            UI.Icon("info.circle", 22).Foreground(Tint.Accent),
            UI.VStack(2,
                UI.Text(L("This is an example set"), Font.Headline),
                UI.Text(L("Look around and try the show with it. For the fixtures you own, make a set of your own."), Font.Callout).Secondary().Wrap()
            ).Grow(),
            NewSet.Button(window).Prominent().Disabled(model.EngineRunning)),
    };

    /// Adding to an example asks first: most who do meant to start their own set.
    async void AddToExample()
    {
        if (window.Root is null) return;
        var d = new ContentDialog
        {
            XamlRoot = window.Root, Title = L("Add fixtures to the example “{0}”?", model.EditingSet),
            Content = UI.Text(L("The examples are there to look around in. Your own fixtures belong in a set of your own.")).Wrap(),
            PrimaryButtonText = L("New Empty Set…"), SecondaryButtonText = L("Add to the Example"), CloseButtonText = L("Cancel"),
            DefaultButton = ContentDialogButton.Primary,
        };
        switch (await Dialogs.Show(d))
        {
            case ContentDialogResult.Primary: window.NewEmptySet(); break;
            case ContentDialogResult.Secondary: showAdd(); break;
        }
    }

    static FrameworkElement Metric(string value, string label, Windows.UI.Color? color = null) =>
        color is { } c
            ? UI.VStack(1, UI.Text(value, Font.Title3).Bold().Foreground(c), UI.Text(label, Font.Caption).Foreground(c))
            : UI.VStack(1, UI.Text(value, Font.Title3).Bold(), UI.Text(label, Font.Caption).Secondary());

    string Unique(string baseName)
    {
        var n = baseName;
        for (var i = 2; model.Sets.Any(s => s.Name == n); i++) n = $"{baseName}{i}";
        return n;
    }

    /// A set's menu items, but making new sets: under its name over the fixtures, and its right-click menu in
    /// the list (`set`: the one right-clicked).
    public IEnumerable<MenuFlyoutItemBase> Items(string set)
    {
        var several = model.Sets.Count(s => !s.IsExample) >= 2;
        var combine = UI.Item(L("Combine with Other Sets…"), () => CombineSheet.Present(model, window.Root, set), "square.stack.3d.up");
        combine.IsEnabled = several;
        var copied = UI.Item(L("Find Lights Copied Between Sets…"), () => DuplicatesSheet.Present(model, window.Root), "link");
        copied.IsEnabled = several;
        var delete = UI.Item(L("Delete…"), () => Delete(set), "trash");
        delete.IsEnabled = model.Sets.Count > 1;
        return [
            UI.Item(L("Duplicate"), () => Run(() => model.Api.CreateSet(Unique(set + "-copy"), copyOf: set, linked: true)), "plus.square.on.square")
                .Tooltip(L("A second set of the same lights: change one's address or name and it changes in both")),
            UI.Item(L("Duplicate as Separate Lights"), () => Run(() => model.Api.CreateSet(Unique(set + "-copy"), copyOf: set)), "square.on.square.dashed")
                .Tooltip(L("A copy whose fixtures are lights of their own: changes stay in each set")),
            UI.Separator(),
            combine,
            copied,
            UI.Item(L("Rename…"), () => Rename(set), "pencil"),
            UI.Separator(),
            UI.Item(L("Show in File Explorer"), () => { if (model.Workspace is { } ws) Dialogs.ShowInExplorer(ws.SetURL(set)); }, "folder"),
            delete,
        ];
    }

    async void Rename(string old)
    {
        if (await Dialogs.AskText(window.Root, L("Rename the Set “{0}”", old), L("Name"), old, L("Rename")) is not { } to || to == old) return;
        var editing = model.EditingSet == old;
        Run(async () =>
        {
            await model.Api.RenameSet(old, to);
            if (editing) model.EditingSet = to.ToLowerInvariant();
        });
    }

    async void Delete(string s)
    {
        if (await Dialogs.Confirm(window.Root, L("Delete the set “{0}”?", s),
                L("Its fixture list and patch are removed, and where it hung on every rig. The rigs themselves stay."), L("Delete"), destructive: true))
            Run(() => model.Api.DeleteSet(s));
    }

    async void Run(Func<Task> op)
    {
        if (!await model.EnsureSetupService()) { error(L("Couldn’t Change the Sets"), L("The engine's setup service did not start.")); return; }
        try { await op(); }
        catch (Exception e) when (SetView.IsApiError(e)) { error(L("Couldn’t Change the Sets"), e.Message); }
        model.ReloadSets();
    }
}

/// Segoe Fluent symbols for fixture kinds (library `kind`), by their SF Symbols names.
public static class FixtureIcon
{
    public static string Symbol(string? kind) => kind switch
    {
        "moving_head" => "light.overhead.right",
        "moving_bar" or "par_bar" => "light.strip.2",
        "tube" => "capsule.portrait",   // an LED tube (FixtureDefinition.Look)
        "multi" => "rectangle.split.3x1",   // several lights on a bar: a GigBAR (FixtureDefinition.IconLook)
        "effect" => "circle.hexagongrid",
        "laser" => "rays",
        "strobe" => "bolt",
        "blinder" => "light.panel",
        "smoke" => "cloud.fog",
        _ => "light.recessed",
    };
}
