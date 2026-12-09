// Linked fixtures (amadeus/rig/links.py): one physical light in several sets. Bringing lights in from another set,
// combining sets into one, and linking lights that were copied between sets by hand
// (mac/Sources/AmadeusDMX/Sets/LinkSheets.swift). Sheets: ContentDialogs here.
namespace AmadeusDMX;

/// Lights of another set brought into this one: the same lights (linked, the default) or copies.
public sealed class CopyInSheet
{
    readonly AppModel _model;
    readonly string _target;
    readonly Action _onDone;
    readonly ContentDialog _dialog = new();
    readonly ListView _list = new() { SelectionMode = ListViewSelectionMode.Multiple, MinHeight = 220, Height = 260 };
    readonly TextBlock _about = UI.Text("", Font.Callout).Secondary().Wrap();
    readonly ContentControl _error = new() { HorizontalContentAlignment = HorizontalAlignment.Stretch, IsTabStop = false };
    string _source = "";
    bool _same = true;
    bool _busy;
    bool _quiet;

    CopyInSheet(AppModel model, string target, Action onDone)
    {
        _model = model;
        _target = target;
        _onDone = onDone;
    }

    public static async Task Show(AppModel model, XamlRoot? root, string target, Action onDone)
    {
        if (root is null) return;
        await new CopyInSheet(model, target, onDone).Run(root);
    }

    IReadOnlyList<string> Sources => _model.Sets.Where(s => !s.IsExample && s.Name != _target).Select(s => s.Name).ToList();

    IReadOnlyList<RigFile.Fixture> Fixtures => _model.Workspace?.LoadSet(_source)?.Fixtures ?? [];

    /// Lights already in the target (linked), and names it has.
    (HashSet<string> Links, HashSet<string> Ids) InTarget()
    {
        var fx = _model.Workspace?.LoadSet(_target)?.Fixtures ?? [];
        return (fx.Select(f => f.Link).OfType<string>().ToHashSet(), fx.Select(f => f.Id).ToHashSet());
    }

    HashSet<string> Picked => _list.SelectedItems.OfType<ListViewItem>().Select(i => i.Tag).OfType<string>().ToHashSet();

    async Task Run(XamlRoot root)
    {
        _source = Sources.FirstOrDefault() ?? "";
        _dialog.XamlRoot = root;
        _dialog.Title = L("Add Lights from Another Set");
        _dialog.Resources["ContentDialogMaxWidth"] = 620.0;
        _dialog.CloseButtonText = L("Cancel");
        _dialog.DefaultButton = ContentDialogButton.Primary;
        _dialog.PrimaryButtonClick += async (_, e) =>
        {
            e.Cancel = true;  // stays open until added (or with what went wrong)
            var deferral = e.GetDeferral();
            try { if (await Add()) _dialog.Hide(); }
            finally { deferral.Complete(); }
        };
        _list.SelectionChanged += (_, _) => { if (!_quiet) Refresh(); };
        var from = UI.Picker(Sources, _source, s => s, s => { _source = s; ListFixtures(); });
        var how = Form.Radio([true, false], _same, v => v ? L("The same lights (linked)") : L("Separate copies"), v => { _same = v; ListFixtures(); });
        _dialog.Content = UI.VStack(14,
            Form.Row(L("From"), from),
            _list,
            Form.Row(L("Add them as"), how),
            _about,
            _error).MinWidth(520);
        ListFixtures();
        await Dialogs.Show(_dialog);
    }

    void ListFixtures()
    {
        var have = InTarget();
        var picked = Picked;
        _quiet = true;
        try
        {
            _list.Items.Clear();
            foreach (var f in Fixtures)
            {
                var here = f.Link is { } l && have.Links.Contains(l);
                var note = here ? UI.Text(L("in {0} already", _target), Font.Caption).Secondary()
                    : _same && have.Ids.Contains(f.Id) ? UI.Text(L("name taken in {0}", _target), Font.Caption).Foreground(Tint.Orange)
                    : null;
                var item = new ListViewItem
                {
                    Tag = f.Id, IsEnabled = !here, HorizontalContentAlignment = HorizontalAlignment.Stretch,
                    Content = UI.HStack(8,
                        UI.Text(f.Id, Font.Mono).Frame(width: 110),
                        UI.Text(f.Address is { } a ? Patch.Where(f.Universe ?? 1, a) : L("no address")).Secondary().Frame(width: 80),
                        UI.Text(f.Model).Secondary(),
                        UI.Spacer(),
                        note),
                };
                _list.Items.Add(item);
                if (!here && picked.Contains(f.Id)) _list.SelectedItems.Add(item);
            }
        }
        finally { _quiet = false; }
        Refresh();
    }

