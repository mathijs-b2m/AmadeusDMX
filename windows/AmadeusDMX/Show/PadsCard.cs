// The expressive pads and the song's feel dial, for a timecode show playing live (amadeus/show/padlive.py).
//
// Four pads, on any MIDI controller (any note: the first four you press while linking become pads 1–4) or the
// keyboard's F G H J. No pad means anything by itself: tap what you feel along the song, the engine reads it
// against the music and writes the song's show again with it at the next section. The lights don't answer a tap.
using System.Runtime.InteropServices;
using Microsoft.UI.Xaml.Input;
using Windows.System;
using static AmadeusDMX.Formatting;

namespace AmadeusDMX;

/// The pads' input: MIDI notes from every input (winmm), and F G H J while the window has the keyboard.
public sealed class PadInput : IDisposable
{
    public static readonly string[] KeyNames = ["F", "G", "H", "J"];
    static readonly Dictionary<VirtualKey, int> Keys = new() { [VirtualKey.F] = 0, [VirtualKey.G] = 1, [VirtualKey.H] = 2, [VirtualKey.J] = 3 };

    public readonly bool[] Down = new bool[4];
    /// Linking: the next distinct MIDI notes become pads 1, 2, 3, 4.
    public int? Linking { get; private set; }
    public int MidiInputs { get; private set; }
    public Action<int, bool, double>? OnPad;
    public Action? Changed;

    readonly Dictionary<int, int> _notes = SavedNotes();
    readonly List<nint> _handles = [];
    readonly MidiInProc _proc;
    DispatcherQueue? _ui;
    UIElement? _root;
    readonly KeyEventHandler _keyDown, _keyUp;

    public PadInput()
    {
        _proc = OnMidi;  // (kept: winmm calls it from its own thread for as long as the inputs are open)
        _keyDown = (_, e) => Key(e, true);
        _keyUp = (_, e) => Key(e, false);
    }

    public void Start(UIElement anywhere)
    {
        _ui ??= DispatcherQueue.GetForCurrentThread();
        if (_root is null && anywhere.XamlRoot?.Content is UIElement root)
        {
            _root = root;
            root.AddHandler(UIElement.KeyDownEvent, _keyDown, true);
            root.AddHandler(UIElement.KeyUpEvent, _keyUp, true);
        }
        if (_handles.Count == 0)
        {
            var n = (int)midiInGetNumDevs();
            for (var i = 0; i < n; i++)
                if (midiInOpen(out var h, (uint)i, _proc, 0, CallbackFunction) == 0 && midiInStart(h) == 0) _handles.Add(h);
            MidiInputs = _handles.Count;
        }
    }

    public void Stop()
    {
        if (_root is not null)
        {
            _root.RemoveHandler(UIElement.KeyDownEvent, _keyDown);
            _root.RemoveHandler(UIElement.KeyUpEvent, _keyUp);
            _root = null;
        }
        foreach (var h in _handles) { midiInStop(h); midiInClose(h); }
        _handles.Clear();
        for (var p = 0; p < 4; p++) if (Down[p]) Press(p, false, 0);
    }

    public void Dispose() => Stop();

    public void Link() { Linking = 0; _notes.Clear(); Changed?.Invoke(); }

    void Key(KeyRoutedEventArgs e, bool down)
    {
        if (!Keys.TryGetValue(e.Key, out var pad) || _root?.XamlRoot is not { } xr) return;
        if (FocusManager.GetFocusedElement(xr) is TextBox or PasswordBox or AutoSuggestBox) return;  // (typing)
        if (down && e.KeyStatus.WasKeyDown) { e.Handled = true; return; }  // (a held key repeats: one tap)
        Press(pad, down, down ? 0.8 : 0);
        e.Handled = true;
    }

    void OnMidi(nint handle, uint msg, nint instance, nint param1, nint param2)
    {
        if (msg != MimData) return;
        var m = (uint)param1;
        byte status = (byte)(m & 0xFF), note = (byte)((m >> 8) & 0x7F), vel = (byte)((m >> 16) & 0x7F);
        _ui?.TryEnqueue(() => Midi(status, note, vel));
    }

