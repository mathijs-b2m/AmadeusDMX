// Rigs: the venues. A list of your rigs; the one picked is edited in 3D (trusses, towers, stage, zones). Sets are
// placed on a rig here, and only here: a set on a rig is a combination the show can run, and its fixtures are
// arranged on the rig in the same editor. With no set picked you edit the rig alone.
// The port of mac/Sources/AmadeusDMX/Rig/RigView.swift.
namespace AmadeusDMX;

public sealed class RigView(AppModel model)
{
    public FrameworkElement Build()
    {
        var list = new RigList(model).Build();
        var detail = new Grid { MinWidth = 600 };
        detail.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
        detail.RowDefinitions.Add(new RowDefinition { Height = new GridLength(1, GridUnitType.Star) });
        var bar = UI.Live(model, () => model.EditingRig.Length == 0 ? null : UI.VStack(0, new PlacementBar(model).Build(), UI.Divider()),
                          nameof(AppModel.EditingRig));
        // the editor for the rig (and the set on it) being edited: a new one when either changes (Swift's .id)
        var editor = UI.Live(model, Editor, nameof(AppModel.EditingRig), nameof(AppModel.EditingRigSet), nameof(AppModel.Workspace));
        Grid.SetRow(bar, 0);
        Grid.SetRow(editor, 1);
        detail.Children.Add(bar);
        detail.Children.Add(editor);

        var root = new Grid();
        root.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(230), MinWidth = 180, MaxWidth = 300 });
        root.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
        Grid.SetColumn(list, 0);
        Grid.SetColumn(detail, 1);
        root.Children.Add(list);
        root.Children.Add(detail);
        return root;
    }

    UIElement Editor()
    {
        if (model.Workspace is { } ws && model.EditingRig.Length > 0
            && RigEditorModel.Create(ws, model.EditingRig, model.EditingRigSet) is { } editor)
            return new RigEditorView(model, editor).Build();
        return UI.Unavailable("square.split.bottomrightquarter", L("No Rig Yet"), L("A rig is the venue: the stage and the trusses your fixtures hang on."),
                              UI.Button(L("New Rig…"), () => model.ShowNewRig = true).Prominent());
    }
}

/// Your rigs.
sealed class RigList(AppModel model)
{
    bool _quiet;
    List<(string Name, string Line, bool IsExample)> _shown = [];

    void Select(ListView l)
    {
        var quiet = _quiet;
        _quiet = true;
        l.SelectedItem = l.Items.OfType<ListViewItem>().FirstOrDefault(i => i.Tag is (string n, string _) && n == model.EditingRig);
        _quiet = quiet;
    }

    public FrameworkElement Build()
    {
        var list = new ListView { SelectionMode = ListViewSelectionMode.Single };
        list.SelectionChanged += (_, _) =>
        {
            if (_quiet) return;
            if (list.SelectedItem is ListViewItem { Tag: (string name, string _) }) model.EditingRig = name;  // it opens showing a set on it (AppModel.RigSetDefault)
            else Select(list);  // a section title isn't a rig
        };
        list.Bind(model, [nameof(AppModel.Rigs), nameof(AppModel.Sets), nameof(AppModel.EditingRig)], l =>
        {
            _quiet = true;
            try
            {
                // yours first, then the examples under their own title (as on the Sets page)
                var rows = model.Rigs.OrderBy(r => r.IsExample).Select(r => (r.Name, Line(r.Name), r.IsExample)).ToList();
                if (!rows.SequenceEqual(_shown))
                {
                    _shown = rows;
                    l.Items.Clear();
                    void Title(UIElement content) =>
                        l.Items.Add(new ListViewItem { Content = content, IsTabStop = false, Padding = new Thickness(12, 10, 12, 2) });
                    if (!rows.Any(r => !r.IsExample))
                        Title(UI.Text(L("None yet. Your venues go in rigs of your own: make one with New Rig…"), Font.Callout).Secondary().Wrap());
                    var titled = false;
                    foreach (var (name, line, example) in rows)
                    {
                        if (example && !titled)
                        {
                            titled = true;
                            Title(UI.VStack(1, UI.Text(L("Examples"), Font.Subheadline).Secondary().Bold(),
                                            UI.Text(L("Venues to look around in and try the show on."), Font.Caption).Secondary().Wrap()));
                        }
                        var text = UI.VStack(2, UI.Text(name, Font.Headline), UI.Text(line, Font.Caption).Secondary().Wrap(2));
                        text.Padding = new Thickness(0, 4, 0, 4);
                        l.Items.Add(new ListViewItem { Content = text, Tag = (name, line), ContextFlyout = ContextMenu(name) });
                    }
                }
                Select(l);
            }
            finally { _quiet = false; }
        });

        var header = UI.HStack(8, UI.Text(L("Your Rigs"), Font.Subheadline).Secondary().Bold(), UI.Spacer(),
                               UI.IconButton("plus", L("Make a new rig (Ctrl+Alt+N)"), () => model.ShowNewRig = true)).Padding(14, 10);
        // a real button, full width under the list: the first place you look for a new rig
        var add = UI.Button(L("New Rig…"), () => model.ShowNewRig = true, "plus").Prominent().Tooltip(L("Make a new rig: start from an empty room or a template (Ctrl+Alt+N)"));
        add.HorizontalAlignment = HorizontalAlignment.Stretch;
        add.Padding = new Thickness(10);
        // and one built from what a venue sends: its patch lists, rider and light plots
        var import = UI.Button(L("Import from Documents…"), () => model.ShowImport = true, "doc.badge.arrow.up")
            .Tooltip(L("Build a set and a rig from a venue's documents: MVR files, patch sheets, PDFs of patch lists, riders and light plots"));
        import.HorizontalAlignment = HorizontalAlignment.Stretch;
        import.Padding = new Thickness(10);
        var buttons = UI.VStack(8, add, import).Padding(10);

        var root = new Grid
        {
            Background = Theme.Brush("LayerFillColorDefaultBrush"), BorderBrush = Theme.Brush("DividerStrokeColorDefaultBrush"),
            BorderThickness = new Thickness(0, 0, 1, 0),
        };
        root.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
        root.RowDefinitions.Add(new RowDefinition { Height = new GridLength(1, GridUnitType.Star) });
        root.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
        Grid.SetRow(header, 0);
        Grid.SetRow(list, 1);
        Grid.SetRow(buttons, 2);
        root.Children.Add(header);
        root.Children.Add(list);
        root.Children.Add(buttons);
        return root;
    }

