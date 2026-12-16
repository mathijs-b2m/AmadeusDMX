// The flash limit, shared with every engine: config/flash-limit.json ({"on": true, "max_flash_hz": 4}). Off by
// default: the show strobes freely (1/16 and 1/32 notes on the fixtures' strobe channels, gentle colour strobes).
// On, no light flashes faster than the limit (amadeus/dmx/flashlimit.py).
import Foundation

extension Workspace {
    public static let flashLimitRange = 1.0...10.0
    public static let flashLimitDefault = 4.0

    public var flashLimitFile: URL { data.appending(path: "config/flash-limit.json") }

    /// (on, Hz): off with no file.
    public func flashLimit() -> (on: Bool, hz: Double) {
        guard let data = try? Data(contentsOf: flashLimitFile),
              let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else { return (false, Self.flashLimitDefault) }
        let hz = (obj["max_flash_hz"] as? NSNumber)?.doubleValue ?? Self.flashLimitDefault
        return ((obj["on"] as? Bool) ?? false, hz.isFinite ? min(max(hz, 1), 10) : Self.flashLimitDefault)
    }

    /// Saves it; the next show (or track) plays with it.
    public func setFlashLimit(on: Bool, hz: Double) {
        let v = min(max(hz.isFinite ? hz : Self.flashLimitDefault, 1), 10)
        guard let data = try? JSONSerialization.data(withJSONObject: ["on": on, "max_flash_hz": v]) else { return }
        try? FileManager.default.createDirectory(at: flashLimitFile.deletingLastPathComponent(), withIntermediateDirectories: true)
        try? data.write(to: flashLimitFile, options: .atomic)
    }
}
