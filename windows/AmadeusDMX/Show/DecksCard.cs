// VirtualDJ's decks: what each one plays and how far its show is prepared.
using Microsoft.UI.Xaml.Media;
using Microsoft.UI.Xaml.Media.Imaging;
using Windows.UI;

namespace AmadeusDMX;

public sealed class DecksCard(AppModel model)
{
    string? _shape;
    readonly List<(int Deck, ProgressBar Bar)> _volumes = [];
    readonly List<(int Deck, Action<DeckInfo> Follow)> _followers = [];   // the steps and the Timecode switches: changed in place
    (string Path, BitmapImage Image)? _picture;   // the banner's, kept over a rebuild: a new one is empty until it is decoded
    TextBlock? _linkLine;
    static readonly string? Art = GenreArt.Folder();
    int? _last;   // the deck that played last: the banner keeps it while nothing plays
    Microsoft.UI.Xaml.Shapes.Rectangle? _bannerBar;   // the playing deck's volume along the banner's bottom edge
    bool Big => !model.Mode.Renders3D();
    double Width => Big ? 480 : 330;

    public FrameworkElement Build()
    {
        var host = new ContentControl { HorizontalContentAlignment = HorizontalAlignment.Stretch, IsTabStop = false };
        // rebuilt when a deck's track, genre or play state changes; everything that moves while a track is prepared or
        // plays does so in place (5 times a second): a rebuild makes the picture and the switches blink
        host.Bind(model.Feed, [nameof(LiveFeed.Decks), nameof(LiveFeed.Link)], c =>
        {
            if (GenreArt.Active(model.Feed.Decks) is { } playing) _last = playing.Deck;
            var shape = Decks.Shape(model.Feed.Decks, model.Feed.Link, GenreArt.Shown(model.Feed.Decks, _last)?.Deck);
            if (shape != _shape || c.Content is null)
            {
                _shape = shape;
                c.Rebuild(Content);
            }
            Update();
        });
        // the instruments' chip follows their pack: missing, being installed, there
        host.Bind(model, [nameof(AppModel.Packs), nameof(AppModel.PackInstalling), nameof(AppModel.PackFailed)], c =>
        {
            if (c.Content is not null) c.Rebuild(Content);
        });
        var card = ShowUI.Glass(host, padding: 0).Frame(width: Width);
        // Perform Only: no stage to keep clear, the card and its picture grow
        card.Bind(model, nameof(AppModel.Mode), e =>
        {
            e.Width = Width;
            if (host.Content is not null) host.Content = Content();
        });
        return card;
    }

    void Update()
    {
        if (_bannerBar is { } line && GenreArt.Shown(model.Feed.Decks, _last) is { } playing) line.Width = Width * Math.Clamp(playing.Vol, 0, 1);
        foreach (var (deck, bar) in _volumes)
            if (model.Feed.Decks.FirstOrDefault(d => d.Deck == deck) is { } d) bar.Value = Math.Min(1, d.Vol);
        foreach (var (deck, follow) in _followers)
            if (model.Feed.Decks.FirstOrDefault(d => d.Deck == deck) is { } d) follow(d);
        if (_linkLine is not null && model.Feed.Link is { } link) _linkLine.Text = Decks.LinkLine(link);
    }

