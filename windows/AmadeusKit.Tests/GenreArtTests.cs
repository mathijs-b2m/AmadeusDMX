// The genre's artwork behind the track card (mac/Tests/AmadeusKitTests/GenreArtTests.swift).
namespace AmadeusKit.Tests;

public class GenreArtTests
{
    static DeckInfo Deck(int n, bool play, double vol) => new() { Deck = n, Track = $"t{n}", Play = play, Vol = vol, Genre = "amapiano" };

    [Fact]
    public void TheLoudestPlayingDeckIsShown()
    {
        Assert.Equal(2, GenreArt.Active([Deck(1, true, 0.4), Deck(2, true, 0.9)])?.Deck);
        Assert.Equal(1, GenreArt.Active([Deck(1, true, 0.4), Deck(2, false, 1)])?.Deck);
        Assert.Null(GenreArt.Active([Deck(1, false, 1)]));
    }

    [Fact]
    public void TheBannerStaysWhenNothingPlays()
    {
        DeckInfo[] decks = [Deck(1, false, 0.2), Deck(2, false, 0.9)];
        Assert.Equal(1, GenreArt.Shown(decks, 1)?.Deck);  // the deck it showed, paused
        Assert.Equal(2, GenreArt.Shown(decks, null)?.Deck);  // nothing yet: the loudest
        Assert.Equal(2, GenreArt.Shown([Deck(1, false, 1), Deck(2, true, 0.1)], 1)?.Deck);
        Assert.Null(GenreArt.Shown([], 1));
    }

    [Fact]
    public void ATrackKeepsItsPictureAndTracksSpreadOverThem()
    {
        string[] pics = ["/a/01.jpg", "/a/02.jpg", "/a/03.jpg"];
        const string t = "Kabza De Small - Track";
        Assert.Equal(GenreArt.Pick(pics, t), GenreArt.Pick(pics.Reverse(), t));
        Assert.Equal(3, Enumerable.Range(0, 30).Select(i => GenreArt.Pick(pics, $"track {i}")).Distinct().Count());
        Assert.Null(GenreArt.Pick([], t));
    }

    [Fact]
    public void TheBannerSplitsArtistAndTitle()
    {
        Assert.Equal(("Kabza De Small, Zawadi", "Imithandazo - Remix"), GenreArt.TitleParts("Kabza De Small, Zawadi - Imithandazo - Remix"));
        Assert.Equal(("Nektunez", "Ameno Amapiano"), GenreArt.TitleParts("Nektunez – Ameno Amapiano"));
        Assert.Equal(("", "Untitled"), GenreArt.TitleParts("Untitled"));
    }

    [Fact]
    public void TheBannerWritesTheGenreProperly()
    {
        Assert.Equal("Amapiano", GenreArt.Title("amapiano"));
        Assert.Equal("Hip-Hop", GenreArt.Title("hiphop"));
        Assert.Equal("Drum & Bass", GenreArt.Title("dnb"));
        Assert.Equal("EDM", GenreArt.Title("edm"));
    }

    [Fact]
    public void TheChipsFoldOnlyWhenEveryStepIsDone()
    {
        Assert.True(GenreArt.Ready(["done", "done", "n/a", "done"]));
        Assert.False(GenreArt.Ready(["done", "running", "done"]));
        Assert.False(GenreArt.Ready(["done", "failed"]));
        Assert.False(GenreArt.Ready(["done", null]));
        Assert.False(GenreArt.Ready([]));
    }

    [Fact]
    public void TheHashIsTheMacsOwn()
    {
        Assert.Equal(2166136261u, GenreArt.Fnv1a(""));
        Assert.Equal(0xE40C292Cu, GenreArt.Fnv1a("a"));
    }

    [Fact]
    public void TheRepositoryHasAmapianoArt()
    {
        var root = Path.GetFullPath(Path.Combine(AppContext.BaseDirectory, "../../../../.."));
        var folder = GenreArt.Folder(root);
        Assert.NotNull(folder);
        Assert.NotEmpty(GenreArt.Pictures("amapiano", folder!));
        Assert.Null(GenreArt.Picture("no-such-genre", "x", folder));
    }
}
