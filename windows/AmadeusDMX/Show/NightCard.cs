// The night (the show arc, live mode): the countdown, the stage the music is in, and the knobs the arc turns
// over the night. Any knob can be taken over (it then stays where you put it) and given back (Auto).
// The engine does the work (amadeus/show/arc.py); this card only shows it and sends what you change.
//
// The arc comes with every feed update (5 times a second): the card is built again only when its shape changes
// (opened, the arc switched on or off, other stages or events); everything else moves in place, so a slider
// being dragged or a menu being open is never pulled away.
using Microsoft.UI.Text;
using Microsoft.UI.Xaml.Controls.Primitives;
using Microsoft.UI.Xaml.Input;
using Microsoft.UI.Xaml.Media;

namespace AmadeusDMX;

/// `docked`: in the show's side column (the Night tab): always open, as tall as the column, no glass of its own.
public sealed class NightCard(AppModel model, bool docked = false)
{
    bool _open = Defaults.Standard.Bool("nightCardOpen");
    bool Open => docked || _open;
    bool _knobsOpen = Defaults.Standard.Bool("nightCardKnobsOpen");
    bool _hazeOpen = Defaults.Standard.Bool("nightCardHazeOpen");
    bool _songsOpen = Defaults.Standard.Bool("nightCardSongsOpen");
    /// The night's setup: null follows the night (open until it starts, folded after); a click decides it.
    bool? _nightOpen;
    FrameworkElement? _header;
    string? _shape;
    readonly List<Action<ArcStatus>> _updates = [];
    readonly Stack _body = UI.VStack(docked ? 16 : 10);
    FrameworkElement? _card;
    ScrollViewer? _scroll;
    double _room = double.PositiveInfinity;
    // said for a few seconds when the night starts: the stage it went to
    readonly TextBlock _noticeText = UI.Text("", Font.Caption).Bold().Foreground(Tint.Orange).Wrap();
    Stack? _notice;
    bool? _wasStandingBy;
    ArcStatus? _last;
    int _noticeTurn;

    // the header
    readonly FontIcon _moon = UI.Icon("moon.stars").Secondary();
    readonly TextBlock _title = UI.Text("", Font.Headline);
    readonly FontIcon _hand = UI.Icon("hand.raised.fill", Theme.Size(Font.Caption)).Foreground(Tint.Orange);
    readonly FontIcon _fog = UI.Icon("cloud.fog.fill", Theme.Size(Font.Caption)).Foreground(Tint.Orange);
    readonly FontIcon _sparkles = UI.Icon("metronome", Theme.Size(Font.Caption)).Foreground(Tint.Orange);
    readonly FontIcon _joe = UI.Icon("figure.walk", Theme.Size(Font.Caption)).Foreground(Tint.Orange);
    readonly FontIcon _star = UI.Icon("star.circle.fill", Theme.Size(Font.Caption)).Foreground(Tint.Orange);
    readonly TextBlock _clock = UI.Text("", Font.Caption).Secondary();
    readonly TextBlock _countdown = UI.Text("", Font.Title2).Bold();
    readonly FontIcon _chevron = UI.Icon("chevron.down").Secondary();

    ArcStatus? Arc => model.Feed.Arc;

    void Send(Dictionary<string, object> message) => model.Feed.Send(message);

    public FrameworkElement Build()
    {
        var headerRow = UI.HStack(10,
            _moon,
            UI.VStack(1, UI.HStack(5, _title, _sparkles, _star, _joe, _fog, _hand).Leading(), _clock.Leading()),
            UI.Spacer(8),
            _countdown,
            docked ? null : _chevron);
        FrameworkElement header = headerRow;
        if (!docked)  // docked, the card is always open: its header is no fold button
        {
            var button = new Button
            {
                Content = headerRow,
                HorizontalAlignment = HorizontalAlignment.Stretch,
                HorizontalContentAlignment = HorizontalAlignment.Stretch,
            }.Borderless();
            button.Padding = new Thickness(0);
            button.Click += (_, _) =>
            {
                _open = !_open;
                Defaults.Standard.Set("nightCardOpen", _open);
                Refresh();
            };
            header = button;
        }
        _header = header;
        _chevron.RenderTransformOrigin = new Windows.Foundation.Point(0.5, 0.5);
        var noticeIcon = UI.Icon("play.fill", Theme.Size(Font.Caption)).Foreground(Tint.Orange);
        noticeIcon.VerticalAlignment = VerticalAlignment.Top;
        noticeIcon.Margin = new Thickness(0, 2, 0, 0);
        _notice = UI.HStack(6, noticeIcon, _noticeText.Grow());
        _notice.Visible(false);
        // the header stays; what's under it scrolls when the page is shorter than the open card (a laptop screen):
        // the Show page says how tall the card may be (Room), the body gets what's left under the header
        _scroll = UI.Scroll(_body);
        if (docked)  // the column's height: the body scrolls in what's under the header
        {
            _body.Padding = new Thickness(0, 0, 0, 14);
            _card = UI.VStack(10, header, _notice, _scroll.Grow()).Padding(14, 0);
            return _card.Bind(model.Feed, [nameof(LiveFeed.Arc), nameof(LiveFeed.TimecodeSongs)], _ => Refresh());
        }
        header.SizeChanged += (_, _) => FitBody();
        _notice.SizeChanged += (_, _) => FitBody();
        _card = ShowUI.Glass(UI.VStack(10, header, _notice, _scroll));
        return _card.Bind(model.Feed, [nameof(LiveFeed.Arc), nameof(LiveFeed.TimecodeSongs)], _ => Refresh());
    }

