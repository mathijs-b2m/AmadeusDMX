// The DMX mapper: what each channel of a fixture's mode does, set by hand, for fixtures the show can't play from
// their library file (effect lights, colour macros, numbered or unnamed channels). Each channel is played (a
// dimmer, a colour, pan or tilt, optionally for one cell of a bar) or held at a value. "Try on the Lights" sends
// the values as they are to one fixture of the set, so you can find what a channel does; the library's names and
// ranges are shown where QLC+ or the Open Fixture Library has them. "Check Channels" goes through them one by one on
// the fixture (ChannelCheck.cs); a colour wheel's "Colours…" names its colours there on their own. Saved into your
// copy of the definition (amadeus/library/mapper.py): every fixture of that model plays by it. With an OpenAI key in
// the app, "Import Manual" reads the fixture's manual with AI (a PDF, or a picture of its DMX chart: chosen, or pasted
// from the clipboard, also with Ctrl+V) and fills the channels from its DMX chart for this mode
// (amadeus/library/manual.py); it is shown to check and correct, and saved like any mapping
// (mac/Sources/AmadeusDMX/Sets/MapperSheet.swift).
namespace AmadeusDMX;

/// `Fixture`: the one tried on the lights first (the selected one, if any); `Fixtures`: every one of this model and mode
/// in the set, any of which can be picked to try on.
public sealed record MapTarget(string Key, string Mode, string Fixture, IReadOnlyList<PlacedFixture> Fixtures)
{
    public string Id => $"{Key}|{Mode}";
}

public sealed class MapperSheet
{
    readonly AppModel _model;
    readonly MapTarget _target;
    readonly string? _setRefusal;   // why nothing of the set can be tried on the lights now (nil: it can)
    string _on;                     // the fixture tried on the lights (any of this model and mode)
    PlacedFixture? Tried => _target.Fixtures.FirstOrDefault(f => f.Id == _on);
    /// Why it can't be tried on the lights now (nil: it can).
    string? _tryRefusal => _setRefusal ?? (Tried?.Address is null ? L("Give {0} a start address to try values on it", _on) : null);
    readonly Action _saved;
    readonly MapperModel _m = new();
    readonly ContentDialog _dialog = new();
    readonly ContentControl _header = Host(), _body = Host(), _problems = Host();
    string? _error;
    bool _trying, _saving;
    CancellationTokenSource? _sending;
    IReadOnlyList<string> _problemList = [];
    // the check, channel by channel on the fixture
    readonly ChannelCheckState _check = new();
    bool _checking;                      // a channel is being checked (_check.Index)
    CancellationTokenSource? _checkLoop;
    bool _checkedAll;                    // every channel was checked: saved as checked
    int? _colours;                       // the colour wheel (or ring colour) channel whose colours are being named
    IReadOnlyList<FixtureMapping.Slot> _loadedWheel = [];   // the wheel as loaded: saved again only when changed
    IReadOnlyList<FixtureMapping.Slot> _loadedRing = [];
    bool _hasKey;                        // an OpenAI key in the app: manuals can be read
    CancellationTokenSource? _reading;   // a manual is being read with AI
    readonly ManualReadingClock _readClock = new();
    TextBlock? _readText;                // "Reading the manual with AI… 0:42" while it is

    static ContentControl Host() => new()
    {
        HorizontalContentAlignment = HorizontalAlignment.Stretch, VerticalContentAlignment = VerticalAlignment.Stretch, IsTabStop = false,
    };

    MapperSheet(AppModel model, MapTarget target, string? tryRefusal, Action saved)
    {
        _model = model;
        _target = target;
        _on = target.Fixture;
        _setRefusal = tryRefusal;
        _saved = saved;
    }

    public static async void Present(AppModel model, XamlRoot? root, MapTarget target, string? tryRefusal, Action saved)
    {
        if (root is null) return;
        await new MapperSheet(model, target, tryRefusal, saved).Show(root);
    }

