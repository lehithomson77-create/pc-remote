# PC Remote - Windows setup
# Right-click > "Run with PowerShell" won't give admin rights, so instead:
#   1. Open PowerShell as Administrator (Start > type PowerShell > Run as administrator)
#   2. cd to this folder, then run:  powershell -ExecutionPolicy Bypass -File .\setup-pc.ps1

$ErrorActionPreference = "Stop"

function Say($msg) { Write-Host "`n==> $msg" -ForegroundColor Cyan }

# --- Admin check -----------------------------------------------------------
$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $isAdmin) { Write-Host "Please run this in PowerShell opened as Administrator." -ForegroundColor Red; exit 1 }

# --- Python ----------------------------------------------------------------
Say "Looking for Python"
$pythonw = $null
foreach ($cmd in @("pythonw.exe", "pyw.exe")) {
    $found = Get-Command $cmd -ErrorAction SilentlyContinue
    if ($found) { $pythonw = $found.Source; break }
}
if (-not $pythonw) {
    Write-Host "Python isn't installed. Get it from https://www.python.org/downloads/ (tick 'Add python.exe to PATH'), then run this again." -ForegroundColor Red
    exit 1
}
Write-Host "Found $pythonw"

# --- Questions -------------------------------------------------------------
Say "A few questions"
$piIp = Read-Host "Raspberry Pi's IP address on your home network (e.g. 192.168.1.20)"
if ($piIp -notmatch '^\d{1,3}(\.\d{1,3}){3}$') { Write-Host "That doesn't look like an IP address." -ForegroundColor Red; exit 1 }
$mcPath = Read-Host "Full path to your Minecraft server start file (e.g. C:\MCServer\start.bat) - press Enter to skip"
$mcPath = $mcPath.Trim('"', ' ')
if ($mcPath -and -not (Test-Path $mcPath -PathType Leaf)) {
    Write-Host "Couldn't find that file - skipping. You can add it later in helper_config.json." -ForegroundColor Yellow
    $mcPath = ""
}

# --- Install helper --------------------------------------------------------
Say "Installing the PC Remote helper"
$dest = Join-Path $env:LOCALAPPDATA "PCRemote"
New-Item -ItemType Directory -Force -Path $dest | Out-Null
Copy-Item -Force (Join-Path $PSScriptRoot "pcremote_helper.py") $dest

$bytes = New-Object byte[] 24
[Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
$secret = [Convert]::ToBase64String($bytes).Replace("+", "-").Replace("/", "_").TrimEnd("=")

$config = [ordered]@{ secret = $secret; allowed_ip = $piIp; port = 8765; minecraft_path = $mcPath }
$config | ConvertTo-Json | Set-Content -Encoding UTF8 (Join-Path $dest "helper_config.json")

# Start at login (hidden)
$startup = [Environment]::GetFolderPath("Startup")
$shell = New-Object -ComObject WScript.Shell
$lnk = $shell.CreateShortcut((Join-Path $startup "PC Remote Helper.lnk"))
$lnk.TargetPath = $pythonw
$lnk.Arguments = "`"$(Join-Path $dest 'pcremote_helper.py')`""
$lnk.WorkingDirectory = $dest
$lnk.Save()
Get-CimInstance Win32_Process -Filter "Name like 'python%'" |
    Where-Object { $_.CommandLine -like "*pcremote_helper.py*" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
Start-Process -FilePath $pythonw -ArgumentList "`"$(Join-Path $dest 'pcremote_helper.py')`"" -WorkingDirectory $dest
Write-Host "Helper installed in $dest and set to start when you log in."

# --- Firewall: only the Pi may connect -------------------------------------
Say "Firewall: allowing only the Raspberry Pi ($piIp)"
Get-NetFirewallRule -DisplayName "PC Remote*" -ErrorAction SilentlyContinue | Remove-NetFirewallRule
New-NetFirewallRule -DisplayName "PC Remote VNC (Pi only)" -Direction Inbound -Protocol TCP -LocalPort 5900 `
    -RemoteAddress $piIp -Action Allow -Profile Any | Out-Null
New-NetFirewallRule -DisplayName "PC Remote Helper (Pi only)" -Direction Inbound -Protocol TCP -LocalPort 8765 `
    -RemoteAddress $piIp -Action Allow -Profile Any | Out-Null
# TightVNC's installer adds rules that let any device on your network connect; turn those off.
$tvnc = Get-NetFirewallRule -ErrorAction SilentlyContinue | Where-Object { $_.DisplayName -like "*TightVNC*" -and $_.Enabled -eq "True" }
if ($tvnc) { $tvnc | Disable-NetFirewallRule; Write-Host "Turned off TightVNC's open-to-everyone firewall rules." }

# --- Wake-on-LAN -----------------------------------------------------------
Say "Setting up Wake-on-LAN"
powercfg /h off   # turns off hibernate + Fast Startup, which block waking and make "Sleep" hibernate
Write-Host "Turned off Fast Startup."
$eth = Get-NetAdapter -Physical | Where-Object { $_.Status -eq "Up" -and $_.MediaType -eq "802.3" } | Select-Object -First 1
if (-not $eth) {
    Write-Host "No connected Ethernet adapter found. Plug in the Ethernet cable and run this again." -ForegroundColor Yellow
} else {
    try { Set-NetAdapterPowerManagement -Name $eth.Name -WakeOnMagicPacket Enabled -ErrorAction Stop } catch {}
    Get-NetAdapterAdvancedProperty -Name $eth.Name -ErrorAction SilentlyContinue |
        Where-Object { $_.DisplayName -like "*Magic Packet*" } |
        ForEach-Object { Set-NetAdapterAdvancedProperty -Name $eth.Name -DisplayName $_.DisplayName -DisplayValue "Enabled" -ErrorAction SilentlyContinue }
    powercfg /deviceenablewake "$($eth.InterfaceDescription)" 2>$null
    $ip = (Get-NetIPAddress -InterfaceIndex $eth.ifIndex -AddressFamily IPv4 | Select-Object -First 1).IPAddress
    $mac = $eth.MacAddress.Replace("-", ":")
}

# --- Summary ---------------------------------------------------------------
Write-Host "`n================  DONE  ================" -ForegroundColor Green
Write-Host "Type these into the Raspberry Pi setup:"
Write-Host "  PC IP address : $ip"
Write-Host "  PC MAC address: $mac"
Write-Host "  Helper secret : $secret"
Write-Host "`nStill to do by hand (see the guide):"
Write-Host "  - Install TightVNC and set a VNC password (8 characters max)."
Write-Host "  - Turn on Wake-on-LAN in your BIOS."
Write-Host "  - Give this PC a fixed IP in your router so the address doesn't change."