    /// How tall the card may be (the Show page's room above the timeline): its body scrolls in what's left.
    public double Room
    {
        get => _room;
        set { if (Math.Abs(value - _room) < 0.5) return; _room = value; FitBody(); }
    }

    void FitBody()
    {
        if (_scroll is null || _header is null || docked) return;
        // the glass's padding (14) and border (1) above and below, the header, the notice and the gaps (10)
        var used = 30 + _header.ActualHeight + 10 + (_notice is { Visibility: Visibility.Visible } n ? n.ActualHeight + 10 : 0);
        _scroll.MaxHeight = Math.Max(80, _room - used);
    }

    void Refresh()
    {
        if (Arc is not { } arc || _card is null) return;
        if (_wasStandingBy is { } before && before != arc.StandingBy) _nightOpen = null;   // started or ended: the setup follows the night again
        var shape = $"{Open}|{_knobsOpen}|{_hazeOpen}|{NightOpen(arc)}|{arc.On}|{arc.Hazers > 0}|{arc.Uplighters > 0 && arc.UncleJoe is not null}|{_songsOpen}|{(model.Feed.TimecodeSongs is { } ts ? string.Join(",", ts) : "none")}|{arc.Level is not null}|{arc.Levels}|{string.Join(",", (arc.Prefs ?? []).Select(p => $"{p.Name}={string.Join("/", p.Steps)}"))}|{string.Join(",", (arc.NamedShows ?? []).Select(n => $"{n.Key}={n.Title}={n.Genre}"))}|{string.Join(",", arc.Stages.Select(s => string.Join("=", s)))}|{string.Join(",", arc.Events.Select(e => string.Join("=", e)))}";
        if (shape != _shape)
        {
            _shape = shape;
            BuildBody(arc);
            if (!docked)
            {
                _card.Width = 340;
                _header?.Tooltip(_open ? L("Close the night's card: the stage and the intensity stay")
                    : L("Open the night: the timecode songs, the knobs the show arc turns, the haze and the night's length"));
                _chevron.RenderTransform = new RotateTransform { Angle = _open ? 180 : 0 };
            }
        }
        UpdateHeader(arc);
        foreach (var u in _updates) u(arc);
        // the night started (here or from another screen): say where it went
        if (_wasStandingBy is { } was && Night.StartedNotice(was, arc) is { } notice) Notice(notice);
        // the music moved the night on by itself: say where to
        else if (_last is { } last && Night.MovedOnNotice(last, arc) is { } moved) Notice(moved);
        _wasStandingBy = arc.StandingBy;
        _last = arc;
    }

    async void Notice(string text)
    {
        var turn = ++_noticeTurn;
        _noticeText.Text = text;
        _notice?.Visible(true);
        await Task.Delay(TimeSpan.FromSeconds(Night.NoticeSeconds));
        if (turn == _noticeTurn) _notice?.Visible(false);
    }

    void UpdateHeader(ArcStatus arc)
    {
        _moon.Glyph = Symbols.Glyph(arc.On ? "moon.stars" : "moon.zzz");
        _title.Text = Night.Title(arc);
        _hand.Visible(arc.Manual.Count > 0).Tooltip(Night.HeldHelp(arc));
        _joe.Visible(arc.UncleJoe == true && arc.Uplighters > 0).Tooltip(L("Uncle Joe: the uplighting stays lit"));
        _fog.Visible(arc.Haze is not null).Tooltip(L("You push the haze"));
        _sparkles.Visible(arc.Timecode == true).Tooltip(L("Timecode: this song plays from a show written for it"));
        _star.Visible(arc.NamedShow is not null).Tooltip(arc.NamedShow is { } named ? L("Named show: {0}", named.Title) : "");
        _clock.Text = Night.Clock(arc);
        var left = Night.Countdown(arc);
        _countdown.Visible(left is not null);
        _countdown.Text = left ?? "";
        _countdown.Foreground(Night.Over(arc) ? Tint.Brush(Tint.Orange) : Theme.Brush("TextFillColorPrimaryBrush"));
        _countdown.Tooltip(Night.Over(arc) ? L("Over the night's length") : L("Left of the night"));
    }

