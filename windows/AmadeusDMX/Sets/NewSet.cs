// The two ways to make a set (mac/Sources/AmadeusDMX/Sets/NewSet.swift): an empty one (a name, then Add Fixtures with
// all its ways: the libraries, a manual, a GDTF file, a common layout), or with the set-up assistant (output, fixtures,
// rig and director, step by step).
namespace AmadeusDMX;

public static class NewSet
{
    public static MenuFlyout Menu(MainWindow window, bool @long = false) => UI.Menu(
        UI.Item(@long ? L("New Empty Set…") : L("Empty Set…"), window.NewEmptySet, "square.dashed"),
        UI.Item(@long ? L("New Set with the Assistant…") : L("With the Set-Up Assistant…"), window.OpenWizard, "wand.and.stars"));

    /// The New Set… button: a menu of the two.
    public static DropDownButton Button(MainWindow window) => UI.MenuButton(UI.Label("plus", L("New Set…")), () => Menu(window));

    /// Asks the new set's name, makes it (empty, with the current set's DMX output and safety) and opens Add Fixtures.
    public static async void Empty(AppModel model, XamlRoot? root)
    {
        if (root is null) return;
        var taken = model.Sets.Select(s => s.Name).ToHashSet();
        var name = new TextBox { PlaceholderText = L("a name"), Text = WizardModel.Free("my-set", taken), MinWidth = 300 };
        var note = UI.Text("", Font.Caption).Foreground(Tint.Orange).Wrap();
        var error = UI.Text("", Font.Callout).Foreground(Tint.Red).Wrap();
        var d = new ContentDialog
        {
            XamlRoot = root, Title = L("New Empty Set"),
            Content = UI.VStack(10,
                UI.Text(L("Your fixtures go in it next: Add Fixtures searches the libraries, reads a manual, imports a GDTF file or makes one from a common layout.")).Secondary().Wrap(),
                name, note, error),
            PrimaryButtonText = L("Create"), CloseButtonText = L("Cancel"), DefaultButton = ContentDialogButton.Primary,
        };
        void Check()
        {
            var safe = WizardModel.Safe(name.Text);
            note.Text = taken.Contains(safe) ? L("You have a set called “{0}” already: give this one another name.", safe) : "";
            d.IsPrimaryButtonEnabled = safe.Length > 0 && !taken.Contains(safe);
        }
        name.TextChanged += (_, _) => Check();
        name.Loaded += (_, _) => { name.Focus(FocusState.Programmatic); name.SelectAll(); };
        Check();
        d.PrimaryButtonClick += async (_, e) =>
        {
            var deferral = e.GetDeferral();
            var set = WizardModel.Safe(name.Text);
            try
            {
                if (!await model.EnsureSetupService()) throw SetupAPIException.NotRunningError();
                await model.Api.CreateSet(set);
                model.ReloadSets();
                model.Section = Section.Set;
                model.EditingSet = set;
                model.OpenAddFixtures = true;
            }
            catch (Exception x) when (SetView.IsApiError(x)) { e.Cancel = true; error.Text = x.Message; }
            finally { deferral.Complete(); }
        };
        await Dialogs.Show(d);
    }
}
