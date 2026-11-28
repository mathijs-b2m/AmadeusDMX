// A beam stops on what stands in the room (the DJ booth), as on the Mac (ArcStatusTests.aBeamStopsOnTheBooth).
using System.Numerics;

namespace AmadeusKit.Tests;

public class RoomSolidsTests
{
    [Fact]
    public void ABeamStopsOnTheBooth()
    {
        var room = new Room(new Stage { WidthM = 6 }, []);
        room.Solids.Add((new Vector3(2.2f, -0.8f, 0), new Vector3(3.8f, -0.2f, 0.85f)));
        // a head behind the booth aiming at the floor just in front of it: it lights the booth top, not the floor
        var d = Vector3.Normalize(new Vector3(0, 0.9f, -2.7f));
        var hit = room.Hit(new Vector3(3, -1.0f, 2.7f), d);
        Assert.Equal(Room.Surface.SolidUp, hit.Surface);
        Assert.Equal(new Vector3(0, 0, 1), Room.Normal(hit.Surface));
        Assert.InRange(hit.T, 1.85f / -d.Z - 1e-3f, 1.85f / -d.Z + 1e-3f);
        // past the booth's side it still reaches the floor
        Assert.Equal(Room.Surface.Floor, room.Hit(new Vector3(1, -1.0f, 2.7f), d).Surface);
        // a fixture inside the box (on its front) is not stopped by it
        Assert.Equal(Room.Surface.Front, room.Hit(new Vector3(3, -0.5f, 0.5f), new Vector3(0, 1, 0)).Surface);
        // straight at its front from the audience: the face looking at the audience
        Assert.Equal(Room.Surface.SolidFront, room.Hit(new Vector3(3, 3, 0.5f), new Vector3(0, -1, 0)).Surface);
    }
}
