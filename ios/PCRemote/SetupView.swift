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
        ZStack {
            Color(red: 0.965, green: 0.965, blue: 0.975).ignoresSafeArea()
            VStack(spacing: 0) {
                Spacer(minLength: 25)
                ZStack {
                    RoundedRectangle(cornerRadius: 23, style: .continuous)
                        .fill(Color(red: 0.10, green: 0.105, blue: 0.12))
                        .frame(width: 76, height: 76)
                    Image(systemName: "desktopcomputer")
                        .font(.system(size: 31, weight: .medium))
                        .foregroundStyle(.white)
                }
                .padding(.bottom, 25)

                Text("PC Remote")
                    .font(.system(size: 31, weight: .bold, design: .rounded))
                    .tracking(-1)
                    .foregroundStyle(Color(red: 0.10, green: 0.105, blue: 0.12))
                Text("Your desktop, wherever you are.")
                    .font(.system(size: 15, weight: .regular))
                    .foregroundStyle(.secondary)
                    .padding(.top, 7)

                VStack(alignment: .leading, spacing: 12) {
                    Text("SERVER ADDRESS")
                        .font(.system(size: 10, weight: .bold))
                        .tracking(1.4)
                        .foregroundStyle(.secondary)
                    TextField("pcremote.your-name.ts.net", text: $text)
                        .keyboardType(.URL)
                        .textContentType(.URL)
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled()
                        .padding(.horizontal, 16)
                        .frame(height: 54)
                        .background(Color(red: 0.965, green: 0.965, blue: 0.975))
                        .clipShape(RoundedRectangle(cornerRadius: 15, style: .continuous))
                        .overlay(RoundedRectangle(cornerRadius: 15, style: .continuous)
                            .stroke(Color.black.opacity(0.07), lineWidth: 1))
                        .onSubmit(save)

                    if !error.isEmpty {
                        Text(error)
                            .font(.footnote)
                            .foregroundStyle(.red)
                    }

                    Button(action: save) {
                        HStack {
                            Text("Connect")
                            Spacer()
                            Image(systemName: "arrow.right")
                        }
                        .font(.system(size: 16, weight: .semibold))
                        .foregroundStyle(.white)
                        .padding(.horizontal, 19)
                        .frame(height: 54)
                        .background(Color(red: 0.10, green: 0.105, blue: 0.12))
                        .clipShape(RoundedRectangle(cornerRadius: 15, style: .continuous))
                    }
                    .padding(.top, 3)

                    if canCancel {
                        Button("Cancel") { onDone(nil) }
                            .font(.system(size: 14, weight: .medium))
                            .foregroundStyle(.secondary)
                            .frame(maxWidth: .infinity)
                            .padding(.top, 5)
                    }
                }
                .padding(22)
                .background(.white)
                .clipShape(RoundedRectangle(cornerRadius: 25, style: .continuous))
                .overlay(RoundedRectangle(cornerRadius: 25, style: .continuous)
                    .stroke(Color.white, lineWidth: 1))
                .shadow(color: .black.opacity(0.055), radius: 24, x: 0, y: 12)
                .padding(.top, 38)

                Spacer()
                HStack(spacing: 7) {
                    Image(systemName: "lock.fill")
                    Text("PRIVATE · ENCRYPTED CONNECTION")
                        .tracking(1.1)   // Text-level tracking works on iOS 15
                }
                .font(.system(size: 9, weight: .bold))
                .foregroundStyle(.tertiary)
                .padding(.bottom, 15)
            }
            .padding(.horizontal, 25)
        }
        .onAppear { text = initialURL }
    }

    private func save() {
        if text.lowercased().hasPrefix("http://") {
            error = "The address must use a secure https:// connection."
            return
        }
        guard let url = normalizeGatewayURL(text) else {
            error = "Enter a valid server address, such as pcremote.example.ts.net."
            return
        }
        error = ""
        onDone(url)
    }
}