    async Task Show(XamlRoot root)
    {
        _dialog.XamlRoot = root;
        _dialog.Resources["ContentDialogMaxWidth"] = 900.0;
        _dialog.Resources["ContentDialogMaxHeight"] = 760.0;
        _dialog.CloseButtonText = L("Cancel");
        _dialog.PrimaryButtonText = L("Save Mapping");
        _dialog.DefaultButton = ContentDialogButton.Primary;
        _dialog.PrimaryButtonClick += async (_, e) =>
        {
            e.Cancel = true;
            var deferral = e.GetDeferral();
            try { if (await Save()) _dialog.Hide(); }
            finally { deferral.Complete(); }
        };
        _dialog.Closed += (_, _) => { StopTrying(); _colours = null; StopCheck(); _reading?.Cancel(); };
        _hasKey = KeySource.Current(Keychain.OpenAIKey, _model.Workspace).Where != KeySource.Kind.None;
        var grid = new Grid { MinWidth = 760, Height = 540 };
        grid.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
        grid.RowDefinitions.Add(new RowDefinition { Height = new GridLength(1, GridUnitType.Star) });
        grid.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
        Grid.SetRow(_header, 0);
        Grid.SetRow(_body, 1);
        Grid.SetRow(_problems, 2);
        grid.Children.Add(_header);
        grid.Children.Add(_body);
        grid.Children.Add(_problems);
        // Ctrl+V anywhere in the sheet reads what is on the clipboard (a text box keeps its own paste)
        var pasteKey = new Microsoft.UI.Xaml.Input.KeyboardAccelerator { Key = Windows.System.VirtualKey.V, Modifiers = Windows.System.VirtualKeyModifiers.Control };
        pasteKey.Invoked += (_, e) =>
        {
            if (Microsoft.UI.Xaml.Input.FocusManager.GetFocusedElement(root) is TextBox or NumberBox or PasswordBox) return;
            e.Handled = true;
            PasteManual(false);
        };
        grid.KeyboardAccelerators.Add(pasteKey);
        grid.KeyboardAcceleratorPlacementMode = Microsoft.UI.Xaml.Input.KeyboardAcceleratorPlacementMode.Hidden;
        _dialog.Content = grid;
        _body.Content = UI.Spinner(32);
        Header();
        Footer();
        _ = Load();
        await Dialogs.Show(_dialog);
    }

    // MARK: parts

    void Header()
    {
        var m = _m.Mapping;
        var title = UI.HStack(8,
            UI.Text(L("Map DMX Channels"), Font.Title2),
            UI.Text(m?.Name ?? _target.Key).Secondary(),
            UI.Spacer(),
            m is { Refusal.Length: 0 }
                ? UI.Picker(MapperModel.KindChoices(m), MapperModel.KindChoices(m).FirstOrDefault(k => k.Kind == m.Kind), k => k.Label,
                            k => _m.SetKind(k.Kind))
                    .Tooltip(L("What it is, when its channels don't say: pan and tilt make a moving head, cells a bar"))
                : null);
        Microsoft.UI.Xaml.Controls.Primitives.ToggleButton? tryIt = null;
        if (!_checking && _colours is null)
        {
            tryIt = Form.ToggleButton(UI.Label(_trying ? "lightbulb.fill" : "lightbulb", L("Try on the Lights")), _trying, on =>
            {
                if (on) StartTrying(); else StopTrying();
                Header();
            });
            tryIt.IsEnabled = _tryRefusal is null && _m.Editable;
            if (_trying) tryIt.Foreground(Tint.Yellow);
            tryIt.Tooltip(_tryRefusal ?? L("Send these values as they are to {0} (the rest of the set dark, a running show paused), to see what each channel does", _on));
        }
        var check = UI.Button(_checking ? L("Stop Checking") : L("Check Channels"), () =>
        {
            if (_checking) StopCheck(); else StartCheck();
        }, _checking ? "stop.fill" : "checklist")
            .Disabled(_tryRefusal is not null || !_m.Editable || _colours is not null)
            .Tooltip(_tryRefusal ?? L("Go through the channels one by one on {0}: each sweeps while you say what the fixture does", _on));
        if (_m.NeedsCheck && !_checking) check.Foreground(Tint.Orange);
        Button? manual = null;
        if (_hasKey && !_checking && _colours is null)
        {
            var menu = new MenuFlyout();
            var choose = new MenuFlyoutItem { Text = L("Choose a PDF or Picture…") };
            choose.Click += (_, _) => ChooseManual();
            var paste = new MenuFlyoutItem { Text = L("Paste from Clipboard") };
            paste.Click += (_, _) => PasteManual(true);
            menu.Items.Add(choose);
            menu.Items.Add(paste);
            manual = new Button { Content = UI.Label("doc.text.magnifyingglass", L("Import Manual")), Flyout = menu }
                .Disabled(!_m.Editable || _reading is not null)
                .Tooltip(L("Read the fixture's manual with AI and fill in the channels of this mode from its DMX chart: a PDF, or a picture of the chart (copy a screenshot and paste it here with Ctrl+V). It is sent to OpenAI with your own key. Nothing is saved until you save."));
        }
        var line = UI.HStack(14,
            UI.Text(L("Mode {0}", _target.Mode), Font.Callout).Secondary(),
            FixturePicker(),
            m is null ? null
                : m.Plays ? UI.Label("checkmark.circle", L("The show plays it"), Font.Callout).Secondary()
                : UI.Label("exclamationmark.triangle.fill", L("The show plays nothing in this mode yet"), Font.Callout).Foreground(Tint.Orange),
            UI.Spacer());
        // The buttons get a row of their own: beside the fixture picker they ran off the sheet's edge.
        var buttons = UI.HStack(10, UI.Spacer(), manual, tryIt, check);
        UIElement note = m?.Manual is { } read && !_checking && !_checkedAll
            ? Form.Note("doc.text.magnifyingglass", L("Filled in from {0}, the manual's mode “{1}”. Check it, then save.", read.File, read.Mode), Tint.Orange)
            : _m.NeedsCheck && !_checkedAll && !_checking
            ? Form.Note("exclamationmark.triangle.fill", L("Made from a common layout: check it channel by channel on {0}, manuals of these are often wrong. What you find holds for every one of this model.", _on), Tint.Orange)
            : _checkedAll && !_checking
                ? Form.Note("checkmark.circle.fill", L("Every channel checked: save it."), Tint.Green)
                : UI.Text(L("Give each channel what the show plays on it, or hold it at a value (programs off, a shutter open, a macro on a colour). Every {0} in your sets plays by it.", m?.Name ?? L("fixture of this model")),
                          Font.Caption).Secondary().Wrap();
        Attention();
        _header.Content = UI.VStack(8, title, line, buttons, _attention, note).Margin(0, 0, 0, 10);
    }

