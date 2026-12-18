// The editor's inspector: with nothing selected, the set on this rig (what hangs where, and what still waits,
// in groups to drag onto the stage) and the venue; else the selected truss, fixture(s) or zone.
// The port of mac/Sources/AmadeusDMX/Rig/Editor/Inspectors.swift. Each panel is built once per shape (EditorUI.Keyed)
// and its controls follow the values.
using Microsoft.UI.Xaml.Media;
using Windows.ApplicationModel.DataTransfer;

namespace AmadeusDMX;

public sealed class EditorInspector(AppModel model, RigEditorModel editor)
{
    readonly AppEditorHost _host = new(model);
    readonly HashSet<string> _open = [];   // the model groups shown open

    public FrameworkElement Build()
    {
        var body = EditorUI.Keyed(editor, Key, Panel);
        var scroll = UI.Scroll(new Border { Child = body, Padding = new Thickness(14) });
        return new Border { Child = scroll, MinWidth = 300 };  // (the editor's right column draws its background and line)
    }

    Truss? TrussOf(PlacedFixture f) => f.Truss is { } t ? editor.Doc.Trusses.FirstOrDefault(x => x.Id == t) : null;

    /// What the panel is made of: rebuilt when it changes, else its controls follow on their own.
    string Key()
    {
        var d = editor.Doc;
        var ids = editor.SelectedFixtures;
        if (ids.Count > 1)
        {
            var fs = d.Fixtures.Where(f => ids.Contains(f.Id)).ToList();
            return string.Join("|", "multi", string.Join(",", ids.Order(StringComparer.Ordinal)),
                               fs.All(f => TrussOf(f) is { Vertical: false }), fs.All(f => TrussOf(f) is { Vertical: true }),
                               fs.All(f => TrussOf(f)?.IsLoop == true));
        }
        switch (editor.Selection)
        {
            case { Kind: EditorSelectionKind.Truss, Id: var id }:
                return d.Trusses.FirstOrDefault(t => t.Id == id) is { } t
                    ? string.Join("|", "truss", id, t.Vertical, t.IsRing, t.IsCarre, t.IsScaffold, t.IsCase, t.Arc, t.DiameterM, d.Fixtures.Count(f => f.Truss == id)) : "none";
            case { Kind: EditorSelectionKind.Fixture, Id: var id }:
                return d.Fixtures.FirstOrDefault(f => f.Id == id) is { } f
                    ? string.Join("|", "fixture", id, f.Truss, TrussOf(f)?.Vertical, TrussOf(f)?.IsLoop, TrussOf(f)?.IsScaffold, f.Waiting, f.Universe, f.Address, f.Mode) : "none";
            case { Kind: EditorSelectionKind.Zone, Id: var id }:
                return d.Zones.FirstOrDefault(z => z.Id == id) is { } z ? string.Join("|", "zone", id, z.Shape, z.Kind) : "none";
        }
        return string.Join("|", "overview", d.Set, editor.IsDirty, editor.Busy, d.Stage.Outdoor, d.HasScreen,
            string.Join(";", d.Fixtures.Select(f => $"{f.Id},{f.Key},{f.Waiting},{f.Truss},{f.Side},{f.Mount}")),
            string.Join(";", d.Trusses.Select(t => $"{t.Id},{t.LengthM},{t.ZM},{t.Vertical},{t.IsRing},{t.DiameterM},{t.Arc},{t.WidthM},{t.DepthM}")),
            string.Join(";", d.Zones.Select(z => $"{z.Id},{z.Name},{z.Kind},{z.Shape},{z.Enabled}")));
    }

    UIElement Panel()
    {
        var ids = editor.SelectedFixtures;
        if (ids.Count > 1) return new MultiFixtureInspector(editor, _host, ids).Build();
        var d = editor.Doc;
        switch (editor.Selection)
        {
            case { Kind: EditorSelectionKind.Truss, Id: var id }:
                return d.Trusses.FirstOrDefault(t => t.Id == id) is { } t ? new TrussInspector(editor, t.Id).Build() : Overview();
            case { Kind: EditorSelectionKind.Fixture, Id: var id }:
                return d.Fixtures.FirstOrDefault(f => f.Id == id) is { } f ? new FixtureInspector(model, editor, _host, f.Id).Build() : Overview();
            case { Kind: EditorSelectionKind.Zone, Id: var id }:
                return d.Zones.FirstOrDefault(z => z.Id == id) is { } z ? new ZoneInspector(editor, z.Id).Build() : Overview();
        }
        return Overview();
    }

    /// The rig's one main character (amadeus/rig/group_settings.py): the heads of one model, or a group named by hand.
    UIElement MainCharacter()
    {
        UIElement Body()
        {
            string Text(MainChoice c) => $"{c.Label} ({c.Ids.Count})";
            var items = new List<(string Id, string Label)> { ("", L("Nobody: every group alike")) };
            items.AddRange(editor.MainChoices.Where(c => c.Kind == "model").Select(c => (c.Id, L("Model: {0}", Text(c)))));
            items.AddRange(editor.MainChoices.Where(c => c.Kind != "model").Select(c => (c.Id, L("Group: {0}", Text(c)))));
            var picker = (ComboBox)UI.Picker(items.Select(i => i.Id).ToArray(), editor.MainCurrent,
                id => items.First(i => i.Id == id).Label, v => _ = editor.SetMain(_host, v));
            var rows = UI.VStack(8, UI.Row(L("Show built around"), picker));
            if (editor.MainChoices.FirstOrDefault(c => c.Id == editor.MainCurrent) is { } chosen)
                rows.Children.Add(UI.Link(L("Select These {0} on the Stage", chosen.Ids.Count), () => editor.Select(chosen.Ids.ToList())));
            return rows;
        }
        var body = EditorUI.Keyed(editor, () => editor.MainCurrent + "|" + string.Join(";", editor.MainChoices.Select(c => c.Id + c.Ids.Count)), Body);
        _ = editor.LoadMain(_host);
        return EditorUI.Section(L("Main Character"), [body],
            L("The heads the show is built around on this rig: the calm parts are theirs, they lead build-ups and grooves, carry the melody, and when one group takes the front in a drop it is them. Nothing else is dimmed for them: set how bright each group is with Groups in the toolbar. From the next track."));
    }

