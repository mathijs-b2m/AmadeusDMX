// Feedback: a problem, a compliment or an idea, written in the app and sent by the app itself through our relay
// (feedback-relay/: a Cloudflare Worker that holds the Mailgun key; the app's source is public, so no key in it).
// Without the relay, or when it can't be reached, the person's own mail app (mailto:) or a copy.
// Port of mac/Sources/AmadeusKit/Feedback.swift: the same message.
using System.Net.Http;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;
using static AmadeusKit.Strings;

namespace AmadeusKit;

public static class Feedback
{
    public enum Kind { Problem, Compliment, Idea }

    public static readonly Kind[] Kinds = [Kind.Problem, Kind.Compliment, Kind.Idea];

    /// Where it goes. Empty: the window says so and sends nothing.
    public static string Address => HelpLinks.FeedbackAddress;

    /// The relay the app sends through (nil: none, the mail app instead): https only, from the build (appsettings.json
    /// FeedbackRelay, build.ps1's $env:FEEDBACK_RELAY: a GitHub secret, not in the source). `-feedbackRelay
    /// http://…:8787` tries another one for one run (a relay run locally with `npx wrangler dev`), plain http too.
    public static Uri? Relay
    {
        get
        {
            if (Defaults.Standard.String("feedbackRelay") is { } arg) return Uri.TryCreate(arg, UriKind.Absolute, out var a) ? a : null;
            return Uri.TryCreate(AppSettings.FeedbackRelay, UriKind.Absolute, out var u) && u.Scheme == "https" ? u : null;
        }
    }

    /// What the relay takes (feedback-relay/src/index.js `validate`).
    public sealed record Submission(Kind Kind, string Message, IReadOnlyList<string> Details, string Version, string Platform, string ReplyTo)
    {
        public string Json() => JsonSerializer.Serialize(new
        {
            app = "Amadeus DMX",
            kind = Kind.ToString().ToLowerInvariant(),
            message = Message.Replace("\r\n", "\n").Trim(),
            details = Details,
            version = Version,
            platform = Platform,
            replyTo = ReplyTo.Trim(),
        });
    }

    /// Why a send failed, in words for the window; `Offline`: the relay could not be reached.
    public sealed record SendError(string Message, bool Offline);

    static readonly HttpClient Http = new() { Timeout = TimeSpan.FromSeconds(20) };

    /// Sends it through the relay; null when sent.
    public static async Task<SendError?> Send(Submission s, Uri? relay = null, HttpMessageHandler? handler = null)
    {
        relay ??= Relay;
        if (relay is null) return new SendError(L("There is no feedback relay in this version."), false);
        var http = handler is null ? Http : new HttpClient(handler);
        try
        {
            using var content = new StringContent(s.Json(), Encoding.UTF8, "application/json");
            using var res = await http.PostAsync(new Uri(relay, "send"), content);
            if ((int)res.StatusCode == 200) return null;
            string? reason = null;
            try { reason = JsonDocument.Parse(await res.Content.ReadAsStringAsync()).RootElement.GetProperty("error").GetString(); }
            catch (Exception) { }
            return new SendError(reason ?? L("The feedback service answered {0}.", (int)res.StatusCode), false);
        }
        catch (Exception e) when (e is HttpRequestException or TaskCanceledException)
        {
            return new SendError(L("Amadeus DMX could not reach the feedback service. Are you online?"), true);
        }
    }

    /// A reply address worth sending: empty, or something@somewhere.tld (the relay checks the same).
    public static bool IsReplyAddress(string s)
    {
        var t = s.Trim();
        return t.Length == 0 || Regex.IsMatch(t, "^[^\\s@<>,;\"]+@[^\\s@<>,;\"]+\\.[^\\s@<>,;\"]+$");
    }

    /// The English name, in the subject (the mail is read in English, whatever the app's language).
    public static string Title(this Kind k) => k switch
    {
        Kind.Problem => "Problem",
        Kind.Compliment => "Compliment",
        _ => "Idea",
    };

    public static string Symbol(this Kind k) => k switch
    {
        Kind.Problem => "exclamationmark.triangle",
        Kind.Compliment => "heart",
        _ => "lightbulb",
    };

