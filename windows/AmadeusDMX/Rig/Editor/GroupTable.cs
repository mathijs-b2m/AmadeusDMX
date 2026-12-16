// The groups the show plays the lights in (amadeus/rig/group_settings.py light_groups), as the rig is now in the
// editor, saved or not: each group, automatic or made by hand, why its lights are together, and its fixtures.
// Drag fixtures onto another group, onto New Group, or back to Automatic; every move is a change of the editor (undo,
// Save) through the fixtures' `group` field.
// The port of mac/Sources/AmadeusDMX/Rig/Editor/GroupTable.swift.
using Microsoft.UI.Input;
using Microsoft.UI.Xaml.Input;
using Microsoft.UI.Xaml.Media;
using Windows.ApplicationModel.DataTransfer;
using Windows.System;
using Windows.UI.Core;

namespace AmadeusDMX;

public sealed class GroupTable(AppModel model, RigEditorModel editor)
{
    static string Explanation => L("Automatic groups come from where the lights stand: heads in a row at one depth and height, up a tower, round a ring; other lights by kind. Drag fixtures to another group, or right-click one, to change them: an automatic group they join becomes a group by hand. Double-click a name to rename it. Click a group to see it on the stage.");

    const string NewKey = "+new", AutoKey = "+auto";

    readonly AppEditorHost _host = new(model);
    string? _renaming;                 // the group whose name is being typed
    IReadOnlyList<string> _dragging = [];  // what the chip being dragged carries
    RigDocument? _asked;               // the layout the groups were last asked for
    CancellationTokenSource? _wait;
    readonly Renaming _state = new();  // tells the table to build again when a name starts or stops being typed

    sealed class Renaming : Observable
    {
        public void Tell() => Changed(nameof(Renaming));
    }

    public FrameworkElement Build()
    {
        var body = EditorUI.Keyed([editor, _state], Key, Body);
        var root = new Border
        {
            Child = UI.Scroll(new Border { Child = body, Padding = new Thickness(12) }),
        };
        // the groups again after every change of the layout (a moment after the last one); not for the hover or the selection
        root.Bind(editor, [nameof(RigEditorModel.Version), nameof(RigEditorModel.Doc)], _ => Reload());
        root.Unloaded += (_, _) => { if (!root.IsLoaded) editor.Hover((string?)null); };
        return root;
    }

    async void Reload()
    {
        if (_asked is { } a && RigEditorModel.Same(editor.Doc, a)) return;
        _wait?.Cancel();
        var wait = _wait = new CancellationTokenSource();
        try { await Task.Delay(200, wait.Token); }
        catch (OperationCanceledException) { return; }
        _asked = editor.Doc.Clone();
        await editor.LoadGroups(_host);
    }

    /// What the table is made of: rebuilt when it changes (the selection only recolours the chips).
    string Key() => string.Join("\u001F", editor.SetName, editor.GroupsProblem, _renaming,
        string.Join("\u001E", editor.LightGroups.Select(g =>
            string.Join("\u001D", g.Name, g.Heads, g.Auto, g.How, g.Lead, g.Max, string.Join(",", g.Ids)))));

    UIElement Body()
    {
        var s = UI.VStack(10);
        if (editor.SetName.Length == 0)
            s.Children.Add(UI.Text(L("The rig alone: choose a set under “Showing” to see the groups its lights play in.")).Secondary().Wrap());
        else if (editor.LightGroups.Count == 0)
            s.Children.Add(UI.Text(editor.GroupsProblem ?? L("No lights are mounted on this rig yet.")).Secondary().Wrap());
        else
        {
            foreach (var g in editor.LightGroups) s.Children.Add(Card(g));
            var zones = new Grid { ColumnSpacing = 8 };
            zones.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            zones.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            var add = Zone(L("New Group"), "plus.rectangle.on.rectangle", NewKey, editor.NewGroup);
            var auto = Zone(L("Automatic"), "wand.and.stars", AutoKey, editor.Ungroup);
            Grid.SetColumn(auto, 1);
            zones.Children.Add(add);
            zones.Children.Add(auto);
            s.Children.Add(zones);
            if (editor.GroupsProblem is { } p) s.Children.Add(UI.Text(p, Font.Caption).Foreground(Tint.Red).Wrap());
        }
        s.Children.Add(UI.Text(Explanation, Font.Callout).Secondary().Wrap());
        return s;
    }

