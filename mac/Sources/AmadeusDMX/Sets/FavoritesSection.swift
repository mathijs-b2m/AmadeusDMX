// A model's favourite colours and gobos (GET/POST /api/fixture/favorites): click one to mark it with a star. The show
// prefers them on every fixture of this model in your sets (a wheel takes a favourite colour near the one wanted, a
// gobo look turns favourites up more often, a phrase leans to a palette with a favourite in it); it isn't limited to
// them. Only shown for a model with a colour wheel or gobos the show plays.
import AmadeusKit
import AppKit
import SwiftUI

struct FavoritesSection: View {
    @Environment(AppModel.self) private var model
    let key: String
    let name: String

    @State private var favs: Favorites?
    @State private var problems: [String] = []
    @State private var busy = false

    var body: some View {
        Group {
            if let favs, !favs.colors.isEmpty || !favs.gobos.isEmpty {
                SwiftUI.Section {
                    if !favs.colors.isEmpty {
                        Text("Colours").font(.subheadline).foregroundStyle(.secondary)
                        LazyVGrid(columns: [GridItem(.adaptive(minimum: 46), spacing: 8)], alignment: .leading, spacing: 8) {
                            ForEach(favs.colors) { c in colourChip(c) }
                        }
                    }
                    if !favs.gobos.isEmpty {
                        Text("Gobos").font(.subheadline).foregroundStyle(.secondary)
                        LazyVGrid(columns: [GridItem(.adaptive(minimum: 46), spacing: 8)], alignment: .leading, spacing: 8) {
                            ForEach(favs.gobos) { g in goboChip(g) }
                        }
                    }
                    ForEach(problems, id: \.self) { p in
                        Label(p, systemImage: "exclamationmark.triangle.fill").foregroundStyle(.orange)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                } header: {
                    Text("Favourites")
                } footer: {
                    Text("Click a colour or gobo to star it. The show picks starred ones more often on every \(name) in "
                         + "your sets, without leaving the others out.")
                }
            }
        }
        .task(id: key) { await load() }
    }

    private func colourChip(_ c: Favorites.Colour) -> some View {
        let rgb = c.rgb + [0, 0, 0]
        return Button { toggle(colour: c.index) } label: {
            ZStack(alignment: .topTrailing) {
                Circle().fill(Color(red: rgb[0], green: rgb[1], blue: rgb[2]))
                    .overlay(Circle().strokeBorder(c.favorite ? Color.accentColor : .secondary.opacity(0.4),
                                                   lineWidth: c.favorite ? 3 : 1))
                    .frame(width: 34, height: 34).padding(4)
                star(c.favorite)
            }
        }
        .buttonStyle(.plain).disabled(busy)
        .help("\(c.name)\(c.favorite ? " · favourite" : "")")
        .accessibilityLabel("\(c.name)\(c.favorite ? ", favourite" : "")")
    }

    private func goboChip(_ g: Favorites.Gobo) -> some View {
        Button { toggle(gobo: g.number) } label: {
            ZStack(alignment: .topTrailing) {
                Group {
                    if let data = Data(base64Encoded: g.picture), let img = NSImage(data: data) {
                        Image(nsImage: img).resizable().interpolation(.medium)
                    } else {
                        Text("\(g.number)").font(.caption.bold()).foregroundStyle(.white)
                            .frame(maxWidth: .infinity, maxHeight: .infinity)
                    }
                }
                .frame(width: 34, height: 34).background(.black).clipShape(Circle())
                .overlay(Circle().strokeBorder(g.favorite ? Color.accentColor : .secondary.opacity(0.4),
                                               lineWidth: g.favorite ? 3 : 1))
                .padding(4)
                star(g.favorite)
            }
        }
        .buttonStyle(.plain).disabled(busy)
        .help("\(g.number) · \(g.name)\(g.favorite ? " · favourite" : "")")
        .accessibilityLabel("Gobo \(g.number), \(g.name)\(g.favorite ? ", favourite" : "")")
    }

    @ViewBuilder
    private func star(_ on: Bool) -> some View {
        if on {
            Image(systemName: "star.fill").font(.system(size: 11)).foregroundStyle(.yellow)
                .shadow(color: .black.opacity(0.6), radius: 1)
        }
    }

    private func load() async {
        problems = []
        do { favs = try await model.api.favorites(key: key) } catch { favs = nil }
    }

    private func toggle(colour index: Int) {
        guard var f = favs, let i = f.colors.firstIndex(where: { $0.index == index }) else { return }
        f.colors[i].favorite.toggle()
        save(f, colors: f.colors.filter(\.favorite).map(\.index), gobos: nil)
    }

    private func toggle(gobo number: Int) {
        guard var f = favs, let i = f.gobos.firstIndex(where: { $0.number == number }) else { return }
        f.gobos[i].favorite.toggle()
        save(f, colors: nil, gobos: f.gobos.filter(\.favorite).map(\.number))
    }

    private func save(_ f: Favorites, colors: [Int]?, gobos: [Int]?) {
        let before = favs
        favs = f
        busy = true
        Task {
            defer { busy = false }
            do {
                problems = try await model.api.saveFavorites(key: key, colors: colors, gobos: gobos)
            } catch { problems = [error.localizedDescription] }
            if !problems.isEmpty { favs = before }
        }
    }
}