    UIElement Overview()
    {
        var d = editor.Doc;
        var fixtures = d.Fixtures;
        var waiting = d.WaitingCount;
        var sections = UI.VStack(18);
        UIElement? Unsaved() => editor.IsDirty ? UI.Label("circle.fill", L("Unsaved changes"), Font.Callout).Foreground(Tint.Orange) : null;
        if (editor.SetName.Length == 0)  // the rig alone
        {
            sections.Children.Add(EditorUI.Section(null,
                UI.HStack(8, UI.Icon("building.2").Secondary(),
                          UI.Text(L("The rig alone: its structure. Choose a set under “Showing” to arrange its fixtures here."), Font.Callout).Secondary().Wrap()),
                Unsaved()));
        }
        else
        {
            var head = UI.HStack(8, UI.Icon("light.overhead.right").Foreground(Tint.Accent), UI.Text(L("Set “{0}”", editor.SetName), Font.Headline), UI.Spacer(),
                                 UI.Link(L("Fixtures…"), () => { model.EditingSet = editor.SetName; model.Section = Section.Set; }).Font(Font.Caption));
            var rows = new List<UIElement?> { head };
            if (fixtures.Count > 0)
            {
                var bar = UI.Progress((double)(fixtures.Count - waiting) / fixtures.Count);
                bar.Foreground = new SolidColorBrush(waiting == 0 ? Tint.Green : Tint.Orange);
                rows.Add(bar);
                rows.Add(UI.Text(waiting == 0 ? L("All {0} fixtures hang on this rig.", fixtures.Count)
                                 : L("{0} of {1} mounted. {2} wait in front of the stage.", fixtures.Count - waiting, fixtures.Count, waiting), Font.Callout).Secondary().Wrap());
            }
            if (waiting > 0)
                rows.Add(UI.Button(L("Auto-Mount the {0} Waiting", waiting), () => _ = editor.AutoMount(_host), "wand.and.stars").Prominent()
                    .Disabled(editor.Busy).Align(HorizontalAlignment.Stretch));
            rows.Add(Unsaved());
            sections.Children.Add(EditorUI.Section(null, rows,
                fixtures.Count > 0 ? L("Drag a group or a fixture onto a truss in the stage: a group hangs in a row. Click a group to select it all.") : null));

            var groups = new List<UIElement?>();
            if (fixtures.Count == 0)
            {
                groups.Add(UI.Text(L("The set has no fixtures yet.")).Secondary());
                groups.Add(UI.Button(L("Add Fixtures to the Set…"), () => { model.EditingSet = editor.SetName; model.Section = Section.Set; }));
            }
            foreach (var g in fixtures.GroupBy(f => f.Key))  // in the set's order (GroupBy keeps the first appearance's)
                groups.Add(ModelGroupRow(g.Key, g.ToList()));
            sections.Children.Add(MainCharacter());
            sections.Children.Add(EditorUI.Section(L("Fixtures by Model"), groups));
        }

        sections.Children.Add(EditorUI.Section(L("Venue"),
            EditorUI.ValueSlider(editor, L("Stage width"), () => editor.Doc.Stage.WidthM, v => editor.UpdateStage(s => s.WidthM = v), 2, 30, 0.5),
            EditorUI.Toggle(editor, L("Outdoor"), () => editor.Doc.Stage.Outdoor, v => editor.UpdateStage(s => s.Outdoor = v),
                L("An open-air stage: no ceiling, so the director uses the sky far more (beams up into the night). Indoors the ceiling is kept clear.")),
            d.Stage.Outdoor ? null
                : EditorUI.ValueSlider(editor, L("Ceiling"), () => editor.Doc.Stage.CeilingM, v => editor.UpdateStage(s => s.CeilingM = v), 2.5, 20, 0.1),
            EditorUI.ValueSlider(editor, L("Room depth"), () => editor.Doc.Stage.RoomDepthM, v => editor.UpdateStage(s => s.RoomDepthM = v), 3, 60, 0.1)
                .Tooltip(L("From the stage's front edge to the far wall")),
            EditorUI.ValueSlider(editor, L("Behind the stage"), () => editor.RoomBack, v => editor.UpdateStage(L("Change Back Wall"), s => s.RoomBackM = v), 2, 40, 0.1)
                .Tooltip(L("From the stage's front edge back to the room's back wall. The room's whole length is this plus the room depth. Left alone, the wall stands 1.5 m behind the rig")),
            EditorUI.ValueSlider(editor, L("Room width"), () => editor.Doc.Stage.RoomWidth, v => editor.UpdateStage(L("Change Room Width"), s => s.RoomWidthM = v),
                () => editor.Doc.Width, () => Math.Max(80, editor.Doc.Width), 0.1)
                .Tooltip(L("The hall's width, wall to wall: beams end on its side walls and the haze fills it. The stage stands in its middle")),
            EditorUI.NumberField(editor, L("Stage height"), () => editor.Doc.Stage.DeckM, editor.SetDeck, 0, 3, 0.1,
                help: L("How high the stage stands above the hall floor: heights count from the hall floor, so the stage's grid is its height plus the height above the stage")),
            EditorUI.Toggle(editor, L("Stage on scaffold"), () => editor.Doc.Stage.DeckScaffold, v => editor.UpdateStage(s => s.DeckScaffold = v),
                    L("Open tube under the stage instead of a solid front"))
                .Bind(editor, nameof(RigEditorModel.Version), row => row.Visibility = editor.Doc.Stage.DeckM > 0 ? Visibility.Visible : Visibility.Collapsed),
            EditorUI.Toggle(editor, L("DJ on the floor"), () => editor.Doc.Stage.DjFloor, v => editor.UpdateStage(L("Change DJ Booth"), s => s.DjFloor = v),
                L("The DJ stands on the floor at a lower console, no riser (on a raised stage: on the stage). Only how it is drawn")),
            EditorUI.ValueSlider(editor, L("DJ from the stage front"), () => -(editor.Doc.Stage.DjYM ?? -1.3), v => editor.UpdateStage(L("Move DJ Booth"), s => s.DjYM = -v), 0, 8, 0.1)
                .Tooltip(L("How far behind the stage's front edge the front of the DJ's booth stands. Left alone, it follows the stage and the rig")),
            EditorUI.Toggle(editor, L("Beams towards a camera"), () => editor.Doc.Stage.CameraXM is not null, on => editor.UpdateStage(L("Change Camera"), s =>
                {
                    s.CameraXM = on ? s.WidthM / 2 : null; s.CameraYM = on ? s.RoomDepthM * 0.7 : null;
                    s.CameraZM = on ? 1.6 : null; s.CameraShare = null;
                }), L("For filming: most heads play towards the camera, wherever the show aims the rest")),
            EditorUI.ValueSlider(editor, L("Camera across"), () => editor.Doc.Stage.CameraXM ?? 0, v => editor.UpdateStage(L("Move Camera"), s => s.CameraXM = v), -10, 40, 0.1)
                .Bind(editor, nameof(RigEditorModel.Version), row => row.Visibility = editor.Doc.Stage.CameraXM is null ? Visibility.Collapsed : Visibility.Visible),
            EditorUI.ValueSlider(editor, L("Camera from the stage front"), () => editor.Doc.Stage.CameraYM ?? 0, v => editor.UpdateStage(L("Move Camera"), s => s.CameraYM = v), 0, 60, 0.1)
                .Bind(editor, nameof(RigEditorModel.Version), row => row.Visibility = editor.Doc.Stage.CameraXM is null ? Visibility.Collapsed : Visibility.Visible),
            EditorUI.ValueSlider(editor, L("Camera height"), () => editor.Doc.Stage.CameraZM ?? 1.6, v => editor.UpdateStage(L("Move Camera"), s => s.CameraZM = v), 0.2, 20, 0.1)
                .Bind(editor, nameof(RigEditorModel.Version), row => row.Visibility = editor.Doc.Stage.CameraXM is null ? Visibility.Collapsed : Visibility.Visible),
            EditorUI.ValueSlider(editor, L("Heads on the camera"), () => (editor.Doc.Stage.CameraShare ?? 0.7) * 100, v => editor.UpdateStage(L("Change Camera"), s => s.CameraShare = v / 100), 10, 100, 5, "%")
                .Bind(editor, nameof(RigEditorModel.Version), row => row.Visibility = editor.Doc.Stage.CameraXM is null ? Visibility.Collapsed : Visibility.Visible),
            EditorUI.Toggle(editor, L("LED wall behind the DJ"), () => editor.Doc.HasScreen, editor.SetScreen),
            d.HasScreen ? ScreenPixelsRow.Build(editor) : null,
            d.Stage.Outdoor ? null
                : EditorUI.Toggle(editor, L("Beams stay off the ceiling"), () => editor.Doc.Stage.CeilingGuard, v => editor.UpdateStage(s => s.CeilingGuard = v),
                    L("Moving heads only go up so far that their beam reaches the ceiling at least the room's depth away")),
            EditorUI.Toggle(editor, L("Beams never shine back at the DJ"), () => editor.Doc.Stage.BackGuard, v => editor.UpdateStage(s => s.BackGuard = v),
                L("Moving heads never swing back past the rig towards the stage (pointing steeply down is fine)"))));

        var trusses = new List<UIElement?>();
        if (d.Trusses.Count == 0)
            trusses.Add(UI.Text(L("No trusses: fixtures stand on the floor. Add one with Truss; fixtures snap onto it.")).Secondary().Wrap());
        foreach (var t in d.Trusses)
        {
            var id = t.Id;
            trusses.Add(ListRow(t.Vertical ? "building.columns" : t.IsRing ? EditorUI.Symbol("circle") : t.IsCarre ? "square" : t.IsScaffold ? "squareshape.split.3x3" : t.IsCase ? "shippingbox" : "square.split.bottomrightquarter", null, t.Id,
                L("{0} · {1} fixtures", t.IsRing ? TrussInspector.RingName(t) : t.IsCarre ? TrussInspector.CarreName(t) : t.IsScaffold ? TrussInspector.ScaffoldName(t) : t.IsCase ? TrussInspector.CaseName(t) : L("{0} m", Strings.Number(t.LengthM, "0.###")),
                  fixtures.Count(f => f.Truss == t.Id)),
                () => editor.Selection = EditorSelection.Truss(id)));
        }
        sections.Children.Add(EditorUI.Section(L("Trusses"), trusses));

        var zones = new List<UIElement?>();
        if (d.Zones.Count == 0)
            zones.Add(UI.Text(L("No zones. Use Zone to keep beams off walls and the set, or lasers out of the audience.")).Secondary().Wrap());
        foreach (var z in d.Zones)
        {
            var id = z.Id;
            zones.Add(ListRow(ZoneInspector.SymbolOf(z), ZoneInspector.ColorOf(z), z.Name, ZoneInspector.KindName(z.Kind),
                              () => editor.Selection = EditorSelection.Zone(id)).Opacity(z.Enabled ? 1 : 0.5));
        }
        sections.Children.Add(EditorUI.Section(L("Zones"), zones));
        return sections;
    }

