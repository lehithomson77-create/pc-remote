# PC Remote — Design

## Why
Control my Windows PC from my iPhone from anywhere (school, a friend's house, on cell data) through my own app, at no ongoing cost, and be able to turn the PC on remotely when it's off.

## What it is
Three parts working together:

| Part | Runs on | Job |
|---|---|---|
| **Gateway** | Raspberry Pi (always on, home network) | Free public HTTPS address, password login, "is the PC on?" check, Wake-on-LAN, forwards the screen connection to the PC, sends shortcut commands to the PC |
| **PC side** | Windows PC (Ethernet) | VNC server (screen + mouse/keyboard) and a tiny helper that runs shortcut commands |
| **iPhone app** | iPhone (unsigned IPA, user signs with kravasigner) | Opens the gateway full screen, stores the address, adds touch controls, keyboard button and shortcut bar |

How you use it: tap the app → enter password → screen shows **"PC is off — Turn on"** or your live PC screen with a shortcut bar.

## Goals
- Works from anywhere over the internet, through one stable free URL that's built into the app.
- Live full PC screen: tap = click, drag = move mouse, two-finger tap = right click, pinch = zoom, button = keyboard.
- "Turn on PC" button (Wake-on-LAN, sent by the Pi).
- Shortcut bar with one-tap actions (see Shortcuts).
- Free: no paid hosting, domain or subscription.

## Non-goals
- PC audio, file transfer, multiple monitors (first monitor only), game-level smoothness.
- App Store distribution.

## Anti-goals (would be a failure even if it "works")
- Anyone besides the owner can reach the PC. The VNC server and helper must never be exposed to the internet, only to the Pi.
- Password can be guessed by trying lots of times.
- Having to re-type the URL or rebuild the app when something changes.

## Approaches considered
- **A. Custom screen streaming (Python screenshots → phone).** Full control, but laggier on cell data and more fragile. Not chosen.
- **B. Proven VNC engine + custom gateway and app. (Chosen.)** Smoother and more reliable. Custom work goes into login, wake, shortcuts and the app.
- **Off-the-shelf remote apps (RustDesk, Moonlight, etc.).** Smooth but not your own app, no built-in wake/shortcut flow. Dropped.

## How it's built

### Free public link: Tailscale Funnel (on the Pi)
- Gives a stable free URL like `https://pcremote.<tailnet>.ts.net` with automatic HTTPS. No port forwarding on the router.
- Only the Pi is published. The PC never gets a public address.

### Gateway (Pi): one Python service
- Python 3 + aiohttp, run as a systemd service so it starts on boot.
- **Login:** single password (hashed in config), session cookie (HttpOnly, Secure, 30-day), lockout after 5 wrong tries for 15 minutes.
- **Status:** checks whether the PC answers on its VNC port → "on" / "off".
- **Wake:** sends a Wake-on-LAN magic packet to the PC's MAC address.
- **Screen:** serves noVNC (web VNC viewer) and proxies its WebSocket to the PC's VNC port on the home network. Only logged-in sessions can open it.
- **Shortcuts:** forwards button presses to the PC helper with a shared secret.
- Config file: password hash, PC IP, PC MAC, VNC password, helper secret, shortcut list.

### PC side (Windows)
- **VNC server:** TightVNC (free, works on Windows Home). VNC password set; Windows Firewall rule allows the VNC port **only from the Pi's IP**.
- **Helper:** small Python script (runs at login, hidden) listening on the home network, accepts only the Pi's IP + shared secret, runs pre-defined commands only (no arbitrary commands).
- **One-time settings:** BIOS Wake-on-LAN on; Ethernet adapter "Wake on Magic Packet" on; turn off Windows Fast Startup (it often blocks waking); give the PC a fixed IP via the router.

### iPhone app
- SwiftUI + WKWebView. First launch: enter the gateway URL once (saved). No rebuild needed if it changes.
- Full-screen, no Safari bars, stays logged in, reconnects when reopened.
- The gateway web page provides the screen, touch controls, keyboard button and shortcut bar, so updates on the Pi apply without rebuilding the IPA.
- **Build:** project defined with XcodeGen; GitHub Actions workflow on a free macOS runner builds an **unsigned IPA** you download from GitHub and sign with kravasigner.

### Shortcuts (default set: my call, editable in the Pi config)
- Lock PC
- Sleep
- Restart
- Shut down (with "are you sure?")
- Start Minecraft server (needs the server's folder/start file)

## Setup the user will do (with step-by-step guide)
1. PC: install TightVNC + helper, the one-time Windows/BIOS settings.
2. Pi: install Tailscale, run the gateway installer script, turn on Funnel.
3. GitHub: upload the app project, download the built IPA, sign and install.

## Left to the builder
- noVNC touch-gesture tuning, UI styling, exact helper port numbers, installer script details, error messages.
