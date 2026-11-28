import SwiftUI
import WebKit

/// Full-screen web view showing the PC Remote gateway page.
struct RemoteWebView: UIViewRepresentable {
    let url: URL
    let onChangeURL: () -> Void

    func makeCoordinator() -> Coordinator { Coordinator(self) }

    func makeUIView(context: Context) -> WKWebView {
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .default()          // keeps the login cookie between launches
        config.allowsInlineMediaPlayback = true
        config.userContentController.add(context.coordinator, name: "pcremote")

        let webView = WKWebView(frame: .zero, configuration: config)
        webView.navigationDelegate = context.coordinator
        webView.isOpaque = false
        webView.backgroundColor = .black
        webView.scrollView.backgroundColor = .black
        webView.scrollView.isScrollEnabled = false
        webView.scrollView.bounces = false
        webView.scrollView.contentInsetAdjustmentBehavior = .never
        webView.allowsBackForwardNavigationGestures = false
        context.coordinator.webView = webView
        context.coordinator.loadedURL = url
        webView.load(URLRequest(url: url))
        return webView
    }

    func updateUIView(_ webView: WKWebView, context: Context) {
        context.coordinator.parent = self
        if context.coordinator.loadedURL != url {
            context.coordinator.loadedURL = url
            webView.load(URLRequest(url: url))
        }
    }

    static func dismantleUIView(_ webView: WKWebView, coordinator: Coordinator) {
        webView.configuration.userContentController.removeScriptMessageHandler(forName: "pcremote")
    }

    final class Coordinator: NSObject, WKScriptMessageHandler, WKNavigationDelegate {
        var parent: RemoteWebView
        weak var webView: WKWebView?
        var loadedURL: URL?

        init(_ parent: RemoteWebView) { self.parent = parent }

        // Messages from the page: window.webkit.messageHandlers.pcremote.postMessage("changeURL")
        func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
            guard let body = message.body as? String else { return }
            switch body {
            case "changeURL": parent.onChangeURL()
            case "retry":
                if let url = loadedURL { webView?.load(URLRequest(url: url)) }
            default: break
            }
        }

        // Only allow the gateway's own pages inside the app.
        func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                     decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
            guard let target = action.request.url else { return decisionHandler(.cancel) }
            if target.scheme == "about" || target.host == loadedURL?.host {
                decisionHandler(.allow)
            } else {
                UIApplication.shared.open(target)
                decisionHandler(.cancel)
            }
        }

        func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
            showError(error)
        }

        func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) {
            showError(error)
        }

        func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
            if let url = loadedURL { webView.load(URLRequest(url: url)) }
        }

        private func showError(_ error: Error) {
            let nsError = error as NSError
            if nsError.code == NSURLErrorCancelled { return }
            let message = nsError.localizedDescription
                .replacingOccurrences(of: "&", with: "&amp;")
                .replacingOccurrences(of: "<", with: "&lt;")
            let html = """
            <html><head><meta name="viewport" content="width=device-width,initial-scale=1">
            <style>body{background:#f5f5f7;color:#17181b;font:16px -apple-system;display:flex;align-items:center;
            justify-content:center;height:100vh;margin:0;text-align:center;padding:24px;box-sizing:border-box}
            button{width:100%;padding:14px;border:0;border-radius:12px;font:inherit;margin-top:10px}
            .p{background:#17181b;color:#fff;font-weight:600}.s{background:#f0f0f2;color:#292a2e}</style></head>
            <body><div><div style="font-size:56px">📡</div><h2>Can't reach PC Remote</h2>
            <p style="color:#85878d">\(message)<br><br>Check that your Raspberry Pi is on and connected.</p>
            <button class="p" onclick="webkit.messageHandlers.pcremote.postMessage('retry')">Try again</button>
            <button class="s" onclick="webkit.messageHandlers.pcremote.postMessage('changeURL')">Change address</button>
            </div></body></html>
            """
            webView?.loadHTMLString(html, baseURL: nil)
        }
    }
}
