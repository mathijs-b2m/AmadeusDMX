// "Start with a DJ laptop": VirtualDJ runs on another computer with Amadeus Link; pick it, type its code.
import AmadeusKit
import SwiftUI

struct DJLinkSheet: View {
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    @State private var chosen: String?
    @State private var code = ""
    @State private var filled = ""  // the code that was remembered, not typed
    private let known = KnownDJs()

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            HStack(spacing: 12) {
                Image(systemName: "laptopcomputer.and.arrow.down").font(.largeTitle).foregroundStyle(.tint)
                VStack(alignment: .leading, spacing: 2) {
                    Text("Start with a DJ Laptop").font(.title2.weight(.semibold))
                    Text("The DJ software runs on the DJ’s laptop with Amadeus Link switched on. The show here follows that mix.")
                        .font(.callout).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
                }
            }
            GroupBox("Nearby DJs") {
                VStack(alignment: .leading, spacing: 6) {
                    if model.djs.found.isEmpty {
                        HStack(spacing: 8) {
                            ProgressView().controlSize(.small)
                            Text("Looking… Is Amadeus Link switched on on the DJ laptop, on the same network?")
                                .font(.callout).foregroundStyle(.secondary)
                        }
                        .padding(.vertical, 6)
                    }
                    ForEach(model.djs.found) { dj in
                        Button { choose(dj.name) } label: {
                            HStack {
                                Image(systemName: chosen == dj.name ? "largecircle.fill.circle" : "circle")
                                    .foregroundStyle(.tint)
                                Image(systemName: "laptopcomputer")
                                Text(dj.name)
                                Spacer()
                            }
                            .contentShape(.rect)
                        }
                        .buttonStyle(.plain)
                        .padding(.vertical, 3)
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(6)
            }
            HStack {
                Text("Pairing code")
                TextField("0000", text: $code)
                    .font(.title3.monospacedDigit())
                    .frame(width: 90)
                    .onChange(of: code) { code = String(code.filter(\.isNumber).prefix(4)) }
                Text(!code.isEmpty && code == filled ? "remembered from last time" : "as shown in Amadeus Link on the DJ laptop").font(.caption).foregroundStyle(.secondary)
            }
            HStack {
                Spacer()
                Button("Cancel") { dismiss() }
                Button("Connect and Start") {
                    if let chosen {
                        known.remember(chosen, code: code)
                        model.takeEdited()
                        model.startLive(dj: chosen, code: code)
                    }
                    dismiss()
                }
                .buttonStyle(.borderedProminent)
                .keyboardShortcut(.defaultAction)
                .disabled(chosen == nil || code.count != 4)
            }
        }
        .padding(22)
        .frame(width: 520)
        .onAppear {
            model.djs.start()
            autoChoose()
        }
        .onChange(of: model.djs.found) { autoChoose() }
        .onDisappear { model.djs.stop() }
    }

    /// The DJ of last time, or the only one there is (unless you chose already).
    private func autoChoose() {
        if chosen == nil, let dj = known.pick(from: model.djs.found.map(\.name)) { choose(dj) }
    }

    /// That DJ's code goes in the field, unless something else was typed there.
    private func choose(_ dj: String) {
        chosen = dj
        guard code.isEmpty || code == filled else { return }
        filled = known.code(of: dj) ?? ""
        code = filled
    }
}
