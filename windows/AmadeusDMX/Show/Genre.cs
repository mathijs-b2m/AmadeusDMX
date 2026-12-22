// The track's genre (one word), and the program it gets: a chip for every track, and a banner that stands
// out for a program of its own (cinematic: every hit played by its own fixtures; the lightshow, switched on by
// hand: the same, as a show piece that builds up).
// (Genre's symbols and words are in ShowLogic.cs.)
using Microsoft.UI.Text;
using Microsoft.UI.Xaml.Media;
using Windows.Foundation;

namespace AmadeusDMX;

/// "TECHNO", small; "POP → HOUSE" when the set plays it in another genre's style.
public static class GenreChip
{
    public static FrameworkElement? Build(string genre, string source = "", string style = "")
    {
        if (Genre.Unknown(genre, source))
            return ShowUI.Capsule(UI.Label("questionmark.circle.fill", L("GENRE UNKNOWN"), Font.Caption2).Bold().Foreground(Tint.Orange), ShowUI.Quaternary)
                .Tooltip(Genre.UnknownHelp);
        if (genre.Length == 0) return null;
        return ShowUI.Capsule(UI.Label(Genre.Symbol(genre), Genre.Chip(genre, style), Font.Caption2).Bold(), ShowUI.Quaternary)
            .Tooltip(Genre.ChipHelp(genre, source, style));
    }
}

/// A program of its own: said loudly.
public static class ProgramBanner
{
    static (string Symbol, string Title, string Line, string Help)? Look(string program) => program switch
    {
        "lightshow" => ("sparkles", L("LIGHTSHOW"), L("Every hit played, building up section by section"),
            L("You switched the Lightshow on: every hit is played by its own lights. One section starts, the others join phrase by phrase, each with an instrument of its own, until the whole rig plays at the climax.")),
        "timecode" => ("metronome", L("TIMECODE SHOW"), L("Written for this song on this rig, every hit and swell in time"),
            L("A show written for this song on this set and rig ahead of time, and saved: every part you hear (kick, snare, riff, voice, bass) has lights of its own for the whole song, a melody climbs across its lights by pitch, and it plays the same to the frame every time.")),
        "ambience" => ("moon.haze", L("AMBIENCE"), L("Slow light in the music’s atmosphere, nothing on the beat"),
            L("You switched Ambience on: the heads glide and gobos, prisms and colours mix gently. The music only sets how full the light is and its colours.")),
        "sequencing" => ("square.grid.3x3", L("SEQUENCING BOOST"), L("Lots of lights taking turns, in smaller groups, faster"),
            L("You set Sequencing to Boost: in every energetic part neighbouring lights take turns, alternating in colour or switching on and off, faster and in smaller groups than the show’s own way.")),
        "cinematic" => ("film.stack", L("CINEMATIC PROGRAM"), L("Every hit played by its own fixtures, exactly on time"),
            L("A film-score track: no beat grid. The hits are found where they are, sorted into voices, and every voice plays its own fixtures; the biggest hits play the whole rig.")),
        _ => null,
    };

    /// `off`: switches the program off, for one switched on by hand (null: none, e.g. a film score's own).
    /// `turningOff`: Turn Off was pressed and the program still plays (the tracks are planned again): what to say.
    public static FrameworkElement? Build(string program, Action? off = null, string? turningOff = null)
    {
        if (Look(program) is not { } look) return null;
        var white = Tint.Brush(Tint.White);
        var title = UI.Text(look.Title, Font.Callout).Foreground(white);
        title.FontWeight = FontWeights.Black;
        title.CharacterSpacing = 115;  // tracking 1.5 pt at 13 pt
        var gradient = new LinearGradientBrush { StartPoint = new Point(0, 0.5), EndPoint = new Point(1, 0.5) };
        gradient.GradientStops.Add(new GradientStop { Color = Windows.UI.Color.FromArgb(255, 242, 115, 26), Offset = 0 });
        gradient.GradientStops.Add(new GradientStop { Color = Windows.UI.Color.FromArgb(255, 140, 26, 153), Offset = 1 });
        return new Border
        {
            Background = gradient,
            CornerRadius = new CornerRadius(12),
            Padding = new Thickness(12, 9, 12, 9),
            Child = UI.HStack(10,
                UI.Icon(look.Symbol, Theme.Size(Font.Title2)).Foreground(white),
                UI.VStack(1,
                    title.Leading(),
                    UI.Text(look.Line, Font.Caption).Foreground(white).Opacity(0.85).Leading()),
                UI.Spacer(),
                turningOff is not null ? TurningOff(look.Title, turningOff, white) : off is null ? null : OffButton(look.Title, off, white)),
        }.Tooltip(look.Help);
    }

    static Button OffButton(string title, Action off, Brush white)
    {
        var name = System.Globalization.CultureInfo.CurrentCulture.TextInfo.ToTitleCase(title.ToLower());
        var b = new Button
        {
            Content = UI.HStack(5, UI.Icon("xmark", 11).Foreground(white), UI.Text(L("Turn Off"), Font.Caption).Foreground(white)),
            Background = new SolidColorBrush(Windows.UI.Color.FromArgb(51, 255, 255, 255)),
            BorderThickness = new Thickness(0),
            CornerRadius = new CornerRadius(12),
            Padding = new Thickness(9, 4, 9, 4),
            VerticalAlignment = VerticalAlignment.Center,
        }.Tooltip(L("Switch {0} off: back to the show on the beat", name));
        b.Click += (_, _) =>
        {
            // at once, before the engine answers: it says so (the card's rebuild keeps saying it)
            b.IsEnabled = false;
            b.Content = UI.HStack(5, new ProgressRing { IsActive = true, Width = 11, Height = 11, Foreground = white },
                                  UI.Text(L("Turning off…"), Font.Caption).Foreground(white));
            off();
        };
        return b;
    }

    static FrameworkElement TurningOff(string title, string note, Brush white)
    {
        var name = System.Globalization.CultureInfo.CurrentCulture.TextInfo.ToTitleCase(title.ToLower());
        return new Border
        {
            Background = new SolidColorBrush(Windows.UI.Color.FromArgb(31, 255, 255, 255)),
            CornerRadius = new CornerRadius(12),
            Padding = new Thickness(9, 4, 9, 4),
            VerticalAlignment = VerticalAlignment.Center,
            Child = UI.HStack(5, new ProgressRing { IsActive = true, Width = 11, Height = 11, Foreground = white },
                              UI.Text(note, Font.Caption).Foreground(white)),
        }.Tooltip(L("Switching {0} off: the tracks are planned again, the new plan takes over as the next phrase starts", name));
    }
}
