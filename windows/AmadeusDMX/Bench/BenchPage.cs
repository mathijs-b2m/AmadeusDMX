// The Test Bench page (mac/Sources/AmadeusDMX/Bench/BenchPage.swift): several lights of a set next to each other, set
// by hand, to play with them and to compare one with another. Above, the controls for all of them together; below, a
// card per light with its own, and every DMX channel of it. The model is the kit's BenchModel.
using Microsoft.UI.Xaml.Controls.Primitives;

namespace AmadeusDMX;

public sealed class BenchPage(AppModel model)
{
    readonly AppModel _model = model;
    readonly BenchModel _bench = model.Bench;

    /// Why nothing can be sent now (null: it can).
    string? Refusal =>
        _model.Sets.FirstOrDefault(s => s.Name == _model.BenchSetName)?.IsVirtual ?? true
            ? L("This set only feeds the visualiser: give it a DMX output first")
            : _model.EngineRunning ? L("Stop the show to use the bench") : null;

    public FrameworkElement Build()
    {
        var body = UI.Live(_bench, Body, nameof(BenchModel.Lights));
        var bar = UI.Live(_bench, Bar, nameof(BenchModel.Lights), nameof(BenchModel.Fixtures), nameof(BenchModel.Live), nameof(BenchModel.Blackout))
            .Bind(_model, [nameof(AppModel.BenchSetName), nameof(AppModel.EngineRunning), nameof(AppModel.Sets)], c =>
            {
                if (_model.EngineRunning) _bench.Stop();
                c.Content = Bar();
            });
        var note = UI.Live(_bench, Note, nameof(BenchModel.Error))
            .Bind(_model, [nameof(AppModel.BenchSetName), nameof(AppModel.EngineRunning), nameof(AppModel.Sets)], c => c.Content = Note());
        var root = new Grid();
        foreach (var h in new[] { GridLength.Auto, GridLength.Auto, GridLength.Auto, new GridLength(1, GridUnitType.Star) })
            root.RowDefinitions.Add(new RowDefinition { Height = h });
        FrameworkElement[] rows = [bar, UI.Divider(), note, body];
        for (var i = 0; i < rows.Length; i++) { Grid.SetRow(rows[i], i); root.Children.Add(rows[i]); }
        root.Bind(_model, nameof(AppModel.BenchSetName), g => { _ = Load(); });
        root.Loaded += (_, _) => _ = Load();        // the page is kept: the set may have changed while it was away
        root.Unloaded += (_, _) => { if (!root.IsLoaded) _bench.Stop(); };
        return root;
    }

    async Task Load()
    {
        if (!await _model.EnsureSetupService()) return;
        var set = _model.BenchSetName;
        var rig = _model.SetsOn(_model.SelectedRig).Contains(set) ? _model.SelectedRig
            : _model.Combinations.FirstOrDefault(c => c.Set == set).Rig is { Length: > 0 } r ? r : _model.SelectedRig;
        await _bench.Load(_model.Api, set, rig);
    }

    UIElement? Note() => (_bench.Error ?? Refusal) is { } why
        ? Form.Note("exclamationmark.triangle.fill", why, Tint.Orange).Padding(16, 8) : null;

    UIElement Bar()
    {
        var empty = _bench.Lights.Count == 0;
        var blackout = new ToggleButton { Content = L("Blackout"), IsChecked = _bench.Blackout, IsEnabled = !empty };
        blackout.Click += (_, _) => _bench.Blackout = blackout.IsChecked == true;
        var send = UI.Button(_bench.Live ? L("Lights On") : L("Send to the Lights"), () => { if (_bench.Live) _bench.Stop(); else _bench.Start(); },
                             _bench.Live ? "lightbulb.fill" : "lightbulb")
            .Disabled(!_bench.Live && (Refusal is not null || empty))
            .Tooltip(_bench.Live ? L("Switch the bench off: the lights go dark")
                     : L("Send these values to the real lights. Heads turn to their place"));
        return UI.HStack(12,
            UI.Text(L("Set")).Secondary(),
            UI.Picker(_model.Sets.Select(s => s.Name).ToList(), _model.BenchSetName, n => n, n => _model.BenchSet = n),
            AddMenu(),
            UI.Spacer(),
            UI.Button(L("Reset"), _bench.Reset).Disabled(empty).Tooltip(L("Every light centred, white and open again, nothing set by hand")),
            blackout,
            send.Prominent()).Padding(16, 10);
    }

