// What the rig editor needs from the app (Swift passes the AppModel): the engine's setup service and the API calls
// it makes through it, reading the sets again after a save, opening a file (the hang sheet) in the browser, and
// whether the light test may light anything (a show running, a set without a DMX output).
// The app's is AppEditorHost (AppModel); the tests fake it.
//
// No WinUI in this file: it is compiled into the kit's tests too.
using AmadeusKit;

namespace AmadeusDMX;

public interface IRigEditorHost
{
    /// Starts the setup service if it isn't running; false if it didn't come up.
    Task<bool> EnsureSetupService();
    IRigEditorAPI Api { get; }
    /// The sets and rigs were saved: read them again.
    void ReloadSets();
    /// A file for people (the hang sheet): opened in the browser.
    void Open(string path);
    /// A show is running (the light test waits for it to stop).
    bool EngineRunning { get; }
    /// The set only feeds the visualiser, no DMX output (true too for a set the app doesn't know).
    bool IsVirtual(string set);
    /// A drawing's page as a picture (fetched from the engine and rendered once per file), or nil when it can't be
    /// (no PDF renderer here: the tests).
    Task<DrawingPicture?> PagePicture(string file) => Task.FromResult<DrawingPicture?>(null);
}

/// The setup API calls the editor makes (SetupAPI's, with the layouts as JSON objects).
public interface IRigEditorAPI
{
    Task<(Dictionary<string, Dictionary<string, JSONValue>> Placements, Truss[]? Trusses)> AutomountPlacements(
        IReadOnlyDictionary<string, JSONValue> layout, IReadOnlyList<string>? ids, bool all);
    Task<byte[]> HangSheet(IReadOnlyDictionary<string, JSONValue> layout, string set, string rig);
    Task<HangCheckStep[]> HangCheck(IReadOnlyDictionary<string, JSONValue> layout);
    Task<LightTest> TestLight(string fixture, bool on, IReadOnlyDictionary<string, JSONValue> layout, bool point);
    Task<LightTest> TestLightFront(string fixture, bool on, IReadOnlyDictionary<string, JSONValue> layout);
    Task<Dictionary<string, JSONValue>> HangCheckFix(IReadOnlyDictionary<string, JSONValue> layout, string fixture, string fix);
    Task<Dictionary<string, Dictionary<string, JSONValue>>> InOrderPlacements(IReadOnlyDictionary<string, JSONValue> layout);
    Task SaveRigStructure(IReadOnlyDictionary<string, JSONValue> layout, string rig);
    Task SaveRig(IReadOnlyDictionary<string, JSONValue> layout, string rigName, string setName);
    /// The groups of lights on the layout as it is now (the editor's group table).
    Task<LightGroup[]> LayoutGroups(IReadOnlyDictionary<string, JSONValue> layout) => Task.FromResult<LightGroup[]>([]);
    /// The drawings under a rig (an import's plans), lining one up again (saves the rig), taking one away.
    Task<Underlay[]> Underlays(string rig) => Task.FromResult<Underlay[]>([]);
    Task<Underlay> AlignUnderlay(string rig, string id, Vec2 a, Vec2 b, double widthM) => throw new NotSupportedException();
    Task<Underlay[]> RemoveUnderlay(string rig, string id) => throw new NotSupportedException();
    /// What the show is built around on this rig, and choosing it (amadeus/rig/group_settings.py).
    Task<(string Current, MainChoice[] Choices)> MainCharacter(string rig, string set) =>
        Task.FromResult<(string, MainChoice[])>(("", []));
    Task SetMainCharacter(string rig, string set, string choice) => Task.CompletedTask;
}

/// The editor's calls on the engine's setup API.
public sealed class SetupEditorAPI(SetupAPI api) : IRigEditorAPI
{
    public Task<(string Current, MainChoice[] Choices)> MainCharacter(string rig, string set) => api.MainCharacter(rig, set);

    public Task SetMainCharacter(string rig, string set, string choice) => api.SetMainCharacter(rig, set, choice);

    public Task<(Dictionary<string, Dictionary<string, JSONValue>> Placements, Truss[]? Trusses)> AutomountPlacements(
        IReadOnlyDictionary<string, JSONValue> layout, IReadOnlyList<string>? ids, bool all) => api.AutomountPlacements(layout, ids, all);

    public Task<byte[]> HangSheet(IReadOnlyDictionary<string, JSONValue> layout, string set, string rig) => api.HangSheet(layout, set, rig);

    public Task<HangCheckStep[]> HangCheck(IReadOnlyDictionary<string, JSONValue> layout) => api.HangCheck(layout);

    public Task<LightTest> TestLight(string fixture, bool on, IReadOnlyDictionary<string, JSONValue> layout, bool point) =>
        api.TestLight(fixture, on, layout, point);

    public Task<LightTest> TestLightFront(string fixture, bool on, IReadOnlyDictionary<string, JSONValue> layout) =>
        api.TestLightFront(fixture, on, layout);

    public Task<Dictionary<string, JSONValue>> HangCheckFix(IReadOnlyDictionary<string, JSONValue> layout, string fixture, string fix) =>
        api.HangCheckFix(layout, fixture, fix);

    public Task<Dictionary<string, Dictionary<string, JSONValue>>> InOrderPlacements(IReadOnlyDictionary<string, JSONValue> layout) =>
        api.InOrderPlacements(layout);

    public Task SaveRigStructure(IReadOnlyDictionary<string, JSONValue> layout, string rig) => api.SaveRigStructure(layout, rig);

    public Task SaveRig(IReadOnlyDictionary<string, JSONValue> layout, string rigName, string setName) =>
        api.SaveRig(layout, rigName, setName);

    public Task<LightGroup[]> LayoutGroups(IReadOnlyDictionary<string, JSONValue> layout) => api.LayoutGroups(layout);

    public Task<Underlay[]> Underlays(string rig) => api.Underlays(rig);

    public Task<Underlay> AlignUnderlay(string rig, string id, Vec2 a, Vec2 b, double widthM) => api.AlignUnderlay(rig, id, a, b, widthM);

    public Task<Underlay[]> RemoveUnderlay(string rig, string id) => api.RemoveUnderlay(rig, id);
}