    void BuildBody(ArcStatus arc)
    {
        _body.Children.Clear();
        _updates.Clear();
        // what is reached for most, there without opening the card: the stage and the intensity
        _body.Children.Add(arc.On ? StageRow(arc) : ArcOffRow());
        if (arc.Level is not null) _body.Children.Add(LevelRow(arc));
        _body.Children.Add(ReplanLine());
        _body.Visible(_body.Children.Count > 0);
        if (!Open) return;
        // live: what is touched during the night
        if (arc.Hazers > 0)
        {
            var push = UI.Button(L("Push"), PushHaze).Small()
                .Tooltip(L("Run the hazers at the output set under Haze, then keep the room that hazy"));
            _updates.Add(a => push.Content = a.Haze is null ? L("Push") : L("Push Again"));
            _body.Children.Add(Fold(L("Haze"), "cloud.fog", Night.HazeSummary, a => a.Haze is not null,
                _hazeOpen, () => { _hazeOpen = !_hazeOpen; Defaults.Standard.Set("nightCardHazeOpen", _hazeOpen); },
                () => [HazeRow()], push));
        }
        if (arc.On) _body.Children.Add(HeatRow());
        _body.Children.Add(UI.Divider());
        // taste, changed now and then: open, a section each
        if (arc.Prefs is { Count: > 0 } prefs)
        {
            _body.Children.Add(PrefsRows(prefs));
            _body.Children.Add(UI.Divider());
        }
        _body.Children.Add(SectionTitle(L("Show")));
        if (model.Feed.TimecodeSongs is { } songs)
            _body.Children.Add(Fold(L("Timecode Songs"), "metronome", _ => Night.TimecodeSongsSummary(songs), _ => false,
                _songsOpen, () => { _songsOpen = !_songsOpen; Defaults.Standard.Set("nightCardSongsOpen", _songsOpen); },
                () => [TimecodeSongs(songs)]));
        if (arc.NamedShows is { Count: > 0 } shows) _body.Children.Add(NamedShowRow(shows));
        if (arc.Uplighters > 0 && arc.UncleJoe is not null) _body.Children.Add(UncleJoeRow());
        _body.Children.Add(UI.Divider());
        // setup: open until the night starts, folded after
        _body.Children.Add(Fold(L("Night"), "calendar", Night.NightSummary, _ => false,
            NightOpen(arc), () => _nightOpen = !NightOpen(Arc ?? arc),
            () => [NightSettings(arc)]));
        // the arc's own knobs: hardly ever touched, last
        if (arc.On)
        {
            _body.Children.Add(KnobsHeader());
            if (_knobsOpen)
                foreach (var (title, knobs) in Knob.Sections)
                {
                    _body.Children.Add(SectionTitle(title).Margin(0, 2, 0, 0));
                    foreach (var k in knobs) _body.Children.Add(KnobRow(k));
                }
        }
    }

    /// A small capital heading over a part of the card.
    static TextBlock SectionTitle(string text) => UI.Text(text.ToUpperInvariant(), Font.Caption2).Bold().Secondary().Leading();

    bool NightOpen(ArcStatus arc) => _nightOpen ?? arc.StandingBy;

    // MARK: a part of the card folded to one line (its title and what it is set to); an accessory (Push) stays
    // reachable folded

    UIElement Fold(string title, string symbol, Func<ArcStatus, string> summary, Func<ArcStatus, bool> accent,
                   bool open, Action toggle, Func<UIElement[]> content, FrameworkElement? accessory = null)
    {
        var icon = UI.Icon(symbol).Frame(width: 18);
        var line = UI.Text("", Font.Caption).Lines(1);
        line.TextTrimming = TextTrimming.CharacterEllipsis;
        line.Visible(!open);
        var chevron = UI.Icon("chevron.down", Theme.Size(Font.Caption)).Secondary();
        chevron.RenderTransformOrigin = new Windows.Foundation.Point(0.5, 0.5);
        chevron.RenderTransform = new RotateTransform { Angle = open ? 180 : 0 };
        var b = new Button
        {
            Content = UI.HStack(8, icon, UI.Text(title, Font.Callout).Bold(), line.Grow(), chevron),
            HorizontalAlignment = HorizontalAlignment.Stretch,
            HorizontalContentAlignment = HorizontalAlignment.Stretch,
        }.Borderless();
        b.Padding = new Thickness(0);
        b.Click += (_, _) => { toggle(); Refresh(); };
        _updates.Add(a =>
        {
            var on = accent(a);
            icon.Foreground(on ? Tint.Brush(Tint.Accent) : Theme.Brush("TextFillColorSecondaryBrush"));
            line.Text = summary(a);
            line.Foreground(on ? Tint.Brush(Tint.Orange) : Theme.Brush("TextFillColorSecondaryBrush"));
        });
        var stack = UI.VStack(12, accessory is null ? b : UI.HStack(8, b.Grow(), accessory));
        if (open) foreach (var c in content()) stack.Children.Add(c);
        return stack;
    }