    void Refresh()
    {
        var n = Picked.Count;
        _dialog.PrimaryButtonText = n == 0 ? L("Add") : L("Add {0}", n);
        _dialog.IsPrimaryButtonEnabled = n > 0 && !_busy;
        _about.Text = _same
            ? L("One physical light in both sets: the same name and address; change it in one set and it changes in the other, and it hangs in one place on a rig both are on.")
            : L("Lights of their own: changes stay in each set. A name that's taken gets a number.");
    }

    void ShowError(string? e) => _error.Content = e is null ? null : Form.Note("exclamationmark.triangle.fill", e, Tint.Red);

    async Task<bool> Add()
    {
        _busy = true;
        Refresh();
        try
        {
            if (!await _model.EnsureSetupService()) throw SetupAPIException.NotRunningError();
            var r = await _model.Api.CopyIn(Picked.ToList(), _source, _target, _same);
            _model.ReloadSets();
            if (r.Added.Count == 0) { ShowError(string.Join("\n", r.Skipped)); return false; }
            ShowError(r.Skipped.Count > 0 ? string.Join("\n", r.Skipped) : null);
            _onDone();
            if (r.Skipped.Count == 0) return true;
            ListFixtures();
            return false;
        }
        catch (Exception e) when (SetView.IsApiError(e)) { ShowError(e.Message); return false; }
        finally
        {
            _busy = false;
            Refresh();
        }
    }
}

/// Several sets made into one: the same lights, linked, hung where they were on every rig they hang on.
public sealed class CombineSheet
{
    readonly AppModel _model;
    readonly ContentDialog _dialog = new();
    string _base;
    readonly HashSet<string> _others = [];
    string _name = "";
    bool _named;                                  // typed by hand: no longer follows the picked sets
    CombinePlan? _plan;
    readonly HashSet<string> _notSame = [];       // names that are a different light in each set after all
    readonly HashSet<string> _keepWhere = [];     // overlapping lights left where they are ("set/id")
    bool _busy;
    int _asked;                                   // the preview asked last (an older answer is dropped)
    readonly TextBox _nameField = new() { MinWidth = 260 };
    readonly ContentControl _with = Host(), _planHost = Host(), _error = Host();
    readonly ProgressRing _spinner = UI.Spinner();

    static ContentControl Host() => new() { HorizontalContentAlignment = HorizontalAlignment.Stretch, IsTabStop = false };

    CombineSheet(AppModel model, string @base)
    {
        _model = model;
        _base = @base;
    }

    public static async void Present(AppModel model, XamlRoot? root, string @base)
    {
        if (root is null) return;
        await new CombineSheet(model, @base).Run(root);
    }

    IReadOnlyList<string> Mine => _model.Sets.Where(s => !s.IsExample).Select(s => s.Name).ToList();

    IReadOnlyList<string>? Same => _plan?.Candidates.Where(c => !_notSame.Contains(c)).ToList();

