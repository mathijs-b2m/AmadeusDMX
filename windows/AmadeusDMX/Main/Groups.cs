// How bright each group of lights may get, set by eye on the rig the show plays (amadeus/rig/group_settings.py).
// Saved in the rig; a running show follows within a second. (The main character is chosen in the rig editor.)
// (Swift: Main/Groups.swift)
using Microsoft.UI.Xaml.Media;
using static AmadeusDMX.Formatting;

namespace AmadeusDMX;

static class GroupsText
{
    public static string Explanation => L("Set by eye, on this rig: a group outshining the rest gets a ceiling. At 60 %, a light the show plays at 40 % stays at 40 %; one at 100 % plays at 60 %. Nothing else dims a group: not even the main character (chosen in the rig editor).");
}

public sealed class GroupsButton(AppModel model)
{
    public FrameworkElement Build()
    {
        var flyout = new Flyout { Placement = Microsoft.UI.Xaml.Controls.Primitives.FlyoutPlacementMode.Bottom };
        flyout.Opening += (_, _) => flyout.Content = new GroupsPanel(model).Build();  // the rig as it is now
        var button = new Button { Content = UI.Icon("square.3.layers.3d"), Flyout = flyout }
            .Tooltip(L("How bright each group of lights on this rig may get"));
        return button.Bind(model, [nameof(AppModel.Workspace), nameof(AppModel.SetupReady), nameof(AppModel.SelectedRig)],
            b => b.IsEnabled = model.Workspace is not null && model.SetupReady && model.SelectedRig.Length > 0);
    }
}

public sealed class GroupsPanel(AppModel model)
{
    readonly StackPanel _rows = new() { Spacing = 8 };
    readonly TextBlock _problem = UI.Text("", Font.Caption).Foreground(Tint.Red).Wrap();

    public FrameworkElement Build()
    {
        _rows.Children.Add(new ProgressRing { IsActive = true, HorizontalAlignment = HorizontalAlignment.Center });
        _ = Load();
        return UI.VStack(10,
            UI.HStack(UI.Text(L("Brightness per Group"), Font.Headline), UI.Spacer(), UI.Text(model.SelectedRig, Font.Callout).Secondary()),
            UI.Scroll(_rows).MaxHeight(420),
            _problem,
            UI.Text(GroupsText.Explanation, Font.Callout).Secondary().Wrap()
        ).Frame(width: 420);
    }

    async Task Load()
    {
        try
        {
            var groups = await model.Api.LightGroups(model.SelectedRig, model.SelectedSet);
            _rows.Children.Clear();
            if (groups.Length == 0) _rows.Children.Add(UI.Text(L("No lights are mounted on this rig yet."), Font.Body).Secondary().Wrap());
            foreach (var g in groups) _rows.Children.Add(Row(g));
            _problem.Text = "";
        }
        catch (Exception e)
        {
            _rows.Children.Clear();
            _problem.Text = e.Message;
        }
    }

    async void Save(string name, bool? lead, double? max)
    {
        try
        {
            await model.Api.SetLightGroup(model.SelectedRig, model.SelectedSet, name, lead, max);
            _problem.Text = "";
        }
        catch (Exception e)
        {
            _problem.Text = e.Message;
        }
    }

    FrameworkElement Row(LightGroup g)
    {
        var lead = g.Lead;
        var max = g.Max;
        var level = UI.Text("", Font.Body).MinWidth(44);
        level.TextAlignment = TextAlignment.Right;
        var name = UI.Text(g.Name, Font.Body);
        var box = new Border { CornerRadius = new CornerRadius(8), Padding = new Thickness(8) };
        void Show()
        {
            level.Text = max >= 0.995 ? L("Full") : Percent(max);
            level.Foreground = max < 0.995 ? Tint.Brush(Tint.Orange) : Theme.Brush("TextFillColorSecondaryBrush");
            box.Background = Theme.Brush("SubtleFillColorSecondaryBrush");
        }
        var role = UI.Text(lead ? L("main character") : "", Font.Caption).Secondary()
            .Tooltip(L("Chosen in the rig editor (Main Character); it dims nothing else"));
        var count = UI.Text(g.Ids.Count == 1 ? L("1 fixture") : L("{0} fixtures", g.Ids.Count), Font.Caption).Secondary()
            .Tooltip(string.Join(", ", g.Ids));
        var slider = UI.Slider(max, 0.05, 1, v =>
        {
            var stepped = Math.Max(Math.Round(v * 20) / 20, 0.05);
            if (Math.Abs(stepped - max) < 0.001) return;
            max = stepped;
            Show();
            Save(g.Name, null, max);
        }, step: 0.05).Tooltip(L("Maximum brightness of {0}: the show plays everything under it as it is", g.Name));
        Show();
        box.Child = UI.VStack(4, UI.HStack(8, name, role, count, UI.Spacer(), level), slider);
        return box;
    }
}
