// A model's favourite colours and gobos (GET/POST /api/fixture/favorites): click one to mark it with a star. The show
// prefers them on every fixture of this model in your sets (a wheel takes a favourite colour near the one wanted, a
// gobo look turns favourites up more often, a phrase leans to a palette with a favourite in it); it isn't limited to
// them. Only shown for a model with a colour wheel or gobos the show plays
// (mac/Sources/AmadeusDMX/Sets/FavoritesSection.swift).
using System.Runtime.InteropServices.WindowsRuntime;
using Microsoft.UI.Xaml.Media;
using Microsoft.UI.Xaml.Media.Imaging;
using Microsoft.UI.Xaml.Shapes;
using Windows.Storage.Streams;

namespace AmadeusDMX;

public sealed class FavoritesSection(string key, string name, FavoritesSection.Source source)
{
    /// Where the favourites come from and go to (the page asks the engine).
    public sealed record Source(
        Func<string, Task<Favorites>> Load,
        Func<string, IReadOnlyList<int>?, IReadOnlyList<int>?, Task<IReadOnlyList<string>>> Save);

    /// The last favourites seen per model: the inspector is made again after every change, and shows them at once
    /// while they are read again (SwiftUI keeps its @State across those).
    static readonly Dictionary<string, Favorites> Last = [];

    readonly Stack _root = UI.VStack(0);
    Favorites? _favs;
    IReadOnlyList<string> _problems = [];
    bool _busy;

    public FrameworkElement Build()
    {
        _favs = Last.GetValueOrDefault(key);
        Render();
        _ = Load();
        return _root;
    }

    async Task Load()
    {
        Favorites? f;
        try { f = await source.Load(key); }
        catch (Exception e) when (e is not OutOfMemoryException) { f = null; }
        if (f is null) Last.Remove(key); else Last[key] = f;
        if (_busy) return;  // a click came first: its own answer shows
        _favs = f;
        _problems = [];
        Render();
    }

    void Render()
    {
        _root.Children.Clear();
        if (_favs is not { } favs || (favs.Colors.Count == 0 && favs.Gobos.Count == 0)) { _root.Visible(false); return; }
        var rows = new List<UIElement?>();
        if (favs.Colors.Count > 0)
        {
            var chips = new FlowPanel { Spacing = 8, LineSpacing = 8 };
            foreach (var c in favs.Colors) chips.Children.Add(ColourChip(c));
            rows.Add(UI.VStack(8, UI.Text(L("Colours"), Font.Subheadline).Secondary(), chips));
        }
        if (favs.Gobos.Count > 0)
        {
            var chips = new FlowPanel { Spacing = 8, LineSpacing = 8 };
            foreach (var g in favs.Gobos) chips.Children.Add(GoboChip(g));
            rows.Add(UI.VStack(8, UI.Text(L("Gobos"), Font.Subheadline).Secondary(), chips));
        }
        foreach (var p in _problems) rows.Add(Form.Note("exclamationmark.triangle.fill", p, Tint.Orange));
        _root.Children.Add(Form.Section(L("Favourites"), rows,
            L("Click a colour or gobo to star it. The show picks starred ones more often on every {0} in your sets, without leaving the others out.", name)));
        _root.Visible(true);
    }

    Button ColourChip(Favorites.Colour c)
    {
        double At(int i) => i < c.Rgb.Count ? Math.Clamp(c.Rgb[i], 0, 1) : 0;
        var colour = Windows.UI.Color.FromArgb(255, (byte)Math.Round(At(0) * 255), (byte)Math.Round(At(1) * 255), (byte)Math.Round(At(2) * 255));
        var dot = Ring(new Ellipse { Fill = new SolidColorBrush(colour) }, c.Favorite);
        var tip = c.Favorite ? L("{0} · favourite", c.Name) : c.Name;
        return Chip(dot, c.Favorite, tip, c.Favorite ? L("{0}, favourite", c.Name) : c.Name, () => Toggle(colour: c.Index));
    }

