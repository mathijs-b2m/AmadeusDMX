// The ways to make a fixture that is in no library, shared by Add Fixtures and the set-up assistant
// (mac/Sources/AmadeusDMX/Sets/FixtureSources.swift): from its manual (a PDF, or a pasted screenshot of its DMX chart,
// read with AI and the user's own OpenAI key), from its maker's GDTF file, or from a common layout (New Fixture…, which
// the host shows). Each makes the fixture in your library and hands back its key, mode and what it was made from.
using Microsoft.UI.Dispatching;

namespace AmadeusDMX;

public sealed class FixtureSources(AppModel model, Func<string> brand, Action<string, string, string> made, Action<string?> showError,
                                   Action changed, Action showNew, Func<bool> newShowing)
{
    readonly TextBlock _note = UI.Text("", Font.Callout).Secondary().Wrap();
    readonly ProgressRing _spinner = UI.Spinner();
    readonly ManualReadingClock _clock = new();
    Button? _manual, _stopReading, _gdtf, _newButton;
    FrameworkElement? _root;
    bool _hasKey;                        // an OpenAI key in the app: manuals can be read
    CancellationTokenSource? _reading;   // a manual is being read with AI

    /// A manual is being read.
    public bool Reading => _reading is not null;
    /// A GDTF file is being converted.
    public bool Busy { get; private set; }
    /// After one was made: what to do with it (null: none made yet).
    public string? MadeNote { get; set; }
    /// What was searched for and not found: the brand of a new fixture.
    public string Brand => brand();

    public FrameworkElement Build()
    {
        _hasKey = KeySource.Current(Keychain.OpenAIKey, model.Workspace).Where != KeySource.Kind.None;
        var menu = new MenuFlyout();
        var choose = new MenuFlyoutItem { Text = L("Choose a PDF or Picture…") };
        choose.Click += (_, _) => ChooseManual();
        var paste = new MenuFlyoutItem { Text = L("Paste from Clipboard") };
        paste.Click += (_, _) => PasteManual(true);
        menu.Items.Add(choose);
        menu.Items.Add(paste);
        _manual = new Button { Content = UI.Label("doc.text.magnifyingglass", L("From Manual")), Flyout = menu }
            .Tooltip(_hasKey ? L("Read the fixture's manual with AI and make the fixture from its DMX chart: a PDF, or a picture of the chart (copy a screenshot and paste it here with Ctrl+V). It is sent to OpenAI with your own key.")
                     : L("Reading a manual needs your own OpenAI API key (Settings › Director)"));
        _stopReading = UI.Button(L("Stop"), Cancel);
        _gdtf = UI.Button(L("Import GDTF…"), ImportGDTF, "square.and.arrow.down")
            .Tooltip(L("Convert a .gdtf file from the maker's site or your own GDTF Share account into your fixtures"));
        _newButton = UI.Button(L("New Fixture…"), showNew, "plus")
            .Tooltip(L("Make it from a common channel layout, then check it channel by channel on the real fixture"));
        _spinner.VerticalAlignment = VerticalAlignment.Center;
        _clock.Tick = changed;   // the host refreshes this with its own busy state
        _root = UI.VStack(8, UI.HStack(8, _spinner, _note), UI.HStack(8, _manual, _stopReading, UI.Spacer(), _gdtf, _newButton));
        Refresh();
        return _root;
    }

    /// Stops reading a manual.
    public void Cancel() => _reading?.Cancel();

    /// The buttons and the note as things are now. `busy`: the host is busy (nothing new can start).
    public void Refresh(bool busy = false)
    {
        var reading = Reading;
        _spinner.Visibility = reading ? Visibility.Visible : Visibility.Collapsed;
        _note.Text = reading ? L("Reading the manual with AI… {0}  Usually a minute or two.", _clock.Elapsed)
            : MadeNote ?? L("Not in any library? Make it from its manual: a PDF, or a screenshot of its DMX chart (paste it with Ctrl+V). Or import the maker's GDTF file, or start from a common layout.");
        if (_manual is not null) _manual.IsEnabled = _hasKey && !reading && !busy && !Busy;
        if (_stopReading is not null) _stopReading.Visibility = reading ? Visibility.Visible : Visibility.Collapsed;
        if (_gdtf is not null) _gdtf.IsEnabled = !reading && !Busy;
        if (_newButton is not null) _newButton.IsEnabled = !reading;
    }

    /// Ctrl+V with a picture or PDF (and no text) on the clipboard reads it as the manual, in the search box too.
    public void WatchPaste(UIElement main, TextBox query, XamlRoot root)
    {
        query.Paste += async (_, e) =>
        {
            if (!ManualOnClipboard()) return;
            e.Handled = true;
            await Task.Yield();
            PasteManual(false);
        };
        var pasteKey = new Microsoft.UI.Xaml.Input.KeyboardAccelerator { Key = Windows.System.VirtualKey.V, Modifiers = Windows.System.VirtualKeyModifiers.Control };
        pasteKey.Invoked += (_, e) =>
        {
            if (Microsoft.UI.Xaml.Input.FocusManager.GetFocusedElement(root) is TextBox or NumberBox or PasswordBox || !ManualOnClipboard()) return;
            e.Handled = true;
            PasteManual(false);
        };
        main.KeyboardAccelerators.Add(pasteKey);
        main.KeyboardAcceleratorPlacementMode = Microsoft.UI.Xaml.Input.KeyboardAcceleratorPlacementMode.Hidden;
    }

    // MARK: Import GDTF…

    /// A .gdtf file you have, converted on this computer into your fixtures, then chosen like a search result.
    async void ImportGDTF()
    {
        if (_root is null || Dialogs.WindowOf(_root) is not { } id) return;
        var picker = new Microsoft.Windows.Storage.Pickers.FileOpenPicker(id) { CommitButtonText = L("Import") };
        picker.FileTypeFilter.Add(".gdtf");
        if (await picker.PickSingleFileAsync() is not { } file) return;
        Busy = true;
        changed();
        try
        {
            if (!await model.EnsureSetupService()) throw SetupAPIException.NotRunningError();
            var name = Path.GetFileName(file.Path);
            var r = await model.Api.ImportGDTF(name, await File.ReadAllBytesAsync(file.Path));
            if (r.Key is not { } k || r.Mode is not { } m) throw SetupAPIException.Server(L("Couldn’t import {0}", name));
            Busy = false;
            made(k, m, "");
        }
        catch (Exception x) when (SetView.IsApiError(x) || x is IOException) { showError(x.Message); }
        finally
        {
            Busy = false;
            changed();
        }
    }

    // MARK: From Manual

    async void ChooseManual()
    {
        if (_root is null || Dialogs.WindowOf(_root) is not { } id) return;
        var picker = new Microsoft.Windows.Storage.Pickers.FileOpenPicker(id) { CommitButtonText = L("Read") };
        foreach (var ext in ManualFile.Extensions) picker.FileTypeFilter.Add(ext);
        if (await picker.PickSingleFileAsync() is not { } file) return;
        try { await Read(new ManualFile(Path.GetFileName(file.Path), await File.ReadAllBytesAsync(file.Path))); }
        catch (IOException x) { showError(x.Message); }
    }

    /// A picture or PDF on the clipboard, and no text (text pastes into the search box as usual).
    public static bool ManualOnClipboard()
    {
        try
        {
            var c = Windows.ApplicationModel.DataTransfer.Clipboard.GetContent();
            return !c.Contains(Windows.ApplicationModel.DataTransfer.StandardDataFormats.Text)
                && (c.Contains(Windows.ApplicationModel.DataTransfer.StandardDataFormats.Bitmap)
                    || c.Contains(Windows.ApplicationModel.DataTransfer.StandardDataFormats.StorageItems));
        }
        catch (Exception x) when (x is System.Runtime.InteropServices.COMException or UnauthorizedAccessException) { return false; }
    }

    /// The picture (a screenshot of the chart), or the copied PDF or picture file, on the clipboard. `asked`: from
    /// the menu (Ctrl+V with nothing to read says nothing).
    public async void PasteManual(bool asked)
    {
        if (!_hasKey || _reading is not null || newShowing()) return;
        ManualFile? file = null;
        try { file = await ManualFile.Pasted(); }
        catch (Exception x) when (x is IOException or System.Runtime.InteropServices.COMException or UnauthorizedAccessException) { }
        if (file is not null) await Read(file);
        else if (asked) showError(L("There is no picture or PDF on the clipboard. Copy a screenshot of the DMX chart first."));
    }

    /// The manual read with AI into a new fixture in your library (its largest mode), then chosen like a search result.
    async Task Read(ManualFile file)
    {
        showError(null);
        var reading = _reading = new CancellationTokenSource();
        _clock.Start();
        changed();
        try
        {
            if (!await model.EnsureSetupService()) throw SetupAPIException.NotRunningError();
            var r = await model.Api.FixtureFromManual(file.Name, file.Data, reading.Token);
            if (reading.IsCancellationRequested) return;
            if (r.Key is not { } k || r.Mode is not { } m)
                throw SetupAPIException.Server(r.Problems is { Count: > 0 } p ? string.Join(" ", p) : L("Couldn’t make a fixture from {0}", file.Name));
            made(k, m, file.Name);
        }
        catch (OperationCanceledException) { }
        catch (Exception x) when (SetView.IsApiError(x)) { if (!reading.IsCancellationRequested) showError(x.Message); }
        finally
        {
            if (_reading == reading)
            {
                _reading = null;
                _clock.Stop();
            }
            changed();
        }
    }
}

/// The time a manual has been read with AI so far ("0:42"): one request to OpenAI that says nothing until it is done,
/// so a spinner and a clock, not a made-up percentage. `Tick` is called every second while it runs.
public sealed class ManualReadingClock
{
    DispatcherQueueTimer? _timer;
    DateTime _since = DateTime.Now;
    public Action? Tick { get; set; }

    public string Elapsed
    {
        get
        {
            var s = Math.Max((int)(DateTime.Now - _since).TotalSeconds, 0);
            return $"{s / 60}:{s % 60:00}";
        }
    }

    public void Start()
    {
        _since = DateTime.Now;
        if (_timer is null)
        {
            _timer = DispatcherQueue.GetForCurrentThread().CreateTimer();
            _timer.Interval = TimeSpan.FromSeconds(1);
            _timer.Tick += (_, _) => Tick?.Invoke();
        }
        _timer.Start();
    }

    public void Stop() => _timer?.Stop();
}