    // a laser that lights: said at the top as well, it is the one setting here that can hurt someone (follows the
    // edits: the header isn't rebuilt for those)
    readonly ContentControl _attention = new() { HorizontalContentAlignment = HorizontalAlignment.Stretch, IsTabStop = false };
    bool _watching;

    void Attention()
    {
        if (!_watching)
        {
            _watching = true;
            _m.PropertyChanged += (_, e) => { if (e.PropertyName == nameof(MapperModel.Mapping)) Attention(); };
        }
        var lit = _m.Mapping?.Channels.FirstOrDefault(c => c.LaserNote is { Warn: true });
        _attention.Content = lit is null ? null
            : Form.Note("exclamationmark.triangle.fill", L("Needs your attention: channel {0} lights a laser. Check where this fixture points before a show.", lit.N), Tint.Orange);
        _attention.Visible(lit is not null);  // (Visible: the stack re-measures)
    }

    /// Which fixture the values and the check go to. The mapping itself is the model's: every one plays by it.
    UIElement FixturePicker()
    {
        var label = (PlacedFixture f) => $"{f.Id} · {f.PatchText}";
        if (_target.Fixtures.Count < 2)
            return UI.Label("lightbulb", L("On {0}|tried", Tried is { } t ? label(t) : _on), Font.Callout).Secondary()
                .Tooltip(L("The fixture the values and the check go to"));
        var others = _target.Fixtures.Count - 1;
        return UI.HStack(6,
            UI.Label("lightbulb", L("On|tried"), Font.Callout).Secondary(),
            UI.Picker(_target.Fixtures, Tried ?? _target.Fixtures[0], label, f => SwitchTo(f.Id)))
            .Tooltip(others == 1
                ? L("The fixture the values and the check go to. What you map is for the model: the other one of it in this set plays by it too.")
                : L("The fixture the values and the check go to. What you map is for the model: the {0} others of it in this set play by it too.", others));
    }

    /// Another fixture picked: the one before goes dark, the new one takes over what was being tried or checked.
    void SwitchTo(string id)
    {
        if (id == _on) return;
        var (old, rig, set) = (_on, _model.EditingSetRig, _model.EditingSet);
        var lit = _trying || _checkLoop is not null;
        _on = id;
        if (lit)
            _ = Task.Run(async () =>
            {
                try { await _model.Api.TestLight(old, false, rig: rig, set: set); }
                catch (Exception e) when (SetView.IsApiError(e)) { }
            });
        if (_tryRefusal is not null) { StopTrying(); _colours = null; StopCheck(); }
        else if (_checkLoop is not null) StartProbing();
        else if (_trying) Send();
        Header();
        Body();
    }

