// What's New picks the right parts of release-notes/whats-new.md, and Feedback writes a mail any mail app reads
// (mac/Tests/AmadeusKitTests/WhatsNewTests.swift).
namespace AmadeusKit.Tests;

public class WhatsNewTests
{
    const string File = """
        # What's new
        <!-- how -->

        ## Unreleased

        - Next thing

        ## 1.12.0

        - **Ambience mode:** slow gobos
        - **Windows:** the banner
        - **Mac:** the night card

        ### Español

        - **Modo Ambiente:** gobos lentos

        ## 1.11.1

        - **Mac:** the mapper

        ## 1.10.0

        - Old thing
        """;

    static Defaults Fresh() => new(null, []);

    [Fact]
    public void ParsesTheParts()
    {
        var n = ReleaseNotes.Parse(File);
        Assert.Equal(["Unreleased", "1.12.0", "1.11.1", "1.10.0"], n.Releases.Select(r => r.Version));
        Assert.Equal(3, n.Releases[1].Lines.Count);
        Assert.Equal(["**Modo Ambiente:** gobos lentos"], n.Releases[1].LinesIn("es-419"));
        Assert.Equal(n.Releases[1].Lines, n.Releases[1].LinesIn("en"));
    }

    [Fact]
    public void LinesPerSystem()
    {
        var lines = ReleaseNotes.Parse(File).Releases[1].Lines;
        Assert.Equal(["**Ambience mode:** slow gobos", "The banner"], ReleaseNotes.LinesFor(lines, ReleaseNotes.Platform.Windows));
        Assert.Equal(["**Ambience mode:** slow gobos", "The night card"], ReleaseNotes.LinesFor(lines, ReleaseNotes.Platform.Mac));
    }

    [Fact]
    public void BoldAndItalicPieces()
    {
        Assert.Equal([("Ambience", true, false), (": a ", false, false), ("Turn Off", false, true), (" banner", false, false)],
                     ReleaseNotes.Pieces("**Ambience**: a *Turn Off* banner"));
        Assert.Equal([("2 * 3 = 6", false, false)], ReleaseNotes.Pieces("2 * 3 = 6"));
    }

    [Fact]
    public void VersionsCompareByNumber()
    {
        Assert.True(ReleaseNotes.Compare("1.10.0", "1.9.3") > 0);
        Assert.True(ReleaseNotes.Compare("1.2.0-beta.1", "1.2.0") < 0);
        Assert.Equal(0, ReleaseNotes.Compare("1.2", "1.2.0"));
    }

    [Fact]
    public void ShowsOnceAfterAnUpdate()
    {
        var n = ReleaseNotes.Parse(File);
        var d = Fresh();
        d.Set(WhatsNewLaunch.SeenKey, "1.10.0");
        // 1.11.1 was Mac only: Windows skips it
        Assert.Equal(["1.12.0"], WhatsNewLaunch.ReleasesToShow(n, "1.12.0", d, isNewUser: false).Select(r => r.Version));
        Assert.Empty(WhatsNewLaunch.ReleasesToShow(n, "1.12.0", d, isNewUser: false));
        // updated from before the window existed: this version only
        Assert.Equal(["1.12.0"], WhatsNewLaunch.ReleasesToShow(n, "1.12.0", Fresh(), isNewUser: false).Select(r => r.Version));
    }

    [Fact]
    public void NotForANewUserNorADevelopmentBuild()
    {
        var n = ReleaseNotes.Parse(File);
        var d = Fresh();
        Assert.Empty(WhatsNewLaunch.ReleasesToShow(n, "1.12.0", d, isNewUser: true));
        Assert.Equal("1.12.0", d.String(WhatsNewLaunch.SeenKey));
        var dev = Fresh();
        dev.Set(WhatsNewLaunch.SeenKey, "1.11.1");
        Assert.Empty(WhatsNewLaunch.ReleasesToShow(n, "0.0.0-dev.900", dev, isNewUser: false));
        Assert.Equal("1.11.1", dev.String(WhatsNewLaunch.SeenKey));
        Assert.Equal(4, n.UpTo("0.0.0-dev.900").Count);
        Assert.Equal(["1.11.1", "1.10.0"], n.UpTo("1.11.1").Select(r => r.Version));
    }

    [Fact]
    public void TheShippedNotesParse()
    {
        var n = ReleaseNotes.Bundled();
        Assert.NotNull(n);
        Assert.NotEmpty(n.Releases);
        Assert.All(n.Releases, r => Assert.NotEmpty(r.Lines));
    }