    UIElement Content()
    {
        _volumes.Clear();
        _followers.Clear();
        _linkLine = null;
        var rows = new List<UIElement?>();
        if (model.Feed.Link is { } link)  // VirtualDJ on a DJ laptop: how the link is doing
        {
            _linkLine = UI.Text(Decks.LinkLine(link), Font.Caption2).Secondary();
            rows.Add(UI.HStack(6,
                UI.Icon("laptopcomputer").Foreground(link.Up ? Tint.Green : Tint.Orange),
                UI.Text(link.Name, Font.Caption).Bold().Lines(1),
                UI.Spacer(),
                _linkLine));
            if (link.Fetching.Count > 0)
                rows.Add(UI.Label("arrow.down.circle", L("Fetching {0}", string.Join(", ", link.Fetching)), Font.Caption2).Secondary().Leading());
        }
        var active = GenreArt.Shown(model.Feed.Decks, _last);  // (paused: the deck that played last)
        var picture = active is null ? null : GenreArt.Picture(active.Genre, active.Track, Art);
        // the playing deck is on the banner: its number, steps and volume are there
        _bannerBar = null;
        var others = model.Feed.Decks.Where(d => picture is null || d.Deck != active!.Deck).ToList();
        if (picture is not null && others.Count > 0)  // the others come next
            rows.Add(UI.Text(L("Up next").ToUpperInvariant(), Font.Caption2).Bold().Secondary());
        if (picture is not null) rows.Insert(0, TimecodeSwitch(active!));
        foreach (var d in others) rows.Add(DeckRow(d));
        var list = UI.VStack(10, [.. rows]);
        list.Margin = new Thickness(14);
        if (picture is null) return list;
        var card = new StackPanel();
        card.Children.Add(Banner(active!, picture));
        card.Children.Add(list);
        return card;
    }

    /// The playing track across the top of the card: its genre's picture (artwork/genres), the title in large type
    /// along its bottom edge, the genre in a corner.
    UIElement Banner(DeckInfo deck, string picture)
    {
        var (artist, title) = GenreArt.TitleParts(deck.Track);
        var grid = new Grid { Height = Big ? 210 : 124, CornerRadius = new CornerRadius(18, 18, 0, 0), RequestedTheme = ElementTheme.Dark };
        grid.Children.Add(new Image { Source = Picture(picture), Stretch = Stretch.UniformToFill });
        grid.Children.Add(RigGlow());  // the picture in the colours the lights play, swelling and fading with them
        grid.Children.Add(new Border
        {
            Background = new LinearGradientBrush
            {
                StartPoint = new(0, 0), EndPoint = new(0, 1),
                GradientStops =
                {
                    new GradientStop { Color = Color.FromArgb(128, 0, 0, 0), Offset = 0 },  // (the big name on top)
                    new GradientStop { Color = Color.FromArgb(0, 0, 0, 0), Offset = 0.38 },
                    new GradientStop { Color = Color.FromArgb(0, 0, 0, 0), Offset = 0.45 },
                    new GradientStop { Color = Color.FromArgb(217, 0, 0, 0), Offset = 1 },
                },
            },
        });
        var names = UI.VStack(1,
            artist.Length > 0 ? UI.Text(artist, Big ? Font.Callout : Font.Caption).Bold().Foreground(Tint.White).Lines(1) : null,
            UI.Text(title, Big ? Font.Title : Font.Title3).Bold().Foreground(Tint.White).Lines(Big ? 2 : 1));
        names.VerticalAlignment = VerticalAlignment.Bottom;
        names.Margin = Big ? new Thickness(18, 0, 18, 14) : new Thickness(14, 0, 14, 10);
        grid.Children.Add(names);
        // the genre, large, top left: the card says at a glance what plays (and in which style, when the set lights
        // it in another genre's)
        string genre = deck.Genre ?? "", style = deck.Style ?? "";
        var name = new TextBlock
        {
            Text = GenreArt.Title(genre), FontSize = Big ? 44 : 28, FontWeight = Microsoft.UI.Text.FontWeights.Black,
            FontStyle = Windows.UI.Text.FontStyle.Italic, Foreground = Tint.Brush(Tint.White), TextTrimming = TextTrimming.CharacterEllipsis,
        };
        var head = UI.VStack(0, name,
            style.Length > 0 && style != genre ? UI.Text(L("in the {0} style", GenreArt.Title(style)), Big ? Font.Callout : Font.Caption2).Bold().Foreground(Tint.White) : null);
        head.HorizontalAlignment = HorizontalAlignment.Left;
        head.VerticalAlignment = VerticalAlignment.Top;
        head.MaxWidth = Width * 0.6;  // (the deck's steps and number top right)
        head.Margin = Big ? new Thickness(18, 12, 18, 0) : new Thickness(14, 8, 14, 0);
        ToolTipService.SetToolTip(head, Genre.Chip(genre, style));
        grid.Children.Add(head);
        // the deck: its steps (one mark once ready) and its number, top right
        var corner = UI.HStack(6, deck.Status is { } st ? Steps(deck.Deck, st, label: false) : null,
            deck.Play ? null : UI.Icon("pause.fill", Theme.Size(Font.Caption)).Foreground(Tint.White).Tooltip(L("Paused")),  // nothing plays: the deck that played last
            Number(deck));
        corner.HorizontalAlignment = HorizontalAlignment.Right;
        corner.VerticalAlignment = VerticalAlignment.Top;
        corner.Margin = new Thickness(Big ? 12 : 9);
        grid.Children.Add(corner);
        // its volume, a thin line along the bottom edge
        _bannerBar = new Microsoft.UI.Xaml.Shapes.Rectangle
        {
            Height = 3, Width = Width * Math.Clamp(deck.Vol, 0, 1), Fill = Tint.Brush(Tint.Green),
            HorizontalAlignment = HorizontalAlignment.Left, VerticalAlignment = VerticalAlignment.Bottom,
        };
        grid.Children.Add(_bannerBar);
        ToolTipService.SetToolTip(grid, deck.Track);
        return grid;
    }

