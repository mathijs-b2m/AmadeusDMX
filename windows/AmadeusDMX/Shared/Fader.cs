// A slider for values that matter one by one (DMX): the slider, − and + for one step (held: on and on), and the value
// to type (mac/Sources/AmadeusDMX/Shared/Fader.swift). The arrow keys move it one step too.
using Microsoft.UI.Xaml.Controls.Primitives;

namespace AmadeusDMX;

public sealed class Fader
{
    readonly Slider _slider;
    readonly TextBox _field;
    readonly Action<double> _changed;
    readonly double _min, _max;
    bool _quiet;

    public Stack View { get; }
    public double Value { get; private set; }

    public Fader(double value, double min, double max, Action<double> changed, double fieldWidth = 58)
    {
        (_min, _max, _changed, Value) = (min, max, changed, Math.Clamp(Math.Round(value), min, max));
        _slider = UI.Slider(Value, min, max, v => Moved(v), step: 1).MinWidth(90);
        _field = new TextBox { Text = Text, Width = fieldWidth, TextAlignment = TextAlignment.Right };
        _field.TextChanged += (_, _) =>
        {
            if (!_quiet && double.TryParse(_field.Text, out var v)) Moved(v, typing: true);
        };
        _field.LostFocus += (_, _) => Show(Value);
        View = UI.HStack(6, Nudge("minus", -1, L("One less")), _slider.Grow(), Nudge("plus", 1, L("One more")), _field);
    }

    string Text => ((int)Value).ToString();

    RepeatButton Nudge(string symbol, int by, string name)
    {
        var b = new RepeatButton { Content = UI.Icon(symbol, 10), Padding = new Thickness(7), Delay = 350, Interval = 60 };
        b.Click += (_, _) => Moved(Value + by);
        Microsoft.UI.Xaml.Automation.AutomationProperties.SetName(b, name);
        return b;
    }

    void Moved(double v, bool typing = false)
    {
        v = Math.Clamp(Math.Round(v), _min, _max);
        var same = v == Value;
        Show(v, typing);
        if (!same) _changed(v);
    }

    /// Shows a value set elsewhere, without telling `changed`.
    public void Show(double v, bool typing = false)
    {
        Value = Math.Clamp(Math.Round(v), _min, _max);
        if (_slider.Value != Value) _slider.SetValueQuietly(Value);
        if (typing || _field.Text == Text) return;
        _quiet = true;
        _field.Text = Text;
        // TextChanged comes later than the assignment: it finds the value unchanged then
        _quiet = false;
    }

    public void Tip(string text) => _slider.Tooltip(text);
}
