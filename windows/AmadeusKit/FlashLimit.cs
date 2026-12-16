// The flash limit, shared with every engine: config/flash-limit.json ({"on": true, "max_flash_hz": 4}). Off by
// default: the show strobes freely (1/16 and 1/32 notes on the fixtures' strobe channels, gentle colour strobes).
// On, no light flashes faster than the limit (amadeus/dmx/flashlimit.py; mac/Sources/AmadeusKit/FlashLimit.swift).
namespace AmadeusKit;

public sealed partial record Workspace
{
    public const double FlashLimitDefault = 4;

    public string FlashLimitFile => Path.Combine(Data, "config", "flash-limit.json");

    /// (on, Hz): off with no file.
    public (bool On, double Hz) FlashLimit()
    {
        if (Files.ReadBytes(FlashLimitFile) is not { } data || JSONValue.ParseObject(data) is not { } obj)
            return (false, FlashLimitDefault);
        var hz = obj.GetValueOrDefault("max_flash_hz")?.Number ?? FlashLimitDefault;
        return (obj.GetValueOrDefault("on")?.Bool ?? false, double.IsFinite(hz) ? Math.Min(Math.Max(hz, 1), 10) : FlashLimitDefault);
    }

    /// Saves it; the next show (or track) plays with it.
    public void SetFlashLimit(bool on, double hz)
    {
        var v = Math.Min(Math.Max(double.IsFinite(hz) ? hz : FlashLimitDefault, 1), 10);
        try
        {
            Files.WriteAtomic(FlashLimitFile, JSONValue.ToJson(new Dictionary<string, JSONValue>
            {
                ["on"] = on ? JSONValue.True : JSONValue.False, ["max_flash_hz"] = v,
            }));
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { }
    }
}