    BitmapImage Picture(string path)
    {
        if (_picture is { } kept && kept.Path == path) return kept.Image;
        var image = new BitmapImage(new Uri(path));
        _picture = (path, image);
        return image;
    }

    UIElement DeckRow(DeckInfo deck)
    {
        var volume = UI.Progress(Math.Min(1, deck.Vol));
        volume.Foreground = Tint.Brush(deck.Play ? Tint.Green : Tint.Gray);
        _volumes.Add((deck.Deck, volume));
        var rows = new List<UIElement?>
        {
            UI.HStack(8,
                Number(deck),
                UI.Text(deck.Track, Font.Callout).Lines(1),
                deck.Genre == "cinematic" ? UI.Icon("film.stack").Foreground(Tint.Orange).Tooltip(L("Cinematic program")) : null,  // a program of its own: say so
                GenreChip.Build(deck.Genre ?? "", deck.GenreSource ?? "", deck.Style ?? ""),
                UI.Spacer(),
                UI.Icon(deck.Play ? "play.fill" : "pause.fill", Theme.Size(Font.Caption)).Secondary()),
            volume,
        };
        if (deck.Status is { } s) rows.Add(Steps(deck.Deck, s, label: true));
        rows.Add(TimecodeSwitch(deck));
        return UI.VStack(5, [.. rows]);
    }

    /// This song as a timecode show, on its own deck: a setting of the song, remembered. Off for every other one. A
    /// switch with its label right beside it (not a pill: those only tell something); at the far side how far it is.
    FrameworkElement TimecodeSwitch(DeckInfo deck)
    {
        var toggle = UI.Toggle("", deck.Timecode == true, on => model.Feed.Send(TimecodeMessage.Deck(deck, on)));
        toggle.OnContent = toggle.OffContent = L("Timecode Show");  // (its own label: right beside it, and it clicks too)
        Microsoft.UI.Xaml.Automation.AutomationProperties.SetName(toggle, L("Timecode for {0}", deck.Track));
        var status = UI.Text("", Font.Caption);
        var again = UI.Button(L("Try Again"), () => model.Feed.Send(TimecodeMessage.Deck(deck, true))).Small();
        var row = UI.HStack(6, toggle, UI.Spacer(), status, again);
        var on = deck.Timecode;
        void Follow(DeckInfo d)
        {
            // only when the engine says something new: it hears a click a moment later, the switch must not jump back
            if (d.Timecode != on) toggle.SetOn(d.Timecode == true);
            on = d.Timecode;
            toggle.IsEnabled = d.Timecode is not null;
            var failed = d.TimecodeState == TimecodeState.Failed;
            var text = Decks.TimecodeStatus(d);
            if (status.Text != (text ?? "")) status.Text = text ?? "";
            if (failed) status.Foreground(Tint.Red); else status.Secondary();
            status.Visible(text is not null);
            again.Visible(failed);
            row.Tooltip(Decks.TimecodeHint(d));
        }
        Follow(deck);
        _followers.Add((deck.Deck, Follow));
        return row;
    }