    static FrameworkElement ListRow(string symbol, Windows.UI.Color? color, string title, string detail, Action tap)
    {
        var icon = UI.Icon(EditorUI.Symbol(symbol));
        if (color is { } c) icon.Foreground(c);
        var row = UI.HStack(8, icon, UI.Text(title), UI.Spacer(), UI.Text(detail, Font.Caption).Secondary());
        var b = new Button
        {
            Content = row, HorizontalAlignment = HorizontalAlignment.Stretch, HorizontalContentAlignment = HorizontalAlignment.Stretch,
            Background = new SolidColorBrush(Microsoft.UI.Colors.Transparent), BorderThickness = new Thickness(0), Padding = new Thickness(4, 3, 4, 3),
        };
        b.Click += (_, _) => tap();
        return b;
    }

    /// One model of the set: how many, mounted or waiting; drag it (the waiting ones, else all) onto the stage.
    FrameworkElement ModelGroupRow(string key, List<PlacedFixture> fixtures)
    {
        var def = editor.Definition(key);
        var waiting = fixtures.Where(f => f.Waiting).ToList();
        var dragIDs = (waiting.Count == 0 ? fixtures : waiting).Select(f => f.Id).ToList();
        var ids = fixtures.Select(f => f.Id).ToList();

        var header = UI.HStack(8,
            UI.Icon(EditorUI.FixtureSymbol(def?.IconLook)).Foreground(Tint.Accent).Frame(width: 20),
            UI.VStack(1,
                UI.Text(L("{0}× {1}", fixtures.Count, def?.Name ?? key)).Lines(1),
                UI.Text(waiting.Count == 0 ? L("all mounted") : L("{0} waiting", waiting.Count), Font.Caption)
                    .Foreground(waiting.Count == 0 ? Theme.Brush("TextFillColorSecondaryBrush") : new SolidColorBrush(Tint.Orange))),
            UI.Spacer(),
            UI.Icon("hand.draw").Secondary().Tooltip(L("Drag onto a truss: they hang in a row")));
        header.Background = new SolidColorBrush(Microsoft.UI.Colors.Transparent);  // the whole row takes the pointer
        Draggable(header, RigEditorModel.Payload(dragIDs));
        header.Tapped += (_, e) => { editor.Select(ids); e.Handled = true; };

        var list = UI.VStack(4);
        foreach (var f in fixtures)
        {
            var id = f.Id;
            var status = f.Waiting ? L("waiting") : f.Truss is { } t ? $"{t} · {(f.Side is { } side ? FixtureInspector.SideName(side).ToLowerInvariant() : "")}" : FixtureInspector.MountName(f.Mount);
            var row = UI.HStack(8, UI.Icon("line.3.horizontal", 12).Secondary(), UI.Text(f.Id, Font.Mono), UI.Spacer(),
                UI.Text(status, Font.Caption).Foreground(f.Waiting ? new SolidColorBrush(Tint.Orange) : Theme.Brush("TextFillColorSecondaryBrush")));
            row.Background = new SolidColorBrush(Microsoft.UI.Colors.Transparent);
            row.Tapped += (_, _) => editor.Select([id]);
            Draggable(row, RigEditorModel.Payload([id]));
            list.Children.Add(row);
        }
        var expander = new Expander
        {
            Header = header, Content = list, IsExpanded = _open.Contains(key),
            HorizontalAlignment = HorizontalAlignment.Stretch, HorizontalContentAlignment = HorizontalAlignment.Stretch,
        };
        expander.Expanding += (_, _) => _open.Add(key);
        expander.Collapsed += (_, _) => _open.Remove(key);
        return expander;
    }

    /// The element can be dragged onto the stage, carrying the fixtures' ids as text.
    static void Draggable(UIElement e, string payload)
    {
        e.CanDrag = true;
        e.DragStarting += (_, args) =>
        {
            args.Data.SetText(payload);
            args.Data.RequestedOperation = DataPackageOperation.Move;
        };
    }
}