    /// The set's fixtures, by model.
    FrameworkElement AddMenu() =>
        UI.MenuButton(UI.Label("plus", L("Add Light")), () => UI.Menu([.. _bench.Fixtures.GroupBy(f => f.Name).OrderBy(g => g.Key).Select(g =>
            (MenuFlyoutItemBase)UI.SubMenu(g.Key, [.. g.Select(f =>
            {
                var item = UI.Item($"{f.Fixture} · {(f.Refusal.Length > 0 ? f.Refusal : Where(f))}", () => _bench.Add(f));
                item.IsEnabled = f.Refusal.Length == 0 && _bench.Lights.All(l => l.Id != f.Fixture);
                return (MenuFlyoutItemBase)item;
            })]))]))
            .Disabled(_bench.Fixtures.Count == 0 || _bench.Lights.Count >= BenchModel.Most);

    static string Where(BenchFixture f) => f.Address is { } a ? Patch.Where(f.Universe, a) : L("no address");

    UIElement Body()
    {
        if (_bench.Lights.Count == 0)
            return UI.Unavailable("slider.horizontal.3", L("No Lights on the Bench"),
                L("Add the lights you want to play with or compare. A light that isn’t in the list has to be in this set first, with its start address."),
                UI.Button(L("Open the Set"), () => { _model.EditingSet = _model.BenchSetName; _model.Section = Section.Set; }));
        var cards = UI.HStack(12, [.. _bench.Lights.Select(l => (UIElement)Card(l))]).Padding(16);
        var scroll = new ScrollViewer
        {
            Content = cards, HorizontalScrollBarVisibility = ScrollBarVisibility.Auto, HorizontalScrollMode = ScrollMode.Auto,
            VerticalScrollBarVisibility = ScrollBarVisibility.Disabled, VerticalScrollMode = ScrollMode.Disabled,
        };
        var grid = new Grid();
        grid.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
        grid.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
        grid.RowDefinitions.Add(new RowDefinition { Height = new GridLength(1, GridUnitType.Star) });
        var lights = _bench.Lights.Any(l => l.Can.Smoke is null);
        FrameworkElement[] rows = [lights ? Together().Padding(16, 12) : new Grid(), UI.Divider(), scroll];
        for (var i = 0; i < rows.Length; i++) { Grid.SetRow(rows[i], i); grid.Children.Add(rows[i]); }
        return grid;
    }

    FrameworkElement Together()
    {
        var cans = _bench.Lights.Select(l => l.Can).Where(c => c.Smoke is null).ToList();
        var lamps = cans.Where(c => c.Lamp).Select(c => c.Fixture).ToList();
        return UI.VStack(8,
            UI.HStack(8, UI.Text(L("All Together"), Font.Headline),
                UI.Text(L("Moving one of these sets it on every light below"), Font.Callout).Secondary(), UI.Spacer(),
                lamps.Count == 0 ? null : LampButton(L("Lamps On"), lamps)),
            Controls(() => _bench.Together, cans, columns: 2, _bench.SetAll));
    }

    Button LampButton(string title, IReadOnlyList<string> ids) =>
        UI.Button(title, () => _bench.Strike(ids))
            .Tooltip(L("Lamp on for {0}: a discharge lamp takes a minute to come up", string.Join(", ", ids)))
            .Bind(_bench, nameof(BenchModel.Live), b => b.IsEnabled = _bench.Live);