    /// The deck's number in a circle, blue while it plays.
    static Border Number(DeckInfo deck) => new()
    {
        Width = 20, Height = 20, CornerRadius = new CornerRadius(10),
        Background = deck.Play ? Tint.Brush(Tint.Accent) : ShowUI.Brush(Tone.Secondary, 0.3),
        Child = UI.Text($"{deck.Deck}", Font.Caption).Bold().Foreground(Tint.White).Center(),
    };

    /// How far a deck's track is prepared: the steps as icons, one mark once all are done; `label`: the kind of plan
    /// beside them. (They go on in a second line where they don't fit: Segoe UI is wider than the Mac's font.)
    ContentControl Steps(int deck, TrackStatus status, bool label)
    {
        var host = new ContentControl { HorizontalContentAlignment = HorizontalAlignment.Stretch, IsTabStop = false };
        string? shown = null;
        void Show(TrackStatus s)
        {
            var key = Decks.StepsShape(s);
            if (key == shown) return;
            shown = key;
            host.Rebuild(() => StepChips(s, label));
        }
        Show(status);
        _followers.Add((deck, d => { if (d.Status is { } s) Show(s); }));
        return host;
    }

    FlowPanel StepChips(TrackStatus s, bool label)
    {
        var steps = UI.Flow(6, [.. Decks.Shown(s).Select(x => x.NeedsPack ? InstrumentsChip(x) : StepChip(x))]);
        if (label && s.Lights is { } l && l != "timecode") steps.Children.Add(UI.Text(Decks.Lights(l, settled: s.Ai == "n/a"), Font.Caption2).Secondary());
        return steps;
    }