    // MARK: - a group

    UIElement Card(LightGroup g)
    {
        var header = UI.HStack(6);
        if (_renaming == g.Name)
        {
            var field = new TextBox { Text = g.Name, PlaceholderText = L("Name"), MinWidth = 120 };
            var done = false;
            void Commit(bool keep)
            {
                if (done) return;
                done = true;
                _renaming = null;
                if (keep) editor.RenameGroup(g, field.Text ?? "");
                Refresh();  // the name again, also when it didn't change
            }
            field.KeyDown += (_, e) =>
            {
                if (e.Key == VirtualKey.Enter) { e.Handled = true; Commit(true); }
                else if (e.Key == VirtualKey.Escape) { e.Handled = true; Commit(false); }
            };
            field.LostFocus += (_, _) => Commit(true);
            field.Loaded += (_, _) => { field.Focus(FocusState.Programmatic); field.SelectAll(); };
            header.Children.Add(field.Grow());
        }
        else
        {
            var name = UI.Text(g.Name, Font.Headline).Tooltip(L("Double-click to rename"));
            name.DoubleTapped += (_, e) => { e.Handled = true; StartRename(g); };
            header.Children.Add(name);
        }
        header.Children.Add(Badge(g.Auto));
        if (g.Lead) header.Children.Add(UI.Icon("star.fill", 13).Foreground(Tint.Yellow).Tooltip(L("The main character")));
        if (g.Max < 0.995)
            header.Children.Add(UI.Text(L("max {0}%", (int)Math.Round(g.Max * 100, MidpointRounding.AwayFromZero)), Font.Caption).Foreground(Tint.Orange)
                .Tooltip(L("Its maximum brightness (Groups, next to the Brightness Limiter)")));
        if (_renaming != g.Name) header.Children.Add(UI.Spacer());
        header.Children.Add(UI.Text(g.Ids.Count.ToString(System.Globalization.CultureInfo.CurrentCulture), Font.Caption).Secondary());
        var menu = UI.MenuButton(UI.Icon("ellipsis.circle", 14), () => UI.Menu(
            UI.Item(L("Select on Stage"), () => editor.Select(g.Ids)),
            UI.Item(L("Rename…"), () => StartRename(g)),
            UI.Separator(),
            g.Auto ? UI.Item(L("Keep as a Group by Hand"), () => editor.SetGroup(g.Ids, g.Name))
                   : UI.Item(L("Back to Automatic"), () => editor.Ungroup(g.Ids))));
        menu.Padding = new Thickness(6, 2, 6, 2);
        menu.Background = new SolidColorBrush(Microsoft.UI.Colors.Transparent);
        menu.BorderThickness = new Thickness(0);
        header.Children.Add(menu);

        var chips = UI.Flow(4, [.. g.Ids.Select(Chip)]);
        var content = UI.VStack(6, header, g.How.Length > 0 ? UI.Text(g.How, Font.Caption).Secondary().Wrap() : null, chips);
        content.Alignment = 0;
        var card = new Border { Child = content, Padding = new Thickness(10), CornerRadius = new CornerRadius(8), BorderThickness = new Thickness(2) };
        void Look(bool target)
        {
            card.Background = target ? Tint.Brush(Tint.Accent, 0.16) : Theme.Brush("SubtleFillColorSecondaryBrush");
            card.BorderBrush = target ? Tint.Brush(Tint.Accent) : new SolidColorBrush(Microsoft.UI.Colors.Transparent);
        }
        Look(false);
        card.Tapped += (_, _) => editor.Select(g.Ids);
        DropTarget(card, Look, L("Move to {0}", g.Name), ids => editor.Regroup(ids, g));
        return card;
    }

