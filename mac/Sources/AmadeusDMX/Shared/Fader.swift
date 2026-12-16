// A slider for values that matter one by one (DMX): a wide bar you can grab anywhere, − and + for one step (held:
// on and on), the value to type. Holding ⌥ while dragging moves ten times finer.
import SwiftUI

struct Fader: View {
    @Binding var value: Double
    var range: ClosedRange<Double> = 0...255
    var step: Double = 1
    var centred = false                 // filled from the middle (pan and tilt)
    var tint: Color = .accentColor
    var fieldWidth: CGFloat = 46
    @State private var dragFrom: (value: Double, x: CGFloat, fine: Bool)?

    private func set(_ v: Double) {
        let s = min(max((v / step).rounded() * step, range.lowerBound), range.upperBound)
        if s != value { value = s }
    }
    private var share: Double {
        let span = range.upperBound - range.lowerBound
        return span > 0 ? min(max((value - range.lowerBound) / span, 0), 1) : 0
    }

    var body: some View {
        HStack(spacing: 6) {
            nudge("minus", -step)
            GeometryReader { g in
                let w = g.size.width, x = w * share
                ZStack(alignment: .leading) {
                    RoundedRectangle(cornerRadius: 6).fill(.quaternary)
                    Rectangle().fill(tint.opacity(0.55))
                        .frame(width: centred ? abs(x - w / 2) : x)
                        .offset(x: centred ? min(x, w / 2) : 0)
                    RoundedRectangle(cornerRadius: 2).fill(.white)
                        .frame(width: 4).offset(x: min(max(x - 2, 0), w - 4))
                }
                .clipShape(.rect(cornerRadius: 6))
                .contentShape(.rect)
                .gesture(DragGesture(minimumDistance: 0).onChanged { d in
                    guard w > 0 else { return }
                    let fine = NSEvent.modifierFlags.contains(.option)
                    if dragFrom == nil && !fine {     // the press: where you click
                        set(range.lowerBound + (range.upperBound - range.lowerBound) * Double(d.location.x / w))
                    }
                    if dragFrom == nil || dragFrom!.fine != fine { dragFrom = (value, d.location.x, fine) }
                    let from = dragFrom!
                    let moved = Double((d.location.x - from.x) / w) * (range.upperBound - range.lowerBound)
                    set(from.value + moved * (fine ? 0.1 : 1))
                }.onEnded { _ in dragFrom = nil })
            }
            .frame(height: 24)
            .frame(minWidth: 70)
            .help("Drag, or click where you want it. Hold ⌥ to move ten times finer")
            nudge("plus", step)
            TextField("", value: Binding(get: { value }, set: { set($0) }), format: .number.precision(.fractionLength(0)))
                .textFieldStyle(.roundedBorder)
                .multilineTextAlignment(.trailing)
                .monospacedDigit()
                .frame(width: fieldWidth)
        }
        .accessibilityElement(children: .contain)
        .accessibilityValue("\(Int(value))")
    }

    private func nudge(_ symbol: String, _ by: Double) -> some View {
        Button { set(value + by) } label: { Image(systemName: symbol).frame(width: 14, height: 14) }
            .buttonStyle(.bordered).controlSize(.small)
            .buttonRepeatBehavior(.enabled)
            .accessibilityLabel(by < 0 ? "One less" : "One more")
    }
}
