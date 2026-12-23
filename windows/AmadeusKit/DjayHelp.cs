// What the app says about djay on Windows: Amadeus DMX can only follow what djay sends itself (its OSC output), which
// needs a Pro subscription. Said before a show starts, and calmly while it waits (the engine tells what djay does).
using System.Text.RegularExpressions;
using static AmadeusKit.Strings;

namespace AmadeusKit;

public static class DjayHelp
{
    /// The integration's name in the engine's list (sources.json).
    public const string Source = "djay";
    /// Set once djay has been followed on this computer: it works here, so the note before the show stays away.
    public const string WorkedKey = "djayFollowed";

    public static string NoteTitle => L("djay needs a Pro subscription");

    /// Before a show with djay on this computer.
    public static string Note =>
        L("Amadeus DMX follows djay 6 on Windows through its OSC output, and only djay with a Pro subscription has that. The free version can't be followed.")
        + "\n\n" + L("To turn it on in djay: open the menu at the top left › Advanced › OSC, switch it on, leave the target on this computer, and start it if its status says stopped.")
        + "\n\n" + L("No Pro subscription? Use djay Pro on a Mac with Amadeus Link, or VirtualDJ or Mixxx on this computer (not tested on Windows yet).")
        + "\n\n" + L("This note stays away once djay has been followed on this computer.");

    /// While the show waits for djay; `hint` is what the engine knows of it (its feed's "dj": silent, sending).
    public static string Waiting(string? hint) => hint switch
    {
        "sending" => L("djay is connected. Load a track and press play."),
        "silent" => L("djay is open, but isn't sending its decks yet. In djay, open the menu at the top left › Advanced › OSC, switch it on, and start it if its status says stopped. Using free djay? It can't do this: djay 6 needs a Pro subscription."),
        _ => L("Load a track in djay Pro with OSC on (the menu at the top left › Advanced › OSC: switch it on, and start it if its status says stopped). The free version of djay 6 can't be followed."),
    };
}

/// Why a show stopped, for people. The engine's own messages are sentences and shown as they are; an error of the
/// program itself ("PermissionError: [Errno 13] …") says nothing to anyone: it stays in the log and the feedback.
public static partial class PlainFailure
{
    public static bool IsRaw(string why) => Raw().IsMatch(why.Trim());

    /// `dj`: the DJ software the show followed, or null (a track the engine played itself).
    public static string Text(string why, string? dj) => !IsRaw(why) ? why
        : (dj is null ? L("The show stopped because of an error in Amadeus DMX.") : L("The show with {0} stopped because of an error in Amadeus DMX.", dj))
            + " " + L("Start it again. If it keeps stopping, tell us with Help › Send Feedback. The Engine page has the details.");

    [GeneratedRegex(@"^(Traceback \(most recent call last\)|([A-Za-z_]\w*\.)*[A-Z]\w*(Error|Exception|Warning)(:|$))")]
    private static partial Regex Raw();
}