/// Several fixtures selected: what they have in common, and what can be done to all of them.
public sealed class MultiFixtureInspector(RigEditorModel editor, IRigEditorHost host, IReadOnlySet<string> ids)
{
    public FrameworkElement Build()
    {
        var d = editor.Doc;
        var fixtures = d.Fixtures.Where(f => ids.Contains(f.Id)).ToList();
        var models = fixtures.Select(f => f.Key).Distinct().ToList();
        Truss? Of(PlacedFixture f) => f.Truss is { } t ? d.Trusses.FirstOrDefault(x => x.Id == t) : null;
        var onBoxTruss = fixtures.All(f => Of(f) is { Vertical: false });
        var onTower = fixtures.All(f => Of(f) is { Vertical: true });
        var s = UI.VStack(18);
        s.Children.Add(EditorUI.Section(null, [
            UI.HStack(10, UI.Icon("square.stack.3d.up", 22).Foreground(Tint.Accent),
                      UI.VStack(2, UI.Text(L("{0} Fixtures", fixtures.Count), Font.Headline),
                                UI.Text(models.Count == 1 ? editor.Definition(models[0])?.Name ?? models[0] : L("{0} models", models.Count), Font.Caption).Secondary())),
            UI.Text(string.Join(", ", fixtures.Select(f => f.Id).Order(StringComparer.Ordinal)), Font.MonoCaption).Secondary().Wrap(),
        ], L("Drag one of them in the stage and the others come along: onto a truss they hang in a row.")));

        // the side they share ("" when they differ: none lit)
        string Shared(string fallback)
        {
            var now = editor.Doc.Fixtures.Where(f => ids.Contains(f.Id)).ToList();
            var sides = now.Select(f => f.Side).OfType<string>().Distinct().ToList();
            return sides.Count == 1 ? now.FirstOrDefault()?.Side ?? fallback : "";
        }
        if (onBoxTruss)
        {
            var onRing = fixtures.All(f => Of(f)?.IsLoop == true);
            s.Children.Add(EditorUI.Section(L("Position on the Truss"),
                EditorUI.Segmented(editor, ["under", "front", "top", "back"], () => Shared("under"),
                    v => v switch { "under" => L("Under"), "front" => onRing ? L("Outside") : L("Front"), "top" => L("Top"), _ => onRing ? L("Inside") : L("Back") },
                    v => editor.SetSide(ids, v))));
        }
        else if (onTower)
        {
            s.Children.Add(EditorUI.Section(L("Position on the Tower"),
                EditorUI.Segmented(editor, ["front", "left", "right", "back", "top"], () => Shared("front"),
                    FixtureInspector.SideName, v => editor.SetSide(ids, v))));
        }
        var lights = fixtures.Where(f => !f.Waiting && DjSpotSection.Can(editor.Definition(f.Key))).Select(f => f.Id).ToList();
        if (lights.Count > 0) s.Children.Add(DjSpotSection.Build(editor, lights));
        var heads = fixtures.Where(f => !f.Waiting && editor.Definition(f.Key)?.IsMoving == true && !editor.Doc.DjSpot(f.Id)).Select(f => f.Id).ToList();
        if (heads.Count > 0) s.Children.Add(HeadGroupSection.Build(editor, heads));
        var bars = fixtures.Where(f => !f.Waiting && editor.Definition(f.Key)?.Kind == "moving_bar").Select(f => f.Id).ToList();
        if (bars.Count > 0) s.Children.Add(BarRowSection.Build(editor, bars));
        s.Children.Add(EditorUI.Section(null,
            UI.Button(L("Auto-Mount These"), () => _ = editor.AutoMount(host, ids.ToList()), "wand.and.stars"),
            UI.Button(L("Rotate 90°"), () => editor.RotateSelection(90), "rotate.right"),
            UI.Button(L("Unmount (Back to Waiting)"), () => editor.Unmount(ids), "arrow.down.to.line")));
        return s;
    }
}

/// The head group of the selected moving heads (amadeus/rig/groups.py): Automatic groups them by where they
/// stand (one row per depth and height, a tower, a ring); a name puts them in a group of their own.
public static class HeadGroupSection
{
    static string Automatic => L("Automatic");

    public static FrameworkElement Build(RigEditorModel editor, IReadOnlyCollection<string> ids)
    {
        string? Current()  // the group they share (blank: automatic); null when they differ
        {
            var names = ids.Select(i => editor.Doc.Group(i) ?? "").Distinct().ToList();
            return names.Count == 1 ? names[0] : null;
        }
        var box = new ComboBox { IsEditable = true, MinWidth = 160 };
        box.Tooltip(L("Type a name for a group of its own, or pick one already on this rig, or Automatic"));
        var following = false;
        void Follow()
        {
            following = true;
            try
            {
                box.Items.Clear();
                box.Items.Add(Automatic);
                foreach (var g in editor.Doc.GroupNames) box.Items.Add(g);
                var now = Current();
                box.PlaceholderText = now is null ? L("Mixed") : Automatic;
                box.SelectedItem = now is { Length: > 0 } ? now : now is null ? null : Automatic;
                box.Text = now is { Length: > 0 } ? now : now is null ? "" : Automatic;
            }
            finally { following = false; }
        }
        void Set(string? name) => editor.SetGroup(ids, name is null || name.Trim() == Automatic ? null : name);
        box.SelectionChanged += (_, _) => { if (!following && box.SelectedItem is string s) Set(s); };
        box.TextSubmitted += (_, e) => { e.Handled = true; if (!following) Set(e.Text); };
        // a name typed without Enter is kept too, when the box is left (picking another fixture leaves it)
        box.LostFocus += (_, _) =>
        {
            if (following) return;
            var typed = (box.Text ?? "").Trim();
            var now = Current();
            var shown = now is { Length: > 0 } ? now : Automatic;
            if (typed == shown || (now is null && typed.Length == 0)) return;
            Set(typed.Length == 0 ? null : typed);
        };
        var count = UI.Text("", Font.Caption).Secondary();
        var rows = UI.VStack(10, UI.Row(L("Group"), box), count).Bind(editor, [nameof(RigEditorModel.Version)], _ =>
        {
            if (box.FocusState == FocusState.Unfocused) Follow();
            var now = Current();
            var n = now is { Length: > 0 } ? editor.Doc.Fixtures.Count(f => !f.Waiting && editor.Doc.Group(f.Id) == now) : 0;
            count.Text = n > 0 ? L("{0} heads in “{1}”", n, now) : "";
            count.Visibility = n > 0 ? Visibility.Visible : Visibility.Collapsed;
        });
        Follow();
        return EditorUI.Section(L("Head Group"), [rows],
            L("The show plays a group as one line: fans, waves and chases run through it, and the groups answer each other. Automatic groups heads by where they stand: a row at one depth and height, a tower, a ring. Type a name to group heads that don't stand in a line, such as a scattered floor."));
    }
}

