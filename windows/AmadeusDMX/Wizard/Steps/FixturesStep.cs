// Wizard step 2: the set, your fixtures (after the DMX output): search the libraries, choose the mode and how many of each
// (mac/Sources/AmadeusDMX/Wizard/Steps/FixturesStep.swift).
namespace AmadeusDMX;

public sealed class FixturesStep(AppModel model, WizardModel w)
{
    readonly TextBox _query = new() { PlaceholderText = L("e.g. beamz fuze, mac encore, laserworld"), BorderThickness = new Thickness(0) };
    CancellationTokenSource? _typing;
    FixtureSources? _sources;
    NewFixtureSheet? _new;
    string? _made;   // a fixture just made here: what it was made from
    readonly ContentControl _error = new() { HorizontalContentAlignment = HorizontalAlignment.Stretch, IsTabStop = false };

    public UIElement Build()
    {
        _query.Text = w.Query;
        _query.TextChanged += (_, _) => { w.Query = _query.Text; Typed(); };
        _query.KeyDown += (_, e) => { if (e.Key == Windows.System.VirtualKey.Enter) { _typing?.Cancel(); _ = w.Search(model.Api); } };
        var spinner = UI.Spinner().Bind(w, nameof(WizardModel.Searching), s => s.Visible(w.Searching));
        var field = new Border
        {
            Child = UI.HStack(8, UI.Icon("magnifyingglass").Secondary(), _query.Grow(), spinner).Padding(9, 4),
            CornerRadius = new CornerRadius(9), Background = Theme.Brush("ControlFillColorSecondaryBrush"),
        };
        _sources = new FixtureSources(model, () => _query.Text.Length >= 2 && w.Results.Count == 0 ? _query.Text : "",
                                      Made, ShowError, () => _sources?.Refresh(), ShowNew, () => _new is not null);
        var sources = _sources.Build();
        var page = UI.VStack(14,
            StepHeader.Build("light.overhead.right.fill", L("Your Fixtures"),
                L("The gear you bring to every gig: your set. Search our library, QLC+, the Open Fixture Library and DMXControl by brand or model, or make one from its manual. Where they hang comes next. No fixtures yet? Continue: you add them on the Sets page later.")),
            field,
            UI.Live(w, Results, nameof(WizardModel.Results)),
            sources,
            _error,
            UI.Live(w, Planned, nameof(WizardModel.Planned), nameof(WizardModel.Results)));
        page.Loaded += (_, _) => { if (page.XamlRoot is { } root) _sources.WatchPaste(page, _query, root); };
        page.Unloaded += (_, _) => _sources.Cancel();
        return page;
    }

    void ShowError(string? e) => _error.Content = e is null ? null : Form.Note("exclamationmark.triangle.fill", e, Tint.Red);

    /// A fixture just made in your library: one of it in the list.
    void Made(string key, string mode, string from)
    {
        w.AddMade(key, mode, model.Workspace?.Definition(key));
        _made = from;
        _typing?.Cancel();
        _query.Text = "";
        w.Results = [];
        ShowError(null);
        if (_sources is null) return;
        _sources.MadeNote = _made.Length > 0
            ? L("Made for you from {0}: it is in the list below. Check its channels on the fixture once (Sets page › Map Channels › Check Channels).", _made)
            : L("Made for you: it is in the list below. Check its channels on the fixture once (Sets page › Map Channels › Check Channels).");
        _sources.Refresh();
    }

    /// New Fixture… in a dialog of its own (the Add Fixtures dialog shows it in place of the search).
    async void ShowNew()
    {
        if (_query.XamlRoot is not { } root || _sources is null) return;
        var d = new ContentDialog
        {
            XamlRoot = root, Title = NewFixtureSheet.Title, PrimaryButtonText = L("Make Fixture"), CloseButtonText = L("Cancel"),
            DefaultButton = ContentDialogButton.Primary,
        };
        d.Resources["ContentDialogMaxWidth"] = 640.0;
        var n = _new = new NewFixtureSheet(model, _sources.Brand, (k, m) => { Made(k, m, ""); d.Hide(); },
                                           () => d.IsPrimaryButtonEnabled = _new?.CanMake == true);
        d.Content = n.Build();
        d.IsPrimaryButtonEnabled = n.CanMake;
        d.PrimaryButtonClick += async (_, e) =>
        {
            e.Cancel = true;  // closes when it is made (or stays with what went wrong)
            var deferral = e.GetDeferral();
            try { await n.Make(); }
            finally { deferral.Complete(); }
        };
        try { await Dialogs.Show(d); }
        finally { _new = null; }
    }