    void Body()
    {
        if (_reading is not null)
        {
            var wait = UI.VStack(12,
                UI.Spinner(32),
                _readText = UI.Text(L("Reading the manual with AI… {0}", _readClock.Elapsed)),
                UI.Text(L("This usually takes a minute or two."), Font.Callout).Secondary(),
                UI.Button(L("Cancel"), () => _reading?.Cancel()));
            wait.HorizontalAlignment = HorizontalAlignment.Center;
            wait.VerticalAlignment = VerticalAlignment.Center;
            _body.Content = wait;
            return;
        }
        if (_m.Mapping is { } m)
        {
            if (m.Refusal.Length > 0) { _body.Content = UI.Unavailable("exclamationmark.triangle", L("Not Mapped Here"), m.Refusal); return; }
            if (_checking)
            {
                _body.Content = new ChannelCheck(_on, _m, _check, () =>
                {
                    _checkedAll = true;
                    StopCheck();
                }).Build();
                return;
            }
            if (_colours is { } c)
            {
                _body.Content = new ColourWheelEditor(_m, c, _check, CloseColours).Build();
                return;
            }
            var list = UI.VStack(0);
            for (var i = 0; i < m.Channels.Count; i++)
            {
                if (i > 0) list.Children.Add(UI.Divider());
                var at = i;
                var row = new ChannelRow(_m, i, Tried?.Address + i, Tried?.Universe ?? 1, ValuesChanged,
                                         _tryRefusal is null ? () => OpenColours(at) : null).Build().Padding(4, 6);
                if (i % 2 == 1) row.Background(Theme.Brush("SubtleFillColorSecondaryBrush"));
                list.Children.Add(row);
            }
            var scroll = UI.Scroll(list);
            var whole = new Grid();
            whole.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
            whole.RowDefinitions.Add(new RowDefinition { Height = new GridLength(1, GridUnitType.Star) });
            var bar = LightsBar(m);
            whole.Children.Add(bar);
            Grid.SetRow(scroll, 1);
            whole.Children.Add(scroll);
            _body.Content = whole;
        }
        else if (_error is { } e)
            _body.Content = UI.Unavailable("exclamationmark.triangle", L("Couldn’t Read the Fixture"), e);
    }

    /// The lights of a party bar (a GigBAR: pars, derbies, a laser, small moving heads on one address): each a name
    /// and a kind; the channels say which they belong to (Swift's lightsBar).
    FrameworkElement LightsBar(FixtureMapping m)
    {
        if (m.Lights.Count == 0)
            return UI.HStack(8,
                UI.Text(L("One light. A party bar or GigBAR (pars, derbies, a laser, small moving heads on one address) is several: give it its lights."), Font.Callout).Secondary().Wrap().Grow(),
                UI.Button(L("Split into Lights"), () => { _m.SplitIntoLights(); Body(); })
                    .Tooltip(L("Say which lights the fixture is made of, then which light each channel belongs to: the show plays each as what it is")))
                .Margin(0, 0, 0, 8);
        var chips = UI.HStack(10);
        for (var k = 1; k <= m.Lights.Count; k++)
        {
            var at = k;
            var light = m.Lights[k - 1];
            var name = new TextBox { Text = light.Name, Width = 110, PlaceholderText = L("Name") };
            name.LostFocus += (_, _) =>
            {
                if (_m.Mapping?.Lights.ElementAtOrDefault(at - 1)?.Name == name.Text) return;
                _m.SetLightPart(at, l => l with { Name = name.Text });
                Body();
            };
            var kind = new ComboBox { MinWidth = 130 };
            foreach (var (key, label) in m.LightKinds.OrderBy(p => p.Value, StringComparer.Ordinal))
            {
                var item = new ComboBoxItem { Content = KindLabel(key, label), Tag = key };
                kind.Items.Add(item);
                if (key == light.Kind) kind.SelectedItem = item;
            }
            kind.SelectionChanged += (_, _) =>
            {
                if (kind.SelectedItem is ComboBoxItem { Tag: string k2 }) _m.SetLightPart(at, l => l with { Kind = k2 });
            };
            var remove = UI.Button(L("Remove"), () => { _m.RemoveLight(at); Body(); })
                .Tooltip(L("Remove this light: its channels go to the whole fixture"));
            chips.Children.Add(UI.HStack(6, UI.Text($"{at}", Font.Caption).Secondary(), name, kind, remove));
        }
        var head = UI.HStack(8,
            UI.Text(L("Lights"), Font.Headline),
            UI.Text(L("Give each channel below the light it belongs to; programs and masters belong to the whole fixture."), Font.Caption).Secondary().Wrap().Grow(),
            UI.Button(L("Add Light"), () => { _m.AddLight(); Body(); }),
            UI.Button(L("One Light"), () => { _m.OneLight(); Body(); })
                .Tooltip(L("It is one light after all: every channel belongs to the whole fixture")));
        var scroller = new ScrollViewer
        {
            Content = chips, HorizontalScrollBarVisibility = ScrollBarVisibility.Auto,
            VerticalScrollBarVisibility = ScrollBarVisibility.Disabled, HorizontalScrollMode = ScrollMode.Enabled,
            VerticalScrollMode = ScrollMode.Disabled,
        };
        return UI.VStack(6, head, scroller).Margin(0, 0, 0, 8);
    }