    Button GoboChip(Favorites.Gobo g)
    {
        var back = new Ellipse { Fill = new SolidColorBrush(Tint.Black) };
        UIElement face;
        if (Picture(g.Picture) is { } bitmap)
            face = new Ellipse { Fill = new ImageBrush { ImageSource = bitmap, Stretch = Stretch.UniformToFill } };
        else
            face = UI.Text(g.Number.ToString(System.Globalization.CultureInfo.CurrentCulture), Font.Caption).Bold().Foreground(Tint.White).Center()
                .Align(VerticalAlignment.Center);
        var dot = Ring(UI.ZStack(back, face), g.Favorite);
        var tip = g.Favorite ? L("{0} · {1} · favourite", g.Number, g.Name) : L("{0} · {1}", g.Number, g.Name);
        var spoken = g.Favorite ? L("Gobo {0}, {1}, favourite", g.Number, g.Name) : L("Gobo {0}, {1}", g.Number, g.Name);
        return Chip(dot, g.Favorite, tip, spoken, () => Toggle(gobo: g.Number));
    }

    /// The chip's circle (34 pt) with its ring: the accent colour, thick, when it is a favourite.
    static Grid Ring(UIElement content, bool favorite)
    {
        var ring = new Ellipse
        {
            Stroke = favorite ? new SolidColorBrush(Tint.Accent) : Tint.Brush(Tint.Gray, 0.4),
            StrokeThickness = favorite ? 3 : 1,
        };
        return UI.ZStack(content, ring).Frame(34, 34);
    }

    Button Chip(Grid dot, bool favorite, string tip, string spoken, Action toggle)
    {
        var star = favorite ? UI.Icon("star.fill", 11).Foreground(Tint.Yellow).Align(HorizontalAlignment.Right).Align(VerticalAlignment.Top) : null;
        var b = new Button
        {
            Content = UI.ZStack(dot.Margin(4), star).Frame(42, 42),
            Padding = new Thickness(0), BorderThickness = new Thickness(0),
            Background = new SolidColorBrush(Microsoft.UI.Colors.Transparent),
            IsEnabled = !_busy,
        }.Tooltip(tip);
        Microsoft.UI.Xaml.Automation.AutomationProperties.SetName(b, spoken);
        b.Click += (_, _) => toggle();
        return b;
    }

    /// A gobo's picture (base64 PNG/JPEG), or null without one.
    static BitmapImage? Picture(string base64)
    {
        if (string.IsNullOrEmpty(base64)) return null;
        byte[] data;
        try { data = Convert.FromBase64String(base64); }
        catch (FormatException) { return null; }
        var bitmap = new BitmapImage();
        _ = Fill(bitmap, data);
        return bitmap;
    }

    static async Task Fill(BitmapImage bitmap, byte[] data)
    {
        try
        {
            using var stream = new InMemoryRandomAccessStream();
            await stream.WriteAsync(data.AsBuffer());
            stream.Seek(0);
            await bitmap.SetSourceAsync(stream);
        }
        catch (Exception e) when (e is not OutOfMemoryException) { }  // not a picture: the chip stays black
    }

    void Toggle(int? colour = null, int? gobo = null)
    {
        if (_favs is not { } f || _busy) return;
        if (colour is { } index)
        {
            var colors = f.Colors.Select(c => c.Index == index ? c with { Favorite = !c.Favorite } : c).ToList();
            Save(f with { Colors = colors }, colors.Where(c => c.Favorite).Select(c => c.Index).ToList(), null);
        }
        else if (gobo is { } number)
        {
            var gobos = f.Gobos.Select(g => g.Number == number ? g with { Favorite = !g.Favorite } : g).ToList();
            Save(f with { Gobos = gobos }, null, gobos.Where(g => g.Favorite).Select(g => g.Number).ToList());
        }
    }

    async void Save(Favorites f, IReadOnlyList<int>? colors, IReadOnlyList<int>? gobos)
    {
        var before = _favs;
        _favs = f;
        _busy = true;
        _problems = [];
        Render();
        try { _problems = await source.Save(key, colors, gobos); }
        catch (Exception e) when (e is not OutOfMemoryException) { _problems = [e.Message]; }
        _busy = false;
        if (_problems.Count > 0) _favs = before;
        if (_favs is { } now) Last[key] = now;
        Render();
    }
}
