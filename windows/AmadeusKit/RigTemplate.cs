// The rig templates (amadeus/rig/templates.py): the structure a new rig starts from. The Mac keeps the enum in
// mac/Sources/AmadeusDMX/Rig/NewRigSheet.swift; here it lives in the kit, so the wizard and New Rig… share it and
// its rules are tested.
using static AmadeusKit.Strings;

namespace AmadeusKit;

public enum RigTemplate { Floor, Stands, Bridge, Booth, Club, Stage, Festival, Ring, Carre }

public static class RigTemplates
{
    public static readonly RigTemplate[] All = Enum.GetValues<RigTemplate>();

    /// The name the engine knows it by ("club"); also a new rig's default name.
    public static string RawValue(this RigTemplate t) => t.ToString().ToLowerInvariant();

    public static string Title(this RigTemplate t) => t switch
    {
        RigTemplate.Floor => L("Empty Room"),
        RigTemplate.Stands => L("Two Stands"),
        RigTemplate.Bridge => L("Light Bridge"),
        RigTemplate.Booth => L("Truss over the Booth"),
        RigTemplate.Club => L("Club"),
        RigTemplate.Stage => L("Concert Stage"),
        RigTemplate.Festival => L("Festival Stage"),
        RigTemplate.Carre => L("Carré"),
        _ => L("Round Truss"),
    };

    public static string Detail(this RigTemplate t) => t switch
    {
        RigTemplate.Floor => L("Fixtures on the floor and on tripods."),
        RigTemplate.Stands => L("A mobile DJ: a T-bar stand left and right of the booth."),
        RigTemplate.Bridge => L("A mobile DJ: a bar over the booth on two stands."),
        RigTemplate.Booth => L("One truss over the DJ."),
        RigTemplate.Club => L("Two trusses over the booth, front and back."),
        RigTemplate.Stage => L("Two overhead trusses, a low one at the back, a tower each side."),
        RigTemplate.Festival => L("A scaffold wall behind a raised stage, the LED wall hanging on it: fixtures clamp anywhere on it."),
        RigTemplate.Carre => L("A square of truss on its own four legs round the booth: heads play it like a ring."),
        _ => L("A circle over the booth, a half circle behind it: heads play crowns, cones and twisters."),
    };

    /// Width, truss height, room depth (m).
    public static (double Width, double Height, double Depth) Size(this RigTemplate t) => t switch
    {
        RigTemplate.Floor => (4, 2.5, 8),
        RigTemplate.Stands => (5, 2.5, 10),
        RigTemplate.Bridge => (5, 3, 10),
        RigTemplate.Booth => (6, 3.5, 12),
        RigTemplate.Club => (10, 4.5, 15),
        RigTemplate.Stage => (16, 7, 25),
        RigTemplate.Festival => (16, 9, 30),
        RigTemplate.Carre => (8, 3, 12),
        _ => (10, 4.5, 15),
    };

    /// A rig name still one of the templates' own (or empty) follows the template chosen; one typed stays.
    public static bool IsDefaultName(string name)
    {
        var bare = name.TrimEnd("0123456789".ToCharArray()).TrimEnd('-');  // "club2", "club-2": the second club
        return name.Length == 0 || All.Any(t => t.RawValue() == bare);
    }
}