    /// The haze push from the fold's header, at what is set under Haze (the same settings HazeRow keeps).
    void PushHaze()
    {
        var (level, seconds, every) = HazeSettings();
        Send(ArcMessage.Haze(level / 100, seconds, every));
    }

    static (double Level, int Seconds, int Every) HazeSettings() => (
        Defaults.Standard.Contains("hazePushLevel") ? Defaults.Standard.Double("hazePushLevel") : 50,
        Defaults.Standard.Contains("hazePushSeconds") ? Defaults.Standard.Integer("hazePushSeconds") : 30,
        Defaults.Standard.Contains("hazePushEvery") ? Defaults.Standard.Integer("hazePushEvery") : 30);

    // MARK: a knob

    UIElement KnobRow(Knob knob)
    {
        var draft = new KnobDraft();
        var value = UI.Text("", Font.Caption).Secondary().Frame(width: 34);
        value.TextAlignment = TextAlignment.Right;
        var auto = UI.Button(L("Auto"), () => Send(ArcMessage.Auto(knob.Id))).Borderless().Font(Font.Caption);
        FrameworkElement control;
        if (knob.Toggle)
        {
            var toggle = UI.Toggle("", Night.KnobLevel(knob, Arc!) >= 0.5, on => Send(ArcMessage.Knob(knob.Id, on ? 1.0 : 0.0)));
            control = UI.HStack(toggle, UI.Spacer()).Grow();
            _updates.Add(arc => toggle.SetOn(Night.KnobLevel(knob, arc) >= 0.5));
        }
        else
        {
            var slider = UI.Slider(Night.KnobLevel(knob, Arc!), 0, 1, v =>
            {
                draft.Move(v);
                if (Arc is { } a) value.Text = Night.KnobValue(knob, a, v);
                Send(ArcMessage.Knob(knob.Id, v));
            });
            // the drag ended: the arc's value counts again (Swift's onEditingChanged)
            var ended = new PointerEventHandler((_, _) => draft.End());
            slider.AddHandler(UIElement.PointerCaptureLostEvent, ended, true);
            slider.AddHandler(UIElement.PointerReleasedEvent, ended, true);
            slider.LostFocus += (_, _) => draft.End();
            control = slider.Grow();
            _updates.Add(arc =>
            {
                var v = draft.Shown(Night.KnobLevel(knob, arc));
                if (draft.Draft is null) slider.SetValueQuietly(v);
                value.Text = Night.KnobValue(knob, arc, v);
            });
        }
        var row = UI.HStack(8,
            UI.Icon(knob.Symbol).Secondary().Frame(width: 18),
            UI.Text(knob.Title, Font.Callout).Lines(1).Frame(width: 110),
            control,
            knob.Toggle ? null : value,
            auto);
        _updates.Add(arc =>
        {
            var manual = arc.Manual.Contains(knob.Id);
            auto.IsEnabled = manual;
            auto.FontWeight = manual ? FontWeights.Normal : FontWeights.SemiBold;
            auto.Foreground(manual ? Theme.Brush("TextFillColorSecondaryBrush") : Tint.Brush(Tint.Accent));
            auto.Tooltip(manual ? L("Give this knob back to the show arc") : L("The show arc turns this knob"));
            row.Tooltip(Night.KnobHelp(knob, arc));
        });
        return row;
    }

    // MARK: the songs that play as a timecode show, each switched on at its deck: which have their show for this set
    // on this rig, and off again here (also for a song on no deck)

    UIElement TimecodeSongs(IReadOnlyList<TimecodeSong> songs)
    {
        if (songs.Count == 0)
            return UI.Text(L("No songs yet. Switch on Timecode Show at a song's deck: that song plays as a timecode show from then on, all others as usual."), Font.Caption).Secondary().Wrap().Leading();
        return UI.VStack(8, [.. songs.Select(song =>
        {
            var title = UI.Text(GenreArt.TitleParts(song.Title).Title, Font.Callout).Lines(1);
            title.TextTrimming = TextTrimming.CharacterEllipsis;
            title.Tooltip(song.Title);
            var toggle = UI.Toggle("", true, on => { if (!on) Send(TimecodeMessage.Off(song)); });
            Microsoft.UI.Xaml.Automation.AutomationProperties.SetName(toggle, L("Timecode for {0}", song.Title));
            return (UIElement)UI.HStack(8, UI.VStack(1, title.Leading(), UI.Text(Night.TimecodeSongLine(song), Font.Caption).Secondary().Leading()).Grow(),
                toggle.Tooltip(L("Switch timecode off for this song. Its written show is kept.")));
        })]);
    }