    async Task Run(XamlRoot root)
    {
        if (!Mine.Contains(_base)) _base = Mine.FirstOrDefault() ?? _base;
        _dialog.XamlRoot = root;
        _dialog.Title = L("Combine Sets");
        _dialog.Resources["ContentDialogMaxWidth"] = 720.0;
        _dialog.PrimaryButtonText = L("Combine");
        _dialog.CloseButtonText = L("Cancel");
        _dialog.DefaultButton = ContentDialogButton.Primary;
        _dialog.PrimaryButtonClick += async (_, e) =>
        {
            e.Cancel = true;
            var deferral = e.GetDeferral();
            try { if (await Make()) _dialog.Hide(); }
            finally { deferral.Complete(); }
        };
        _nameField.TextChanged += (_, _) =>
        {
            if (_nameField.Text == _name) return;  // set here, not typed
            _name = _nameField.Text;
            _named = true;
            Refresh();
        };
        var basePicker = UI.Picker(Mine, _base, s => s, s => { _base = s; _others.Remove(s); ListOthers(); Changed(); })
            .Tooltip(L("Its DMX output, safety and decision model; the others add the universes it doesn't send"));
        _spinner.Visibility = Visibility.Collapsed;
        _dialog.Content = UI.Scroll(UI.VStack(12,
            UI.Text(L("One set of the lights of several: the same lights, linked to the sets they come from. It hangs where they hang, on every rig they're on.")).Secondary().Wrap(),
            Form.Section((string?)null,
            [
                Form.Row(L("Base set"), basePicker),
                Form.Row(L("With"), _with),
                Form.Row(L("Name"), _nameField),
            ]),
            _planHost,
            _error,
            _spinner).MinWidth(640));
        ListOthers();
        Changed();
        await Dialogs.Show(_dialog);
    }

    void ListOthers()
    {
        var list = UI.VStack(4);
        foreach (var s in Mine.Where(s => s != _base))
            list.Children.Add(UI.Check(s, _others.Contains(s), v => { if (v) _others.Add(s); else _others.Remove(s); Changed(); }));
        _with.Content = list;
    }

    /// The picked sets changed: the name follows them (unless typed), and the preview is asked again.
    void Changed()
    {
        if (!_named)
        {
            _name = string.Join("+", new[] { _base }.Concat(_others.Order(StringComparer.Ordinal)));
            _nameField.Text = _name;
        }
        _ = Preview();
    }

    void Refresh()
    {
        _dialog.IsPrimaryButtonEnabled = _others.Count > 0 && _name.Length > 0 && _plan is not null && !_busy;
        _spinner.Visibility = _busy ? Visibility.Visible : Visibility.Collapsed;
    }

    void ShowError(string? e) => _error.Content = e is null ? null : Form.Note("exclamationmark.triangle.fill", e, Tint.Red);

    static string PatchText(int u, int? a, int? end) =>
        a is not { } x ? L("no address") : Patch.Where(u, x) + (end is { } e ? $"–{e:000}" : "");

    void ShowPlan()
    {
        if (_plan is not { } plan) { _planHost.Content = null; Refresh(); return; }
        var parts = UI.VStack(10);
        if (plan.Candidates.Count > 0)
        {
            parts.Children.Add(UI.Text(L("In more than one of them (same name and model): the same light?"), Font.Headline));
            var row = UI.HStack(6);
            foreach (var id in plan.Candidates)
                row.Children.Add(Form.ToggleButton(UI.Text(id, Font.Mono), !_notSame.Contains(id), v =>
                {
                    if (v) _notSame.Remove(id); else _notSame.Add(id);
                    _ = Preview();
                }).Tooltip(L("On: one light, in each set. Off: different lights; the second comes in renamed")));
            parts.Children.Add(UI.Scroll(row, horizontal: true));
        }
        var table = UI.VStack(4);
        table.Children.Add(UI.HStack(8,
            UI.Text(L("Set"), Font.Caption).Secondary().Bold().Frame(width: 90),
            UI.Text(L("Name"), Font.Caption).Secondary().Bold().Frame(width: 140),
            UI.Text(L("Patch"), Font.Caption).Secondary().Bold().Frame(width: 100)));
        foreach (var r in plan.Fixtures)
            table.Children.Add(UI.HStack(8,
                UI.Text(r.Set).Lines(1).Frame(width: 90),
                UI.Text(r.NewID is { } n ? $"{r.Id} → {n}" : r.Id, Font.Mono).Lines(1).Frame(width: 140),
                UI.Text(PatchText(r.Universe, r.Address, r.End)).Frame(width: 100),
                Status(r)));
        parts.Children.Add(UI.Scroll(table).MaxHeight(300));
        if (plan.Fixtures.Any(r => r.Suggest is not null))
            parts.Children.Add(UI.Text(L("Moving a light changes its address in its own set too: it is the same light. Set it on the fixture afterwards."), Font.Callout)
                .Secondary().Wrap());
        _planHost.Content = parts;
        Refresh();
    }

