// What Mixxx needs on Windows, for people: the MIDI port it sends its decks through, and the mapping in Mixxx.
using static AmadeusKit.Strings;

namespace AmadeusKit;

public static class MixxxHelp
{
    /// The integration's name in the engine's list (sources.json).
    public const string Source = "mixxx";

    public static string NoPortTitle => L("Mixxx needs a MIDI port first");

    public static string Port =>
        L("Mixxx sends its decks to Amadeus DMX through a MIDI port called “{0}”, and Windows can't make one for a program. Make it once: install loopMIDI (free), type “{0}” as the port's name and click +. Keep loopMIDI running, then start Mixxx again.", MixxxPort.Name);

    public static string Setup =>
        L("In Mixxx, once: Preferences › Controllers › Amadeus DMX, load the Amadeus DMX mapping and tick Enabled. The first time, start the show here before you start Mixxx: that puts the mapping in place. The MIDI port must be there before Mixxx starts.");

    /// Whether a show with Mixxx can't start yet: none of these MIDI inputs is the one it is sent through.
    /// `port`: another port's name from the integration's settings.
    public static bool NeedsPort(IReadOnlyList<string> inputs, string? port = null) =>
        MixxxPort.Matching(inputs, string.IsNullOrEmpty(port) ? MixxxPort.Name : port) is null;
}
