// VirtualDJ's decks: what each one plays and how far its show is prepared.
using Microsoft.UI.Xaml.Media;
using Microsoft.UI.Xaml.Media.Imaging;
using Windows.UI;

namespace AmadeusDMX;

public sealed class DecksCard(AppModel model)
{
    string? _shape;
    readonly List<(int Deck, ProgressBar Bar)> _volumes = [];
    TextBlock? _linkLine;
    static readonly string? Art = GenreArt.Folder();
    int? _last;   // the deck that played last: the banner keeps it while nothing plays
    Microsoft.UI.Xaml.Shapes.Rectangle? _bannerBar;   // the playing deck's volume along the banner's bottom edge
    bool Big => !model.Mode.Renders3D();
    double Width => Big ? 480 : 330;

    public FrameworkElement Build()
    {
        var host = new ContentControl { HorizontalContentAlignment = HorizontalAlignment.Stretch, IsTabStop = false };
        // rebuilt when what it shows changes; the volumes and the link's numbers move in place (5 times a second)
        host.Bind(model.Feed, [nameof(LiveFeed.Decks), nameof(LiveFeed.Link)], c =>
        {
            var shape = Decks.Shape(model.Feed.Decks, model.Feed.Link);
            if (shape != _shape || c.Content is null)
            {
                _shape = shape;
                c.Rebuild(Content);
            }
            Update();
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
        if (_linkLine is not null && model.Feed.Link is { } link) _linkLine.Text = Decks.LinkLine(link);
    }

    UIElement Content()
    {
        _volumes.Clear();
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
        if (GenreArt.Active(model.Feed.Decks) is { } playing) _last = playing.Deck;
        var active = GenreArt.Shown(model.Feed.Decks, _last);  // (paused: the deck that played last)
        var picture = active is null ? null : GenreArt.Picture(active.Genre, active.Track, Art);
        // the playing deck is on the banner: its number, steps and volume are there
        _bannerBar = null;
        var others = model.Feed.Decks.Where(d => picture is null || d.Deck != active!.Deck).ToList();
        if (picture is not null && others.Count > 0)  // the others come next
            rows.Add(UI.Text(L("Up next").ToUpperInvariant(), Font.Caption2).Bold().Secondary());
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
        grid.Children.Add(new Image { Source = new BitmapImage(new Uri(picture)), Stretch = Stretch.UniformToFill });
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
        var corner = UI.HStack(6, deck.Status is { } st ? Steps(st, label: false) : null,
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
        if (deck.Status is { } s) rows.Add(Steps(s, label: true));
        return UI.VStack(5, [.. rows]);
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
    static FlowPanel Steps(TrackStatus s, bool label)
    {
        var all = Decks.Steps(s);
        var steps = GenreArt.Ready(all.Select(x => x.State))
            ? UI.Flow(6, StepChip(new Decks.Step(L("Ready"), "checkmark", "done")))
            : UI.Flow(6, [.. all.Select(StepChip)]);
        if (label && s.Lights is { } l) steps.Children.Add(UI.Text(Decks.Lights(l), Font.Caption2).Secondary());
        return steps;
    }

    /// The rig's colours over the banner's picture: stage left's on the left, stage right's on the right, a tint
    /// and a glow from below that follow the lights' brightness (CardGlow), redrawn with the display while shown.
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
            tintL.Color = C(glow.Left, 0.18 + 0.25 * glow.Level);
            tintR.Color = C(glow.Right, 0.18 + 0.25 * glow.Level);
            innerL.Color = C(glow.Left, 0.45 * glow.Level);
            innerR.Color = C(glow.Right, 0.45 * glow.Level);
        }
        layer.Loaded += (_, _) => CompositionTarget.Rendering += Tick;
        layer.Unloaded += (_, _) => CompositionTarget.Rendering -= Tick;
        return layer;
    }

    /// A preparation step as its icon (static: a spinning icon would redraw the window every frame), explained on hover.
    static UIElement StepChip(Decks.Step step) =>
        ShowUI.Capsule(UI.HStack(3, UI.Icon(step.Icon, Theme.Size(Font.Caption2)), step.Extra is null ? null : UI.Text(step.Extra, Font.Caption2)).Foreground(ShowUI.Brush(step.Tone)),
                       ShowUI.Brush(step.Tone, 0.18), 6, 3).Tooltip(step.Hint);
}
