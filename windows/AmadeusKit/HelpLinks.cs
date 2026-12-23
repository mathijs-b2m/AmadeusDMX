// Where Help goes: the documentation on GitHub (the README's table of docs, docs/ in the repository).
namespace AmadeusKit;

public static class HelpLinks
{
    public const string Repository = "https://github.com/mathijs-b2m/AmadeusDMX";
    public const string Documentation = Repository + "#documentation";
    public const string SystemRequirements = Repository + "/blob/main/docs/system-requirements.md";
    public const string Assistants = Repository + "/blob/main/docs/ai-assistants.md";
    public const string DjayWindows = Repository + "/blob/main/docs/dj-setup/windows-djay-pro-6.md";
    public const string MixxxWindows = Repository + "/blob/main/docs/dj-setup/windows-mixxx.md";
    /// Makes the MIDI port Mixxx needs (free, by Tobias Erichsen).
    public const string LoopMidi = "https://www.tobias-erichsen.de/software/loopmidi.html";
    public const string ReleaseNotes = Repository + "/releases";
    /// Where Help › Send Feedback… mails to (Feedback.cs). Empty: the window says there is no address.
    public const string FeedbackAddress = "dmxamadeus@gmail.com";
    /// The beta report form on GitHub (.github/ISSUE_TEMPLATE/beta-report.yml): for reports with screenshots or files.
    public const string BetaReport = Repository + "/issues/new?template=beta-report.yml";
}
