// What's New (after an update, and Help › What's New) and Send Feedback (Help › Send Feedback…): two small windows
// that open each other. Port of mac/Sources/AmadeusDMX/Main/WhatsNewView.swift. The notes are
// release-notes/whats-new.md (AmadeusKit/WhatsNew.cs); feedback goes out as a mail from the person's own mail app
// (AmadeusKit/Feedback.cs).
using Microsoft.UI.Text;
using Microsoft.UI.Xaml.Documents;
using Microsoft.UI.Xaml.Media;

namespace AmadeusDMX;

public sealed partial class WhatsNewWindow : Window
{
    static WhatsNewWindow? _open;

    /// The window (one), with `releases` (newest first), brought to the front.
    public static void Open(AppModel model, IReadOnlyList<ReleaseNotes.Release> releases)
    {
        _open?.Close();
        _open = new WhatsNewWindow(model, releases);
        _open.Closed += (_, _) => _open = null;
        _open.Activate();
    }

    /// Help › What's New: this version and the ones before it.
    public static void OpenAll(AppModel model) => Open(model, ReleaseNotes.Bundled()?.UpTo(model.Updates.Version) ?? []);

    WhatsNewWindow(AppModel model, IReadOnlyList<ReleaseNotes.Release> releases)
    {
        Title = L("What's New");
        Dialog.Dress(this, 560, 560);

        var first = releases.FirstOrDefault();
        var icon = new Image { Width = 56, Height = 56 };
        var ico = Path.Combine(AppContext.BaseDirectory, "Assets", "AmadeusDMX.ico");
        if (File.Exists(ico)) icon.Source = new Microsoft.UI.Xaml.Media.Imaging.BitmapImage(new Uri(ico));
        var header = UI.HStack(14,
            icon,
            UI.VStack(2,
                UI.Text(L("What's New in Amadeus DMX"), Font.Title2).Bold(),
                UI.Text(first is null ? L("Version {0}", model.Updates.Version)
                        : first.IsUnreleased ? L("Coming in the next version") : L("Version {0}", first.Version)).Secondary()),
            UI.Spacer()).Padding(new Thickness(24, 22, 24, 14));

        var list = UI.VStack(18).Padding(24);
        if (releases.Count == 0) list.Children.Add(UI.Text(L("No notes for this version.")).Secondary());
        for (var i = 0; i < releases.Count; i++)
        {
            var r = releases[i];
            var part = UI.VStack(8);
            if (releases.Count > 1)
            {
                var title = UI.Text(r.IsUnreleased ? L("Next version") : i == 0 ? L("Version {0}", r.Version) : r.Version, Font.Headline).Bold();
                part.Children.Add(i == 0 ? title : title.Secondary());
            }
            foreach (var line in ReleaseNotes.LinesFor(r.LinesIn(Strings.Language), ReleaseNotes.Platform.Windows))
            {
                var bullet = UI.Text("•").Secondary();
                bullet.VerticalAlignment = VerticalAlignment.Top;
                part.Children.Add(UI.HStack(8, bullet, Rich(line)));
            }
            list.Children.Add(part);
        }

        var footer = UI.HStack(8,
            UI.Button(L("Send Feedback…"), () => FeedbackWindow.Open(model)),
            UI.Link(L("All Release Notes"), () => Dialogs.OpenURL(HelpLinks.ReleaseNotes)).Margin(8, 0, 0, 0),
            UI.Spacer(),
            UI.Button(L("Continue"), Close).Prominent()).Padding(24, 14);

        Content = Dialog.Layout(header, UI.Scroll(list), footer);
    }

    /// A line with its **bold** and *italic*, wrapping.
    static TextBlock Rich(string line)
    {
        var t = new TextBlock { TextWrapping = TextWrapping.WrapWholeWords };
        foreach (var (text, bold, italic) in ReleaseNotes.Pieces(line))
            t.Inlines.Add(new Run
            {
                Text = text,
                FontWeight = bold ? FontWeights.SemiBold : FontWeights.Normal,
                FontStyle = italic ? Windows.UI.Text.FontStyle.Italic : Windows.UI.Text.FontStyle.Normal,
            });
        Stack.SetGrow(t, true);
        return t;
    }
}

public sealed partial class FeedbackWindow : Window
{
    static FeedbackWindow? _open;