    UIElement? Status(CombinePlan.Row r)
    {
        if (r.SameAs is { } s)
            return UI.Label("link", L("same light as in {0}", s), Font.Callout).Secondary();
        if (r.ClashWith is { } c && r.Suggest is { } to)
            return UI.Check(L("overlaps {0}: move to {1}", c, PatchText(to.Universe, to.Address, null)), !_keepWhere.Contains(r.Key),
                v => { if (v) _keepWhere.Remove(r.Key); else _keepWhere.Add(r.Key); }).Foreground(Tint.Orange);
        if (r.ClashWith is { } c2)
            return UI.Label("exclamationmark.triangle.fill", L("overlaps {0}", c2), Font.Callout).Foreground(Tint.Orange);
        if (r.NewID is not null)
            return UI.Text(L("a different light: renamed, a copy"), Font.Callout).Secondary();
        if (r.Linked)
            return UI.Label("link", L("linked"), Font.Callout).Secondary();
        return null;
    }

    async Task Preview()
    {
        if (_others.Count == 0) { _plan = null; ShowPlan(); return; }
        var asked = ++_asked;
        _busy = true;
        Refresh();
        try
        {
            if (!await _model.EnsureSetupService()) throw SetupAPIException.NotRunningError();
            var others = _others.ToList();
            var p = await _model.Api.CombinePreview(_base, others, null);
            if (_notSame.Count > 0)  // the same lights but these: asked again, with them as different lights
                p = await _model.Api.CombinePreview(_base, others, p.Candidates.Where(c => !_notSame.Contains(c)).ToList());
            if (asked != _asked) return;
            _plan = p;
            ShowError(null);
        }
        catch (Exception e) when (SetView.IsApiError(e)) { if (asked == _asked) ShowError(e.Message); }
        finally
        {
            if (asked == _asked)
            {
                _busy = false;
                ShowPlan();
            }
        }
    }

    async Task<bool> Make()
    {
        if (_plan is not { } plan) return false;
        _busy = true;
        Refresh();
        var moves = new Dictionary<string, CombinePlan.Spot>();
        foreach (var r in plan.Fixtures.Where(r => r.SameAs is null && r.NewID is null && !_keepWhere.Contains(r.Key)))
            if (r.Suggest is { } to) moves[r.Key] = to;
        try
        {
            var r = await _model.Api.Combine(_name, _base, _others.ToList(), Same, moves);
            _model.ReloadSets();
            _model.EditingSet = r.Name;
            return true;
        }
        catch (Exception e) when (SetView.IsApiError(e)) { ShowError(e.Message); return false; }
        finally
        {
            _busy = false;
            Refresh();
        }
    }
}

/// Lights copied between sets by hand before links existed (same name and model), grouped by the sets they are
/// in: linked into one light each, with the values of the set picked as right.
public sealed class DuplicatesSheet
{
    readonly AppModel _model;
    readonly ContentDialog _dialog = new();
    IReadOnlyList<DuplicateLight>? _found;
    readonly Dictionary<string, string> _truth = [];   // per group of sets: the one whose addresses are right
    readonly HashSet<string> _open = [];
    bool _busy;
    string? _error;
    readonly ContentControl _body = new() { HorizontalContentAlignment = HorizontalAlignment.Stretch, IsTabStop = false };

    DuplicatesSheet(AppModel model) { _model = model; }

    public static async void Present(AppModel model, XamlRoot? root)
    {
        if (root is null) return;
        await new DuplicatesSheet(model).Run(root);
    }

    public sealed record Batch(IReadOnlyList<string> Sets, List<DuplicateLight> Lights)
    {
        public string Id => string.Join("+", Sets);
        public int Differing => Lights.Count(l => l.Differs.Count > 0);
    }

    /// The lights by the exact sets they are in, the biggest group first.
    public static IReadOnlyList<Batch> Batches(IEnumerable<DuplicateLight> found)
    {
        var by = new Dictionary<string, Batch>();
        foreach (var d in found)
        {
            var sets = d.Members.Select(m => m.Set).Order(StringComparer.Ordinal).ToList();
            var key = string.Join("+", sets);
            if (!by.TryGetValue(key, out var b)) by[key] = b = new Batch(sets, []);
            b.Lights.Add(d);
        }
        return by.Values.OrderByDescending(b => b.Lights.Count).ThenByDescending(b => b.Id, StringComparer.Ordinal).ToList();
    }

