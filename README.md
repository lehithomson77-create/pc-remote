# PC Remote

Control your Windows PC from your iPhone, from anywhere, and turn it on remotely.

```
iPhone app ──internet──▶ Tailscale Funnel ──▶ Raspberry Pi (always on) ──home network──▶ Windows PC
                          (free https link)     login · wake · shortcuts                 TightVNC + helper
```

- **Raspberry Pi**: the free public link, password login, "Turn on PC" (Wake-on-LAN), forwarding the screen.
- **Windows PC**: TightVNC (screen, mouse and keyboard) and a small helper for the shortcut buttons.
- **iPhone app**: opens it all full screen. GitHub builds the unsigned IPA, and you sign it.

Only the Pi can be reached from the internet. Your PC only accepts connections from the Pi.

---

## Step 1: Windows PC (about 15 min)

1. **Turn on Wake-on-LAN in the BIOS.** Restart, press `Del` or `F2` at the logo, and look for *Wake on LAN*, *Power On By PCI-E*, or *Resume by LAN*, and set it to **Enabled**. If you see *ErP* or *EuP Ready*, set it to **Disabled**. Save and exit.
2. **Install TightVNC.** Get it from <https://www.tightvnc.com/download.php>. Choose *Custom* and install only **TightVNC Server**. When it asks for passwords, set a **remote access password** (max 8 characters, and remember it) and an administrative password.
3. **Install Python** from <https://www.python.org/downloads/> **while signed in to the account you use every day**. On the first screen, untick "Use admin privileges when installing py.exe", tick **"Add python.exe to PATH"**, and click **Install Now**. No admin is needed for this.
4. **Run the setup script.** Download this repo (green **Code** button, then *Download ZIP*) and extract it. Open a **normal PowerShell** (not as administrator), then:
   ```powershell
   $s = Get-ChildItem "$env:USERPROFILE\Downloads\pc-remote-main" -Recurse -Filter setup-pc.ps1 | Select-Object -First 1; cd $s.DirectoryName; powershell -ExecutionPolicy Bypass -File .\setup-pc.ps1
   ```
   It asks for the Pi's IP address (on the Pi, run `hostname -I` to see it) and (optionally) your Minecraft server's start file. Near the end, Windows asks for an **admin password** once, for the firewall and Wake-on-LAN settings. If you have a standard account, ask whoever has the admin account to type it. At the end it shows your **PC IP, PC MAC, and Helper secret**. Keep that window open for Step 2.
5. **Give the PC a fixed IP.** In your router's app or website, find *DHCP reservation* (sometimes called *fixed IP* or *reserved IP*) and reserve the PC's current IP.

## Step 2: Raspberry Pi (about 10 min)

On the Pi (or over SSH):
```bash
git clone https://github.com/YOUR-USERNAME/pc-remote.git
cd pc-remote/gateway
sudo bash install.sh
```
The installer:
1. Installs **Tailscale**. Open the link it shows and log in with a free account. If it shows a second link to enable **Funnel/HTTPS**, open that one and approve it too.
2. Asks your questions: a **new app password** (6+ characters), then the **PC IP, MAC, VNC password and Helper secret** from Step 1.
3. Finishes with **your app address**, like `https://pcremote.tail1234.ts.net`. It can take up to 10 minutes to start working the first time.

Give the Pi a fixed IP in your router too.

## Step 3: iPhone app

1. On GitHub, open your repo, then **Releases**, then **PC Remote (latest build)**, and download **PCRemote.ipa**. It's built automatically each time the `ios` folder changes. You can also start a build from **Actions**, then **Build IPA**, then **Run workflow**.
2. Sign and install it with your signer (for example, kravasigner).
3. Open **PC Remote** and paste your app address. Log in with your app password.

## Using it

| You see | What it means |
|---|---|
| **Your PC is off**, with a **Turn on PC** button | Tap the button. It takes about 30–60 seconds. |
| Your PC screen | Tap to click, drag to move the mouse, tap with two fingers to right-click, drag with two fingers to scroll |

Toolbar: ⌨️ keyboard · Esc · Tab · ⊞ Windows key · C‑A‑D (Ctrl+Alt+Del) · 🔍 fit/actual size · ⚡ shortcuts · ⚙️ settings (reconnect, log out, change address).

## Changing things

- **App password, PC details:** `sudo bash install.sh --reconfigure` on the Pi.
- **Minecraft server path:** edit `%LOCALAPPDATA%\PCRemote\helper_config.json` on the PC (`"minecraft_path": "C:\\MCServer\\start.bat"`, with double backslashes), then sign out and back in.
- **Shortcut buttons:** edit the `"shortcuts"` list in `/opt/pcremote/config.json` on the Pi, then run `sudo systemctl restart pcremote-gateway`. Available ids: `lock`, `sleep`, `restart`, `shutdown`, `minecraft`.

## Troubleshooting

- **"Can't reach PC Remote":** the Pi is off or offline. On the Pi, check with `systemctl status pcremote-gateway` and `tailscale funnel status`.
- **"PC didn't turn on":** check the BIOS setting from Step 1. Make sure the PC was shut down normally (not unplugged) and is on Ethernet. In Device Manager, open your network adapter, go to Power Management, and tick "Allow this device to wake the computer".
- **"VNC password doesn't match":** the VNC password on the Pi must match TightVNC's. Run `--reconfigure` on the Pi.
- **Shortcuts say they can't reach the helper:** sign out and back in on the PC (the helper starts at login), or check `%LOCALAPPDATA%\PCRemote\helper.log`.
- **Too many wrong passwords:** login locks for 15 minutes after 5 wrong tries.
- **Pi logs:** `journalctl -u pcremote-gateway -f`

## For developers

- Gateway and helper use only the Python standard library. Run tests with `python3 -m pytest`. To check the UI in a browser: `python3 gateway/tests/e2e_ui.py` (needs Playwright).
- iOS: `cd ios && xcodegen generate` and open the project in Xcode, or let GitHub Actions build it.
- Design and plan: `docs/`.