    // MARK: the operator's intensity level: how hard the show plays, 1 … 5. 2 is the show as designed; 1 a step
    // gentler; 3, 4 and 5 ever harder, 5 with a lot of strobing and very fast waves through the rig

    UIElement LevelRow(ArcStatus arc)
    {
        var icon = UI.Icon("flame").Frame(width: 18);
        var status = UI.Text("", Font.Caption);
        var levels = Enumerable.Range(1, Math.Max(arc.Levels ?? 5, 1)).ToList();
        var picker = UI.Segmented(levels, arc.Level ?? 2, l => l.ToString(), l => Send(ArcMessage.Level(l)));
        _updates.Add(a =>
        {
            var level = a.Level ?? 2;
            foreach (var b in picker.Children.OfType<ToggleButton>()) b.IsChecked = b.Tag is int t && t == level;
            status.Text = a.Ambience && a.Timecode != true ? L("Rests while Ambience is on") : Night.LevelStatus(level);
            var tint = level > 2 ? Tint.Brush(Tint.Orange) : Theme.Brush("TextFillColorSecondaryBrush");
            status.Foreground(tint);
            icon.Foreground(tint);
        });
        var title = UI.Text(L("Intensity"), Font.Callout).Bold().Frame(width: 62);
        // one line, there in the closed card too; what the level does is said in the open card
        var row = UI.HStack(8, icon, title, picker.Grow());
        status.Visible(Open);
        return UI.VStack(4, row, status.Wrap().Leading().Margin(26, 0, 0, 0)).Tooltip(Night.LevelHelp);
    }

    // MARK: a change on its way to the lights: the tracks being planned again, then the playing track's new plan
    // waiting for the next phrase (it takes over as the phrase starts: the phrase change is the transition)

    UIElement ReplanLine()
    {
        var clock = UI.Icon("clock").Frame(width: 18);
        clock.Foreground(Theme.Brush("TextFillColorSecondaryBrush"));
        var spin = UI.HStack(0, UI.Spinner(12)).Frame(width: 18);
        var text = UI.Text("", Font.Caption).Secondary();
        var line = UI.HStack(8, clock, spin, text).Tooltip(Night.ReplanHelp);
        _updates.Add(a =>
        {
            line.Visible(a.Replan is not null);
            if (a.Replan is not { } r) return;
            clock.Visible(r.State == "waiting");
            spin.Visible(r.State != "waiting");
            text.Text = Night.ReplanText(r);
        });
        return line;
    }

    // MARK: the operator's show preferences (amadeus/show/prefs.py): their taste for the whole night, a row of
    // buttons each, Auto the show's own way. The arc still turns the night within them. Not in a timecode show.

    UIElement PrefsRows(IReadOnlyList<ShowPref> prefs)
    {
        // the section's heading; Back to Auto stands at its right while a preference is changed
        var back = UI.Link(L("Back to Auto"), () => Send(ArcMessage.Prefs((Arc?.Prefs ?? prefs).ToDictionary(p => p.Name, p => p.Default))));
        var header = UI.HStack(6, SectionTitle(L("Preferences")), UI.Spacer(), back);
        var stack = UI.VStack(12, header);
        _updates.Add(a => back.Visible((a.Prefs ?? []).Any(p => !p.IsDefault)));
        foreach (var pref in prefs)
        {
            var name = pref.Name;
            var icon = UI.Icon(name switch { "movement" => "wind", "sequencing" => "square.grid.3x3", "ambience" => "moon.haze", _ => "slider.horizontal.3" }).Frame(width: 18);
            var status = UI.Text("", Font.Caption).Secondary();
            var picker = UI.Segmented(pref.Steps, pref.Value, Night.PrefStep,
                v => Send(ArcMessage.Prefs(new Dictionary<string, string> { [name] = v })));
            _updates.Add(a =>
            {
                if (a.Prefs?.FirstOrDefault(p => p.Name == name) is not { } now) return;
                foreach (var b in picker.Children.OfType<ToggleButton>()) b.IsChecked = b.Tag is string t && t == now.Value;
                status.Text = Night.PrefStatus(now, a.Timecode == true, a.Ambience);
                icon.Foreground(now.IsDefault ? Theme.Brush("TextFillColorSecondaryBrush") : Theme.Brush("AccentFillColorDefaultBrush"));
            });
            var title = UI.Text(Night.PrefTitle(name), Font.Callout).Bold().Frame(width: 86);
            var row = UI.HStack(8, icon, title, picker.Grow());
            stack.Children.Add(UI.VStack(3, row, status.Wrap().Leading().Margin(26, 0, 0, 0)).Tooltip(Night.PrefHelp(name)));
        }
        return stack;
    }