/// The selected lights as DJ spots (amadeus/engine/djspot.py): they light the DJ all night and play in no look. Kept
/// on the rig: the same light lights the DJ in one venue and plays in the show in another.
public static class DjSpotSection
{
    /// A light that can light the DJ: a head, a par, a bar, a blinder (not a laser, a strobe or smoke).
    public static bool Can(FixtureDefinition? def) =>
        def is not null && def.ElementKind is FixtureKind.Head or FixtureKind.Par or FixtureKind.Blinder;

    public static FrameworkElement Build(RigEditorModel editor, IReadOnlyCollection<string> ids)
    {
        int On() => ids.Count(editor.Doc.DjSpot);
        var toggle = UI.Toggle(ids.Count == 1 ? L("Lights the DJ") : L("Light the DJ"), On() == ids.Count, on => editor.SetDjSpot(ids, on))
            .Tooltip(L("A DJ spot takes no part in the show: it lights the DJ all night, with just enough light"));
        var some = UI.Text("", Font.Caption).Secondary();
        var rows = UI.VStack(10, toggle, some).Bind(editor, [nameof(RigEditorModel.Version)], _ =>
        {
            var n = On();
            toggle.SetOn(n == ids.Count);
            some.Text = n > 0 && n < ids.Count ? L("{0} of the {1} light the DJ.", n, ids.Count) : "";
            some.Visibility = some.Text.Length > 0 ? Visibility.Visible : Visibility.Collapsed;
        });
        return EditorUI.Section(L("DJ Spot"), [rows],
            L("A DJ spot lights the DJ all night, through blackouts, strobes and between tracks, in a soft warm white. Amadeus works out how much light it gives from how strong it is, how far it is from the DJ and how bright the stage is around them. A moving head aims at the DJ and zooms to frame them."));
    }
}

/// Where the row of the selected tilting bars points (amadeus/engine/barrow.py). The show plays the bars standing
/// side by side as one row, so the choice goes to the whole row.
public static class BarRowSection
{
    public static FrameworkElement Build(RigEditorModel editor, IReadOnlyCollection<string> ids)
    {
        string Current()  // what the row's bars share ("" automatic); "mixed" when they differ
        {
            var aims = editor.Doc.BarRow(ids).Select(i => editor.Doc.BarAim(i) ?? "").Distinct().ToList();
            return aims.Count == 1 ? aims[0] : "mixed";
        }
        var picker = (ComboBox)UI.Picker(new[] { "", "audience", "up" }, Current(), a => a switch
        {
            "" => L("Automatic"),
            "audience" => L("Into the room"),
            _ => L("Up over the stage"),
        }, a => editor.SetBarAim(ids, a))
            .Tooltip(L("Where this row of bars plays. Automatic: into the room when the DJ stands on the floor behind it, else up"));
        var count = UI.Text("", Font.Caption).Secondary();
        var rows = UI.VStack(10, UI.Row(L("Points"), picker), count).Bind(editor, [nameof(RigEditorModel.Version)], _ =>
        {
            var now = Current();
            if (now != "mixed") picker.Select(now);
            count.Text = L("{0} bars in the row", editor.Doc.BarRow(ids).Count);
        });
        return EditorUI.Section(L("Row of Bars"), [rows],
            L("Tilting bars side by side are one row to the show: tilt figures bar by bar, and the kick as one line of light along all their cells. Into the room: low over the floor towards the audience, where haze shows every beam. Up over the stage: atmosphere above and towards the performers."));
    }
}

public sealed class TrussInspector(RigEditorModel editor, string id)
{
    internal static string Metres(double v) => L("{0:0.00} m", v);

    /// "16 × 9 m".
    public static string ScaffoldName(Truss t) => L("{0} × {1} m", N(t.LengthM), N(t.ZM));

    /// "3 × 3 m".
    public static string CarreName(Truss t) => L("{0} × {1} m", N(t.CarreWidth), N(t.CarreDepth));

    /// "1 × 0.6 m, lid at 0.7 m".
    public static string CaseName(Truss t) =>
        L("{0} × {1} m, lid at {2} m", N(t.LengthM), N(t.CaseDepth), Strings.Number(t.ZM, "0.##"));

    /// A measure as shown, to the millimetre at most.
    static string N(double v) => Strings.Number(v, "0.###");

    /// "Ø 4 m circle" / "Ø 6 m half circle".
    public static string RingName(Truss t)
    {
        var d = N(t.DiameterM ?? 4);
        return t.IsFullRing ? L("Ø {0} m circle", d) : t.Arc == 180 ? L("Ø {0} m half circle", d) : L("Ø {0} m, {1}° arc", d, (int)t.Arc);
    }

    /// "Takes 60 kg, goes 1.2 to 2.65 m high": a light stand's limits as the maker gives them.
    public static string StandLimits(Truss t)
    {
        var parts = new List<string>();
        if (t.MaxKg is { } kg) parts.Add(L("takes {0} kg", N(kg)));
        if (t.MaxHeightM is { } top)
            parts.Add(t.MinHeightM is { } bottom ? L("goes {0} to {1} m high", N(bottom), N(top)) : L("goes up to {0} m", N(top)));
        var s = string.Join(", ", parts);
        return (s.Length == 0 ? s : char.ToUpperInvariant(s[0]) + s[1..]) + ".";
    }

    Truss T => editor.Doc.Trusses.FirstOrDefault(t => t.Id == id) ?? new Truss(id, 1, 0, 0, 0);

