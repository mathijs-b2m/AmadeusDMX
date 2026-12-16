// The Test Bench page's model: the lights on the bench, how each is set, and sending it (amadeus/rig/bench.py).
import AmadeusKit
import Foundation
import Observation

@MainActor @Observable
final class BenchModel {
    struct Light: Identifiable {
        var can: BenchFixture
        var look = BenchLook()
        var on = true
        var hand: [Int: BenchHand] = [:]   // channel (from 0) → set by hand
        var values: [Int] = []             // what goes out
        var played: [Int] = []             // what the look alone gives
        var follows: BenchFollow?          // it plays what another light on the bench does
        var id: String { can.fixture }
        func value(_ ch: Int) -> Int { hand[ch]?.value ?? (values.indices.contains(ch) ? values[ch] : 0) }
    }

    static let most = 12
    private(set) var fixtures: [BenchFixture] = []    // the set's
    private(set) var lights: [Light] = []
    private(set) var loading = false
    private(set) var live = false                     // the values go to the lights
    var together = BenchLook()                        // the controls above: moving one sets it on every light
    var blackout = false { didSet { if blackout != oldValue { changed() } } }
    var only: String? { didSet { if only != oldValue { changed() } } }   // one light alone, to look at
    var error: String?

    @ObservationIgnored private var layout: [String: Any] = [:]
    @ObservationIgnored private var set = ""
    @ObservationIgnored private var api: SetupAPI?
    @ObservationIgnored private var pump: Task<Void, Never>?
    @ObservationIgnored private var keep: Task<Void, Never>?
    @ObservationIgnored private var dirty = false
    @ObservationIgnored private var strikes: [String] = []
    @ObservationIgnored private var lit = false       // the engine lights the bench now

    /// Reads the set; the lights on the bench stay when it is the same set.
    func load(_ model: AppModel) async {
        let name = model.benchSetName
        if name != set { stop(); lights = []; fixtures = []; only = nil; together = BenchLook() }
        set = name
        guard !name.isEmpty else { return }
        loading = true
        defer { loading = false }
        do {
            guard await model.ensureSetupService() else { throw SetupAPIError.notRunning }
            let rig = model.setsOn(model.selectedRig).contains(name) ? model.selectedRig
                : model.combinations.first { $0.set == name }?.rig ?? model.selectedRig
            let l = try await model.api.rig(rig: rig.isEmpty ? nil : rig, set: name)
            let f = try await model.api.benchFixtures(layout: l)
            guard name == set else { return }          // another set was chosen meanwhile
            api = model.api; layout = l; fixtures = f
            lights = lights.compactMap { old in
                guard let can = f.first(where: { $0.id == old.id && $0.refusal.isEmpty }) else { return nil }
                var new = old
                if can.channels != old.can.channels { new.hand = [:] }
                new.can = can
                return new
            }
            for l in lights { if let lead = l.follows?.lead, !lights.contains(where: { $0.id == lead }) { letGo(l.id) } }
            error = nil
            changed()
        } catch { self.error = error.localizedDescription }
    }

    // MARK: the lights

    func add(_ f: BenchFixture) {
        guard lights.count < Self.most, f.refusal.isEmpty, !lights.contains(where: { $0.id == f.id }) else { return }
        var l = Light(can: f)
        l.look = together
        lights.append(l)
        changed()
    }

    func remove(_ id: String) {
        for l in lights where l.follows?.lead == id { letGo(l.id) }
        lights.removeAll { $0.id == id }
        if only == id { only = nil }
        changed()
    }

    func edit(_ id: String, _ change: (inout Light) -> Void) {
        guard let i = lights.firstIndex(where: { $0.id == id }) else { return }
        change(&lights[i])
        changed()
    }

    /// The lights this one can follow: no hazer, and none that follows another itself.
    func leads(for id: String) -> [Light] { lights.filter { $0.id != id && $0.can.smoke == nil && $0.follows == nil } }

    /// Lets a light play what another one does, as its clone or its mirror; nil: on its own again, as it stands.
    func follow(_ id: String, _ follow: BenchFollow?) {
        guard let i = lights.firstIndex(where: { $0.id == id }), lights[i].follows != follow else { return }
        if let follow {
            guard leads(for: id).contains(where: { $0.id == follow.lead }) else { return }
            lights[i].follows = follow
            lights[i].hand = [:]
            for k in lights.indices where lights[k].follows?.lead == id {    // those that followed it go along
                lights[k].follows = BenchFollow(lead: follow.lead, mirror: lights[k].follows!.mirror != follow.mirror)
            }
        } else { letGo(id) }
        changed()
    }

