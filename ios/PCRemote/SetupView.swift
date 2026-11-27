import SwiftUI

/// Turns what the user typed into a clean https URL string, or nil if it isn't usable.
func normalizeGatewayURL(_ input: String) -> String? {
    var text = input.trimmingCharacters(in: .whitespacesAndNewlines)
    if text.isEmpty { return nil }
    if !text.lowercased().hasPrefix("http://") && !text.lowercased().hasPrefix("https://") {
        text = "https://" + text
    }
    guard let comps = URLComponents(string: text),
          comps.scheme?.lowercased() == "https",
          let host = comps.host, host.contains(".") else { return nil }
    var clean = URLComponents()
    clean.scheme = "https"
    clean.host = host.lowercased()
    clean.port = comps.port
    clean.path = "/"
    return clean.string
}

struct SetupView: View {
    let initialURL: String
    let canCancel: Bool
    let onDone: (String?) -> Void

    @State private var text = ""
    @State private var error = ""

    var body: some View {
        VStack(spacing: 18) {
            Spacer()
            Text("🖥️").font(.system(size: 64))
            Text("PC Remote").font(.largeTitle).bold()
            Text("Enter the address your Raspberry Pi showed at the end of setup.")
                .font(.subheadline)
                .foregroundColor(.secondary)
                .multilineTextAlignment(.center)

            TextField("https://pcremote.your-name.ts.net", text: $text)
                .keyboardType(.URL)
                .textContentType(.URL)
                .autocapitalization(.none)
                .disableAutocorrection(true)
                .padding(14)
                .background(Color(white: 0.12))
                .cornerRadius(12)
                .onSubmit(save)

            if !error.isEmpty {
                Text(error).foregroundColor(.red).font(.footnote)
            }

            Button(action: save) {
                Text("Save").bold().frame(maxWidth: .infinity).padding(14)
            }
            .background(Color.blue)
            .foregroundColor(.white)
            .cornerRadius(12)

            if canCancel {
                Button("Cancel") { onDone(nil) }.foregroundColor(.secondary)
            }
            Spacer()
            Spacer()
        }
        .padding(24)
        .onAppear { text = initialURL }
    }

    private func save() {
        if text.lowercased().hasPrefix("http://") {
            error = "The address must start with https://"
            return
        }
        guard let url = normalizeGatewayURL(text) else {
            error = "That doesn't look like a valid address."
            return
        }
        error = ""
        onDone(url)
    }
}