    public static void Open(AppModel model)
    {
        if (_open is null)
        {
            _open = new FeedbackWindow(model);
            _open.Closed += (_, _) => _open = null;
        }
        _open.Activate();
    }

    readonly AppModel _model;
    Feedback.Kind _kind = Feedback.Kind.Problem;
    bool _withDetails = true;
    readonly TextBox _message;
    readonly TextBox _replyTo;
    readonly TextBlock _note;
    readonly FontIcon _noteIcon;
    readonly Stack _noteRow;

    FeedbackWindow(AppModel model)
    {
        _model = model;
        Title = L("Send Feedback");
        Dialog.Dress(this, 560, 700);

        var kinds = new RadioButtons { MaxColumns = 3 };
        foreach (var k in Feedback.Kinds) kinds.Items.Add(UI.Label(k.Symbol(), KindTitle(k)));
        kinds.SelectedIndex = 0;

        _message = new TextBox
        {
            AcceptsReturn = true, TextWrapping = TextWrapping.Wrap, Height = 180,
            PlaceholderText = Prompt(_kind),
        };
        ScrollViewer.SetVerticalScrollBarVisibility(_message, ScrollBarVisibility.Auto);

        var details = UI.Text(string.Join("\n", [.. Details(), .. Logs()]), Font.MonoCaption).Secondary().Selectable().Wrap();
        var detailsCard = UI.Card(details, 8, 6).Visible(false);
        var show = UI.Link(L("Show|verb"), () => { });
        show.Click += (_, _) =>
        {
            var on = detailsCard.Visibility != Visibility.Visible;
            details.Text = string.Join("\n", [.. Details(), .. Logs()]);  // (as it goes now)
            detailsCard.Visible(on);
            show.Content = on ? L("Hide") : L("Show|verb");
        };
        var check = UI.Check(L("Add details about this computer and the show, and the log's last errors"), true, v =>
        {
            _withDetails = v;
            show.IsEnabled = v;
            if (!v) { detailsCard.Visible(false); show.Content = L("Show|verb"); }
        });

        // the app sends it itself through the relay; without one, the person's mail app
        var direct = Feedback.Relay is not null;
        _replyTo = new TextBox { PlaceholderText = L("Your email (optional)") };
        var replyHint = UI.Text(L("Only if you'd like an answer: we use it for nothing else."), Font.Caption).Secondary().Wrap();
        var reply = UI.VStack(4, _replyTo, replyHint).Visible(direct);

        var where = UI.Text(Feedback.Address.Length == 0
            ? L("There is no feedback address in this version yet: copy the message and send it to us another way.")
            : L("It goes from your own mail app to {0}: nothing is sent until you press Send there.", Feedback.Address), Font.Callout)
            .Secondary().Wrap().Visible(!direct);

        // the other way: GitHub's beta report form, for screenshots, videos and files
        var github = UI.HStack(4,
            UI.Text(L("Want to add screenshots or files?"), Font.Callout).Secondary(),
            UI.Link(L("Write a beta report on GitHub…"), OpenBetaReport));

        _noteIcon = UI.Icon("checkmark.circle.fill", 14);
        _note = UI.Text("", Font.Callout).Wrap();
        Stack.SetGrow(_note, true);
        _noteRow = UI.HStack(6, _noteIcon, _note).Visible(false);

        var copy = UI.Button(L("Copy"), () =>
        {
            Copy();
            Note(Feedback.Address.Length == 0 ? L("Copied: paste it wherever you reach us.") : L("Copied: paste it into a mail to {0}.", Feedback.Address), false);
        });
        var mail = UI.Button(L("Open in Mail…"), OpenMail).Visible(!direct);
        if (!direct) mail.Prominent();
        var spinner = new ProgressRing { Width = 18, Height = 18, IsActive = true }.Visible(false);
        Button? send = null;
        var sending = false;
        void Enable()
        {
            var empty = string.IsNullOrWhiteSpace(_message.Text);
            var replyOK = Feedback.IsReplyAddress(_replyTo.Text);
            copy.IsEnabled = !empty;
            mail.IsEnabled = !empty && Feedback.Address.Length > 0;
            if (send is not null) send.IsEnabled = !empty && !sending && replyOK;
            replyHint.Text = replyOK ? L("Only if you'd like an answer: we use it for nothing else.") : L("That email address doesn't look right.");
            if (replyOK) replyHint.Secondary(); else replyHint.Foreground(Tint.Orange);
        }
        send = UI.Button(L("Send"), async () =>
        {
            sending = true;
            spinner.Visible(true);
            _noteRow.Visible(false);
            Enable();
            var error = await Feedback.Send(new Feedback.Submission(_kind, _message.Text, _withDetails ? [.. Details(), .. Logs()] : [],
                                                                     _model.Updates.Version, "Windows", _replyTo.Text));
            sending = false;
            spinner.Visible(false);
            if (error is null)
            {
                _message.Text = "";
                Note(L("Sent. Thank you!"), false);
            }
            else
            {
                mail.Visible(true);  // the relay refused or couldn't be reached: the mail app still can
                Note(L("{0} You can send it from your mail app instead, or copy it.", error.Message), true);
            }
            Enable();
        }).Prominent().Visible(direct);
        _message.TextChanged += (_, _) => Enable();
        _replyTo.TextChanged += (_, _) => Enable();
        kinds.SelectionChanged += (_, _) =>
        {
            if (kinds.SelectedIndex >= 0) _kind = Feedback.Kinds[kinds.SelectedIndex];
            _message.PlaceholderText = Prompt(_kind);
            details.Text = string.Join("\n", [.. Details(), .. Logs()]);
            _noteRow.Visible(false);
        };
        Enable();

        var body = UI.VStack(14,
            UI.VStack(2,
                UI.Text(L("Send Feedback"), Font.Title2).Bold(),
                UI.Text(L("Something went wrong, or something you like? Tell us: every message is read.")).Secondary().Wrap()),
            kinds,
            _message,
            reply,
            UI.VStack(6, UI.HStack(check, UI.Spacer(), show), detailsCard),
            where,
            github,
            _noteRow).Padding(new Thickness(24, 22, 24, 8));
        var footer = UI.HStack(8,
            UI.Button(L("What's New"), () => WhatsNewWindow.OpenAll(model)),
            UI.Spacer(), copy, mail, spinner, send).Padding(24, 14);
        Content = Dialog.Layout(null, UI.Scroll(body), footer);
    }

