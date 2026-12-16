// Wizard: saved; what to do next (mac/Sources/AmadeusDMX/Wizard/Steps/DoneStep.swift).
namespace AmadeusDMX;

public static class DoneStep
{
    public static UIElement Build(WizardModel w) =>
        UI.VStack(18,
            StepHeader.Build("checkmark.seal.fill", L("“{0}” on “{1}” Is Ready", w.Name, w.UseExistingRig ? w.ExistingRig : w.RigName),
                w.Planned.Count == 0
                    ? L("Both are selected in the main window. The set has no fixtures yet: add them on the Sets page (Add Fixtures searches the libraries, reads a manual, imports a GDTF file or makes one from a common layout), then place them on the Rig page.")
                    : w.AutoMount
                    ? L("Both are selected in the main window. Check where everything hangs on the Rig page, then start the show with Ctrl+R or try a track (Ctrl+O).")
                    : L("Both are selected in the main window. Your fixtures wait in front of the stage: drag them onto the trusses on the Rig page.")),
            Feature.Build("dot.radiowaves.left.and.right", L("Connect your DJ software"),
                L("VirtualDJ: install the AmadeusLink plugin (Settings › Integrations) and add it as master effect. Mixxx or djay Pro: choose it in the Start menu.")),
            Feature.Build("light.overhead.right", L("Check the patch"),
                L("The Set page lists every fixture with its DMX address; Identify lights one on the real rig.")),
            Feature.Build("square.split.bottomrightquarter", L("Another venue?"),
                L("Make a rig for it (Rig › New Rig…) and mount the same set on it.")));
}