    /// One light: what it is, its own controls, its channels.
    FrameworkElement Card(BenchModel.Light light)
    {
        var only = new ToggleButton { Content = L("Only"), Padding = new Thickness(8, 3, 8, 3) };
        only.Click += (_, _) => _bench.Only = only.IsChecked == true ? light.Id : null;
        only.Bind(_bench, nameof(BenchModel.Only), b => b.IsChecked = _bench.Only == light.Id)
            .Tooltip(L("Only this light, the others dark: go back and forth to compare"));
        var head = UI.HStack(8,
            UI.VStack(2, UI.Text(light.Id, Font.Headline), UI.Text($"{light.Can.Name} · {Where(light.Can)}", Font.Caption).Secondary().Lines(1)).Grow(),
            light.Can.Smoke is null ? only : null,
            UI.Toggle("", light.On, on => _bench.SetOn(light, on)).Tooltip(L("This light on or off")),
            UI.IconButton("xmark", L("Take it off the bench"), () => _bench.Remove(light.Id)));
        var plays = light.Can.Smoke is null && (light.Follows is not null || _bench.Leads(light).Count > 0) ? Plays(light) : null;
        if (light.Follows is { } follow)
            return UI.Card(new Grid { Width = 260, Children = { UI.VStack(10, head, plays, Following(light, follow)) } }, 14, 12)
                .Align(VerticalAlignment.Stretch);
        var release = UI.Button(L("Release All"), () => _bench.Release(light))
            .Tooltip(L("The controls above play every channel again"))
            .Bind(_bench, BenchModel.Values, b => b.IsEnabled = light.Hand.Count > 0);
        var channels = UI.VStack(10, [.. light.Can.Channels.Select(c => (UIElement)ChannelView(light, c))]);
        var grid = new Grid { Width = 400 };
        grid.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
        grid.RowDefinitions.Add(new RowDefinition { Height = new GridLength(1, GridUnitType.Star) });
        var top = UI.VStack(10, head, plays, light.Can.Smoke is { } smoke ? Smoke(light, smoke) : Controls(() => light.Look, [light.Can], columns: 1, change => _bench.SetLook(light, change)), UI.Divider(),
            UI.HStack(8, UI.Text(L("DMX Channels"), Font.Subheadline).Bold(), UI.Spacer(),
                light.Can.Lamp ? LampButton(L("Lamp On"), [light.Id]) : null, release)).Margin(0, 0, 0, 10);
        var scroll = UI.Scroll(channels.Margin(0, 0, 14, 0));
        Grid.SetRow(scroll, 1);
        grid.Children.Add(top);
        grid.Children.Add(scroll);
        return UI.Card(grid, 14, 12).Align(VerticalAlignment.Stretch);
    }

    /// On its own, or what another light on the bench does.
    FrameworkElement Plays(BenchModel.Light light)
    {
        List<BenchFollow> all = [new("", false), .. _bench.Leads(light).SelectMany(l => new BenchFollow[] { new(l.Id, false), new(l.Id, true) })];
        return UI.HStack(8, UI.Text(L("Plays"), Font.Callout).Frame(width: 62),
            UI.Picker(all, light.Follows ?? all[0],
                f => f.Lead.Length == 0 ? L("On its own") : f.Mirror ? L("Mirror of {0}", f.Lead) : L("Clone of {0}", f.Lead),
                f => _bench.Follow(light, f.Lead.Length == 0 ? null : f))
                .Tooltip(L("Clone: it does exactly what the other light does, as if both had the same address. Mirror: the same, turning the other way")));
    }

    FrameworkElement Following(BenchModel.Light light, BenchFollow f)
    {
        var same = _bench.Lights.FirstOrDefault(l => l.Id == f.Lead) is not { } lead || (lead.Can.Name == light.Can.Name && lead.Can.Mode == light.Can.Mode);
        return UI.Text((same ? L("It gets the DMX values of {0}, also the channels you set by hand.", f.Lead)
                : L("Another model than {0}: it gets the same dimmer, colour, beam and position, not the channels you set by hand.", f.Lead))
            + (f.Mirror ? " " + L("Its pan turns the other way.") : ""), Font.Callout).Secondary().Wrap();
    }