    [Fact]
    public void FeedbackMail()
    {
        var s = Feedback.Subject(Feedback.Kind.Problem, "1.12.0", "Windows", "The wall flickers\r\nat the drop");
        Assert.Equal("Amadeus DMX 1.12.0 (Windows) · Problem: The wall flickers", s);
        var b = Feedback.Body("  Hi & bye = 1+1 \r\n", ["Windows 11"]);
        Assert.Equal("Hi & bye = 1+1\n\n--\nWindows 11\n", b);
        if (Feedback.Address.Length > 0)
            Assert.Contains("body=Hi%20%26%20bye%20%3D%201%2B1%0D%0A", Feedback.Mailto(s, b));
        else
            Assert.Null(Feedback.Mailto(s, b));
    }

    [Fact]
    public void FeedbackBringsTheLogsErrors()
    {
        var d = Feedback.LogDetails([
            new("show", [("20:00:00 ✓ song.mp3: 12 phrases", false)]),
            new("packs", [("21:34:29 Downloading the instrument models", false), (@"21:34:30   File ""C:\Users\Ann\x.py"", line 9", true),
                          ("21:34:30 URLError: CERTIFICATE_VERIFY_FAILED sk-proj-abcdef123456", true)])], @"C:\Users\ann");
        Assert.Equal(["Log (packs):\n21:34:30   File \"~\\x.py\", line 9\n21:34:30 URLError: CERTIFICATE_VERIFY_FAILED sk-…"], d);
        // a long log: the newest errors, never more than the relay takes
        var many = Feedback.LogDetails([new("show", [.. Enumerable.Range(0, 500).Select(i => ($"⚠ problem number {i} " + new string('é', 90), true))])]);
        Assert.Equal(4, many.Count);
        Assert.All(many, m => Assert.True(m.Length <= 400));
        Assert.Contains("number 499", many[^1]);
    }

    sealed class Stub(int status, string body) : HttpMessageHandler
    {
        public string? Sent;
        public Uri? To;
        protected override async Task<HttpResponseMessage> SendAsync(HttpRequestMessage r, CancellationToken c)
        {
            To = r.RequestUri;
            Sent = await r.Content!.ReadAsStringAsync(c);
            return new HttpResponseMessage((System.Net.HttpStatusCode)status) { Content = new StringContent(body) };
        }
    }

    [Fact]
    public async Task FeedbackGoesToTheRelay()
    {
        var s = new Feedback.Submission(Feedback.Kind.Idea, " More strobes\r\n", ["x"], "1.12.0", "Windows", " dj@example.com ");
        var ok = new Stub(200, "{\"ok\":true}");
        Assert.Null(await Feedback.Send(s, new Uri("https://relay.example/"), ok));
        Assert.Equal("https://relay.example/send", ok.To!.ToString());
        Assert.Equal("""{"app":"Amadeus DMX","kind":"idea","message":"More strobes","details":["x"],"version":"1.12.0","platform":"Windows","replyTo":"dj@example.com"}""", ok.Sent);

        var refused = await Feedback.Send(s, new Uri("https://relay.example/"), new Stub(429, "{\"error\":\"Too many messages from here: try again in a minute.\"}"));
        Assert.Equal("Too many messages from here: try again in a minute.", refused!.Message);
        Assert.False(refused.Offline);

        Assert.True(Feedback.IsReplyAddress(""));
        Assert.True(Feedback.IsReplyAddress("dj@example.com"));
        Assert.False(Feedback.IsReplyAddress("dj@example"));
        Assert.False(Feedback.IsReplyAddress("a@b.c\nBcc: x@y.z"));
    }

    [Fact]
    public void BetaReportOnGitHub()
    {
        var url = Feedback.BetaReport(Feedback.Kind.Compliment, "Love the drops!\r\n", ["Amadeus DMX 1.12.0 (900)", "Set: club", "Rig: café"], "1.12.0", "Windows 11");
        Assert.StartsWith("https://github.com/mathijs-b2m/AmadeusDMX/issues/new?template=beta-report.yml&version=1.12.0&platform=Windows%2011", url);
        Assert.Contains("&rig=Set%3A%20club%0ARig%3A%20caf%C3%A9", url);
        Assert.Contains("&worked=Love%20the%20drops%21", url);
        Assert.DoesNotContain("didnt", url);
    }
}