    string Line(string rig)
    {
        if (model.Rigs.FirstOrDefault(r => r.Name == rig) is not { } r) return "";
        var on = model.SetsOn(r.Name);
        return r.Summary + (on.Count == 0 ? "" : " · " + string.Join(", ", on));
    }

    // a copy of any rig, an example too: it lands under Your Rigs and opens
    MenuFlyout ContextMenu(string rig)
    {
        var menu = new MenuFlyout();
        menu.Opening += (_, _) =>
        {
            menu.Items.Clear();
            // what the rig's name menu in the editor has, but New Rig and Import
            var delete = UI.Item(L("Delete…"), () => Delete(rig, menu.XamlRoot), "trash");
            delete.IsEnabled = model.Rigs.Count > 1;
            MenuFlyoutItemBase[] items = [
                UI.Item(L("Duplicate"), () => Duplicate(rig, menu.XamlRoot), "plus.square.on.square"),
                UI.Item(L("Rename…"), () => Rename(rig, menu.XamlRoot), "pencil"),
                UI.Item(L("Show in File Explorer"), () => { if (model.Workspace?.RigURL(rig) is { } path) Dialogs.ShowInExplorer(path); }, "folder"),
                UI.Separator(),
                delete,
            ];
            foreach (var item in items)
            {
                item.IsEnabled &= !model.EngineRunning;
                menu.Items.Add(item);
            }
        };
        return menu;
    }

    async void Rename(string old, XamlRoot? root)
    {
        if (root is null) return;
        var field = new TextBox { Text = old, PlaceholderText = L("Name") };
        var d = new ContentDialog
        {
            XamlRoot = root, Title = L("Rename the Rig “{0}”", old), Content = field, PrimaryButtonText = L("Rename"),
            CloseButtonText = L("Cancel"), DefaultButton = ContentDialogButton.Primary,
        };
        if (await d.ShowAsync() != ContentDialogResult.Primary || field.Text == old) return;
        var (to, editing) = (field.Text, model.EditingRig == old);
        Run(root, async () =>
        {
            await model.Api.RenameRig(old, to);
            if (editing) model.EditingRig = to.ToLowerInvariant();
        });
    }

    async void Delete(string rig, XamlRoot? root)
    {
        if (await EditorUI.Confirm(root, L("Delete the rig “{0}”?", rig),
                L("Its trusses, zones and where every set hung on it are removed. Your sets (the fixtures) stay."), L("Delete")))
            Run(root, () => model.Api.DeleteRig(rig));
    }

    async void Run(XamlRoot? root, Func<Task> op)
    {
        if (!await model.EnsureSetupService())
        {
            await EditorUI.Alert(root, L("Couldn’t Change the Rig"), L("The engine's setup service did not start."));
            return;
        }
        try { await op(); }
        catch (Exception e) when (e is not OutOfMemoryException) { await EditorUI.Alert(root, L("Couldn’t Change the Rig"), e.Message); }
        model.ReloadSets();
    }

