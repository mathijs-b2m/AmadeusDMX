// A smallest size, said without measuring what is in it.
//
// AppKit asks each SwiftUI hosting view (the window's root, a split view's columns, the view beside an inspector)
// for its minimum size again after every change of layout, and SwiftUI answers by measuring everything in it at
// zero size: the stage, the cards, every ScrollView. In a live show the feed changes the view many times a second,
// so that measuring alone kept the main thread busy and anything animated (the night card opening and closing)
// crawled. This layout gives the minimum straight away and only lays the content out at the size it really gets.
import SwiftUI

struct MinSizeLayout: Layout {
    var width: CGFloat
    var height: CGFloat

    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        // nil (the ideal size) and zero (the minimum) both get the minimum: the window's default size is set elsewhere
        CGSize(width: max(width, proposal.width ?? 0), height: max(height, proposal.height ?? 0))
    }

    func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
        for view in subviews { view.place(at: bounds.origin, anchor: .topLeading, proposal: ProposedViewSize(bounds.size)) }
    }
}

extension View {
    /// The smallest size of a window or a pane, without measuring the content for it (see `MinSizeLayout`).
    /// Use it in place of `.frame(minWidth:minHeight:)` at the root of anything a live show updates.
    func minSizeWithoutMeasuring(width: CGFloat, height: CGFloat) -> some View {
        MinSizeLayout(width: width, height: height) { self }
    }
}