    private func letGo(_ id: String) {
        guard let i = lights.firstIndex(where: { $0.id == id }), let f = lights[i].follows else { return }
        if let lead = lights.first(where: { $0.id == f.lead }) {
            lights[i].look = lead.look
            if f.mirror { lights[i].look.pan = -lead.look.pan }
        }
        lights[i].follows = nil
    }

    /// One control for all: every light gets this value, its own others stay.
    func all<V>(_ key: WritableKeyPath<BenchLook, V>, _ value: V) {
        together[keyPath: key] = value
        for i in lights.indices { lights[i].look[keyPath: key] = value }
        changed()
    }

    func setChannel(_ id: String, _ ch: Int, _ value: Int) {
        edit(id) { l in
            guard l.played.indices.contains(ch) else { return }
            l.hand[ch] = value == l.played[ch] ? nil : BenchHand(value: value, then: l.played[ch])
        }
    }

    /// Everything as the bench starts: centred, white, open.
    func reset() {
        together = BenchLook()
        for i in lights.indices { lights[i].look = together; lights[i].hand = [:]; lights[i].on = true }
        blackout = false; only = nil
        changed()
    }

    /// The lamps on: a discharge lamp stays dark until it is told to.
    func strike(_ ids: [String]) {
        strikes += ids + lights.filter { l in l.can.lamp && !ids.contains(l.id) && ids.contains { $0 == l.follows?.lead } }.map(\.id)
        changed()
    }

    /// A puff of smoke: full for a few seconds, then nothing.
    func puff(_ id: String) {
        edit(id) { $0.on = true; $0.look.smoke = 1 }
        Task { try? await Task.sleep(for: .seconds(4)); edit(id) { $0.look.smoke = 0 } }
    }

    // MARK: sending

    func start() { live = true; changed(); keepLit() }
    func stop() {
        for i in lights.indices where lights[i].can.smoke != nil { lights[i].look.smoke = 0; lights[i].hand = [:] }   // no smoke by surprise the next time
        guard live else { return }
        live = false; keep?.cancel(); changed()
    }

    /// The engine switches the bench off when it hears nothing: while this page is open it hears from us.
    private func keepLit() {
        keep?.cancel()
        keep = Task { [weak self] in
            while !Task.isCancelled {
                try? await Task.sleep(for: .seconds(15))
                guard !Task.isCancelled, let self, self.live else { return }
                self.changed()
            }
        }
    }

    /// Sends the newest state, one call at a time: while one is under way the values in between are skipped.
    private func changed() {
        dirty = true
        guard pump == nil else { return }
        pump = Task {
            while dirty {
                dirty = false
                await send()
                try? await Task.sleep(for: .milliseconds(25))
            }
            pump = nil
        }
    }

    private func send() async {
        guard let api else { return }
        let sent = lights, struck = live ? strikes : []
        if live { strikes = [] }
        let orders = sent.map { BenchOrder(fixture: $0.id, look: $0.look, on: $0.on && ($0.can.smoke != nil || (!blackout && (only == nil || only == $0.id))), hand: $0.hand, follows: $0.follows) }
        do {
            if lit && (!live || orders.isEmpty) {      // off
                _ = try await api.bench(layout: layout, lights: [])
                lit = false
            }
            guard !orders.isEmpty else { return }
            if live { lit = true }
            let r = try await api.bench(layout: layout, lights: orders, strike: struck, preview: !live)
            for got in r.lights {
                guard let i = lights.firstIndex(where: { $0.id == got.fixture }),
                      let was = sent.first(where: { $0.id == got.fixture }) else { continue }
                lights[i].values = got.values
                lights[i].played = got.played
                let holds = Set(got.hand.compactMap(\.first))
                for (ch, h) in was.hand where !holds.contains(ch) && lights[i].hand[ch] == h { lights[i].hand[ch] = nil }
            }
            error = nil
        } catch {
            self.error = error.localizedDescription
            live = false                                // the engine lets the lights go dark by itself
            keep?.cancel()
        }
    }
}
