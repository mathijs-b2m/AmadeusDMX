// What the app says about djay on Windows, and about a show that stopped on an error of its own.
public sealed class DjayHelpTests
{
    [Fact]
    public void WaitingSaysWhatDjayIsDoing()
    {
        Assert.Contains("Pro subscription", DjayHelp.Waiting("silent"));
        Assert.StartsWith("djay is connected", DjayHelp.Waiting("sending"));
        Assert.StartsWith("Load a track in djay Pro", DjayHelp.Waiting(null));
        Assert.Equal(DjayHelp.Waiting(null), DjayHelp.Waiting("something new"));
        Assert.Contains("free version can't be followed", DjayHelp.Note);
    }

    [Fact]
    public void ARawErrorIsSaidInPlainWords()
    {
        const string raw = @"PermissionError: [Errno 13] Permission denied: 'C:\Program Files\Amadeus DMX\x.py'";
        Assert.True(PlainFailure.IsRaw(raw));
        Assert.True(PlainFailure.IsRaw("websockets.exceptions.ConnectionClosedError: gone"));
        Assert.True(PlainFailure.IsRaw("KeyError"));
        var said = PlainFailure.Text(raw, "djay Pro");
        Assert.StartsWith("The show with djay Pro stopped", said);
        Assert.DoesNotContain("Errno", said);
        Assert.StartsWith("The show stopped", PlainFailure.Text(raw, null));
        // the engine's own sentences stay as they are
        const string own = "VirtualDJ's port (9123) is taken by another program on this computer: close it and try again.";
        Assert.Equal(own, PlainFailure.Text(own, "VirtualDJ"));
    }
}