    public FrameworkElement Build()
    {
        var truss = T;
        var s = UI.VStack(18);
        static string Kind(Truss t) => t.Vertical ? L("Tower, box truss 30 cm") : t.IsRing ? L("Round truss, {0}", RingName(t))
            : t.IsCarre ? L("Carré {0}, on four legs", CarreName(t))
            : t.IsScaffold ? L("Scaffold {0}, {1} bays, {2} lifts", ScaffoldName(t), t.ScaffoldBays, t.ScaffoldLifts)
            : t.IsCase ? L("Flight case {0}", CaseName(t))
            : t.Type == "tbar" ? L("T-bar stand, on one tripod") : t.IsStand ? L("Light bridge, on two tripods")
            : L("Box truss (quatro), 30 cm");
        s.Children.Add(EditorUI.Section(null,
            UI.HStack(10, UI.Icon(truss.Vertical ? "building.columns" : truss.IsRing ? EditorUI.Symbol("circle") : truss.IsCarre ? "square"
                                  : truss.IsScaffold ? "squareshape.split.3x3"
                                  : truss.IsStand ? "lamp.floor" : truss.IsCase ? "shippingbox" : "square.split.bottomrightquarter", 22)
                              .Foreground(Tint.Accent),
                      UI.VStack(2, UI.Text(truss.Id, Font.Headline),
                                UI.Text(Kind(truss), Font.Caption).Secondary().Bind(editor, nameof(RigEditorModel.Version), k => k.Text = Kind(T)))),
            truss.IsStand && (truss.MaxKg is not null || truss.MaxHeightM is not null)
                ? UI.Text(StandLimits(truss), Font.Caption).Secondary().Wrap() : null,
            truss.IsRing ? UI.Text(L("Heads on a ring play it as a circle: crowns of beams out of it, cones, twisters, waves running round."), Font.Caption)
                .Secondary().Wrap() : null,
            truss.IsScaffold ? UI.Text(L("A wall of tube, standing on the floor. Drag fixtures up and down it: they clamp to its ledgers, and the LED wall hangs on its front."), Font.Caption)
                .Secondary().Wrap() : null,
            truss.IsCase ? UI.Text(L("A road case on the floor as a riser: one or two fixtures stand on its lid, one in the middle or two side by side."), Font.Caption)
                .Secondary().Wrap() : null,
            truss.IsCarre ? UI.Text(L("A square of truss standing on its own legs. Heads on it play it like a ring: crowns of beams out of it, cones, twisters, waves running round."), Font.Caption)
                .Secondary().Wrap() : null));

        var size = new List<UIElement?>();
        if (truss.IsRing)
        {
            var diameters = Truss.RingDiameters.Append(truss.DiameterM ?? 4).Distinct().Order().ToList();
            size.Add(EditorUI.Picker(editor, L("Diameter"), diameters, () => T.DiameterM ?? 4, dm => L("Ø {0} m", N(dm)),
                dm => editor.UpdateTruss(id, L("Change Diameter"), t => t.DiameterM = dm)));
            size.Add(EditorUI.Stepper(editor, () => L("Round the arc {0}", Metres(T.LengthM)),
                () => editor.UpdateTruss(id, L("Change Diameter"), t => t.DiameterM = Math.Max(1, (t.DiameterM ?? 4) - 0.5)),
                () => editor.UpdateTruss(id, L("Change Diameter"), t => t.DiameterM = Math.Min(20, (t.DiameterM ?? 4) + 0.5))));
            var arcs = new List<double> { 360, 180 };
            if (!Truss.RingArcs.Contains(truss.Arc)) arcs.Add(truss.Arc);
            size.Add(EditorUI.Segmented(editor, arcs, () => T.Arc, a => a == 360 ? L("Full circle") : a == 180 ? L("Half circle") : $"{(int)a}°",
                a => editor.UpdateTruss(id, a >= 359.5 ? L("Make Full Circle") : L("Make Half Circle"), t => t.ArcDeg = a)));
        }
        else if (truss.IsCarre)
        {
            size.Add(EditorUI.Stepper(editor, () => L("Width {0}", Metres(T.CarreWidth)),
                () => editor.UpdateTruss(id, L("Change Width"), t => t.WidthM = Math.Max(1, t.CarreWidth - 0.5)),
                () => editor.UpdateTruss(id, L("Change Width"), t => t.WidthM = Math.Min(20, t.CarreWidth + 0.5))));
            size.Add(EditorUI.Stepper(editor, () => L("Depth {0}", Metres(T.CarreDepth)),
                () => editor.UpdateTruss(id, L("Change Depth"), t => t.DepthM = Math.Max(1, t.CarreDepth - 0.5)),
                () => editor.UpdateTruss(id, L("Change Depth"), t => t.DepthM = Math.Min(20, t.CarreDepth + 0.5))));
        }
        else if (truss.IsScaffold)
        {
            size.Add(EditorUI.Stepper(editor, () => L("Width {0}", Metres(T.LengthM)),
                () => editor.UpdateTruss(id, t => t.LengthM = Math.Max(2, t.LengthM - 0.5)),
                () => editor.UpdateTruss(id, t => t.LengthM = Math.Min(60, t.LengthM + 0.5))));
            size.Add(EditorUI.Stepper(editor, () => L("Height {0}", Metres(T.ZM)),
                () => editor.UpdateTruss(id, t => t.ZM = Math.Max(2, t.ZM - 0.5)),
                () => editor.UpdateTruss(id, t => t.ZM = Math.Min(30, t.ZM + 0.5))));
            size.Add(EditorUI.Stepper(editor, () => L("Depth {0}", Metres(T.ScaffoldDepth)),
                () => editor.UpdateTruss(id, L("Change Depth"), t => t.DepthM = Math.Max(0.5, t.ScaffoldDepth - 0.25)),
                () => editor.UpdateTruss(id, L("Change Depth"), t => t.DepthM = Math.Min(3, t.ScaffoldDepth + 0.25))));
            size.Add(EditorUI.Stepper(editor, () => L("Bay {0}", Metres(T.BayM ?? 2.5)),
                () => editor.UpdateTruss(id, L("Change Bays"), t => t.BayM = Math.Max(1, (t.BayM ?? 2.5) - 0.25)),
                () => editor.UpdateTruss(id, L("Change Bays"), t => t.BayM = Math.Min(4, (t.BayM ?? 2.5) + 0.25))));
            size.Add(EditorUI.Stepper(editor, () => L("Lift {0}", Metres(T.LiftM ?? 1)),
                () => editor.UpdateTruss(id, L("Change Lifts"), t => t.LiftM = Math.Max(0.5, (t.LiftM ?? 1) - 0.25)),
                () => editor.UpdateTruss(id, L("Change Lifts"), t => t.LiftM = Math.Min(3, (t.LiftM ?? 1) + 0.25))));
        }
        else if (truss.IsCase)
        {
            size.Add(EditorUI.Stepper(editor, () => L("Length {0}", Metres(T.LengthM)),
                () => editor.UpdateTruss(id, t => t.LengthM = Math.Max(0.4, Math.Round((t.LengthM - 0.1) * 10) / 10)),
                () => editor.UpdateTruss(id, t => t.LengthM = Math.Min(2.5, Math.Round((t.LengthM + 0.1) * 10) / 10))));
            size.Add(EditorUI.Stepper(editor, () => L("Depth {0}", Metres(T.CaseDepth)),
                () => editor.UpdateTruss(id, L("Change Depth"), t => t.DepthM = Math.Max(0.3, Math.Round((t.CaseDepth - 0.1) * 10) / 10)),
                () => editor.UpdateTruss(id, L("Change Depth"), t => t.DepthM = Math.Min(1.5, Math.Round((t.CaseDepth + 0.1) * 10) / 10))));
        }
        else
        {
            size.Add(EditorUI.Stepper(editor, () => L("Length {0}", Metres(T.LengthM)),
                () => editor.UpdateTruss(id, t => t.LengthM = Math.Max(0.5, t.LengthM - 0.5)),
                () => editor.UpdateTruss(id, t => t.LengthM = Math.Min(20, t.LengthM + 0.5))));
        }
        size.Add(EditorUI.ValueSlider(editor, L("Across (x)"), () => T.XM, v => editor.UpdateTruss(id, t => t.XM = v), () => -6, () => editor.Doc.Width + 6, 0.25));
        size.Add(EditorUI.ValueSlider(editor, L("Depth (y)"), () => T.YM, v => editor.UpdateTruss(id, t => t.YM = v), -14, 4, 0.25));
        if (!truss.Vertical)
        {
            if (!truss.IsScaffold)
                size.Add(truss.IsCase
                    ? EditorUI.ValueSlider(editor, L("Lid height"), () => T.ZM, v => editor.UpdateTruss(id, t => t.ZM = v), 0.3, 1.8, 0.05)
                    : truss.IsStand
                    ? EditorUI.ValueSlider(editor, L("Height"), () => T.ZM, v => editor.UpdateTruss(id, t => t.ZM = v),
                                           () => T.MinHeightM ?? 1, () => Math.Max((T.MinHeightM ?? 1) + 0.1, T.MaxHeightM ?? 4), 0.05)
                    : EditorUI.ValueSlider(editor, L("Height"), () => T.ZM, v => editor.UpdateTruss(id, t => t.ZM = v),
                                           () => 0.5, () => Math.Max(2, editor.Doc.Stage.CeilingM), 0.1));
            size.Add(EditorUI.ValueSlider(editor, L("Rotation"), () => T.RotDeg, v => editor.UpdateTruss(id, t => t.RotDeg = v), -180, 180, 15, "°"));
        }
        s.Children.Add(EditorUI.Section(L("Size and Place"), size));

        if (truss.IsStand)
        {
            var bar = (ComboBox)UI.Picker(new[] { "", "deco" }, T.Bar ?? "", b => b.Length == 0 ? L("Tube") : L("Deco truss (triangle)"),
                b => editor.UpdateTruss(id, L("Change Bar"), t => t.Bar = b.Length == 0 ? null : b))
                .Tooltip(L("What the stand carries: a plain tube, or a triangle of deco truss"));
            s.Children.Add(EditorUI.Section(L("Bar"), UI.VStack(10, UI.Row(L("Bar"), bar))
                .Bind(editor, [nameof(RigEditorModel.Version)], _ => bar.Select(T.Bar ?? ""))));
        }

        if (!truss.Vertical && !truss.IsCase)
        {
            var aims = new[] { "", "audience", "down" };
            string Automatic() => T.IsScaffold ? L("Automatic (audience)") : T.YM >= Truss.OverCrowdM ? L("Automatic (down)") : L("Automatic");
            var picker = (ComboBox)UI.Picker(aims, T.Aim ?? "", a => a switch
            {
                "" => Automatic(),
                "audience" => L("Towards the audience"),
                _ => L("Down"),
            }, a => editor.UpdateTruss(id, L("Change Aim"), t => t.Aim = a.Length == 0 ? null : a))
                .Tooltip(L("Where the heads on this truss play. Automatic: down when it hangs over the crowd, else wherever the show aims"));
            var note = UI.Text(AimNote(T), Font.Caption).Secondary().Wrap();
            var lights = UI.VStack(10, UI.Row(L("Aim"), picker), note).Bind(editor, [nameof(RigEditorModel.Version)], _ =>
            {
                picker.Select(T.Aim ?? "");
                if (picker.Items.FirstOrDefault() is ComboBoxItem first) first.Content = Automatic();
                note.Text = AimNote(T);
            });
            s.Children.Add(EditorUI.Section(L("Lights"), lights));
        }
        s.Children.Add(EditorUI.Section(null,
            EditorUI.Labeled(L("Fixtures on it"), $"{editor.Doc.Fixtures.Count(f => f.Truss == id)}"),
            UI.Button(L("Duplicate"), editor.DuplicateSelection, "plus.square.on.square"),
            UI.Button(L("Delete Truss"), editor.DeleteSelection, "trash").Foreground(Tint.Red)));
        return s;
    }