    static Border Badge(bool auto)
    {
        var text = UI.Text(auto ? L("Automatic") : L("By hand"), Font.Caption2).Bold();
        text.Foreground = auto ? Theme.Brush("TextFillColorSecondaryBrush") : Tint.Brush(Tint.Accent);
        return new Border
        {
            Child = text, Padding = new Thickness(6, 1, 6, 2), CornerRadius = new CornerRadius(9), VerticalAlignment = VerticalAlignment.Center,
            Background = auto ? Tint.Brush(Tint.Gray, 0.15) : Tint.Brush(Tint.Accent, 0.2),
        };
    }

    UIElement Chip(string id)
    {
        var key = editor.Doc.Fixtures.FirstOrDefault(f => f.Id == id)?.Key;
        var def = key is null ? null : editor.Definition(key);
        var what = def is null ? "" : $"{def.Manufacturer} {def.Model}";
        var text = UI.Text(id, Font.Callout).Lines(1);
        var chip = new Border { Child = text, Padding = new Thickness(7, 3, 7, 3), CornerRadius = new CornerRadius(11) }
            .Tooltip(what.Length == 0 ? id : L("{0}: {1}. Drag to another group; Ctrl-click to select more", id, what));
        chip.Bind(editor, nameof(RigEditorModel.SelectedFixtures), c =>
        {
            var selected = editor.SelectedFixtures.Contains(id);
            c.Background = selected ? Tint.Brush(Tint.Accent) : Tint.Brush(Tint.Gray, 0.16);
            text.Foreground = selected ? Tint.Brush(Tint.White) : Theme.Brush("TextFillColorPrimaryBrush");
        });
        chip.PointerEntered += (_, _) => editor.Hover(id);
        chip.PointerExited += (_, _) => editor.Hover((string?)null);
        chip.Tapped += (_, e) =>
        {
            e.Handled = true;  // the chip, not its group
            if (InputKeyboardSource.GetKeyStateForCurrentThread(VirtualKey.Control).HasFlag(CoreVirtualKeyStates.Down))
            {
                var picked = editor.SelectedFixtures.Order(StringComparer.Ordinal).ToList();
                if (picked.Remove(id)) editor.Select(picked);
                else editor.Select([id, .. picked]);
            }
            else editor.Select([id]);
        };
        chip.ContextFlyout = MoveMenu(id);
        chip.CanDrag = true;
        chip.DragStarting += (_, args) =>
        {
            _dragging = Drag(id);
            args.Data.SetText(string.Join("\n", _dragging));
            args.Data.RequestedOperation = DataPackageOperation.Move;
        };
        chip.DropCompleted += (_, _) => _dragging = [];
        return chip;
    }

    /// Right-click on a fixture: the same moves as dragging, for the fixture (or the selection it is part of).
    MenuFlyout MoveMenu(string id)
    {
        var flyout = new MenuFlyout();
        flyout.Opening += (_, _) =>  // built when opened: the groups and the selection as they are now
        {
            var ids = Drag(id).ToHashSet();
            var from = editor.LightGroups.FirstOrDefault(g => g.Ids.Contains(id));
            var to = editor.LightGroups.Where(g => g.Heads == from?.Heads && g.Name != from?.Name)
                .Select(g => (MenuFlyoutItemBase)UI.Item(g.Name, () => editor.Regroup(ids, g))).ToArray();
            var move = UI.SubMenu(ids.Count > 1 ? L("Move {0} Fixtures To", ids.Count) : L("Move To"), to);
            move.IsEnabled = to.Length > 0;
            var back = UI.Item(L("Back to Automatic"), () => editor.Ungroup(ids));
            back.IsEnabled = ids.Any(i => editor.Doc.Group(i) is not null);
            flyout.Items.Clear();
            foreach (var i in new MenuFlyoutItemBase[]
                     {
                         move, UI.Item(L("New Group"), () => editor.NewGroup(ids)), back, UI.Separator(),
                         UI.Item(L("Select on Stage"), () => editor.Select([.. ids.Order(StringComparer.Ordinal)])),
                     })
                flyout.Items.Add(i);
        };
        return flyout;
    }

