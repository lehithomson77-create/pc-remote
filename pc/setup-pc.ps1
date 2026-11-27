# PC Remote - Windows setup
# Run this in a NORMAL PowerShell window (not "Run as administrator"), signed in to the account
# you use every day. The helper gets installed for that account. Near the end, Windows asks for an
# admin password once - that part (firewall + Wake-on-LAN) runs in a separate window.
#
#   powershell -ExecutionPolicy Bypass -File .\setup-pc.ps1

$ErrorActionPreference = "Stop"

function Say($msg) { Write-Host "`n==> $msg" -ForegroundColor Cyan }

# --- Python ----------------------------------------------------------------
Say "Looking for Python"
$pythonw = $null
foreach ($cmd in @("pythonw.exe", "pyw.exe")) {
    $found = Get-Command $cmd -ErrorAction SilentlyContinue
    if ($found) { $pythonw = $found.Source; break }
}
if (-not $pythonw) {
    $guess = Get-ChildItem "$env:LOCALAPPDATA\Programs\Python\Python3*\pythonw.exe" -ErrorAction SilentlyContinue |
        Sort-Object FullName -Descending | Select-Object -First 1
    if ($guess) { $pythonw = $guess.FullName }
}
if (-not $pythonw) {
    Write-Host "Python isn't installed for this account ($env:USERNAME)." -ForegroundColor Red
    Write-Host "Get it from https://www.python.org/downloads/ - on the first screen untick 'Use admin privileges'," -ForegroundColor Red
    Write-Host "tick 'Add python.exe to PATH', click Install Now. Then open a NEW PowerShell and run this again." -ForegroundColor Red
    exit 1
}
Write-Host "Found $pythonw"

# --- Questions -------------------------------------------------------------
Say "A few questions"
$piIp = Read-Host "Raspberry Pi's IP address on your home network (e.g. 192.168.1.20)"
$piIp = $piIp.Trim()
if ($piIp -notmatch '^\d{1,3}(\.\d{1,3}){3}$') { Write-Host "That doesn't look like an IP address." -ForegroundColor Red; exit 1 }
$mcPath = Read-Host "Full path to your Minecraft server start file (e.g. C:\MCServer\start.bat) - press Enter to skip"
$mcPath = $mcPath.Trim('"', ' ')
if ($mcPath -and -not (Test-Path $mcPath -PathType Leaf)) {
    Write-Host "Couldn't find that file - skipping. You can add it later in helper_config.json." -ForegroundColor Yellow
    $mcPath = ""
}

# --- Install helper (for this account) --------------------------------------
Say "Installing the PC Remote helper for $env:USERNAME"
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
Get-CimInstance Win32_Process -Filter "Name like 'python%'" -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -like "*pcremote_helper.py*" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Start-Process -FilePath $pythonw -ArgumentList "`"$(Join-Path $dest 'pcremote_helper.py')`"" -WorkingDirectory $dest
Write-Host "Helper installed in $dest and set to start when you log in."

# --- PC details for the Pi --------------------------------------------------
$eth = Get-NetAdapter -Physical | Where-Object { $_.Status -eq "Up" -and $_.MediaType -eq "802.3" } | Select-Object -First 1
if ($eth) {
    $ip = (Get-NetIPAddress -InterfaceIndex $eth.ifIndex -AddressFamily IPv4 | Select-Object -First 1).IPAddress
    $mac = $eth.MacAddress.Replace("-", ":")
} else {
    Write-Host "No connected Ethernet adapter found. Plug in the Ethernet cable and run this again." -ForegroundColor Yellow
}

# --- Admin part ------------------------------------------------------------
Say "Admin step: firewall + Wake-on-LAN (Windows will ask for an admin password)"
$adminScript = Join-Path $PSScriptRoot "setup-pc-admin.ps1"
try {
    Start-Process powershell -Verb RunAs -Wait -ArgumentList @(
        "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "`"$adminScript`"", "-PiIp", $piIp)
    $adminOk = $true
} catch {
    $adminOk = $false
    Write-Host "The admin step was cancelled. Run this script again when someone can enter the admin password." -ForegroundColor Yellow
}

# --- Summary ---------------------------------------------------------------
Write-Host "`n================  DONE  ================" -ForegroundColor Green
Write-Host "Type these into the Raspberry Pi setup:"
Write-Host "  PC IP address : $ip"
Write-Host "  PC MAC address: $mac"
Write-Host "  Helper secret : $secret"
if (-not $adminOk) { Write-Host "`n(!) Firewall + Wake-on-LAN still need the admin step." -ForegroundColor Yellow }
Write-Host "`nStill to do by hand (see the guide):"
Write-Host "  - Turn on Wake-on-LAN in your BIOS."
Write-Host "  - Give this PC a fixed IP in your router so the address doesn't change."
