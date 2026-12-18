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
        return ShowUI.Glass(host, padding: 0).Frame(width: 330);
    }

    void Update()
    {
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
        var active = GenreArt.Active(model.Feed.Decks);
        var picture = active is null ? null : GenreArt.Picture(active.Genre, active.Track, Art);
        foreach (var d in model.Feed.Decks) rows.Add(DeckRow(d, inBanner: picture is not null && d.Deck == active!.Deck));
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
    static UIElement Banner(DeckInfo deck, string picture)
    {
        var (artist, title) = GenreArt.TitleParts(deck.Track);
        var grid = new Grid { Height = 124, CornerRadius = new CornerRadius(18, 18, 0, 0), RequestedTheme = ElementTheme.Dark };
        grid.Children.Add(new Image { Source = new BitmapImage(new Uri(picture)), Stretch = Stretch.UniformToFill });
        grid.Children.Add(new Border
        {
            Background = new LinearGradientBrush
            {
                StartPoint = new(0, 0), EndPoint = new(0, 1),
                GradientStops =
                {
                    new GradientStop { Color = Color.FromArgb(0, 0, 0, 0), Offset = 0.3 },
                    new GradientStop { Color = Color.FromArgb(217, 0, 0, 0), Offset = 1 },
                },
            },
        });
        var names = UI.VStack(1,
            artist.Length > 0 ? UI.Text(artist, Font.Caption).Bold().Foreground(Tint.White).Lines(1) : null,
            UI.Text(title, Font.Title3).Bold().Foreground(Tint.White).Lines(1));
        names.VerticalAlignment = VerticalAlignment.Bottom;
        names.Margin = new Thickness(14, 0, 14, 10);
        grid.Children.Add(names);
        var chip = GenreChip.Build(deck.Genre ?? "", style: deck.Style ?? "");
        if (chip is FrameworkElement c)
        {
            c.HorizontalAlignment = HorizontalAlignment.Right;
            c.VerticalAlignment = VerticalAlignment.Top;
            c.Margin = new Thickness(10);
            grid.Children.Add(c);
        }
        ToolTipService.SetToolTip(grid, deck.Track);
        return grid;
    }

    UIElement DeckRow(DeckInfo deck, bool inBanner)
    {
        var number = new Border
        {
            Width = 20, Height = 20, CornerRadius = new CornerRadius(10),
            Background = deck.Play ? Tint.Brush(Tint.Accent) : ShowUI.Brush(Tone.Secondary, 0.3),
            Child = UI.Text($"{deck.Deck}", Font.Caption).Bold().Foreground(Tint.White).Center(),
        };
        var volume = UI.Progress(Math.Min(1, deck.Vol));
        volume.Foreground = Tint.Brush(deck.Play ? Tint.Green : Tint.Gray);
        _volumes.Add((deck.Deck, volume));
        var rows = new List<UIElement?>
        {
            UI.HStack(8,
                number,
                // its track on the banner above: no title or genre here
                inBanner ? UI.Text(L("Playing"), Font.Callout).Secondary() : UI.Text(deck.Track, Font.Callout).Lines(1),
                !inBanner && deck.Genre == "cinematic" ? UI.Icon("film.stack").Foreground(Tint.Orange).Tooltip(L("Cinematic program")) : null,  // a program of its own: say so
                inBanner ? null : GenreChip.Build(deck.Genre ?? "", style: deck.Style ?? ""),
                UI.Spacer(),
                UI.Icon(deck.Play ? "play.fill" : "pause.fill", Theme.Size(Font.Caption)).Secondary()),
            volume,
        };
        if (deck.Status is { } s)
        {
            // the steps go on in a second line where they don't fit (Segoe UI is wider than the Mac's font)
            var all = Decks.Steps(s);
            var steps = GenreArt.Ready(all.Select(x => x.State))  // all prepared: one mark instead of the chips
                ? UI.Flow(6, StepChip(new Decks.Step(L("Ready"), "checkmark", "done")))
                : UI.Flow(6, [.. all.Select(StepChip)]);
            if (s.Lights is { } l) steps.Children.Add(UI.Text(Decks.Lights(l), Font.Caption2).Secondary());
            rows.Add(steps);
        }
        return UI.VStack(5, [.. rows]);
    }

    /// A preparation step as its icon (static: a spinning icon would redraw the window every frame), explained on hover.
    static UIElement StepChip(Decks.Step step) =>
        ShowUI.Capsule(UI.HStack(3, UI.Icon(step.Icon, Theme.Size(Font.Caption2)), step.Extra is null ? null : UI.Text(step.Extra, Font.Caption2)).Foreground(ShowUI.Brush(step.Tone)),
                       ShowUI.Brush(step.Tone, 0.18), 6, 3).Tooltip(step.Hint);
}