    FrameworkElement Smoke(BenchModel.Light light, BenchFixture.SmokeMachine s)
    {
        void Set(double v) => _bench.SetLook(light, l => l with { Smoke = v });
        var fader = new Fader(light.Look.Smoke * 100, 0, 100, v => Set(v / 100));
        var note = L("Blackout and Only leave it on; it stops with the bench. It has to be warm first.")
            + (s.Min > 0 ? " " + L("This one needs at least {0}% to make any.", (int)Math.Round(s.Min * 100)) : "");
        return UI.VStack(8,
            UI.HStack(8, UI.Text(s.Type == "haze" ? L("Haze") : L("Smoke"), Font.Callout).Frame(width: 62), fader.View.Grow())
                .Bind(_bench, BenchModel.Values, _ => fader.Show(light.Look.Smoke * 100)),
            UI.HStack(8,
                UI.Button(L("Puff"), () => _bench.Puff(light)).Tooltip(L("Full for 4 seconds, then nothing"))
                    .Bind(_bench, nameof(BenchModel.Live), b => b.IsEnabled = _bench.Live),
                UI.Button(L("Stop"), () => Set(0))),
            UI.Text(note, Font.Caption).Secondary().Wrap());
    }

    FrameworkElement ChannelView(BenchModel.Light light, BenchFixture.Channel c)
    {
        var ch = c.N - 1;
        var fader = new Fader(light.Value(ch), 0, 255, v => _bench.SetChannel(light, ch, (int)v));
        var what = UI.Text("", Font.Caption).Lines(1);
        var title = UI.HStack(6, UI.Text($"{c.N}", Font.Callout).Bold(), UI.Text(c.Name, Font.Callout).Lines(1));
        if (c.Laser)
            title.Children.Add(UI.Icon("exclamationmark.triangle.fill", 12).Foreground(Tint.Orange)
                .Tooltip(L("A laser: check where this fixture points before you raise it, never into eyes")));
        title.Children.Add(UI.Spacer(4));
        if (c.Ranges.Count > 0)
        {
            var values = UI.MenuButton(what.MaxWidth(150), () => UI.Menu([.. c.Ranges.Select(r =>
                (MenuFlyoutItemBase)UI.Item($"{r.Lo}–{r.Hi}  {(r.What.Length == 0 ? "–" : r.What)}", () => _bench.SetChannel(light, ch, r.Mid)))]))
                .Tooltip(L("What its values do: pick one to set it"));
            values.Padding = new Thickness(6, 2, 6, 2);
            title.Children.Add(values);
        }
        var back = UI.IconButton("arrow.uturn.backward", L("Set by hand: let the controls above play it again"), () => _bench.Release(light, ch));
        title.Children.Add(back);
        return UI.VStack(3, title, fader.View).Bind(_bench, BenchModel.Values, _ =>
        {
            var v = light.Value(ch);
            if ((int)fader.Value != v) fader.Show(v);
            what.Text = c.What(v) is { Length: > 0 } w ? w : L("Values");
            back.Visible(light.Hand.ContainsKey(ch));
        });
    }

    static (string Name, double R, double G, double B)[] Colours =>
    [
        (L("White"), 1, 1, 1), (L("Red"), 1, 0, 0), (L("Amber"), 1, 0.5, 0), (L("Yellow"), 1, 1, 0), (L("Green"), 0, 1, 0),
        (L("Cyan"), 0, 1, 1), (L("Blue"), 0, 0, 1), (L("Purple"), 0.5, 0, 1), (L("Magenta"), 1, 0, 1), (L("Pink"), 1, 0.35, 0.6),
    ];

    static Windows.UI.Color Rgb(double r, double g, double b) =>
        Windows.UI.Color.FromArgb(255, (byte)Math.Round(r * 255), (byte)Math.Round(g * 255), (byte)Math.Round(b * 255));