    // MARK: - the drop zones under the groups

    FrameworkElement Zone(string title, string icon, string key, Action<IReadOnlyCollection<string>> drop)
    {
        var label = UI.Label(icon, title, Font.Callout).Secondary();
        label.HorizontalAlignment = HorizontalAlignment.Center;
        var dash = new Microsoft.UI.Xaml.Shapes.Rectangle
        {
            RadiusX = 8, RadiusY = 8, StrokeThickness = 1.5, StrokeDashArray = [3.3, 2.7], IsHitTestVisible = false,
        };
        var fill = new Border { CornerRadius = new CornerRadius(8) };
        var zone = new Grid { MinHeight = 44 }.Tooltip(key == NewKey ? L("Drop fixtures here to make a group of their own")
                                                                   : L("Drop fixtures here to let the show group them by where they stand"));
        zone.Children.Add(fill);
        zone.Children.Add(dash);
        zone.Children.Add(label);
        void Look(bool target)
        {
            fill.Background = target ? Tint.Brush(Tint.Accent, 0.16) : new SolidColorBrush(Microsoft.UI.Colors.Transparent);
            dash.Stroke = target ? Tint.Brush(Tint.Accent) : Tint.Brush(Tint.Gray, 0.4);
            label.Foreground(target ? Tint.Brush(Tint.Accent) : Theme.Brush("TextFillColorSecondaryBrush"));
        }
        Look(false);
        DropTarget(zone, Look, title, ids => { if (ids.Count > 0) drop(ids); });
        return zone;
    }

    /// Fixtures can be dropped on it: lit while a drag is over it, `drop` with this set's fixtures it carried.
    void DropTarget(FrameworkElement on, Action<bool> look, string caption, Action<IReadOnlyCollection<string>> drop)
    {
        on.AllowDrop = true;
        on.DragOver += (_, e) =>
        {
            if (!e.DataView.Contains(StandardDataFormats.Text)) return;
            e.Handled = true;
            e.AcceptedOperation = DataPackageOperation.Move;
            e.DragUIOverride.Caption = _dragging.Count > 1 ? $"{caption} ({L("{0} fixtures", _dragging.Count)})" : caption;
            e.DragUIOverride.IsGlyphVisible = false;
            look(true);
        };
        on.DragLeave += (_, _) => look(false);
        on.Drop += async (_, e) =>
        {
            look(false);
            if (!e.DataView.Contains(StandardDataFormats.Text)) return;
            e.Handled = true;
            var deferral = e.GetDeferral();
            try { drop(Ids(await e.DataView.GetTextAsync())); }
            finally { deferral.Complete(); }
        };
    }

    // MARK: - helpers

    /// What a chip carries: the whole selection when the chip is part of it, else the chip alone.
    IReadOnlyList<string> Drag(string id)
    {
        var picked = editor.SelectedFixtures;
        return picked.Contains(id) && picked.Count > 1 ? [.. picked.Order(StringComparer.Ordinal)] : [id];
    }

    /// The fixtures a drop carries (only this set's: text dragged in from elsewhere is no fixture).
    IReadOnlyCollection<string> Ids(string text)
    {
        var here = editor.Doc.Fixtures.Select(f => f.Id).ToHashSet();
        return text.Split('\n', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries).Where(here.Contains).ToHashSet();
    }

    void StartRename(LightGroup g)
    {
        _renaming = g.Name;
        Refresh();
    }

    /// The table built again now: a field to type in, or none.
    void Refresh() => _state.Tell();
}