    static string KindLabel(string kind, string label) => kind switch
    {
        "moving_head" => L("Moving head"), "par" => L("Par"), "effect" => L("Derby / effect"), "strobe" => L("Strobe"),
        "laser" => L("Laser"), _ => label,
    };

    void Footer()
    {
        _problems.Content = UI.VStack(4, [.. _problemList.Select(p => (UIElement)Form.Note("exclamationmark.triangle.fill", p, Tint.Orange))]);
        _dialog.IsPrimaryButtonEnabled = _m.Editable && !_saving && !_model.EngineRunning;
    }

    // MARK: loading and saving

    async Task Load()
    {
        if (!await _model.EnsureSetupService()) { _error = SetupAPIException.NotRunningError().Message; Body(); return; }
        try
        {
            _m.Mapping = await _model.Api.Mapping(_target.Key, _target.Mode);
            _loadedWheel = _m.Mapping.Wheel;
            _loadedRing = _m.Mapping.Ring;
        }
        catch (Exception e) when (SetView.IsApiError(e)) { _error = e.Message; }
        Header();
        Body();
        Footer();
    }

    async Task<bool> Save()
    {
        if (_m.Mapping is not { } m) return false;
        _saving = true;
        Footer();
        try
        {
            _problemList = await _model.Api.SaveMapping(m, _checkedAll, wheel: !FixtureMapping.SameWheel(m.Wheel, _loadedWheel),
                                                          ring: !FixtureMapping.SameWheel(m.Ring, _loadedRing));
            if (_problemList.Count == 0)
            {
                StopTrying();
                _saved();
                return true;
            }
        }
        catch (Exception e) when (SetView.IsApiError(e)) { _problemList = [e.Message]; }
        finally
        {
            _saving = false;
            Footer();
        }
        return false;
    }

    // MARK: the manual

    /// A PDF of the fixture's manual, read with AI: the channels of this mode, the colour wheel's colours and the
    /// held values are filled in from its DMX chart. Shown to check and correct; saving is the user's.
    async void ChooseManual()
    {
        if (Dialogs.WindowOf(_header) is not { } id) return;
        var picker = new Microsoft.Windows.Storage.Pickers.FileOpenPicker(id) { CommitButtonText = L("Read") };
        foreach (var ext in ManualFile.Extensions) picker.FileTypeFilter.Add(ext);
        if (await picker.PickSingleFileAsync() is not { } file) return;
        try { await Read(new ManualFile(Path.GetFileName(file.Path), await File.ReadAllBytesAsync(file.Path))); }
        catch (IOException x) { _problemList = [x.Message]; Footer(); }
    }

    /// The picture (a screenshot of the chart), or the copied PDF or picture file, on the clipboard. `asked`: from
    /// the menu (Ctrl+V with nothing to read says nothing).
    async void PasteManual(bool asked)
    {
        if (!_hasKey || _reading is not null || _checking || _colours is not null || !_m.Editable) return;
        ManualFile? file = null;
        try { file = await ManualFile.Pasted(); }
        catch (Exception x) when (x is IOException or System.Runtime.InteropServices.COMException or UnauthorizedAccessException) { }
        if (file is not null) await Read(file);
        else if (asked)
        {
            _problemList = [L("There is no picture or PDF on the clipboard. Copy a screenshot of the DMX chart first.")];
            Footer();
        }
    }

