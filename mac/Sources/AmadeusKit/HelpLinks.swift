// Where Help goes: the documentation on GitHub (the README's table of docs, docs/ in the repository).
import Foundation

public enum HelpLinks {
    public static let repository = URL(string: "https://github.com/mathijs-b2m/AmadeusDMX")!
    public static let documentation = URL(string: "https://github.com/mathijs-b2m/AmadeusDMX#documentation")!
    public static let setupGuide = URL(string: "https://github.com/mathijs-b2m/AmadeusDMX/blob/main/docs/mac-setup.md")!
    public static let assistants = URL(string: "https://github.com/mathijs-b2m/AmadeusDMX/blob/main/docs/ai-assistants.md")!
    public static let releaseNotes = URL(string: "https://github.com/mathijs-b2m/AmadeusDMX/releases")!
    /// Where Help › Send Feedback… mails to (Feedback.swift). Empty: the window says there is no address.
    public static let feedbackAddress = "dmxamadeus@gmail.com"
}