    /// Searches once typing pauses (SwiftUI's .task(id: query) with a sleep).
    async void Typed()
    {
        _typing?.Cancel();
        var cts = _typing = new CancellationTokenSource();
        try { await Task.Delay(350, cts.Token); }
        catch (TaskCanceledException) { return; }
        await w.Search(model.Api);
    }

    UIElement? Results()
    {
        if (w.Results.Count == 0) return null;
        var list = UI.VStack(0);
        foreach (var e in w.Results.Take(6))
        {
            list.Children.Add(UI.HStack(8,
                UI.Icon(AddToSetSheet.Icon(e)).Secondary().Frame(width: 22),
                UI.VStack(1,
                    UI.Text($"{e.Manufacturer} {e.Model}"),
                    UI.Text(string.Join(" · ", new[] { e.Type, e.Look, e.IsLocal ? L("in your library") : e.Source?.ToUpperInvariant() }.OfType<string>().Where(t => t.Length > 0)),
                            Font.Caption).Secondary()).Grow(),
                UI.Button(L("Add"), () =>
                {
                    _ = w.Add(e, model.Api);
                    _typing?.Cancel();
                    _query.Text = "";
                    w.Results = [];
                })).Padding(8, 6));
            list.Children.Add(UI.Divider());
        }
        return new Border { Child = list, CornerRadius = new CornerRadius(9), Background = Theme.Brush("CardBackgroundFillColorDefaultBrush") };
    }

    UIElement? Planned()
    {
        if (w.Planned.Count == 0) return null;
        var list = UI.VStack(8, [.. w.Planned.Select(p =>
        {
            var row = UI.HStack(10,
                UI.Icon(AddToSetSheet.Icon(p.Entry)).Foreground(Tint.Accent).Frame(width: 22),
                UI.Text($"{p.Entry.Manufacturer} {p.Entry.Model}").Lines(1).Grow(),
                p.Modes.Count > 1 ? UI.Picker(p.Modes, p.Mode, m => m, m => { p.Mode = m; w.PlannedChanged(); }).Frame(width: 110) : null,
                Form.Stepper(p.Count, 1, 120, v => $"{v}×", v => { p.Count = v; w.PlannedChanged(); }).Frame(width: 120),
                Start(p),
                UI.IconButton("minus.circle.fill", L("Remove"), () => w.Remove(p)));
            return (UIElement)UI.Card(row, padding: 10);
        })]);
        list.Children.Add(UI.Text(L("Addresses are optional here: type the one set on the first fixture of a row, or leave it empty and give them later on the Sets page. Fixtures without one play in the visualiser only."),
                                  Font.Callout).Secondary().Wrap());
        if (Capacity() is { } c) list.Children.Add(c);
        return list;
    }

    /// The start address set on the first of a row (the others follow one after another); empty: given later.
    static UIElement Start(PlannedFixture p)
    {
        var t = new TextBox { PlaceholderText = L("address"), Text = p.Start, Width = 64, MinWidth = 0, TextAlignment = TextAlignment.Right };
        t.TextChanged += (_, _) => p.Start = t.Text;
        return t.Tooltip(L("The start address set on the first of them; the others follow one after another. Empty: give them later on the Sets page."));
    }

    /// The universes the fixtures take against what the DMX output carries.
    UIElement? Capacity()
    {
        var need = w.UniversesNeeded;
        if (w.UniversesAvailable is { } have && need > have)
            return Form.Note("exclamationmark.triangle.fill",
                L("{0} universes needed, {1} carries {2}. The fixtures past universe {2} stay dark: take fewer, a smaller mode, or go back and tick another node.", need, w.OutputText, have),
                Tint.Orange);
        if (need > 0)
            return Form.Note("cable.connector", w.UniversesAvailable is { } a
                ? need == 1 ? L("1 universe of the {0} on {1}", a, w.OutputText) : L("{0} universes of the {1} on {2}", need, a, w.OutputText)
                : w.OutputKind == WizardModel.Output.Visualiser
                    ? need == 1 ? L("1 universe (visualiser only)") : L("{0} universes (visualiser only)", need)
                    : need == 1 ? L("1 universe") : L("{0} universes", need));
        return null;
    }
}