    // MARK: the DJ's named show: a fixed style for their whole set (Prydz Tomorrow …), per genre; None: the house
    // style of each track's genre. The tracks are planned again in the background when it changes.

    UIElement NamedShowRow(IReadOnlyList<NamedShow> shows)
    {
        var icon = UI.Icon("star.circle").Frame(width: 18);
        var status = UI.Text("", Font.Caption);
        var label = UI.Text(L("None"), Font.Caption);
        var picker = UI.MenuButton(label, () =>
        {
            var named = Arc?.Named ?? "";
            var menu = UI.Menu(UI.Choice(L("None"), "named", named == "", () => Send(ArcMessage.Named(""))));
            foreach (var genre in Night.NamedShowGenres(shows))
            {
                menu.Items.Add(UI.Separator());
                menu.Items.Add(UI.Note(Formatting.Capitalized(genre)));
                foreach (var show in shows.Where(s => s.Genre == genre))
                    menu.Items.Add(UI.Choice(show.Title, "named", named == show.Key, () => Send(ArcMessage.Named(show.Key))));
            }
            return menu;
        }).Small();
        _updates.Add(a =>
        {
            label.Text = a.NamedShow?.Title ?? L("None");
            status.Text = Night.NamedShowStatus(a);
            var tint = Night.NamedShowPlaying(a) ? Tint.Brush(Tint.Orange) : Theme.Brush("TextFillColorSecondaryBrush");
            status.Foreground(tint);
            icon.Foreground(tint);
        });
        var title = UI.Text(L("Named Show"), Font.Callout).Bold();
        return UI.HStack(8, icon, UI.VStack(1, title.Leading(), status.Wrap().Leading()).Grow(), picker)
            .Tooltip(Night.NamedShowHelp);
    }

    // MARK: Uncle Joe: the wall uplighting never goes dark, all night (engine/uplights.py): nobody walking to the
    // toilets in a blackout trips over a chair. The uplighters still play the music, by changing colour.

    UIElement UncleJoeRow()
    {
        var icon = UI.Icon("figure.walk").Frame(width: 18);
        var status = UI.Text("", Font.Caption);
        var toggle = UI.Toggle("", Arc?.UncleJoe == true, v => Send(ArcMessage.UncleJoe(v)));
        _updates.Add(a =>
        {
            var on = a.UncleJoe == true;
            toggle.SetOn(on);
            status.Text = L("Keep Uncle Joe from tripping in the dark: turn on so the uplights never go dim during the night");
            var tint = on ? Tint.Brush(Tint.Orange) : Theme.Brush("TextFillColorSecondaryBrush");
            status.Foreground(tint);
            icon.Foreground(tint);
        });
        var title = UI.Text(L("Uncle Joe"), Font.Callout).Bold();
        return UI.HStack(8, icon, UI.VStack(1, title.Leading(), status.Wrap().Leading()).Grow(), toggle)
            .Tooltip(L("Keeps the uplighting round the walls on all night, so a guest walking to the toilets never ends up in the dark. The uplights still move with the music: the rhythm and the variation play as colour, they just never go dim or dark."));
    }

    // MARK: the haze push: the hazers at a level for a while (to fill the room), then the room kept that hazy
    // with bursts at that level until given back (Auto). Push itself is on the Haze line, reachable folded.