    static string KindTitle(Feedback.Kind k) => k switch
    {
        Feedback.Kind.Problem => L("Problem"),
        Feedback.Kind.Compliment => L("Compliment"),
        _ => L("Idea"),
    };

    static string Prompt(Feedback.Kind k) => k switch
    {
        Feedback.Kind.Problem => L("What happened, and what did you expect? Which song or moment, if you know. Did the lights do something odd, or the app?"),
        Feedback.Kind.Compliment => L("What do you like? A look, a moment in a song, the way it works…"),
        _ => L("What would you like Amadeus DMX to do?"),
    };

    string Subject => Feedback.Subject(_kind, _model.Updates.Version, "Windows", _message.Text);
    string BodyText => Text([.. Details(), .. Logs()]);

    string Text(List<string> given)
    {
        var d = _withDetails ? given : [];
        if (_replyTo.Text.Trim() is { Length: > 0 } r) d.Add($"Reply to: {r}");
        return Feedback.Body(_message.Text, d);
    }

    /// A problem comes with what the logs say went wrong: the show's, the last pack install's and
    /// a crash of the app itself (the kept ones when the app was started again since).
    List<string> Logs()
    {
        if (_kind != Feedback.Kind.Problem) return [];
        static Feedback.Log Of(string name, EngineProcess p) => new(name, [.. p.Log.Select(l => ($"{l.Date:HH:mm:ss} {l.Text}", l.IsError))]);
        static Feedback.Log Kept(string name) => new(name, [.. CrashLog.Recent("Amadeus DMX", name + ".log").Select(l => (l, true))]);
        return Feedback.LogDetails([
            Of("show", _model.Engine),
            _model.PackInstall.Log.Count > 0 ? Of("packs", _model.PackInstall) : Kept("packs"),
            Kept("crash")]);
    }