    async Task Run(XamlRoot root)
    {
        _dialog.XamlRoot = root;
        _dialog.Title = L("Lights Copied Between Sets");
        _dialog.Resources["ContentDialogMaxWidth"] = 700.0;
        _dialog.CloseButtonText = L("Done");
        _dialog.DefaultButton = ContentDialogButton.Close;
        _dialog.Content = UI.VStack(12,
            UI.Text(L("The same name and model in several sets, not linked: probably the same lights. Link them, and pick the set whose addresses are the ones on the fixtures.")).Secondary().Wrap(),
            _body).MinWidth(620);
        Show();
        _ = Reload();
        await Dialogs.Show(_dialog);
    }

    void Show()
    {
        var error = _error is { } e ? Form.Note("exclamationmark.triangle.fill", e, Tint.Red) : null;
        var busy = _busy ? UI.Spinner() : null;
        if (_found is null)
        {
            _body.Content = UI.VStack(10, error is null ? UI.Spinner(28).Align(HorizontalAlignment.Center) : null, error);
            return;
        }
        if (_found.Count == 0)
        {
            _body.Content = UI.VStack(10, UI.Unavailable("checkmark.circle", L("Nothing Copied"), L("Every light that is in several sets is linked.")), error);
            return;
        }
        var list = UI.VStack(10);
        foreach (var b in Batches(_found))
        {
            var lights = UI.VStack(4);
            foreach (var d in b.Lights)
                lights.Children.Add(UI.HStack(8,
                    UI.Text(d.Id, Font.Mono).Frame(width: 110),
                    UI.Text(string.Join(" · ", d.Members.Select(m => $"{m.Set} {(m.Address is { } a ? Patch.Where(m.Universe ?? 1, a) : "–")}")), Font.Caption)
                        .Foreground(d.Differs.Count == 0 ? Theme.Brush("TextFillColorSecondaryBrush") : Tint.Brush(Tint.Orange))));
            var key = b.Id;
            var header = UI.Text(string.Join(", ", b.Lights.Take(6).Select(l => l.Id)) + (b.Lights.Count > 6 ? ", …" : ""), Font.Caption).Secondary().Wrap();
            var expander = new Expander
            {
                Header = header, Content = lights, IsExpanded = _open.Contains(key),
                HorizontalAlignment = HorizontalAlignment.Stretch, HorizontalContentAlignment = HorizontalAlignment.Stretch,
            };
            expander.Expanding += (_, _) => _open.Add(key);
            expander.Collapsed += (_, _) => _open.Remove(key);
            list.Children.Add(UI.Card(UI.VStack(6,
                UI.HStack(8,
                    UI.Text(string.Join(" + ", b.Sets), Font.Headline),
                    UI.Text(L("{0} lights", b.Lights.Count)).Secondary(),
                    b.Differing > 0 ? UI.Text(L("{0} differ", b.Differing), Font.Caption).Foreground(Tint.Orange) : null,
                    UI.Spacer(),
                    UI.Button(L("Link All"), () => _ = Join(b)).Disabled(_busy)),
                Form.Row(L("Right values from"), UI.Segmented(b.Sets, _truth.GetValueOrDefault(key) ?? b.Sets[0], s => s, s => _truth[key] = s)),
                expander)));
        }
        _body.Content = UI.VStack(10, UI.Scroll(list).MaxHeight(420), error, busy);
    }

    async Task Reload()
    {
        try
        {
            if (!await _model.EnsureSetupService()) throw SetupAPIException.NotRunningError();
            _found = await _model.Api.Duplicates();
        }
        catch (Exception e) when (SetView.IsApiError(e)) { _error = e.Message; }
        Show();
    }

    async Task Join(Batch b)
    {
        _busy = true;
        Show();
        try
        {
            await _model.Api.Join(b.Lights.Select(l => l.Id).ToList(), b.Sets, _truth.GetValueOrDefault(b.Id) ?? b.Sets[0]);
            _model.ReloadSets();
            _error = null;
            await Reload();
        }
        catch (Exception e) when (SetView.IsApiError(e)) { _error = e.Message; }
        finally
        {
            _busy = false;
            Show();
        }
    }
}