    UIElement HazeRow()
    {
        var (level, seconds, every) = HazeSettings();
        var pct = UI.Text($"{Num.Round(level)} %", Font.Caption).Secondary().Frame(width: 40);
        pct.TextAlignment = TextAlignment.Right;
        var slider = UI.Slider(level, 5, 100, v =>
        {
            pct.Text = $"{Num.Round(v)} %";
            Defaults.Standard.Set("hazePushLevel", v);
        }, step: 5);
        var output = UI.HStack(8,
            UI.Icon("cloud.fog").Secondary().Frame(width: 18),
            UI.Text(L("Output"), Font.Callout).Frame(width: 110),
            slider.Grow(),
            pct).Tooltip(L("How hard the hazers run while you push: a level at which yours make haze"));
        var stepper = Form.Stepper(seconds, 5, 600, n => $"{n} s", n =>
        {
            Defaults.Standard.Set("hazePushSeconds", n);
        }, step: 5);
        var time = UI.HStack(8,
            UI.Icon("timer").Secondary().Frame(width: 18),
            UI.Text(L("For"), Font.Callout).Frame(width: 110),
            stepper.Grow()).Tooltip(L("How long the push runs: long enough to fill the room"));
        var everyStepper = Form.Stepper(every, 10, 600, n => $"{n} s", n =>
        {
            Defaults.Standard.Set("hazePushEvery", n);
        }, step: 5);
        var again = UI.HStack(8,
            UI.Icon("repeat").Secondary().Frame(width: 18),
            UI.Text(L("Then every"), Font.Callout).Frame(width: 110),
            everyStepper.Grow()).Tooltip(L("How often a short burst at this output tops the haze up: shorter when the room loses it fast"));
        var status = UI.Text("", Font.Caption);
        var auto = UI.Button(L("Auto"), () => Send(ArcMessage.HazeAuto())).Borderless().Font(Font.Caption);
        _updates.Add(a =>
        {
            status.Text = Night.HazeStatus(a);
            status.Foreground(a.Haze is null ? Theme.Brush("TextFillColorSecondaryBrush") : Tint.Brush(Tint.Orange));
            auto.IsEnabled = a.Haze is not null;
            auto.Tooltip(a.Haze is null ? L("The show hazes by itself") : L("Give the haze back to the show"));
        });
        return UI.VStack(6, output, time, again, UI.HStack(status, UI.Spacer(), auto));
    }

    // MARK: the stage the night is in, as a menu of the event's stages: pick one to go there now; Hold keeps the
    // night in it. What the menu shows is the stage the show plays in right now. Until the night is started the
    // show stays in the stage picked here, and Start Night stands where Hold does.

    UIElement StageRow(ArcStatus arc)
    {
        var stages = arc.Stages.Select(s => (Key: s.Count > 0 ? s[0] : "", Title: s.Count > 0 ? s[^1] : "")).ToList();
        var picker = UI.Picker(stages, stages.FirstOrDefault(s => s.Key == arc.Stage), s => s.Title, s => Send(ArcMessage.Stage(s.Key)));
        picker.MinWidth = 0;
        var icon = UI.Icon("pin.fill").Frame(width: 18);
        var hold = new ToggleButton { Content = L("Hold") }.Small();
        hold.Click += (_, _) => Send(ArcMessage.Lock(hold.IsChecked == true));
        var start = UI.Button(L("Start Night"), () => Send(ArcMessage.Start()), "play.fill").Small().Prominent();
        var held = UI.Text("", Font.Caption);
        held.Visible(Open);
        _updates.Add(a =>
        {
            picker.Select(stages.FirstOrDefault(s => s.Key == a.Stage));
            picker.Tooltip(Night.StageHelp(a));
            start.Visible(a.StandingBy);
            start.Tooltip(Night.StartHelp(a));
            hold.Visible(!a.StandingBy);
            hold.IsChecked = a.Locked;
            hold.Tooltip(a.Locked ? L("Held: the arc stays in this stage. Click to let the music decide again")
                : L("Keep the night in this stage until you let go"));
            var tint = a.Locked || a.IsPicked ? Tint.Brush(Tint.Orange) : Theme.Brush("TextFillColorSecondaryBrush");
            icon.Foreground(tint);
            held.Text = Night.StageNote(a);
            held.Foreground(tint);
        });
        var title = UI.Text(L("Stage"), Font.Callout).Bold().Frame(width: 62);
        return UI.VStack(4, UI.HStack(8, icon, title, picker.Grow(), start, hold), held.Leading().Margin(26, 0, 0, 0));
    }

    // MARK: the show arc switched off: said where the stage would be, with the way back on (then Start Night is there)

    UIElement ArcOffRow()
    {
        var turnOn = UI.Button(L("Turn On"), () => Send(ArcMessage.Enabled(true))).Small().Prominent()
            .Tooltip(L("Switch the show arc on: the night gets its stages, from warm-up to finale, and Start Night appears"));
        var text = UI.VStack(1,
            UI.Text(L("Show arc is off"), Font.Callout).Bold(),
            UI.Text(L("Every track plays as the director made it, no night"), Font.Caption).Secondary().Wrap());
        return UI.HStack(8, UI.Icon("moon.zzz").Secondary().Frame(width: 18), text.Grow(), turnOn);
    }

    // MARK: the knobs the show arc turns, folded away until asked for: they are set once, not played