    void Midi(byte status, byte note, byte vel)
    {
        var on = (status & 0xF0) == 0x90 && vel > 0;
        var off = (status & 0xF0) == 0x80 || ((status & 0xF0) == 0x90 && vel == 0);
        if (!on && !off) return;
        if (on && Linking is { } k)
        {
            if (!_notes.ContainsKey(note)) { _notes[note] = k; Linking = k + 1 < 4 ? k + 1 : null; }
            if (Linking is null) Defaults.Standard.Set("padNotes", string.Join(",", _notes.Select(p => $"{p.Key}:{p.Value}")));
            Changed?.Invoke();
            return;
        }
        int? pad = _notes.TryGetValue(note, out var p) ? p : _notes.Count == 0 ? note % 4 : null;  // (not linked: any note)
        if (pad is { } q) Press(q, on, vel / 127.0);
    }

    void Press(int pad, bool down, double vel)
    {
        if (Down[pad] == down) return;
        Down[pad] = down;
        OnPad?.Invoke(pad, down, vel);
        Changed?.Invoke();
    }

    static Dictionary<int, int> SavedNotes()
    {
        var out_ = new Dictionary<int, int>();
        foreach (var s in (Defaults.Standard.String("padNotes") ?? "").Split(',', StringSplitOptions.RemoveEmptyEntries))
            if (s.Split(':') is [var a, var b] && int.TryParse(a, out var n) && int.TryParse(b, out var p)) out_[n] = p;
        return out_;
    }

    // winmm: the classic MIDI input, on every Windows
    const uint CallbackFunction = 0x30000, MimData = 0x3C3;
    delegate void MidiInProc(nint handle, uint msg, nint instance, nint param1, nint param2);
    [DllImport("winmm.dll")] static extern uint midiInGetNumDevs();
    [DllImport("winmm.dll")] static extern uint midiInOpen(out nint handle, uint id, MidiInProc proc, nint instance, uint flags);
    [DllImport("winmm.dll")] static extern uint midiInStart(nint handle);
    [DllImport("winmm.dll")] static extern uint midiInStop(nint handle);
    [DllImport("winmm.dll")] static extern uint midiInClose(nint handle);
}

public sealed class PadsCard(AppModel model)
{
    readonly PadInput _input = new();
    double _dial = 0.5;

    bool Train
    {
        get => Defaults.Standard.Bool("padsTrain");
        set => Defaults.Standard.Set("padsTrain", value);
    }

    /// The card's part of the Now Playing card: shown while a timecode show plays live.
    public FrameworkElement Build()
    {
        var live = UI.Live(model.Feed, Content, nameof(LiveFeed.Pads));
        live.Unloaded += (_, _) => _input.Stop();
        return live;
    }