    /// The rig's colours over the banner's picture: stage left's on the left, stage right's on the right, a tint
    /// and a glow from below that follow the lights' brightness (CardGlow). Redrawn 20 times a second while
    /// shown, as often as Perform Only's feed sends the lights, and only when a colour changed: every new colour makes
    /// Windows paint the gradients again.
    UIElement RigGlow()
    {
        var glow = new CardGlow();
        GradientStop Stop(double offset) => new() { Offset = offset };
        var tintL = Stop(0); var tintR = Stop(1);
        var tint = new Border { Background = new LinearGradientBrush { StartPoint = new(0, 0), EndPoint = new(1, 0), GradientStops = { tintL, tintR } } };
        RadialGradientBrush Haze(double x, out GradientStop inner) {
            inner = Stop(0);
            return new RadialGradientBrush { Center = new(x, 1), GradientOrigin = new(x, 1), RadiusX = 0.7, RadiusY = 1.6, GradientStops = { inner, new GradientStop { Offset = 1, Color = Color.FromArgb(0, 0, 0, 0) } } };
        }
        var hazeL = new Border { Background = Haze(0.2, out var innerL) };
        var hazeR = new Border { Background = Haze(0.8, out var innerR) };
        var layer = new Grid { IsHitTestVisible = false };
        layer.Children.Add(tint);
        layer.Children.Add(hazeL);
        layer.Children.Add(hazeR);
        static Color C(CardGlow.Colour c, double a) => Color.FromArgb((byte)Math.Clamp(a * 255, 0, 255), (byte)(c.R * 255), (byte)(c.G * 255), (byte)(c.B * 255));
        var last = DateTime.UtcNow;
        static void Set(GradientStop stop, Color c) { if (stop.Color != c) stop.Color = c; }
        void Tick(object? _, object __)
        {
            var now = DateTime.UtcNow;
            var fresh = (now - model.Feed.LatestFrameArrival).TotalSeconds < 1;
            var fx = fresh ? model.Feed.LatestFrame?.Fx : null;
            if (fx is not { Length: > 0 })  // Perform Only: the lights in short (left and right)
            {
                var (shortFx, when) = model.Feed.LatestGlow;
                fx = (now - when).TotalSeconds < 1 ? shortFx : null;
            }
            glow.Step(fx is { Length: > 0 } ? fx : null, (now - last).TotalSeconds);
            last = now;
            // (no colour blend in WinUI: a lighter tint than the Mac's, the glow on top)
            Set(tintL, C(glow.Left, 0.18 + 0.25 * glow.Level));
            Set(tintR, C(glow.Right, 0.18 + 0.25 * glow.Level));
            Set(innerL, C(glow.Left, 0.45 * glow.Level));
            Set(innerR, C(glow.Right, 0.45 * glow.Level));
        }
        var clock = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(50) };
        clock.Tick += Tick;
        layer.Loaded += (_, _) => clock.Start();
        layer.Unloaded += (_, _) => clock.Stop();
        return layer;
    }

    /// The instruments, grey: Instrument analysis isn't installed. Says so, and a click installs it.
    UIElement InstrumentsChip(Decks.Step step)
    {
        var installing = model.PackInstalling == "instruments";
        var failed = model.PackFailed == "instruments";
        if (model.Packs is null || (model.MissingInstrumentPack is null && !installing))  // installed since this show started
            return StepChip(step).Tooltip(model.Packs is null ? L("Instruments: Instrument analysis isn't installed") : L("Instrument analysis is installed: it takes effect at the next show"));
        if (installing) return StepChip(step with { State = "running" }).Tooltip(L("Installing Instrument analysis…"));
        var b = new Button
        {
            Content = StepChip(step), Padding = new Thickness(0), MinWidth = 0, MinHeight = 0, BorderThickness = new Thickness(0),
            Background = Tint.Brush(Color.FromArgb(0, 0, 0, 0)), CornerRadius = new CornerRadius(6),
        };
        b.Click += async (_, _) =>
        {
            if (model.MissingInstrumentPack is not { } pack || model.PackInstalling is not null) return;
            var text = (failed ? L("Not installed: {0}", model.PackInstall.Failure) + "\n\n" : "")
                + L("Without it the lights still follow the music, but they can't play the drums, bass, vocals and other instruments one by one.")
                + "\n\n" + pack.About + "\n\n" + L("It is a large download: best before or after a show. It takes effect at the next show.")
                + (pack.Note.Length > 0 ? "\n\n" + pack.Note : "");
            if (await Dialogs.Confirm(b.XamlRoot, L("Instrument analysis isn't installed"), text, L("Install ({0})", pack.Size)))
                await model.InstallPack(pack.Name);
        };
        return b.Tooltip(failed ? L("Instruments: the install failed. Click to try again.") : step.Hint);
    }

    /// A preparation step as its icon (static: a spinning icon would redraw the window every frame), explained on hover.
    static FrameworkElement StepChip(Decks.Step step)
    {
        var extra = step.Extra is null ? null : UI.Text(step.Extra, Font.Caption2);
        if (extra is not null) Microsoft.UI.Xaml.Documents.Typography.SetNumeralAlignment(extra, FontNumeralAlignment.Tabular);  // the seconds tick without moving the chips beside them
        return ShowUI.Capsule(UI.HStack(3, UI.Icon(step.Icon, Theme.Size(Font.Caption2)), extra).Foreground(ShowUI.Brush(step.Tone)),
                              ShowUI.Brush(step.Tone, 0.18), 6, 3).Tooltip(step.Hint);
    }
}