    async Task Read(ManualFile file)
    {
        StopTrying();
        _problemList = [];
        var reading = _reading = new CancellationTokenSource();
        _readClock.Tick = () => { if (_readText is not null) _readText.Text = L("Reading the manual with AI… {0}", _readClock.Elapsed); };
        _readClock.Start();
        Header();
        Body();
        Footer();
        try
        {
            if (!await _model.EnsureSetupService()) throw SetupAPIException.NotRunningError();
            var read = await _model.Api.ReadManual(_target.Key, _target.Mode, file.Name, file.Data, reading.Token);
            if (!reading.IsCancellationRequested)
            {
                _m.Mapping = read;
                _checkedAll = false;
            }
        }
        catch (OperationCanceledException) { }
        catch (Exception x) when (SetView.IsApiError(x)) { if (!reading.IsCancellationRequested) _problemList = [x.Message]; }
        finally
        {
            if (_reading == reading)
            {
                _reading = null;
                _readClock.Stop();
            }
            Header();
            Body();
            Footer();
        }
    }

    // MARK: the check

    /// Channel by channel from the first: the checked one sweeps 0 → 255 → 0 (about 8 s), the others hold the light
    /// on and the head in the middle, sent as they are about 10 times a second.
    void StartCheck()
    {
        StopTrying();
        _check.Index = 0;
        _check.Probe = 0;
        _check.Sweeping = true;
        _checking = true;
        StartProbing();
    }

    /// The colour wheel's (or the ring's) colours, shown one by one on the fixture (the light on, the head in the middle).
    void OpenColours(int i)
    {
        StopTrying();
        _check.Probe = _m.OpenWheel(ring: _m.IsRing(i));
        _check.Sweeping = false;
        _colours = i;
        StartProbing();
    }

    void CloseColours()
    {
        if (_colours is null) return;
        _colours = null;
        if (_checkLoop is null) { Header(); Body(); }
        else StopCheck();
    }

    /// The probed channel (the one checked, or the colour wheel) gets its value, sweeping or as set, while the others
    /// hold the light on, ~10 times a second.
    async void StartProbing()
    {
        _checkLoop?.Cancel();
        var cts = _checkLoop = new CancellationTokenSource();
        Header();
        Body();
        var (id, rig, set) = (_on, _model.EditingSetRig, _model.EditingSet);
        var up = true;
        while (!cts.IsCancellationRequested && (_checking ? _check.Index : _colours) is { } i && _m.Mapping is { } m)
        {
            if (_check.Sweeping)
            {
                _check.Probe = up ? Math.Min(_check.Probe + 6, 255) : Math.Max(_check.Probe - 6, 0);
                if (_check.Probe is 255 or 0) up = !up;
            }
            try { await _model.Api.TestLight(id, true, m.CheckValues(i, _check.Probe), m.LightChannels, rig, set); }
            catch (Exception e) when (SetView.IsApiError(e))
            {
                if (cts.IsCancellationRequested) break;
                _problemList = [e.Message];
                _checking = false;
                _colours = null;
                _checkLoop = null;
                Header();
                Body();
                Footer();
                break;
            }
            try { await Task.Delay(90, cts.Token); }
            catch (TaskCanceledException) { break; }
        }
    }

    void StopCheck()
    {
        if (!_checking && _checkLoop is null) return;
        _checking = false;
        _checkLoop?.Cancel();
        _checkLoop = null;
        var (id, rig, set) = (_on, _model.EditingSetRig, _model.EditingSet);
        _ = Task.Run(async () =>
        {
            try { await _model.Api.TestLight(id, false, rig: rig, set: set); }
            catch (Exception e) when (SetView.IsApiError(e)) { }
        });
        Header();
        Body();
    }

    // MARK: trying on the lights

    void StartTrying()
    {
        _trying = true;
        Send();
    }

    void StopTrying()
    {
        if (!_trying) return;
        _trying = false;
        _sending?.Cancel();
        var (id, rig, set) = (_on, _model.EditingSetRig, _model.EditingSet);
        _ = Task.Run(async () =>
        {
            try { await _model.Api.TestLight(id, false, rig: rig, set: set); }
            catch (Exception e) when (SetView.IsApiError(e)) { }
        });
    }

    void ValuesChanged() { if (_trying) Send(); }

    /// The values to the fixture, at most ~20 times a second while a slider moves.
    async void Send()
    {
        _sending?.Cancel();
        var cts = _sending = new CancellationTokenSource();
        var (values, lit, id, rig, set) = (_m.Raw, _m.Light, _on, _model.EditingSetRig, _model.EditingSet);
        try { await Task.Delay(50, cts.Token); }
        catch (TaskCanceledException) { return; }
        if (!_trying) return;
        try { await _model.Api.TestLight(id, true, values, lit, rig, set); }
        catch (Exception e) when (SetView.IsApiError(e))
        {
            _trying = false;
            _problemList = [e.Message];
            Header();
            Footer();
        }
    }
}