    UIElement? Content()
    {
        if (model.Feed.Pads is not { } pads)
        {
            _input.Stop();
            return null;
        }
        if (pads.Feel is { } f) _dial = f;
        var rows = new List<UIElement?> { Feel(pads), new Border { Height = 1, Background = ShowUI.Brush(Tone.Secondary, 0.25) } };
        var toggle = UI.Toggle("", Train, on => { Train = on; Hook(on); });
        rows.Add(UI.HStack(8, UI.Label("hand.tap", L("Train with the pads"), Font.Callout), toggle).Leading()
            .Tooltip(L("Tap what you feel along the song on four pads: a MIDI controller, or F G H J. No pad means anything by itself: the engine reads your taps against the music (what you follow, how fast, punch or swell, how you move over the pads, where you leave space) and writes the song's show again with them at the next section. The lights don't answer a tap. Every rig plays it with what it has.")));
        if (Train)
        {
            var squares = new Border[4];
            var row = UI.HStack(8);
            for (var k = 0; k < 4; k++)
            {
                squares[k] = new Border
                {
                    Width = 46, Height = 38, CornerRadius = new CornerRadius(8),
                    Child = UI.Text(PadInput.KeyNames[k], Font.Caption).Bold().Center(),
                };
                row.Children.Add(squares[k]);
            }
            var said = UI.Text(Said(pads), Font.Caption).Secondary().Wrap().Leading();
            var link = UI.Button(_input.Linking is { } n ? L("Press MIDI pad {0}…", n + 1) : L("Link MIDI pads"), () => _input.Link())
                .Tooltip(L("Press four pads or keys on your MIDI controller, one after the other: they become pads 1–4. Until then any note plays."));
            var forget = UI.Button(L("Forget training"), () => model.Feed.Send(new { type = "pad", forget = true }))
                .Tooltip(L("Forget every tap trained on this song: its show is written again from the music alone"));
            forget.IsEnabled = pads.Trained > 0 || pads.Fresh > 0;
            void Paint()
            {
                for (var k = 0; k < 4; k++)
                    squares[k].Background = _input.Down[k] ? Tint.Brush(Tint.Orange) : ShowUI.Brush(Tone.Secondary, 0.2);
                link.Content = _input.Linking is { } m ? L("Press MIDI pad {0}…", m + 1) : L("Link MIDI pads");
            }
            Paint();
            _input.Changed = Paint;
            rows.Add(row.Leading());
            rows.Add(said);
            rows.Add(UI.HStack(8, link, UI.Spacer(), forget));
            row.Loaded += (_, _) => { _input.Start(row); Hook(true); };
        }
        return UI.VStack(8, [.. rows]);
    }

    UIElement Feel(PadStatus pads)
    {
        var auto = pads.Feel is null;
        var slider = UI.Slider(auto ? pads.Heard ?? 0.5 : _dial, 0, 1, v => _dial = v);
        slider.IsEnabled = !auto;
        slider.MinWidth = 180;
        slider.PointerCaptureLost += (_, _) => { if (!auto) model.Feed.Send(new Dictionary<string, object?> { ["type"] = "feel", ["value"] = _dial }); };
        slider.KeyUp += (_, _) => { if (!auto) model.Feed.Send(new Dictionary<string, object?> { ["type"] = "feel", ["value"] = _dial }); };
        var check = UI.Check(L("Auto"), auto, on =>
        {
            if (!on) _dial = pads.Heard ?? _dial;
            model.Feed.Send(new Dictionary<string, object?> { ["type"] = "feel", ["value"] = on ? null : _dial });
        }).Tooltip(L("Auto: heard from the song. Calm music: how near its loud parts it stays and how many low hits it has. A groove: a club track plays Epic, a song by its tempo. Off: you set it for this song, and it's kept."));
        return UI.VStack(4,
            UI.HStack(8, UI.Label("dial.medium", L("Feel"), Font.Callout).Bold(), UI.Spacer(), check),
            UI.HStack(6, UI.Text(L("Tranquil"), Font.Caption2).Secondary(), slider, UI.Text(L("Epic"), Font.Caption2).Secondary()))
            .Tooltip(pads.Calm
                ? L("How this song's show plays: slow swells and long takeovers, or quicker, bigger, every group joining and the orchestra's hits lifting the lights. Changing it writes the song's show again.")
                : L("How this song's show plays: Tranquil steps the beams every half bar and keeps the drums off the rig, the middle steps on the beat with the drums in the biggest parts, Epic chases the eighths with the kick and snare on every light. Changing it writes the song's show again."));
    }

    string Said(PadStatus p) =>
        p.Fresh > 0 ? L("{0} taps: trained at the next section", p.Fresh)
        : p.Says.Length > 0 ? L("Heard: {0}", p.Says)
        : p.Trained > 0 ? L("{0} taps trained on this song", p.Trained)
        : _input.MidiInputs > 0 ? L("Tap along: MIDI pads or F G H J") : L("Tap along on F G H J (or plug in a MIDI controller)");

    void Hook(bool on)
    {
        if (on)
            _input.OnPad = (pad, down, vel) => model.Feed.Send(new { type = "pad", pad, down, vel });
        else
        {
            _input.Stop();
            _input.OnPad = null;
        }
    }
}