    static string AimNote(Truss t) => t.LightAim switch
    {
        "down" => L("The heads play down onto the crowd under it (they still go up for a build)."),
        "audience" => L("The heads play out towards the audience, never back at the stage."),
        _ => L("The heads play wherever the show aims: the crowd, the stage or the sky."),
    };
}

public sealed class FixtureInspector(AppModel model, RigEditorModel editor, IRigEditorHost host, string id)
{
    PlacedFixture F => editor.Doc.Fixtures.FirstOrDefault(f => f.Id == id) ?? new PlacedFixture(id, "", "", 1, 1, "floor", 0, 0, 0, 0, null, null, null);

    static Vec2 DefaultAim(FixtureKind? k) => k switch
    {
        FixtureKind.Laser => new(0, 13),
        FixtureKind.Blinder => new(0, 7),
        FixtureKind.Strobe => new(0, 8),
        FixtureKind.Smoke => new(0, 10),
        _ => new(0, 80),
    };

    /// A side of a truss or tower as shown ("front" → "Front").
    public static string SideName(string side) => side switch
    {
        "under" => L("Under"),
        "top" => L("Top"),
        "front" => L("Front"),
        "back" => L("Back"),
        "left" => L("Left"),
        "right" => L("Right"),
        _ => side.Length == 0 ? side : char.ToUpperInvariant(side[0]) + side[1..],
    };

    /// How a fixture off a truss is mounted, as shown.
    public static string MountName(string mount) => mount switch
    {
        "hang" => L("hanging"),
        "stand" => L("on a stand"),
        "floor" => L("on the floor"),
        _ => mount,
    };