    async void Duplicate(string rig, XamlRoot? root)
    {
        var name = rig + "-copy";
        for (var i = 2; model.Rigs.Any(r => r.Name == name); i++) name = $"{rig}-copy{i}";
        if (!await model.EnsureSetupService())
        {
            await EditorUI.Alert(root, L("Couldn’t Duplicate the Rig"), L("The engine's setup service did not start."));
            return;
        }
        try
        {
            await model.Api.CreateRig(name, copyOf: rig);
            model.ReloadSets();
            model.EditingRig = name;
        }
        catch (Exception e) when (e is not OutOfMemoryException)
        {
            model.ReloadSets();
            await EditorUI.Alert(root, L("Couldn’t Duplicate the Rig"), e.Message);
        }
    }
}

/// The sets on this rig: which one's placement you edit, putting another set on it, taking one off.
sealed class PlacementBar(AppModel model)
{
    bool _busy;
    ContentControl? _host;

    public FrameworkElement Build()
    {
        _host = UI.Live(model, Bar, nameof(AppModel.EditingRig), nameof(AppModel.EditingRigSet), nameof(AppModel.Sets), nameof(AppModel.Rigs),
                        nameof(AppModel.EngineRunning));
        return _host;
    }

    void Rebuild()
    {
        if (_host is not null) _host.Content = Bar();
    }

    UIElement Bar()
    {
        var rig = model.EditingRig;
        var on = model.SetsOn(rig);
        var off = model.Sets.Select(s => s.Name).Where(s => !on.Contains(s)).ToList();
        var row = UI.HStack(10);
        if (on.Count == 0)
        {
            var place = UI.MenuButton(UI.Label("plus", L("Place a Set")), () => UI.Menu([.. off.Select(s => UI.Item(s, () => Place(s)))]))
                .Prominent().Tooltip(L("Put one of your sets on this rig, to hang its fixtures: a combination the show can run"));
            place.IsEnabled = !(off.Count == 0 || model.EngineRunning || _busy);
            row.Children.Add(UI.Text(L("No set on this rig yet")).Secondary());
            row.Children.Add(place);
        }
        else
        {
            // the sets on it, then (after a divider on the Mac) the rig alone, last
            List<string> choices = [.. on, ""];
            var picker = UI.Picker(choices, model.EditingRigSet, s => s.Length == 0 ? L("No set: the rig alone") : s, s => model.EditingRigSet = s)
                .Tooltip(L("Which of the sets on this rig you see and hang; or the rig alone (its trusses, no fixtures)"));
            var place = UI.MenuButton(UI.Label("plus", L("Place Another Set")), () => UI.Menu([.. off.Select(s => UI.Item(s, () => Place(s)))]))
                .Tooltip(off.Count == 0 ? L("Every set is on this rig already") : L("Put another of your sets on this rig: another combination the show can run"));
            place.IsEnabled = !(off.Count == 0 || model.EngineRunning || _busy);
            row.Children.Add(UI.Text(L("Showing")).Secondary());
            row.Children.Add(picker);
            row.Children.Add(place);
        }
        if (model.EditingRigSet.Length > 0)
            row.Children.Add(UI.Button(L("Take Off…"), TakeOff, "minus.circle").Disabled(model.EngineRunning || _busy)
                .Tooltip(L("Take this set off the rig: where its fixtures hang here is forgotten")));
        if (_busy) row.Children.Add(UI.Spinner());
        row.Children.Add(UI.Spacer());
        if (on.Count > 0) row.Children.Add(UI.Text(on.Count == 1 ? L("1 combination for the show") : L("{0} combinations for the show", on.Count), Font.Caption).Secondary());
        return row.Padding(14, 8);
    }

    async void Place(string set)
    {
        if (_host?.XamlRoot is not { } xr) return;
        var rig = model.EditingRig;
        var d = new ContentDialog
        {
            XamlRoot = xr, Title = L("Place “{0}” on {1}", set, rig),
            Content = UI.Text(L("Auto-mount hangs them the way a lighting tech would start; by hand they wait in front of the stage until you drag them onto the trusses.")).Wrap(),
            PrimaryButtonText = L("Auto-Mount the Fixtures"), SecondaryButtonText = L("Place Them by Hand"), CloseButtonText = L("Cancel"),
            DefaultButton = ContentDialogButton.Primary,
        };
        var r = await d.ShowAsync();
        if (r == ContentDialogResult.None) return;
        Run(() => model.PlaceSet(set, rig, r == ContentDialogResult.Primary));
    }

    async void TakeOff()
    {
        var (s, rig) = (model.EditingRigSet, model.EditingRig);
        if (await EditorUI.Confirm(_host?.XamlRoot, L("Take “{0}” off {1}?", s, rig),
                L("Where its fixtures hang on this rig is forgotten, and the show can no longer run this combination. The set and the rig stay."), L("Take Off")))
            Run(() => model.UnplaceSet(s, rig));
    }

    async void Run(Func<Task> op)
    {
        _busy = true;
        Rebuild();
        try { await op(); }
        catch (Exception e) when (e is not OutOfMemoryException) { await EditorUI.Alert(_host?.XamlRoot, L("Couldn’t Change the Rig"), e.Message); }
        _busy = false;
        Rebuild();
    }
}