    /// "Amadeus DMX 1.12.0 (Windows) · Problem: the wall flickers at the drop"
    public static string Subject(Kind kind, string version, string platform, string message)
    {
        var first = message.Replace("\r", "").Split('\n', StringSplitOptions.RemoveEmptyEntries).FirstOrDefault()?.Trim() ?? "";
        var words = first.Length > 60 ? first[..57].Trim() + "…" : first;
        return $"Amadeus DMX {version} ({platform}) · {kind.Title()}" + (words.Length == 0 ? "" : $": {words}");
    }

    /// The message, then the details (when the person keeps them in) under a line.
    public static string Body(string message, IReadOnlyList<string> details)
    {
        var out_ = message.Replace("\r\n", "\n").Trim();
        if (details.Count > 0) out_ += "\n\n--\n" + string.Join("\n", details);
        return out_ + "\n";
    }

    /// One of the app's logs, for `LogDetails`: its lines ("21:34:30 …"), and whether each was an error.
    public sealed record Log(string Name, IReadOnlyList<(string Text, bool IsError)> Lines);

    /// The log lines that say what went wrong, as details: per log the last errors and warnings. In pieces of at most
    /// 400 characters, 4 per log (the relay takes 20 details of 400). The home folder and API keys are left out.
    public static List<string> LogDetails(IEnumerable<Log> logs, string? home = null)
    {
        home ??= Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
        var all = new List<string>();
        foreach (var log in logs)
        {
            var pieces = new List<string>();
            var piece = "";
            // from the newest back, until the pieces are full
            foreach (var (text, isError) in log.Lines.Reverse().Where(l => l.IsError || l.Text.Contains('⚠') || l.Text.Contains("Traceback") || l.Text.Contains("Error")))
            {
                var t = home.Length == 0 ? text : text.Replace(home, "~", StringComparison.OrdinalIgnoreCase);
                t = Regex.Replace(t, @"sk-[A-Za-z0-9_\-]{6,}", "sk-…");
                if (t.Length > 300) t = t[..280] + "…";
                if (piece.Length + t.Length + 1 > 370)
                {
                    pieces.Insert(0, piece);
                    piece = "";
                    if (pieces.Count == 4) break;
                }
                piece = piece.Length == 0 ? t : t + "\n" + piece;
            }
            if (piece.Length > 0 && pieces.Count < 4) pieces.Insert(0, piece);
            if (pieces.Count > 0) pieces[0] = $"Log ({log.Name}):\n{pieces[0]}";
            all.AddRange(pieces);
        }
        return all;
    }

    /// The whole email as text, for when there is no mail app: copy it into any mail.
    public static string PlainText(string subject, string body) => $"To: {Address}\nSubject: {subject}\n\n{body}";

    /// The beta report form on GitHub, filled in with what the window knows: the version, the computer, the set and
    /// rig, and the message under "what didn't work" or "what worked well". The person adds pictures and files there.
    public static string BetaReport(Kind kind, string message, IReadOnlyList<string> details, string version, string platform)
    {
        var q = new List<(string, string)> { ("version", version), ("platform", platform == "Mac" ? "Mac (Apple Silicon)" : platform) };
        var rig = details.Where(d => d.StartsWith("Set: ") || d.StartsWith("Rig: ")).ToList();
        if (rig.Count > 0) q.Add(("rig", string.Join("\n", rig)));
        var text = message.Replace("\r\n", "\n").Trim();
        if (text.Length > 3000) text = text[..3000];
        if (text.Length > 0 && kind != Kind.Idea) q.Add((kind == Kind.Compliment ? "worked" : "didnt", text));
        return HelpLinks.BetaReport + string.Concat(q.Select(p => $"&{p.Item1}={Uri.EscapeDataString(p.Item2)}"));
    }

    public static string? Mailto(string subject, string body)
    {
        if (Address.Length == 0) return null;
        // only letters, digits and -._~ unescaped: mail apps differ in how they read + & = and line ends
        static string Enc(string s) => Uri.EscapeDataString(s.Replace("\r\n", "\n").Replace("\n", "\r\n"))
            .Replace("!", "%21").Replace("'", "%27").Replace("(", "%28").Replace(")", "%29").Replace("*", "%2A");
        return $"mailto:{Address}?subject={Enc(subject)}&body={Enc(body)}";
    }
}