    public FrameworkElement Build()
    {
        var fixture = F;
        var def = editor.Definition(fixture.Key);
        var truss = editor.Doc.Trusses.FirstOrDefault(t => t.Id == fixture.Truss);
        void Move(Action<PlacedFixture> body) => editor.UpdateFixture(id, L("Move Fixture"), body);
        var s = UI.VStack(18);
        s.Children.Add(EditorUI.Section(null,
            UI.HStack(10, UI.Icon(EditorUI.FixtureSymbol(def?.IconLook), 22).Foreground(Tint.Accent),
                      UI.VStack(2, UI.Text(fixture.Id, Font.Headline), UI.Text(def?.Name ?? fixture.Key, Font.Caption).Secondary())),
            EditorUI.Labeled(L("Patch"), $"{fixture.PatchText} · {fixture.Mode}"),
            LightTest(def)));

        var mounting = new List<UIElement?>
        {
            EditorUI.Picker(editor, L("Truss"), [.. new[] { "" }.Concat(editor.Doc.Trusses.Select(t => t.Id))], () => F.Truss ?? "",
                t => t.Length == 0 ? L("None (floor / stand)") : t, t => editor.Attach(id, t.Length == 0 ? null : t)),
        };
        if (truss is { Vertical: false } box)
        {
            mounting.Add(EditorUI.Segmented(editor, ["under", "front", "top", "back"], () => F.Side ?? (F.Mount == "stand" ? "top" : "under"),
                v => v switch
                {
                    "under" => L("Under 0°"), "front" => box.IsLoop ? L("Outside 90°") : L("Front 90°"), "top" => L("Top 180°"), _ => box.IsLoop ? L("Inside 270°") : L("Back 270°"),
                }, v => editor.SetSide(id, v)));
        }
        else if (truss is { Vertical: true })
        {
            mounting.Add(EditorUI.Segmented(editor, ["front", "left", "right", "back", "top"], () => F.Side ?? "front",
                SideName, v => editor.SetSide(id, v)));
            mounting.Add(UI.Text("", Font.Caption).Secondary().Wrap().Bind(editor, nameof(RigEditorModel.Version), t =>
                t.Text = F.Side == "top" ? L("Standing on top of the tower.") : L("Hanging off the tower's face, the head pointing out.")));
        }
        else
        {
            string[] mounts = truss is null ? ["hang", "stand", "floor"] : ["hang", "stand"];
            mounting.Add(EditorUI.Segmented(editor, mounts, () => F.Mount,
                m => m switch { "hang" => truss is null ? L("Hanging") : L("Under"), "stand" => truss is null ? L("Stand") : L("On top"), _ => L("Floor") },
                m => editor.UpdateFixture(id, L("Change Mount"), f =>
                {
                    f.Mount = m;
                    if (m == "floor" && f.Truss is null) f.ZM = RigEditorModel.FloorHeight(editor.Doc.Stage, f);
                })));
        }
        if (truss is { IsScaffold: true } wall)
        {
            var wid = wall.Id;
            Truss Wall() => editor.Doc.Trusses.FirstOrDefault(t => t.Id == wid) ?? wall;
            int Lift() => Math.Min(Wall().ScaffoldLifts, Math.Max(1, F.TrussLift ?? Wall().ScaffoldLifts));
            mounting.Add(EditorUI.Stepper(editor, () => L("Lift {0} of {1}, {2}", Lift(), Wall().ScaffoldLifts, TrussInspector.Metres(Wall().LiftHeight(Lift()))),
                () => editor.SetLift(editor.SelectedFixtures, Math.Max(1, Lift() - 1)),
                () => editor.SetLift(editor.SelectedFixtures, Math.Min(Wall().ScaffoldLifts, Lift() + 1))));
        }
        if (truss is { } tr)
        {
            var tid = tr.Id;
            Truss Now() => editor.Doc.Trusses.FirstOrDefault(t => t.Id == tid) ?? tr;
            mounting.Add(EditorUI.ValueSlider(editor, tr.Vertical ? L("Height on tower") : L("Along the truss"), () => F.TrussPos ?? 0, v => Move(f => f.TrussPos = v),
                () => Now().Vertical ? 0.2 : -Now().LengthM / 2, () => Now().Vertical ? Now().LengthM : Now().LengthM / 2, 0.05));
        }
        else
        {
            mounting.Add(EditorUI.ValueSlider(editor, L("Across (x)"), () => F.X * editor.Doc.Width, v => Move(f => f.X = v / editor.Doc.Width),
                () => -6, () => editor.Doc.Width + 6, 0.05));
            mounting.Add(EditorUI.ValueSlider(editor, L("Depth (y)"), () => F.YM, v => Move(f => f.YM = v), -14, 4, 0.05));
            mounting.Add(EditorUI.ValueSlider(editor, L("Height"), () => F.ZM, v => Move(f => f.ZM = v), () => 0, () => Math.Max(2, editor.Doc.Stage.CeilingM), 0.05));
        }
        s.Children.Add(EditorUI.Section(L("Mounting"), mounting));

        var orientation = new List<UIElement?>
        {
            EditorUI.ValueSlider(editor, L("Rotation"), () => F.RotDeg, v => Move(f => f.RotDeg = v), -180, 180, 5, "°"),
        };
        if (!(def?.IsMoving ?? true))
        {
            Vec2 Aim() => F.Aim ?? DefaultAim(def?.ElementKind);
            orientation.Add(EditorUI.ValueSlider(editor, L("Aim up/down"), () => Aim().Y,
                v => { var a = Aim(); editor.UpdateFixture(id, L("Aim"), f => f.Aim = new Vec2(a.X, v)); }, -90, 90, 5, "°"));
            orientation.Add(EditorUI.ValueSlider(editor, L("Aim left/right"), () => Aim().X,
                v => { var a = Aim(); editor.UpdateFixture(id, L("Aim"), f => f.Aim = new Vec2(v, a.Y)); }, -180, 180, 5, "°"));
            if (def?.ElementKind == FixtureKind.Laser)
                orientation.Add(UI.Text(L("Where the laser points when its pattern is centred: measure it on the real laser. The laser guard uses it to keep beams out of the laser safety zones."), Font.Caption).Foreground(Tint.Orange).Wrap());
        }
        else
        {
            orientation.Add(UI.Text(L("Moving fixtures aim themselves; the rotation tells the engine where their front is."), Font.Caption).Secondary().Wrap());
        }
        s.Children.Add(EditorUI.Section(L("Orientation"), orientation));
        if (!fixture.Waiting && DjSpotSection.Can(def)) s.Children.Add(DjSpotSection.Build(editor, [id]));
        if (def?.IsMoving == true && !fixture.Waiting && !editor.Doc.DjSpot(id)) s.Children.Add(HeadGroupSection.Build(editor, [id]));
        if (def?.Kind == "moving_bar" && !fixture.Waiting) s.Children.Add(BarRowSection.Build(editor, [id]));

        s.Children.Add(EditorUI.Section(null, [
            fixture.Waiting
                ? UI.Label("hourglass", L("Waiting in front of the stage: drag it onto a truss, or Auto-Mount."), Font.Callout).Foreground(Tint.Orange)
                : UI.Button(L("Unmount (Back to Waiting)"), () => editor.Unmount(new HashSet<string> { id }), "arrow.down.to.line"),
        ], L("The fixture stays in the set; to remove it from your gear, use the Set page.")));
        return s;
    }

    /// The light test on the real rig: on until switched off, a head pointed at the audience; while a head is lit,
    /// where its real beam went instead (its calibration put right). Rebuilt when it is switched or refused.
    UIElement LightTest(FixtureDefinition? def) => EditorUI.Keyed([editor, model],
        () => $"{editor.Lit.Contains(id)}|{editor.TestRefusal(host, F)}", () =>
    {
        var refusal = editor.TestRefusal(host, F);
        var on = editor.Lit.Contains(id);
        var test = UI.Button(on ? L("On: Click to Switch Off") : L("Test on the Lights"), () => _ = editor.ToggleTest(host, id), on ? "lightbulb.fill" : "lightbulb")
            .Disabled(refusal is not null && !on)
            .Tooltip(refusal ?? (on ? L("Switch it off again")
                                 : L("Light it on the real rig until you switch it off (a minute at most), a head aimed as here: is it patched, connected and hung the way it is placed?")));
        if (on) test.Foreground(Tint.Yellow);
        var rows = UI.VStack(8, test);
        if (refusal is not null) rows.Children.Add(UI.Text(refusal, Font.Caption).Secondary().Wrap());
        if (on && def?.IsMoving == true)
        {
            Button Fix(string title, string symbol, string seen) => UI.Button(title, () => _ = editor.FixFront(host, id, seen), symbol)
                .Tooltip(L("Left and right as seen from the audience, facing the stage. The head's calibration is put right in the set and it is aimed again: pressed the wrong one, it ends up the other way; press that one"));
            rows.Children.Add(UI.VStack(6,
                UI.Text(L("Its beam should point at the audience, as on the stage here. Where does the real one point?"), Font.Caption).Secondary().Wrap(),
                UI.HStack(8, Fix(L("Left"), "arrow.left", "left"), Fix(L("Right"), "arrow.right", "right"), Fix(L("Back"), "arrow.uturn.down", "back"))));
        }
        return rows;
    });
}