/// One channel: its number and address, the library's name and ranges, what the show does with it, its value.
/// `colours`: name the colour wheel's colours (null: it can't be tried on the lights now).
public sealed class ChannelRow(MapperModel m, int index, int? address, int universe, Action changed, Action? colours)
{
    FixtureMapping.Channel Channel => m.Mapping!.Channels[index];
    readonly ContentControl _cell = new() { HorizontalContentAlignment = HorizontalAlignment.Stretch, IsTabStop = false, Width = 110 };
    Slider? _slider;
    TextBox? _value;
    bool _quiet;

    public FrameworkElement Build()
    {
        var c = Channel;
        var number = UI.VStack(1,
            UI.Text($"{c.N}").Bold(),
            UI.Text(address is { } a ? Patch.Where(universe, a) : "–", Font.Caption2).Secondary()).Frame(width: 44);

        var name = UI.HStack(4, UI.Text(c.Name).Lines(1));
        if (c.Ranges.Count > 0)
        {
            var ranges = UI.MenuButton(UI.Icon("list.bullet", 12), () => UI.Menu([.. c.Ranges.Select(r =>
                (MenuFlyoutItemBase)UI.Item($"{r.Lo}–{r.Hi}  {(r.What.Length == 0 ? "–" : r.What)}", () => SetValue(r.Mid)))]))
                .Tooltip(L("What its values do (from the fixture library): pick one to set it"));
            ranges.Padding = new Thickness(6, 2, 6, 2);
            name.Children.Add(ranges);
        }
        name.Width = 200;

        var role = RolePicker().Frame(width: 150);
        _slider = UI.Slider(c.Value, 0, 255, v => SetValue((int)Math.Round(v)), step: 1).MinWidth(120)
            .Tooltip(c.Role == "hold" ? L("The value it is held at") : L("A value to try on the lights (the show plays this channel)"));
        _value = new TextBox { Text = c.Value.ToString(), Width = 56, TextAlignment = TextAlignment.Right };
        _value.TextChanged += (_, _) =>
        {
            if (_quiet || !int.TryParse(_value.Text, out var v)) return;
            SetValue(Math.Clamp(v, 0, 255), fromField: true);
        };
        Cell();
        Note();
        var row = UI.HStack(12, number, name, role);
        if (m.Mapping!.Lights.Count > 0) row.Children.Add(LightPicker().Frame(width: 140));
        row.Children.Add(_cell);
        row.Children.Add(_slider.Grow());
        row.Children.Add(_value);
        return UI.VStack(4, row, _note);
    }

    // a laser: what it does now, in orange when it lights (follows the role and the value)
    readonly ContentControl _note = new() { HorizontalContentAlignment = HorizontalAlignment.Stretch, IsTabStop = false, Margin = new Thickness(56, 0, 0, 0) };

    void Note() => _note.Content = Channel.LaserNote is { } n
        ? n.Warn ? Form.Note("exclamationmark.triangle.fill", n.Text, Tint.Orange)
                 : UI.Label("rays", n.Text, Font.Caption).Secondary()
        : null;

    /// Hold at value, keep (as converted), then the roles by group.
    ComboBox RolePicker()
    {
        var c = Channel;
        var box = new ComboBox { MinWidth = 140 };
        void Add(string? role, string text, bool header = false)
        {
            var item = new ComboBoxItem { Content = text, Tag = role, IsEnabled = !header };
            if (header) item.FontWeight = Microsoft.UI.Text.FontWeights.SemiBold;
            box.Items.Add(item);
            if (role == c.Role) box.SelectedItem = item;
        }
        Add("hold", L("Hold at value"));
        if (c.Role == "keep") Add("keep", L("Keep ({0})", c.Attr.Replace('_', ' ')));
        foreach (var (group, roles) in MapperModel.Groups(m.Mapping!))
        {
            Add(null, group, header: true);
            foreach (var r in roles) Add(r.RoleName, "  " + r.Label);
        }
        box.SelectionChanged += (_, _) =>
        {
            if (box.SelectedItem is ComboBoxItem { Tag: string role } && role != Channel.Role)
            {
                m.SetRole(index, role);
                Cell();
                Note();
                _slider?.Tooltip(role == "hold" ? L("The value it is held at") : L("A value to try on the lights (the show plays this channel)"));
                if (_value is not null) _value.Opacity = role == "hold" ? 1 : 0.6;
            }
        };
        return box;
    }