    UIElement KnobsHeader()
    {
        var held = UI.Text("", Font.Caption);
        var chevron = UI.Icon("chevron.down", Theme.Size(Font.Caption)).Secondary();
        chevron.RenderTransformOrigin = new Windows.Foundation.Point(0.5, 0.5);
        chevron.RenderTransform = new RotateTransform { Angle = _knobsOpen ? 180 : 0 };
        var b = new Button
        {
            Content = UI.HStack(8,
                UI.Icon("slider.horizontal.3").Secondary().Frame(width: 18),
                UI.Text(L("Knobs"), Font.Callout).Bold(),
                held,
                UI.Spacer(),
                chevron),
            HorizontalAlignment = HorizontalAlignment.Stretch,
            HorizontalContentAlignment = HorizontalAlignment.Stretch,
        }.Borderless().Tooltip(L("The knobs the show arc turns over the night: what is in play, the character, the reaction and the brightness. Take one over and it stays where you put it"));
        b.Padding = new Thickness(0);
        b.Click += (_, _) =>
        {
            _knobsOpen = !_knobsOpen;
            Defaults.Standard.Set("nightCardKnobsOpen", _knobsOpen);
            Refresh();
        };
        _updates.Add(a =>
        {
            held.Text = a.Manual.Count == 0 ? L("the show arc turns them") : L("you hold {0}", a.Manual.Count);
            held.Foreground(a.Manual.Count == 0 ? Theme.Brush("TextFillColorSecondaryBrush") : Tint.Brush(Tint.Orange));
        });
        return b;
    }

    // MARK: how hot the mix runs (what the stages are detected from)

    UIElement HeatRow()
    {
        var heat = UI.Progress(0);
        heat.Foreground = Tint.Brush(Tint.Orange);
        var trend = UI.Icon("arrow.right", Theme.Size(Font.Caption)).Secondary();
        var bpm = UI.Text("", Font.Caption).Secondary();
        var row = UI.HStack(8,
            UI.Icon("thermometer.medium").Secondary().Frame(width: 18),
            UI.Text(L("Music heat"), Font.Callout).Frame(width: 110),
            heat.Grow(),
            trend,
            bpm);
        _updates.Add(a =>
        {
            heat.Value = Math.Clamp(a.Heat, 0, 1);
            trend.Glyph = Symbols.Glyph(Night.HeatSymbol(a));
            bpm.Visible(a.Bpm is not null);
            bpm.Text = a.Bpm is { } b ? $"{Num.Round(b)}" : "";
            row.Tooltip(Night.HeatHelp(a));
        });
        return row;
    }

    // MARK: the event type, the night's length, on/off, and starting or ending the night

    UIElement NightSettings(ArcStatus arc)
    {
        var events = arc.Events.Select(e => (Key: e.Count > 0 ? e[0] : "", Title: e.Count > 0 ? e[^1] : "")).ToList();
        var picker = UI.Picker(events, events.FirstOrDefault(e => e.Key == arc.Event), e => e.Title, e => Send(ArcMessage.Event(e.Key)));
        var eventRow = UI.HStack(8, UI.Text(L("Event"), Font.Callout), picker.Grow())
            .Tooltip(L("What kind of night: it names the stages, sets where in the night they may come, and the character (a wedding: fewer lasers, less smoke)"));

        var length = UI.Text("", Font.Body).Frame(width: 48);
        length.TextAlignment = TextAlignment.Center;
        var minus = UI.IconButton("minus", "", () => { if (Arc is { } a) Send(ArcMessage.Length(a.Length - Night.Step)); }).Borderless();
        var plus = UI.IconButton("plus", "", () => { if (Arc is { } a) Send(ArcMessage.Length(a.Length + Night.Step)); }).Borderless();
        var lengthRow = UI.HStack(8, UI.Text(L("Length"), Font.Callout), UI.Spacer(), minus, length, plus)
            .Tooltip(L("How long the night is: the countdown, and where the warm-up and the finale belong (a quarter of an hour per click)"));

        var on = UI.Check(L("Show arc"), arc.On, v => Send(ArcMessage.Enabled(v))).Tooltip(L("Off: the lights play every track as the director made it, at full"));
        var allAuto = UI.Button(L("All Auto"), () => Send(ArcMessage.Auto("all"))).Small();
        var newNight = UI.Button(Night.NightButton(arc), () => { if (Arc is { } a) Send(Night.NightButtonMessage(a)); }).Small();
        var onRow = UI.HStack(8, on, UI.Spacer(), allAuto, newNight);

        _updates.Add(a =>
        {
            picker.Select(events.FirstOrDefault(e => e.Key == a.Event));
            length.Text = Night.Hm(a.Length);
            minus.IsEnabled = Night.CanShorten(a);
            plus.IsEnabled = Night.CanLengthen(a);
            on.IsChecked = a.On;
            allAuto.Visible(a.Manual.Count > 0);
            newNight.Visible(!a.StandingBy);   // (Start Night stands by the stage, up top)
            newNight.Content = Night.NightButton(a);
            newNight.Tooltip(Night.NightButtonHelp(a));
        });
        return UI.VStack(12, eventRow, lengthRow, onRow);
    }
}