    /// What helps to answer: the version, the computer, what plays. Shown before it goes, and it can be left out.
    List<string> Details()
    {
        var memory = GC.GetGCMemoryInfo().TotalAvailableMemoryBytes / 1_073_741_824.0;
        var out_ = new List<string>
        {
            $"Amadeus DMX {_model.Updates.Version} ({_model.Updates.Build})",
            $"{System.Runtime.InteropServices.RuntimeInformation.OSDescription}, {Cpu() ?? "?"}, {Math.Round(memory)} GB",
        };
        // the set and rig the window shows (the toolbar's "set on rig"), not the files a show last left behind
        if (_model.SelectedSet is { Length: > 0 } set)
        {
            var s = _model.Sets.FirstOrDefault(x => x.Name == set);
            out_.Add($"Set: {set}" + (s is null ? "" : $", {s.FixtureCount} fixtures ({string.Join(", ", s.Models.Select(m => $"{m.Count}× {m.Model}"))})"));
        }
        if (_model.SelectedRig is { Length: > 0 } rig) out_.Add($"Rig: {rig}");
        out_.Add($"Mode: {_model.Mode}" + (_model.EngineRunning ? ", a show is running" : ""));
        return out_;
    }

    static string? Cpu()
    {
        try
        {
            using var k = Microsoft.Win32.Registry.LocalMachine.OpenSubKey(@"HARDWARE\DESCRIPTION\System\CentralProcessor\0");
            return (k?.GetValue("ProcessorNameString") as string)?.Trim();
        }
        catch (Exception) { return null; }
    }

    void Copy()
    {
        var p = new Windows.ApplicationModel.DataTransfer.DataPackage();
        p.SetText(Feedback.PlainText(Subject, BodyText).Replace("\n", "\r\n"));
        Windows.ApplicationModel.DataTransfer.Clipboard.SetContent(p);
    }

    void Note(string text, bool warning)
    {
        _note.Text = text;
        _noteIcon.Glyph = Symbols.Glyph(warning ? "exclamationmark.triangle.fill" : "checkmark.circle.fill");
        _noteIcon.Foreground(warning ? Tint.Orange : Tint.Green);
        _note.Foreground(warning ? Tint.Orange : Tint.Green);
        _noteRow.Visible(true);
    }

    async void OpenBetaReport()
    {
        var windows = Environment.OSVersion.Version.Build >= 22000 ? "Windows 11" : "Windows 10";
        var url = Feedback.BetaReport(_kind, _message.Text, _withDetails ? Details() : [], _model.Updates.Version, windows);
        try { await Windows.System.Launcher.LaunchUriAsync(new Uri(url)); }
        catch (Exception) { }
    }

    async void OpenMail()
    {
        if (Feedback.Mailto(Subject, Text(Details())) is not { } url) return;
        // some mail apps cut a long mailto: (Outlook near 2,000 characters): the whole message is on the clipboard too
        var longOne = url.Length > 1800;
        if (longOne) Copy();
        bool opened;
        try { opened = await Windows.System.Launcher.LaunchUriAsync(new Uri(url)); }
        catch (Exception) { opened = false; }
        if (!opened)
        {
            Copy();
            Note(L("No mail app is set up here. The message is copied: paste it into a mail to {0}.", Feedback.Address), true);
        }
        else Note(longOne ? L("Your mail app has the message: press Send there. If it is cut short, paste: it is copied too.")
                          : L("Your mail app has the message: press Send there. Thank you!"), false);
    }
}

/// The two windows' frame: icon, backdrop, size, not maximisable; a header, a scrolling middle and a footer.
static class Dialog
{
    public static void Dress(Window w, double width, double height)
    {
        var icon = Path.Combine(AppContext.BaseDirectory, "Assets", "AmadeusDMX.ico");
        if (File.Exists(icon)) w.AppWindow.SetIcon(icon);
        w.SystemBackdrop = new MicaBackdrop();
        WindowFit.Open(w, width, height);
        if (w.AppWindow.Presenter is Microsoft.UI.Windowing.OverlappedPresenter p) p.IsMaximizable = false;
    }

    public static Grid Layout(FrameworkElement? header, FrameworkElement middle, FrameworkElement footer)
    {
        var g = new Grid();
        UIElement?[] rows = [header, header is null ? null : UI.Divider(), middle, UI.Divider(), footer];
        var r = 0;
        foreach (var e in rows)
        {
            if (e is null) continue;
            g.RowDefinitions.Add(new RowDefinition { Height = e == middle ? new GridLength(1, GridUnitType.Star) : GridLength.Auto });
            Grid.SetRow((FrameworkElement)e, r++);
            g.Children.Add(e);
        }
        return g;
    }
}
