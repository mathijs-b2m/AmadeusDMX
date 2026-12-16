// Wizard: the set, the rig and how the set goes on it, before anything is made.
import AmadeusKit
import SwiftUI

struct ReviewStep: View {
    @Bindable var w: WizardModel

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            StepHeader(symbol: "checklist", title: "Ready to Create",
                       text: "Your set (the fixtures) goes on the rig (the venue). Later you can mount the same set on other rigs.")
            Form {
                SwiftUI.Section("1 · The set") {
                    NameField(title: "Set name", text: $w.name,
                              taken: w.setNameTaken ? "You have a set called “\(WizardModel.safe(w.name))” already: give this one another name." : nil)
                    LabeledContent("DMX output", value: w.outputText)
                    LabeledContent("Fixtures") {
                        VStack(alignment: .trailing) { ForEach(w.planned) { p in Text("\(p.count)× \(p.entry.model)") } }
                    }
                    LabeledContent("Director", value: w.directors.first { $0.value == w.director }?.label ?? w.director)
                }
                SwiftUI.Section("2 · The rig") {
                    if w.useExistingRig {
                        LabeledContent("Rig", value: w.existingRig)
                    } else {
                        NameField(title: "Rig name", text: $w.rigName,
                                  taken: w.rigNameTaken ? "You have a rig called “\(WizardModel.safe(w.rigName))” already: give this one another name, or go back and choose it under “A rig I have”." : nil)
                        LabeledContent("Rig", value: w.template.title)
                        LabeledContent("Size", value: "\(w.width.formatted()) m wide\(w.template == .floor ? "" : ", trusses at \(w.height.formatted()) m")")
                        LabeledContent("LED wall", value: w.ledWall ? "Yes" : "No")
                    }
                }
                SwiftUI.Section("3 · On the rig") {
                    LabeledContent("Fixtures", value: w.autoMount ? "Auto-mounted" : "Placed by hand in the rig editor")
                }
            }
            .formStyle(.grouped)
        }
    }
}

/// A name you can change, in a box that shows it can be typed in; a note under it when it is taken.
private struct NameField: View {
    var title: String
    @Binding var text: String
    var taken: String?

    var body: some View {
        LabeledContent(title) {
            VStack(alignment: .trailing, spacing: 4) {
                TextField(title, text: $text, prompt: Text("a name"))
                    .labelsHidden().textFieldStyle(.roundedBorder).multilineTextAlignment(.trailing).frame(maxWidth: 260)
                if let taken {
                    Text(taken).font(.caption).foregroundStyle(.orange).multilineTextAlignment(.trailing)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
        }
    }
}
