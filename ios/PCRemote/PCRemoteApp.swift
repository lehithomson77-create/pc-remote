import SwiftUI

@main
struct PCRemoteApp: App {
    @AppStorage("gatewayURL") private var gatewayURL: String = ""
    @State private var editingURL = false

    var body: some Scene {
        WindowGroup {
            Group {
                if let url = URL(string: gatewayURL), !gatewayURL.isEmpty, !editingURL {
                    RemoteWebView(url: url, onChangeURL: { editingURL = true })
                        .ignoresSafeArea()
                } else {
                    SetupView(initialURL: gatewayURL, canCancel: !gatewayURL.isEmpty) { newURL in
                        if let newURL = newURL { gatewayURL = newURL }
                        editingURL = false
                    }
                }
            }
            .preferredColorScheme(.light)
            .statusBarHidden(true)
        }
    }
}