    /// The light on a party bar this channel belongs to (Whole fixture: programs, sound mode, a master).
    ComboBox LightPicker()
    {
        var map = m.Mapping!;
        var box = new ComboBox { MinWidth = 130 };
        for (var k = 0; k <= map.Lights.Count; k++)
        {
            var item = new ComboBoxItem { Content = map.LightName(k), Tag = k };
            box.Items.Add(item);
            if (k == Channel.Light) box.SelectedItem = item;
        }
        box.SelectionChanged += (_, _) =>
        {
            if (box.SelectedItem is ComboBoxItem { Tag: int k } && k != Channel.Light) m.SetLight(index, k);
        };
        ToolTipService.SetToolTip(box, L("The light on the bar this channel belongs to (Whole fixture: programs, sound mode, a master)"));
        return box;
    }

    /// Which cell of a bar it belongs to, for a role that can be a cell's; a colour wheel's (or a ring's) colours.
    void Cell()
    {
        var role = m.Mapping!.Roles.FirstOrDefault(r => r.RoleName == Channel.Role);
        _cell.Content = role?.Cell == true && m.Mapping!.Lights.Count == 0
            ? Form.Stepper(Channel.Cell, 0, 64, v => v == 0 ? L("Whole") : L("Cell {0}", v), v => m.SetCell(index, v))
                .Tooltip(L("Which cell of a bar it belongs to (Whole: the fixture as one)"))
            : Channel.Role is "color_wheel" or "ring_color"
                ? UI.Button(L("Colours…"), () => colours?.Invoke()).Disabled(colours is null)
                    .Tooltip(colours is null ? L("Give the fixture a start address and a DMX output to see its colours")
                             : Channel.Role == "ring_color"
                             ? L("Show each colour of the ring on the fixture, name it and set its values (name the one where it is off \"off\")")
                             : L("Show each colour of the wheel on the fixture, name it and set its values"))
                : null;
    }

    void SetValue(int v, bool fromField = false)
    {
        m.SetValue(index, v);
        Note();
        _quiet = true;
        try
        {
            _slider?.SetValueQuietly(Channel.Value);
            if (!fromField && _value is not null) _value.Text = Channel.Value.ToString();
        }
        finally { _quiet = false; }
        changed();
    }
}

/// A manual to read: a PDF, or a picture of its DMX chart in a form OpenAI takes (PNG, JPEG, GIF, WebP).
public sealed record ManualFile(string Name, byte[] Data)
{
    public static readonly IReadOnlyList<string> Extensions = [".pdf", ".png", ".jpg", ".jpeg", ".gif", ".webp"];

    /// What is on the clipboard: a copied PDF or picture file, else the picture itself (a screenshot) as a PNG.
    public static async Task<ManualFile?> Pasted()
    {
        var content = Windows.ApplicationModel.DataTransfer.Clipboard.GetContent();
        if (content.Contains(Windows.ApplicationModel.DataTransfer.StandardDataFormats.StorageItems))
            foreach (var item in await content.GetStorageItemsAsync())
                if (item is Windows.Storage.StorageFile f && Extensions.Contains(Path.GetExtension(f.Path).ToLowerInvariant()))
                    return new(f.Name, await File.ReadAllBytesAsync(f.Path));
        if (!content.Contains(Windows.ApplicationModel.DataTransfer.StandardDataFormats.Bitmap)) return null;
        var reference = await content.GetBitmapAsync();
        using var source = await reference.OpenReadAsync();
        var decoder = await Windows.Graphics.Imaging.BitmapDecoder.CreateAsync(source);
        using var bitmap = await decoder.GetSoftwareBitmapAsync();
        using var png = new Windows.Storage.Streams.InMemoryRandomAccessStream();
        var encoder = await Windows.Graphics.Imaging.BitmapEncoder.CreateAsync(Windows.Graphics.Imaging.BitmapEncoder.PngEncoderId, png);
        encoder.SetSoftwareBitmap(bitmap);
        await encoder.FlushAsync();
        png.Seek(0);
        var data = new byte[png.Size];
        await png.AsStreamForRead().ReadExactlyAsync(data);
        return new(L("Pasted picture") + ".png", data);
    }
}