    /// Dimmer, colour, zoom, beam and position, as far as one of the lights has them.
    FrameworkElement Controls(Func<BenchLook> look, IReadOnlyList<BenchFixture> cans, int columns, Action<Func<BenchLook, BenchLook>> change)
    {
        var rows = new List<FrameworkElement>();
        FrameworkElement Titled(string title, FrameworkElement control) => UI.HStack(8, UI.Text(title, Font.Callout).Frame(width: 62), control);
        void Fade(string title, double lo, double hi, Func<BenchLook, double> get, Func<BenchLook, double, BenchLook> set)
        {
            var f = new Fader(get(look()), lo, hi, v => change(l => set(l, v)));
            rows.Add(Titled(title, f.View.Grow()).Bind(_bench, BenchModel.Values, _ => f.Show(get(look()))));
        }
        Fade(L("Dimmer"), 0, 100, l => l.Dimmer * 100, (l, v) => l with { Dimmer = v / 100 });
        if (cans.Any(c => c.Colour)) rows.Add(Titled(L("Colour"), Swatches(look, change)));
        var moves = cans.Where(c => c.Moves).ToList();
        if (moves.Count > 0)
        {
            double pan = moves.Max(c => c.PanDeg) / 2, tilt = moves.Max(c => c.TiltDeg) / 2;
            Fade(L("Pan °"), -pan, pan, l => l.Pan, (l, v) => l with { Pan = v });
            Fade(L("Tilt °"), -tilt, tilt, l => l.Tilt, (l, v) => l with { Tilt = v });
        }
        if (cans.Any(c => c.Zoom)) Fade(L("Zoom"), 0, 100, l => l.Zoom * 100, (l, v) => l with { Zoom = v / 100 });
        if (cans.Any(c => c.Iris)) Fade(L("Iris"), 0, 100, l => l.Iris * 100, (l, v) => l with { Iris = v / 100 });
        var beams = cans.SelectMany(c => c.Beams).Distinct().ToList();
        if (beams.Count > 0) rows.Add(Titled(L("Beam"), Beam(look, beams, cans.Max(c => c.Gobos), change)));

        var grid = new Grid { ColumnSpacing = 24, RowSpacing = 6 };
        for (var c = 0; c < columns; c++) grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
        for (var i = 0; i < rows.Count; i++)
        {
            if (i % columns == 0) grid.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
            Grid.SetRow(rows[i], i / columns);
            Grid.SetColumn(rows[i], i % columns);
            grid.Children.Add(rows[i]);
        }
        return grid;
    }

    FrameworkElement Beam(Func<BenchLook> look, IReadOnlyList<string> beams, int gobos, Action<Func<BenchLook, BenchLook>> change)
    {
        string[] all = ["open", .. beams];
        var picker = UI.Picker(all, look().Beam, BenchModel.BeamName, b => change(l => l with { Beam = b }));
        var gobo = UI.Picker(Enumerable.Range(0, Math.Max(gobos, 1)).ToList(), look().Gobo, g => L("Gobo {0}", g + 1), g => change(l => l with { Gobo = g }));
        return UI.HStack(8, picker, gobo).Bind(_bench, BenchModel.Values, _ =>
        {
            picker.Select(look().Beam);
            gobo.Select(look().Gobo);
            gobo.Visible(gobos > 1 && look().Beam.StartsWith("gobo"));
        });
    }

    FrameworkElement Swatches(Func<BenchLook> look, Action<Func<BenchLook, BenchLook>> change)
    {
        var row = UI.HStack(4);
        foreach (var (name, r, g, b) in Colours)
        {
            var swatch = new Button
            {
                Width = 24, Height = 24, MinWidth = 0, Padding = new Thickness(0), CornerRadius = new CornerRadius(12),
                Background = Tint.Brush(Rgb(r, g, b)),
            };
            swatch.Click += (_, _) => change(l => l with { Red = r, Green = g, Blue = b });
            swatch.Tooltip(name).Bind(_bench, BenchModel.Values, s =>
            {
                var on = look() is var l && l.Red == r && l.Green == g && l.Blue == b;
                s.BorderThickness = new Thickness(on ? 3 : 1);
            });
            Microsoft.UI.Xaml.Automation.AutomationProperties.SetName(swatch, name);
            row.Children.Add(swatch);
        }
        var any = UI.IconButton("slider.horizontal.3", L("Any colour"), () => { });
        var picker = new ColorPicker { IsAlphaEnabled = false, Color = Rgb(look().Red, look().Green, look().Blue) };
        var opening = false;
        picker.ColorChanged += (_, e) =>
        {
            if (!opening) change(l => l with { Red = e.NewColor.R / 255.0, Green = e.NewColor.G / 255.0, Blue = e.NewColor.B / 255.0 });
        };
        var flyout = new Flyout { Content = picker };
        flyout.Opening += (_, _) => { opening = true; picker.Color = Rgb(look().Red, look().Green, look().Blue); opening = false; };
        any.Flyout = flyout;
        row.Children.Add(any);
        return row;
    }
}
